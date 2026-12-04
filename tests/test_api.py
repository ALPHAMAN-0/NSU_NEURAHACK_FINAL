"""M5: cases, audit, operator API and nrwctl (doc/06, doc/08)."""
from __future__ import annotations

import csv
import io

import pytest
from fastapi.testclient import TestClient

from nrw.api import state as state_mod
from nrw.api.app import create_app
from nrw.api.state import AppState
from nrw.ingest.store import Store
from tests.helpers import DP, InProcessClient

COORD = {"role": "coordinator", "name": "Coordinator A"}
CREW = {"role": "crew_lead", "name": "Crew Lead B"}
ANALYST = {"role": "analyst", "name": "Analyst C"}


def make_client(client=None):
    st = AppState(store=Store(":memory:"), client=client or InProcessClient())
    app = create_app(st, background=False)
    tc = TestClient(app)
    tc.__enter__()
    app.state.boot_thread.join(timeout=60)
    return tc, st


@pytest.fixture()
def api():
    tc, st = make_client()
    yield tc, st
    tc.__exit__(None, None, None)


def snap_id(tc):
    return tc.get("/api/v1/queue").json()["snapshot_id"]


def transition(tc, case_id, **body):
    body.setdefault("snapshot_id", snap_id(tc))
    return tc.post(f"/api/v1/cases/{case_id}/transitions", json=body)


# ------------------------------------------------------------------ read paths
def test_health_version_queue(api):
    tc, _ = api
    h = tc.get("/health").json()
    assert h["status"] in ("ok", "degraded") and h["components"]["datastore"]["status"] == "ok"
    assert h["as_of"] == "2025-12-01T16:14:00Z" and h["ranker"] == "fusion"
    assert tc.get("/api/v1/version").json() == {"api_version": "api-0.1.0", "policy_version": "policy-0.1.0",
                                                "model_version": "roles-0.1.0"}
    q = tc.get("/api/v1/queue").json()
    assert len(q["items"]) == 8 and q["trigger"] == "startup" and q["epoch"] == 1
    gul = q["items"][0]
    assert gul["dma_id"] == "DMA-GUL-014" and gul["name"] == "Mohammadpur Beribadh"
    assert gul["cases"][0]["case_id"] == "CASE-WO-8831" and gul["cases"][0]["owner"] == "crew_lead_night"
    assert gul["latest_review"] is None
    for item in q["items"]:
        assert "confidence" in item and "review_required" in item     # AI-06 on every item


def test_queue_detail_card_and_alert(api):
    tc, _ = api
    d = tc.get("/api/v1/queue/DMA-GUL-014").json()
    card = d["evidence_card"]
    assert card["rank"] == "PRIORITY CASE: DMA-GUL-014 | Rank #1"
    assert "Night-flow uplift" in card["pattern"] and "WO-8831 open 13d" in card["evidence"]
    assert "clinic within" in card["impact"] and "(estimate)" in card["impact"]
    assert card["next_step"] == "Acoustic crew – verify before excavation"
    assert "DMA-GUL-014 এলাকায় রাতে পানির প্রবাহ স্বাভাবিকের চেয়ে ১৮% বেশি।" in d["bangla_alert"]["text"]
    assert d["record"]["policy_version"] == "policy-0.1.0"
    assert tc.get("/api/v1/queue/DMA-XXX-999").status_code == 404
    bad = tc.get("/api/v1/queue/not-a-dma")
    assert bad.status_code == 422 and "not-a-dma" not in bad.text


def test_no_snapshot_yet_is_503():
    st = AppState(store=Store(":memory:"), client=InProcessClient())
    app = create_app(st, background=False)
    with TestClient(app) as tc:
        app.state.boot_thread.join(timeout=60)
        st.recomputer.current = None
        r = tc.get("/api/v1/queue")
        assert r.status_code == 503 and r.json()["error"]["code"] == "no_snapshot_yet"


