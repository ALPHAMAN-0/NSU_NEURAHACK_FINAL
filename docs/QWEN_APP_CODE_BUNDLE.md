# Bundle 1: Core Backend, Roles, Fusion, Cases & Resilience (Post-Wave-3)

## app/contract.py

``python
"""Frozen application contract & shared constants for Water Loss & Leak Prioritization Platform.

Single source of truth for role outputs, fusion decisions, queue items, and scenario clock keys.
"""

from __future__ import annotations

from typing import Any, TypedDict

POLICY_VERSION = "fusion-1.0"
BASELINE_SEED = 42
ROLES: tuple[str, ...] = ("temporal", "hydraulic", "reports", "impact")

# Fixed role weights — NEVER renormalize over available roles when a role is missing/down
ROLE_WEIGHTS: dict[str, float] = {
    "temporal": 0.38,
    "hydraulic": 0.17,
    "reports": 0.22,
    "impact": 0.23,
}

# Explicit safe column allowlists for API queries (never SELECT * — protects offline_labels / ground_truth_tag)
OBS_PUBLIC_COLS = (
    "obs_id",
    "dma_id",
    "ts",
    "inflow_kl",
    "metered_consumption_kl",
    "night_flow_kl_h",
    "flags_json",
    "source",
    "is_synthetic",
)


class EvidenceRef(TypedDict):
    table: str
    id: str
    field: str


class EvidenceItem(TypedDict):
    kind: str
    text: str
    refs: list[EvidenceRef]


class RoleOut(TypedDict):
    role: str
    dma_id: str
    available: bool
    score: float
    confidence: float
    pattern: str | None
    evidence: list[EvidenceItem]
    meta: dict[str, Any]


class FactorItem(TypedDict):
    key: str
    label: str
    value: float
    weight: float
    contribution: float


class FreshnessInfo(TypedDict):
    feed_status: str
    last_live_at: str | None
    obs_ts: str | None
    flag_ts: str | None
    feed_age_minutes: float | None
    obs_age_minutes: float | None
    stale: bool


class CapacityInfo(TypedDict):
    slots_free: int
    available_crews: list[str]
    assigned_crew_id: str | None
    blocked: bool


class ReportSummary(TypedDict):
    raw: int
    explicit_dups: int
    unique: int
    ambiguous: int


class CaseSummary(TypedDict):
    case_id: str
    wo_id: str | None
    status: str
    owner_role: str
    assigned_crew_id: str | None
    next_step: str


class QueueItem(TypedDict):
    dma_id: str
    name: str
    zone_code: str
    has_geometry: bool
    centroid_lat: float
    centroid_lon: float
    rank: int
    priority_score: float
    pattern: str
    confidence: float
    review_required: bool
    freshness: FreshnessInfo
    factors: list[FactorItem]
    evidence: list[EvidenceItem]
    gaps: list[str]
    alternatives: list[str]
    next_step: str
    capacity: CapacityInfo
    report_summary: ReportSummary
    case: CaseSummary | None
    rank_frozen: bool
    as_of: str
    policy_version: str
``

## app/db.py

``python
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
``

## app/extend_history.py

``python
"""Deterministic pre-event baseline history extension (`2025-11-01..27`, `SEED=42`).

Generates synthetic daily DMA rows strictly BEFORE starter dates (`2025-11-28..12-01`)
so leak onset days are never absorbed into baseline median/MAD statistics.
Generated rows are tagged `is_synthetic=1` and `source='extended_baseline'`.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import random
import sqlite3

from app.contract import BASELINE_SEED


def _clean_anchor_for_dma(con: sqlite3.Connection, dma_id: str) -> tuple[float, float, float]:
    """Return earliest starter (inflow, metered, night_flow) for a DMA."""
    row = con.execute(
        "SELECT inflow_kl, metered_consumption_kl, night_flow_kl_h FROM observations "
        "WHERE dma_id = ? AND source = 'starter' ORDER BY ts ASC LIMIT 1",
        (dma_id,),
    ).fetchone()
    if not row:
        return 400.0, 385.0, 12.0
    return float(row["inflow_kl"]), float(row["metered_consumption_kl"]), float(row["night_flow_kl_h"])


def extend_pre_event_history(
    con: sqlite3.Connection,
    days: int = 27,
    seed: int = BASELINE_SEED,
) -> int:
    """Populate `2025-11-01`..`2025-11-27` synthetic pre-event baseline rows (idempotent)."""
    con.execute("DELETE FROM observations WHERE source = 'extended_baseline'")
    dmas = [r["dma_id"] for r in con.execute("SELECT dma_id FROM dmas ORDER BY dma_id").fetchall()]
    start = dt.date(2025, 11, 1)
    inserted = 0

    for dma_idx, dma_id in enumerate(dmas):
        rng = random.Random(seed * 1000 + dma_idx)
        base_inflow, base_metered, base_nf = _clean_anchor_for_dma(con, dma_id)
        # Keep baseline apparent loss positive & small (2-5% of inflow)
        base_loss = max(5.0, min(base_inflow * 0.06, max(8.0, base_inflow - base_metered)))
        base_metered_clean = max(10.0, base_inflow - base_loss)

        for d in range(days):
            day = start + dt.timedelta(days=d)
            ts = f"{day.isoformat()}T00:00:00Z"
            # Mild +-3% weekly sinusoid + DMA-scaled Gaussian jitter (sigma ~ 3.5%)
            weekly = 1.0 + 0.03 * math.sin(2.0 * math.pi * d / 7.0 + dma_idx * 0.4)
            nf = max(1.0, base_nf * weekly + rng.gauss(0.0, max(0.25, 0.035 * base_nf)))
            inflow = max(nf * 24.0 + 12.0, base_inflow * weekly + rng.gauss(0.0, 0.03 * base_inflow))
            # Keep night_flow strictly below inflow_kl / 24 per Data_Pack/README.md
            nf = min(nf, (inflow / 24.0) * 0.92)
            loss = max(2.0, base_loss + rng.gauss(0.0, max(1.0, 0.08 * base_loss)))
            metered = max(1.0, inflow - loss)

            con.execute(
                "INSERT INTO observations "
                "(dma_id, ts, inflow_kl, metered_consumption_kl, night_flow_kl_h, flags_json, source, is_synthetic) "
                "VALUES (?, ?, ?, ?, ?, ?, 'extended_baseline', 1)",
                (
                    dma_id,
                    ts,
                    round(inflow, 2),
                    round(metered, 2),
                    round(nf, 2),
                    json.dumps(["ok"]),
                ),
            )
            inserted += 1

    con.commit()
    return inserted
``

## app/ingest.py

``python
"""Schema-validated Data_Pack ingest, quirk normalization, rejection logging, and A-E scenario replay.

CLI: `python -m app.ingest --reset` restores clean baseline state in <2 seconds.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
import sys
from typing import Any

import jsonschema

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from app.db import (  # noqa: E402
    as_of,
    get_applied_scenarios,
    get_connection,
    init_schema,
    record_applied_scenario,
    reset_db,
    set_meta,
)
from app.extend_history import extend_pre_event_history  # noqa: E402
from src.text_views import light_canon  # noqa: E402

DATA_PACK_DIR = os.path.join(_ROOT, "data", "Data_Pack")
VALID_QUALITY_FLAGS = {"ok", "estimated", "stale", "interpolated", "billing_batch"}

_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_METRICS_COUNTER: dict[str, int] = {"ok": 0, "rejected": 0}


def fold_bn_digits(text: str) -> str:
    return (text or "").translate(_BN_DIGITS)


def normalize_report_text(text: str) -> str:
    """Lossless canonicalization + Bengali digit folding for dedup & landmark lookup."""
    return light_canon(fold_bn_digits(text), fold_confusables=True).strip()


def detect_script_lang(text: str) -> str:
    s = text or ""
    has_bn = bool(re.search(r"[\u0980-\u09FF]", s))
    has_lat = bool(re.search(r"[A-Za-z]", s))
    if has_bn and has_lat:
        return "mixed"
    if has_bn:
        return "bn"
    return "en"


def _clean_null(val: Any) -> str | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s.lower() in ("null", "none", "nan"):
        return None
    return s


def _parse_iso_dt(val: Any) -> dt.datetime:
    s = str(val or "").strip()
    if not s or "T" not in s:
        raise ValueError(f"invalid ISO date-time: {val!r}")
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def _build_format_checker() -> jsonschema.FormatChecker:
    fc = jsonschema.FormatChecker()

    @fc.checks("date-time")
    def _chk_dt(value: Any) -> bool:
        if not isinstance(value, str):
            return True
        try:
            _parse_iso_dt(value)
            return True
        except Exception:
            return False

    return fc


_FORMAT_CHECKER = _build_format_checker()
_SCHEMA_CACHE: dict[str, dict[str, Any]] = {}


def _load_schema(name: str) -> dict[str, Any]:
    if name not in _SCHEMA_CACHE:
        p = os.path.join(DATA_PACK_DIR, "schemas", f"{name}.schema.json")
        with open(p, "r", encoding="utf-8") as f:
            _SCHEMA_CACHE[name] = json.load(f)
    return _SCHEMA_CACHE[name]


def _validate_schema(obj: dict[str, Any], schema_name: str) -> None:
    jsonschema.validate(instance=obj, schema=_load_schema(schema_name), format_checker=_FORMAT_CHECKER)


def _log_rejection(
    con: sqlite3.Connection,
    source_file: str,
    row_no: int,
    reason: str,
    raw_obj: dict[str, Any],
) -> None:
    _METRICS_COUNTER["rejected"] += 1
    safe_raw = dict(raw_obj)
    if "text" in safe_raw and isinstance(safe_raw["text"], str):
        h = hashlib.sha256(safe_raw["text"].encode("utf-8")).hexdigest()[:12]
        safe_raw["text"] = f"<redacted len={len(safe_raw['text'])} sha={h}>"
    con.execute(
        "INSERT INTO ingest_rejections(source_file, row_no, reason, raw_json, ts) VALUES (?, ?, ?, ?, ?)",
        (source_file, row_no, reason, json.dumps(safe_raw, ensure_ascii=False), as_of(con)),
    )


def _known_dmas(con: sqlite3.Connection) -> set[str]:
    return {r["dma_id"] for r in con.execute("SELECT dma_id FROM dmas").fetchall()}


def _ingest_dma_master(con: sqlite3.Connection, data_dir: str) -> int:
    path = os.path.join(data_dir, "samples", "dma_master.csv")
    geo_path = os.path.join(data_dir, "samples", "dma_boundaries.geojson")
    geo_dmas: set[str] = set()
    if os.path.exists(geo_path):
        with open(geo_path, "r", encoding="utf-8") as gf:
            gj = json.load(gf)
            for feat in gj.get("features", []):
                did = feat.get("properties", {}).get("dma_id")
                if did:
                    geo_dmas.add(str(did))

    cnt = 0
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for row_no, r in enumerate(csv.DictReader(f), start=1):
            try:
                obj = {
                    "dma_id": r["dma_id"].strip(),
                    "name": r["name"].strip(),
                    "zone_code": r["zone_code"].strip(),
                    "centroid_lat": float(r["centroid_lat"]),
                    "centroid_lon": float(r["centroid_lon"]),
                    "population_est": int(r["population_est"]) if _clean_null(r.get("population_est")) else 0,
                    "pipe_km_est": float(r["pipe_km_est"]) if _clean_null(r.get("pipe_km_est")) else 0.0,
                    "parent_dma_id": _clean_null(r.get("parent_dma_id")),
                }
                _validate_schema(obj, "dma_master")
                con.execute(
                    "INSERT OR REPLACE INTO dmas "
                    "(dma_id, name, zone_code, centroid_lat, centroid_lon, population_est, pipe_km_est, parent_dma_id, has_geometry) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        obj["dma_id"],
                        obj["name"],
                        obj["zone_code"],
                        obj["centroid_lat"],
                        obj["centroid_lon"],
                        obj["population_est"],
                        obj["pipe_km_est"],
                        obj["parent_dma_id"],
                        1 if obj["dma_id"] in geo_dmas else 0,
                    ),
                )
                cnt += 1
                _METRICS_COUNTER["ok"] += 1
            except Exception as exc:
                _log_rejection(con, "dma_master.csv", row_no, str(exc), r)
    return cnt


