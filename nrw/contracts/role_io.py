"""Contract 2: the role output and the request/response of POST /v1/score (doc/04 s2, doc/08 s5).

Shared by `api` (builds the request) and `intelligence` (runs the roles). Data only, no logic.
The input types carry no `ground_truth_tag` field and forbid unknown fields (NO-08, ADR 0011).
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ROLE_NAMES = ("temporal", "hydraulic", "citizen", "impact")
PATTERN_TYPES = (
    "night_flow_uplift", "billing_artifact", "demand_surge",
    "pressure_event", "long_open_work_order", "report_cluster",
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DailyRow(_Strict):
    ts: str
    metered_consumption_kl: float | None = None
    night_flow_kl_h: float | None = None
    inflow_kl: float | None = None
    data_quality_flags: list[str] = Field(default_factory=list)
    row_origin: str = "starter"


class SensorStatus(_Strict):
    sensor_id: str
    feed_status: Literal["live", "stale", "offline"]
    last_live_at: str | None = None
    effective_at: str


class PressureEvent(_Strict):
    event_id: str
    ts_start: str
    ts_end: str | None = None
    severity: Literal["low", "medium", "high"]
    pressure_kpa: float | None = None


class WorkOrder(_Strict):
    wo_id: str
    opened_at: str
    type: str
    status: str
    closed_at: str | None = None
    priority_hint: str | None = None
    sla_hours_remaining: float | None = None


class CriticalSite(_Strict):
    site_id: str
    site_type: str
    lat: float
    lon: float


class DmaBundle(_Strict):
    dma_id: str
    evaluation_time: str
    daily_rows: list[DailyRow] = Field(default_factory=list)
    intraday_rows: list[DailyRow] = Field(default_factory=list)
    effective_flags: list[str] = Field(default_factory=list)
    flags_effective_at: str | None = None
    sensor_status: SensorStatus | None = None
    pressure_events: list[PressureEvent] = Field(default_factory=list)
    work_orders: list[WorkOrder] = Field(default_factory=list)
    critical_sites: list[CriticalSite] = Field(default_factory=list)


class DmaMasterEntry(_Strict):
    dma_id: str
    centroid_lat: float
    centroid_lon: float
    population_est: int


class GazetteerEntry(_Strict):
    landmark_id: str
    landmark: str
    aliases: str
    dma_id: str
    lat: float | None = None
    lon: float | None = None


class CitizenReport(_Strict):
    report_id: str
    ts: str
    channel: str
    text: str
    language: str | None = None
    landmark: str | None = None
    dma_id_hint: str | None = None
    lat: float | None = None
    lon: float | None = None
    duplicate_of: str | None = None


class SharedContext(_Strict):
    dma_master: list[DmaMasterEntry]
    gazetteer: list[GazetteerEntry] = Field(default_factory=list)
    citizen_reports: list[CitizenReport] = Field(default_factory=list)


class ScoreRequest(_Strict):
    as_of: str
    shared: SharedContext
    dmas: list[DmaBundle]


class Pattern(BaseModel):
    type: str
    evidence: dict[str, Any] = Field(default_factory=dict)


class RoleOutput(BaseModel):
    status: Literal["ok", "unavailable"]
    score: float = 0.0
    confidence: float = 0.0
    patterns: list[Pattern] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class DmaRoles(BaseModel):
    dma_id: str
    roles: dict[str, RoleOutput]


class UnresolvedReport(BaseModel):
    report_id: str
    candidate_dma_ids: list[str] = Field(default_factory=list)
    reason: str


class ScoreResponse(BaseModel):
    model_version: str
    dmas: list[DmaRoles]
    unresolved_reports: list[UnresolvedReport] = Field(default_factory=list)
    role_status: dict[str, str] = Field(default_factory=dict)
