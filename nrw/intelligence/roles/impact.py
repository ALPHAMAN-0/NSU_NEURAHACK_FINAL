"""Impact role (doc/04 section 6): a transparent multi-criteria score with fixed weights (ADR 0008).

Criteria: critical sites near the DMA centroid, population, estimated loss volume (from the
Temporal NRW band) and SLA urgency of the most urgent open work order. No patterns. Every
default used in place of a missing input is listed in `assumptions`.
"""
from __future__ import annotations

from typing import Any

from nrw.contracts.role_io import DmaBundle, RoleOutput, ScoreRequest
from nrw.intelligence.series import haversine_m


def score_dma(bundle: DmaBundle, centroid, population: int | None, max_pop: int, temporal_out,
              p: dict[str, Any], max_conf: float) -> RoleOutput:
    assumptions: list[str] = []
    sites = []
    best_site = 0.0
    for site in bundle.critical_sites:
        dist = haversine_m(site.lat, site.lon, centroid[0], centroid[1])
        if dist <= p["proximity_near_m"]:
            prox = p["proximity_near"]
        elif dist <= p["proximity_mid_m"]:
            prox = p["proximity_mid"]
        else:
            prox = p["proximity_far"]
        value = p["site_type_weight"].get(site.site_type, p["site_type_weight"]["other"]) * prox
        best_site = max(best_site, value)
        sites.append({"site_id": site.site_id, "site_type": site.site_type, "distance_m": round(dist, 0),
                      "value": round(value, 3)})

    pop_value = (population or 0) / max_pop if max_pop else 0.0
    if population is None:
        assumptions.append("population_est missing: population term 0")

    band, conf = None, p["confidence"]
    if temporal_out is None or temporal_out.status != "ok":
        loss_value = 0.0
        conf *= p["mult_no_band"]
        assumptions.append("NRW band unknown: Temporal role unavailable")
    else:
        band = temporal_out.details.get("nrw_band_kl_day")
        inflow = temporal_out.details.get("baseline_median_inflow_kl")
        if band and inflow:
            midpoint = (band["low"] + band["high"]) / 2
            loss_value = min(1.0, midpoint / (p["loss_reference_share"] * inflow))
        else:
            loss_value = 0.0

    best_sla, chosen = 0.0, None
    for wo in bundle.work_orders:
        if wo.status == "closed" or wo.type == "illegal_connection_review":
            continue  # NO-15: a review category adds nothing to any score
        local: list[str] = []
        if wo.sla_hours_remaining is None:
            sla_term = p["default_sla_term"]
            local.append(f"{wo.wo_id}: sla_hours_remaining missing, SLA term {p['default_sla_term']}")
        else:
            sla_term = 1 - min(1.0, max(0.0, wo.sla_hours_remaining) / p["sla_horizon_h"])
        if wo.priority_hint is None:
            prio = p["default_priority"]
            local.append(f"{wo.wo_id}: priority_hint missing, priority {p['default_priority']}")
        else:
            prio = p["priority_value"][wo.priority_hint]
        value = p["sla_w_time"] * sla_term + p["sla_w_priority"] * prio
        if chosen is None or value > best_sla:
            best_sla, chosen = value, {"wo_id": wo.wo_id, "sla_hours_remaining": wo.sla_hours_remaining,
                                       "priority_hint": wo.priority_hint, "value": round(value, 3),
                                       "assumptions": local}
    if chosen is None:
        assumptions.append("no open work order: sla_urgency 0")
    else:
        assumptions.extend(chosen.pop("assumptions"))
        assumptions.append("SLA as supplied")

    w = p["weights"]
    criteria = {"critical_sites": round(best_site, 4), "population": round(pop_value, 4),
                "loss_volume": round(loss_value, 4), "sla_urgency": round(best_sla, 4)}
    score = sum(w[k] * v for k, v in criteria.items())
    return RoleOutput(status="ok", score=round(min(1.0, score), 4), confidence=round(min(max_conf, conf), 4),
                      patterns=[], assumptions=assumptions,
                      details={"criteria": criteria, "weights": w, "critical_sites": sites,
                               "population_est": population, "nrw_band_kl_day": band,
                               "most_urgent_work_order": chosen})


def score_all(request: ScoreRequest, params: dict[str, Any], prior: dict) -> tuple[dict[str, RoleOutput], dict]:
    p = params["impact"]
    master = {d.dma_id: d for d in request.shared.dma_master}
    max_pop = max((d.population_est or 0) for d in request.shared.dma_master) if master else 0
    temporal = prior.get("temporal", {})
    out = {}
    for b in request.dmas:
        d = master[b.dma_id]
        out[b.dma_id] = score_dma(b, (d.centroid_lat, d.centroid_lon), d.population_est, max_pop,
                                  temporal.get(b.dma_id), p, params["max_confidence"])
    return out, {}
