"""Phase 1 build gate: ingest + generator verification.

Run:  python -m app.ingest.verify_phase1

Checks, in order:
  1. The package imports cleanly.
  2. The Data_Pack resolves.
  3. All nine baseline files load, and the reject log stays empty.
  4. DAT-03: samples/invalid_ingest.csv is rejected row by row, each with a
     DISTINCT reason code, and NOTHING from it reaches dma_metrics.
  5. Generator invariant I1: night_flow < inflow/24 on every generated row.
  6. Generator invariant I2: Scenario E's 18.9 lands inside GUL-014's
     generated pre-leak band.
  7. Determinism: two independent generator runs are byte-identical.
  8. The starter rows are untouched (NO-11).
"""

from __future__ import annotations

import json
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

use_gate_db("phase1")

from app import config, storage  # noqa: E402
from app.ingest import generator, loader  # noqa: E402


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
    print("PHASE 1 BUILD GATE -- ingest + deterministic history generator")
    print("=" * 74)
    print(f"data pack : {config.DATA_PACK}")
    print(f"database  : {config.DB_PATH}")
    print(f"clock     : {config.PLATFORM_NOW}")
    print()

    # -- 1. data pack ------------------------------------------------------
    if not check(config.SAMPLES_DIR.is_dir(), "Data_Pack resolves (samples/ + schemas/)"):
        return 1
    print()

    # -- 2. clean database -------------------------------------------------
    storage.reset_database()
    print("Database reset to a clean schema.\n")

    # -- 3. baseline load --------------------------------------------------
    counts = loader.load_all()
    print("Loaded counts:")
    for name, n in counts.items():
        print(f"    {name:<22} {n}")
    print()

    total = sum(counts.values())
    check(total > 0, "all nine baseline files load", f"total rows = {total}")

    rejects = storage.query("SELECT * FROM ingest_rejects")
    check(
        len(rejects) == 0,
        "baseline load produces ZERO rejects",
        f"{len(rejects)} rejects: {rejects[:5]}",
    )

    # The starter rows must survive untouched, and the generated rows must be
    # clearly distinguishable from them.
    metrics = storage.query("SELECT * FROM dma_metrics ORDER BY dma_id, ts")
    starter_metrics = [m for m in metrics if m["source"] == "starter_pack"]
    generated_metrics = [m for m in metrics if m["source"] == "generated_baseline"]
    check(
        len(starter_metrics) == 17,
        "all 17 starter metric rows present",
        f"got {len(starter_metrics)}",
    )
    check(
        len(generated_metrics) == 271,
        "generated metric rows are tagged separately",
        f"starter={len(starter_metrics)} generated={len(generated_metrics)}",
    )

    # Every DMA must now have a usable series.
    from collections import Counter
    per_dma = Counter(m["dma_id"] for m in metrics)
    check(
        len(per_dma) == 8 and min(per_dma.values()) >= 33,
        "all 8 DMAs have >= 33 days of history",
        f"min={min(per_dma.values())} rows, {len(per_dma)} DMAs",
    )

    # Reports: starter 5 + generated for all 8 DMAs.
    reports = storage.query("SELECT * FROM citizen_reports")
    report_dmas = {r["dma_id_hint"] for r in reports if r.get("dma_id_hint")}
    check(
        len(report_dmas) == 8,
        "citizen reports cover all 8 DMAs",
        f"dmas={sorted(report_dmas)}",
    )
    print()

    # -- 4. DAT-03 invalid ingest -----------------------------------------
    print("-" * 74)
    print("DAT-03: samples/invalid_ingest.csv (run SEPARATELY)")
    print("-" * 74)
    result = loader.run_invalid_ingest_test()
    print(f"rows={result['rows']}  rejected={result['rejected']}")
    for d in result["detail"]:
        print(f"    row {d['row_number']}: {d['reason_code']:<24} {d['field']}")
    print()

    check(
        result["rows"] == 6 and result["rejected"] == 6,
        "all 6 invalid rows rejected",
        f"rows={result['rows']} rejected={result['rejected']}",
    )

    codes = [d["reason_code"] for d in result["detail"]]
    check(
        len(set(codes)) == len(codes),
        "each rejected row has a DISTINCT reason code",
        f"codes={codes}",
    )

    expected = {
        "VALUE_NEGATIVE",
        "TIMESTAMP_INVALID",
        "DMA_UNKNOWN",
        "FLAG_NOT_IN_ENUM",
        "VALUE_NOT_NUMERIC",
        "REQUIRED_FIELD_MISSING",
    }
    check(
        set(codes) == expected,
        "the six reason codes cover the six failure modes",
        f"got={sorted(set(codes))}",
    )

    # Nothing from invalid_ingest.csv may reach dma_metrics.
    leaked = storage.query(
        "SELECT * FROM dma_metrics WHERE source = 'invalid_ingest_test'"
    )
    check(len(leaked) == 0, "no invalid row reached dma_metrics", f"leaked={len(leaked)}")

    # The invalid file's DMA-XXX-999 must not exist anywhere.
    ghost = storage.query("SELECT * FROM dma_master WHERE dma_id = 'DMA-XXX-999'")
    check(len(ghost) == 0, "unknown DMA-XXX-999 was not created", "")

    # The reject log must record every rejection.
    logged = storage.query(
        "SELECT * FROM ingest_rejects WHERE source_file = 'invalid_ingest.csv'"
    )
    check(
        len(logged) == 6,
        "reject log has one entry per invalid row",
        f"logged={len(logged)}",
    )
    print()

    # -- 5. generator ------------------------------------------------------
    print("-" * 74)
    print("Deterministic history generator")
    print("-" * 74)

    starter_metric_rows = storage.query(
        "SELECT * FROM dma_metrics WHERE source = 'starter_pack'"
    )
    starter_report_rows = storage.query(
        "SELECT * FROM citizen_reports WHERE source = 'starter_pack'"
    )

    gen1 = generator.generate_history(starter_metric_rows, starter_report_rows)
    gen2 = generator.generate_history(starter_metric_rows, starter_report_rows)

    problems = generator.check_invariants(gen1["metrics"])
    check(
        not problems,
        "I1: night_flow < inflow/24 on every generated row",
        "\n        ".join(problems[:6]) if problems else f"{len(gen1['metrics'])} rows checked",
    )

    s1 = json.dumps(gen1, sort_keys=True, default=str)
    s2 = json.dumps(gen2, sort_keys=True, default=str)
    check(s1 == s2, "determinism: two runs are byte-identical", "")

    # -- 6. Scenario E band ------------------------------------------------
    # GUL-014's leak onset is 2025-12-01 (the platform clock), so the whole
    # generated window is PRE-leak and every generated row is untagged.
    gul = [r for r in gen1["metrics"] if r["dma_id"] == "DMA-GUL-014"]
    nights = [float(r["night_flow_kl_h"]) for r in gul]
    band = (min(nights), max(nights))
    target = 18.9
    check(
        band[0] <= target <= band[1],
        "I2: Scenario E's 18.9 falls inside GUL-014's generated band",
        f"band = [{band[0]:.2f}, {band[1]:.2f}]  target = {target}",
    )
    check(
        target - band[0] > 0.2 and band[1] - target > 0.2,
        "I2 margin: 18.9 is not sitting on the band edge",
        f"lower margin={target - band[0]:.2f}  upper margin={band[1] - target:.2f}",
    )

    # The leak must NOT be back-dated into the pre-leak window.
    check(
        not any(
            r["dma_id"] == "DMA-GUL-014" and r["ground_truth_tag"] == "physical_leak_onset"
            for r in gen1["metrics"]
        ),
        "GUL-014 leak is not back-dated into the pre-leak window",
        "onset 2025-12-01 = platform clock = end of window",
    )

    # A DMA whose onset falls inside the STARTER-covered dates must show the
    # event in the combined series (starter + generated), not in the
    # generated window alone -- the starter pack owns those dates.
    combined = {
        (r["dma_id"], r["ts"]): r for r in starter_metric_rows
    }
    combined.update({(r["dma_id"], r["ts"]): r for r in gen1["metrics"]})
    mdp_leak = [
        r
        for (dma, _ts), r in combined.items()
        if dma == "DMA-MDP-007" and r.get("ground_truth_tag") == "physical_leak_onset"
    ]
    check(
        len(mdp_leak) >= 1,
        "MDP-007 leak onset is visible in the combined series",
        f"{len(mdp_leak)} tagged rows (onset 2025-11-30 is a starter-owned date)",
    )

    # The generated window must not overlap any starter-owned date.
    starter_keys = {(r["dma_id"], r["ts"]) for r in starter_metric_rows}
    overlap = [r for r in gen1["metrics"] if (r["dma_id"], r["ts"]) in starter_keys]
    check(
        not overlap,
        "no generated row shadows a starter-owned date",
        f"{len(overlap)} overlaps",
    )

    # Every DMA must end up with a usable series for the temporal role.
    from collections import Counter
    counts = Counter(r["dma_id"] for r in gen1["metrics"])
    thin = {d: c for d, c in counts.items() if c < 20}
    check(
        not thin,
        "every DMA has >= 20 generated days of history",
        f"thin={thin}" if thin else f"min={min(counts.values())} rows",
    )
    print()

    # -- 7. starter rows untouched -----------------------------------------
    after = storage.query(
        "SELECT * FROM dma_metrics WHERE source = 'starter_pack' ORDER BY dma_id, ts"
    )
    before = sorted(
        (
            r["dma_id"],
            r["ts"],
            r["metered_consumption_kl"],
            r["night_flow_kl_h"],
            r["inflow_kl"],
            r["data_quality_flags"],
        )
        for r in starter_metric_rows
    )
    now = sorted(
        (
            r["dma_id"],
            r["ts"],
            r["metered_consumption_kl"],
            r["night_flow_kl_h"],
            r["inflow_kl"],
            r["data_quality_flags"],
        )
        for r in after
    )
    check(before == now, "NO-11: starter metric rows are untouched", "")

    # -- 8. generated rows insert cleanly ----------------------------------
    # load_all() already inserted them; confirm the counts line up and that
    # no generated row was lost to a UNIQUE(dma_id, ts, source) clash.
    total_metrics = storage.query("SELECT COUNT(*) AS n FROM dma_metrics")[0]["n"]
    expected_total = len(starter_metrics) + len(gen1["metrics"])
    check(
        total_metrics == expected_total,
        "generated metric rows insert cleanly (no key clashes)",
        f"table={total_metrics} expected={expected_total}",
    )
    print(f"\nmetrics table now holds {total_metrics} rows "
          f"({len(starter_metrics)} starter + {len(gen1['metrics'])} generated)")
    print()

    # -- summary -----------------------------------------------------------
    passed = sum(1 for ok, _ in _results if ok)
    failed = len(_results) - passed
    print("=" * 74)
    print(f"PHASE 1 GATE: {passed} passed, {failed} failed")
    print("=" * 74)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    sys.exit(main())