def ingest_metrics_csv(
    con: sqlite3.Connection,
    csv_path: str,
    source: str,
    is_synthetic: int = 0,
) -> tuple[int, int]:
    """Validate & ingest a dma_metrics-shaped CSV; strip ground_truth_tag into offline_labels."""
    known = _known_dmas(con)
    rel_name = os.path.basename(csv_path)
    ok, rej = 0, 0

    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        for row_no, r in enumerate(csv.DictReader(f), start=1):
            try:
                dma_id = str(r.get("dma_id") or "").strip()
                if not dma_id or dma_id not in known:
                    raise ValueError(f"unknown or empty dma_id: {dma_id!r}")
                ts = str(r.get("ts") or "").strip()
                _parse_iso_dt(ts)
                metered = float(r["metered_consumption_kl"])
                nf = float(r["night_flow_kl_h"])
                inflow = float(r["inflow_kl"])
                raw_flags = str(r.get("data_quality_flags") or "").strip()
                flags = [tok.strip() for tok in raw_flags.split("|") if tok.strip()]
                if not flags:
                    raise ValueError("empty data_quality_flags")
                bad_flags = [fl for fl in flags if fl not in VALID_QUALITY_FLAGS]
                if bad_flags:
                    raise ValueError(f"invalid data_quality_flags: {bad_flags}")
                # Validate JSON schema without passing ground_truth_tag into production payload
                schema_obj = {
                    "dma_id": dma_id,
                    "ts": ts,
                    "metered_consumption_kl": metered,
                    "night_flow_kl_h": nf,
                    "inflow_kl": inflow,
                    "data_quality_flags": flags,
                }
                _validate_schema(schema_obj, "dma_metrics")

                con.execute(
                    "INSERT INTO observations "
                    "(dma_id, ts, inflow_kl, metered_consumption_kl, night_flow_kl_h, flags_json, source, is_synthetic) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(dma_id, ts, source) DO UPDATE SET "
                    "inflow_kl=excluded.inflow_kl, metered_consumption_kl=excluded.metered_consumption_kl, "
                    "night_flow_kl_h=excluded.night_flow_kl_h, flags_json=excluded.flags_json",
                    (dma_id, ts, inflow, metered, nf, json.dumps(flags), source, is_synthetic),
                )

                gt_tag = _clean_null(r.get("ground_truth_tag"))
                if gt_tag:
                    con.execute(
                        "INSERT INTO offline_labels(dma_id, ts, source, tag) VALUES (?, ?, ?, ?)",
                        (dma_id, ts, source, gt_tag),
                    )
                ok += 1
                _METRICS_COUNTER["ok"] += 1
            except Exception as exc:
                rej += 1
                _log_rejection(con, rel_name, row_no, str(exc), r)
    con.commit()
    return ok, rej


def _ingest_gazetteer(con: sqlite3.Connection, data_dir: str) -> int:
    path = os.path.join(data_dir, "samples", "landmark_gazetteer.csv")
    con.execute("DELETE FROM landmark_aliases")
    cnt = 0
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for row_no, r in enumerate(csv.DictReader(f), start=1):
            try:
                obj = {
                    "landmark_id": r["landmark_id"].strip(),
                    "landmark": r["landmark"].strip(),
                    "aliases": r["aliases"].strip(),
                    "dma_id": r["dma_id"].strip(),
                    "lat": float(r["lat"]),
                    "lon": float(r["lon"]),
                }
                _validate_schema(obj, "landmark_gazetteer")
                aliases = [a.strip() for a in obj["aliases"].split("|") if a.strip()]
                if obj["landmark"] not in aliases:
                    aliases.append(obj["landmark"])
                for al in aliases:
                    con.execute(
                        "INSERT INTO landmark_aliases(landmark_id, landmark, alias, alias_norm, dma_id, lat, lon) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (
                            obj["landmark_id"],
                            obj["landmark"],
                            al,
                            normalize_report_text(al).lower(),
                            obj["dma_id"],
                            obj["lat"],
                            obj["lon"],
                        ),
                    )
                    cnt += 1
                _METRICS_COUNTER["ok"] += 1
            except Exception as exc:
                _log_rejection(con, "landmark_gazetteer.csv", row_no, str(exc), r)
    return cnt


def _resolve_report_dma(
    con: sqlite3.Connection,
    hint: str | None,
    landmark: str | None,
    text_norm: str,
    lat: float | None,
    lon: float | None,
) -> tuple[str | None, int]:
    """Return (resolved_dma_id, ambiguity_flag). Never guesses ambiguous 'Mirpur' or empty hints."""
    known = _known_dmas(con)
    if hint and hint in known:
        return hint, 0

    low = text_norm.lower()
    lm_low = normalize_report_text(landmark or "").lower()

    # Specific check for Data_Pack/README.md ambiguity trap: 'Mirpur' without 10/12/Pallabi
    if ("mirpur" in low or "মিরপুর" in low or "mirpur" in lm_low) and not re.search(
        r"(mirpur[\s\-]?(10|12)|pallabi|পল্লবী|মিরপুর[\s\-]?(10|12))", low + " " + lm_low
    ):
        return None, 1

    rows = con.execute("SELECT alias_norm, dma_id FROM landmark_aliases").fetchall()
    matched: set[str] = set()
    for r in rows:
        al = r["alias_norm"]
        if len(al) >= 3 and (al in low or (lm_low and al in lm_low)):
            matched.add(r["dma_id"])

    if len(matched) == 1:
        return next(iter(matched)), 0
    if len(matched) > 1:
        return None, 1

    # Fallback by coordinates ONLY if lat/lon provided and clearly close to a single DMA (< ~1.5 km)
    if lat is not None and lon is not None:
        best_id, best_d2 = None, 1e9
        for d in con.execute("SELECT dma_id, centroid_lat, centroid_lon FROM dmas").fetchall():
            d2 = (float(d["centroid_lat"]) - lat) ** 2 + (float(d["centroid_lon"]) - lon) ** 2
            if d2 < best_d2:
                best_d2, best_id = d2, d["dma_id"]
        if best_id and best_d2 <= 0.0004:
            return best_id, 0

    return None, 1


def _detect_semantic_ambiguous(text_norm: str) -> bool:
    """Catch RPT-B-0006 style negation between two phenomena ('জলাবদ্ধতা না পানি নেই')."""
    low = text_norm.lower()
    if re.search(r"(জলাবদ্ধতা|waterlog|flood).{0,20}(?:^|\s)না(?:\s|$).{0,20}(পানি\s*নেই|no\s*water)", low):
        return True
    if re.search(r"(waterlog|flood).{0,16}\bor\b.{0,16}(no\s*water)", low):
        return True
    return False


def ingest_reports_csv(
    con: sqlite3.Connection,
    csv_path: str,
    source: str = "starter",
) -> tuple[int, int]:
    rel_name = os.path.basename(csv_path)
    ok, rej = 0, 0
    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        for row_no, r in enumerate(csv.DictReader(f), start=1):
            try:
                lat = float(r["lat"]) if _clean_null(r.get("lat")) is not None else None
                lon = float(r["lon"]) if _clean_null(r.get("lon")) is not None else None
                obj = {
                    "report_id": r["report_id"].strip(),
                    "ts": r["ts"].strip(),
                    "channel": r["channel"].strip(),
                    "text": r["text"].strip(),
                    "language": r["language"].strip(),
                    "landmark": _clean_null(r.get("landmark")),
                    "dma_id_hint": _clean_null(r.get("dma_id_hint")),
                    "lat": lat,
                    "lon": lon,
                    "duplicate_of": _clean_null(r.get("duplicate_of")),
                }
                _validate_schema(obj, "citizen_reports")

                text_norm = normalize_report_text(obj["text"])
                lang_det = detect_script_lang(obj["text"])
                sem_amb = _detect_semantic_ambiguous(text_norm)
                dma_id, amb_loc = _resolve_report_dma(
                    con, obj["dma_id_hint"], obj["landmark"], text_norm, lat, lon
                )
                amb_flag = 1 if (amb_loc or sem_amb) else 0
                rev_req = 1 if amb_flag else 0

                con.execute(
                    "INSERT INTO reports "
                    "(report_id, ts, channel, dma_id, dma_id_hint, landmark, lang_label, lang_detected, "
                    "text, text_norm, lat, lon, duplicate_of, cluster_id, semantic_ambiguous, ambiguity_flag, review_required, source) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?) "
                    "ON CONFLICT(report_id) DO UPDATE SET "
                    "dma_id=excluded.dma_id, text_norm=excluded.text_norm, lang_detected=excluded.lang_detected, "
                    "semantic_ambiguous=excluded.semantic_ambiguous, ambiguity_flag=excluded.ambiguity_flag, "
                    "review_required=excluded.review_required, source=excluded.source",
                    (
                        obj["report_id"],
                        obj["ts"],
                        obj["channel"],
                        dma_id,
                        obj["dma_id_hint"],
                        obj["landmark"],
                        obj["language"],
                        lang_det,
                        obj["text"],
                        text_norm,
                        lat,
                        lon,
                        obj["duplicate_of"],
                        1 if sem_amb else 0,
                        amb_flag,
                        rev_req,
                        source,
                    ),
                )
                ok += 1
                _METRICS_COUNTER["ok"] += 1
            except Exception as exc:
                rej += 1
                _log_rejection(con, rel_name, row_no, str(exc), r)
    con.commit()
    return ok, rej


def _ingest_crews(con: sqlite3.Connection, data_dir: str) -> int:
    path = os.path.join(data_dir, "samples", "crews.csv")
    cnt = 0
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for row_no, r in enumerate(csv.DictReader(f), start=1):
            try:
                obj = {
                    "crew_id": r["crew_id"].strip(),
                    "crew_name": r["crew_name"].strip(),
                    "crew_type": r["crew_type"].strip(),
                    "assignee_role": _clean_null(r.get("assignee_role")),
                    "shift": r["shift"].strip(),
                    "shift_start": r["shift_start"].strip(),
                    "shift_end": r["shift_end"].strip(),
                    "status": r["status"].strip(),
                    "base_zone_code": _clean_null(r.get("base_zone_code")),
                    "max_jobs_per_shift": int(r["max_jobs_per_shift"]),
                }
                _validate_schema(obj, "crews")
                con.execute(
                    "INSERT OR REPLACE INTO crews "
                    "(crew_id, crew_name, crew_type, assignee_role, shift, shift_start, shift_end, status, base_zone_code, max_jobs_per_shift) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        obj["crew_id"],
                        obj["crew_name"],
                        obj["crew_type"],
                        obj["assignee_role"],
                        obj["shift"],
                        obj["shift_start"],
                        obj["shift_end"],
                        obj["status"],
                        obj["base_zone_code"],
                        obj["max_jobs_per_shift"],
                    ),
                )
                cnt += 1
                _METRICS_COUNTER["ok"] += 1
            except Exception as exc:
                _log_rejection(con, "crews.csv", row_no, str(exc), r)
    return cnt


def _ingest_critical_sites(con: sqlite3.Connection, data_dir: str) -> int:
    path = os.path.join(data_dir, "samples", "critical_sites.csv")
    known = _known_dmas(con)
    cnt = 0
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for row_no, r in enumerate(csv.DictReader(f), start=1):
            try:
                obj = {
                    "site_id": r["site_id"].strip(),
                    "name": r["name"].strip(),
                    "site_type": r["site_type"].strip(),
                    "dma_id": r["dma_id"].strip(),
                    "lat": float(r["lat"]),
                    "lon": float(r["lon"]),
                }
                if obj["dma_id"] not in known:
                    raise ValueError(f"unknown dma_id {obj['dma_id']!r}")
                _validate_schema(obj, "critical_sites")
                con.execute(
                    "INSERT OR REPLACE INTO critical_sites(site_id, name, site_type, dma_id, lat, lon) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (obj["site_id"], obj["name"], obj["site_type"], obj["dma_id"], obj["lat"], obj["lon"]),
                )
                cnt += 1
                _METRICS_COUNTER["ok"] += 1
            except Exception as exc:
                _log_rejection(con, "critical_sites.csv", row_no, str(exc), r)
    return cnt


