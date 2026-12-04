"""Cross-process NVIDIA NIM client wrapper with global 38-RPM singleton bucket & float16 .npz embed cache.

Wave-2 hardened (W2-03, W2-07, W2-49, W2-50, W2-51, W2-52, W2-53).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json
import os
import sys
import tempfile
import time
from typing import Any, Sequence

import filelock
import httpx
import numpy as np

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from src.genclient import (  # noqa: E402
    NIM_CAPS,
    NIM_CHAT_URL,
    NIM_EMBED_URL,
    _filter_params_for_model,
    call_nim_chat,
    embed_cache_key,
    extract_indexed_items,
    get_nim_embeddings,
    parse_json_lenient,
)

GLOBAL_RPM = 38.0
_BUCKET: "CrossProcessBucket | None" = None
_BUCKETS: dict[str, "CrossProcessBucket"] = {}


def _utc_day() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")


class CrossProcessBucket:
    """Shared cross-process RPM token bucket + UTC daily ledger with non-blocking async wrapper (W2-51, W2-52)."""

    def __init__(
        self,
        rpm: float = GLOBAL_RPM,
        daily_cap: int = 9500,
        lock_path: str | None = None,
        ledger_path: str | None = None,
    ) -> None:
        self.interval = 60.0 / rpm
        self.daily_cap = daily_cap
        self.lock_path = lock_path or os.path.join(tempfile.gettempdir(), "neurahack_nim.lock")
        base = globals().get("WORK_ROOT") or os.getenv("FINALS_WORK_ROOT") or _ROOT
        self.ledger_path = ledger_path or os.path.join(base, "outputs", "nim_ledger.json")
        self.lock = filelock.FileLock(self.lock_path, timeout=120)

    def _read_state(self) -> dict[str, Any]:
        today = _utc_day()
        if os.path.exists(self.ledger_path):
            try:
                with open(self.ledger_path, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if d.get("day") == today:
                    return d
            except Exception:
                pass
        return {"day": today, "n": 0, "next_ts": 0.0}

    def _write_state(self, d: dict[str, Any]) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(self.ledger_path)), exist_ok=True)
        with open(self.ledger_path, "w", encoding="utf-8") as f:
            json.dump(d, f)

    def acquire_sync(self) -> None:
        while True:
            with self.lock:
                d = self._read_state()
                if d["n"] >= self.daily_cap:
                    raise RuntimeError(f"[NIM] Daily UTC ledger reached {d['n']}/{self.daily_cap} — STOP")
                now = time.time()
                if d.get("next_ts", 0.0) > now + 5.0 * self.interval:
                    d["next_ts"] = now
                if now >= d.get("next_ts", 0.0):
                    d["next_ts"] = now + self.interval
                    d["n"] += 1
                    self._write_state(d)
                    return
                wait = min(d["next_ts"] - now, 2.0)
            time.sleep(wait)

    async def acquire(self) -> None:
        """Run blocking FileLock acquisition off the asyncio event loop (W2-51)."""
        await asyncio.to_thread(self.acquire_sync)


def _key_bucket_id(api_key: str | None) -> str:
    if not api_key:
        return "_default"
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:12]


def get_bucket(
    rpm: float = GLOBAL_RPM,
    api_key: str | None = None,
    **kwargs: Any,
) -> CrossProcessBucket:
    """Process-wide singleton bucket per API key hash (prevents cross-key bottleneck & Linux flock deadlock)."""
    global _BUCKET
    if kwargs:
        return CrossProcessBucket(rpm=rpm, **kwargs)
    kid = _key_bucket_id(api_key)
    if kid == "_default":
        if _BUCKET is None:
            _BUCKET = CrossProcessBucket(rpm=rpm)
        return _BUCKET
    if kid not in _BUCKETS:
        base = globals().get("WORK_ROOT") or os.getenv("FINALS_WORK_ROOT") or _ROOT
        _BUCKETS[kid] = CrossProcessBucket(
            rpm=rpm,
            lock_path=os.path.join(tempfile.gettempdir(), f"neurahack_nim_{kid}.lock"),
            ledger_path=os.path.join(base, "outputs", f"nim_ledger_{kid}.json"),
        )
    return _BUCKETS[kid]


def _normalize_keys(api_key: str | Sequence[str]) -> list[str]:
    raw = api_key.split(",") if isinstance(api_key, str) else list(api_key)
    seen: set[str] = set()
    keys: list[str] = []
    for k in raw:
        ks = str(k).strip()
        if ks and ks not in seen:
            seen.add(ks)
            keys.append(ks)
    if not keys:
        raise RuntimeError("Missing API key(s) for NIM call")
    return keys


def load_nim_keys() -> list[str]:
    """Collect active NVIDIA NIM keys from env (`NVIDIA_API_KEY`, `NVIDIA_API_KEY_*`, `NVIDIA_API_KEYS`)."""
    candidates: list[str] = []
    if os.getenv("NVIDIA_API_KEY"):
        candidates.append(os.environ["NVIDIA_API_KEY"])
    extra_names = sorted(
        k for k in os.environ if k.startswith("NVIDIA_API_KEY_") and k != "NVIDIA_API_KEYS"
    )
    for name in extra_names:
        candidates.append(os.environ[name])
    if os.getenv("NVIDIA_API_KEYS"):
        candidates.extend(os.environ["NVIDIA_API_KEYS"].split(","))
    return _normalize_keys(candidates)


async def batch_chat_async(
    api_key: str | Sequence[str],
    model: str,
    prompts: Sequence[list[dict[str, str]]],
    out_jsonl: str,
    concurrency: int = 8,
    max_tokens: int = 2048,
    temperature: float = 0.0,
    seed: int = 42,
    response_format: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """Run async NIM chat calls keyed by `_key`, sharding round-robin across `api_key` list if multiple keys are supplied."""
    keys = _normalize_keys(api_key)
    key_buckets = [(k, get_bucket(api_key=k), asyncio.Semaphore(concurrency)) for k in keys]
    params: dict[str, Any] = {
        "temperature": temperature,
        "top_p": 1.0 if temperature == 0.0 else 0.95,
        "max_tokens": max_tokens,
        "seed": seed,
        "stream": False,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    if response_format is not None:
        params["response_format"] = response_format
    params = _filter_params_for_model(model, params)

    done: dict[str, dict[str, Any]] = {}
    if os.path.exists(out_jsonl):
        with open(out_jsonl, "r", encoding="utf-8") as f:
            for ln in f:
                try:
                    rec = json.loads(ln)
                    done[rec["_key"]] = rec
                except Exception:
                    pass

    os.makedirs(os.path.dirname(os.path.abspath(out_jsonl)), exist_ok=True)
    file_lock = asyncio.Lock()
    from src.genclient import GenClient

    out_by_key: dict[str, dict[str, Any]] = {}
    async with httpx.AsyncClient(limits=httpx.Limits(max_connections=64)) as client, open(
        out_jsonl, "a", encoding="utf-8"
    ) as fh:

        async def _one(prompt_idx: int, msgs: list[dict[str, str]]) -> None:
            key = GenClient.key_of(model, msgs, params)
            if key in done:
                rec = dict(done[key])
                rec["prompt_idx"] = prompt_idx
                out_by_key[key] = rec
                return
            k_str, bucket, sem = key_buckets[prompt_idx % len(key_buckets)]
            async with sem:
                body = {"model": model, "messages": msgs, **params}
                for attempt in range(5):
                    await bucket.acquire()
                    r = await client.post(
                        NIM_CHAT_URL,
                        json=body,
                        headers={"Authorization": f"Bearer {k_str}"},
                        timeout=90.0,
                    )
                    if r.status_code == 200:
                        js = r.json()
                        rec = {
                            "_key": key,
                            "prompt_idx": prompt_idx,
                            "model": model,
                            "ts": time.time(),
                            "content": js["choices"][0]["message"]["content"],
                            "usage": js.get("usage", {}),
                        }
                        async with file_lock:
                            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                            fh.flush()
                            done[key] = rec
                            out_by_key[key] = rec
                        return
                    if r.status_code in (429, 500, 502, 503, 504) and attempt < 4:
                        ra = float(r.headers.get("Retry-After", 0) or 0)
                        await asyncio.sleep(max(ra, min(30.0, 2 ** (attempt + 1))))
                        continue
                    r.raise_for_status()

        await asyncio.gather(*[_one(i, m) for i, m in enumerate(prompts)])
    return out_by_key


def cached_nim_embeddings(
    texts: Sequence[str],
    api_key: str,
    cache_path: str,
    input_type: str = "passage",
    model: str = "nvidia/nemotron-3.5-embed-8b",
    batch_size: int = 32,
) -> np.ndarray:
    """Compact float16 `.npz` L2-normalized embedding cache keyed by sha256(model + input_type + text) (W2-07, W2-50)."""
    npz_path = cache_path if cache_path.endswith(".npz") else f"{cache_path}.npz"
    cache: dict[str, np.ndarray] = {}
    if os.path.exists(npz_path):
        with np.load(npz_path, allow_pickle=False) as data:
            for k, v in zip(data["keys"], data["vecs"]):
                cache[str(k)] = v

    keys = [embed_cache_key(model, input_type, t) for t in texts]
    missing_pairs: list[tuple[int, str]] = []
    seen_miss: set[str] = set()
    for i, k in enumerate(keys):
        if k not in cache and k not in seen_miss:
            missing_pairs.append((i, k))
            seen_miss.add(k)

    if missing_pairs:
        bucket = get_bucket(api_key=api_key)
        for s in range(0, len(missing_pairs), batch_size):
            chunk = missing_pairs[s : s + batch_size]
            sub_txt = [texts[idx] for idx, _ in chunk]
            vecs = get_nim_embeddings(
                sub_txt,
                api_key=api_key,
                input_type=input_type,
                model=model,
                batch_size=batch_size,
                bucket=bucket,
            )
            for (_, k), vec in zip(chunk, vecs):
                cache[k] = vec.astype(np.float16)

        os.makedirs(os.path.dirname(os.path.abspath(npz_path)), exist_ok=True)
        all_keys = np.array(list(cache.keys()))
        all_vecs = np.stack([cache[k] for k in all_keys], axis=0).astype(np.float16)
        np.savez_compressed(npz_path, keys=all_keys, vecs=all_vecs)

    E = np.stack([cache[k].astype(np.float32) for k in keys], axis=0) if keys else np.zeros((0, 0), dtype=np.float32)
    if len(E):
        E = E / np.clip(np.linalg.norm(E, axis=1, keepdims=True), 1e-9, None)
    return E


__all__ = [
    "GLOBAL_RPM",
    "NIM_CAPS",
    "NIM_CHAT_URL",
    "NIM_EMBED_URL",
    "CrossProcessBucket",
    "get_bucket",
    "load_nim_keys",
    "batch_chat_async",
    "cached_nim_embeddings",
    "call_nim_chat",
    "embed_cache_key",
    "extract_indexed_items",
    "get_nim_embeddings",
    "parse_json_lenient",
]
