"""Role 4: Constrained Impact Ranker & Recurring-Shift Crew Capacity Allocator.

Uses clipped domain-normalized impact factors (never cross-DMA min-max) and evaluates
recurring shift windows against `meta.as_of` while counting active `cases.assigned_crew_id`.
"""

from __future__ import annotations

import datetime as dt
import sqlite3
from typing import Any

from app.contract import EvidenceItem, RoleOut

_SITE_WEIGHT = {"hospital": 1.0, "clinic": 0.75, "school": 0.55, "other": 0.30}


def _parse_hhmm(iso_ts: str) -> int:
    d = dt.datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
    return d.hour * 60 + d.minute


def _shift_active_at(shift_start: str, shift_end: str, as_of_ts: str) -> bool:
    """Evaluate recurring daily UTC shift window (handles midnight-crossing shifts like 16:00-02:00)."""
    s = _parse_hhmm(shift_start)
    e = _parse_hhmm(shift_end)
    cur = _parse_hhmm(as_of_ts)
    if s <= e:
        return s <= cur <= e
    return cur >= s or cur <= e


def get_crew_capacity_snapshot(con: sqlite3.Connection, as_of_ts: str) -> dict[str, Any]:
    crews = con.execute(
        "SELECT crew_id, crew_name, crew_type, assignee_role, shift, shift_start, shift_end, status, max_jobs_per_shift "
        "FROM crews ORDER BY crew_id"
    ).fetchall()

    active_counts_rows = con.execute(
        "SELECT assigned_crew_id, COUNT(*) AS cnt FROM cases "
        "WHERE assigned_crew_id IS NOT NULL AND status NOT IN ('closed', 'resolved') "
        "GROUP BY assigned_crew_id"
    ).fetchall()
    active_by_crew = {r["assigned_crew_id"]: int(r["cnt"]) for r in active_counts_rows}

    avail_crews: list[dict[str, Any]] = []
    total_free = 0
    for c in crews:
        in_window = _shift_active_at(c["shift_start"], c["shift_end"], as_of_ts)
        used = active_by_crew.get(c["crew_id"], 0)
        free = max(0, int(c["max_jobs_per_shift"]) - used) if (c["status"] == "available" and in_window) else 0
        if free > 0:
            total_free += free
            avail_crews.append(
                {
                    "crew_id": c["crew_id"],
                    "crew_name": c["crew_name"],
                    "crew_type": c["crew_type"],
                    "assignee_role": c["assignee_role"],
                    "slots_free": free,
                    "max_jobs_per_shift": int(c["max_jobs_per_shift"]),
                }
            )
    return {"slots_free": total_free, "crews": avail_crews, "active_by_crew": active_by_crew}


def evaluate_impact(
    con: sqlite3.Connection,
    dma_id: str,
    as_of_ts: str,
    apparent_loss_kl: float = 0.0,
    report_unique: int = 0,
    is_billing_artifact: bool = False,
) -> RoleOut:
    dma = con.execute(
        "SELECT dma_id, name, population_est, pipe_km_est FROM dmas WHERE dma_id = ?",
        (dma_id,),
    ).fetchone()
    sites = con.execute(
        "SELECT site_id, name, site_type FROM critical_sites WHERE dma_id = ?",
        (dma_id,),
    ).fetchall()
    wos = con.execute(
        "SELECT wo_id, sla_hours_remaining, priority_hint FROM work_orders "
        "WHERE dma_id = ? AND status NOT IN ('closed', 'resolved')",
        (dma_id,),
    ).fetchall()

    pop = float(dma["population_est"]) if dma else 30000.0
    pipe_km = float(dma["pipe_km_est"]) if dma else 15.0

    # Clipped domain-scaled factors (never cross-DMA min-max)
    f_pop = min(1.0, pop / 60000.0)
    f_pipe = min(1.0, pipe_km / 25.0)
    f_sites = min(1.0, sum(_SITE_WEIGHT.get(s["site_type"], 0.3) for s in sites) / 1.5)
    f_loss = 0.0 if is_billing_artifact else min(1.0, max(0.0, apparent_loss_kl) / 120.0)
    f_sla = 0.0
    if wos:
        min_sla = min(float(w["sla_hours_remaining"] or 120.0) for w in wos)
        f_sla = min(1.0, max(0.0, (144.0 - min_sla) / 144.0))
    f_rep = min(1.0, report_unique / 5.0)

    score = (
        0.22 * f_loss
        + 0.23 * f_sites
        + 0.18 * f_sla
        + 0.17 * f_pop
        + 0.10 * f_pipe
        + 0.10 * f_rep
    )

    site_names = ", ".join(f"{s['site_type']}:{s['name']}" for s in sites[:3]) or "no critical sites logged"
    ev: list[EvidenceItem] = [
        {
            "kind": "impact_factors",
            "text": (
                f"Pop={int(pop):,}, pipe={pipe_km:.1f} km, critical sites=({site_names}), "
                f"est loss={max(0.0, apparent_loss_kl):.1f} kL/d."
            ),
            "refs": [{"table": "dmas", "id": dma_id, "field": "population_est"}],
        }
    ]
    return {
        "role": "impact",
        "dma_id": dma_id,
        "available": True,
        "score": round(float(score), 4),
        "confidence": 0.90,
        "pattern": None,
        "evidence": ev,
        "meta": {
            "f_pop": round(f_pop, 3),
            "f_pipe": round(f_pipe, 3),
            "f_sites": round(f_sites, 3),
            "f_loss": round(f_loss, 3),
            "f_sla": round(f_sla, 3),
            "f_rep": round(f_rep, 3),
            "critical_site_count": len(sites),
        },
    }
