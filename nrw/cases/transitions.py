"""Human case actions, guards and analyst reviews (doc/06 sections 3-8, CASE-01..CASE-05).

All guards run here, on the server; the UI only hides actions that would be refused. Ingest,
fusion and replay code never call these functions (NO-05). Every action has a named synthetic
actor and writes exactly one audit event, or nothing at all.
"""
from __future__ import annotations

import sqlite3
from typing import Any

from nrw.cases import audit
from nrw.common import metrics
from nrw.common.clock import fmt_ts, wall_now
from nrw.common.http import ApiError
from nrw.common.logs import log_event
from nrw.fusion.ranking import free_slots
from nrw.ingest import queries
from nrw.ingest.store import current_epoch

# UI role -> the role value stored as an owner (doc/14 s5.2, decided during the build).
UI_ROLES = {"coordinator": "control_room_coordinator", "crew_lead": "crew_lead_night", "analyst": "nrw_analyst"}
UI_ROLE_LABELS = {"coordinator": "Control room coordinator", "crew_lead": "Crew / leak detection lead",
                  "analyst": "NRW analyst"}
# Fixed list of synthetic operator names (NO-07, GRD-01).
OPERATOR_NAMES = ("Coordinator A", "Crew Lead B", "Analyst C")
DEFAULT_NAME = {"coordinator": "Coordinator A", "crew_lead": "Crew Lead B", "analyst": "Analyst C"}
DATA_ROLES = ("control_room_coordinator", "crew_lead_night", "crew_lead_day", "nrw_analyst",
              "zone_engineer_mirpur", "meter_audit_team")
STATUSES = ("open", "assigned", "in_progress", "closed", "escalated")
RESOLUTION_CODES = ("leak_repaired", "no_leak_found", "false_positive", "other")
FALSE_POSITIVE_REASONS = ("billing_spike", "demand_surge", "duplicate_reports", "sensor_or_data_fault", "other")
TYPE_LABELS = {
    "suspected_leak": "Suspected leak – needs verification",
    "pressure_survey": "Pressure survey",
    "meter_audit": "Meter audit",
    "illegal_connection_review": "Connection review – needs verification",   # NO-15: never a finding
}

ACTIONS: dict[str, dict[str, Any]] = {
    "assign": {"from": {"open", "escalated"}, "to": "assigned", "roles": {"coordinator"}, "event": "assigned"},
    "acknowledge": {"from": {"assigned"}, "to": "in_progress", "roles": {"crew_lead"}, "event": "acknowledged"},
    "escalate": {"from": {"open", "assigned", "in_progress"}, "to": "escalated",
                 "roles": {"coordinator", "crew_lead", "analyst"}, "event": "escalated"},
    "close": {"from": {"open", "assigned", "in_progress", "escalated"}, "to": "closed",
              "roles": {"coordinator", "crew_lead", "analyst"}, "event": "closed"},
}


def allowed_actions(status: str, ui_role: str) -> list[str]:
    return [a for a, spec in ACTIONS.items() if status in spec["from"] and ui_role in spec["roles"]]


def check_actor(actor: dict[str, str]) -> None:
    if actor.get("role") not in UI_ROLES:
        raise ApiError(422, "validation_error", "Request failed validation",
                       [{"field": "actor.role", "reason": "not_in_allowed_values"}])
    if actor.get("name") not in OPERATOR_NAMES:
        raise ApiError(422, "validation_error", "Request failed validation",
                       [{"field": "actor.name", "reason": "not_in_allowed_values"}])