def _ingest_pressure_events(con: sqlite3.Connection, data_dir: str) -> int:
    path = os.path.join(data_dir, "samples", "pressure_events.csv")
    known = _known_dmas(con)
    cnt = 0
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for row_no, r in enumerate(csv.DictReader(f), start=1):
            try:
                obj = {
                    "event_id": r["event_id"].strip(),
                    "dma_id": r["dma_id"].strip(),
                    "ts_start": r["ts_start"].strip(),
                    "ts_end": _clean_null(r.get("ts_end")),
                    "severity": r["severity"].strip(),
                    "pressure_kpa": float(r["pressure_kpa"]),
                    "sensor_id": _clean_null(r.get("sensor_id")) or "",
                    "feed_status": r["feed_status"].strip(),
                }
                if obj["dma_id"] not in known:
                    raise ValueError(f"unknown dma_id {obj['dma_id']!r}")
                _validate_schema(obj, "pressure_events")
                con.execute(
                    "INSERT OR REPLACE INTO pressure_events "
                    "(event_id, dma_id, ts_start, ts_end, severity, pressure_kpa, sensor_id, feed_status) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        obj["event_id"],
                        obj["dma_id"],
                        obj["ts_start"],
                        obj["ts_end"],
                        obj["severity"],
                        obj["pressure_kpa"],
                        obj["sensor_id"],
                        obj["feed_status"],
                    ),
                )
                # Seed baseline pressure_status from pressure_events
                con.execute(
                    "INSERT INTO pressure_status(dma_id, sensor_id, feed_status, last_live_at, applied_at, global_ingest_status) "
                    "VALUES (?, ?, ?, ?, ?, 'ok') "
                    "ON CONFLICT(dma_id) DO UPDATE SET "
                    "sensor_id=excluded.sensor_id, feed_status=excluded.feed_status, "
                    "last_live_at=excluded.last_live_at, applied_at=excluded.applied_at",
                    (obj["dma_id"], obj["sensor_id"], obj["feed_status"], obj["ts_start"], obj["ts_start"]),
                )
                cnt += 1
                _METRICS_COUNTER["ok"] += 1
            except Exception as exc:
                _log_rejection(con, "pressure_events.csv", row_no, str(exc), r)
    return cnt


def _ingest_work_orders(con: sqlite3.Connection, data_dir: str) -> int:
    path = os.path.join(data_dir, "samples", "work_orders.csv")
    known = _known_dmas(con)
    cnt = 0
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for row_no, r in enumerate(csv.DictReader(f), start=1):
            try:
                obj = {
                    "wo_id": r["wo_id"].strip(),
                    "dma_id": r["dma_id"].strip(),
                    "opened_at": r["opened_at"].strip(),
                    "type": r["type"].strip(),
                    "status": r["status"].strip(),
                    "priority_hint": _clean_null(r.get("priority_hint")),
                    "sla_hours_remaining": (
                        float(r["sla_hours_remaining"]) if _clean_null(r.get("sla_hours_remaining")) is not None else None
                    ),
                    "assignee_role": _clean_null(r.get("assignee_role")),
                }
                if obj["dma_id"] not in known:
                    raise ValueError(f"unknown dma_id {obj['dma_id']!r}")
                _validate_schema(obj, "work_orders")

                # Attribute pre-existing active WO assigned to matching available crew (e.g., WO-8831 -> CREW-N1)
                assigned_crew = None
                if obj["assignee_role"] and obj["status"] in ("open", "assigned", "in_progress"):
                    crew_row = con.execute(
                        "SELECT crew_id FROM crews WHERE assignee_role = ? AND status = 'available' LIMIT 1",
                        (obj["assignee_role"],),
                    ).fetchone()
                    if crew_row:
                        assigned_crew = crew_row["crew_id"]

                con.execute(
                    "INSERT OR REPLACE INTO work_orders "
                    "(wo_id, dma_id, opened_at, type, status, priority_hint, sla_hours_remaining, assignee_role, assigned_crew_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        obj["wo_id"],
                        obj["dma_id"],
                        obj["opened_at"],
                        obj["type"],
                        obj["status"],
                        obj["priority_hint"],
                        obj["sla_hours_remaining"],
                        obj["assignee_role"],
                        assigned_crew,
                    ),
                )

                # Auto-create linked system case for active assigned WOs so Scenario E always has WO-8831 to close
                if obj["wo_id"] == "WO-8831" or assigned_crew is not None:
                    cid = f"CASE-{obj['wo_id']}"
                    c_status = "assigned" if assigned_crew else obj["status"]
                    owner = obj["assignee_role"] or "control_room_coordinator"
                    con.execute(
                        "INSERT OR IGNORE INTO cases "
                        "(case_id, dma_id, wo_id, status, owner_role, assigned_crew_id, next_step, priority_rank, confidence, review_required, notes, created_at, updated_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, 1, 0.72, 1, 'Seeded from active work order', ?, ?)",
                        (
                            cid,
                            obj["dma_id"],
                            obj["wo_id"],
                            c_status,
                            owner,
                            assigned_crew,
                            "Acoustic crew — verify before excavation",
                            obj["opened_at"],
                            obj["opened_at"],
                        ),
                    )
                    con.execute(
                        "INSERT INTO case_audit(case_id, ts, actor, action, from_status, to_status, payload_json) "
                        "VALUES (?, ?, 'system_ingest', 'seed_from_wo', NULL, ?, ?)",
                        (cid, obj["opened_at"], c_status, json.dumps({"wo_id": obj["wo_id"], "crew": assigned_crew})),
                    )
                cnt += 1
                _METRICS_COUNTER["ok"] += 1
            except Exception as exc:
                _log_rejection(con, "work_orders.csv", row_no, str(exc), r)
    return cnt


def _ingest_holdout(con: sqlite3.Connection, data_dir: str) -> int:
    path = os.path.join(data_dir, "samples", "holdout_injection.csv")
    if not os.path.exists(path):
        return 0
    cnt = 0
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            con.execute(
                "INSERT INTO offline_holdout(dma_id, ts, night_flow_kl_h, ground_truth_tag, notes) VALUES (?, ?, ?, ?, ?)",
                (
                    r["dma_id"].strip(),
                    r["ts"].strip(),
                    float(r["night_flow_kl_h"]),
                    _clean_null(r.get("ground_truth_tag")),
                    _clean_null(r.get("notes_for_team_validation")),
                ),
            )
            cnt += 1
    return cnt


def ingest_invalid_samples(con: sqlite3.Connection, data_dir: str = DATA_PACK_DIR) -> int:
    """Run invalid_ingest.csv through the strict validator and return rejection count."""
    path = os.path.join(data_dir, "samples", "invalid_ingest.csv")
    _, rej = ingest_metrics_csv(con, path, source="invalid_sample")
    return rej


def reset_and_load_baseline(
    con: sqlite3.Connection,
    data_dir: str = DATA_PACK_DIR,
    include_invalid_probe: bool = True,
) -> dict[str, Any]:
    """Reset SQLite DB cleanly and load baseline samples + pre-event 28d history."""
    reset_db(con)
    _METRICS_COUNTER["ok"] = 0
    _METRICS_COUNTER["rejected"] = 0

    n_dma = _ingest_dma_master(con, data_dir)
    _ingest_gazetteer(con, data_dir)
    _ingest_crews(con, data_dir)
    _ingest_critical_sites(con, data_dir)
    n_obs, _ = ingest_metrics_csv(con, os.path.join(data_dir, "samples", "dma_metrics.csv"), source="starter", is_synthetic=0)
    n_ext = extend_pre_event_history(con, days=27)
    n_rpt, _ = ingest_reports_csv(con, os.path.join(data_dir, "samples", "citizen_reports.csv"), source="starter")
    _ingest_pressure_events(con, data_dir)
    _ingest_work_orders(con, data_dir)
    _ingest_holdout(con, data_dir)

    # Set scenario clock as_of to latest timestamp across baseline feeds (2025-12-01T16:14:00Z -> evening shift!)
    row = con.execute(
        "SELECT MAX(t) AS mx FROM ("
        "  SELECT MAX(ts) AS t FROM observations "
        "  UNION ALL SELECT MAX(ts) AS t FROM reports "
        "  UNION ALL SELECT MAX(ts_start) AS t FROM pressure_events"
        ")"
    ).fetchone()
    base_as_of = row["mx"] if row and row["mx"] else "2025-12-01T16:14:00Z"
    set_meta(con, "as_of", base_as_of)
    set_meta(con, "scenario", "baseline")
    set_meta(con, "applied_scenarios", "[]")
    set_meta(con, "last_ingest_ts", base_as_of)
    con.commit()

    n_rej = ingest_invalid_samples(con, data_dir) if include_invalid_probe else 0
    return {
        "ok": True,
        "as_of": base_as_of,
        "dmas": n_dma,
        "starter_obs": n_obs,
        "extended_obs": n_ext,
        "reports": n_rpt,
        "rejected": n_rej,
    }


def _advance_as_of(con: sqlite3.Connection, candidate_ts: str) -> str:
    cur = as_of(con)
    try:
        if _parse_iso_dt(candidate_ts) > _parse_iso_dt(cur):
            set_meta(con, "as_of", candidate_ts)
            return candidate_ts
    except Exception:
        pass
    return cur


def replay_scenario(
    con: sqlite3.Connection,
    scenario: str,
    data_dir: str = DATA_PACK_DIR,
) -> dict[str, Any]:
    """Idempotent & composable replay of Scenarios A, B, C, D, E or `reset`."""
    sc = scenario.strip().upper()
    if sc == "RESET":
        return reset_and_load_baseline(con, data_dir=data_dir)

    applied = get_applied_scenarios(con)
    affected: list[str] = []

    if sc == "A":
        p = os.path.join(data_dir, "scenarios", "scenario_a_billing_spike", "dma_metrics_overlay.csv")
        ingest_metrics_csv(con, p, source="scenario_a", is_synthetic=0)
        _advance_as_of(con, "2025-12-02T00:00:00Z")
        affected = ["DMA-JTR-002"]

    elif sc == "B":
        rp = os.path.join(data_dir, "scenarios", "scenario_b_report_flood", "citizen_reports_burst.csv")
        mp = os.path.join(data_dir, "scenarios", "scenario_b_report_flood", "dma_metrics_overlay.csv")
        ingest_reports_csv(con, rp, source="scenario_b")
        ingest_metrics_csv(con, mp, source="scenario_b", is_synthetic=0)
        _advance_as_of(con, "2025-12-01T18:00:00Z")
        affected = ["DMA-DHN-003"]

    elif sc == "C":
        jp = os.path.join(data_dir, "scenarios", "scenario_c_stale_pressure", "pressure_feed_status.json")
        with open(jp, "r", encoding="utf-8") as f:
            payload = json.load(f)
        _validate_schema(payload, "pressure_feed_status")

        # Snapshot pre-Scenario-C ranks ONCE so Scenario C idempotently preserves frozen baseline ranks
        if "C" not in applied:
            cur_rows = con.execute("SELECT dma_id, rank, priority_score FROM fusion_decisions").fetchall()
            snap_ts = as_of(con)
            for cr in cur_rows:
                con.execute(
                    "INSERT OR IGNORE INTO rank_snapshots(dma_id, scenario, rank, priority_score, ts) "
                    "VALUES (?, 'C', ?, ?, ?)",
                    (cr["dma_id"], cr["rank"], cr["priority_score"], snap_ts),
                )

        g_status = payload["global_ingest_status"]
        overlay_by_dma = {o["dma_id"]: o for o in payload.get("dma_metric_overlay", [])}
        max_ts = as_of(con)

        for s in payload.get("sensors", []):
            did = s["dma_id"]
            ov = overlay_by_dma.get(did)
            app_ts = ov["ts"] if ov else s["last_live_at"]
            con.execute(
                "INSERT INTO pressure_status(dma_id, sensor_id, feed_status, last_live_at, applied_at, global_ingest_status) "
                "VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(dma_id) DO UPDATE SET "
                "sensor_id=excluded.sensor_id, feed_status=excluded.feed_status, "
                "last_live_at=excluded.last_live_at, applied_at=excluded.applied_at, "
                "global_ingest_status=excluded.global_ingest_status",
                (did, s["sensor_id"], s["feed_status"], s["last_live_at"], app_ts, g_status),
            )
            if ov:
                con.execute(
                    "INSERT INTO dma_flags(dma_id, applied_at, flags_json, source) VALUES (?, ?, ?, 'scenario_c') "
                    "ON CONFLICT(dma_id, applied_at, source) DO UPDATE SET flags_json=excluded.flags_json",
                    (did, ov["ts"], json.dumps(ov["data_quality_flags"])),
                )
                max_ts = max(max_ts, ov["ts"])
            affected.append(did)

        _advance_as_of(con, max_ts)

    elif sc == "D":
        p = os.path.join(data_dir, "scenarios", "scenario_d_combined_stress", "dma_metrics_overlay.csv")
        ingest_metrics_csv(con, p, source="scenario_d", is_synthetic=0)
        _advance_as_of(con, "2025-12-03T00:00:00Z")
        affected = ["DMA-MDP-007"]

    elif sc == "E":
        jp = os.path.join(data_dir, "scenarios", "scenario_e_case_closure", "work_order_update.json")
        mp = os.path.join(data_dir, "scenarios", "scenario_e_case_closure", "dma_metrics_normalize.csv")
        with open(jp, "r", encoding="utf-8") as f:
            upd = json.load(f)
        _validate_schema(upd, "work_order_update")

        wo = con.execute("SELECT * FROM work_orders WHERE wo_id = ?", (upd["wo_id"],)).fetchone()
        if not wo:
            raise ValueError(f"work_order not found: {upd['wo_id']}")

        old_status = wo["status"]
        closed_at = upd.get("closed_at")
        res_code = upd.get("resolution_code")
        notes = upd.get("notes")

        # Preserve assignee_role; record closure in work_order_audit independently of cases
        con.execute(
            "UPDATE work_orders SET status = ?, closed_at = ?, resolution_code = ?, notes = ?, "
            "assigned_crew_id = CASE WHEN ? = 'closed' THEN NULL ELSE assigned_crew_id END "
            "WHERE wo_id = ?",
            (upd["status"], closed_at, res_code, notes, upd["status"], upd["wo_id"]),
        )
        ev_ts = closed_at or as_of(con)
        con.execute(
            "INSERT INTO work_order_audit(wo_id, ts, from_status, to_status, assignee_role, resolution_code, notes) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (upd["wo_id"], ev_ts, old_status, upd["status"], wo["assignee_role"], res_code, notes),
        )

        # Also close linked case while preserving owner_role & logging case_audit
        case_row = con.execute("SELECT * FROM cases WHERE wo_id = ?", (upd["wo_id"],)).fetchone()
        if case_row and case_row["status"] != upd["status"]:
            prev_c_status = case_row["status"]
            con.execute(
                "UPDATE cases SET status = ?, assigned_crew_id = NULL, notes = ?, updated_at = ? WHERE case_id = ?",
                (upd["status"], notes, ev_ts, case_row["case_id"]),
            )
            con.execute(
                "INSERT INTO case_audit(case_id, ts, actor, action, from_status, to_status, payload_json) "
                "VALUES (?, ?, ?, 'scenario_e_closure', ?, ?, ?)",
                (
                    case_row["case_id"],
                    ev_ts,
                    case_row["owner_role"],
                    prev_c_status,
                    upd["status"],
                    json.dumps(
                        {
                            "wo_id": upd["wo_id"],
                            "closed_at": closed_at,
                            "resolution_code": res_code,
                            "notes": notes,
                            "owner_role_preserved": case_row["owner_role"],
                        }
                    ),
                ),
            )

        ingest_metrics_csv(con, mp, source="scenario_e", is_synthetic=0)
        _advance_as_of(con, "2025-12-02T00:00:00Z")
        affected = [wo["dma_id"]]

    else:
        raise ValueError(f"Unsupported scenario: {scenario!r}")

    cur_applied = record_applied_scenario(con, sc)
    set_meta(con, "last_ingest_ts", as_of(con))
    con.commit()
    return {"ok": True, "scenario": sc, "applied_scenarios": cur_applied, "as_of": as_of(con), "affected_dmas": affected}


