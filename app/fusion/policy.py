"""The fusion policy.

This is the layer that decides. It is deliberately NOT a weighted average,
because a weighted average cannot express the two things that matter most
in this problem:

  1. CONFLICT. When the citizen reports say "no water" but the metrics say
     the DMA is flat, one of the two is wrong. Averaging them produces a
     middling score that hides the disagreement -- exactly the kind of
     confident-looking nonsense that sends a crew to the wrong place. So
     conflict is DETECTED, the confidence is capped, and the assessment is
     marked for human review.

  2. DEGRADATION. When a role cannot see the data (a stale feed, too short
     a history), the assessment inherits that blindness. A missing role
     lowers confidence; it does not contribute a zero, which would
     silently drag a real problem down the queue.

Two numbers come out of fusion and they are NOT the same thing:

  priority_score  -- how worth investigating this DMA is. Orders the queue.
  confidence      -- how sure we are. GATES the action.

A DMA can be low priority and high confidence, or high priority and low
confidence. The second is the one that needs a human: it is important and
we are not sure. The operator queue sorts by priority, but anything below
the confidence floor is pulled out for review rather than auto-dispatched.
"""

from __future__ import annotations

from .. import config, storage
from ..models import (
    AuditEvent,
    Evidence,
    FusedAssessment,
    RoleSignal,
    clamp,
    iso_local,
    parse_ts,
)
from ..roles import citizen_nlp, hydraulic_stress, impact_ranker, temporal_nrw

# The weight each role contributes to the PRIORITY score. These weight
# likelihood-of-fault plus consequence; they do not touch confidence.
ROLE_PRIORITY_WEIGHTS = {
    "temporal_nrw": 0.40,
    "hydraulic_stress": 0.25,
    "citizen_nlp": 0.20,
    "impact_ranker": 0.15,
}

# A role that is degraded still contributes, but at a reduced weight.
DEGRADED_WEIGHT_FACTOR = 0.40


def _confidence_from_roles(
    signals: list[RoleSignal], conflict: bool, degraded_roles: list[str]
) -> tuple[float, str]:
    """Combine role confidences into one confidence, with reasons."""
    if not signals:
        return 0.0, "no role produced a signal"

    # A weighted mean of the role confidences, weighted by how much each
    # role actually contributed to the priority score.
    total_w = 0.0
    acc = 0.0
    for sig in signals:
        w = ROLE_PRIORITY_WEIGHTS.get(sig.role, 0.0)
        if sig.degraded:
            w *= DEGRADED_WEIGHT_FACTOR
        total_w += w
        acc += w * sig.confidence
    confidence = acc / total_w if total_w else 0.0

    # A degraded role caps the confidence of the whole assessment. We are
    # only as sure as our weakest significant input.
    for sig in signals:
        if sig.degraded and sig.role in ROLE_PRIORITY_WEIGHTS:
            cap = config.STALE_CONF_CAP_MAX
            confidence = min(confidence, cap)
            break

    # Conflict caps confidence hard. We know something is inconsistent, so
    # we do not get to be confident.
    if conflict:
        confidence = min(confidence, config.CONFLICT_CONF_CAP)

    # An assessment that rests on a single role cannot be very confident:
    # there is nothing to corroborate it.
    contributing = [s for s in signals if not s.degraded]
    if len(contributing) < 2:
        confidence = min(confidence, 0.50)

    return round(clamp(confidence, 0.0, 0.99), 3), ""


