"""Generate doc/15-requirements-traceability.md from CLAUDE.md, the docs, the tests and the evidence.

For every requirement ID in CLAUDE.md (in its order) the table gives:
- the requirement text, as CLAUDE.md states it (shortened);
- the status, and where the requirement is verified: the tests that cite it (found automatically,
  by ID in the test source or by a test name such as `test_scn_c1_c2_...` or `test_q04_...`), plus
  a hand-written note with the evidence file from ops/evidence/ where a test alone does not show it;
- the design documents that cite it (found automatically).

Run: python tools/trace_requirements.py   (rewrites doc/15-requirements-traceability.md)
"""
from __future__ import annotations

import ast
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "doc/15-requirements-traceability.md"
ID = re.compile(r"\b(?:NO|CNV|INV|DAT|CAP|EVT|USR|CASE|FN|AI|EXP|SCN|RES|OPS|RDM|DLV|PDC|GRD|AMB|Q)-(?:[A-E]\d|\d{2})\b")
EV = "../ops/evidence/"

# Status words used in the table.
TESTED = "Built, tested"
LIVE = "Built, shown in the live run"
DOC = "Documented"
FOLLOWED = "Followed"
PARTLY = "Partly"
NOT_BUILT = "Not built"


def ev(path: str, label: str | None = None) -> str:
    return f"[{label or path}]({EV}{path})"


