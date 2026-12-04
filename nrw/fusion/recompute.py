"""The recompute pipeline (doc/02 sections 5-6, doc/05, ADR 0006, ADR 0014).

1. One read transaction fixes `as_of`, each DMA's state and evaluation time, and the score request.
2. The scoring call runs with no database transaction open (catch-all: nothing aborts a recompute).
3. Fusion per DMA inside a guard (fusion -> fallback rules -> error record), then order and crew plan.
4. The snapshot and its fusion records are written in one transaction, then swapped into memory.

Recomputes run one at a time; triggers that arrive during a run are coalesced into one more run.
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx
from pydantic import ValidationError

from nrw.common import metrics
from nrw.common.clock import fmt_ts, wall_now
from nrw.common.logs import log_event
from nrw.common.policy import load_policy
from nrw.contracts.fusion_record import FusionRecord
from nrw.contracts.role_io import ScoreRequest, ScoreResponse
from nrw.fusion import fallback, inputs, ranking
from nrw.fusion.policy import ROLE_ORDER, DmaContext, degraded_from_state, fuse_dma
from nrw.ingest import queries
from nrw.ingest.store import Store, current_epoch


class ScoringError(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class ScoringClient(Protocol):
    def score(self, request: ScoreRequest) -> ScoreResponse: ...


class HttpScoringClient:
    """POST /v1/score on the model service. Every failure is mapped to a `ranker_reason`."""

    def __init__(self, base_url: str, timeout_s: float):
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s

    def score(self, request: ScoreRequest) -> ScoreResponse:
        try:
            resp = httpx.post(f"{self.base_url}/v1/score", content=request.model_dump_json(),
                              headers={"content-type": "application/json"}, timeout=self.timeout_s)
        except httpx.TimeoutException as exc:
            raise ScoringError("timeout") from exc
        except httpx.TransportError as exc:
            raise ScoringError("transport_error") from exc
        if resp.status_code >= 400:
            raise ScoringError("http_error")
        try:
            return ScoreResponse.model_validate_json(resp.content)
        except (ValidationError, ValueError) as exc:
            raise ScoringError("invalid_response") from exc

    def health(self) -> dict[str, Any]:
        resp = httpx.get(f"{self.base_url}/health", timeout=min(2.0, self.timeout_s))
        resp.raise_for_status()
        return resp.json()


@dataclass
class Snapshot:
    snapshot_id: str
    epoch: int
    seq: int
    as_of: str
    computed_at: str
    trigger: str
    ranker: str
    ranker_reason: str | None
    policy_version: str
    model_version: str | None
    input_fingerprint: str
    header: dict[str, Any]
    records: list[dict[str, Any]] = field(default_factory=list)
    input_seq: int = 0

    def record(self, dma_id: str) -> dict[str, Any] | None:
        return next((r for r in self.records if r["dma_id"] == dma_id), None)


def _validate_response(response: ScoreResponse, request: ScoreRequest) -> dict[str, dict]:
    by_dma = {d.dma_id: d.roles for d in response.dmas}
    if set(by_dma) != {b.dma_id for b in request.dmas}:
        raise ScoringError("invalid_response")
    if all(all(o.status != "ok" for o in roles.values()) for roles in by_dma.values()):
        raise ScoringError("all_roles_unavailable")
    return by_dma


def compute(conn_reader, client: ScoringClient | None, policy: dict[str, Any], trigger: str,
            input_seq: int = 0) -> Snapshot | None:
    """Steps 1-3 (no writes). Returns the snapshot without its id and seq, or None with no data."""
    with conn_reader() as conn:
        epoch = current_epoch(conn)
        as_of = queries.data_clock(conn)
        if as_of is None:
            return None
        master = {r["dma_id"]: dict(r) for r in conn.execute("SELECT * FROM dma ORDER BY dma_id")}
        states = {d: inputs.dma_state(conn, d, as_of) for d in master}
        eval_times: dict[str, str] = {}
        for d, st in states.items():
            info = degraded_from_state(st, as_of)
            if info["degraded"]:
                eval_times[d] = info["frozen_at"]
        request = inputs.build_request(conn, as_of, eval_times)
        changes = {d: inputs.changes_since(conn, d, t, as_of) for d, t in eval_times.items()}
        crews, assignments = inputs.crews_and_assignments(conn)
        ingest_status = queries.global_ingest_status(conn, as_of)
    fingerprint = hashlib.sha256((request.model_dump_json() + json.dumps([crews, assignments], sort_keys=True,
                                                                          default=str)).encode()).hexdigest()

    ranker_reason: str | None = None
    by_dma: dict[str, dict] = {}
    model_version = None
    role_status: dict[str, str] = {}
    unresolved: list[dict] = []
    try:
        if client is None:
            raise ScoringError("transport_error")
        response = client.score(request)
        by_dma = _validate_response(response, request)
        model_version = response.model_version
        role_status = dict(response.role_status)
        unresolved = [u.model_dump() for u in response.unresolved_reports]
    except ScoringError as exc:
        ranker_reason = exc.reason
    except Exception:  # noqa: BLE001 - catch-all by design (doc/05 section 8.1)
        ranker_reason = "unexpected_error"
    if ranker_reason:
        log_event("fusion", "role.unavailable", level=30, roles=list(ROLE_ORDER), reason=ranker_reason)

    records = []
    for bundle in request.dmas:
        m = master[bundle.dma_id]
        ctx = DmaContext(dma_id=bundle.dma_id, as_of=as_of, bundle=bundle, state=states[bundle.dma_id],
                         centroid=(m["centroid_lat"], m["centroid_lon"]), population_est=m["population_est"],
                         changes_since_freeze=changes.get(bundle.dma_id, []))
        records.append(_guarded(ctx, by_dma.get(bundle.dma_id), request, policy, ranker_reason))

    ranked = ranking.order(records)
    ranking.crew_plan(ranked, crews, assignments, as_of)
    rankers = {r["ranker"] for r in ranked}
    snap_ranker = "fallback" if rankers == {"fallback"} else "fusion"
    header = {
        "ranker": snap_ranker, "ranker_reason": ranker_reason, "role_status": role_status,
        "unresolved_reports": unresolved, "global_ingest_status": ingest_status,
        "degraded_dmas": [r["dma_id"] for r in ranked if r["degraded"]],
        "review_required_count": sum(1 for r in ranked if r["review_required"]),
        "crews": ranking.free_slots(crews, assignments, as_of), "fallback_banner":
            fallback.BANNER if snap_ranker == "fallback" else None,
    }
    snap = Snapshot(snapshot_id="", epoch=epoch, seq=0, as_of=as_of, computed_at=fmt_ts(wall_now()), trigger=trigger,
                    ranker=snap_ranker, ranker_reason=ranker_reason,
                    policy_version=policy["policy_version"], model_version=model_version,
                    input_fingerprint=fingerprint, header=header, records=ranked, input_seq=input_seq)
    return snap


def _guarded(ctx: DmaContext, roles: dict | None, request: ScoreRequest, policy: dict[str, Any],
             reason: str | None) -> dict[str, Any]:
    """Per-DMA guard: fusion -> fallback rules for that DMA -> error record (doc/05 section 3.3)."""
    if roles is not None and reason is None:
        try:
            return fuse_dma(ctx, roles, policy)
        except Exception:  # noqa: BLE001
            log_event("fusion", "fusion.error", level=40, exc=True, dma_id=ctx.dma_id, stage="fusion")
            reason = "fusion_error"
    try:
        return fallback.fallback_dma(ctx, request.shared.citizen_reports, request.shared.gazetteer, policy,
                                     reason or "unexpected_error")
    except Exception:  # noqa: BLE001
        log_event("fusion", "fusion.error", level=40, exc=True, dma_id=ctx.dma_id, stage="fallback")
        return fallback.error_record(ctx)


def write_snapshot(conn, snap: Snapshot) -> Snapshot:
    seq = conn.execute("SELECT COALESCE(MAX(seq), 0) + 1 AS s FROM ranking_snapshots WHERE epoch = ?",
                       (snap.epoch,)).fetchone()["s"]
    snap.seq = seq
    snap.snapshot_id = f"SNAP-{snap.epoch}-{seq:05d}"
    for r in snap.records:
        r.pop("_sort", None)
        r.update({"snapshot_id": snap.snapshot_id, "as_of": snap.as_of, "computed_at": snap.computed_at,
                  "policy_version": snap.policy_version,
                  "model_version": snap.model_version if r["ranker"] == "fusion" else None})
        FusionRecord.model_validate(r)  # the contract is enforced before anything is stored
    conn.execute(
        "INSERT INTO ranking_snapshots (snapshot_id, epoch, seq, as_of, computed_at, trigger, ranker, ranker_reason,"
        " policy_version, model_version, input_fingerprint, header) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (snap.snapshot_id, snap.epoch, seq, snap.as_of, snap.computed_at, snap.trigger, snap.ranker, snap.ranker_reason,
         snap.policy_version, snap.model_version, snap.input_fingerprint, json.dumps(snap.header, default=str)))
    conn.executemany("INSERT INTO fusion_records (snapshot_id, dma_id, rank, record) VALUES (?,?,?,?)",
                     [(snap.snapshot_id, r["dma_id"], r["rank"], json.dumps(r, default=str)) for r in snap.records])
    return snap


def load_latest(conn) -> Snapshot | None:
    row = conn.execute("SELECT * FROM ranking_snapshots WHERE epoch = ? ORDER BY seq DESC LIMIT 1",
                       (current_epoch(conn),)).fetchone()
    if row is None:
        return None
    records = [json.loads(r["record"]) for r in
               conn.execute("SELECT record FROM fusion_records WHERE snapshot_id = ? ORDER BY rank", (row["snapshot_id"],))]
    return Snapshot(snapshot_id=row["snapshot_id"], epoch=row["epoch"], seq=row["seq"], as_of=row["as_of"],
                    computed_at=row["computed_at"], trigger=row["trigger"], ranker=row["ranker"],
                    ranker_reason=row["ranker_reason"], policy_version=row["policy_version"],
                    model_version=row["model_version"], input_fingerprint=row["input_fingerprint"],
                    header=json.loads(row["header"]), records=records)


class Recomputer:
    """Serialised, coalescing recompute with the served snapshot held in memory."""

    def __init__(self, store: Store, client: ScoringClient | None, policy: dict[str, Any] | None = None):
        self.store = store
        self.client = client
        self.policy = policy or load_policy()
        self.current: Snapshot | None = None
        self.last_error: str | None = None
        self.input_seq = 0
        self._cv = threading.Condition()
        self._requested = 0
        self._completed = 0
        self._running = False

    # -- status -----------------------------------------------------------------------------
    def note_input(self) -> None:
        """Called after a committed scoring input (ingest with accepted items, case change)."""
        with self._cv:
            self.input_seq += 1

    def status(self) -> dict[str, Any]:
        snap = self.current
        return {"snapshot_id": snap.snapshot_id if snap else None, "computed_at": snap.computed_at if snap else None,
                "as_of": snap.as_of if snap else None, "ranker": snap.ranker if snap else None,
                "recompute_pending": snap is None or self.input_seq > snap.input_seq or self._running,
                "recompute_failed": self.last_error}

    # -- running ----------------------------------------------------------------------------
    def request(self, trigger: str, wait: bool = True) -> Snapshot | None:
        with self._cv:
            self._requested += 1
            target = self._requested
            if not wait and self._running:
                return self.current
            while self._completed < target:
                if self._running:
                    self._cv.wait()
                    continue
                self._running = True
                covers = self._requested
                seen = self.input_seq
                self._cv.release()
                try:
                    self._run_once(trigger, seen)
                finally:
                    self._cv.acquire()
                    self._running = False
                    self._completed = max(self._completed, covers)
                    self._cv.notify_all()
            return self.current

    def _run_once(self, trigger: str, seen: int) -> None:
        started = time.perf_counter()
        previous = self.current
        try:
            snap = compute(self.store.read, self.client, self.policy, trigger, seen)
            if snap is None:
                return
            with self.store.write() as conn:
                write_snapshot(conn, snap)
        except Exception as exc:  # noqa: BLE001
            self.last_error = type(exc).__name__
            metrics.RECOMPUTE_FAILURES.inc()
            log_event("fusion", "fusion.run", level=40, exc=True, trigger=trigger, result="failed")
            return
        self.last_error = None
        self.current = snap
        self._observe(previous, snap, time.perf_counter() - started)

    def _observe(self, previous: Snapshot | None, snap: Snapshot, seconds: float) -> None:
        metrics.RECOMPUTES.labels(snap.ranker, snap.ranker_reason or "none").inc()
        metrics.RECOMPUTE_SECONDS.observe(seconds)
        metrics.FALLBACK_ACTIVE.set(1 if snap.ranker == "fallback" else 0)
        metrics.DEGRADED_DMAS.set(len(snap.header["degraded_dmas"]))
        metrics.REVIEW_REQUIRED.set(snap.header["review_required_count"])
        metrics.mark_snapshot_served()
        log_event("fusion", "fusion.run", snapshot_id=snap.snapshot_id, trigger=snap.trigger, ranker=snap.ranker,
                  ranker_reason=snap.ranker_reason, as_of=snap.as_of, duration_ms=round(seconds * 1000, 1),
                  policy_version=snap.policy_version, model_version=snap.model_version)
        # One decision per DMA per recompute, after ranking, so each carries its rank (doc/11 s6.3).
        for r in snap.records:
            log_event("fusion", "fusion.decision", snapshot_id=snap.snapshot_id, as_of=snap.as_of, dma_id=r["dma_id"],
                      rank=r["rank"], score=r["priority_score"], confidence=r["confidence"],
                      band=r["confidence_band"], review_required=r["review_required"], conflicts=r["conflicts"],
                      gaps=r["gaps"], degraded=r["degraded"], next_step=r["next_step"], ranker=r["ranker"],
                      rules=[t["rule"] for t in r.get("policy_trace", [])],
                      policy_version=snap.policy_version, model_version=snap.model_version)
        if previous is None or previous.as_of != snap.as_of or previous.epoch != snap.epoch:
            log_event("fusion", "clock.advanced", epoch=snap.epoch, snapshot_id=snap.snapshot_id,
                      old_as_of=previous.as_of if previous else None,
                      old_epoch=previous.epoch if previous else None, as_of=snap.as_of)
        before = {r["dma_id"]: r for r in previous.records} if previous and previous.epoch == snap.epoch else {}
        for r in snap.records:
            was = before.get(r["dma_id"], {}).get("frozen", {}).get("is_frozen", False)
            now = r["frozen"]["is_frozen"]
            if now and not was:
                log_event("fusion", "freeze.applied", logging.WARNING, dma_id=r["dma_id"],
                          frozen_at=r["frozen"]["frozen_at"], as_of=snap.as_of)
            elif was and not now:
                log_event("fusion", "freeze.released", dma_id=r["dma_id"], as_of=snap.as_of)
        prev_fb = previous is not None and previous.ranker == "fallback"
        if snap.ranker == "fallback" and not prev_fb:
            log_event("fusion", "fallback.engaged", level=30, reason=snap.ranker_reason, snapshot_id=snap.snapshot_id)
        elif prev_fb and snap.ranker != "fallback":
            log_event("fusion", "fallback.cleared", snapshot_id=snap.snapshot_id)


class ProbeState:
    """Model-service probe change rule (doc/05 section 8.3). A change needs `confirmations`
    consecutive equal results; the first confirmed result counts, and so does a changed set of
    available roles (DISABLED_ROLES). While the service is up with at least one role and the served
    snapshot is fallback, one retry is asked for, unless that fallback snapshot already came from
    a probe-triggered recompute: then the next attempt waits for the next change."""

    def __init__(self, confirmations: int = 2):
        self.confirmations = confirmations
        self.confirmed: tuple | None = None
        self._candidate: tuple | None = None
        self._count = 0

    def observe(self, result: tuple, fallback_trigger: str | None) -> str | None:
        """`fallback_trigger`: the trigger of the served snapshot when it is fallback, else None.
        Returns a recompute trigger name, or None."""
        if result == self._candidate:
            self._count += 1
        else:
            self._candidate, self._count = result, 1
        if self._count >= self.confirmations and result != self.confirmed:
            self.confirmed = result
            return "probe"
        status, roles = self.confirmed or ("unknown", frozenset())
        if fallback_trigger is not None and fallback_trigger != "probe" and status == "up" and roles:
            return "probe"
        return None


def probe_result(client: HttpScoringClient) -> tuple:
    """(status, available roles) from the model service's /health."""
    try:
        body = client.health()
    except Exception:  # noqa: BLE001
        return ("down", frozenset())
    roles = frozenset(r for r, s in (body.get("roles") or {}).items() if s == "ok")
    return ("up", roles)
