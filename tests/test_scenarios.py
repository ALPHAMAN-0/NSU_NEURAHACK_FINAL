"""M7: scenario acceptance checks (doc/09 sections 3-10), through the documented replay path.

Every replay goes through `POST /api/v1/scenarios/{id}/replay`, the endpoint `nrwctl replay` calls
(SCN-01). Test names carry the check ids of doc/09 (SCN-B1 ... SCN-D2), so the evidence for each
check is one test. Expected values come from the files (doc/09 tables) and the policy file, never
from a previous run.
"""
from __future__ import annotations

import csv
import io
import json
import re

import pytest

from nrw.common.policy import load_policy
from tests.helpers import DP
from tests.test_api import COORD, CREW, make_client

CAPS = load_policy()["fusion"]["caps"]
GUL, MDP, DHN, JTR = "DMA-GUL-014", "DMA-MDP-007", "DMA-DHN-003", "DMA-JTR-002"
OTHER_FIVE = ("DMA-BRD-005", "DMA-JTR-002", "DMA-MDP-019", "DMA-MOT-012", "DMA-UTT-011")
TS_WITHOUT_ZONE = re.compile(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2}Z?)?(?! UTC)")


@pytest.fixture()
def api():
    tc, st = make_client()
    yield tc, st
    tc.__exit__(None, None, None)


def replay(tc, sid: str) -> dict:
    r = tc.post(f"/api/v1/scenarios/{sid}/replay")
    assert r.status_code == 200, r.text
    return r.json()


def queue(tc) -> dict:
    return tc.get("/api/v1/queue").json()


def items(tc) -> dict[str, dict]:
    return {i["dma_id"]: i for i in queue(tc)["items"]}


def record(tc, dma_id: str) -> dict:
    return tc.get(f"/api/v1/queue/{dma_id}").json()["record"]


def rows(st, sql: str, args=()) -> list[dict]:
    with st.store.read() as conn:
        return [dict(r) for r in conn.execute(sql, args)]


def rules(rec: dict) -> list[str]:
    return [t["rule"] for t in rec["policy_trace"]]


def snapshot_count(st) -> int:
    return rows(st, "SELECT COUNT(*) AS n FROM ranking_snapshots")[0]["n"]


def starter_state(st) -> list[dict]:
    tables = ("dma_metrics", "citizen_reports", "pressure_events", "critical_sites", "crews", "dma")
    out = []
    for t in tables:
        out += rows(st, f"SELECT * FROM {t} WHERE row_origin = 'starter' ORDER BY row_hash")
    return out


def summary(tc) -> dict[str, tuple]:
    return {d: (i["rank"], i["priority_score"], i["confidence"], i["review_required"], i["degraded"],
                i["frozen"]["is_frozen"], i["frozen"]["frozen_at"]) for d, i in items(tc).items()}


# ================================================================== Scenario B (doc/09 s3.4)
def test_scn_b1_replay_counts_and_store(api):
    tc, st = api
    before, snaps = starter_state(st), snapshot_count(st)
    r = replay(tc, "b")
    assert sum(b["accepted"] for b in r["batches"]) == 11
    assert sum(b["rejected"] for b in r["batches"]) == 0
    ids = [x["report_id"] for x in rows(st, "SELECT report_id FROM citizen_reports WHERE row_origin = 'scenario_b'"
                                           " ORDER BY report_id")]
    assert ids == [f"RPT-B-{n:04d}" for n in range(1, 11)]
    intraday = rows(st, "SELECT * FROM dma_metrics WHERE row_origin = 'scenario_b'")
    assert [(x["dma_id"], x["ts"], x["is_intraday"]) for x in intraday] == [(DHN, "2025-12-01T18:00:00Z", 1)]
    assert snapshot_count(st) == snaps + 1 and queue(tc)["as_of"] == "2025-12-01T18:00:00Z"
    assert starter_state(st) == before                                               # NO-11
    # The intraday check is not part of the daily series (RDM-03).
    t = record(tc, DHN)["roles"]["temporal"]["details"]
    assert t["evaluated_ts"] == "2025-12-01T00:00:00Z"


