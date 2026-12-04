"""Template explanations rendered only from the fusion record (ADR 0009, NO-09, AI-09).

No LLM and no invented reading: every number comes from a stored field of the record; a line
whose field is missing says so instead of guessing. System wording keeps to "suspected loss",
"needs verification" and "unusual pattern" (GRD-02); the wording lint test scans this module.
"""
from __future__ import annotations

from typing import Any

PATTERN_LABELS = {
    "night_flow_uplift": "Night-flow uplift",
    "report_cluster": "Report cluster",
    "pressure_event": "Pressure event",
    "long_open_work_order": "Long-open work order",
    "billing_artifact": "Billing-cycle data artifact",
    "demand_surge": "Demand surge (heat)",
}
NEXT_STEP_TEXT = {
    "verify": "Verify",
    "acoustic_survey": "Acoustic crew – verify before excavation",
    "dma_review": "DMA review",
}
NO_STEP_TEXT = {"fusion": "No investigation recommended", "fallback": "Not assessed – model service unavailable",
                "error": "Not assessed – could not be assessed"}
HYPOTHESIS_TEXT = {
    "physical_loss": "Physical loss (suspected loss)",
    "billing_cycle_data_artifact": "Billing-cycle data artifact",
    "demand_surge_heat": "Demand surge (heat)",
    "duplicated_or_viral_reports": "Duplicated / viral reports",
    "sensor_or_data_fault": "Sensor or data fault",
}
STATUS_TEXT = {"supported": "supported", "not_supported": "not supported", "cannot_assess": "cannot assess"}
REVIEW_LABEL = "Needs human review"
ROLE_TEXT = {"temporal": "Temporal", "hydraulic": "Hydraulic", "citizen": "Citizen", "impact": "Impact"}
RULE_TEXT = {
    "role_unavailable": "Role unavailable",
    "degraded_feed": "Degraded feed",
    "missing_or_late_data": "Missing or late data",
    "billing_artifact": "Billing-cycle data artifact",
    "report_vs_scada_conflict": "Reports vs flat metrics (conflict)",
    "demand_surge": "Demand surge (heat)",
    "agreement": "Signals agree",
    "fallback_ranker": "Fallback ranker",
    "fusion_error": "Could not be assessed",
}


def next_step_text(record: dict[str, Any]) -> str:
    step = record.get("next_step")
    return NEXT_STEP_TEXT[step] if step else NO_STEP_TEXT.get(record.get("ranker", "fusion"), NO_STEP_TEXT["fusion"])


def pattern_labels(record: dict[str, Any]) -> list[str]:
    seen: list[str] = []
    for p in record.get("patterns", []):
        label = PATTERN_LABELS.get(p["type"], p["type"])
        if label not in seen:
            seen.append(label)
    return seen


def _pattern(record: dict[str, Any], ptype: str) -> dict[str, Any] | None:
    return next((p["evidence"] for p in record.get("patterns", []) if p["type"] == ptype), None)


def _fmt(value: float | None, digits: int = 1) -> str:
    if value is None:
        return "n/a"
    text = f"{value:.{digits}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def evidence_parts(record: dict[str, Any]) -> list[str]:
    parts: list[str] = []
    t = record["roles"].get("temporal", {})
    td = t.get("details", {})
    if t.get("status") == "ok" and not td.get("insufficient_baseline") and td.get("deviation_pct") is not None:
        mix = td.get("baseline_mix", {})
        mix_text = " + ".join(f"{mix[k]} {k}" for k in ("generated", "starter", "scenario") if mix.get(k))
        parts.append(f"night flow {td['deviation_pct']:+.0f}% vs 28d baseline ({mix_text} days)")
    elif t.get("status") == "ok" and td.get("insufficient_baseline"):
        parts.append("insufficient baseline for night flow")
    if (b := _pattern(record, "billing_artifact")) is not None:
        parts.append(f"billing batch: metered {_fmt(b.get('metered_consumption_kl'))} kL vs inflow "
                     f"{_fmt(b.get('inflow_kl'))} kL (apparent loss {_fmt(b.get('apparent_loss_kl'))} kL)")
    if (s := _pattern(record, "demand_surge")) is not None:
        parts.append(f"metered {s['metered_change_pct']:+.1f}% and inflow {s['inflow_change_pct']:+.1f}% day over day, "
                     f"night flow {s['night_flow_change_pct']:+.1f}%")
    c = record["roles"].get("citizen", {})
    cd = c.get("details", {})
    if c.get("status") == "ok" and cd.get("raw_supply_count_6h"):
        parts.append(f"{cd['distinct_count']} distinct of {cd['raw_supply_count_6h']} supply reports in 6h")
    if (w := _pattern(record, "long_open_work_order")) is not None:
        parts.append(f"{w['wo_id']} open {w['age_days']}d")
    if (pe := _pattern(record, "pressure_event")) is not None:
        parts.append(f"pressure event {pe['event_id']} ({pe['severity']}, {pe['state']})")
    if record.get("ranker") == "fallback":
        for f in record.get("factors", []):
            if f["contribution"]:
                parts.append(f"{f['name'].replace('_', ' ')}: {_fmt(f['contribution'], 0)} points")
    return parts


