"""M2: ingest spine. doc/03 section 13 items 1-15; INV-01..06; Q-01..Q-08 (DLV-11)."""
from __future__ import annotations

import ast
import csv
import io
import json
import logging
import sqlite3
from pathlib import Path

import pytest

from nrw.common import logs
from nrw.common.config import get_settings
from nrw.ingest import baseline, pipeline, queries
from nrw.ingest.store import Store, current_epoch

ROOT = Path(__file__).resolve().parents[1]
DP = ROOT / "Data_Pack"


@pytest.fixture()
def store():
    s = Store(":memory:")
    baseline.load_baseline(s, "startup")
    yield s
    s.close()


def ingest(store, entity, data: bytes, name="file.csv", origin="upload"):
    with store.write() as conn:
        return pipeline.ingest_bytes(conn, entity, data, name, row_origin=origin,
                                     epoch=current_epoch(conn), source="test", max_bytes=2 * 1024 * 1024)


def count(store, table, where="1=1", args=()):
    with store.read() as conn:
        return conn.execute(f"SELECT COUNT(*) AS n FROM {table} WHERE {where}", args).fetchone()["n"]


# 1. Baseline counts ---------------------------------------------------------------------------
def test_baseline_counts(store):
    assert count(store, "dma") == 8
    assert count(store, "dma_metrics", "row_origin = 'starter'") == 17
    assert count(store, "dma_metrics", "row_origin = 'generated'") == 224
    assert count(store, "dma_boundaries") == 2
    assert count(store, "sensor_feed_status") == 3
    assert count(store, "cases") == 4
    assert count(store, "citizen_reports") == 5
    assert count(store, "critical_sites") == 5 and count(store, "crews") == 5
    assert count(store, "landmark_gazetteer") == 8 and count(store, "pressure_events") == 3


def test_baseline_data_clock_is_latest_starter_report(store):
    with store.read() as conn:
        assert queries.data_clock(conn) == "2025-12-01T16:14:00Z"


# 2. Starter rows unchanged --------------------------------------------------------------------
def test_starter_rows_stored_unchanged(store):
    with open(DP / "samples" / "dma_metrics.csv", encoding="utf-8") as fh:
        source = list(csv.DictReader(fh))
    with store.read() as conn:
        for row in source:
            stored = conn.execute("SELECT * FROM dma_metrics WHERE dma_id = ? AND ts = ?",
                                  (row["dma_id"], row["ts"])).fetchone()
            assert stored["row_origin"] == "starter"
            assert stored["metered_consumption_kl"] == float(row["metered_consumption_kl"])
            assert stored["night_flow_kl_h"] == float(row["night_flow_kl_h"])
            assert stored["inflow_kl"] == float(row["inflow_kl"])
            assert json.loads(stored["data_quality_flags"]) == row["data_quality_flags"].split("|")


# 3. The six rows of invalid_ingest.csv (Q-08, INV-01..06, DAT-03, RES-02) --------------------
EXPECTED_INVALID = [
    (2, "schema_violation", "metered_consumption_kl"),   # INV-01 -50.0
    (3, "invalid_timestamp", "ts"),                      # INV-02 not-a-timestamp
    (4, "unknown_dma_id", "dma_id"),                     # INV-03 DMA-XXX-999
    (5, "schema_violation", "data_quality_flags"),       # INV-04 unknown_flag
    (6, "not_a_number", "metered_consumption_kl"),       # INV-05 abc
    (7, "missing_required_field", "dma_id"),             # INV-06 empty dma_id
]


def test_invalid_ingest_rejects_all_six_with_reasons(store):
    before = count(store, "dma_metrics")
    result = ingest(store, "dma_metrics", (DP / "samples" / "invalid_ingest.csv").read_bytes(), "invalid_ingest.csv")
    assert result.status == "complete"
    assert (result.accepted, result.rejected) == (0, 6)
    got = [(r["row_number"], r["reason_code"], r["field"]) for r in result.rejections]
    assert got == EXPECTED_INVALID
    assert count(store, "dma_metrics") == before
    assert count(store, "ingest_rejections", "batch_id = ?", (result.batch_id,)) == 6


@pytest.mark.parametrize("line,reason,field", EXPECTED_INVALID)
def test_each_invalid_row_alone(store, line, reason, field):
    lines = (DP / "samples" / "invalid_ingest.csv").read_text().splitlines()
    data = (lines[0] + "\n" + lines[line - 1] + "\n").encode()
    result = ingest(store, "dma_metrics", data)
    assert [(r["reason_code"], r["field"]) for r in result.rejections] == [(reason, field)]


