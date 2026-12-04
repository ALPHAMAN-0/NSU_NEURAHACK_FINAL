"""Schema validation for the Data_Pack.

IMPORTANT CONTRACT (verified 2026-12-04): every one of the ten JSON schemas
describes a SINGLE ROW (`"type": "object"`, no `items` array) -- even for the
CSV-backed entities. So validation is applied per row, never per file.
"""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from jsonschema import Draft202012Validator

from .. import config

# Reason codes used by the reject log. One per failure mode so that each
# invalid_ingest.csv row produces a distinct, explainable rejection.
class Reason:
    REQUIRED_FIELD_MISSING = "REQUIRED_FIELD_MISSING"
    VALUE_NOT_NUMERIC = "VALUE_NOT_NUMERIC"
    VALUE_NEGATIVE = "VALUE_NEGATIVE"
    TIMESTAMP_INVALID = "TIMESTAMP_INVALID"
    DMA_UNKNOWN = "DMA_UNKNOWN"
    FLAG_NOT_IN_ENUM = "FLAG_NOT_IN_ENUM"
    ENUM_NOT_ALLOWED = "ENUM_NOT_ALLOWED"
    TYPE_MISMATCH = "TYPE_MISMATCH"
    SCHEMA_VIOLATION = "SCHEMA_VIOLATION"
    REFERENTIAL_VIOLATION = "REFERENTIAL_VIOLATION"
    NULL_TOKEN = "NULL_TOKEN"


@lru_cache(maxsize=None)
def _load_schema(name: str) -> dict:
    path = config.SCHEMAS_DIR / f"{name}.schema.json"
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


@lru_cache(maxsize=None)
def _validator(name: str) -> Draft202012Validator:
    return Draft202012Validator(_load_schema(name))


def available_schemas() -> list[str]:
    return sorted(
        p.name[: -len(".schema.json")]
        for p in config.SCHEMAS_DIR.glob("*.schema.json")
        if not p.name.startswith("._")
    )


def validate_row(schema_name: str, record: dict) -> tuple[bool, list[dict]]:
    """Validate ONE record against ONE schema.

    Returns (ok, errors). Each error carries a machine-readable reason code
    so the reject log is precise rather than a dump of a validator message.
    """
    validator = _validator(schema_name)
    errors: list[dict] = []

    # jsonschema's `format` is not asserted by default. We check date-time
    # ourselves so that "not-a-timestamp" is caught as TIMESTAMP_INVALID
    # rather than passing silently.
    for err in validator.iter_errors(record):
        errors.append(_classify(err))

    # Explicit date-time format check for every string field the schema
    # declares as format: date-time.
    for prop, spec in _load_schema(schema_name).get("properties", {}).items():
        if spec.get("format") != "date-time":
            continue
        value = record.get(prop)
        if value in (None, ""):
            continue
        from ..models import parse_ts

        try:
            parse_ts(value)
        except ValueError:
            errors.append(
                {
                    "reason_code": Reason.TIMESTAMP_INVALID,
                    "field": prop,
                    "detail": "not a valid ISO-8601 UTC timestamp",
                }
            )

    # De-duplicate on (reason_code, field).
    seen: set[tuple[str, str]] = set()
    unique: list[dict] = []
    for err in errors:
        key = (err["reason_code"], err.get("field", ""))
        if key not in seen:
            seen.add(key)
            unique.append(err)

    return (not unique), unique


def _classify(err) -> dict:
    """Map a jsonschema error onto our reason codes."""
    from jsonschema import ValidationError

    reason = Reason.SCHEMA_VIOLATION
    field = err.path[0] if err.path else ""
    detail = err.message

    if isinstance(err, ValidationError):
        validator = err.validator
        expected = err.validator_value
        if validator == "required":
            reason = Reason.REQUIRED_FIELD_MISSING
            field = str(expected)
            detail = "required field missing"
        elif validator == "type":
            reason = Reason.TYPE_MISMATCH
        elif validator == "enum":
            reason = Reason.FLAG_NOT_IN_ENUM
            if field == "data_quality_flags":
                reason = Reason.FLAG_NOT_IN_ENUM
            else:
                reason = Reason.ENUM_NOT_ALLOWED
        elif validator == "minimum":
            reason = Reason.VALUE_NEGATIVE
        elif validator == "format" and expected == "date-time":
            reason = Reason.TIMESTAMP_INVALID
        elif validator == "pattern":
            reason = Reason.SCHEMA_VIOLATION
        elif validator == "maxLength":
            reason = Reason.SCHEMA_VIOLATION

    return {"reason_code": reason, "field": str(field), "detail": detail}


def validate_metric_values(record: dict) -> list[dict]:
    """Extra numeric checks the JSON Schema cannot express well.

    The schema requires `minimum: 0` on the numeric fields, but it does not
    constrain `inflow_kl` to be non-null, and CSV parsing can turn a numeric
    column into the string "abc". Those are caught here with precise codes.
    """
    errors: list[dict] = []
    for field in ("metered_consumption_kl", "night_flow_kl_h", "inflow_kl"):
        if field not in record:
            continue
        raw = record[field]
        if raw is None or raw == "":
            continue
        if isinstance(raw, str):
            try:
                float(raw)
            except ValueError:
                errors.append(
                    {
                        "reason_code": Reason.VALUE_NOT_NUMERIC,
                        "field": field,
                        "detail": "value is not numeric",
                    }
                )
                continue
        value = float(raw)
        if value < 0:
            errors.append(
                {
                    "reason_code": Reason.VALUE_NEGATIVE,
                    "field": field,
                    "detail": "value must be >= 0",
                }
            )
    return errors
