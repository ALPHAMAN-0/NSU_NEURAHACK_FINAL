"""Domain models shared across ingest, roles, fusion and the API.

Kept deliberately plain (dataclasses + dicts) so the JSON the API returns is
exactly what the UI renders, with no serialisation surprises.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

# --------------------------------------------------------------------------
# Time helpers
# --------------------------------------------------------------------------

UTC = timezone.utc


def parse_ts(raw: str) -> datetime:
    """Parse an RFC3339/ISO-8601 timestamp into an aware UTC datetime.

    Accepts the `2025-12-01T18:00:00Z` form used by the Data_Pack, the
    `+00:00` offset form, and naive strings (assumed UTC). Anything else
    raises, so bad timestamps are caught by ingest rather than silently
    corrupting a baseline.
    """
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("timestamp is empty")
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"not a valid ISO-8601 timestamp: {raw!r}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def iso(dt: datetime) -> str:
    """Format an aware datetime as `YYYY-MM-DDTHH:MM:SSZ`."""
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def iso_local(dt: datetime, offset_hours: int = 6) -> str:
    """Format an aware datetime in Bangladesh local time (UTC+6)."""
    return (dt.astimezone(UTC) + timedelta(hours=offset_hours)).strftime(
        "%Y-%m-%d %H:%M"
    )


def hours_between(a: datetime, b: datetime) -> float:
    """Signed hours from b to a."""
    return (a - b).total_seconds() / 3600.0


def days_between(a: datetime, b: datetime) -> float:
    return (a - b).total_seconds() / 86400.0


# --------------------------------------------------------------------------
# Evidence
# --------------------------------------------------------------------------


@dataclass
class Evidence:
    """One inspectable fact behind a recommendation.

    `value` is always a real number or label taken from stored data. The
    platform must never state a reading it cannot point at, so a lint test
    asserts every emitted value is traceable to an ingested field.
    """
    key: str
    label: str
    value: Any
    detail: str = ""
    source: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class RoleSignal:
    """Output of one intelligence role for one DMA.

    `score` (0..1) is how strongly the role believes there is something worth
    investigating. `confidence` (0..1) is the role's own certainty, which is
    a different thing: a role can be very sure it has no signal (score 0, high
    confidence) or unsure about a weak signal.
    """
    role: str
    dma_id: str
    score: float
    confidence: float
    patterns: list[str] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    metrics: dict[str, float] = field(default_factory=dict)
    degraded: bool = False
    degrade_reason: str = ""
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "role": self.role,
            "dma_id": self.dma_id,
            "score": round(self.score, 4),
            "confidence": round(self.confidence, 4),
            "patterns": list(self.patterns),
            "evidence": [e.to_dict() for e in self.evidence],
            # Role metrics are a mixed bag: most are numbers, but some are
            # small dictionaries (e.g. the breakdown of critical site
            # types). Round the numbers and pass the rest through.
            "metrics": {
                k: (round(v, 4) if isinstance(v, (int, float)) else v)
                for k, v in self.metrics.items()
            },
            "degraded": self.degraded,
            "degrade_reason": self.degrade_reason,
            "notes": list(self.notes),
        }


@dataclass
class FusedAssessment:
    """Fusion output for one DMA: a ranked priority with an explanation.

    `priority_score` orders the queue. `confidence` gates action. They are
    deliberately separate numbers.
    """
    dma_id: str
    priority_score: float
    confidence: float
    rank: int = 0
    risk_patterns: list[str] = field(default_factory=list)
    next_step: str = ""
    next_step_reason: str = ""
    review_required: bool = False
    review_reason: str = ""
    conflicts: list[dict] = field(default_factory=list)
    degraded: bool = False
    degraded_roles: list[str] = field(default_factory=list)
    factor_breakdown: list[dict] = field(default_factory=list)
    role_signals: list[RoleSignal] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    data_state: dict[str, Any] = field(default_factory=dict)
    suggested_owner_role: str = ""
    alert_bn: str = ""
    alert_en: str = ""
    alternatives: list[dict] = field(default_factory=list)
    human_decisions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "dma_id": self.dma_id,
            "rank": self.rank,
            "priority_score": round(self.priority_score, 4),
            "confidence": round(self.confidence, 4),
            "risk_patterns": list(self.risk_patterns),
            "next_step": self.next_step,
            "next_step_reason": self.next_step_reason,
            "review_required": self.review_required,
            "review_reason": self.review_reason,
            "conflicts": list(self.conflicts),
            "degraded": self.degraded,
            "degraded_roles": list(self.degraded_roles),
            "factor_breakdown": list(self.factor_breakdown),
            "role_signals": [r.to_dict() for r in self.role_signals],
            "evidence": [e.to_dict() for e in self.evidence],
            "data_state": self.data_state,
            "suggested_owner_role": self.suggested_owner_role,
            "alert_bn": self.alert_bn,
            "alert_en": self.alert_en,
            "alternatives": list(self.alternatives),
            "human_decisions": list(self.human_decisions),
        }


# --------------------------------------------------------------------------
# Cases
# --------------------------------------------------------------------------

CASE_STATUSES = (
    "open",
    "assigned",
    "in_progress",
    "escalated",
    "closed",
    "resolved",
)

# Allowed workflow transitions. `closed` and `resolved` are terminal.
# Re-assignment is legal: handing a case to a different crew is a real
# operation, not a backwards step.
CASE_TRANSITIONS: dict[str, set[str]] = {
    "open": {"assigned", "in_progress", "escalated"},
    "assigned": {"assigned", "in_progress", "escalated", "open"},
    "in_progress": {"assigned", "resolved", "closed", "escalated"},
    "escalated": {"assigned", "in_progress", "resolved", "closed"},
    "closed": set(),
    "resolved": set(),
}


@dataclass
class AuditEvent:
    ts: str
    action: str
    actor: str
    detail: str
    from_status: str = ""
    to_status: str = ""
    evidence_ref: str = ""
    policy_version: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Case:
    case_id: str
    dma_id: str
    title: str
    status: str = "open"
    owner_role: str = ""
    owner_name: str = ""
    next_step: str = ""
    opened_at: str = ""
    updated_at: str = ""
    priority_score: float = 0.0
    confidence: float = 0.0
    risk_patterns: list[str] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    linked_wo_id: str = ""
    linked_report_ids: list[str] = field(default_factory=list)
    false_positive: bool = False
    false_positive_reason: str = ""
    audit: list[AuditEvent] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "case_id": self.case_id,
            "dma_id": self.dma_id,
            "title": self.title,
            "status": self.status,
            "owner_role": self.owner_role,
            "owner_name": self.owner_name,
            "next_step": self.next_step,
            "opened_at": self.opened_at,
            "updated_at": self.updated_at,
            "priority_score": round(self.priority_score, 4),
            "confidence": round(self.confidence, 4),
            "risk_patterns": list(self.risk_patterns),
            "evidence": [e.to_dict() for e in self.evidence],
            "linked_wo_id": self.linked_wo_id,
            "linked_report_ids": list(self.linked_report_ids),
            "false_positive": self.false_positive,
            "false_positive_reason": self.false_positive_reason,
            "audit": [a.to_dict() for a in self.audit],
        }


# --------------------------------------------------------------------------
# Small numeric helpers
# --------------------------------------------------------------------------


def safe_float(value: Any, default: float = 0.0) -> float:
    """Float conversion that never raises and never returns NaN/inf."""
    try:
        f = float(value)
    except (TypeError, ValueError):
        return default
    if math.isnan(f) or math.isinf(f):
        return default
    return f


def mean(values: Iterable[float]) -> float:
    vals = list(values)
    return sum(vals) / len(vals) if vals else 0.0


def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres."""
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlam / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))
