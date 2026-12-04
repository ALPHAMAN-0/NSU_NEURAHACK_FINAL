"""End-to-end acceptance tests for NeuraHack 2026 Finals (Scenarios A-E, Rejects, Leak Guard, Safe Wording, Resilience).

Run via: `python tests/test_scenarios.py`
"""

from __future__ import annotations

import csv
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# Isolate test DB from workspace outputs DB before importing app.api
_TMP_DIR = tempfile.TemporaryDirectory()
os.environ["NRW_DB_PATH"] = os.path.join(_TMP_DIR.name, "test_nrw.db")

from fastapi.testclient import TestClient  # noqa: E402

from app.api import app  # noqa: E402
from app.db import get_connection, init_schema  # noqa: E402
from app.ingest import ingest_reports_csv, reset_and_load_baseline  # noqa: E402
from app.fusion import recompute_and_persist  # noqa: E402
from app.safe_language import assert_safe_text, check_safe_text, sanitize_work_order_type_label  # noqa: E402

DATA_PACK = os.path.join(ROOT, "data", "Data_Pack")


def _check_all_queue_wording(items: list[dict]) -> None:
    for it in items:
        assert_safe_text(it["pattern"])
        assert_safe_text(it["next_step"])
        assert it.get("alert_bn") and any(ch.isdigit() or "\u09e6" <= ch <= "\u09ef" for ch in it["alert_bn"])
        assert_safe_text(it["alert_bn"])
        raw_blob = json.dumps(it, ensure_ascii=False)
        assert "ground_truth_tag" not in raw_blob
        assert "physical_leak_onset" not in raw_blob
        assert "billing_batch_artifact" not in raw_blob
        assert "heat_demand_surge" not in raw_blob


def test_data_pack_integrity() -> None:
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
        assert os.path.exists(os.path.join(DATA_PACK, rel)), f"Missing: {rel}"


def test_safe_language_guard() -> None:
    assert_safe_text("Suspected physical loss in DMA-GUL-014; acoustic survey needs verification.")
    for unsafe in (
        "Confirmed theft detected.",
        "Fraud proven — shut off valve.",
        "Illegal use verified; adjust billing.",
        "Auto-dispatch repair crew.",
        "High night flow detected.",
    ):
        assert check_safe_text(unsafe), f"Expected violation for: {unsafe!r}"
    assert_safe_text(sanitize_work_order_type_label("illegal_connection_review"))
    assert_safe_text("সন্দেহজনক পানি অপচয় — যাচাই প্রয়োজন। রাতের প্রবাহ 21.5 কি.লি./ঘণ্টা।")
    assert check_safe_text("চুরি প্রমাণিত — ভালভ বন্ধ করুন।")


