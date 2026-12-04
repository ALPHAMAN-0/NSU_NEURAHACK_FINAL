"""Load the Data_Pack into SQLite.

Order matters: the master list is loaded first so that every later file can be
checked against it (referential integrity).
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from .. import config, storage
from ..models import iso, parse_ts
from . import quirks, referential
from .schema import Reason, validate_metric_values, validate_row


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _platform_now():
    return parse_ts(config.PLATFORM_NOW)


def _reject(
    source_file: str,
    row_number: int,
    entity: str,
    reason_code: str,
    field: str = "",
    detail: str = "",
) -> None:
    storage.log_reject(
        source_file=source_file,
        row_number=row_number,
        entity=entity,
        reason_code=reason_code,
        field=field,
        detail=detail,
        ts=iso(_platform_now()),
    )


# --------------------------------------------------------------------------
# Master
# --------------------------------------------------------------------------


def load_dma_master() -> int:
    rows = _read_csv(config.SAMPLES_DIR / "dma_master.csv")
    records = []
    for i, row in enumerate(rows, start=2):
        record = {
            "dma_id": (row.get("dma_id") or "").strip(),
            "name": row.get("name"),
            "zone_code": row.get("zone_code"),
            "centroid_lat": float(row["centroid_lat"]) if row.get("centroid_lat") else None,
            "centroid_lon": float(row["centroid_lon"]) if row.get("centroid_lon") else None,
            "population_est": int(row["population_est"]) if row.get("population_est") else None,
            "pipe_km_est": float(row["pipe_km_est"]) if row.get("pipe_km_est") else None,
            "parent_dma_id": quirks.normalise_null_token(row.get("parent_dma_id")),
            "source": "starter_pack",
        }
        ok, errors = validate_row("dma_master", record)
        if not ok:
            for err in errors:
                _reject("dma_master.csv", i, "dma_master", err["reason_code"], err["field"], err["detail"])
            continue
        records.append(record)
    storage.insert_many("dma_master", records)
    referential.reset_caches()
    return len(records)


# --------------------------------------------------------------------------
# Metrics
# --------------------------------------------------------------------------


def load_dma_metrics(source_file: str = "dma_metrics.csv", source: str = "starter_pack") -> int:
    path = config.SAMPLES_DIR / "dma_metrics.csv"
    if source_file != "dma_metrics.csv":
        path = config.SCENARIOS_DIR / source_file
    rows = _read_csv(path)
    records = []
    for i, row in enumerate(rows, start=2):
        flags = quirks.split_flags(row.get("data_quality_flags"))
        ts_value, ts_error = quirks.parse_optional_ts(row.get("ts"))
        record: dict[str, Any] = {
            "dma_id": (row.get("dma_id") or "").strip(),
            "ts": ts_value,
            "metered_consumption_kl": None,
            "night_flow_kl_h": None,
            "inflow_kl": None,
            "data_quality_flags": quirks.flags_to_csv(flags),
            "ground_truth_tag": quirks.empty_to_none(row.get("ground_truth_tag")),
            "source": source,
        }
        for field in ("metered_consumption_kl", "night_flow_kl_h", "inflow_kl"):
            value, error = quirks.to_number(row.get(field))
            record[field] = value
            if error:
                _reject(source_file, i, "dma_metrics", error, field, "value is not numeric")
                break
        else:
            bad = quirks.unknown_flags(flags)
            if bad:
                _reject(
                    source_file, i, "dma_metrics", Reason.FLAG_NOT_IN_ENUM,
                    "data_quality_flags", f"unknown token(s): {','.join(bad)}",
                )
                continue
            if ts_error:
                _reject(source_file, i, "dma_metrics", ts_error, "ts", "not a valid ISO-8601 UTC timestamp")
                continue
            if record["ts"] is None:
                _reject(source_file, i, "dma_metrics", Reason.REQUIRED_FIELD_MISSING, "ts", "timestamp missing")
                continue
            dma_error = referential.check_dma(record["dma_id"])
            if dma_error:
                _reject(source_file, i, "dma_metrics", dma_error, "dma_id", f"unknown or missing dma_id: {record['dma_id']!r}")
                continue
            negative = [e for e in validate_metric_values(record) if e["reason_code"] == Reason.VALUE_NEGATIVE]
            if negative:
                for err in negative:
                    _reject(source_file, i, "dma_metrics", err["reason_code"], err["field"], err["detail"])
                continue
            # The schema declares `data_quality_flags` as an ARRAY ("split on |
            # to build this array on ingest"). We validate against the array
            # form but persist the pipe-joined string, because the SQLite
            # column is TEXT.
            schema_record = dict(record)
            schema_record["data_quality_flags"] = flags
            ok, errors = validate_row("dma_metrics", schema_record)
            if not ok:
                for err in errors:
                    _reject(source_file, i, "dma_metrics", err["reason_code"], err["field"], err["detail"])
                continue
            records.append(record)
    return storage.insert_many("dma_metrics", records)


# --------------------------------------------------------------------------
# Citizen reports
# --------------------------------------------------------------------------


def load_citizen_reports(
    source_file: str = "citizen_reports.csv",
    source: str = "starter_pack",
    base_dir: Path | None = None,
) -> int:
    path = (base_dir or config.SAMPLES_DIR) / source_file
    rows = _read_csv(path)
    records = []
    for i, row in enumerate(rows, start=2):
        ts_value, ts_error = quirks.parse_optional_ts(row.get("ts"))
        record: dict[str, Any] = {
            "report_id": (row.get("report_id") or "").strip(),
            "ts": ts_value,
            "channel": row.get("channel"),
            "text": row.get("text"),
            "language": row.get("language"),
            "landmark": quirks.empty_to_none(row.get("landmark")),
            "dma_id_hint": quirks.empty_to_none(row.get("dma_id_hint")),
            "lat": float(row["lat"]) if row.get("lat") else None,
            "lon": float(row["lon"]) if row.get("lon") else None,
            "duplicate_of": quirks.empty_to_none(row.get("duplicate_of")),
            "source": source,
        }
        if ts_error or record["ts"] is None:
            _reject(source_file, i, "citizen_reports", ts_error or Reason.REQUIRED_FIELD_MISSING, "ts", "invalid timestamp")
            continue
        ok, errors = validate_row("citizen_reports", record)
        if not ok:
            for err in errors:
                _reject(source_file, i, "citizen_reports", err["reason_code"], err["field"], err["detail"])
            continue
        records.append(record)
    return storage.insert_many("citizen_reports", records)


# --------------------------------------------------------------------------
# Work orders
# --------------------------------------------------------------------------


def load_work_orders() -> int:
    rows = _read_csv(config.SAMPLES_DIR / "work_orders.csv")
    records = []
    for i, row in enumerate(rows, start=2):
        opened, opened_error = quirks.parse_optional_ts(row.get("opened_at"))
        sla, sla_error = quirks.to_number(row.get("sla_hours_remaining"))
        record: dict[str, Any] = {
            "wo_id": (row.get("wo_id") or "").strip(),
            "dma_id": (row.get("dma_id") or "").strip(),
            "opened_at": opened,
            "type": row.get("type"),
            "status": row.get("status"),
            "priority_hint": row.get("priority_hint"),
            "sla_hours_remaining": sla,
            # Q-05: the literal string "null" means missing, not a role.
            "assignee_role": quirks.normalise_null_token(row.get("assignee_role")),
            # The CSV has no closed_at / resolution_code / notes columns even
            # though the schema declares them; default to None.
            "closed_at": None,
            "resolution_code": None,
            "notes": None,
            "source": "starter_pack",
        }
        if opened_error or record["opened_at"] is None:
            _reject("work_orders.csv", i, "work_orders", opened_error or Reason.REQUIRED_FIELD_MISSING, "opened_at", "invalid timestamp")
            continue
        if sla_error:
            _reject("work_orders.csv", i, "work_orders", sla_error, "sla_hours_remaining", "value is not numeric")
            continue
        dma_error = referential.check_dma(record["dma_id"])
        if dma_error:
            _reject("work_orders.csv", i, "work_orders", dma_error, "dma_id", f"unknown dma_id: {record['dma_id']!r}")
            continue
        ok, errors = validate_row("work_orders", record)
        if not ok:
            for err in errors:
                _reject("work_orders.csv", i, "work_orders", err["reason_code"], err["field"], err["detail"])
            continue
        records.append(record)
    storage.insert_many("work_orders", records)
    referential.reset_caches()
    return len(records)


# --------------------------------------------------------------------------
# Remaining reference tables
# --------------------------------------------------------------------------


def load_pressure_events() -> int:
    rows = _read_csv(config.SAMPLES_DIR / "pressure_events.csv")
    records = []
    for i, row in enumerate(rows, start=2):
        ts_start, err1 = quirks.parse_optional_ts(row.get("ts_start"))
        ts_end, err2 = quirks.parse_optional_ts(row.get("ts_end"))
        pressure, perr = quirks.to_number(row.get("pressure_kpa"))
        record = {
            "event_id": (row.get("event_id") or "").strip(),
            "dma_id": (row.get("dma_id") or "").strip(),
            "ts_start": ts_start,
            "ts_end": ts_end,
            "severity": row.get("severity"),
            "pressure_kpa": pressure,
            "sensor_id": quirks.empty_to_none(row.get("sensor_id")),
            "feed_status": row.get("feed_status"),
            "source": "starter_pack",
        }
        if err1 or err2 or perr:
            _reject("pressure_events.csv", i, "pressure_events", err1 or err2 or perr, "ts_start", "invalid value")
            continue
        dma_error = referential.check_dma(record["dma_id"])
        if dma_error:
            _reject("pressure_events.csv", i, "pressure_events", dma_error, "dma_id", "unknown dma_id")
            continue
        ok, errors = validate_row("pressure_events", record)
        if not ok:
            for err in errors:
                _reject("pressure_events.csv", i, "pressure_events", err["reason_code"], err["field"], err["detail"])
            continue
        records.append(record)
    return storage.insert_many("pressure_events", records)


def load_critical_sites() -> int:
    rows = _read_csv(config.SAMPLES_DIR / "critical_sites.csv")
    records = []
    for i, row in enumerate(rows, start=2):
        record = {
            "site_id": (row.get("site_id") or "").strip(),
            "name": row.get("name"),
            "site_type": row.get("site_type"),
            "dma_id": (row.get("dma_id") or "").strip(),
            "lat": float(row["lat"]) if row.get("lat") else None,
            "lon": float(row["lon"]) if row.get("lon") else None,
            "source": "starter_pack",
        }
        dma_error = referential.check_dma(record["dma_id"])
        if dma_error:
            _reject("critical_sites.csv", i, "critical_sites", dma_error, "dma_id", "unknown dma_id")
            continue
        ok, errors = validate_row("critical_sites", record)
        if not ok:
            for err in errors:
                _reject("critical_sites.csv", i, "critical_sites", err["reason_code"], err["field"], err["detail"])
            continue
        records.append(record)
    return storage.insert_many("critical_sites", records)


def load_crews() -> int:
    rows = _read_csv(config.SAMPLES_DIR / "crews.csv")
    records = []
    for i, row in enumerate(rows, start=2):
        shift_start, e1 = quirks.parse_optional_ts(row.get("shift_start"))
        shift_end, e2 = quirks.parse_optional_ts(row.get("shift_end"))
        max_jobs, e3 = quirks.to_number(row.get("max_jobs_per_shift"))
        record = {
            "crew_id": (row.get("crew_id") or "").strip(),
            "crew_name": row.get("crew_name"),
            "crew_type": row.get("crew_type"),
            "assignee_role": quirks.normalise_null_token(row.get("assignee_role")),
            "shift": row.get("shift"),
            "shift_start": shift_start,
            "shift_end": shift_end,
            "status": row.get("status"),
            "base_zone_code": quirks.empty_to_none(row.get("base_zone_code")),
            "max_jobs_per_shift": int(max_jobs) if max_jobs is not None else None,
            "source": "starter_pack",
        }
        if e1 or e2 or e3:
            _reject("crews.csv", i, "crews", e1 or e2 or e3, "shift_start", "invalid value")
            continue
        ok, errors = validate_row("crews", record)
        if not ok:
            for err in errors:
                _reject("crews.csv", i, "crews", err["reason_code"], err["field"], err["detail"])
            continue
        records.append(record)
    return storage.insert_many("crews", records)


def load_landmark_gazetteer() -> int:
    rows = _read_csv(config.SAMPLES_DIR / "landmark_gazetteer.csv")
    records = []
    for i, row in enumerate(rows, start=2):
        record = {
            "landmark_id": (row.get("landmark_id") or "").strip(),
            "landmark": row.get("landmark"),
            "aliases": row.get("aliases"),
            "dma_id": (row.get("dma_id") or "").strip(),
            "lat": float(row["lat"]) if row.get("lat") else None,
            "lon": float(row["lon"]) if row.get("lon") else None,
            "source": "starter_pack",
        }
        dma_error = referential.check_dma(record["dma_id"])
        if dma_error:
            _reject("landmark_gazetteer.csv", i, "landmark_gazetteer", dma_error, "dma_id", "unknown dma_id")
            continue
        ok, errors = validate_row("landmark_gazetteer", record)
        if not ok:
            for err in errors:
                _reject("landmark_gazetteer.csv", i, "landmark_gazetteer", err["reason_code"], err["field"], err["detail"])
            continue
        records.append(record)
    return storage.insert_many("landmark_gazetteer", records)


def load_boundaries() -> int:
    path = config.SAMPLES_DIR / "dma_boundaries.geojson"
    with path.open(encoding="utf-8") as fh:
        geo = json.load(fh)
    records = []
    for feature in geo.get("features", []):
        props = feature.get("properties", {})
        records.append(
            {
                "dma_id": props.get("dma_id"),
                "name": props.get("name"),
                "geojson": json.dumps(feature.get("geometry"), ensure_ascii=False),
                "source": "starter_pack",
            }
        )
    return storage.insert_many("dma_boundaries", records)


# --------------------------------------------------------------------------
# Top level
# --------------------------------------------------------------------------


def load_all(extend_history: bool = True) -> dict[str, int]:
    """Load every baseline file from samples/ (DAT-01) plus the map (DAT-02).

    When ``extend_history`` is true the deterministic generator then extends
    the metric series so every DMA has enough history for the temporal role
    (DAT-06/DAT-07). The starter rows are never modified -- generated rows
    are tagged ``source = "generated_baseline"`` and occupy dates the
    starter pack does not cover.
    """
    counts = {
        "dma_master": load_dma_master(),
        "dma_metrics": load_dma_metrics(),
        "citizen_reports": load_citizen_reports(),
        "work_orders": load_work_orders(),
        "pressure_events": load_pressure_events(),
        "critical_sites": load_critical_sites(),
        "crews": load_crews(),
        "landmark_gazetteer": load_landmark_gazetteer(),
        "dma_boundaries": load_boundaries(),
    }
    if extend_history:
        counts.update(load_extended_history())
    referential.reset_caches()
    return counts


def load_extended_history() -> dict[str, int]:
    """Generate and insert the extended baseline history (DAT-06/DAT-07)."""
    from . import generator

    starter_metrics = storage.query(
        "SELECT * FROM dma_metrics WHERE source = 'starter_pack'"
    )
    starter_reports = storage.query(
        "SELECT * FROM citizen_reports WHERE source = 'starter_pack'"
    )
    if not starter_metrics:
        return {"generated_metrics": 0, "generated_reports": 0}

    generated = generator.generate_history(starter_metrics, starter_reports)

    metrics_inserted = storage.insert_many("dma_metrics", generated["metrics"])

    # Reports use `report_id` as the primary key, so only the ones we
    # synthesised are inserted (the starter ones are already present).
    new_reports = [
        r for r in generated["reports"] if r.get("source") == "generated_baseline"
    ]
    reports_inserted = storage.insert_many("citizen_reports", new_reports)

    return {
        "generated_metrics": metrics_inserted,
        "generated_reports": reports_inserted,
    }


def run_invalid_ingest_test() -> dict:
    """DAT-03: run samples/invalid_ingest.csv SEPARATELY.

    Every row must be rejected and logged. The file is deliberately not part
    of the normal baseline load.
    """
    from .schema import Reason as R

    path = config.SAMPLES_DIR / "invalid_ingest.csv"
    rows = _read_csv(path)
    rejected: list[dict] = []

    for i, row in enumerate(rows, start=2):
        flags = quirks.split_flags(row.get("data_quality_flags"))
        ts_value, ts_error = quirks.parse_optional_ts(row.get("ts"))
        record: dict[str, Any] = {
            "dma_id": (row.get("dma_id") or "").strip(),
            "ts": ts_value,
            "metered_consumption_kl": None,
            "night_flow_kl_h": None,
            "inflow_kl": None,
            "data_quality_flags": quirks.flags_to_csv(flags),
            "ground_truth_tag": None,
            "source": "invalid_ingest_test",
        }

        reasons: list[dict] = []
        for field in ("metered_consumption_kl", "night_flow_kl_h", "inflow_kl"):
            value, error = quirks.to_number(row.get(field))
            record[field] = value
            if error:
                reasons.append({"reason_code": error, "field": field, "detail": "value is not numeric"})

        if not reasons:
            bad = quirks.unknown_flags(flags)
            if bad:
                reasons.append({
                    "reason_code": R.FLAG_NOT_IN_ENUM,
                    "field": "data_quality_flags",
                    "detail": f"unknown token(s): {','.join(bad)}",
                })

        if not reasons and ts_error:
            reasons.append({"reason_code": ts_error, "field": "ts", "detail": "not a valid ISO-8601 UTC timestamp"})

        if not reasons and record["ts"] is None:
            reasons.append({"reason_code": R.REQUIRED_FIELD_MISSING, "field": "ts", "detail": "timestamp missing"})

        if not reasons:
            dma_error = referential.check_dma(record["dma_id"])
            if dma_error:
                reasons.append({
                    "reason_code": dma_error,
                    "field": "dma_id",
                    "detail": f"dma_id {record['dma_id']!r} is absent from dma_master.csv",
                })

        if not reasons:
            reasons.extend(validate_metric_values(record))

        if not reasons:
            # Validate against the schema's array form of data_quality_flags.
            schema_record = dict(record)
            schema_record["data_quality_flags"] = flags
            ok, errors = validate_row("dma_metrics", schema_record)
            if not ok:
                reasons.extend(errors)

        if reasons:
            # One rejection per row, using the most specific reason found.
            reason = reasons[0]
            _reject(
                "invalid_ingest.csv", i, "dma_metrics",
                reason["reason_code"], reason["field"], reason["detail"],
            )
            rejected.append({
                "row_number": i,
                "reason_code": reason["reason_code"],
                "field": reason["field"],
                "detail": reason["detail"],
            })
        else:
            rejected.append({
                "row_number": i,
                "reason_code": "NOT_REJECTED",
                "field": "",
                "detail": "row was accepted (this is a failure)",
            })

    return {
        "rows": len(rows),
        "rejected": sum(1 for r in rejected if r["reason_code"] != "NOT_REJECTED"),
        "detail": rejected,
    }


if __name__ == "__main__":
    """Load the baseline. This is the entrypoint the container uses.

    Run:  python -m app.ingest.loader
    """
    import json
    import sys

    counts = load_all(extend_history=True)
    print(json.dumps(counts, indent=2, sort_keys=True))
    print(
        f"\nloaded {counts.get('dma_master', 0)} DMAs and "
        f"{counts.get('dma_metrics', 0)} metric rows into {config.DB_PATH}"
    )
    sys.exit(0)
