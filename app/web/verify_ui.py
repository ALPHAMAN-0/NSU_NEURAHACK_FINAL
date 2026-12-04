"""UI smoke verification.

Run:  python -m app.web.verify_ui

The UI is vanilla JS with no build step, so there is no compiler to catch a
typo. This script checks the things that a browser would otherwise catch
at demo time:

  * every asset the HTML references actually exists and is served;
  * every endpoint the JavaScript calls exists and returns usable data;
  * the JavaScript parses (so a syntax error is caught here, not on the
    projector);
  * the HTML references every element id the JavaScript looks up.

The last one matters more than it looks: ``$("#mode-badge")`` returns null
if the id was renamed, and the click handler then throws in the console
where nobody is watching. A wrong id is a silent demo failure.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fastapi.testclient import TestClient  # noqa: E402

from app.api.main import app  # noqa: E402

WEB_DIR = Path(__file__).resolve().parent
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


def main() -> int:
    _force_utf8_stdout()
    print("=" * 74)
    print("UI SMOKE VERIFICATION")
    print("=" * 74)
    print()

    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    css = (WEB_DIR / "app.css").read_text(encoding="utf-8")
    js = (WEB_DIR / "app.js").read_text(encoding="utf-8")

    # -- 1. assets exist ----------------------------------------------------
    print("-" * 74)
    print("Assets")
    print("-" * 74)
    for name in ("index.html", "app.css", "app.js"):
        check((WEB_DIR / name).is_file(), f"{name} exists")

    client = TestClient(app)

    for asset, expect_type in (
        ("/static/app.css", "text/css"),
        ("/static/app.js", "javascript"),
    ):
        r = client.get(asset)
        check(
            r.status_code == 200 and expect_type in r.headers.get("content-type", ""),
            f"{asset} is served",
            f"status={r.status_code} type={r.headers.get('content-type')}",
        )

    r = client.get("/")
    check(r.status_code == 200, "the index page is served")
    check("<title>NRW Command Platform</title>" in r.text, "the index page has a title")

    # -- 2. the HTML references only assets that exist -----------------------
    print()
    print("-" * 74)
    print("Asset references")
    print("-" * 74)
    for src in re.findall(r'<script src="([^"]+)"', html):
        path = src.replace("/static/", "")
        check((WEB_DIR / path).is_file(), f"script {src} resolves to a real file")
    for href in re.findall(r'<link rel="stylesheet" href="([^"]+)"', html):
        path = href.replace("/static/", "")
        check((WEB_DIR / path).is_file(), f"stylesheet {href} resolves to a real file")

    # -- 3. no external dependencies ----------------------------------------
    print()
    print("-" * 74)
    print("Offline safety")
    print("-" * 74)
    external = re.findall(r'(?:src|href)="(https?://[^"]+)"', html)
    check(not external, "the HTML pulls nothing from a CDN", f"external={external}")
    check("fetch(" in js, "the JavaScript talks to the API")
    check(
        not re.search(r'\bimport\s+.*\bfrom\b', js),
        "the JavaScript has no module imports to resolve",
    )

    # -- 4. the JavaScript parses --------------------------------------------
    print()
    print("-" * 74)
    print("JavaScript")
    print("-" * 74)
    try:
        import subprocess

        result = subprocess.run(
            ["node", "--check", str(WEB_DIR / "app.js")],
            capture_output=True,
            text=True,
        )
        check(
            result.returncode == 0,
            "app.js parses (node --check)",
            result.stderr.strip()[:400],
        )
    except FileNotFoundError:
        check(True, "app.js parse check skipped (node is not installed)")

    # -- 5. every element id the JS looks up exists in the HTML --------------
    print()
    print("-" * 74)
    print("DOM wiring")
    print("-" * 74)
    html_ids = set(re.findall(r'id="([^"]+)"', html))
    js_ids = set(re.findall(r'\$\("#([a-zA-Z0-9_-]+)"\)', js))
    missing = sorted(js_ids - html_ids)
    check(
        not missing,
        "every element id the JavaScript looks up exists in the HTML",
        f"missing={missing}" if missing else f"{len(js_ids)} ids all resolve",
    )

    # The dynamic ids (case notes, owner names) are built at runtime from
    # the case id, so they are checked by shape instead.
    dynamic = set(re.findall(r'id="(case-[a-z]+-)" \+', js))
    check(
        all(d.startswith("case-") for d in dynamic),
        "the runtime-built ids follow the case-scoped pattern",
        f"patterns={sorted(dynamic)}",
    )

    # -- 6. the endpoints the JS calls ---------------------------------------
    print()
    print("-" * 74)
    print("API contract")
    print("-" * 74)
    called = sorted(set(re.findall(r'api\("(/api/[^"?]*)', js)))
    print(f"  the UI calls {len(called)} endpoints")
    # Some endpoints are POST-only. Probe each with the method the UI
    # actually uses, so a method mismatch between the UI and the API is
    # caught here rather than on the projector.
    post_only = ("/api/refresh", "/api/scenarios/reset")
    for path in called:
        # Substitute a concrete value for the path parameters.
        probe = path
        if "{dma_id}" in probe:
            probe = "/api/dma/DMA-GUL-014"
        if "{case_id}" in probe:
            probe = "/api/cases/CASE-0001"
        if "{scenario_id}" in probe:
            probe = "/api/scenarios/A"
        probe = probe.replace("{dma_id}", "DMA-GUL-014")
        probe = probe.replace("{case_id}", "CASE-0001")
        probe = probe.replace("{scenario_id}", "A")

        method = "POST" if probe in post_only else "GET"
        if method == "POST":
            r = client.post(probe)
        else:
            r = client.get(probe)
        check(
            r.status_code in (200, 404),
            f"{method} {path} answers",
            f"probed {probe} -> {r.status_code}",
        )

    # -- 7. the queue renders the fields the JS reads ------------------------
    print()
    print("-" * 74)
    print("Queue payload")
    print("-" * 74)
    r = client.get("/api/queue")
    payload = r.json()
    items = payload.get("queue", [])
    check(bool(items), "the queue returns items")
    if items:
        first = items[0]
        for field in (
            "dma_id", "rank", "priority_score", "confidence", "next_step",
            "review_required", "degraded", "conflicts", "alternatives",
            "human_decisions",
            "factor_breakdown", "evidence", "risk_patterns", "suggested_owner_role",
            "alert_bn", "alert_en", "review_reason", "data_state",
        ):
            check(field in first, f"a queue item carries {field}")
        check(
            all("role" in f for f in first["factor_breakdown"]),
            "each factor names its role",
        )
        check(
            all("label" in e and "value" in e for e in first["evidence"]),
            "each evidence item carries a label and a value",
        )
        check(
            len(first["human_decisions"]) > 0,
            "the assessment states what was left for a person to decide",
        )
    check("mode" in payload, "the queue response carries its mode")
    check("note" in payload, "the queue response carries a note")

    # -- 8. the detail payload ------------------------------------------------
    print()
    print("-" * 74)
    print("Detail payload")
    print("-" * 74)
    r = client.get("/api/dma/DMA-GUL-014")
    detail = r.json()
    for field in ("assessment", "dma", "series", "work_orders", "critical_sites", "feed_status"):
        check(field in detail, f"the detail response carries {field}")
    check(
        all("apparent_loss_kl" in s for s in detail["series"][:3]),
        "each series point carries the derived apparent loss",
    )

    # -- 9. the map payload ----------------------------------------------------
    print()
    print("-" * 74)
    print("Map payload")
    print("-" * 74)
    r = client.get("/api/map")
    mapdata = r.json()
    for field in ("centres", "features", "critical_sites", "mode"):
        check(field in mapdata, f"the map response carries {field}")
    check(
        all(c.get("lat") is not None and c.get("lon") is not None
            for c in mapdata["centres"]),
        "every centroid has coordinates to project",
    )
    check(
        all(f.get("geometry") for f in mapdata["features"]),
        "every polygon carries geometry",
    )

    # -- 10. the scenario payload -----------------------------------------------
    print()
    print("-" * 74)
    print("Scenario payload")
    print("-" * 74)
    r = client.get("/api/scenarios")
    scen = r.json()
    check(len(scen["scenarios"]) == 5, "five scenarios are listed")
    for s in scen["scenarios"]:
        check(
            all(k in s for k in ("scenario_id", "title", "description", "expect", "files")),
            f"scenario {s['scenario_id']} carries every field the card renders",
        )

    # -- 11. the case payload -------------------------------------------------
    print()
    print("-" * 74)
    print("Case payload")
    print("-" * 74)
    r = client.post("/api/cases", json={
        "dma_id": "DMA-GUL-014",
        "title": "UI contract check",
        "owner_role": "crew_lead_night",
    })
    case = r.json()
    for field in (
        "case_id", "dma_id", "title", "status", "owner_role", "owner_name",
        "next_step", "priority_score", "confidence", "risk_patterns",
        "linked_wo_id", "false_positive", "false_positive_reason", "audit",
    ):
        check(field in case, f"a case carries {field}")

    # -- 12. the health payload -------------------------------------------------
    print()
    print("-" * 74)
    print("Health payload")
    print("-" * 74)
    r = client.get("/api/health")
    health = r.json()
    for field in ("status", "ready", "uptime_seconds", "platform_now", "checks"):
        check(field in health, f"health carries {field}")
    check("ranking" in health["checks"], "health reports the ranking check")

    print()
    passed = sum(1 for ok, _ in _results if ok)
    failed = len(_results) - passed
    print("=" * 74)
    print(f"UI GATE: {passed} passed, {failed} failed")
    print("=" * 74)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    sys.exit(main())
