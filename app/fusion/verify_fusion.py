"""Fusion layer verification.

Run:  python -m app.fusion.verify_fusion

Checks the behaviour that the problem statement actually demands:
  1. Every DMA gets an assessment with a priority score and a confidence.
  2. priority_score and confidence are genuinely different things.
  3. The ranking puts the right DMAs at the top on the baseline data.
  4. Scenario A (billing spike) does NOT look like a leak.
  5. Scenario B (report flood vs flat metrics) produces a CONFLICT and the
     confidence is capped.
  6. Scenario C (stale feed) produces a DEGRADED assessment with reduced
     confidence.
  7. The rules-only fallback still produces a usable ranking.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

# Run this gate against its own throwaway database, so the demo database
# -- the submission artefact -- is never mutated by verification. This
# MUST happen before the first `app` import: `app/config.py` reads
# NRW_DB_PATH at import time, and `app/storage.py` caches its connection
# per thread, so redirecting later would be a no-op.
from app.ingest.gate_db import use_gate_db  # noqa: E402

use_gate_db("fusion")

from app import config, storage  # noqa: E402
from app.fusion import fallback, policy  # noqa: E402
from app.ingest import loader  # noqa: E402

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


def show(assessments) -> None:
    print("  rank  dma            priority  conf   review  degraded  patterns")
    for i, a in enumerate(assessments, 1):
        print(
            f"  {i:>4}  {a.dma_id:<13} {a.priority_score:>8.3f}  "
            f"{a.confidence:>5.3f}  {str(a.review_required):<6}  "
            f"{str(a.degraded):<8}  {', '.join(a.risk_patterns[:3])}"
        )
    print()


def main() -> int:
    _force_utf8_stdout()
    print("=" * 74)
    print("FUSION LAYER VERIFICATION")
    print("=" * 74)
    print()

    storage.reset_database()
    loader.load_all()
    print()

    # -- 1 & 2: assessments exist -----------------------------------------
    print("-" * 74)
    print("Baseline assessment")
    print("-" * 74)
    assessments = policy.fuse_all()
    show(assessments)

    check(
        len(assessments) == 8,
        "every DMA gets an assessment",
        f"{len(assessments)} assessments",
    )
    check(
        all(0.0 <= a.priority_score <= 1.0 for a in assessments),
        "every priority score is in [0, 1]",
    )
    check(
        all(0.0 <= a.confidence <= 1.0 for a in assessments),
        "every confidence is in [0, 1]",
    )

    # The two numbers must not be the same number.
    same = [a.dma_id for a in assessments if a.priority_score == a.confidence]
    check(
        not same,
        "priority_score and confidence are distinct quantities",
        f"identical for: {same}" if same else "all 8 differ",
    )

    # -- 3: ranking sanity -------------------------------------------------
    by_dma = {a.dma_id: a for a in assessments}
    top = max(assessments, key=lambda a: a.priority_score)
    check(
        top.dma_id in ("DMA-GUL-014", "DMA-MDP-007"),
        "the two leaking DMAs rank at the top on the baseline data",
        f"top={top.dma_id} ({top.priority_score:.3f})",
    )
    check(
        by_dma["DMA-GUL-014"].priority_score
        > by_dma["DMA-MOT-012"].priority_score,
        "a leaking DMA outranks a quiet one",
        f"GUL={by_dma['DMA-GUL-014'].priority_score:.3f} "
        f"MOT={by_dma['DMA-MOT-012'].priority_score:.3f}",
    )
    check(
        all(a.evidence for a in assessments),
        "every assessment carries evidence",
    )
    check(
        all(a.data_state.get('policy_version') == config.POLICY_VERSION for a in assessments),
        "every assessment carries the policy version",
    )
    print()

    # -- 4: Scenario A (billing spike) -------------------------------------
    print("-" * 74)
    print("Scenario A: billing-batch spike (must NOT read as a leak)")
    print("-" * 74)
    loader.load_dma_metrics(
        source_file="dma_metrics_overlay.csv", source="scenario_overlay"
    ) if False else None
    # Load the overlay with the right path.
    from app import config as cfg
    import csv
    from pathlib import Path

    overlay = cfg.SCENARIOS_DIR / "scenario_a_billing_spike" / "dma_metrics_overlay.csv"
    with overlay.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    storage.insert_many(
        "dma_metrics",
        [
            {
                "dma_id": r["dma_id"].strip(),
                "ts": r["ts"],
                "metered_consumption_kl": float(r["metered_consumption_kl"]),
                "night_flow_kl_h": float(r["night_flow_kl_h"]),
                "inflow_kl": float(r["inflow_kl"]),
                "data_quality_flags": r["data_quality_flags"],
                "ground_truth_tag": r.get("ground_truth_tag") or None,
                "source": "scenario_overlay",
            }
            for r in rows
        ],
    )
    jtr = policy.fuse_dma("DMA-JTR-002")
    print(f"  JTR-002 priority={jtr.priority_score:.3f} confidence={jtr.confidence:.3f}")
    print(f"  patterns: {jtr.risk_patterns}")
    print(f"  next_step: {jtr.next_step} -- {jtr.next_step_reason[:120]}")
    print()
    check(
        "impossible_negative_loss" in jtr.risk_patterns
        or "loss_without_night_signature" in jtr.risk_patterns,
        "the billing spike is flagged as a non-leak signature",
        f"patterns={jtr.risk_patterns}",
    )
    check(
        jtr.next_step == "meter_audit",
        "the billing spike routes to a meter audit, not a repair crew",
        f"next_step={jtr.next_step} owner={jtr.suggested_owner_role}",
    )
    check(
        "night_flow_step_up" not in jtr.risk_patterns
        and "night_flow_spike_latest_day" not in jtr.risk_patterns,
        "the billing spike does NOT claim a night-flow leak signature",
        f"patterns={jtr.risk_patterns}",
    )
    print()

    # -- 5: Scenario B (report flood vs flat metrics) ----------------------
    print("-" * 74)
    print("Scenario B: report flood against flat metrics (must CONFLICT)")
    print("-" * 74)
    burst = cfg.SCENARIOS_DIR / "scenario_b_report_flood" / "citizen_reports_burst.csv"
    loader.load_citizen_reports(
        source_file="citizen_reports_burst.csv",
        source="scenario_overlay",
        base_dir=cfg.SCENARIOS_DIR / "scenario_b_report_flood",
    )
    dhn = policy.fuse_dma("DMA-DHN-003")
    print(f"  DHN-003 priority={dhn.priority_score:.3f} confidence={dhn.confidence:.3f}")
    print(f"  review_required={dhn.review_required}")
    print(f"  conflicts: {dhn.conflicts}")
    print(f"  alternatives: {[a['label'] for a in dhn.alternatives]}")
    print()
    check(
        len(dhn.conflicts) > 0,
        "the report-vs-metrics disagreement is detected as a conflict",
        f"{len(dhn.conflicts)} conflict(s)",
    )
    check(
        dhn.confidence <= config.CONFLICT_CONF_CAP,
        "conflict caps the confidence",
        f"confidence={dhn.confidence} cap={config.CONFLICT_CONF_CAP}",
    )
    check(
        dhn.review_required or dhn.confidence < config.CONF_DEGRADED,
        "the conflict pushes the assessment below the auto-dispatch band",
        f"confidence={dhn.confidence} review_required={dhn.review_required}",
    )
    check(
        len(dhn.alternatives) > 0,
        "alternative explanations are offered",
        f"{len(dhn.alternatives)} alternatives",
    )
    check(
        len(dhn.human_decisions) > 0,
        "the assessment states what was left for a person to decide",
        f"{len(dhn.human_decisions)} decisions",
    )
    check(
        any("side" in d for d in dhn.human_decisions),
        "a conflicted assessment says the platform refuses to pick a side",
        "; ".join(dhn.human_decisions[:1]),
    )
    print()

    # -- 6: Scenario C (stale feed) ----------------------------------------
    print("-" * 74)
    print("Scenario C: stale pressure feed (must DEGRADE)")
    print("-" * 74)
    import json

    feed_path = cfg.SCENARIOS_DIR / "scenario_c_stale_pressure" / "pressure_feed_status.json"
    payload = json.loads(feed_path.read_text(encoding="utf-8"))
    storage.insert_many(
        "feed_status",
        [
            {
                "sensor_id": s["sensor_id"],
                "dma_id": s.get("dma_id"),
                "feed_status": s.get("feed_status"),
                "last_live_at": s.get("last_live_at"),
                "global_ingest_status": payload.get("global_ingest_status"),
                "flag_ts": cfg.PLATFORM_NOW,
                "data_quality_flags": "stale",
                "source": "scenario_overlay",
            }
            for s in payload.get("sensors", [])
        ],
    )
    gul = policy.fuse_dma("DMA-GUL-014")
    print(f"  GUL-014 priority={gul.priority_score:.3f} confidence={gul.confidence:.3f}")
    print(f"  degraded={gul.degraded}  review_required={gul.review_required}")
    print(f"  patterns: {gul.risk_patterns}")
    print()
    check(
        gul.degraded,
        "a stale feed degrades the assessment",
        f"degraded={gul.degraded}",
    )
    check(
        gul.confidence <= config.STALE_CONF_CAP_MAX,
        "a stale feed caps the confidence",
        f"confidence={gul.confidence} cap={config.STALE_CONF_CAP_MAX}",
    )
    check(
        any("stale" in p for p in gul.risk_patterns),
        "the stale feed is visible in the patterns",
        f"patterns={gul.risk_patterns}",
    )
    print()

    # -- 7: fallback --------------------------------------------------------
    print("-" * 74)
    print("Rules-only fallback")
    print("-" * 74)
    fb = fallback.fallback_rank()
    show(fb)
    check(
        len(fb) == 8,
        "the fallback ranks every DMA",
        f"{len(fb)} assessments",
    )
    check(
        all(a.degraded for a in fb),
        "every fallback assessment is marked degraded",
    )
    check(
        all(a.confidence <= 0.50 for a in fb),
        "the fallback never claims high confidence",
        f"max={max(a.confidence for a in fb):.2f}",
    )
    check(
        all(a.priority_score > 0 for a in fb),
        "the fallback produces a usable ranking",
        f"min={min(a.priority_score for a in fb):.2f}",
    )
    check(
        any("fallback" in a.data_state.get("policy_version", "") for a in fb),
        "the fallback is labelled in the policy version",
    )
    print()

    passed = sum(1 for ok, _ in _results if ok)
    failed = len(_results) - passed
    print("=" * 74)
    print(f"FUSION GATE: {passed} passed, {failed} failed")
    print("=" * 74)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    sys.exit(main())