# Hand-written status and evidence. An ID not listed here takes TESTED when a test cites it.
NOTES: dict[str, tuple[str, str]] = {
    # 1. event constraints
    "EVT-01": (FOLLOWED, "Build plan sized for 7 hours ([16](16-build-plan.md))"),
    "EVT-02": (FOLLOWED, "No GPU code: rules, statistics, character n-gram TF-IDF, weighted scoring; all roles run on CPU in one process"),
    "EVT-03": (FOLLOWED, "All 8 baseline files, the geojson and every scenario file are loaded from the read-only Data_Pack mount " + ev("scenarios/b-00-reset.txt", "reset log")),
    "EVT-04": (FOLLOWED, "No simulator. Extension: generated history and the c-restore file, both labelled ([12](12-data-note.md))"),
    "EVT-05": (LIVE, "Queue, evidence card and case flow: " + ev("cases/02-ui-transitions.txt") + ", " + ev("scenarios/b-04-dhn-003-card.html", "B card") + ", " + ev("scenarios/c-05-gul-014-card.html", "C card")),
    "EVT-06": (TESTED, ev("scenarios/bc-08-order-comparison.json", "B then C = C then B")),
    "EVT-07": (LIVE, "All three tracks: operator app, four roles with fusion, deploy with health, logs, metrics and load test"),
    "EVT-08": (LIVE, "Operator app, API, four roles, fusion, ranked queue, cases, deployment and test evidence"),
    # 3. must not
    "NO-02": (FOLLOWED, "No billing or service action exists in the code; next steps are verify, acoustic survey or DMA review only"),
    "NO-03": (FOLLOWED, "No valve or shut-off action exists in the code"),
    "NO-06": (FOLLOWED, "No automated action against a customer or a person; every case action is taken by a human role"),
    "NO-10": (FOLLOWED, "The stack has no secrets; settings are environment variables listed in `.env.example`; gitleaks runs before every commit"),
    "NO-12": (LIVE, "Server-rendered operator UI ([07](07-operator-ui.md)) " + ev("cases/06-queue-page.html", "queue page")),
    "NO-14": (FOLLOWED, "No SCADA/CIS integration and no world simulator"),
    # 5. capabilities
    "CAP-01": (LIVE, ev("scenarios/00-queue-baseline.txt", "baseline queue") + ": DMA indicators and open work orders in one ranked list"),
    "CAP-02": (TESTED, "Patterns: night-flow uplift, billing artifact, demand surge, pressure event, long-open work order, report cluster; each with evidence and a confidence"),
    "CAP-05": (TESTED, "Agreement and conflict are both fused (`agreement`, `conflicts`, `confidence`) " + ev("scenarios/b-03-dhn-003-record.json", "B record")),
    "CAP-06": (TESTED, ev("cases/04-case-events.json", "audit events")),
    "CAP-07": (LIVE, "Evidence card with the role panels, fusion trace and stored values " + ev("scenarios/c-05-gul-014-card.html", "card")),
    "CAP-08": (LIVE, "Fallback and role-down states reach health, logs and metrics " + ev("resilience/03-health-model-down.json", "health") + ", " + ev("logs/excerpts/fallback-and-health.jsonl", "log excerpt")),
    "CAP-10": (TESTED, "Late, incomplete and conflicting feeds: Scenarios B and C, `missing_or_late_data`, the rank freeze"),
    "CAP-11": (LIVE, "The running prototype and its evidence in `ops/evidence/`"),
    "CAP-12": (TESTED, "Every queue item carries its factors, patterns with evidence and policy trace"),
    "CAP-13": (TESTED, "Every work order is a case with an owner; a missing owner is defaulted and audited"),
    "CAP-14": (TESTED, "Billing-artifact rule and the alternatives list " + ev("scenarios/a-02-jtr-002-record.json", "Scenario A record")),
    "CAP-17": (LIVE, ev("scenarios/c-03-gul-014-record.json", "C record") + ": caveats name the stale feed and the freeze time"),
    # 6. functional
    "FN-01": (TESTED, "Eight entity types, two JSON scenario documents and the geojson"),
    "FN-04": (TESTED, "Caps for stale, offline, conflict, late data and fallback; `review_required`"),
    "FN-05": (LIVE, ev("cases/02-ui-transitions.txt") + ", " + ev("flows/1-06-case-events.json", "closure events")),
    "FN-06": (LIVE, "Queue, evidence card, cases, map and ingest pages"),
    "FN-07": (TESTED, "Four roles; the ablation shows each one moves the order " + ev("validation/validation.md", "validation results")),
    "FN-08": (LIVE, ev("run/03-time-to-healthy.txt", "launch") + ", " + ev("resilience/02-time-to-fallback.txt", "resilience") + ", " + ev("loadtest/steps.md", "load test")),
    "FN-09": (TESTED, "`/map`: 2 polygons, 6 markers, 5 critical sites, plus ward context on the queue page"),
    "FN-12": (NOT_BUILT, "Optional. No rainfall data is used"),
    "FN-13": (TESTED, "Crew plan: CREW-N1 slots, capacity line, `no crew this shift` state"),
    "FN-14": (NOT_BUILT, "Optional. No asset graph"),
    # 7. users and cases
    "USR-01": (TESTED, "Role switch (coordinator, crew lead, analyst); a cookie, not a security control ([ADR 0013](adr/0013-no-authentication-role-switch.md))"),
    "USR-02": (TESTED, "Role-specific actions on the queue, card and case pages"),
    "CASE-02": (LIVE, ev("cases/02-ui-transitions.txt")),
    "CASE-03": (LIVE, ev("cases/02-ui-transitions.txt", "assign and acknowledge through the UI")),
    "CASE-07": (TESTED, ev("flows/1-05-case-closed.json", "closed case") + ", " + ev("flows/1-06-case-events.json", "events")),
    # 8. intelligence
    "AI-07": (LIVE, ev("scenarios/b-03-dhn-003-record.json", "B conflict trace") + ", " + ev("scenarios/c-03-gul-014-record.json", "C degraded trace")),
    "AI-08": (TESTED, ev("validation/validation.md", "validation results") + "; method in [04](04-intelligence-roles.md) s9"),
    # 9. explanations
    "EXP-01": (LIVE, "Every queue row opens its evidence card"),
    "EXP-02": (TESTED, "Disagreement panel and `conflicts` " + ev("scenarios/b-04-dhn-003-card.html", "B card")),
    # 10. data
    "RDM-02": (TESTED, "Daily rows at T00:00Z; the data clock is UTC"),
    "RDM-04": (TESTED, "Apparent loss = inflow - metered, per day"),
    "RDM-05": (TESTED, "Temporal role tracks apparent loss against the DMA's own baseline"),
    "RDM-07": (TESTED, "Billing-artifact signature detected from the data, not the DMA id"),
    "RDM-11": (TESTED, "Vague locations go to `Reports needing location review`"),
    "RDM-12": (TESTED, "Generated history labelled `row_origin = generated`"),
    "DAT-02": (TESTED, "`dma_boundaries.geojson` loaded; 2 polygons on the map"),
    "DAT-05": (TESTED, "Rows validated against the unmodified Data_Pack schemas"),
    "DAT-08": (NOT_BUILT, "Optional. The six DMAs without a polygon are shown as markers; no geography was added"),
    "DAT-09": (DOC, "[12](12-data-note.md)"),
    "DAT-10": (NOT_BUILT, "Optional. No public weather or OSM data is used"),
    "DAT-11": (TESTED, "`tools/generate_history.py`, `tools/generate_restore.py`, documented in [12](12-data-note.md)"),
    "CNV-02": (TESTED, "The tag is dropped at ingest; only the offline harness reads it"),
    "Q-02": (TESTED, "Explicit links plus social-repost and character n-gram rules"),
    "Q-04": (TESTED, "Overlays never change a metric row"),
    "Q-06": (TESTED, "Hints recovered through the gazetteer 12 of 12 " + ev("validation/validation.md", "validation results")),
    # 11. scenarios
    "SCN-02": (LIVE, ev("scenarios/b-02-queue.txt", "B") + ", " + ev("scenarios/c-02-queue.txt", "C") + ", " + ev("scenarios/bc-07-queue-b-then-c.txt", "B+C")),
    "SCN-03": (LIVE, ev("flows/1-07-queue-after-e.txt", "flow 1") + ", " + ev("flows/2-02-queue-after-restore.txt", "flow 2")),
    "SCN-C6": (TESTED, ev("scenarios/c-05-gul-014-card.html", "C card") + ", " + ev("scenarios/c-06-status-strip.html", "status strip")),
    # 12. resilience
    "RES-01": (LIVE, ev("resilience/02-time-to-fallback.txt", "fallback time") + ", " + ev("resilience/04-queue-fallback.txt", "fallback queue") + ", " + ev("resilience/07-time-to-recovery.txt", "recovery")),
    "RES-04": (TESTED, "Retry, then read-only mode with the last snapshot; trial write ends it"),
    "RES-05": (LIVE, ev("resilience/13-queue-role-down.txt", "citizen role down") + ", " + ev("resilience/15-time-to-roles-restored.txt", "restored")),
    "RES-06": (TESTED, ev("scenarios/c-02-queue.txt", "C queue: two DMAs degraded, the rest untouched")),
    "RES-07": (LIVE, "RES-01, RES-02, RES-05 and RES-06 in the live run"),
    # 13. ops
    "OPS-01": (LIVE, "`docker compose up --build` " + ev("run/03-time-to-healthy.txt", "time to healthy")),
    "OPS-02": (DOC, "[README](../README.md), [11](11-deployment-observability-load-test.md) s1"),
    "OPS-03": (PARTLY, "Clean compose project (`down -v`, build, start) on the build machine " + ev("run/context.txt", "context") + "; a run on a second machine is still to do"),
    "OPS-04": (LIVE, ev("health/api-baseline.json", "api health") + ", " + ev("health/intelligence-baseline.json", "intelligence health") + ", " + ev("metrics/api-baseline.txt", "metrics")),
    "OPS-05": (TESTED, ev("logs/excerpts/fusion.jsonl", "fusion events") + ", " + ev("logs/excerpts/cases-and-audit.jsonl", "case events")),
    "OPS-06": (LIVE, ev("loadtest/steps.md", "per-step results") + "; method in [11](11-deployment-observability-load-test.md) s8"),
    "OPS-07": (FOLLOWED, "No secret exists; `.env.example`; gitleaks on every commit"),
    "OPS-10": (PARTLY, "Prometheus profile `obs` defined (not exercised in the evidence run); no CI workflow"),
    # 14. guardrails
    "GRD-03": (FOLLOWED, "No automated action; all case actions are human"),
    "GRD-05": (DOC, "[14](14-assumptions-and-limitations.md) s4.7, [13](13-responsible-design-note.md); analyst false-positive action in the app"),
    # 15. deliverables
    "DLV-01": (LIVE, "The stack and the evidence run"),
    "DLV-02": (DOC, "[README](../README.md), [11](11-deployment-observability-load-test.md) s1"),
    "DLV-03": (DOC, "[02](02-architecture.md) s1"),
    "DLV-04": (TESTED, ev("validation/validation.md", "validation results") + ", [04](04-intelligence-roles.md)"),
    "DLV-05": (LIVE, "[07](07-operator-ui.md); pages saved in the evidence"),
    "DLV-06": (DOC, "[12](12-data-note.md), [13](13-responsible-design-note.md)"),
    "DLV-07": (LIVE, ev("logs/event-counts.txt", "log event counts") + ", " + ev("metrics/api-end.txt", "metrics")),
    "DLV-08": (LIVE, "`ops/evidence/resilience/`"),
    "DLV-09": (LIVE, ev("loadtest/steps.md", "load-test results")),
    "DLV-10": (LIVE, "`ops/evidence/capture.sh` runs the whole demo sequence"),
    "DLV-14": (DOC, "[01](01-problem-and-scope.md), [02](02-architecture.md), [14](14-assumptions-and-limitations.md), [11](11-deployment-observability-load-test.md)"),
    # 16. pre-demo checklist
    "PDC-01": (LIVE, ev("scenarios/b-00-reset.txt", "baseline load")),
    "PDC-02": (LIVE, "Role panels on the card; role health " + ev("health/intelligence-baseline.json")),
    "PDC-03": (LIVE, ev("scenarios/b-03-dhn-003-record.json", "conflict trace")),
    "PDC-04": (LIVE, ev("cases/06-queue-page.html", "queue page")),
    "PDC-05": (LIVE, ev("scenarios/00-queue-baseline.txt", "baseline patterns")),
    "PDC-06": (LIVE, ev("cases/04-case-events.json")),
    "PDC-07": (LIVE, ev("scenarios/c-02-queue.txt")),
    "PDC-08": (LIVE, ev("scenarios/b-02-queue.txt")),
    "PDC-09": (PARTLY, "See OPS-03"),
    "PDC-10": (LIVE, "[02](02-architecture.md) s1, " + ev("loadtest/steps.md")),
    "PDC-11": (LIVE, "See NO-12"),
    "PDC-12": (TESTED, "Wording lint over templates and every rendered page"),
    "PDC-13": (LIVE, "`ops/evidence/resilience/`, " + ev("loadtest/steps.md")),
    # 17. interpretations
    "AMB-01": (FOLLOWED, "Four rank-affecting roles; explanations are templates and do not count"),
    "AMB-02": (TESTED, "Flags-only overlays inside the JSON; degradation per DMA"),
    "AMB-03": (TESTED, "Both `confidence` and `review_required` are emitted"),
    "AMB-04": (FOLLOWED, "Order used: B, C, then E, A, D"),
    "AMB-05": (TESTED, "`sla_hours_remaining` and `priority_hint` are Hydraulic sub-factors; defaults documented in [12](12-data-note.md)"),
    "AMB-06": (LIVE, "RES-01, RES-02, RES-03 and RES-06 built; RES-01 shown live"),
    "AMB-07": (TESTED, "Score computed at the freeze time ([ADR 0014](adr/0014-rank-freeze-score-as-of-freeze-time.md))"),
    "AMB-08": (TESTED, "All eight baseline files load"),
    "AMB-09": (LIVE, "Flow 1 ends with Scenario E, flow 2 with c-restore"),
}