def _detect_conflict(
    signals: list[RoleSignal],
) -> tuple[bool, list[str]]:
    """Detect disagreement between the roles.

    The specific case the problem statement cares about (Scenario B): many
    citizen reports but flat metrics. The reports say "no water"; the meter
    says the DMA is fine. That is a conflict, not a strong signal.
    """
    conflicts: list[str] = []
    by_role = {s.role: s for s in signals}

    temporal = by_role.get("temporal_nrw")
    citizen = by_role.get("citizen_nlp")

    # A loss increase can take either form: a sustained step, or a
    # single-day spike on the latest day (a leak that started yesterday).
    # Both count as "the metrics show a loss rise". Checking only for the
    # sustained form would misread a fresh confirmed leak as "no loss
    # increase" and invent a conflict that is not there.
    loss_flags = {"loss_step_up", "loss_spike_latest_day"}
    temporal_rose = bool(loss_flags & set(temporal.patterns)) if temporal else False

    # A role that could not see its data cannot supply conflict evidence.
    # "No reports" from a blind role is not "no complaints" -- it is the
    # absence of evidence. Treating it as agreement (or as disagreement)
    # would invent a conflict out of a feed outage, which is the exact
    # failure mode the platform is supposed to avoid. A degraded role is
    # reported as a GAP instead, which is handled by the review gate.
    citizen_live = bool(citizen and not citizen.degraded)
    hydraulic = by_role.get("hydraulic_stress")
    hydraulic_live = bool(hydraulic and not hydraulic.degraded)

    if temporal and citizen_live:
        # The metrics do not show a loss, but people are complaining.
        metrics_flat = not temporal_rose
        complaints_significant = citizen.metrics.get("reports", 0) >= 3
        if metrics_flat and complaints_significant and citizen.score >= 0.45:
            conflicts.append(
                "citizen reports describe a fault but the metric series shows no "
                "loss increase -- the reports may be about a different DMA, a "
                "different fault, or the metering may be wrong"
            )

        # The reverse: a confirmed loss with no complaints at all is not a
        # conflict, it is a low-visibility fault. Worth noting, not capping.
        if temporal_rose and citizen.metrics.get("reports", 0) == 0:
            conflicts.append(
                "metric series shows a loss increase with no citizen reports -- "
                "a low-visibility fault that the public has not noticed"
            )

    # A role that reports a fault and another that reports none.
    if hydraulic_live and temporal:
        hydraulic_says = hydraulic.score >= 0.5
        if hydraulic_says and not temporal_rose:
            conflicts.append(
                "pressure events indicate stress but the metric series shows no "
                "loss increase -- possibly a transient event"
            )

    return bool(conflicts), conflicts


def _alternatives(
    signals: list[RoleSignal],
) -> list[dict]:
    """The other plausible explanations for this DMA's signal.

    Shown to the operator so they can act on the alternative when the
    primary reading is wrong.
    """
    alts: list[dict] = []
    by_role = {s.role: s for s in signals}

    temporal = by_role.get("temporal_nrw")
    citizen = by_role.get("citizen_nlp")
    hydraulic = by_role.get("hydraulic_stress")

    if temporal and "loss_without_night_signature" in temporal.patterns:
        alts.append({
            "label": "Billing or metering artefact",
            "detail": (
                "apparent loss rose without a night-flow step, which points at "
                "a billing batch or a meter error rather than a physical leak"
            ),
        })
    if citizen and citizen.metrics.get("reports", 0) >= 3:
        alts.append({
            "label": "Localised complaint about another asset",
            "detail": (
                "citizen reports cluster on one landmark; the fault may be a "
                "single service line rather than the DMA mains"
            ),
        })
    if hydraulic and hydraulic.metrics.get("active_events", 0) > 0:
        alts.append({
            "label": "Transient pressure event",
            "detail": (
                "an open pressure event may be a temporary disturbance that "
                "clears without a leak"
            ),
        })
    if temporal and temporal.metrics.get("n_points", 0) < 7:
        alts.append({
            "label": "Short history",
            "detail": (
                "few days of metric history are available, so a trend may not "
                "have developed yet"
            ),
        })
    return alts


