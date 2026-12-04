"""Fallback ranker (doc/05 section 8.2, RES-01): rules only, from stored data, no role code.

Used when the scoring call fails or every role is unavailable, and per DMA when fusion raises.
Every item it ranks has confidence 0.30, all four roles in `gaps` and `review_required`.
"""
from __future__ import annotations

import unicodedata
from statistics import median
from typing import Any

from nrw.common.clock import hours_between, parse_ts
from nrw.contracts.fusion_record import HUMAN_DECISIONS, Alternative, Factor, RoleSummary, TraceEntry
from nrw.contracts.role_io import CitizenReport, GazetteerEntry
from nrw.fusion.policy import ROLE_ORDER, DmaContext, band_of, data_rules, freshness, impact_block, most_urgent_sla

BANNER = "Model service unavailable – fallback ranking – every item needs human review"


def _norm(value: str | None) -> str:
    if not value:
        return ""
    return " ".join(unicodedata.normalize("NFC", value).lower().replace("-", " ").split())


def _located_exactly(report: CitizenReport, dma_id: str, gazetteer: list[GazetteerEntry]) -> bool:
    """dma_id_hint, or the landmark field equal to one alias of exactly this DMA."""
    if report.dma_id_hint:
        return report.dma_id_hint == dma_id
    lm = _norm(report.landmark)
    if not lm:
        return False
    hits = {g.dma_id for g in gazetteer if lm in {_norm(a) for a in [g.landmark, *g.aliases.split("|")]}}
    return hits == {dma_id}


def fallback_dma(ctx: DmaContext, reports: list[CitizenReport], gazetteer: list[GazetteerEntry],
                 policy: dict[str, Any], reason: str) -> dict[str, Any]:
    p, f = policy["fallback"], policy["fusion"]
    b = ctx.bundle
    eval_t = parse_ts(b.evaluation_time)
    factors: list[Factor] = []
    signal = False

    # Night flow vs the median of the prior 28 `ok` daily rows.
    daily = sorted((r for r in b.daily_rows if parse_ts(r.ts) <= eval_t), key=lambda r: r.ts)
    if daily:
        ev = daily[-1]
        base = [r.night_flow_kl_h for r in daily[:-1] if r.data_quality_flags == ["ok"] and r.night_flow_kl_h is not None]
        base = base[-p["baseline_rows"]:]
        if len(base) >= p["min_baseline_rows"] and ev.night_flow_kl_h is not None:
            med = median(base)
            dev = (ev.night_flow_kl_h - med) / med * 100 if med else 0.0
            pts = (p["night_flow_points"] if dev >= p["night_flow_pct"] else 0) + \
                  (p["night_flow_high_points"] if dev >= p["night_flow_high_pct"] else 0)
            factors.append(Factor(name="night_flow_vs_baseline", value=round(dev, 1),
                                  weight=p["night_flow_points"] + p["night_flow_high_points"], contribution=pts,
                                  detail={"row_ts": ev.ts, "baseline_rows": len(base), "baseline_median": round(med, 2)}))
            signal |= pts > 0

    # Work orders not closed (a review category adds nothing, NO-15).
    wos = [w for w in b.work_orders if w.status != "closed" and w.type != "illegal_connection_review"]
    prio = max((p["priority_points"].get(w.priority_hint or "", 0) for w in wos), default=0)
    factors.append(Factor(name="work_order_priority", value=prio, weight=max(p["priority_points"].values()),
                          contribution=prio, detail={"work_orders": [w.wo_id for w in wos]}))
    sla_hit = [w.wo_id for w in wos if w.sla_hours_remaining is not None and w.sla_hours_remaining <= p["sla_max_hours"]]
    sla_pts = p["sla_points"] if sla_hit else 0
    factors.append(Factor(name="sla_at_or_below_48h", value=len(sla_hit), weight=p["sla_points"], contribution=sla_pts,
                          detail={"work_orders": sla_hit}))
    old = [w.wo_id for w in wos if (eval_t - parse_ts(w.opened_at)).days >= p["long_open_days"]]
    old_pts = p["long_open_points"] if old else 0
    factors.append(Factor(name="work_order_open_7d", value=len(old), weight=p["long_open_points"], contribution=old_pts,
                          detail={"work_orders": old}))
    signal |= bool(prio or sla_pts or old_pts)

    # Critical sites in the DMA: the larger value counts.
    site_pts = max((p["site_points"].get(s.site_type, 0) for s in b.critical_sites), default=0)
    factors.append(Factor(name="critical_site", value=site_pts, weight=max(p["site_points"].values()),
                          contribution=site_pts, detail={"sites": [s.site_id for s in b.critical_sites]}))

    # Reports in the last 6 h, explicit duplicates removed, located by hint or exact alias only.
    recent = [r for r in reports
              if 0 <= hours_between(eval_t, parse_ts(r.ts)) <= p["reports_window_h"]
              and not r.duplicate_of and _located_exactly(r, ctx.dma_id, gazetteer)]
    rep_pts = p["reports_points"] if len(recent) >= p["reports_min"] else 0
    factors.append(Factor(name="reports_6h", value=len(recent), weight=p["reports_points"], contribution=rep_pts,
                          detail={"report_ids": [r.report_id for r in recent]}))
    signal |= rep_pts > 0

    score = float(min(p["max_score"], sum(x.contribution for x in factors)))

    gaps = list(ROLE_ORDER)
    trace = [TraceEntry(rule="fallback_ranker", effect=f"rules only; confidence cap {f['caps']['fallback']}; review_required",
                        values={"ranker_reason": reason})]
    dr = data_rules(ctx, gaps, f["caps"], f["late_after_hours"])
    trace.extend(dr["trace"])
    conf = f["caps"]["fallback"]
    for _, cap in dr["caps"]:
        conf = min(conf, cap)
    deg = dr["degraded"]
    review = ["fallback ranker in use", *dr["review"]]
    if conf < f["review_below"]:
        review.insert(0, "confidence below 0.50")
    alternatives = [Alternative(hypothesis=h, status="cannot_assess") for h in
                    ("physical_loss", "billing_cycle_data_artifact", "demand_surge_heat", "duplicated_or_viral_reports")]
    alternatives.append(Alternative(hypothesis="sensor_or_data_fault",
                                    status="supported" if deg["degraded"] else "cannot_assess",
                                    evidence_fields=["freshness", "frozen"]))
    return {
        "dma_id": ctx.dma_id, "ranker": "fallback", "ranker_reason": reason,
        "priority_score": score, "factors": [x.model_dump() for x in factors],
        "roles": {n: RoleSummary(status="unavailable").model_dump() for n in ROLE_ORDER},
        "patterns": [], "conflicts": [], "gaps": gaps, "policy_trace": [x.model_dump() for x in trace],
        "confidence": round(conf, 3), "confidence_band": band_of(conf, f["bands"]),
        "review_required": True, "review_reasons": review,
        "degraded": deg["degraded"], "freshness": freshness(ctx),
        "frozen": {"is_frozen": deg["degraded"], "frozen_at": deg["frozen_at"],
                   "changes_since_freeze": ctx.changes_since_freeze if deg["degraded"] else []},
        "next_step": "verify" if signal else None, "alternatives": [x.model_dump() for x in alternatives],
        "human_decisions": list(HUMAN_DECISIONS), "caveats": [BANNER, *dr["caveats"]],
        "impact": impact_block(ctx, None), "agreement": False, "evaluation_time": b.evaluation_time,
        "_sort": {"impact": None, "sla": most_urgent_sla(b)},
    }


