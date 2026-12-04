"""Read model over the stored state: the data clock and the effective feed state (ADR 0006, doc/03 s2.1).

Effective sensor status = the row with the greatest `effective_at` <= t. Effective flags =
the newer of the newest metric row and the newest flag overlay, both <= t (an overlay wins a
tie). Status is never inferred from age.
"""
from __future__ import annotations

import json
import sqlite3
from typing import Any

CLOCK_SQL = """
SELECT MAX(t) AS as_of FROM (
  SELECT MAX(ts) AS t FROM dma_metrics
  UNION ALL SELECT MAX(effective_at) FROM metric_flag_overlays
  UNION ALL SELECT MAX(ts) FROM citizen_reports
  UNION ALL SELECT MAX(ts_start) FROM pressure_events
  UNION ALL SELECT MAX(ts_end) FROM pressure_events
  UNION ALL SELECT MAX(last_live_at) FROM sensor_feed_status
  UNION ALL SELECT MAX(opened_at) FROM cases WHERE wo_id IS NOT NULL
  UNION ALL SELECT MAX(closed_at) FROM cases WHERE wo_id IS NOT NULL
)
"""


def data_clock(conn: sqlite3.Connection) -> str | None:
    """`as_of`: the latest data-supplied event time in the stored data of the current epoch."""
    row = conn.execute(CLOCK_SQL).fetchone()
    return row["as_of"] if row else None


def dmas(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute("SELECT * FROM dma ORDER BY dma_id")]


def metric_rows(conn: sqlite3.Connection, dma_id: str, upto: str) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM dma_metrics WHERE dma_id = ? AND ts <= ? ORDER BY ts", (dma_id, upto))
    out = []
    for r in rows:
        d = dict(r)
        d["data_quality_flags"] = json.loads(d["data_quality_flags"])
        out.append(d)
    return out


def effective_sensors(conn: sqlite3.Connection, dma_id: str, at: str) -> list[dict[str, Any]]:
    """The effective status of each sensor of the DMA at time `at` (one row per sensor)."""
    rows = conn.execute(
        "SELECT s.* FROM sensor_feed_status s JOIN ("
        "  SELECT sensor_id, MAX(effective_at) AS eff FROM sensor_feed_status"
        "  WHERE dma_id = ? AND effective_at <= ? GROUP BY sensor_id) m"
        " ON s.sensor_id = m.sensor_id AND s.effective_at = m.eff ORDER BY s.sensor_id",
        (dma_id, at))
    return [dict(r) for r in rows]


def effective_flags(conn: sqlite3.Connection, dma_id: str, at: str) -> dict[str, Any]:
    metric = conn.execute("SELECT ts, data_quality_flags FROM dma_metrics WHERE dma_id = ? AND ts <= ?"
                          " ORDER BY ts DESC LIMIT 1", (dma_id, at)).fetchone()
    overlay = conn.execute("SELECT effective_at, data_quality_flags FROM metric_flag_overlays"
                           " WHERE dma_id = ? AND effective_at <= ? ORDER BY effective_at DESC LIMIT 1",
                           (dma_id, at)).fetchone()
    candidates = []
    if metric is not None:
        candidates.append((metric["ts"], 0, json.loads(metric["data_quality_flags"]), "metrics"))
    if overlay is not None:
        candidates.append((overlay["effective_at"], 1, json.loads(overlay["data_quality_flags"]), "overlay"))
    if not candidates:
        return {"flags": [], "effective_at": None, "source": None}
    ts, _, flags, source = max(candidates)
    return {"flags": flags, "effective_at": ts, "source": source}


def global_ingest_status(conn: sqlite3.Connection, at: str | None) -> dict[str, Any]:
    if at is None:
        return {"status": "ok", "effective_at": None}
    row = conn.execute("SELECT * FROM ingest_status WHERE effective_at <= ? ORDER BY effective_at DESC LIMIT 1",
                       (at,)).fetchone()
    return {"status": row["global_ingest_status"], "effective_at": row["effective_at"]} if row else \
        {"status": "ok", "effective_at": None}