def _human_decisions(
    signals: list[RoleSignal],
    conflict: bool,
    degraded_roles: list[str],
    next_step: str,
) -> list[str]:
    """What the platform did NOT decide, and left to a person.

    This is the machine/human boundary, written out. It is shown in the
    evidence drawer so the operator can see, before acting, exactly which
    parts of the judgement were never the platform's to make.

    The platform never dispatches a crew, never authorises an excavation and
    never rules on a citizen complaint being about this DMA. Those are
    decisions, and they belong to people. Listing them is a way of saying
    so on screen rather than only in a policy document.
    """
    decisions: list[str] = [
        "Whether to send a crew to this DMA, and which one",
        "Whether a complaint cluster is about this DMA's mains or a single "
        "service line",
        "Whether an apparent loss is a physical leak or a billing artefact",
    ]

    if conflict:
        decisions.append(
            "Which reading of a disputed signal to act on -- the platform "
            "refuses to pick a side"
        )
    if degraded_roles:
        decisions.append(
            "Whether to accept an assessment that rests on partial evidence: "
            + ", ".join(degraded_roles)
            + " could not see its data"
        )
    if next_step in ("verify_first", "manual_review", "meter_audit"):
        decisions.append(
            "Whether the suggested next step is proportionate, or whether a "
            "different check is wanted first"
        )
    if any(s.role == "impact_ranker" for s in signals):
        decisions.append(
            "Whether a critical site nearby justifies displacing another DMA "
            "from the queue"
        )
    return decisions


def _alerts(signals: list[RoleSignal], conflicts: list[str]) -> tuple[str, str]:
    """Short operator-facing alert lines in Bangla and English."""
    by_role = {s.role: s for s in signals}
    temporal = by_role.get("temporal_nrw")
    citizen = by_role.get("citizen_nlp")
    hydraulic = by_role.get("hydraulic_stress")

    bn_parts: list[str] = []
    en_parts: list[str] = []

    if temporal and "loss_step_up" in temporal.patterns:
        bn_parts.append("পানির ক্ষতি বেড়েছে")
        en_parts.append("apparent loss has increased")
    if citizen and citizen.metrics.get("reports", 0) >= 3:
        bn_parts.append("এলাকাবাসীর অভিযোগ")
        en_parts.append("resident complaints")
    if hydraulic and hydraulic.metrics.get("active_events", 0) > 0:
        bn_parts.append("চাপ কমার ঘটনা")
        en_parts.append("open pressure event")
    if conflicts:
        bn_parts.append("তথ্যে অসঙ্গতি আছে")
        en_parts.append("signals disagree")

    if not bn_parts:
        bn_parts.append("কোনো তাৎক্ষণিক সংকেত নেই")
        en_parts.append("no immediate signal")
    return " | ".join(bn_parts), " | ".join(en_parts)


def _next_step(
    signals: list[RoleSignal], confidence: float, conflict: bool
) -> tuple[str, str, str]:
    """Decide the recommended next action and who should own it.

    Returns (next_step, reason, owner_role).

    The rule that matters: a conflict routes to VERIFICATION, not to a
    repair crew. Sending a repair crew at a DMA where the meter and the
    residents disagree means digging in the wrong place. Verification is
    cheaper than excavation and it is what actually resolves the
    disagreement.
    """
    by_role = {s.role: s for s in signals}
    temporal = by_role.get("temporal_nrw")
    hydraulic = by_role.get("hydraulic_stress")
    citizen = by_role.get("citizen_nlp")

    if conflict:
        return (
            "verify_first",
            "the signals disagree, so verify the meter and the complaint "
            "location before committing a repair crew",
            "zone_engineer_mirpur",
        )

    if confidence < config.CONF_FLOOR:
        return (
            "manual_review",
            f"confidence {confidence:.2f} is below the floor "
            f"{config.CONF_FLOOR:.2f}, so an operator must review this before "
            "any dispatch",
            "zone_engineer_mirpur",
        )

    # A night-flow step is the signature of a physical leak: acoustic
    # survey is the right tool. A single-day night-flow spike is the same
    # signature seen for the first time, so it gets the same next step.
    if temporal and (
        "night_flow_step_up" in temporal.patterns
        or "night_flow_spike_latest_day" in temporal.patterns
    ):
        return (
            "acoustic_survey",
            "night flow stepped up, which is the signature of a physical leak; "
            "an acoustic survey localises it before any excavation",
            "crew_lead_night",
        )

    # An impossible apparent loss (consumption exceeds inflow) is a data
    # integrity problem. Audit the meter; do not send a repair crew.
    if temporal and "impossible_negative_loss" in temporal.patterns:
        return (
            "meter_audit",
            "metered consumption exceeds total inflow, which cannot happen "
            "physically, so a billing batch or broken meter is the likely cause",
            "meter_audit_team",
        )

    # A loss increase with no night signature is more likely a billing or
    # metering problem: audit the meter, do not dig.
    if temporal and "loss_without_night_signature" in temporal.patterns:
        return (
            "meter_audit",
            "apparent loss rose without a night-flow step, so a billing batch "
            "or meter error is more likely than a leak",
            "meter_audit_team",
        )

    # Pressure events without a loss trend: survey the pressure.
    if hydraulic and hydraulic.metrics.get("active_events", 0) > 0:
        return (
            "pressure_survey",
            "an open pressure event needs a pressure survey before any repair "
            "decision",
            "zone_engineer_mirpur",
        )

    # Reports but no metric change and no conflict: go and look.
    if citizen and citizen.metrics.get("reports", 0) >= 3:
        return (
            "site_visit",
            "residents are reporting a fault that the meters do not confirm, so "
            "a site visit is cheaper than a crew",
            "zone_engineer_mirpur",
        )

    return (
        "monitor",
        "no actionable fault signature is present; keep watching this DMA",
        "",
    )


