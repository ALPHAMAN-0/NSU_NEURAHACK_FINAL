"""Async load test for Water Loss & Leak Prioritization Command Platform.

Usage:
  python loadtest.py --self-host --n 2000 --concurrency 30
  python loadtest.py --url http://127.0.0.1:8000 --n 2000 --concurrency 30
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from collections import Counter
from typing import Any

import httpx
import numpy as np


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


async def _wait_ready(base_url: str, timeout_s: float = 20.0) -> None:
    t0 = time.perf_counter()
    async with httpx.AsyncClient(timeout=2.0) as cli:
        while time.perf_counter() - t0 < timeout_s:
            try:
                r = await cli.get(f"{base_url}/health")
                if r.status_code == 200:
                    return
            except Exception:
                pass
            await asyncio.sleep(0.2)
    raise RuntimeError(f"Server at {base_url} did not become ready within {timeout_s}s")


async def run_load(base_url: str, path: str, n: int, concurrency: int) -> dict[str, Any]:
    lat_ms: list[float] = []
    status_counts: Counter[str] = Counter()

    async with httpx.AsyncClient(
        timeout=10.0,
        limits=httpx.Limits(max_connections=max(64, concurrency * 2), max_keepalive_connections=concurrency),
    ) as cli:
        # Warm-up (50 requests; tracked separately as cold start vs measured hot burst)
        warm_lat: list[float] = []
        for _ in range(50):
            tw = time.perf_counter()
            await cli.get(f"{base_url}{path}")
            warm_lat.append((time.perf_counter() - tw) * 1000.0)
        warmup_ms = sum(warm_lat)

        sem = asyncio.Semaphore(concurrency)
        t_start = time.perf_counter()

        async def _one() -> None:
            async with sem:
                t0 = time.perf_counter()
                try:
                    r = await cli.get(f"{base_url}{path}")
                    status_counts[str(r.status_code)] += 1
                except Exception as exc:
                    status_counts[f"exc:{type(exc).__name__}"] += 1
                lat_ms.append((time.perf_counter() - t0) * 1000.0)

        await asyncio.gather(*[_one() for _ in range(n)])
        elapsed_s = max(1e-6, time.perf_counter() - t_start)

    arr = np.asarray(lat_ms, dtype=float)
    p50, p95, p99 = np.percentile(arr, [50, 95, 99])
    ok_cnt = status_counts.get("200", 0)
    err_rate = (n - ok_cnt) / float(n)

    return {
        "target": f"{base_url}{path}",
        "n": n,
        "concurrency": concurrency,
        "warmup_50_ms": round(warmup_ms, 2),
        "cold_first_req_ms": round(warm_lat[0], 2) if warm_lat else 0.0,
        "elapsed_s": round(elapsed_s, 3),
        "throughput_rps": round(n / elapsed_s, 1),
        "avg_ms": round(float(np.mean(arr)), 2),
        "p50_ms": round(float(p50), 2),
        "p95_ms": round(float(p95), 2),
        "p99_ms": round(float(p99), 2),
        "max_ms": round(float(np.max(arr)), 2),
        "error_rate": round(err_rate, 6),
        "status_distribution": dict(status_counts),
        "latencies_sample_ms": [round(float(x), 2) for x in arr[:: max(1, len(arr) // 400)]],
    }


def _write_chart(lat_sample: list[float], rep: dict[str, Any], out_png: str) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    fig, ax = plt.subplots(figsize=(7.5, 4.0))
    ax.hist(lat_sample, bins=30, color="#0284c7", edgecolor="#0b1220", alpha=0.88)
    ax.axvline(rep["p50_ms"], color="#22c55e", linestyle="--", label=f"p50={rep['p50_ms']} ms")
    ax.axvline(rep["p95_ms"], color="#f59e0b", linestyle="--", label=f"p95={rep['p95_ms']} ms")
    ax.axvline(rep["p99_ms"], color="#ef4444", linestyle="--", label=f"p99={rep['p99_ms']} ms")
    ax.set_title(f"Load Test Latency ({rep['n']} reqs @ c={rep['concurrency']}, {rep['throughput_rps']} req/s)")
    ax.set_xlabel("Latency (ms)")
    ax.set_ylabel("Count")
    ax.legend()
    fig.tight_layout()
    fig.savefig(out_png, dpi=150)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Async HTTP load test for NRW Command Platform")
    parser.add_argument("--url", type=str, default="http://127.0.0.1:8000")
    parser.add_argument("--path", type=str, default="/queue?limit=20")
    parser.add_argument("--n", type=int, default=2000)
    parser.add_argument("--concurrency", type=int, default=30)
    parser.add_argument("--self-host", action="store_true", help="Launch ephemeral uvicorn server for clean load test")
    args = parser.parse_args()

    root = os.path.dirname(os.path.abspath(__file__))
    proc = None
    base_url = args.url.rstrip("/")

    try:
        if args.self_host:
            port = _free_port()
            base_url = f"http://127.0.0.1:{port}"
            proc = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "app.api:app", "--host", "127.0.0.1", "--port", str(port), "--workers", "1", "--log-level", "warning"],
                cwd=root,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            asyncio.run(_wait_ready(base_url))

        rep_queue = asyncio.run(run_load(base_url, args.path, n=args.n, concurrency=args.concurrency))
        rep_health = asyncio.run(run_load(base_url, "/health", n=300, concurrency=15))
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    out_json = os.path.join(root, "outputs", "loadtest_report.json")
    out_md = os.path.join(root, "docs", "load_test_report.md")
    out_png = os.path.join(root, "docs", "assets", "loadtest_latency.png")
    os.makedirs(os.path.dirname(out_json), exist_ok=True)
    os.makedirs(os.path.dirname(out_md), exist_ok=True)

    full = {"queue": rep_queue, "health": rep_health}
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump({k: {kk: vv for kk, vv in v.items() if kk != "latencies_sample_ms"} for k, v in full.items()}, f, indent=2)

    _write_chart(rep_queue["latencies_sample_ms"], rep_queue, out_png)

    md = f"""# Load Test Evidence — NRW & Leak Prioritization Command Platform

