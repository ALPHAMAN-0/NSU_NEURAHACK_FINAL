"""Safe-wording & responsible-design guardrail for operator alerts, explanations, and UI copy.

Enforces Problem Statement Sections 3, 15, and work_orders.schema.json:
- Never assert theft/fraud verdicts, illegal-use proof, or autonomous billing/valve/dispatch actions.
- Require uncertainty hedging on operational assessments and recommendations.
"""

from __future__ import annotations

import logging
import re

_LOG = logging.getLogger("safe_language")

BANNED_PHRASE_RE = re.compile(
    r"(?i)\b("
    r"theft|stolen|fraud\s+proven|guilty|illegal\s+use|stealing\s+water|"
    r"shut\s+off|close\s+valve|cut\s+supply|adjust\s+billing|auto[-\s]?dispatch|"
    r"proven\s+leak|confirmed\s+illegal"
    r")\b"
)

HEDGE_RE = re.compile(
    r"(?i)\b("
    r"suspected|needs\s+verification|verify|verification|unusual\s+pattern|"
    r"review|uncertain|artifact|degraded|stale|offline|possible|elevated\s+risk"
    r")\b"
)


def check_safe_text(text: str, require_hedge: bool = True) -> list[str]:
    """Return list of wording policy violations; empty list means compliant."""
    violations: list[str] = []
    s = (text or "").strip()
    if not s:
        return ["empty explanation/alert text"]
    m_bad = BANNED_PHRASE_RE.search(s)
    if m_bad:
        violations.append(f"banned punitive/autonomous phrase: {m_bad.group(0)!r}")
    if require_hedge and not HEDGE_RE.search(s):
        violations.append("missing uncertainty/verification hedge (e.g. 'suspected', 'needs verification', 'unusual pattern')")
    return violations


def assert_safe_text(text: str, require_hedge: bool = True) -> str:
    """Assert compliance with responsible-design wording rules and return `text` (tests only)."""
    errs = check_safe_text(text, require_hedge=require_hedge)
    assert not errs, f"Unsafe wording ({'; '.join(errs)}): {text[:120]!r}"
    return text


def ensure_safe_text(
    text: str,
    fallback: str = "Unusual pattern — needs verification by the NRW analyst.",
    require_hedge: bool = True,
) -> str:
    """Non-raising runtime guard: logs warning and substitutes safe hedged fallback instead of 500."""
    errs = check_safe_text(text, require_hedge=require_hedge)
    if errs:
        _LOG.warning("unsafe_text_replaced reasons=%s", ";".join(errs))
        return fallback
    return text


def sanitize_work_order_type_label(wo_type: str) -> str:
    """Map work order enum values to safe human-facing labels (PS §15 / work_orders.schema.json)."""
    mapping = {
        "suspected_leak": "Suspected leak (field verification)",
        "meter_audit": "Meter audit review",
        "pressure_survey": "Pressure survey",
        "illegal_connection_review": "Unaccounted connection review (needs verification — not a finding)",
    }
    return mapping.get(wo_type, wo_type.replace("_", " "))
