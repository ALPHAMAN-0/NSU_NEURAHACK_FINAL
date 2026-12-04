"""Resilience demonstration for the five failure conditions.

Run:  python -m app.resilience.verify_resilience

The problem statement (section 10) names five conditions and asks the team
to demo at least one. We demo all five, and the method matters more than
the count: every condition below is INDUCED on a real database and the
platform's response is MEASURED. Nothing here asserts that the platform
"handles" something -- each check reads a value the platform actually
produced while the failure was live.

    Condition                     How it is induced
    ----------------------------- ---------------------------------------
    Model service unavailable     The whole fusion policy is made to raise.
    Invalid ingest                The pack's invalid_ingest.csv is loaded
                                  separately; every row must be rejected
                                  and logged.
    Low confidence                The confidence floor is raised so the
                                  platform must refuse to auto-dispatch.
    DB / cache issue              The ranking computation is made to fail
                                  and the queue is asked for anyway.
    One role down                 A single role's data source is removed
                                  and the remaining roles must fuse.

Every induction is undone before the next one, and the baseline ranking is
re-measured at the end to prove the demonstrations left no residue.
"""

from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

# Run this gate against its own throwaway database, so the demo database
# -- the submission artefact -- is never mutated by verification. This
# MUST happen before the first `app` import: `app/config.py` reads
# NRW_DB_PATH at import time, and `app/storage.py` caches its connection
# per thread, so redirecting later would be a no-op.
#
# This gate replays scenarios and injects faults, so it mutates more than
# the others did.
from app.ingest.gate_db import use_gate_db  # noqa: E402

use_gate_db("resilience")

from app import config, storage                      # noqa: E402
from app.api import ranking, scenarios                # noqa: E402
from app.fusion import policy                         # noqa: E402
from app.ingest import loader                         # noqa: E402
from app.roles import citizen_nlp, hydraulic_stress, temporal_nrw  # noqa: E402

PASS = "\033[92mPASS\033[0m"
FAIL = "\033[91mFAIL\033[0m"
_results: list[tuple[bool, str]] = []


