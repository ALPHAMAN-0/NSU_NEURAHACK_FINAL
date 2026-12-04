"""M3: the four roles against the doc/04 fixture tables (AI-01, AI-02, FN-02, FN-10)."""
from __future__ import annotations

import pytest

from nrw.intelligence.text import classify, detect_language
from tests.helpers import SCEN, baseline_store, ingest_file, patterns, role, score


@pytest.fixture()
def store():
    s = baseline_store()
    yield s
    s.close()


# ---------------------------------------------------------------- Temporal (doc/04 s3)
def test_uplift_gul_014_on_2025_12_01(store):
    t = role(score(store), "DMA-GUL-014", "temporal")
    assert "night_flow_uplift" in patterns(t)
    assert t.details["deviation_pct"] == pytest.approx(18.1, abs=0.5)
    assert t.details["baseline_mix"] == {"generated": 25, "starter": 3}
    assert t.details["nrw_band_kl_day"]["low"] <= t.details["nrw_band_kl_day"]["high"]
    assert 0 <= t.score <= 1 and t.confidence <= 0.9


def test_billing_artifact_starter_dhn_2025_11_30(store):
    t = role(score(store, {"DMA-DHN-003": "2025-11-30T00:00:00Z"}), "DMA-DHN-003", "temporal")
    assert "billing_artifact" in patterns(t)
    ev = next(p for p in t.patterns if p.type == "billing_artifact").evidence
    assert ev["apparent_loss_kl"] == pytest.approx(-129.3)
    assert "night_flow_uplift" not in patterns(t)


def test_billing_artifact_scenario_a_detected_from_signature(store):
    ingest_file(store, "dma_metrics", SCEN / "scenario_a_billing_spike/dma_metrics_overlay.csv", "scenario_a")
    t = role(score(store), "DMA-JTR-002", "temporal")
    ev = next(p for p in t.patterns if p.type == "billing_artifact").evidence
    assert ev["apparent_loss_kl"] == pytest.approx(-150.0)


def test_demand_surge_starter_mdp_2025_11_29(store):
    t = role(score(store, {"DMA-MDP-007": "2025-11-29T00:00:00Z"}), "DMA-MDP-007", "temporal")
    assert "demand_surge" in patterns(t)


def test_demand_surge_scenario_d(store):
    ingest_file(store, "dma_metrics", SCEN / "scenario_d_combined_stress/dma_metrics_overlay.csv", "scenario_d")
    t12 = role(score(store, {"DMA-MDP-007": "2025-12-02T00:00:00Z"}), "DMA-MDP-007", "temporal")
    t13 = role(score(store), "DMA-MDP-007", "temporal")
    assert "demand_surge" not in patterns(t12)
    assert "demand_surge" in patterns(t13)
    assert "night_flow_uplift" in patterns(t13)        # multi-cause: heat and a real leak


def test_no_uplift_after_normalising_scenario_e(store):
    ingest_file(store, "dma_metrics", SCEN / "scenario_e_case_closure/dma_metrics_normalize.csv", "scenario_e")
    t = role(score(store), "DMA-GUL-014", "temporal")
    assert "night_flow_uplift" not in patterns(t)
    assert t.details["deviation_pct"] < 10


def test_intraday_check_is_point_in_time_not_daily(store):
    ingest_file(store, "dma_metrics", SCEN / "scenario_b_report_flood/dma_metrics_overlay.csv", "scenario_b")
    t = role(score(store), "DMA-DHN-003", "temporal")
    assert t.details["evaluated_ts"] == "2025-12-01T00:00:00Z"
    assert t.details["latest_intraday"]["label"] == "point-in-time check at 2025-12-01T18:00:00Z"
    assert t.details["flat"] is True and t.score < 0.2


def test_insufficient_baseline_caps_confidence(store):
    t = role(score(store, {"DMA-GUL-014": "2025-11-03T00:00:00Z"}), "DMA-GUL-014", "temporal")
    assert t.score == 0 and t.confidence <= 0.40 and "insufficient baseline" in t.assumptions


