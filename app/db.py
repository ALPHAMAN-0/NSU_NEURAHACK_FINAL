"""SQLite WAL database layer for Water Loss & Leak Prioritization Command Platform.

Enforces:
- PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000; check_same_thread=False
- Isolated `offline_labels` & `offline_holdout` tables (never joined into production paths)
- Explicit `meta.as_of` scenario clock & `applied_scenarios` idempotency state
- `rank_snapshots` for Scenario C rank freezing & `work_order_audit` + `case_audit`
"""

from __future__ import annotations

import json
import os
import sqlite3
from typing import Any

from app.contract import BASELINE_SEED, POLICY_VERSION

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB_PATH = os.path.join(_ROOT, "outputs", "nrw_command.db")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dmas (
    dma_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    zone_code TEXT NOT NULL,
    centroid_lat REAL NOT NULL,
    centroid_lon REAL NOT NULL,
    population_est INTEGER NOT NULL DEFAULT 0,
    pipe_km_est REAL NOT NULL DEFAULT 0.0,
    parent_dma_id TEXT,
    has_geometry INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS observations (
    obs_id INTEGER PRIMARY KEY AUTOINCREMENT,
    dma_id TEXT NOT NULL,
    ts TEXT NOT NULL,
    inflow_kl REAL NOT NULL,
    metered_consumption_kl REAL NOT NULL,
    night_flow_kl_h REAL NOT NULL,
    flags_json TEXT NOT NULL,
    source TEXT NOT NULL,
    is_synthetic INTEGER NOT NULL DEFAULT 0,
    UNIQUE(dma_id, ts, source)
);
CREATE INDEX IF NOT EXISTS idx_obs_dma_ts ON observations(dma_id, ts);

CREATE TABLE IF NOT EXISTS dma_flags (
    flag_id INTEGER PRIMARY KEY AUTOINCREMENT,
    dma_id TEXT NOT NULL,
    applied_at TEXT NOT NULL,
    flags_json TEXT NOT NULL,
    source TEXT NOT NULL,
    UNIQUE(dma_id, applied_at, source)
);

CREATE TABLE IF NOT EXISTS pressure_events (
    event_id TEXT PRIMARY KEY,
    dma_id TEXT NOT NULL,
    ts_start TEXT NOT NULL,
    ts_end TEXT,
    severity TEXT NOT NULL,
    pressure_kpa REAL NOT NULL,
    sensor_id TEXT,
    feed_status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pressure_status (
    dma_id TEXT PRIMARY KEY,
    sensor_id TEXT,
    feed_status TEXT NOT NULL,
    last_live_at TEXT,
    applied_at TEXT,
    global_ingest_status TEXT NOT NULL DEFAULT 'ok'
);

CREATE TABLE IF NOT EXISTS reports (
    report_id TEXT PRIMARY KEY,
    ts TEXT NOT NULL,
    channel TEXT NOT NULL,
    dma_id TEXT,
    dma_id_hint TEXT,
    landmark TEXT,
    lang_label TEXT,
    lang_detected TEXT,
    text TEXT NOT NULL,
    text_norm TEXT NOT NULL,
    lat REAL,
    lon REAL,
    duplicate_of TEXT,
    cluster_id TEXT,
    semantic_ambiguous INTEGER NOT NULL DEFAULT 0,
    ambiguity_flag INTEGER NOT NULL DEFAULT 0,
    review_required INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'starter'
);
CREATE INDEX IF NOT EXISTS idx_reports_dma_ts ON reports(dma_id, ts);

CREATE TABLE IF NOT EXISTS work_orders (
    wo_id TEXT PRIMARY KEY,
    dma_id TEXT NOT NULL,
    opened_at TEXT NOT NULL,
    type TEXT NOT NULL,
    status TEXT NOT NULL,
    priority_hint TEXT,
    sla_hours_remaining REAL,
    assignee_role TEXT,
    assigned_crew_id TEXT,
    closed_at TEXT,
    resolution_code TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS work_order_audit (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    wo_id TEXT NOT NULL,
    ts TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT NOT NULL,
    assignee_role TEXT,
    resolution_code TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS crews (
    crew_id TEXT PRIMARY KEY,
    crew_name TEXT NOT NULL,
    crew_type TEXT NOT NULL,
    assignee_role TEXT,
    shift TEXT NOT NULL,
    shift_start TEXT NOT NULL,
    shift_end TEXT NOT NULL,
    status TEXT NOT NULL,
    base_zone_code TEXT,
    max_jobs_per_shift INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS landmark_aliases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    landmark_id TEXT NOT NULL,
    landmark TEXT NOT NULL,
    alias TEXT NOT NULL,
    alias_norm TEXT NOT NULL,
    dma_id TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_landmark_alias_norm ON landmark_aliases(alias_norm);

CREATE TABLE IF NOT EXISTS critical_sites (
    site_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    site_type TEXT NOT NULL,
    dma_id TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS cases (
    case_id TEXT PRIMARY KEY,
    dma_id TEXT NOT NULL,
    wo_id TEXT UNIQUE,
    status TEXT NOT NULL,
    owner_role TEXT NOT NULL,
    assigned_crew_id TEXT,
    next_step TEXT NOT NULL,
    priority_rank INTEGER,
    confidence REAL,
    review_required INTEGER NOT NULL DEFAULT 1,
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS case_audit (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL,
    ts TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT NOT NULL,
    payload_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ingest_rejections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_file TEXT NOT NULL,
    row_no INTEGER NOT NULL,
    reason TEXT NOT NULL,
    raw_json TEXT NOT NULL,
    ts TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS role_outputs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    dma_id TEXT NOT NULL,
    role TEXT NOT NULL,
    available INTEGER NOT NULL,
    score REAL NOT NULL,
    confidence REAL NOT NULL,
    pattern TEXT,
    evidence_json TEXT NOT NULL,
    meta_json TEXT NOT NULL,
    ts TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_role_outputs_dma_run ON role_outputs(dma_id, run_id);

CREATE TABLE IF NOT EXISTS fusion_decisions (
    dma_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    rank INTEGER NOT NULL,
    priority_score REAL NOT NULL,
    pattern TEXT NOT NULL,
    confidence REAL NOT NULL,
    review_required INTEGER NOT NULL,
    rank_frozen INTEGER NOT NULL,
    payload_json TEXT NOT NULL,
    policy_version TEXT NOT NULL,
    ts TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_fusion_run ON fusion_decisions(run_id);

CREATE UNIQUE INDEX IF NOT EXISTS uniq_open_case_per_dma
ON cases(dma_id) WHERE status NOT IN ('closed', 'resolved');

CREATE TABLE IF NOT EXISTS rank_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dma_id TEXT NOT NULL,
    scenario TEXT NOT NULL,
    rank INTEGER NOT NULL,
    priority_score REAL NOT NULL,
    ts TEXT NOT NULL,
    UNIQUE(dma_id, scenario)
);

-- Strictly offline validation tables — NEVER joined into production features or API serializers
CREATE TABLE IF NOT EXISTS offline_labels (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dma_id TEXT NOT NULL,
    ts TEXT NOT NULL,
    source TEXT NOT NULL,
    tag TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS offline_holdout (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dma_id TEXT NOT NULL,
    ts TEXT NOT NULL,
    night_flow_kl_h REAL NOT NULL,
    ground_truth_tag TEXT,
    notes TEXT
);
"""


def get_connection(db_path: str | None = None, configure_wal: bool = False) -> sqlite3.Connection:
    path = db_path or os.getenv("NRW_DB_PATH") or DEFAULT_DB_PATH
    if path != ":memory:":
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    con = sqlite3.connect(path, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=5000;")
    con.execute("PRAGMA synchronous=NORMAL;")
    con.execute("PRAGMA temp_store=MEMORY;")
    con.execute("PRAGMA cache_size=-20000;")
    con.execute("PRAGMA foreign_keys=OFF;")
    if configure_wal:
        con.execute("PRAGMA journal_mode=WAL;")
    return con


def init_schema(con: sqlite3.Connection) -> None:
    con.execute("PRAGMA journal_mode=WAL;")
    con.executescript(SCHEMA_SQL)
    defaults = {
        "policy_version": POLICY_VERSION,
        "baseline_seed": str(BASELINE_SEED),
        "scenario": "baseline",
        "applied_scenarios": "[]",
        "baseline_window": "2025-11-01T00:00:00Z..2025-11-27T00:00:00Z",
        "faults_json": "{}",
    }
    for k, v in defaults.items():
        con.execute("INSERT OR IGNORE INTO meta(key, value) VALUES (?, ?)", (k, v))
    con.commit()


def reset_db(con: sqlite3.Connection) -> None:
    tables = [
        "meta",
        "dmas",
        "observations",
        "dma_flags",
        "pressure_events",
        "pressure_status",
        "reports",
        "work_orders",
        "work_order_audit",
        "crews",
        "landmark_aliases",
        "critical_sites",
        "cases",
        "case_audit",
        "ingest_rejections",
        "role_outputs",
        "fusion_decisions",
        "rank_snapshots",
        "offline_labels",
        "offline_holdout",
    ]
    for tbl in tables:
        con.execute(f"DROP TABLE IF EXISTS {tbl}")
    con.commit()
    init_schema(con)


def get_meta(con: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = con.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_meta(con: sqlite3.Connection, key: str, value: str) -> None:
    con.execute(
        "INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


def as_of(con: sqlite3.Connection) -> str:
    val = get_meta(con, "as_of")
    if not val:
        row = con.execute("SELECT MAX(ts) AS mx FROM observations").fetchone()
        val = row["mx"] if row and row["mx"] else "2025-12-01T16:14:00Z"
    return val


def get_applied_scenarios(con: sqlite3.Connection) -> list[str]:
    raw = get_meta(con, "applied_scenarios", "[]") or "[]"
    try:
        data = json.loads(raw)
        return [str(x) for x in data] if isinstance(data, list) else []
    except Exception:
        return []


def record_applied_scenario(con: sqlite3.Connection, scenario: str) -> list[str]:
    cur = get_applied_scenarios(con)
    if scenario not in cur:
        cur.append(scenario)
    set_meta(con, "applied_scenarios", json.dumps(cur))
    set_meta(con, "scenario", "+".join(cur) if cur else "baseline")
    return cur


def get_faults(con: sqlite3.Connection) -> dict[str, str]:
    raw = get_meta(con, "faults_json", "{}") or "{}"
    try:
        d = json.loads(raw)
        return {str(k): str(v) for k, v in d.items()} if isinstance(d, dict) else {}
    except Exception:
        return {}


def set_fault(con: sqlite3.Connection, component: str, mode: str) -> dict[str, str]:
    cur = get_faults(con)
    if mode == "up":
        cur.pop(component, None)
    else:
        cur[component] = mode
    set_meta(con, "faults_json", json.dumps(cur))
    con.commit()
    return cur