# 4. Quirks Q-01..Q-07 ---------------------------------------------------------------------------
def test_q01_flags_string_normalised_to_array(store):
    with store.read() as conn:
        flags = {tuple(json.loads(r["data_quality_flags"])) for r in conn.execute("SELECT data_quality_flags FROM dma_metrics")}
    assert ("billing_batch",) in flags and ("ok",) in flags
    result = ingest(store, "dma_metrics", b"dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags\n"
                                          b"DMA-UTT-011,2025-12-02T00:00:00Z,400,11,410,stale|estimated\n")
    assert result.accepted == 1
    with store.read() as conn:
        row = conn.execute("SELECT data_quality_flags FROM dma_metrics WHERE dma_id='DMA-UTT-011' AND ts='2025-12-02T00:00:00Z'").fetchone()
    assert json.loads(row["data_quality_flags"]) == ["stale", "estimated"]


def test_q02_duplicate_of_stored_as_supplied(store):
    result = ingest(store, "citizen_reports", (DP / "scenarios/scenario_b_report_flood/citizen_reports_burst.csv").read_bytes())
    assert result.accepted == 10
    assert count(store, "citizen_reports", "duplicate_of = 'RPT-B-0001'") == 4
    assert count(store, "citizen_reports", "report_id LIKE 'RPT-B-%' AND duplicate_of IS NULL") == 6


def test_q03_language_kept_and_missing_coordinates_null(store):
    with store.read() as conn:
        r1010 = conn.execute("SELECT language FROM citizen_reports WHERE report_id='RPT-1010'").fetchone()
        r1003 = conn.execute("SELECT lat, lon FROM citizen_reports WHERE report_id='RPT-1003'").fetchone()
    assert r1010["language"] == "en"             # stored as supplied, not trusted later
    assert r1003["lat"] is None and r1003["lon"] is None


def test_q04_overlay_never_changes_metric_rows(store):
    with store.read() as conn:
        before = [dict(r) for r in conn.execute("SELECT dma_id, ts, metered_consumption_kl, night_flow_kl_h, inflow_kl, data_quality_flags FROM dma_metrics ORDER BY dma_id, ts")]
    result = ingest(store, "pressure_feed_status",
                    (DP / "scenarios/scenario_c_stale_pressure/pressure_feed_status.json").read_bytes(),
                    "pressure_feed_status.json", origin="scenario_c")
    assert result.accepted == 6 and result.rejected == 0      # 1 status + 3 sensors + 2 overlays
    with store.read() as conn:
        after = [dict(r) for r in conn.execute("SELECT dma_id, ts, metered_consumption_kl, night_flow_kl_h, inflow_kl, data_quality_flags FROM dma_metrics ORDER BY dma_id, ts")]
        gul = queries.effective_flags(conn, "DMA-GUL-014", "2025-12-01T18:00:00Z")
        mdp = queries.effective_flags(conn, "DMA-MDP-007", "2025-12-01T18:00:00Z")
        sensors = {s["dma_id"]: s["feed_status"] for d in ("DMA-GUL-014", "DMA-MDP-007", "DMA-DHN-003")
                   for s in queries.effective_sensors(conn, d, "2025-12-01T18:00:00Z")}
        clock = queries.data_clock(conn)
    assert before == after
    assert sorted(gul["flags"]) == ["estimated", "stale"] and gul["effective_at"] == "2025-12-01T18:00:00Z"
    assert mdp["flags"] == ["stale"]
    assert sensors == {"DMA-GUL-014": "stale", "DMA-MDP-007": "offline", "DMA-DHN-003": "live"}
    assert clock == "2025-12-01T18:00:00Z"


def test_q05_literal_null_assignee_is_missing_and_owner_defaulted(store):
    with store.read() as conn:
        cases = {r["case_id"]: dict(r) for r in conn.execute("SELECT * FROM cases")}
        events = [r["case_id"] for r in conn.execute("SELECT case_id FROM audit_events WHERE event_type='owner_defaulted'")]
    assert cases["CASE-WO-9100"]["assignee_role"] is None
    assert cases["CASE-WO-9100"]["owner"] == "control_room_coordinator"
    assert cases["CASE-WO-9155"]["owner"] == "control_room_coordinator"
    assert cases["CASE-WO-8831"]["owner"] == "crew_lead_night"
    assert sorted(events) == ["CASE-WO-9100", "CASE-WO-9155"]


def test_q06_reports_without_hint_accepted(store):
    ingest(store, "citizen_reports", (DP / "scenarios/scenario_b_report_flood/citizen_reports_burst.csv").read_bytes())
    for rid in ("RPT-B-0005", "RPT-B-0007", "RPT-B-0009"):
        assert count(store, "citizen_reports", "report_id = ? AND dma_id_hint IS NULL", (rid,)) == 1