def get_case(conn: sqlite3.Connection, case_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM cases WHERE case_id = ?", (case_id,)).fetchone()
    if row is None:
        raise ApiError(404, "case_not_found", "Unknown case_id", [{"field": "case_id", "reason": "unknown"}])
    return row


def case_view(row: sqlite3.Row | dict, snapshot=None) -> dict[str, Any]:
    """The case as the API and the pages show it: sent to, owner, next step and status (USR-03)."""
    c = dict(row)
    record = snapshot.record(c["dma_id"]) if snapshot is not None else None
    return {
        "case_id": c["case_id"], "epoch": c["epoch"], "dma_id": c["dma_id"], "source": c["source"],
        "status": c["status"], "owner": c["owner"],
        "assigned_to": {"role": c["assigned_to_role"], "crew_id": c["assigned_crew_id"]},
        "escalated_to": c["escalated_to"], "opened_by": c["opened_by"], "opened_at": c["opened_at"],
        "updated_at": c["updated_at"], "wo_id": c["wo_id"], "type": c["type"],
        "type_label": TYPE_LABELS.get(c["type"] or "", c["type"]), "priority_hint": c["priority_hint"],
        "sla_hours_remaining": c["sla_hours_remaining"], "assignee_role": c["assignee_role"],
        "closed_at": c["closed_at"], "resolution_code": c["resolution_code"], "notes": c["notes"],
        "next_step": record["next_step"] if record else None,
        "review_required": record["review_required"] if record else None,
    }


def list_cases(conn: sqlite3.Connection, snapshot=None, dma_id: str | None = None,
               open_only: bool = False) -> list[dict[str, Any]]:
    sql, args = "SELECT * FROM cases WHERE 1=1", []
    if dma_id:
        sql += " AND dma_id = ?"
        args.append(dma_id)
    if open_only:
        sql += " AND status != 'closed'"
    sql += " ORDER BY CASE status WHEN 'closed' THEN 1 ELSE 0 END, dma_id, case_id"
    return [case_view(r, snapshot) for r in conn.execute(sql, args)]


def case_events(conn: sqlite3.Connection, case_id: str, epoch: int | None = None) -> list[dict[str, Any]]:
    epoch = epoch if epoch is not None else current_epoch(conn)
    return [audit.row_to_event(r) for r in conn.execute(
        "SELECT * FROM audit_events WHERE case_id = ? AND epoch = ? ORDER BY seq", (case_id, epoch))]


def latest_reviews(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for r in conn.execute("SELECT * FROM audit_events WHERE epoch = ? AND event_type IN"
                          " ('signal_validated', 'false_positive_marked') ORDER BY seq", (current_epoch(conn),)):
        out[r["dma_id"]] = audit.row_to_event(r)
    return out


def _record_for(snapshot, dma_id: str) -> dict[str, Any] | None:
    return snapshot.record(dma_id) if snapshot is not None else None


def transition(conn: sqlite3.Connection, case_id: str, body: dict[str, Any], snapshot, source: str) -> dict[str, Any]:
    """One human action on one case. Raises ApiError (403/404/409/422) and writes nothing on refusal."""
    action = body["action"]
    actor = body["actor"]
    check_actor(actor)
    spec = ACTIONS[action]
    case = get_case(conn, case_id)
    if actor["role"] not in spec["roles"]:
        raise ApiError(403, "role_not_allowed", "This UI role cannot perform this action",
                       [{"field": "actor.role", "reason": "role_not_allowed"}])
    if case["status"] not in spec["from"]:
        raise ApiError(409, "invalid_transition", "Action not allowed from the case's current status",
                       [{"field": "action", "reason": f"not_allowed_from_{case['status']}"}])

    record = _record_for(snapshot, case["dma_id"])
    review_required = True if record is None else bool(record["review_required"])
    confidence = None if record is None else record["confidence"]
    as_of = queries.data_clock(conn)
    updates: dict[str, Any] = {"status": spec["to"]}
    details: dict[str, Any] = {}
    reason = None

    if action == "assign":
        target = body.get("assigned_to") or {}
        crew_id = target.get("crew_id")
        role = target.get("role")
        if crew_id:
            crews = [dict(r) for r in conn.execute("SELECT * FROM crews ORDER BY crew_id")]
            crew = next((c for c in crews if c["crew_id"] == crew_id), None)
            if crew is None:
                raise ApiError(422, "validation_error", "Request failed validation",
                               [{"field": "assigned_to.crew_id", "reason": "unknown"}])
            active = [dict(r) for r in conn.execute(
                "SELECT case_id, dma_id, assigned_crew_id, status FROM cases"
                " WHERE assigned_crew_id IS NOT NULL AND status != 'closed'")]
            slot = free_slots(crews, active, as_of)[crew_id]
            if slot["reason"] is not None:
                code = ("crew_at_capacity" if "slots used" in slot["reason"] else
                        "crew_not_on_shift" if "not on shift" in slot["reason"] else "crew_not_available")
                raise ApiError(409, code, "The crew cannot take this case at the data time",
                               [{"field": "assigned_to.crew_id", "reason": code}])
            if role and role != crew["assignee_role"]:
                raise ApiError(422, "validation_error", "Request failed validation",
                               [{"field": "assigned_to.role", "reason": "does_not_match_crew"}])
            role = crew["assignee_role"]
        if role not in DATA_ROLES:
            raise ApiError(422, "validation_error", "Request failed validation",
                           [{"field": "assigned_to.role", "reason": "not_in_allowed_values"}])
        if review_required and not (body.get("review_note") or "").strip():
            raise ApiError(422, "review_note_required", "This item needs human review: add a review note",
                           [{"field": "review_note", "reason": "required_when_review_required"}])
        updates.update({"assigned_to_role": role, "assigned_crew_id": crew_id})
        details = {"assigned_to": {"role": role, "crew_id": crew_id}, "review_note": body.get("review_note")}
    elif action == "acknowledge":
        if not case["assigned_to_role"]:
            raise ApiError(409, "invalid_transition", "The case has no assignee",
                           [{"field": "assigned_to", "reason": "missing"}])
        updates["owner"] = case["assigned_to_role"]
    elif action == "escalate":
        target = body.get("escalated_to")
        if not target or not (body.get("reason") or "").strip():
            raise ApiError(422, "validation_error", "Request failed validation",
                           [{"field": "escalated_to" if not target else "reason", "reason": "missing"}])
        if target not in DATA_ROLES:
            raise ApiError(422, "validation_error", "Request failed validation",
                           [{"field": "escalated_to", "reason": "not_in_allowed_values"}])
        updates.update({"owner": target, "escalated_to": target})
        reason = body["reason"]
        details = {"escalated_to": target}
    elif action == "close":
        code = body.get("resolution_code")
        if code not in RESOLUTION_CODES:
            raise ApiError(422, "validation_error", "Request failed validation",
                           [{"field": "resolution_code", "reason": "missing" if not code else "not_in_allowed_values"}])
        updates.update({"resolution_code": code, "notes": body.get("notes") or case["notes"]})
        details = {"resolution_code": code, "notes": body.get("notes")}

    if not (updates.get("owner") or case["owner"]):
        raise ApiError(422, "owner_required", "A case must always have an owner", [{"field": "owner", "reason": "empty"}])
    updates["updated_at"] = fmt_ts(wall_now())
    conn.execute(f"UPDATE cases SET {', '.join(f'{k} = ?' for k in updates)} WHERE case_id = ?",
                 (*updates.values(), case_id))
    sent_snapshot = body.get("snapshot_id")
    if snapshot is not None and sent_snapshot and sent_snapshot != snapshot.snapshot_id:
        details["latest_snapshot_id"] = snapshot.snapshot_id
    event = audit.append(
        conn, epoch=current_epoch(conn), event_type=spec["event"], source=source, dma_id=case["dma_id"],
        case_id=case_id, from_status=case["status"], to_status=spec["to"], actor_role=actor["role"],
        actor_name=actor["name"], as_of=as_of, reason=reason,
        evidence_ref=f"{sent_snapshot or (snapshot.snapshot_id if snapshot else 'none')}/{case['dma_id']}",
        confidence=confidence, review_required=review_required, details=details,
        model_version=(snapshot.model_version if snapshot is not None else None))
    metrics.CASE_TRANSITIONS.labels(action).inc()
    log_event("cases", "case.transition", case_id=case_id, dma_id=case["dma_id"], action=action,
              from_status=case["status"], to_status=spec["to"], actor_role=actor["role"], source=source,
              review_required=review_required)
    return {"case": case_view(get_case(conn, case_id), snapshot), "event": event}


def open_case(conn: sqlite3.Connection, dma_id: str, actor: dict[str, str], snapshot, source: str) -> dict[str, Any]:
    check_actor(actor)
    if conn.execute("SELECT 1 FROM dma WHERE dma_id = ?", (dma_id,)).fetchone() is None:
        raise ApiError(404, "dma_not_found", "Unknown dma_id", [{"field": "dma_id", "reason": "unknown"}])
    if conn.execute("SELECT 1 FROM cases WHERE dma_id = ? AND status != 'closed'", (dma_id,)).fetchone():
        raise ApiError(409, "case_already_open", "The DMA already has a case that is not closed",
                       [{"field": "dma_id", "reason": "open_case_exists"}])
    epoch = current_epoch(conn)
    n = conn.execute("SELECT COUNT(*) AS n FROM cases WHERE source = 'operator'").fetchone()["n"] + 1
    case_id = f"CASE-OP-{epoch}-{n}"
    while conn.execute("SELECT 1 FROM cases WHERE case_id = ?", (case_id,)).fetchone():
        n += 1
        case_id = f"CASE-OP-{epoch}-{n}"
    now = fmt_ts(wall_now())
    owner = UI_ROLES[actor["role"]]
    conn.execute(
        "INSERT INTO cases (case_id, epoch, dma_id, source, status, owner, opened_by, opened_at, updated_at,"
        " row_origin, row_hash) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (case_id, epoch, dma_id, "operator", "open", owner, actor["name"], now, now, "operator", case_id))
    record = _record_for(snapshot, dma_id)
    event = audit.append(conn, epoch=epoch, event_type="case_opened", source=source, dma_id=dma_id, case_id=case_id,
                         from_status=None, to_status="open", actor_role=actor["role"], actor_name=actor["name"],
                         as_of=queries.data_clock(conn),
                         evidence_ref=f"{snapshot.snapshot_id}/{dma_id}" if snapshot else None,
                         confidence=record["confidence"] if record else None,
                         review_required=record["review_required"] if record else None,
                         details={"owner": owner},
                         model_version=snapshot.model_version if snapshot is not None else None)
    metrics.CASE_TRANSITIONS.labels("open").inc()
    log_event("cases", "case.transition", case_id=case_id, dma_id=dma_id, action="open", to_status="open",
              actor_role=actor["role"], source=source)
    return {"case": case_view(get_case(conn, case_id), snapshot), "event": event}


def review_signal(conn: sqlite3.Connection, dma_id: str, body: dict[str, Any], snapshot, source: str) -> dict[str, Any]:
    """Analyst review: an audit event only. Never changes a case, a score or the ranking (USR-04)."""
    actor = body["actor"]
    check_actor(actor)
    if actor["role"] != "analyst":
        raise ApiError(403, "role_not_allowed", "Only the NRW analyst reviews signals",
                       [{"field": "actor.role", "reason": "role_not_allowed"}])
    if conn.execute("SELECT 1 FROM dma WHERE dma_id = ?", (dma_id,)).fetchone() is None:
        raise ApiError(404, "dma_not_found", "Unknown dma_id", [{"field": "dma_id", "reason": "unknown"}])
    action = body["action"]
    if not (body.get("note") or "").strip():
        raise ApiError(422, "validation_error", "Request failed validation", [{"field": "note", "reason": "missing"}])
    reason = body.get("reason")
    if action == "mark_false_positive" and reason not in FALSE_POSITIVE_REASONS:
        raise ApiError(422, "validation_error", "Request failed validation",
                       [{"field": "reason", "reason": "missing" if not reason else "not_in_allowed_values"}])
    case = conn.execute("SELECT case_id FROM cases WHERE dma_id = ? AND status != 'closed' ORDER BY case_id LIMIT 1",
                        (dma_id,)).fetchone()
    record = _record_for(snapshot, dma_id)
    event = audit.append(
        conn, epoch=current_epoch(conn),
        event_type="signal_validated" if action == "validate_signal" else "false_positive_marked",
        source=source, dma_id=dma_id, case_id=case["case_id"] if case else None, actor_role=actor["role"],
        actor_name=actor["name"], as_of=queries.data_clock(conn),
        reason=reason if action == "mark_false_positive" else None,
        evidence_ref=f"{snapshot.snapshot_id}/{dma_id}" if snapshot else None,
        confidence=record["confidence"] if record else None,
        review_required=record["review_required"] if record else None,
        details={"review_note": body["note"]},
        model_version=snapshot.model_version if snapshot is not None else None)
    log_event("cases", "signal.review", dma_id=dma_id, action=action, reason=reason, actor_role=actor["role"])
    return event