def error_record(ctx: DmaContext) -> dict[str, Any]:
    """Fusion and the fallback rules both raised for this DMA: ranked last, never dropped."""
    return {
        "dma_id": ctx.dma_id, "ranker": "error", "ranker_reason": "could_not_be_assessed",
        "priority_score": 0.0, "factors": [], "roles": {n: RoleSummary(status="unavailable").model_dump() for n in ROLE_ORDER},
        "patterns": [], "conflicts": [], "gaps": list(ROLE_ORDER),
        "policy_trace": [TraceEntry(rule="fusion_error", effect="could not be assessed; ranked last").model_dump()],
        "confidence": 0.0, "confidence_band": "low", "review_required": True,
        "review_reasons": ["could not be assessed"], "degraded": False,
        "freshness": {"metrics": {"status": "none"}, "pressure": {"status": "none"}},
        "frozen": {"is_frozen": False, "frozen_at": None, "changes_since_freeze": []},
        "next_step": None, "alternatives": [Alternative(hypothesis=h, status="cannot_assess").model_dump()
                                            for h in ("physical_loss", "billing_cycle_data_artifact", "demand_surge_heat",
                                                      "duplicated_or_viral_reports", "sensor_or_data_fault")],
        "human_decisions": list(HUMAN_DECISIONS), "caveats": ["could not be assessed"],
        "impact": {"nrw_band_kl_day": None, "critical_sites": [], "population_est": ctx.population_est},
        "agreement": False, "evaluation_time": ctx.bundle.evaluation_time,
        "_sort": {"impact": None, "sla": None, "error": True},
    }
