"""M4: fusion policy, ranking, crew plan, rank freeze, fallback ranker, recompute (doc/05)."""
from __future__ import annotations

import ast
import itertools
import threading

import httpx
import pytest

from nrw.fusion import policy as fusion_policy
from nrw.fusion.recompute import HttpScoringClient, ProbeState, Recomputer, load_latest
from tests.helpers import ROOT, SCEN, InProcessClient, baseline_store, ingest_file, recompute

ROLES = ("temporal", "hydraulic", "citizen", "impact")


def replay(store, name):
    files = {
        "a": [("dma_metrics", "scenario_a_billing_spike/dma_metrics_overlay.csv")],
        "b": [("citizen_reports", "scenario_b_report_flood/citizen_reports_burst.csv"),
              ("dma_metrics", "scenario_b_report_flood/dma_metrics_overlay.csv")],
        "c": [("pressure_feed_status", "scenario_c_stale_pressure/pressure_feed_status.json")],
        "d": [("dma_metrics", "scenario_d_combined_stress/dma_metrics_overlay.csv")],
        "e": [("work_order_update", "scenario_e_case_closure/work_order_update.json"),
              ("dma_metrics", "scenario_e_case_closure/dma_metrics_normalize.csv")],
    }[name]
    for entity, rel in files:
        ingest_file(store, entity, SCEN / rel, f"scenario_{name}")


@pytest.fixture()
def store():
    s = baseline_store()
    yield s
    s.close()


def rules(record):
    return [t["rule"] for t in record["policy_trace"]]


# ------------------------------------------------------------------ baseline
def test_baseline_queue_shape(store):
    snap = recompute(store)
    assert len(snap.records) == 8 and [r["rank"] for r in snap.records] == list(range(1, 9))
    assert snap.ranker == "fusion" and snap.as_of == "2025-12-01T16:14:00Z"
    gul = snap.record("DMA-GUL-014")
    assert gul["rank"] == 1 and gul["agreement"] and gul["confidence"] <= 0.90
    assert gul["next_step"] == "acoustic_survey"
    assert {f["name"] for f in gul["factors"]} == set(ROLES)
    assert gul["priority_score"] == pytest.approx(sum(f["contribution"] for f in gul["factors"]), abs=0.05)
    jtr = snap.record("DMA-JTR-002")
    assert "no pressure telemetry" in jtr["caveats"] and jtr["confidence"] <= 0.70
    assert jtr["confidence_band"] != "high"


def test_all_roles_affect_rank(store):
    """AI-01: removing any one role's term changes at least one score."""
    base = recompute(store)
    for name in ROLES:
        alt = recompute(store, InProcessClient(disabled={name}))
        assert any(abs(alt.record(d)["priority_score"] - base.record(d)["priority_score"]) > 0.01
                   for d in (r["dma_id"] for r in base.records)), name


def test_crew_plan_baseline_only_crew_n1(store):
    snap = recompute(store)
    crews = snap.header["crews"]
    assert crews["CREW-N1"]["free"] == 2
    assert all(crews[c]["free"] == 0 for c in ("CREW-N2", "CREW-D1", "CREW-D2", "CREW-D3"))
    planned = [(r["dma_id"], r["crew"]["crew_id"], r["crew"]["slot"]) for r in snap.records if r["crew"]["feasible"]]
    assert planned == [("DMA-GUL-014", "CREW-N1", 1), ("DMA-MDP-007", "CREW-N1", 2)]
    dhn = snap.record("DMA-DHN-003")
    assert dhn["next_step"] == "verify" and not dhn["crew"]["feasible"]
    assert dhn["crew"]["reason"].startswith("no crew this shift")