* **Command:** `python loadtest.py --self-host --n {args.n} --concurrency {args.concurrency}`
* **Target:** `GET {args.path}` (materialized SQLite WAL queue) + `GET /health`
* **Note:** Cold first request (`{rep_queue['cold_first_req_ms']} ms`) and 50-request warm-up (`{rep_queue['warmup_50_ms']} ms` total) measured separately prior to the `{args.n}`-request warm burst.

| Endpoint | Requests | Concurrency | Throughput (req/s) | Avg (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) | Error Rate | Status Codes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `{args.path}` | {rep_queue['n']} | {rep_queue['concurrency']} | {rep_queue['throughput_rps']} | {rep_queue['avg_ms']} | {rep_queue['p50_ms']} | {rep_queue['p95_ms']} | {rep_queue['p99_ms']} | {rep_queue['max_ms']} | {rep_queue['error_rate']:.4%} | `{json.dumps(rep_queue['status_distribution'])}` |
| `/health` | {rep_health['n']} | {rep_health['concurrency']} | {rep_health['throughput_rps']} | {rep_health['avg_ms']} | {rep_health['p50_ms']} | {rep_health['p95_ms']} | {rep_health['p99_ms']} | {rep_health['max_ms']} | {rep_health['error_rate']:.4%} | `{json.dumps(rep_health['status_distribution'])}` |

![Load Test Latency Distribution](assets/loadtest_latency.png)
"""
    with open(out_md, "w", encoding="utf-8") as f:
        f.write(md)

    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "latencies_sample_ms"} for k, v in full.items()}, indent=2))


if __name__ == "__main__":
    main()