def test_scn_b2_dedup_groups(api):
    tc, _ = api
    replay(tc, "b")
    rec = record(tc, DHN)
    cluster = next(p["evidence"] for p in rec["patterns"] if p["type"] == "report_cluster")
    assert cluster["raw_count"] > cluster["distinct_count"] >= 2                    # two separate numbers
    assert cluster["explicit_duplicates"] == 4 and cluster["inferred_duplicates"] >= 1
    reports = {r["report_id"]: r for r in rec["roles"]["citizen"]["details"]["reports"]}
    for rid in ("RPT-B-0002", "RPT-B-0003", "RPT-B-0008", "RPT-B-0010"):
        assert reports[rid]["group_id"] == "RPT-B-0001" and reports[rid]["dedup_rule"] == "explicit"
    assert reports["RPT-B-0003"]["language"] == "en" and reports["RPT-B-0001"]["language"] == "bn"   # across languages
    assert reports["RPT-B-0004"]["group_id"] == "RPT-B-0004"                     # app stays distinct
    assert reports["RPT-B-0007"]["group_id"] == "RPT-B-0007"                     # call centre stays distinct
    assert reports["RPT-B-0006"]["category"] == "no_water"                       # negated waterlogging
    assert reports["RPT-B-0004"]["category"] == "low_pressure"


def test_scn_b3_verification_first_and_no_assignment(api):
    tc, st = api
    def case_state():
        return [(c["case_id"], c["status"], c["owner"], c["assigned_to"])
                for c in tc.get("/api/v1/cases").json()["items"]]
    cases_before = case_state()
    replay(tc, "b")
    rec = record(tc, DHN)
    assert rec["next_step"] == "verify"
    assert "report_cluster" in rec["roles"]["citizen"]["patterns"]
    assert rec["roles"]["temporal"]["details"]["flat"] is True
    assert case_state() == cases_before                                              # nothing assigned
    assert rows(st, "SELECT * FROM audit_events WHERE event_type IN ('assigned', 'acknowledged')") == []


def test_scn_b4_conflict_only_on_dhn(api):
    tc, _ = api
    base_hydraulic = record(tc, DHN)["roles"]["hydraulic"]["confidence"]
    replay(tc, "b")
    by = items(tc)
    assert [d for d, i in by.items() if i["conflicts"]] == [DHN]
    assert by[DHN]["conflicts"] == ["report_vs_scada_conflict"]
    rec = record(tc, DHN)
    trace = next(t for t in rec["policy_trace"] if t["rule"] == "report_vs_scada_conflict")
    assert trace["values"] and "verification-first" in trace["effect"]
    assert trace["values"]["hydraulic_confidence_reported"] == base_hydraulic
    assert trace["values"]["hydraulic_confidence_used"] < base_hydraulic         # lowered by the rule
    assert rec["confidence"] <= CAPS["conflict"] and rec["review_required"]


def test_scn_b5_no_over_certainty_and_idempotent(api):
    tc, st = api
    replay(tc, "b")
    rec = record(tc, DHN)
    assert rec["confidence_band"] != "high"
    cit = next(f for f in rec["factors"] if f["name"] == "citizen")["detail"]
    assert cit["distinct_count"] < cit["raw_supply_count_6h"] and "social_share" in cit
    alt = {a["hypothesis"]: a["status"] for a in rec["alternatives"]}
    assert alt["duplicated_or_viral_reports"] in ("supported", "not_supported", "cannot_assess")
    once, snaps = summary(tc), snapshot_count(st)
    again = replay(tc, "b")
    assert again["changed"] is False and all(b["accepted"] == 0 for b in again["batches"])
    assert snapshot_count(st) == snaps and summary(tc) == once


