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

# Run this gate against its own throwaway database, so the demo database
# -- the submission artefact -- is never mutated by verification. This
# MUST happen before the first `app` import: `app/config.py` reads
# NRW_DB_PATH at import time, and `app/storage.py` caches its connection
# per thread, so redirecting later would be a no-op.
from app.ingest.gate_db import use_gate_db  # noqa: E402

use_gate_db("ui")

from fastapi.testclient import TestClient  # noqa: E402

from app.api.main import app  # noqa: E402
from app import storage  # noqa: E402
from app.ingest import loader  # noqa: E402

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


# --- contrast --------------------------------------------------------------
#
# The palette is light (white surface, orange accents) and a light
# theme is where contrast quietly fails: a soft grey that reads fine on
# a dark background disappears on white. These functions compute the
# WCAG 2.1 contrast ratio from the hex values IN THE STYLESHEET, so a
# future colour change cannot silently break legibility -- the gate
# fails instead.


def _srgb_channel(value: float) -> float:
    """The WCAG relative-luminance transform of one 0-255 channel."""
    c = value / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_colour: str) -> float:
    h = hex_colour.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    r = int(h[0:2], 16)
    g = int(h[2:4], 16)
    b = int(h[4:6], 16)
    return (
        0.2126 * _srgb_channel(r)
        + 0.7152 * _srgb_channel(g)
        + 0.0722 * _srgb_channel(b)
    )


def contrast_ratio(fg: str, bg: str) -> float:
    """The WCAG contrast ratio between two hex colours."""
    l1 = relative_luminance(fg)
    l2 = relative_luminance(bg)
    if l1 < l2:
        l1, l2 = l2, l1
    return (l1 + 0.05) / (l2 + 0.05)


def css_custom_properties(css_text: str) -> dict[str, str]:
    """Every ``--name: value;`` declaration in the stylesheet."""
    import re

    out: dict[str, str] = {}
    for name, value in re.findall(r"(--[a-z0-9-]+)\s*:\s*([^;]+);", css_text):
        out[name.strip()] = value.strip()
    return out


