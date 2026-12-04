"""M8: the offline validation harness runs and its results hold (doc/04 s9, AI-08, DAT-04, NO-08)."""
from __future__ import annotations

import ast

import pytest

from tests.helpers import ROOT
from tools import validate_offline as harness


@pytest.fixture(scope="module")
def result():
    return harness.run()


def test_tagged_rows_all_match(result):
    t = result["tagged_rows"]
    assert t["rows_total"] == 8 and t["matched_tag"] == 8 and t["matched_doc04"] == 8
    other = t["other_rows"]
    assert other["generated"]["rows"] > 0
    assert sum(v["night_flow_uplift"] for v in other.values()) == 0          # no uplift on untagged rows


def test_holdout_leak_found_and_negative_control_clean(result):
    rows = {x["dma_id"]: x for x in result["holdout"]["rows"]}
    assert rows["DMA-BRD-005"]["detected"] == ["night_flow_uplift"] and rows["DMA-BRD-005"]["match"]
    assert rows["DMA-UTT-011"]["detected"] == [] and rows["DMA-UTT-011"]["match"]
    assert all(x["rdm06_night_below_hourly_inflow"] for x in rows.values())
    assert (rows["DMA-BRD-005"]["metered_consumption_kl"], rows["DMA-BRD-005"]["inflow_kl"]) == (378.0, 400.0)


def test_citizen_recovery_and_language(result):
    c = result["citizen"]
    assert c["hints_recovered_when_hidden"] == c["hints"]
    assert c["links_recovered_when_hidden"] >= 4                             # the Scenario B burst links
    assert all(x["detected"] == "banglish" for x in c["language_checks"]) and len(c["language_checks"]) == 2


def test_every_role_moves_the_order_somewhere(result):
    assert all(harness.all_roles_move_order(result["ablation"]).values())


def test_harness_is_outside_the_running_system():
    """The harness may read the tag; nothing under nrw/ imports the harness."""
    for path in (ROOT / "nrw").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [a.name for a in node.names] + [getattr(node, "module", None) or ""]
                assert not any(n.startswith("tools") for n in names), path
