"""SQLite store: one file, WAL mode, opened only by the single `api` process (ADR 0002).

State tables are cleared and rebuilt by a baseline load or reset. History tables (epochs,
batches, rejections, snapshots, fusion records, audit events) are kept, tagged by epoch, and
protected by triggers that abort any UPDATE or DELETE (ADR 0015).
"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

STATE_TABLES = (
    "dma", "dma_metrics", "metric_flag_overlays", "sensor_feed_status", "ingest_status",
    "citizen_reports", "cases", "pressure_events", "critical_sites", "crews",
    "landmark_gazetteer", "dma_boundaries",
)
HISTORY_TABLES = ("epochs", "ingest_batches", "ingest_rejections", "ranking_snapshots",
                  "fusion_records", "audit_events")

_ORIGIN = "row_origin TEXT NOT NULL, row_hash TEXT NOT NULL, batch_id TEXT"

DDL = f"""
CREATE TABLE IF NOT EXISTS epochs (
  epoch INTEGER PRIMARY KEY,
  started_at TEXT NOT NULL,
  trigger TEXT NOT NULL,
  actor TEXT
);
CREATE TABLE IF NOT EXISTS dma (
  dma_id TEXT PRIMARY KEY, name TEXT NOT NULL, zone_code TEXT NOT NULL,
  centroid_lat REAL NOT NULL, centroid_lon REAL NOT NULL, population_est INTEGER,
  pipe_km_est REAL, parent_dma_id TEXT, {_ORIGIN}
);
CREATE TABLE IF NOT EXISTS dma_metrics (
  dma_id TEXT NOT NULL, ts TEXT NOT NULL,
  metered_consumption_kl REAL, night_flow_kl_h REAL, inflow_kl REAL,
  data_quality_flags TEXT NOT NULL, generator_version TEXT, is_intraday INTEGER NOT NULL,
  {_ORIGIN}, PRIMARY KEY (dma_id, ts)
);
CREATE TABLE IF NOT EXISTS metric_flag_overlays (
  dma_id TEXT NOT NULL, effective_at TEXT NOT NULL, data_quality_flags TEXT NOT NULL,
  {_ORIGIN}, PRIMARY KEY (dma_id, effective_at)
);
CREATE TABLE IF NOT EXISTS sensor_feed_status (
  sensor_id TEXT NOT NULL, dma_id TEXT NOT NULL, feed_status TEXT NOT NULL,
  last_live_at TEXT, effective_at TEXT NOT NULL, derived INTEGER NOT NULL DEFAULT 0,
  {_ORIGIN}, PRIMARY KEY (sensor_id, effective_at)
);
CREATE TABLE IF NOT EXISTS ingest_status (
  effective_at TEXT PRIMARY KEY, global_ingest_status TEXT NOT NULL, {_ORIGIN}
);
CREATE TABLE IF NOT EXISTS citizen_reports (
  report_id TEXT PRIMARY KEY, ts TEXT NOT NULL, channel TEXT NOT NULL, text TEXT NOT NULL,
  language TEXT, landmark TEXT, dma_id_hint TEXT, lat REAL, lon REAL, duplicate_of TEXT,
  {_ORIGIN}
);
CREATE TABLE IF NOT EXISTS cases (
  case_id TEXT PRIMARY KEY, epoch INTEGER NOT NULL, dma_id TEXT NOT NULL,
  source TEXT NOT NULL, status TEXT NOT NULL, owner TEXT NOT NULL,
  assigned_to_role TEXT, assigned_crew_id TEXT, escalated_to TEXT,
  opened_by TEXT, opened_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  wo_id TEXT UNIQUE, type TEXT, priority_hint TEXT, sla_hours_remaining REAL,
  assignee_role TEXT, closed_at TEXT, resolution_code TEXT, notes TEXT,
  {_ORIGIN}
);
CREATE TABLE IF NOT EXISTS pressure_events (
  event_id TEXT PRIMARY KEY, dma_id TEXT NOT NULL, ts_start TEXT NOT NULL, ts_end TEXT,
  severity TEXT NOT NULL, pressure_kpa REAL, sensor_id TEXT, feed_status TEXT, {_ORIGIN}
);
CREATE TABLE IF NOT EXISTS critical_sites (
  site_id TEXT PRIMARY KEY, name TEXT NOT NULL, site_type TEXT NOT NULL, dma_id TEXT NOT NULL,
  lat REAL NOT NULL, lon REAL NOT NULL, {_ORIGIN}
);
CREATE TABLE IF NOT EXISTS crews (
  crew_id TEXT PRIMARY KEY, crew_name TEXT NOT NULL, crew_type TEXT NOT NULL,
  assignee_role TEXT, shift TEXT NOT NULL, shift_start TEXT NOT NULL, shift_end TEXT NOT NULL,
  status TEXT NOT NULL, base_zone_code TEXT, max_jobs_per_shift INTEGER, {_ORIGIN}
);
CREATE TABLE IF NOT EXISTS landmark_gazetteer (
  landmark_id TEXT PRIMARY KEY, landmark TEXT NOT NULL, aliases TEXT NOT NULL,
  dma_id TEXT NOT NULL, lat REAL, lon REAL, {_ORIGIN}
);
CREATE TABLE IF NOT EXISTS dma_boundaries (
  dma_id TEXT PRIMARY KEY, name TEXT, geometry TEXT NOT NULL, {_ORIGIN}
);
CREATE TABLE IF NOT EXISTS ingest_batches (
  batch_id TEXT PRIMARY KEY, epoch INTEGER, source TEXT NOT NULL, entity TEXT NOT NULL,
  file_name TEXT NOT NULL, content_hash TEXT, row_origin TEXT, status TEXT NOT NULL,
  accepted INTEGER NOT NULL, rejected INTEGER NOT NULL, unchanged INTEGER NOT NULL,
  started_at TEXT NOT NULL, finished_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ingest_rejections (
  batch_id TEXT NOT NULL, epoch INTEGER, row_number INTEGER NOT NULL,
  reason_code TEXT NOT NULL, field TEXT, PRIMARY KEY (batch_id, row_number)
);
CREATE TABLE IF NOT EXISTS ranking_snapshots (
  snapshot_id TEXT PRIMARY KEY, epoch INTEGER NOT NULL, seq INTEGER NOT NULL,
  as_of TEXT NOT NULL, computed_at TEXT NOT NULL, trigger TEXT NOT NULL,
  ranker TEXT NOT NULL, ranker_reason TEXT, policy_version TEXT NOT NULL,
  model_version TEXT, input_fingerprint TEXT NOT NULL, header TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fusion_records (
  snapshot_id TEXT NOT NULL, dma_id TEXT NOT NULL, rank INTEGER NOT NULL,
  record TEXT NOT NULL, PRIMARY KEY (snapshot_id, dma_id)
);
CREATE TABLE IF NOT EXISTS audit_events (
  event_id TEXT PRIMARY KEY, seq INTEGER NOT NULL, epoch INTEGER NOT NULL, dma_id TEXT,
  case_id TEXT, event_type TEXT NOT NULL, from_status TEXT, to_status TEXT,
  actor_role TEXT, actor_name TEXT, source TEXT NOT NULL, ts TEXT NOT NULL, as_of TEXT,
  reason TEXT, evidence_ref TEXT, confidence_at_action REAL, review_required_at_action INTEGER,
  policy_version TEXT, model_version TEXT, details TEXT, idempotency_key TEXT,
  UNIQUE (epoch, idempotency_key)
);
"""

APPEND_ONLY = ("epochs", "ingest_batches", "ingest_rejections", "ranking_snapshots",
               "fusion_records", "audit_events")


def _trigger_ddl() -> str:
    parts = []
    for table in APPEND_ONLY:
        for op in ("UPDATE", "DELETE"):
            parts.append(
                f"CREATE TRIGGER IF NOT EXISTS {table}_no_{op.lower()} BEFORE {op} ON {table} "
                f"BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END;"
            )
    return "\n".join(parts)


class Store:
    """One connection, serialised writes. Reads use their own short transactions."""

    def __init__(self, path: Path | str):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, isolation_level=None, check_same_thread=False, timeout=5)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.fault: str | None = None   # test hook: an operational error injected on every write (RES-04)
        with self.lock:
            if self.path != ":memory:":
                self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA foreign_keys=OFF")
            self.conn.executescript(DDL + _trigger_ddl())

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        """One write transaction. Rolls back on any exception."""
        with self.lock:
            if self.fault:
                raise sqlite3.OperationalError(self.fault)
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield self.conn
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise
            else:
                self.conn.execute("COMMIT")

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        """One read transaction: every query inside sees the same committed state."""
        with self.lock:
            self.conn.execute("BEGIN DEFERRED")
            try:
                yield self.conn
            finally:
                self.conn.execute("COMMIT")

    def close(self) -> None:
        with self.lock:
            self.conn.close()


@contextmanager
def savepoint(conn: sqlite3.Connection, name: str) -> Iterator[None]:
    conn.execute(f"SAVEPOINT {name}")
    try:
        yield
    except BaseException:
        conn.execute(f"ROLLBACK TO {name}")
        conn.execute(f"RELEASE {name}")
        raise
    else:
        conn.execute(f"RELEASE {name}")


def current_epoch(conn: sqlite3.Connection) -> int | None:
    row = conn.execute("SELECT MAX(epoch) AS e FROM epochs").fetchone()
    return row["e"] if row and row["e"] is not None else None


def clear_state(conn: sqlite3.Connection) -> None:
    for table in STATE_TABLES:
        conn.execute(f"DELETE FROM {table}")
