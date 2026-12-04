"""The fusion policy layer (doc/05 sections 2-5, AI-03, AI-04).

Combines the four role outputs for one DMA into one fusion record (without rank, crew plan or
snapshot fields). Rules run in table order and each one that fires writes a `policy_trace` entry
with the stored values it used. Pure: no wall clock, no database, no role code (import rule).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from nrw.common.clock import fmt_both, hours_between, parse_ts
from nrw.common.geo import haversine_m
from nrw.contracts.fusion_record import HUMAN_DECISIONS, Alternative, Factor, PatternRef, RoleSummary, TraceEntry
from nrw.contracts.role_io import DmaBundle, RoleOutput

ROLE_ORDER = ("temporal", "hydraulic", "citizen", "impact")
HYPOTHESIS_LABELS = {
    "physical_loss": "Physical loss (suspected loss)",
    "billing_cycle_data_artifact": "Billing-cycle data artifact",
    "demand_surge_heat": "Demand surge (heat)",
    "duplicated_or_viral_reports": "Duplicated or viral reports",
    "sensor_or_data_fault": "Sensor or data fault",
}
STATUS_ORDER = {"offline": 0, "stale": 1, "live": 2}


@dataclass
class DmaContext:
    """Everything fusion needs besides the role outputs. State is read at `as_of`; the bundle is
    the role input at the DMA's evaluation time (its freeze time when degraded)."""
    dma_id: str
    as_of: str
    bundle: DmaBundle
    state: dict[str, Any]
    centroid: tuple[float, float]
    population_est: int | None
    changes_since_freeze: list[str] = field(default_factory=list)

    @property
    def sensors(self) -> list[dict]:
        return self.state["sensors"]

    @property
    def worst_sensor(self) -> dict | None:
        if not self.sensors:
            return None
        return sorted(self.sensors, key=lambda s: STATUS_ORDER.get(s["feed_status"], 3))[0]


# ------------------------------------------------------------------ shared data rules
def degraded_info(ctx: DmaContext) -> dict[str, Any]:
    return degraded_from_state(ctx.state, ctx.as_of)


def degraded_from_state(state: dict[str, Any], as_of: str) -> dict[str, Any]:
    """degraded_feed condition and the freeze time (ADR 0014). Per DMA only, read at `as_of`."""
    bad = [s for s in state["sensors"] if s["feed_status"] in ("stale", "offline")]
    flag_stale = "stale" in state["flags"]["flags"]
    if not bad and not flag_stale:
        return {"degraded": False, "status": None, "frozen_at": None, "sensor_ids": []}
    status = "offline" if any(s["feed_status"] == "offline" for s in bad) else "stale"
    times = sorted(s["last_live_at"] for s in bad if s["last_live_at"])
    frozen_at = times[0] if times else (state["last_reading_ts"] or as_of)
    return {"degraded": True, "status": status, "frozen_at": frozen_at,
            "sensor_ids": [s["sensor_id"] for s in bad], "flag_stale": flag_stale}


def freshness(ctx: DmaContext) -> dict[str, Any]:
    flags = ctx.state["flags"]
    if ctx.state["newest_daily_ts"] is None:
        metrics_status = "none"
    elif "stale" in flags["flags"]:
        metrics_status = "stale"
    else:
        metrics_status = "live"
    s = ctx.worst_sensor
    return {
        "metrics": {"status": metrics_status, "last_observation_ts": ctx.state["last_reading_ts"],
                    "flags": flags["flags"], "flags_effective_at": flags["effective_at"]},
        "pressure": {"sensor_id": s["sensor_id"] if s else None, "status": s["feed_status"] if s else "none",
                     "last_live_at": s["last_live_at"] if s else None},
    }