def fuse_dma(dma_id: str) -> FusedAssessment:
    """Run every role for one DMA and fuse the results."""
    temporal = temporal_nrw.analyse(dma_id)
    hydraulic = hydraulic_stress.analyse(dma_id)
    citizen = citizen_nlp.analyse(dma_id)
    impact = impact_ranker.analyse(dma_id)

    signals = [temporal, hydraulic, citizen, impact]
    conflict, conflicts = _detect_conflict(signals)

    # -- priority score -----------------------------------------------------
    total_w = 0.0
    acc = 0.0
    breakdown: list[dict] = []
    for sig in signals:
        w = ROLE_PRIORITY_WEIGHTS.get(sig.role, 0.0)
        effective_w = w * (DEGRADED_WEIGHT_FACTOR if sig.degraded else 1.0)
        total_w += effective_w
        acc += effective_w * sig.score
        breakdown.append({
            "role": sig.role,
            "score": sig.score,
            "weight": round(w, 3),
            "effective_weight": round(effective_w, 3),
            "contribution": round(effective_w * sig.score, 4),
            "degraded": sig.degraded,
            "degrade_reason": sig.degrade_reason,
        })
    priority = round(acc / total_w if total_w else 0.0, 3)

    # A conflict does not lower the priority -- it lowers the CONFIDENCE.
    # Priority answers "is this worth looking at", confidence answers "are we
    # sure", and the problem statement asks for exactly that separation.

    confidence, _ = _confidence_from_roles(
        signals, conflict, [s.role for s in signals if s.degraded]
    )

    # -- review gate ---------------------------------------------------------
    # THREE independent reasons to hold an assessment for a human:
    #
    #   * LOW CONFIDENCE -- we are not sure.
    #   * CONFLICT -- the roles disagree with each other, so we are not
    #     even sure WHICH story is true. A conflict caps the confidence,
    #     but it also means the platform must not pick a side. Routing to
    #     `verify_first` is not the same as dispatching a repair crew,
    #     and the operator has to be the one who decides to go further.
    #   * DEGRADED -- a role could not see its data, so the assessment
    #     rests on partial evidence. The problem statement is explicit:
    #     the platform must not "show high confidence on stale or missing
    #     data", and a missing role is missing data.
    #
    # The second and third reasons matter on their own, because a
    # conflict (Scenario B, 0.45) and a degraded role (0.60) can both
    # sit ABOVE the 0.35 confidence floor. The floor alone would let
    # them through to auto-dispatch despite the platform knowing that
    # its own evidence is incomplete or self-contradictory.
    low_confidence = confidence < config.CONF_FLOOR
    degraded_roles = [s.role for s in signals if s.degraded]
    review_required = low_confidence or conflict or bool(degraded_roles)

    review_reason = ""
    if review_required:
        if conflict:
            review_reason = (
                f"the roles disagree, so this is held for a human decision "
                f"(confidence {confidence:.2f}, floor {config.CONF_FLOOR:.2f}): "
                + "; ".join(conflicts)
            )
        elif degraded_roles:
            # Say BOTH things: the role gap is the reason, and the
            # confidence is what it produced. The operator needs to know
            # which role is blind, not just that something is off.
            reasons = [
                f"{role} could not see its data" for role in degraded_roles
            ]
            detail = "; ".join(
                s.degrade_reason for s in signals
                if s.degraded and s.degrade_reason
            )
            if detail:
                reasons.append(detail)
            review_reason = (
                f"this assessment rests on partial evidence and is held for "
                f"a human decision (confidence {confidence:.2f}, floor "
                f"{config.CONF_FLOOR:.2f}): " + "; ".join(reasons)
            )
        else:
            review_reason = (
                f"confidence {confidence:.2f} is below the floor "
                f"{config.CONF_FLOOR:.2f}"
            )

    # -- what should happen next ---------------------------------------------
    next_step, next_step_reason, owner = _next_step(signals, confidence, conflict)

    # -- evidence ------------------------------------------------------------
    evidence: list[Evidence] = []
    for sig in signals:
        evidence.extend(sig.evidence)

    evidence.append(
        Evidence(
            key="fusion_confidence",
            label="Confidence",
            value=confidence,
            detail=(
                f"policy {config.POLICY_VERSION}; "
                + ("; ".join(conflicts) if conflicts else "roles agree")
            ),
            source="fusion",
        )
    )

    alert_bn, alert_en = _alerts(signals, conflicts)

    notes: list[str] = []
    for sig in signals:
        if sig.notes:
            notes.append(f"{sig.role}: {sig.notes}")

    data_state = {
        "metric_rows": temporal.metrics.get("n_points", 0),
        "reports": citizen.metrics.get("reports", 0),
        "pressure_events": hydraulic.metrics.get("events", 0),
        "feed_status": hydraulic.metrics.get("feed_status", "live"),
        "conflict": conflict,
        "policy_version": config.POLICY_VERSION,
        "pipeline_version": config.PIPELINE_VERSION,
        "role_notes": notes,
    }

    return FusedAssessment(
        dma_id=dma_id,
        priority_score=priority,
        confidence=confidence,
        review_required=review_required,
        review_reason=review_reason,
        degraded=bool(degraded_roles),
        degraded_roles=degraded_roles,
        risk_patterns=sorted({p for s in signals for p in s.patterns}),
        conflicts=conflicts,
        factor_breakdown=breakdown,
        role_signals=signals,
        evidence=evidence,
        data_state=data_state,
        next_step=next_step,
        next_step_reason=next_step_reason,
        suggested_owner_role=owner,
        alternatives=_alternatives(signals),
        human_decisions=_human_decisions(
            signals, conflict, degraded_roles, next_step
        ),
        alert_bn=alert_bn,
        alert_en=alert_en,
    )


