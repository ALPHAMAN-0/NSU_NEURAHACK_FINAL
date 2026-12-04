"""Reproducibility manifest builder (secret-redacted) and calibrated cascade router.

Wave-2 hardened (W2-04, W2-36, W2-37, W2-59).
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import time
from typing import Any, Sequence

import numpy as np

_REDACT_VAL_RE = re.compile(
    r"(?:nvapi-[A-Za-z0-9_\-]{10,}|sk-[A-Za-z0-9]{16,}|AIza[0-9A-Za-z_\-]{20,}|"
    r"KGAT_[A-Za-z0-9]{10,}|Bearer\s+[A-Za-z0-9_\-\.]{16,}|https?://[^/\s:@]+:[^@\s]+@)"
)
# Exact-match / suffix-match only so 'tokenizers', 'prompt_tokens', 'completion_tokens' survive (W2-04)
_REDACT_KEY_RE = re.compile(
    r"^(?:api[_-]?key|access[_-]?token|refresh[_-]?token|secret|password|authorization|env|key|token)$"
    r"|(?:_key|_token|_secret|_password)$",
    re.I,
)


def _redact(obj: Any) -> Any:
    if isinstance(obj, str):
        return _REDACT_VAL_RE.sub("<REDACTED>", obj)
    if isinstance(obj, np.generic):
        return obj.item()
    if isinstance(obj, np.ndarray):
        return [_redact(x) for x in obj.tolist()]
    if isinstance(obj, set):
        return [_redact(x) for x in sorted(obj, key=str)]
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if _REDACT_KEY_RE.search(str(k)):
                out[k] = "<REDACTED>"
            else:
                out[k] = _redact(v)
        return out
    if isinstance(obj, (list, tuple)):
        return [_redact(x) for x in obj]
    return obj


def file_hash(path: str, chunk_bytes: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(chunk_bytes), b""):
            h.update(chunk)
    return h.hexdigest()


def build_manifest(
    out_path: str,
    corpora: Sequence[str],
    models: list[dict[str, Any]],
    seeds: Sequence[int] | dict[str, Any],
    timings: dict[str, float],
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Write secret-redacted reproducibility JSON manifest with bounded pip-freeze timeout (W2-04, W2-59)."""
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    try:
        freeze = subprocess.run(
            [sys.executable, "-m", "pip", "freeze"],
            capture_output=True,
            text=True,
            timeout=45,
            check=False,
        )
        pkgs = freeze.stdout.splitlines() if freeze.returncode == 0 else [f"<pip freeze rc={freeze.returncode}>"]
    except subprocess.TimeoutExpired:
        pkgs = ["<pip freeze timeout>"]

    manifest = {
        "ts": time.time(),
        "python": platform.python_version(),
        "packages": pkgs,
        "seeds": seeds,
        "corpora": {
            os.path.basename(p): {"sha256": file_hash(p), "bytes": os.path.getsize(p)}
            for p in corpora
            if os.path.exists(p)
        },
        "models": models,
        "stage_timings_sec": timings,
        "extra": extra or {},
    }
    clean = _redact(manifest)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(clean, f, indent=2, default=str)
    return clean


def _normalize_probs(p: np.ndarray) -> np.ndarray:
    arr = np.asarray(p, dtype=np.float64)
    if arr.ndim == 1:
        arr = np.column_stack([1.0 - arr, arr])
    return arr


def route(
    p_cheap: np.ndarray,
    preds_per_model: list[np.ndarray],
    tau_hi: float = 0.92,
    tau_mid: float = 0.75,
    margin_hi: float = 0.50,
    require_agree: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Cascade router checking agreement against P.argmax(1) and requiring >=2 models when require_agree=True (W2-36)."""
    P = _normalize_probs(p_cheap)
    s = np.sort(P, axis=1)
    margin = s[:, -1] - s[:, -2]
    eff_margin = 0.0 if P.shape[1] == 2 else margin_hi

    base = P.argmax(axis=1)
    norm_preds = [np.asarray(pm).argmax(axis=1) if np.asarray(pm).ndim == 2 else np.asarray(pm) for pm in preds_per_model]
    agree = np.ones(len(P), dtype=bool)
    if require_agree and len(norm_preds) >= 2:
        for pm in norm_preds:
            agree &= pm == base
    elif require_agree and len(norm_preds) == 1:
        agree &= norm_preds[0] == base

    emit = (s[:, -1] >= tau_hi) & (margin >= eff_margin) & agree
    rest = ~emit
    full = rest & (s[:, -1] >= tau_mid)
    expensive = rest & ~full
    return emit, full, expensive


def tune_route(
    p_oof: np.ndarray,
    preds_per_model: list[np.ndarray],
    target_escalate_rate: float = 0.08,
    margin_hi: float = 0.50,
    require_agree: bool = True,
) -> tuple[float, float]:
    """Grid-search `(tau_hi, tau_mid)` calling `route()` directly so realized escalation hits target_rate (W2-37)."""
    P = _normalize_probs(p_oof)
    pmax = P.max(axis=1)
    best_pair = (0.92, 0.75)
    best_err = 1e9
    for q_mid in np.linspace(0.02, 0.35, 18):
        tm = float(np.quantile(pmax, q_mid))
        for q_hi in np.linspace(max(q_mid, 0.05), 0.70, 14):
            th = float(np.quantile(pmax, q_hi))
            _, _, exp = route(P, preds_per_model, tau_hi=th, tau_mid=tm, margin_hi=margin_hi, require_agree=require_agree)
            err = abs(float(exp.mean()) - target_escalate_rate)
            if err < best_err:
                best_err = err
                best_pair = (max(th, tm), tm)
    return best_pair
