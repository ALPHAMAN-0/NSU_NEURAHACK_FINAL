"""Async resumable LLM generation client, NIM chat/embedding helpers, and JSON salvage.

Wave-2 hardened (W2-01, W2-44, W2-53, W2-55).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import random
import re
import time
from typing import Any, Sequence

import httpx
import numpy as np
import requests

NIM_CHAT_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
NIM_EMBED_URL = "https://integrate.api.nvidia.com/v1/embeddings"

NIM_CAPS: dict[str, dict[str, bool]] = {
    "nvidia/nemotron-3.5-super-vl-120b-a12b": {"response_format": True},
    "nvidia/nemotron-3-ultra-550b-a55b": {"response_format": False},
}

SYSTEM_TMPL = """You are the labeling engine for this dataset.
Apply the specification EXACTLY. Output only JSON.

=== SPECIFICATION (VERBATIM — DO NOT PARAPHRASE) ===
{SPEC_VERBATIM}
=== END SPECIFICATION ===

Field code definitions (calibrate against the few-shot examples):
{FIELD_CODES}

Rules of engagement:
- Classify the record AS A WHOLE. Decisive evidence may appear in any part.
- Structural markers are unreliable; do not assume a fixed role mapping.
- Reported / quoted / warned-about content is NOT enacted content.
- Degenerate / meaningless input maps to the null class with null auxiliary fields.
"""

USER_TMPL = """Label these {n} records. Return a JSON array of exactly {n} objects, in order:
{{"i": <int>, "label": <int>, "aux_multi": [<codes>] or ["NONE"], "aux_cat": <int>,
  "trigger_part": <int or -1>, "rule": "<which spec clause decided it>"}}

FEW-SHOT EXAMPLES (from the provided labeled seed):
{FEWSHOT}

