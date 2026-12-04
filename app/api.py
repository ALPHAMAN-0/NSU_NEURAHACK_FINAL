"""FastAPI backend for Water Loss & Leak Prioritization Command Platform.

Run with: `python -m app` (or `uvicorn app.api:app --host 0.0.0.0 --port 8000 --workers 1`).
"""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel

from app.cases import DuplicateCaseError, case_metrics, create_case, export_all_audit, get_case_audit, list_cases, transition_case
from app.contract import OBS_PUBLIC_COLS, POLICY_VERSION
from app.db import as_of, get_connection, get_faults, init_schema, set_fault
from app.fusion import fusion_metrics, recompute_and_persist
from app.ingest import ingest_counts, replay_scenario, reset_and_load_baseline
from app.resilience import build_health_report, read_materialized_queue
from app.safe_language import sanitize_work_order_type_label
from roles.impact import get_crew_capacity_snapshot

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_UI_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui", "index.html")

logging.basicConfig(level=logging.INFO, format="%(message)s")
_LOG = logging.getLogger("nrw_api")

_LAT_BUCKETS_MS = (5.0, 15.0, 30.0, 60.0, 150.0, 500.0)
_HTTP_STATS: dict[str, Any] = {
    "requests_total": 0,
    "errors_total": 0,
    "lat_sum_ms": 0.0,
    "lat_count": 0,
    "buckets": {b: 0 for b in _LAT_BUCKETS_MS},
    "inf_bucket": 0,
}


_INITIALIZED_DB_PATHS: set[str] = set()
_QUEUE_CACHE: dict[str, Any] = {"payload": None, "ts": 0.0}


def _refresh_queue_cache(con) -> dict[str, Any]:
    payload = read_materialized_queue(con, limit=100)
    _QUEUE_CACHE["payload"] = payload
    _QUEUE_CACHE["ts"] = time.time()
    return payload


def _ensure_ready() -> None:
    db_key = os.getenv("NRW_DB_PATH") or "default"
    if db_key in _INITIALIZED_DB_PATHS:
        return
    con = get_connection(configure_wal=True)
    try:
        init_schema(con)
        cnt = con.execute("SELECT COUNT(*) AS c FROM dmas").fetchone()["c"]
        if cnt == 0:
            reset_and_load_baseline(con)
            recompute_and_persist(con)
        elif con.execute("SELECT COUNT(*) AS c FROM fusion_decisions").fetchone()["c"] == 0:
            recompute_and_persist(con)
        _refresh_queue_cache(con)
        _INITIALIZED_DB_PATHS.add(db_key)
    finally:
        con.close()


def _get_db():
    _ensure_ready()
    return get_connection(configure_wal=False)


app = FastAPI(title="NeuraHack 2026 — NRW & Leak Prioritization Command Platform", version=POLICY_VERSION)


@app.on_event("startup")
def _startup() -> None:
    _INITIALIZED_DB_PATHS.clear()
    _ensure_ready()


@app.middleware("http")
async def _observe_http(request: Request, call_next):
    t0 = time.perf_counter()
    status = 500
    try:
        resp = await call_next(request)
        status = resp.status_code
        return resp
    finally:
        ms = (time.perf_counter() - t0) * 1000.0
        _HTTP_STATS["requests_total"] += 1
        if status >= 400:
            _HTTP_STATS["errors_total"] += 1
        _HTTP_STATS["lat_sum_ms"] += ms
        _HTTP_STATS["lat_count"] += 1
        for b in _LAT_BUCKETS_MS:
            if ms <= b:
                _HTTP_STATS["buckets"][b] += 1
        _HTTP_STATS["inf_bucket"] += 1
        if not request.url.path.startswith("/metrics"):
            _LOG.info(json.dumps({"evt": "http", "method": request.method, "path": request.url.path, "status": status, "ms": round(ms, 2)}))


class CaseCreateReq(BaseModel):
    dma_id: str
    owner_role: str = "control_room_coordinator"
    assigned_crew_id: str | None = None
    next_step: str = "Acoustic survey — verify suspected loss before excavation"
    notes: str | None = None


class CaseTransitionReq(BaseModel):
    action: str
    actor: str = "control_room_coordinator"
    payload: dict[str, Any] = {}


