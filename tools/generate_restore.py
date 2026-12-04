"""Writes data/generated/scenario_c_restore/pressure_feed_status.json (AMB-09, doc/09).

The "feed restored" status that ends the Scenario C freeze: all three sensors live again at
2025-12-01T19:00:00Z, and the two overlays reset to `ok`. Generated, not from the Data_Pack;
its rows are labelled row_origin = generated_restore by their folder (ADR 0010).
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "generated" / "scenario_c_restore" / "pressure_feed_status.json"
RESTORED_AT = "2025-12-01T19:00:00Z"

DOC = {
    "_note": "Generated feed-restored status for the Scenario C recovery step (AMB-09). Not part of the Data_Pack.",
    "global_ingest_status": "ok",
    "sensors": [
        {"sensor_id": "SNS-GUL-14A", "dma_id": "DMA-GUL-014", "feed_status": "live", "last_live_at": RESTORED_AT},
        {"sensor_id": "SNS-MDP-07B", "dma_id": "DMA-MDP-007", "feed_status": "live", "last_live_at": RESTORED_AT},
        {"sensor_id": "SNS-DHN-03", "dma_id": "DMA-DHN-003", "feed_status": "live", "last_live_at": RESTORED_AT},
    ],
    "dma_metric_overlay": [
        {"dma_id": "DMA-GUL-014", "ts": RESTORED_AT, "data_quality_flags": ["ok"]},
        {"dma_id": "DMA-MDP-007", "ts": RESTORED_AT, "data_quality_flags": ["ok"]},
    ],
}

if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(DOC, indent=2) + "\n", encoding="utf-8")
    print(OUT.relative_to(ROOT))
