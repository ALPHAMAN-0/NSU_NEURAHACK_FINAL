"""FastAPI application for the NRW Command Platform.

Endpoints are grouped by what they are for:

  /api/health          liveness and readiness, with the data-pack state
  /api/metrics         counters for the observability requirement
  /api/queue           the ranked operator queue (the load-test path)
  /api/dma/{id}        one DMA in detail: assessment, series, evidence
  /api/map             DMA polygons + centroids for the SVG map
  /api/cases           case workflow
  /api/cases/{id}/audit  audit export
  /api/scenarios       list / replay / reset the scenario bundles
  /api/ingest          reject log and ingest statistics
  /api/crews           crew availability, for the dispatch constraint

Two things are deliberate and worth stating, because they are what the
problem statement asks for and they are easy to get wrong:

  1. THE QUEUE ALWAYS ANSWERS. If fusion fails, the rules-only fallback
     answers. If that fails too, the last good snapshot answers. The
     response carries the MODE so the UI can badge it honestly. The
     platform does not go dark while a crew waits.

  2. NOTHING AUTO-DISPATCHES. An assessment can say "acoustic survey" but
     the only thing that moves a case is a human calling the case
     endpoints. There is no endpoint that assigns a crew by itself, and
     the confidence gate is enforced on the API side too.
"""

from __future__ import annotations

import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import config, storage
from ..fusion import policy
from . import cases as case_service
from . import ranking
from . import scenarios as scenario_service

