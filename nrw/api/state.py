"""Runtime state of the `api` process: store, recomputer, probe, read-only mode (doc/02, doc/10).

Writes go through `AppState.write`: an operational datastore error is retried 3 times with
backoff (0.1, 0.3, 0.9 s); then the process enters read-only mode, serves reads from the snapshot
in memory and refuses writes with 503. A trial write every 10 s ends the mode (RES-04).
"""
from __future__ import annotations

import logging
import sqlite3
import threading
import time
from typing import Any, Callable

from nrw.common import metrics
from nrw.common.config import Settings, get_settings
from nrw.common.http import ApiError
from nrw.common.logs import log_event
from nrw.common.policy import load_policy
from nrw.fusion.recompute import HttpScoringClient, ProbeState, Recomputer, ScoringClient, load_latest, probe_result
from nrw.ingest import baseline
from nrw.ingest.store import Store, current_epoch

RETRY_DELAYS = (0.1, 0.3, 0.9)
TRIAL_WRITE_EVERY_S = 10.0


class AppState:
    def __init__(self, settings: Settings | None = None, store: Store | None = None,
                 client: ScoringClient | None = None):
        self.settings = settings or get_settings()
        self.policy = load_policy()
        self.store = store
        self.client = client or HttpScoringClient(self.settings.intelligence_url, self.settings.intelligence_timeout_s)
        self.recomputer: Recomputer | None = None
        self.probe = ProbeState(self.policy["probe"]["confirmations"])
        self.probe_status: tuple = ("unknown", frozenset())
        self.read_only = False
        self.read_only_reason: str | None = None
        self.startup_error: str | None = None
        self.ready = False
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    # -- start-up ---------------------------------------------------------------------------
    def startup(self) -> None:
        """Open the store, load the baseline on first start, then the start-up recompute."""
        try:
            if self.store is None:
                self.store = Store(self.settings.db_path)
            self.recomputer = Recomputer(self.store, self.client, self.policy)
            with self.store.read() as conn:
                epoch = current_epoch(conn)
                latest = load_latest(conn) if epoch else None
            if latest is not None:
                self.recomputer.current = latest
            if epoch is None and self.settings.autoload_baseline:
                baseline.load_baseline(self.store, "startup")
            self.recomputer.request("startup")
        except Exception as exc:  # noqa: BLE001
            self.startup_error = type(exc).__name__
            self.read_only, self.read_only_reason = True, "startup_failed"
            metrics.DATASTORE_READ_ONLY.set(1)
            log_event("api", "startup.failed", logging.ERROR, exc=True, error=type(exc).__name__)
        self.ready = True

    def start_background(self) -> None:
        if self.settings.probe_enabled and isinstance(self.client, HttpScoringClient):
            self._spawn(self._probe_loop, "probe")
        self._spawn(self._trial_write_loop, "trial-write")

    def stop(self) -> None:
        self._stop.set()

    def _spawn(self, target: Callable[[], None], name: str) -> None:
        t = threading.Thread(target=target, name=name, daemon=True)
        t.start()
        self._threads.append(t)

    # -- probe (RES-01) ---------------------------------------------------------------------
    def probe_once(self) -> None:
        result = probe_result(self.client)  # type: ignore[arg-type]
        snap = self.recomputer.current if self.recomputer else None
        fallback_trigger = snap.trigger if snap is not None and snap.ranker == "fallback" else None
        before = self.probe.confirmed
        trigger = self.probe.observe(result, fallback_trigger)
        if self.probe.confirmed != before:
            self.probe_status = self.probe.confirmed
            metrics.MODEL_SERVICE_UP.set(1 if self.probe_status[0] == "up" else 0)
            for role in ("temporal", "hydraulic", "citizen", "impact"):
                metrics.ROLE_STATUS.labels(role).set(1 if role in self.probe_status[1] else 0)
            metrics.PROBE_CHANGES.inc()
            level = logging.INFO if self.probe_status[0] == "up" else logging.WARNING
            log_event("api", "health.change", level, target="model_service", status=self.probe_status[0],
                      roles=sorted(self.probe_status[1]))
        if trigger and self.recomputer is not None and not self.read_only:
            self.recomputer.request(trigger)

    def _probe_loop(self) -> None:
        interval = self.settings.probe_interval_s
        while not self._stop.wait(interval):
            try:
                self.probe_once()
            except Exception:  # noqa: BLE001
                log_event("api", "health.change", logging.WARNING, exc=True, target="probe", status="probe_failed")

    # -- datastore (RES-04) -----------------------------------------------------------------
    def write(self, fn: Callable[[], Any]) -> Any:
        """Run one write operation (it opens its own transaction or transactions)."""
        if self.read_only:
            log_event("api", "write.refused", logging.WARNING, reason=self.read_only_reason)
            raise ApiError(503, "read_only", "The datastore is read-only; writes are refused")
        for attempt in range(len(RETRY_DELAYS) + 1):
            try:
                return fn()
            except sqlite3.OperationalError as exc:
                if attempt == len(RETRY_DELAYS):
                    self._enter_read_only(type(exc).__name__)
                    raise ApiError(503, "read_only", "The datastore is read-only; writes are refused") from None
                time.sleep(RETRY_DELAYS[attempt])
        raise AssertionError("unreachable")

    def tx(self, fn: Callable[[sqlite3.Connection], Any]) -> Any:
        def run():
            with self.store.write() as conn:
                return fn(conn)
        return self.write(run)

    def _enter_read_only(self, reason: str) -> None:
        self.read_only, self.read_only_reason = True, "datastore_error"
        metrics.DATASTORE_READ_ONLY.set(1)
        log_event("api", "datastore.error", logging.ERROR, error=reason, retries=len(RETRY_DELAYS))

    def trial_write(self) -> bool:
        try:
            with self.store.write() as conn:
                conn.execute("PRAGMA user_version = 1")
        except sqlite3.Error:
            return False
        if self.read_only and self.read_only_reason == "datastore_error":
            self.read_only, self.read_only_reason = False, None
            metrics.DATASTORE_READ_ONLY.set(0)
            log_event("api", "datastore.recovered")
        return True

    def _trial_write_loop(self) -> None:
        while not self._stop.wait(TRIAL_WRITE_EVERY_S):
            if self.read_only and self.read_only_reason == "datastore_error":
                self.trial_write()

    # -- after a committed write --------------------------------------------------------------
    def after_input(self, trigger: str, changed: bool = True):
        """One recompute after a committed scoring input (doc/02 s6). Waits for it to finish."""
        if not changed or self.recomputer is None:
            return self.recomputer.current if self.recomputer else None
        self.recomputer.note_input()
        return self.recomputer.request(trigger)

    # -- health (OPS-04) --------------------------------------------------------------------
    def health(self) -> dict[str, Any]:
        snap = self.recomputer.current if self.recomputer else None
        reasons: list[str] = []
        if not self.ready:
            status = "starting"
        elif self.read_only:
            status = "read_only"
            reasons.append(self.read_only_reason or "read_only")
        else:
            status = "ok"
        probe_state, roles = self.probe_status
        if snap is None and status == "ok":
            status = "starting"
            reasons.append("no_snapshot_yet")
        if snap is not None and snap.ranker == "fallback":
            reasons.append(f"fallback_ranker:{snap.ranker_reason}")
        if probe_state == "down":
            reasons.append("model_service_down")
        if snap is not None and snap.ranker == "fusion":
            gaps = sorted({g for r in snap.records for g in r.get("gaps", [])})
            if gaps:
                reasons.append("roles_unavailable:" + ",".join(gaps))
        if self.recomputer and self.recomputer.last_error:
            reasons.append(f"recompute_failed:{self.recomputer.last_error}")
        if status == "ok" and reasons:
            status = "degraded"
        last_batch = None
        if self.store is not None:
            try:
                with self.store.read() as conn:
                    row = conn.execute("SELECT batch_id, status, entity, finished_at FROM ingest_batches"
                                       " ORDER BY rowid DESC LIMIT 1").fetchone()
                last_batch = dict(row) if row else None
                datastore = "read_only" if self.read_only else "ok"
            except sqlite3.Error:
                datastore = "unreadable"
        else:
            datastore = "unavailable"
        role_map = {r: ("ok" if r in roles else ("unknown" if probe_state == "unknown" else "unavailable"))
                    for r in ("temporal", "hydraulic", "citizen", "impact")}
        return {
            "status": status, "reasons": reasons,
            "components": {"datastore": {"status": datastore},
                           "model_service": {"status": probe_state, "roles": role_map},
                           "last_ingest_batch": last_batch},
            "ranker": snap.ranker if snap else None, "ranker_reason": snap.ranker_reason if snap else None,
            "as_of": snap.as_of if snap else None, "snapshot_computed_at": snap.computed_at if snap else None,
            "snapshot_id": snap.snapshot_id if snap else None,
        }
