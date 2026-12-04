"""Contract 1: the fusion record, one per DMA per snapshot (doc/05 section 9).

The queue, the evidence card, the Bangla alert and the audit reference all render from it.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

NEXT_STEPS = ("verify", "acoustic_survey", "dma_review")
HYPOTHESES = (
    "physical_loss", "billing_cycle_data_artifact", "demand_surge_heat",
    "duplicated_or_viral_reports", "sensor_or_data_fault",
)
HUMAN_DECISIONS = (
    "Whether to send a crew, and which item gets a scarce slot",
    "Whether to excavate after verification",
    "Whether the alert is a false positive",
    "Who owns the case",
)


class Factor(BaseModel):
    name: str
    value: float
    weight: float
    contribution: float
    detail: dict[str, Any] = Field(default_factory=dict)


class RoleSummary(BaseModel):
    status: Literal["ok", "unavailable"]
    score: float = 0.0
    confidence: float = 0.0
    patterns: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class PatternRef(BaseModel):
    type: str
    role: str
    evidence: dict[str, Any] = Field(default_factory=dict)


class TraceEntry(BaseModel):
    rule: str
    effect: str
    values: dict[str, Any] = Field(default_factory=dict)


class MetricsFreshness(BaseModel):
    status: str
    last_observation_ts: str | None = None
    flags: list[str] = Field(default_factory=list)
    flags_effective_at: str | None = None


class PressureFreshness(BaseModel):
    sensor_id: str | None = None
    status: str = "none"
    last_live_at: str | None = None


class Freshness(BaseModel):
    metrics: MetricsFreshness
    pressure: PressureFreshness


class Frozen(BaseModel):
    is_frozen: bool = False
    frozen_at: str | None = None
    changes_since_freeze: list[str] = Field(default_factory=list)


class Alternative(BaseModel):
    hypothesis: str
    status: Literal["supported", "not_supported", "cannot_assess"]
    evidence_fields: list[str] = Field(default_factory=list)


class SiteImpact(BaseModel):
    site_id: str
    site_type: str
    name: str | None = None
    distance_m: float


class Impact(BaseModel):
    nrw_band_kl_day: dict[str, float] | None = None
    critical_sites: list[SiteImpact] = Field(default_factory=list)
    population_est: int | None = None


class CrewPlan(BaseModel):
    required_crew_type: str | None = None
    feasible: bool = False
    crew_id: str | None = None
    slot: int | None = None
    slots_total: int | None = None
    reason: str | None = None


class FusionRecord(BaseModel):
    snapshot_id: str
    dma_id: str
    as_of: str
    computed_at: str
    policy_version: str
    model_version: str | None
    ranker: Literal["fusion", "fallback", "error"]
    ranker_reason: str | None = None
    rank: int
    priority_score: float
    factors: list[Factor]
    roles: dict[str, RoleSummary]
    patterns: list[PatternRef] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    policy_trace: list[TraceEntry] = Field(default_factory=list)
    confidence: float
    confidence_band: Literal["low", "medium", "high"]
    review_required: bool
    review_reasons: list[str] = Field(default_factory=list)
    degraded: bool = False
    freshness: Freshness
    frozen: Frozen = Field(default_factory=Frozen)
    next_step: str | None = None
    alternatives: list[Alternative] = Field(default_factory=list)
    human_decisions: list[str] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)
    impact: Impact = Field(default_factory=Impact)
    crew: CrewPlan = Field(default_factory=CrewPlan)
    agreement: bool = False
    evaluation_time: str | None = None
