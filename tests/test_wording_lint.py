"""Wording lint (doc/07 s11, GRD-02, GRD-06, NO-01, NO-15).

System-generated text never says "theft", "fraud", "illegal", "confirmed leak" or "certain".
Covered: the templates, the UI module, the explanation and alert templates, the policy and
fallback text, and every rendered page after all five scenarios. Not covered, by design: enum
keys (the stored value `illegal_connection_review`) and text people wrote (report text, field
notes, review notes), which the pages show only inside `<q class="human">` quotations.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.test_api import make_client

ROOT = Path(__file__).resolve().parents[1]
BANNED = re.compile(r"\b(theft|fraud|illegal|confirmed\s+leak|certain)\b", re.IGNORECASE)
ENUM_KEYS = re.compile(r"illegal_connection_review")
HUMAN = re.compile(r'<q class="human">.*?</q>', re.DOTALL)

SOURCES = sorted([
    *(ROOT / "nrw/api/templates").glob("*.html"),
    ROOT / "nrw/api/routes_ui.py",
    ROOT / "nrw/api/static/app.js",
    ROOT / "nrw/fusion/explain.py",
    ROOT / "nrw/fusion/alert_bn.py",
    ROOT / "nrw/fusion/policy.py",
    ROOT / "nrw/fusion/fallback.py",
    ROOT / "nrw/fusion/ranking.py",
    ROOT / "nrw/cases/transitions.py",
])


def hits(text: str) -> list[str]:
    return sorted({m.group(0).lower() for m in BANNED.finditer(ENUM_KEYS.sub("", text))})


def test_lint_catches_the_words():
    assert hits("A Theft, fraud, ILLEGAL use, a confirmed leak, certain.") == \
        ["certain", "confirmed leak", "fraud", "illegal", "theft"]
    assert hits("uncertainty, suspected loss, needs verification, illegal_connection_review") == []


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: str(p.relative_to(ROOT)))
def test_system_text_sources(path):
    assert path.exists()
    assert hits(path.read_text(encoding="utf-8")) == [], path


def test_rendered_pages_after_all_scenarios():
    tc, _ = make_client()
    try:
        for s in ("a", "b", "c", "d", "e"):
            assert tc.post(f"/api/v1/scenarios/{s}/replay").status_code == 200
        pages = ["/", "/cases", "/map", "/ingest", "/ui/partials/status"]
        q = tc.get("/api/v1/queue").json()
        pages += [f"/dma/{i['dma_id']}" for i in q["items"]]
        pages += [f"/cases/{c['case_id']}" for c in tc.get("/api/v1/cases").json()["items"]]
        for role in ("coordinator", "crew_lead", "analyst"):
            tc.cookies.set("nrw_role", role)
            for path in pages:
                r = tc.get(path)
                assert r.status_code == 200, path
                assert hits(HUMAN.sub("", r.text)) == [], (role, path)
        # Scenario E's crew note is a human field finding: shown, but only as a quotation.
        case = tc.get("/cases/CASE-WO-8831").text
        note = "Acoustic survey confirmed joint leak; clamped."
        assert f'<q class="human">{note}</q>' in case
        assert note not in HUMAN.sub("", case)
    finally:
        tc.__exit__(None, None, None)
