"""Temporal / NRW anomaly role (doc/04 section 3).

Per-DMA baseline (median of the 28 most recent earlier daily rows whose flags are exactly `ok`),
night-flow deviation, one-sided CUSUM drift, apparent-loss widening, flat-metrics test, and the
billing-artifact and demand-surge signatures. Change is measured against the DMA's own baseline
(CNV-04). Intraday rows are point-in-time checks, never added to the daily series (RDM-03).
"""
from __future__ import annotations

from typing import Any

from nrw.contracts.role_io import DmaBundle, Pattern, RoleOutput, ScoreRequest
from nrw.intelligence.series import apparent_loss, demand_surge, pct_change, safe_median, ts


def _baseline_mix(rows) -> dict[str, int]:
    mix: dict[str, int] = {}
    for r in rows:
        key = "generated" if r.row_origin.startswith("generated") else ("starter" if r.row_origin == "starter" else "scenario")
        mix[key] = mix.get(key, 0) + 1
    return mix


def _mix_text(mix: dict[str, int]) -> str:
    parts = [f"{mix[k]} {k} days" for k in ("generated", "starter", "scenario") if mix.get(k)]
    return " + ".join(parts) if parts else "no days"


def score_dma(bundle: DmaBundle, p: dict[str, Any], max_conf: float) -> RoleOutput:
    eval_t = ts(bundle.evaluation_time)
    daily = sorted((r for r in bundle.daily_rows if ts(r.ts) <= eval_t), key=lambda r: r.ts)
    intraday = sorted((r for r in bundle.intraday_rows if ts(r.ts) <= eval_t), key=lambda r: r.ts)
    assumptions: list[str] = []
    patterns: list[Pattern] = []
    if not daily:
        return RoleOutput(status="ok", score=0.0, confidence=min(max_conf, p["insufficient_confidence_cap"]),
                          assumptions=["no daily metric rows: insufficient baseline"],
                          details={"insufficient_baseline": True, "flat": False})

    evaluated = daily[-1]
    previous = daily[-2] if len(daily) >= 2 else None
    earlier = daily[:-1]
    excluded = [r.ts for r in earlier[-p["baseline_rows"]:] if r.data_quality_flags != ["ok"]]
    usable = [r for r in earlier if r.data_quality_flags == ["ok"]][-p["baseline_rows"]:]
    mix = _baseline_mix(usable)
    eval_flags = set(evaluated.data_quality_flags)
    if bundle.flags_effective_at and ts(bundle.flags_effective_at) > ts(evaluated.ts) \
            and ts(bundle.flags_effective_at) <= eval_t:
        eval_flags |= set(bundle.effective_flags)  # a flag overlay applies to the latest values
    is_billing = "billing_batch" in eval_flags
    eval_loss = apparent_loss(evaluated)

    # Signatures that need no baseline.
    if is_billing and eval_loss is not None and eval_loss < 0:
        patterns.append(Pattern(type="billing_artifact", evidence={
            "row_ts": evaluated.ts, "flag": "billing_batch", "metered_consumption_kl": evaluated.metered_consumption_kl,
            "inflow_kl": evaluated.inflow_kl, "apparent_loss_kl": round(eval_loss, 1)}))
    surge = demand_surge(evaluated, previous, p)
    if surge:
        patterns.append(Pattern(type="demand_surge", evidence=surge))

    details: dict[str, Any] = {
        "evaluated_ts": evaluated.ts, "evaluated_row_origin": evaluated.row_origin,
        "night_flow_kl_h": evaluated.night_flow_kl_h, "apparent_loss_kl": None if eval_loss is None else round(eval_loss, 1),
        "baseline_rows": len(usable), "baseline_mix": mix, "baseline_mix_text": _mix_text(mix),
        "excluded_rows": excluded, "billing_row": is_billing,
    }
    if intraday and ts(intraday[-1].ts) > ts(evaluated.ts):
        latest = intraday[-1]
        details["latest_intraday"] = {"ts": latest.ts, "night_flow_kl_h": latest.night_flow_kl_h,
                                      "apparent_loss_kl": apparent_loss(latest),
                                      "label": f"point-in-time check at {latest.ts}"}
    else:
        latest = evaluated

    if len(usable) < p["min_baseline_rows"]:
        assumptions.append("insufficient baseline")
        details.update({"insufficient_baseline": True, "flat": False})
        conf = min(max_conf, p["insufficient_confidence_cap"])
        return RoleOutput(status="ok", score=0.0, confidence=round(conf, 3), patterns=patterns,
                          assumptions=assumptions, details=details)

    med_night = safe_median([r.night_flow_kl_h for r in usable])
    med_loss = safe_median([apparent_loss(r) for r in usable])
    med_inflow = safe_median([r.inflow_kl for r in usable])
    deviation = pct_change(evaluated.night_flow_kl_h, med_night)
    deviation = 0.0 if deviation is None else deviation

    # One-sided CUSUM over the last 7 daily rows (evaluated row included).
    k = med_night * p["cusum_slack_pct"] / 100.0
    s = 0.0
    for r in daily[-p["cusum_window"]:]:
        if r.night_flow_kl_h is not None:
            s = max(0.0, s + (r.night_flow_kl_h - med_night - k))
    cusum_alarm = s > med_night * p["cusum_alarm_pct"] / 100.0 and deviation >= p["cusum_min_day_pct"]

    def widened(loss: float | None) -> bool:
        if loss is None or med_loss is None:
            return False
        return loss > med_loss + max(p["loss_widened_min_kl"], med_loss)

    loss_widened = False if is_billing else widened(eval_loss)   # billing row: loss term dropped
    latest_dev = pct_change(latest.night_flow_kl_h, med_night)
    latest_loss = apparent_loss(latest)
    flat = (latest_dev is not None and abs(latest_dev) <= p["flat_pct"]
            and not ("billing_batch" not in latest.data_quality_flags and widened(latest_loss)))

    uplift = deviation >= p["uplift_pct"] or cusum_alarm
    band = None
    if uplift:
        estimates = []
        if not is_billing and eval_loss is not None and med_loss is not None:
            estimates.append(eval_loss - med_loss)
        if evaluated.night_flow_kl_h is not None:
            estimates.append((evaluated.night_flow_kl_h - med_night) * 24.0)
        if estimates:
            band = {"low": round(max(0.0, min(estimates)), 1), "high": round(max(0.0, max(estimates)), 1)}
        days_rising = 0
        for a, b in zip(reversed(daily[:-1]), reversed(daily)):
            if a.night_flow_kl_h is not None and b.night_flow_kl_h is not None and b.night_flow_kl_h > a.night_flow_kl_h:
                days_rising += 1
            else:
                break
        patterns.insert(0, Pattern(type="night_flow_uplift", evidence={
            "row_ts": evaluated.ts, "night_flow_kl_h": evaluated.night_flow_kl_h,
            "baseline_median_night_flow_kl_h": round(med_night, 2),
            "deviation_vs_28d_baseline_pct": round(deviation, 1), "cusum_alarm": cusum_alarm,
            "days_rising": days_rising,
            "apparent_loss_change_kl": None if (is_billing or eval_loss is None or med_loss is None) else round(eval_loss - med_loss, 1),
            "baseline_mix": f"28-day baseline: {_mix_text(mix)}", "excluded_rows": excluded}))

    score = min(1.0, max(0.0, deviation) / p["uplift_full_pct"])
    if cusum_alarm:
        score += p["cusum_bonus"]
    if loss_widened:
        score += p["loss_widened_bonus"]
    score = min(1.0, score)

    generated_share = mix.get("generated", 0) / len(usable) if usable else 1.0
    conf = 0.9 * (1 - p["generated_share_penalty"] * generated_share)
    if eval_flags & {"estimated", "interpolated"}:
        conf *= p["mult_estimated"]
        assumptions.append("evaluated row flagged estimated or interpolated")
    if "stale" in eval_flags:
        conf *= p["mult_stale"]
        assumptions.append("evaluated row flagged stale")
    if evaluated.inflow_kl is None:
        conf *= p["mult_missing_inflow"]
        assumptions.append("inflow_kl missing on the evaluated row")
    if (eval_t - ts(evaluated.ts)).total_seconds() > p["late_after_hours"] * 3600:
        conf *= p["mult_late"]
        assumptions.append("newest daily row is more than one day older than the evaluation time")

    details.update({
        "insufficient_baseline": False, "deviation_pct": round(deviation, 2), "cusum_sum": round(s, 3),
        "cusum_alarm": cusum_alarm, "loss_widened": loss_widened, "flat": flat,
        "latest_deviation_pct": None if latest_dev is None else round(latest_dev, 2),
        "baseline_median_night_flow_kl_h": round(med_night, 3),
        "baseline_median_loss_kl": None if med_loss is None else round(med_loss, 3),
        "baseline_median_inflow_kl": None if med_inflow is None else round(med_inflow, 3),
        "nrw_band_kl_day": band, "inflow_missing": evaluated.inflow_kl is None,
        "evaluated_flags": sorted(eval_flags),
    })
    return RoleOutput(status="ok", score=round(score, 4), confidence=round(min(max_conf, conf), 4),
                      patterns=patterns, assumptions=assumptions, details=details)


def score_all(request: ScoreRequest, params: dict[str, Any], prior: dict) -> tuple[dict[str, RoleOutput], dict]:
    p = params["temporal"]
    return {b.dma_id: score_dma(b, p, params["max_confidence"]) for b in request.dmas}, {}
