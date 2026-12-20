"""Individually authorized, read-only MCP access. No Home Assistant or LAN credentials."""

import asyncio
import hashlib
import json
import secrets
import time
from calendar import monthrange
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.applications import Starlette
from starlette.types import Message, Receive, Scope, Send

from .database import Database
from .models import AppSetting, AuditEvent, Plant, PlantState, Reading
from .schemas import SharingPlant, SharingStatus, SharingUpdate

READ = "plantcare:read"
Alias = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,32}$")]
Metric = Literal["moisture", "temperature", "battery", "illuminance"]


class DashboardBinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ha_user_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    google_account: str = Field(pattern=r"^[^@\s]+@[^@\s]+$", max_length=254)


class Grant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dashboard: DashboardBinding | None = None
    issued_after: int
    expires: int = Field(le=253402300799)
    annual: StrictBool = False
    plants: dict[Alias, str] = Field(min_length=1, max_length=100)

    def valid_duration(self) -> bool:
        # A previously invalid long policy must not become active on upgrade.
        if not self.annual:
            return 0 < self.expires - self.issued_after <= 30 * 86400
        try:
            start = datetime.fromtimestamp(self.issued_after, UTC)
            year = start.year + 1
            last_day = monthrange(year, start.month)[1]
            deadline = start.replace(year=year, day=min(start.day, last_day))
            return self.issued_after < self.expires <= deadline.timestamp()
        except (ValueError, OSError, OverflowError):
            return False


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    issuer: str
    resource: AnyHttpUrl
    client_id: str = Field(min_length=1)
    public_key: str
    grants: dict[str, Grant]


def policy_at(path: Path) -> Policy:
    policy = Policy.model_validate_json(path.read_bytes())
    bindings = [g.dashboard.ha_user_id for g in policy.grants.values() if g.dashboard]
    if len(bindings) != len(set(bindings)):
        raise ValueError("Each dashboard identity must map to a single grant")
    return policy


class SharingConflict(Exception):
    pass


def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


