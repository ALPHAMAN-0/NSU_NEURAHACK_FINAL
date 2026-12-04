"""Referential integrity.

Schema validation alone is NOT enough. Verified 2026-12-04: the row
`DMA-XXX-999` in samples/invalid_ingest.csv PASSES the `dma_master` pattern
regex `^DMA-[A-Z]{3}-[0-9]{3}$`, so only a check against the master list
catches it.
"""

from __future__ import annotations

from functools import lru_cache

from .. import storage


@lru_cache(maxsize=1)
def known_dma_ids() -> frozenset[str]:
    rows = storage.query("SELECT dma_id FROM dma_master")
    return frozenset(r["dma_id"] for r in rows)


@lru_cache(maxsize=1)
def known_work_order_ids() -> frozenset[str]:
    rows = storage.query("SELECT wo_id FROM work_orders")
    return frozenset(r["wo_id"] for r in rows)


@lru_cache(maxsize=1)
def known_sensor_ids() -> frozenset[str]:
    rows = storage.query("SELECT DISTINCT sensor_id FROM pressure_events")
    return frozenset(r["sensor_id"] for r in rows if r["sensor_id"])


def reset_caches() -> None:
    """Clear memoised id sets after the master data changes."""
    known_dma_ids.cache_clear()
    known_work_order_ids.cache_clear()
    known_sensor_ids.cache_clear()


def check_dma(dma_id: str | None) -> str | None:
    """Return a reason code if the DMA is missing or unknown."""
    if dma_id is None or str(dma_id).strip() == "":
        return "REQUIRED_FIELD_MISSING"
    if str(dma_id).strip() not in known_dma_ids():
        return "DMA_UNKNOWN"
    return None


def check_work_order(wo_id: str | None) -> str | None:
    if wo_id is None or str(wo_id).strip() == "":
        return "REQUIRED_FIELD_MISSING"
    if str(wo_id).strip() not in known_work_order_ids():
        return "WORK_ORDER_UNKNOWN"
    return None


def check_sensor(sensor_id: str | None) -> str | None:
    if sensor_id is None or str(sensor_id).strip() == "":
        return None  # sensor_id is optional in the schema
    if str(sensor_id).strip() not in known_sensor_ids():
        return "SENSOR_UNKNOWN"
    return None