class ReplayReq(BaseModel):
    scenario: str


class FaultReq(BaseModel):
    component: str
    mode: str


@app.get("/", response_class=HTMLResponse)
def ui_home() -> HTMLResponse:
    with open(_UI_PATH, "r", encoding="utf-8") as f:
        return HTMLResponse(f.read())


@app.get("/health")
def health() -> dict[str, Any]:
    con = _get_db()
    try:
        return build_health_report(con)
    finally:
        con.close()


@app.get("/metrics", response_class=PlainTextResponse)
def metrics() -> PlainTextResponse:
    con = _get_db()
    try:
        rep = build_health_report(con)
        ing = ingest_counts()
        fmet = fusion_metrics()
        cmet = case_metrics()
        rej_db = con.execute("SELECT COUNT(*) AS c FROM ingest_rejections").fetchone()["c"]
        obs_db = con.execute("SELECT COUNT(*) AS c FROM observations WHERE source != 'extended_baseline'").fetchone()["c"]
    finally:
        con.close()

    lines = [
        "# HELP http_requests_total Total HTTP requests handled.",
        "# TYPE http_requests_total counter",
        f"http_requests_total {_HTTP_STATS['requests_total']}",
        "# HELP http_errors_total Total HTTP >=400 responses.",
        "# TYPE http_errors_total counter",
        f"http_errors_total {_HTTP_STATS['errors_total']}",
        "# HELP http_request_duration_ms Request latency histogram in milliseconds.",
        "# TYPE http_request_duration_ms histogram",
    ]
    for b in _LAT_BUCKETS_MS:
        lines.append(f'http_request_duration_ms_bucket{{le="{b}"}} {_HTTP_STATS["buckets"][b]}')
    lines.extend(
        [
            f'http_request_duration_ms_bucket{{le="+Inf"}} {_HTTP_STATS["inf_bucket"]}',
            f"http_request_duration_ms_sum {_HTTP_STATS['lat_sum_ms']:.3f}",
            f"http_request_duration_ms_count {_HTTP_STATS['lat_count']}",
            "# HELP ingest_ok_total Valid records ingested.",
            "# TYPE ingest_ok_total counter",
            f"ingest_ok_total {max(ing['ok'], obs_db)}",
            "# HELP ingest_rejected_total Invalid records rejected and logged.",
            "# TYPE ingest_rejected_total counter",
            f"ingest_rejected_total {max(ing['rejected'], rej_db)}",
            "# HELP role_failure_total Role evaluation fallbacks triggered.",
            "# TYPE role_failure_total counter",
            f"role_failure_total {fmet['role_failures']}",
            "# HELP fusion_conflict_total Cross-signal conflicts flagged.",
            "# TYPE fusion_conflict_total counter",
            f"fusion_conflict_total {fmet['conflicts']}",
            "# HELP case_transition_total Case workflow transitions recorded.",
            "# TYPE case_transition_total counter",
            f"case_transition_total {cmet['transitions']}",
            "# HELP degraded_dma_count DMAs currently stale or offline.",
            "# TYPE degraded_dma_count gauge",
            f"degraded_dma_count {rep['degraded_dma_count']}",
        ]
    )
    return PlainTextResponse("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")


@app.get("/queue")
def get_queue(limit: int = Query(20, ge=1, le=100)) -> dict[str, Any]:
    _ensure_ready()
    cached = _QUEUE_CACHE.get("payload")
    if cached is not None:
        faults = cached.get("faults") or {}
        if faults.get("db") == "down":
            out = dict(cached)
            out["items"] = list(cached["items"])[:limit]
            out["stale_snapshot"] = True
            out["snapshot_age_s"] = round(max(0.0, time.time() - float(_QUEUE_CACHE.get("ts") or time.time())), 2)
            out["degraded_reason"] = "db_fault_serving_cached_snapshot"
            return out
        out = dict(cached)
        out["items"] = list(cached["items"])[:limit]
        return out
    con = _get_db()
    try:
        return _refresh_queue_cache(con)
    finally:
        con.close()


