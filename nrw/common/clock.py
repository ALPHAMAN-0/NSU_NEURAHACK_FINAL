"""Time helpers. Store and compute in UTC; display UTC and Bangladesh time (UTC+6) (CNV-03).

Roles, fusion and the fallback ranker never read the wall clock (ADR 0006). The only
wall-clock reader is `wall_now()`, used for audit ts, logs, metrics and computed_at.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
BD = timezone(timedelta(hours=6))
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def parse_ts(value: str) -> datetime:
    """Parse a strict `YYYY-MM-DDTHH:MM:SSZ` timestamp. Raises ValueError otherwise."""
    if not isinstance(value, str) or not TS_RE.match(value):
        raise ValueError("timestamp must be YYYY-MM-DDTHH:MM:SSZ")
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def fmt_ts(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def wall_now() -> datetime:
    """The wall clock. Never used for scoring."""
    return datetime.now(UTC).replace(microsecond=0)


def fmt_both(value: str | datetime | None) -> str:
    """`2025-12-01 14:32 UTC | 2025-12-01 20:32 UTC+6`."""
    if value is None:
        return "—"
    dt = parse_ts(value) if isinstance(value, str) else value
    utc = dt.astimezone(UTC).strftime("%Y-%m-%d %H:%M")
    bd = dt.astimezone(BD).strftime("%Y-%m-%d %H:%M")
    return f"{utc} UTC | {bd} UTC+6"


def hours_between(later: datetime, earlier: datetime) -> float:
    return (later - earlier).total_seconds() / 3600.0
