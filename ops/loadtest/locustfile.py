"""Load test of GET /api/v1/queue (doc/11 section 8, ADR 0012, OPS-06, CAP-09, DLV-09).

Three steps of 10, 25 and 50 users, 60 seconds each; each user waits 0.5-1.5 s between requests.
The queue endpoint serves the latest snapshot from memory and never calls the model service, so
this measures the coordinator's serving path, not scoring.

Run (stack up, baseline + B + C loaded, see doc/11 s8.3):
    GIT_COMMIT=$(git rev-parse --short HEAD) docker compose --profile loadtest run --rm loadtest

Settings (environment): LOADTEST_STEPS (default "10,25,50"), LOADTEST_STEP_SECONDS (60),
LOADTEST_SPAWN_RATE (50 users/s), LOADTEST_OUT (ops/evidence/loadtest), GIT_COMMIT, HOST_SPEC.
Writes steps.json and steps.md (per step) next to Locust's own cumulative CSV and HTML.
"""
from __future__ import annotations

import json
import os
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import locust
from locust import HttpUser, LoadTestShape, between, events, task

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import StepRecorder, markdown  # noqa: E402

USERS = [int(x) for x in os.environ.get("LOADTEST_STEPS", "10,25,50").split(",") if x.strip()]
STEP_SECONDS = float(os.environ.get("LOADTEST_STEP_SECONDS", "60"))
SPAWN_RATE = float(os.environ.get("LOADTEST_SPAWN_RATE", "50"))
OUT = Path(os.environ.get("LOADTEST_OUT", "ops/evidence/loadtest"))

RECORDER = StepRecorder(USERS, STEP_SECONDS)
STARTED: dict[str, str] = {}


class QueueUser(HttpUser):
    wait_time = between(0.5, 1.5)

    @task
    def queue(self) -> None:
        with self.client.get("/api/v1/queue", name="GET /api/v1/queue", catch_response=True) as r:
            if r.status_code != 200:
                r.failure(f"status {r.status_code}")
            elif b'"items"' not in r.content:
                r.failure("no items in the response")


class Steps(LoadTestShape):
    """10 -> 25 -> 50 users, one fixed-length step each, then stop."""

    def tick(self):
        i = int(self.get_run_time() // STEP_SECONDS)
        return (USERS[i], SPAWN_RATE) if i < len(USERS) else None


@events.test_start.add_listener
def _start(environment, **_kw) -> None:
    RECORDER.start(time.monotonic())
    STARTED["at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@events.request.add_listener
def _request(response_time, exception, response=None, **_kw) -> None:
    status = getattr(response, "status_code", None) if response is not None else None
    RECORDER.record(time.monotonic(), response_time, exception is not None, status or "connection_error")


def _host() -> dict[str, str]:
    mem = None
    try:
        with open("/proc/meminfo", encoding="ascii") as fh:
            kb = next(int(line.split()[1]) for line in fh if line.startswith("MemTotal:"))
        mem = f"{kb / 1024 / 1024:.1f} GiB"
    except (OSError, StopIteration, ValueError):
        pass
    return {"Host specification (supplied)": os.environ.get("HOST_SPEC") or "not supplied",
            "Load generator platform": platform.platform(), "CPU architecture": platform.machine(),
            "CPUs visible to the container": str(os.cpu_count()), "Memory visible to the container": mem or "unknown"}


@events.quitting.add_listener
def _report(environment, **_kw) -> None:
    rows = RECORDER.summary()
    context = {"Target": f"{environment.host} GET /api/v1/queue", "Commit": os.environ.get("GIT_COMMIT") or "unknown",
               "Started (UTC)": STARTED.get("at", "unknown"), "Locust": locust.__version__,
               "Steps": f"{', '.join(map(str, USERS))} users, {STEP_SECONDS:g} s each",
               "Spawn rate": f"{SPAWN_RATE:g} users/s", "User wait time": "0.5-1.5 s between requests", **_host()}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "steps.json").write_text(json.dumps({"context": context, "steps": rows}, indent=2) + "\n", encoding="utf-8")
    (OUT / "steps.md").write_text(markdown(rows, context), encoding="utf-8")
    print(markdown(rows, context))
