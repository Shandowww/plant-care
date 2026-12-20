from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ENTITY_ID_PATTERN = r"^[a-z0-9_]+\.[a-z0-9_]+$"


class NotificationPreferences(BaseModel):
    devices: list[str] = Field(default_factory=list, max_length=20)
    persistent: bool = True

    @field_validator("devices")
    @classmethod
    def valid_devices(cls, values: list[str]) -> list[str]:
        import re

        if any(not re.fullmatch(r"mobile_app_[a-z0-9_]+", value) for value in values):
            raise ValueError("Choose Home Assistant Companion app devices only.")
        return list(dict.fromkeys(values))


class PlantEntityMappingSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    moisture_entity_id: str | None = None
    temperature_entity_id: str | None = None
    battery_entity_id: str | None = None
    illuminance_entity_id: str | None = None


class PlantEntityMappingUpdate(BaseModel):
    moisture_entity_id: str | None = Field(default=None, pattern=ENTITY_ID_PATTERN)
    temperature_entity_id: str | None = Field(default=None, pattern=ENTITY_ID_PATTERN)
    battery_entity_id: str | None = Field(default=None, pattern=ENTITY_ID_PATTERN)
    illuminance_entity_id: str | None = Field(default=None, pattern=ENTITY_ID_PATTERN)


class HomeAssistantEntity(BaseModel):
    entity_id: str
    name: str
    device_class: str | None
    state: str
    unit: str | None
    area_name: str | None = None
    device_id: str | None = None
    last_changed: datetime | None = None
    last_updated: datetime | None = None
    last_reported: datetime | None = None


class HomeAssistantEntityListResponse(BaseModel):
    source: str
    entities: list[HomeAssistantEntity]
    areas: list[str]


class HomeAssistantSyncResponse(BaseModel):
    plants_checked: int
    readings_added: int
    invalid_readings: int
    missing_entities: int


class ReadingSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    entity_id: str
    metric: str
    value: float
    unit: str | None
    observed_at: datetime

    @field_validator("observed_at")
    @classmethod
    def assume_utc_for_sqlite_timestamp(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value


class ReadingListResponse(BaseModel):
    readings: list[ReadingSummary]


class PlantSummary(BaseModel):
    drying_status: str | None = None
    drying_note: str | None = None
    wet_duration_hours_override: float | None = None
    model_config = ConfigDict(from_attributes=True)

    id: str
    display_name: str
    location: str
    specific_position: str | None
    common_name: str
    scientific_name: str | None
    environment_type: str
    state: str
    moisture: float | None
    moisture_status: str
    moisture_check_threshold: float
    moisture_wet_threshold: float
    moisture_check_threshold_override: float | None
    moisture_wet_threshold_override: float | None
    moisture_thresholds_custom: bool
    temperature: float | None
    temperature_status: str
    temperature_minimum: float
    temperature_maximum: float
    care_profile_basis: str
    battery: float | None
    illuminance: float | None
    photo_updated_at: datetime | None
    last_reading_at: datetime | None
    highest_priority_action: str | None = None
    entity_mapping: PlantEntityMappingSummary | None = None
    active: bool

    @field_validator("last_reading_at", "photo_updated_at")
    @classmethod
    def assume_utc_for_sqlite_timestamp(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


class DashboardSummary(BaseModel):
    total: int
    action_needed: int
    overdue: int
    sensor_issues: int


class PlantListResponse(BaseModel):
    plants: list[PlantSummary]
    summary: DashboardSummary


class PlantDoctorWateringGuidance(BaseModel):
    assessment: str
    notification_point: str
    manual_checks: list[str]
    watering_steps: list[str]
    drying_steps: list[str]


class DoctorCarePlan(BaseModel):
    urgency: Literal["routine", "soon", "urgent", "unknown"] = "unknown"
    evidence: list[str] = Field(default_factory=list)
    avoid: list[str] = Field(default_factory=list)
    expected_improvement: str = ""
    reassess: str = ""


class DoctorVerification(BaseModel):
    ok: bool
    reason: str
    message: str
    model: str


class PlantDoctorResponse(BaseModel):
    care_plan: DoctorCarePlan = Field(default_factory=DoctorCarePlan)
    total_tokens: int | None = None
    fallback_used: bool = False
    identity_status: Literal["match", "mismatch", "uncertain"] = "uncertain"
    identity_explanation: str = "Photo identity has not been verified."
    visit_id: str | None = None
    summary: str
    observations: list[str]
    possible_issues: list[str]
    next_steps: list[str]
    watering_guidance: PlantDoctorWateringGuidance
    confidence: Literal["low", "medium", "high"]
    provider: str
    model: str
    neurons: float | None = None
    disclaimer: str


class PlantDoctorUsageResponse(BaseModel):
    provider: str = "Cloudflare Workers AI"
    fallback_available: bool = False
    configured: bool = True
    checks_today: int
    period_started_at: datetime
    resets_at: datetime
    daily_free_neuron_limit: int = 10_000
    estimated_neurons_per_check: str = "about 10–50"


class PlantDoctorActionRequest(BaseModel):
    recommendation: str = Field(min_length=1, max_length=1_000)
    visit_id: str | None = None


class PlantDoctorVisitSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    care_plan: DoctorCarePlan | None = None
    symptoms: str | None = None
    total_tokens: int | None = None
    fallback_used: bool = False

    id: str
    action_id: str | None
    summary: str
    observations: list[str]
    possible_issues: list[str]
    next_steps: list[str]
    watering_guidance: PlantDoctorWateringGuidance | None
    sensor_snapshot: dict[str, float | str | None]
    confidence: Literal["low", "medium", "high"]
    provider: str
    model: str
    neurons: float | None
    decision: Literal["pending", "accepted", "declined"]
    outcome: Literal["not_tried", "helped", "did_not_help", "not_sure"]
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def assume_utc_for_created_at(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value


class PlantDoctorHistoryResponse(BaseModel):
    visits: list[PlantDoctorVisitSummary]


class PlantDoctorFeedbackRequest(BaseModel):
    decision: Literal["pending", "accepted", "declined"] | None = None
    outcome: Literal["not_tried", "helped", "did_not_help", "not_sure"] | None = None


class PlantCreateRequest(BaseModel):
    wet_duration_hours_override: float | None = Field(default=None, ge=24, le=720)
    display_name: str = Field(min_length=1, max_length=120)
    location: str = Field(min_length=1, max_length=120)
    specific_position: str | None = Field(default=None, max_length=160)
    common_name: str = Field(min_length=1, max_length=120)
    scientific_name: str | None = Field(default=None, max_length=160)
    environment_type: str = Field(
        default="indoor", pattern="^(indoor|outdoor_covered|outdoor_exposed)$"
    )
    moisture_check_threshold_override: float | None = Field(default=None, ge=0, le=100)
    moisture_wet_threshold_override: float | None = Field(default=None, ge=0, le=100)
    entity_mapping: PlantEntityMappingUpdate | None = None


class PlantUpdateRequest(BaseModel):
    wet_duration_hours_override: float | None = Field(default=None, ge=24, le=720)
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    location: str | None = Field(default=None, min_length=1, max_length=120)
    specific_position: str | None = Field(default=None, max_length=160)
    common_name: str | None = Field(default=None, min_length=1, max_length=120)
    scientific_name: str | None = Field(default=None, max_length=160)
    environment_type: str | None = Field(
        default=None, pattern="^(indoor|outdoor_covered|outdoor_exposed)$"
    )
    moisture_check_threshold_override: float | None = Field(default=None, ge=0, le=100)
    moisture_wet_threshold_override: float | None = Field(default=None, ge=0, le=100)


class HealthResponse(BaseModel):
    status: str
    version: str
    database: str
    simulator: bool
    plant_doctor_configured: bool
    home_assistant_notifications_enabled: bool
    stale_sensor_hours: int


class LoginRequest(BaseModel):
    password: str = Field(min_length=12, max_length=256)


class PasswordRequest(BaseModel):
    password: str = Field(min_length=12, max_length=256)


class SessionResponse(BaseModel):
    authenticated: bool
    surface: str
    actor: str
    csrf_token: str | None = None


class ActionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    plant_id: str
    type: str
    title: str
    observation: str
    recommendation: str
    status: str
    priority: int
    due_at: datetime | None
    snoozed_until: datetime | None
    completed_at: datetime | None
    completed_by: str | None


class ActionSnoozeRequest(BaseModel):
    hours: int = Field(ge=1, le=24 * 30)


class ActionListResponse(BaseModel):
    actions: list[ActionSummary]


class ActionHistoryItem(BaseModel):
    id: str
    action_id: str
    actor: str
    event_type: str
    old_json: Any | None
    new_json: Any | None
    occurred_at: datetime


class ActionHistoryResponse(BaseModel):
    events: list[ActionHistoryItem]


class SharingPlant(BaseModel):
    alias: str
    name: str
    shared: bool


class SharingStatus(BaseModel):
    state: Literal["ingress_required", "disabled", "setup", "expired", "ready", "sharing"]
    account: str | None = None
    expires: datetime | None = None
    last_access: datetime | None = None
    revision: str | None = None
    plants: list[SharingPlant] = Field(default_factory=list)


class SharingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: str = Field(pattern="^[0-9a-f]{64}$")
    aliases: list[str] = Field(max_length=100)