def ingest_counts() -> dict[str, int]:
    return dict(_METRICS_COUNTER)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="NRW Data_Pack ingest & scenario replay CLI")
    parser.add_argument("--reset", action="store_true", help="Reset SQLite DB and reload baseline + 28d pre-event history")
    parser.add_argument("--replay", type=str, default="", help="Replay scenario A|B|C|D|E after baseline/current state")
    args = parser.parse_args()

    con = get_connection()
    init_schema(con)
    if args.reset:
        res = reset_and_load_baseline(con)
        print("[INGEST RESET]", json.dumps(res))
    if args.replay:
        res = replay_scenario(con, args.replay)
        print("[INGEST REPLAY]", json.dumps(res))
    if not args.reset and not args.replay:
        res = reset_and_load_baseline(con)
        print("[INGEST DEFAULT RESET]", json.dumps(res))
``

## roles/temporal.py

``python
"""Role 1: Temporal / NRW Anomaly Detector (pre-event median/MAD, CUSUM, billing artifact, heat surge).

Strictly reads `observations` (never `ground_truth_tag`).
Baseline window is strictly `source = 'extended_baseline'` (`2025-11-01..27`) so starter
leak days and scenario overlays never contaminate baseline statistics.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

import numpy as np

from app.contract import EvidenceItem, RoleOut


def _robust_stats(vals: list[float], min_floor: float, frac_floor: float) -> tuple[float, float]:
    if not vals:
        return 0.0, max(min_floor, 1.0)
    arr = np.asarray(vals, dtype=float)
    med = float(np.median(arr))
    mad = float(np.median(np.abs(arr - med)))
    mad_safe = max(mad, frac_floor * abs(med), min_floor)
    return med, mad_safe


def _robust_z(val: float, med: float, mad: float, cap: float = 8.0) -> float:
    z = 0.6745 * (val - med) / max(1e-6, mad)
    return float(max(-cap, min(cap, z)))


def evaluate_temporal(con: sqlite3.Connection, dma_id: str, as_of_ts: str) -> RoleOut:
    base_rows = con.execute(
        "SELECT ts, inflow_kl, metered_consumption_kl, night_flow_kl_h FROM observations "
        "WHERE dma_id = ? AND source = 'extended_baseline' ORDER BY ts ASC",
        (dma_id,),
    ).fetchall()

    recent_rows = con.execute(
        "SELECT obs_id, ts, inflow_kl, metered_consumption_kl, night_flow_kl_h, flags_json, source "
        "FROM observations WHERE dma_id = ? AND source != 'extended_baseline' AND ts <= ? ORDER BY ts ASC",
        (dma_id, as_of_ts),
    ).fetchall()

    if not recent_rows:
        return {
            "role": "temporal",
            "dma_id": dma_id,
            "available": False,
            "score": 0.0,
            "confidence": 0.0,
            "pattern": None,
            "evidence": [],
            "meta": {"reason": "no_observations"},
        }

    base_nf = [float(r["night_flow_kl_h"]) for r in base_rows] or [float(recent_rows[0]["night_flow_kl_h"])]
    base_inflow = [float(r["inflow_kl"]) for r in base_rows] or [float(recent_rows[0]["inflow_kl"])]
    base_loss = [
        float(r["inflow_kl"]) - float(r["metered_consumption_kl"]) for r in base_rows
    ] or [float(recent_rows[0]["inflow_kl"]) - float(recent_rows[0]["metered_consumption_kl"])]

    med_nf, mad_nf = _robust_stats(base_nf, min_floor=0.3, frac_floor=0.02)
    med_inflow, _ = _robust_stats(base_inflow, min_floor=5.0, frac_floor=0.03)
    med_loss, mad_loss = _robust_stats(base_loss, min_floor=4.0, frac_floor=0.04)

    latest = recent_rows[-1]
    latest_nf = float(latest["night_flow_kl_h"])
    latest_inflow = float(latest["inflow_kl"])
    latest_metered = float(latest["metered_consumption_kl"])
    latest_loss = latest_inflow - latest_metered
    latest_flags = json.loads(latest["flags_json"])

    # Billing artifact gate (Scenario A: billing_batch flag OR metered > inflow)
    if "billing_batch" in latest_flags or latest_loss < -10.0:
        ev: list[EvidenceItem] = [
            {
                "kind": "billing_artifact",
                "text": (
                    f"Latest row ({latest['ts']}) flagged {latest_flags}: metered={latest_metered:.1f} kL > "
                    f"inflow={latest_inflow:.1f} kL (apparent loss {latest_loss:.1f} kL); "
                    f"night flow flat at {latest_nf:.1f} kL/h vs {med_nf:.1f} baseline."
                ),
                "refs": [{"table": "observations", "id": str(latest["obs_id"]), "field": "flags_json"}],
            }
        ]
        return {
            "role": "temporal",
            "dma_id": dma_id,
            "available": True,
            "score": 0.12,
            "confidence": 0.88,
            "pattern": "billing_artifact",
            "evidence": ev,
            "meta": {
                "z_nf": round(_robust_z(latest_nf, med_nf, mad_nf), 2),
                "apparent_loss_kl": round(latest_loss, 2),
                "baseline_nf_median": round(med_nf, 2),
                "latest_ts": latest["ts"],
            },
        }

    # Window-aggregated physical loss & CUSUM + heat-demand surge detection (handles Scenario D & E)
    cusum = 0.0
    z_nf_list: list[float] = []
    z_loss_list: list[float] = []
    surge_days: list[str] = []
    leak_days: list[str] = []

    prev_row = None
    for r in recent_rows:
        nf = float(r["night_flow_kl_h"])
        inf = float(r["inflow_kl"])
        met = float(r["metered_consumption_kl"])
        loss = inf - met
        flags = json.loads(r["flags_json"])
        if "billing_batch" in flags or loss < -10.0:
            prev_row = r
            continue

        zn = _robust_z(nf, med_nf, mad_nf)
        zl = _robust_z(loss, med_loss, mad_loss)
        z_nf_list.append(zn)
        z_loss_list.append(zl)
        cusum = max(0.0, cusum + (zn - 0.5))
        if zn >= 2.0 or zl >= 2.0:
            leak_days.append(r["ts"][:10])

        if prev_row is not None:
            p_nf = float(prev_row["night_flow_kl_h"])
            p_inf = float(prev_row["inflow_kl"])
            p_met = float(prev_row["metered_consumption_kl"])
            d_met_pct = (met - p_met) / max(1.0, p_met)
            d_inf_pct = (inf - p_inf) / max(1.0, p_inf)
            d_nf_pct = abs(nf - p_nf) / max(0.5, p_nf)
            if d_met_pct >= 0.04 and d_inf_pct >= 0.04 and d_nf_pct <= 0.025:
                surge_days.append(r["ts"][:10])
        prev_row = r

    latest_z_nf = _robust_z(latest_nf, med_nf, mad_nf)
    latest_z_loss = _robust_z(latest_loss, med_loss, mad_loss)
    max_recent_z_nf = max(z_nf_list) if z_nf_list else latest_z_nf
    pct_uplift = ((latest_nf - med_nf) / max(0.5, med_nf)) * 100.0

    # Combine latest night-flow uplift, apparent loss widening, and sustained CUSUM
    sig_nf = min(1.0, max(0.0, latest_z_nf) / 6.0)
    sig_loss = min(1.0, max(0.0, latest_z_loss) / 6.0)
    sig_cusum = min(1.0, cusum / 12.0)
    score = float(min(1.0, 0.50 * sig_nf + 0.30 * sig_loss + 0.20 * sig_cusum))

    pattern: str | None = None
    if (latest_z_nf >= 1.8 or latest_z_loss >= 1.8) and surge_days:
        pattern = "combined_heat_and_leak"
    elif latest_z_nf >= 1.8 or latest_z_loss >= 1.8:
        pattern = "physical_loss"
    elif surge_days:
        pattern = "demand_surge"

    evidence: list[EvidenceItem] = [
        {
            "kind": "temporal_baseline",
            "text": (
                f"Night flow {latest_nf:.1f} kL/h ({pct_uplift:+.1f}% vs 27d baseline median {med_nf:.1f}, "
                f"MAD={mad_nf:.2f}, z={latest_z_nf:.2f}, CUSUM={cusum:.2f}); "
                f"apparent loss {latest_loss:.1f} kL/d (baseline {med_loss:.1f}, z={latest_z_loss:.2f})."
            ),
            "refs": [{"table": "observations", "id": str(latest["obs_id"]), "field": "night_flow_kl_h"}],
        }
    ]
    if surge_days and (latest_z_nf >= 1.8 or leak_days):
        evidence.append(
            {
                "kind": "multi_cause_demand_surge",
                "text": (
                    f"Co-occurring heat/demand surge detected on {', '.join(surge_days)} "
                    f"(metered & inflow rose together >=4% with flat night flow) alongside physical-loss uplift "
                    f"on {', '.join(sorted(set(leak_days))[-3:])}."
                ),
                "refs": [{"table": "observations", "id": str(latest["obs_id"]), "field": "inflow_kl"}],
            }
        )

    conf = 0.85 if len(base_rows) >= 20 else 0.60
    return {
        "role": "temporal",
        "dma_id": dma_id,
        "available": True,
        "score": round(score, 4),
        "confidence": round(conf, 3),
        "pattern": pattern,
        "evidence": evidence,
        "meta": {
            "z_nf": round(latest_z_nf, 3),
            "z_loss": round(latest_z_loss, 3),
            "max_recent_z_nf": round(max_recent_z_nf, 3),
            "cusum": round(cusum, 3),
            "pct_uplift": round(pct_uplift, 2),
            "apparent_loss_kl": round(latest_loss, 2),
            "baseline_nf_median": round(med_nf, 2),
            "baseline_nf_mad": round(mad_nf, 3),
            "surge_days": surge_days,
            "leak_days": leak_days,
            "latest_obs_ts": latest["ts"],
        },
    }
``

## roles/hydraulic.py

``python
"""Role 2: Hydraulic & Work-Order Stress Corroboration (~65 LOC).

