"""Resilience, fault injection, DB snapshot fallback, and component health reporting."""

from __future__ import annotations

import json
import sqlite3
import time
from typing import Any

from app.contract import POLICY_VERSION, ROLES
from app.db import as_of, get_applied_scenarios, get_faults, get_meta
from app.fusion import get_cached_snapshot
from roles.impact import get_crew_capacity_snapshot


def read_materialized_queue(con: sqlite3.Connection, limit: int = 20) -> dict[str, Any]:
    """Read materialized queue from SQLite; fall back to flagged in-memory snapshot if DB faulted."""
    faults = get_faults(con) if con is not None else {"db": "down"}
    if faults.get("db") == "down":
        snap, snap_ts = get_cached_snapshot()
        if snap is None:
            return {
                "as_of": "unknown",
                "scenario": "degraded",
                "applied_scenarios": [],
                "policy_version": POLICY_VERSION,
                "slots_free": 0,
                "stale_snapshot": True,
                "snapshot_age_s": None,
                "degraded_reason": "db_unavailable_no_snapshot",
                "faults": faults,
                "items": [],
            }
        out = dict(snap)
        out["items"] = list(snap["items"])[:limit]
        out["stale_snapshot"] = True
        out["snapshot_age_s"] = round(max(0.0, time.time() - (snap_ts or time.time())), 2)
        out["degraded_reason"] = "db_fault_serving_cached_snapshot"
        out["faults"] = faults
        return out

    try:
        cur_as_of = as_of(con)
        applied = get_applied_scenarios(con)
        cap = get_crew_capacity_snapshot(con, cur_as_of)
        rows = con.execute(
            "SELECT payload_json FROM fusion_decisions ORDER BY rank ASC LIMIT ?",
            (limit,),
        ).fetchall()
        items = [json.loads(r["payload_json"]) for r in rows]
        return {
            "as_of": cur_as_of,
            "scenario": "+".join(applied) if applied else "baseline",
            "applied_scenarios": applied,
            "policy_version": POLICY_VERSION,
            "slots_free": cap["slots_free"],
            "stale_snapshot": False,
            "snapshot_age_s": 0.0,
            "degraded_reason": None,
            "faults": faults,
            "items": items,
        }
    except Exception as exc:
        snap, snap_ts = get_cached_snapshot()
        if snap is not None:
            out = dict(snap)
            out["items"] = list(snap["items"])[:limit]
            out["stale_snapshot"] = True
            out["snapshot_age_s"] = round(max(0.0, time.time() - (snap_ts or time.time())), 2)
            out["degraded_reason"] = f"db_error_fallback:{type(exc).__name__}"
            out["faults"] = faults
            return out
        raise


def build_health_report(con: sqlite3.Connection) -> dict[str, Any]:
    faults = get_faults(con) if con is not None else {"db": "down"}
    db_writable = faults.get("db") != "down"
    snap, _ = get_cached_snapshot()

    if not db_writable:
        role_states = {
            r: ("down" if (faults.get(r) == "down" or faults.get("model") == "down") else "up")
            for r in ROLES
        }
        items = snap.get("items", []) if snap else []
        degraded_dmas = sum(1 for it in items if it.get("freshness", {}).get("stale"))
        return {
            "status": "degraded",
            "db_writable": False,
            "ingest_last_run": snap.get("as_of") if snap else None,
            "roles": role_states,
            "fusion": "degraded",
            "as_of": snap.get("as_of", "2025-12-01T16:14:00Z") if snap else "2025-12-01T16:14:00Z",
            "scenario": snap.get("scenario", "degraded") if snap else "degraded",
            "applied_scenarios": snap.get("applied_scenarios", []) if snap else [],
            "policy_version": POLICY_VERSION,
            "degraded_dma_count": int(degraded_dmas),
            "faults": faults,
        }

    try:
        con.execute("SELECT 1").fetchone()
    except Exception:
        db_writable = False

    cur_as_of = as_of(con)
    applied = get_applied_scenarios(con)
    degraded_dmas = con.execute(
        "SELECT COUNT(*) AS cnt FROM pressure_status WHERE feed_status IN ('stale', 'offline')"
    ).fetchone()["cnt"]

    role_states = {
        r: ("down" if (faults.get(r) == "down" or faults.get("model") == "down") else "up")
        for r in ROLES
    }
    any_degraded = (not db_writable) or any(v == "down" for v in role_states.values()) or degraded_dmas > 0
    return {
        "status": "degraded" if any_degraded else "ok",
        "db_writable": db_writable,
        "ingest_last_run": get_meta(con, "last_ingest_ts"),
        "roles": role_states,
        "fusion": "degraded" if any(v == "down" for v in role_states.values()) else "up",
        "as_of": cur_as_of,
        "scenario": "+".join(applied) if applied else "baseline",
        "applied_scenarios": applied,
        "policy_version": POLICY_VERSION,
        "degraded_dma_count": int(degraded_dmas),
        "faults": faults,
    }
