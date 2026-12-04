"""SQLite storage for the NRW Command Platform.

Single-file database in WAL mode: zero install, trivially reproducible on a
clean machine, and enough for the modest load the load test exercises.

Every table that holds ingested data carries a `source` column so that
starter rows, generated history and scenario overlays stay distinguishable --
required because the original starter rows must never be altered (NO-11) and
the data note must report how much history was generated (DAT-06/DAT-07).
"""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator

from . import config

_SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS dma_master (
    dma_id TEXT PRIMARY KEY,
    name TEXT,
    zone_code TEXT,
    centroid_lat REAL,
    centroid_lon REAL,
    population_est INTEGER,
    pipe_km_est REAL,
    parent_dma_id TEXT,
    source TEXT DEFAULT 'starter_pack'
);

CREATE TABLE IF NOT EXISTS dma_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dma_id TEXT NOT NULL,
    ts TEXT NOT NULL,
    metered_consumption_kl REAL,
    night_flow_kl_h REAL,
    inflow_kl REAL,
    data_quality_flags TEXT NOT NULL DEFAULT 'ok',
    ground_truth_tag TEXT,
    source TEXT NOT NULL DEFAULT 'starter_pack',
    UNIQUE (dma_id, ts, source)
);
CREATE INDEX IF NOT EXISTS idx_metrics_dma_ts ON dma_metrics (dma_id, ts);

CREATE TABLE IF NOT EXISTS citizen_reports (
    report_id TEXT PRIMARY KEY,
    ts TEXT NOT NULL,
    channel TEXT,
    text TEXT,
    language TEXT,
    landmark TEXT,
    dma_id_hint TEXT,
    lat REAL,
    lon REAL,
    duplicate_of TEXT,
    source TEXT NOT NULL DEFAULT 'starter_pack'
);
CREATE INDEX IF NOT EXISTS idx_reports_ts ON citizen_reports (ts);

CREATE TABLE IF NOT EXISTS work_orders (
    wo_id TEXT PRIMARY KEY,
    dma_id TEXT NOT NULL,
    opened_at TEXT NOT NULL,
    type TEXT,
    status TEXT,
    priority_hint TEXT,
    sla_hours_remaining REAL,
    assignee_role TEXT,
    closed_at TEXT,
    resolution_code TEXT,
    notes TEXT,
    source TEXT NOT NULL DEFAULT 'starter_pack'
);

CREATE TABLE IF NOT EXISTS pressure_events (
    event_id TEXT PRIMARY KEY,
    dma_id TEXT NOT NULL,
    ts_start TEXT NOT NULL,
    ts_end TEXT,
    severity TEXT,
    pressure_kpa REAL,
    sensor_id TEXT,
    feed_status TEXT,
    source TEXT NOT NULL DEFAULT 'starter_pack'
);

CREATE TABLE IF NOT EXISTS critical_sites (
    site_id TEXT PRIMARY KEY,
    name TEXT,
    site_type TEXT,
    dma_id TEXT,
    lat REAL,
    lon REAL,
    source TEXT NOT NULL DEFAULT 'starter_pack'
);

CREATE TABLE IF NOT EXISTS crews (
    crew_id TEXT PRIMARY KEY,
    crew_name TEXT,
    crew_type TEXT,
    assignee_role TEXT,
    shift TEXT,
    shift_start TEXT,
    shift_end TEXT,
    status TEXT,
    base_zone_code TEXT,
    max_jobs_per_shift INTEGER,
    source TEXT NOT NULL DEFAULT 'starter_pack'
);

CREATE TABLE IF NOT EXISTS landmark_gazetteer (
    landmark_id TEXT PRIMARY KEY,
    landmark TEXT,
    aliases TEXT,
    dma_id TEXT,
    lat REAL,
    lon REAL,
    source TEXT NOT NULL DEFAULT 'starter_pack'
);

CREATE TABLE IF NOT EXISTS dma_boundaries (
    dma_id TEXT PRIMARY KEY,
    name TEXT,
    geojson TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'starter_pack'
);

-- Feed freshness per DMA/sensor. Scenario C populates this.
CREATE TABLE IF NOT EXISTS feed_status (
    sensor_id TEXT PRIMARY KEY,
    dma_id TEXT,
    feed_status TEXT,
    last_live_at TEXT,
    global_ingest_status TEXT,
    flag_ts TEXT,
    data_quality_flags TEXT,
    source TEXT NOT NULL DEFAULT 'starter_pack'
);