Reads `pressure_events`, `pressure_status`, and `work_orders` without mutating `observations`.
Returns `available=False` for DMAs lacking pressure sensors so fusion surfaces genuine data gaps.
"""

from __future__ import annotations

import datetime as dt
import sqlite3

from app.contract import EvidenceItem, RoleOut

_SEV_SCORE = {"low": 0.25, "medium": 0.55, "high": 0.88}


def _hours_between(t_old: str, t_new: str) -> float:
    a = dt.datetime.fromisoformat(t_old.replace("Z", "+00:00"))
    b = dt.datetime.fromisoformat(t_new.replace("Z", "+00:00"))
    return max(0.0, (b - a).total_seconds() / 3600.0)


def evaluate_hydraulic(
    con: sqlite3.Connection,
    dma_id: str,
    as_of_ts: str,
    temporal_z_nf: float = 0.0,
) -> RoleOut:
    pe_rows = con.execute(
        "SELECT event_id, ts_start, ts_end, severity, pressure_kpa, sensor_id, feed_status "
        "FROM pressure_events WHERE dma_id = ? ORDER BY ts_start DESC",
        (dma_id,),
    ).fetchall()

    pstat = con.execute(
        "SELECT sensor_id, feed_status, last_live_at, applied_at FROM pressure_status WHERE dma_id = ?",
        (dma_id,),
    ).fetchone()

    wo_rows = con.execute(
        "SELECT wo_id, opened_at, type, status, sla_hours_remaining FROM work_orders "
        "WHERE dma_id = ? AND status NOT IN ('closed', 'resolved') ORDER BY opened_at ASC",
        (dma_id,),
    ).fetchall()

    if not pe_rows and not pstat:
        return {
            "role": "hydraulic",
            "dma_id": dma_id,
            "available": False,
            "score": 0.0,
            "confidence": 0.0,
            "pattern": None,
            "evidence": [],
            "meta": {"reason": "no_pressure_sensor_data", "open_wo_count": len(wo_rows)},
        }

    ev: list[EvidenceItem] = []
    p_score = 0.0
    if pe_rows:
        pe = pe_rows[0]
        sev_s = _SEV_SCORE.get(pe["severity"], 0.3)
        drop_s = max(0.0, min(1.0, (160.0 - float(pe["pressure_kpa"])) / 40.0))
        p_score = 0.55 * sev_s + 0.45 * drop_s
        consistent = temporal_z_nf >= 1.8 and float(pe["pressure_kpa"]) < 150.0
        contradict = temporal_z_nf >= 1.8 and float(pe["pressure_kpa"]) >= 150.0
        ev.append(
            {
                "kind": "pressure_event",
                "text": (
                    f"Sensor {pe['sensor_id']} ({pe['severity']}) at {float(pe['pressure_kpa']):.0f} kPa "
                    + (
                        "(consistent with night-flow uplift)."
                        if consistent
                        else ("(pressure relatively flat vs night-flow uplift — verify metering)." if contradict else "(baseline/low stress).")
                    )
                ),
                "refs": [{"table": "pressure_events", "id": pe["event_id"], "field": "pressure_kpa"}],
            }
        )

    wo_score = 0.0
    if wo_rows:
        oldest = wo_rows[0]
        age_d = _hours_between(oldest["opened_at"], as_of_ts) / 24.0
        sla_h = float(oldest["sla_hours_remaining"] or 120.0)
        wo_score = min(1.0, 0.5 * min(1.0, age_d / 14.0) + 0.5 * max(0.0, 1.0 - sla_h / 144.0))
        ev.append(
            {
                "kind": "work_order_age",
                "text": f"{oldest['wo_id']} ({oldest['status']}) open {age_d:.1f}d, SLA {sla_h:.0f}h left.",
                "refs": [{"table": "work_orders", "id": oldest["wo_id"], "field": "opened_at"}],
            }
        )

    feed_status = pstat["feed_status"] if pstat else "live"
    conf = 0.85 if feed_status == "live" else (0.45 if feed_status == "stale" else 0.25)
    score = min(1.0, 0.65 * p_score + 0.35 * wo_score)
    return {
        "role": "hydraulic",
        "dma_id": dma_id,
        "available": True,
        "score": round(score, 4),
        "confidence": round(conf, 3),
        "pattern": "hydraulic_stress" if score >= 0.45 else None,
        "evidence": ev,
        "meta": {"feed_status": feed_status, "open_wo_count": len(wo_rows)},
    }
``

## roles/reports.py

``python
"""Role 3: Citizen Report NLP, Cross-Lingual Deduplication, Clustering & Ambiguity Guard.

Reuses `src/guard.py::near_dup_mask` + cross-lingual BN/Banglish/EN alias axes inside
a 6h rolling window, while routing ambiguous landmarks ('Mirpur') or semantic negations
('জলাবদ্ধতা না পানি নেই') to human review without inflating burst counts.
"""

from __future__ import annotations

import datetime as dt
import re
import sqlite3
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer

from app.contract import EvidenceItem, RoleOut
from src.guard import near_dup_mask

_NO_WATER_RE = re.compile(r"(পানি\s*নেই|পানি\s*আসে\s*না|no\s*water|line\s*dry|pani\s*nai|dry)", re.I)
_LOW_PRESSURE_RE = re.compile(r"((চাপ|pressure|chap).{0,24}(কম|low|kom|trickle))|((কম|low|kom).{0,24}(চাপ|pressure|chap))|(matro\s*trickle)", re.I)


def _hours_diff(t1: str, t2: str) -> float:
    d1 = dt.datetime.fromisoformat(t1.replace("Z", "+00:00"))
    d2 = dt.datetime.fromisoformat(t2.replace("Z", "+00:00"))
    return abs((d2 - d1).total_seconds()) / 3600.0


def _intent_axis(text_norm: str) -> str:
    if _NO_WATER_RE.search(text_norm):
        return "no_water"
    if _LOW_PRESSURE_RE.search(text_norm):
        return "low_pressure"
    return "other"


def _cluster_dma_reports(rows: list[sqlite3.Row]) -> dict[str, Any]:
    """Deduplicate reports by explicit `duplicate_of`, MinHash (`near_dup_mask`), and semantic axis in 6h."""
    raw_count = len(rows)
    if raw_count == 0:
        return {"raw": 0, "explicit_dups": 0, "unique": 0, "ambiguous": 0, "clusters": [], "top_terms": []}

    explicit_dups = sum(1 for r in rows if r["duplicate_of"])
    ambiguous = sum(1 for r in rows if int(r["semantic_ambiguous"] or 0) == 1)

    candidates = [r for r in rows if not r["duplicate_of"] and int(r["semantic_ambiguous"] or 0) == 0]
    clusters: list[list[sqlite3.Row]] = []

    for r in candidates:
        placed = False
        ax_r = _intent_axis(r["text_norm"])
        for cl in clusters:
            anchor = cl[0]
            if _hours_diff(anchor["ts"], r["ts"]) > 6.0:
                continue
            ax_a = _intent_axis(anchor["text_norm"])
            # 1) Reuse Wave-2 MinHash near-duplicate detector for same-script near-duplicates
            is_minhash_dup = not near_dup_mask([anchor["text_norm"]], [r["text_norm"]], thr=0.65, k=4)[0]
            # 2) Cross-lingual collapse along pressure-low axis (e.g. RPT-B-0004 <-> RPT-B-0007)
            same_pressure_axis = ax_r == "low_pressure" and ax_a == "low_pressure"
            if is_minhash_dup or same_pressure_axis:
                cl.append(r)
                placed = True
                break
        if not placed:
            clusters.append([r])

    # Extract concise TF-IDF keywords for operator evidence (never raw PII)
    top_terms: list[str] = []
    if len(candidates) >= 2:
        try:
            vec = TfidfVectorizer(ngram_range=(1, 2), max_features=32, token_pattern=r"(?u)\b\w+\b")
            X = vec.fit_transform([r["text_norm"] for r in candidates])
            scores = X.sum(axis=0).A1
            terms = vec.get_feature_names_out()
            order = scores.argsort()[::-1][:4]
            top_terms = [str(terms[i]) for i in order if scores[i] > 0]
        except Exception:
            top_terms = []

    return {
        "raw": raw_count,
        "explicit_dups": explicit_dups,
        "unique": len(clusters),
        "ambiguous": ambiguous,
        "clusters": clusters,
        "top_terms": top_terms,
    }


def evaluate_reports(con: sqlite3.Connection, dma_id: str, as_of_ts: str) -> RoleOut:
    # Look at active 24h window ending at as_of_ts (or all recent reports if burst occurred within 24h)
    all_dma_reports = con.execute(
        "SELECT report_id, ts, channel, text_norm, lang_label, lang_detected, duplicate_of, "
        "semantic_ambiguous, ambiguity_flag, source "
        "FROM reports WHERE dma_id = ? AND ts <= ? ORDER BY ts ASC",
        (dma_id, as_of_ts),
    ).fetchall()

    recent = [r for r in all_dma_reports if _hours_diff(r["ts"], as_of_ts) <= 24.0]
    summary = _cluster_dma_reports(recent)

    # Persist cluster_id assignments safely for inspection
    for idx, cl in enumerate(summary["clusters"]):
        cid = f"CL-{dma_id}-{idx + 1}"
        for r in cl:
            con.execute("UPDATE reports SET cluster_id = ? WHERE report_id = ?", (cid, r["report_id"]))

    # Baseline report rate per DMA (guarded floor = 0.5/day)
    hist_days = max(1, len({r["ts"][:10] for r in all_dma_reports}))
    base_rate = max(0.5, len(all_dma_reports) / max(1.0, float(hist_days)))
    if summary["raw"] <= 3:
        burst_z = max(0.0, (summary["unique"] - 0.5) / 1.0)
    else:
        burst_z = min(8.0, (summary["unique"] - min(1.0, base_rate * 0.4)) / 0.85)

    score = float(min(1.0, max(0.0, 0.60 * min(1.0, summary["unique"] / 4.0) + 0.40 * min(1.0, burst_z / 5.0))))
    if summary["raw"] == 0:
        score = 0.0

    ev: list[EvidenceItem] = []
    if summary["raw"] > 0:
        terms_txt = f" Top terms: {', '.join(summary['top_terms'])}." if summary["top_terms"] else ""
        ev.append(
            {
                "kind": "report_cluster",
                "text": (
                    f"{summary['raw']} reports in 24h ({summary['explicit_dups']} explicit dups, "
                    f"{summary['ambiguous']} semantic-ambiguous excluded) collapsed to {summary['unique']} unique cluster(s); "
                    f"burst_z={burst_z:.2f}.{terms_txt}"
                ),
                "refs": [{"table": "reports", "id": recent[0]["report_id"], "field": "cluster_id"}],
            }
        )

    conf = 0.80 if summary["raw"] >= 2 else (0.55 if summary["raw"] == 1 else 0.70)
    return {
        "role": "reports",
        "dma_id": dma_id,
        "available": True,
        "score": round(score, 4),
        "confidence": round(conf, 3),
        "pattern": "report_burst" if summary["unique"] >= 3 else None,
        "evidence": ev,
        "meta": {
            "raw": summary["raw"],
            "explicit_dups": summary["explicit_dups"],
            "unique": summary["unique"],
            "ambiguous": summary["ambiguous"],
            "burst_z": round(burst_z, 2),
        },
    }
``

## roles/impact.py

``python
"""Role 4: Constrained Impact Ranker & Recurring-Shift Crew Capacity Allocator.