class PlantAccess:
    def __init__(self, path: Path, database: Database) -> None:
        self.database = database
        self.path = path
        self.policy = policy_at(path)
        resource = self.policy.resource
        issuer = AnyHttpUrl(self.policy.issuer)
        if (
            issuer.scheme != "https"
            or str(issuer) != self.policy.issuer
            or issuer.username
            or issuer.password
            or issuer.query
            or issuer.fragment
            or resource.scheme != "https"
            or resource.path != "/mcp"
            or resource.query
            or resource.fragment
            or resource.password
            or resource.username
        ):
            raise ValueError("Expected HTTPS issuer and HTTPS /mcp resource")
        key = load_pem_public_key(self.policy.public_key.encode())
        if not isinstance(key, RSAPublicKey) or key.key_size < 2048:
            raise ValueError("Expected an RSA verification key")
        self.key = key
        self.limits: dict[str, tuple[int, int]] = {}

    async def current_policy(self) -> Policy | None:
        # An operator can revoke or narrow access by atomically replacing the file.
        try:
            current = await asyncio.to_thread(policy_at, self.path)
        except (OSError, ValueError):
            return None
        if current.model_dump(exclude={"grants"}) != self.policy.model_dump(exclude={"grants"}):
            return None
        return current

    def setting_key(self, subject: str) -> str:
        return "mcp.sharing." + digest([self.policy.issuer, subject])

    def fingerprint(self, subject: str, grant: Grant) -> str:
        return digest(
            [
                self.setting_key(subject),
                self.policy.client_id,
                str(self.policy.resource),
                grant.model_dump(),
            ]
        )

    def selected(self, subject: str, grant: Grant, saved: AppSetting | None) -> dict[str, str]:
        # Existing operator-only grants retain their original semantics. Removing a
        # binding must never restore access after someone narrowed or revoked it.
        if saved is None:
            return {} if grant.dashboard else grant.plants
        value = saved.typed_value
        if (
            not grant.dashboard
            or not isinstance(value, dict)
            or value.get("grant") != self.fingerprint(subject, grant)
        ):
            return {}
        allowed = value.get("aliases")
        if not isinstance(allowed, list):
            return {}
        return {alias: plant for alias, plant in grant.plants.items() if alias in allowed}

    async def grant(self, subject: str, issued: int) -> Grant | None:
        current = await self.current_policy()
        grant = current.grants.get(subject) if current else None
        if not grant or not grant.issued_after <= issued <= time.time() < grant.expires:
            return None
        if not grant.valid_duration():
            return None
        try:
            async with self.database.session_factory() as session:
                saved = await session.get(AppSetting, self.setting_key(subject))
                plants = self.selected(subject, grant, saved)
        except SQLAlchemyError:
            return None
        return grant.model_copy(update={"plants": plants}) if plants else None

    async def sharing(
        self, user_id: str, session: AsyncSession, update: SharingUpdate | None = None
    ) -> SharingStatus:
        if update:
            # Serialize the revision check and write across sessions, even on first save.
            await session.execute(text("BEGIN IMMEDIATE"))
        current = await self.current_policy()
        matches = (
            [
                (sub, g)
                for sub, g in current.grants.items()
                if g.dashboard and g.dashboard.ha_user_id == user_id
            ]
            if current
            else []
        )
        if len(matches) != 1:
            return SharingStatus(state="setup")
        subject, grant = matches[0]
        if not grant.dashboard:
            return SharingStatus(state="setup")
        now = time.time()
        if not grant.valid_duration() or now < grant.issued_after:
            return SharingStatus(state="setup")
        expires = datetime.fromtimestamp(grant.expires, UTC)
        if now >= grant.expires:
            return SharingStatus(
                state="expired", expires=expires, account=grant.dashboard.google_account
            )
        actor = hashlib.sha256(subject.encode()).hexdigest()
        key = self.setting_key(subject)
        saved = await session.get(AppSetting, key)
        names = dict(
            (
                await session.execute(
                    select(Plant.id, Plant.display_name).where(
                        Plant.active.is_(True), Plant.id.in_(grant.plants.values())
                    )
                )
            )
            .tuples()
            .all()
        )
        available = {a: names[i] for a, i in grant.plants.items() if i in names}
        fingerprint = self.fingerprint(subject, grant)
        revision = digest([fingerprint, available, saved.typed_value if saved else None])
        if update:
            if (
                update.revision != revision
                or not set(update.aliases) <= available.keys()
                or len(set(update.aliases)) != len(update.aliases)
            ):
                raise SharingConflict
            if saved is None:
                saved = AppSetting(key=key)
                session.add(saved)
            saved.typed_value = {
                "grant": fingerprint,
                "aliases": update.aliases,
                "nonce": secrets.token_hex(16),
            }
            event = "mcp_share" if update.aliases else "mcp_revoke"
            session.add(AuditEvent(actor=actor, event_type=event, object_type="mcp"))
            await session.commit()
            revision = digest([fingerprint, available, saved.typed_value])
        selected = self.selected(subject, grant, saved)
        last = await session.scalar(
            select(func.max(AuditEvent.occurred_at)).where(
                AuditEvent.actor == actor,
                AuditEvent.object_type == "mcp",
                AuditEvent.event_type.in_(("mcp_status", "mcp_readings")),
                AuditEvent.occurred_at >= datetime.fromtimestamp(grant.issued_after, UTC),
            )
        )
        return SharingStatus(
            state="sharing" if selected else "ready",
            account=grant.dashboard.google_account,
            expires=expires,
            last_access=last.replace(tzinfo=UTC) if last else None,
            revision=revision,
            plants=[
                SharingPlant(alias=a, name=name, shared=a in selected)
                for a, name in available.items()
            ],
        )

    async def verify_token(self, token: str) -> AccessToken | None:
        if len(token) > 8192:
            return None
        try:
            verified = jwt.decode_complete(
                token,
                self.key,
                algorithms=["RS256"],
                issuer=str(self.policy.issuer),
                audience=str(self.policy.resource),
                options={
                    "require": ["iat", "exp", "client_id", "scope", "sub"],
                    "strict_aud": True,
                },
            )
            claims = verified["payload"]
            subject = claims["sub"]
            if (
                verified["header"].get("typ") != "at+jwt"
                or claims["client_id"] != self.policy.client_id
                or not isinstance(claims["scope"], str)
                or not isinstance(subject, str)
                or not subject
                or type(claims["iat"]) is not int
                or type(claims["exp"]) is not int
                or claims["exp"] - claims["iat"] > 600
                or not await self.grant(subject, claims["iat"])
            ):
                return None
        except (jwt.PyJWTError, TypeError, ValueError, OverflowError):
            return None
        minute = int(time.time()) // 60
        start, count = self.limits.get(subject, (minute, 0))
        count = count + 1 if minute == start else 1
        self.limits[subject] = (minute, count)
        if count > 60:
            return None
        return AccessToken(
            token=token,
            subject=subject,
            client_id=self.policy.client_id,
            resource=str(self.policy.resource),
            scopes=claims["scope"].split(),
            expires_at=claims["exp"],
            claims={"iss": claims["iss"], "iat": claims["iat"]},
        )

    async def current(self) -> tuple[str, Grant]:
        token = get_access_token()
        if token and token.subject and token.claims and (token.expires_at or 0) > time.time():
            grant = await self.grant(token.subject, token.claims["iat"])
            if grant and READ in token.scopes:
                return hashlib.sha256(token.subject.encode()).hexdigest(), grant
        raise ValueError("Plant access unavailable")


