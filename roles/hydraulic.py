"""Role 2: Hydraulic & Work-Order Stress Corroboration (~65 LOC).

Reads `pressure_events`, `pressure_status`, and `work_orders` without mutating `observations`.
Returns `available=False` for DMAs lacking pressure sensors so fusion surfaces genuine data gaps.
"""

from __future__ import annotations

import datetime as dt
import sqlite3

from app.contract import EvidenceItem, RoleOut

_SEV_SCORE = {"low": 0.25, "medium": 0.55, "high": 0.88}


def _hours_between(t_old: str, t_new: str) -> float:
    a = dt.datetime.fromisoformat(t_old.replace("Z", "+00:00"))
    b = dt.datetime.fromisoformat(t_new.replace("Z", "+00:00"))
    return max(0.0, (b - a).total_seconds() / 3600.0)


def evaluate_hydraulic(
    con: sqlite3.Connection,
    dma_id: str,
    as_of_ts: str,
    temporal_z_nf: float = 0.0,
) -> RoleOut:
    pe_rows = con.execute(
        "SELECT event_id, ts_start, ts_end, severity, pressure_kpa, sensor_id, feed_status "
        "FROM pressure_events WHERE dma_id = ? ORDER BY ts_start DESC",
        (dma_id,),
    ).fetchall()

    pstat = con.execute(
        "SELECT sensor_id, feed_status, last_live_at, applied_at FROM pressure_status WHERE dma_id = ?",
        (dma_id,),
    ).fetchone()

    wo_rows = con.execute(
        "SELECT wo_id, opened_at, type, status, sla_hours_remaining FROM work_orders "
        "WHERE dma_id = ? AND status NOT IN ('closed', 'resolved') ORDER BY opened_at ASC",
        (dma_id,),
    ).fetchall()

    if not pe_rows and not pstat:
        return {
            "role": "hydraulic",
            "dma_id": dma_id,
            "available": False,
            "score": 0.0,
            "confidence": 0.0,
            "pattern": None,
            "evidence": [],
            "meta": {"reason": "no_pressure_sensor_data", "open_wo_count": len(wo_rows)},
        }

    ev: list[EvidenceItem] = []
    p_score = 0.0
    if pe_rows:
        pe = pe_rows[0]
        sev_s = _SEV_SCORE.get(pe["severity"], 0.3)
        drop_s = max(0.0, min(1.0, (160.0 - float(pe["pressure_kpa"])) / 40.0))
        p_score = 0.55 * sev_s + 0.45 * drop_s
        consistent = temporal_z_nf >= 1.8 and float(pe["pressure_kpa"]) < 150.0
        contradict = temporal_z_nf >= 1.8 and float(pe["pressure_kpa"]) >= 150.0
        ev.append(
            {
                "kind": "pressure_event",
                "text": (
                    f"Sensor {pe['sensor_id']} ({pe['severity']}) at {float(pe['pressure_kpa']):.0f} kPa "
                    + (
                        "(consistent with night-flow uplift)."
                        if consistent
                        else ("(pressure relatively flat vs night-flow uplift — verify metering)." if contradict else "(baseline/low stress).")
                    )
                ),
                "refs": [{"table": "pressure_events", "id": pe["event_id"], "field": "pressure_kpa"}],
            }
        )

    wo_score = 0.0
    if wo_rows:
        oldest = wo_rows[0]
        age_d = _hours_between(oldest["opened_at"], as_of_ts) / 24.0
        sla_h = float(oldest["sla_hours_remaining"] or 120.0)
        wo_score = min(1.0, 0.5 * min(1.0, age_d / 14.0) + 0.5 * max(0.0, 1.0 - sla_h / 144.0))
        ev.append(
            {
                "kind": "work_order_age",
                "text": f"{oldest['wo_id']} ({oldest['status']}) open {age_d:.1f}d, SLA {sla_h:.0f}h left.",
                "refs": [{"table": "work_orders", "id": oldest["wo_id"], "field": "opened_at"}],
            }
        )

    feed_status = pstat["feed_status"] if pstat else "live"
    conf = 0.85 if feed_status == "live" else (0.45 if feed_status == "stale" else 0.25)
    score = min(1.0, 0.65 * p_score + 0.35 * wo_score)
    return {
        "role": "hydraulic",
        "dma_id": dma_id,
        "available": True,
        "score": round(score, 4),
        "confidence": round(conf, 3),
        "pattern": "hydraulic_stress" if score >= 0.45 else None,
        "evidence": ev,
        "meta": {"feed_status": feed_status, "open_wo_count": len(wo_rows)},
    }
