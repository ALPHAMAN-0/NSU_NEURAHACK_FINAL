"""Role 1: Temporal / NRW Anomaly Detector (pre-event median/MAD, CUSUM, billing artifact, heat surge).

Strictly reads `observations` (never `ground_truth_tag`).
Baseline window is strictly `source = 'extended_baseline'` (`2025-11-01..27`) so starter
leak days and scenario overlays never contaminate baseline statistics.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

import numpy as np

from app.contract import EvidenceItem, RoleOut


def _robust_stats(vals: list[float], min_floor: float, frac_floor: float) -> tuple[float, float]:
    if not vals:
        return 0.0, max(min_floor, 1.0)
    arr = np.asarray(vals, dtype=float)
    med = float(np.median(arr))
    mad = float(np.median(np.abs(arr - med)))
    mad_safe = max(mad, frac_floor * abs(med), min_floor)
    return med, mad_safe


def _robust_z(val: float, med: float, mad: float, cap: float = 8.0) -> float:
    z = 0.6745 * (val - med) / max(1e-6, mad)
    return float(max(-cap, min(cap, z)))


def evaluate_temporal(con: sqlite3.Connection, dma_id: str, as_of_ts: str) -> RoleOut:
    base_rows = con.execute(
        "SELECT ts, inflow_kl, metered_consumption_kl, night_flow_kl_h FROM observations "
        "WHERE dma_id = ? AND source = 'extended_baseline' ORDER BY ts ASC",
        (dma_id,),
    ).fetchall()

    recent_rows = con.execute(
        "SELECT obs_id, ts, inflow_kl, metered_consumption_kl, night_flow_kl_h, flags_json, source "
        "FROM observations WHERE dma_id = ? AND source != 'extended_baseline' AND ts <= ? ORDER BY ts ASC",
        (dma_id, as_of_ts),
    ).fetchall()

    if not recent_rows:
        return {
            "role": "temporal",
            "dma_id": dma_id,
            "available": False,
            "score": 0.0,
            "confidence": 0.0,
            "pattern": None,
            "evidence": [],
            "meta": {"reason": "no_observations"},
        }

    base_nf = [float(r["night_flow_kl_h"]) for r in base_rows] or [float(recent_rows[0]["night_flow_kl_h"])]
    base_inflow = [float(r["inflow_kl"]) for r in base_rows] or [float(recent_rows[0]["inflow_kl"])]
    base_loss = [
        float(r["inflow_kl"]) - float(r["metered_consumption_kl"]) for r in base_rows
    ] or [float(recent_rows[0]["inflow_kl"]) - float(recent_rows[0]["metered_consumption_kl"])]

    med_nf, mad_nf = _robust_stats(base_nf, min_floor=0.3, frac_floor=0.02)
    med_inflow, _ = _robust_stats(base_inflow, min_floor=5.0, frac_floor=0.03)
    med_loss, mad_loss = _robust_stats(base_loss, min_floor=4.0, frac_floor=0.04)

    latest = recent_rows[-1]
    latest_nf = float(latest["night_flow_kl_h"])
    latest_inflow = float(latest["inflow_kl"])
    latest_metered = float(latest["metered_consumption_kl"])
    latest_loss = latest_inflow - latest_metered
    latest_flags = json.loads(latest["flags_json"])

    # Billing artifact gate (Scenario A: billing_batch flag OR metered > inflow)
    if "billing_batch" in latest_flags or latest_loss < -10.0:
        ev: list[EvidenceItem] = [
            {
                "kind": "billing_artifact",
                "text": (
                    f"Latest row ({latest['ts']}) flagged {latest_flags}: metered={latest_metered:.1f} kL > "
                    f"inflow={latest_inflow:.1f} kL (apparent loss {latest_loss:.1f} kL); "
                    f"night flow flat at {latest_nf:.1f} kL/h vs {med_nf:.1f} baseline."
                ),
                "refs": [{"table": "observations", "id": str(latest["obs_id"]), "field": "flags_json"}],
            }
        ]
        return {
            "role": "temporal",
            "dma_id": dma_id,
            "available": True,
            "score": 0.12,
            "confidence": 0.88,
            "pattern": "billing_artifact",
            "evidence": ev,
            "meta": {
                "z_nf": round(_robust_z(latest_nf, med_nf, mad_nf), 2),
                "apparent_loss_kl": round(latest_loss, 2),
                "baseline_nf_median": round(med_nf, 2),
                "latest_ts": latest["ts"],
            },
        }

    # Window-aggregated physical loss & CUSUM + heat-demand surge detection (handles Scenario D & E)
    cusum = 0.0
    z_nf_list: list[float] = []
    z_loss_list: list[float] = []
    surge_days: list[str] = []
    leak_days: list[str] = []

    prev_row = None
    for r in recent_rows:
        nf = float(r["night_flow_kl_h"])
        inf = float(r["inflow_kl"])
        met = float(r["metered_consumption_kl"])
        loss = inf - met
        flags = json.loads(r["flags_json"])
        if "billing_batch" in flags or loss < -10.0:
            prev_row = r
            continue

        zn = _robust_z(nf, med_nf, mad_nf)
        zl = _robust_z(loss, med_loss, mad_loss)
        z_nf_list.append(zn)
        z_loss_list.append(zl)
        cusum = max(0.0, cusum + (zn - 0.5))
        if zn >= 2.0 or zl >= 2.0:
            leak_days.append(r["ts"][:10])

        if prev_row is not None:
            p_nf = float(prev_row["night_flow_kl_h"])
            p_inf = float(prev_row["inflow_kl"])
            p_met = float(prev_row["metered_consumption_kl"])
            d_met_pct = (met - p_met) / max(1.0, p_met)
            d_inf_pct = (inf - p_inf) / max(1.0, p_inf)
            d_nf_pct = abs(nf - p_nf) / max(0.5, p_nf)
            if d_met_pct >= 0.04 and d_inf_pct >= 0.04 and d_nf_pct <= 0.025:
                surge_days.append(r["ts"][:10])
        prev_row = r

    latest_z_nf = _robust_z(latest_nf, med_nf, mad_nf)
    latest_z_loss = _robust_z(latest_loss, med_loss, mad_loss)
    max_recent_z_nf = max(z_nf_list) if z_nf_list else latest_z_nf
    pct_uplift = ((latest_nf - med_nf) / max(0.5, med_nf)) * 100.0

    # Combine latest night-flow uplift, apparent loss widening, and sustained CUSUM
    sig_nf = min(1.0, max(0.0, latest_z_nf) / 6.0)
    sig_loss = min(1.0, max(0.0, latest_z_loss) / 6.0)
    sig_cusum = min(1.0, cusum / 12.0)
    score = float(min(1.0, 0.50 * sig_nf + 0.30 * sig_loss + 0.20 * sig_cusum))

    pattern: str | None = None
    if (latest_z_nf >= 1.8 or latest_z_loss >= 1.8) and surge_days:
        pattern = "combined_heat_and_leak"
    elif latest_z_nf >= 1.8 or latest_z_loss >= 1.8:
        pattern = "physical_loss"
    elif surge_days:
        pattern = "demand_surge"

    evidence: list[EvidenceItem] = [
        {
            "kind": "temporal_baseline",
            "text": (
                f"Night flow {latest_nf:.1f} kL/h ({pct_uplift:+.1f}% vs 27d baseline median {med_nf:.1f}, "
                f"MAD={mad_nf:.2f}, z={latest_z_nf:.2f}, CUSUM={cusum:.2f}); "
                f"apparent loss {latest_loss:.1f} kL/d (baseline {med_loss:.1f}, z={latest_z_loss:.2f})."
            ),
            "refs": [{"table": "observations", "id": str(latest["obs_id"]), "field": "night_flow_kl_h"}],
        }
    ]
    if surge_days and (latest_z_nf >= 1.8 or leak_days):
        evidence.append(
            {
                "kind": "multi_cause_demand_surge",
                "text": (
                    f"Co-occurring heat/demand surge detected on {', '.join(surge_days)} "
                    f"(metered & inflow rose together >=4% with flat night flow) alongside physical-loss uplift "
                    f"on {', '.join(sorted(set(leak_days))[-3:])}."
                ),
                "refs": [{"table": "observations", "id": str(latest["obs_id"]), "field": "inflow_kl"}],
            }
        )

    conf = 0.85 if len(base_rows) >= 20 else 0.60
    return {
        "role": "temporal",
        "dma_id": dma_id,
        "available": True,
        "score": round(score, 4),
        "confidence": round(conf, 3),
        "pattern": pattern,
        "evidence": evidence,
        "meta": {
            "z_nf": round(latest_z_nf, 3),
            "z_loss": round(latest_z_loss, 3),
            "max_recent_z_nf": round(max_recent_z_nf, 3),
            "cusum": round(cusum, 3),
            "pct_uplift": round(pct_uplift, 2),
            "apparent_loss_kl": round(latest_loss, 2),
            "baseline_nf_median": round(med_nf, 2),
            "baseline_nf_mad": round(mad_nf, 3),
            "surge_days": surge_days,
            "leak_days": leak_days,
            "latest_obs_ts": latest["ts"],
        },
    }
