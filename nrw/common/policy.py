"""Loads the one policy file. Both services read it; both version strings come from it."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from nrw.common.config import get_settings

API_VERSION = "api-0.1.0"


@lru_cache(maxsize=4)
def load_policy(path: str | None = None) -> dict[str, Any]:
    policy_path = Path(path) if path else get_settings().policy_path
    with open(policy_path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    for key in ("policy_version", "model_version", "roles", "fusion", "fallback"):
        if key not in data:
            raise ValueError(f"policy file is missing '{key}'")
    return data


def versions() -> dict[str, str]:
    policy = load_policy()
    return {"api_version": API_VERSION, "policy_version": policy["policy_version"],
            "model_version": policy["model_version"]}
