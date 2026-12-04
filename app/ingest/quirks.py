"""CSV quirk handling.

The Data_Pack is deliberately not pre-cleaned. Each quirk in the problem
statement becomes a named function here so it can be unit-tested one by one.
"""

from __future__ import annotations

from typing import Any

from ..models import parse_ts

# The schema allows exactly five quality tokens.
ALLOWED_FLAGS = {"ok", "estimated", "stale", "interpolated", "billing_batch"}

# The literal string the pack writes for a missing nullable field.
NULL_TOKENS = {"null", "none", "nil", ""}


def split_flags(raw: Any) -> list[str]:
    """Q-01: `data_quality_flags` is a string in CSV, an array in the schema.

    A single token (`ok`) or pipe-separated tokens (`stale|estimated`).
    """
    if raw is None:
        return ["ok"]
    if isinstance(raw, list):
        tokens = [str(t).strip() for t in raw if str(t).strip()]
    else:
        text = str(raw).strip()
        if not text:
            return ["ok"]
        tokens = [t.strip() for t in text.split("|") if t.strip()]
    return tokens or ["ok"]


def flags_to_csv(tokens: list[str]) -> str:
    """Inverse of `split_flags` for storage."""
    return "|".join(tokens) if tokens else "ok"


def normalise_null_token(raw: Any) -> Any:
    """Q-05: `work_orders.csv` writes a missing assignee as the literal "null".

    Treat it as missing, never as a role.
    """
    if raw is None:
        return None
    if isinstance(raw, str):
        text = raw.strip()
        if text.lower() in NULL_TOKENS:
            return None
        return text
    return raw


def parse_optional_ts(raw: Any) -> tuple[str | None, str | None]:
    """Parse an optional timestamp. Returns (value, reason_code)."""
    if raw is None:
        return None, None
    text = str(raw).strip()
    if not text or text.lower() in NULL_TOKENS:
        return None, None
    try:
        return parse_ts(text).strftime("%Y-%m-%dT%H:%M:%SZ"), None
    except ValueError:
        return None, "TIMESTAMP_INVALID"


def to_number(raw: Any) -> tuple[float | None, str | None]:
    """Parse a numeric cell. Returns (value, reason_code)."""
    if raw is None:
        return None, None
    text = str(raw).strip()
    if not text:
        return None, None
    try:
        return float(text), None
    except ValueError:
        return None, "VALUE_NOT_NUMERIC"


def empty_to_none(raw: Any) -> Any:
    """Blank CSV cells become None (not the empty string)."""
    if raw is None:
        return None
    text = str(raw).strip()
    return None if text == "" else text


def flags_are_valid(tokens: list[str]) -> bool:
    return all(t in ALLOWED_FLAGS for t in tokens)


def unknown_flags(tokens: list[str]) -> list[str]:
    return [t for t in tokens if t not in ALLOWED_FLAGS]
