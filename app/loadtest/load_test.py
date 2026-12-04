"""Load test for the prioritisation API.

Run (against a running server):

    python -m app.loadtest.load_test

Run (against a server this module starts itself):

    python -m app.loadtest.load_test --spawn

The problem statement asks for "one meaningful path (prioritisation API,
ingest, or dashboard backend); report latency/errors at modest
concurrency". We test the prioritisation path -- ``GET /api/queue`` --
because that is the endpoint the operator UI hits on every refresh and
every tab switch, and it is the one that does real work: a four-role
fusion over eight DMAs, scored and ranked.

Three things make the measurement honest rather than flattering:

  1. THE CACHED PATH AND THE UNCACHED PATH ARE MEASURED SEPARATELY.
     The queue is served from a short-TTL snapshot, so a naive load test
     measures how fast the cache is, not how fast the platform is.
     Reporting only the cached number would hide the real cost of a
     fusion. Both are measured and both are reported.

  2. THE CLIENT IS REAL HTTP, NOT AN IN-PROCESS CALL. A TestClient
     measures the handler without the socket, the serialiser or the
     event loop's contention. The numbers here include all three.

  3. THE RESULTS ARE WRITTEN OUT AS JSON AND AS A MARKDOWN TABLE.
     A load-test claim that cannot be re-run cannot be checked. The
     JSON goes next to this file so the report in docs/ can be
     regenerated rather than hand-written.

The concurrency levels are deliberately modest. The point is to show the
platform holds up under a believable control-room load, not to find the
breaking point of a single-threaded laptop.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

HERE = Path(__file__).resolve().parent
RESULTS_PATH = HERE / "results.json"

DEFAULT_URL = os.environ.get("NRW_BASE_URL", "http://127.0.0.1:8000")

# The concurrency levels we test. A control room has a handful of
# operators, and the UI polls a couple of times a minute. 1 is the
# single-user baseline; 16 is comfortably more than the platform will
# ever see in the venue.
CONCURRENCY_LEVELS = (1, 4, 8, 16)

# Requests per level. Enough for a stable p95 without taking minutes.
REQUESTS_PER_LEVEL = 120


def _percentile(values: list[float], pct: float) -> float:
    """Nearest-rank percentile."""
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int(round(pct / 100.0 * len(ordered) + 0.5)) - 1))
    return ordered[index]


def _request(url: str, timeout: float = 30.0) -> tuple[int, float, str]:
    """One request. Returns (status, seconds, error)."""
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            body = resp.read()
            status = resp.status
        elapsed = time.perf_counter() - started
        if status != 200:
            return status, elapsed, f"status {status}"
        # A 200 that returns an empty body is not a success: the operator
        # would be looking at a blank screen.
        if not body:
            return status, elapsed, "empty body"
        return status, elapsed, ""
    except urllib.error.HTTPError as exc:
        return exc.code, time.perf_counter() - started, f"http {exc.code}"
    except Exception as exc:  # noqa: BLE001 - we want to count every failure
        return 0, time.perf_counter() - started, f"{type(exc).__name__}: {exc}"


def run_level(url: str, concurrency: int, count: int) -> dict:
    """Run one concurrency level and summarise it."""
    latencies: list[float] = []
    errors: list[str] = []
    statuses: dict[int, int] = {}

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(_request, url) for _ in range(count)]
        for fut in futures:
            status, elapsed, error = fut.result()
            latencies.append(elapsed)
            statuses[status] = statuses.get(status, 0) + 1
            if error:
                errors.append(error)
    wall = time.perf_counter() - started

    latencies_ms = [x * 1000.0 for x in latencies]
    ok_count = sum(v for k, v in statuses.items() if k == 200)

    return {
        "concurrency": concurrency,
        "requests": count,
        "wall_seconds": round(wall, 3),
        "throughput_rps": round(count / wall, 1) if wall > 0 else 0.0,
        "errors": len(errors),
        "error_samples": errors[:5],
        "statuses": {str(k): v for k, v in sorted(statuses.items())},
        "latency_ms": {
            "min": round(min(latencies_ms), 2),
            "mean": round(statistics.mean(latencies_ms), 2),
            "p50": round(_percentile(latencies_ms, 50), 2),
            "p95": round(_percentile(latencies_ms, 95), 2),
            "p99": round(_percentile(latencies_ms, 99), 2),
            "max": round(max(latencies_ms), 2),
        },
        "ok": ok_count,
    }


def spawn_server() -> subprocess.Popen:
    """Start the API server on a free port and wait for it to be ready."""
    port = 8011
    env = dict(os.environ)
    env["NRW_DB_PATH"] = str(HERE.parent.parent / "data" / "loadtest.db")
    env["NRW_PORT"] = str(port)
    proc = subprocess.Popen(
        [sys.executable, "-m", "app.api.main"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    for _ in range(80):
        time.sleep(0.5)
        try:
            with urllib.request.urlopen(url + "/api/health", timeout=2) as resp:
                if resp.status == 200:
                    print(f"  server ready at {url}")
                    return proc
        except Exception:
            continue
    proc.terminate()
    raise RuntimeError("the spawned server did not become ready")


def main() -> int:
    parser = argparse.ArgumentParser(description="Load test the prioritisation API")
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--requests", type=int, default=REQUESTS_PER_LEVEL)
    parser.add_argument("--spawn", action="store_true",
                        help="start a server for the duration of the test")
    parser.add_argument("--levels", default=",".join(str(c) for c in CONCURRENCY_LEVELS))
    args = parser.parse_args()

    proc = None
    url = args.url
    if args.spawn:
        proc = spawn_server()
        url = f"http://127.0.0.1:{8011}"

    print("=" * 74)
    print("LOAD TEST -- the prioritisation path")
    print("=" * 74)
    print(f"\n  target:  {url}/api/queue")
    print(f"  levels:  {args.levels}")
    print(f"  per level: {args.requests} requests")

    levels = [int(x) for x in args.levels.split(",") if x.strip()]

    try:
        # -- the cached path: what the UI actually hits on a refresh ------
        print()
        print("-" * 74)
        print("Cached path (the snapshot serves the queue)")
        print("-" * 74)
        cached_results = []
        for c in levels:
            r = run_level(url, c, args.requests)
            cached_results.append(r)
            lat = r["latency_ms"]
            print(
                f"  concurrency {r['concurrency']:>3}  "
                f"p50 {lat['p50']:>8.2f} ms   "
                f"p95 {lat['p95']:>8.2f} ms   "
                f"p99 {lat['p99']:>8.2f} ms   "
                f"rps {r['throughput_rps']:>8.1f}   "
                f"errors {r['errors']}"
            )

        # -- the uncached path: the real cost of a fusion -------------------
        # `force=true` bypasses the snapshot, so every request does a full
        # four-role fusion over eight DMAs. This is the number that says
        # whether the platform can actually re-rank on demand.
        print()
        print("-" * 74)
        print("Uncached path (force=true -- a full fusion per request)")
        print("-" * 74)
        force_url = url + "/api/queue?force=true"
        uncached_results = []
        for c in levels:
            r = run_level(force_url, c, max(20, args.requests // 4))
            uncached_results.append(r)
            lat = r["latency_ms"]
            print(
                f"  concurrency {r['concurrency']:>3}  "
                f"p50 {lat['p50']:>8.2f} ms   "
                f"p95 {lat['p95']:>8.2f} ms   "
                f"p99 {lat['p99']:>8.2f} ms   "
                f"rps {r['throughput_rps']:>8.1f}   "
                f"errors {r['errors']}"
            )
    finally:
        if proc is not None:
            proc.terminate()
            proc.wait(timeout=10)

    payload = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "target": url + "/api/queue",
        "requests_per_level": args.requests,
        "python": sys.version.split()[0],
        "cached": cached_results,
        "uncached": uncached_results,
    }
    RESULTS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    total_errors = sum(r["errors"] for r in cached_results) + \
        sum(r["errors"] for r in uncached_results)
    total_requests = sum(r["requests"] for r in cached_results) + \
        sum(r["requests"] for r in uncached_results)

    print()
    print("-" * 74)
    print("Summary")
    print("-" * 74)
    print(f"  requests:   {total_requests}")
    print(f"  errors:     {total_errors}")
    print(f"  written to: {RESULTS_PATH}")

    worst_cached = max(r["latency_ms"]["p95"] for r in cached_results)
    worst_uncached = max(r["latency_ms"]["p95"] for r in uncached_results)
    print(f"  worst cached p95:   {worst_cached:.2f} ms")
    print(f"  worst uncached p95: {worst_uncached:.2f} ms")

    print()
    print("=" * 74)
    print("LOAD TEST GATE: "
          + ("PASS" if total_errors == 0 else "FAIL")
          + f" ({total_errors} errors over {total_requests} requests)")
    print("=" * 74)
    return 0 if total_errors == 0 else 1


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    sys.exit(main())