def test_reference_data(api):
    tc, _ = api
    dmas = tc.get("/api/v1/dmas").json()["items"]
    assert len(dmas) == 8 and sum(1 for d in dmas if d["polygon"]) == 2
    gul = next(d for d in dmas if d["dma_id"] == "DMA-GUL-014")
    assert [s["site_type"] for s in gul["critical_sites"]] == ["clinic", "school"] and gul["zone_code"] == "GUL"
    crews = {c["crew_id"]: c for c in tc.get("/api/v1/crews").json()["items"]}
    assert crews["CREW-N1"]["free_slots"] == 2 and crews["CREW-N1"]["on_shift_at_as_of"]
    assert crews["CREW-N2"]["free_slots"] == 0 and crews["CREW-D1"]["on_shift_at_as_of"] is False


# ------------------------------------------------------------------ case workflow
def test_walkthrough_case_wo_8831(api):
    tc, _ = api
    r = transition(tc, "CASE-WO-8831", action="assign", actor=COORD,
                   assigned_to={"crew_id": "CREW-N1"}, review_note="Verify with acoustic crew first")
    assert r.status_code == 200, r.text
    case, ev = r.json()["case"], r.json()["event"]
    assert case["status"] == "assigned" and case["owner"] == "crew_lead_night"
    assert case["assigned_to"] == {"role": "crew_lead_night", "crew_id": "CREW-N1"}
    assert ev["event_type"] == "assigned" and ev["confidence_at_action"] is not None
    assert ev["evidence_ref"].endswith("/DMA-GUL-014") and ev["actor_name"] == "Coordinator A"
    assert ev["policy_version"] == "policy-0.1.0" and ev["model_version"] == "roles-0.1.0"
    r = transition(tc, "CASE-WO-8831", action="acknowledge", actor=CREW)
    assert r.status_code == 200 and r.json()["case"]["status"] == "in_progress"
    assert r.json()["case"]["owner"] == "crew_lead_night" and r.json()["case"]["next_step"] == "acoustic_survey"
    events = tc.get("/api/v1/cases/CASE-WO-8831/events").json()["items"]
    assert [e["event_type"] for e in events] == ["assigned", "acknowledged"]
    crews = {c["crew_id"]: c for c in tc.get("/api/v1/crews").json()["items"]}
    assert crews["CREW-N1"]["free_slots"] == 1


