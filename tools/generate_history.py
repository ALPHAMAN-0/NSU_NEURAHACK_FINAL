"""Deterministic extended metrics history (DAT-06, DAT-07, EXP-05; doc/12 section 3).

Writes 28 flat daily rows per DMA (224 in total) that end the day before each DMA's first
starter row, so no key collides with a starter or scenario row (NO-11). Every row is labelled
`row_origin = generated` and carries `generator_version` (ADR 0010).

Shape: flat. No weekly pattern, no leak, no billing artifact, no demand surge. Each DMA is
anchored on its first starter row:
  metered    = anchor_metered x (1 + N(0, 1.5 %))   clipped at +/- 3 sigma
  night flow = anchor_night   x (1 + N(0, 2 %))     clipped at +/- 3 sigma
  inflow     = metered + anchor_loss x (1 + N(0, 5 %)), so apparent loss stays near the
               anchor loss and never goes negative (a negative loss is the billing signature)
Never reads ground_truth_tag (NO-08).

Usage: python tools/generate_history.py [--data-pack Data_Pack] [--out data/generated/dma_metrics_history.csv]
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SEED = 20251201
GENERATOR_VERSION = "gen-0.1.0"
DAYS = 28
SIGMA = {"metered": 0.015, "night": 0.02, "loss": 0.05}
CLIP_SIGMAS = 3.0
COLUMNS = ["dma_id", "ts", "metered_consumption_kl", "night_flow_kl_h", "inflow_kl",
           "data_quality_flags", "generator_version", "row_origin"]


def _noise(rng: random.Random, sigma: float) -> float:
    value = rng.gauss(0.0, sigma)
    limit = CLIP_SIGMAS * sigma
    return max(-limit, min(limit, value))


def load_anchors(data_pack: Path) -> tuple[list[str], dict[str, dict]]:
    with open(data_pack / "samples" / "dma_master.csv", encoding="utf-8") as fh:
        order = [row["dma_id"] for row in csv.DictReader(fh)]
    anchors: dict[str, dict] = {}
    with open(data_pack / "samples" / "dma_metrics.csv", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            ts = datetime.strptime(row["ts"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            current = anchors.get(row["dma_id"])
            if current is None or ts < current["ts"]:
                anchors[row["dma_id"]] = {
                    "ts": ts,
                    "metered": float(row["metered_consumption_kl"]),
                    "night": float(row["night_flow_kl_h"]),
                    "inflow": float(row["inflow_kl"]),
                }
    missing = [d for d in order if d not in anchors]
    if missing:
        raise SystemExit(f"no starter metrics for {missing}")
    return order, anchors


def generate(data_pack: Path) -> list[dict]:
    rng = random.Random(SEED)
    order, anchors = load_anchors(data_pack)
    rows: list[dict] = []
    for dma_id in order:
        anchor = anchors[dma_id]
        anchor_loss = anchor["inflow"] - anchor["metered"]
        first_day = anchor["ts"] - timedelta(days=DAYS)
        for i in range(DAYS):
            day = first_day + timedelta(days=i)
            metered = round(anchor["metered"] * (1 + _noise(rng, SIGMA["metered"])), 1)
            night = round(anchor["night"] * (1 + _noise(rng, SIGMA["night"])), 1)
            inflow = round(metered + anchor_loss * (1 + _noise(rng, SIGMA["loss"])), 1)
            rows.append({
                "dma_id": dma_id,
                "ts": day.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "metered_consumption_kl": metered,
                "night_flow_kl_h": night,
                "inflow_kl": inflow,
                "data_quality_flags": "ok",
                "generator_version": GENERATOR_VERSION,
                "row_origin": "generated",
            })
    return rows


def check(rows: list[dict], data_pack: Path) -> dict:
    """Run-record checks of doc/12 section 3.6. Raises on any failure."""
    starter_keys = set()
    for rel in ["samples/dma_metrics.csv"] + [str(p.relative_to(data_pack)) for p in data_pack.glob("scenarios/*/*.csv")]:
        with open(data_pack / rel, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                if row.get("dma_id") and row.get("ts"):
                    starter_keys.add((row["dma_id"], row["ts"]))
    keys = set()
    for row in rows:
        key = (row["dma_id"], row["ts"])
        if key in keys:
            raise AssertionError(f"duplicate generated key {key}")
        if key in starter_keys:
            raise AssertionError(f"generated key collides with a Data_Pack row {key}")
        keys.add(key)
        if min(row["metered_consumption_kl"], row["night_flow_kl_h"], row["inflow_kl"]) < 0:
            raise AssertionError(f"negative value in {key}")
        if not row["night_flow_kl_h"] < row["inflow_kl"] / 24:
            raise AssertionError(f"RDM-06 broken in {key}")
        if row["inflow_kl"] - row["metered_consumption_kl"] < 0:
            raise AssertionError(f"negative apparent loss in {key}")
        if row["data_quality_flags"] != "ok":
            raise AssertionError(f"flag not ok in {key}")
    if len(rows) != 224:
        raise AssertionError(f"expected 224 rows, got {len(rows)}")
    ratio = max(r["night_flow_kl_h"] / (r["inflow_kl"] / 24) for r in rows)
    return {"rows": len(rows), "seed": SEED, "generator_version": GENERATOR_VERSION,
            "max_night_to_hourly_inflow_ratio": round(ratio, 3), "key_collisions": 0,
            "negative_values": 0, "flags_ok": True}


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data-pack", type=Path, default=root / "Data_Pack")
    parser.add_argument("--out", type=Path, default=root / "data" / "generated" / "dma_metrics_history.csv")
    args = parser.parse_args(argv)
    rows = generate(args.data_pack)
    record = check(rows, args.data_pack)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps(record))
    return 0


if __name__ == "__main__":
    sys.exit(main())