def test_q07_negative_apparent_loss_is_accepted(store):
    result = ingest(store, "dma_metrics", (DP / "scenarios/scenario_a_billing_spike/dma_metrics_overlay.csv").read_bytes(),
                    origin="scenario_a")
    assert result.accepted == 1 and result.dropped_tags == 1
    with store.read() as conn:
        row = conn.execute("SELECT * FROM dma_metrics WHERE dma_id='DMA-JTR-002' AND ts='2025-12-02T00:00:00Z'").fetchone()
        dhn = conn.execute("SELECT * FROM dma_metrics WHERE dma_id='DMA-DHN-003' AND ts='2025-11-30T00:00:00Z'").fetchone()
    assert row["inflow_kl"] - row["metered_consumption_kl"] == pytest.approx(-150.0)
    assert json.loads(row["data_quality_flags"]) == ["billing_batch"] and row["row_origin"] == "scenario_a"
    assert dhn["inflow_kl"] - dhn["metered_consumption_kl"] < 0


# 5. Conventions --------------------------------------------------------------------------------
HEADER = b"dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags\n"


@pytest.mark.parametrize("row,reason", [
    (b"DMA-UTT-011,2025-12-02T00:00:00Z,400,11,410,sixth_flag\n", "schema_violation"),
    (b"DMA-UTT-011,2025-12-02T00:00:00,400,11,410,ok\n", "invalid_timestamp"),
    (b"DMA-UTT-011,2025-12-02T00:00:00+06:00,400,11,410,ok\n", "invalid_timestamp"),
    (b"DMA-UTT-011,2999-01-01T00:00:00Z,400,11,410,ok\n", "invalid_timestamp"),
    (b"DMA-UTT-011,2025-12-02T00:00:00Z,1e3,11,410,ok\n", "not_a_number"),
    (b"DMA-UTT-011,2025-12-02T00:00:00Z,400,11\n", "malformed_row"),
])
def test_conventions_rejected(store, row, reason):
    result = ingest(store, "dma_metrics", HEADER + row)
    assert result.rejections[0]["reason_code"] == reason


# 6. Whole-file failures -----------------------------------------------------------------------
@pytest.mark.parametrize("data", [
    b"\xff\xfe\x00bad",                                   # not UTF-8
    b"dma_id,metered_consumption_kl\nDMA-UTT-011,1\n",   # missing required header column
    b"",                                                  # empty
])
def test_whole_file_failures_write_nothing(store, data):
    before = count(store, "dma_metrics")
    result = ingest(store, "dma_metrics", data)
    assert result.status == "failed" and result.rejections[0]["reason_code"] == "file_invalid"
    assert count(store, "dma_metrics") == before


def test_oversize_file_rejected(store):
    with store.write() as conn:
        result = pipeline.ingest_bytes(conn, "dma_metrics", HEADER + b"x" * 200, "big.csv", row_origin="upload",
                                       epoch=1, source="test", max_bytes=100)
    assert result.status == "failed" and result.rejections[0] == {"row_number": 0, "reason_code": "file_invalid", "field": "size"}


def test_invalid_json_document_is_file_invalid(store):
    result = ingest(store, "pressure_feed_status", b"{not json", "x.json")
    assert result.status == "failed"


# 7. Mixed file ------------------------------------------------------------------------------
def test_mixed_file_keeps_valid_rows(store):
    data = HEADER + b"DMA-UTT-011,2025-12-02T00:00:00Z,400,11,410,ok\nDMA-XXX-999,2025-12-02T00:00:00Z,400,11,410,ok\n"
    result = ingest(store, "dma_metrics", data)
    assert (result.accepted, result.rejected) == (1, 1)


# 8. Reject log carries no values -----------------------------------------------------------
def test_reject_log_has_no_raw_values(store):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    logs.add_handler(handler)
    logging.getLogger("nrw").setLevel(logging.INFO)
    try:
        data = HEADER + b"DMA-UTT-011,2025-12-02T00:00:00Z,MARKERVALUE,11,410,ok\n"
        result = ingest(store, "dma_metrics", data)
    finally:
        logging.getLogger("nrw").removeHandler(handler)
    assert "MARKERVALUE" not in stream.getvalue()
    with store.read() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM ingest_rejections WHERE batch_id = ?", (result.batch_id,))]
    assert "MARKERVALUE" not in json.dumps(rows)