Uses clipped domain-normalized impact factors (never cross-DMA min-max) and evaluates
recurring shift windows against `meta.as_of` while counting active `cases.assigned_crew_id`.
"""

from __future__ import annotations

import datetime as dt
import sqlite3
from typing import Any

from app.contract import EvidenceItem, RoleOut

_SITE_WEIGHT = {"hospital": 1.0, "clinic": 0.75, "school": 0.55, "other": 0.30}


def _parse_hhmm(iso_ts: str) -> int:
    d = dt.datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
    return d.hour * 60 + d.minute


def _shift_active_at(shift_start: str, shift_end: str, as_of_ts: str) -> bool:
    """Evaluate recurring daily UTC shift window (handles midnight-crossing shifts like 16:00-02:00)."""
    s = _parse_hhmm(shift_start)
    e = _parse_hhmm(shift_end)
    cur = _parse_hhmm(as_of_ts)
    if s <= e:
        return s <= cur <= e
    return cur >= s or cur <= e


def get_crew_capacity_snapshot(con: sqlite3.Connection, as_of_ts: str) -> dict[str, Any]:
    crews = con.execute(
        "SELECT crew_id, crew_name, crew_type, assignee_role, shift, shift_start, shift_end, status, max_jobs_per_shift "
        "FROM crews ORDER BY crew_id"
    ).fetchall()

    active_counts_rows = con.execute(
        "SELECT assigned_crew_id, COUNT(*) AS cnt FROM cases "
        "WHERE assigned_crew_id IS NOT NULL AND status NOT IN ('closed', 'resolved') "
        "GROUP BY assigned_crew_id"
    ).fetchall()
    active_by_crew = {r["assigned_crew_id"]: int(r["cnt"]) for r in active_counts_rows}

    avail_crews: list[dict[str, Any]] = []
    total_free = 0
    for c in crews:
        in_window = _shift_active_at(c["shift_start"], c["shift_end"], as_of_ts)
        used = active_by_crew.get(c["crew_id"], 0)
        free = max(0, int(c["max_jobs_per_shift"]) - used) if (c["status"] == "available" and in_window) else 0
        if free > 0:
            total_free += free
            avail_crews.append(
                {
                    "crew_id": c["crew_id"],
                    "crew_name": c["crew_name"],
                    "crew_type": c["crew_type"],
                    "assignee_role": c["assignee_role"],
                    "slots_free": free,
                    "max_jobs_per_shift": int(c["max_jobs_per_shift"]),
                }
            )
    return {"slots_free": total_free, "crews": avail_crews, "active_by_crew": active_by_crew}


def evaluate_impact(
    con: sqlite3.Connection,
    dma_id: str,
    as_of_ts: str,
    apparent_loss_kl: float = 0.0,
    report_unique: int = 0,
    is_billing_artifact: bool = False,
) -> RoleOut:
    dma = con.execute(
        "SELECT dma_id, name, population_est, pipe_km_est FROM dmas WHERE dma_id = ?",
        (dma_id,),
    ).fetchone()
    sites = con.execute(
        "SELECT site_id, name, site_type FROM critical_sites WHERE dma_id = ?",
        (dma_id,),
    ).fetchall()
    wos = con.execute(
        "SELECT wo_id, sla_hours_remaining, priority_hint FROM work_orders "
        "WHERE dma_id = ? AND status NOT IN ('closed', 'resolved')",
        (dma_id,),
    ).fetchall()

    pop = float(dma["population_est"]) if dma else 30000.0
    pipe_km = float(dma["pipe_km_est"]) if dma else 15.0

    # Clipped domain-scaled factors (never cross-DMA min-max)
    f_pop = min(1.0, pop / 60000.0)
    f_pipe = min(1.0, pipe_km / 25.0)
    f_sites = min(1.0, sum(_SITE_WEIGHT.get(s["site_type"], 0.3) for s in sites) / 1.5)
    f_loss = 0.0 if is_billing_artifact else min(1.0, max(0.0, apparent_loss_kl) / 120.0)
    f_sla = 0.0
    if wos:
        min_sla = min(float(w["sla_hours_remaining"] or 120.0) for w in wos)
        f_sla = min(1.0, max(0.0, (144.0 - min_sla) / 144.0))
    f_rep = min(1.0, report_unique / 5.0)

    score = (
        0.22 * f_loss
        + 0.23 * f_sites
        + 0.18 * f_sla
        + 0.17 * f_pop
        + 0.10 * f_pipe
        + 0.10 * f_rep
    )

    site_names = ", ".join(f"{s['site_type']}:{s['name']}" for s in sites[:3]) or "no critical sites logged"
    ev: list[EvidenceItem] = [
        {
            "kind": "impact_factors",
            "text": (
                f"Pop={int(pop):,}, pipe={pipe_km:.1f} km, critical sites=({site_names}), "
                f"est loss={max(0.0, apparent_loss_kl):.1f} kL/d."
            ),
            "refs": [{"table": "dmas", "id": dma_id, "field": "population_est"}],
        }
    ]
    return {
        "role": "impact",
        "dma_id": dma_id,
        "available": True,
        "score": round(float(score), 4),
        "confidence": 0.90,
        "pattern": None,
        "evidence": ev,
        "meta": {
            "f_pop": round(f_pop, 3),
            "f_pipe": round(f_pipe, 3),
            "f_sites": round(f_sites, 3),
            "f_loss": round(f_loss, 3),
            "f_sla": round(f_sla, 3),
            "f_rep": round(f_rep, 3),
            "critical_site_count": len(sites),
        },
    }
``

## app/fusion.py

``python
"""Policy-driven Multi-Role Fusion, Conflict Policy, Scenario C Freshness Gate & Queue Materializer.