def timestamp(value: datetime | None) -> str | None:
    if value is None:
        return None
    return (value if value.tzinfo else value.replace(tzinfo=UTC)).isoformat()


class PlantMcp:
    def __init__(self, path: Path, database: Database) -> None:
        self.access = access = PlantAccess(path, database)
        resource = access.policy.resource
        server: FastMCP[Any] = FastMCP(
            "PlantCare",
            stateless_http=True,
            json_response=True,
            max_request_body_size=16384,
            token_verifier=access,
            auth=AuthSettings(
                issuer_url=AnyHttpUrl(access.policy.issuer),
                resource_server_url=resource,
                required_scopes=[READ],
                validate_token_resource=True,
            ),
            transport_security=TransportSecuritySettings(
                enable_dns_rebinding_protection=True,
                allowed_hosts=[str(resource).split("/")[2]],
                allowed_origins=[str(resource).removesuffix("/mcp")],
            ),
        )
        annotations = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
        meta = {"securitySchemes": [{"type": "oauth2", "scopes": [READ]}]}

        @asynccontextmanager
        async def safe_session() -> AsyncIterator[AsyncSession]:
            # The SDK includes exception text in tool errors. Never send driver messages,
            # SQL arguments, or internal identifiers to the client.
            try:
                async with database.session_factory() as session:
                    yield session
            except SQLAlchemyError:
                raise ValueError("Plant data temporarily unavailable") from None

        @server.tool(annotations=annotations, meta=meta)
        async def plantcare_status() -> dict[str, Any]:
            """Current state and last reported measurements for authorized plant aliases only."""
            actor, grant = await access.current()
            aliases = {value: key for key, value in grant.plants.items()}
            async with safe_session() as session:
                result = await session.execute(
                    select(
                        Plant.id,
                        Plant.state,
                        Plant.moisture,
                        Plant.temperature,
                        Plant.battery,
                        Plant.illuminance,
                        Plant.last_reading_at,
                    )
                    .where(Plant.active.is_(True), Plant.id.in_(aliases.keys()))
                    .order_by(Plant.id)
                )
                rows = [
                    {
                        "plant": aliases[row.id],
                        "state": row.state if row.state in PlantState else "unknown",
                        "moisture": row.moisture,
                        "temperature": row.temperature,
                        "battery": row.battery,
                        "illuminance": row.illuminance,
                        "lastReading": timestamp(row.last_reading_at),
                    }
                    for row in result
                ]
                session.add(AuditEvent(actor=actor, event_type="mcp_status", object_type="mcp"))
                await session.commit()
            if await access.current() != (actor, grant):
                raise ValueError("Plant access changed")
            return {"plants": rows}

        @server.tool(annotations=annotations, meta=meta)
        async def plantcare_readings(
            plant: Alias, metric: Metric, limit: Annotated[int, Field(ge=1, le=30)] = 10
        ) -> dict[str, Any]:
            """Recent readings for one plant alias returned by plantcare_status."""
            actor, grant = await access.current()
            plant_id = grant.plants.get(plant)
            if not plant_id:
                raise ValueError("Plant access unavailable")
            async with safe_session() as session:
                result = await session.execute(
                    select(Reading.observed_at, Reading.value)
                    .join(Plant, Reading.plant_id == Plant.id)
                    .where(Plant.active.is_(True), Plant.id == plant_id, Reading.metric == metric)
                    .order_by(Reading.observed_at.desc())
                    .limit(limit)
                )
                rows = [{"at": timestamp(row.observed_at), "value": row.value} for row in result]
                session.add(AuditEvent(actor=actor, event_type="mcp_readings", object_type="mcp"))
                await session.commit()
            if await access.current() != (actor, grant):
                raise ValueError("Plant access changed")
            units = {"battery": "%", "moisture": "%", "temperature": "°C", "illuminance": "lx"}
            return {"plant": plant, "metric": metric, "unit": units[metric], "readings": rows}

        self.app: Starlette = server.streamable_http_app()
        self.manager = server.session_manager

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("query_string"):
            await send({"type": "http.response.start", "status": 400, "headers": []})
            await send({"type": "http.response.body", "body": b""})
            return

        async def no_store(message: Message) -> None:
            if message["type"] == "http.response.start":
                message.setdefault("headers", []).append((b"cache-control", b"no-store"))
            await send(message)

        await self.app(scope, receive, no_store)
