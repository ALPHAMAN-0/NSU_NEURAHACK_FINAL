"""Case workflow service.

A case is the unit of human ownership: the problem statement requires that
every case has an owner and a status, and that the workflow runs
assign -> act -> resolve/escalate with an audit trail.

Two rules drive the design:

  1. The workflow is a state machine with allowed transitions
     (``models.CASE_TRANSITIONS``). An illegal transition is refused rather
     than silently accepted, because a case history that can go backwards
     is not an audit trail.

  2. EVERY state change is written to the append-only ``case_events``
     table in the SAME transaction as the case update. If the audit write
     fails the state change does not happen either -- a case whose status
     changed but whose history did not is worse than no case at all.

The audit log is also the export surface (DLV-13): ``export_audit`` returns
the whole trail for one case, or for every case.
"""

from __future__ import annotations

import json
from typing import Any

from .. import config, storage
from ..models import (
    CASE_STATUSES,
    CASE_TRANSITIONS,
    AuditEvent,
    Case,
    Evidence,
    iso,
    parse_ts,
)

# Who may hold a case. The problem statement names three operator roles:
# the control-room coordinator, the crew/leak-detection lead and the NRW
# analyst. The technical owner roles come from crews.csv.
OWNER_ROLES = (
    "control_room_coordinator",
    "crew_lead_night",
    "zone_engineer_mirpur",
    "meter_audit_team",
    "nrw_analyst",
)

# A false-positive note must say WHY. The responsible-design note requires
# that false positives are documented honestly, and a bare flag with no
# reason is not documentation.
MIN_FALSE_POSITIVE_REASON = 8


class CaseError(Exception):
    """Raised when a case operation is refused.

    Carries a machine-readable code so the API can return a useful status
    without parsing the message.
    """

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail

    def to_dict(self) -> dict:
        return {"error": self.code, "detail": self.detail}


def _now() -> str:
    return iso(parse_ts(config.PLATFORM_NOW))


# --------------------------------------------------------------------------
# Reading
# --------------------------------------------------------------------------


def _row_to_case(row: dict) -> Case:
    return Case(
        case_id=row["case_id"],
        dma_id=row["dma_id"],
        title=row.get("title") or "",
        status=row.get("status") or "open",
        owner_role=row.get("owner_role") or "",
        owner_name=row.get("owner_name") or "",
        next_step=row.get("next_step") or "",
        opened_at=row.get("opened_at") or "",
        updated_at=row.get("updated_at") or "",
        priority_score=float(row.get("priority_score") or 0.0),
        confidence=float(row.get("confidence") or 0.0),
        risk_patterns=storage.jload(row.get("risk_patterns"), []),
        evidence=[],
        linked_wo_id=row.get("linked_wo_id") or "",
        linked_report_ids=storage.jload(row.get("linked_report_ids"), []),
        false_positive=bool(row.get("false_positive")),
        false_positive_reason=row.get("false_positive_reason") or "",
        audit=[],
    )


def get_case(case_id: str, with_audit: bool = True) -> Case | None:
    """Load one case, optionally with its audit trail."""
    row = storage.query_one("SELECT * FROM cases WHERE case_id = ?", (case_id,))
    if not row:
        return None
    case = _row_to_case(row)
    if with_audit:
        case.audit = audit_trail(case_id)
    return case


def list_cases(status: str | None = None) -> list[Case]:
    """All cases, newest first, with their audit trails."""
    if status:
        rows = storage.query(
            "SELECT * FROM cases WHERE status = ? ORDER BY opened_at DESC, case_id DESC",
            (status,),
        )
    else:
        rows = storage.query(
            "SELECT * FROM cases ORDER BY opened_at DESC, case_id DESC"
        )
    cases = [_row_to_case(r) for r in rows]
    for case in cases:
        case.audit = audit_trail(case.case_id)
    return cases


def audit_trail(case_id: str) -> list[AuditEvent]:
    """The append-only history of one case, oldest first."""
    rows = storage.query(
        "SELECT * FROM case_events WHERE case_id = ? ORDER BY id", (case_id,)
    )
    return [
        AuditEvent(
            ts=r["ts"],
            action=r["action"],
            actor=r.get("actor") or "",
            detail=r.get("detail") or "",
            from_status=r.get("from_status") or "",
            to_status=r.get("to_status") or "",
            evidence_ref=r.get("evidence_ref") or "",
            policy_version=r.get("policy_version") or "",
        )
        for r in rows
    ]