def data_rules(ctx: DmaContext, gaps: list[str], caps: dict[str, float], late_after_h: float) -> dict[str, Any]:
    """degraded_feed and missing_or_late_data: used by fusion and by the fallback ranker."""
    out: dict[str, Any] = {"trace": [], "caveats": [], "review": [], "caps": [], "late_reasons": []}
    deg = degraded_info(ctx)
    out["degraded"] = deg
    if deg["degraded"]:
        cap = caps["offline"] if deg["status"] == "offline" else caps["stale"]
        out["caps"].append(("degraded_feed", cap))
        s = ctx.worst_sensor
        values: dict[str, Any] = {"status": deg["status"], "frozen_at": deg["frozen_at"],
                                  "flags": ctx.state["flags"]["flags"], "flags_effective_at": ctx.state["flags"]["effective_at"],
                                  "last_observation_ts": ctx.state["last_reading_ts"]}
        if s and s["feed_status"] != "live":
            values.update({"sensor_id": s["sensor_id"], "last_live_at": s["last_live_at"]})
            if s["last_live_at"]:
                delay = round(hours_between(parse_ts(ctx.as_of), parse_ts(s["last_live_at"])) * 60)
                values["delay_min"] = delay
                out["caveats"].append(
                    f"Pressure feed {s['sensor_id']} {s['feed_status']}: last live {fmt_both(s['last_live_at'])}, "
                    f"{delay} min before the data time {fmt_both(ctx.as_of)}")
            else:
                out["caveats"].append(f"Pressure feed {s['sensor_id']} {s['feed_status']}: no feed timestamp")
        if deg.get("flag_stale"):
            out["caveats"].append(
                f"Metric flags {'|'.join(ctx.state['flags']['flags'])} apply from {fmt_both(ctx.state['flags']['effective_at'])}; "
                f"last reading kept, observed {fmt_both(ctx.state['last_reading_ts'])}")
        out["caveats"].append(f"Rank frozen {fmt_both(deg['frozen_at'])}: score computed from data up to that time")
        out["review"].append("degraded feed")
        out["trace"].append(TraceEntry(rule="degraded_feed",
                                       effect=f"degraded; rank frozen; confidence cap {cap}; review_required",
                                       values=values))

    late: list[str] = []
    if gaps:
        late.append(f"role unavailable: {', '.join(gaps)}")
    if not ctx.sensors:
        late.append("no pressure telemetry")
    flags = set(ctx.state["flags"]["flags"]) | set(ctx.state["newest_daily_flags"])
    if flags & {"estimated", "interpolated"}:
        late.append("evaluated row flagged estimated or interpolated")
    if ctx.state["newest_daily_inflow_missing"]:
        late.append("inflow_kl missing on the evaluated row")
    as_of = parse_ts(ctx.as_of)
    if ctx.state["newest_daily_ts"] is None:
        late.append("no daily metric rows")
    elif hours_between(as_of, parse_ts(ctx.state["newest_daily_ts"])) > late_after_h:
        late.append(f"newest daily row {fmt_both(ctx.state['newest_daily_ts'])} is more than one day older than the data time")
    s = ctx.worst_sensor
    newest_status = max(ctx.sensors, key=lambda x: x["effective_at"]) if ctx.sensors else None
    if newest_status and newest_status["last_live_at"] and \
            hours_between(as_of, parse_ts(newest_status["last_live_at"])) > late_after_h:
        late.append(f"pressure feed last live {fmt_both(newest_status['last_live_at'])}, more than one day before the data time")
    if late:
        out["caps"].append(("missing_or_late_data", caps["missing_or_late_data"]))
        out["caveats"].extend(late)
        out["late_reasons"] = late
        out["trace"].append(TraceEntry(rule="missing_or_late_data",
                                       effect=f"confidence cap {caps['missing_or_late_data']}",
                                       values={"reasons": late, "sensor_status": s["feed_status"] if s else "none",
                                               "newest_daily_ts": ctx.state["newest_daily_ts"]}))
    return out


def impact_block(ctx: DmaContext, band: dict | None) -> dict[str, Any]:
    sites = [{"site_id": s.site_id, "site_type": s.site_type,
              "distance_m": round(haversine_m(s.lat, s.lon, ctx.centroid[0], ctx.centroid[1]))}
             for s in ctx.bundle.critical_sites]
    return {"nrw_band_kl_day": band, "critical_sites": sites, "population_est": ctx.population_est}