# ================================================================== Scenario C (doc/09 s4.4)
def test_scn_c1_c2_supplied_status_per_dma(api):
    tc, _ = api
    replay(tc, "c")
    by = items(tc)
    expected = {GUL: ("SNS-GUL-14A", "stale", "2025-12-01T14:32:00Z"),
                MDP: ("SNS-MDP-07B", "offline", "2025-12-01T10:05:00Z"),
                DHN: ("SNS-DHN-03", "live", "2025-12-01T18:00:00Z")}
    for d, (sensor, status, live_at) in expected.items():
        p = by[d]["freshness"]["pressure"]
        assert (p["sensor_id"], p["status"], p["last_live_at"]) == (sensor, status, live_at)
    assert by[GUL]["degraded"] and by[MDP]["degraded"] and not by[DHN]["degraded"]
    assert not any(by[d]["degraded"] for d in OTHER_FIVE)                       # global status is a banner only
    assert queue(tc)["as_of"] == "2025-12-01T18:00:00Z"


def test_scn_c3_readings_kept(api):
    tc, st = api
    before = rows(st, "SELECT * FROM dma_metrics ORDER BY dma_id, ts")
    replay(tc, "c")
    assert rows(st, "SELECT * FROM dma_metrics ORDER BY dma_id, ts") == before   # no row created or overwritten
    by = items(tc)
    assert "stale" in by[GUL]["freshness"]["metrics"]["flags"] and "stale" in by[MDP]["freshness"]["metrics"]["flags"]


def test_scn_c4_observation_and_flag_times_are_separate(api):
    tc, _ = api
    replay(tc, "c")
    for d in (GUL, MDP):
        m = items(tc)[d]["freshness"]["metrics"]
        assert m["flags_effective_at"] == "2025-12-01T18:00:00Z"
        assert m["last_observation_ts"] == "2025-12-01T00:00:00Z"


def test_scn_c5_per_dma_caps(api):
    tc, _ = api
    dhn_before = record(tc, DHN)["confidence"]
    replay(tc, "c")
    by = items(tc)
    assert by[GUL]["confidence"] <= CAPS["stale"] and by[MDP]["confidence"] <= CAPS["offline"]
    assert by[GUL]["review_required"] and by[MDP]["review_required"]
    dhn = record(tc, DHN)
    assert "degraded_feed" not in rules(dhn) and not dhn["frozen"]["is_frozen"]
    assert dhn["confidence"] == dhn_before                                       # not lowered globally
    assert by[GUL]["frozen"]["frozen_at"] == "2025-12-01T14:32:00Z"
    assert by[MDP]["frozen"]["frozen_at"] == "2025-12-01T10:05:00Z"


def test_scn_c6_no_high_band_and_zoned_times(api):
    tc, _ = api
    replay(tc, "c")
    for d in (GUL, MDP):
        rec = record(tc, d)
        assert rec["confidence_band"] != "high" and rec["review_required"]
        caveats = " ".join(rec["caveats"])
        assert rec["freshness"]["pressure"]["sensor_id"] in caveats and "UTC+6" in caveats
        assert not TS_WITHOUT_ZONE.search(caveats.replace(" UTC+6", " UTC"))      # every time has its zone
    alert = tc.get(f"/api/v1/queue/{GUL}").json()["bangla_alert"]["text"]
    assert "২০৮ মিনিট দেরি হচ্ছে" in alert                                      # 208 min before 18:00Z
    frozen_changes = record(tc, GUL)["frozen"]["changes_since_freeze"]
    assert any("RPT-1001" in c for c in frozen_changes) and any("RPT-1003" in c for c in frozen_changes)


def test_c_restore_ends_the_freeze(api):
    tc, st = api
    replay(tc, "c")
    r = replay(tc, "c-restore")
    assert {b["row_origin"] for b in r["batches"]} == {"generated_restore"}
    q = queue(tc)
    assert q["as_of"] == "2025-12-01T19:00:00Z"
    by = {i["dma_id"]: i for i in q["items"]}
    for d in (GUL, MDP, DHN):
        assert by[d]["freshness"]["pressure"] == {**by[d]["freshness"]["pressure"], "status": "live",
                                                  "last_live_at": "2025-12-01T19:00:00Z"}
        assert not by[d]["degraded"] and not by[d]["frozen"]["is_frozen"]
        assert "degraded_feed" not in rules(record(tc, d))
    assert by[GUL]["confidence"] > CAPS["stale"]                                  # the cap no longer applies
    with st.store.read() as conn:
        from nrw.ingest.queries import global_ingest_status
        assert global_ingest_status(conn, q["as_of"])["status"] == "ok"


