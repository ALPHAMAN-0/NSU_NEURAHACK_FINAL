"""Ranking service.

This is the layer between the fusion policy and the HTTP API. It owns
three things the API needs and the policy should not have to know about:

  1. THE SNAPSHOT CACHE. Fusing eight DMAs runs four roles each, which
     touches the database many times. The queue endpoint is the one the
     load test hammers, so the ranked result is cached with a short TTL.
     A cached snapshot is also the documented behaviour for the
     "DB/cache issue" resilience condition: if the fresh computation
     raises, the API serves the last good snapshot and says so.

  2. THE DEGRADED READ-ONLY PATH. When fusion cannot run at all, the
     rules-only fallback produces a usable queue, every assessment is
     marked degraded, and the platform serves it rather than going dark.

  3. THE MODE FLAG. The UI needs to know which of these it is looking at:
     ``full`` (fusion ran), ``fallback`` (rules-only), ``cached`` (a stale
     but valid snapshot), or ``degraded`` (a role failed and the rest were
     fused). The mode travels with every response so the operator sees
     the badge, and so the load test can assert it.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any

from .. import config, storage
from ..fusion import fallback, policy
from ..models import FusedAssessment

# The snapshot is fresh for this many seconds. The load test uses a
# concurrency well above what a 35-day re-fusion can serve comfortably, so
# this is the difference between "the queue is slow" and "the queue works".
SNAPSHOT_TTL_SECONDS = 20.0

MODE_FULL = "full"
MODE_FALLBACK = "fallback"
MODE_CACHED = "cached"
MODE_DEGRADED = "degraded"


@dataclass
class Snapshot:
    assessments: list[FusedAssessment]
    mode: str
    computed_at: float
    policy_version: str
    pipeline_version: str
    note: str = ""
    error: str = ""
    fallback_roles: list[str] = field(default_factory=list)

    def age_seconds(self) -> float:
        return time.time() - self.computed_at

    def to_dict(self) -> dict:
        return {
            "mode": self.mode,
            "note": self.note,
            "error": self.error,
            "policy_version": self.policy_version,
            "pipeline_version": self.pipeline_version,
            "computed_at": self.computed_at,
            "age_seconds": round(self.age_seconds(), 3),
            "queue": [a.to_dict() for a in self.assessments],
            "names": self.names(),
            "summary": self.summary(),
        }

    def summary(self) -> dict:
        return {
            "total": len(self.assessments),
            "review_required": sum(1 for a in self.assessments if a.review_required),
            "degraded": sum(1 for a in self.assessments if a.degraded),
            "conflicted": sum(1 for a in self.assessments if a.conflicts),
            "top_dma_id": self.assessments[0].dma_id if self.assessments else "",
        }

    def names(self) -> dict[str, str]:
        """DMA id -> human name, so the queue can label every row.

        The names live in the master table, so the UI needs one extra
        query rather than a lookup per row.
        """
        rows = storage.query("SELECT dma_id, name FROM dma_master")
        return {r["dma_id"]: r["name"] or "" for r in rows}


class RankingService:
    """Owns the ranked queue and the snapshot cache."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._snapshot: Snapshot | None = None
        self._stats: dict[str, int] = {
            "full": 0,
            "fallback": 0,
            "cached": 0,
            "degraded": 0,
            "errors": 0,
        }

    # -- computation -----------------------------------------------------

    def compute(self, force: bool = False) -> Snapshot:
        """Return the ranked queue, computing it if the cache has expired.

        DOUBLE-CHECKED LOCKING. The lock protects the cache, NOT the
        computation. Holding a lock across the fusion would serialise
        every concurrent request behind one 70 ms fusion: the load test
        measured exactly that, with throughput flat at ~13 rps while
        latency grew linearly with concurrency.

        So the pattern is:

          1. take the lock, read the snapshot, decide whether to compute,
             release the lock;
          2. compute WITHOUT the lock;
          3. take the lock again, publish the result, release.

        Two concurrent callers can both reach step 2. That is correct:
        they each want a fresh ranking, and the fusion is a pure read of
        the database. The last one to finish publishes, and the snapshot
        is a function of the data, not of who computed it.

        A stale snapshot is never served while a computation is in
        flight -- the caller that asked for a fresh ranking waits for one.
        """
        # -- step 1: decide, under the lock ----------------------------
        with self._lock:
            snap = self._snapshot
            if snap is not None and not force:
                if snap.age_seconds() < SNAPSHOT_TTL_SECONDS:
                    return snap

        # -- step 2: compute, without the lock -------------------------
        try:
            fresh = self._compute_full()
        except Exception as exc:  # noqa: BLE001 - deliberate catch-all
            with self._lock:
                self._stats["errors"] += 1
                error = f"{type(exc).__name__}: {exc}"

                # THE LAST KNOWN GOOD SNAPSHOT. If we have one, serve it
                # as a cached result rather than replacing it with the
                # fallback. The fallback is a last resort: it is correct
                # but far less informative than the real ranking we
                # already computed a moment ago.
                #
                # Crucially this does NOT overwrite `self._snapshot`, so
                # the good ranking survives the outage. Once the database
                # comes back the next successful computation replaces it.
                if snap is not None:
                    stale = self._as_mode(
                        snap, MODE_CACHED, note=(
                            "the fresh computation failed, so the last known "
                            "good ranking is being served"
                        ), error=error,
                    )
                    self._stats["cached"] += 1
                    return stale

                # No snapshot to fall back on: the rules-only ranker takes
                # over so the operator still gets a queue.
                degraded = self._compute_fallback(error=error)
                self._snapshot = degraded
                self._stats["fallback"] += 1
                return degraded

        # -- step 3: publish, under the lock ----------------------------
        with self._lock:
            self._snapshot = fresh
            self._stats["full"] += 1
        return fresh

    def _compute_full(self) -> Snapshot:
        """Run the fusion policy over every DMA."""
        assessments = policy.fuse_all()
        for assessment in assessments:
            policy.log_fusion(assessment)

        degraded_roles: set[str] = set()
        for assessment in assessments:
            degraded_roles.update(assessment.degraded_roles)

        mode = MODE_DEGRADED if degraded_roles else MODE_FULL
        note = ""
        if degraded_roles:
            note = (
                "one or more roles could not see their data, so the affected "
                "assessments are degraded and their confidence is capped"
            )

        return Snapshot(
            assessments=assessments,
            mode=mode,
            computed_at=time.time(),
            policy_version=config.POLICY_VERSION,
            pipeline_version=config.PIPELINE_VERSION,
            note=note,
            fallback_roles=sorted(degraded_roles),
        )

    def _compute_fallback(self, error: str = "") -> Snapshot:
        """Run the rules-only fallback ranker."""
        assessments = fallback.fallback_rank()
        return Snapshot(
            assessments=assessments,
            mode=MODE_FALLBACK,
            computed_at=time.time(),
            policy_version=f"{config.POLICY_VERSION}+fallback",
            pipeline_version=config.PIPELINE_VERSION,
            note=(
                "the intelligent path is unavailable, so the rules-only "
                "fallback ranker produced this queue"
            ),
            error=error,
        )

    def _as_mode(
        self, snap: Snapshot, mode: str, note: str = "", error: str = ""
    ) -> Snapshot:
        return Snapshot(
            assessments=snap.assessments,
            mode=mode,
            computed_at=snap.computed_at,
            policy_version=snap.policy_version,
            pipeline_version=snap.pipeline_version,
            note=note or snap.note,
            error=error or snap.error,
        )

    # -- reads -----------------------------------------------------------

    def assessment(self, dma_id: str, force: bool = False) -> FusedAssessment | None:
        """One DMA's assessment, recomputed fresh if the cache is cold."""
        snap = self.compute(force=force)
        for assessment in snap.assessments:
            if assessment.dma_id == dma_id:
                return assessment
        return None

    def stats(self) -> dict:
        with self._lock:
            return dict(self._stats)

    def invalidate(self) -> None:
        with self._lock:
            self._snapshot = None