# ---------------------------------------------------------------- Hydraulic (doc/04 s4)
def test_hydraulic_rule_branches_at_baseline(store):
    resp = score(store)
    gul, mdp, dhn = (role(resp, d, "hydraulic") for d in ("DMA-GUL-014", "DMA-MDP-007", "DMA-DHN-003"))
    assert gul.details["events"][0]["recency"] == 1.0            # PE-4401 ongoing
    assert mdp.details["events"][0]["recency"] == 0.7            # PE-4402 ended < 24 h ago
    assert dhn.details["events"][0]["recency"] == 0.4            # PE-4403 ended 24-72 h ago
    ages = {w["wo_id"]: w["age_days"] for r in (gul, mdp, dhn) for w in r.details["work_orders"]}
    assert ages == {"WO-8831": 13, "WO-9012": 6, "WO-9100": 2}
    assert "long_open_work_order" in patterns(gul) and "long_open_work_order" not in patterns(mdp)
    assert gul.confidence == 0.9
    jtr = role(resp, "DMA-JTR-002", "hydraulic")
    assert jtr.confidence == 0.4 and "no pressure telemetry" in jtr.assumptions


# ---------------------------------------------------------------- Citizen (doc/04 s5)
CATEGORY_TABLE = {
    "মোহাম্মদপুর বেড়িবাধে পানির চাপ খুব কম": "low_pressure",           # RPT-1001
    "Low pressure near Beribadh WASA line": "low_pressure",               # RPT-1002
    "বেড়িবাধে পানি আসে না পুরো রাত": "no_water",                         # RPT-1003
    "Mirpur 10 e shower e pani kom": "low_pressure",                       # RPT-1010
    "Dhanmondi road e matro trickle": "low_pressure",                      # RPT-1020
    "ধানমন্ডি ২৭-এ পানি নেই": "no_water",                                  # RPT-B-0001/2/8/10
    "Dhanmondi 27 no water": "no_water",                                   # RPT-B-0003
    "চাপ একদম কম": "low_pressure",                                         # RPT-B-0004
    "WASA line dry Dhanmondi 27": "no_water",                              # RPT-B-0005
    "ধানমন্ডি ২৭ জলাবদ্ধতা না পানি নেই": "no_water",                       # RPT-B-0006, not waterlogging
    "low pressure dhanmondi": "low_pressure",                              # RPT-B-0007
    "help dhanmondi water": "other",                                       # RPT-B-0009: no complaint keyword
}


@pytest.mark.parametrize("text,expected", list(CATEGORY_TABLE.items()))
def test_category_table(text, expected):
    assert classify(text) == expected


def test_waterlogging_still_detected_when_not_negated():
    assert classify("রাস্তায় জলাবদ্ধতা খুব বেশি") == "waterlogging"


def test_banglish_detected_despite_en_label():
    assert detect_language("Mirpur 10 e shower e pani kom") == "banglish"
    assert detect_language("Dhanmondi road e matro trickle") == "banglish"


def test_scenario_b_burst_dedup_and_cluster(store):
    ingest_file(store, "citizen_reports", SCEN / "scenario_b_report_flood/citizen_reports_burst.csv", "scenario_b")
    resp = score(store, as_of="2025-12-01T18:00:00Z")
    c = role(resp, "DMA-DHN-003", "citizen")
    assert c.details["raw_supply_count_6h"] == 9                  # RPT-B-0009 is not a supply complaint
    cluster = next(p for p in c.patterns if p.type == "report_cluster").evidence
    assert cluster["distinct_count"] == 3                         # social group + app + call_center stay distinct
    assert cluster["channel_mix"] == {"social": 7, "app": 1, "call_center": 1}
    assert c.score == pytest.approx(0.5)                          # U = 0.5 + 1 + 1
    by_id = {r["report_id"]: r for r in c.details["reports"]}
    assert by_id["RPT-B-0003"]["group_id"] == by_id["RPT-B-0001"]["group_id"]   # across languages
    for rid in ("RPT-B-0005", "RPT-B-0007", "RPT-B-0009"):
        assert rid in by_id                                       # located without a hint


