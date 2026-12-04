"""Settings from environment variables with defaults (doc/11 section 3).

No secrets: the stack needs none, so `docker compose up --build` works without a .env file.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _env(name: str, default: str) -> str:
    value = os.environ.get(name)
    return default if value is None or value == "" else value


@dataclass(frozen=True)
class Settings:
    api_port: int
    bind_address: str
    log_level: str
    intelligence_url: str
    intelligence_timeout_s: float
    disabled_roles: frozenset[str]
    data_pack_dir: Path
    generated_dir: Path
    db_path: Path
    policy_path: Path
    max_upload_bytes: int
    probe_interval_s: float
    probe_enabled: bool
    autoload_baseline: bool


def parse_disabled_roles(raw: str) -> frozenset[str]:
    return frozenset(part.strip().lower() for part in raw.split(",") if part.strip())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        api_port=int(_env("API_PORT", "8000")),
        bind_address=_env("BIND_ADDRESS", "127.0.0.1"),
        log_level=_env("LOG_LEVEL", "INFO").upper(),
        intelligence_url=_env("INTELLIGENCE_URL", "http://127.0.0.1:8001").rstrip("/"),
        intelligence_timeout_s=float(_env("INTELLIGENCE_TIMEOUT_S", "3")),
        disabled_roles=parse_disabled_roles(_env("DISABLED_ROLES", "")),
        data_pack_dir=Path(_env("DATA_PACK_DIR", str(ROOT / "Data_Pack"))),
        generated_dir=Path(_env("GENERATED_DIR", str(ROOT / "data" / "generated"))),
        db_path=Path(_env("DB_PATH", str(ROOT / "var" / "nrw.db"))),
        policy_path=Path(_env("POLICY_PATH", str(ROOT / "config" / "policy-0.1.0.yaml"))),
        max_upload_bytes=int(_env("MAX_UPLOAD_BYTES", str(2 * 1024 * 1024))),
        probe_interval_s=float(_env("PROBE_INTERVAL_S", "5")),
        probe_enabled=_env("PROBE_ENABLED", "1") not in ("0", "false", "no"),
        autoload_baseline=_env("AUTOLOAD_BASELINE", "1") not in ("0", "false", "no"),
    )