# ================================================================== B and C together (doc/09 s5)
def test_b_then_c_equals_c_then_b_through_the_api():
    results = []
    for order in (("b", "c"), ("c", "b")):
        tc, _ = make_client()
        try:
            for sid in order:
                replay(tc, sid)
            results.append(summary(tc))
            by = items(tc)
            assert by[DHN]["conflicts"] == ["report_vs_scada_conflict"] and not by[DHN]["degraded"]
            assert by[GUL]["frozen"]["is_frozen"] and by[MDP]["frozen"]["is_frozen"]
        finally:
            tc.__exit__(None, None, None)
    assert results[0] == results[1]


def test_b_and_c_twice_change_nothing(api):
    tc, st = api
    replay(tc, "b")
    replay(tc, "c")
    once, snaps = summary(tc), snapshot_count(st)
    for sid in ("b", "c", "b", "c"):
        assert replay(tc, sid)["changed"] is False
    assert summary(tc) == once and snapshot_count(st) == snaps


def test_reset_after_replay_keeps_the_audit(api):
    tc, st = api
    replay(tc, "b")
    snap = queue(tc)["snapshot_id"]
    r = tc.post("/api/v1/cases/CASE-WO-9100/transitions",
                json={"action": "assign", "actor": COORD, "snapshot_id": snap,
                      "assigned_to": {"crew_id": "CREW-N1"}, "review_note": "reports only; verify first"})
    assert r.status_code == 200
    assert tc.post("/api/v1/baseline/reset", json={"actor": COORD}).json()["epoch"] == 2
    exported = list(csv.DictReader(io.StringIO(tc.get("/api/v1/audit/export?epoch=all").text)))
    assert any(e["epoch"] == "1" and e["event_type"] == "assigned" and e["case_id"] == "CASE-WO-9100"
               for e in exported)
    q = queue(tc)
    assert q["epoch"] == 2 and q["as_of"] == "2025-12-01T16:14:00Z"
    assert tc.get("/api/v1/cases/CASE-WO-9100").json()["status"] == "open"
    assert items(tc)[DHN]["conflicts"] == []                                     # B is gone with the new epoch


# ================================================================== Scenario E (doc/09 s6)
def test_scn_e1_e2_merge_by_wo_id_keeps_owner(api):
    tc, st = api
    before = tc.get("/api/v1/cases/CASE-WO-8831").json()
    n_cases = len(tc.get("/api/v1/cases").json()["items"])
    replay(tc, "e")
    case = tc.get("/api/v1/cases/CASE-WO-8831").json()
    assert case["status"] == "closed" and case["closed_at"] == "2025-12-01T20:15:00Z"
    assert case["resolution_code"] == "leak_repaired"
    assert case["notes"] == "Acoustic survey confirmed joint leak; clamped."
    for key in ("owner", "assigned_to", "assignee_role"):
        assert case[key] == before[key]
    assert case["owner"] == "crew_lead_night"
    assert len(tc.get("/api/v1/cases").json()["items"]) == n_cases              # no second case
    # An update for an unknown work order is rejected with its reason code.
    doc = json.loads((DP / "scenarios/scenario_e_case_closure/work_order_update.json").read_text())
    doc["wo_id"] = "WO-0000"
    r = tc.post("/api/v1/ingest/work_order_update",
                files={"file": ("work_order_update.json", json.dumps(doc).encode(), "application/json")})
    body = r.json()
    reasons = [x["reason_code"] for x in body.get("rejections", [])] or \
              [d["reason"] for d in body.get("error", {}).get("details", [])]
    assert "unknown_wo_id" in reasons


def test_scn_e3_one_audit_event_even_after_a_second_replay(api):
    tc, _ = api
    replay(tc, "e")
    replay(tc, "e")
    evs = [e for e in tc.get("/api/v1/cases/CASE-WO-8831/events").json()["items"]
           if e["event_type"] == "work_order_update"]
    assert len(evs) == 1
    ev = evs[0]
    assert ev["source"] == "ingest:work_order_update.json"
    assert (ev["from_status"], ev["to_status"]) == ("open", "closed")
    assert ev["details"]["closed_at"] == "2025-12-01T20:15:00Z"
    assert ev["details"]["resolution_code"] == "leak_repaired" and ev["details"]["notes"].startswith("Acoustic")


