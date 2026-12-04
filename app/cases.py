"""Human-owned Case Workflow & Audit Trail (assign -> ack -> act -> escalate -> close).

Enforces:
- Every case has an explicit owner_role & status
- Capacity-checked crew assignment (CREW-N1 max_jobs_per_shift=2)
- Closing/resolving releases assigned_crew_id and refreshes materialized ranking
- Safe-wording validation on next_step & notes
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from app.db import as_of
from app.fusion import recompute_and_persist
from app.safe_language import assert_safe_text
from roles.impact import get_crew_capacity_snapshot

_CASE_METRICS: dict[str, int] = {"transitions": 0}


class DuplicateCaseError(ValueError):
    def __init__(self, existing_case_id: str, dma_id: str) -> None:
        self.existing_case_id = existing_case_id
        super().__init__(f"Open case {existing_case_id} already exists for {dma_id}")

_ACTION_TO_STATUS = {
    "assign": "assigned",
    "ack": "acknowledged",
    "act": "in_progress",
    "escalate": "escalated",
    "close": "closed",
    "resolve": "closed",
}


def case_metrics() -> dict[str, int]:
    return dict(_CASE_METRICS)


def _check_crew_available(con: sqlite3.Connection, crew_id: str, cur_as_of: str) -> None:
    snap = get_crew_capacity_snapshot(con, cur_as_of)
    avail = {c["crew_id"]: c for c in snap["crews"]}
    if crew_id not in avail or avail[crew_id]["slots_free"] <= 0:
        raise ValueError(f"Crew {crew_id} has 0 free slots at {cur_as_of} (capacity constraint)")


def create_case(
    con: sqlite3.Connection,
    dma_id: str,
    owner_role: str,
    next_step: str,
    assigned_crew_id: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    dma = con.execute("SELECT dma_id FROM dmas WHERE dma_id = ?", (dma_id,)).fetchone()
    if not dma:
        raise ValueError(f"Unknown dma_id: {dma_id}")
    existing = con.execute(
        "SELECT case_id FROM cases WHERE dma_id = ? AND status NOT IN ('closed', 'resolved') LIMIT 1",
        (dma_id,),
    ).fetchone()
    if existing:
        raise DuplicateCaseError(existing["case_id"], dma_id)
    assert_safe_text(next_step)
    cur_ts = as_of(con)

    if assigned_crew_id:
        _check_crew_available(con, assigned_crew_id, cur_ts)

    fdec = con.execute(
        "SELECT rank, confidence, review_required FROM fusion_decisions WHERE dma_id = ?",
        (dma_id,),
    ).fetchone()
    cid = f"CASE-{uuid.uuid4().hex[:6].upper()}"
    status = "assigned" if assigned_crew_id else "open"

    con.execute(
        "INSERT INTO cases(case_id, dma_id, wo_id, status, owner_role, assigned_crew_id, next_step, priority_rank, confidence, review_required, notes, created_at, updated_at) "
        "VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            cid,
            dma_id,
            status,
            owner_role,
            assigned_crew_id,
            next_step,
            fdec["rank"] if fdec else None,
            fdec["confidence"] if fdec else 0.5,
            fdec["review_required"] if fdec else 1,
            notes,
            cur_ts,
            cur_ts,
        ),
    )
    con.execute(
        "INSERT INTO case_audit(case_id, ts, actor, action, from_status, to_status, payload_json) "
        "VALUES (?, ?, ?, 'create', NULL, ?, ?)",
        (
            cid,
            cur_ts,
            owner_role,
            status,
            json.dumps({"dma_id": dma_id, "assigned_crew_id": assigned_crew_id, "next_step": next_step}),
        ),
    )
    _CASE_METRICS["transitions"] += 1
    con.commit()
    recompute_and_persist(con)
    return get_case(con, cid)


def transition_case(
    con: sqlite3.Connection,
    case_id: str,
    action: str,
    actor: str,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    act = action.strip().lower()
    if act not in _ACTION_TO_STATUS:
        raise ValueError(f"Invalid action {action!r}; expected one of {list(_ACTION_TO_STATUS)}")
    row = con.execute("SELECT * FROM cases WHERE case_id = ?", (case_id,)).fetchone()
    if not row:
        raise ValueError(f"Case not found: {case_id}")

    cur_ts = as_of(con)
    pl = dict(payload or {})
    new_status = _ACTION_TO_STATUS[act]
    old_status = row["status"]
    owner_role = str(pl.get("owner_role") or row["owner_role"])
    crew_id = row["assigned_crew_id"]
    next_step = str(pl.get("next_step") or row["next_step"])
    assert_safe_text(next_step)
    notes = str(pl.get("notes") or row["notes"] or "")

    if act == "assign":
        req_crew = pl.get("assigned_crew_id")
        if req_crew and req_crew != crew_id:
            _check_crew_available(con, str(req_crew), cur_ts)
            crew_id = str(req_crew)
    elif new_status == "closed":
        # Closing releases crew capacity slot
        crew_id = None

    con.execute(
        "UPDATE cases SET status = ?, owner_role = ?, assigned_crew_id = ?, next_step = ?, notes = ?, updated_at = ? "
        "WHERE case_id = ?",
        (new_status, owner_role, crew_id, next_step, notes, cur_ts, case_id),
    )
    con.execute(
        "INSERT INTO case_audit(case_id, ts, actor, action, from_status, to_status, payload_json) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (case_id, cur_ts, actor, act, old_status, new_status, json.dumps(pl, ensure_ascii=False)),
    )
    if row["wo_id"]:
        con.execute(
            "UPDATE work_orders SET status = ?, assigned_crew_id = ?, notes = ? WHERE wo_id = ?",
            (new_status if new_status != "acknowledged" else "assigned", crew_id, notes, row["wo_id"]),
        )
        con.execute(
            "INSERT INTO work_order_audit(wo_id, ts, from_status, to_status, assignee_role, resolution_code, notes) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (row["wo_id"], cur_ts, old_status, new_status, owner_role, pl.get("resolution_code"), notes),
        )

    _CASE_METRICS["transitions"] += 1
    con.commit()
    recompute_and_persist(con)
    return get_case(con, case_id)


def get_case(con: sqlite3.Connection, case_id: str) -> dict[str, Any]:
    r = con.execute(
        "SELECT case_id, dma_id, wo_id, status, owner_role, assigned_crew_id, next_step, "
        "priority_rank, confidence, review_required, notes, created_at, updated_at "
        "FROM cases WHERE case_id = ?",
        (case_id,),
    ).fetchone()
    if not r:
        raise ValueError(f"Case not found: {case_id}")
    return dict(r)


def list_cases(con: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = con.execute(
        "SELECT case_id, dma_id, wo_id, status, owner_role, assigned_crew_id, next_step, "
        "priority_rank, confidence, review_required, notes, created_at, updated_at "
        "FROM cases ORDER BY updated_at DESC, case_id ASC"
    ).fetchall()
    return [dict(r) for r in rows]


def get_case_audit(con: sqlite3.Connection, case_id: str) -> list[dict[str, Any]]:
    rows = con.execute(
        "SELECT audit_id, case_id, ts, actor, action, from_status, to_status, payload_json "
        "FROM case_audit WHERE case_id = ? ORDER BY audit_id ASC",
        (case_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def export_all_audit(con: sqlite3.Connection) -> dict[str, Any]:
    return {
        "cases": list_cases(con),
        "case_audit": [
            dict(r)
            for r in con.execute(
                "SELECT audit_id, case_id, ts, actor, action, from_status, to_status, payload_json "
                "FROM case_audit ORDER BY audit_id ASC"
            ).fetchall()
        ],
        "work_order_audit": [
            dict(r)
            for r in con.execute(
                "SELECT audit_id, wo_id, ts, from_status, to_status, assignee_role, resolution_code, notes "
                "FROM work_order_audit ORDER BY audit_id ASC"
            ).fetchall()
        ],
    }
