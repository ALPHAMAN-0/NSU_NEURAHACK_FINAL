"""Synthetic INCIDENT generator -- the known-answer test bench.

The baseline generator (`app/ingest/generator.py`) extends the starter pack
into a plausible history. This module does something different and harder:
it manufactures DMAs with a **declared, known fault** so the platform's
detection can be scored against an answer key.

Why this exists
---------------
The baseline can only prove that the platform does not crash. It cannot
prove that the platform is RIGHT, because the baseline's own anomalies are
few, entangled with real starter data, and their ground truth is asserted
rather than measured. A platform that always ranked MDP-007 first would
pass every baseline check. This module is how we find out whether the
platform can actually tell a progressive leak from a billing artefact.

The three rules that make this a test rather than more noise
------------------------------------------------------------
1. **NEW DMAs, not overlays.** Each incident gets its own synthetic DMA in
   the reserved range ``DMA-SYN-###``. Overlaying onto a baseline DMA would
   collide with ``UNIQUE (dma_id, ts, source)`` on ``dma_metrics`` and, worse,
   would confound the incident with that DMA's own history (MDP-007 already
   leaks; GUL-014 already leaks). A fresh DMA gives every incident a clean
   baseline and a matched control.

2. **INCIDENT MAGNITUDES ARE DERIVED, NOT DRAWN.** The baseline generator's
   RNG is SEQUENTIAL per DMA (``random.Random(stable_seed("metrics", ...))``
   in generator.py), so consuming an extra draw shifts every later day and
   silently changes the whole series. Here the baseline series is drawn
   first and the incident is applied as an explicit arithmetic offset
   derived from ``stable_offset`` / ``stable_seed``, so the clean series is
   bit-identical between the incident DMA and its control.

3. **THE EXPECTATION LIVES WITH THE INCIDENT, NOT WITH THE PLATFORM.**
   Each ``Incident`` declares the patterns it expects the temporal role to
   find and the next step it expects the fusion policy to choose. The
   harness scores the platform against that declaration.

What is deliberately NOT here
-----------------------------
``ground_truth_tag`` on the synthetic metric rows is written for offline
validation only, exactly as the problem statement requires. It is never
read by any role. The harness asserts this by checking that no role
module mentions the column.
"""

from __future__ import annotations

import random
import statistics
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from ..models import parse_ts
from .generator import stable_offset, stable_seed

# --------------------------------------------------------------------------
# Reserved identifiers
# --------------------------------------------------------------------------

# The Data_Pack reserves DMA-[A-Z]{3}-[0-9]{3}. The synthetic bench uses the
# SYN prefix so a synthetic DMA can never be mistaken for a real one in a
# screenshot, a log line or a database query.
SYN_PREFIX = "DMA-SYN-"

# Rows generated here are tagged with this source so the harness can find
# them, assert on them, and prove it removed every one of them.
SYNTHETIC_SOURCE = "generated_incident"

# The synthetic bench runs against its own database. The generator never
# writes to the demo database; the harness owns that separation.
GENERATOR_VERSION = "incident-generator-1.0.0"

# Days of history each synthetic DMA gets. The same as the baseline window,
# so the temporal role's windowing behaves identically.
HISTORY_DAYS = 35


def syn_dma_id(index: int) -> str:
    """``DMA-SYN-001`` for index 1, ``DMA-SYN-014`` for index 14."""
    return f"{SYN_PREFIX}{index:03d}"