Enforces:
- Fixed denominator = sum(ROLE_WEIGHTS.values()) — missing/down roles are NOT renormalized away.
- Coverage penalty: conf *= (n_available / len(ROLES)) ** 0.5
- Billing artifact gate (Scenario A)
- Conflict policy: reports high + SCADA flat -> verification-first + lowered confidence (Scenario B)
- Per-DMA freshness gate (Scenario C): preserves rank snapshots + separate feed_age_min & obs_age_min
- All outputs checked via `safe_language.assert_safe_text`.
"""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
import uuid
from typing import Any

from app.contract import (
    POLICY_VERSION,
    ROLES,
    ROLE_WEIGHTS,
    FactorItem,
    FreshnessInfo,
    QueueItem,
    RoleOut,
)
from app.db import as_of, get_applied_scenarios, get_faults
from app.safe_language import ensure_safe_text
from roles.hydraulic import evaluate_hydraulic
from roles.impact import evaluate_impact, get_crew_capacity_snapshot
from roles.reports import evaluate_reports
from roles.temporal import evaluate_temporal

# Threshold below which review_required=True is forced (NEVER triggers auto-dispatch or auto-case)
_MIN_CONF_FOR_NO_REVIEW = 0.65
_LAST_GOOD_QUEUE: dict[str, Any] | None = None
_LAST_GOOD_TS: float | None = None
_FUSION_METRICS: dict[str, int] = {"conflicts": 0, "role_failures": 0}


def _minutes_between(t_old: str | None, t_new: str | None) -> float | None:
    if not t_old or not t_new:
        return None
    try:
        a = dt.datetime.fromisoformat(t_old.replace("Z", "+00:00"))
        b = dt.datetime.fromisoformat(t_new.replace("Z", "+00:00"))
        return round(max(0.0, (b - a).total_seconds() / 60.0), 1)
    except Exception:
        return None


def fuse(
    dma_id: str,
    role_outs: list[RoleOut],
    freshness: FreshnessInfo,
    has_open_case: bool = False,
) -> dict[str, Any]:
    """Pure fusion policy over role outputs and per-DMA freshness."""
    by_role = {r["role"]: r for r in role_outs}
    avail = [r for r in role_outs if r["available"]]
    gaps = [r["role"] for r in role_outs if not r["available"]]

    total_w = sum(ROLE_WEIGHTS.values())
    weighted_sum = sum(r["score"] * ROLE_WEIGHTS.get(r["role"], 0.0) for r in avail)
    priority_score = weighted_sum / max(1e-9, total_w)

    factors: list[FactorItem] = []
    for role_name in ROLES:
        r = by_role.get(role_name)
        w = ROLE_WEIGHTS[role_name]
        val = r["score"] if (r and r["available"]) else 0.0
        factors.append(
            {
                "key": role_name,
                "label": role_name.capitalize(),
                "value": round(val, 3),
                "weight": w,
                "contribution": round(val * w, 4),
            }
        )

    temporal = by_role.get("temporal")
    reports = by_role.get("reports")
    hydraulic = by_role.get("hydraulic")

    # Coverage-discounted confidence (missing roles drop certainty instead of inflating)
    cov_factor = (len(avail) / float(len(ROLES))) ** 0.5 if ROLES else 1.0
    if avail:
        role_conf = sum(r["confidence"] * ROLE_WEIGHTS.get(r["role"], 0.0) for r in avail) / max(
            1e-9, sum(ROLE_WEIGHTS.get(r["role"], 0.0) for r in avail)
        )
    else:
        role_conf = 0.15
    conf = role_conf * cov_factor

    # All-roles-down or temporal-down degraded guard
    if not avail or (len(gaps) >= 3):
        next_step = ensure_safe_text(
            "Manual review required — intelligence services degraded (needs verification)"
        )
        return {
            "priority_score": round(priority_score, 4),
            "pattern": "degraded fallback ranking",
            "confidence": round(min(0.25, conf), 3),
            "review_required": True,
            "rank_frozen": freshness["stale"],
            "factors": factors,
            "gaps": gaps,
            "alternatives": ["wait for role service recovery"],
            "next_step": next_step,
            "conflict": False,
        }

    # Billing artifact short-circuit (Scenario A)
    if temporal and temporal["available"] and temporal["pattern"] == "billing_artifact":
        next_step = ensure_safe_text("NRW analyst review — confirm billing batch (no field dispatch)")
        return {
            "priority_score": round(min(0.18, priority_score), 4),
            "pattern": "billing artifact (needs verification)",
            "confidence": 0.15,
            "review_required": True,
            "rank_frozen": freshness["stale"],
            "factors": factors,
            "gaps": gaps,
            "alternatives": ["recheck meter batch export", "compare next daily inflow"],
            "next_step": next_step,
            "conflict": False,
        }

    review = len(gaps) > 0
    conflict = False
    alts: list[str] = []

    t_score = temporal["score"] if (temporal and temporal["available"]) else 0.0
    r_score = reports["score"] if (reports and reports["available"]) else 0.0
    h_avail = bool(hydraulic and hydraulic["available"])

    if r_score >= 0.55 and t_score < 0.30:
        conflict = True
        conf *= 0.50
        review = True
        pattern = "report-driven suspicion (needs verification)"
        next_step = "Verification-first — acoustic survey / field check (SCADA flat)"
        alts.append("await SCADA night-flow confirmation")
    elif temporal and temporal["available"] and temporal["pattern"] == "combined_heat_and_leak":
        pattern = "suspected physical loss + heat demand surge"
        next_step = "Acoustic survey — verify physical loss component alongside seasonal demand surge"
        alts.append("compare night-flow residual after heat peak")
    elif t_score >= 0.38 or (temporal and temporal["pattern"] == "physical_loss"):
        pattern = "suspected physical loss"
        next_step = "Acoustic crew — verify suspected loss before excavation"
        alts.append("step-test isolation if acoustic inconclusive")
    elif temporal and temporal["available"] and temporal["pattern"] == "demand_surge":
        pattern = "unusual pattern — heat/demand surge"
        next_step = "Monitor 24h — verify demand surge vs night flow"
        alts.append("review consumption baseline")
    else:
        pattern = "baseline monitoring (low suspected risk)"
        next_step = "Routine monitoring — verify only if new signals arrive"

    if t_score >= 0.38 and not h_avail:
        alts.append("install/check temporary pressure logger (no sensor feed)")

    # Scenario C per-DMA freshness gate (never broadcast global flag onto live DMAs)
    rank_frozen = False
    if freshness["feed_status"] == "stale":
        conf = min(conf * 0.60, 0.55)
        review = True
        rank_frozen = True
        alts.append("wait for live pressure feed before excavation")
    elif freshness["feed_status"] == "offline":
        conf = min(conf * 0.30, 0.35)
        review = True
        rank_frozen = True
        next_step = "Manual review — pressure feed offline (needs verification)"
        alts.append("dispatch sensor check / wait for telemetry recovery")

    review = review or (conf < _MIN_CONF_FOR_NO_REVIEW)

    next_step = ensure_safe_text(next_step)
    pattern = ensure_safe_text(pattern, fallback="unusual pattern — needs verification")
    return {
        "priority_score": round(priority_score, 4),
        "pattern": pattern,
        "confidence": round(conf, 3),
        "review_required": bool(review),
        "rank_frozen": rank_frozen,
        "factors": factors,
        "gaps": gaps,
        "alternatives": alts,
        "next_step": next_step,
        "conflict": conflict,
    }


def _safe_eval_role(
    role_name: str,
    faults: dict[str, str],
    fn,
    dma_id: str,
) -> RoleOut:
    if faults.get(role_name) == "down" or faults.get("model") == "down":
        _FUSION_METRICS["role_failures"] += 1
        return {
            "role": role_name,
            "dma_id": dma_id,
            "available": False,
            "score": 0.0,
            "confidence": 0.0,
            "pattern": None,
            "evidence": [],
            "meta": {"fault": "simulated_down"},
        }
    try:
        return fn()
    except Exception as exc:
        _FUSION_METRICS["role_failures"] += 1
        return {
            "role": role_name,
            "dma_id": dma_id,
            "available": False,
            "score": 0.0,
            "confidence": 0.0,
            "pattern": None,
            "evidence": [],
            "meta": {"error": type(exc).__name__},
        }


def recompute_and_persist(con: sqlite3.Connection) -> list[QueueItem]:
    """Evaluate all 4 roles + fusion across all 8 DMAs, allocate crew capacity, and materialize queue."""
    global _LAST_GOOD_QUEUE, _LAST_GOOD_TS
    import time

    cur_as_of = as_of(con)
    faults = get_faults(con)
    applied = get_applied_scenarios(con)
    run_id = uuid.uuid4().hex[:12]

    dmas = con.execute(
        "SELECT dma_id, name, zone_code, centroid_lat, centroid_lon, has_geometry FROM dmas ORDER BY dma_id"
    ).fetchall()

    # Check if Scenario C rank snapshots exist
    snap_rows = con.execute(
        "SELECT dma_id, rank FROM rank_snapshots WHERE scenario = 'C'"
    ).fetchall()
    c_snaps = {r["dma_id"]: int(r["rank"]) for r in snap_rows}

    cap_snap = get_crew_capacity_snapshot(con, cur_as_of)
    slots_free = int(cap_snap["slots_free"])
    avail_crew_ids = [c["crew_id"] for c in cap_snap["crews"]]

    con.execute("DELETE FROM role_outputs WHERE run_id != ?", (run_id,))
    raw_items: list[QueueItem] = []

    for dma in dmas:
        did = dma["dma_id"]
        t_out = _safe_eval_role("temporal", faults, lambda: evaluate_temporal(con, did, cur_as_of), did)
        t_znf = float(t_out["meta"].get("z_nf", 0.0)) if t_out["available"] else 0.0
        t_loss = float(t_out["meta"].get("apparent_loss_kl", 0.0)) if t_out["available"] else 0.0
        t_bill = t_out["pattern"] == "billing_artifact"

        h_out = _safe_eval_role("hydraulic", faults, lambda: evaluate_hydraulic(con, did, cur_as_of, t_znf), did)
        r_out = _safe_eval_role("reports", faults, lambda: evaluate_reports(con, did, cur_as_of), did)
        r_uniq = int(r_out["meta"].get("unique", 0)) if r_out["available"] else 0

        # If model service is faulted down, fall back to deterministic impact-only ranker (PS §10)
        if faults.get("impact") == "down":
            i_out = _safe_eval_role("impact", faults, lambda: evaluate_impact(con, did, cur_as_of, t_loss, r_uniq, t_bill), did)
        else:
            i_out = evaluate_impact(con, did, cur_as_of, t_loss, r_uniq, t_bill)

        role_outs = [t_out, h_out, r_out, i_out]
        for ro in role_outs:
            con.execute(
                "INSERT INTO role_outputs(run_id, dma_id, role, available, score, confidence, pattern, evidence_json, meta_json, ts) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    did,
                    ro["role"],
                    1 if ro["available"] else 0,
                    ro["score"],
                    ro["confidence"],
                    ro["pattern"],
                    json.dumps(ro["evidence"], ensure_ascii=False),
                    json.dumps(ro["meta"], ensure_ascii=False),
                    cur_as_of,
                ),
            )

        # Freshness info: pin 3 timestamps separately (feed_age_min, obs_age_min, flag_ts)
        pstat = con.execute(
            "SELECT feed_status, last_live_at, applied_at FROM pressure_status WHERE dma_id = ?",
            (did,),
        ).fetchone()
        obs_row = con.execute(
            "SELECT ts FROM observations WHERE dma_id = ? AND source != 'extended_baseline' ORDER BY ts DESC LIMIT 1",
            (did,),
        ).fetchone()
        obs_ts = obs_row["ts"] if obs_row else None
        feed_status = pstat["feed_status"] if pstat else "live"
        last_live_at = pstat["last_live_at"] if pstat else obs_ts
        flag_ts = pstat["applied_at"] if pstat else None
        feed_age = _minutes_between(last_live_at, flag_ts or cur_as_of)
        obs_age = _minutes_between(obs_ts, cur_as_of)

        freshness: FreshnessInfo = {
            "feed_status": feed_status,
            "last_live_at": last_live_at,
            "obs_ts": obs_ts,
            "flag_ts": flag_ts,
            "feed_age_minutes": feed_age,
            "obs_age_minutes": obs_age,
            "stale": feed_status in ("stale", "offline"),
        }

        case_row = con.execute(
            "SELECT case_id, wo_id, status, owner_role, assigned_crew_id, next_step "
            "FROM cases WHERE dma_id = ? ORDER BY updated_at DESC LIMIT 1",
            (did,),
        ).fetchone()
        case_summary = (
            {
                "case_id": case_row["case_id"],
                "wo_id": case_row["wo_id"],
                "status": case_row["status"],
                "owner_role": case_row["owner_role"],
                "assigned_crew_id": case_row["assigned_crew_id"],
                "next_step": case_row["next_step"],
            }
            if case_row
            else None
        )

        fused = fuse(did, role_outs, freshness, has_open_case=bool(case_row and case_row["status"] != "closed"))
        if fused["conflict"]:
            _FUSION_METRICS["conflicts"] += 1

        all_ev = [e for ro in role_outs for e in ro["evidence"]]
        if r_out["available"]:
            rep_meta = r_out["meta"]
        else:
            # H5: Serve real DB 24h report counts even when reports NLP role is faulted down
            r_rows = con.execute(
                "SELECT ts, duplicate_of, semantic_ambiguous FROM reports WHERE dma_id = ? AND ts <= ?",
                (did, cur_as_of),
            ).fetchall()
            recent_r = [rr for rr in r_rows if (_minutes_between(rr["ts"], cur_as_of) or 1e9) <= 24.0 * 60.0]
            raw_c = len(recent_r)
            dup_c = sum(1 for rr in recent_r if rr["duplicate_of"])
            amb_c = sum(1 for rr in recent_r if int(rr["semantic_ambiguous"] or 0) == 1)
            rep_meta = {
                "raw": raw_c,
                "explicit_dups": dup_c,
                "unique": max(0, raw_c - dup_c - amb_c),
                "ambiguous": amb_c,
            }

        item: QueueItem = {
            "dma_id": did,
            "name": dma["name"],
            "zone_code": dma["zone_code"],
            "has_geometry": bool(dma["has_geometry"]),
            "centroid_lat": float(dma["centroid_lat"]),
            "centroid_lon": float(dma["centroid_lon"]),
            "rank": 0,
            "priority_score": fused["priority_score"],
            "pattern": fused["pattern"],
            "confidence": fused["confidence"],
            "review_required": fused["review_required"],
            "freshness": freshness,
            "factors": fused["factors"],
            "evidence": all_ev,
            "gaps": fused["gaps"],
            "alternatives": fused["alternatives"],
            "next_step": fused["next_step"],
            "capacity": {
                "slots_free": slots_free,
                "available_crews": avail_crew_ids,
                "assigned_crew_id": case_row["assigned_crew_id"] if case_row else None,
                "blocked": False,
            },
            "report_summary": {
                "raw": int(rep_meta.get("raw", 0)),
                "explicit_dups": int(rep_meta.get("explicit_dups", 0)),
                "unique": int(rep_meta.get("unique", 0)),
                "ambiguous": int(rep_meta.get("ambiguous", 0)),
            },
            "case": case_summary,
            "rank_frozen": fused["rank_frozen"],
            "as_of": cur_as_of,
            "policy_version": POLICY_VERSION,
        }
        raw_items.append(item)

    # Sort by priority_score descending; if Scenario C froze ranks for stale/offline DMAs, preserve snapshot tie/rank
    raw_items.sort(key=lambda x: (-x["priority_score"], x["dma_id"]))
    if "C" in applied and c_snaps:
        # Keep frozen DMAs anchored at their snapshot order while updating non-frozen ones cleanly
        for it in raw_items:
            if it["rank_frozen"] and it["dma_id"] in c_snaps:
                it["rank"] = c_snaps[it["dma_id"]]

    # Assign clean unique 1..N ranks honoring frozen positions first
    used_ranks = {it["rank"] for it in raw_items if it["rank"] > 0}
    next_r = 1
    for it in raw_items:
        if it["rank"] == 0:
            while next_r in used_ranks:
                next_r += 1
            it["rank"] = next_r
            used_ranks.add(next_r)
    raw_items.sort(key=lambda x: (x["rank"], x["dma_id"]))

    # Greedy capacity allocation over CREW-N1 free slots
    rem_slots = slots_free
    for it in raw_items:
        is_artifact = "billing artifact" in it["pattern"]
        already_assigned = bool(it["case"] and it["case"]["assigned_crew_id"] and it["case"]["status"] not in ("closed", "resolved"))
        if is_artifact:
            it["capacity"]["blocked"] = False
            continue
        if already_assigned:
            it["capacity"]["blocked"] = False
            continue
        if rem_slots > 0 and it["priority_score"] >= 0.20:
            rem_slots -= 1
            it["capacity"]["blocked"] = False
        else:
            it["capacity"]["blocked"] = True
            if "queued — no crew capacity this shift" not in it["alternatives"]:
                it["alternatives"].append("queued — no crew capacity this shift")

    con.execute("DELETE FROM fusion_decisions")
    for it in raw_items:
        con.execute(
            "INSERT INTO fusion_decisions(dma_id, run_id, rank, priority_score, pattern, confidence, review_required, rank_frozen, payload_json, policy_version, ts) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                it["dma_id"],
                run_id,
                it["rank"],
                it["priority_score"],
                it["pattern"],
                it["confidence"],
                1 if it["review_required"] else 0,
                1 if it["rank_frozen"] else 0,
                json.dumps(it, ensure_ascii=False),
                POLICY_VERSION,
                cur_as_of,
            ),
        )
    con.commit()

    _LAST_GOOD_QUEUE = {
        "as_of": cur_as_of,
        "scenario": "+".join(applied) if applied else "baseline",
        "applied_scenarios": applied,
        "policy_version": POLICY_VERSION,
        "slots_free": slots_free,
        "items": raw_items,
    }
    _LAST_GOOD_TS = time.time()
    return raw_items


def get_cached_snapshot() -> tuple[dict[str, Any] | None, float | None]:
    return _LAST_GOOD_QUEUE, _LAST_GOOD_TS


def fusion_metrics() -> dict[str, int]:
    return dict(_FUSION_METRICS)
``

## app/cases.py

``python
"""Human-owned Case Workflow & Audit Trail (assign -> ack -> act -> escalate -> close).

Enforces:
- Every case has an explicit owner_role & status
- Capacity-checked crew assignment (CREW-N1 max_jobs_per_shift=2)
- Closing/resolving releases assigned_crew_id and refreshes materialized ranking
- Safe-wording validation on next_step & notes
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from app.db import as_of
from app.fusion import recompute_and_persist
from app.safe_language import assert_safe_text
from roles.impact import get_crew_capacity_snapshot

_CASE_METRICS: dict[str, int] = {"transitions": 0}


class DuplicateCaseError(ValueError):
    def __init__(self, existing_case_id: str, dma_id: str) -> None:
        self.existing_case_id = existing_case_id
        super().__init__(f"Open case {existing_case_id} already exists for {dma_id}")

_ACTION_TO_STATUS = {
    "assign": "assigned",
    "ack": "acknowledged",
    "act": "in_progress",
    "escalate": "escalated",
    "close": "closed",
    "resolve": "closed",
}


def case_metrics() -> dict[str, int]:
    return dict(_CASE_METRICS)


def _check_crew_available(con: sqlite3.Connection, crew_id: str, cur_as_of: str) -> None:
    snap = get_crew_capacity_snapshot(con, cur_as_of)
    avail = {c["crew_id"]: c for c in snap["crews"]}
    if crew_id not in avail or avail[crew_id]["slots_free"] <= 0:
        raise ValueError(f"Crew {crew_id} has 0 free slots at {cur_as_of} (capacity constraint)")


def create_case(
    con: sqlite3.Connection,
    dma_id: str,
    owner_role: str,
    next_step: str,
    assigned_crew_id: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    dma = con.execute("SELECT dma_id FROM dmas WHERE dma_id = ?", (dma_id,)).fetchone()
    if not dma:
        raise ValueError(f"Unknown dma_id: {dma_id}")
    existing = con.execute(
        "SELECT case_id FROM cases WHERE dma_id = ? AND status NOT IN ('closed', 'resolved') LIMIT 1",
        (dma_id,),
    ).fetchone()
    if existing:
        raise DuplicateCaseError(existing["case_id"], dma_id)
    assert_safe_text(next_step)
    cur_ts = as_of(con)

    if assigned_crew_id:
        _check_crew_available(con, assigned_crew_id, cur_ts)

    fdec = con.execute(
        "SELECT rank, confidence, review_required FROM fusion_decisions WHERE dma_id = ?",
        (dma_id,),
    ).fetchone()
    cid = f"CASE-{uuid.uuid4().hex[:6].upper()}"
    status = "assigned" if assigned_crew_id else "open"

    con.execute(
        "INSERT INTO cases(case_id, dma_id, wo_id, status, owner_role, assigned_crew_id, next_step, priority_rank, confidence, review_required, notes, created_at, updated_at) "
        "VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            cid,
            dma_id,
            status,
            owner_role,
            assigned_crew_id,
            next_step,
            fdec["rank"] if fdec else None,
            fdec["confidence"] if fdec else 0.5,
            fdec["review_required"] if fdec else 1,
            notes,
            cur_ts,
            cur_ts,
        ),
    )
    con.execute(
        "INSERT INTO case_audit(case_id, ts, actor, action, from_status, to_status, payload_json) "
        "VALUES (?, ?, ?, 'create', NULL, ?, ?)",
        (
            cid,
            cur_ts,
            owner_role,
            status,
            json.dumps({"dma_id": dma_id, "assigned_crew_id": assigned_crew_id, "next_step": next_step}),
        ),
    )
    _CASE_METRICS["transitions"] += 1
    con.commit()
    recompute_and_persist(con)
    return get_case(con, cid)


