"""Append-only audit events (doc/06 section 8). One mechanism for CASE-04, CASE-06, SCN-E3, DLV-13."""
from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from nrw.common.clock import fmt_ts, wall_now
from nrw.common.policy import load_policy

EVENT_TYPES = frozenset({
    "case_opened", "owner_defaulted", "assigned", "acknowledged", "escalated", "closed",
    "work_order_update", "signal_validated", "false_positive_marked",
})
COLUMNS = ("event_id", "seq", "epoch", "dma_id", "case_id", "event_type", "from_status", "to_status",
           "actor_role", "actor_name", "source", "ts", "as_of", "reason", "evidence_ref",
           "confidence_at_action", "review_required_at_action", "policy_version", "model_version",
           "details", "idempotency_key")


def idempotency_exists(conn: sqlite3.Connection, epoch: int, key: str) -> bool:
    row = conn.execute("SELECT 1 FROM audit_events WHERE epoch = ? AND idempotency_key = ?", (epoch, key)).fetchone()
    return row is not None


def append(conn: sqlite3.Connection, *, epoch: int, event_type: str, source: str, dma_id: str | None = None,
           case_id: str | None = None, from_status: str | None = None, to_status: str | None = None,
           actor_role: str | None = None, actor_name: str | None = None, as_of: str | None = None,
           reason: str | None = None, evidence_ref: str | None = None, confidence: float | None = None,
           review_required: bool | None = None, details: dict[str, Any] | None = None,
           idempotency_key: str | None = None, model_version: str | None = None) -> dict[str, Any]:
    if event_type not in EVENT_TYPES:
        raise ValueError(f"unknown audit event type {event_type}")
    policy = load_policy()
    seq_row = conn.execute("SELECT COALESCE(MAX(seq), 0) + 1 AS s FROM audit_events").fetchone()
    event = {
        "event_id": f"EVT-{uuid.uuid4().hex[:16]}",
        "seq": seq_row["s"],
        "epoch": epoch,
        "dma_id": dma_id,
        "case_id": case_id,
        "event_type": event_type,
        "from_status": from_status,
        "to_status": to_status,
        "actor_role": actor_role,
        "actor_name": actor_name,
        "source": source,
        "ts": fmt_ts(wall_now()),
        "as_of": as_of,
        "reason": reason,
        "evidence_ref": evidence_ref,
        "confidence_at_action": confidence,
        "review_required_at_action": None if review_required is None else int(bool(review_required)),
        "policy_version": policy["policy_version"],
        "model_version": model_version if model_version is not None else policy["model_version"],
        "details": json.dumps(details or {}, ensure_ascii=False, sort_keys=True),
        "idempotency_key": idempotency_key,
    }
    conn.execute(f"INSERT INTO audit_events ({', '.join(COLUMNS)}) VALUES ({', '.join('?' for _ in COLUMNS)})",
                 tuple(event[c] for c in COLUMNS))
    # Returned in the same shape as a read (row_to_event).
    return {**event, "details": details or {},
            "review_required_at_action": None if review_required is None else bool(review_required)}


def row_to_event(row: sqlite3.Row) -> dict[str, Any]:
    event = dict(row)
    event["details"] = json.loads(event.get("details") or "{}")
    if event.get("review_required_at_action") is not None:
        event["review_required_at_action"] = bool(event["review_required_at_action"])
    return event
