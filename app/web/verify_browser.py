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
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx  # noqa: E402

WEB_DIR = Path(__file__).resolve().parent
SHOTS = WEB_DIR / "screenshots"
BASE_URL = os.environ.get("NRW_BASE_URL", "http://127.0.0.1:8000")

PASS = "\033[92mPASS\033[0m"
FAIL = "\033[91mFAIL\033[0m"


def _spawn_own_server() -> tuple[str, subprocess.Popen]:
    """Start a server on a throwaway database and return its base URL.

    WHY THIS EXISTS
    ---------------
    The other gates can redirect the database in-process, but this one
    drives a real Chromium against a real HTTP server. If it points at
    the default server, then the Scenario B replay and the case it opens
    land in the DEMO database -- the submission artefact.

    MEASURED (2026-12-04): the browser gate left 10 `scenario_overlay`
    citizen reports, 1 `scenario_overlay` metric row and CASE-0001 in the
    demo database, moving its logical fingerprint from 5d6c2010b7e0dc64
    to fa11d0741a1dc55a. A judge who ran the browser gate and then
    opened the UI would have seen the residue.

    So this gate starts its OWN server, on its OWN port, against its OWN
    throwaway database, seeded with the baseline. The demo database is
    never touched.

    ``NRW_BASE_URL`` still wins when it is set explicitly: that is how
    the gate is pointed at a server somebody else is running, which is
    the documented manual workflow.
    """
    from app.ingest.gate_db import GATE_DB_DIR, use_gate_db

    db_path = use_gate_db("browser")
    env = dict(os.environ)
    env["NRW_DB_PATH"] = str(db_path)
    env["NRW_PORT"] = str(BROWSER_PORT)
    env["NRW_HOST"] = "127.0.0.1"
    # Load the baseline into the throwaway database before serving.
    subprocess.run(
        [sys.executable, "-m", "app.ingest.loader"],
        cwd=str(Path(__file__).resolve().parents[2]),
        env=env,
        check=True,
        capture_output=True,
    )
    proc = subprocess.Popen(
        [sys.executable, "-m", "app.api.main"],
        cwd=str(Path(__file__).resolve().parents[2]),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{BROWSER_PORT}"
    # Wait for it to answer.
    deadline = time.time() + 60
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError("the browser-gate server exited during startup")
        try:
            if httpx.get(f"{url}/api/health", timeout=2.0).status_code == 200:
                return url, proc
        except Exception:
            time.sleep(0.4)
    proc.terminate()
    raise RuntimeError("the browser-gate server did not become healthy in 60s")


BROWSER_PORT = int(os.environ.get("NRW_BROWSER_PORT", "8123"))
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

    # Start a server on a throwaway database, unless the caller pointed
    # the gate at a server they are running themselves.
    own_server = None
    base_url = BASE_URL
    if not os.environ.get("NRW_BASE_URL"):
        try:
            base_url, own_server = _spawn_own_server()
        except Exception as exc:  # noqa: BLE001
            print(f"  could not start the browser-gate server: {exc}")
            print("  start the platform yourself and re-run with NRW_BASE_URL set")
            return 1

    print(f"\n  target: {base_url}")
    if own_server is not None:
        print("  (this gate started its own server on a throwaway database)")

    SHOTS.mkdir(parents=True, exist_ok=True)

    console_errors: list[str] = []
    page_errors: list[str] = []

    try:
        return _run_browser_checks(sync_playwright, base_url, console_errors, page_errors)
    finally:
        if own_server is not None:
            own_server.terminate()
            try:
                own_server.wait(timeout=10)
            except Exception:
                own_server.kill()


def _run_browser_checks(
    sync_playwright: object,
    base_url: str,
    console_errors: list[str],
    page_errors: list[str],
) -> int:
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
        response = page.goto(base_url + "/", wait_until="networkidle")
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

        # -- 2b. the theme is the light one -------------------------------------
        # The palette is a white surface with orange accents. This checks
        # the theme that actually RENDERS, not the one the stylesheet
        # intends, so a rule that fails to apply is caught here.
        theme = page.evaluate(
            """() => {
              const styles = getComputedStyle(document.documentElement);
              const body = getComputedStyle(document.body);
              const brand = document.querySelector('.brand-mark');
              return {
                bg: styles.getPropertyValue('--bg').trim(),
                accent: styles.getPropertyValue('--accent').trim(),
                pri: ['--pri-0','--pri-1','--pri-2','--pri-3']
                  .map(n => styles.getPropertyValue(n).trim()),
                bodyBg: body.backgroundColor,
                bodyColor: body.color,
                brandBg: brand ? getComputedStyle(brand).backgroundColor : '',
                brandColor: brand ? getComputedStyle(brand).color : '',
              };
            }"""
        )
        check(
            theme["bg"] == "#ffffff",
            "the surface is white",
            f"--bg={theme['bg']}",
        )
        check(
            theme["accent"].lower() == "#ea580c",
            "the accent is the brand orange",
            f"--accent={theme['accent']}",
        )
        check(
            theme["bodyBg"] == "rgb(255, 255, 255)",
            "the page background renders white",
            f"body background={theme['bodyBg']}",
        )
        check(
            theme["brandBg"] == "rgb(234, 88, 12)",
            "the brand mark renders in the orange accent",
            f"brand background={theme['brandBg']}",
        )
        check(
            theme["brandColor"] == "rgb(255, 255, 255)",
            "the brand mark keeps white text on the orange",
            f"brand color={theme['brandColor']}",
        )
        # The four ramp stops must all be defined, because the map's
        # legend and the queue rows are both painted from them.
        check(
            len(theme["pri"]) == 4 and all(c.startswith("#") for c in theme["pri"]),
            "the four priority ramp stops are defined",
            f"ramp={theme['pri']}",
        )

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

        # The map must distinguish a MEASURED boundary from a POINT
        # estimate. Only 2 of the 8 DMAs have a polygon in the starter
        # pack, so 6 must carry the dashed point marker -- otherwise the
        # map would be claiming boundaries it does not have.
        point_markers = page.query_selector_all(".dma-centre-dot--point")
        filled_markers = page.query_selector_all(".dma-centre-dot:not(.dma-centre-dot--point)")
        check(
            len(point_markers) == 6,
            "six DMAs are marked as point estimates, not boundaries",
            f"{len(point_markers)} point markers",
        )
        check(
            len(filled_markers) == len(shapes),
            "one filled disc per measured boundary",
            f"{len(filled_markers)} discs, {len(shapes)} polygons",
        )

        # The context layers the map promises.
        landmarks = page.query_selector_all(".map-landmark")
        landmark_labels = page.query_selector_all(".map-landmark-label")
        check(len(landmarks) > 0, "the map marks the gazetteer landmarks",
              f"{len(landmarks)} landmarks")
        check(
            len(landmark_labels) == len(landmarks),
            "every landmark is labelled",
            f"{len(landmark_labels)} labels for {len(landmarks)} landmarks",
        )
        check(
            page.query_selector(".map-scale") is not None,
            "the map draws a scale bar",
        )
        check(
            page.query_selector(".map-north") is not None,
            "the map draws a north arrow",
        )
        check(
            len(page.query_selector_all(".map-grid-line")) > 0,
            "the map draws a graticule",
        )
        check(
            page.query_selector(".map-legend-svg") is not None,
            "the map draws the priority legend",
        )
        check(
            len(page.query_selector_all(".map-legend-tick-label")) == 4,
            "the legend carries a numeric tick at every ramp stop",
            f"{len(page.query_selector_all('.map-legend-tick-label'))} ticks",
        )

        # LABEL OVERLAP. Eight DMAs and eight landmarks in a small box
        # overlap if every label is written at a fixed offset, and an
        # unreadable map is a failed demo. This measures the rendered
        # boxes rather than trusting the placement code.
        overlaps = page.evaluate(
            """() => {
              const sel = ['.dma-centre', '.map-conf', '.map-landmark-label',
                           '.map-key-label', '.map-legend-title',
                           '.map-legend-tick-label', '.map-note',
                           '.map-scale-label', '.map-panel-note',
                           '.map-north-label',
                           // The ranked index is text too, and it is the
                           // densest block on the map: a flag painted on
                           // top of a number reads as another digit.
                           '.map-index-title', '.map-index-head',
                           '.map-index-rank', '.map-index-id',
                           '.map-index-nums', '.map-index-flag'];
              const items = [];
              sel.forEach(s => document.querySelectorAll(s).forEach(n => {
                const b = n.getBoundingClientRect();
                if (b.width > 0 && b.height > 0) {
                  items.push({cls: s, t: n.textContent.slice(0, 24),
                              x: b.x, y: b.y, w: b.width, h: b.height});
                }
              }));
              const hits = [];
              for (let i = 0; i < items.length; i += 1) {
                for (let j = i + 1; j < items.length; j += 1) {
                  const a = items[i], c = items[j];
                  if (a.x < c.x + c.w && a.x + a.w > c.x &&
                      a.y < c.y + c.h && a.y + a.h > c.y) {
                    hits.push([a.cls, a.t, c.cls, c.t]);
                  }
                }
              }
              return {n: items.length, hits};
            }"""
        )
        check(
            not overlaps["hits"],
            "no two map labels overlap",
            f"{overlaps['n']} labels checked, "
            f"{len(overlaps['hits'])} collisions: {overlaps['hits'][:4]}"
            if overlaps["hits"] else f"{overlaps['n']} labels, no collisions",
        )

        # The ranked index in the left column. It must list the SAME
        # eight DMAs as the map, in the SAME order, with the SAME
        # numbers -- otherwise the map and the index would disagree,
        # which is the one thing this view must never do.
        index_rows = page.query_selector_all(".map-index-row")
        check(len(index_rows) == 8, "the ranked index lists all eight DMAs",
              f"{len(index_rows)} rows")
        # NOTE: SVG elements are not HTMLElements, so inner_text() raises
        # "Node is not an HTMLElement" on them. text_content() is the
        # correct reader for <text> inside an <svg>.
        index_ids = [r.query_selector(".map-index-id").text_content().strip()
                     for r in index_rows]
        map_ids = [n.text_content().strip() for n in centres]
        check(
            sorted(index_ids) == sorted(map_ids),
            "the index and the map show the same DMAs",
            f"index={sorted(index_ids)} map={sorted(map_ids)}",
        )
        check(
            len(set(index_ids)) == len(index_ids),
            "the index lists each DMA once",
            f"{index_ids}",
        )
        # The index's numbers must match the map's numbers.
        index_nums = [r.query_selector(".map-index-nums").text_content().strip()
                      for r in index_rows]
        map_nums = [n.text_content().strip()
                    for n in page.query_selector_all(".map-conf")]
        check(
            len(index_nums) == len(map_nums),
            "the index and the map carry the same number of pairs",
            f"index={len(index_nums)} map={len(map_nums)}",
        )
        check(
            all(" / " in n for n in index_nums),
            "every index row shows both channels",
            f"{index_nums[:3]}",
        )
        # Clicking an index row opens the DMA's evidence. The click is
        # dispatched inside the page rather than through Playwright's
        # mouse: selecting a DMA redraws the map, which replaces the SVG
        # subtree, so an element handle held across the click is
        # detached by the time the click resolves.
        if index_rows:
            clicked_id = index_rows[1].query_selector(".map-index-id").text_content().strip()
            page.evaluate(
                """() => {
                    const rows = document.querySelectorAll('.map-index-row');
                    if (rows[1]) rows[1].dispatchEvent(
                        new MouseEvent('click', {bubbles: true}));
                }"""
            )
            page.wait_for_timeout(1500)
            drawer_h2 = page.query_selector("#map-drawer h2")
            check(
                drawer_h2 is not None,
                "clicking an index row opens the DMA's evidence",
                f"clicked={clicked_id} "
                f"drawer={drawer_h2.text_content().strip() if drawer_h2 else 'none'}",
            )
            check(
                drawer_h2 is not None
                and drawer_h2.text_content().strip().endswith(clicked_id),
                "the index row opens ITS OWN DMA, not another",
                f"clicked={clicked_id} "
                f"drawer={drawer_h2.text_content().strip() if drawer_h2 else 'none'}",
            )

        # Every label must sit INSIDE the map canvas. A label that runs
        # off the edge is invisible, and the operator does not know it
        # is there.
        outside = page.evaluate(
            """() => {
              const svg = document.querySelector('#map-svg');
              const sb = svg.getBoundingClientRect();
              const bad = [];
              document.querySelectorAll(
                '.dma-centre, .map-conf, .map-landmark-label, .map-note'
              ).forEach(n => {
                const b = n.getBoundingClientRect();
                if (b.x < sb.x - 1 || b.right > sb.right + 1 ||
                    b.y < sb.y - 1 || b.bottom > sb.bottom + 1) {
                  bad.push(n.textContent.slice(0, 24));
                }
              });
              return bad;
            }"""
        )
        check(
            not outside,
            "every map label is inside the canvas",
            f"outside={outside}" if outside else "",
        )

        page.screenshot(path=str(SHOTS / "03-map.png"))

        # Clicking a polygon opens the evidence. The click lands on a
        # polygon VERTEX rather than its centre: the centre is where the
        # centroid marker sits, and clicking the marker is a different
        # (also valid) interaction.
        # The shapes are re-queried here: selecting the index row above
        # redrew the map, so the earlier handles are detached.
        shapes = page.query_selector_all(".dma-shape")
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

    # -- 9. the scenario replay left rows behind ----------------------------
    #
    # This gate replays Scenario B and opens a case, so it writes. When
    # it started its own server that write landed in its OWN throwaway
    # database and the demo artefact was never at risk. When the caller
    # pointed it at an external server (NRW_BASE_URL), that server's
    # database is not ours to clean -- but the reset endpoint is a
    # documented part of the platform, and leaving the overlays applied
    # would change what the next person sees.
    #
    # MEASURED (2026-12-04): before the gate got its own database, it
    # left 10 `scenario_overlay` citizen reports, 1 `scenario_overlay`
    # metric row and CASE-0001 in the demo database, moving its logical
    # fingerprint from 5d6c2010b7e0dc64 to fa11d0741a1dc55a.
    print()
    print("-" * 74)
    print("Cleanup -- the scenario replay left rows behind")
    print("-" * 74)
    try:
        reset = httpx.post(f"{base_url}/api/scenarios/reset", timeout=30.0)
        check(
            reset.status_code == 200,
            "the scenario overlays are removed again",
            f"status={reset.status_code} body={reset.text[:200]}",
        )
        if reset.status_code == 200:
            body = reset.json()
            removed = body.get("overlay_rows_removed")
            restored = body.get("baseline_cells_restored")
            check(
                (removed or 0) > 0,
                "the reset actually removed the overlay rows",
                f"overlay_rows_removed={removed}",
            )
            print(
                f"        overlay_rows_removed={removed} "
                f"baseline_cells_restored={restored}"
            )
    except Exception as exc:  # noqa: BLE001 -- the cleanup must not mask the run
        check(False, "the scenario overlays are removed again",
              f"{type(exc).__name__}: {exc}")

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