# ------------------------------------------------------------------ scenarios
def test_scenario_b_conflict_only_on_dhn(store):
    replay(store, "b")
    snap = recompute(store)
    dhn = snap.record("DMA-DHN-003")
    assert dhn["conflicts"] == ["report_vs_scada_conflict"]
    assert dhn["next_step"] == "verify" and dhn["review_required"] and dhn["confidence"] <= 0.55
    citizen = next(f for f in dhn["factors"] if f["name"] == "citizen")
    assert citizen["contribution"] <= 15
    trace = next(t for t in dhn["policy_trace"] if t["rule"] == "report_vs_scada_conflict")
    assert trace["values"]["raw_supply_reports_6h"] == 9 and trace["values"]["distinct_reports"] == 3
    assert next(a for a in dhn["alternatives"] if a["hypothesis"] == "duplicated_or_viral_reports")["status"] == "supported"
    others = [r for r in snap.records if r["dma_id"] != "DMA-DHN-003"]
    assert all(not r["conflicts"] for r in others)


def test_scenario_c_per_dma_degraded(store):
    replay(store, "c")
    snap = recompute(store)
    gul, mdp, dhn = (snap.record(d) for d in ("DMA-GUL-014", "DMA-MDP-007", "DMA-DHN-003"))
    assert gul["degraded"] and gul["frozen"]["frozen_at"] == "2025-12-01T14:32:00Z" and gul["confidence"] <= 0.60
    assert mdp["degraded"] and mdp["frozen"]["frozen_at"] == "2025-12-01T10:05:00Z" and mdp["confidence"] <= 0.40
    assert not dhn["degraded"] and not dhn["frozen"]["is_frozen"]
    assert gul["freshness"]["pressure"] == {"sensor_id": "SNS-GUL-14A", "status": "stale",
                                           "last_live_at": "2025-12-01T14:32:00Z"}
    assert gul["freshness"]["metrics"]["last_observation_ts"] == "2025-12-01T00:00:00Z"   # last reading kept
    assert gul["freshness"]["metrics"]["flags_effective_at"] == "2025-12-01T18:00:00Z"     # distinct times
    assert gul["evaluation_time"] == "2025-12-01T14:32:00Z"
    assert [c for c in gul["frozen"]["changes_since_freeze"] if c.startswith("citizen report")] == [
        "citizen report RPT-1001 at 2025-12-01T16:05:00Z", "citizen report RPT-1002 at 2025-12-01T16:12:00Z",
        "citizen report RPT-1003 at 2025-12-01T16:14:00Z"]
    assert gul["roles"]["citizen"]["details"]["reports_in_window"] == 0   # not in the frozen score
    assert snap.header["global_ingest_status"]["status"] == "degraded"


def test_b_then_c_equals_c_then_b():
    def run(order):
        s = baseline_store()
        for name in order:
            replay(s, name)
            recompute(s)
        snap = recompute(s)
        s.close()
        return {r["dma_id"]: (r["rank"], r["priority_score"], r["confidence"], r["review_required"], r["degraded"],
                              r["frozen"]["frozen_at"], r["next_step"]) for r in snap.records}
    assert run("bc") == run("cb")


def test_scenario_a_billing_artifact(store):
    replay(store, "a")
    snap = recompute(store)
    jtr = snap.record("DMA-JTR-002")
    assert "billing_artifact" in rules(jtr) and jtr["review_required"] and "billing artifact" in jtr["review_reasons"]
    assert jtr["next_step"] == "dma_review"
    alt = {a["hypothesis"]: a["status"] for a in jtr["alternatives"]}
    assert alt["billing_cycle_data_artifact"] == "supported" and alt["physical_loss"] == "not_supported"
    impact = jtr["roles"]["impact"]["details"]["criteria"]
    assert impact["sla_urgency"] > 0 and impact["critical_sites"] > 0                    # WO-9155 and SITE-005 count
    assert [s["site_type"] for s in jtr["impact"]["critical_sites"]] == ["hospital"]
    assert jtr["roles"]["hydraulic"]["details"]["work_order_component"] > 0


def test_scenario_d_multi_cause_and_no_crew_data(store):
    replay(store, "d")
    snap = recompute(store)
    mdp = snap.record("DMA-MDP-007")
    types = {p["type"] for p in mdp["patterns"]}
    assert {"demand_surge", "night_flow_uplift"} <= types
    surge = next(t for t in mdp["policy_trace"] if t["rule"] == "demand_surge")
    assert surge["effect"].startswith("multi-cause")
    assert {a["hypothesis"]: a["status"] for a in mdp["alternatives"]}["demand_surge_heat"] == "supported"
    assert snap.as_of == "2025-12-03T00:00:00Z"
    assert all(r["crew"]["reason"] == "no crew data for this shift" for r in snap.records
               if r["crew"]["required_crew_type"])