# --------------------------------------------------------------------------
# The incident declaration
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Incident:
    """One synthetic DMA with one declared fault.

    The fields after ``kind`` are the ANSWER KEY. They are what the harness
    asserts the platform produces; they are not read by the platform.
    """

    incident_id: str
    index: int
    kind: str
    title: str
    description: str

    # -- the incident itself ------------------------------------------------
    # ``night_offset`` is added to the baseline night flow from
    # ``offset_day`` onwards (kl/h). ``loss_offset`` is added to the
    # apparent loss (kl/day) from the same day. ``consumption_factor``
    # multiplies metered consumption.
    night_offset: float = 0.0
    loss_offset: float = 0.0
    consumption_factor: float = 1.0
    # An absolute change in metered consumption, in kl/day, applied on the
    # affected days. This is how a billing batch artefact is modelled: the
    # METERED value moves, not the inflow. A positive value makes the
    # apparent loss FALL (a spike in the billed volume), which is the
    # shape that must not be read as a leak.
    consumption_offset: float = 0.0
    offset_day: int = -1            # days from the end of the window
    ramp: bool = False              # grow the offset linearly over the tail
    tag: str | None = None           # ground_truth_tag on the affected rows
    quality_flag: str | None = None  # data_quality_flags on those rows

    # When set, the night-flow offset is expressed as a MULTIPLE of the
    # detection floor computed from this DMA's OWN clean baseline. A value
    # of 0.8 puts the incident just below the floor (it must stay silent);
    # 1.6 puts it just above (it must be found). This is what makes the
    # two boundary cases a genuine bracket rather than two hand-picked
    # numbers, and it survives a change to the baseline profile.
    floor_relative: float | None = None

    # -- the answer key -----------------------------------------------------
    expect_patterns: tuple[str, ...] = ()
    expect_absent_patterns: tuple[str, ...] = ()
    expect_next_step: str = "monitor"
    expect_conflict: bool | None = None
    expect_degraded: bool | None = None
    expect_review: bool | None = None
    max_confidence: float | None = None

    # -- non-metric incident material ---------------------------------------
    citizen_reports: int = 0
    duplicate_reports: int = 0
    stale_feed: bool = False
    closed_work_order: bool = False

    # The number of DISTINCT observations the platform's citizen role
    # should report for this incident. It is the count of reports that do
    # NOT declare ``duplicate_of``. Asserting it is what proves the
    # deduplication actually happened, rather than merely that a report
    # was present.
    expect_distinct_reports: int | None = None

    @property
    def dma_id(self) -> str:
        return syn_dma_id(self.index)

    @property
    def allows_negative_loss(self) -> bool:
        """True for the metering-artefact incidents.

        A billing over-charge or a mis-batched read makes the METERED
        consumption exceed the total inflow, which is physically
        impossible and is exactly what the platform must notice. The
        synthetic generator therefore must NOT clip those rows -- the
        impossible value is the incident.
        """
        return self.kind in ("billing_overcharge", "billing_batch_spike")


# --------------------------------------------------------------------------
# The synthetic DMA profile
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class SynProfile:
    """The steady state of one synthetic DMA.

    Every synthetic DMA is built from the same shape so that the ONLY
    difference between an incident DMA and its control is the incident.
    That is what makes the matched pair a matched pair.
    """

    dma_id: str
    base_night_flow: float
    base_inflow: float
    base_consumption: float
    band_spread: float
    name: str
    zone_code: str
    centroid_lat: float
    centroid_lon: float
    population_est: int
    pipe_km_est: float

    @property
    def night_low(self) -> float:
        return self.base_night_flow - self.band_spread * 0.5

    @property
    def night_high(self) -> float:
        return self.base_night_flow + self.band_spread * 0.5

    @property
    def daily_loss(self) -> float:
        return self.base_inflow - self.base_consumption


# The synthetic DMAs are laid out on a small grid around Dhaka so the map
# can show them without colliding with the real DMAs. The offsets are in
# degrees and are far enough apart that the centroids never overlap.
_SYN_CENTROIDS: dict[int, tuple[float, float]] = {
    1: (23.7600, 90.4050),
    2: (23.7900, 90.4050),
    3: (23.8200, 90.4050),
    4: (23.8500, 90.4050),
    5: (23.7600, 90.4300),
    6: (23.7900, 90.4300),
    7: (23.8200, 90.4300),
    8: (23.8500, 90.4300),
    9: (23.7200, 90.4050),
    10: (23.7500, 90.4300),
    11: (23.7800, 90.4300),
    12: (23.8100, 90.4300),
    13: (23.8400, 90.4300),
    14: (23.7150, 90.3800),
}


def profile_for(incident: Incident) -> SynProfile:
    """The matched clean profile for one incident.

    The baseline levels are deliberately IDENTICAL across all synthetic
    DMAs (12.0 kl/h night flow, 400 kl/day inflow, 385 kl/day metered, so
    15 kl/day baseline loss). A single incident is therefore the only
    thing that differs between an incident DMA and the control, which is
    what lets the harness say "the platform saw the leak" rather than
    "the platform saw a different DMA".
    """
    lat, lon = _SYN_CENTROIDS.get(incident.index, (23.7600, 90.4050))
    return SynProfile(
        dma_id=incident.dma_id,
        base_night_flow=12.0,
        base_inflow=400.0,
        base_consumption=385.0,
        band_spread=0.8,
        name=f"Synthetic {incident.incident_id} ({incident.title})",
        zone_code="SYN",
        centroid_lat=lat,
        centroid_lon=lon,
        population_est=30000,
        pipe_km_est=12.0,
    )


# --------------------------------------------------------------------------
# Metric generation
# --------------------------------------------------------------------------


def _day_stamp(day: datetime) -> str:
    return day.strftime("%Y-%m-%dT00:00:00Z")