def test_scn_e4_new_row_and_starter_rows_unchanged(api):
    tc, st = api
    before = starter_state(st)
    replay(tc, "e")
    new = rows(st, "SELECT * FROM dma_metrics WHERE dma_id = ? AND ts = '2025-12-02T00:00:00Z'", (GUL,))
    assert [(x["metered_consumption_kl"], x["night_flow_kl_h"], x["inflow_kl"], x["row_origin"]) for x in new] == \
           [(707.0, 18.9, 745.0, "scenario_e")]
    assert starter_state(st) == before
    starter = rows(st, "SELECT * FROM dma_metrics WHERE dma_id = ? AND ts = '2025-12-01T00:00:00Z'", (GUL,))[0]
    assert (starter["metered_consumption_kl"], starter["night_flow_kl_h"], starter["inflow_kl"]) == (706.0, 21.5, 778.0)


def test_scn_e5_rank_refresh(api):
    tc, st = api
    snaps = snapshot_count(st)
    replay(tc, "e")
    q = queue(tc)
    assert snapshot_count(st) == snaps + 1 and q["as_of"] == "2025-12-02T00:00:00Z"
    gul = next(i for i in q["items"] if i["dma_id"] == GUL)
    assert gul["cases"] == []                                                    # no non-closed case
    hyd = next(f for f in gul["factors"] if f["name"] == "hydraulic")["detail"]
    assert hyd["work_order_component"] == 0                                      # closed WO out of the factor
    assert "night_flow_uplift" not in [p["type"] for p in gul["patterns"]]
    html = tc.get("/cases/CASE-WO-8831").text
    assert "st-closed" in html and "Work order update (from file)" in html


# ================================================================== Scenario A (doc/09 s7)
def test_scn_a1_row_stored_with_flag_array_and_no_tag(api):
    tc, st = api
    snaps = snapshot_count(st)
    replay(tc, "a")
    new = rows(st, "SELECT * FROM dma_metrics WHERE dma_id = ? AND ts = '2025-12-02T00:00:00Z'", (JTR,))
    assert len(new) == 1 and json.loads(new[0]["data_quality_flags"]) == ["billing_batch"]
    assert new[0]["row_origin"] == "scenario_a" and snapshot_count(st) == snaps + 1
    cols = [c["name"] for c in rows(st, "PRAGMA table_info(dma_metrics)")]
    assert not any("ground_truth" in c for c in cols)                            # NO-08


def test_scn_a2_a3_billing_artifact_signature(api):
    tc, _ = api
    replay(tc, "a")
    rec = record(tc, JTR)
    ev = next(p["evidence"] for p in rec["patterns"] if p["type"] == "billing_artifact")
    assert ev["metered_consumption_kl"] == 612.0 and ev["inflow_kl"] == 462.0 and ev["apparent_loss_kl"] == -150.0
    alt = {a["hypothesis"]: a["status"] for a in rec["alternatives"]}
    assert alt["billing_cycle_data_artifact"] == "supported"
    trace = next(t for t in rec["policy_trace"] if t["rule"] == "billing_artifact")
    assert "temporal" in trace["effect"].lower()
    assert rec["review_required"] and rec["next_step"] == "dma_review"
    assert [d for d, i in items(tc).items() if "billing_artifact" in rules(record(tc, d))] == [JTR]
    hyd = next(f for f in rec["factors"] if f["name"] == "hydraulic")["detail"]
    assert hyd["work_order_component"] > 0                                       # WO-9155 still counts
    assert "SITE-005" in [s["site_id"] for s in rec["impact"]["critical_sites"]]  # the hospital still counts
    assert "suspected loss" not in tc.get(f"/api/v1/queue/{JTR}").json()["evidence_card"]["pattern"].lower()


