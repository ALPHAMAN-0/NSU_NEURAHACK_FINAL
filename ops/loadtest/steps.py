"""Per-step load-test statistics (doc/11 section 8.1, ADR 0012).

Locust's own CSV and HTML reports are cumulative over the whole run. The report needs requests per
second, p50 / p95 / p99 latency and errors for each user step, so every request is also recorded
into the step in which it completed. Kept free of Locust so the arithmetic is unit-tested.
"""
from __future__ import annotations

import math
from typing import Any


def percentile(sorted_ms: list[float], q: float) -> float | None:
    """Nearest-rank percentile of an ascending list (q in 0-100)."""
    if not sorted_ms:
        return None
    rank = max(1, math.ceil(q / 100 * len(sorted_ms)))
    return sorted_ms[rank - 1]


class StepRecorder:
    def __init__(self, users: list[int], step_seconds: float):
        self.users = users
        self.step_seconds = step_seconds
        self.t0: float | None = None
        self.latency: list[list[float]] = [[] for _ in users]
        self.errors: list[int] = [0 for _ in users]
        self.status: list[dict[str, int]] = [{} for _ in users]

    def start(self, t0: float) -> None:
        self.t0 = t0

    def step_of(self, now: float) -> int | None:
        if self.t0 is None:
            return None
        i = int((now - self.t0) // self.step_seconds)
        return i if 0 <= i < len(self.users) else None

    def record(self, now: float, response_ms: float, failed: bool, status: int | str | None = None) -> None:
        i = self.step_of(now)
        if i is None:
            return
        self.latency[i].append(float(response_ms))
        if failed:
            self.errors[i] += 1
        key = str(status if status is not None else "none")
        self.status[i][key] = self.status[i].get(key, 0) + 1

    def summary(self) -> list[dict[str, Any]]:
        rows = []
        for i, users in enumerate(self.users):
            ms = sorted(self.latency[i])
            n = len(ms)
            rows.append({
                "step": i + 1, "users": users, "duration_s": self.step_seconds, "requests": n,
                "rps": round(n / self.step_seconds, 2),
                "p50_ms": _r(percentile(ms, 50)), "p95_ms": _r(percentile(ms, 95)), "p99_ms": _r(percentile(ms, 99)),
                "max_ms": _r(ms[-1] if ms else None), "mean_ms": _r(sum(ms) / n if n else None),
                "errors": self.errors[i], "error_rate": round(self.errors[i] / n, 4) if n else None,
                "status_codes": dict(sorted(self.status[i].items())),
            })
        return rows


def _r(v: float | None) -> float | None:
    return None if v is None else round(v, 1)


def markdown(rows: list[dict[str, Any]], context: dict[str, Any]) -> str:
    out = ["# Load test: GET /api/v1/queue", "",
           "Produced by `ops/loadtest/locustfile.py` (Locust, headless). Raw numbers in `steps.json`; "
           "Locust's cumulative report in `queue_stats.csv` and `queue.html`.", "",
           "| Step | Users | Duration | Requests | Requests per second | p50 | p95 | p99 | Max | Error count | Error rate |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        rate = "n/a" if r["error_rate"] is None else f"{100 * r['error_rate']:.2f} %"
        out.append(f"| {r['step']} | {r['users']} | {r['duration_s']:g} s | {r['requests']} | {r['rps']} "
                   f"| {_ms(r['p50_ms'])} | {_ms(r['p95_ms'])} | {_ms(r['p99_ms'])} | {_ms(r['max_ms'])} "
                   f"| {r['errors']} | {rate} |")
    out += ["", "| Run context | Value |", "|---|---|"]
    out += [f"| {k} | {v} |" for k, v in context.items()]
    out += ["", "A request counts toward the step in which it completed. Each step includes the seconds in which "
                "Locust adds the new users (spawn rate in the run context). Locust counts a request as failed when "
                "the response has an error status or the connection fails.", ""]
    return "\n".join(out)


def _ms(v: float | None) -> str:
    return "n/a" if v is None else f"{v:g} ms"