def test_guards(api):
    tc, _ = api
    r = transition(tc, "CASE-WO-8831", action="acknowledge", actor=CREW)
    assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_transition"
    r = transition(tc, "CASE-WO-8831", action="assign", actor=CREW, assigned_to={"crew_id": "CREW-N1"})
    assert r.status_code == 403
    r = transition(tc, "CASE-WO-8831", action="assign", actor=COORD, assigned_to={"crew_id": "CREW-N2"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "crew_not_available"
    r = transition(tc, "CASE-WO-8831", action="assign", actor=COORD, assigned_to={"crew_id": "CREW-D1"})
    assert r.status_code == 409
    r = transition(tc, "CASE-WO-8831", action="escalate", actor=COORD, reason="needs engineer")
    assert r.status_code == 422                                            # owner would be empty
    r = transition(tc, "CASE-WO-8831", action="assign", actor={"role": "coordinator", "name": "Real Person"},
                   assigned_to={"crew_id": "CREW-N1"})
    assert r.status_code == 422 and "Real Person" not in r.text           # NO-07, no echo
    r = transition(tc, "CASE-WO-8831", action="close", actor=COORD, resolution_code="MARKER_BAD_CODE")
    assert r.status_code == 422 and "MARKER_BAD_CODE" not in r.text
    r = transition(tc, "CASE-WO-8831", action="close", actor=COORD, resolution_code="other", surprise=1)
    assert r.status_code == 422                                            # unknown field refused
    assert tc.post("/api/v1/cases/CASE-WO-0000/transitions",
                   json={"action": "close", "actor": COORD, "resolution_code": "other"}).status_code == 404
    events = tc.get("/api/v1/cases/CASE-WO-8831/events").json()["items"]
    assert events == []                                                    # nothing written on refusal


def test_crew_capacity(api):
    tc, _ = api
    for cid in ("CASE-WO-8831", "CASE-WO-9100"):
        r = transition(tc, cid, action="assign", actor=COORD, assigned_to={"crew_id": "CREW-N1"}, review_note="ok")
        assert r.status_code == 200, r.text
    r = transition(tc, "CASE-WO-9155", action="assign", actor=COORD, assigned_to={"crew_id": "CREW-N1"},
                   review_note="ok")
    assert r.status_code == 409 and r.json()["error"]["code"] == "crew_at_capacity"
    q = tc.get("/api/v1/queue").json()
    assert q["crews"]["CREW-N1"]["free"] == 0


def test_review_note_required_after_b(api):
    tc, _ = api
    assert tc.post("/api/v1/scenarios/b/replay").status_code == 200
    dhn = next(i for i in tc.get("/api/v1/queue").json()["items"] if i["dma_id"] == "DMA-DHN-003")
    assert dhn["review_required"] and dhn["next_step"] == "verify"
    r = transition(tc, "CASE-WO-9100", action="assign", actor=COORD, assigned_to={"crew_id": "CREW-N1"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "review_note_required"
    r = transition(tc, "CASE-WO-9100", action="assign", actor=COORD, assigned_to={"crew_id": "CREW-N1"},
                   review_note="Reports only; verify on site first")
    assert r.status_code == 200
    ev = r.json()["event"]
    assert ev["review_required_at_action"] is True and ev["details"]["review_note"].startswith("Reports only")


def test_escalate_changes_owner_close_keeps_it(api):
    tc, _ = api
    r = transition(tc, "CASE-WO-9100", action="escalate", actor=ANALYST, reason="meter question",
                   escalated_to="meter_audit_team")
    assert r.status_code == 200 and r.json()["case"]["owner"] == "meter_audit_team"
    r = transition(tc, "CASE-WO-9100", action="close", actor=CREW, resolution_code="no_leak_found", notes="checked")
    assert r.json()["case"]["status"] == "closed" and r.json()["case"]["owner"] == "meter_audit_team"
    r = transition(tc, "CASE-WO-9100", action="close", actor=CREW, resolution_code="other")
    assert r.status_code == 409                                            # nothing leaves closed


def test_open_case(api):
    tc, _ = api
    r = tc.post("/api/v1/cases", json={"dma_id": "DMA-MOT-012", "actor": COORD})
    assert r.status_code == 201
    case = r.json()["case"]
    assert case["case_id"] == "CASE-OP-1-1" and case["owner"] == "control_room_coordinator" and case["status"] == "open"
    assert tc.post("/api/v1/cases", json={"dma_id": "DMA-MOT-012", "actor": COORD}).status_code == 409
    assert tc.post("/api/v1/cases", json={"dma_id": "DMA-XXX-999", "actor": COORD}).status_code == 404
    item = next(i for i in tc.get("/api/v1/queue").json()["items"] if i["dma_id"] == "DMA-MOT-012")
    assert item["cases"][0]["case_id"] == "CASE-OP-1-1"


def test_analyst_review_changes_nothing(api):
    tc, _ = api
    before = tc.get("/api/v1/queue").json()
    body = {"action": "mark_false_positive", "actor": ANALYST, "reason": "billing_spike", "note": "batch run"}
    assert tc.post("/api/v1/queue/DMA-JTR-002/reviews", json={**body, "actor": COORD}).status_code == 403
    r = tc.post("/api/v1/queue/DMA-JTR-002/reviews", json=body)
    assert r.status_code == 200 and r.json()["event_type"] == "false_positive_marked"
    assert r.json()["case_id"] == "CASE-WO-9155"
    after = tc.get("/api/v1/queue").json()
    assert after["snapshot_id"] == before["snapshot_id"]                  # no recompute
    jtr = next(i for i in after["items"] if i["dma_id"] == "DMA-JTR-002")
    assert jtr["latest_review"]["reason"] == "billing_spike"
    assert [(i["dma_id"], i["priority_score"]) for i in after["items"]] == \
           [(i["dma_id"], i["priority_score"]) for i in before["items"]]
    r = tc.post("/api/v1/queue/DMA-JTR-002/reviews", json={"action": "validate_signal", "actor": ANALYST, "note": "ok"})
    assert r.json()["event_type"] == "signal_validated"


# ------------------------------------------------------------------ ingest, replay, reset, export
def test_ingest_upload_invalid_file(api):
    tc, _ = api
    before = snap_id(tc)
    with open(DP / "samples" / "invalid_ingest.csv", "rb") as fh:
        r = tc.post("/api/v1/ingest/dma_metrics", files={"file": ("invalid_ingest.csv", fh)})
    body = r.json()
    assert r.status_code == 200 and (body["accepted"], body["rejected"]) == (0, 6)
    assert [x["reason_code"] for x in body["rejections"]] == ["schema_violation", "invalid_timestamp", "unknown_dma_id",
                                                              "schema_violation", "not_a_number",
                                                              "missing_required_field"]
    assert body["row_origin"] == "upload" and snap_id(tc) == before      # nothing accepted: no recompute
    rej = tc.get("/api/v1/ingest/rejections", params={"batch_id": body["batch_id"]}).json()["items"]
    assert len(rej) == 6
    r = tc.post("/api/v1/ingest/dma_metrics", files={"file": ("x.csv", b"\xff\xfe bad")})
    assert r.status_code == 422 and r.json()["error"]["code"] == "file_invalid"
    assert tc.post("/api/v1/ingest/not_an_entity", files={"file": ("x.csv", b"a")}).status_code == 422


def test_replay_b_twice_changes_nothing(api):
    tc, _ = api
    first = tc.post("/api/v1/scenarios/b/replay").json()
    assert first["changed"] and first["snapshot_id"] != "SNAP-1-00001"
    second = tc.post("/api/v1/scenarios/b/replay").json()
    assert not second["changed"] and second["snapshot_id"] == first["snapshot_id"]
    assert all(b["accepted"] == 0 and b["rejected"] == 0 for b in second["batches"])
    assert tc.post("/api/v1/scenarios/z/replay").status_code == 422


def test_scenario_e_merge_by_wo_id(api):
    tc, _ = api
    r = tc.post("/api/v1/scenarios/e/replay").json()
    assert r["changed"]
    case = tc.get("/api/v1/cases/CASE-WO-8831").json()
    assert case["status"] == "closed" and case["closed_at"] == "2025-12-01T20:15:00Z"
    assert case["resolution_code"] == "leak_repaired" and case["notes"].startswith("Acoustic survey")
    assert case["owner"] == "crew_lead_night" and case["assignee_role"] == "crew_lead_night"
    tc.post("/api/v1/scenarios/e/replay")
    events = tc.get("/api/v1/cases/CASE-WO-8831/events").json()["items"]
    assert [e["event_type"] for e in events] == ["work_order_update"]
    assert events[0]["source"] == "ingest:work_order_update.json" and events[0]["from_status"] == "open"
    assert tc.get("/api/v1/queue").json()["as_of"] == "2025-12-02T00:00:00Z"


def test_reset_keeps_audit_and_export(api):
    tc, _ = api
    transition(tc, "CASE-WO-8831", action="assign", actor=COORD, assigned_to={"crew_id": "CREW-N1"}, review_note="x")
    r = tc.post("/api/v1/baseline/reset", json={"actor": COORD})
    assert r.status_code == 200 and r.json()["epoch"] == 2
    q = tc.get("/api/v1/queue").json()
    assert q["epoch"] == 2 and tc.get("/api/v1/cases/CASE-WO-8831").json()["status"] == "open"
    assert tc.get("/api/v1/cases/CASE-WO-8831/events").json()["items"] == []     # current epoch only
    text = tc.get("/api/v1/audit/export").text
    rows = list(csv.DictReader(io.StringIO(text)))
    assert {"epoch", "policy_version", "model_version", "event_type"} <= set(rows[0])
    assert any(r["event_type"] == "assigned" and r["epoch"] == "1" for r in rows)
    current = list(csv.DictReader(io.StringIO(tc.get("/api/v1/audit/export", params={"epoch": "current"}).text)))
    assert all(r["epoch"] == "2" for r in current)


def test_refresh_and_fallback_when_model_down():
    tc, st = make_client(InProcessClient(fail="transport_error"))
    try:
        q = tc.get("/api/v1/queue").json()
        assert q["ranker"] == "fallback" and q["fallback_banner"].startswith("Model service unavailable")
        assert all(i["review_required"] for i in q["items"])
        assert tc.get("/health").json()["status"] == "degraded"
        st.client = st.recomputer.client = InProcessClient()
        r = tc.post("/api/v1/ranking/refresh").json()
        assert r["ranker"] == "fusion"
    finally:
        tc.__exit__(None, None, None)


# ------------------------------------------------------------------ read-only mode (RES-04)
def test_read_only_mode(api, monkeypatch):
    tc, st = api
    monkeypatch.setattr(state_mod, "RETRY_DELAYS", (0, 0, 0))
    st.store.fault = "disk I/O error"
    r = transition(tc, "CASE-WO-8831", action="assign", actor=COORD, assigned_to={"crew_id": "CREW-N1"}, review_note="x")
    assert r.status_code == 503 and r.json()["error"]["code"] == "read_only"
    assert tc.get("/health").json()["status"] == "read_only"
    assert tc.get("/api/v1/queue").status_code == 200                     # reads still served
    assert tc.post("/api/v1/scenarios/b/replay").status_code == 503
    assert not st.trial_write()
    st.store.fault = None
    assert st.trial_write() and not st.read_only
    assert transition(tc, "CASE-WO-8831", action="assign", actor=COORD, assigned_to={"crew_id": "CREW-N1"},
                      review_note="x").status_code == 200


# ------------------------------------------------------------------ nrwctl
def test_nrwctl_over_the_api(api, monkeypatch, capsys):
    tc, _ = api
    from nrw import cli

    class Shim:
        def __init__(self, **_kw):
            pass

        def __enter__(self):
            return tc

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(cli.httpx, "Client", Shim)
    assert cli.main(["replay", "c"]) == 0
    assert '"changed": true' in capsys.readouterr().out
    assert cli.main(["ingest", "dma_metrics", str(DP / "samples" / "invalid_ingest.csv")]) == 0
    out = capsys.readouterr().out
    assert '"rejected": 6' in out and '"row_origin": "starter"' in out
    assert cli.main(["refresh"]) == 0
    capsys.readouterr()
    assert cli.main(["export-audit", "--epoch", "current"]) == 0
    assert capsys.readouterr().out.startswith("event_id,seq,epoch")
    assert cli.main(["reset-baseline"]) == 0


def test_no_auto_dispatch_code_path():
    """NO-05: ingest, fusion, replay and role code never reach the human case-transition functions."""
    import ast
    from tests.helpers import ROOT
    for pkg in ("ingest", "fusion", "intelligence"):
        for path in (ROOT / "nrw" / pkg).rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.ImportFrom) and node.module:
                    assert node.module != "nrw.cases.transitions", path
                    if node.module == "nrw.cases":
                        assert "transitions" not in [a.name for a in node.names], path
