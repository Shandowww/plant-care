import json
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
from fastapi.testclient import TestClient
from plantcare.chatgpt import Grant
from plantcare.config import Settings
from plantcare.main import create_app

ORIGIN = "https://plants.test"
ISSUER = "https://identity.test/"
RESOURCE = ORIGIN + "/mcp"


def test_annual_plant_permissions_are_explicit_and_bounded() -> None:
    for start, end in [((2027, 3, 1), (2028, 3, 1)), ((2028, 2, 29), (2029, 2, 28))]:
        issued = int(datetime(*start, tzinfo=UTC).timestamp())
        deadline = int(datetime(*end, tzinfo=UTC).timestamp())
        grant = Grant(issued_after=issued, expires=deadline, plants={"fern": "one"})
        assert not grant.valid_duration()
        grant.annual = True
        assert grant.valid_duration()
        grant.expires += 1
        assert not grant.valid_duration()


def test_mcp_disabled_by_default(tmp_path: Path) -> None:
    application = create_app(Settings(environment="test", data_dir=tmp_path))
    with TestClient(application) as client:
        assert client.post("/mcp").status_code in {404, 405}
        headers = {"x-plantcare-surface": "ingress", "x-remote-user-id": "a" * 32}
        response = client.get("/api/v1/chatgpt/sharing", headers=headers)
        assert response.json()["state"] == "disabled"
        assert client.get("/.well-known/oauth-protected-resource/mcp").status_code == 404


def test_invalid_policy_disables_only_mcp(tmp_path: Path, capsys) -> None:
    path = tmp_path / "missing.json"
    for content in (None, '{"grants":{"private-alias":{}}}'):
        if content is not None:
            path.write_text(content)
        settings = Settings(environment="test", data_dir=tmp_path, mcp_policy_file=path)
        with TestClient(create_app(settings)) as client:
            assert client.get("/api/v1/health").status_code == 200
            assert client.post("/mcp").status_code in {404, 405}
            assert client.get("/.well-known/oauth-protected-resource/mcp").status_code == 404
        assert "private-alias" not in str(capsys.readouterr())


