"""Builds the POST /v1/score request from the stored data (doc/08 s5, doc/02 s5).

Called inside one read transaction, so every bundle sees the same committed state. Each DMA has
its own evaluation time (as_of, or frozen_at for a degraded DMA, ADR 0014): a bundle holds only
records observed up to that time. `ground_truth_tag` is not stored, so it cannot be sent (NO-08).
"""
from __future__ import annotations

import json
import sqlite3
from datetime import timedelta

from nrw.common.clock import fmt_ts, parse_ts
from nrw.contracts.role_io import (CitizenReport, CriticalSite, DailyRow, DmaBundle, DmaMasterEntry, GazetteerEntry,
                                   PressureEvent, ScoreRequest, SensorStatus, SharedContext, WorkOrder)
from nrw.ingest import queries

REPORT_WINDOW_H = 24


def _metric_row(r: sqlite3.Row) -> DailyRow:
    return DailyRow(ts=r["ts"], metered_consumption_kl=r["metered_consumption_kl"], night_flow_kl_h=r["night_flow_kl_h"],
                    inflow_kl=r["inflow_kl"], data_quality_flags=json.loads(r["data_quality_flags"]),
                    row_origin=r["row_origin"])


def work_orders_open_at(conn: sqlite3.Connection, dma_id: str, at: str) -> list[WorkOrder]:
    """Work orders not closed at `at`: opened at or before it, and closed_at null or later than it."""
    out = []
    for r in conn.execute("SELECT * FROM cases WHERE dma_id = ? AND wo_id IS NOT NULL AND opened_at <= ? ORDER BY wo_id",
                          (dma_id, at)):
        closed_at = r["closed_at"]
        if closed_at is not None and closed_at <= at:
            continue
        if closed_at is None and r["status"] == "closed":
            continue
        status = r["status"] if closed_at is None else "open"
        out.append(WorkOrder(wo_id=r["wo_id"], opened_at=r["opened_at"], type=r["type"], status=status,
                             closed_at=None, priority_hint=r["priority_hint"],
                             sla_hours_remaining=r["sla_hours_remaining"]))
    return out


def build_bundle(conn: sqlite3.Connection, dma_id: str, at: str) -> DmaBundle:
    rows = conn.execute("SELECT * FROM dma_metrics WHERE dma_id = ? AND ts <= ? ORDER BY ts", (dma_id, at)).fetchall()
    flags = queries.effective_flags(conn, dma_id, at)
    sensors = queries.effective_sensors(conn, dma_id, at)
    sensor = None
    if sensors:
        order = {"offline": 0, "stale": 1, "live": 2}
        s = sorted(sensors, key=lambda x: order.get(x["feed_status"], 3))[0]   # the worst feed counts
        sensor = SensorStatus(sensor_id=s["sensor_id"], feed_status=s["feed_status"], last_live_at=s["last_live_at"],
                              effective_at=s["effective_at"])
    events = [PressureEvent(event_id=r["event_id"], ts_start=r["ts_start"],
                            ts_end=r["ts_end"] if r["ts_end"] and r["ts_end"] <= at else None,
                            severity=r["severity"], pressure_kpa=r["pressure_kpa"])
              for r in conn.execute("SELECT * FROM pressure_events WHERE dma_id = ? AND ts_start <= ? ORDER BY ts_start",
                                    (dma_id, at))]
    sites = [CriticalSite(site_id=r["site_id"], site_type=r["site_type"], lat=r["lat"], lon=r["lon"])
             for r in conn.execute("SELECT * FROM critical_sites WHERE dma_id = ? ORDER BY site_id", (dma_id,))]
    return DmaBundle(
        dma_id=dma_id, evaluation_time=at,
        daily_rows=[_metric_row(r) for r in rows if not r["is_intraday"]],
        intraday_rows=[_metric_row(r) for r in rows if r["is_intraday"]],
        effective_flags=flags["flags"], flags_effective_at=flags["effective_at"], sensor_status=sensor,
        pressure_events=events, work_orders=work_orders_open_at(conn, dma_id, at), critical_sites=sites)


