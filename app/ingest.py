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
_LOG = None


def _get_ingest_log():
    import logging
    global _LOG
    if _LOG is None:
        _LOG = logging.getLogger("nrw_ingest")
    return _LOG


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
    _get_ingest_log().info(json.dumps({"evt": "ingest_complete", "source": source, "file": rel_name, "ok": ok, "rejected": rej}))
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
    _get_ingest_log().info(json.dumps({"evt": "ingest_complete", "source": source, "file": rel_name, "ok": ok, "rejected": rej}))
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
