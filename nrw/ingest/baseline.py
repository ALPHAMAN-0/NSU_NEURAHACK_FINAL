"""Baseline load and `reset-baseline` (doc/03 s11, ADR 0015).

One transaction: clear the state tables, load the 8 DAT-01 files in dependency order, then the
boundaries, then the generated history (one case per work order is created as it is read).
The epoch row is committed last, so an epoch exists only if its baseline is complete. If any
file fails, everything rolls back and the old epoch stays current; the failed batch records
are then written on their own.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from nrw.common.clock import fmt_ts, wall_now
from nrw.common.config import get_settings
from nrw.common.logs import log_event
from nrw.ingest import pipeline
from nrw.ingest.entities import origin_for
from nrw.ingest.store import Store, clear_state, current_epoch

BASELINE_FILES: tuple[tuple[str, str], ...] = (
    ("dma_master", "samples/dma_master.csv"),
    ("landmark_gazetteer", "samples/landmark_gazetteer.csv"),
    ("critical_sites", "samples/critical_sites.csv"),
    ("crews", "samples/crews.csv"),
    ("pressure_events", "samples/pressure_events.csv"),
    ("dma_metrics", "samples/dma_metrics.csv"),
    ("citizen_reports", "samples/citizen_reports.csv"),
    ("work_orders", "samples/work_orders.csv"),
    ("dma_boundaries", "samples/dma_boundaries.geojson"),
)
GENERATED_HISTORY = "dma_metrics_history.csv"


class BaselineFailed(Exception):
    def __init__(self, batches: list[pipeline.BatchResult]):
        super().__init__("baseline load failed")
        self.batches = batches


def baseline_sources() -> list[tuple[str, Path]]:
    settings = get_settings()
    files = [(entity, settings.data_pack_dir / rel) for entity, rel in BASELINE_FILES]
    files.append(("dma_metrics", settings.generated_dir / GENERATED_HISTORY))
    return files


def load_baseline(store: Store, trigger: str, actor: str | None = None) -> dict[str, Any]:
    settings = get_settings()
    batches: list[pipeline.BatchResult] = []
    try:
        with store.write() as conn:
            epoch = (current_epoch(conn) or 0) + 1
            clear_state(conn)
            for entity, path in baseline_sources():
                result = pipeline.ingest_bytes(conn, entity, path.read_bytes(), path.name,
                                               row_origin=origin_for(path), epoch=epoch,
                                               source=f"baseline:{trigger}", max_bytes=10 * settings.max_upload_bytes)
                batches.append(result)
                if result.status == "failed":
                    raise BaselineFailed(batches)
            conn.execute("INSERT INTO epochs (epoch, started_at, trigger, actor) VALUES (?, ?, ?, ?)",
                         (epoch, fmt_ts(wall_now()), trigger, actor))
    except BaselineFailed:
        with store.write() as conn:
            for result in batches:
                result.status = "failed"
                pipeline.write_batch_record(conn, result)
        log_event("ingest", "replay.failed", logging.WARNING, replay="baseline", trigger=trigger,
                  failed_file=batches[-1].file if batches else None)
        raise
    log_event("ingest", "baseline.reset", epoch=epoch, trigger=trigger,
              accepted=sum(b.accepted for b in batches), rejected=sum(b.rejected for b in batches))
    return {"epoch": epoch, "batches": [b.as_dict() for b in batches]}