def band_of(conf: float, bands: dict[str, float]) -> str:
    if conf >= bands["high"]:
        return "high"
    if conf >= bands["medium"]:
        return "medium"
    return "low"


def most_urgent_sla(bundle: DmaBundle) -> float | None:
    values = [wo.sla_hours_remaining for wo in bundle.work_orders
              if wo.status != "closed" and wo.sla_hours_remaining is not None]
    return min(values) if values else None


def recent_pressure_event(bundle: DmaBundle, hours: float) -> bool:
    """An event that is ongoing or ended within `hours` of the evaluation time."""
    eval_t = parse_ts(bundle.evaluation_time)
    for ev in bundle.pressure_events:
        if parse_ts(ev.ts_start) > eval_t:
            continue
        if ev.ts_end is None or hours_between(eval_t, parse_ts(ev.ts_end)) <= hours:
            return True
    return False


# ------------------------------------------------------------------ fusion for one DMA
def _ptypes(out: RoleOutput | None) -> set[str]:
    return {p.type for p in out.patterns} if out is not None and out.status == "ok" else set()


def _factor_detail(name: str, out: RoleOutput | None) -> dict[str, Any]:
    if out is None or out.status != "ok":
        return {"status": "unavailable"}
    d = out.details
    if name == "temporal":
        return {k: d.get(k) for k in ("deviation_pct", "loss_widened", "cusum_alarm", "baseline_mix_text", "evaluated_ts")}
    if name == "hydraulic":
        return {k: d.get(k) for k in ("pressure_component", "work_order_component", "feed_status")}
    if name == "citizen":
        return {k: d.get(k) for k in ("raw_supply_count_6h", "distinct_count", "weighted_u", "social_share")}
    return {"criteria": d.get("criteria"), "weights": d.get("weights")}


