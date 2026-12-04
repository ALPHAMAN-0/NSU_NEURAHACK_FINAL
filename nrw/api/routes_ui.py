"""Operator UI (doc/07): server-rendered pages over the same service functions as `/api/v1`.

HTML routes and JSON routes are sibling thin wrappers (ADR 0003): the pages call `queue_payload`,
`dma_detail`, `run_transition` and friends from `routes_api`, never the JSON endpoints. Forms post
to `/ui/...` and redirect afterwards (post-redirect-get). The role switch is a cookie that selects
a UI role and its synthetic operator name (ADR 0013); the server repeats every check.

Every value on a page comes from a fusion-record field or a stored record (NO-13). Times are
stored in UTC and shown in UTC and UTC+6 (CNV-03). Stored text is rendered as text: template
auto-escaping stays on, and human notes and report text are shown as quotations (GRD-04).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, FastAPI, Path as PathParam, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from starlette.datastructures import UploadFile

from nrw.api import routes_api as api
from nrw.cases import transitions
from nrw.common.clock import fmt_both, parse_ts, wall_now
from nrw.common.http import ApiError
from nrw.common.policy import versions
from nrw.fusion import alert_bn, explain
from nrw.ingest import pipeline
from nrw.ingest.store import current_epoch

HERE = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(HERE / "templates"))

ROLE_COOKIE = "nrw_role"
ROLE_ORDER = ("temporal", "hydraulic", "citizen", "impact")
ISO_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
FIELD_RE = re.compile(r"^[a-z_.]{1,48}$")
CODE_RE = re.compile(r"^[a-z_]{1,48}$")
BATCH_RE = re.compile(r"^BATCH-[0-9a-f]{12}$")
UPLOAD_ENTITIES = ("dma_master", "dma_metrics", "citizen_reports", "work_orders", "pressure_events",
                   "critical_sites", "crews", "landmark_gazetteer", "pressure_feed_status",
                   "work_order_update", "dma_boundaries")
ACTION_DONE = {"assign": "assigned", "acknowledge": "acknowledged", "escalate": "escalated", "close": "closed"}

# Fixed messages for the post-redirect-get round trip. Only codes travel in the URL, never text,
# so a crafted link cannot put words on an operator's screen.
OK_TEXT = {
    "assigned": "Case assigned. The audit history has a new event.",
    "acknowledged": "Case acknowledged. The audit history has a new event.",
    "escalated": "Case escalated. The audit history has a new event.",
    "closed": "Case closed. The audit history has a new event.",
    "opened": "Case opened. The audit history has a new event.",
    "reviewed": "Review recorded in the audit history. The score and the rank are unchanged.",
    "role": "Role switched.",
    "ingested": "File ingested. See the batch below.",
}
ERR_TEXT = {
    "review_note_required": "This item needs human review: add a review note before assigning.",
    "invalid_transition": "That action is not allowed from the case's current status.",
    "role_not_allowed": "The selected UI role cannot perform this action.",
    "crew_at_capacity": "That crew has no free slot this shift.",
    "crew_not_on_shift": "That crew is not on shift at the data time.",
    "crew_not_available": "That crew is not available at the data time.",
    "validation_error": "The form was incomplete or had a value outside the allowed list.",
    "read_only": "The datastore is read-only; actions are refused until it recovers.",
    "case_already_open": "This DMA already has a case that is not closed.",
    "owner_required": "A case must always have an owner.",
    "file_invalid": "The file could not be read as a whole; nothing was written.",
    "file_too_large": "The file is larger than the upload limit; nothing was written.",
    "case_not_found": "Unknown case.",
    "dma_not_found": "Unknown DMA.",
    "no_snapshot_yet": "No ranking snapshot exists yet.",
}
FIELD_TEXT = {
    "review_note": "review note", "assigned_to": "assign to", "assigned_to.crew_id": "crew",
    "assigned_to.role": "role", "escalated_to": "escalate to", "reason": "reason",
    "resolution_code": "resolution code", "note": "note", "action": "action", "file": "file",
    "entity": "entity", "actor.role": "UI role", "actor.name": "operator name",
}
ROLE_DISPLAY = {
    "control_room_coordinator": "Control room coordinator", "crew_lead_night": "Crew lead (night)",
    "crew_lead_day": "Crew lead (day)", "nrw_analyst": "NRW analyst",
    "zone_engineer_mirpur": "Zone engineer (Mirpur)", "meter_audit_team": "Meter audit team",
}
REVIEW_REASON_TEXT = {"billing_spike": "Billing spike", "demand_surge": "Demand surge",
                      "duplicate_reports": "Duplicate reports", "sensor_or_data_fault": "Sensor or data fault",
                      "other": "Other"}
RESOLUTION_TEXT = {"leak_repaired": "Leak repaired", "no_leak_found": "No leak found",
                   "false_positive": "False positive", "other": "Other"}
EVENT_TEXT = {"case_opened": "Case opened", "assigned": "Assigned", "acknowledged": "Acknowledged",
              "escalated": "Escalated", "closed": "Closed", "signal_validated": "Signal validated",
              "false_positive_marked": "Marked false positive",
              "work_order_update": "Work order update (from file)", "owner_defaulted": "Owner defaulted"}
ORIGIN_MARK = {"generated": "G", "starter": "starter", "scenario": "scenario", "upload": "upload"}


# --------------------------------------------------------------------------- formatting filters
def both(value: Any) -> str:
    if value in (None, ""):
        return "—"
    try:
        return fmt_both(value)
    except (ValueError, TypeError):
        return str(value)


def times(value: Any) -> str:
    """Rewrite every UTC timestamp inside a stored string into both zones."""
    return ISO_RE.sub(lambda m: fmt_both(m.group(0)), str(value))


def num(value: Any, digits: int = 2) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, float)):
        text = f"{value:.{digits}f}"
        return text.rstrip("0").rstrip(".") if "." in text else text
    return str(value)


def compact(value: Any) -> str:
    """A stored detail value as short text: numbers trimmed, times in both zones."""
    if isinstance(value, dict):
        return "; ".join(f"{k.replace('_', ' ')} {compact(v)}" for k, v in value.items())
    if isinstance(value, list):
        if not value:
            return "none"
        return " | ".join(compact(v) for v in value)
    if isinstance(value, (int, float, bool)) or value is None:
        return num(value)
    return times(value)


def conf(value: Any) -> str:
    return "n/a" if value is None else f"{float(value):.2f}"


def flags_text(stored: str | None) -> str:
    """Stored flags are a JSON array; shown pipe-separated as in the CSV convention (CNV-01)."""
    try:
        flags = json.loads(stored or "[]")
    except ValueError:
        return str(stored)
    return "|".join(flags) if isinstance(flags, list) else str(flags)


def age_text(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 90:
        return f"{seconds} s"
    if seconds < 90 * 60:
        return f"{round(seconds / 60)} min"
    if seconds < 48 * 3600:
        return f"{round(seconds / 3600, 1)} h"
    return f"{round(seconds / 86400, 1)} d"


templates.env.filters.update({
    "both": both, "times": times, "num": num, "compact": compact, "conf": conf,
    "pattern": lambda t: explain.PATTERN_LABELS.get(t, t),
    "hyp": lambda h: explain.HYPOTHESIS_TEXT.get(h, h),
    "hstatus": lambda s: explain.STATUS_TEXT.get(s, s),
    "rule": lambda r: explain.RULE_TEXT.get(r, r.replace("_", " ")),
    "roletext": lambda r: explain.ROLE_TEXT.get(r, r),
    "datarole": lambda r: ROLE_DISPLAY.get(r or "", r or "—"),
    "event": lambda e: EVENT_TEXT.get(e, (e or "").replace("_", " ")),
    "fpreason": lambda r: REVIEW_REASON_TEXT.get(r or "", r or ""),
    "resolution": lambda r: RESOLUTION_TEXT.get(r or "", r or "—"),
    "words": lambda s: (s or "").replace("_", " "),
})


# --------------------------------------------------------------------------- request helpers
def ui_role(request: Request) -> str:
    role = request.cookies.get(ROLE_COOKIE)
    return role if role in transitions.UI_ROLES else "coordinator"


def actor(role: str) -> dict[str, str]:
    return {"role": role, "name": transitions.DEFAULT_NAME[role]}


def st_of(request: Request):
    return request.app.state.nrw


def current(st):
    return st.recomputer.current if st.recomputer else None


def flash(request: Request) -> dict[str, str] | None:
    q = request.query_params
    ok, err = q.get("ok"), q.get("err")
    if ok and ok in OK_TEXT:
        return {"kind": "ok", "text": OK_TEXT[ok]}
    if err and CODE_RE.match(err):
        text = ERR_TEXT.get(err, "The action was refused.")
        field = q.get("field")
        if field and FIELD_RE.match(field) and field in FIELD_TEXT:
            text += f" (field: {FIELD_TEXT[field]})"
        return {"kind": "err", "text": text, "code": err}
    return None


def redirect(path: str, **params: str | None) -> RedirectResponse:
    query = urlencode({k: v for k, v in params.items() if v})
    return RedirectResponse(f"{path}?{query}" if query else path, status_code=303)


def refused(path: str, exc: Exception) -> RedirectResponse:
    if isinstance(exc, ApiError):
        field = exc.details[0].get("field") if exc.details else None
        return redirect(path, err=exc.code, field=field if isinstance(field, str) else None)
    if isinstance(exc, ValidationError):
        errors = exc.errors()
        loc = ".".join(str(p) for p in errors[0].get("loc", ())) if errors else None
        return redirect(path, err="validation_error", field=loc)
    raise exc


async def form_dict(request: Request) -> dict[str, str]:
    """Text fields of a posted form; file parts are ignored here."""
    form = await request.form()
    return {k: v for k, v in form.items() if isinstance(v, str)}


def safe_next(value: str | None) -> str:
    if value and value.startswith("/") and not value.startswith("//") and "\\" not in value and len(value) < 200:
        return value.split("?")[0]
    return "/"


# --------------------------------------------------------------------------- status strip
def status_context(st) -> dict[str, Any]:
    snap = current(st)
    health = st.health()
    rstat = st.recomputer.status() if st.recomputer else {}
    now = wall_now()
    ctx: dict[str, Any] = {
        "now": now, "health": health, "versions": versions(), "snap": snap,
        "recompute_pending": bool(rstat.get("recompute_pending")) and snap is not None,
        "recompute_failed": rstat.get("recompute_failed"),
        "read_only": st.read_only, "read_only_reason": st.read_only_reason,
        "model_service": health["components"]["model_service"],
        "datastore": health["components"]["datastore"]["status"],
    }
    if snap is not None:
        gaps = sorted({g for r in snap.records for g in r.get("gaps", [])})
        role_status = snap.header.get("role_status") or {}
        ctx.update({
            "age": age_text((now - parse_ts(snap.computed_at)).total_seconds()),
            "gaps": gaps or sorted(r for r, s in role_status.items() if s != "ok"),
            "ingest": snap.header.get("global_ingest_status") or {"status": "ok", "effective_at": None},
            "banner": snap.header.get("fallback_banner"),
            "degraded_dmas": snap.header.get("degraded_dmas", []),
            "review_count": snap.header.get("review_required_count", 0),
        })
    return ctx


def page(request: Request, name: str, active: str, status_code: int = 200, **context: Any) -> HTMLResponse:
    st = st_of(request)
    role = ui_role(request)
    base = {
        "role": role, "role_label": transitions.UI_ROLE_LABELS[role], "operator": transitions.DEFAULT_NAME[role],
        "ui_roles": transitions.UI_ROLE_LABELS, "status": status_context(st), "read_only": st.read_only,
        "active": active, "flash": flash(request), "path": request.url.path,
    }
    return templates.TemplateResponse(request, name, {**base, **context}, status_code=status_code)


def error_page(request: Request, exc: ApiError) -> HTMLResponse:
    return page(request, "error.html", "", status_code=exc.status, code=exc.code,
                text=ERR_TEXT.get(exc.code, "The page could not be shown."))


# --------------------------------------------------------------------------- queue view model
def _pattern_ev(item: dict[str, Any], ptype: str) -> dict[str, Any] | None:
    return next((p["evidence"] for p in item.get("patterns") or [] if p["type"] == ptype), None)


def sub_line(item: dict[str, Any], name: str) -> str:
    """The sub-factors under the factor bar (doc/07 s5.1), from record fields and the case join."""
    f = next((x for x in item.get("factors") or [] if x["name"] == name), None)
    if f is None:
        return ""
    if (f.get("detail") or {}).get("status") == "unavailable":
        return "unavailable – counts as 0"
    if name == "temporal":
        line = explain.factor_line(item, "temporal")
        ev = _pattern_ev(item, "night_flow_uplift")
        if ev and ev.get("apparent_loss_change_kl") is not None:
            line += f" ({num(ev['apparent_loss_change_kl'], 1)} kL/day vs baseline)"
        return line
    if name == "hydraulic":
        parts = []
        pe = _pattern_ev(item, "pressure_event")
        parts.append(f"pressure event {pe['event_id']} {pe['severity']}, {pe['state']}" if pe
                     else f"pressure component {num(f['detail'].get('pressure_component'))}")
        wo = _pattern_ev(item, "long_open_work_order")
        if wo:
            parts.append(f"{wo['wo_id']} open {wo['age_days']} d")
        parts.append(f"feed {f['detail'].get('feed_status', 'n/a')}")
        return "; ".join(parts)
    if name == "citizen":
        line = explain.factor_line(item, "citizen")
        ev = _pattern_ev(item, "report_cluster")
        if ev and ev.get("channel_mix"):
            line += "; channels " + ", ".join(f"{k} {v}" for k, v in ev["channel_mix"].items())
        return line
    imp = item.get("impact") or {}
    parts = []
    sites = sorted(imp.get("critical_sites") or [], key=lambda s: s["distance_m"])
    parts.append(f"{sites[0]['site_type']} {int(sites[0]['distance_m'])} m" if sites else "no critical site")
    if imp.get("population_est"):
        parts.append(f"population {imp['population_est']}")
    band = imp.get("nrw_band_kl_day")
    if band:
        parts.append(f"NRW band {num(band['low'], 1)}-{num(band['high'], 1)} kL/day (estimate)")
    for c in item.get("cases") or []:
        if c.get("sla_hours_remaining") is not None:
            parts.append(f"SLA {num(c['sla_hours_remaining'], 0)} h as supplied")
        if c.get("priority_hint"):
            parts.append(f"priority_hint {c['priority_hint']}")
    return "; ".join(parts)


FACTOR_LETTER = {"temporal": "T", "hydraulic": "H", "citizen": "C", "impact": "I"}


def factor_segments(item: dict[str, Any]) -> list[dict[str, Any]]:
    segs = []
    for f in item.get("factors") or []:
        role = f["name"] if f["name"] in FACTOR_LETTER else None
        segs.append({
            "name": f["name"], "role": role, "letter": FACTOR_LETTER.get(f["name"], "R"),
            "label": explain.ROLE_TEXT.get(f["name"], f["name"].replace("_", " ")),
            "points": f["contribution"], "value": f["value"], "weight": f["weight"],
            "width": max(0.0, min(100.0, float(f["contribution"]))),
            "line": sub_line(item, f["name"]) if role else compact(f.get("detail") or {}),
        })
    return segs


def queue_rows(st) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    payload = api.queue_payload(st)
    with st.store.read() as conn:
        case_rows = {c["case_id"]: c for c in transitions.list_cases(conn, current(st), open_only=True)}
    rows = []
    for item in payload["items"]:
        item["cases"] = [case_rows.get(c["case_id"], c) for c in item["cases"]]
        rows.append({
            "item": item, "segments": factor_segments(item), "labels": explain.pattern_labels(item),
            "crew_text": explain.crew_text(item),
            "in_capacity": bool((item.get("crew") or {}).get("slot")),
        })
    last_in = max((i for i, r in enumerate(rows) if r["in_capacity"]), default=-1)
    for i, r in enumerate(rows):
        r["capacity_line_after"] = i == last_in
    return payload, rows


def unresolved_view(st, unresolved: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not unresolved:
        return []
    ids = [u["report_id"] for u in unresolved]
    with st.store.read() as conn:
        stored = {r["report_id"]: dict(r) for r in conn.execute(
            f"SELECT report_id, ts, channel, text, landmark FROM citizen_reports WHERE report_id IN"
            f" ({','.join('?' * len(ids))})", ids)}
    return [{**u, **stored.get(u["report_id"], {})} for u in unresolved]


# --------------------------------------------------------------------------- evidence card view model
def card_context(st, dma_id: str) -> dict[str, Any]:
    detail = api.dma_detail(st, dma_id)
    record = detail["record"]
    with st.store.read() as conn:
        master = dict(conn.execute("SELECT * FROM dma WHERE dma_id = ?", (dma_id,)).fetchone())
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM dma_metrics WHERE dma_id = ? AND ts <= ? ORDER BY ts DESC LIMIT 7",
            (dma_id, record["as_of"]))]
        site_names = {r["site_id"]: r["name"] for r in conn.execute("SELECT site_id, name FROM critical_sites")}
        citizen = record["roles"].get("citizen") or {}
        role_reports = (citizen.get("details") or {}).get("reports") or []
        if role_reports:
            ids = [r["report_id"] for r in role_reports]
            stored = {r["report_id"]: dict(r) for r in conn.execute(
                f"SELECT * FROM citizen_reports WHERE report_id IN ({','.join('?' * len(ids))})", ids)}
            reports = [{**stored.get(r["report_id"], {}), **r, "annotated": True} for r in role_reports]
        else:
            reports = [{**dict(r), "annotated": False} for r in conn.execute(
                "SELECT * FROM citizen_reports WHERE dma_id_hint = ? AND ts <= ? ORDER BY ts DESC LIMIT 20",
                (dma_id, record["as_of"]))]
        all_cases = transitions.list_cases(conn, current(st), dma_id=dma_id)
    for r in rows:
        if r["inflow_kl"] is not None and r["metered_consumption_kl"] is not None:
            r["apparent_loss_kl"] = r["inflow_kl"] - r["metered_consumption_kl"]
        else:
            r["apparent_loss_kl"] = None
        r["origin_mark"] = ORIGIN_MARK.get(r["row_origin"], r["row_origin"])
        r["flags_text"] = flags_text(r["data_quality_flags"])
    temporal = record["roles"].get("temporal") or {}
    td = temporal.get("details") or {}
    nf = _pattern_ev(record, "night_flow_uplift")
    trace_by_rule = {t["rule"]: t for t in record.get("policy_trace", [])}
    conflicts = [{"rule": c, "trace": trace_by_rule.get(c)} for c in record.get("conflicts", [])]
    sites = [{**s, "name": s.get("name") or site_names.get(s["site_id"])}
             for s in sorted(record["impact"].get("critical_sites") or [], key=lambda s: s["distance_m"])]
    pressure = record["freshness"]["pressure"]
    return {
        "record": record, "master": master, "card": detail["evidence_card"], "alert": detail["bangla_alert"],
        "confidence_text": explain.confidence_text(record), "rows": rows,
        "baseline_median": td.get("baseline_median_night_flow_kl_h"),
        "baseline_mix": (nf or {}).get("baseline_mix") or (f"28-day baseline: {td['baseline_mix_text']}"
                                                           if td.get("baseline_mix_text") else None),
        "reports": reports, "sites": sites, "conflicts": conflicts, "cases": all_cases,
        "open_cases": [c for c in all_cases if c["status"] != "closed"],
        "latest_review": detail["latest_review"], "roles": ROLE_ORDER,
        "segments": factor_segments({**record, "cases": detail["cases"]}),
        "no_last_live": pressure.get("sensor_id") and not pressure.get("last_live_at"),
        "fp_reasons": REVIEW_REASON_TEXT,
    }


# --------------------------------------------------------------------------- map view model
def map_context(st) -> dict[str, Any]:
    dmas = api.dmas_payload(st)
    snap = current(st)
    points: list[tuple[float, float]] = []
    for d in dmas:
        points.append((d["centroid_lon"], d["centroid_lat"]))
        for s in d["critical_sites"]:
            points.append((s["lon"], s["lat"]))
        for ring in _rings(d["polygon"]):
            points.extend((p[0], p[1]) for p in ring)
    min_lon, max_lon = min(p[0] for p in points), max(p[0] for p in points)
    min_lat, max_lat = min(p[1] for p in points), max(p[1] for p in points)
    k = 0.915   # cos(23.8 deg): keeps the synthetic coordinates roughly to scale
    box_w, box_h, pad_x, pad_y = 860.0, 640.0, 90.0, 40.0
    span_x = max((max_lon - min_lon) * k, 1e-6)
    span_y = max(max_lat - min_lat, 1e-6)
    scale = min((box_w - 2 * pad_x) / span_x, (box_h - 2 * pad_y) / span_y)
    width = box_w
    height = span_y * scale + 2 * pad_y
    off_x = (box_w - span_x * scale) / 2     # centre the drawing horizontally

    def xy(lon: float, lat: float) -> tuple[float, float]:
        return round(off_x + (lon - min_lon) * k * scale, 1), round(pad_y + (max_lat - lat) * scale, 1)

    shapes, markers, sites = [], [], []
    for d in dmas:
        rec = snap.record(d["dma_id"]) if snap else None
        style = {
            "priority": rec["priority_score"] if rec else 0.0,
            "opacity": round(0.12 + 0.78 * (rec["priority_score"] if rec else 0.0) / 100.0, 3),
            "band": rec["confidence_band"] if rec else "none", "degraded": bool(rec and rec["degraded"]),
            "rank": rec["rank"] if rec else None, "review": bool(rec and rec["review_required"]),
            "dma_id": d["dma_id"], "name": d["name"],
        }
        cx, cy = xy(d["centroid_lon"], d["centroid_lat"])
        if d["polygon"]:
            for ring in _rings(d["polygon"]):
                pts = [xy(p[0], p[1]) for p in ring]
                shapes.append({**style, "points": " ".join(f"{x},{y}" for x, y in pts),
                               "lx": max(x for x, _ in pts) + 8, "ly": cy + 4})
        else:
            r = round(7 + 9 * style["priority"] / 100.0, 1)
            markers.append({**style, "cx": cx, "cy": cy, "r": r, "lx": round(cx + r + 6, 1), "ly": cy + 4})
        for s in d["critical_sites"]:
            sx, sy = xy(s["lon"], s["lat"])
            sites.append({**s, "x": sx, "y": sy})
    return {"shapes": shapes, "markers": markers, "sites": sites, "width": width, "height": round(height, 1),
            "dmas": dmas}


def _rings(geometry: dict[str, Any] | None) -> list[list[list[float]]]:
    if not geometry:
        return []
    if geometry.get("type") == "Polygon":
        return [geometry["coordinates"][0]]
    if geometry.get("type") == "MultiPolygon":
        return [poly[0] for poly in geometry["coordinates"]]
    return []


# --------------------------------------------------------------------------- routes
router = APIRouter(include_in_schema=False)


@router.get("/", response_class=HTMLResponse)
def queue_page(request: Request):
    st = st_of(request)
    if current(st) is None:
        return page(request, "queue.html", "queue", snap=None)
    payload, rows = queue_rows(st)
    return page(request, "queue.html", "queue", snap=current(st), payload=payload, rows=rows,
                unresolved=unresolved_view(st, payload["unresolved_reports"]), ward=api.dmas_payload(st),
                crews=payload["crews"])


@router.get("/ui/partials/queue", response_class=HTMLResponse)
def queue_partial(request: Request):
    st = st_of(request)
    if current(st) is None:
        return page(request, "_queue.html", "queue", snap=None)
    payload, rows = queue_rows(st)
    return page(request, "_queue.html", "queue", snap=current(st), payload=payload, rows=rows,
                unresolved=unresolved_view(st, payload["unresolved_reports"]), crews=payload["crews"])


@router.get("/ui/partials/status", response_class=HTMLResponse)
def status_partial(request: Request):
    return page(request, "_status.html", "")


@router.post("/ui/role")
async def switch_role(request: Request):
    form = await form_dict(request)
    role = form.get("role")
    target = safe_next(form.get("next"))
    if role not in transitions.UI_ROLES:
        return redirect(target, err="validation_error", field="actor.role")
    response = redirect(target, ok="role")
    response.set_cookie(ROLE_COOKIE, role, httponly=True, samesite="lax", max_age=12 * 3600)
    return response


@router.get("/dma/{dma_id}", response_class=HTMLResponse)
def dma_page(request: Request, dma_id: str = PathParam(pattern=api.DMA_PATTERN)):
    st = st_of(request)
    try:
        ctx = card_context(st, dma_id)
    except ApiError as exc:
        return error_page(request, exc)
    return page(request, "dma.html", "queue", **ctx)


@router.post("/ui/dma/{dma_id}/review")
async def dma_review(request: Request, dma_id: str = PathParam(pattern=api.DMA_PATTERN)):
    st = st_of(request)
    form = await form_dict(request)
    back = f"/dma/{dma_id}"
    try:
        body = api.ReviewBody.model_validate({
            "action": form.get("action"), "actor": actor(ui_role(request)),
            "reason": form.get("reason") or None, "note": form.get("note") or ""})
        snap = current(st)
        st.tx(lambda conn: transitions.review_signal(conn, dma_id, body.model_dump(), snap, "ui"))
    except (ApiError, ValidationError) as exc:
        return refused(back, exc)
    return redirect(back, ok="reviewed")


@router.get("/cases", response_class=HTMLResponse)
def cases_page(request: Request):
    st = st_of(request)
    snap = current(st)
    with st.store.read() as conn:
        items = transitions.list_cases(conn, snap)
        epoch = current_epoch(conn)
    return page(request, "cases.html", "cases", cases=items, epoch=epoch,
                step_text={r["dma_id"]: explain.next_step_text(r) for r in (snap.records if snap else [])})


@router.post("/ui/cases")
async def open_case(request: Request):
    st = st_of(request)
    form = await form_dict(request)
    dma_id = form.get("dma_id") or ""
    back = f"/dma/{dma_id}" if re.match(api.DMA_PATTERN, dma_id) else "/cases"
    try:
        body = api.OpenCaseBody.model_validate({"dma_id": dma_id, "actor": actor(ui_role(request))})
        snap = current(st)
        result = st.tx(lambda conn: transitions.open_case(conn, body.dma_id, body.actor.model_dump(), snap, "ui"))
        st.after_input("case")
    except (ApiError, ValidationError) as exc:
        return refused(back, exc)
    return redirect(f"/cases/{result['case']['case_id']}", ok="opened")


@router.get("/cases/{case_id}", response_class=HTMLResponse)
def case_page(request: Request, case_id: str = PathParam(pattern=api.CASE_PATTERN)):
    st = st_of(request)
    snap = current(st)
    role = ui_role(request)
    try:
        with st.store.read() as conn:
            case = transitions.case_view(transitions.get_case(conn, case_id), snap)
            events = transitions.case_events(conn, case_id)
    except ApiError as exc:
        return error_page(request, exc)
    record = snap.record(case["dma_id"]) if snap else None
    crews = api.crews_payload(st)
    return page(request, "case.html", "cases", case=case, events=events, record=record,
                next_step_text=explain.next_step_text(record) if record else "Not assessed – no snapshot yet",
                actions=transitions.allowed_actions(case["status"], role), crews=crews["items"],
                data_roles=transitions.DATA_ROLES, resolution_codes=transitions.RESOLUTION_CODES,
                snapshot_id=snap.snapshot_id if snap else None)


@router.post("/ui/cases/{case_id}/transition")
async def case_transition(request: Request, case_id: str = PathParam(pattern=api.CASE_PATTERN)):
    st = st_of(request)
    form = await form_dict(request)
    back = f"/cases/{case_id}"
    action = form.get("action")
    body: dict[str, Any] = {"action": action, "actor": actor(ui_role(request)),
                            "snapshot_id": form.get("snapshot_id") or None}
    if action == "assign":
        kind, _, value = (form.get("assign_to") or "").partition(":")
        body["assigned_to"] = ({"crew_id": value} if kind == "crew" else {"role": value} if kind == "role" else None)
        body["review_note"] = form.get("review_note") or None
    elif action == "escalate":
        body["escalated_to"] = form.get("escalated_to") or None
        body["reason"] = form.get("reason") or None
    elif action == "close":
        body["resolution_code"] = form.get("resolution_code") or None
        body["notes"] = form.get("notes") or None
    try:
        model = api.TransitionBody.model_validate(body)
        api.run_transition(st, case_id, model.model_dump(), "ui")
    except (ApiError, ValidationError) as exc:
        return refused(back, exc)
    return redirect(back, ok=ACTION_DONE[model.action])


@router.get("/map", response_class=HTMLResponse)
def map_page(request: Request):
    return page(request, "map.html", "map", **map_context(st_of(request)))


@router.get("/ingest", response_class=HTMLResponse)
def ingest_page(request: Request):
    st = st_of(request)
    batch_id = request.query_params.get("batch")
    with st.store.read() as conn:
        batches = [dict(r) for r in conn.execute("SELECT * FROM ingest_batches ORDER BY rowid DESC LIMIT 100")]
        rejections = [dict(r) for r in conn.execute(
            "SELECT batch_id, epoch, row_number, reason_code, field FROM ingest_rejections ORDER BY rowid DESC LIMIT 300")]
        highlight = None
        if batch_id and BATCH_RE.match(batch_id):
            row = conn.execute("SELECT * FROM ingest_batches WHERE batch_id = ?", (batch_id,)).fetchone()
            highlight = dict(row) if row else None
    return page(request, "ingest.html", "ingest", batches=batches, rejections=rejections, highlight=highlight,
                entities=UPLOAD_ENTITIES, max_bytes=st.settings.max_upload_bytes)


@router.post("/ui/ingest")
async def ingest_upload(request: Request):
    st = st_of(request)
    form = await request.form()
    entity, upload = form.get("entity"), form.get("file")
    if entity not in UPLOAD_ENTITIES:
        return redirect("/ingest", err="validation_error", field="entity")
    if not isinstance(upload, UploadFile):
        return redirect("/ingest", err="validation_error", field="file")
    data = await upload.read(st.settings.max_upload_bytes + 1)
    name = Path(upload.filename or "upload").name[:128] or "upload"
    try:
        result = st.tx(lambda conn: pipeline.ingest_bytes(conn, entity, data, name, row_origin="upload",
                                                          epoch=current_epoch(conn), source="ui",
                                                          max_bytes=st.settings.max_upload_bytes))
    except ApiError as exc:
        return refused("/ingest", exc)
    st.after_input("ingest", changed=result.accepted > 0)
    if result.status == "failed":
        return redirect("/ingest", err="file_invalid", batch=result.batch_id)
    return redirect("/ingest", ok="ingested", batch=result.batch_id)


@router.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


def mount_ui(app: FastAPI) -> None:
    app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")
    app.include_router(router)