# ================================================================== Scenario D (doc/09 s8)
def test_scn_d1_two_rows_one_snapshot(api):
    tc, st = api
    before, snaps = starter_state(st), snapshot_count(st)
    replay(tc, "d")
    new = rows(st, "SELECT ts, row_origin FROM dma_metrics WHERE dma_id = ? AND row_origin = 'scenario_d' ORDER BY ts",
               (MDP,))
    assert [(x["ts"], x["row_origin"]) for x in new] == [("2025-12-02T00:00:00Z", "scenario_d"),
                                                         ("2025-12-03T00:00:00Z", "scenario_d")]
    assert snapshot_count(st) == snaps + 1 and starter_state(st) == before


def test_scn_d2_multi_cause_narrative(api):
    tc, _ = api
    replay(tc, "d")
    d = tc.get(f"/api/v1/queue/{MDP}").json()
    rec = d["record"]
    types = [p["type"] for p in rec["patterns"]]
    assert "demand_surge" in types and "night_flow_uplift" in types
    assert "Demand surge (heat)" in d["evidence_card"]["pattern"] and "Night-flow uplift" in d["evidence_card"]["pattern"]
    alt = {a["hypothesis"]: a["status"] for a in rec["alternatives"]}
    assert alt["physical_loss"] == "supported" and alt["demand_surge_heat"] == "supported"
    assert rec["crew"]["feasible"] is False and "no crew data for this shift" in (rec["crew"]["reason"] or "")
    assert queue(tc)["as_of"] == "2025-12-03T00:00:00Z"


# ================================================================== the two end-to-end flows (doc/09 s10)
def test_flow_1_detect_to_case_closure(api):
    tc, _ = api
    gul = items(tc)[GUL]
    assert "night_flow_uplift" in [p["type"] for p in gul["patterns"]]                # detect
    assert tc.get(f"/dma/{GUL}").status_code == 200                                    # explain
    assert gul["rank"] == 1 and gul["crew"]["slot"] == 1                               # prioritise
    snap = queue(tc)["snapshot_id"]
    assert tc.post("/api/v1/cases/CASE-WO-8831/transitions", json={
        "action": "assign", "actor": COORD, "snapshot_id": snap, "assigned_to": {"crew_id": "CREW-N1"},
        "review_note": "acoustic check first"}).status_code == 200                     # assign
    assert tc.post("/api/v1/cases/CASE-WO-8831/transitions",
                   json={"action": "acknowledge", "actor": CREW}).status_code == 200   # monitor
    replay(tc, "e")                                                                    # recover
    case = tc.get("/api/v1/cases/CASE-WO-8831").json()
    assert case["status"] == "closed" and case["owner"] == "crew_lead_night"
    evs = tc.get("/api/v1/cases/CASE-WO-8831/events").json()["items"]
    assert [e["event_type"] for e in evs][-3:] == ["assigned", "acknowledged", "work_order_update"]
    assert evs[-1]["from_status"] == "in_progress"


def test_flow_2_stale_feed_back_live(api):
    tc, _ = api
    replay(tc, "c")                                                                    # detect
    assert "degraded_feed" in rules(record(tc, GUL)) and "degraded_feed" not in rules(record(tc, DHN))
    snap = queue(tc)["snapshot_id"]
    body = {"action": "assign", "actor": COORD, "snapshot_id": snap, "assigned_to": {"crew_id": "CREW-N1"}}
    r = tc.post("/api/v1/cases/CASE-WO-8831/transitions", json=body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "review_note_required"
    r = tc.post("/api/v1/cases/CASE-WO-8831/transitions", json={**body, "review_note": "feed stale; verify first"})
    ev = r.json()["event"]
    assert ev["review_required_at_action"] is True and ev["confidence_at_action"] <= CAPS["stale"]   # RES-03
    replay(tc, "c-restore")                                                            # recover
    gul = items(tc)[GUL]
    assert not gul["frozen"]["is_frozen"] and gul["freshness"]["pressure"]["status"] == "live"


def test_scenario_ids_are_a_closed_list(api):
    tc, _ = api
    for bad in ("f", "B", "..", "scenario_b_report_flood"):
        assert tc.post(f"/api/v1/scenarios/{bad}/replay").status_code in (404, 422)