def test_scenario_e_refresh(store):
    replay(store, "e")
    snap = recompute(store)
    gul = snap.record("DMA-GUL-014")
    assert "night_flow_uplift" not in {p["type"] for p in gul["patterns"]}
    assert all(w["wo_id"] != "WO-8831" for w in gul["roles"]["hydraulic"]["details"]["work_orders"])
    assert gul["rank"] > 1


def test_e_while_frozen_does_not_move_score(store):
    replay(store, "c")
    frozen = recompute(store).record("DMA-GUL-014")
    replay(store, "e")
    after = recompute(store).record("DMA-GUL-014")
    assert after["frozen"]["is_frozen"] and after["priority_score"] == frozen["priority_score"]
    assert any("WO-8831 closed" in c for c in after["frozen"]["changes_since_freeze"])


# ------------------------------------------------------------------ NO-04: never high on gaps or stale data
@pytest.mark.parametrize("scenarios,disabled", list(itertools.product(["", "b", "c", "bc", "a", "d", "e"],
                                                                      [None, *ROLES])))
def test_no_high_band_with_gap_degraded_or_late(scenarios, disabled):
    s = baseline_store()
    for name in scenarios:
        replay(s, name)
    snap = recompute(s, InProcessClient(disabled={disabled} if disabled else set()))
    for r in snap.records:
        if r["gaps"] or r["degraded"] or "missing_or_late_data" in rules(r):
            assert r["confidence_band"] != "high" and r["confidence"] < 0.75, (r["dma_id"], rules(r))
        if r["gaps"]:
            assert r["review_required"]
        assert r["confidence"] <= 0.90
    s.close()


def test_one_role_down_fuses_the_rest(store):
    snap = recompute(store, InProcessClient(disabled={"citizen"}))
    gul = snap.record("DMA-GUL-014")
    assert snap.ranker == "fusion" and gul["gaps"] == ["citizen"]
    assert "role_unavailable" in rules(gul) and gul["review_required"]
    assert next(f for f in gul["factors"] if f["name"] == "citizen")["contribution"] == 0


# ------------------------------------------------------------------ fallback ranker (RES-01)
@pytest.mark.parametrize("reason", ["transport_error", "timeout", "http_error", "invalid_response"])
def test_fallback_when_scoring_fails(store, reason):
    snap = recompute(store, InProcessClient(fail=reason))
    assert snap.ranker == "fallback" and snap.ranker_reason == reason and snap.model_version is None
    assert snap.header["fallback_banner"].startswith("Model service unavailable")
    for r in snap.records:
        assert r["ranker"] == "fallback" and r["confidence"] == 0.30 and r["review_required"]
        assert r["gaps"] == list(ROLES) and r["model_version"] is None
    assert snap.records[0]["dma_id"] == "DMA-GUL-014"


def test_fallback_when_all_roles_unavailable(store):
    snap = recompute(store, InProcessClient(disabled=set(ROLES)))
    assert snap.ranker == "fallback" and snap.ranker_reason == "all_roles_unavailable"


def test_http_client_maps_failures(monkeypatch, store):
    client = HttpScoringClient("http://127.0.0.1:9", 0.5)
    assert recompute(store, client).ranker_reason == "transport_error"

    def fake_post(*_a, **_k):
        return httpx.Response(200, content=b"{not json")
    monkeypatch.setattr(httpx, "post", fake_post)
    assert recompute(store, client).ranker_reason == "invalid_response"
    monkeypatch.setattr(httpx, "post", lambda *_a, **_k: httpx.Response(503, content=b"{}"))
    assert recompute(store, client).ranker_reason == "http_error"


def test_fallback_points(store):
    snap = recompute(store, InProcessClient(fail="transport_error"))
    gul = snap.record("DMA-GUL-014")
    pts = {f["name"]: f["contribution"] for f in gul["factors"]}
    assert pts["night_flow_vs_baseline"] == 30          # about +18 %
    assert pts["work_order_open_7d"] == 10 and pts["critical_site"] == 15
    assert pts["reports_6h"] == 0                       # RPT-1003 is an explicit duplicate: 2 left
    assert gul["next_step"] == "verify"


