"""M6: operator UI pages (doc/07). Pages render from the snapshot and stored records, forms post
to /ui/... and redirect (post-redirect-get), and the role cookie decides which actions are offered."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from nrw.api import state as state_mod
from nrw.api.app import create_app
from nrw.api.routes_ui import ROLE_COOKIE
from nrw.api.state import AppState
from nrw.ingest.store import Store
from tests.helpers import DP, InProcessClient
from tests.test_api import make_client


@pytest.fixture()
def ui():
    tc, st = make_client()
    tc.follow_redirects = False
    yield tc, st
    tc.__exit__(None, None, None)


def as_role(tc: TestClient, role: str) -> None:
    tc.cookies.set(ROLE_COOKIE, role)


def post(tc: TestClient, path: str, **form):
    r = tc.post(path, data=form)
    assert r.status_code == 303, r.text
    return r.headers["location"]


def events(tc, case_id):
    return tc.get(f"/api/v1/cases/{case_id}/events").json()["items"]


# ------------------------------------------------------------------ pages render
@pytest.mark.parametrize("path", ["/", "/ui/partials/queue", "/ui/partials/status", "/dma/DMA-GUL-014",
                                  "/dma/DMA-BRD-005", "/cases", "/cases/CASE-WO-8831", "/map", "/ingest"])
def test_pages_render(ui, path):
    tc, _ = ui
    r = tc.get(path)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")


def test_queue_page(ui):
    tc, _ = ui
    html = tc.get("/").text
    # Status strip: data time and system time apart, both zones (CNV-03).
    assert "Data time</dt><dd>2025-12-01 16:14 UTC | 2025-12-01 22:14 UTC+6</dd>" in html
    assert "System time" in html and "policy-0.1.0" in html and "roles-0.1.0" in html
    # One row per DMA, in rank order, each linking to its evidence card.
    rows = re.findall(r'<article class="qrow[^"]*" id="row-(DMA-[A-Z]{3}-\d{3})"', html)
    q = tc.get("/api/v1/queue").json()
    assert rows == [i["dma_id"] for i in q["items"]] and len(rows) == 8
    # Explicit ranking factors with four segments (FN-03), confidence and next step on the row.
    first = html.split('id="row-DMA-GUL-014"')[1].split("</article>")[0]
    for role in ("temporal", "hydraulic", "citizen", "impact"):
        assert f"seg seg-{role}" in first
    assert "Confidence <b>0.90</b>" in first and "Acoustic crew – verify before excavation" in first
    assert "WO-8831 open 13 d" in first and "SLA 36 h as supplied" in first and "NRW band" in first
    assert "CREW-N1, slot 1 of 2 – coordinator decides" in first and "CASE-WO-8831" in first
    # Capacity line after the last item with a crew slot (CAP-04); ward context and unresolved panel.
    assert html.count("Crew capacity line") == 1
    assert "Ward context" in html and "Reports needing location review" in html
    assert html.count("no – marker only") == 6                           # RDM-09: 2 of 8 polygons
    # Offline: no external script, stylesheet or font (OPS-03).
    assert not re.search(r'(src|href)="https?://', html)
    # HTMX refresh every 5 s for the queue and the status strip.
    assert 'hx-get="/ui/partials/queue" hx-trigger="every 5s"' in html
    assert 'hx-get="/ui/partials/status" hx-trigger="every 5s"' in html


def test_evidence_card(ui):
    tc, _ = ui
    html = tc.get("/dma/DMA-GUL-014").text
    assert "PRIORITY CASE: DMA-GUL-014 | Rank #1" in html
    for line in ("Pattern:", "Evidence:", "Impact:", "Next step:", "Caveat:"):
        assert line in html
    assert "28-day baseline: 25 generated days + 3 starter days" in html          # EXP-05
    for block in ("Where signals disagree", "Fusion trace", "Alternatives considered", "What humans still decide",
                  "Last 7 daily rows", "Citizen reports", "Bangla alert", "Analyst review"):
        assert block in html
    for hyp in ("Physical loss (suspected loss)", "Billing-cycle data artifact", "Demand surge (heat)",
                "Duplicated / viral reports", "Sensor or data fault"):
        assert hyp in html                                                        # EXP-03
    assert "Who owns the case" in html                                            # EXP-04
    assert "DMA-GUL-014 এলাকায় রাতে পানির প্রবাহ স্বাভাবিকের চেয়ে ১৮% বেশি।" in html  # FN-11
    assert 'lang="bn"' in html
    assert "Mohammadpur Community Clinic" in html and "147 m" in html             # CAP-15
    assert "<b>G</b>" in html and "<b>starter</b>" in html                        # generated rows marked
    assert '["ok"]' not in html                                                   # flags shown as tokens
    assert "snapshot SNAP-1-" in html and "ranker fusion" in html


def test_unknown_pages_are_html_errors(ui):
    tc, _ = ui
    r = tc.get("/dma/DMA-XXX-999")
    assert r.status_code == 404 and "Unknown DMA." in r.text and r.headers["content-type"].startswith("text/html")
    r = tc.get("/cases/CASE-WO-0000")
    assert r.status_code == 404 and "Unknown case." in r.text
    assert tc.get("/dma/not-a-dma").status_code == 422


def test_no_snapshot_yet_state():
    st = AppState(store=Store(":memory:"), client=InProcessClient())
    app = create_app(st, background=False)
    with TestClient(app) as tc:
        app.state.boot_thread.join(timeout=60)
        st.recomputer.current = None
        html = tc.get("/").text
        assert "No ranking snapshot yet" in html and "qrow" not in html
        assert "No ranking snapshot yet" in tc.get("/ui/partials/queue").text


# ------------------------------------------------------------------ role switch
def test_role_switch_cookie(ui):
    tc, _ = ui
    loc = post(tc, "/ui/role", role="analyst", next="/dma/DMA-GUL-014")
    assert loc == "/dma/DMA-GUL-014?ok=role"
    assert tc.cookies.get(ROLE_COOKIE) == "analyst"
    assert "Analyst C" in tc.get("/").text
    assert post(tc, "/ui/role", role="admin", next="/").startswith("/?err=validation_error")
    assert post(tc, "/ui/role", role="coordinator", next="//elsewhere.example/x") == "/?ok=role"   # no open redirect


def test_role_decides_offered_actions(ui):
    tc, _ = ui
    as_role(tc, "coordinator")
    html = tc.get("/cases/CASE-WO-8831").text
    assert 'name="action" value="assign"' in html and 'value="acknowledge"' not in html
    assert "Validate signal" not in tc.get("/dma/DMA-GUL-014").text
    as_role(tc, "crew_lead")
    html = tc.get("/cases/CASE-WO-8831").text
    assert 'value="assign"' not in html and 'value="close"' in html
    as_role(tc, "analyst")
    html = tc.get("/dma/DMA-GUL-014").text
    assert "Validate signal" in html and "Mark false positive" in html


# ------------------------------------------------------------------ case workflow through the forms
def test_assign_then_acknowledge_through_forms(ui):
    tc, _ = ui
    snap = tc.get("/api/v1/queue").json()["snapshot_id"]
    as_role(tc, "coordinator")
    loc = post(tc, "/ui/cases/CASE-WO-8831/transition", action="assign", snapshot_id=snap,
               assign_to="crew:CREW-N1", review_note="Verify with the acoustic crew first")
    assert loc == "/cases/CASE-WO-8831?ok=assigned"
    html = tc.get(loc).text
    assert "Case assigned." in html and "st-assigned" in html and "CREW-N1" in html
    assert "Coordinator A" in html and "Verify with the acoustic crew first" in html
    as_role(tc, "crew_lead")
    assert post(tc, "/ui/cases/CASE-WO-8831/transition", action="acknowledge") == "/cases/CASE-WO-8831?ok=acknowledged"
    evs = events(tc, "CASE-WO-8831")
    assert [e["event_type"] for e in evs] == ["assigned", "acknowledged"]
    assert {e["source"] for e in evs} == {"ui"} and evs[0]["evidence_ref"] == f"{snap}/DMA-GUL-014"
    html = tc.get("/cases/CASE-WO-8831").text
    assert "in progress" in html and "Crew lead (night)" in html
    assert "free of 2" in tc.get("/").text


def test_refusals_redirect_with_a_code_and_write_nothing(ui):
    tc, _ = ui
    assert tc.post("/api/v1/scenarios/b/replay").status_code == 200
    as_role(tc, "coordinator")
    loc = post(tc, "/ui/cases/CASE-WO-9100/transition", action="assign", assign_to="crew:CREW-N1")
    assert loc.startswith("/cases/CASE-WO-9100?err=review_note_required")
    assert "add a review note" in tc.get(loc).text
    loc = post(tc, "/ui/cases/CASE-WO-9100/transition", action="assign", assign_to="crew:CREW-N2", review_note="x")
    assert "err=crew_not_available" in loc
    loc = post(tc, "/ui/cases/CASE-WO-9100/transition", action="close", resolution_code="MARKER_BAD_CODE")
    assert "err=validation_error" in loc and "MARKER_BAD_CODE" not in tc.get(loc).text
    as_role(tc, "crew_lead")
    assert "err=role_not_allowed" in post(tc, "/ui/cases/CASE-WO-9100/transition", action="assign",
                                           assign_to="crew:CREW-N1", review_note="x")
    assert [e for e in events(tc, "CASE-WO-9100") if e["source"] == "ui"] == []
    # A message code that is not in the fixed list never puts its text on screen.
    assert "The action was refused." in tc.get("/cases/CASE-WO-9100?err=made_up_code").text
    assert "MARKER" not in tc.get("/cases/CASE-WO-9100?err=MARKER&ok=MARKER").text


def test_escalate_and_close_through_forms(ui):
    tc, _ = ui
    as_role(tc, "analyst")
    post(tc, "/ui/cases/CASE-WO-9100/transition", action="escalate", escalated_to="meter_audit_team",
         reason="meter question")
    as_role(tc, "crew_lead")
    post(tc, "/ui/cases/CASE-WO-9100/transition", action="close", resolution_code="no_leak_found", notes="checked")
    html = tc.get("/cases/CASE-WO-9100").text
    assert "st-closed" in html and "Meter audit team" in html and "nothing leaves the closed status" in html
    assert [e["event_type"] for e in events(tc, "CASE-WO-9100") if e["source"] == "ui"] == ["escalated", "closed"]


def test_open_case_through_form(ui):
    tc, _ = ui
    as_role(tc, "coordinator")
    assert "Open a case for DMA-MOT-012" in tc.get("/dma/DMA-MOT-012").text
    loc = post(tc, "/ui/cases", dma_id="DMA-MOT-012")
    assert loc == "/cases/CASE-OP-1-1?ok=opened"
    assert "Control room coordinator" in tc.get(loc).text
    assert "err=case_already_open" in post(tc, "/ui/cases", dma_id="DMA-MOT-012")


def test_analyst_review_through_form_changes_no_score(ui):
    tc, _ = ui
    before = tc.get("/api/v1/queue").json()
    as_role(tc, "coordinator")
    assert "err=role_not_allowed" in post(tc, "/ui/dma/DMA-JTR-002/review", action="validate_signal", note="x")
    as_role(tc, "analyst")
    loc = post(tc, "/ui/dma/DMA-JTR-002/review", action="mark_false_positive", reason="billing_spike",
               note="billing batch run")
    assert loc == "/dma/DMA-JTR-002?ok=reviewed"
    assert "err=validation_error" in post(tc, "/ui/dma/DMA-JTR-002/review", action="validate_signal", note="")
    after = tc.get("/api/v1/queue").json()
    assert after["snapshot_id"] == before["snapshot_id"]
    assert [i["priority_score"] for i in after["items"]] == [i["priority_score"] for i in before["items"]]
    row = tc.get("/").text.split('id="row-DMA-JTR-002"')[1].split("</article>")[0]
    assert "Marked false positive (Billing spike)" in row and "Analyst C" in row


# ------------------------------------------------------------------ scenarios on screen
def test_b_and_c_on_screen(ui):
    tc, _ = ui
    for s in ("b", "c"):
        assert tc.post(f"/api/v1/scenarios/{s}/replay").status_code == 200
    html = tc.get("/").text
    gul = html.split('id="row-DMA-GUL-014"')[1].split("</article>")[0]
    mdp = html.split('id="row-DMA-MDP-007"')[1].split("</article>")[0]
    dhn = html.split('id="row-DMA-DHN-003"')[1].split("</article>")[0]
    assert "rank frozen 2025-12-01 14:32 UTC | 2025-12-01 20:32 UTC+6" in gul and "feed-stale" in gul
    assert "rank frozen 2025-12-01 10:05 UTC | 2025-12-01 16:05 UTC+6" in mdp and "feed-offline" in mdp
    assert "Needs human review" in gul and "band-high" not in gul and "band-high" not in mdp   # NO-04
    assert "rank frozen" not in dhn and "reports conflict with flat metrics" in dhn and "<b>Verify</b>" in dhn
    assert "Global ingest status: degraded" in html                       # banner only
    card = tc.get("/dma/DMA-GUL-014").text
    assert "Changes since freeze" in card and "citizen report RPT-1001 at 2025-12-01 16:05 UTC | 2025-12-01 22:05 UTC+6" in card
    card = tc.get("/dma/DMA-DHN-003").text
    assert "Reports vs flat metrics (conflict)" in card and "(explicit)" in card
    assert "Dhanmondi 27 এলাকায়" in card


def test_fallback_banner_on_every_page():
    tc, st = make_client(InProcessClient(fail="transport_error"))
    try:
        for path in ("/", "/dma/DMA-GUL-014", "/cases", "/map"):
            html = tc.get(path).text
            assert "Model service unavailable – fallback ranking – every item needs human review" in html
        html = tc.get("/").text
        assert html.count("Needs human review:") == 8 and "ranker-fallback" in html
        assert "seg seg-rule" in html                                    # fallback point rules, not roles
        assert "no model (fallback)" in tc.get("/dma/DMA-GUL-014").text
    finally:
        tc.__exit__(None, None, None)


def test_read_only_disables_actions(ui, monkeypatch):
    tc, st = ui
    monkeypatch.setattr(state_mod, "RETRY_DELAYS", (0, 0, 0))
    st.store.fault = "disk I/O error"
    as_role(tc, "coordinator")
    loc = post(tc, "/ui/cases/CASE-WO-8831/transition", action="assign", assign_to="crew:CREW-N1", review_note="x")
    assert "err=read_only" in loc
    html = tc.get("/cases/CASE-WO-8831").text
    assert "Datastore read-only" in html and '<button type="submit" disabled>Assign</button>' in html
    st.store.fault = None
    assert st.trial_write()
    assert "Datastore read-only" not in tc.get("/").text


# ------------------------------------------------------------------ map and ingest log
def test_map_page(ui):
    tc, _ = ui
    html = tc.get("/map").text
    assert html.count('class="dma-shape') == 2 and html.count('class="dma-marker') == 6     # RDM-09
    assert html.count('class="site-mark') == 5 and "synthetic coordinates" in html
    assert "fill-opacity" in html and "<script" not in html.split("<main>")[1]


def test_ingest_page_shows_reason_codes_never_values(ui):
    tc, _ = ui
    data = (DP / "samples" / "invalid_ingest.csv").read_bytes()
    r = tc.post("/ui/ingest", data={"entity": "dma_metrics"},
                files={"file": ("invalid_ingest.csv", data, "text/csv")})
    assert r.status_code == 303 and "ok=ingested" in r.headers["location"]
    html = tc.get(r.headers["location"]).text
    assert "rejected 6" in html
    for value in ("not-a-timestamp", "unknown_flag", "DMA-XXX-999", "-50.0"):
        assert value not in html
    assert "err=validation_error" in tc.post("/ui/ingest", data={"entity": "nope"},
                                             files={"file": ("x.csv", b"a", "text/csv")}).headers["location"]


def test_stored_text_is_escaped_and_neutral_labels(ui):
    tc, _ = ui
    reports = ("report_id,ts,channel,text,language,landmark,dma_id_hint,lat,lon,duplicate_of\n"
               "RPT-9001,2025-12-01T16:10:00Z,app,<b>MARKER</b> low pressure Beribadh,en,Beribadh,DMA-GUL-014,,,\n")
    r = tc.post("/ui/ingest", data={"entity": "citizen_reports"},
                files={"file": ("r.csv", reports.encode(), "text/csv")})
    assert "ok=ingested" in r.headers["location"]
    html = tc.get("/dma/DMA-GUL-014").text
    assert "&lt;b&gt;MARKER&lt;/b&gt;" in html and "<b>MARKER</b>" not in html
    orders = ("wo_id,dma_id,opened_at,type,status,priority_hint,sla_hours_remaining,assignee_role\n"
              "WO-7001,DMA-MOT-012,2025-11-30T10:00:00Z,illegal_connection_review,open,low,96,nrw_analyst\n")
    r = tc.post("/ui/ingest", data={"entity": "work_orders"},
                files={"file": ("w.csv", orders.encode(), "text/csv")})
    assert "ok=ingested" in r.headers["location"]
    for path in ("/cases", "/cases/CASE-WO-7001"):
        html = tc.get(path).text
        assert "Connection review – needs verification" in html             # NO-15
        assert "illegal_connection_review" not in html