def test_full_end_to_end_scenarios() -> None:
    with TestClient(app) as client:
        # 1) Baseline + Invalid Rejects + 8 DMAs (2/8 polygon doesn't drop 6 DMAs) + No auto-case/dispatch
        r = client.post("/admin/replay", json={"scenario": "reset"})
        assert r.status_code == 200
        q = client.get("/queue").json()
        assert len(q["items"]) == 8, f"Expected all 8 DMAs in queue, got {len(q['items'])}"
        assert q["as_of"] == "2025-12-01T16:14:00Z"
        assert q["slots_free"] == 1, f"CREW-N1 has 2 slots minus CASE-WO-8831 -> 1 free, got {q['slots_free']}"
        # Verify zero auto-dispatched cases beyond seeded WO-8831
        cases_base = client.get("/cases").json()["items"]
        assert len(cases_base) == 1 and cases_base[0]["wo_id"] == "WO-8831"
        _check_all_queue_wording(q["items"])

        rej = client.get("/ingest/rejections").json()
        assert rej["count"] == 6, f"Expected 6 invalid_ingest rejections, got {rej['count']}"

        # Ambiguous 'Mirpur' without 10/12 must NOT guess a DMA
        tmp_rpt = os.path.join(_TMP_DIR.name, "ambig_mirpur.csv")
        with open(tmp_rpt, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["report_id", "ts", "channel", "text", "language", "landmark", "dma_id_hint", "lat", "lon", "duplicate_of"])
            w.writerow(["RPT-TEST-M", "2025-12-01T16:10:00Z", "social", "Mirpur e pani kom", "en", "Mirpur", "", "", "", ""])
        con = get_connection()
        ingest_reports_csv(con, tmp_rpt, source="test")
        con.close()
        unass = client.get("/reports/unassigned").json()
        assert any(it["report_id"] == "RPT-TEST-M" and it["dma_id"] is None and it["ambiguity_flag"] == 1 for it in unass["items"])

        # 2) Scenario A: Billing Spike (negative apparent loss is valid, classified as artifact)
        client.post("/admin/replay", json={"scenario": "reset"})
        client.post("/admin/replay", json={"scenario": "A"})
        q_a = client.get("/queue").json()
        _check_all_queue_wording(q_a["items"])
        jtr = next(it for it in q_a["items"] if it["dma_id"] == "DMA-JTR-002")
        assert "billing artifact" in jtr["pattern"]
        assert jtr["confidence"] <= 0.25 and jtr["review_required"] is True
        assert "no field dispatch" in jtr["next_step"]
        det_jtr = client.get("/dma/DMA-JTR-002").json()
        assert "ground_truth_tag" not in json.dumps(det_jtr)

        # 3) Scenario B: Report Flood + Flat SCADA -> dedup, conflict, verification-first
        client.post("/admin/replay", json={"scenario": "reset"})
        client.post("/admin/replay", json={"scenario": "B"})
        q_b = client.get("/queue").json()
        _check_all_queue_wording(q_b["items"])
        dhn = next(it for it in q_b["items"] if it["dma_id"] == "DMA-DHN-003")
        rs = dhn["report_summary"]
        assert rs["raw"] == 10 and rs["explicit_dups"] == 4 and rs["ambiguous"] == 1, f"Unexpected report_summary: {rs}"
        assert 3 <= rs["unique"] <= 5, f"Unexpected unique count: {rs}"
        assert "report-driven suspicion" in dhn["pattern"]
        assert dhn["review_required"] is True and dhn["confidence"] <= 0.45
        assert "Verification-first" in dhn["next_step"]
        unass_b = client.get("/reports/unassigned").json()
        assert any(r["report_id"] == "RPT-B-0006" and r["semantic_ambiguous"] == 1 for r in unass_b["items"])

        # 4) Scenario C: Stale/Offline Pressure + Composable B+C + Idempotency
        client.post("/admin/replay", json={"scenario": "C"})
        client.post("/admin/replay", json={"scenario": "C"})  # idempotent check
        q_bc = client.get("/queue").json()
        _check_all_queue_wording(q_bc["items"])
        gul = next(it for it in q_bc["items"] if it["dma_id"] == "DMA-GUL-014")
        mdp = next(it for it in q_bc["items"] if it["dma_id"] == "DMA-MDP-007")
        dhn_bc = next(it for it in q_bc["items"] if it["dma_id"] == "DMA-DHN-003")
        assert gul["freshness"]["feed_status"] == "stale" and gul["freshness"]["feed_age_minutes"] == 208.0
        assert gul["freshness"]["obs_ts"] == "2025-12-01T00:00:00Z" and gul["confidence"] <= 0.55 and gul["rank_frozen"] is True
        assert mdp["freshness"]["feed_status"] == "offline" and mdp["freshness"]["feed_age_minutes"] == 475.0
        assert mdp["freshness"]["obs_ts"] == "2025-12-01T00:00:00Z" and mdp["confidence"] <= 0.35 and mdp["rank_frozen"] is True
        assert dhn_bc["freshness"]["feed_status"] == "live" and dhn_bc["rank_frozen"] is False
        # B still holds alongside C
        assert dhn_bc["report_summary"]["raw"] == 10

        # 5) Scenario D: Combined Heat Demand Surge + Physical Leak
        client.post("/admin/replay", json={"scenario": "reset"})
        client.post("/admin/replay", json={"scenario": "D"})
        q_d = client.get("/queue").json()
        _check_all_queue_wording(q_d["items"])
        mdp_d = next(it for it in q_d["items"] if it["dma_id"] == "DMA-MDP-007")
        assert "heat demand surge" in mdp_d["pattern"] and "physical loss" in mdp_d["pattern"]
        ev_txt = " ".join(e["text"] for e in mdp_d["evidence"])
        assert "2025-12-02" in ev_txt and "2025-12-03" in ev_txt

        # 6) Scenario E: Close WO-8831 -> preserves owner, audits closure, frees CREW-N1 slot, lowers GUL rank
        client.post("/admin/replay", json={"scenario": "reset"})
        q_pre = client.get("/queue").json()
        gul_pre_score = next(it["priority_score"] for it in q_pre["items"] if it["dma_id"] == "DMA-GUL-014")
        # Use up the 2nd CREW-N1 slot on MDP-007 so slots_free hits 0 and 3rd DMA shows blocked=True
        c_new = client.post(
            "/cases",
            json={
                "dma_id": "DMA-MDP-007",
                "owner_role": "control_room_coordinator",
                "assigned_crew_id": "CREW-N1",
                "next_step": "Acoustic survey — verify suspected loss before excavation",
            },
        )
        assert c_new.status_code == 200
        # Duplicate open case on same DMA must return 409 Conflict
        c_dup = client.post(
            "/cases",
            json={
                "dma_id": "DMA-MDP-007",
                "owner_role": "control_room_coordinator",
                "next_step": "Acoustic survey — verify suspected loss before excavation",
            },
        )
        assert c_dup.status_code == 409
        q_full = client.get("/queue").json()
        assert q_full["slots_free"] == 0
        assert any(it["capacity"]["blocked"] is True for it in q_full["items"] if not it["case"])

        # Replay C then E -> E must NOT clear C's stale status on GUL-014
        client.post("/admin/replay", json={"scenario": "C"})
        client.post("/admin/replay", json={"scenario": "E"})
        q_e = client.get("/queue").json()
        _check_all_queue_wording(q_e["items"])
        assert q_e["slots_free"] == 1, f"Closing WO-8831 must free 1 CREW-N1 slot, got {q_e['slots_free']}"
        gul_e = next(it for it in q_e["items"] if it["dma_id"] == "DMA-GUL-014")
        assert gul_e["priority_score"] < gul_pre_score
        assert gul_e["freshness"]["feed_status"] == "stale"
        audit_e = client.get("/cases/CASE-WO-8831/audit").json()["audit"]
        assert any(a["to_status"] == "closed" and a["actor"] == "crew_lead_night" for a in audit_e)

        # 7) Resilience: role fault preserves real DB report count & DB snapshot fallback + /health 200 degraded
        client.post("/admin/replay", json={"scenario": "B"})
        client.post("/admin/fault", json={"component": "reports", "mode": "down"})
        q_fr = client.get("/queue").json()
        assert len(q_fr["items"]) == 8 and all("reports" in it["gaps"] and it["review_required"] for it in q_fr["items"])
        dhn_fr = next(it for it in q_fr["items"] if it["dma_id"] == "DMA-DHN-003")
        assert dhn_fr["report_summary"]["raw"] == 10, "H5: real DB report count must persist when reports role is down"
        h_fr = client.get("/health").json()
        assert h_fr["status"] == "degraded" and h_fr["roles"]["reports"] == "down"

        client.post("/admin/fault", json={"component": "db", "mode": "down"})
        q_fdb = client.get("/queue").json()
        assert q_fdb["stale_snapshot"] is True and len(q_fdb["items"]) == 8
        h_fdb = client.get("/health").json()
        assert h_fdb["status"] == "degraded" and h_fdb["db_writable"] is False
        c_503 = client.post("/cases", json={"dma_id": "DMA-UTT-011", "owner_role": "nrw_analyst", "next_step": "Verify"})
        assert c_503.status_code == 503

        client.post("/admin/fault", json={"component": "db", "mode": "up"})
        client.post("/admin/fault", json={"component": "reports", "mode": "up"})

        # 8) All-roles-down ('model=down') -> HTTP 200 degraded fallback, review_required=True
        client.post("/admin/fault", json={"component": "model", "mode": "down"})
        q_fm = client.get("/queue").json()
        assert len(q_fm["items"]) == 8 and all(it["review_required"] and "degraded" in it["pattern"] for it in q_fm["items"])
        client.post("/admin/fault", json={"component": "model", "mode": "up"})

        # 9) UI + Case transition lifecycle (ack -> act -> escalate -> close) + audit export
        ui_resp = client.get("/")
        assert ui_resp.status_code == 200 and "Prioritized Investigation Queue" in ui_resp.text
        c_life = client.post(
            "/cases",
            json={
                "dma_id": "DMA-DHN-003",
                "owner_role": "nrw_analyst",
                "next_step": "Acoustic survey — verify suspected loss before excavation",
            },
        ).json()
        cid = c_life["case_id"]
        for act in ("ack", "act", "escalate", "close"):
            tr = client.post(f"/cases/{cid}/transition", json={"action": act, "actor": "nrw_analyst", "payload": {}})
            assert tr.status_code == 200
        exp = client.get("/audit/export").json()
        assert any(a["case_id"] == cid and a["to_status"] == "closed" for a in exp["case_audit"])

        met_txt = client.get("/metrics").text
        assert "http_request_duration_ms_bucket" in met_txt
        assert "ingest_rejected_total" in met_txt
        assert "case_transition_total" in met_txt

        # 10) Optional offline_holdout self-test (never enters production queue)
        con_h = get_connection()
        rows_h = con_h.execute("SELECT dma_id, night_flow_kl_h, ground_truth_tag FROM offline_holdout").fetchall()
        assert len(rows_h) == 2
        from roles.temporal import _robust_stats, _robust_z
        for rh in rows_h:
            base_vals = [
                float(r["night_flow_kl_h"])
                for r in con_h.execute(
                    "SELECT night_flow_kl_h FROM observations WHERE dma_id = ? AND source = 'extended_baseline'",
                    (rh["dma_id"],),
                ).fetchall()
            ]
            med, mad = _robust_stats(base_vals, min_floor=0.3, frac_floor=0.02)
            z = _robust_z(float(rh["night_flow_kl_h"]), med, mad)
            if rh["ground_truth_tag"] == "physical_leak_onset":
                assert z >= 4.0, f"Expected holdout leak z >= 4.0 for {rh['dma_id']}, got {z}"
            else:
                assert abs(z) < 2.0, f"Expected holdout negative control |z| < 2.0 for {rh['dma_id']}, got {z}"
        con_h.close()


if __name__ == "__main__":
    test_data_pack_integrity()
    test_safe_language_guard()
    test_full_end_to_end_scenarios()
    print("[PASS] ALL Scenarios A-E, Rejects, Leak Guard, Safe Wording, and Resilience tests passed!")
