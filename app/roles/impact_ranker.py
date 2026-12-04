"""Impact ranker role.

Answers: if we fix this DMA, how much does it matter?

A leak that loses 300 kl a night in an empty industrial zone and one that
loses 300 kl a night across a hospital and two schools are not the same
problem. This role weighs the CONSEQUENCE of a loss:

  * how much water is being lost (the volume itself)
  * who is exposed -- population, critical sites (hospital > school >
    clinic), and which site types matter
  * how long the DMA has been losing water (duration)
  * the existing work-order load -- a DMA already covered is lower priority

The role does NOT decide priority on its own. It produces an impact
weight and the evidence behind it; the fusion layer combines it with the
fault likelihood from the other roles.
"""

from __future__ import annotations

from ..models import Evidence, RoleSignal, clamp
from .. import storage

# How exposed a site type is. A hospital outage is a life-safety matter;
# a clinic is serious; a school affects many people but is not critical.
SITE_TYPE_WEIGHT = {
    "hospital": 1.00,
    "clinic": 0.70,
    "school": 0.55,
    "other": 0.30,
}

# Normalisation constants, so the weights are comparable across DMAs.
LOSS_REFERENCE_KL = 300.0     # a "serious" loss for one DMA per day
POP_REFERENCE = 60000          # the largest DMA in the pack
DURATION_REFERENCE_DAYS = 14.0


def analyse(dma_id: str, master: dict | None = None) -> RoleSignal:
    """Produce the impact signal for one DMA."""
    if master is None:
        master = storage.query_one(
            "SELECT * FROM dma_master WHERE dma_id = ?", (dma_id,)
        )

    sites = storage.query(
        "SELECT * FROM critical_sites WHERE dma_id = ? ORDER BY site_id",
        (dma_id,),
    )
    work_orders = storage.query(
        "SELECT * FROM work_orders WHERE dma_id = ? ORDER BY opened_at",
        (dma_id,),
    )

    metrics = storage.query(
        "SELECT * FROM dma_metrics WHERE dma_id = ? ORDER BY ts", (dma_id,)
    )
    latest = metrics[-1] if metrics else None

    # -- how much water is being lost ---------------------------------------
    loss_kl = 0.0
    if latest and latest.get("inflow_kl") is not None and \
            latest.get("metered_consumption_kl") is not None:
        loss_kl = float(latest["inflow_kl"]) - float(latest["metered_consumption_kl"])
    loss_kl = max(0.0, loss_kl)
    loss_component = clamp(loss_kl / LOSS_REFERENCE_KL, 0.0, 1.0)

    # -- who is exposed ------------------------------------------------------
    exposure = 0.0
    site_breakdown: dict[str, int] = {}
    for site in sites:
        w = SITE_TYPE_WEIGHT.get((site.get("site_type") or "other").lower(), 0.30)
        exposure += w
        st = site.get("site_type") or "other"
        site_breakdown[st] = site_breakdown.get(st, 0) + 1
    # Normalise: three critical sites is the practical maximum here.
    exposure_component = clamp(exposure / 2.5, 0.0, 1.0)

    population = int(master.get("population_est") or 0) if master else 0
    population_component = clamp(population / POP_REFERENCE, 0.0, 1.0)

    # -- how long has it been going on ---------------------------------------
    duration_days = 0.0
    if latest and latest.get("ts"):
        from ..models import days_between, parse_ts

        # Count the metric rows that already show a loss above the
        # nominal noise, i.e. how many days the condition has persisted.
        duration_days = float(
            len(
                [
                    r
                    for r in metrics
                    if r.get("inflow_kl") is not None
                    and r.get("metered_consumption_kl") is not None
                    and float(r["inflow_kl"]) - float(r["metered_consumption_kl"]) > 0
                ]
            )
        )
    duration_component = clamp(duration_days / DURATION_REFERENCE_DAYS, 0.0, 1.0)

    # -- existing work-order load --------------------------------------------
    open_wos = [
        w for w in work_orders
        if (w.get("status") or "").lower() in ("open", "assigned", "in_progress")
    ]
    # An existing open work order lowers marginal priority: the problem is
    # already being worked, so a new case adds less than it first appears.
    coverage_penalty = clamp(len(open_wos) * 0.20, 0.0, 0.40)

    score = (
        0.35 * loss_component
        + 0.30 * exposure_component
        + 0.20 * population_component
        + 0.15 * duration_component
    )
    score = round(clamp(score - coverage_penalty, 0.0, 1.0), 3)

    # -- confidence -----------------------------------------------------------
    # Impact is the most certain role: the population and the site list are
    # facts in the master data, not inferences.
    confidence = 0.55
    if master:
        confidence += 0.15
    if sites:
        confidence += 0.10
    if metrics:
        confidence += 0.10
    confidence = round(clamp(confidence, 0.0, 0.95), 3)

    # -- patterns -------------------------------------------------------------
    patterns: list[str] = []
    if any((s.get("site_type") or "").lower() == "hospital" for s in sites):
        patterns.append("hospital_exposed")
    if any((s.get("site_type") or "").lower() == "school" for s in sites):
        patterns.append("school_exposed")
    if any((s.get("site_type") or "").lower() == "clinic" for s in sites):
        patterns.append("clinic_exposed")
    if loss_component > 0.5:
        patterns.append("high_volume_loss")
    if open_wos:
        patterns.append("already_has_open_work_order")
    if population_component > 0.7:
        patterns.append("large_population")

    # -- evidence ---------------------------------------------------------------
    evidence = [
        Evidence(
            key="daily_loss",
            label="Loss per day (kl)",
            value=round(loss_kl, 1),
            detail=(
                f"latest inflow {latest.get('inflow_kl') if latest else 'n/a'} - "
                f"consumption {latest.get('metered_consumption_kl') if latest else 'n/a'}"
            ),
            source="dma_metrics",
        ),
        Evidence(
            key="exposed_sites",
            label="Critical sites",
            value=len(sites),
            detail=(
                ", ".join(f"{k}={v}" for k, v in sorted(site_breakdown.items()))
                or "none in this DMA"
            ),
            source="critical_sites",
        ),
        Evidence(
            key="population",
            label="Population served",
            value=population,
            detail=(
                f"zone {master.get('zone_code') if master else 'n/a'}, "
                f"{master.get('pipe_km_est') if master else 'n/a'} km of pipe"
            ),
            source="dma_master",
        ),
        Evidence(
            key="duration",
            label="Days showing a loss",
            value=int(duration_days),
            detail=f"{len(open_wos)} open work order(s) already on this DMA",
            source="dma_metrics",
        ),
    ]

    notes: list[str] = []
    if open_wos:
        notes.append(
            "already covered by "
            + ", ".join(f"{w['wo_id']} ({w.get('status')})" for w in open_wos)
            + "; priority reduced accordingly"
        )
    if not sites:
        notes.append("no critical sites registered in this DMA")

    return RoleSignal(
        role="impact_ranker",
        dma_id=dma_id,
        score=score,
        confidence=confidence,
        patterns=patterns,
        evidence=evidence,
        metrics={
            "loss_kl": round(loss_kl, 1),
            "loss_component": round(loss_component, 3),
            "exposure_component": round(exposure_component, 3),
            "population_component": round(population_component, 3),
            "duration_days": int(duration_days),
            "open_work_orders": len(open_wos),
            "site_types": site_breakdown,
        },
        degraded=False,
        degrade_reason="",
        notes="; ".join(notes),
    )