def test_independent_plant_authorization_and_revocation(tmp_path: Path) -> None:
    key = generate_private_key(public_exponent=65537, key_size=2048)
    now = int(time.time())
    path = tmp_path / "policy.json"
    grants = {}
    policy = {
        "issuer": ISSUER,
        "resource": RESOURCE,
        "client_id": "client",
        "public_key": key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode(),
        "grants": grants,
    }
    path.write_text(json.dumps(policy))
    application = create_app(Settings(environment="test", data_dir=tmp_path, mcp_policy_file=path))
    with TestClient(application, base_url=ORIGIN) as client:
        metadata = client.get("/.well-known/oauth-protected-resource/mcp")
        assert metadata.json()["resource"] == RESOURCE
        with sqlite3.connect(tmp_path / "plantcare.db") as db:
            first, second = db.execute("SELECT id FROM plants LIMIT 2").fetchall()
            db.execute(
                "INSERT INTO readings VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    "test",
                    first[0],
                    "sensor.secret",
                    "moisture",
                    23,
                    "%",
                    "2026-01-01 12:00:00",
                    "2026-01-01 12:00:00",
                    "hidden",
                ),
            )
        for sub, alias, plant in [("alice", "fern", first), ("bob", "palm", second)]:
            grants[sub] = {
                "issued_after": now - 5,
                "expires": now + 500,
                "plants": {alias: plant[0]},
            }
        path.write_text(json.dumps(policy))

        def sign(**params):
            return jwt.encode(
                {
                    "iss": ISSUER,
                    "aud": RESOURCE,
                    "sub": "alice",
                    "scope": "plantcare:read",
                    "client_id": "client",
                    "iat": now,
                    "exp": now + 300,
                    **params,
                },
                key,
                algorithm="RS256",
                headers={"typ": "at+jwt"},
            )

        def call(token=None, tool="plantcare_status", args=None):
            headers = {
                "accept": "application/json, text/event-stream",
                "x-plantcare-surface": "ingress",
                "x-remote-user-name": "alice",
            }
            if token:
                headers["authorization"] = "Bearer " + token
            return client.post(
                "/mcp",
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "method": "tools/call",
                    "id": 1,
                    "params": {"name": tool, "arguments": args or {}},
                },
            )

        assert call().status_code == 401
        for token in [
            "not.a.token",
            sign(sub="unknown"),
            sign(client_id="wrong"),
            sign(iss="other"),
            sign(exp=now - 3),
            sign(exp=now + 700),
            sign(aud="https://budget.test/mcp"),
        ]:
            assert call(token).status_code == 401
        assert call(sign(scope="budgit:read")).status_code == 403
        token = sign()
        grants["alice"]["expires"] = now - 5 + 365 * 86400
        path.write_text(json.dumps(policy))
        assert call(token).status_code == 401
        grants["alice"]["annual"] = True
        path.write_text(json.dumps(policy))
        result = call(token)
        assert result.status_code == 200
        assert result.headers["cache-control"] == "no-store"
        assert [p["plant"] for p in result.json()["result"]["structuredContent"]["plants"]] == [
            "fern"
        ]
        assert first[0] not in result.text and "Balcony" not in result.text
        assert "fern" not in call(sign(sub="bob")).text
        args = {"plant": "fern", "metric": "moisture"}
        assert call(sign(sub="bob"), "plantcare_readings", args).json()["result"]["isError"]
        readings = call(token, "plantcare_readings", args)
        assert readings.json()["result"]["structuredContent"]["readings"][0]["value"] == 23
        assert "sensor.secret" not in readings.text
        assert call(token, "plantcare_readings", {**args, "limit": 31}).json()["result"]["isError"]
        assert call(token, "delete_plant", {}).json()["result"]["isError"]
        assert client.post("/mcp?access_token=forbidden").status_code == 400
        with sqlite3.connect(tmp_path / "plantcare.db") as db:
            events = db.execute(
                "SELECT actor,event_type,object_id,new_json FROM audit_events "
                "WHERE object_type='mcp'"
            ).fetchall()
            assert events and all(e[0] != "alice" and e[2:] == (None, None) for e in events)
            db.execute("ALTER TABLE readings RENAME TO unavailable_readings")
        failure = call(token, "plantcare_readings", args)
        assert failure.json()["result"]["isError"]
        assert first[0] not in failure.text and "SELECT" not in failure.text
        assert "sqlite" not in failure.text
        del grants["alice"]
        path.write_text(json.dumps(policy))
        assert call(token).status_code == 401
        path.write_text("invalid")
        assert call(sign(sub="bob")).status_code == 401


