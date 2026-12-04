"""Hydraulic stress role.

Answers: is this DMA's network under abnormal stress right now?

Signals:
  * pressure events, weighted by severity
  * the pressure level itself, against a nominal operating band
  * an open event that has been running for a long time
  * the feed status of the sensors behind the DMA

The role is the one that carries the STALE-FEED degradation (Scenario C).
When the pressure feed is stale or offline the role must NOT report high
certainty: it keeps the last known values, marks itself degraded, and
lowers its confidence. The rule is simple and absolute -- a stale feed
means we do not know the current pressure, so the role says so rather than
repeating the last reading as if it were current.
"""

from __future__ import annotations

from ..models import Evidence, RoleSignal, clamp, hours_between, mean, parse_ts
from .. import config, storage

# Nominal operating pressure band for a district metered area (kPa).
NOMINAL_PRESSURE_LOW = 140.0
NOMINAL_PRESSURE_HIGH = 250.0

SEVERITY_WEIGHT = {"low": 0.25, "medium": 0.55, "high": 0.85, "critical": 1.0}

# An event still open after this many hours is a sustained condition.
SUSTAINED_EVENT_HOURS = 6.0


def _feed_status(dma_id: str) -> dict | None:
    row = storage.query_one(
        "SELECT * FROM feed_status WHERE dma_id = ? LIMIT 1", (dma_id,)
    )
    return row


def analyse(dma_id: str, events: list[dict] | None = None,
            feed: dict | None = None) -> RoleSignal:
    """Produce the hydraulic signal for one DMA."""
    if events is None:
        events = storage.query(
            "SELECT * FROM pressure_events WHERE dma_id = ? ORDER BY ts_start",
            (dma_id,),
        )
    if feed is None:
        feed = _feed_status(dma_id)

    now = parse_ts(config.PLATFORM_NOW)
    degraded = False
    degrade_reason = ""
    confidence_penalty = 0.0
    flags: list[str] = []
    notes: list[str] = []

    # -- feed status --------------------------------------------------------
    feed_state = "live"
    last_live_at = None
    if feed:
        feed_state = (feed.get("feed_status") or "live").lower()
        last_live_at = feed.get("last_live_at")
        if feed_state in ("stale", "offline"):
            degraded = True
            degrade_reason = f"pressure feed is {feed_state}"
            flags.append(f"feed_{feed_state}")
            notes.append(
                f"pressure feed {feed_state}"
                + (f" (last live {last_live_at})" if last_live_at else "")
                + "; current pressure is unknown, so this signal is damped"
            )
            # A stale feed caps how much this role may claim.
            confidence_penalty = 0.40

    # -- events -------------------------------------------------------------
    active: list[dict] = []
    for ev in events:
        if ev.get("ts_end"):
            continue
        try:
            age = hours_between(parse_ts(ev["ts_start"]), now)
        except (ValueError, KeyError):
            continue
        active.append({**ev, "age_hours": age})
        if age >= SUSTAINED_EVENT_HOURS:
            flags.append("sustained_pressure_event")

    weighted = 0.0
    for ev in events:
        sev = (ev.get("severity") or "low").lower()
        weighted += SEVERITY_WEIGHT.get(sev, 0.25)
        # An event still open at the platform clock is more serious than a
        # closed one.
        if not ev.get("ts_end"):
            weighted += 0.15

    pressures = [
        float(e["pressure_kpa"])
        for e in events
        if e.get("pressure_kpa") is not None
    ]
    min_pressure = min(pressures) if pressures else None

    # -- score --------------------------------------------------------------
    score = 0.0
    if active:
        score += 0.50
    score += clamp(weighted / 2.5, 0.0, 0.40)

    if min_pressure is not None:
        if min_pressure < NOMINAL_PRESSURE_LOW:
            # Below the nominal band: more deficit is worse.
            deficit = clamp(
                (NOMINAL_PRESSURE_LOW - min_pressure) / NOMINAL_PRESSURE_LOW, 0.0, 1.0
            )
            score += 0.35 * deficit
            flags.append("pressure_below_nominal")
        elif min_pressure > NOMINAL_PRESSURE_HIGH:
            score += 0.10
            flags.append("pressure_above_nominal")
    score = round(clamp(score, 0.0, 1.0), 3)

    # -- confidence ---------------------------------------------------------
    if not events:
        confidence = 0.20
        notes.append("no pressure events recorded for this DMA")
    else:
        base = 0.35 + 0.15 * len(active) + (0.25 if min_pressure is not None else 0.0)
        confidence = clamp(base, 0.0, 0.90)
    if degraded:
        confidence = min(confidence, config.STALE_CONF_CAP_MAX)
    confidence = round(clamp(confidence - confidence_penalty, 0.0, 0.95), 3)

    # -- evidence -----------------------------------------------------------
    evidence = [
        Evidence(
            key="pressure_events",
            label="Pressure events",
            value=len(events),
            detail=(
                f"{len(active)} still open; "
                + (
                    ", ".join(
                        f"{e['event_id']} {e.get('severity')} @{e.get('pressure_kpa')}kPa"
                        for e in events
                    )
                    or "none"
                )
            ),
            source="pressure_events",
        ),
        Evidence(
            key="min_pressure",
            label="Lowest pressure (kPa)",
            value=round(min_pressure, 1) if min_pressure is not None else "n/a",
            detail=(
                f"nominal band {NOMINAL_PRESSURE_LOW:.0f}-{NOMINAL_PRESSURE_HIGH:.0f} kPa"
                + (
                    f"; mean {mean(pressures):.1f} kPa"
                    if pressures
                    else ""
                )
            ),
            source="pressure_events",
        ),
        Evidence(
            key="feed_status",
            label="Feed status",
            value=feed_state,
            detail=(
                f"last live {last_live_at}" if last_live_at
                else "no sensor feed record"
            ),
            source="feed_status",
        ),
    ]

    if active:
        notes.append(
            "open event(s): "
            + ", ".join(
                f"{e['event_id']} open {e['age_hours']:.1f}h ({e.get('severity')})"
                for e in active
            )
        )

    return RoleSignal(
        role="hydraulic_stress",
        dma_id=dma_id,
        score=score,
        confidence=confidence,
        patterns=flags,
        evidence=evidence,
        metrics={
            "events": len(events),
            "active_events": len(active),
            "min_pressure_kpa": min_pressure,
            "feed_status": feed_state,
            "last_live_at": last_live_at,
        },
        degraded=degraded,
        degrade_reason=degrade_reason,
        notes="; ".join(notes),
    )
