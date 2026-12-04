# Bundle 2: FastAPI, UI, Tests, Loadtest & Docker (Post-Wave-3)

## app/api.py

``python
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
from app.db import as_of, get_connection, init_schema, set_fault
from app.fusion import fusion_metrics, recompute_and_persist
from app.ingest import ingest_counts, replay_scenario, reset_and_load_baseline
from app.resilience import build_health_report, read_materialized_queue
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
        wos = [
            dict(r)
            for r in con.execute(
                "SELECT wo_id, dma_id, opened_at, type, status, priority_hint, sla_hours_remaining, assignee_role, assigned_crew_id, closed_at, resolution_code, notes "
                "FROM work_orders WHERE dma_id = ? ORDER BY opened_at DESC",
                (dma_id,),
            ).fetchall()
        ]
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
        res = create_case(
            con,
            dma_id=req.dma_id,
            owner_role=req.owner_role,
            assigned_crew_id=req.assigned_crew_id,
            next_step=req.next_step,
            notes=req.notes,
        )
        _refresh_queue_cache(con)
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
        res = transition_case(con, case_id=case_id, action=req.action, actor=req.actor, payload=req.payload)
        _refresh_queue_cache(con)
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
``

## app/__main__.py

``python
"""Single-command application entrypoint: `python -m app`."""

from __future__ import annotations

import os

import uvicorn


def main() -> None:
    host = os.getenv("NRW_HOST", "0.0.0.0")
    port = int(os.getenv("NRW_PORT", "8000"))
    uvicorn.run("app.api:app", host=host, port=port, workers=1, log_level="info")


if __name__ == "__main__":
    main()
``

## app/ui/index.html