def test_dashboard_sharing_is_personal_and_enforced_on_existing_tokens(tmp_path: Path) -> None:
    key = generate_private_key(public_exponent=65537, key_size=2048)
    now = int(time.time())
    path = tmp_path / "policy.json"
    settings = Settings(environment="test", data_dir=tmp_path, mcp_policy_file=path)
    grants = {}
    policy = {
        "issuer": ISSUER,
        "resource": RESOURCE,
        "client_id": "client",
        "public_key": key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode(),
        "grants": grants,
    }
    path.write_text(json.dumps(policy))
    token = jwt.encode(
        {
            "iss": ISSUER,
            "aud": RESOURCE,
            "sub": "subject-a",
            "scope": "plantcare:read",
            "client_id": "client",
            "iat": now,
            "exp": now + 300,
        },
        key,
        algorithm="RS256",
        headers={"typ": "at+jwt"},
    )
    url = "/api/v1/chatgpt/sharing"
    owner = {"x-plantcare-surface": "ingress", "x-remote-user-id": "a" * 32}
    other = {**owner, "x-remote-user-id": "b" * 32, "x-remote-user-name": "owner"}

    def query(client: TestClient):
        return client.post(
            "/mcp",
            headers={
                "accept": "application/json, text/event-stream",
                "authorization": "Bearer " + token,
            },
            json={
                "jsonrpc": "2.0",
                "method": "tools/call",
                "id": 1,
                "params": {"name": "plantcare_status", "arguments": {}},
            },
        )

    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        with sqlite3.connect(tmp_path / "plantcare.db") as db:
            first, second = db.execute("SELECT id FROM plants LIMIT 2").fetchall()
        grants["subject-a"] = {
            "issued_after": now - 10,
            "expires": now + 500,
            "plants": {"fern": first[0], "palm": second[0]},
            "dashboard": {"ha_user_id": "a" * 32, "google_account": "test@example.org"},
        }
        path.write_text(json.dumps(policy))
        assert client.get(url, headers={**owner, "x-plantcare-surface": "lan"}).status_code == 401
        assert (
            client.get(url, headers={"x-plantcare-surface": "ingress"}).json()["state"]
            == "ingress_required"
        )
        lan = {**owner, "x-plantcare-surface": "lan"}
        password = {"password": "synthetic-test-only"}
        assert client.post("/api/v1/auth/password", headers=owner, json=password).status_code == 204
        login = client.post("/api/v1/auth/login", headers=lan, json=password)
        lan["x-csrf-token"] = login.json()["csrf_token"]
        assert client.get(url, headers=lan).json()["state"] == "ingress_required"
        hidden = client.get(url, headers=other)
        assert hidden.json()["state"] == "setup" and "example.org" not in hidden.text
        status = client.get(url, headers=owner)
        assert "no-store" in status.headers["cache-control"]
        assert status.json()["state"] == "ready" and status.json()["last_access"] is None
        assert first[0] not in status.text and "subject-a" not in status.text
        assert query(client).status_code == 401
        save = {"revision": status.json()["revision"], "aliases": ["fern"]}
        assert client.post(url, headers=lan, json=save).status_code == 403
        assert client.post(url, headers=other, json=save).status_code == 409
        assert client.post(url, headers=owner, json={**save, "aliases": ["x"]}).status_code == 409
        result = client.post(url, headers=owner, json=save)
        assert result.json()["state"] == "sharing" and result.json()["last_access"] is None
        assert client.post(url, headers=owner, json=save).status_code == 409
        rows = query(client).json()["result"]["structuredContent"]["plants"]
        assert [p["plant"] for p in rows] == ["fern"]
        assert client.get(url, headers=owner).json()["last_access"]
        grants["conflict"] = grants["subject-a"]
        path.write_text(json.dumps(policy))
        assert client.get(url, headers=owner).json()["state"] == "setup"
        assert query(client).status_code == 401
        del grants["conflict"]
        grants["subject-a"]["expires"] = now - 1
        path.write_text(json.dumps(policy))
        assert client.get(url, headers=owner).json()["state"] == "expired"
        assert client.post(url, headers=owner, json=save).status_code == 409
        assert query(client).status_code == 401
        grants["subject-a"]["expires"] = now + 500
        grants["subject-a"]["plants"]["fern"] = second[0]
        path.write_text(json.dumps(policy))
        assert query(client).status_code == 401
        grants["subject-a"]["plants"]["fern"] = first[0]
        path.write_text(json.dumps(policy))
        revoke = {"revision": result.json()["revision"], "aliases": []}
        assert client.post(url, headers=owner, json=revoke).json()["state"] == "ready"
        assert query(client).status_code == 401
        assert client.post(url, headers=owner, json=save).status_code == 409

    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        assert query(client).status_code == 401
        del grants["subject-a"]["dashboard"]
        path.write_text(json.dumps(policy))
        assert query(client).status_code == 401
