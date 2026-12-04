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
