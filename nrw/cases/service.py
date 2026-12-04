"""Cases: every work order is one case (ADR 0005); file-driven work-order updates (doc/06 s9).

Human transitions, guards and reviews live in `nrw.cases.transitions`.
"""
from __future__ import annotations

import sqlite3
from typing import Any

from nrw.cases import audit
from nrw.common.clock import fmt_ts, wall_now
from nrw.common.logs import log_event

DEFAULT_OWNER = "control_room_coordinator"


def create_case_from_work_order(conn: sqlite3.Connection, wo: dict[str, Any], base: dict[str, Any], epoch: int) -> None:
    case_id = f"CASE-{wo['wo_id']}"
    defaulted = not wo.get("assignee_role")
    owner = wo.get("assignee_role") or DEFAULT_OWNER
    now = fmt_ts(wall_now())
    row = {
        "case_id": case_id, "epoch": epoch, "dma_id": wo["dma_id"], "source": "work_order",
        "status": wo["status"], "owner": owner, "assigned_to_role": wo.get("assignee_role"),
        "assigned_crew_id": None, "escalated_to": None, "opened_by": "ingest", "opened_at": wo["opened_at"],
        "updated_at": now, "wo_id": wo["wo_id"], "type": wo["type"], "priority_hint": wo.get("priority_hint"),
        "sla_hours_remaining": wo.get("sla_hours_remaining"), "assignee_role": wo.get("assignee_role"),
        "closed_at": wo.get("closed_at"), "resolution_code": wo.get("resolution_code"), "notes": wo.get("notes"),
        **base,
    }
    cols = list(row)
    conn.execute(f"INSERT INTO cases ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
                 tuple(row[c] for c in cols))
    if defaulted:
        audit.append(conn, epoch=epoch, event_type="owner_defaulted", source="system", dma_id=wo["dma_id"],
                     case_id=case_id, from_status=None, to_status=wo["status"],
                     reason="assignee_role missing in the work order; default owner applied",
                     details={"owner": owner}, idempotency_key=f"owner_defaulted:{case_id}")


def apply_work_order_update(conn: sqlite3.Connection, doc: dict[str, Any], *, epoch: int, source: str,
                            idempotency_key: str) -> dict[str, Any]:
    """Merge by wo_id; the owner, assigned_to and assignee_role are never changed (SCN-E1, SCN-E2)."""
    from nrw.ingest.queries import data_clock
    case = conn.execute("SELECT * FROM cases WHERE wo_id = ?", (doc["wo_id"],)).fetchone()
    from_status = case["status"]
    conn.execute(
        "UPDATE cases SET status = ?, closed_at = ?, resolution_code = ?, notes = ?, updated_at = ?"
        " WHERE case_id = ?",
        (doc["status"], doc.get("closed_at", case["closed_at"]), doc.get("resolution_code", case["resolution_code"]),
         doc.get("notes", case["notes"]), fmt_ts(wall_now()), case["case_id"]))
    event = audit.append(
        conn, epoch=epoch, event_type="work_order_update", source=source, dma_id=case["dma_id"],
        case_id=case["case_id"], from_status=from_status, to_status=doc["status"], as_of=data_clock(conn),
        details={"status": doc["status"], "closed_at": doc.get("closed_at"),
                 "resolution_code": doc.get("resolution_code"), "notes": doc.get("notes")},
        idempotency_key=idempotency_key)
    log_event("cases", "case.transition", case_id=case["case_id"], action="work_order_update",
              from_status=from_status, to_status=doc["status"], source=source)
    return event
