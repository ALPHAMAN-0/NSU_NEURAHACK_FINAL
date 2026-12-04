"""Browser-level verification of the operator UI.

Run:  python -m app.web.verify_browser

The API smoke test proves the endpoints answer. It does NOT prove the page
renders, that the JavaScript runs without throwing, or that clicking a DMA
opens its evidence. Those are the failures that actually happen on demo
day, so this drives a real browser through the operator's path:

    load -> read the queue -> open a DMA -> inspect the evidence ->
    switch to the map -> switch to cases -> replay a scenario -> check
    the health page

Any console error or unhandled page exception fails the run. Screenshots
are written to ``app/web/screenshots/`` so the rendering can be inspected
by eye rather than only asserted on.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

WEB_DIR = Path(__file__).resolve().parent
SHOTS = WEB_DIR / "screenshots"
BASE_URL = os.environ.get("NRW_BASE_URL", "http://127.0.0.1:8000")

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
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("playwright is not installed; skipping the browser gate")
        return 0

    print("=" * 74)
    print("BROWSER VERIFICATION")
    print("=" * 74)
    print(f"\n  target: {BASE_URL}")

    SHOTS.mkdir(parents=True, exist_ok=True)

    console_errors: list[str] = []
    page_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1500, "height": 950})

        page.on(
            "console",
            lambda msg: console_errors.append(msg.text)
            if msg.type == "error" else None,
        )
        page.on("pageerror", lambda exc: page_errors.append(str(exc)))

        # -- 1. the page loads ------------------------------------------------
        print()
        print("-" * 74)
        print("Page load")
        print("-" * 74)
        response = page.goto(BASE_URL + "/", wait_until="networkidle")
        check(
            response is not None and response.status == 200,
            "the page loads",
            f"status={response.status if response else 'none'}",
        )
        check(
            page.title() == "NRW Command Platform",
            "the page has the expected title",
            f"title={page.title()!r}",
        )

        # -- 2. the queue renders ----------------------------------------------
        print()
        print("-" * 74)
        print("Queue")
        print("-" * 74)
        page.wait_for_selector(".q-item", timeout=15000)
        items = page.query_selector_all(".q-item")
        check(len(items) == 8, "the queue renders all eight DMAs", f"{len(items)} items")

        first = items[0]
        rank_text = first.query_selector(".q-rank").inner_text().strip()
        check(rank_text == "1", "the first item is rank #1", f"rank={rank_text}")

        dma_text = first.query_selector(".q-dma").inner_text().strip()
        check(
            dma_text.startswith("DMA-"),
            "the top item shows a DMA id",
            f"dma={dma_text}",
        )

        priority_text = first.query_selector(".metric-priority").inner_text()
        confidence_text = first.query_selector(".metric-confidence").inner_text()
        check(
            "priority" in priority_text.lower() and "confidence" in confidence_text.lower(),
            "the queue shows priority and confidence as two separate numbers",
            f"{priority_text} | {confidence_text}",
        )
        check(
            page.query_selector(".mode-badge") is not None,
            "the header shows the platform mode",
        )
        mode_text = page.query_selector("#mode-text").inner_text().strip()
        check(bool(mode_text), "the mode badge has text", f"mode={mode_text!r}")

        page.screenshot(path=str(SHOTS / "01-queue.png"))

        # -- 3. the evidence drawer ---------------------------------------------
        print()
        print("-" * 74)
        print("Evidence drawer")
        print("-" * 74)
        first.click()
        page.wait_for_selector(".drawer h2", timeout=10000)
        drawer_dma = page.query_selector(".drawer h2").inner_text().strip()
        check(drawer_dma == dma_text, "the drawer opens the DMA that was clicked",
              f"drawer={drawer_dma} clicked={dma_text}")

        check(
            page.query_selector(".factor") is not None,
            "the drawer shows the ranking breakdown",
        )
        factor_count = len(page.query_selector_all(".factor"))
        check(factor_count == 4, "all four roles appear in the breakdown",
              f"{factor_count} factors")

        check(
            page.query_selector(".evidence-item") is not None,
            "the drawer shows evidence items",
        )
        evidence_count = len(page.query_selector_all(".evidence-item"))
        check(evidence_count > 0, "the evidence list is populated",
              f"{evidence_count} items")

        check(
            page.query_selector(".spark") is not None,
            "the drawer draws the metric series",
        )

        check(
            page.query_selector(".alert-bn") is not None,
            "the drawer shows the Bangla operator alert",
        )
        page.screenshot(path=str(SHOTS / "02-evidence.png"))

        # -- 4. the map ------------------------------------------------------------
        print()
        print("-" * 74)
        print("Map")
        print("-" * 74)
        page.click('.tab[data-view="map"]')
        page.wait_for_timeout(1200)
        shapes = page.query_selector_all(".dma-shape")
        centres = page.query_selector_all(".dma-centre")
        check(len(centres) == 8, "the map draws all eight DMA centres",
              f"{len(centres)} labels")
        check(len(shapes) > 0, "the map draws the boundary polygons",
              f"{len(shapes)} polygons")
        site_dots = page.query_selector_all(".site-dot")
        check(len(site_dots) > 0, "the map marks the critical sites",
              f"{len(site_dots)} sites")
        page.screenshot(path=str(SHOTS / "03-map.png"))

        # Clicking a polygon opens the evidence. The click lands on a
        # polygon VERTEX rather than its centre: the centre is where the
        # centroid marker sits, and clicking the marker is a different
        # (also valid) interaction.
        if shapes:
            box = shapes[0].bounding_box()
            if box:
                page.mouse.click(box["x"] + 4, box["y"] + 4)
            else:
                shapes[0].click(force=True)
            page.wait_for_timeout(1500)
            check(
                page.query_selector("#map-drawer h2") is not None,
                "clicking a polygon opens its evidence",
            )

        # -- 5. the case workflow ----------------------------------------------------
        print()
        print("-" * 74)
        print("Case workflow")
        print("-" * 74)
        page.click('.tab[data-view="queue"]')
        page.wait_for_selector(".q-item", timeout=10000)
        # Re-query: the handles from earlier are stale after the map
        # re-render replaced the DOM.
        page.query_selector_all(".q-item")[0].click()
        page.wait_for_selector("#case-title", timeout=10000)

        page.fill("#case-title", "Browser-driven verification case")
        page.select_option("#case-owner", "crew_lead_night")
        # Target the "Open case" button by its text: the drawer also holds
        # a "Copy explanation" button, and a positional selector would
        # eventually click the wrong one.
        page.get_by_role("button", name="Open case").click()
        page.wait_for_timeout(1800)

        page.click('.tab[data-view="cases"]')
        page.wait_for_timeout(1200)
        case_items = page.query_selector_all(".case-item")
        check(len(case_items) >= 1, "the new case appears in the case list",
              f"{len(case_items)} cases")

        if case_items:
            case_items[0].click()
            page.wait_for_selector("#case-drawer .audit-item", timeout=10000)
            audit_items = page.query_selector_all("#case-drawer .audit-item")
            check(len(audit_items) >= 1, "the case shows its audit trail",
                  f"{len(audit_items)} events")
            check(
                page.query_selector(".status-assigned, .status-open") is not None,
                "the case shows a status",
            )
        page.screenshot(path=str(SHOTS / "04-cases.png"))

        # -- 6. the scenario replay ------------------------------------------------------
        print()
        print("-" * 74)
        print("Scenario replay")
        print("-" * 74)
        page.click('.tab[data-view="scenarios"]')
        page.wait_for_selector(".scenario-card", timeout=10000)
        cards = page.query_selector_all(".scenario-card")
        check(len(cards) == 6, "all five scenarios plus the reset card are listed",
              f"{len(cards)} cards")

        # Replay scenario B and confirm the finding panel appears.
        buttons = page.query_selector_all(".scenario-card .btn-primary")
        check(len(buttons) == 5, "each scenario has a replay button",
              f"{len(buttons)} buttons")
        if buttons:
            buttons[1].click()   # Scenario B
            page.wait_for_selector(".finding", timeout=20000)
            findings = page.query_selector_all(".finding")
            check(len(findings) >= 1, "the replay produces a finding",
                  f"{len(findings)} findings")
            facts = page.query_selector_all(".finding-facts span")
            check(len(facts) >= 3, "the finding shows its measured facts",
                  f"{len(facts)} facts")
        page.screenshot(path=str(SHOTS / "05-scenario.png"))

        # -- 7. health ----------------------------------------------------------------------
        print()
        print("-" * 74)
        print("Health")
        print("-" * 74)
        page.click('.tab[data-view="observability"]')
        page.wait_for_selector(".obs-card", timeout=10000)
        cards = page.query_selector_all(".obs-card")
        check(len(cards) >= 3, "the health page renders its cards", f"{len(cards)} cards")
        body = page.query_selector("#obs-grid").inner_text()
        check("policy version" in body, "the health page shows the policy version")
        page.screenshot(path=str(SHOTS / "06-health.png"))

        # -- 8. no console errors --------------------------------------------------------
        print()
        print("-" * 74)
        print("Console")
        print("-" * 74)
        check(
            not page_errors,
            "the page raised no uncaught exceptions",
            f"{page_errors[:3]}" if page_errors else "",
        )
        check(
            not console_errors,
            "the browser console is free of errors",
            f"{console_errors[:3]}" if console_errors else "",
        )

        browser.close()

    print()
    passed = sum(1 for ok, _ in _results if ok)
    failed = len(_results) - passed
    print("=" * 74)
    print(f"BROWSER GATE: {passed} passed, {failed} failed")
    print(f"screenshots: {SHOTS}")
    print("=" * 74)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    sys.exit(main())
