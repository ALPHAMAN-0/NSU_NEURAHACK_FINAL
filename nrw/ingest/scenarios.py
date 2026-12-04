"""Scenario replays a-e and c-restore (doc/08 s3.5, doc/09, SCN-01).

The files of one scenario are read in a fixed order through the normal ingest path, in one
transaction: either the whole scenario is applied, or nothing is and the failing file is
reported. Replaying twice changes nothing (every item `unchanged`), so B and C can be stacked on
one baseline in either order (EVT-06). `{scenario_id}` is a closed list: no path is built from it.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from nrw.common.config import get_settings
from nrw.common.logs import log_event
from nrw.ingest import pipeline
from nrw.ingest.entities import origin_for
from nrw.ingest.store import Store, current_epoch

# (entity, root, relative path). Root "dp" = the read-only Data_Pack mount, "gen" = data/generated.
SCENARIOS: dict[str, tuple[tuple[str, str, str], ...]] = {
    "a": (("dma_metrics", "dp", "scenarios/scenario_a_billing_spike/dma_metrics_overlay.csv"),),
    "b": (("citizen_reports", "dp", "scenarios/scenario_b_report_flood/citizen_reports_burst.csv"),
          ("dma_metrics", "dp", "scenarios/scenario_b_report_flood/dma_metrics_overlay.csv")),
    "c": (("pressure_feed_status", "dp", "scenarios/scenario_c_stale_pressure/pressure_feed_status.json"),),
    "d": (("dma_metrics", "dp", "scenarios/scenario_d_combined_stress/dma_metrics_overlay.csv"),),
    "e": (("work_order_update", "dp", "scenarios/scenario_e_case_closure/work_order_update.json"),
          ("dma_metrics", "dp", "scenarios/scenario_e_case_closure/dma_metrics_normalize.csv")),
    "c-restore": (("pressure_feed_status", "gen", "scenario_c_restore/pressure_feed_status.json"),),
}


class ReplayFailed(Exception):
    def __init__(self, scenario_id: str, batches: list[pipeline.BatchResult]):
        super().__init__(f"replay {scenario_id} failed")
        self.scenario_id = scenario_id
        self.batches = batches


def scenario_files(scenario_id: str) -> list[tuple[str, Path]]:
    s = get_settings()
    roots = {"dp": s.data_pack_dir, "gen": s.generated_dir}
    return [(entity, roots[root] / rel) for entity, root, rel in SCENARIOS[scenario_id]]


def replay(store: Store, scenario_id: str, source: str) -> dict[str, Any]:
    if scenario_id not in SCENARIOS:
        raise KeyError(scenario_id)
    settings = get_settings()
    batches: list[pipeline.BatchResult] = []
    try:
        with store.write() as conn:
            epoch = current_epoch(conn)
            for entity, path in scenario_files(scenario_id):
                result = pipeline.ingest_bytes(conn, entity, path.read_bytes(), path.name,
                                               row_origin=origin_for(path), epoch=epoch,
                                               source=f"replay:{scenario_id}:{source}",
                                               max_bytes=settings.max_upload_bytes)
                batches.append(result)
                # A replay fails only on a whole-file failure or a rejected JSON document.
                doc_rejected = entity in ("pressure_feed_status", "work_order_update") and result.rejected > 0
                if result.status == "failed" or doc_rejected:
                    raise ReplayFailed(scenario_id, batches)
    except ReplayFailed:
        with store.write() as conn:
            for result in batches:
                result.status = "failed"
                pipeline.write_batch_record(conn, result)
        log_event("ingest", "replay.failed", logging.WARNING, scenario_id=scenario_id,
                  failed_file=batches[-1].file if batches else None)
        raise
    accepted = sum(b.accepted for b in batches)
    log_event("ingest", "replay.applied", scenario_id=scenario_id, epoch=epoch, accepted=accepted,
              unchanged=sum(b.unchanged for b in batches), rejected=sum(b.rejected for b in batches))
    return {"scenario_id": scenario_id, "applied": True, "changed": accepted > 0, "epoch": epoch,
            "batches": [b.as_dict() for b in batches]}