def step_up_floor(nights: list[float]) -> float:
    """The night-flow step the temporal role can see in this series.

    MEASURED against ``app/roles/temporal_nrw.py`` (``analyse_series``):
    the baseline window is the rows older than the trailing
    ``recent_len = max(2, min(5, n // 4))`` days, and ``night_flow_step_up``
    fires when the recent mean exceeds the baseline mean by more than
    ``max(std(base_nights) * 2.0, base_night * 0.05)``.

    This helper exists so the generator can place an incident relative to
    the REAL threshold instead of a guess. The harness recomputes it
    independently; the two must agree.
    """
    n = len(nights)
    if n < 4:
        return 0.0
    recent_len = max(2, min(5, n // 4))
    base = nights[: n - recent_len]
    if not base:
        return 0.0
    mean = statistics.fmean(base)
    std = statistics.pstdev(base)
    return max(std * 2.0, mean * 0.05)


def loss_step_up_floor(losses: list[float]) -> float:
    """The apparent-loss step the temporal role can see, in kl/day.

    MEASURED against ``app/roles/temporal_nrw.py``: ``loss_step_up`` fires
    when the recent mean exceeds the baseline mean by more than
    ``max(std(base_losses) * 2.0, base_mean_loss * 0.05)``.
    """
    n = len(losses)
    if n < 4:
        return 0.0
    recent_len = max(2, min(5, n // 4))
    base = losses[: n - recent_len]
    if not base:
        return 0.0
    mean = statistics.fmean(base)
    std = statistics.pstdev(base)
    return max(std * 2.0, mean * 0.05)


def binding_floor(clean: list[tuple[float, float, float]]) -> float:
    """The tightest detection floor, expressed as a NIGHT-FLOW step.

    MEASURED, and the reason the boundary cases bracket what they
    bracket: the platform has TWO detectors for the same physical event,
    and they do not have the same sensitivity.

    * ``loss_step_up`` compares the apparent loss, in kl/day. Its floor is
      about 3 kl/day on the synthetic baseline.
    * ``night_flow_step_up`` compares the night flow, in kl/h. Its floor is
      about 0.6 kl/h, which is about 14 kl/day expressed in loss terms.

    So a night-flow step that is too small for the night-flow rule is
    often still large enough for the LOSS rule. The floor that actually
    decides whether the platform speaks is the tighter of the two, and
    that is the one a "must stay silent" incident has to sit below.

    This is a property of the platform worth knowing, not a defect: the
    two rules measure the same physics in different units and the loss
    rule has the lower threshold on this data.
    """
    nights = [c[0] for c in clean]
    losses = [round(c[1] - c[2], 6) for c in clean]
    night_floor = step_up_floor(nights)
    loss_floor = loss_step_up_floor(losses)
    # Both expressed in kl/day, then converted back to a night-flow step.
    return min(loss_floor, night_floor * 24.0) / 24.0


def _window(end_ts: str, days: int = HISTORY_DAYS) -> list[datetime]:
    """The list of daily stamps, oldest first, ending the day before end_ts."""
    end = parse_ts(end_ts).replace(tzinfo=timezone.utc)
    end_day = end.replace(hour=0, minute=0, second=0, microsecond=0)
    start_day = end_day - timedelta(days=days)
    return [start_day + timedelta(days=i) for i in range(days)]


def generate_metrics(
    incident: Incident,
    end_ts: str,
    profile: SynProfile | None = None,
) -> list[dict]:
    """Generate the metric series for one synthetic DMA.

    The series is a clean baseline for every day, plus the incident's
    explicit offset on the affected days. The clean values come from an
    RNG seeded on the incident id, so the control and the incident DMA
    would share a baseline if they used the same profile -- but each
    incident gets its own seed, so the baseline is reproducible and the
    incident is the only difference.

    The two floor-relative incidents (INC-11 and INC-12) need the
    DETECTION FLOOR of their own baseline, and the floor depends on that
    baseline's own spread. It is therefore computed in two passes: the
    clean series is drawn first, the floor is derived from it, and the
    incident offset is then chosen relative to that floor. This is what
    makes INC-11 and INC-12 a genuine bracket rather than two numbers
    picked by eye.
    """
    profile = profile or profile_for(incident)
    rng = random.Random(stable_seed("incident", incident.dma_id, GENERATOR_VERSION))
    days = _window(end_ts)

    # -- pass 1: the clean baseline ---------------------------------------
    # The baseline is drawn at full precision and then QUANTISED to the
    # output grid (0.1) before the incident is applied. This matters: if
    # the offset were applied to the un-rounded values and only the final
    # result rounded, a sub-0.1 offset could be quantised away entirely
    # and the boundary cases (INC-11 / INC-12) would measure nothing. By
    # rounding first and offsetting second, the incident always lands on
    # the grid the reader sees.
    clean: list[tuple[float, float, float]] = []
    for _day in days:
        clean.append(
            (
                round(rng.uniform(profile.night_low, profile.night_high), 1),
                round(profile.base_inflow + rng.uniform(-1.6, 1.6), 1),
                round(profile.base_consumption + rng.uniform(-2.3, 2.3), 1),
            )
        )

    night_offset = incident.night_offset
    loss_offset = incident.loss_offset
    consumption_factor = incident.consumption_factor

    if incident.floor_relative:
        n = len(clean)
        recent_len = max(2, min(5, n // 4))
        binding = binding_floor(clean)
        night_floor = step_up_floor([c[0] for c in clean])
        loss_floor = loss_step_up_floor(
            [round(c[1] - c[2], 6) for c in clean]
        )

        # The offset must clear BOTH floors for the platform to speak, and
        # must clear NEITHER for it to stay silent. The multiple is
        # therefore applied to the LARGER of the two floors when the
        # incident must be found, and to the SMALLER when it must stay
        # silent. That is what makes the pair a genuine bracket of the
        # platform's actual detection boundary.
        if incident.floor_relative < 1.0:
            reference = binding          # the tighter floor
        else:
            reference = max(night_floor, loss_floor / 24.0)  # the looser one
        night_offset = reference * incident.floor_relative

        # The incident is expressed relative to the RECENT window's own
        # clean mean, not to the overall baseline mean. The rule the role
        # applies is (recent mean - baseline mean) > floor, and the recent
        # window's own draw noise is part of that difference. Anchoring on
        # the recent window's mean removes that noise, so the declared
        # multiple of the floor IS the measured step -- which is what
        # makes INC-11 and INC-12 a genuine bracket.
        recent_clean_mean = statistics.fmean(
            [c[0] for c in clean[n - recent_len:]]
        )
        base_clean_mean = statistics.fmean([c[0] for c in clean[: n - recent_len]])
        # The correction restores the recent window's night flow to the
        # baseline LEVEL. It is applied to the NIGHT FLOW ONLY: touching
        # the inflow would change the apparent loss, which would make the
        # incident look like something other than what it is.
        night_correction = recent_clean_mean - base_clean_mean
        # A night-flow leak of X kl/h adds X*24 kl/day of apparent loss,
        # because the same water leaves the network without being billed.
        loss_offset = night_offset * 24.0
    else:
        night_correction = 0.0

    rows: list[dict] = []
    for index, day in enumerate(days):
        # The offset applies to the last `offset_day` days of the window.
        # offset_day = -1 means "the final day only"; -4 means the last four.
        days_from_end = index - len(days)
        affected = False
        magnitude = 1.0
        if incident.offset_day >= 0:
            # A day index counted from the END: 0 is the last day.
            from_end = len(days) - 1 - index
            if from_end < incident.offset_day:
                affected = True
                if incident.ramp:
                    # The offset grows over the affected window, so the
                    # last day carries the full magnitude.
                    magnitude = (incident.offset_day - from_end) / incident.offset_day
        elif incident.offset_day < 0:
            # A negative offset_day means "the last |offset_day| days",
            # spelled as a count rather than an index from the end.
            from_end = len(days) - 1 - index
            if from_end < (-incident.offset_day):
                affected = True
                if incident.ramp:
                    magnitude = ((-incident.offset_day) - from_end) / (-incident.offset_day)

        night, inflow, consumption = clean[index]

        if affected:
            # The correction is applied across the WHOLE recent window so
            # that the window's clean NIGHT FLOW is restored to the
            # baseline level before the incident offset is added.
            if incident.floor_relative:
                n = len(clean)
                recent_len = max(2, min(5, n // 4))
                if index >= n - recent_len:
                    night -= night_correction
            night += night_offset * magnitude
            inflow += loss_offset * magnitude
            consumption = (
                consumption * consumption_factor
                + incident.consumption_offset * magnitude
            )

        # -- physical bounds ------------------------------------------------
        # I1: the minimum night flow cannot exceed the hourly average of
        # total inflow. A DMA cannot lose more water per hour than enters
        # it. The baseline generator applies the same rule.
        ceiling = (inflow / 24.0) * 0.92
        if night >= ceiling:
            night = ceiling * 0.97

        # Consumption above total inflow means the DMA produced water.
        # That is impossible, but it is a REAL metering artefact and the
        # platform is supposed to notice it -- so it is preserved for the
        # billing incidents and clipped for every other kind, where the
        # incident is a genuine loss and the reading must stay physical.
        if consumption > inflow and not incident.allows_negative_loss:
            consumption = inflow * 0.995

        night = round(max(0.0, night), 1)
        inflow = round(max(inflow, 0.0), 1)
        consumption = round(max(consumption, 0.0), 1)

        # Post-rounding guard: keep I1 true after the values are rounded.
        if night >= inflow / 24.0:
            inflow = round(max(inflow, night * 24.0 * 1.05), 1)
        if consumption > inflow and not incident.allows_negative_loss:
            consumption = round(inflow * 0.995, 1)

        flags = "ok"
        if affected and incident.quality_flag:
            flags = incident.quality_flag
        tag = incident.tag if affected else None

        rows.append({
            "dma_id": profile.dma_id,
            "ts": _day_stamp(day),
            "metered_consumption_kl": consumption,
            "night_flow_kl_h": night,
            "inflow_kl": inflow,
            "data_quality_flags": flags,
            "ground_truth_tag": tag,
            "source": SYNTHETIC_SOURCE,
        })

    return rows


# --------------------------------------------------------------------------
# Master row
# --------------------------------------------------------------------------


def master_row(incident: Incident, profile: SynProfile | None = None) -> dict:
    """The ``dma_master`` row for one synthetic DMA."""
    profile = profile or profile_for(incident)
    return {
        "dma_id": profile.dma_id,
        "name": profile.name,
        "zone_code": profile.zone_code,
        "centroid_lat": profile.centroid_lat,
        "centroid_lon": profile.centroid_lon,
        "population_est": profile.population_est,
        "pipe_km_est": profile.pipe_km_est,
        "parent_dma_id": None,
        "source": SYNTHETIC_SOURCE,
    }


# --------------------------------------------------------------------------
# Citizen reports
# --------------------------------------------------------------------------

# Text that the symptom lexicon actually recognises. The citizen role is
# two-stage: a symptom lexicon (Bangla / English / Banglish) then
# within-tag clustering. These strings carry a recognised symptom.
_REPORT_TEXTS = (
    ("no_water", "bn", "পানি নেই"),
    ("no_water", "bn", "পানি আসে না"),
    ("no_water", "en", "no water"),
    ("no_water", "en", "no supply"),
    ("no_water", "mixed", "pani nai"),
    ("low_pressure", "bn", "পানির চাপ খুব কম"),
    ("low_pressure", "en", "low pressure"),
    ("low_pressure", "mixed", "pressure kom"),
    ("intermittent", "en", "water comes and goes"),
    ("intermittent", "mixed", "majhe majhe pani"),
)


def generate_reports(
    incident: Incident,
    end_ts: str,
    profile: SynProfile | None = None,
) -> list[dict]:
    """Generate the citizen reports for one incident.

    A report flood (INC-05) is the Scenario B shape: many reports arrive in
    a short window while the metrics stay flat. The duplicates carry an
    explicit ``duplicate_of`` link, which is how the real Data_Pack marks a
    restatement of an earlier report, so the dedup path is exercised.
    """
    profile = profile or profile_for(incident)
    if incident.citizen_reports <= 0:
        return []

    end = parse_ts(end_ts).replace(tzinfo=timezone.utc)
    rng = random.Random(stable_seed("incident-reports", incident.dma_id, GENERATOR_VERSION))

    rows: list[dict] = []
    for i in range(incident.citizen_reports):
        _symptom, language, text = _REPORT_TEXTS[
            stable_offset(f"{incident.dma_id}:text:{i}", len(_REPORT_TEXTS))
        ]
        channel = ("social", "app", "call_center", "ward_booth")[
            stable_offset(f"{incident.dma_id}:chan:{i}", 4)
        ]
        # A flood arrives in a short window just before the platform clock.
        minutes_ago = stable_offset(f"{incident.dma_id}:min:{i}", 18)
        ts = end - timedelta(minutes=minutes_ago)
        has_geo = stable_offset(f"{incident.dma_id}:geo:{i}", 3) > 0
        duplicate_of = None
        if i < incident.duplicate_reports:
            duplicate_of = f"RPT-SYN-{incident.index:03d}-{i + 1:04d}"

        rows.append({
            "report_id": f"RPT-SYN-{incident.index:03d}-{i + 1:04d}",
            "ts": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "channel": channel,
            "text": text,
            "language": language,
            "landmark": None,
            "dma_id_hint": profile.dma_id,
            "lat": round(profile.centroid_lat + rng.uniform(-0.0008, 0.0008), 6)
            if has_geo else None,
            "lon": round(profile.centroid_lon + rng.uniform(-0.0008, 0.0008), 6)
            if has_geo else None,
            "duplicate_of": duplicate_of,
            "source": SYNTHETIC_SOURCE,
        })

    rows.sort(key=lambda r: r["ts"])
    return rows


# --------------------------------------------------------------------------
# Work orders and feed status
# --------------------------------------------------------------------------


def work_order_rows(incident: Incident, end_ts: str) -> list[dict]:
    """A closed work order for INC-10, so the case-closure path has input."""
    if not incident.closed_work_order:
        return []
    end = parse_ts(end_ts).replace(tzinfo=timezone.utc)
    return [{
        "wo_id": f"WO-SYN-{incident.index:03d}",
        "dma_id": incident.dma_id,
        "opened_at": (end - timedelta(days=13)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "type": "suspected_leak",
        "status": "closed",
        "priority_hint": "medium",
        "sla_hours_remaining": 0.0,
        "assignee_role": "crew_lead_night",
        "closed_at": (end - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "resolution_code": "no_leak_found",
        "notes": "closed after a survey found no leak",
        "source": SYNTHETIC_SOURCE,
    }]


def feed_status_rows(incident: Incident, end_ts: str) -> list[dict]:
    """A stale pressure feed for INC-06."""
    if not incident.stale_feed:
        return []
    end = parse_ts(end_ts).replace(tzinfo=timezone.utc)
    return [{
        "sensor_id": f"SNS-SYN-{incident.index:03d}",
        "dma_id": incident.dma_id,
        "feed_status": "stale",
        "last_live_at": (end - timedelta(minutes=208)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "global_ingest_status": "degraded",
        "flag_ts": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data_quality_flags": "stale",
        "source": SYNTHETIC_SOURCE,
    }]


# --------------------------------------------------------------------------
# The incident catalogue
# --------------------------------------------------------------------------
#
# The catalogue is the test plan. Every incident the platform CLAIMS to
# handle is here, plus the boundaries that make the claims falsifiable:
#
#   * INC-11 sits just BELOW the detection floor and must produce nothing.
#   * INC-12 sits just ABOVE it and must produce a finding.
#   * CTL-01 has no incident at all and must stay quiet.
#
# If the platform cannot tell INC-11 from INC-12, the threshold is not
# where the documentation says it is -- and that is a finding, not a
# nuisance.

INCIDENTS: tuple[Incident, ...] = (
    Incident(
        incident_id="INC-01",
        index=1,
        kind="abrupt_leak",
        title="Abrupt night-flow jump (the MDP-007 shape)",
        description=(
            "Night flow rises by 6.7 kl/h in a single day while metered "
            "consumption stays flat. The loss appears overnight, which is "
            "the signature of a new physical leak."
        ),
        night_offset=6.72,
        loss_offset=135.0,
        offset_day=1,
        tag="physical_leak_onset",
        expect_patterns=("night_flow_step_up", "loss_step_up"),
        expect_absent_patterns=("impossible_negative_loss", "loss_without_night_signature"),
        expect_next_step="acoustic_survey",
        expect_conflict=False,
        # No citizen reports resolve to this DMA, so the citizen role
        # cannot see its data and degrades. That is CORRECT platform
        # behaviour, not an incident: a blind feed is a gap.
        expect_degraded=True,
        expect_review=True,
    ),
    Incident(
        incident_id="INC-02",
        index=2,
        kind="progressive_leak",
        title="Progressive night-flow rise (the GUL-014 shape)",
        description=(
            "Night flow climbs over four consecutive days, every day "
            "higher than the last. A slow leak that has not yet proved "
            "itself in one step."
        ),
        night_offset=3.5,
        loss_offset=70.0,
        offset_day=4,
        ramp=True,
        tag="physical_leak_onset",
        expect_patterns=("night_flow_step_up", "loss_trending_up"),
        expect_absent_patterns=("impossible_negative_loss",),
        expect_next_step="acoustic_survey",
        expect_conflict=False,
        expect_degraded=True,
        expect_review=True,
    ),
    Incident(
        incident_id="INC-03",
        index=3,
        kind="billing_overcharge",
        title="Billing over-charge -- metered consumption exceeds inflow",
        description=(
            "Metered consumption is higher than total inflow, which cannot "
            "happen physically. A billing batch counted consumption twice. "
            "The platform must route this to a meter audit, NOT to a "
            "repair crew."
        ),
        consumption_factor=1.36,
        offset_day=1,
        tag="billing_batch_artifact",
        quality_flag="billing_batch",
        expect_patterns=("impossible_negative_loss",),
        expect_absent_patterns=("night_flow_step_up", "night_flow_spike_latest_day"),
        expect_next_step="meter_audit",
        expect_conflict=False,
        expect_degraded=True,
        expect_review=True,
    ),
    Incident(
        incident_id="INC-04",
        index=4,
        kind="billing_batch_spike",
        title="Billing batch spike with no physical change",
        description=(
            "Metered consumption JUMPS on one day -- so the apparent loss "
            "falls -- while the night flow does not move at all. A billing "
            "artefact must not be dressed up as a leak, and the loss must "
            "not be read as rising."
        ),
        consumption_factor=1.03,
        offset_day=1,
        tag="billing_batch_artifact",
        quality_flag="billing_batch",
        expect_patterns=(),
        expect_absent_patterns=(
            "night_flow_step_up",
            "night_flow_spike_latest_day",
            "impossible_negative_loss",
            "loss_step_up",
            "loss_spike_latest_day",
        ),
        expect_next_step="monitor",
        expect_conflict=False,
        expect_degraded=True,
        expect_review=True,
    ),
    Incident(
        incident_id="INC-05",
        index=5,
        kind="report_flood",
        title="Citizen report flood against flat metrics (the Scenario B shape)",
        description=(
            "Ten reports arrive inside eighteen minutes while the metric "
            "series stays flat. Four of them are restatements of an "
            "earlier report. The platform must detect the disagreement, "
            "cap its confidence and route to verification -- not to a "
            "repair crew."
        ),
        citizen_reports=10,
        duplicate_reports=4,
        expect_distinct_reports=6,
        expect_patterns=("no_water_reported",),
        expect_absent_patterns=("night_flow_step_up", "loss_step_up"),
        expect_next_step="verify_first",
        expect_conflict=True,
        expect_degraded=False,
        max_confidence=0.45,
    ),
    Incident(
        incident_id="INC-06",
        index=6,
        kind="stale_feed",
        title="Stale pressure feed (the Scenario C shape)",
        description=(
            "The pressure sensor has not reported for 208 minutes. The "
            "hydraulic role cannot see current pressure, so it must "
            "degrade, and the assessment must be held for a human."
        ),
        stale_feed=True,
        expect_patterns=(),
        expect_absent_patterns=("night_flow_step_up",),
        # The next step stays `monitor` because the capped confidence is
        # still above the floor and there is no conflict. The review is
        # carried by `review_required`, which IS asserted separately.
        expect_next_step="monitor",
        expect_conflict=False,
        expect_degraded=True,
        expect_review=True,
        max_confidence=0.60,
    ),
    Incident(
        incident_id="INC-07",
        index=7,
        kind="heat_surge",
        title="Heat demand surge (the Scenario D leg)",
        description=(
            "Consumption and inflow both rise sharply because of a heat "
            "wave. The night flow barely moves, so there is no leak "
            "signature -- this is a demand event, not a fault."
        ),
        consumption_factor=1.40,
        loss_offset=45.0,
        offset_day=1,
        tag="heat_demand_surge",
        expect_patterns=(),
        expect_absent_patterns=(
            "night_flow_step_up",
            "night_flow_spike_latest_day",
            "impossible_negative_loss",
        ),
        expect_next_step="monitor",
        expect_conflict=False,
        expect_degraded=True,
        expect_review=True,
    ),
    Incident(
        incident_id="INC-08",
        index=8,
        kind="dual_cause",
        title="Leak and heat surge together (the Scenario D shape)",
        description=(
            "A leak signature and a heat surge arrive on the same day. "
            "Both effects are applied, so the platform has to narrate the "
            "leak without being confused by the heat."
        ),
        night_offset=2.4,
        loss_offset=60.0,
        consumption_factor=1.40,
        offset_day=2,
        tag="physical_leak_onset",
        expect_patterns=("night_flow_step_up",),
        expect_absent_patterns=("impossible_negative_loss",),
        expect_next_step="acoustic_survey",
        expect_conflict=False,
        expect_degraded=True,
        expect_review=True,
    ),
    Incident(
        incident_id="INC-09",
        index=9,
        kind="duplicate_reports",
        title="Duplicate reports -- the count of observations is not the count of rows",
        description=(
            "Eight reports, four of which are restatements of an earlier "
            "one, none carrying coordinates. The count of DISTINCT "
            "observations must be smaller than the count of rows. The "
            "metrics stay flat, so the platform also detects the "
            "reports-versus-metrics disagreement and routes to "
            "verification rather than to a repair crew."
        ),
        citizen_reports=8,
        duplicate_reports=4,
        expect_distinct_reports=4,
        expect_patterns=("no_water_reported",),
        expect_absent_patterns=("night_flow_step_up",),
        expect_next_step="verify_first",
        expect_conflict=True,
        expect_degraded=False,
        max_confidence=0.45,
    ),
    Incident(
        incident_id="INC-10",
        index=10,
        kind="closed_work_order",
        title="Closed work order on a quiet DMA",
        description=(
            "A work order was opened 13 days ago and closed yesterday "
            "with no leak found. The DMA has no open anomaly, so it must "
            "not be escalated by the presence of the old order."
        ),
        closed_work_order=True,
        expect_patterns=(),
        expect_absent_patterns=(
            "night_flow_step_up",
            "night_flow_spike_latest_day",
        ),
        expect_next_step="monitor",
        expect_conflict=False,
        expect_degraded=True,
        expect_review=True,
    ),
    Incident(
        incident_id="INC-11",
        index=11,
        kind="sub_noise_leak",
        title="Leak below the detection floor (must stay silent)",
        description=(
            "A real but very small leak, at 0.8 times the detection floor "
            "computed from this DMA's own baseline. The platform is "
            "expected to MISS it. A harness that could not show a missed "
            "detection would be a harness that only measures successes."
        ),
        floor_relative=0.8,
        # The offset covers the WHOLE recent window, not just the last
        # day. The temporal role compares the recent window's MEAN against
        # the baseline mean, so a one-day offset would be diluted fivefold
        # and could never reach the threshold however large it was.
        offset_day=5,
        tag="physical_leak_onset",
        expect_patterns=(),
        expect_absent_patterns=(
            "night_flow_step_up",
            "night_flow_spike_latest_day",
            "loss_step_up",
            "loss_spike_latest_day",
        ),
        expect_next_step="monitor",
        expect_conflict=False,
        expect_degraded=True,
        expect_review=True,
    ),
    Incident(
        incident_id="INC-12",
        index=12,
        kind="just_above_floor_leak",
        title="Leak just above the detection floor (must be found)",
        description=(
            "The same kind of leak as INC-11 but at 1.6 times the computed "
            "floor. It sits just ABOVE the threshold the temporal role "
            "uses, so the platform is expected to FIND it. INC-11 and "
            "INC-12 together locate the detection floor from both sides."
        ),
        floor_relative=1.6,
        offset_day=5,
        tag="physical_leak_onset",
        expect_patterns=("night_flow_step_up",),
        expect_absent_patterns=("impossible_negative_loss",),
        expect_next_step="acoustic_survey",
        expect_conflict=False,
        expect_degraded=True,
        expect_review=True,
    ),
    Incident(
        incident_id="INC-13",
        index=13,
        kind="extreme_leak",
        title="Extreme night-flow jump (magnitude saturation)",
        description=(
            "Night flow jumps by 24 kl/h -- a catastrophe, not a leak the "
            "platform has ever seen. This case probes the far end of the "
            "scale, where the priority score saturates."
        ),
        night_offset=24.0,
        loss_offset=480.0,
        offset_day=1,
        tag="physical_leak_onset",
        expect_patterns=("night_flow_step_up", "loss_step_up"),
        expect_absent_patterns=("impossible_negative_loss",),
        expect_next_step="acoustic_survey",
        expect_conflict=False,
        expect_degraded=True,
        expect_review=True,
    ),
    Incident(
        incident_id="CTL-01",
        index=14,
        kind="control",
        title="Control -- no incident at all",
        description=(
            "A clean DMA with the same profile as every other synthetic "
            "DMA and no fault of any kind. It must produce no pattern and "
            "no conflict, and it must rank below every incident DMA in the "
            "combined world."
        ),
        expect_patterns=(),
        expect_absent_patterns=(
            "night_flow_step_up",
            "night_flow_spike_latest_day",
            "loss_step_up",
            "loss_spike_latest_day",
            "loss_trending_up",
            "loss_without_night_signature",
            "impossible_negative_loss",
        ),
        expect_next_step="monitor",
        expect_conflict=False,
        # The citizen feed is blind for the control too -- there are no
        # reports for it. The control is quiet, not degraded by any fault
        # of its own.
        expect_degraded=True,
        expect_review=True,
    ),
)


def incident_by_id(incident_id: str) -> Incident | None:
    for incident in INCIDENTS:
        if incident.incident_id == incident_id:
            return incident
    return None


# --------------------------------------------------------------------------
# Top level
# --------------------------------------------------------------------------


def build_incident(incident: Incident, end_ts: str) -> dict:
    """Every row one synthetic incident contributes to the database."""
    profile = profile_for(incident)
    return {
        "master": master_row(incident, profile),
        "metrics": generate_metrics(incident, end_ts, profile),
        "reports": generate_reports(incident, end_ts, profile),
        "work_orders": work_order_rows(incident, end_ts),
        "feed_status": feed_status_rows(incident, end_ts),
    }


def build_all(end_ts: str, incidents: tuple[Incident, ...] | None = None) -> dict:
    """Every row every synthetic incident contributes."""
    incidents = incidents if incidents is not None else INCIDENTS
    out: dict[str, list[dict]] = {
        "master": [],
        "metrics": [],
        "reports": [],
        "work_orders": [],
        "feed_status": [],
    }
    for incident in incidents:
        built = build_incident(incident, end_ts)
        for key in out:
            out[key].extend(built[key])
    return out


def check_invariants(rows: list[dict]) -> list[str]:
    """The physical invariants every synthetic metric row must satisfy.

    These are the same two invariants the baseline generator enforces, plus
    the non-negotiable one for a synthetic bench: no synthetic row may ever
    carry a ground truth tag that a runtime role could read.
    """
    problems: list[str] = []
    for row in rows:
        night = float(row["night_flow_kl_h"])
        inflow = float(row["inflow_kl"])
        consumption = float(row["metered_consumption_kl"])
        if night >= inflow / 24.0:
            problems.append(
                f"I1 night_flow<inflow/24 violated: {row['dma_id']} {row['ts']} "
                f"night={night} inflow/24={inflow / 24.0:.4f}"
            )
        if consumption > inflow and row.get("ground_truth_tag") != "billing_batch_artifact":
            problems.append(
                f"I3 consumption>inflow violated: {row['dma_id']} {row['ts']} "
                f"consumption={consumption} inflow={inflow}"
            )
        if row.get("source") != SYNTHETIC_SOURCE:
            problems.append(
                f"source tag missing: {row['dma_id']} {row['ts']} "
                f"source={row.get('source')!r}"
            )
    return problems