def _force_utf8_stdout() -> None:
    """Make the console able to print Bangla.

    Several gates print Bangla text (the citizen NLP classification cases
    and the operator alerts). On a Windows console the default encoding is
    cp1252, which cannot represent those characters, and the print
    raises UnicodeEncodeError -- so the gate crashes on a perfectly good
    result.

    Setting PYTHONIOENCODING inside __main__ is too late: the stream is
    already bound by then. Reconfiguring the stream itself is the fix.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def check(ok: bool, label: str, detail: str = "") -> bool:
    _results.append((ok, label))
    mark = PASS if ok else FAIL
    line = f"[{mark}] {label}"
    if detail:
        line += f"\n        {detail}"
    print(line)
    return ok


def section(title: str) -> None:
    print()
    print("-" * 74)
    print(title)
    print("-" * 74)


def baseline_order() -> list[str]:
    """The ranked DMA ids from a healthy fusion run."""
    return [a.dma_id for a in policy.fuse_all()]


# ===========================================================================
# 1. Model service unavailable -> fallback ranker + manual review flag
# ===========================================================================

def demo_model_unavailable() -> None:
    section("1. Model service unavailable  (fallback ranker + manual review)")

    healthy = policy.fuse_all()
    check(
        all(a.confidence > config.CONF_FLOOR for a in healthy[:2]),
        "before the failure the top assessments are above the confidence floor",
        f"top confidence={healthy[0].confidence:.2f}",
    )

    # INDUCE: make the fusion policy raise, exactly as a missing model
    # file or a broken dependency would.
    original = policy.fuse_all

    def broken_fuse_all():
        raise RuntimeError(
            "model service unavailable: the scoring model could not be loaded"
        )

    policy.fuse_all = broken_fuse_all
    try:
        snap = ranking.SERVICE.compute(force=True)
    finally:
        policy.fuse_all = original

    check(
        snap.mode == ranking.MODE_FALLBACK,
        "the platform falls back instead of going dark",
        f"mode={snap.mode}",
    )
    check(
        len(snap.assessments) == len(healthy),
        "the fallback still produces a full queue",
        f"{len(snap.assessments)} assessments vs {len(healthy)} healthy",
    )
    check(
        all(a.degraded for a in snap.assessments),
        "every fallback assessment is marked degraded",
    )
    check(
        all(a.next_step == "manual_review" for a in snap.assessments),
        "every fallback item routes to manual review, not to a crew",
        f"next_step={sorted({a.next_step for a in snap.assessments})}",
    )
    check(
        all(a.confidence <= config.CONF_DEGRADED for a in snap.assessments),
        "the fallback never claims high confidence",
        f"max confidence={max(a.confidence for a in snap.assessments):.2f} "
        f"(ceiling {config.CONF_DEGRADED:.2f})",
    )
    check(
        "fallback" in snap.note.lower() or "fallback" in snap.policy_version,
        "the response says it came from the fallback path",
        f"note={snap.note!r}",
    )
    check(
        bool(snap.error),
        "the underlying error is surfaced, not swallowed",
        f"error={snap.error!r}",
    )


# ===========================================================================
# 2. Invalid ingest -> reject + log
# ===========================================================================

def demo_invalid_ingest() -> None:
    section("2. Invalid ingest  (reject + log)")

    before = storage.query_one(
        "SELECT COUNT(*) AS n FROM ingest_rejects"
    )["n"]
    rows_before = storage.query_one(
        "SELECT COUNT(*) AS n FROM dma_metrics"
    )["n"]

    # The starter pack ships a file of rows that MUST be rejected. We load
    # it separately, exactly as the problem statement asks (it is
    # deliberately not part of the baseline load).
    result = loader.run_invalid_ingest_test()
    total = int(result.get("rows", 0))
    rejected = int(result.get("rejected", 0))
    not_rejected = [
        d for d in result.get("detail", []) if d["reason_code"] == "NOT_REJECTED"
    ]

    check(
        rejected > 0,
        "the invalid rows are rejected",
        f"rejected={rejected} of {total}",
    )
    check(
        rejected == total and not not_rejected,
        "EVERY invalid row is rejected, none is accepted",
        f"rejected={rejected} of {total}, accepted={len(not_rejected)}",
    )

    after = storage.query_one(
        "SELECT COUNT(*) AS n FROM ingest_rejects"
    )["n"]
    check(
        after > before,
        "every rejection is written to the reject log",
        f"rejects {before} -> {after}",
    )

    logged = storage.query(
        "SELECT * FROM ingest_rejects ORDER BY id DESC LIMIT 10"
    )
    check(
        bool(logged) and all(r.get("reason_code") for r in logged),
        "each logged rejection carries a machine-readable reason code",
        f"codes={sorted({r.get('reason_code') for r in logged})}",
    )
    check(
        all(r.get("detail") or r.get("field") for r in logged),
        "each rejection says which field was wrong",
    )

    # The rejections must not have touched the data.
    rows_after = storage.query_one(
        "SELECT COUNT(*) AS n FROM dma_metrics"
    )["n"]
    check(
        rows_after == rows_before,
        "no rejected row reached the metrics table",
        f"{rows_before} -> {rows_after} rows",
    )

    stray = storage.query(
        "SELECT COUNT(*) AS n FROM dma_metrics WHERE source = 'invalid_ingest_test'"
    )[0]["n"]
    check(stray == 0, "no probe rows are left in the metrics table",
          f"{stray} rows")


# ===========================================================================
# 3. Low confidence -> human review, no auto-dispatch
# ===========================================================================

def demo_low_confidence() -> None:
    section("3. Low confidence  (human review, no auto-dispatch)")

    # The policy's own conflict case: Scenario B's report flood lands at
    # 0.45, which is ABOVE the 0.35 floor. That is the interesting case:
    # a conflict has to force review on its own.
    scenarios.reset()
    scenarios.replay("B")
    try:
        assessments = policy.fuse_all()
    finally:
        scenarios.reset()

    conflicted = [a for a in assessments if a.conflicts]
    check(bool(conflicted), "the report-flood scenario produces a conflict",
          f"{len(conflicted)} conflicted")

    if conflicted:
        worst = conflicted[0]
        check(
            worst.confidence <= config.CONFLICT_CONF_CAP,
            "a conflict caps the confidence",
            f"confidence={worst.confidence:.2f} cap={config.CONFLICT_CONF_CAP:.2f}",
        )
        check(
            worst.review_required,
            "a conflict forces review even when the confidence is above the floor",
            f"confidence={worst.confidence:.2f} floor={config.CONF_FLOOR:.2f} "
            f"review_required={worst.review_required}",
        )
        check(
            worst.next_step == "verify_first",
            "the conflicted item goes to verification, not to a repair crew",
            f"next_step={worst.next_step}",
        )
        check(
            bool(worst.review_reason),
            "the operator is told WHY it is held",
            f"reason={worst.review_reason[:110]}",
        )
        check(
            bool(worst.alternatives),
            "the alternatives that were considered are shown",
            f"{len(worst.alternatives)} alternatives",
        )

    # And the floor itself: a genuinely low-confidence item must never be
    # auto-dispatched either.
    original_floor = config.CONF_FLOOR
    config.CONF_FLOOR = 0.90
    try:
        capped = policy.fuse_all()
    finally:
        config.CONF_FLOOR = original_floor

    held = [a for a in capped if a.review_required]
    check(
        len(held) == len(capped),
        "raising the floor above every confidence holds every item for review",
        f"{len(held)}/{len(capped)} held",
    )
    check(
        all(a.next_step in ("verify_first", "manual_review") for a in held),
        "a held item is never routed straight to a repair crew",
        f"next_steps={sorted({a.next_step for a in held})}",
    )


# ===========================================================================
# 4. DB / cache issue -> retry, cached snapshot, degraded read-only UI
# ===========================================================================

def demo_db_cache_issue() -> None:
    section("4. DB / cache issue  (cached snapshot, degraded read-only UI)")

    ranking.SERVICE.invalidate()
    good = ranking.SERVICE.compute(force=True)
    check(good.mode == ranking.MODE_FULL, "a healthy snapshot is taken first",
          f"mode={good.mode}")

    # Now make the fresh computation fail, which is what a dead database
    # looks like from the ranking service's point of view.
    #
    # The failure is induced the way it happens in production: the cached
    # snapshot's TTL expires and the service tries to recompute. (A
    # forced recompute is a different thing -- it deliberately asks for
    # fresh data and must not serve stale data instead.) So we age the
    # snapshot past its TTL rather than deleting it.
    original = policy.fuse_all

    def broken_fuse_all():
        raise sqlite3.OperationalError("unable to open database file")

    good_snapshot = ranking.SERVICE._snapshot
    ranking.SERVICE._snapshot = ranking.Snapshot(
        assessments=good_snapshot.assessments,
        mode=good_snapshot.mode,
        computed_at=good_snapshot.computed_at - ranking.SNAPSHOT_TTL_SECONDS - 1,
        policy_version=good_snapshot.policy_version,
        pipeline_version=good_snapshot.pipeline_version,
        note=good_snapshot.note,
    )

    policy.fuse_all = broken_fuse_all
    try:
        cached = ranking.SERVICE.compute(force=False)
    finally:
        policy.fuse_all = original

    check(
        cached.mode == ranking.MODE_CACHED,
        "the last known good snapshot is served instead of an error",
        f"mode={cached.mode}",
    )
    check(
        len(cached.assessments) == len(good.assessments),
        "the cached queue is complete, not truncated",
        f"{len(cached.assessments)} items",
    )
    check(
        cached.age_seconds() < 300,
        "the cached snapshot is recent, not stale garbage",
        f"age={cached.age_seconds():.1f}s",
    )
    check(
        bool(cached.error),
        "the read-only failure is disclosed to the operator",
        f"error={cached.error[:90]}",
    )
    check(
        "cached" in cached.note.lower() or "last known good" in cached.note.lower(),
        "the note explains that this is a cached result",
        f"note={cached.note!r}",
    )

    # With no snapshot at all, the platform must still serve a queue.
    ranking.SERVICE.invalidate()
    policy.fuse_all = broken_fuse_all
    try:
        degraded = ranking.SERVICE.compute(force=False)
    finally:
        policy.fuse_all = original
        ranking.SERVICE.invalidate()

    check(
        degraded.mode == ranking.MODE_FALLBACK,
        "with no cache to fall back on, the rules-only ranker takes over",
        f"mode={degraded.mode}",
    )
    check(
        len(degraded.assessments) > 0,
        "the degraded read-only queue is still populated",
        f"{len(degraded.assessments)} items",
    )


# ===========================================================================
# 5. One role down -> fuse the remaining roles, surface the gap
# ===========================================================================

def demo_one_role_down() -> None:
    section("5. One role down  (fuse the rest, surface the gap)")

    from app.models import RoleSignal

    healthy = policy.fuse_all()
    healthy_count = len(healthy)

    # INDUCE: take the citizen report feed away entirely. The NLP role has
    # nothing to read, which is exactly what a dead feed looks like.
    original_analyse = citizen_nlp.analyse

    def blind_analyse(dma_id=None, reports=None):
        # Return a degraded signal rather than raising: a role that cannot
        # see its data must say so, not crash the pipeline.
        return RoleSignal(
            role="citizen_nlp",
            dma_id=dma_id or "",
            score=0.0,
            confidence=0.0,
            degraded=True,
            degrade_reason="the citizen report feed is unavailable",
            patterns=[],
            metrics={"reports": 0},
            evidence=[],
            notes=["the citizen report feed did not return any data",
                   "this role did not contribute to the assessment"],
        )

    citizen_nlp.analyse = blind_analyse
    try:
        degraded = policy.fuse_all()
    finally:
        citizen_nlp.analyse = original_analyse

    check(
        len(degraded) == healthy_count,
        "the queue still contains every DMA",
        f"{len(degraded)} items",
    )
    check(
        all(a.degraded for a in degraded),
        "every assessment is marked degraded",
    )
    check(
        all("citizen_nlp" in a.degraded_roles for a in degraded),
        "the missing role is NAMED in the degradation",
        f"degraded_roles={sorted({r for a in degraded for r in a.degraded_roles})}",
    )
    check(
        all(
            any(f["role"] == "citizen_nlp" and f.get("degraded")
                for f in a.factor_breakdown)
            for a in degraded
        ),
        "the breakdown shows the role contributed at reduced weight",
    )
    check(
        all(a.confidence <= config.CONF_DEGRADED for a in degraded),
        "a missing role caps the confidence",
        f"max confidence={max(a.confidence for a in degraded):.2f} "
        f"(ceiling {config.CONF_DEGRADED:.2f})",
    )
    check(
        all(a.review_required for a in degraded),
        "a degraded assessment is held for a human",
    )
    check(
        all("citizen_nlp" in a.review_reason for a in degraded),
        "the review reason names the role that could not see its data",
        f"reason={degraded[0].review_reason[:150]}",
    )
    check(
        not any("citizen reports" in c for a in degraded for c in a.conflicts),
        "a blind role does not manufacture a conflict about missing reports",
        f"conflicts={[c[:60] for a in degraded for c in a.conflicts][:3]}",
    )
    check(
        any(a.priority_score > 0 for a in degraded),
        "the remaining roles still contribute to the priority score",
        f"top priority={max(a.priority_score for a in degraded):.3f}",
    )


def demo_three_roles_down() -> None:
    section("6. Three roles down  (only one contributor survives)")

    from app.models import RoleSignal

    healthy = policy.fuse_all()
    healthy_count = len(healthy)

    # INDUCE: take down three of the four roles at once. Only the
    # impact_ranker survives, so the assessment rests on a single
    # contributor -- the worst case the fusion policy can meet.
    #
    # This was previously reasoned about but never measured. The rule it
    # exercises is app/fusion/policy.py: fewer than two contributing roles
    # caps confidence at 0.50, independently of any single-role
    # degradation.
    def blind(role: str, reason: str):
        def analyse(dma_id=None, reports=None):
            return RoleSignal(
                role=role,
                dma_id=dma_id or "",
                score=0.0,
                confidence=0.0,
                degraded=True,
                degrade_reason=reason,
                patterns=[],
                metrics={},
                evidence=[],
                notes=[reason],
            )
        return analyse

    originals = (
        citizen_nlp.analyse,
        hydraulic_stress.analyse,
        temporal_nrw.analyse,
    )
    citizen_nlp.analyse = blind("citizen_nlp", "the citizen report feed is unavailable")
    hydraulic_stress.analyse = blind(
        "hydraulic_stress", "the pressure feed is unavailable"
    )
    temporal_nrw.analyse = blind("temporal_nrw", "the metric series is unavailable")
    try:
        degraded = policy.fuse_all()
    finally:
        (
            citizen_nlp.analyse,
            hydraulic_stress.analyse,
            temporal_nrw.analyse,
        ) = originals

    check(
        len(degraded) == healthy_count,
        "the queue still contains every DMA",
        f"{len(degraded)} items",
    )
    check(
        all(a.degraded for a in degraded),
        "every assessment is marked degraded",
    )
    check(
        all(a.review_required for a in degraded),
        "every assessment is held for a human",
    )
    check(
        all(a.confidence <= 0.50 for a in degraded),
        "a single surviving contributor caps the confidence",
        f"max confidence={max(a.confidence for a in degraded):.2f}",
    )
    check(
        all(a.confidence <= config.CONF_DEGRADED for a in degraded),
        "the cap holds even below the single-role degradation ceiling",
        f"max confidence={max(a.confidence for a in degraded):.2f} "
        f"(ceiling {config.CONF_DEGRADED:.2f})",
    )
    check(
        all(
            {"citizen_nlp", "hydraulic_stress", "temporal_nrw"}
            <= set(a.degraded_roles)
            for a in degraded
        ),
        "all three downed roles are NAMED in the degradation",
        f"degraded_roles={sorted({r for a in degraded for r in a.degraded_roles})}",
    )
    check(
        all(
            "citizen_nlp" in a.review_reason
            and "temporal_nrw" in a.review_reason
            for a in degraded
        ),
        "the review reason names the roles that could not see their data",
        f"reason={degraded[0].review_reason[:150]}",
    )
    check(
        not any(a.conflicts for a in degraded),
        "downed roles do not manufacture a conflict out of missing data",
        f"conflicts={[c[:60] for a in degraded for c in a.conflicts][:3]}",
    )
    check(
        all(a.next_step != "dispatch" for a in degraded),
        "no assessment asks for a dispatch while three roles are down",
        f"next_steps={sorted({a.next_step for a in degraded})}",
    )


# ===========================================================================

def main() -> int:
    _force_utf8_stdout()
    print("=" * 74)
    print("RESILIENCE VERIFICATION")
    print("=" * 74)
    print(f"\n  data pack: {config.DATA_PACK}")
    print(f"  database:  {config.DB_PATH}")

    # Load the baseline into this gate's OWN throwaway database. This
    # gate replays scenarios and injects faults, so it mutates heavily;
    # it must not borrow the demo database to do that.
    storage.reset_database()
    loader.load_all()

    before = baseline_order()

    demo_model_unavailable()
    demo_invalid_ingest()
    demo_low_confidence()
    demo_db_cache_issue()
    demo_one_role_down()
    demo_three_roles_down()

    # -- no residue ---------------------------------------------------------
    section("Residue check")
    ranking.SERVICE.invalidate()
    after = baseline_order()
    check(
        before == after,
        "the demonstrations left the ranking unchanged",
        f"before={before}\n        after ={after}",
    )

    overlays = storage.query(
        "SELECT COUNT(*) AS n FROM dma_metrics WHERE source = 'scenario_overlay'"
    )[0]["n"]
    check(overlays == 0, "no scenario overlay rows are left behind",
          f"{overlays} rows")

    print()
    passed = sum(1 for ok, _ in _results if ok)
    failed = len(_results) - passed
    print("=" * 74)
    print(f"RESILIENCE GATE: {passed} passed, {failed} failed")
    print("=" * 74)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    sys.exit(main())
