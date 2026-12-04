"""End-to-end API verification.

Run:  python -m app.api.verify_api

Exercises the platform the way a judge would: load the baseline, read the
queue, open a case, walk it through the workflow, replay Scenario B and
Scenario C against the same baseline, and check that the platform says
the right thing at each step.

The checks that matter are the ones that would fail if the platform were
merely a dashboard: that a conflict actually caps the confidence, that a
stale feed actually degrades the assessment, that the case workflow
refuses an illegal transition, and that the audit trail records what
happened.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

# Run this gate against its own throwaway database, so the demo database
# -- the submission artefact -- is never mutated by verification. This
# MUST happen before the first `app` import: `app/config.py` reads
# NRW_DB_PATH at import time, and `app/storage.py` caches its connection
# per thread, so redirecting later would be a no-op.
#
# This gate replays Scenario B and Scenario C and walks a case through
# its workflow, so it is the gate that mutated the demo database before.
from app.ingest.gate_db import use_gate_db  # noqa: E402

use_gate_db("api")

from fastapi.testclient import TestClient  # noqa: E402

from app import config, storage  # noqa: E402
from app.api.main import app as fastapi_app  # noqa: E402
from app.ingest import loader  # noqa: E402

PASS = "\033[92mPASS\033[0m"
FAIL = "\033[91mFAIL\033[0m"
_results: list[tuple[bool, str]] = []


def _force_utf8_stdout() -> None:
    """Make the console able to print Bangla.

    Several gates print Bangla text (the citizen NLP classification cases
    and the operator alerts). On a Windows console the default encoding is
    cp1252, which cannot represent those characters, and the print
    raises UnicodeEncodeError -- so the gate crashes on a perfectly good
    result.

    Setting PYTHONIOENCODING inside __main__ is too late: the stream is
    already bound by then. Reconfiguring the stream itself is the fix.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def check(ok: bool, label: str, detail: str = "") -> bool:
    _results.append((ok, label))
    mark = PASS if ok else FAIL
    line = f"[{mark}] {label}"
    if detail:
        line += f"\n        {detail}"
    print(line)
    return ok


def section(title: str) -> None:
    print()
    print("-" * 74)
    print(title)
    print("-" * 74)