-- Rejected rows. Reason code + row number only, never the full raw row
-- (OPS-09: redact PII in logs).
CREATE TABLE IF NOT EXISTS ingest_rejects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    source_file TEXT,
    row_number INTEGER,
    entity TEXT,
    reason_code TEXT NOT NULL,
    field TEXT,
    detail TEXT
);

CREATE TABLE IF NOT EXISTS cases (
    case_id TEXT PRIMARY KEY,
    dma_id TEXT NOT NULL,
    title TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    owner_role TEXT DEFAULT '',
    owner_name TEXT DEFAULT '',
    next_step TEXT DEFAULT '',
    opened_at TEXT,
    updated_at TEXT,
    priority_score REAL DEFAULT 0,
    confidence REAL DEFAULT 0,
    risk_patterns TEXT DEFAULT '[]',
    linked_wo_id TEXT DEFAULT '',
    linked_report_ids TEXT DEFAULT '[]',
    false_positive INTEGER DEFAULT 0,
    false_positive_reason TEXT DEFAULT ''
);

-- Append-only audit history. Satisfies CASE-04, CASE-06 and the export
-- requirement (DLV-13) with a single mechanism.
CREATE TABLE IF NOT EXISTS case_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    case_id TEXT NOT NULL,
    action TEXT NOT NULL,
    actor TEXT,
    from_status TEXT,
    to_status TEXT,
    detail TEXT,
    evidence_ref TEXT,
    policy_version TEXT
);
CREATE INDEX IF NOT EXISTS idx_case_events_case ON case_events (case_id, id);

-- Journal of baseline rows that the scenario layer mutated IN PLACE.
--
-- Scenario C attaches data-quality flags to the retained last-known
-- reading, which means it has to modify an existing baseline row rather
-- than insert a new one: the statement requires the ORIGINAL observation
-- timestamp and the ORIGINAL values to survive, and a sibling row with
-- the same (dma_id, ts) would double-count the final day in the temporal
-- role's series.
--
-- The cost of mutating in place is that "undo" is no longer a matter of
-- deleting overlay rows -- the mutated row keeps its original `source`
-- and would look like baseline data forever. This table is the undo
-- record: the exact pre-mutation field values, written before the
-- mutation and used to restore the row byte-for-byte on reset.
--
-- MEASURED (2026-12-04): a three-way branch comparison found the demo
-- database reading DHN-003 at priority 0.276 instead of 0.345 after the
-- gate suite had run. The cause was exactly this: Scenario C had flagged
-- a starter row and reset could not put it back. The demo database is
-- the submission artefact, so this must be restorable, not merely
-- "reset to something close".
CREATE TABLE IF NOT EXISTS scenario_journal (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    table_name TEXT NOT NULL,
    row_key TEXT NOT NULL,
    column_name TEXT NOT NULL,
    original_value TEXT,
    journaled_at TEXT NOT NULL
);
-- The UNIQUE constraint is what makes the journal idempotent: a second
-- replay of the same scenario must NOT overwrite the recorded original
-- value with the already-flagged one, or "reset" would restore the
-- wrong state. MEASURED: an `ON CONFLICT ... DO NOTHING` clause needs a
-- real UNIQUE index to bind to -- a plain (non-unique) index raises
-- "ON CONFLICT clause does not match any PRIMARY KEY or UNIQUE
-- constraint" at write time.
CREATE UNIQUE INDEX IF NOT EXISTS idx_journal_unique
    ON scenario_journal (table_name, row_key, column_name);
CREATE INDEX IF NOT EXISTS idx_journal_table ON scenario_journal (table_name, row_key);

-- Fusion decision log.
CREATE TABLE IF NOT EXISTS fusion_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    dma_id TEXT,
    priority_score REAL,
    confidence REAL,
    review_required INTEGER,
    degraded INTEGER,
    patterns TEXT,
    conflicts TEXT,
    policy_version TEXT,
    pipeline_version TEXT
);
"""

_local = threading.local()
_init_lock = threading.Lock()
_initialised = False


def _connect() -> sqlite3.Connection:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        str(config.DB_PATH), check_same_thread=False, timeout=30.0
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def get_conn() -> sqlite3.Connection:
    """Return this thread's connection, creating the schema on first use."""
    global _initialised
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = _connect()
        _local.conn = conn
    if not _initialised:
        with _init_lock:
            if not _initialised:
                conn.executescript(_SCHEMA)
                conn.commit()
                _initialised = True
    return conn


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    """Commit on success, roll back on error."""
    conn = get_conn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def reset_database() -> None:
    """Drop and recreate every table. Used by `scenarios/reset`."""
    conn = get_conn()
    names = [
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    ]
    conn.execute("PRAGMA foreign_keys=OFF")
    for name in names:
        conn.execute(f"DROP TABLE IF EXISTS {name}")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(_SCHEMA)
    conn.commit()


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------


