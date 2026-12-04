"""Frozen application contract & shared constants for Water Loss & Leak Prioritization Platform.

Single source of truth for role outputs, fusion decisions, queue items, and scenario clock keys.
"""

from __future__ import annotations

from typing import Any, TypedDict

POLICY_VERSION = "fusion-1.0"
BASELINE_SEED = 42
ROLES: tuple[str, ...] = ("temporal", "hydraulic", "reports", "impact")

# Fixed role weights — NEVER renormalize over available roles when a role is missing/down
ROLE_WEIGHTS: dict[str, float] = {
    "temporal": 0.38,
    "hydraulic": 0.17,
    "reports": 0.22,
    "impact": 0.23,
}

# Explicit safe column allowlists for API queries (never SELECT * — protects offline_labels / ground_truth_tag)
OBS_PUBLIC_COLS = (
    "obs_id",
    "dma_id",
    "ts",
    "inflow_kl",
    "metered_consumption_kl",
    "night_flow_kl_h",
    "flags_json",
    "source",
    "is_synthetic",
)


class EvidenceRef(TypedDict):
    table: str
    id: str
    field: str


class EvidenceItem(TypedDict):
    kind: str
    text: str
    refs: list[EvidenceRef]


class RoleOut(TypedDict):
    role: str
    dma_id: str
    available: bool
    score: float
    confidence: float
    pattern: str | None
    evidence: list[EvidenceItem]
    meta: dict[str, Any]


class FactorItem(TypedDict):
    key: str
    label: str
    value: float
    weight: float
    contribution: float


class FreshnessInfo(TypedDict):
    feed_status: str
    last_live_at: str | None
    obs_ts: str | None
    flag_ts: str | None
    feed_age_minutes: float | None
    obs_age_minutes: float | None
    stale: bool


class CapacityInfo(TypedDict):
    slots_free: int
    available_crews: list[str]
    assigned_crew_id: str | None
    blocked: bool


class ReportSummary(TypedDict):
    raw: int
    explicit_dups: int
    unique: int
    ambiguous: int


class CaseSummary(TypedDict):
    case_id: str
    wo_id: str | None
    status: str
    owner_role: str
    assigned_crew_id: str | None
    next_step: str


class QueueItem(TypedDict):
    dma_id: str
    name: str
    zone_code: str
    has_geometry: bool
    centroid_lat: float
    centroid_lon: float
    rank: int
    priority_score: float
    pattern: str
    confidence: float
    review_required: bool
    freshness: FreshnessInfo
    factors: list[FactorItem]
    evidence: list[EvidenceItem]
    gaps: list[str]
    alternatives: list[str]
    next_step: str
    alert_bn: str
    capacity: CapacityInfo
    report_summary: ReportSummary
    case: CaseSummary | None
    rank_frozen: bool
    as_of: str
    policy_version: str
