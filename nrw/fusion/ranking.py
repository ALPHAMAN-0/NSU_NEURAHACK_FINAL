"""Ranking order and the crew plan (doc/05 sections 2.3 and 7, CAP-04, RDM-10).

The order is deterministic. The crew plan is advice next to the rank: it never reorders the
queue and never creates an assignment (NO-05). `free_slots` is the one place crew capacity is
computed; the assign guard calls it too. Pure: no wall clock.
"""
from __future__ import annotations

from typing import Any

from nrw.common.clock import parse_ts

FIELD_CREW_STEPS = {"verify": "acoustic_survey", "acoustic_survey": "acoustic_survey"}


def sort_key(record: dict[str, Any]) -> tuple:
    s = record.get("_sort", {})
    error = 1 if s.get("error") else 0
    impact = s.get("impact")
    impact_key = -impact if (impact is not None and record["ranker"] == "fusion") else 0.0
    sla = s.get("sla")
    return (error, -record["priority_score"], impact_key, 0 if sla is not None else 1, sla or 0.0, record["dma_id"])


def order(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ranked = sorted(records, key=sort_key)
    for i, r in enumerate(ranked, start=1):
        r["rank"] = i
    return ranked


def on_shift(crew: dict[str, Any], as_of: str) -> bool:
    t = parse_ts(as_of)
    return parse_ts(crew["shift_start"]) <= t < parse_ts(crew["shift_end"])


def free_slots(crews: list[dict[str, Any]], assignments: list[dict[str, Any]], as_of: str) -> dict[str, dict[str, Any]]:
    """Per crew: whether it can take work at `as_of`, slots used through the platform, and why not."""
    used: dict[str, int] = {}
    for a in assignments:
        if a.get("assigned_crew_id") and a.get("status") != "closed":
            used[a["assigned_crew_id"]] = used.get(a["assigned_crew_id"], 0) + 1
    out = {}
    for c in crews:
        total = c.get("max_jobs_per_shift") or 0
        n = used.get(c["crew_id"], 0)
        if c["status"] != "available":
            reason = f"{c['crew_id']} {c['status'].replace('_', ' ')}"
        elif not on_shift(c, as_of):
            reason = f"{c['crew_id']} not on shift at the data time"
        elif n >= total:
            reason = f"{c['crew_id']} slots used ({n} of {total})"
        else:
            reason = None
        out[c["crew_id"]] = {"crew_id": c["crew_id"], "crew_type": c["crew_type"], "used": n, "total": total,
                             "free": max(0, total - n) if reason is None else 0, "reason": reason,
                             "on_shift": on_shift(c, as_of), "status": c["status"]}
    return out


def crew_plan(ranked: list[dict[str, Any]], crews: list[dict[str, Any]], assignments: list[dict[str, Any]],
              as_of: str) -> None:
    """Allocates free slots down the ranked list (fills `crew` on each record)."""
    slots = free_slots(crews, assignments, as_of)
    any_shift = any(s["on_shift"] for s in slots.values())
    next_slot = {cid: s["used"] for cid, s in slots.items()}
    assigned_by_dma: dict[str, str] = {}
    for a in assignments:
        if a.get("assigned_crew_id") and a.get("status") != "closed":
            assigned_by_dma.setdefault(a["dma_id"], a["assigned_crew_id"])

    for r in ranked:
        need = FIELD_CREW_STEPS.get(r.get("next_step") or "")
        plan: dict[str, Any] = {"required_crew_type": need, "feasible": False, "crew_id": None, "slot": None,
                                "slots_total": None, "reason": None}
        if r["dma_id"] in assigned_by_dma:
            cid = assigned_by_dma[r["dma_id"]]
            plan.update({"feasible": True, "crew_id": cid, "slots_total": slots.get(cid, {}).get("total"),
                         "reason": "crew already assigned through a case"})
        elif need is None:
            plan["reason"] = ("no field crew needed (DMA review)" if r.get("next_step") == "dma_review"
                              else "no investigation recommended" if r["ranker"] == "fusion"
                              else "not assessed")
        elif not any_shift:
            plan["reason"] = "no crew data for this shift"
        else:
            match = [s for s in slots.values() if s["crew_type"] == need]
            free = [s for s in match if s["reason"] is None and next_slot[s["crew_id"]] < s["total"]]
            if free:
                s = free[0]
                next_slot[s["crew_id"]] += 1
                plan.update({"feasible": True, "crew_id": s["crew_id"], "slot": next_slot[s["crew_id"]],
                             "slots_total": s["total"], "reason": "coordinator decides"})
            else:
                why = [s["reason"] or f"{s['crew_id']} slots taken by higher-ranked items" for s in match]
                plan["reason"] = "no crew this shift: " + ("; ".join(why) if why else f"no {need} crew")
        r["crew"] = plan
