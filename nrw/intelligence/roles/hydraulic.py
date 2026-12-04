"""Hydraulic / stress role (doc/04 section 4).

Score = 0.6 x pressure component + 0.4 x work-order component, with fixed documented weights
(ADR 0008). The pressure drop is weaker evidence when the same day shows a demand surge
(pressure vs demand). Confidence comes from the effective feed status as supplied.
"""
from __future__ import annotations

import math
from typing import Any

from nrw.contracts.role_io import DmaBundle, Pattern, RoleOutput, ScoreRequest
from nrw.intelligence.series import demand_surge, ts

TYPE_LABELS = {
    "suspected_leak": "Suspected leak",
    "pressure_survey": "Pressure survey",
    "meter_audit": "Meter audit",
    "illegal_connection_review": "Connection review – needs verification",
}


def _recency(event, eval_t, p) -> tuple[float, str]:
    start = ts(event.ts_start)
    end = ts(event.ts_end) if event.ts_end else None
    rec = p["recency"]
    if end is None or end > eval_t:
        age_h = (eval_t - start).total_seconds() / 3600
        if age_h <= 24:
            return rec["ongoing_within_24h"], "ongoing"
        if age_h <= 72:
            return rec["within_72h"], "ongoing"
        return 0.0, "ongoing"
    ended_h = (eval_t - end).total_seconds() / 3600
    if ended_h < 24:
        return rec["ended_within_24h"], "ended"
    if ended_h <= 72:
        return rec["within_72h"], "ended"
    return 0.0, "ended"


def score_dma(bundle: DmaBundle, p: dict[str, Any], temporal_p: dict[str, Any], max_conf: float) -> RoleOutput:
    eval_t = ts(bundle.evaluation_time)
    daily = sorted((r for r in bundle.daily_rows if ts(r.ts) <= eval_t), key=lambda r: r.ts)
    by_day = {r.ts[:10]: (i, r) for i, r in enumerate(daily)}
    patterns: list[Pattern] = []
    assumptions: list[str] = []

    best_pressure, best_event, events_out = 0.0, None, []
    recent_24h = False
    for ev in bundle.pressure_events:
        if ts(ev.ts_start) > eval_t:
            continue
        recency, state = _recency(ev, eval_t, p)
        surge = False
        hit = by_day.get(ev.ts_start[:10])
        if hit and hit[0] > 0:
            surge = demand_surge(hit[1], daily[hit[0] - 1], temporal_p) is not None
        value = p["severity"][ev.severity] * recency * (p["surge_multiplier"] if surge else 1.0)
        if recency >= p["recency"]["ended_within_24h"]:
            recent_24h = True   # ongoing, or ended within 24 h (used by the conflict rule)
        events_out.append({"event_id": ev.event_id, "severity": ev.severity, "pressure_kpa": ev.pressure_kpa,
                           "ts_start": ev.ts_start, "ts_end": ev.ts_end, "state": state,
                           "recency": recency, "demand_surge_same_day": surge, "component": round(value, 3)})
        if best_event is None or value > best_pressure or (value == best_pressure and recency > best_event["recency"]):
            best_pressure, best_event = value, events_out[-1]
    if best_event is not None and best_event["recency"] > 0:
        patterns.append(Pattern(type="pressure_event", evidence={
            k: best_event[k] for k in ("event_id", "severity", "pressure_kpa", "ts_start", "ts_end", "state",
                                       "demand_surge_same_day")}))

    best_wo, wo_out = 0.0, []
    for wo in bundle.work_orders:
        if wo.status == "closed":
            continue
        age_days = math.floor((eval_t - ts(wo.opened_at)).total_seconds() / 86400)
        weight = p["work_order_type_weight"].get(wo.type, 0.0)
        value = min(1.0, max(0, age_days) / p["work_order_full_age_days"]) * weight
        best_wo = max(best_wo, value)
        wo_out.append({"wo_id": wo.wo_id, "type": wo.type, "age_days": age_days, "component": round(value, 3)})
        if age_days >= p["long_open_days"] and wo.type != "illegal_connection_review":
            patterns.append(Pattern(type="long_open_work_order", evidence={
                "wo_id": wo.wo_id, "age_days": age_days, "type": wo.type, "type_label": TYPE_LABELS.get(wo.type, wo.type),
                "sla_hours_remaining": wo.sla_hours_remaining, "sla_note": "SLA as supplied"}))

    score = p["w_pressure"] * best_pressure + p["w_work_order"] * best_wo
    sensor = bundle.sensor_status
    if sensor is None:
        conf = p["feed_confidence"]["none"]
        assumptions.append("no pressure telemetry")
        feed = "none"
    else:
        conf = p["feed_confidence"][sensor.feed_status]
        feed = sensor.feed_status
    return RoleOutput(status="ok", score=round(min(1.0, score), 4), confidence=round(min(max_conf, conf), 4),
                      patterns=patterns, assumptions=assumptions,
                      details={"pressure_component": round(best_pressure, 4), "work_order_component": round(best_wo, 4),
                               "events": events_out, "work_orders": wo_out, "feed_status": feed,
                               "recent_pressure_event_24h": recent_24h})


def score_all(request: ScoreRequest, params: dict[str, Any], prior: dict) -> tuple[dict[str, RoleOutput], dict]:
    return {b.dma_id: score_dma(b, params["hydraulic"], params["temporal"], params["max_confidence"])
            for b in request.dmas}, {}
