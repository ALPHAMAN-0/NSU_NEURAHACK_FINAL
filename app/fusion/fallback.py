"""Rules-only fallback ranker.

When the intelligent path cannot run -- a role raises, the model files are
missing, a dependency is broken -- the platform must still produce a
usable operator queue. That is what this module is.

It uses NO learning and NO statistical machinery: just transparent
threshold rules over the raw tables. The point is not that it is as good as
fusion; the point is that it is never silent. The fallback assessment is
labelled as such, carries its own (lower) confidence, and says in the
evidence that it was produced by the fallback path.
"""

from __future__ import annotations

from .. import config, storage
from ..models import Evidence, FusedAssessment, clamp

# Thresholds, chosen to be explainable in one sentence each.
HIGH_LOSS_KL = 150.0        # a daily loss worth a night crew
RISING_LOSS_KL = 40.0       # a day-on-day increase worth investigating
NIGHT_FLOW_RATIO = 1.10     # night flow 10% above its own baseline


def fallback_rank() -> list[FusedAssessment]:
    """Rank every DMA using plain threshold rules."""
    dmas = storage.query("SELECT * FROM dma_master ORDER BY dma_id")
    out: list[FusedAssessment] = []

    for master in dmas:
        dma_id = master["dma_id"]
        metrics = storage.query(
            "SELECT * FROM dma_metrics WHERE dma_id = ? ORDER BY ts", (dma_id,)
        )
        reports = storage.query(
            "SELECT * FROM citizen_reports WHERE dma_id_hint = ?", (dma_id,)
        )
        events = storage.query(
            "SELECT * FROM pressure_events WHERE dma_id = ?", (dma_id,)
        )
        sites = storage.query(
            "SELECT * FROM critical_sites WHERE dma_id = ?", (dma_id,)
        )
        wos = storage.query(
            "SELECT * FROM work_orders WHERE dma_id = ?", (dma_id,)
        )

        rules: list[str] = []
        score = 0.0

        latest = metrics[-1] if metrics else None
        loss = 0.0
        if latest and latest.get("inflow_kl") is not None and \
                latest.get("metered_consumption_kl") is not None:
            loss = float(latest["inflow_kl"]) - float(latest["metered_consumption_kl"])
        if loss >= HIGH_LOSS_KL:
            score += 0.40
            rules.append(f"daily loss {loss:.0f} kl >= {HIGH_LOSS_KL:.0f}")
        elif loss >= RISING_LOSS_KL:
            score += 0.20
            rules.append(f"daily loss {loss:.0f} kl >= {RISING_LOSS_KL:.0f}")

        # Night flow above its own baseline.
        if len(metrics) >= 4:
            nights = [
                float(r["night_flow_kl_h"])
                for r in metrics
                if r.get("night_flow_kl_h") is not None
            ]
            if nights:
                base = sum(nights[: len(nights) // 2]) / max(1, len(nights) // 2)
                recent = sum(nights[len(nights) // 2:]) / max(
                    1, len(nights) - len(nights) // 2
                )
                if base > 0 and recent / base >= NIGHT_FLOW_RATIO:
                    score += 0.30
                    rules.append(
                        f"night flow {recent:.1f} kl/h is "
                        f"{recent / base:.2f}x its baseline"
                    )

        if reports:
            score += min(0.20, 0.07 * len(reports))
            rules.append(f"{len(reports)} citizen report(s)")

        active_events = [e for e in events if not e.get("ts_end")]
        if active_events:
            score += 0.15
            rules.append(f"{len(active_events)} open pressure event(s)")

        if any((s.get("site_type") or "").lower() == "hospital" for s in sites):
            score += 0.15
            rules.append("a hospital is exposed")
        elif sites:
            score += 0.07
            rules.append(f"{len(sites)} critical site(s)")

        population = int(master.get("population_est") or 0)
        if population >= 45000:
            score += 0.08
            rules.append(f"population {population}")

        open_wos = [
            w for w in wos
            if (w.get("status") or "").lower() in ("open", "assigned")
        ]
        if open_wos:
            score -= 0.15
            rules.append(f"{len(open_wos)} work order(s) already open")

        score = round(clamp(score, 0.0, 1.0), 3)

        # The fallback never claims high confidence: it has no corroboration.
        confidence = 0.45 if metrics else 0.15
        review_required = confidence < config.CONF_FLOOR

        evidence = [
            Evidence(
                key="fallback_rules",
                label="Rules applied",
                value=len(rules),
                detail="; ".join(rules) if rules else "no rule fired",
                source="fallback_ranker",
            ),
            Evidence(
                key="fallback_notice",
                label="Source",
                value="rules-only fallback",
                detail=(
                    "produced without the intelligent path; the fused assessment "
                    "is unavailable"
                ),
                source="fallback_ranker",
            ),
        ]

        out.append(
            FusedAssessment(
                dma_id=dma_id,
                priority_score=score,
                confidence=confidence,
                review_required=review_required,
                review_reason=(
                    "the rules-only fallback was used, so this assessment has "
                    "no role-level corroboration"
                ),
                degraded=True,
                degraded_roles=["fallback_ranker"],
                risk_patterns=[f"rule:{r}" for r in rules],
                conflicts=[],
                factor_breakdown=[
                    {"role": "fallback_ranker", "rules": rules}
                ],
                evidence=evidence,
                data_state={
                    "metric_rows": len(metrics),
                    "fallback": True,
                    "policy_version": f"{config.POLICY_VERSION}+fallback",
                    "pipeline_version": config.PIPELINE_VERSION,
                    "role_notes": ["fallback path: the intelligent pipeline did not run"],
                },
                next_step="manual_review",
                next_step_reason=(
                    "the fallback path cannot choose a technical action with "
                    "confidence, so a person decides"
                ),
                suggested_owner_role="zone_engineer_mirpur",
                alternatives=[
                    {
                        "label": "Assessment is degraded",
                        "detail": (
                            "the rules-only ranker was used, so no role-level "
                            "evidence is available for this DMA"
                        ),
                    }
                ],
                alert_bn="রিজার্ভ সিস্টেম ব্যবহার করা হয়েছে",
                alert_en="produced by the fallback ranker",
            )
        )

    out.sort(key=lambda a: (-a.priority_score, -a.confidence, a.dma_id))
    for rank, assessment in enumerate(out, 1):
        assessment.rank = rank
    return out