def transition_case(
    con: sqlite3.Connection,
    case_id: str,
    action: str,
    actor: str,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    act = action.strip().lower()
    if act not in _ACTION_TO_STATUS:
        raise ValueError(f"Invalid action {action!r}; expected one of {list(_ACTION_TO_STATUS)}")
    row = con.execute("SELECT * FROM cases WHERE case_id = ?", (case_id,)).fetchone()
    if not row:
        raise ValueError(f"Case not found: {case_id}")

    cur_ts = as_of(con)
    pl = dict(payload or {})
    new_status = _ACTION_TO_STATUS[act]
    old_status = row["status"]
    owner_role = str(pl.get("owner_role") or row["owner_role"])
    crew_id = row["assigned_crew_id"]
    next_step = str(pl.get("next_step") or row["next_step"])
    assert_safe_text(next_step)
    notes = str(pl.get("notes") or row["notes"] or "")

    if act == "assign":
        req_crew = pl.get("assigned_crew_id")
        if req_crew and req_crew != crew_id:
            _check_crew_available(con, str(req_crew), cur_ts)
            crew_id = str(req_crew)
    elif new_status == "closed":
        # Closing releases crew capacity slot
        crew_id = None

    con.execute(
        "UPDATE cases SET status = ?, owner_role = ?, assigned_crew_id = ?, next_step = ?, notes = ?, updated_at = ? "
        "WHERE case_id = ?",
        (new_status, owner_role, crew_id, next_step, notes, cur_ts, case_id),
    )
    con.execute(
        "INSERT INTO case_audit(case_id, ts, actor, action, from_status, to_status, payload_json) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (case_id, cur_ts, actor, act, old_status, new_status, json.dumps(pl, ensure_ascii=False)),
    )
    if row["wo_id"]:
        con.execute(
            "UPDATE work_orders SET status = ?, assigned_crew_id = ?, notes = ? WHERE wo_id = ?",
            (new_status if new_status != "acknowledged" else "assigned", crew_id, notes, row["wo_id"]),
        )
        con.execute(
            "INSERT INTO work_order_audit(wo_id, ts, from_status, to_status, assignee_role, resolution_code, notes) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (row["wo_id"], cur_ts, old_status, new_status, owner_role, pl.get("resolution_code"), notes),
        )

    _CASE_METRICS["transitions"] += 1
    con.commit()
    recompute_and_persist(con)
    return get_case(con, case_id)


def get_case(con: sqlite3.Connection, case_id: str) -> dict[str, Any]:
    r = con.execute(
        "SELECT case_id, dma_id, wo_id, status, owner_role, assigned_crew_id, next_step, "
        "priority_rank, confidence, review_required, notes, created_at, updated_at "
        "FROM cases WHERE case_id = ?",
        (case_id,),
    ).fetchone()
    if not r:
        raise ValueError(f"Case not found: {case_id}")
    return dict(r)


def list_cases(con: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = con.execute(
        "SELECT case_id, dma_id, wo_id, status, owner_role, assigned_crew_id, next_step, "
        "priority_rank, confidence, review_required, notes, created_at, updated_at "
        "FROM cases ORDER BY updated_at DESC, case_id ASC"
    ).fetchall()
    return [dict(r) for r in rows]


def get_case_audit(con: sqlite3.Connection, case_id: str) -> list[dict[str, Any]]:
    rows = con.execute(
        "SELECT audit_id, case_id, ts, actor, action, from_status, to_status, payload_json "
        "FROM case_audit WHERE case_id = ? ORDER BY audit_id ASC",
        (case_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def export_all_audit(con: sqlite3.Connection) -> dict[str, Any]:
    return {
        "cases": list_cases(con),
        "case_audit": [
            dict(r)
            for r in con.execute(
                "SELECT audit_id, case_id, ts, actor, action, from_status, to_status, payload_json "
                "FROM case_audit ORDER BY audit_id ASC"
            ).fetchall()
        ],
        "work_order_audit": [
            dict(r)
            for r in con.execute(
                "SELECT audit_id, wo_id, ts, from_status, to_status, assignee_role, resolution_code, notes "
                "FROM work_order_audit ORDER BY audit_id ASC"
            ).fetchall()
        ],
    }
``

## app/resilience.py

``python
"""Resilience, fault injection, DB snapshot fallback, and component health reporting."""

from __future__ import annotations

import json
import sqlite3
import time
from typing import Any

from app.contract import POLICY_VERSION, ROLES
from app.db import as_of, get_applied_scenarios, get_faults, get_meta
from app.fusion import get_cached_snapshot
from roles.impact import get_crew_capacity_snapshot


def read_materialized_queue(con: sqlite3.Connection, limit: int = 20) -> dict[str, Any]:
    """Read materialized queue from SQLite; fall back to flagged in-memory snapshot if DB faulted."""
    faults = get_faults(con) if con is not None else {"db": "down"}
    if faults.get("db") == "down":
        snap, snap_ts = get_cached_snapshot()
        if snap is None:
            return {
                "as_of": "unknown",
                "scenario": "degraded",
                "applied_scenarios": [],
                "policy_version": POLICY_VERSION,
                "slots_free": 0,
                "stale_snapshot": True,
                "snapshot_age_s": None,
                "degraded_reason": "db_unavailable_no_snapshot",
                "faults": faults,
                "items": [],
            }
        out = dict(snap)
        out["items"] = list(snap["items"])[:limit]
        out["stale_snapshot"] = True
        out["snapshot_age_s"] = round(max(0.0, time.time() - (snap_ts or time.time())), 2)
        out["degraded_reason"] = "db_fault_serving_cached_snapshot"
        out["faults"] = faults
        return out

    try:
        cur_as_of = as_of(con)
        applied = get_applied_scenarios(con)
        cap = get_crew_capacity_snapshot(con, cur_as_of)
        rows = con.execute(
            "SELECT payload_json FROM fusion_decisions ORDER BY rank ASC LIMIT ?",
            (limit,),
        ).fetchall()
        items = [json.loads(r["payload_json"]) for r in rows]
        return {
            "as_of": cur_as_of,
            "scenario": "+".join(applied) if applied else "baseline",
            "applied_scenarios": applied,
            "policy_version": POLICY_VERSION,
            "slots_free": cap["slots_free"],
            "stale_snapshot": False,
            "snapshot_age_s": 0.0,
            "degraded_reason": None,
            "faults": faults,
            "items": items,
        }
    except Exception as exc:
        snap, snap_ts = get_cached_snapshot()
        if snap is not None:
            out = dict(snap)
            out["items"] = list(snap["items"])[:limit]
            out["stale_snapshot"] = True
            out["snapshot_age_s"] = round(max(0.0, time.time() - (snap_ts or time.time())), 2)
            out["degraded_reason"] = f"db_error_fallback:{type(exc).__name__}"
            out["faults"] = faults
            return out
        raise


def build_health_report(con: sqlite3.Connection) -> dict[str, Any]:
    faults = get_faults(con) if con is not None else {"db": "down"}
    db_writable = faults.get("db") != "down"
    snap, _ = get_cached_snapshot()

    if not db_writable:
        role_states = {
            r: ("down" if (faults.get(r) == "down" or faults.get("model") == "down") else "up")
            for r in ROLES
        }
        items = snap.get("items", []) if snap else []
        degraded_dmas = sum(1 for it in items if it.get("freshness", {}).get("stale"))
        return {
            "status": "degraded",
            "db_writable": False,
            "ingest_last_run": snap.get("as_of") if snap else None,
            "roles": role_states,
            "fusion": "degraded",
            "as_of": snap.get("as_of", "2025-12-01T16:14:00Z") if snap else "2025-12-01T16:14:00Z",
            "scenario": snap.get("scenario", "degraded") if snap else "degraded",
            "applied_scenarios": snap.get("applied_scenarios", []) if snap else [],
            "policy_version": POLICY_VERSION,
            "degraded_dma_count": int(degraded_dmas),
            "faults": faults,
        }

    try:
        con.execute("SELECT 1").fetchone()
    except Exception:
        db_writable = False

    cur_as_of = as_of(con)
    applied = get_applied_scenarios(con)
    degraded_dmas = con.execute(
        "SELECT COUNT(*) AS cnt FROM pressure_status WHERE feed_status IN ('stale', 'offline')"
    ).fetchone()["cnt"]

    role_states = {
        r: ("down" if (faults.get(r) == "down" or faults.get("model") == "down") else "up")
        for r in ROLES
    }
    any_degraded = (not db_writable) or any(v == "down" for v in role_states.values()) or degraded_dmas > 0
    return {
        "status": "degraded" if any_degraded else "ok",
        "db_writable": db_writable,
        "ingest_last_run": get_meta(con, "last_ingest_ts"),
        "roles": role_states,
        "fusion": "degraded" if any(v == "down" for v in role_states.values()) else "up",
        "as_of": cur_as_of,
        "scenario": "+".join(applied) if applied else "baseline",
        "applied_scenarios": applied,
        "policy_version": POLICY_VERSION,
        "degraded_dma_count": int(degraded_dmas),
        "faults": faults,
    }
``

## app/safe_language.py

``python
"""Safe-wording & responsible-design guardrail for operator alerts, explanations, and UI copy.

Enforces Problem Statement Sections 3, 15, and work_orders.schema.json:
- Never assert theft/fraud verdicts, illegal-use proof, or autonomous billing/valve/dispatch actions.
- Require uncertainty hedging on operational assessments and recommendations.
"""

from __future__ import annotations

import logging
import re

_LOG = logging.getLogger("safe_language")

BANNED_PHRASE_RE = re.compile(
    r"(?i)\b("
    r"theft|stolen|fraud\s+proven|guilty|illegal\s+use|stealing\s+water|"
    r"shut\s+off|close\s+valve|cut\s+supply|adjust\s+billing|auto[-\s]?dispatch|"
    r"proven\s+leak|confirmed\s+illegal"
    r")\b"
)

HEDGE_RE = re.compile(
    r"(?i)\b("
    r"suspected|needs\s+verification|verify|verification|unusual\s+pattern|"
    r"review|uncertain|artifact|degraded|stale|offline|possible|elevated\s+risk"
    r")\b"
)


def check_safe_text(text: str, require_hedge: bool = True) -> list[str]:
    """Return list of wording policy violations; empty list means compliant."""
    violations: list[str] = []
    s = (text or "").strip()
    if not s:
        return ["empty explanation/alert text"]
    m_bad = BANNED_PHRASE_RE.search(s)
    if m_bad:
        violations.append(f"banned punitive/autonomous phrase: {m_bad.group(0)!r}")
    if require_hedge and not HEDGE_RE.search(s):
        violations.append("missing uncertainty/verification hedge (e.g. 'suspected', 'needs verification', 'unusual pattern')")
    return violations


def assert_safe_text(text: str, require_hedge: bool = True) -> str:
    """Assert compliance with responsible-design wording rules and return `text` (tests only)."""
    errs = check_safe_text(text, require_hedge=require_hedge)
    assert not errs, f"Unsafe wording ({'; '.join(errs)}): {text[:120]!r}"
    return text


def ensure_safe_text(
    text: str,
    fallback: str = "Unusual pattern — needs verification by the NRW analyst.",
    require_hedge: bool = True,
) -> str:
    """Non-raising runtime guard: logs warning and substitutes safe hedged fallback instead of 500."""
    errs = check_safe_text(text, require_hedge=require_hedge)
    if errs:
        _LOG.warning("unsafe_text_replaced reasons=%s", ";".join(errs))
        return fallback
    return text


def sanitize_work_order_type_label(wo_type: str) -> str:
    """Map work order enum values to safe human-facing labels (PS §15 / work_orders.schema.json)."""
    mapping = {
        "suspected_leak": "Suspected leak (field verification)",
        "meter_audit": "Meter audit review",
        "pressure_survey": "Pressure survey",
        "illegal_connection_review": "Unaccounted connection review (needs verification — not a finding)",
    }
    return mapping.get(wo_type, wo_type.replace("_", " "))
``