logging.basicConfig(
    level=os.environ.get("NRW_LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("nrw.api")

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

_start_time = time.time()

# Counters exposed at /api/metrics. Plain ints in memory: enough for the
# observability requirement, and they survive the request that increments
# them without needing a metrics backend.
COUNTERS: dict[str, int] = {
    "requests_total": 0,
    "errors_total": 0,
    "queue_requests_total": 0,
    "queue_cache_hits": 0,
    "queue_cache_misses": 0,
    "case_writes_total": 0,
    "scenario_replays_total": 0,
}


def bump(name: str, amount: int = 1) -> None:
    COUNTERS[name] = COUNTERS.get(name, 0) + amount


# --------------------------------------------------------------------------
# Request bodies
# --------------------------------------------------------------------------


class OpenCaseBody(BaseModel):
    dma_id: str = Field(..., min_length=1, max_length=32)
    title: str = Field(..., min_length=1, max_length=200)
    actor: str = Field("control_room_coordinator", max_length=64)
    owner_role: str = Field("", max_length=64)
    next_step: str = Field("", max_length=64)
    priority_score: float = 0.0
    confidence: float = 0.0
    risk_patterns: list[str] = Field(default_factory=list)
    linked_wo_id: str = Field("", max_length=32)
    linked_report_ids: list[str] = Field(default_factory=list)


class AssignBody(BaseModel):
    owner_role: str = Field(..., min_length=1, max_length=64)
    owner_name: str = Field("", max_length=80)
    actor: str = Field("control_room_coordinator", max_length=64)
    note: str = Field("", max_length=500)


class AckBody(BaseModel):
    actor: str = Field("crew_lead_night", max_length=64)
    owner_name: str = Field("", max_length=80)
    note: str = Field("", max_length=500)


class EscalateBody(BaseModel):
    actor: str = Field("control_room_coordinator", max_length=64)
    to_owner_role: str = Field("", max_length=64)
    note: str = Field("", max_length=500)


class ResolveBody(BaseModel):
    actor: str = Field("nrw_analyst", max_length=64)
    note: str = Field(..., min_length=1, max_length=1000)
    linked_wo_id: str = Field("", max_length=32)


class CloseBody(BaseModel):
    actor: str = Field("control_room_coordinator", max_length=64)
    note: str = Field(..., min_length=1, max_length=1000)


class FalsePositiveBody(BaseModel):
    reason: str = Field(..., min_length=8, max_length=1000)
    actor: str = Field("nrw_analyst", max_length=64)


class NextStepBody(BaseModel):
    next_step: str = Field(..., min_length=1, max_length=64)
    actor: str = Field("control_room_coordinator", max_length=64)
    note: str = Field("", max_length=500)


# --------------------------------------------------------------------------
# App
# --------------------------------------------------------------------------


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Prepare the database on startup.

    The baseline is loaded only if the database is empty. An operator who
    restarts the container must not lose the scenario overlays or the
    cases they have opened, so the loader never runs against a populated
    database without an explicit reset.
    """
    try:
        storage.get_conn()
        existing = storage.query_one("SELECT COUNT(*) AS n FROM dma_master")
        if existing and int(existing["n"]) == 0:
            logger.info("database is empty; loading the Data_Pack baseline")
            counts = _load_baseline()
            logger.info("baseline loaded: %s", counts)
        else:
            logger.info(
                "database already populated (%s DMAs); keeping existing state",
                existing["n"] if existing else 0,
            )
    except Exception as exc:  # noqa: BLE001 - the app must still start
        logger.error("startup data load failed: %s", exc)
    yield


app = FastAPI(
    title="NRW Command Platform",
    description=(
        "Water loss and leak prioritisation for a city water utility. "
        "Ranks DMA investigations under crew constraints, fuses multiple "
        "signal types, and keeps working when data is late or contradictory."
    ),
    version=config.PIPELINE_VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def count_requests(request, call_next):
    bump("requests_total")
    try:
        response = await call_next(request)
    except Exception:
        bump("errors_total")
        raise
    if response.status_code >= 500:
        bump("errors_total")
    return response


def _load_baseline() -> dict[str, int]:
    from ..ingest import loader

    return loader.load_all(extend_history=True)


def _case_error(exc: case_service.CaseError) -> JSONResponse:
    status = 400 if exc.code not in ("unknown_case", "unknown_dma") else 404
    return JSONResponse(status_code=status, content=exc.to_dict())


# --------------------------------------------------------------------------
# Health and metrics
# --------------------------------------------------------------------------


@app.get("/api/health")
def health() -> dict:
    """Health check. Reports the state of every dependency it knows about.

    `ready` is false when the baseline is missing, because a queue with no
    DMAs in it is not a usable platform even though the process is alive.
    """
    checks: dict[str, Any] = {}
    ok = True

    try:
        row = storage.query_one("SELECT COUNT(*) AS n FROM dma_master")
        dma_count = int(row["n"]) if row else 0
        checks["database"] = {"ok": dma_count > 0, "dmas": dma_count}
        ok = ok and dma_count > 0
    except Exception as exc:  # noqa: BLE001
        checks["database"] = {"ok": False, "error": str(exc)}
        ok = False

    try:
        checks["data_pack"] = {
            "ok": config.DATA_PACK.is_dir(),
            "path": str(config.DATA_PACK),
        }
        ok = ok and config.DATA_PACK.is_dir()
    except Exception as exc:  # noqa: BLE001
        checks["data_pack"] = {"ok": False, "error": str(exc)}
        ok = False

    try:
        snap = ranking.SERVICE.compute()
        checks["ranking"] = {
            "ok": True,
            "mode": snap.mode,
            "queue_size": len(snap.assessments),
        }
    except Exception as exc:  # noqa: BLE001
        checks["ranking"] = {"ok": False, "error": str(exc)}
        ok = False

    return {
        "status": "ok" if ok else "degraded",
        "ready": ok,
        "uptime_seconds": round(time.time() - _start_time, 1),
        "platform_now": config.PLATFORM_NOW,
        "policy_version": config.POLICY_VERSION,
        "pipeline_version": config.PIPELINE_VERSION,
        "checks": checks,
    }


@app.get("/api/metrics")
def metrics() -> dict:
    """Plain counters. Enough to show the platform is being observed."""
    snap = ranking.SERVICE.compute()
    return {
        "counters": dict(COUNTERS),
        "ranking": ranking.SERVICE.stats(),
        "mode": snap.mode,
        "queue_size": len(snap.assessments),
        "uptime_seconds": round(time.time() - _start_time, 1),
        "policy_version": config.POLICY_VERSION,
        "pipeline_version": config.PIPELINE_VERSION,
    }


@app.get("/api/metrics/prometheus", response_class=PlainTextResponse)
def metrics_prometheus() -> str:
    """Prometheus text exposition of the same counters."""
    lines = [
        "# HELP nrw_uptime_seconds Seconds since the API started.",
        "# TYPE nrw_uptime_seconds gauge",
        f"nrw_uptime_seconds {round(time.time() - _start_time, 1)}",
    ]
    for name, value in COUNTERS.items():
        metric = f"nrw_{name}"
        lines.append(f"# TYPE {metric} counter")
        lines.append(f"{metric} {value}")
    lines.append("# TYPE nrw_queue_size gauge")
    lines.append(f"nrw_queue_size {len(ranking.SERVICE.compute().assessments)}")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# The queue -- the load-test path
# --------------------------------------------------------------------------


@app.get("/api/queue")
def get_queue(force: bool = Query(False)) -> dict:
    """The ranked operator queue.

    ``force=true`` bypasses the snapshot cache. The load test uses the
    cached path; the demo uses force when the operator has just replayed
    a scenario and wants the fresh ranking immediately.
    """
    bump("queue_requests_total")
    before = ranking.SERVICE.stats()
    snap = ranking.SERVICE.compute(force=force)
    after = ranking.SERVICE.stats()
    if after.get("full", 0) + after.get("fallback", 0) > before.get("full", 0) + before.get("fallback", 0):
        bump("queue_cache_misses")
    else:
        bump("queue_cache_hits")
    return snap.to_dict()


@app.get("/api/dma/{dma_id}")
def get_dma(dma_id: str, force: bool = Query(False)) -> dict:
    """One DMA in detail."""
    detail = ranking.snapshot_detail(dma_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"unknown DMA {dma_id!r}")
    if force:
        detail["assessment"] = ranking.assessment(dma_id, force=True).to_dict()
    return detail


@app.get("/api/map")
def get_map() -> dict:
    """DMA geometry, centroids, landmarks and critical sites for the map.

    The map is meant to be an OPERATOR view, so each centroid carries the
    same three things the queue carries -- priority, confidence and the
    review/degraded flags -- rather than only a position. The client can
    therefore mark a DMA as "held for a human" or "degraded" without a
    second request, and the map cannot disagree with the queue.
    """
    dmas = storage.query("SELECT * FROM dma_master ORDER BY dma_id")
    boundaries = storage.query("SELECT * FROM dma_boundaries")
    sites = storage.query("SELECT * FROM critical_sites")
    landmarks = storage.query(
        "SELECT landmark_id, landmark, dma_id, lat, lon "
        "FROM landmark_gazetteer ORDER BY landmark_id"
    )
    snap = ranking.SERVICE.compute()

    scores = {a.dma_id: a for a in snap.assessments}
    features = []
    for boundary in boundaries:
        import json

        try:
            geometry = json.loads(boundary["geojson"])
        except (TypeError, ValueError):
            continue
        dma_id = boundary.get("dma_id")
        assessment = scores.get(dma_id)
        features.append({
            "dma_id": dma_id,
            "name": boundary.get("name"),
            "geometry": geometry,
            "priority_score": assessment.priority_score if assessment else None,
            "confidence": assessment.confidence if assessment else None,
            "rank": assessment.rank if assessment else None,
            "degraded": assessment.degraded if assessment else None,
            "review_required": assessment.review_required if assessment else None,
        })

    centres = []
    for d in dmas:
        assessment = scores.get(d["dma_id"])
        centres.append({
            "dma_id": d["dma_id"],
            "name": d.get("name"),
            "zone_code": d.get("zone_code"),
            "lat": d.get("centroid_lat"),
            "lon": d.get("centroid_lon"),
            "population_est": d.get("population_est"),
            "priority_score": assessment.priority_score if assessment else None,
            "confidence": assessment.confidence if assessment else None,
            "rank": assessment.rank if assessment else None,
            "degraded": assessment.degraded if assessment else None,
            "review_required": assessment.review_required if assessment else None,
            "next_step": assessment.next_step if assessment else None,
            # Whether this DMA has a measured polygon. Only 2 of the 8
            # DMAs in the starter pack do, and the map says so rather
            # than inventing a boundary for the other 6.
            "has_boundary": any(
                f["dma_id"] == d["dma_id"] for f in features
            ),
        })

    return {
        "mode": snap.mode,
        "centres": centres,
        "features": features,
        "critical_sites": sites,
        "landmarks": landmarks,
        # The bounding box, so the client can draw the context layers
        # (the graticule, the scale bar) without re-deriving the extent
        # from the centroids.
        "extent": {
            "min_lat": min((c["lat"] for c in centres if c["lat"] is not None), default=None),
            "max_lat": max((c["lat"] for c in centres if c["lat"] is not None), default=None),
            "min_lon": min((c["lon"] for c in centres if c["lon"] is not None), default=None),
            "max_lon": max((c["lon"] for c in centres if c["lon"] is not None), default=None),
        },
    }


@app.get("/api/crews")
def get_crews() -> dict:
    """Crew availability -- the constraint the ranking has to respect."""
    crews = storage.query("SELECT * FROM crews ORDER BY crew_id")
    return {
        "crews": crews,
        "total": len(crews),
        "available": sum(
            1 for c in crews if (c.get("status") or "").lower() in ("available", "on_duty")
        ),
    }


# --------------------------------------------------------------------------
# Cases
# --------------------------------------------------------------------------


@app.get("/api/cases")
def get_cases(status: str = Query("", max_length=32)) -> dict:
    found = case_service.list_cases(status or None)
    return {
        "cases": [c.to_dict() for c in found],
        "counts": case_service.case_counts(),
        "owner_roles": list(case_service.OWNER_ROLES),
    }


@app.post("/api/cases", status_code=201)
def post_case(body: OpenCaseBody) -> dict:
    try:
        case = case_service.open_case(
            dma_id=body.dma_id,
            title=body.title,
            actor=body.actor,
            owner_role=body.owner_role,
            next_step=body.next_step,
            priority_score=body.priority_score,
            confidence=body.confidence,
            risk_patterns=body.risk_patterns,
            linked_wo_id=body.linked_wo_id,
            linked_report_ids=body.linked_report_ids,
        )
    except case_service.CaseError as exc:
        return _case_error(exc)
    bump("case_writes_total")
    return case.to_dict()


@app.get("/api/cases/{case_id}")
def get_case(case_id: str) -> dict:
    case = case_service.get_case(case_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"unknown case {case_id!r}")
    return case.to_dict()


def _apply_case(case_id: str, fn, *args, **kwargs) -> dict:
    try:
        case = fn(case_id, *args, **kwargs)
    except case_service.CaseError as exc:
        return _case_error(exc)
    bump("case_writes_total")
    return case.to_dict()


@app.post("/api/cases/{case_id}/assign")
def post_assign(case_id: str, body: AssignBody) -> dict:
    return _apply_case(
        case_id,
        case_service.assign,
        body.owner_role,
        body.owner_name,
        body.actor,
        body.note,
    )


@app.post("/api/cases/{case_id}/acknowledge")
def post_acknowledge(case_id: str, body: AckBody) -> dict:
    return _apply_case(
        case_id, case_service.acknowledge, body.actor, body.owner_name, body.note
    )


@app.post("/api/cases/{case_id}/escalate")
def post_escalate(case_id: str, body: EscalateBody) -> dict:
    return _apply_case(
        case_id,
        case_service.escalate,
        body.actor,
        body.to_owner_role,
        body.note,
    )


@app.post("/api/cases/{case_id}/resolve")
def post_resolve(case_id: str, body: ResolveBody) -> dict:
    return _apply_case(
        case_id, case_service.resolve, body.actor, body.note, body.linked_wo_id
    )


@app.post("/api/cases/{case_id}/close")
def post_close(case_id: str, body: CloseBody) -> dict:
    return _apply_case(case_id, case_service.close, body.actor, body.note)


@app.post("/api/cases/{case_id}/false-positive")
def post_false_positive(case_id: str, body: FalsePositiveBody) -> dict:
    return _apply_case(
        case_id, case_service.mark_false_positive, body.reason, body.actor
    )


@app.post("/api/cases/{case_id}/next-step")
def post_next_step(case_id: str, body: NextStepBody) -> dict:
    return _apply_case(
        case_id, case_service.set_next_step, body.next_step, body.actor, body.note
    )


@app.get("/api/cases/{case_id}/audit")
def get_case_audit(case_id: str) -> dict:
    """The audit trail for one case (DLV-13)."""
    try:
        return case_service.export_audit(case_id)
    except case_service.CaseError as exc:
        return _case_error(exc)


@app.get("/api/audit/export")
def get_audit_export() -> dict:
    """Every case with its full history."""
    return case_service.export_audit()


# --------------------------------------------------------------------------
# Scenarios
# --------------------------------------------------------------------------


@app.get("/api/scenarios")
def get_scenarios() -> dict:
    return {
        "scenarios": scenario_service.list_scenarios(),
        "status": scenario_service.status(),
    }


@app.post("/api/scenarios/{scenario_id}/replay")
def post_scenario_replay(scenario_id: str) -> dict:
    try:
        result = scenario_service.replay(scenario_id)
    except scenario_service.ScenarioError as exc:
        return JSONResponse(status_code=404, content=exc.to_dict())
    bump("scenario_replays_total")
    # A replay changes the data, so the cached ranking is stale.
    ranking.SERVICE.invalidate()
    return result


@app.post("/api/scenarios/replay")
def post_scenarios_replay(ids: list[str] = Query(default=[])) -> dict:
    try:
        result = scenario_service.replay_all(ids)
    except scenario_service.ScenarioError as exc:
        return JSONResponse(status_code=404, content=exc.to_dict())
    bump("scenario_replays_total")
    ranking.SERVICE.invalidate()
    return result


@app.post("/api/scenarios/reset")
def post_scenario_reset() -> dict:
    result = scenario_service.reset()
    ranking.SERVICE.invalidate()
    return result


# --------------------------------------------------------------------------
# Ingest observability
# --------------------------------------------------------------------------


@app.get("/api/ingest/rejects")
def get_rejects(limit: int = Query(200, ge=1, le=2000)) -> dict:
    """The reject log (DAT-03). No raw rows, only reason codes."""
    rows = storage.query(
        "SELECT ts, source_file, row_number, entity, reason_code, field, detail "
        "FROM ingest_rejects ORDER BY id DESC LIMIT ?",
        (limit,),
    )
    counts = storage.query(
        "SELECT reason_code, COUNT(*) AS n FROM ingest_rejects "
        "GROUP BY reason_code ORDER BY n DESC"
    )
    return {"rejects": rows, "by_reason": counts, "total": sum(c["n"] for c in counts)}


@app.get("/api/ingest/stats")
def get_ingest_stats() -> dict:
    """Row counts per table, split by source.

    The split matters: the data note must report how much history was
    GENERATED, and the platform must never let generated rows be mistaken
    for the starter pack.
    """
    out: dict[str, Any] = {}
    for table in (
        "dma_master",
        "dma_metrics",
        "citizen_reports",
        "work_orders",
        "pressure_events",
        "critical_sites",
        "crews",
        "landmark_gazetteer",
        "dma_boundaries",
        "feed_status",
    ):
        rows = storage.query(
            f"SELECT source, COUNT(*) AS n FROM {table} GROUP BY source"
        )
        out[table] = {r["source"] or "unknown": r["n"] for r in rows}
    return {"tables": out, "policy_version": config.POLICY_VERSION}


@app.get("/api/fusion/events")
def get_fusion_events(limit: int = Query(100, ge=1, le=2000)) -> dict:
    """The fusion decision log (DLV / observability)."""
    rows = storage.query(
        "SELECT * FROM fusion_events ORDER BY id DESC LIMIT ?", (limit,)
    )
    for row in rows:
        row["patterns"] = storage.jload(row.get("patterns"), [])
        row["conflicts"] = storage.jload(row.get("conflicts"), [])
    return {"events": rows, "total": len(rows)}


@app.post("/api/refresh")
def post_refresh() -> dict:
    """Recompute the ranking and log the decision to the fusion event log."""
    ranking.SERVICE.invalidate()
    snap = ranking.SERVICE.compute(force=True)
    return snap.to_dict()


# --------------------------------------------------------------------------
# Static UI
# --------------------------------------------------------------------------

if WEB_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


@app.get("/")
def index() -> Any:
    if (WEB_DIR / "index.html").is_file():
        return FileResponse(str(WEB_DIR / "index.html"))
    return JSONResponse(
        {
            "platform": "NRW Command Platform",
            "ui": "not built yet",
            "api": "/api/health, /api/queue, /api/cases, /api/scenarios",
        }
    )


def serve() -> None:
    """Launch the API server.

    MEASURED on this host: a single socket cannot cover both address
    families. Binding ``127.0.0.1`` is IPv4-only, so a browser that
    resolves ``localhost`` to ``::1`` cannot connect -- the request fails
    before IPv4 is tried. Binding ``::`` is IPv6-only here, so
    ``127.0.0.1`` is then refused. Neither single bind serves both.

    So the default is to open **two** listening sockets -- one on each
    family -- in the same process. ``localhost`` then works whichever way
    the browser resolves it, and ``127.0.0.1`` keeps working for the
    health check and the load harness.

    ``NRW_HOST`` still overrides everything: set it to ``127.0.0.1`` to
    keep the server off the network, or to ``0.0.0.0`` to expose it.
    """
    import socket
    import threading

    import uvicorn

    port = int(os.environ.get("NRW_PORT", "8000"))
    log_level = os.environ.get("NRW_LOG_LEVEL", "info").lower()
    override = os.environ.get("NRW_HOST")

    def _run(host: str) -> None:
        uvicorn.run(
            "app.api.main:app",
            host=host,
            port=port,
            log_level=log_level,
        )

    if override:
        _run(override)
        return

    # Does this host have a usable IPv6 loopback?
    have_v6 = False
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as probe:
            probe.bind(("::1", 0))
        have_v6 = True
    except OSError:
        have_v6 = False

    if not have_v6:
        _run("127.0.0.1")
        return

    # Two servers, one process: the IPv4 one in the foreground so Ctrl+C
    # stops the whole thing, the IPv6 one on a daemon thread.
    v6 = threading.Thread(target=_run, args=("::1",), daemon=True)
    v6.start()
    _run("127.0.0.1")


if __name__ == "__main__":
    serve()