# Tests that check a requirement without naming its ID (added to the automatic index).
TESTS: dict[str, list[str]] = {
    "NO-09": ["test_api::test_queue_detail_card_and_alert", "test_ui::test_evidence_card"],
    "NO-13": ["test_fusion::test_all_roles_affect_rank", "test_validate_offline::test_every_role_moves_the_order_somewhere"],
    "CAP-03": ["test_scenarios::test_scn_b5_no_over_certainty_and_idempotent", "test_fusion::test_scenario_b_conflict_only_on_dhn"],
    "CAP-09": ["test_loadtest_steps::test_locustfile_targets_the_queue_and_the_documented_steps"],
    "CAP-16": ["test_scenarios::test_scn_b3_verification_first_and_no_assignment", "test_scenarios::test_scn_a2_a3_billing_artifact_signature"],
    "USR-03": ["test_api::test_walkthrough_case_wo_8831", "test_ui::test_assign_then_acknowledge_through_forms"],
    "USR-04": ["test_api::test_analyst_review_changes_nothing", "test_ui::test_analyst_review_through_form_changes_no_score"],
    "CASE-01": ["test_ingest::test_q05_literal_null_assignee_is_missing_and_owner_defaulted", "test_api::test_escalate_changes_owner_close_keeps_it"],
    "CASE-04": ["test_scenarios::test_scn_e3_one_audit_event_even_after_a_second_replay", "test_ingest::test_history_tables_are_append_only", "test_api::test_reset_keeps_audit_and_export"],
    "CASE-05": ["test_api::test_no_auto_dispatch_code_path", "test_api::test_review_note_required_after_b"],
    "CASE-06": ["test_observability::test_demo_run_writes_catalogue_events_at_their_levels"],
    "AI-03": ["test_fusion::test_baseline_queue_shape", "test_fusion::test_snapshot_persisted_and_deterministic"],
    "AI-04": ["test_fusion::test_scenario_b_conflict_only_on_dhn", "test_fusion::test_scenario_c_per_dma_degraded"],
    "AI-05": ["test_scenarios::test_scn_b4_conflict_only_on_dhn", "test_fusion::test_scenario_b_conflict_only_on_dhn"],
    "AI-06": ["test_fusion::test_no_high_band_with_gap_degraded_or_late", "test_scenarios::test_scn_c5_per_dma_caps"],
    "AI-09": ["test_wording_lint::test_system_text_sources", "test_api::test_queue_detail_card_and_alert"],
    "EXP-06": ["test_api::test_queue_detail_card_and_alert", "test_scenarios::test_scn_c6_no_high_band_and_zoned_times"],
    "RDM-06": ["test_ingest::test_generator_run_record_checks"],
    "RDM-08": ["test_roles::test_demand_surge_starter_mdp_2025_11_29", "test_roles::test_demand_surge_scenario_d"],
    "RDM-10": ["test_fusion::test_crew_plan_baseline_only_crew_n1", "test_api::test_crew_capacity"],
    "DAT-01": ["test_ingest::test_baseline_counts"],
    "DAT-03": ["test_ingest::test_invalid_ingest_rejects_all_six_with_reasons", "test_ingest::test_each_invalid_row_alone"],
    "DAT-06": ["test_ingest::test_generator_run_record_checks", "test_roles::test_uplift_gul_014_on_2025_12_01"],
    "DAT-07": ["test_ingest::test_starter_rows_stored_unchanged", "test_scenarios::test_scn_e4_new_row_and_starter_rows_unchanged"],
    "CNV-01": ["test_ingest::test_q01_flags_string_normalised_to_array", "test_ingest::test_conventions_rejected"],
    "CNV-04": ["test_roles::test_uplift_gul_014_on_2025_12_01", "test_validate_offline::test_tagged_rows_all_match"],
    **{f"INV-0{n}": ["test_ingest::test_each_invalid_row_alone", "test_ingest::test_invalid_ingest_rejects_all_six_with_reasons"]
       for n in range(1, 7)},
    "RES-02": ["test_ingest::test_invalid_ingest_rejects_all_six_with_reasons", "test_ingest::test_reject_log_has_no_raw_values"],
    "OPS-08": ["test_ingest::test_conventions_rejected", "test_api::test_guards", "test_scenarios::test_scenario_ids_are_a_closed_list"],
    "GRD-01": ["test_ui::test_role_switch_cookie"],
    "GRD-04": ["test_wording_lint::test_system_text_sources"],
    "DLV-13": ["test_api::test_reset_keeps_audit_and_export", "test_ui::test_pages_render"],
}
NOTES.update({
    "NO-09": (TESTED, "Explanations are templates filled from stored values; no LLM ([ADR 0009](adr/0009-template-explanations-no-llm.md))"),
    "NO-13": (TESTED, "Four roles fused by policy; map fill follows the fused score, not a threshold"),
    "CAP-09": (LIVE, ev("loadtest/steps.md", "load-test results on GET /api/v1/queue")),
    "USR-03": (TESTED, ev("cases/03-case-after.json", "sent to, owner, next step, status")),
    "CASE-04": (TESTED, ev("audit/audit-all-epochs.csv", "audit export across epochs")),
    "AI-09": (TESTED, "Template explanations only ([ADR 0009](adr/0009-template-explanations-no-llm.md))"),
    "EXP-06": (TESTED, "Bangla alert on every evidence card " + ev("scenarios/c-03-gul-014-record.json", "C record")),
    "RDM-01": (FOLLOWED, "Zone codes are never mapped to real places; the map says the coordinates are synthetic"),
    "DAT-03": (TESTED, ev("ingest/02-rejections.json", "the six rejections") + ", " + ev("logs/excerpts/ingest-rejections.jsonl", "their log lines")),
    "DAT-06": (TESTED, "28 generated days per DMA (224 rows), labelled `generated`"),
    "RES-02": (TESTED, ev("ingest/02-rejections.json", "rejections")),
    "GRD-01": (TESTED, "Synthetic operator names (Coordinator A, Crew Lead B, Analyst C); all Data_Pack data is synthetic"),
    "DLV-13": (TESTED, ev("audit/audit-all-epochs.csv", "CSV export")),
})