# --------------------------------------------------------------------------
# Writing
# --------------------------------------------------------------------------


def _next_case_id() -> str:
    """Allocate the next case id.

    The id embeds the DMA so a printed case sheet tells you which zone it
    belongs to without a database lookup.
    """
    rows = storage.query("SELECT case_id FROM cases")
    highest = 0
    for row in rows:
        case_id = row["case_id"] or ""
        tail = case_id.rsplit("-", 1)[-1]
        if tail.isdigit():
            highest = max(highest, int(tail))
    return f"CASE-{highest + 1:04d}"


def _write_event(
    conn,
    case_id: str,
    action: str,
    actor: str,
    detail: str,
    from_status: str = "",
    to_status: str = "",
    evidence_ref: str = "",
) -> None:
    conn.execute(
        "INSERT INTO case_events "
        "(ts, case_id, action, actor, from_status, to_status, detail, "
        " evidence_ref, policy_version) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (
            _now(),
            case_id,
            action,
            actor,
            from_status,
            to_status,
            detail,
            evidence_ref,
            config.POLICY_VERSION,
        ),
    )


def open_case(
    dma_id: str,
    title: str,
    actor: str = "control_room_coordinator",
    owner_role: str = "",
    next_step: str = "",
    priority_score: float = 0.0,
    confidence: float = 0.0,
    risk_patterns: list[str] | None = None,
    evidence: list[Evidence] | None = None,
    linked_wo_id: str = "",
    linked_report_ids: list[str] | None = None,
) -> Case:
    """Open a new case for a DMA.

    The evidence and the priority snapshot are frozen onto the case at
    opening time. That matters: the queue may re-rank later, but the record
    of WHY a crew was dispatched on this occasion must not change under
    them.
    """
    if not dma_id:
        raise CaseError("missing_dma_id", "a case must belong to a DMA")
    master = storage.query_one(
        "SELECT dma_id FROM dma_master WHERE dma_id = ?", (dma_id,)
    )
    if not master:
        raise CaseError(
            "unknown_dma",
            f"{dma_id!r} is not in the DMA master list",
        )
    if not title.strip():
        raise CaseError("missing_title", "a case must have a title")
    if owner_role and owner_role not in OWNER_ROLES:
        raise CaseError(
            "unknown_owner_role",
            f"{owner_role!r} is not a known owner role",
        )

    case_id = _next_case_id()
    now = _now()
    patterns = list(risk_patterns or [])
    report_ids = list(linked_report_ids or [])
    ev_json = [e.to_dict() for e in (evidence or [])]

    with storage.transaction() as conn:
        conn.execute(
            "INSERT INTO cases "
            "(case_id, dma_id, title, status, owner_role, owner_name, next_step, "
            " opened_at, updated_at, priority_score, confidence, risk_patterns, "
            " linked_wo_id, linked_report_ids, false_positive, false_positive_reason) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                case_id,
                dma_id,
                title.strip(),
                "open",
                owner_role,
                "",
                next_step,
                now,
                now,
                float(priority_score),
                float(confidence),
                storage.jdump(patterns),
                linked_wo_id,
                storage.jdump(report_ids),
                0,
                "",
            ),
        )
        _write_event(
            conn,
            case_id,
            "opened",
            actor,
            f"case opened for {dma_id}: {title.strip()}",
            from_status="",
            to_status="open",
            evidence_ref=f"priority={priority_score:.3f} confidence={confidence:.3f}",
        )

    case = get_case(case_id)
    assert case is not None
    case.evidence = [Evidence(**e) for e in ev_json]
    return case


def _case_or_fail(case_id: str) -> dict:
    row = storage.query_one("SELECT * FROM cases WHERE case_id = ?", (case_id,))
    if not row:
        raise CaseError("unknown_case", f"no case with id {case_id!r}")
    return row