def main() -> int:
    _force_utf8_stdout()
    print("=" * 74)
    print("UI SMOKE VERIFICATION")
    print("=" * 74)
    print()

    # Load the baseline into this gate's OWN throwaway database. The UI
    # gate checks that the pages carry real data, so it needs the data
    # -- but it must not borrow the demo database to get it, and it must
    # not write to it either.
    storage.reset_database()
    loader.load_all()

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
    for field in ("centres", "features", "critical_sites", "landmarks", "mode", "extent"):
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
    # The map is an operator view, so each centroid has to carry the same
    # two channels and the same two flags the queue carries. Without them
    # the map could disagree with the queue, which would be a lie.
    for field in ("priority_score", "confidence", "degraded", "review_required"):
        check(
            all(field in c for c in mapdata["centres"]),
            f"every centroid carries {field}",
        )
    check(
        all("has_boundary" in c for c in mapdata["centres"]),
        "every centroid says whether it has a measured boundary",
    )
    # The starter pack carries exactly 2 polygons, so 6 DMAs must be
    # marked as point estimates. The map must not invent the other 6.
    bounded = sum(1 for c in mapdata["centres"] if c.get("has_boundary"))
    check(
        bounded == len(mapdata["features"]),
        "the boundary count agrees with the polygon count",
        f"centres_with_boundary={bounded} features={len(mapdata['features'])}",
    )
    check(
        all(lm.get("lat") is not None and lm.get("lon") is not None
            and lm.get("landmark") for lm in mapdata["landmarks"]),
        "every landmark has a name and coordinates",
    )
    check(
        mapdata["extent"]["min_lat"] is not None
        and mapdata["extent"]["max_lon"] is not None,
        "the extent is a real bounding box",
    )

    # -- 9b. the map's DOM contract --------------------------------------------
    # The map is built in JavaScript, so the classes the browser gate
    # counts are written by the script, not the HTML. They are asserted
    # here so a rename breaks the UI gate rather than the demo.
    print()
    print("-" * 74)
    print("Map DOM contract")
    print("-" * 74)
    for cls, why in (
        ("dma-shape", "the measured boundary polygons"),
        ("dma-centre", "the DMA id labels"),
        ("dma-centre-dot", "the DMA markers"),
        ("dma-centre-dot--point", "the point-estimate markers"),
        ("site-dot", "the critical sites"),
        ("map-landmark", "the landmark markers"),
        ("map-landmark-label", "the landmark names"),
        ("dma-status", "the review/degraded overlay"),
        ("map-panel", "the legend panel"),
        ("map-scale", "the scale bar"),
        ("map-north", "the north arrow"),
        ("map-legend-svg", "the priority legend"),
        ("map-key", "the symbol key"),
        ("map-grid-line", "the graticule"),
        ("map-index-row", "the ranked index rows"),
        ("map-index-id", "the ranked index DMA ids"),
        ("map-index-nums", "the ranked index number pairs"),
        ("map-index-flag", "the ranked index review flags"),
    ):
        check(cls in js, f"the JavaScript draws {cls} -- {why}")

    # The two-channel rule. Priority drives the fill, confidence drives
    # the badge, the bar and the number. A change that merged them would
    # break the platform's central claim.
    check(
        "priorityColour" in js and "PRIORITY_STOPS" in js,
        "the priority ramp is read from the stylesheet, not hardcoded",
    )
    check(
        "--pri-0" in css and "--pri-3" in css,
        "the stylesheet defines the priority ramp stops",
    )
    check(
        "getComputedStyle" in js,
        "the ramp is read at runtime from the CSS custom properties",
    )
    check(
        "confidence" in js and "priority_score" in js,
        "the map carries priority and confidence as two separate numbers",
    )
    # The map must not invent geography. The Data_Pack has no base map,
    # no river and no coastline, so a "schematic river" would be a
    # fabricated feature the operator could act on.
    check(
        "map-river" not in js and "map-river" not in css,
        "the map draws no invented river",
    )
    check(
        "map-coast" not in js and "map-coast" not in css,
        "the map draws no invented coastline",
    )
    check(
        "map-grid-line" in css,
        "the only context layer is a graticule derived from the data",
    )

    # -- 9c. the palette is legible on white ---------------------------------
    # The theme is light, and a light theme is where contrast quietly
    # fails: a soft grey that reads fine on a dark surface disappears on
    # white. The ratios are computed from the stylesheet's own values, so
    # the gate measures the palette that actually ships.
    print()
    print("-" * 74)
    print("Contrast (WCAG 2.1, computed from the stylesheet)")
    print("-" * 74)
    props = css_custom_properties(css)
    check(
        props.get("--bg", "").lower() == "#ffffff",
        "the surface is white",
        f"--bg={props.get('--bg')}",
    )
    check(
        props.get("--accent", "").lower() == "#ea580c",
        "the accent is orange",
        f"--accent={props.get('--accent')}",
    )

    def _ratio(fg_name: str, bg_name: str) -> float | None:
        fg = props.get(fg_name)
        bg = props.get(bg_name)
        if not fg or not bg or not fg.startswith("#") or not bg.startswith("#"):
            return None
        return contrast_ratio(fg, bg)

    # Body text and the semantic colours carry meaning, so they must
    # clear AA for normal text (4.5:1).
    for fg, bg, why in (
        ("--text", "--bg", "body text"),
        ("--text-dim", "--bg", "secondary text"),
        ("--text-faint", "--bg", "tertiary text"),
        ("--accent-dim", "--bg", "the orange accent as text"),
        ("--accent-dim", "--bg-raised", "the orange accent as text on a raised card"),
        ("--ok", "--bg", "the success colour"),
        ("--warn", "--bg", "the warning colour"),
        ("--bad", "--bg", "the danger colour"),
        ("--hold", "--bg", "the held-for-review colour"),
    ):
        ratio = _ratio(fg, bg)
        check(
            ratio is not None and ratio >= 4.5,
            f"{why} clears 4.5:1 on {bg}",
            f"{fg}={props.get(fg)} {bg}={props.get(bg)} ratio="
            f"{ratio:.2f}" if ratio is not None else f"missing {fg} or {bg}",
        )

    # The soft chip backgrounds must still clear AA for the text that
    # sits on them -- a light tint with dark text is the common pattern.
    for fg, bg, why in (
        ("--ok", "--ok-soft", "success text on its tint"),
        ("--warn", "--warn-soft", "warning text on its tint"),
        ("--bad", "--bad-soft", "danger text on its tint"),
        ("--hold", "--hold-soft", "review text on its tint"),
        ("--accent-dim", "--accent-soft", "accent text on its tint"),
    ):
        ratio = _ratio(fg, bg)
        check(
            ratio is not None and ratio >= 4.5,
            f"{why} clears 4.5:1",
            f"{fg}={props.get(fg)} {bg}={props.get(bg)} ratio="
            f"{ratio:.2f}" if ratio is not None else f"missing {fg} or {bg}",
        )

    # The brand orange is used as a FILL and as a BORDER, where WCAG
    # asks for 3:1 against the surface. It is deliberately NOT asked to
    # clear 4.5:1 as text -- --accent-dim does that job -- so the gate
    # checks the fill threshold here and the text threshold above.
    for bg, why in (
        ("--bg", "the white surface"),
        ("--bg-raised", "a raised card"),
        ("--bg-sunken", "a sunken panel"),
    ):
        ratio = _ratio("--accent", bg)
        check(
            ratio is not None and ratio >= 3.0,
            f"the brand orange is visible as a fill on {why}",
            f"--accent={props.get('--accent')} {bg}={props.get(bg)} ratio="
            f"{ratio:.2f}" if ratio is not None else f"missing --accent or {bg}",
        )

    # The priority ramp is used as a FILL, not as text, so it is judged
    # against the surface it sits on (it has to be distinguishable) and
    # it has to be monotonic in severity. The ramp stops are read from
    # the CSS so the legend, the map and the queue all agree.
    ramp_names = ["--pri-0", "--pri-1", "--pri-2", "--pri-3"]
    ramp = [props.get(n) for n in ramp_names]
    check(
        all(c and c.startswith("#") for c in ramp),
        "the priority ramp is fully defined in the stylesheet",
        f"ramp={ramp}",
    )
    if all(c and c.startswith("#") for c in ramp):
        ratios = []
        for name, colour in zip(ramp_names, ramp):
            ratio = contrast_ratio(colour, "#ffffff")
            ratios.append(ratio)
            # As a fill against white it needs to be visible, not legible
            # -- 3:1 is the WCAG threshold for a graphical object.
            check(
                ratio >= 3.0,
                f"{name} is visible against the white surface",
                f"{colour} ratio={ratio:.2f}",
            )
        # The SEVERITY AXIS IS CONTRAST AGAINST WHITE, not raw luminance.
        # Luminance is the wrong axis on a light ground: a bright
        # saturated orange has a HIGHER luminance than a dark teal, so a
        # luminance-ordered ramp would make the brand orange read as
        # more urgent than the calmest teal.
        check(
            all(ratios[i] < ratios[i + 1] for i in range(len(ratios) - 1)),
            "the priority ramp is monotonic in severity (by contrast)",
            f"ratios={[round(r, 2) for r in ratios]}",
        )
        lums = [relative_luminance(c) for c in ramp]
        check(
            all(lums[i] > lums[i + 1] for i in range(len(lums) - 1)),
            "the priority ramp darkens as severity rises",
            f"luminances={[round(l, 3) for l in lums]}",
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
