"""Operator API, `/api/v1` (doc/08 sections 2-3). Every input is a typed model; unknown fields
are refused; errors never echo a value the caller sent (OPS-08, OPS-09)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, File, Form, Path as PathParam, Query, Request, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field

from nrw.cases import export, transitions
from nrw.common.http import ApiError
from nrw.common.policy import versions
from nrw.fusion import alert_bn, explain
from nrw.fusion.ranking import free_slots
from nrw.ingest import baseline, pipeline, scenarios
from nrw.ingest.entities import ENTITIES, origin_for
from nrw.ingest.queries import data_clock
from nrw.ingest.store import current_epoch

DMA_PATTERN = r"^DMA-[A-Z]{3}-[0-9]{3}$"
CASE_PATTERN = r"^CASE-(WO-[0-9]{1,8}|OP-[0-9]{1,6}-[0-9]{1,6})$"
SNAPSHOT_PATTERN = r"^SNAP-[0-9]{1,6}-[0-9]{5,}$"
EntityName = Literal["dma_master", "dma_metrics", "citizen_reports", "work_orders", "pressure_events",
                     "critical_sites", "crews", "landmark_gazetteer", "pressure_feed_status",
                     "work_order_update", "dma_boundaries"]
ScenarioId = Literal["a", "b", "c", "d", "e", "c-restore"]
Text = Field(default=None, max_length=2000)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Actor(Strict):
    role: Literal["coordinator", "crew_lead", "analyst"]
    name: str = Field(max_length=64)


class AssignTarget(Strict):
    role: str | None = Field(default=None, max_length=64)
    crew_id: str | None = Field(default=None, pattern=r"^CREW-[A-Z0-9]{1,8}$")


class TransitionBody(Strict):
    action: Literal["assign", "acknowledge", "escalate", "close"]
    actor: Actor
    snapshot_id: str | None = Field(default=None, pattern=SNAPSHOT_PATTERN)
    assigned_to: AssignTarget | None = None
    review_note: str | None = Text
    reason: str | None = Text
    escalated_to: str | None = Field(default=None, max_length=64)
    resolution_code: Literal["leak_repaired", "no_leak_found", "false_positive", "other"] | None = None
    notes: str | None = Text


class OpenCaseBody(Strict):
    dma_id: str = Field(pattern=DMA_PATTERN)
    actor: Actor


class ReviewBody(Strict):
    action: Literal["validate_signal", "mark_false_positive"]
    actor: Actor
    reason: Literal["billing_spike", "demand_surge", "duplicate_reports", "sensor_or_data_fault", "other"] | None = None
    note: str = Field(max_length=2000)


class ResetBody(Strict):
    actor: Actor | None = None


router = APIRouter(prefix="/api/v1")


def state(request: Request):
    return request.app.state.nrw


def snapshot_or_503(st):
    snap = st.recomputer.current if st.recomputer else None
    if snap is None:
        raise ApiError(503, "no_snapshot_yet", "No ranking snapshot exists yet")
    return snap


def snapshot_header(snap) -> dict[str, Any]:
    return {"snapshot_id": snap.snapshot_id, "epoch": snap.epoch, "as_of": snap.as_of,
            "computed_at": snap.computed_at, "trigger": snap.trigger, "policy_version": snap.policy_version,
            "model_version": snap.model_version, "ranker": snap.ranker, "ranker_reason": snap.ranker_reason}


QUEUE_FIELDS = ("dma_id", "rank", "priority_score", "factors", "patterns", "conflicts", "gaps", "confidence",
                "confidence_band", "review_required", "review_reasons", "next_step", "degraded", "freshness",
                "frozen", "impact", "crew", "caveats", "ranker", "agreement")


def queue_payload(st) -> dict[str, Any]:
    """The load-test path: snapshot from memory, cases and reviews joined at read time."""
    snap = snapshot_or_503(st)
    with st.store.read() as conn:
        names = {r["dma_id"]: r["name"] for r in conn.execute("SELECT dma_id, name FROM dma")}
        cases: dict[str, list] = {}
        for c in transitions.list_cases(conn, snap, open_only=True):
            cases.setdefault(c["dma_id"], []).append(
                {k: c[k] for k in ("case_id", "status", "owner", "assigned_to", "type", "type_label")})
        reviews = transitions.latest_reviews(conn)
    items = []
    for r in snap.records:
        item = {k: r.get(k) for k in QUEUE_FIELDS}
        item.update({"name": names.get(r["dma_id"]), "cases": cases.get(r["dma_id"], []),
                     "latest_review": reviews.get(r["dma_id"]), "next_step_text": explain.next_step_text(r)})
        items.append(item)
    return {**snapshot_header(snap), "items": items, "unresolved_reports": snap.header.get("unresolved_reports", []),
            "fallback_banner": snap.header.get("fallback_banner"), "crews": snap.header.get("crews", {})}


@router.get("/version")
def version():
    return versions()


@router.get("/queue")
def queue(request: Request):
    return queue_payload(state(request))


def dma_detail(st, dma_id: str) -> dict[str, Any]:
    snap = snapshot_or_503(st)
    record = snap.record(dma_id)
    if record is None:
        raise ApiError(404, "dma_not_found", "Unknown dma_id", [{"field": "dma_id", "reason": "unknown"}])
    with st.store.read() as conn:
        cases = transitions.list_cases(conn, snap, dma_id=dma_id, open_only=True)
        review = transitions.latest_reviews(conn).get(dma_id)
    return {"record": record, "cases": cases, "latest_review": review,
            "evidence_card": explain.evidence_card(record), "bangla_alert": alert_bn.render(record)}


@router.get("/queue/{dma_id}")
def queue_item(request: Request, dma_id: str = PathParam(pattern=DMA_PATTERN)):
    return dma_detail(state(request), dma_id)


@router.post("/queue/{dma_id}/reviews")
def review(request: Request, body: ReviewBody, dma_id: str = PathParam(pattern=DMA_PATTERN)):
    st = state(request)
    snap = st.recomputer.current if st.recomputer else None
    # An analyst review never triggers a recompute and never changes a score.
    return st.tx(lambda conn: transitions.review_signal(conn, dma_id, body.model_dump(), snap, "api"))


@router.get("/cases")
def cases(request: Request, status: Literal["open", "assigned", "in_progress", "closed", "escalated"] | None = None):
    st = state(request)
    snap = st.recomputer.current if st.recomputer else None
    with st.store.read() as conn:
        items = transitions.list_cases(conn, snap)
    return {"items": [c for c in items if status is None or c["status"] == status]}


@router.get("/cases/{case_id}")
def case(request: Request, case_id: str = PathParam(pattern=CASE_PATTERN)):
    st = state(request)
    snap = st.recomputer.current if st.recomputer else None
    with st.store.read() as conn:
        return transitions.case_view(transitions.get_case(conn, case_id), snap)


@router.post("/cases", status_code=201)
def open_case(request: Request, body: OpenCaseBody):
    st = state(request)
    snap = st.recomputer.current if st.recomputer else None
    result = st.tx(lambda conn: transitions.open_case(conn, body.dma_id, body.actor.model_dump(), snap, "api"))
    st.after_input("case")
    return result


def run_transition(st, case_id: str, body: dict[str, Any], source: str) -> dict[str, Any]:
    snap = st.recomputer.current if st.recomputer else None
    result = st.tx(lambda conn: transitions.transition(conn, case_id, body, snap, source))
    st.after_input("case")
    return result


@router.post("/cases/{case_id}/transitions")
def case_transition(request: Request, body: TransitionBody, case_id: str = PathParam(pattern=CASE_PATTERN)):
    return run_transition(state(request), case_id, body.model_dump(), "api")


@router.get("/cases/{case_id}/events")
def case_events(request: Request, case_id: str = PathParam(pattern=CASE_PATTERN)):
    st = state(request)
    with st.store.read() as conn:
        transitions.get_case(conn, case_id)
        return {"items": transitions.case_events(conn, case_id)}


@router.post("/ingest/{entity}")
async def ingest(request: Request, entity: EntityName, file: UploadFile = File(...),
                 source_path: str | None = Form(default=None, max_length=512)):
    st = state(request)
    data = await file.read(st.settings.max_upload_bytes + 1)
    name = Path(file.filename or "upload").name[:128] or "upload"
    origin = "upload"
    if source_path:
        origin = origin_for(Path(source_path))   # starter/scenario/generated only under the known folders
    result = st.tx(lambda conn: pipeline.ingest_bytes(conn, entity, data, name, row_origin=origin,
                                                      epoch=current_epoch(conn), source="api",
                                                      max_bytes=st.settings.max_upload_bytes))
    st.after_input("ingest", changed=result.accepted > 0)
    body = result.as_dict()
    if result.status == "failed":
        raise ApiError(422, "file_invalid", "The file could not be read as a whole; nothing was written",
                       [{"field": r["field"], "reason": r["reason_code"]} for r in result.rejections])
    return body


@router.get("/ingest/batches")
def batches(request: Request, limit: int = Query(default=100, ge=1, le=1000)):
    st = state(request)
    with st.store.read() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM ingest_batches ORDER BY rowid DESC LIMIT ?", (limit,))]
    return {"items": rows}


@router.get("/ingest/rejections")
def rejections(request: Request, batch_id: str | None = Query(default=None, pattern=r"^BATCH-[0-9a-f]{12}$"),
               limit: int = Query(default=200, ge=1, le=5000)):
    st = state(request)
    sql, args = "SELECT batch_id, epoch, row_number, reason_code, field FROM ingest_rejections", []
    if batch_id:
        sql += " WHERE batch_id = ?"
        args.append(batch_id)
    sql += " ORDER BY rowid DESC LIMIT ?"
    args.append(limit)
    with st.store.read() as conn:
        return {"items": [dict(r) for r in conn.execute(sql, args)]}


def run_replay(st, scenario_id: str, source: str) -> dict[str, Any]:
    try:
        result = st.write(lambda: scenarios.replay(st.store, scenario_id, source))
    except scenarios.ReplayFailed as exc:
        raise ApiError(422, "replay_failed", "The scenario was not applied; nothing was written",
                       [{"field": b.file, "reason": "file_invalid" if b.status == "failed" else "rejected"}
                        for b in exc.batches[-1:]]) from None
    snap = st.after_input("replay", changed=result["changed"])
    result["snapshot_id"] = snap.snapshot_id if snap else None
    return result


@router.post("/scenarios/{scenario_id}/replay")
def replay(request: Request, scenario_id: ScenarioId):
    return run_replay(state(request), scenario_id, "api")


def run_reset(st, trigger: str, actor: str | None) -> dict[str, Any]:
    try:
        result = st.write(lambda: baseline.load_baseline(st.store, trigger, actor))
    except baseline.BaselineFailed:
        raise ApiError(422, "baseline_failed", "The baseline could not be loaded; the old epoch stays current") from None
    snap = st.after_input(trigger)
    result["snapshot_id"] = snap.snapshot_id if snap else None
    return result


@router.post("/baseline/reset")
def reset(request: Request, body: ResetBody | None = None):
    actor = body.actor.name if body and body.actor else None
    return run_reset(state(request), "api", actor)


@router.post("/ranking/refresh")
def refresh(request: Request):
    st = state(request)
    if st.read_only:
        raise ApiError(503, "read_only", "The datastore is read-only; writes are refused")
    snap = st.recomputer.request("api")
    if snap is None:
        raise ApiError(503, "no_snapshot_yet", "No ranking snapshot exists yet")
    return snapshot_header(snap)


@router.get("/audit/export", response_class=PlainTextResponse)
def audit_export(request: Request, epoch: str = Query(default="all", pattern=r"^(all|current|[0-9]{1,6})$"),
                 case_id: str | None = Query(default=None, pattern=CASE_PATTERN)):
    st = state(request)
    with st.store.read() as conn:
        body = export.export_csv(conn, epoch, case_id)
    name = f"audit-{case_id or 'all'}-{epoch}.csv"
    return PlainTextResponse(body, media_type="text/csv",
                             headers={"content-disposition": f'attachment; filename="{name}"'})


def dmas_payload(st) -> list[dict[str, Any]]:
    snap = st.recomputer.current if st.recomputer else None
    with st.store.read() as conn:
        polygons = {r["dma_id"]: json.loads(r["geometry"]) for r in conn.execute("SELECT dma_id, geometry FROM dma_boundaries")}
        sites: dict[str, list] = {}
        for s in conn.execute("SELECT site_id, name, site_type, dma_id, lat, lon FROM critical_sites ORDER BY site_id"):
            sites.setdefault(s["dma_id"], []).append(dict(s))
        out = []
        for d in conn.execute("SELECT * FROM dma ORDER BY dma_id"):
            rec = snap.record(d["dma_id"]) if snap else None
            out.append({"dma_id": d["dma_id"], "name": d["name"], "zone_code": d["zone_code"],
                        "centroid_lat": d["centroid_lat"], "centroid_lon": d["centroid_lon"],
                        "population_est": d["population_est"], "critical_sites": sites.get(d["dma_id"], []),
                        "polygon": polygons.get(d["dma_id"]),
                        "status": None if rec is None else {
                            "rank": rec["rank"], "confidence_band": rec["confidence_band"],
                            "review_required": rec["review_required"], "degraded": rec["degraded"],
                            "next_step": rec["next_step"]}})
    return out


@router.get("/dmas")
def dmas(request: Request):
    return {"items": dmas_payload(state(request))}


def crews_payload(st) -> dict[str, Any]:
    with st.store.read() as conn:
        as_of = data_clock(conn)
        crews = [dict(r) for r in conn.execute("SELECT * FROM crews ORDER BY crew_id")]
        active = [dict(r) for r in conn.execute("SELECT case_id, dma_id, assigned_crew_id, status FROM cases"
                                                " WHERE assigned_crew_id IS NOT NULL AND status != 'closed'")]
    slots = free_slots(crews, active, as_of) if as_of else {}
    items = []
    for c in crews:
        s = slots.get(c["crew_id"], {})
        items.append({k: c[k] for k in ("crew_id", "crew_name", "crew_type", "assignee_role", "shift", "shift_start",
                                         "shift_end", "status", "max_jobs_per_shift")} |
                     {"on_shift_at_as_of": s.get("on_shift"), "free_slots": s.get("free", 0), "used": s.get("used", 0),
                      "reason": s.get("reason")})
    return {"as_of": as_of, "items": items}


@router.get("/crews")
def crews(request: Request):
    return crews_payload(state(request))