@app.get("/crews")
def get_crews() -> dict[str, Any]:
    con = _get_db()
    try:
        cur = as_of(con)
        return {"as_of": cur, **get_crew_capacity_snapshot(con, cur)}
    finally:
        con.close()


@app.get("/dma/{dma_id}")
def get_dma_detail(dma_id: str) -> dict[str, Any]:
    con = _get_db()
    try:
        dma = con.execute(
            "SELECT dma_id, name, zone_code, centroid_lat, centroid_lon, population_est, pipe_km_est, parent_dma_id, has_geometry "
            "FROM dmas WHERE dma_id = ?",
            (dma_id,),
        ).fetchone()
        if not dma:
            raise HTTPException(status_code=404, detail=f"Unknown DMA: {dma_id}")

        cols = ", ".join(OBS_PUBLIC_COLS)
        obs = [
            dict(r)
            for r in con.execute(
                f"SELECT {cols} FROM observations WHERE dma_id = ? ORDER BY ts DESC LIMIT 12",
                (dma_id,),
            ).fetchall()
        ]
        flags = [
            dict(r)
            for r in con.execute(
                "SELECT dma_id, applied_at, flags_json, source FROM dma_flags WHERE dma_id = ? ORDER BY applied_at DESC",
                (dma_id,),
            ).fetchall()
        ]
        pstat = con.execute(
            "SELECT dma_id, sensor_id, feed_status, last_live_at, applied_at, global_ingest_status "
            "FROM pressure_status WHERE dma_id = ?",
            (dma_id,),
        ).fetchone()
        pevents = [
            dict(r)
            for r in con.execute(
                "SELECT event_id, dma_id, ts_start, ts_end, severity, pressure_kpa, sensor_id, feed_status "
                "FROM pressure_events WHERE dma_id = ? ORDER BY ts_start DESC",
                (dma_id,),
            ).fetchall()
        ]
        sites = [
            dict(r)
            for r in con.execute(
                "SELECT site_id, name, site_type, dma_id, lat, lon FROM critical_sites WHERE dma_id = ?",
                (dma_id,),
            ).fetchall()
        ]
        wos = []
        for r in con.execute(
            "SELECT wo_id, dma_id, opened_at, type, status, priority_hint, sla_hours_remaining, assignee_role, assigned_crew_id, closed_at, resolution_code, notes "
            "FROM work_orders WHERE dma_id = ? ORDER BY opened_at DESC",
            (dma_id,),
        ).fetchall():
            wd = dict(r)
            wd["type_label"] = sanitize_work_order_type_label(wd["type"])
            wos.append(wd)
        reps = [
            dict(r)
            for r in con.execute(
                "SELECT report_id, ts, channel, dma_id, landmark, lang_label, lang_detected, text, duplicate_of, cluster_id, semantic_ambiguous, ambiguity_flag, review_required "
                "FROM reports WHERE dma_id = ? ORDER BY ts DESC",
                (dma_id,),
            ).fetchall()
        ]
        roles = [
            dict(r)
            for r in con.execute(
                "SELECT role, available, score, confidence, pattern, evidence_json, meta_json, ts "
                "FROM role_outputs WHERE dma_id = ? ORDER BY id DESC LIMIT 4",
                (dma_id,),
            ).fetchall()
        ]
        fdec = con.execute("SELECT payload_json FROM fusion_decisions WHERE dma_id = ?", (dma_id,)).fetchone()
        return {
            "dma": dict(dma),
            "decision": json.loads(fdec["payload_json"]) if fdec else None,
            "observations": obs,
            "dma_flags": flags,
            "pressure_status": dict(pstat) if pstat else None,
            "pressure_events": pevents,
            "critical_sites": sites,
            "work_orders": wos,
            "reports": reps,
            "role_outputs": roles,
        }
    finally:
        con.close()


@app.get("/reports/unassigned")
def get_unassigned_reports() -> dict[str, Any]:
    con = _get_db()
    try:
        rows = [
            dict(r)
            for r in con.execute(
                "SELECT report_id, ts, channel, dma_id, dma_id_hint, landmark, lang_label, lang_detected, "
                "text, duplicate_of, semantic_ambiguous, ambiguity_flag, review_required, source "
                "FROM reports WHERE dma_id IS NULL OR ambiguity_flag = 1 OR semantic_ambiguous = 1 "
                "ORDER BY ts DESC"
            ).fetchall()
        ]
        return {"count": len(rows), "items": rows}
    finally:
        con.close()