def fuse_dma(ctx: DmaContext, roles: dict[str, RoleOutput], policy: dict[str, Any]) -> dict[str, Any]:
    f = policy["fusion"]
    weights, caps = f["weights"], f["caps"]
    ok = {n: roles.get(n) is not None and roles[n].status == "ok" for n in ROLE_ORDER}
    t, h, c = roles.get("temporal"), roles.get("hydraulic"), roles.get("citizen")
    tp, hp, cp = _ptypes(t), _ptypes(h), _ptypes(c)
    conf_in = {n: (roles[n].confidence if ok[n] else 0.0) for n in ROLE_ORDER}
    trace: list[TraceEntry] = []
    review: list[str] = []
    conflicts: list[str] = []
    gaps = [n for n in ROLE_ORDER if not ok[n]]

    # 1. role_unavailable
    if gaps:
        trace.append(TraceEntry(rule="role_unavailable", effect="term counts as 0, weights not rescaled; review_required",
                                values={"roles": gaps}))
        review.append(f"role unavailable: {', '.join(gaps)}")

    # 2-3. degraded_feed, missing_or_late_data
    dr = data_rules(ctx, gaps, caps, f["late_after_hours"])
    trace.extend(dr["trace"])
    review.extend(dr["review"])
    caveats: list[str] = list(dr["caveats"])
    cap_list: list[tuple[str, float]] = list(dr["caps"])
    degraded = dr["degraded"]["degraded"]

    # 4. billing_artifact
    billing = "billing_artifact" in tp
    if billing:
        conf_in["temporal"] *= f["billing_temporal_confidence_mult"]
        ev = next(p.evidence for p in t.patterns if p.type == "billing_artifact")
        trace.append(TraceEntry(rule="billing_artifact",
                                effect="metered-derived evidence excluded; Temporal confidence x0.5; review_required",
                                values=ev))
        review.append("billing artifact")
        caveats.append("Billing batch: metered consumption above inflow on the evaluated day - "
                       "a data artifact signature, not a suspected loss")

    # 5. report_vs_scada_conflict (AI-05)
    k = f["conflict"]
    raw = c.details.get("raw_supply_count_6h", 0) if ok["citizen"] else 0
    spike = ok["citizen"] and (raw >= k["min_raw_reports"] or "report_cluster" in cp)
    recent_pe = recent_pressure_event(ctx.bundle, k["pressure_recent_h"])
    conflict = (spike and ok["temporal"] and t.score < k["temporal_score_below"] and not degraded
                and bool(t.details.get("flat")) and not recent_pe)
    if conflict:
        conflicts.append("report_vs_scada_conflict")
        hydraulic_before = conf_in["hydraulic"]
        conf_in["hydraulic"] *= k["hydraulic_confidence_mult"]
        cap_list.append(("report_vs_scada_conflict", caps["conflict"]))
        review.append("reports conflict with flat metrics")
        trace.append(TraceEntry(
            rule="report_vs_scada_conflict",
            effect=f"verification-first; Hydraulic confidence x{k['hydraulic_confidence_mult']}; cap {caps['conflict']}; review_required",
            values={"raw_supply_reports_6h": raw, "distinct_reports": c.details.get("distinct_count"),
                    "report_cluster": "report_cluster" in cp, "temporal_score": t.score,
                    "latest_night_flow_deviation_pct": t.details.get("latest_deviation_pct"),
                    "metrics_flat": True, "recent_pressure_event": False,
                    "hydraulic_confidence_reported": round(hydraulic_before, 4),
                    "hydraulic_confidence_used": round(conf_in["hydraulic"], 4),
                    "latest_check": (t.details.get("latest_intraday") or {}).get("label")}))
        caveats.append(f"{raw} supply-complaint reports in 6 h ({c.details.get('distinct_count')} distinct) "
                       "while metrics stay flat: needs verification before any field decision")

    # 6. demand_surge
    surge = "demand_surge" in tp
    uplift = "night_flow_uplift" in tp
    if surge:
        effect = ("multi-cause: demand surge (heat) and night-flow uplift both reported; night-flow evidence stands"
                  if uplift else "not a suspected loss by itself; alternative demand surge (heat) supported")
        trace.append(TraceEntry(rule="demand_surge", effect=effect,
                                values=next(p.evidence for p in t.patterns if p.type == "demand_surge")))
        caveats.append("Demand surge (heat) on the evaluated day" + (" together with a night-flow rise" if uplift else ""))

    # 7. agreement
    a = f["agreement"]
    signals = {"night_flow_uplift": uplift, "hydraulic_score": ok["hydraulic"] and h.score >= a["hydraulic_min"],
               "report_cluster": "report_cluster" in cp}
    other_fired = bool(gaps or degraded or dr["late_reasons"] or billing or conflict or surge)
    agreement = sum(signals.values()) >= a["min_signals"] and not other_fired
    bonus = a["bonus"] if agreement else 0.0
    if agreement:
        trace.append(TraceEntry(rule="agreement", effect=f"confidence +{a['bonus']}",
                                values={k2: v for k2, v in signals.items()}))

    # Confidence: weighted mean, rule adjustments, lowest cap, never above the maximum.
    mean = sum(weights[n] * conf_in[n] for n in ROLE_ORDER)
    conf = mean + bonus
    for _, cap in cap_list:
        conf = min(conf, cap)
    conf = round(min(conf, f["max_confidence"]), 3)
    band = band_of(conf, f["bands"])
    if conf < f["review_below"]:
        review.insert(0, "confidence below 0.50")

    # Score and visible factors (FN-03).
    factors = []
    for n in ROLE_ORDER:
        value = roles[n].score if ok[n] else 0.0
        factors.append(Factor(name=n, value=round(value, 4), weight=weights[n],
                              contribution=round(100 * weights[n] * value, 2), detail=_factor_detail(n, roles.get(n))))
    score = round(sum(x.contribution for x in factors), 2)

    # Next step (CAP-16), in the fixed order of the policy file.
    candidates = set()
    if billing and not uplift:
        candidates.add("dma_review")
    if conflict or (({"report_cluster"} & cp or {"pressure_event", "long_open_work_order"} & hp) and not uplift):
        candidates.add("verify")
    if uplift:
        candidates.add("acoustic_survey")
    next_step = next((s for s in f["next_step_order"] if s in candidates), None)

    alternatives = _alternatives(ok, tp, t, c, cp, conflict, degraded, dr["late_reasons"], bool(ctx.sensors))
    patterns = [PatternRef(type=p.type, role=n, evidence=p.evidence)
                for n in ROLE_ORDER if ok[n] for p in roles[n].patterns]
    band_kl = t.details.get("nrw_band_kl_day") if ok["temporal"] else None
    return {
        "dma_id": ctx.dma_id, "ranker": "fusion", "ranker_reason": None,
        "priority_score": score, "factors": [x.model_dump() for x in factors],
        "roles": {n: RoleSummary(status="ok" if ok[n] else "unavailable",
                                 score=roles[n].score if ok[n] else 0.0,
                                 confidence=roles[n].confidence if ok[n] else 0.0,
                                 patterns=[p.type for p in roles[n].patterns] if ok[n] else [],
                                 assumptions=roles[n].assumptions if ok[n] else [],
                                 details=roles[n].details if ok[n] else {}).model_dump()
                  for n in ROLE_ORDER},
        "patterns": [p.model_dump() for p in patterns], "conflicts": conflicts, "gaps": gaps,
        "policy_trace": [x.model_dump() for x in trace],
        "confidence": conf, "confidence_band": band, "review_required": bool(review), "review_reasons": review,
        "degraded": degraded, "freshness": freshness(ctx), "frozen": _frozen(dr["degraded"], ctx),
        "next_step": next_step, "alternatives": [x.model_dump() for x in alternatives],
        "human_decisions": list(HUMAN_DECISIONS), "caveats": caveats,
        "impact": impact_block(ctx, band_kl), "agreement": agreement,
        "evaluation_time": ctx.bundle.evaluation_time,
        "_sort": {"impact": roles["impact"].score if ok["impact"] else None, "sla": most_urgent_sla(ctx.bundle)},
    }