def impact_text(record: dict[str, Any]) -> str:
    imp = record.get("impact", {})
    parts = []
    band = imp.get("nrw_band_kl_day")
    if band:
        parts.append(f"NRW band {_fmt(band['low'])}-{_fmt(band['high'])} kL/day (estimate)")
    sites = sorted(imp.get("critical_sites", []), key=lambda s: s["distance_m"])
    if sites:
        parts.append("; ".join(f"{s['site_type']} within {int(s['distance_m'])} m" for s in sites))
    else:
        parts.append("no critical site recorded in the DMA")
    if imp.get("population_est"):
        parts.append(f"population {imp['population_est']}")
    return "; ".join(parts)


def evidence_card(record: dict[str, Any]) -> dict[str, str]:
    """The six lines of the reference card (CLAUDE.md section 9), from the record only."""
    labels = pattern_labels(record)
    evidence = evidence_parts(record)
    return {
        "rank": f"PRIORITY CASE: {record['dma_id']} | Rank #{record['rank']}",
        "pattern": " + ".join(labels) if labels else "No unusual pattern recorded",
        "evidence": "; ".join(evidence) if evidence else "No evidence fields recorded",
        "impact": impact_text(record),
        "next_step": next_step_text(record),
        "caveat": "; ".join(record.get("caveats", [])) or "None recorded",
    }


def confidence_text(record: dict[str, Any]) -> str:
    text = f"Confidence {record['confidence']:.2f} ({record['confidence_band']})"
    if record.get("review_required"):
        text += f" – {REVIEW_LABEL}: {', '.join(record.get('review_reasons', []))}"
    return text


def crew_text(record: dict[str, Any]) -> str:
    crew = record.get("crew") or {}
    if crew.get("feasible") and crew.get("slot"):
        return f"{crew['crew_id']}, slot {crew['slot']} of {crew['slots_total']} – coordinator decides"
    if crew.get("feasible"):
        return f"{crew['crew_id']} – {crew.get('reason')}"
    return crew.get("reason") or "no crew plan"


def factor_line(record: dict[str, Any], name: str) -> str:
    """Sub-factors shown on the queue row for one role (FN-03)."""
    f = next((x for x in record.get("factors", []) if x["name"] == name), None)
    if f is None:
        return ""
    d = f.get("detail", {})
    if d.get("status") == "unavailable":
        return "unavailable – counts as 0"
    if name == "temporal":
        dev = d.get("deviation_pct")
        return (f"night flow {dev:+.1f}% vs baseline" if dev is not None else "insufficient baseline") + \
               ("; apparent loss widened" if d.get("loss_widened") else "")
    if name == "hydraulic":
        return f"pressure component {_fmt(d.get('pressure_component'), 2)}; work-order component " \
               f"{_fmt(d.get('work_order_component'), 2)}; feed {d.get('feed_status')}"
    if name == "citizen":
        return f"{d.get('distinct_count', 0)} distinct of {d.get('raw_supply_count_6h', 0)} reports; " \
               f"social share {_fmt(d.get('social_share'), 2)}"
    crit = d.get("criteria") or {}
    return "; ".join(f"{k.replace('_', ' ')} {_fmt(v, 2)}" for k, v in crit.items())