@app.get("/ingest/rejections")
def get_ingest_rejections() -> dict[str, Any]:
    con = _get_db()
    try:
        rows = [
            dict(r)
            for r in con.execute(
                "SELECT id, source_file, row_no, reason, raw_json, ts FROM ingest_rejections ORDER BY id ASC"
            ).fetchall()
        ]
        return {"count": len(rows), "items": rows}
    finally:
        con.close()


@app.get("/cases")
def api_list_cases() -> dict[str, Any]:
    con = _get_db()
    try:
        items = list_cases(con)
        return {"count": len(items), "items": items}
    finally:
        con.close()


@app.post("/cases")
def api_create_case(req: CaseCreateReq) -> dict[str, Any]:
    con = _get_db()
    try:
        if get_faults(con).get("db") == "down":
            raise HTTPException(status_code=503, detail="Database unavailable (simulated fault) — read-only snapshot active")
        res = create_case(
            con,
            dma_id=req.dma_id,
            owner_role=req.owner_role,
            assigned_crew_id=req.assigned_crew_id,
            next_step=req.next_step,
            notes=req.notes,
        )
        _refresh_queue_cache(con)
        _LOG.info(json.dumps({"evt": "case_transition", "case_id": res["case_id"], "from": None, "to": res["status"], "actor": req.owner_role}))
        return res
    except DuplicateCaseError as exc:
        raise HTTPException(status_code=409, detail={"error": str(exc), "existing_case_id": exc.existing_case_id})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        con.close()


@app.post("/cases/{case_id}/transition")
def api_transition_case(case_id: str, req: CaseTransitionReq) -> dict[str, Any]:
    con = _get_db()
    try:
        if get_faults(con).get("db") == "down":
            raise HTTPException(status_code=503, detail="Database unavailable (simulated fault) — read-only snapshot active")
        prev = con.execute("SELECT status FROM cases WHERE case_id = ?", (case_id,)).fetchone()
        from_st = prev["status"] if prev else None
        res = transition_case(con, case_id=case_id, action=req.action, actor=req.actor, payload=req.payload)
        _refresh_queue_cache(con)
        _LOG.info(json.dumps({"evt": "case_transition", "case_id": case_id, "from": from_st, "to": res["status"], "actor": req.actor}))
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        con.close()


@app.get("/cases/{case_id}/audit")
def api_case_audit(case_id: str) -> dict[str, Any]:
    con = _get_db()
    try:
        return {"case_id": case_id, "audit": get_case_audit(con, case_id)}
    finally:
        con.close()


@app.get("/audit/export")
def api_audit_export() -> JSONResponse:
    con = _get_db()
    try:
        return JSONResponse(export_all_audit(con))
    finally:
        con.close()


@app.post("/admin/replay")
def api_replay(req: ReplayReq) -> dict[str, Any]:
    con = _get_db()
    try:
        res = replay_scenario(con, req.scenario)
        recompute_and_persist(con)
        _refresh_queue_cache(con)
        _LOG.info(json.dumps({"evt": "replay", "scenario": req.scenario, "as_of": res.get("as_of")}))
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        con.close()


@app.post("/admin/fault")
def api_fault(req: FaultReq) -> dict[str, Any]:
    comp = req.component.strip().lower()
    mode = req.mode.strip().lower()
    if comp not in ("temporal", "hydraulic", "reports", "impact", "model", "db"):
        raise HTTPException(status_code=400, detail=f"Unsupported fault component: {comp}")
    if mode not in ("up", "down"):
        raise HTTPException(status_code=400, detail=f"Unsupported fault mode: {mode}")

    con = _get_db()
    try:
        faults = set_fault(con, comp, mode)
        if comp != "db":
            recompute_and_persist(con)
        _refresh_queue_cache(con)
        _LOG.info(json.dumps({"evt": "fault_toggle", "component": comp, "mode": mode, "faults": faults}))
        return {"ok": True, "faults": faults}
    finally:
        con.close()