def fuse_all() -> list[FusedAssessment]:
    """Fuse every DMA in the master list, ranked by priority.

    Ties are broken by confidence, then by DMA id, so the order is stable
    across runs -- an unstable queue would make the demo look random.
    """
    dmas = storage.query("SELECT dma_id FROM dma_master ORDER BY dma_id")
    assessments = [fuse_dma(r["dma_id"]) for r in dmas]
    assessments.sort(
        key=lambda a: (-a.priority_score, -a.confidence, a.dma_id)
    )
    for rank, assessment in enumerate(assessments, 1):
        assessment.rank = rank
    return assessments


def log_fusion(assessment: FusedAssessment) -> None:
    """Append the decision to the fusion event log."""
    from ..models import iso, parse_ts

    storage.insert_many(
        "fusion_events",
        [
            {
                "ts": iso(parse_ts(config.PLATFORM_NOW)),
                "dma_id": assessment.dma_id,
                "priority_score": assessment.priority_score,
                "confidence": assessment.confidence,
                "review_required": 1 if assessment.review_required else 0,
                "degraded": 1 if assessment.degraded else 0,
                "patterns": storage.jdump(assessment.risk_patterns),
                "conflicts": storage.jdump(assessment.conflicts),
                "policy_version": assessment.data_state.get(
                    "policy_version", config.POLICY_VERSION
                ),
                "pipeline_version": assessment.data_state.get(
                    "pipeline_version", config.PIPELINE_VERSION
                ),
            }
        ],
    )