# 9. Natural keys ------------------------------------------------------------------------------
def test_same_row_unchanged_changed_row_conflicting(store):
    same = HEADER + b"DMA-GUL-014,2025-12-01T00:00:00Z,706.0,21.5,778.0,ok\n"
    changed = HEADER + b"DMA-GUL-014,2025-12-01T00:00:00Z,999.0,21.5,778.0,ok\n"
    assert ingest(store, "dma_metrics", same).unchanged == 1
    result = ingest(store, "dma_metrics", changed)
    assert result.rejections[0]["reason_code"] == "conflicting_duplicate"
    with store.read() as conn:
        row = conn.execute("SELECT metered_consumption_kl FROM dma_metrics WHERE dma_id='DMA-GUL-014' AND ts='2025-12-01T00:00:00Z'").fetchone()
    assert row["metered_consumption_kl"] == 706.0


def test_feed_status_replayed_twice_is_unchanged(store):
    data = (DP / "scenarios/scenario_c_stale_pressure/pressure_feed_status.json").read_bytes()
    ingest(store, "pressure_feed_status", data, "pressure_feed_status.json")
    again = ingest(store, "pressure_feed_status", data, "pressure_feed_status.json")
    assert (again.accepted, again.unchanged) == (0, 6)


# 12. Epochs -----------------------------------------------------------------------------------
def test_reset_keeps_history_and_starts_new_epoch(store):
    ingest(store, "dma_metrics", (DP / "samples" / "invalid_ingest.csv").read_bytes())
    before_audit = count(store, "audit_events")
    before_rej = count(store, "ingest_rejections")
    result = baseline.load_baseline(store, "cli")
    assert result["epoch"] == 2
    assert count(store, "audit_events") == before_audit + 2        # old events survive, new owner_defaulted
    assert count(store, "ingest_rejections") == before_rej
    assert count(store, "dma_metrics") == 241


def test_failed_reset_keeps_old_epoch(store, monkeypatch):
    bad = [("dma_master", DP / "samples" / "dma_master.csv"), ("dma_metrics", DP / "README.md")]
    monkeypatch.setattr(baseline, "baseline_sources", lambda: bad)
    with pytest.raises(baseline.BaselineFailed):
        baseline.load_baseline(store, "cli")
    with store.read() as conn:
        assert current_epoch(conn) == 1
    assert count(store, "dma_metrics") == 241
    assert count(store, "ingest_batches", "status = 'failed'") >= 2


# 13. NO-08 guard ------------------------------------------------------------------------------
def test_ground_truth_tag_only_named_where_it_is_dropped():
    hits = []
    for path in (ROOT / "nrw").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and node.value == "ground_truth_tag":
                hits.append((path.relative_to(ROOT).as_posix(), node.lineno))
    assert hits == [("nrw/ingest/entities.py", hits[0][1])] if hits else False
    assert len(hits) == 1


def test_ground_truth_tag_never_stored(store):
    ingest(store, "dma_metrics", (DP / "scenarios/scenario_d_combined_stress/dma_metrics_overlay.csv").read_bytes())
    with store.read() as conn:
        for table in [r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]:
            cols = [c["name"] for c in conn.execute(f"PRAGMA table_info({table})")]
            assert "ground_truth_tag" not in cols
            rows = [dict(r) for r in conn.execute(f"SELECT * FROM {table}")]
            for word in ("physical_leak_onset", "heat_demand_surge", "billing_batch_artifact"):
                assert word not in json.dumps(rows)


# 14. Review category is accepted ------------------------------------------------------------
def test_illegal_connection_review_type_accepted(store):
    data = (b"wo_id,dma_id,opened_at,type,status,priority_hint,sla_hours_remaining,assignee_role\n"
            b"WO-7777,DMA-MOT-012,2025-12-01T09:00:00Z,illegal_connection_review,open,low,96,null\n")
    result = ingest(store, "work_orders", data)
    assert result.accepted == 1
    assert count(store, "cases", "case_id = 'CASE-WO-7777'") == 1


# 15. Append-only audit, generator checks ------------------------------------------------------
@pytest.mark.parametrize("stmt", ["UPDATE audit_events SET reason = 'x'", "DELETE FROM audit_events",
                                  "DELETE FROM ingest_rejections", "UPDATE ingest_batches SET status = 'x'"])
def test_history_tables_are_append_only(store, stmt):
    ingest(store, "dma_metrics", (DP / "samples" / "invalid_ingest.csv").read_bytes())
    with pytest.raises(sqlite3.IntegrityError):
        with store.write() as conn:
            conn.execute(stmt)


def test_generator_run_record_checks():
    import importlib.util
    spec = importlib.util.spec_from_file_location("gen", ROOT / "tools" / "generate_history.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    rows = gen.generate(DP)
    record = gen.check(rows, DP)
    assert record["rows"] == 224
    with open(get_settings().generated_dir / "dma_metrics_history.csv", encoding="utf-8") as fh:
        committed = list(csv.DictReader(fh))
    assert len(committed) == 224
    assert [float(r["night_flow_kl_h"]) for r in committed] == [r["night_flow_kl_h"] for r in rows]
