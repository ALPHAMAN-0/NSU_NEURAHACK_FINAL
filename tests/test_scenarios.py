"""Acceptance tests for NeuraHack 2026 Finals (Scenarios A-E, Rejects, Leak Guard, Safe Wording).

Designed to be run standalone via `python tests/test_scenarios.py` (no pytest dependency required).
"""

from __future__ import annotations

import csv
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.safe_language import assert_safe_text, check_safe_text, sanitize_work_order_type_label  # noqa: E402

DATA_PACK = os.path.join(ROOT, "data", "Data_Pack")


def test_data_pack_integrity() -> None:
    """Verify unpacked Data_Pack baseline, scenarios, and known trap conventions exist."""
    required = [
        "README.md",
        "samples/dma_master.csv",
        "samples/dma_metrics.csv",
        "samples/citizen_reports.csv",
        "samples/work_orders.csv",
        "samples/pressure_events.csv",
        "samples/critical_sites.csv",
        "samples/crews.csv",
        "samples/landmark_gazetteer.csv",
        "samples/dma_boundaries.geojson",
        "samples/invalid_ingest.csv",
        "samples/holdout_injection.csv",
        "scenarios/scenario_a_billing_spike/dma_metrics_overlay.csv",
        "scenarios/scenario_b_report_flood/citizen_reports_burst.csv",
        "scenarios/scenario_b_report_flood/dma_metrics_overlay.csv",
        "scenarios/scenario_c_stale_pressure/pressure_feed_status.json",
        "scenarios/scenario_d_combined_stress/dma_metrics_overlay.csv",
        "scenarios/scenario_e_case_closure/work_order_update.json",
        "scenarios/scenario_e_case_closure/dma_metrics_normalize.csv",
    ]
    for rel in required:
        p = os.path.join(DATA_PACK, rel)
        assert os.path.exists(p), f"Missing Data_Pack file: {p}"

    with open(os.path.join(DATA_PACK, "samples", "invalid_ingest.csv"), encoding="utf-8") as f:
        bad_rows = list(csv.DictReader(f))
    assert len(bad_rows) == 6, f"Expected 6 invalid rows, got {len(bad_rows)}"

    with open(
        os.path.join(DATA_PACK, "scenarios", "scenario_c_stale_pressure", "pressure_feed_status.json"),
        encoding="utf-8",
    ) as f:
        sc_c = json.load(f)
    statuses = {s["dma_id"]: s["feed_status"] for s in sc_c["sensors"]}
    assert statuses == {"DMA-GUL-014": "stale", "DMA-MDP-007": "offline", "DMA-DHN-003": "live"}


def test_safe_language_guard() -> None:
    """Verify banned wording rejection and hedge requirement (PS §3 & §15)."""
    assert_safe_text("Suspected physical loss in DMA-GUL-014; acoustic survey needs verification.")
    assert_safe_text("Unusual pattern detected during billing batch; review before crew dispatch.")

    for unsafe in (
        "Confirmed theft detected at DMA-GUL-014.",
        "Fraud proven — shut off valve immediately.",
        "Illegal use verified; adjust billing now.",
        "Auto-dispatch repair crew to excavate.",
        "High night flow detected.",  # missing hedge
    ):
        assert check_safe_text(unsafe), f"Expected wording violation for: {unsafe!r}"

    safe_wo = sanitize_work_order_type_label("illegal_connection_review")
    assert_safe_text(safe_wo)


if __name__ == "__main__":
    test_data_pack_integrity()
    test_safe_language_guard()
    print("[PASS] Baseline Data_Pack & safe_language checks passed! (Wire app/ + roles/ A-E tests next.)")