RECORDS:
{PAYLOAD}
"""

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def parse_json_lenient(raw: str, expect_n: int | None = None) -> Any:
    """Parse JSON trying all code fences, earliest outer delimiter, and truncation-safe object salvage (W2-44)."""
    s = (raw or "").strip()
    for m in _FENCE_RE.finditer(s):
        cand = m.group(1).strip()
        try:
            return json.loads(cand)
        except Exception:
            pass
    try:
        return json.loads(s)
    except Exception:
        pass

    delims = []
    for op, cl in (("[", "]"), ("{", "}")):
        i, j = s.find(op), s.rfind(cl)
        if i >= 0 and j > i:
            delims.append((i, j))
    for i, j in sorted(delims, key=lambda x: x[0]):
        try:
            return json.loads(s[i : j + 1])
        except Exception:
            pass

    i = s.find("[")
    if i >= 0:
        objs, depth, start, in_str, esc = [], 0, None, False, False
        for k in range(i + 1, len(s)):
            ch = s[k]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                if depth == 0:
                    start = k
                depth += 1
            elif ch == "}":
                depth = max(0, depth - 1)
                if depth == 0 and start is not None:
                    try:
                        objs.append(json.loads(s[start : k + 1]))
                    except Exception:
                        pass
                    start = None
        if objs:
            if expect_n is not None and len(objs) != expect_n:
                print(f"[JSON] salvaged {len(objs)}/{expect_n} objects")
            return objs
    raise ValueError(f"Unparseable JSON response: {s[:300]}")


def extract_indexed_items(raw: str, n: int) -> tuple[dict[int, dict[str, Any]], list[int]]:
    parsed = parse_json_lenient(raw, expect_n=n)
    objs = parsed if isinstance(parsed, list) else ([parsed] if isinstance(parsed, dict) else [])
    by_i: dict[int, dict[str, Any]] = {}
    dup_indices: set[int] = set()
    for o in objs:
        if not isinstance(o, dict) or "i" not in o:
            continue
        try:
            idx = int(o["i"])
        except Exception:
            continue
        if not (0 <= idx < n):
            continue
        if idx in by_i:
            dup_indices.add(idx)
        else:
            by_i[idx] = o
    for idx in dup_indices:
        by_i.pop(idx, None)
    missing = [idx for idx in range(n) if idx not in by_i]
    return by_i, missing


def _filter_params_for_model(model: str, params: dict[str, Any]) -> dict[str, Any]:
    out = dict(params)
    if "response_format" in out and not NIM_CAPS.get(model, {}).get("response_format", True):
        out.pop("response_format", None)
    return out


def _get_optional_bucket(api_key: str | None = None):
    try:
        from scripts.nim_client import get_bucket

        return get_bucket(api_key=api_key)
    except Exception:
        return None


def call_nim_chat(
    messages: list[dict[str, str]],
    api_key: str,
    model: str = "nvidia/nemotron-3.5-super-vl-120b-a12b",
    max_tokens: int = 2048,
    temperature: float = 0.0,
    seed: int = 42,
    enable_thinking: bool = False,
    response_format: dict[str, Any] | None = None,
    max_retries: int = 5,
    bucket: Any = None,
) -> str:
    """Synchronous NIM chat call acquiring a global bucket token, honoring Retry-After + jitter (W2-53)."""
    if not api_key:
        raise RuntimeError("Missing API key for NIM call")
    b = bucket if bucket is not None else _get_optional_bucket(api_key=api_key)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "top_p": 1.0 if temperature == 0.0 else 0.95,
        "max_tokens": max_tokens,
        "seed": seed,
        "stream": False,
        "chat_template_kwargs": {"enable_thinking": enable_thinking},
    }
    if response_format is not None and NIM_CAPS.get(model, {}).get("response_format", True):
        payload["response_format"] = response_format

    last_err = None
    for attempt in range(max_retries):
        if b is not None:
            b.acquire_sync()
        resp = requests.post(NIM_CHAT_URL, headers=headers, json=payload, timeout=90)
        if resp.status_code == 200:
            data = resp.json()
            content = data["choices"][0]["message"].get("content")
            if not content:
                raise RuntimeError(f"Empty response content from NIM: {data}")
            return content.strip()
        if resp.status_code in (429, 500, 502, 503, 504):
            ra = float(resp.headers.get("Retry-After", 0) or 0)
            wait = max(ra, min(30.0, 2 ** (attempt + 1))) + random.random()
            time.sleep(wait)
            last_err = f"HTTP {resp.status_code}: {resp.text[:300]}"
            continue
        raise RuntimeError(f"NIM request failed ({resp.status_code}): {resp.text[:300]}")
    raise RuntimeError(f"NIM request exhausted retries: {last_err}")


def embed_cache_key(model: str, input_type: str, text: str) -> str:
    blob = f"{model}\0{input_type}\0{text}"
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def get_nim_embeddings(
    texts: Sequence[str],
    api_key: str,
    input_type: str = "passage",
    model: str = "nvidia/nemotron-3.5-embed-8b",
    batch_size: int = 32,
    max_retries: int = 5,
    bucket: Any = None,
) -> np.ndarray:
    """Batched NIM embeddings acquiring a token per attempt and checking count/index alignment (L10, W2-53)."""
    assert input_type in ("passage", "query"), f"Invalid input_type: {input_type}"
    if not api_key:
        raise RuntimeError("Missing API key for NIM embeddings")
    if not texts:
        return np.zeros((0, 0), dtype=np.float32)

    b = bucket if bucket is not None else _get_optional_bucket(api_key=api_key)
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    all_vecs: list[np.ndarray] = []
    for start in range(0, len(texts), batch_size):
        batch = list(texts[start : start + batch_size])
        payload = {"model": model, "input": batch, "input_type": input_type, "encoding_format": "float"}
        last_err = None
        for attempt in range(max_retries):
            if b is not None:
                b.acquire_sync()
            resp = requests.post(NIM_EMBED_URL, headers=headers, json=payload, timeout=90)
            if resp.status_code == 200:
                js = resp.json()
                items = sorted(js["data"], key=lambda x: x["index"])
                assert len(items) == len(batch), f"embed count {len(items)} != {len(batch)}"
                assert [it["index"] for it in items] == list(range(len(batch))), "embed index mismatch"
                all_vecs.append(np.asarray([it["embedding"] for it in items], dtype=np.float32))
                break
            if resp.status_code in (429, 500, 502, 503, 504):
                ra = float(resp.headers.get("Retry-After", 0) or 0)
                time.sleep(max(ra, min(30.0, 2 ** (attempt + 1))) + random.random())
                last_err = f"HTTP {resp.status_code}: {resp.text[:200]}"
                continue
            raise RuntimeError(f"NIM embed failed ({resp.status_code}): {resp.text[:300]}")
        else:
            raise RuntimeError(f"NIM embed exhausted retries: {last_err}")
    return np.vstack(all_vecs)


class _GlobalAsyncBucket:
    def __init__(self, rpm: float) -> None:
        self.interval = 60.0 / rpm
        self._lock = asyncio.Lock()
        self._next = 0.0

    async def acquire(self) -> None:
        while True:
            async with self._lock:
                now = time.monotonic()
                if now >= self._next:
                    self._next = now + self.interval
                    return
                wait = self._next - now
            await asyncio.sleep(min(wait, 2.0))


class GenClient:
    """Async, batched, deduped, fail-logged generation client (W2-55)."""

    def __init__(
        self,
        url: str,
        key: str,
        model: str,
        out_path: str,
        concurrency: int = 16,
        rpm: float | None = 38.0,
        max_retries: int = 6,
        timeout: float = 90.0,
        budget_usd: float | None = None,
        price_in: float = 0.0,
        price_out: float = 0.0,
    ) -> None:
        self.url = url
        self.key = key
        self.model = model
        self.out_path = out_path
        self.sem = asyncio.Semaphore(concurrency)
        self.rpm = rpm
        self.bucket = _GlobalAsyncBucket(rpm) if rpm else None
        self.max_retries = max_retries
        self.timeout = timeout
        self.budget = budget_usd
        self.pin = price_in
        self.pout = price_out
        self.spent = 0.0
        self.done: set[str] = set()
        self._lock = asyncio.Lock()
        self._fh = None
        if os.path.exists(out_path):
            with open(out_path, encoding="utf-8") as f:
                for ln in f:
                    try:
                        self.done.add(json.loads(ln)["_key"])
                    except Exception:
                        pass

    @staticmethod
    def key_of(model: str, payload: Any, params: dict[str, Any]) -> str:
        blob = json.dumps([model, payload, params], sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:32]

    async def _post(self, client: httpx.AsyncClient, body: dict[str, Any]) -> dict[str, Any]:
        for a in range(self.max_retries):
            try:
                if self.bucket is not None:
                    await self.bucket.acquire()
                r = await client.post(
                    self.url,
                    json=body,
                    headers={"Authorization": f"Bearer {self.key}"},
                    timeout=self.timeout,
                )
                if r.status_code in (429, 500, 502, 503, 504):
                    raise httpx.HTTPError(f"retryable {r.status_code}")
                r.raise_for_status()
                return r.json()
            except Exception:
                if a == self.max_retries - 1:
                    raise
                await asyncio.sleep(min(60.0, (2**a) + random.random()))
        raise RuntimeError("Unreachable")

    async def _one(self, client: httpx.AsyncClient, payload: Any, params: dict[str, Any]) -> dict[str, Any] | None:
        clean_params = _filter_params_for_model(self.model, params)
        k = self.key_of(self.model, payload, clean_params)
        if k in self.done:
            return None
        if self.budget is not None and self.spent >= self.budget:
            return None
        async with self.sem:
            body = {"model": self.model, "messages": payload, **clean_params}
            js = await self._post(client, body)
            u = js.get("usage", {}) or {}
            async with self._lock:
                self.spent += (u.get("prompt_tokens", 0) / 1e6) * self.pin + (
                    u.get("completion_tokens", 0) / 1e6
                ) * self.pout
                rec = {
                    "_key": k,
                    "model": self.model,
                    "ts": time.time(),
                    "content": js["choices"][0]["message"]["content"],
                    "usage": u,
                }
                assert self._fh is not None
                self._fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                self._fh.flush()
                self.done.add(k)
            return rec

    async def run(self, payloads: list[Any], params: dict[str, Any]) -> None:
        clean_params = _filter_params_for_model(self.model, params)
        seen: set[str] = set()
        uniq: list[Any] = []
        for p in payloads:
            k = self.key_of(self.model, p, clean_params)
            if k not in seen and k not in self.done:
                seen.add(k)
                uniq.append(p)
        if not uniq:
            return

        os.makedirs(os.path.dirname(os.path.abspath(self.out_path)), exist_ok=True)
        self._fh = open(self.out_path, "a", encoding="utf-8")
        try:
            limits = httpx.Limits(max_connections=128, max_keepalive_connections=64)
            async with httpx.AsyncClient(limits=limits) as client:
                for i in range(0, len(uniq), 512):
                    chunk = uniq[i : i + 512]
                    out = await asyncio.gather(*[self._one(client, p, params) for p in chunk], return_exceptions=True)
                    fails = [
                        (p, str(r))
                        for p, r in zip(chunk, out)
                        if isinstance(r, BaseException)
                    ]
                    if fails:
                        with open(self.out_path + ".pending.jsonl", "a", encoding="utf-8") as pf:
                            for p_bad, err_s in fails:
                                pf.write(json.dumps({"payload": p_bad, "err": err_s}, ensure_ascii=False) + "\n")
                        print(f"[gen] FAILURES {len(fails)}/{len(chunk)} logged to .pending.jsonl")
                    if len(fails) > 0.2 * len(chunk):
                        raise RuntimeError(f"Generation failure rate >20%: {len(fails)}/{len(chunk)}")
                    print(f"[gen] {min(i + 512, len(uniq))}/{len(uniq)} spent=${self.spent:.2f}")
        finally:
            self._fh.close()
            self._fh = None
