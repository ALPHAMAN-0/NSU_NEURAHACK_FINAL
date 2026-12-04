"""Verification for the citizen NLP role.

Run:  python -m app.roles.verify_nlp

Checks:
  1. Symptom classification on Bangla / English / Banglish text.
  2. Gazetteer resolution, including longest-alias-wins.
  3. Scenario B: the ten-report burst must collapse to a small number of
     clusters, NOT ten, and must NOT merge the Bangla and English reports
     into separate fake "different fault" groups.
  4. Duplicate collapse: RPT-1003 duplicates RPT-1001.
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

use_gate_db("nlp")

from app import storage  # noqa: E402
from app.roles import citizen_nlp  # noqa: E402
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


def main() -> int:
    _force_utf8_stdout()
    print("=" * 74)
    print("CITIZEN NLP VERIFICATION")
    print("=" * 74)
    print()

    storage.reset_database()
    loader.load_all()
    print()

    # -- 1. symptom classification ---------------------------------------
    print("-" * 74)
    print("Stage 1: symptom classification")
    print("-" * 74)
    cases = [
        ("মোহাম্মদপুর বেড়িবাধে পানির চাপ খুব কম", "low_pressure"),
        ("Low pressure near Beribadh WASA line", "low_pressure"),
        ("Mirpur 10 e shower e pani kom", "low_pressure"),
        ("ধানমন্ডি ২৭-এ পানি নেই", "no_water"),
        ("Dhanmondi 27 no water", "no_water"),
        ("চাপ একদম কম", "low_pressure"),
        ("WASA line dry Dhanmondi 27", "no_water"),
        ("ধানমন্ডি ২৭ জলাবদ্ধতা না পানি নেই", "no_water"),
        ("low pressure dhanmondi", "low_pressure"),
        ("help dhanmondi water", "unknown"),
        ("পানি ঘোলা", "quality"),
    ]
    all_ok = True
    for text, expected in cases:
        tag, hits = citizen_nlp.classify_symptom(text)
        ok = tag == expected
        all_ok &= ok
        mark = "ok " if ok else "BAD"
        print(f"  {mark} {tag:<14} (want {expected:<14}) {text[:44]}")
    check(all_ok, "every symptom case classifies correctly", "")
    print()

    # -- 2. gazetteer resolution -----------------------------------------
    print("-" * 74)
    print("Gazetteer resolution")
    print("-" * 74)
    gaz = citizen_nlp.Gazetteer.load()
    check(
        len(gaz.entries) == 8,
        "gazetteer loads all 8 landmarks",
        f"{len(gaz.entries)} entries, {len(gaz.alias_map)} aliases",
    )

    dma, status = gaz.resolve("ধানমন্ডি ২৭-এ পানি নেই", "Dhanmondi 27")
    check(
        dma == "DMA-DHN-003" and status == "resolved",
        "Bangla landmark resolves to its DMA",
        f"dma={dma} status={status}",
    )

    dma, status = gaz.resolve("Dhanmondi Road 27 no water", None)
    check(
        dma == "DMA-DHN-003",
        "longest alias wins (Dhanmondi Road 27 over Dhanmondi)",
        f"dma={dma}",
    )

    dma, status = gaz.resolve("somewhere with no landmark at all", None)
    check(
        dma is None and status == "unresolved",
        "an unknown landmark is unresolved, never guessed",
        f"dma={dma} status={status}",
    )

    near, dist = citizen_nlp.nearest_dma(gaz, 23.7568, 90.3685)
    check(
        near == "DMA-GUL-014",
        "geographic fallback finds the nearest DMA",
        f"nearest={near} at {dist} m",
    )
    print()

    # -- 3. Scenario B burst ---------------------------------------------
    print("-" * 74)
    print("Scenario B: the ten-report burst")
    print("-" * 74)
    burst = loader.load_citizen_reports(
        source_file="citizen_reports_burst.csv",
        source="scenario_overlay",
        base_dir=storage.__dict__.get("_unused", None) or __import__(
            "app.config", fromlist=["SCENARIOS_DIR"]
        ).SCENARIOS_DIR / "scenario_b_report_flood",
    )
    print(f"  loaded {burst} burst reports\n")

    all_reports = storage.query(
        "SELECT * FROM citizen_reports ORDER BY ts, report_id"
    )
    classified = []
    for row in all_reports:
        symptom, phrases = citizen_nlp.classify_symptom(row.get("text"))
        dma_id, status = gaz.resolve(row.get("text"), row.get("landmark"))
        resolution = status
        if status == "unresolved" and row.get("dma_id_hint"):
            dma_id = row["dma_id_hint"]
            resolution = "hint"
        classified.append(
            {
                **row,
                "symptom": symptom,
                "resolved_dma": dma_id,
                "resolution": resolution,
            }
        )

    clusters = citizen_nlp._cluster(classified)
    burst_clusters = [
        c
        for c in clusters
        if any(r.startswith("RPT-B-") for r in c.report_ids)
    ]
    print("  burst clusters:")
    for c in burst_clusters:
        print(
            f"    {c.cluster_id}  symptom={c.symptom:<13} dma={c.dma_id}  "
            f"distinct={c.size}/{len(c.report_ids)}  dupes={len(c.duplicate_ids)}"
        )
    print()

    burst_reports = [r for r in all_reports if r["report_id"].startswith("RPT-B-")]
    check(
        len(burst_clusters) <= 3,
        "the ten-report burst collapses into at most 3 clusters",
        f"{len(burst_clusters)} clusters from {len(burst_reports)} reports",
    )

    # The key check, done PER SYMPTOM: Bangla and English reports of the
    # same fault must land in the SAME cluster. Checking per symptom is the
    # correct assertion -- a burst legitimately contains more than one
    # symptom, and each symptom has its own cluster.
    per_symptom_ok = True
    detail_lines = []
    for symptom in ("no_water", "low_pressure"):
        bn = {
            r["report_id"] for r in all_reports
            if r["report_id"].startswith("RPT-B-")
            and r["language"] == "bn"
            and citizen_nlp.classify_symptom(r.get("text"))[0] == symptom
        }
        en = {
            r["report_id"] for r in all_reports
            if r["report_id"].startswith("RPT-B-")
            and r["language"] == "en"
            and citizen_nlp.classify_symptom(r.get("text"))[0] == symptom
        }
        if not bn or not en:
            continue
        bn_clusters = {c.cluster_id for c in burst_clusters if bn & set(c.report_ids)}
        en_clusters = {c.cluster_id for c in burst_clusters if en & set(c.report_ids)}
        same = bn_clusters == en_clusters and len(bn_clusters) == 1
        per_symptom_ok &= same
        detail_lines.append(
            f"{symptom}: bn->{sorted(bn_clusters)} en->{sorted(en_clusters)} "
            f"{'same' if same else 'DIFFERENT'}"
        )
    check(
        per_symptom_ok,
        "Bangla and English reports of the same symptom share one cluster",
        "\n        ".join(detail_lines),
    )

    # -- 4. duplicate collapse -------------------------------------------
    print("-" * 74)
    print("Duplicate handling")
    print("-" * 74)
    rpt = next(r for r in all_reports if r["report_id"] == "RPT-1003")
    check(
        rpt.get("duplicate_of") == "RPT-1001",
        "RPT-1003 carries duplicate_of=RPT-1001",
        f"duplicate_of={rpt.get('duplicate_of')}",
    )

    # RPT-1003 restates RPT-1001 but the two were classified into DIFFERENT
    # symptom clusters ("no water" vs "low pressure" for the same complaint).
    # The duplicate must still collapse, and the link must be recorded on
    # both clusters so the operator can follow it.
    dup_cluster = next(
        (c for c in clusters if "RPT-1003" in c.report_ids), None
    )
    target_cluster = next(
        (c for c in clusters if "RPT-1001" in c.report_ids), None
    )
    check(
        dup_cluster is not None and "RPT-1003" in dup_cluster.duplicate_ids,
        "the duplicate is marked as collapsed in its own cluster",
        f"duplicate_ids={dup_cluster.duplicate_ids}"
        if dup_cluster else "cluster not found",
    )
    check(
        dup_cluster is not None
        and dup_cluster.size < len(dup_cluster.report_ids),
        "the duplicate adds no new observation",
        f"distinct={dup_cluster.size} of {len(dup_cluster.report_ids)} ids"
        if dup_cluster else "cluster not found",
    )
    check(
        target_cluster is not None
        and target_cluster.duplicate_targets.get("RPT-1003") == "RPT-1001",
        "the duplicate link is recorded on the target's cluster",
        f"duplicate_targets={target_cluster.duplicate_targets}"
        if target_cluster else "cluster not found",
    )
    print()

    # -- 5. role output ---------------------------------------------------
    print("-" * 74)
    print("Role output")
    print("-" * 74)
    signal = citizen_nlp.analyse(reports=all_reports)
    print(f"  strongest DMA : {signal.dma_id}")
    print(f"  score         : {signal.score}")
    print(f"  confidence    : {signal.confidence}")
    print(f"  patterns      : {signal.patterns}")
    for ev in signal.evidence:
        print(f"  evidence      : {ev.label} = {ev.value}  ({ev.detail})")
    print(f"  notes         : {signal.notes or '-'}")
    print()
    check(
        signal.score > 0 and signal.confidence > 0,
        "the role produces a non-zero score and confidence",
        f"score={signal.score} confidence={signal.confidence}",
    )
    check(
        len(signal.evidence) >= 3,
        "the role produces auditable evidence",
        f"{len(signal.evidence)} evidence items",
    )
    print()

    passed = sum(1 for ok, _ in _results if ok)
    failed = len(_results) - passed
    print("=" * 74)
    print(f"CITIZEN NLP GATE: {passed} passed, {failed} failed")
    print("=" * 74)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    sys.exit(main())
