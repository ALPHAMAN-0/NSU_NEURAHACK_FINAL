"""M8: logs, metrics and PII redaction (doc/11 sections 6.2-6.5, OPS-04, OPS-05, OPS-09).

- The event catalogue is closed: every `log_event` name in the code is in the catalogue, and every
  catalogue event has at least one emitter.
- A demo-like run writes the events of the catalogue at the levels of its level rule.
- A marker string and a phone number sent through every route, and through a failing role, never
  appear in a log line or an error response.
"""
from __future__ import annotations

import ast
import io
import json
import logging

import httpx
import pytest

from nrw.common import logs
from nrw.intelligence import app as intelligence_app
from tests.helpers import ROOT, InProcessClient
from tests.test_api import ANALYST, COORD, CREW, make_client
from tests.test_wording_lint import HUMAN

MARKER = "ZQXMARKER7731"
PHONE = "01712345678"
PHONE_INTL = "+8801812345678"
EMAIL = "someone.private@example.org"
SECRET_TEXT = f"{MARKER} call {PHONE} or {PHONE_INTL} or {EMAIL}"
LEAKS = (MARKER, PHONE, "1812345678", EMAIL)


@pytest.fixture()
def captured(monkeypatch):
    """Capture every nrw log line, also across `logs.configure`, which create_app calls."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    logs.add_handler(handler)
    original = logs.configure

    def configure(*args, **kwargs):
        original(*args, **kwargs)
        logging.getLogger("nrw").addHandler(handler)

    monkeypatch.setattr(logs, "configure", configure)
    yield stream
    logging.getLogger("nrw").removeHandler(handler)


def lines(stream) -> list[dict]:
    return [json.loads(x) for x in stream.getvalue().splitlines() if x.strip()]


def events(stream, name: str) -> list[dict]:
    return [x for x in lines(stream) if x["event"] == name]


# ------------------------------------------------------------------ the catalogue is closed
def emitted_names() -> set[str]:
    names = set()
    for path in (ROOT / "nrw").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "log_event":
                arg = node.args[1]
                assert isinstance(arg, ast.Constant), f"{path}: event name must be a literal"
                names.add(arg.value)
    return names


BASE_FIELDS = {"component", "event", "ts", "service", "request_id"}


def test_no_log_call_reuses_a_base_field_name():
    """`component`/`event` as a field would collide with log_event's own parameters (TypeError at
    run time, which once killed the model-service probe); the others would be dropped silently."""
    bad = []
    for path in (ROOT / "nrw").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "log_event":
                bad += [f"{path.name}:{node.lineno} {k.arg}" for k in node.keywords if k.arg in BASE_FIELDS]
    assert bad == []


def test_event_catalogue_is_closed():
    used = emitted_names()
    assert used <= logs.EVENTS, used - logs.EVENTS
    assert logs.EVENTS <= used, logs.EVENTS - used


# ------------------------------------------------------------------ a demo-like run
def test_demo_run_writes_catalogue_events_at_their_levels(captured):
    tc, st = make_client()
    try:
        bad = (ROOT / "Data_Pack/samples/invalid_ingest.csv").read_bytes()
        tc.post("/api/v1/ingest/dma_metrics", files={"file": ("invalid_ingest.csv", bad, "text/csv")})
        tc.post("/api/v1/ingest/dma_metrics", files={"file": ("empty.csv", b"", "text/csv")})
        for sid in ("b", "c", "c-restore", "e", "e"):
            tc.post(f"/api/v1/scenarios/{sid}/replay")
        snap = tc.get("/api/v1/queue").json()["snapshot_id"]
        tc.post("/api/v1/cases/CASE-WO-9100/transitions", json={
            "action": "assign", "actor": COORD, "snapshot_id": snap, "assigned_to": {"crew_id": "CREW-N1"},
            "review_note": "verify first"})
        tc.post("/api/v1/queue/DMA-JTR-002/reviews", json={"action": "validate_signal", "actor": ANALYST,
                                                           "note": "checked"})
        st.recomputer.client = InProcessClient(fail="timeout")
        tc.post("/api/v1/ranking/refresh")
        st.recomputer.client = InProcessClient(disabled={"citizen"})
        tc.post("/api/v1/ranking/refresh")
        tc.post("/api/v1/baseline/reset", json={"actor": COORD})
    finally:
        tc.__exit__(None, None, None)

    def level(name):
        return {x["level"] for x in events(captured, name)}

    # Six rejections of invalid_ingest.csv: row and field, never the row or the value.
    rejects = [x for x in events(captured, "ingest.reject") if x["file"] == "invalid_ingest.csv"]
    assert len(rejects) == 6 and level("ingest.reject") == {"WARNING"}
    assert {"row_number", "reason_code", "field", "batch_id", "file"} <= set(rejects[0])
    assert not any("value" in r or "row" in r for r in rejects)
    assert level("ingest.failed") == {"WARNING"}
    assert level("ingest.batch") == {"INFO"} and level("replay.applied") == {"INFO"}
    # The data clock: 16:14Z -> 18:00Z (c) -> 19:00Z (c-restore) -> 2025-12-02 (e), then the reset.
    clock = [(x["old_as_of"], x["as_of"]) for x in events(captured, "clock.advanced")]
    assert ("2025-12-01T16:14:00Z", "2025-12-01T18:00:00Z") in clock
    assert ("2025-12-01T18:00:00Z", "2025-12-01T19:00:00Z") in clock
    assert ("2025-12-01T19:00:00Z", "2025-12-02T00:00:00Z") in clock
    assert clock[-1][1] == "2025-12-01T16:14:00Z" and events(captured, "clock.advanced")[-1]["old_epoch"] == 1
    # Freeze: applied at WARNING for the two degraded DMAs, released at INFO by c-restore.
    applied = events(captured, "freeze.applied")
    assert {x["dma_id"] for x in applied} == {"DMA-GUL-014", "DMA-MDP-007"} and level("freeze.applied") == {"WARNING"}
    assert {x["dma_id"] for x in events(captured, "freeze.released")} == {"DMA-GUL-014", "DMA-MDP-007"}
    assert level("freeze.released") == {"INFO"}
    # Fusion events carry the versions (DLV-12); one decision per DMA per recompute.
    decisions = events(captured, "fusion.decision")
    assert decisions and all(d["policy_version"] == "policy-0.1.0" and "model_version" in d for d in decisions)
    assert {d["model_version"] for d in decisions if d["ranker"] == "fusion"} == {"roles-0.1.0"}
    assert all({"snapshot_id", "rank", "score", "confidence", "review_required", "conflicts", "gaps"} <= set(d)
               for d in decisions)
    assert len(decisions) == 8 * len(events(captured, "fusion.run"))
    # Fallback and recovery, one role down.
    assert level("fallback.engaged") == {"WARNING"} and level("fallback.cleared") == {"INFO"}
    unavailable = events(captured, "role.unavailable")
    assert {x["role"] for x in unavailable if "role" in x} == {"citizen"}          # one role down (refresh, reset)
    assert [x["reason"] for x in unavailable if "roles" in x] == ["timeout"]       # whole scoring call failed
    assert level("role.unavailable") == {"WARNING"} and level("role.scored") == {"INFO"}
    # Case and review events in the same stream (OPS-05), file-driven duplicate suppressed.
    assert {x["action"] for x in events(captured, "case.transition")} >= {"assign", "work_order_update"}
    assert len(events(captured, "signal.review")) == 1
    assert len(events(captured, "audit.duplicate_suppressed")) == 1
    assert len(events(captured, "baseline.reset")) == 2                          # startup and the reset
    for x in lines(captured):
        assert {"ts", "level", "service", "component", "event", "request_id"} <= set(x)
        assert x["event"] in logs.EVENTS
    # Every request id seen in the stream is a server token or a plain client token.
    assert all(x["request_id"] is None or len(x["request_id"]) <= 64 for x in lines(captured))


def test_replay_failed_and_write_refused_levels(captured, monkeypatch):
    tc, st = make_client()
    try:
        from nrw.ingest import scenarios
        monkeypatch.setitem(scenarios.SCENARIOS, "a",
                            (("dma_metrics", "dp", "samples/does_not_exist.csv"),))
        r = tc.post("/api/v1/scenarios/a/replay")
        assert r.status_code in (422, 500)
        st.read_only, st.read_only_reason = True, "datastore_error"
        assert tc.post("/api/v1/scenarios/b/replay").status_code == 503
    finally:
        tc.__exit__(None, None, None)
    assert {x["level"] for x in events(captured, "write.refused")} == {"WARNING"}


def test_metrics_exposed_on_both_services():
    tc, _ = make_client()
    try:
        tc.get("/api/v1/queue")
        body = tc.get("/metrics").text
        for name in ("nrw_http_requests_total", "nrw_http_request_seconds_bucket", "nrw_ingest_rows_total",
                     "nrw_recomputes_total", "nrw_recompute_seconds", "nrw_snapshot_age_seconds",
                     "nrw_model_service_up", "nrw_fallback_active", "nrw_degraded_dmas",
                     "nrw_review_required_items", "nrw_datastore_read_only"):
            assert name in body, name
        assert 'route="/api/v1/queue"' in body
    finally:
        tc.__exit__(None, None, None)
    from fastapi.testclient import TestClient
    with TestClient(intelligence_app.create_app()) as ic:
        assert ic.get("/health").json()["status"] in ("ok", "degraded")
        assert "nrw_role_available" in ic.get("/metrics").text


# ------------------------------------------------------------------ PII (doc/11 s6.4)
def reports_csv(text: str) -> bytes:
    head = "report_id,ts,channel,text,language,landmark,dma_id_hint,lat,lon,duplicate_of\n"
    good = f'RPT-9001,2025-12-01T16:20:00Z,app,"{text}",en,"{MARKER} Road",DMA-GUL-014,23.7561,90.3688,\n'
    bad = f'RPT-9002,not-a-time,app,"{text}",en,{MARKER},DMA-GUL-014,,,\n'
    unknown = f'RPT-9003,2025-12-01T16:21:00Z,app,"{text}",en,,DMA-{MARKER[:3]}-999,,,\n'
    return (head + good + bad + unknown).encode()


def test_marker_and_phone_never_logged_or_echoed(captured, monkeypatch):
    tc, st = make_client()
    errors: list[tuple[str, str]] = []      # (request, response body); only the body is checked

    def call(method, url, **kw):
        r = tc.request(method, url, **kw)
        if r.status_code >= 400:
            errors.append((f"{method} {url} -> {r.status_code}", r.text))
        return r

    hdr = {"x-request-id": SECRET_TEXT}
    actor = {"role": "coordinator", "name": SECRET_TEXT[:64]}
    try:
        # Ingest: a valid report holding the marker, an invalid one, an unknown DMA, a bad number.
        call("POST", "/api/v1/ingest/citizen_reports", headers=hdr,
             files={"file": ("reports.csv", reports_csv(SECRET_TEXT), "text/csv")})
        metrics_csv = ("dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags\n"
                       f"DMA-GUL-014,2025-12-01T00:00:00Z,{MARKER},21.5,778.0,ok\n"
                       f"DMA-GUL-014,2025-12-01T00:00:00Z,706.0,21.5,778.0,{MARKER}\n")
        call("POST", "/api/v1/ingest/dma_metrics", files={"file": ("m.csv", metrics_csv.encode(), "text/csv")})
        call("POST", "/api/v1/ingest/dma_metrics", files={"file": ("m.csv", SECRET_TEXT.encode() + b"\xff", "text/csv")})
        wo = {"wo_id": "WO-0000", "status": "closed", "closed_at": "2025-12-01T20:15:00Z",
              "resolution_code": "leak_repaired", "notes": SECRET_TEXT}
        call("POST", "/api/v1/ingest/work_order_update",
             files={"file": ("u.json", json.dumps(wo).encode(), "application/json")})
        call("POST", "/api/v1/ingest/pressure_feed_status",
             files={"file": ("p.json", json.dumps({"note": SECRET_TEXT}).encode(), "application/json")})
        call("GET", "/api/v1/ingest/rejections")
        # Cases: a valid assign with the marker in the note, then invalid bodies holding it.
        snap = tc.get("/api/v1/queue").json()["snapshot_id"]
        call("POST", "/api/v1/cases/CASE-WO-8831/transitions", headers=hdr, json={
            "action": "assign", "actor": actor, "snapshot_id": snap, "assigned_to": {"crew_id": "CREW-N1"},
            "review_note": SECRET_TEXT})
        call("POST", "/api/v1/cases/CASE-WO-8831/transitions",
             json={"action": "acknowledge", "actor": CREW, "notes": SECRET_TEXT})
        call("POST", "/api/v1/cases/CASE-WO-8831/transitions",
             json={"action": SECRET_TEXT, "actor": actor, "review_note": SECRET_TEXT})
        call("POST", "/api/v1/cases/CASE-WO-8831/transitions",
             json={"action": "close", "actor": COORD, "resolution_code": SECRET_TEXT, "notes": SECRET_TEXT})
        call("POST", "/api/v1/cases/CASE-WO-8831/transitions",
             json={"action": "escalate", "actor": COORD, "reason": SECRET_TEXT, "escalated_to": SECRET_TEXT[:64]})
        call("POST", "/api/v1/cases", json={"dma_id": "DMA-DHN-003", "actor": actor, "extra": SECRET_TEXT})
        call("POST", "/api/v1/cases", json={"dma_id": SECRET_TEXT, "actor": actor})
        # Analyst review: valid with the marker, then an unknown reason.
        call("POST", "/api/v1/queue/DMA-JTR-002/reviews",
             json={"action": "mark_false_positive", "actor": ANALYST, "reason": "billing_spike", "note": SECRET_TEXT})
        call("POST", "/api/v1/queue/DMA-JTR-002/reviews",
             json={"action": "mark_false_positive", "actor": ANALYST, "reason": SECRET_TEXT, "note": SECRET_TEXT})
        # Paths and queries holding the marker.
        for url in (f"/api/v1/queue/{MARKER}", f"/api/v1/cases/{MARKER}", f"/api/v1/cases?status={MARKER}",
                    f"/api/v1/audit/export?epoch={MARKER}", f"/api/v1/ingest/rejections?batch_id={MARKER}",
                    f"/dma/{MARKER}", f"/cases/{MARKER}", f"/api/v1/{MARKER}"):
            call("GET", url, headers=hdr)
        call("POST", f"/api/v1/scenarios/{MARKER}/replay")
        call("POST", f"/api/v1/ingest/{MARKER}", files={"file": ("x.csv", b"a\n", "text/csv")})
        call("POST", "/api/v1/baseline/reset", json={"actor": {"role": SECRET_TEXT, "name": "x"}})
        # UI forms (post-redirect-get): the marker in every free-text field.
        tc.cookies.set("nrw_role", "analyst")
        call("POST", "/ui/dma/DMA-JTR-002/review",
             data={"action": "validate_signal", "reason": "other", "note": SECRET_TEXT})
        tc.cookies.set("nrw_role", "coordinator")
        call("POST", "/ui/cases/CASE-WO-9100/transition",
             data={"action": "assign", "assign_to": "crew:CREW-N1", "review_note": SECRET_TEXT})
        call("POST", "/ui/cases/CASE-WO-9100/transition", data={"action": SECRET_TEXT})
        call("POST", "/ui/role", data={"role": SECRET_TEXT, "next": f"/{MARKER}"})
        call("POST", "/ui/ingest", data={"entity": "citizen_reports"},
             files={"file": ("reports.csv", reports_csv(SECRET_TEXT), "text/csv")})
        page = call("GET", f"/?msg={MARKER}&err={MARKER}&field={MARKER}").text
        assert MARKER not in HUMAN.sub("", page)            # flash shows known codes; stored notes stay quoted
        # A failing role whose exception text holds the marker: only the class is logged.
        def boom(*_a, **_k):
            raise RuntimeError(SECRET_TEXT)
        monkeypatch.setattr(intelligence_app.ROLE_MODULES["citizen"], "score_all", boom)
        call("POST", "/api/v1/ranking/refresh")
    finally:
        tc.__exit__(None, None, None)

    log_text = captured.getvalue()
    assert any(x["event"] == "role.unavailable" and x.get("error") == "RuntimeError" for x in lines(captured))
    assert len(errors) >= 15                                                       # the refusals did happen
    for leak in LEAKS:
        assert leak not in log_text, leak
        for request, body in errors:
            assert leak not in body, (leak, request, body)


# ------------------------------------------------------------------ the model-service probe (RES-01)
class FlakyModelService(InProcessClient):
    """In-process roles behind a switch: health() and score() fail while `up` is False."""

    def __init__(self):
        super().__init__()
        self.up = True

    def health(self):
        if not self.up:
            raise httpx.ConnectError("model service stopped")
        return {"status": "ok", "roles": {r: "ok" for r in ("temporal", "hydraulic", "citizen", "impact")}}

    def score(self, request):
        from nrw.fusion.recompute import ScoringError
        if not self.up:
            raise ScoringError("transport_error")
        return super().score(request)


def test_probe_engages_and_clears_the_fallback(captured):
    service = FlakyModelService()
    tc, st = make_client(service)
    try:
        st.probe_once()
        st.probe_once()
        assert tc.get("/health").json()["components"]["model_service"]["status"] == "up"
        service.up = False                                    # docker compose stop intelligence
        st.probe_once()
        assert tc.get("/api/v1/queue").json()["ranker"] == "fusion"      # one result is not a change yet
        st.probe_once()
        q = tc.get("/api/v1/queue").json()
        h = tc.get("/health").json()
        assert q["ranker"] == "fallback" and q["fallback_banner"]
        assert h["status"] == "degraded" and h["components"]["model_service"]["status"] == "down"
        assert all(i["review_required"] and i["confidence"] <= 0.30 for i in q["items"])
        service.up = True                                     # docker compose start intelligence
        st.probe_once()
        st.probe_once()
        q = tc.get("/api/v1/queue").json()
        assert q["ranker"] == "fusion" and not q["fallback_banner"]
        assert tc.get("/health").json()["status"] == "ok"
    finally:
        tc.__exit__(None, None, None)
    changes = events(captured, "health.change")
    assert [(x["status"], x["level"]) for x in changes] == [("up", "INFO"), ("down", "WARNING"), ("up", "INFO")]
    assert len(events(captured, "fallback.engaged")) == 1 and len(events(captured, "fallback.cleared")) == 1