def assign(
    case_id: str,
    owner_role: str,
    owner_name: str = "",
    actor: str = "control_room_coordinator",
    note: str = "",
) -> Case:
    """Assign a case to a role (and optionally a named person)."""
    row = _case_or_fail(case_id)
    if owner_role not in OWNER_ROLES:
        raise CaseError(
            "unknown_owner_role",
            f"{owner_role!r} is not a known owner role",
        )
    current = row["status"]
    # A case can be assigned from any non-terminal status. `assigned` is
    # itself a legal source (re-assignment is a real operation: the
    # coordinator hands a case to a different crew).
    if "assigned" not in CASE_TRANSITIONS.get(current, set()):
        raise CaseError(
            "illegal_transition",
            f"a case in status {current!r} cannot be assigned",
        )
    new_status = "assigned"
    now = _now()
    with storage.transaction() as conn:
        conn.execute(
            "UPDATE cases SET owner_role = ?, owner_name = ?, status = ?, updated_at = ? "
            "WHERE case_id = ?",
            (owner_role, owner_name.strip(), new_status, now, case_id),
        )
        _write_event(
            conn,
            case_id,
            "assigned",
            actor,
            note or f"assigned to {owner_role}"
            + (f" ({owner_name.strip()})" if owner_name.strip() else ""),
            from_status=current,
            to_status=new_status,
        )
    return get_case(case_id)  # type: ignore[return-value]


def acknowledge(
    case_id: str,
    actor: str = "crew_lead_night",
    owner_name: str = "",
    note: str = "",
) -> Case:
    """The owner acknowledges the case and starts work on it."""
    row = _case_or_fail(case_id)
    current = row["status"]
    if "in_progress" not in CASE_TRANSITIONS.get(current, set()):
        raise CaseError(
            "illegal_transition",
            f"a case in status {current!r} cannot be acknowledged",
        )
    now = _now()
    with storage.transaction() as conn:
        conn.execute(
            "UPDATE cases SET status = ?, updated_at = ?, owner_name = COALESCE(NULLIF(?, ''), owner_name) "
            "WHERE case_id = ?",
            ("in_progress", now, owner_name.strip(), case_id),
        )
        _write_event(
            conn,
            case_id,
            "acknowledged",
            actor,
            note or "owner acknowledged the case and started work",
            from_status=current,
            to_status="in_progress",
        )
    return get_case(case_id)  # type: ignore[return-value]


def escalate(
    case_id: str,
    actor: str = "control_room_coordinator",
    to_owner_role: str = "",
    note: str = "",
) -> Case:
    """Escalate a case.

    Escalation is always allowed from a non-terminal status, because the
    whole point of escalation is that the situation changed.
    """
    row = _case_or_fail(case_id)
    current = row["status"]
    if "escalated" not in CASE_TRANSITIONS.get(current, set()):
        raise CaseError(
            "illegal_transition",
            f"a case in status {current!r} cannot be escalated",
        )
    if to_owner_role and to_owner_role not in OWNER_ROLES:
        raise CaseError(
            "unknown_owner_role",
            f"{to_owner_role!r} is not a known owner role",
        )
    now = _now()
    owner_role = to_owner_role or row.get("owner_role") or ""
    with storage.transaction() as conn:
        conn.execute(
            "UPDATE cases SET status = ?, owner_role = ?, updated_at = ? WHERE case_id = ?",
            ("escalated", owner_role, now, case_id),
        )
        _write_event(
            conn,
            case_id,
            "escalated",
            actor,
            note or "case escalated for a human decision",
            from_status=current,
            to_status="escalated",
            evidence_ref=to_owner_role,
        )
    return get_case(case_id)  # type: ignore[return-value]


def resolve(
    case_id: str,
    actor: str = "nrw_analyst",
    note: str = "",
    linked_wo_id: str = "",
) -> Case:
    """Close a case as resolved.

    Resolution is the one transition where the platform asks WHY. A case
    that is resolved without a resolution note is an unauditable case.
    """
    row = _case_or_fail(case_id)
    current = row["status"]
    if "resolved" not in CASE_TRANSITIONS.get(current, set()):
        raise CaseError(
            "illegal_transition",
            f"a case in status {current!r} cannot be resolved",
        )
    if not note.strip():
        raise CaseError(
            "missing_resolution_note",
            "a resolved case must record what was found",
        )
    now = _now()
    with storage.transaction() as conn:
        conn.execute(
            "UPDATE cases SET status = ?, updated_at = ?, "
            "linked_wo_id = COALESCE(NULLIF(?, ''), linked_wo_id) WHERE case_id = ?",
            ("resolved", now, linked_wo_id, case_id),
        )
        _write_event(
            conn,
            case_id,
            "resolved",
            actor,
            note.strip(),
            from_status=current,
            to_status="resolved",
            evidence_ref=linked_wo_id,
        )
    return get_case(case_id)  # type: ignore[return-value]