def main() -> int:
    _force_utf8_stdout()
    print("=" * 74)
    print("API VERIFICATION")
    print("=" * 74)

    storage.reset_database()
    counts = loader.load_all()
    print(f"\nbaseline loaded: {counts}")

    client = TestClient(fastapi_app)

    # -- 1. health --------------------------------------------------------
    section("Health")
    r = client.get("/api/health")
    check(r.status_code == 200, "GET /api/health answers 200", f"status={r.status_code}")
    health = r.json()
    check(health.get("ready") is True, "the platform reports itself ready",
          f"status={health.get('status')} checks={health.get('checks')}")
    check(
        health.get("policy_version") == config.POLICY_VERSION,
        "health reports the policy version",
    )

    # -- 2. the queue -----------------------------------------------------
    section("Ranked queue")
    r = client.get("/api/queue")
    check(r.status_code == 200, "GET /api/queue answers 200")
    queue = r.json()
    items = queue.get("queue", [])
    check(len(items) == 8, "the queue holds every DMA", f"{len(items)} items")
    check(
        queue.get("mode") == "full",
        "the queue ran the full fusion path",
        f"mode={queue.get('mode')}",
    )
    check(
        all(0.0 <= i["priority_score"] <= 1.0 for i in items),
        "every priority score is in [0, 1]",
    )
    check(
        all(0.0 <= i["confidence"] <= 1.0 for i in items),
        "every confidence is in [0, 1]",
    )
    check(
        all(i["factor_breakdown"] for i in items),
        "every queue item exposes its ranking factors",
    )
    check(
        all(i["evidence"] for i in items),
        "every queue item carries evidence",
    )
    ranks = [i["rank"] for i in items]
    check(ranks == sorted(ranks), "the queue is ranked", f"ranks={ranks}")
    top = items[0] if items else {}
    print(f"  top: {top.get('dma_id')} priority={top.get('priority_score')} "
          f"confidence={top.get('confidence')} next_step={top.get('next_step')}")

    # -- 3. one DMA in detail ---------------------------------------------
    section("DMA detail")
    r = client.get("/api/dma/DMA-GUL-014")
    check(r.status_code == 200, "GET /api/dma/{id} answers 200")
    detail = r.json()
    check(len(detail.get("series", [])) > 30, "the detail view returns the metric series",
          f"{len(detail.get('series', []))} points")
    check(
        any(s.get("apparent_loss_kl") is not None for s in detail.get("series", [])),
        "the series carries the derived apparent loss",
    )
    check(
        len(detail["assessment"]["role_signals"]) == 4,
        "the assessment names all four roles",
        f"{len(detail['assessment']['role_signals'])} roles",
    )
    check(
        {s["role"] for s in detail["assessment"]["role_signals"]}
        == {"temporal_nrw", "hydraulic_stress", "citizen_nlp", "impact_ranker"},
        "the four roles are the expected ones",
    )

    # -- 4. map -------------------------------------------------------------
    section("Map")
    r = client.get("/api/map")
    check(r.status_code == 200, "GET /api/map answers 200")
    mapdata = r.json()
    check(len(mapdata.get("centres", [])) == 8, "the map has every DMA centroid")
    check(len(mapdata.get("features", [])) > 0, "the map has boundary polygons",
          f"{len(mapdata.get('features', []))} features")
    check(
        all(f.get("priority_score") is not None for f in mapdata.get("features", [])),
        "every polygon carries its priority score",
    )

    # -- 5. case workflow ---------------------------------------------------
    section("Case workflow")
    r = client.post("/api/cases", json={
        "dma_id": "DMA-GUL-014",
        "title": "Night-flow uplift under Dhanmondi boundary",
        "owner_role": "crew_lead_night",
        "next_step": "acoustic_survey",
        "priority_score": 0.71,
        "confidence": 0.84,
        "risk_patterns": ["night_flow_step_up"],
        "linked_wo_id": "WO-8831",
    })
    check(r.status_code == 201, "POST /api/cases opens a case", f"status={r.status_code}")
    case = r.json()
    case_id = case.get("case_id", "")
    check(case.get("status") == "open", "the new case starts open", f"status={case.get('status')}")
    check(case.get("owner_role") == "crew_lead_night", "the owner role is recorded")

    r = client.post(f"/api/cases/{case_id}/assign", json={
        "owner_role": "crew_lead_night", "owner_name": "Night shift lead",
        "actor": "control_room_coordinator", "note": "acoustic crew dispatched",
    })
    check(r.status_code == 200, "the case can be assigned")
    check(r.json().get("status") == "assigned", "the status moved to assigned")

    r = client.post(f"/api/cases/{case_id}/acknowledge", json={
        "actor": "crew_lead_night", "owner_name": "Night shift lead",
        "note": "crew on site",
    })
    check(r.status_code == 200, "the case can be acknowledged")
    check(r.json().get("status") == "in_progress", "the status moved to in_progress")

    r = client.post(f"/api/cases/{case_id}/escalate", json={
        "actor": "crew_lead_night", "to_owner_role": "zone_engineer_mirpur",
        "note": "acoustic survey inconclusive; needs a zone review",
    })
    check(r.status_code == 200, "the case can be escalated")
    check(r.json().get("status") == "escalated", "the status moved to escalated")

    # An illegal transition must be refused, not silently accepted.
    # Resolving a case that was never worked on skips the act -> resolve
    # step, so the workflow refuses it.
    r = client.post("/api/cases", json={
        "dma_id": "DMA-MOT-012", "title": "Routine watch item",
    })
    fresh_case = r.json()["case_id"]
    r = client.post(f"/api/cases/{fresh_case}/resolve", json={
        "note": "resolving without working on it",
    })
    check(
        r.status_code == 400,
        "an illegal transition is refused",
        f"status={r.status_code} body={r.json()}",
    )

    r = client.post(f"/api/cases/{case_id}/resolve", json={
        "actor": "nrw_analyst",
        "note": "Acoustic survey confirmed a joint leak; clamped and verified.",
        "linked_wo_id": "WO-8831",
    })
    check(r.status_code == 200, "the case can be resolved")
    check(r.json().get("status") == "resolved", "the status moved to resolved")

    # Resolving without a note must be refused. A schema-level violation
    # is a 422; a semantic one is a 400. Either is a refusal.
    r = client.post(f"/api/cases/{case_id}/close", json={"note": ""})
    check(
        r.status_code in (400, 422),
        "a closure without a reason is refused",
        f"status={r.status_code}",
    )

    r = client.get(f"/api/cases/{case_id}/audit")
    check(r.status_code == 200, "the audit trail is exportable")
    audit = r.json()
    trail = audit["cases"][0]["audit"]
    actions = [a["action"] for a in trail]
    check(
        actions == ["opened", "assigned", "acknowledged", "escalated", "resolved"],
        "the audit records every transition in order",
        f"actions={actions}",
    )
    check(
        all(a.get("ts") and a.get("actor") and a.get("policy_version") for a in trail),
        "every audit event carries a timestamp, an actor and a policy version",
    )

    r = client.get("/api/audit/export")
    check(r.status_code == 200, "the whole audit exports")
    check(len(r.json()["cases"]) >= 1, "the export contains the case")

    # -- 6. false positives --------------------------------------------------
    section("False positive documentation")
    r = client.post("/api/cases", json={
        "dma_id": "DMA-JTR-002", "title": "Consumption spike on the JTR feeder",
    })
    fp_case = r.json().get("case_id", "")
    r = client.post(f"/api/cases/{fp_case}/false-positive", json={"reason": "short"})
    check(
        r.status_code in (400, 422),
        "a false-positive note without a reason is refused",
        f"status={r.status_code}",
    )
    r = client.post(f"/api/cases/{fp_case}/false-positive", json={
        "reason": "Billing batch artefact: metered consumption exceeded total inflow.",
        "actor": "nrw_analyst",
    })
    check(r.status_code == 200, "a false positive can be documented with a reason")
    check(r.json().get("false_positive") is True, "the false-positive flag is set")

    # -- 7. Scenario B ------------------------------------------------------
    section("Scenario B: report flood against flat metrics")
    r = client.get("/api/scenarios")
    check(r.status_code == 200, "GET /api/scenarios answers 200")
    ids = [s["scenario_id"] for s in r.json()["scenarios"]]
    check(set(ids) == {"A", "B", "C", "D", "E"}, "all five scenarios are registered",
          f"ids={ids}")

    r = client.post("/api/scenarios/B/replay")
    check(r.status_code == 200, "Scenario B replays", f"status={r.status_code}")
    result_b = r.json()
    finding = next(
        (f for f in result_b.get("findings", []) if f.get("dma_id")), {}
    )
    check(
        finding.get("conflict_detected") is True,
        "the report flood against flat metrics is detected as a conflict",
        f"conflicts={finding.get('conflicts')}",
    )
    check(
        finding.get("routes_to_verification") is True,
        "the report flood routes to verification first",
        f"next_step={finding.get('next_step')}",
    )
    check(
        finding.get("confidence_capped") is True,
        "the conflict caps the confidence",
        f"confidence={finding.get('confidence')} cap={config.CONFLICT_CONF_CAP}",
    )
    check(
        len(finding.get("alternatives", [])) > 0,
        "alternatives are offered for the operator",
        f"{finding.get('alternatives')}",
    )

    # -- 8. Scenario C ------------------------------------------------------
    section("Scenario C: stale pressure feed")
    r = client.post("/api/scenarios/C/replay")
    check(r.status_code == 200, "Scenario C replays", f"status={r.status_code}")
    result_c = r.json()
    findings = [f for f in result_c.get("findings", []) if f.get("dma_id")]
    stale = next((f for f in findings if f["dma_id"] == "DMA-GUL-014"), {})
    check(stale.get("degraded") is True, "the stale DMA is degraded",
          f"degraded={stale.get('degraded')} roles={stale.get('degraded_roles')}")
    check(
        stale.get("confidence_capped") is True,
        "the stale DMA's confidence is capped",
        f"confidence={stale.get('confidence')} cap={config.STALE_CONF_CAP_MAX}",
    )
    check(
        stale.get("confidence", 1.0) <= config.STALE_CONF_CAP_MAX,
        "the stale DMA never shows high certainty",
    )

    # The retained reading keeps its ORIGINAL timestamp.
    r = client.get("/api/dma/DMA-GUL-014")
    series = r.json().get("series", [])
    stale_rows = [s for s in series if "stale" in (s.get("data_quality_flags") or "")]
    check(len(stale_rows) > 0, "the stale flag is visible on the retained reading",
          f"{len(stale_rows)} flagged rows")
    check(
        all(s.get("inflow_kl") is not None for s in stale_rows),
        "the retained reading keeps its last known values",
    )

    # -- 9. the queue after the scenarios -----------------------------------
    section("Queue after replaying B and C")
    r = client.get("/api/queue", params={"force": "true"})
    check(r.status_code == 200, "the queue recomputes after a replay")
    queue = r.json()
    check(
        queue.get("mode") in ("full", "degraded"),
        "the queue is still served by the intelligent path",
        f"mode={queue.get('mode')}",
    )
    check(len(queue.get("queue", [])) == 8, "every DMA is still ranked")
    check(
        any(i.get("review_required") for i in queue["queue"]),
        "at least one DMA is held for review rather than auto-dispatched",
    )

    # -- 10. observability --------------------------------------------------
    section("Observability")
    r = client.get("/api/metrics")
    check(r.status_code == 200, "GET /api/metrics answers 200")
    m = r.json()
    check(m["counters"]["requests_total"] > 0, "requests are counted")
    check(m["counters"]["queue_requests_total"] > 0, "queue requests are counted")
    check(m["counters"]["scenario_replays_total"] >= 2, "scenario replays are counted")

    r = client.get("/api/metrics/prometheus")
    check(r.status_code == 200, "the Prometheus exposition answers 200")
    check("nrw_requests_total" in r.text, "the Prometheus output names the counters")

    r = client.get("/api/fusion/events")
    check(r.status_code == 200, "the fusion decision log is readable")
    check(len(r.json()["events"]) > 0, "fusion decisions are logged",
          f"{len(r.json()['events'])} events")

    r = client.get("/api/ingest/rejects")
    check(r.status_code == 200, "the reject log is readable")
    check(r.json()["total"] >= 0, "the reject log is exposed")

    r = client.get("/api/ingest/stats")
    stats = r.json()["tables"]
    check(
        "generated_baseline" in stats.get("dma_metrics", {}),
        "the ingest stats separate generated history from the starter pack",
        f"dma_metrics={stats.get('dma_metrics')}",
    )

    # -- 11. scenario reset -------------------------------------------------
    section("Scenario reset")
    r = client.post("/api/scenarios/reset")
    check(r.status_code == 200, "the scenarios reset")
    check(r.json()["overlay_rows_removed"] > 0, "the overlay rows were removed",
          f"{r.json()['overlay_rows_removed']} rows")
    r = client.get("/api/scenarios")
    overlays = r.json()["status"]["overlays"]
    check(
        all(v == 0 for v in overlays.values()),
        "no overlay rows remain after the reset",
        f"{overlays}",
    )

    print()
    passed = sum(1 for ok, _ in _results if ok)
    failed = len(_results) - passed
    print("=" * 74)
    print(f"API GATE: {passed} passed, {failed} failed")
    print("=" * 74)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    sys.exit(main())