def test_per_dma_guard(store, monkeypatch):
    real = fusion_policy.fuse_dma

    def flaky(ctx, roles, policy):
        if ctx.dma_id == "DMA-MDP-007":
            raise RuntimeError("boom")
        return real(ctx, roles, policy)
    from nrw.fusion import recompute as rc
    monkeypatch.setattr(rc, "fuse_dma", flaky)
    snap = recompute(store)
    assert len(snap.records) == 8 and snap.ranker == "fusion"
    assert snap.record("DMA-MDP-007")["ranker"] == "fallback"
    assert snap.record("DMA-GUL-014")["ranker"] == "fusion"

    from nrw.fusion import fallback
    monkeypatch.setattr(fallback, "fallback_dma", lambda *a, **k: 1 / 0)
    snap = recompute(store)
    mdp = snap.record("DMA-MDP-007")
    assert mdp["ranker"] == "error" and mdp["rank"] == 8 and mdp["review_required"]
    assert mdp["caveats"] == ["could not be assessed"]


# ------------------------------------------------------------------ recompute mechanics
def test_snapshot_persisted_and_deterministic(store):
    a = recompute(store)
    b = recompute(store)
    assert b.seq == a.seq + 1 and a.input_fingerprint == b.input_fingerprint
    strip = lambda s: [{k: v for k, v in r.items() if k not in ("snapshot_id", "computed_at")} for r in s.records]  # noqa: E731
    assert strip(a) == strip(b)
    with store.read() as conn:
        latest = load_latest(conn)
    assert latest.snapshot_id == b.snapshot_id and strip(latest) == strip(b)


def test_concurrent_requests_coalesce(store):
    r = Recomputer(store, InProcessClient())
    threads = [threading.Thread(target=r.request, args=("test",)) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    with store.read() as conn:
        n = conn.execute("SELECT COUNT(*) AS n FROM ranking_snapshots").fetchone()["n"]
    assert 1 <= n <= 6 and r.current is not None and not r.status()["recompute_pending"]
    r.note_input()
    assert r.status()["recompute_pending"]


def test_probe_change_rule():
    p = ProbeState(2)
    up = ("up", frozenset(ROLES))
    down = ("down", frozenset())
    assert p.observe(up, None) is None             # first result needs two equal results
    assert p.observe(up, None) == "probe"          # first confirmed result counts
    assert p.observe(up, None) is None
    assert p.observe(down, None) is None           # one result is not a change
    assert p.observe(up, None) is None
    assert p.observe(down, None) is None
    assert p.observe(down, None) == "probe"        # confirmed down: recompute falls back
    assert p.observe(up, "probe") is None
    assert p.observe(up, "probe") == "probe"       # back up: recompute
    assert p.observe(up, "probe") is None          # fell back again: wait for the next change
    assert p.observe(up, "ingest") == "probe"      # a fallback from another trigger: one retry
    q = ProbeState(2)
    q.observe(up, None)
    q.observe(up, None)
    q2 = ("up", frozenset(ROLES) - {"citizen"})    # a changed DISABLED_ROLES counts
    q.observe(q2, None)
    assert q.observe(q2, None) == "probe"


# ------------------------------------------------------------------ structural guards
APP_SIDE = ("api", "fusion", "ingest", "cases", "common", "contracts")


def test_import_rule_app_side_never_imports_roles():
    for pkg in APP_SIDE:
        for path in (ROOT / "nrw" / pkg).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module]
                assert not any(n.startswith("nrw.intelligence") for n in names), path


def test_clock_guard_scoring_never_reads_wall_clock():
    banned = ("wall_now", "datetime.now", "datetime.utcnow", "time.time", "date.today")
    files = [ROOT / "nrw/fusion" / f for f in ("policy.py", "ranking.py", "fallback.py", "inputs.py")]
    files += list((ROOT / "nrw/intelligence").rglob("*.py"))
    for path in files:
        text = path.read_text(encoding="utf-8")
        for word in banned:
            assert word not in text, (path.name, word)
