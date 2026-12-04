"""Central configuration for the NRW Command Platform.

All paths resolve relative to the repository root so the app can be launched
from any working directory.

Branch `three` is self-contained by design: nothing here depends on any other
branch of the repository.
"""

from __future__ import annotations

import os
from pathlib import Path

# app/config.py -> app -> repo root
REPO_ROOT = Path(__file__).resolve().parent.parent

# The Data_Pack ships alongside the repo. We search a few candidate locations so
# the app works whether the pack is copied into ./data_pack or left in place.
_CANDIDATE_PACK_ROOTS = [
    REPO_ROOT / "data_pack",
    REPO_ROOT.parent / "NeuraHack 2026 - AI Hackathon Final" / "Data_Pack" / "Data_Pack",
    REPO_ROOT.parent / "Data_Pack" / "Data_Pack",
    REPO_ROOT / "Data_Pack" / "Data_Pack",
]


def _find_data_pack() -> Path:
    """Locate the Data_Pack root (the folder holding schemas/ and samples/)."""
    env = os.environ.get("NRW_DATA_PACK")
    if env:
        p = Path(env)
        if not p.is_dir():
            raise RuntimeError(f"NRW_DATA_PACK points at a missing directory: {p}")
        return p
    for cand in _CANDIDATE_PACK_ROOTS:
        if (cand / "schemas").is_dir() and (cand / "samples").is_dir():
            return cand
    # Fall back to the in-repo default layout. Raise only if it is also absent,
    # so a misconfigured deployment fails loudly rather than silently.
    default = REPO_ROOT / "data_pack"
    if not (default / "samples").is_dir():
        raise RuntimeError(
            "Data_Pack not found. Set NRW_DATA_PACK to the folder containing "
            "samples/ and schemas/, or copy the pack to "
            f"{default}"
        )
    return default


DATA_PACK = _find_data_pack()
SAMPLES_DIR = DATA_PACK / "samples"
SCHEMAS_DIR = DATA_PACK / "schemas"
SCENARIOS_DIR = DATA_PACK / "scenarios"

# Runtime state (SQLite database).
DATA_DIR = Path(os.environ.get("NRW_DATA_DIR", REPO_ROOT / "data"))
DB_PATH = Path(os.environ.get("NRW_DB_PATH", DATA_DIR / "nrw.db"))

# Platform clock. Overridable so demos and tests are deterministic.
# Bangladesh local time is UTC+6.
PLATFORM_NOW = os.environ.get("NRW_NOW", "2025-12-01T18:00:00Z")
UTC_OFFSET_HOURS = 6

# Confidence policy. These are OUR policy choices, documented in the data note
# and responsible-design note -- the problem statement mandates that fusion
# emit a confidence value or review_required, but names no numbers.
CONF_FLOOR = 0.35          # below this: human review, never auto-dispatch
CONF_DEGRADED = 0.60       # at/below this: degraded badge
CONFLICT_CONF_CAP = 0.45   # report-vs-metrics conflict (Scenario B)
STALE_CONF_CAP_MAX = 0.60  # ceiling for a stale feed (Scenario C)

# Versions surfaced in the API and on every fusion log event.
POLICY_VERSION = "fusion-policy-1.0.0"
PIPELINE_VERSION = "nrw-pipeline-1.0.0"
GENERATOR_VERSION = "history-generator-1.0.0"

# Days of extended baseline generated per DMA.
EXTENDED_HISTORY_DAYS = 35

# Master seed for every stochastic component.
RANDOM_SEED = 20261201
