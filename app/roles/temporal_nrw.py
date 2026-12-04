"""Temporal NRW role.

Answers: is this DMA's water loss getting worse, and when did it start?

The signal is built from the daily metric series:

    apparent_loss_kl = inflow_kl - metered_consumption_kl
    night_flow_kl_h  = the minimum-hour flow (a leak signature)

Three things are detected:
  * a RISING TREND in apparent loss (the leak is growing)
  * a STEP CHANGE in night flow (a leak started, as opposed to a slow
    drift, which is usually a metering artefact)
  * a FLAT NIGHT FLOW with a rising loss, which suggests the loss is NOT
    a night leak -- often a billing artefact (Scenario A)

The role is deliberately conservative. It will report a weak trend with
low confidence rather than a strong trend it cannot support, because the
fusion layer decides what to dispatch and a false positive costs a crew
a whole night.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..models import Evidence, RoleSignal, clamp, mean
from .. import storage


@dataclass
class TrendResult:
    """The outcome of the trend analysis for one DMA."""

    slope_per_day: float = 0.0
    recent_mean: float = 0.0
    baseline_mean: float = 0.0
    baseline_std: float = 0.0
    step_change: float = 0.0
    step_ratio: float = 1.0
    night_step_ratio: float = 1.0
    n_points: int = 0
    baseline_n: int = 0
    recent_n: int = 0
    onset_ts: str | None = None
    flags: list[str] | None = None

    def __post_init__(self) -> None:
        if self.flags is None:
            self.flags = []


def _slope(values: list[float]) -> float:
    """Least-squares slope of values against their index.

    Returns the change per step. With fewer than three points the slope
    is not meaningful, so we return 0.
    """
    n = len(values)
    if n < 3:
        return 0.0
    mean_x = (n - 1) / 2.0
    mean_y = sum(values) / n
    num = sum((i - mean_x) * (v - mean_y) for i, v in enumerate(values))
    den = sum((i - mean_x) ** 2 for i in range(n))
    if den == 0:
        return 0.0
    return num / den


def _std(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    m = mean(values)
    return (sum((v - m) ** 2 for v in values) / len(values)) ** 0.5


def analyse_series(rows: list[dict]) -> TrendResult:
    """Analyse one DMA's ordered metric series.

    The comparison is between a BASELINE window (the older part of the
    series) and a RECENT window (the newer part), but the recent window
    is a short trailing window rather than "everything after the
    midpoint". That distinction matters: a leak that starts on the LAST
    day of the series would be invisible to a midpoint split, because the
    entire second half would still be pre-leak. GUL-014's onset is exactly
    that case.
    """
    rows = sorted(rows, key=lambda r: r["ts"])
    losses: list[float] = []
    nights: list[float] = []
    stamps: list[str] = []
    for row in rows:
        inflow = row.get("inflow_kl")
        consumption = row.get("metered_consumption_kl")
        night = row.get("night_flow_kl_h")
        if inflow is None or consumption is None:
            continue
        losses.append(float(inflow) - float(consumption))
        nights.append(float(night) if night is not None else 0.0)
        stamps.append(row["ts"])

    result = TrendResult(n_points=len(losses))
    if len(losses) < 4:
        result.flags.append("insufficient_history")
        return result

    n = len(losses)
    # A short trailing window picks up a very recent onset; a midpoint
    # split would average it away.
    recent_len = max(2, min(5, n // 4))
    baseline_len = max(3, n - recent_len)

    baseline = losses[:baseline_len]
    recent = losses[baseline_len:]
    base_nights = nights[:baseline_len]
    recent_nights = nights[baseline_len:]

    result.baseline_n = len(baseline)
    result.recent_n = len(recent)
    result.baseline_mean = mean(baseline)
    result.recent_mean = mean(recent)
    result.baseline_std = _std(baseline)
    result.slope_per_day = _slope(losses)

    # -- step change in apparent loss -------------------------------------
    if result.baseline_mean > 0:
        result.step_ratio = result.recent_mean / result.baseline_mean
    result.step_change = result.recent_mean - result.baseline_mean

    noise_floor = max(result.baseline_std * 2.0, result.baseline_mean * 0.05)
    if result.step_change > noise_floor:
        result.flags.append("loss_step_up")

    # -- single-day onset ---------------------------------------------------
    # A leak that starts yesterday shows up as ONE day far above the
    # baseline, which a mean comparison over the recent window smooths
    # away. It also shows up as a night-flow spike on that same day.
    #
    # The baseline standard deviation is inflated by ordinary demand
    # variation (weekends draw more water), so a mean-vs-mean test can
    # miss a real onset. Comparing the LAST day against the baseline
    # LEVEL with a proportion-based tolerance catches it, because the
    # tolerance scales with the size of the loss rather than with the
    # weekly demand swing.
    last_loss = losses[-1]
    last_night = nights[-1]
    level_tolerance = max(result.baseline_mean * 0.25, 15.0)
    if last_loss > result.baseline_mean + level_tolerance:
        result.flags.append("loss_spike_latest_day")
        if result.onset_ts is None:
            result.onset_ts = stamps[-1]

    # -- step change in night flow ----------------------------------------
    # A night-flow step is the signature of a NEW physical leak.
    base_night = mean(base_nights)
    recent_night = mean(recent_nights)
    if base_night > 0:
        result.night_step_ratio = recent_night / base_night
    night_noise = max(_std(base_nights) * 2.0, base_night * 0.05)
    if recent_night - base_night > night_noise:
        result.flags.append("night_flow_step_up")

    # A night-flow spike on the latest day, measured the same way.
    night_level_tolerance = max(base_night * 0.10, 1.0)
    if last_night > base_night + night_level_tolerance:
        result.flags.append("night_flow_spike_latest_day")

    # -- onset --------------------------------------------------------------
    # The first day whose loss exceeds the baseline mean by more than the
    # noise floor, searching from the back.
    threshold = result.baseline_mean + noise_floor
    for i in range(n - 1, baseline_len - 1, -1):
        if losses[i] > threshold:
            result.onset_ts = stamps[i]
            break

    # -- rising trend -------------------------------------------------------
    if result.slope_per_day > 0 and n >= 7:
        # Require the trend to be meaningful relative to the level.
        if result.slope_per_day * 7 > max(result.baseline_std, result.baseline_mean * 0.05):
            result.flags.append("loss_trending_up")

    # -- flat night flow with a rising loss --------------------------------
    # This is the shape of a billing artefact: consumption jumps, the
    # physical night flow does not move. Both the sustained and the
    # single-day forms of a loss increase qualify.
    loss_rose = (
        "loss_step_up" in result.flags or "loss_spike_latest_day" in result.flags
    )
    night_rose = (
        "night_flow_step_up" in result.flags
        or "night_flow_spike_latest_day" in result.flags
    )
    if loss_rose and not night_rose:
        result.flags.append("loss_without_night_signature")

    # -- impossible apparent loss ------------------------------------------
    # A NEGATIVE apparent loss means metered consumption exceeds total
    # inflow: the DMA appears to have produced water. That cannot happen
    # physically, so it is a data-integrity signal -- typically a billing
    # batch that counted consumption twice, or a broken meter.
    #
    # It must not be read as "no loss, nothing to see". The scenario
    # expects the platform to notice the artefact and route it to a meter
    # audit, not to send a leak crew.
    negative_days = [
        (stamps[i], losses[i]) for i in range(n) if losses[i] < 0
    ]
    if negative_days:
        result.flags.append("impossible_negative_loss")
        worst_ts, worst = min(negative_days, key=lambda x: x[1])
        result.onset_ts = result.onset_ts or worst_ts
        result.step_change = min(result.step_change, worst)

    return result


def analyse(dma_id: str, rows: list[dict] | None = None) -> RoleSignal:
    """Produce the temporal signal for one DMA."""
    if rows is None:
        rows = storage.query(
            "SELECT * FROM dma_metrics WHERE dma_id = ? ORDER BY ts", (dma_id,)
        )

    result = analyse_series(rows)

    # -- score -------------------------------------------------------------
    score = 0.0
    if result.n_points >= 4:
        # A step up in loss is the strongest single signal.
        if "loss_step_up" in result.flags:
            score += 0.45
        # A night-flow step is a physical leak and counts more than a
        # generic loss increase.
        if "night_flow_step_up" in result.flags:
            score += 0.35
        # A single-day spike is weaker than a sustained step, because it
        # has not had time to prove itself. But it is a real signal and it
        # is exactly what a fresh leak looks like.
        if "loss_spike_latest_day" in result.flags:
            score += 0.30
        if "night_flow_spike_latest_day" in result.flags:
            score += 0.30
        # A sustained upward trend adds a little.
        if "loss_trending_up" in result.flags:
            score += 0.20
        # A loss increase with NO night-flow signature is weaker: it may
        # be a billing artefact rather than a leak.
        if "loss_without_night_signature" in result.flags:
            score -= 0.20
        # An impossible (negative) apparent loss is a data-integrity
        # signal. It scores moderately -- it is not a leak -- but it is
        # not zero either, because something is definitely wrong.
        if "impossible_negative_loss" in result.flags:
            score += 0.30
        # Size of the step relative to baseline.
        score += 0.25 * clamp((result.step_ratio - 1.0) / 0.5, 0.0, 1.0)
    score = round(clamp(score, 0.0, 1.0), 3)

    # -- confidence ---------------------------------------------------------
    # Confidence grows with the amount of history and with how clearly the
    # signal separates from the baseline noise.
    if result.n_points < 4:
        confidence = 0.10
    else:
        hist = clamp(result.n_points / 21.0, 0.0, 1.0)
        if "loss_step_up" in result.flags:
            separation = clamp(
                result.step_change / max(result.baseline_std, 1e-6) / 4.0, 0.0, 1.0
            )
        elif "loss_spike_latest_day" in result.flags:
            # A single-day spike is real but unproven, so it earns less
            # confidence than a sustained step.
            separation = 0.45
        else:
            separation = 0.25
        confidence = round(clamp(0.30 + 0.40 * hist + 0.30 * separation, 0.0, 0.95), 3)

    # -- evidence -----------------------------------------------------------
    evidence = [
        Evidence(
            key="apparent_loss",
            label="Apparent loss (kl/day)",
            value=round(result.recent_mean, 1),
            detail=(
                f"baseline {result.baseline_mean:.1f} over {result.baseline_n} d -> "
                f"recent {result.recent_mean:.1f} over {result.recent_n} d; "
                f"slope {result.slope_per_day:+.2f} kl/day"
            ),
            source="dma_metrics",
        ),
        Evidence(
            key="night_flow",
            label="Night flow (kl/h)",
            value=round(mean([float(r["night_flow_kl_h"]) for r in rows
                              if r.get("night_flow_kl_h") is not None]), 2),
            detail=(
                f"baseline/recent ratio {result.night_step_ratio:.2f}; "
                f"onset {result.onset_ts or 'not detected'}"
            ),
            source="dma_metrics",
        ),
        Evidence(
            key="history_window",
            label="History",
            value=f"{result.n_points} days",
            detail="; ".join(result.flags) or "no anomaly detected",
            source="dma_metrics",
        ),
    ]

    notes: list[str] = []
    if result.n_points < 7:
        notes.append(
            f"only {result.n_points} days of history; trend estimate is weak"
        )
    if "loss_without_night_signature" in result.flags:
        notes.append(
            "apparent loss rose without a night-flow step -- a billing or "
            "metering artefact is at least as likely as a leak"
        )
    if "impossible_negative_loss" in result.flags:
        notes.append(
            "metered consumption exceeds total inflow, which cannot happen "
            "physically -- this is a billing or metering artefact, not a leak"
        )

    return RoleSignal(
        role="temporal_nrw",
        dma_id=dma_id,
        score=score,
        confidence=confidence,
        patterns=list(result.flags),
        evidence=evidence,
        metrics={
            "n_points": result.n_points,
            "baseline_mean": round(result.baseline_mean, 2),
            "recent_mean": round(result.recent_mean, 2),
            "step_ratio": round(result.step_ratio, 3),
            "night_step_ratio": round(result.night_step_ratio, 3),
            "slope_per_day": round(result.slope_per_day, 3),
            "onset_ts": result.onset_ts,
        },
        degraded=result.n_points < 4,
        degrade_reason=(
            f"only {result.n_points} metric rows available" if result.n_points < 4 else ""
        ),
        notes="; ".join(notes),
    )
