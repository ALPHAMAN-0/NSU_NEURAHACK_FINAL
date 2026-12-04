"""The ingestible entities: schema file, kind, target table, natural key (doc/03 sections 1-2)."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from nrw.common.config import get_settings


@dataclass(frozen=True)
class Entity:
    name: str
    kind: str                     # csv | feed_status | wo_update | geojson
    schema_file: str | None
    table: str
    key: tuple[str, ...]
    dma_field: str | None = None  # referential check against `dma` (V3)


ENTITIES: dict[str, Entity] = {e.name: e for e in [
    Entity("dma_master", "csv", "dma_master.schema.json", "dma", ("dma_id",)),
    Entity("landmark_gazetteer", "csv", "landmark_gazetteer.schema.json", "landmark_gazetteer", ("landmark_id",), "dma_id"),
    Entity("critical_sites", "csv", "critical_sites.schema.json", "critical_sites", ("site_id",), "dma_id"),
    Entity("crews", "csv", "crews.schema.json", "crews", ("crew_id",)),
    Entity("pressure_events", "csv", "pressure_events.schema.json", "pressure_events", ("event_id",), "dma_id"),
    Entity("dma_metrics", "csv", "dma_metrics.schema.json", "dma_metrics", ("dma_id", "ts"), "dma_id"),
    Entity("citizen_reports", "csv", "citizen_reports.schema.json", "citizen_reports", ("report_id",)),
    Entity("work_orders", "csv", "work_orders.schema.json", "cases", ("wo_id",), "dma_id"),
    Entity("dma_boundaries", "geojson", None, "dma_boundaries", ("dma_id",), "dma_id"),
    Entity("pressure_feed_status", "feed_status", "pressure_feed_status.schema.json", "sensor_feed_status", ("sensor_id", "effective_at")),
    Entity("work_order_update", "wo_update", "work_order_update.schema.json", "cases", ("wo_id",)),
]}

# Extension columns kept besides the schema fields (ADR 0010). Anything else undeclared is dropped.
EXTENSION_COLUMNS = frozenset({"row_origin", "generator_version"})
DROPPED_TAG = "ground_truth_tag"  # NO-08: dropped at ingest (ADR 0011)


@dataclass(frozen=True)
class SchemaInfo:
    schema: dict
    properties: tuple[str, ...]
    required: frozenset[str]
    numeric: frozenset[str]
    integer: frozenset[str]
    nullable: frozenset[str]
    timestamps: frozenset[str]
    arrays: frozenset[str] = field(default_factory=frozenset)


def _types(spec: dict) -> set[str]:
    t = spec.get("type")
    if t is None:
        return set()
    return set(t) if isinstance(t, list) else {t}


@lru_cache(maxsize=None)
def schema_info(schema_file: str) -> SchemaInfo:
    path: Path = get_settings().data_pack_dir / "schemas" / schema_file
    schema = json.loads(path.read_text(encoding="utf-8"))
    props = schema.get("properties", {})
    numeric, integer, nullable, timestamps, arrays = set(), set(), set(), set(), set()
    for name, spec in props.items():
        types = _types(spec)
        if types & {"number", "integer"}:
            numeric.add(name)
        if "integer" in types:
            integer.add(name)
        if "null" in types:
            nullable.add(name)
        if spec.get("format") == "date-time":
            timestamps.add(name)
        if "array" in types:
            arrays.add(name)
    return SchemaInfo(schema=schema, properties=tuple(props), required=frozenset(schema.get("required", [])),
                      numeric=frozenset(numeric), integer=frozenset(integer), nullable=frozenset(nullable),
                      timestamps=frozenset(timestamps), arrays=frozenset(arrays))


def origin_for(path: Path) -> str:
    """row_origin from the file's source folder, never from its content (ADR 0010)."""
    settings = get_settings()
    resolved = path.resolve()
    try:
        rel = resolved.relative_to(settings.data_pack_dir.resolve())
        parts = rel.parts
        if parts and parts[0] == "samples":
            return "starter"
        if len(parts) >= 2 and parts[0] == "scenarios" and parts[1].startswith("scenario_"):
            return "scenario_" + parts[1].split("_")[1]
    except ValueError:
        pass
    try:
        rel = resolved.relative_to(settings.generated_dir.resolve())
        return "generated_restore" if rel.parts and rel.parts[0] == "scenario_c_restore" else "generated"
    except ValueError:
        return "upload"
