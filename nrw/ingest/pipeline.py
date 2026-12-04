"""Ingest: file checks -> normalise N1-N9 -> validate V1-V4 -> write or reject (doc/03 s3-s7).

Each item gets the reason code of the first check it fails. A rejection writes one
`ingest_rejections` row (row number, reason code, field - never the value) and one
`ingest.reject` log line. Each file is one savepoint inside the caller's transaction.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import re
import sqlite3
import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from jsonschema import Draft202012Validator

from nrw.common import metrics
from nrw.common.clock import fmt_ts, parse_ts, wall_now
from nrw.common.logs import log_event
from nrw.ingest import entities as ent
from nrw.ingest.store import savepoint

REASON_CODES = ("file_invalid", "malformed_row", "not_a_number", "invalid_timestamp",
                "missing_required_field", "schema_violation", "unknown_dma_id", "unknown_wo_id",
                "conflicting_duplicate")
NUMBER_RE = re.compile(r"^-?\d+(\.\d+)?$")
LAT_FIELDS = {"lat", "centroid_lat"}
LON_FIELDS = {"lon", "centroid_lon"}
DEFAULT_OWNER = "control_room_coordinator"


class Reject(Exception):
    def __init__(self, reason: str, field_name: str | None = None):
        super().__init__(reason)
        self.reason = reason
        self.field = field_name


@dataclass
class BatchResult:
    batch_id: str
    entity: str
    file: str
    content_hash: str | None
    row_origin: str
    epoch: int | None
    source: str
    status: str = "complete"
    accepted: int = 0
    rejected: int = 0
    unchanged: int = 0
    rejections: list[dict[str, Any]] = field(default_factory=list)
    started_at: str = ""
    finished_at: str = ""
    dropped_tags: int = 0
    dropped_columns: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {"batch_id": self.batch_id, "epoch": self.epoch, "entity": self.entity, "file": self.file,
                "content_hash": self.content_hash, "row_origin": self.row_origin, "status": self.status,
                "accepted": self.accepted, "rejected": self.rejected, "unchanged": self.unchanged,
                "rejections": self.rejections}


# ----------------------------------------------------------------------------- helpers

def row_hash(values: dict[str, Any], properties: tuple[str, ...]) -> str:
    """Natural-key identity over schema fields only: numbers by value, flags as a set."""
    canon: dict[str, Any] = {}
    for name in properties:
        if name == ent.DROPPED_TAG:
            continue
        value = values.get(name)
        if isinstance(value, bool):
            canon[name] = value
        elif isinstance(value, (int, float)):
            canon[name] = float(value)
        elif isinstance(value, list):
            canon[name] = sorted(value)
        else:
            canon[name] = value
    return hashlib.sha256(json.dumps(canon, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def check_timestamp(value: Any, wall_bound) -> None:
    dt = parse_ts(value)  # raises ValueError
    if dt > wall_bound:
        raise ValueError("timestamp too far in the future")


def _first_schema_error(validator: Draft202012Validator, doc: dict) -> str | None:
    errors = sorted(validator.iter_errors(doc), key=lambda e: list(e.absolute_path))
    if not errors:
        return None
    err = errors[0]
    path = [str(p) for p in err.absolute_path]
    if not path and err.validator == "required":
        return None
    return ".".join(path) if path else (err.validator or "document")


def _dma_exists(conn: sqlite3.Connection, dma_id: str) -> bool:
    return conn.execute("SELECT 1 FROM dma WHERE dma_id = ?", (dma_id,)).fetchone() is not None


def _existing_hash(conn: sqlite3.Connection, table: str, key: tuple[str, ...], values: dict) -> str | None:
    where = " AND ".join(f"{k} = ?" for k in key)
    row = conn.execute(f"SELECT row_hash FROM {table} WHERE {where}", tuple(values[k] for k in key)).fetchone()
    return row["row_hash"] if row else None


# ----------------------------------------------------------------------------- normalise (N1-N9)

def normalise_csv_row(cells: list[str], header: list[str], info: ent.SchemaInfo, entity: ent.Entity,
                      row_origin: str, wall_bound, counters: dict) -> dict[str, Any]:
    # N1: cell count; trim; empty -> null
    if len(cells) != len(header):
        raise Reject("malformed_row")
    values: dict[str, Any] = {}
    for name, cell in zip(header, cells):
        cell = cell.strip()
        values[name] = None if cell == "" else cell
    # N3: the literal string "null" in assignee_role is missing (Q-05)
    if values.get("assignee_role") == "null":
        values["assignee_role"] = None
    # N2: a null in an optional, non-nullable field is removed; nulls skip N4-N6
    for name in list(values):
        if values[name] is None and name in info.properties and name not in info.required \
                and name not in info.nullable:
            del values[name]
    # N4: numbers are plain ASCII decimals; lat/lon in range
    for name in info.numeric:
        raw = values.get(name)
        if raw is None:
            continue
        if not NUMBER_RE.match(raw):
            raise Reject("not_a_number", name)
        number: float | int = float(raw) if "." in raw or name not in info.integer else int(raw)
        if name in LAT_FIELDS and not -90 <= float(number) <= 90:
            raise Reject("not_a_number", name)
        if name in LON_FIELDS and not -180 <= float(number) <= 180:
            raise Reject("not_a_number", name)
        values[name] = number
    # N5: data_quality_flags "a|b" -> ["a", "b"] (Q-01)
    for name in info.arrays:
        raw = values.get(name)
        if isinstance(raw, str):
            values[name] = [part.strip() for part in raw.split("|") if part.strip()]
    # N6: strict UTC timestamps, not beyond wall clock + 24 h
    for name in info.timestamps:
        raw = values.get(name)
        if raw is None:
            continue
        try:
            check_timestamp(raw, wall_bound)
        except ValueError:
            raise Reject("invalid_timestamp", name) from None
    # N7: drop ground_truth_tag (NO-08) and undeclared columns (count only)
    if ent.DROPPED_TAG in values:
        values.pop(ent.DROPPED_TAG)
        counters["dropped_tags"] += 1
    for name in list(values):
        if name not in info.properties and name not in ent.EXTENSION_COLUMNS:
            values.pop(name)
            counters["dropped_columns"] += 1
    # N8: row_origin from the source, never from the content; keep generator_version
    values["row_origin"] = row_origin
    # N9: intraday checks are not daily rows
    if entity.name == "dma_metrics" and values.get("ts"):
        values["is_intraday"] = 0 if values["ts"].endswith("T00:00:00Z") else 1
    return values


# ----------------------------------------------------------------------------- validate (V1-V3)

def validate_item(values: dict[str, Any], info: ent.SchemaInfo, validator: Draft202012Validator,
                  entity: ent.Entity, conn: sqlite3.Connection) -> None:
    for name in sorted(info.required):                                  # V1
        if values.get(name) is None:
            raise Reject("missing_required_field", name)
    doc = {k: v for k, v in values.items() if k in info.properties}
    bad = _first_schema_error(validator, doc)                           # V2
    if bad is not None:
        raise Reject("schema_violation", bad.split(".")[0])
    if entity.dma_field and not _dma_exists(conn, values[entity.dma_field]):  # V3
        raise Reject("unknown_dma_id", entity.dma_field)


# ----------------------------------------------------------------------------- writers

def _insert(conn: sqlite3.Connection, table: str, row: dict[str, Any]) -> None:
    cols = list(row)
    conn.execute(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
                 tuple(row[c] for c in cols))


def write_csv_item(conn, entity: ent.Entity, values: dict, rhash: str, batch_id: str, epoch: int) -> None:
    base = {"row_origin": values["row_origin"], "row_hash": rhash, "batch_id": batch_id}
    name = entity.name
    if name == "dma_master":
        _insert(conn, "dma", {**{k: values.get(k) for k in ("dma_id", "name", "zone_code", "centroid_lat",
                                                          "centroid_lon", "population_est", "pipe_km_est",
                                                          "parent_dma_id")}, **base})
    elif name == "dma_metrics":
        _insert(conn, "dma_metrics", {
            "dma_id": values["dma_id"], "ts": values["ts"],
            "metered_consumption_kl": values.get("metered_consumption_kl"),
            "night_flow_kl_h": values.get("night_flow_kl_h"), "inflow_kl": values.get("inflow_kl"),
            "data_quality_flags": json.dumps(values.get("data_quality_flags") or []),
            "generator_version": values.get("generator_version"), "is_intraday": values["is_intraday"], **base})
    elif name == "citizen_reports":
        _insert(conn, "citizen_reports", {**{k: values.get(k) for k in (
            "report_id", "ts", "channel", "text", "language", "landmark", "dma_id_hint", "lat", "lon",
            "duplicate_of")}, **base})
    elif name == "pressure_events":
        _insert(conn, "pressure_events", {**{k: values.get(k) for k in (
            "event_id", "dma_id", "ts_start", "ts_end", "severity", "pressure_kpa", "sensor_id",
            "feed_status")}, **base})
        # Baseline sensor row derived from the event (doc/03): status as supplied, no last_live_at.
        if values.get("sensor_id"):
            exists = conn.execute("SELECT 1 FROM sensor_feed_status WHERE sensor_id = ? AND effective_at = ?",
                                  (values["sensor_id"], values["ts_start"])).fetchone()
            if not exists:
                _insert(conn, "sensor_feed_status", {
                    "sensor_id": values["sensor_id"], "dma_id": values["dma_id"],
                    "feed_status": values.get("feed_status") or "live", "last_live_at": None,
                    "effective_at": values["ts_start"], "derived": 1, **base})
    elif name == "critical_sites":
        _insert(conn, "critical_sites", {**{k: values.get(k) for k in (
            "site_id", "name", "site_type", "dma_id", "lat", "lon")}, **base})
    elif name == "crews":
        _insert(conn, "crews", {**{k: values.get(k) for k in (
            "crew_id", "crew_name", "crew_type", "assignee_role", "shift", "shift_start", "shift_end",
            "status", "base_zone_code", "max_jobs_per_shift")}, **base})
    elif name == "landmark_gazetteer":
        _insert(conn, "landmark_gazetteer", {**{k: values.get(k) for k in (
            "landmark_id", "landmark", "aliases", "dma_id", "lat", "lon")}, **base})
    elif name == "work_orders":
        from nrw.cases.service import create_case_from_work_order
        create_case_from_work_order(conn, values, base, epoch)
    else:
        raise ValueError(f"no writer for {name}")


# ----------------------------------------------------------------------------- per-kind processing

def _record_reject(result: BatchResult, row_number: int, reason: str, field_name: str | None) -> None:
    result.rejected += 1
    result.rejections.append({"row_number": row_number, "reason_code": reason, "field": field_name})


def _process_csv(conn, entity, text, result: BatchResult, epoch, wall_bound):
    info = ent.schema_info(entity.schema_file)
    validator = Draft202012Validator(info.schema)
    reader = csv.reader(io.StringIO(text))
    try:
        header = [h.strip() for h in next(reader)]
    except StopIteration:
        raise Reject("file_invalid") from None
    missing = info.required - set(header)
    if missing or len(set(header)) != len(header):
        raise Reject("file_invalid", sorted(missing)[0] if missing else None)
    counters = {"dropped_tags": 0, "dropped_columns": 0}
    for index, cells in enumerate(reader, start=2):
        if not cells or all(c.strip() == "" for c in cells) and len(cells) <= 1:
            continue  # blank line
        try:
            values = normalise_csv_row(cells, header, info, entity, result.row_origin, wall_bound, counters)
            validate_item(values, info, validator, entity, conn)
            rhash = row_hash(values, info.properties)
            existing = _existing_hash(conn, entity.table, entity.key, values)          # V4
            if existing is not None:
                if existing == rhash:
                    result.unchanged += 1
                    continue
                raise Reject("conflicting_duplicate", entity.key[-1])
            write_csv_item(conn, entity, values, rhash, result.batch_id, epoch)
            result.accepted += 1
        except Reject as rej:
            _record_reject(result, index, rej.reason, rej.field)
    result.dropped_tags = counters["dropped_tags"]
    result.dropped_columns = counters["dropped_columns"]


def _check_doc_timestamps(doc: dict, info: ent.SchemaInfo, wall_bound) -> None:
    """Explicit date-time checks inside a JSON document (jsonschema does not enforce `format`)."""
    def visit(node: Any, spec: dict, path: str) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                sub = spec.get("properties", {}).get(key, {})
                if sub.get("format") == "date-time" and value is not None:
                    try:
                        check_timestamp(value, wall_bound)
                    except ValueError:
                        raise Reject("invalid_timestamp", f"{path}{key}") from None
                visit(value, sub, f"{path}{key}.")
        elif isinstance(node, list):
            for i, item in enumerate(node):
                visit(item, spec.get("items", {}), f"{path[:-1]}[{i}].")
    visit(doc, info.schema, "")


def _load_json_doc(text: str) -> dict:
    try:
        doc = json.loads(text)
    except json.JSONDecodeError:
        raise Reject("file_invalid") from None
    if not isinstance(doc, dict):
        raise Reject("file_invalid")
    return doc


def _validate_doc(doc: dict, entity: ent.Entity, wall_bound) -> ent.SchemaInfo:
    info = ent.schema_info(entity.schema_file)
    _check_doc_timestamps(doc, info, wall_bound)
    for name in sorted(info.required):
        if doc.get(name) is None:
            raise Reject("missing_required_field", name)
    bad = _first_schema_error(Draft202012Validator(info.schema), doc)
    if bad is not None:
        raise Reject("schema_violation", bad)
    return info


def _process_feed_status(conn, entity, text, result: BatchResult, epoch, wall_bound):
    doc = _load_json_doc(text)
    try:
        _validate_doc(doc, entity, wall_bound)
    except Reject as rej:   # a rejected document is one item; nothing from it is applied
        _record_reject(result, 1, rej.reason, rej.field)
        return
    stamps = [s["last_live_at"] for s in doc["sensors"] if s.get("last_live_at")]
    stamps += [o["ts"] for o in doc["dma_metric_overlay"]]
    effective_at = max(stamps) if stamps else None
    base = {"row_origin": result.row_origin, "batch_id": result.batch_id}
    row_number = 0

    def handle(table, key, values, props, writer_row, dma_id=None, field_prefix=""):
        nonlocal row_number
        row_number += 1
        try:
            if dma_id is not None and not _dma_exists(conn, dma_id):
                raise Reject("unknown_dma_id", f"{field_prefix}dma_id")
            rhash = row_hash(values, props)
            existing = _existing_hash(conn, table, key, values)
            if existing is not None:
                if existing == rhash:
                    result.unchanged += 1
                    return
                raise Reject("conflicting_duplicate", f"{field_prefix}{key[-1]}")
            _insert(conn, table, {**writer_row, **base, "row_hash": rhash})
            result.accepted += 1
        except Reject as rej:
            _record_reject(result, row_number, rej.reason, rej.field)

    if effective_at is not None:
        status_values = {"effective_at": effective_at, "global_ingest_status": doc["global_ingest_status"]}
        handle("ingest_status", ("effective_at",), status_values, ("effective_at", "global_ingest_status"),
               status_values, field_prefix="global_ingest_status.")
    for i, sensor in enumerate(doc["sensors"]):
        values = {"sensor_id": sensor["sensor_id"], "dma_id": sensor["dma_id"], "feed_status": sensor["feed_status"],
                  "last_live_at": sensor.get("last_live_at"), "effective_at": effective_at}
        handle("sensor_feed_status", ("sensor_id", "effective_at"), values,
               ("sensor_id", "dma_id", "feed_status", "last_live_at", "effective_at"),
               {**values, "derived": 0}, dma_id=sensor["dma_id"], field_prefix=f"sensors[{i}].")
    for i, overlay in enumerate(doc["dma_metric_overlay"]):
        values = {"dma_id": overlay["dma_id"], "effective_at": overlay["ts"],
                  "data_quality_flags": list(overlay["data_quality_flags"])}
        handle("metric_flag_overlays", ("dma_id", "effective_at"), values,
               ("dma_id", "effective_at", "data_quality_flags"),
               {**values, "data_quality_flags": json.dumps(values["data_quality_flags"])},
               dma_id=overlay["dma_id"], field_prefix=f"dma_metric_overlay[{i}].")


def _process_wo_update(conn, entity, text, result: BatchResult, epoch, wall_bound, file_name):
    from nrw.cases import audit
    from nrw.cases.service import apply_work_order_update
    doc = _load_json_doc(text)
    try:
        _validate_doc(doc, entity, wall_bound)
        case = conn.execute("SELECT case_id FROM cases WHERE wo_id = ?", (doc["wo_id"],)).fetchone()
        if case is None:
            raise Reject("unknown_wo_id", "wo_id")
    except Reject as rej:
        _record_reject(result, 1, rej.reason, rej.field)
        return
    key = f"{file_name}:{result.content_hash}:{doc['wo_id']}"
    if audit.idempotency_exists(conn, epoch, key):
        result.unchanged += 1
        log_event("cases", "audit.duplicate_suppressed", wo_id=doc["wo_id"], batch_id=result.batch_id)
        return
    apply_work_order_update(conn, doc, epoch=epoch, source=f"ingest:{file_name}", idempotency_key=key)
    result.accepted += 1


def _process_geojson(conn, entity, text, result: BatchResult, epoch):
    doc = _load_json_doc(text)
    features = doc.get("features")
    if doc.get("type") != "FeatureCollection" or not isinstance(features, list):
        raise Reject("file_invalid")
    for i, feature in enumerate(features, start=1):
        try:
            geom = (feature or {}).get("geometry") or {}
            props = (feature or {}).get("properties") or {}
            dma_id = props.get("dma_id")
            if not dma_id:
                raise Reject("missing_required_field", "properties.dma_id")
            if geom.get("type") != "Polygon" or not isinstance(geom.get("coordinates"), list):
                raise Reject("schema_violation", "geometry")
            for ring in geom["coordinates"]:
                for point in ring:
                    if (not isinstance(point, list) or len(point) < 2
                            or not all(isinstance(c, (int, float)) for c in point[:2])
                            or not -180 <= point[0] <= 180 or not -90 <= point[1] <= 90):
                        raise Reject("schema_violation", "geometry.coordinates")
            if not _dma_exists(conn, dma_id):
                raise Reject("unknown_dma_id", "properties.dma_id")
            values = {"dma_id": dma_id, "name": props.get("name"), "geometry": geom}
            rhash = row_hash(values, ("dma_id", "name", "geometry"))
            existing = _existing_hash(conn, "dma_boundaries", ("dma_id",), values)
            if existing is not None:
                if existing == rhash:
                    result.unchanged += 1
                    continue
                raise Reject("conflicting_duplicate", "dma_id")
            _insert(conn, "dma_boundaries", {"dma_id": dma_id, "name": props.get("name"),
                                             "geometry": json.dumps(geom), "row_origin": result.row_origin,
                                             "row_hash": rhash, "batch_id": result.batch_id})
            result.accepted += 1
        except Reject as rej:
            _record_reject(result, i, rej.reason, rej.field)


# ----------------------------------------------------------------------------- entry point

def ingest_bytes(conn: sqlite3.Connection, entity_name: str, data: bytes, file_name: str, *,
                 row_origin: str, epoch: int, source: str, max_bytes: int) -> BatchResult:
    """Ingest one file as one savepoint. Never raises for bad data; returns the batch result."""
    entity = ent.ENTITIES[entity_name]
    started = fmt_ts(wall_now())
    result = BatchResult(batch_id=f"BATCH-{uuid.uuid4().hex[:12]}", entity=entity_name, file=file_name,
                         content_hash=hashlib.sha256(data).hexdigest(), row_origin=row_origin, epoch=epoch,
                         source=source, started_at=started)
    wall_bound = wall_now() + timedelta(hours=24)
    try:
        if len(data) > max_bytes:
            raise Reject("file_invalid", "size")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise Reject("file_invalid", "encoding") from None
        with savepoint(conn, "file_ingest"):
            if entity.kind == "csv":
                _process_csv(conn, entity, text, result, epoch, wall_bound)
            elif entity.kind == "feed_status":
                _process_feed_status(conn, entity, text, result, epoch, wall_bound)
            elif entity.kind == "wo_update":
                _process_wo_update(conn, entity, text, result, epoch, wall_bound, file_name)
            elif entity.kind == "geojson":
                _process_geojson(conn, entity, text, result, epoch)
    except Reject as rej:
        result.status = "failed"
        result.accepted = result.unchanged = 0
        result.rejections = [{"row_number": 0, "reason_code": rej.reason, "field": rej.field}]
        result.rejected = 1
        log_event("ingest", "ingest.failed", logging.WARNING, batch_id=result.batch_id, entity=entity_name,
                  file=file_name, reason_code=rej.reason, field=rej.field)
    result.finished_at = fmt_ts(wall_now())
    write_batch_record(conn, result)
    _observe(result)
    return result


def write_batch_record(conn: sqlite3.Connection, result: BatchResult) -> None:
    conn.execute(
        "INSERT INTO ingest_batches (batch_id, epoch, source, entity, file_name, content_hash, row_origin, status,"
        " accepted, rejected, unchanged, started_at, finished_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (result.batch_id, result.epoch, result.source, result.entity, result.file, result.content_hash,
         result.row_origin, result.status, result.accepted, result.rejected, result.unchanged,
         result.started_at, result.finished_at))
    for rej in result.rejections:
        conn.execute("INSERT INTO ingest_rejections (batch_id, epoch, row_number, reason_code, field)"
                     " VALUES (?,?,?,?,?)",
                     (result.batch_id, result.epoch, rej["row_number"], rej["reason_code"], rej["field"]))


def _observe(result: BatchResult) -> None:
    for rej in result.rejections:
        if result.status != "failed":   # a whole-file refusal is logged once, as ingest.failed
            log_event("ingest", "ingest.reject", logging.WARNING, batch_id=result.batch_id, entity=result.entity,
                      file=result.file, row_number=rej["row_number"], reason_code=rej["reason_code"],
                      field=rej["field"])
        metrics.INGEST_REJECTIONS.labels(rej["reason_code"]).inc()
    metrics.INGEST_ROWS.labels(result.entity, "accepted").inc(result.accepted)
    metrics.INGEST_ROWS.labels(result.entity, "rejected").inc(result.rejected)
    metrics.INGEST_ROWS.labels(result.entity, "unchanged").inc(result.unchanged)
    log_event("ingest", "ingest.batch", batch_id=result.batch_id, entity=result.entity, file=result.file,
              row_origin=result.row_origin, status=result.status, accepted=result.accepted,
              rejected=result.rejected, unchanged=result.unchanged, dropped_ground_truth_tags=result.dropped_tags,
              dropped_columns=result.dropped_columns, epoch=result.epoch)