# A single service instance for the process. The FastAPI app mounts this.
SERVICE = RankingService()


def queue(force: bool = False) -> dict:
    return SERVICE.compute(force=force).to_dict()


def assessment(dma_id: str, force: bool = False) -> dict | None:
    result = SERVICE.assessment(dma_id, force=force)
    return result.to_dict() if result else None


def snapshot_detail(dma_id: str) -> dict | None:
    """One DMA in detail, plus the context an operator needs around it."""
    result = SERVICE.assessment(dma_id)
    if not result:
        return None

    master = storage.query_one(
        "SELECT * FROM dma_master WHERE dma_id = ?", (dma_id,)
    )
    metrics = storage.query(
        "SELECT ts, metered_consumption_kl, night_flow_kl_h, inflow_kl, "
        "data_quality_flags, source FROM dma_metrics WHERE dma_id = ? "
        "ORDER BY ts",
        (dma_id,),
    )
    series = []
    for row in metrics:
        inflow = row.get("inflow_kl")
        consumption = row.get("metered_consumption_kl")
        loss = None
        if inflow is not None and consumption is not None:
            loss = round(float(inflow) - float(consumption), 1)
        series.append({
            "ts": row["ts"],
            "inflow_kl": inflow,
            "metered_consumption_kl": consumption,
            "night_flow_kl_h": row.get("night_flow_kl_h"),
            "apparent_loss_kl": loss,
            "data_quality_flags": row.get("data_quality_flags"),
            "source": row.get("source"),
        })

    work_orders = storage.query(
        "SELECT * FROM work_orders WHERE dma_id = ? ORDER BY opened_at DESC",
        (dma_id,),
    )
    sites = storage.query(
        "SELECT * FROM critical_sites WHERE dma_id = ? ORDER BY site_id", (dma_id,)
    )
    feed = storage.query(
        "SELECT * FROM feed_status WHERE dma_id = ? ORDER BY sensor_id", (dma_id,)
    )

    return {
        "assessment": result.to_dict(),
        "dma": master,
        "series": series,
        "work_orders": work_orders,
        "critical_sites": sites,
        "feed_status": feed,
    }
