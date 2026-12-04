"""Deadline-aware wall-clock governor for the 7-hour Finals sprint (4 Dec 2026, BST UTC+6).

Wave-2 upgraded (§E.4): prewarm, dynamic set_inference_budget(), rerun_abort, upload_start,
FALLBACKS, check_gate, determinism_verdict, and suggest_est.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import time
from typing import Any

BST = dt.timezone(dt.timedelta(hours=6))


def _t(h: int, m: int) -> float:
    return dt.datetime(2026, 12, 4, h, m, tzinfo=BST).timestamp()


GATES: dict[str, float] = {
    "train_freeze": _t(14, 25),
    "prewarm": _t(14, 30),
    "infer_done": _t(14, 40),
    "rerun_launch": _t(14, 45),
    "rerun_abort": _t(15, 30),
    "rerun_done": _t(15, 35),
    "upload_start": _t(16, 10),
    "package_done": _t(16, 15),
    "submit": _t(16, 30),
}

# Software / System Deliverable Gates (Water Loss & Leak Prioritization Command Platform)
APP_GATES: dict[str, float] = {
    "contract_freeze": _t(10, 45),  # SQLite + API contract + tests/test_scenarios.py frozen
    "thin_slice": _t(12, 30),       # INTEGRATION GATE #1: ingest -> roles -> fusion -> /queue -> UI
    "scenarios_green": _t(14, 15),  # GATE #2: A-E + reject + leak + safe wording all green
    "code_freeze": _t(15, 0),       # Dockerfile + compose + loadtest + /health + /metrics frozen
    "clean_deploy": _t(15, 30),     # Clean startup from scratch + 90s B/C backup screen capture
    "upload_start": _t(16, 10),     # Secret scan + deliverable completeness + package
    "submit": _t(16, 30),           # Hard close (zero post-close grace)
}

APP_FALLBACKS: dict[str, str] = {
    "thin_slice": "12:30 SIMPLIFY RULE: cut map polygons, learned ranker (keep rules+multi-criteria), and NIM explanations.",
    "scenarios_green": "Focus strictly on Scenarios B and C + safe wording + invalid_ingest logging.",
    "code_freeze": "Freeze features immediately; lock working python -m app + Docker artifacts.",
    "clean_deploy": "Fallback to documented clean venv `python -m app` sequence (PS §11 allows equivalent).",
}

INFER_MIN = 25.0
RESERVE_MIN: dict[str, float] = {
    "train_freeze": 125.0,
    "infer_done": 110.0,
    "rerun_launch": 55.0,
    "rerun_done": 55.0,
    "package_done": 15.0,
}

FALLBACKS: dict[str, str] = {
    "rerun_abort": "KILL reruns. Package the 14:40 submission (same frozen notebook). README: single-platform determinism + 200-row spot-check.",
    "infer_done": "Ship the 12:30 anchor ensemble; skip final retrain.",
    "upload_start": "Upload submission.csv FIRST, select 2/2, then finish the ZIP.",
}

CLOCK_OFFSET_SEC = float(os.getenv("GOVERNOR_CLOCK_OFFSET", "0.0"))


def _ledger_path() -> str:
    base = globals().get("WORK_ROOT") or os.getenv("FINALS_WORK_ROOT") or os.getcwd()
    return os.path.join(base, "outputs", "budget.json")


def now() -> float:
    return time.time() + CLOCK_OFFSET_SEC


def tminus(gate: str = "submit") -> float:
    return (GATES[gate] - now()) / 60.0


def validate_schedule() -> None:
    """Assert every active gate leaves its required downstream reserve before 16:30."""
    for g, res in RESERVE_MIN.items():
        assert GATES[g] + 60.0 * res <= GATES["submit"] + 1.0, (
            f"Schedule infeasible: {g} leaves <{res:.1f}m downstream reserve"
        )


def set_inference_budget(measured_min: float, safety: float = 1.25) -> float:
    """Call right after the 10:45 2k-row benchmark to recompute the REAL training freeze."""
    global INFER_MIN
    INFER_MIN = max(1.0, float(measured_min) * safety)
    GATES["train_freeze"] = min(_t(14, 25), GATES["infer_done"] - 60.0 * INFER_MIN)
    RESERVE_MIN["train_freeze"] = max(125.0, 110.0 + INFER_MIN)
    validate_schedule()
    print(
        f"[GOVERNOR] infer={INFER_MIN:.1f}m -> FREEZE {dt.datetime.fromtimestamp(GATES['train_freeze'], BST):%H:%M} BST"
    )
    return INFER_MIN


def check_app_gate(gate: str) -> bool:
    left = (APP_GATES[gate] - now()) / 60.0
    if left < 0:
        print(f"[APP GATE MISSED] {gate} by {-left:.1f}m -> {APP_FALLBACKS.get(gate, 'ship working core')}")
        return False
    if left < 10.0:
        print(f"[APP GATE WARNING] {gate} in {left:.1f}m")
    return True


def check_gate(gate: str) -> bool:
    left = tminus(gate)
    if left < 0:
        print(f"[GATE MISSED] {gate} by {-left:.1f}m -> {FALLBACKS.get(gate, 'ship anchor')}")
        return False
    if left < 10.0:
        print(f"[GATE WARNING] {gate} in {left:.1f}m")
    return True


def determinism_verdict(match_rate: float, same_platform: bool) -> bool:
    thr = 0.995 if same_platform else 0.980
    ok = match_rate >= thr
    print(
        f"[DETERMINISM] {match_rate:.4f} vs {thr:.3f} "
        f"({'same' if same_platform else 'CROSS'}-platform) -> {'PASS' if ok else 'FAIL'}"
    )
    return ok


def suggest_est(stage: str, default: float) -> float:
    """Recalibrate est_min from realized durations in budget.json."""
    p = _ledger_path()
    if not os.path.exists(p):
        return default
    obs: list[float] = []
    with open(p, "r", encoding="utf-8") as f:
        for ln in f:
            if not ln.strip():
                continue
            try:
                rec = json.loads(ln)
                if rec.get("stage") == stage:
                    obs.append(float(rec.get("min", 0.0)))
            except Exception:
                pass
    return max(default, max(obs, default=0.0) * 1.25)


def can_start(est_min: float, gate: str = "train_freeze", buffer: float = 1.25) -> bool:
    return est_min * buffer <= tminus(gate)


def require(est_min: float, name: str, gate: str = "train_freeze", buffer: float = 1.25) -> None:
    left = tminus(gate)
    if not can_start(est_min, gate=gate, buffer=buffer):
        raise RuntimeError(
            f"[GOVERNOR] REFUSE '{name}': est {est_min:.1f}m * {buffer:.2f} > {left:.1f}m left to {gate}. "
            "Cut scope or ship the anchor."
        )
    print(f"[GOVERNOR] OK '{name}' est={est_min:.1f}m left={left:.1f}m gate={gate}")


def log_stage(stage: str, minutes: float, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    ledger = _ledger_path()
    os.makedirs(os.path.dirname(os.path.abspath(ledger)), exist_ok=True)
    rec = {
        "ts": now(),
        "stage": stage,
        "min": round(float(minutes), 2),
        "left_to_submit": round(tminus("submit"), 1),
        **(extra or {}),
    }
    with open(ledger, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")
    return rec


if __name__ == "__main__":
    validate_schedule()
    print("=== Finals Software Deliverable Gates (4 Dec 2026) ===")
    for g, ts in APP_GATES.items():
        print(f"{g:16s} {dt.datetime.fromtimestamp(ts, BST):%H:%M} BST  T-{(ts - now()) / 60.0:7.1f} min")