def test_scenario_b_dedup_without_explicit_links(store, tmp_path):
    src = (SCEN / "scenario_b_report_flood/citizen_reports_burst.csv").read_text().splitlines()
    hidden = [src[0]] + [",".join(line.split(",")[:6] + ["", "", "", ""]) for line in src[1:]]
    path = tmp_path / "burst_hidden.csv"
    path.write_text("\n".join(hidden) + "\n")
    ingest_file(store, "citizen_reports", path)
    c = role(score(store, as_of="2025-12-01T18:00:00Z"), "DMA-DHN-003", "citizen")
    assert c.details["distinct_count"] == 3
    by_id = {r["report_id"]: r for r in c.details["reports"]}
    assert by_id["RPT-B-0003"]["group_id"] == by_id["RPT-B-0001"]["group_id"]


def test_vague_location_mirpur_alone_needs_review(store, tmp_path):
    path = tmp_path / "vague.csv"
    path.write_text("report_id,ts,channel,text,language,landmark,dma_id_hint,lat,lon,duplicate_of\n"
                    "RPT-V-1,2025-12-01T15:00:00Z,social,Mirpur e pani nai,en,Mirpur,,,,\n")
    ingest_file(store, "citizen_reports", path)
    resp = score(store)
    assert [u.report_id for u in resp.unresolved_reports] == ["RPT-V-1"]
    for dma in ("DMA-MDP-007", "DMA-MDP-019"):
        assert "RPT-V-1" not in [r["report_id"] for r in role(resp, dma, "citizen").details["reports"]]


def test_baseline_gul_reports_not_a_cluster(store):
    c = role(score(store), "DMA-GUL-014", "citizen")
    assert c.details["raw_supply_count_6h"] == 3 and c.details["distinct_count"] == 2
    assert "report_cluster" not in patterns(c)


# ---------------------------------------------------------------- Impact (doc/04 s6)
def test_impact_criteria_and_defaults(store):
    resp = score(store)
    gul = role(resp, "DMA-GUL-014", "impact")
    assert gul.details["criteria"]["critical_sites"] == pytest.approx(0.8)   # clinic within 400 m
    assert gul.details["criteria"]["population"] == pytest.approx(42000 / 61000, abs=1e-3)
    jtr = role(resp, "DMA-JTR-002", "impact")
    assert jtr.details["criteria"]["critical_sites"] > 0                    # hospital SITE-005
    mot = role(resp, "DMA-MOT-012", "impact")
    assert "no open work order: sla_urgency 0" in mot.assumptions


def test_impact_band_unknown_when_temporal_disabled(store):
    gul = role(score(store, disabled={"temporal"}), "DMA-GUL-014", "impact")
    assert gul.confidence == pytest.approx(0.72) and gul.details["criteria"]["loss_volume"] == 0


# ---------------------------------------------------------------- Guard and NO-15
def test_disabled_role_unavailable_others_run(store):
    resp = score(store, disabled={"citizen"})
    assert resp.role_status["citizen"] == "disabled"
    assert role(resp, "DMA-GUL-014", "citizen").status == "unavailable"
    assert role(resp, "DMA-GUL-014", "temporal").status == "ok"


def test_failing_role_is_unavailable(store, monkeypatch):
    from nrw.intelligence.roles import hydraulic
    monkeypatch.setattr(hydraulic, "score_all", lambda *a: 1 / 0)
    resp = score(store)
    assert resp.role_status["hydraulic"] == "error"
    assert role(resp, "DMA-GUL-014", "hydraulic").status == "unavailable"
    assert role(resp, "DMA-GUL-014", "impact").status == "ok"


def test_illegal_connection_review_changes_no_score_or_pattern(store, tmp_path):
    before = score(store)
    path = tmp_path / "wo.csv"
    path.write_text("wo_id,dma_id,opened_at,type,status,priority_hint,sla_hours_remaining,assignee_role\n"
                    "WO-7777,DMA-MOT-012,2025-11-01T09:00:00Z,illegal_connection_review,open,high,1,null\n")
    ingest_file(store, "work_orders", path)
    after = score(store)
    for name in ("temporal", "hydraulic", "citizen", "impact"):
        b, a = role(before, "DMA-MOT-012", name), role(after, "DMA-MOT-012", name)
        assert (b.score, patterns(b)) == (a.score, patterns(a))