def requirements() -> list[tuple[str, str, str]]:
    """(id, text, CLAUDE.md section) in CLAUDE.md order."""
    out, seen, section = [], set(), ""
    for line in (ROOT / "CLAUDE.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
        m = (re.match(r"\s*- \[ \] \*\*([A-Z]+-[A-Z0-9]+)\*\*\s*·\s*(.*)", line)
             or re.match(r"\|\s*\*{0,2}([A-Z]+-[A-Z0-9]+)\*{0,2}\s*\|\s*(.*)", line))
        if m and ID.fullmatch(m.group(1)) and m.group(1) not in seen:
            seen.add(m.group(1))
            text = re.sub(r"\*\*|`|\*", "", m.group(2))
            text = re.sub(r"^(MUST NOT|MUST|SHOULD|MAY)( if you use a map)? · ", r"\1\2: ", text)
            text = text.replace("|", "-").strip(" -")
            text = re.sub(r"\s*\[ \]\s*$", "", text).strip(" -")
            out.append((m.group(1), text if len(text) <= 110 else text[:107].rstrip() + "...", section))
    return out


def ids_in_test_name(name: str) -> set[str]:
    found = set()
    m = re.match(r"test_scn_((?:[a-e]\d_?)+)", name)
    if m:
        found |= {f"SCN-{x[0].upper()}{x[1]}" for x in re.findall(r"[a-e]\d", m.group(1))}
    m = re.match(r"test_q0(\d)_", name)
    if m:
        found.add(f"Q-0{m.group(1)}")
    return found


def test_index() -> dict[str, list[str]]:
    index: dict[str, list[str]] = {}
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        src = path.read_text(encoding="utf-8")
        module_ids = set(ID.findall(ast.get_docstring(ast.parse(src)) or ""))
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                seg = ast.get_source_segment(src, node) or ""
                for i in set(ID.findall(seg)) | ids_in_test_name(node.name):
                    index.setdefault(i, []).append(f"{path.stem}::{node.name}")
        for i in module_ids:
            index.setdefault(i, []).append(path.stem)
    return index


def doc_index() -> dict[str, list[str]]:
    index: dict[str, list[str]] = {}
    docs = sorted((ROOT / "doc").glob("[0-9][0-9]-*.md")) + sorted((ROOT / "doc/adr").glob("0*.md"))
    for path in docs:
        if path == OUT:
            continue
        label = f"[{path.name[:2]}]({path.name})" if path.parent.name == "doc" else f"[ADR {path.name[:4]}](adr/{path.name})"
        for i in set(ID.findall(path.read_text(encoding="utf-8"))):
            index.setdefault(i, []).append(label)
    return index


def tests_cell(names: list[str]) -> str:
    funcs = [n for n in dict.fromkeys(names) if "::" in n]
    mods = [n for n in dict.fromkeys(names) if "::" not in n]
    shown = [f"`{f.split('::')[1]}`" for f in funcs[:2]]
    extra = len(funcs) - 2
    cell = ", ".join(shown) + (f" +{extra}" if extra > 0 else "")
    if not funcs and mods:
        cell = ", ".join(f"`{m}`" for m in mods[:2])
    return cell


def main() -> None:
    reqs, tests, docs = requirements(), test_index(), doc_index()
    for rid, refs in TESTS.items():
        tests.setdefault(rid, []).extend(refs)
    missing = [rid for rid, _, _ in reqs if rid not in NOTES and not tests.get(rid)]
    if missing:
        raise SystemExit(f"no test and no note for: {', '.join(missing)}")
    rows, statuses, current = [], Counter(), None
    for rid, text, section in reqs:
        status, note = NOTES.get(rid, (None, ""))
        tcell = tests_cell(tests.get(rid, []))
        if status is None:
            status = TESTED
        if status == TESTED and not tcell and not note:
            status = LIVE
        statuses[status] += 1
        where = "; ".join(x for x in (f"tests: {tcell}" if tcell else "", note) if x)
        if section != current:
            rows.append(f"\n### {section}\n\n| ID | Requirement (CLAUDE.md) | Status | Where it is verified | Design docs |\n|---|---|---|---|---|")
            current = section
        rows.append(f"| {rid} | {text} | {status} | {where or '-'} | {', '.join(docs.get(rid, [])) or '-'} |")
    summary = "\n".join(f"| {s} | {statuses[s]} |" for s in (TESTED, LIVE, DOC, FOLLOWED, PARTLY, NOT_BUILT) if statuses[s])
    OUT.write_text(f"""# Requirements traceability

> **Status:** Built. Generated by `tools/trace_requirements.py` from [`CLAUDE.md`](../CLAUDE.md), the tests in
> `tests/`, the design documents and the evidence in [`ops/evidence/`]({EV}). Rerun it after a change; do not edit
> this file by hand.

Every requirement ID of `CLAUDE.md` appears below once, in its order. The **Status** column says how the requirement
is met:

| Status | Meaning | Count |
|---|---|---|
| {TESTED} | Implemented, and an automated test checks it (the test names are listed) | {statuses[TESTED]} |
| {LIVE} | Implemented and shown in the recorded live run; the evidence file is linked | {statuses[LIVE]} |
| {DOC} | Met by a document | {statuses[DOC]} |
| {FOLLOWED} | A constraint or a "must not" the build keeps; nothing to run | {statuses[FOLLOWED]} |
| {PARTLY} | Met in part; the note says what is missing | {statuses[PARTLY]} |
| {NOT_BUILT} | An optional item (SHOULD or MAY) that was not built | {statuses[NOT_BUILT]} |

Tests are found automatically: a test counts when its source names the ID, or its name encodes it
(`test_scn_c1_c2_...` covers SCN-C1 and SCN-C2, `test_q04_...` covers Q-04). Only the first two test names are shown,
with the number of further tests. The evidence files are written by `ops/evidence/capture.sh`.
{chr(10).join(rows)}
""", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(reqs)} requirements")
    print(summary)


if __name__ == "__main__":
    main()