def rows_to_dicts(rows: Iterable[sqlite3.Row]) -> list[dict]:
    return [dict(r) for r in rows]


def jdump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def jload(raw: str | None, default: Any = None) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def query(sql: str, params: tuple | dict = ()) -> list[dict]:
    return rows_to_dicts(get_conn().execute(sql, params).fetchall())


def query_one(sql: str, params: tuple | dict = ()) -> dict | None:
    row = get_conn().execute(sql, params).fetchone()
    return dict(row) if row else None


def upsert(table: str, record: dict, key: str) -> None:
    """Insert or replace a row keyed on `key`."""
    cols = list(record.keys())
    placeholders = ", ".join("?" for _ in cols)
    sql = (
        f"INSERT OR REPLACE INTO {table} ({', '.join(cols)}) VALUES ({placeholders})"
    )
    with transaction() as conn:
        conn.execute(sql, tuple(record[c] for c in cols))
    _ = key  # key is implicit in the record for callers; kept for readability


def insert_many(table: str, records: list[dict]) -> int:
    if not records:
        return 0
    cols = list(records[0].keys())
    placeholders = ", ".join("?" for _ in cols)
    sql = (
        f"INSERT OR REPLACE INTO {table} ({', '.join(cols)}) VALUES ({placeholders})"
    )
    with transaction() as conn:
        conn.executemany(sql, [tuple(r[c] for c in cols) for r in records])
    return len(records)


def journal_column(
    table: str,
    row_key: str,
    column: str,
    original_value: Any,
    journaled_at: str,
) -> None:
    """Record a column's pre-mutation value so it can be restored later.

    Called BEFORE an in-place mutation of a baseline row. The recorded
    value is the one to put back on reset -- not a recomputed guess.

    Re-journaling the same cell overwrites the earlier record, so the
    FIRST recorded value (the true baseline) is the one that survives.
    That matters: if a scenario is replayed twice, the second replay sees
    the already-flagged value, and without this rule the journal would
    capture the flagged value and "reset" would restore the wrong state.
    """
    with transaction() as conn:
        conn.execute(
            """
            INSERT INTO scenario_journal
                (table_name, row_key, column_name, original_value, journaled_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (table_name, row_key, column_name)
            DO NOTHING
            """,
            (table, str(row_key), column, None if original_value is None else str(original_value), journaled_at),
        )


def restore_journaled_columns() -> int:
    """Put every journaled column back to its recorded original value.

    Returns the number of cells restored. This is the undo for the
    scenario layer's in-place edits to baseline rows.
    """
    rows = query(
        "SELECT table_name, row_key, column_name, original_value "
        "FROM scenario_journal ORDER BY id"
    )
    if not rows:
        return 0

    restored = 0
    with transaction() as conn:
        for row in rows:
            table = row["table_name"]
            original = row["original_value"]
            value: Any = None if original is None else original
            try:
                conn.execute(
                    f"UPDATE {table} SET {row['column_name']} = ? WHERE id = ?",
                    (value, int(row["row_key"])),
                )
                restored += 1
            except (sqlite3.OperationalError, ValueError):
                # The row or the column is gone; the journal entry is
                # stale and will be cleared below.
                continue
        conn.execute("DELETE FROM scenario_journal")
    return restored


def log_reject(
    source_file: str,
    row_number: int,
    entity: str,
    reason_code: str,
    field: str = "",
    detail: str = "",
    ts: str = "",
) -> None:
    """Record one rejected row. Never stores the raw row itself (OPS-09)."""
    from .models import iso
    from . import config as cfg

    with transaction() as conn:
        conn.execute(
            "INSERT INTO ingest_rejects "
            "(ts, source_file, row_number, entity, reason_code, field, detail) "
            "VALUES (?,?,?,?,?,?,?)",
            (
                ts or iso(cfg_platform_now()),
                source_file,
                row_number,
                entity,
                reason_code,
                field,
                detail,
            ),
        )


def cfg_platform_now():
    from .models import parse_ts

    return parse_ts(config.PLATFORM_NOW)