def build_request(conn: sqlite3.Connection, as_of: str, eval_times: dict[str, str]) -> ScoreRequest:
    master = [DmaMasterEntry(dma_id=r["dma_id"], centroid_lat=r["centroid_lat"], centroid_lon=r["centroid_lon"],
                             population_est=r["population_est"] or 0)
              for r in conn.execute("SELECT * FROM dma ORDER BY dma_id")]
    gazetteer = [GazetteerEntry(landmark_id=r["landmark_id"], landmark=r["landmark"], aliases=r["aliases"],
                                dma_id=r["dma_id"], lat=r["lat"], lon=r["lon"])
                 for r in conn.execute("SELECT * FROM landmark_gazetteer ORDER BY landmark_id")]
    earliest = min(parse_ts(t) for t in eval_times.values()) if eval_times else parse_ts(as_of)
    window_start = fmt_ts(earliest - timedelta(hours=REPORT_WINDOW_H))
    reports = [CitizenReport(report_id=r["report_id"], ts=r["ts"], channel=r["channel"], text=r["text"],
                             language=r["language"], landmark=r["landmark"], dma_id_hint=r["dma_id_hint"],
                             lat=r["lat"], lon=r["lon"], duplicate_of=r["duplicate_of"])
               for r in conn.execute("SELECT * FROM citizen_reports WHERE ts >= ? AND ts <= ? ORDER BY ts, report_id",
                                     (window_start, as_of))]
    bundles = [build_bundle(conn, d.dma_id, eval_times.get(d.dma_id, as_of)) for d in master]
    return ScoreRequest(as_of=as_of, shared=SharedContext(dma_master=master, gazetteer=gazetteer,
                                                          citizen_reports=reports), dmas=bundles)


def dma_state(conn: sqlite3.Connection, dma_id: str, as_of: str) -> dict:
    """Freshness state of one DMA at `as_of` (never at its freeze time): drives degraded_feed,
    missing_or_late_data and the freshness badges."""
    newest_daily = conn.execute("SELECT * FROM dma_metrics WHERE dma_id = ? AND ts <= ? AND is_intraday = 0"
                                " ORDER BY ts DESC LIMIT 1", (dma_id, as_of)).fetchone()
    newest_reading = conn.execute("SELECT ts FROM dma_metrics WHERE dma_id = ? AND ts <= ? ORDER BY ts DESC LIMIT 1",
                                  (dma_id, as_of)).fetchone()
    return {
        "dma_id": dma_id,
        "sensors": queries.effective_sensors(conn, dma_id, as_of),
        "flags": queries.effective_flags(conn, dma_id, as_of),
        "newest_daily_ts": newest_daily["ts"] if newest_daily else None,
        "newest_daily_flags": json.loads(newest_daily["data_quality_flags"]) if newest_daily else [],
        "newest_daily_inflow_missing": bool(newest_daily) and newest_daily["inflow_kl"] is None,
        "last_reading_ts": newest_reading["ts"] if newest_reading else None,
    }


def changes_since(conn: sqlite3.Connection, dma_id: str, start: str, end: str) -> list[str]:
    """Records for the DMA observed after its freeze time and up to `as_of`: shown on the card,
    not counted in the frozen score. Reports are listed when their hint names the DMA."""
    out: list[str] = []
    for r in conn.execute("SELECT ts, is_intraday FROM dma_metrics WHERE dma_id = ? AND ts > ? AND ts <= ? ORDER BY ts",
                          (dma_id, start, end)):
        out.append(f"{'point-in-time check' if r['is_intraday'] else 'daily metric row'} at {r['ts']}")
    for r in conn.execute("SELECT effective_at, data_quality_flags FROM metric_flag_overlays"
                          " WHERE dma_id = ? AND effective_at > ? AND effective_at <= ? ORDER BY effective_at",
                          (dma_id, start, end)):
        out.append(f"metric flags {'|'.join(json.loads(r['data_quality_flags']))} from {r['effective_at']}")
    for r in conn.execute("SELECT report_id, ts FROM citizen_reports WHERE dma_id_hint = ? AND ts > ? AND ts <= ?"
                          " ORDER BY ts, report_id", (dma_id, start, end)):
        out.append(f"citizen report {r['report_id']} at {r['ts']}")
    for r in conn.execute("SELECT event_id, ts_start FROM pressure_events WHERE dma_id = ? AND ts_start > ? AND ts_start <= ?"
                          " ORDER BY ts_start", (dma_id, start, end)):
        out.append(f"pressure event {r['event_id']} from {r['ts_start']}")
    for r in conn.execute("SELECT wo_id, closed_at FROM cases WHERE dma_id = ? AND closed_at > ? AND closed_at <= ?"
                          " ORDER BY closed_at", (dma_id, start, end)):
        out.append(f"work order {r['wo_id']} closed at {r['closed_at']}")
    return out


def crews_and_assignments(conn: sqlite3.Connection) -> tuple[list[dict], list[dict]]:
    crews = [dict(r) for r in conn.execute("SELECT * FROM crews ORDER BY crew_id")]
    active = [dict(r) for r in conn.execute(
        "SELECT case_id, dma_id, assigned_crew_id, status FROM cases"
        " WHERE assigned_crew_id IS NOT NULL AND status != 'closed' ORDER BY case_id")]
    return crews, active