``html
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>NeuraHack 2026 — NRW & Leak Prioritization Command Platform</title>
  <style>
    :root {
      --bg: #0b1220; --panel: #121c2e; --panel2: #18253c; --border: #263653;
      --text: #e6eefb; --muted: #9fb2d0; --accent: #38bdf8;
      --ok: #22c55e; --warn: #f59e0b; --bad: #ef4444; --info: #a78bfa;
    }
    * { box-sizing: border-box; }
    body { margin: 0; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; background: var(--bg); color: var(--text); font-size: 13px; }
    header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; padding: 12px 18px; background: var(--panel); border-bottom: 1px solid var(--border); }
    .title { font-size: 16px; font-weight: 700; letter-spacing: .2px; }
    .sub { color: var(--muted); font-size: 12px; }
    .bar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 10px 18px; background: #0f1728; border-bottom: 1px solid var(--border); }
    button, select, input { background: var(--panel2); color: var(--text); border: 1px solid var(--border); border-radius: 6px; padding: 6px 10px; font-size: 12px; cursor: pointer; }
    button:hover { border-color: var(--accent); }
    button.primary { background: #0369a1; border-color: #0284c7; }
    button.warn { background: #78350f; border-color: #d97706; }
    button.bad { background: #7f1d1d; border-color: #dc2626; }
    .pill { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; background: var(--panel2); border: 1px solid var(--border); }
    .pill.ok { color: #86efac; border-color: #166534; background: #052e16; }
    .pill.warn { color: #fde68a; border-color: #92400e; background: #451a03; }
    .pill.bad { color: #fca5a5; border-color: #991b1b; background: #450a0a; }
    .pill.info { color: #ddd6fe; border-color: #5b21b6; background: #2e1065; }
    .banner { margin: 10px 18px 0; padding: 10px 14px; border-radius: 8px; background: #451a03; border: 1px solid #d97706; color: #fef3c7; display: none; }
    .grid { display: grid; grid-template-columns: 1.5fr 1fr; gap: 14px; padding: 14px 18px; }
    @media (max-width: 1100px) { .grid { grid-template-columns: 1fr; } }
    .card { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 12px; }
    .card h2 { margin: 0 0 10px; font-size: 14px; display: flex; justify-content: space-between; align-items: center; }
    table { width: 100%; border-collapse: collapse; }
    th, td { text-align: left; padding: 8px 6px; border-bottom: 1px solid var(--border); vertical-align: top; }
    th { color: var(--muted); font-weight: 600; font-size: 11px; text-transform: uppercase; }
    tr.clickable:hover { background: var(--panel2); cursor: pointer; }
    tr.selected { background: #1e3150; }
    .chip { display: inline-block; padding: 1px 6px; margin: 1px 2px 1px 0; border-radius: 4px; font-size: 11px; background: #0f1728; border: 1px solid var(--border); color: var(--muted); }
    .tabs { display: flex; gap: 6px; margin-bottom: 8px; flex-wrap: wrap; }
    .tab.active { border-color: var(--accent); color: var(--accent); }
    .kv { display: grid; grid-template-columns: 130px 1fr; gap: 4px 8px; margin: 6px 0; }
    .kv div:first-child { color: var(--muted); }
    pre.log { background: #09101d; border: 1px solid var(--border); border-radius: 6px; padding: 8px; overflow: auto; max-height: 180px; font-size: 11px; }
    .muted { color: var(--muted); }
  </style>
</head>
<body>
<header>
  <div>
    <div class="title">Water Loss &amp; Leak Prioritization Command Platform <span class="pill info" id="policyPill">fusion-1.0</span></div>
    <div class="sub">Team RED_APPLE · Multi-Role Fusion · Per-DMA Staleness Honesty · Human-Owned Cases</div>
  </div>
  <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
    <label class="sub">Operator Role:
      <select id="roleSelect">
        <option value="control_room_coordinator">Control Room Coordinator</option>
        <option value="crew_lead_night">Crew / Leak Lead</option>
        <option value="nrw_analyst">NRW Analyst</option>
      </select>
    </label>
    <span class="pill" id="asOfPill">as_of: --</span>
    <span class="pill" id="scenarioPill">scenario: baseline</span>
    <span class="pill" id="crewPill">CREW-N1 slots: --</span>
    <span class="pill" id="healthPill">health: --</span>
    <a href="/health" target="_blank" style="color:var(--accent)">/health</a>
    <a href="/metrics" target="_blank" style="color:var(--accent)">/metrics</a>
    <a href="/audit/export" target="_blank" style="color:var(--accent)">Audit JSON</a>
  </div>
</header>

<div class="bar">
  <span class="sub">Scenario Replay:</span>
  <button class="primary" onclick="replay('reset')">Reset Baseline</button>
  <button onclick="replay('A')">A: Billing Spike</button>
  <button onclick="replay('B')">B: Report Flood</button>
  <button onclick="replay('C')">C: Stale Pressure</button>
  <button onclick="replay('D')">D: Combined Stress</button>
  <button onclick="replay('E')">E: Case Closure &amp; Normalize</button>
  <span class="sub" style="margin-left:10px;">Resilience Faults:</span>
  <button class="warn" id="btnFaultReports" onclick="toggleFault('reports')">Toggle Reports Fault</button>
  <button class="warn" id="btnFaultHydraulic" onclick="toggleFault('hydraulic')">Toggle Hydraulic Fault</button>
  <button class="bad" id="btnFaultDb" onclick="toggleFault('db')">Toggle DB Snapshot Fault</button>
  <button onclick="refreshAll()">Refresh</button>
</div>

<div class="banner" id="degradedBanner"></div>
<div class="banner" id="errBanner" style="background:#450a0a; border-color:#dc2626; color:#fecaca;"></div>

<div class="grid">
  <div class="card">
    <h2>
      <span>Prioritized Investigation Queue</span>
      <div class="tabs">
        <button class="tab active" onclick="setTab('queue', this)">Queue (<span id="qCount">0</span>)</button>
        <button class="tab" onclick="setTab('review', this)">Review Required</button>
        <button class="tab" onclick="setTab('ambig', this)">Ambiguous Reports (<span id="ambCount">0</span>)</button>
        <button class="tab" onclick="setTab('rejects', this)">Ingest Rejections (<span id="rejCount">0</span>)</button>
      </div>
    </h2>
    <div id="leftBody"></div>
  </div>

  <div class="card">
    <h2><span>DMA Evidence, Conflict &amp; Case Ownership</span><span class="pill" id="selDmaPill">Select a DMA</span></h2>
    <div id="rightBody" class="muted">Click any row in the queue to inspect role signals, timestamps, alternatives, and manage cases.</div>
  </div>
</div>

<script>
let state = { queue: [], health: {}, ambig: [], rejects: [], tab: 'queue', selectedDma: null, faults: {}, busy: false };

function showErr(msg) {
  const eb = document.getElementById('errBanner');
  if (!msg) { eb.style.display = 'none'; eb.textContent = ''; return; }
  eb.style.display = 'block';
  eb.textContent = 'Error: ' + msg;
}

function setBusy(flag) {
  state.busy = flag;
  document.querySelectorAll('.bar button').forEach(b => { b.disabled = flag; b.style.opacity = flag ? '0.6' : '1'; });
}

async function api(url, opts) {
  const r = await fetch(url, opts);
  if (!r.ok) {
    const t = await r.text();
    throw new Error(r.status + ': ' + t.slice(0, 220));
  }
  return r.json();
}

function fmtPct(v) { return (v * 100).toFixed(0) + '%'; }

async function refreshAll() {
  const [q, h, amb, rej] = await Promise.all([
    api('/queue?limit=20'),
    api('/health'),
    api('/reports/unassigned'),
    api('/ingest/rejections'),
  ]);
  state.queue = q.items || [];
  state.health = h;
  state.faults = q.faults || h.faults || {};
  state.ambig = amb.items || [];
  state.rejects = rej.items || [];

  document.getElementById('asOfPill').textContent = 'as_of: ' + (q.as_of || '--');
  document.getElementById('scenarioPill').textContent = 'scenario: ' + (q.scenario || 'baseline');
  document.getElementById('crewPill').textContent = 'CREW-N1 free: ' + (q.slots_free ?? '--') + '/2';
  const hp = document.getElementById('healthPill');
  hp.textContent = 'health: ' + (h.status || '--');
  hp.className = 'pill ' + (h.status === 'ok' ? 'ok' : 'warn');

  document.getElementById('qCount').textContent = state.queue.length;
  document.getElementById('ambCount').textContent = state.ambig.length;
  document.getElementById('rejCount').textContent = state.rejects.length;

  const banner = document.getElementById('degradedBanner');
  const msgs = [];
  if (q.stale_snapshot) msgs.push('DEGRADED READ-ONLY SNAPSHOT (DB unavailable · snapshot_age_s=' + q.snapshot_age_s + ')');
  if (h.degraded_dma_count > 0) msgs.push(h.degraded_dma_count + ' DMA(s) have stale/offline pressure feeds — ranks frozen & confidence lowered');
  if (Object.keys(state.faults).length) msgs.push('Active simulated faults: ' + JSON.stringify(state.faults));
  if (msgs.length) { banner.style.display = 'block'; banner.textContent = '⚠ ' + msgs.join(' | '); }
  else { banner.style.display = 'none'; }

  renderLeft();
  if (!state.selectedDma && state.queue.length) state.selectedDma = state.queue[0].dma_id;
  if (state.selectedDma) await loadDmaDetail(state.selectedDma);
}

function setTab(t, btn) {
  state.tab = t;
  document.querySelectorAll('.tab').forEach(b => b.classList.remove('active'));
  if (btn) btn.classList.add('active');
  renderLeft();
}

function renderLeft() {
  const box = document.getElementById('leftBody');
  if (state.tab === 'ambig') {
    if (!state.ambig.length) { box.innerHTML = '<div class="muted">No ambiguous reports.</div>'; return; }
    box.innerHTML = '<table><tr><th>ID</th><th>TS</th><th>Landmark</th><th>Text</th><th>Reason</th></tr>' +
      state.ambig.map(r => `<tr><td>${r.report_id}</td><td>${r.ts}</td><td>${r.landmark || '-'}</td><td>${r.text}</td><td><span class="pill warn">${r.semantic_ambiguous ? 'semantic negation' : 'ambiguous location'}</span></td></tr>`).join('') + '</table>';
    return;
  }
  if (state.tab === 'rejects') {
    if (!state.rejects.length) { box.innerHTML = '<div class="muted">No ingest rejections logged.</div>'; return; }
    box.innerHTML = '<table><tr><th>File</th><th>Row</th><th>Reason</th><th>Raw</th></tr>' +
      state.rejects.map(r => `<tr><td>${r.source_file}</td><td>${r.row_no}</td><td><span class="pill bad">${r.reason}</span></td><td class="muted">${r.raw_json}</td></tr>`).join('') + '</table>';
    return;
  }

  const rows = state.tab === 'review' ? state.queue.filter(x => x.review_required) : state.queue;
  box.innerHTML = `<table>
    <tr><th>#</th><th>DMA</th><th>Pattern &amp; Next Step</th><th>Conf</th><th>Freshness</th><th>Factors</th><th>Capacity / Case</th></tr>` +
    rows.map(it => {
      const confCls = it.confidence >= 0.65 ? 'ok' : (it.confidence >= 0.40 ? 'warn' : 'bad');
      const feedCls = it.freshness.feed_status === 'live' ? 'ok' : (it.freshness.feed_status === 'stale' ? 'warn' : 'bad');
      const chips = it.factors.map(f => `<span class="chip">${f.label}:${f.value.toFixed(2)}</span>`).join('');
      const sel = state.selectedDma === it.dma_id ? 'selected' : '';
      const caseTxt = it.case ? `<span class="pill info">${it.case.case_id} (${it.case.status})</span>` : (it.capacity.blocked ? '<span class="pill warn">queued — no crew capacity</span>' : `<span class="pill ok">${it.capacity.slots_free}/2 crew free</span>`);
      return `<tr class="clickable ${sel}" onclick="selectDma('${it.dma_id}')">
        <td><b>#${it.rank}</b>${it.rank_frozen ? ' <span class="pill warn">FROZEN</span>' : ''}</td>
        <td><b>${it.dma_id}</b><div class="sub">${it.name}</div><div class="sub">${it.has_geometry ? 'polygon' : 'centroid-only'}</div></td>
        <td><div><b>${it.pattern}</b></div><div class="sub">${it.next_step}</div>${it.gaps.length ? `<div class="sub" style="color:#fca5a5">Gaps: ${it.gaps.join(', ')}</div>` : ''}</td>
        <td><span class="pill ${confCls}">${fmtPct(it.confidence)}</span>${it.review_required ? '<div class="sub">review_required</div>' : ''}</td>
        <td><span class="pill ${feedCls}">${it.freshness.feed_status}</span><div class="sub">obs: ${(it.freshness.obs_ts || '--').slice(5,16)}</div><div class="sub">live: ${(it.freshness.last_live_at || '--').slice(5,16)}</div></td>
        <td>${chips}<div class="sub">rpts: ${it.report_summary.raw}→${it.report_summary.unique} uniq</div></td>
        <td>${caseTxt}<div class="sub">score ${it.priority_score.toFixed(3)}</div></td>
      </tr>`;
    }).join('') + '</table>';
}

async function selectDma(dmaId) {
  state.selectedDma = dmaId;
  renderLeft();
  await loadDmaDetail(dmaId);
}

async function loadDmaDetail(dmaId) {
  document.getElementById('selDmaPill').textContent = dmaId;
  const d = await api('/dma/' + dmaId);
  const dec = d.decision || {};
  const ps = d.pressure_status || {};
  let auditHtml = '';
  if (dec.case && dec.case.case_id) {
    const au = await api('/cases/' + dec.case.case_id + '/audit');
    auditHtml = '<pre class="log">' + au.audit.map(a => `${a.ts} | ${a.actor} | ${a.action}: ${a.from_status || 'none'} -> ${a.to_status} | ${a.payload_json}`).join('\n') + '</pre>';
  }

  const evHtml = (dec.evidence || []).map(e => `<li><b>[${e.kind}]</b> ${e.text}</li>`).join('') || '<li class="muted">No anomaly evidence logged.</li>';
  const altHtml = (dec.alternatives || []).map(a => `<span class="chip">${a}</span>`).join('') || '<span class="muted">None</span>';
  const obsHtml = (d.observations || []).slice(0, 6).map(o =>
    `<tr><td>${o.ts}</td><td>${o.night_flow_kl_h}</td><td>${o.inflow_kl}</td><td>${o.metered_consumption_kl}</td><td>${o.flags_json}</td><td><span class="pill ${o.is_synthetic ? 'info' : 'ok'}">${o.is_synthetic ? 'synthetic' : o.source}</span></td></tr>`
  ).join('');

  const cObj = dec.case;
  const caseControls = cObj
    ? `<div class="kv">
         <div>Case / WO</div><div><b>${cObj.case_id}</b> ${cObj.wo_id ? '(' + cObj.wo_id + ')' : ''} — <span class="pill info">${cObj.status}</span></div>
         <div>Owner / Crew</div><div>${cObj.owner_role} / ${cObj.assigned_crew_id || 'unassigned'}</div>
       </div>
       <div style="display:flex; gap:6px; flex-wrap:wrap; margin:8px 0;">
         <button onclick="trCase('${cObj.case_id}','ack')">Ack</button>
         <button onclick="trCase('${cObj.case_id}','assign',{assigned_crew_id:'CREW-N1'})">Assign CREW-N1</button>
         <button onclick="trCase('${cObj.case_id}','act')">In Progress</button>
         <button class="warn" onclick="trCase('${cObj.case_id}','escalate')">Escalate</button>
         <button class="primary" onclick="trCase('${cObj.case_id}','close')">Close Case</button>
       </div>
       ${auditHtml}`
    : `<div style="margin:8px 0;">
         <button class="primary" onclick="newCase('${dmaId}', false)">Open Case (Human Review)</button>
         <button onclick="newCase('${dmaId}', true)">Open &amp; Assign CREW-N1</button>
       </div>`;

  document.getElementById('rightBody').innerHTML = `
    <div class="kv">
      <div>Pattern</div><div><b>${dec.pattern || '-'}</b></div>
      <div>Next Safe Step</div><div>${dec.next_step || '-'}</div>
      <div>Confidence</div><div>${fmtPct(dec.confidence || 0)} (review_required=${dec.review_required})</div>
      <div>Pressure Feed</div><div>${ps.feed_status || 'live'} | last_live_at=${ps.last_live_at || '--'} | flag_ts=${ps.applied_at || '--'}</div>
      <div>Alternatives</div><div>${altHtml}</div>
    </div>
    <h3 style="margin:10px 0 4px; font-size:13px;">Evidence &amp; Role Signals</h3>
    <ul style="margin:0 0 10px 18px; padding:0;">${evHtml}</ul>
    <h3 style="margin:10px 0 4px; font-size:13px;">Case Ownership &amp; Audit Trail</h3>
    ${caseControls}
    <h3 style="margin:10px 0 4px; font-size:13px;">Recent Observations (Labeled Starter vs Synthetic Baseline)</h3>
    <table><tr><th>TS</th><th>Night</th><th>Inflow</th><th>Metered</th><th>Flags</th><th>Origin</th></tr>${obsHtml}</table>
  `;
}

async function replay(sc) {
  if (state.busy) return;
  setBusy(true); showErr(null);
  try {
    await api('/admin/replay', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({scenario: sc}) });
    await refreshAll();
  } catch (e) { showErr(e.message); } finally { setBusy(false); }
}

async function toggleFault(comp) {
  if (state.busy) return;
  setBusy(true); showErr(null);
  try {
    const cur = state.faults[comp] === 'down' ? 'up' : 'down';
    await api('/admin/fault', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({component: comp, mode: cur}) });
    await refreshAll();
  } catch (e) { showErr(e.message); } finally { setBusy(false); }
}

async function newCase(dmaId, withCrew) {
  if (state.busy) return;
  setBusy(true); showErr(null);
  const actor = document.getElementById('roleSelect').value;
  try {
    await api('/cases', {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({
        dma_id: dmaId,
        owner_role: actor,
        assigned_crew_id: withCrew ? 'CREW-N1' : null,
        next_step: 'Acoustic survey — verify suspected loss before excavation'
      })
    });
    await refreshAll();
  } catch (e) { showErr(e.message); } finally { setBusy(false); }
}

async function trCase(cid, action, extra={}) {
  if (state.busy) return;
  setBusy(true); showErr(null);
  const actor = document.getElementById('roleSelect').value;
  try {
    await api('/cases/' + cid + '/transition', {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({ action, actor, payload: extra })
    });
    await refreshAll();
  } catch (e) { showErr(e.message); } finally { setBusy(false); }
}

refreshAll();
</script>
</body>
</html>
``

## tests/test_scenarios.py

``python
"""End-to-end acceptance tests for NeuraHack 2026 Finals (Scenarios A-E, Rejects, Leak Guard, Safe Wording, Resilience).

Run via: `python tests/test_scenarios.py`
"""

from __future__ import annotations

import csv
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# Isolate test DB from workspace outputs DB before importing app.api
_TMP_DIR = tempfile.TemporaryDirectory()
os.environ["NRW_DB_PATH"] = os.path.join(_TMP_DIR.name, "test_nrw.db")

from fastapi.testclient import TestClient  # noqa: E402

from app.api import app  # noqa: E402
from app.db import get_connection, init_schema  # noqa: E402
from app.ingest import ingest_reports_csv, reset_and_load_baseline  # noqa: E402
from app.fusion import recompute_and_persist  # noqa: E402
from app.safe_language import assert_safe_text, check_safe_text, sanitize_work_order_type_label  # noqa: E402

DATA_PACK = os.path.join(ROOT, "data", "Data_Pack")


def _check_all_queue_wording(items: list[dict]) -> None:
    for it in items:
        assert_safe_text(it["pattern"])
        assert_safe_text(it["next_step"])
        raw_blob = json.dumps(it, ensure_ascii=False)
        assert "ground_truth_tag" not in raw_blob
        assert "physical_leak_onset" not in raw_blob
        assert "billing_batch_artifact" not in raw_blob
        assert "heat_demand_surge" not in raw_blob


def test_data_pack_integrity() -> None:
    required = [
        "README.md",
        "samples/dma_master.csv",
        "samples/dma_metrics.csv",
        "samples/citizen_reports.csv",
        "samples/work_orders.csv",
        "samples/pressure_events.csv",
        "samples/critical_sites.csv",
        "samples/crews.csv",
        "samples/landmark_gazetteer.csv",
        "samples/dma_boundaries.geojson",
        "samples/invalid_ingest.csv",
        "samples/holdout_injection.csv",
        "scenarios/scenario_a_billing_spike/dma_metrics_overlay.csv",
        "scenarios/scenario_b_report_flood/citizen_reports_burst.csv",
        "scenarios/scenario_b_report_flood/dma_metrics_overlay.csv",
        "scenarios/scenario_c_stale_pressure/pressure_feed_status.json",
        "scenarios/scenario_d_combined_stress/dma_metrics_overlay.csv",
        "scenarios/scenario_e_case_closure/work_order_update.json",
        "scenarios/scenario_e_case_closure/dma_metrics_normalize.csv",
    ]
    for rel in required:
        assert os.path.exists(os.path.join(DATA_PACK, rel)), f"Missing: {rel}"


def test_safe_language_guard() -> None:
    assert_safe_text("Suspected physical loss in DMA-GUL-014; acoustic survey needs verification.")
    for unsafe in (
        "Confirmed theft detected.",
        "Fraud proven — shut off valve.",
        "Illegal use verified; adjust billing.",
        "Auto-dispatch repair crew.",
        "High night flow detected.",
    ):
        assert check_safe_text(unsafe), f"Expected violation for: {unsafe!r}"
    assert_safe_text(sanitize_work_order_type_label("illegal_connection_review"))


def test_full_end_to_end_scenarios() -> None:
    with TestClient(app) as client:
        # 1) Baseline + Invalid Rejects + 8 DMAs (2/8 polygon doesn't drop 6 DMAs) + No auto-case/dispatch
        r = client.post("/admin/replay", json={"scenario": "reset"})
        assert r.status_code == 200
        q = client.get("/queue").json()
        assert len(q["items"]) == 8, f"Expected all 8 DMAs in queue, got {len(q['items'])}"
        assert q["as_of"] == "2025-12-01T16:14:00Z"
        assert q["slots_free"] == 1, f"CREW-N1 has 2 slots minus CASE-WO-8831 -> 1 free, got {q['slots_free']}"
        # Verify zero auto-dispatched cases beyond seeded WO-8831
        cases_base = client.get("/cases").json()["items"]
        assert len(cases_base) == 1 and cases_base[0]["wo_id"] == "WO-8831"
        _check_all_queue_wording(q["items"])

        rej = client.get("/ingest/rejections").json()
        assert rej["count"] == 6, f"Expected 6 invalid_ingest rejections, got {rej['count']}"

        # Ambiguous 'Mirpur' without 10/12 must NOT guess a DMA
        tmp_rpt = os.path.join(_TMP_DIR.name, "ambig_mirpur.csv")
        with open(tmp_rpt, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["report_id", "ts", "channel", "text", "language", "landmark", "dma_id_hint", "lat", "lon", "duplicate_of"])
            w.writerow(["RPT-TEST-M", "2025-12-01T16:10:00Z", "social", "Mirpur e pani kom", "en", "Mirpur", "", "", "", ""])
        con = get_connection()
        ingest_reports_csv(con, tmp_rpt, source="test")
        con.close()
        unass = client.get("/reports/unassigned").json()
        assert any(it["report_id"] == "RPT-TEST-M" and it["dma_id"] is None and it["ambiguity_flag"] == 1 for it in unass["items"])

        # 2) Scenario A: Billing Spike (negative apparent loss is valid, classified as artifact)
        client.post("/admin/replay", json={"scenario": "reset"})
        client.post("/admin/replay", json={"scenario": "A"})
        q_a = client.get("/queue").json()
        _check_all_queue_wording(q_a["items"])
        jtr = next(it for it in q_a["items"] if it["dma_id"] == "DMA-JTR-002")
        assert "billing artifact" in jtr["pattern"]
        assert jtr["confidence"] <= 0.25 and jtr["review_required"] is True
        assert "no field dispatch" in jtr["next_step"]
        det_jtr = client.get("/dma/DMA-JTR-002").json()
        assert "ground_truth_tag" not in json.dumps(det_jtr)

        # 3) Scenario B: Report Flood + Flat SCADA -> dedup, conflict, verification-first
        client.post("/admin/replay", json={"scenario": "reset"})
        client.post("/admin/replay", json={"scenario": "B"})
        q_b = client.get("/queue").json()
        _check_all_queue_wording(q_b["items"])
        dhn = next(it for it in q_b["items"] if it["dma_id"] == "DMA-DHN-003")
        rs = dhn["report_summary"]
        assert rs["raw"] == 10 and rs["explicit_dups"] == 4 and rs["ambiguous"] == 1, f"Unexpected report_summary: {rs}"
        assert 3 <= rs["unique"] <= 5, f"Unexpected unique count: {rs}"
        assert "report-driven suspicion" in dhn["pattern"]
        assert dhn["review_required"] is True and dhn["confidence"] <= 0.45
        assert "Verification-first" in dhn["next_step"]
        unass_b = client.get("/reports/unassigned").json()
        assert any(r["report_id"] == "RPT-B-0006" and r["semantic_ambiguous"] == 1 for r in unass_b["items"])

        # 4) Scenario C: Stale/Offline Pressure + Composable B+C + Idempotency
        client.post("/admin/replay", json={"scenario": "C"})
        client.post("/admin/replay", json={"scenario": "C"})  # idempotent check
        q_bc = client.get("/queue").json()
        _check_all_queue_wording(q_bc["items"])
        gul = next(it for it in q_bc["items"] if it["dma_id"] == "DMA-GUL-014")
        mdp = next(it for it in q_bc["items"] if it["dma_id"] == "DMA-MDP-007")
        dhn_bc = next(it for it in q_bc["items"] if it["dma_id"] == "DMA-DHN-003")
        assert gul["freshness"]["feed_status"] == "stale" and gul["freshness"]["feed_age_minutes"] == 208.0
        assert gul["freshness"]["obs_ts"] == "2025-12-01T00:00:00Z" and gul["confidence"] <= 0.55 and gul["rank_frozen"] is True
        assert mdp["freshness"]["feed_status"] == "offline" and mdp["freshness"]["feed_age_minutes"] == 475.0
        assert mdp["freshness"]["obs_ts"] == "2025-12-01T00:00:00Z" and mdp["confidence"] <= 0.35 and mdp["rank_frozen"] is True
        assert dhn_bc["freshness"]["feed_status"] == "live" and dhn_bc["rank_frozen"] is False
        # B still holds alongside C
        assert dhn_bc["report_summary"]["raw"] == 10

        # 5) Scenario D: Combined Heat Demand Surge + Physical Leak
        client.post("/admin/replay", json={"scenario": "reset"})
        client.post("/admin/replay", json={"scenario": "D"})
        q_d = client.get("/queue").json()
        _check_all_queue_wording(q_d["items"])
        mdp_d = next(it for it in q_d["items"] if it["dma_id"] == "DMA-MDP-007")
        assert "heat demand surge" in mdp_d["pattern"] and "physical loss" in mdp_d["pattern"]
        ev_txt = " ".join(e["text"] for e in mdp_d["evidence"])
        assert "2025-12-02" in ev_txt and "2025-12-03" in ev_txt

        # 6) Scenario E: Close WO-8831 -> preserves owner, audits closure, frees CREW-N1 slot, lowers GUL rank
        client.post("/admin/replay", json={"scenario": "reset"})
        q_pre = client.get("/queue").json()
        gul_pre_score = next(it["priority_score"] for it in q_pre["items"] if it["dma_id"] == "DMA-GUL-014")
        # Use up the 2nd CREW-N1 slot on MDP-007 so slots_free hits 0 and 3rd DMA shows blocked=True
        c_new = client.post(
            "/cases",
            json={
                "dma_id": "DMA-MDP-007",
                "owner_role": "control_room_coordinator",
                "assigned_crew_id": "CREW-N1",
                "next_step": "Acoustic survey — verify suspected loss before excavation",
            },
        )
        assert c_new.status_code == 200
        # Duplicate open case on same DMA must return 409 Conflict
        c_dup = client.post(
            "/cases",
            json={
                "dma_id": "DMA-MDP-007",
                "owner_role": "control_room_coordinator",
                "next_step": "Acoustic survey — verify suspected loss before excavation",
            },
        )
        assert c_dup.status_code == 409
        q_full = client.get("/queue").json()
        assert q_full["slots_free"] == 0
        assert any(it["capacity"]["blocked"] is True for it in q_full["items"] if not it["case"])

        # Replay C then E -> E must NOT clear C's stale status on GUL-014
        client.post("/admin/replay", json={"scenario": "C"})
        client.post("/admin/replay", json={"scenario": "E"})
        q_e = client.get("/queue").json()
        _check_all_queue_wording(q_e["items"])
        assert q_e["slots_free"] == 1, f"Closing WO-8831 must free 1 CREW-N1 slot, got {q_e['slots_free']}"
        gul_e = next(it for it in q_e["items"] if it["dma_id"] == "DMA-GUL-014")
        assert gul_e["priority_score"] < gul_pre_score
        assert gul_e["freshness"]["feed_status"] == "stale"
        audit_e = client.get("/cases/CASE-WO-8831/audit").json()["audit"]
        assert any(a["to_status"] == "closed" and a["actor"] == "crew_lead_night" for a in audit_e)

        # 7) Resilience: role fault preserves real DB report count & DB snapshot fallback + /health 200 degraded
        client.post("/admin/replay", json={"scenario": "B"})
        client.post("/admin/fault", json={"component": "reports", "mode": "down"})
        q_fr = client.get("/queue").json()
        assert len(q_fr["items"]) == 8 and all("reports" in it["gaps"] and it["review_required"] for it in q_fr["items"])
        dhn_fr = next(it for it in q_fr["items"] if it["dma_id"] == "DMA-DHN-003")
        assert dhn_fr["report_summary"]["raw"] == 10, "H5: real DB report count must persist when reports role is down"
        h_fr = client.get("/health").json()
        assert h_fr["status"] == "degraded" and h_fr["roles"]["reports"] == "down"

        client.post("/admin/fault", json={"component": "db", "mode": "down"})
        q_fdb = client.get("/queue").json()
        assert q_fdb["stale_snapshot"] is True and len(q_fdb["items"]) == 8
        h_fdb = client.get("/health").json()
        assert h_fdb["status"] == "degraded" and h_fdb["db_writable"] is False

        client.post("/admin/fault", json={"component": "db", "mode": "up"})
        client.post("/admin/fault", json={"component": "reports", "mode": "up"})

        # 8) All-roles-down ('model=down') -> HTTP 200 degraded fallback, review_required=True
        client.post("/admin/fault", json={"component": "model", "mode": "down"})
        q_fm = client.get("/queue").json()
        assert len(q_fm["items"]) == 8 and all(it["review_required"] and "degraded" in it["pattern"] for it in q_fm["items"])
        client.post("/admin/fault", json={"component": "model", "mode": "up"})

        # 9) UI + Case transition lifecycle (ack -> act -> escalate -> close) + audit export
        ui_resp = client.get("/")
        assert ui_resp.status_code == 200 and "Prioritized Investigation Queue" in ui_resp.text
        c_life = client.post(
            "/cases",
            json={
                "dma_id": "DMA-DHN-003",
                "owner_role": "nrw_analyst",
                "next_step": "Acoustic survey — verify suspected loss before excavation",
            },
        ).json()
        cid = c_life["case_id"]
        for act in ("ack", "act", "escalate", "close"):
            tr = client.post(f"/cases/{cid}/transition", json={"action": act, "actor": "nrw_analyst", "payload": {}})
            assert tr.status_code == 200
        exp = client.get("/audit/export").json()
        assert any(a["case_id"] == cid and a["to_status"] == "closed" for a in exp["case_audit"])

        met_txt = client.get("/metrics").text
        assert "http_request_duration_ms_bucket" in met_txt
        assert "ingest_rejected_total" in met_txt
        assert "case_transition_total" in met_txt

        # 10) Optional offline_holdout self-test (never enters production queue)
        con_h = get_connection()
        rows_h = con_h.execute("SELECT dma_id, night_flow_kl_h, ground_truth_tag FROM offline_holdout").fetchall()
        assert len(rows_h) == 2
        from roles.temporal import _robust_stats, _robust_z
        for rh in rows_h:
            base_vals = [
                float(r["night_flow_kl_h"])
                for r in con_h.execute(
                    "SELECT night_flow_kl_h FROM observations WHERE dma_id = ? AND source = 'extended_baseline'",
                    (rh["dma_id"],),
                ).fetchall()
            ]
            med, mad = _robust_stats(base_vals, min_floor=0.3, frac_floor=0.02)
            z = _robust_z(float(rh["night_flow_kl_h"]), med, mad)
            if rh["ground_truth_tag"] == "physical_leak_onset":
                assert z >= 4.0, f"Expected holdout leak z >= 4.0 for {rh['dma_id']}, got {z}"
            else:
                assert abs(z) < 2.0, f"Expected holdout negative control |z| < 2.0 for {rh['dma_id']}, got {z}"
        con_h.close()


if __name__ == "__main__":
    test_data_pack_integrity()
    test_safe_language_guard()
    test_full_end_to_end_scenarios()
    print("[PASS] ALL Scenarios A-E, Rejects, Leak Guard, Safe Wording, and Resilience tests passed!")
``

## loadtest.py

``python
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
``

## requirements.txt

``text
# Pinned CPU-only runtime dependencies for Water Loss & Leak Prioritization Command Platform
# Tested on CPython 3.14 (Windows) and compatible with Python 3.12 Docker images
fastapi==0.136.1
uvicorn==0.46.0
jinja2==3.1.6
pydantic==2.13.4
jsonschema==4.26.0
httpx==0.28.1
scikit-learn==1.8.0
numpy==2.4.4
python-dotenv==1.2.2
filelock==3.29.0
``

## Dockerfile

``dockerfile
FROM python:3.14-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    NRW_HOST=0.0.0.0 \
    NRW_PORT=8000

COPY requirements.txt .
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt

COPY app/ ./app/
COPY roles/ ./roles/
COPY src/ ./src/
COPY scripts/ ./scripts/
COPY data/Data_Pack/ ./data/Data_Pack/
COPY tests/ ./tests/
COPY loadtest.py .

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"

CMD ["uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
``

## compose.yaml

``yaml
services:
  nrw-command:
    build: .
    container_name: nrw-command-platform
    ports:
      - "8000:8000"
    environment:
      - NRW_DB_PATH=/app/outputs/nrw_command.db
    volumes:
      - nrw_outputs:/app/outputs
    restart: unless-stopped

volumes:
  nrw_outputs:
``

## .dockerignore

``text
.env
.env.*
*.key
*.pem
access_token
kaggle.json
outputs/
*.db
*.db-wal
*.db-shm
__pycache__/
*.pyc
.git/
*.zip
``