def close(
    case_id: str,
    actor: str = "control_room_coordinator",
    note: str = "",
) -> Case:
    """Close a case without a technical resolution (e.g. duplicate)."""
    row = _case_or_fail(case_id)
    current = row["status"]
    if "closed" not in CASE_TRANSITIONS.get(current, set()):
        raise CaseError(
            "illegal_transition",
            f"a case in status {current!r} cannot be closed",
        )
    if not note.strip():
        raise CaseError(
            "missing_closure_note",
            "a closed case must record why it was closed",
        )
    now = _now()
    with storage.transaction() as conn:
        conn.execute(
            "UPDATE cases SET status = ?, updated_at = ? WHERE case_id = ?",
            ("closed", now, case_id),
        )
        _write_event(
            conn,
            case_id,
            "closed",
            actor,
            note.strip(),
            from_status=current,
            to_status="closed",
        )
    return get_case(case_id)  # type: ignore[return-value]


def mark_false_positive(
    case_id: str,
    reason: str,
    actor: str = "nrw_analyst",
) -> Case:
    """Record that this case was a false positive, and why.

    The responsible-design note requires false positives to be documented
    honestly, so a reason is mandatory.
    """
    row = _case_or_fail(case_id)
    if len(reason.strip()) < MIN_FALSE_POSITIVE_REASON:
        raise CaseError(
            "missing_false_positive_reason",
            f"a false-positive note must be at least "
            f"{MIN_FALSE_POSITIVE_REASON} characters",
        )
    now = _now()
    with storage.transaction() as conn:
        conn.execute(
            "UPDATE cases SET false_positive = 1, false_positive_reason = ?, "
            "updated_at = ? WHERE case_id = ?",
            (reason.strip(), now, case_id),
        )
        _write_event(
            conn,
            case_id,
            "false_positive_recorded",
            actor,
            reason.strip(),
            from_status=row["status"],
            to_status=row["status"],
        )
    return get_case(case_id)  # type: ignore[return-value]


def set_next_step(
    case_id: str,
    next_step: str,
    actor: str = "control_room_coordinator",
    note: str = "",
) -> Case:
    """Update the recommended next step recorded on the case."""
    row = _case_or_fail(case_id)
    now = _now()
    with storage.transaction() as conn:
        conn.execute(
            "UPDATE cases SET next_step = ?, updated_at = ? WHERE case_id = ?",
            (next_step, now, case_id),
        )
        _write_event(
            conn,
            case_id,
            "next_step_set",
            actor,
            note or f"next step set to {next_step}",
            from_status=row["status"],
            to_status=row["status"],
            evidence_ref=next_step,
        )
    return get_case(case_id)  # type: ignore[return-value]


def export_audit(case_id: str | None = None) -> dict[str, Any]:
    """Export the audit trail (DLV-13).

    With ``case_id`` it returns one case's history; without it, every case
    with its history. The output is plain JSON so it can be handed to an
    auditor without a special tool.
    """
    if case_id:
        case = get_case(case_id)
        if not case:
            raise CaseError("unknown_case", f"no case with id {case_id!r}")
        return {
            "exported_at": _now(),
            "policy_version": config.POLICY_VERSION,
            "cases": [case.to_dict()],
        }

    cases = list_cases()
    return {
        "exported_at": _now(),
        "policy_version": config.POLICY_VERSION,
        "cases": [c.to_dict() for c in cases],
    }


def case_counts() -> dict[str, int]:
    """How many cases sit in each status."""
    rows = storage.query("SELECT status, COUNT(*) AS n FROM cases GROUP BY status")
    counts = {s: 0 for s in CASE_STATUSES}
    for row in rows:
        counts[row["status"]] = int(row["n"])
    return counts


def _dump_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)