def _frozen(deg: dict[str, Any], ctx: DmaContext) -> dict[str, Any]:
    if not deg["degraded"]:
        return {"is_frozen": False, "frozen_at": None, "changes_since_freeze": []}
    return {"is_frozen": True, "frozen_at": deg["frozen_at"], "changes_since_freeze": ctx.changes_since_freeze}


def _alternatives(ok, tp, t, c, cp, conflict, degraded, late, has_sensor) -> list[Alternative]:
    def status(cond: bool, assess: bool) -> str:
        if not assess:
            return "cannot_assess"
        return "supported" if cond else "not_supported"

    temporal_ok = ok["temporal"] and not t.details.get("insufficient_baseline", False)
    dup = ok["citizen"] and (conflict or c.details.get("raw_supply_count_6h", 0) > c.details.get("distinct_count", 0))
    data_fault = degraded or any(not r.startswith("role unavailable") and r != "no pressure telemetry" for r in late)
    return [
        Alternative(hypothesis="physical_loss", status=status("night_flow_uplift" in tp, temporal_ok),
                    evidence_fields=["roles.temporal.details.deviation_pct", "roles.temporal.details.loss_widened"]),
        Alternative(hypothesis="billing_cycle_data_artifact", status=status("billing_artifact" in tp, ok["temporal"]),
                    evidence_fields=["patterns.billing_artifact", "roles.temporal.details.billing_row"]),
        Alternative(hypothesis="demand_surge_heat", status=status("demand_surge" in tp, ok["temporal"]),
                    evidence_fields=["patterns.demand_surge"]),
        Alternative(hypothesis="duplicated_or_viral_reports", status=status(bool(dup), ok["citizen"]),
                    evidence_fields=["roles.citizen.details.raw_supply_count_6h", "roles.citizen.details.distinct_count",
                                     "roles.citizen.details.social_share", "conflicts"]),
        Alternative(hypothesis="sensor_or_data_fault",
                    status=status(data_fault, data_fault or has_sensor),
                    evidence_fields=["freshness", "frozen", "caveats"]),
    ]
