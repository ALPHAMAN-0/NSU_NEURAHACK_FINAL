# Requirements traceability matrix

Snapshot date: 2026-12-05.

## Sources and method

The requirements come from the event rules in [`CLAUDE.md`](../../CLAUDE.md) at the repository root. The IDs in the Source
column (for example FN-03) are the IDs of that file. The main README and the design documents in `doc/` add the rest. The
full list of 183 requirement IDs, with tests and evidence for each, is in [`doc/15-requirements-traceability.md`](../../doc/15-requirements-traceability.md).
This matrix condenses it into the functional and non-functional requirements that the architecture is built around.

The statuses come from reading the code and the test names. The tests were not run for this matrix.

Status legend:

| Status | Meaning |
|---|---|
| Implemented | The code exists, and a test or a recorded run shows it |
| Partial | Only part of the requirement is in the code |
| Not implemented | Described (often as optional) but not in the code |
| Unverified | Cannot be checked by reading the code alone |

## Functional requirements

| ID | Requirement | Source | Design (arc42 / ADR) | Implementation | Verification | Status |
|----|-------------|--------|----------------------|----------------|--------------|--------|
| FR-01 | Load the eight baseline files and the DMA boundary file | `CLAUDE.md` DAT-01, DAT-02 | [§5](../architecture/05-building-block-view.md), [ADR-0015](../../doc/adr/0015-baseline-epochs-keep-audit-append-only.md) | `nrw/ingest/baseline.py`, `nrw/ingest/entities.py` | `tests/test_ingest.py` (test_baseline_counts) | Implemented |
| FR-02 | Validate each row against the schema and reject bad rows with a reason code, keeping the valid rows | `CLAUDE.md` DAT-03, RES-02 | [§6.2](../architecture/06-runtime-view.md), [ADR-0019](../../doc/adr/0019-row-level-ingest-rejection.md) | `nrw/ingest/pipeline.py` | `tests/test_ingest.py` (test_invalid_ingest_rejects_all_six_with_reasons, test_mixed_file_keeps_valid_rows) | Implemented |
| FR-03 | Replay scenarios A to E and the restore file, each replay idempotent | `CLAUDE.md` SCN-01, EVT-06 | [§6](../architecture/06-runtime-view.md), [ADR-0015](../../doc/adr/0015-baseline-epochs-keep-audit-append-only.md) | `nrw/ingest/scenarios.py`, `nrw/fusion/recompute.py` | `tests/test_scenarios.py` (test_b_and_c_twice_change_nothing, test_b_then_c_equals_c_then_b_through_the_api) | Implemented |
| FR-04 | Temporal role flags night-flow uplift and apparent-loss widening against each DMA's own baseline | `CLAUDE.md` CAP-02, RDM-05 | [§5](../architecture/05-building-block-view.md), [ADR-0008](../../doc/adr/0008-fixed-weights-transparent-impact-score.md) | `nrw/intelligence/roles/temporal.py` | `tests/test_roles.py` (test_uplift_gul_014_on_2025_12_01) | Implemented |
| FR-05 | Temporal role recognises the billing-artifact and demand-surge signatures | `CLAUDE.md` RDM-07, RDM-08, CAP-14 | [§5](../architecture/05-building-block-view.md) | `nrw/intelligence/roles/temporal.py` | `tests/test_roles.py` (test_billing_artifact_scenario_a_detected_from_signature, test_demand_surge_scenario_d) | Implemented |
| FR-06 | Hydraulic role scores pressure events and work-order age | `CLAUDE.md` FN-02 | [§5](../architecture/05-building-block-view.md) | `nrw/intelligence/roles/hydraulic.py` | `tests/test_roles.py` (test_hydraulic_rule_branches_at_baseline) | Implemented |
| FR-07 | Citizen role reads Bangla, English and Banglish reports, locates or sends vague ones to review, de-duplicates and clusters | `CLAUDE.md` FN-10, RDM-11, CAP-03 | [§5](../architecture/05-building-block-view.md), [ADR-0008](../../doc/adr/0008-fixed-weights-transparent-impact-score.md) | `nrw/intelligence/roles/citizen.py`, `nrw/intelligence/text.py` | `tests/test_roles.py` (test_banglish_detected_despite_en_label, test_vague_location_mirpur_alone_needs_review, test_scenario_b_burst_dedup_and_cluster) | Implemented |
| FR-08 | Impact role scores critical sites, population, loss volume and SLA urgency, listing every default used | `CLAUDE.md` CAP-15, CAP-04 | [§5](../architecture/05-building-block-view.md) | `nrw/intelligence/roles/impact.py` | `tests/test_roles.py` (test_impact_criteria_and_defaults) | Implemented |
| FR-09 | Fusion combines the four roles into one fusion record per DMA, with confidence and review flag | `CLAUDE.md` AI-03, AI-04, AI-06 | [§4](../architecture/04-solution-strategy.md), [§8](../architecture/08-crosscutting-concepts.md) | `nrw/fusion/policy.py`, `nrw/contracts/fusion_record.py` | `tests/test_fusion.py` (test_all_roles_affect_rank, test_no_high_band_with_gap_degraded_or_late) | Implemented |
| FR-10 | A conflict between reports and flat metrics caps confidence and asks for verification first | `CLAUDE.md` AI-05, CAP-05 | [§8](../architecture/08-crosscutting-concepts.md), [ADR-0017](../../doc/adr/0017-fusion-policy-in-one-versioned-file.md) | `nrw/fusion/policy.py` | `tests/test_scenarios.py` (test_scn_b4_conflict_only_on_dhn), `tests/test_fusion.py` (test_scenario_b_conflict_only_on_dhn) | Implemented |
| FR-11 | A stale or offline feed freezes that DMA's rank, caps its confidence and shows timestamps. Other DMAs are not changed | `CLAUDE.md` CAP-17, RES-06, AI-06 | [§6](../architecture/06-runtime-view.md), [ADR-0014](../../doc/adr/0014-rank-freeze-score-as-of-freeze-time.md) | `nrw/fusion/inputs.py`, `nrw/fusion/policy.py` | `tests/test_scenarios.py` (test_scn_c5_per_dma_caps, test_scn_c6_no_high_band_and_zoned_times) | Implemented |
| FR-12 | A rules-only fallback ranker takes over when the model service fails or a DMA's fusion fails | `CLAUDE.md` RES-01, CAP-08 | [§6.3](../architecture/06-runtime-view.md), [ADR-0018](../../doc/adr/0018-rules-only-fallback-ranker.md) | `nrw/fusion/fallback.py`, `nrw/fusion/recompute.py`, `nrw/api/state.py` | `tests/test_fusion.py` (test_fallback_when_scoring_fails, test_fallback_when_all_roles_unavailable), `tests/test_api.py` (test_refresh_and_fallback_when_model_down) | Implemented |
| FR-13 | Ranked queue with explicit ranking factors and a deterministic order | `CLAUDE.md` FN-03, CAP-04 | [§6.1](../architecture/06-runtime-view.md) | `nrw/fusion/ranking.py`, `nrw/api/routes_api.py`, `nrw/api/templates/queue.html` | `tests/test_ui.py` (test_queue_page), `tests/test_fusion.py` (test_baseline_queue_shape) | Implemented |
| FR-14 | Evidence card shows alternatives, disagreements, human decisions and caveats | `CLAUDE.md` EXP-01, EXP-02, EXP-03, EXP-04 | [§8](../architecture/08-crosscutting-concepts.md) | `nrw/fusion/explain.py`, `nrw/api/templates/dma.html` | `tests/test_ui.py` (test_evidence_card) | Implemented |
| FR-15 | Bangla alert sample rendered from stored fields only | `CLAUDE.md` FN-11, EXP-06 | [§8](../architecture/08-crosscutting-concepts.md) | `nrw/fusion/alert_bn.py` | `tests/test_api.py` (test_queue_detail_card_and_alert) | Implemented |
| FR-16 | Advisory crew plan for the one night crew. It never reorders the queue or assigns a crew | `CLAUDE.md` FN-13, RDM-10, NO-05 | [§5](../architecture/05-building-block-view.md) | `nrw/fusion/ranking.py` | `tests/test_api.py` (test_crew_capacity), `tests/test_fusion.py` (test_crew_plan_baseline_only_crew_n1) | Implemented |
| FR-17 | Case workflow: assign, acknowledge, escalate and close, with an owner and a status on every case | `CLAUDE.md` FN-05, CASE-01, CASE-02 | [§6.4](../architecture/06-runtime-view.md), [ADR-0005](../../doc/adr/0005-work-orders-stored-as-cases.md) | `nrw/cases/transitions.py`, `nrw/cases/service.py`, `nrw/api/routes_ui.py` | `tests/test_api.py` (test_escalate_changes_owner_close_keeps_it, test_walkthrough_case_wo_8831), `tests/test_ui.py` (test_assign_then_acknowledge_through_forms) | Implemented |
| FR-18 | Every case action writes one append-only audit event | `CLAUDE.md` CASE-04, CASE-06 | [§8](../architecture/08-crosscutting-concepts.md), [ADR-0015](../../doc/adr/0015-baseline-epochs-keep-audit-append-only.md) | `nrw/cases/audit.py`, `nrw/ingest/store.py` | `tests/test_scenarios.py` (test_scn_e3_one_audit_event_even_after_a_second_replay), `tests/test_ingest.py` (test_history_tables_are_append_only) | Implemented |
| FR-19 | An analyst can mark a signal as a false positive with a reason. The score does not change | `CLAUDE.md` USR-04, GRD-05 | [§6.4](../architecture/06-runtime-view.md) | `nrw/cases/transitions.py` | `tests/test_api.py` (test_analyst_review_changes_nothing), `tests/test_ui.py` (test_analyst_review_through_form_changes_no_score) | Implemented |
| FR-20 | Map and ward context, with DMAs that have no boundary shape shown as markers | `CLAUDE.md` FN-09, RDM-09 | [§3](../architecture/03-context-and-scope.md) | `nrw/api/routes_ui.py`, `nrw/api/templates/map.html` | `tests/test_ui.py` (test_map_page) | Implemented |
| FR-21 | Role switch for the demo, with the role limiting the actions offered | `CLAUDE.md` USR-01, USR-02 | [§8](../architecture/08-crosscutting-concepts.md), [ADR-0013](../../doc/adr/0013-no-authentication-role-switch.md) | `nrw/api/routes_ui.py`, `nrw/cases/transitions.py` | `tests/test_ui.py` (test_role_switch_cookie, test_role_decides_offered_actions) | Implemented |
| FR-22 | Audit export as CSV, one row per event | `CLAUDE.md` DLV-13 | [§8](../architecture/08-crosscutting-concepts.md) | `nrw/cases/export.py`, `nrw/api/routes_api.py` | `tests/test_api.py` (test_reset_keeps_audit_and_export) | Implemented |
| FR-23 | The system never dispatches a crew, changes a bill or controls a valve automatically | `CLAUDE.md` NO-02, NO-03, NO-05, CASE-05 | [§1](../architecture/01-introduction-and-goals.md), [§10](../architecture/10-quality-requirements.md) | `nrw/cases/transitions.py`, `nrw/fusion/ranking.py` | `tests/test_api.py` (test_no_auto_dispatch_code_path) | Implemented |
| FR-24 | Rainfall context | `CLAUDE.md` FN-12 (MAY) | [§3](../architecture/03-context-and-scope.md) | None | None (no automated test) | Not implemented |

FR-24 is an optional item that was not built. No rainfall data is used. The asset graph (FN-14, MAY) is also not built,
and it has no row here.

## Non-functional requirements

| ID | Requirement | Source | Design (arc42 / ADR) | Implementation | Verification | Status |
|----|-------------|--------|----------------------|----------------|--------------|--------|
| NFR-01 | Runs on CPU only, with no GPU and no LLM | `CLAUDE.md` EVT-02, NO-09 | [§2](../architecture/02-architecture-constraints.md), [ADR-0009](../../doc/adr/0009-template-explanations-no-llm.md) | `nrw/fusion/explain.py`, `Dockerfile` | None (no automated test). Launch evidence in `ops/evidence/run/03-time-to-healthy.txt` | Implemented |
| NFR-02 | Queue latency and errors reported at modest concurrency, for one documented path | `CLAUDE.md` CAP-09, OPS-06 | [§10](../architecture/10-quality-requirements.md), [ADR-0012](../../doc/adr/0012-locust-load-test-on-queue-endpoint.md) | `ops/loadtest/locustfile.py`, `ops/loadtest/steps.py` | `tests/test_loadtest_steps.py` checks the script and the step math. Results in `ops/evidence/loadtest/steps.md` | Implemented |
| NFR-03 | Health, JSON logs and metrics on both services | `CLAUDE.md` OPS-04, OPS-05 | [§8](../architecture/08-crosscutting-concepts.md), [ADR-0004](../../doc/adr/0004-monitoring-logs-health-metrics-optional-prometheus.md) | `nrw/common/logs.py`, `nrw/common/metrics.py`, `nrw/api/state.py`, `nrw/intelligence/app.py` | `tests/test_observability.py` (test_metrics_exposed_on_both_services, test_event_catalogue_is_closed), `tests/test_api.py` (test_health_version_queue) | Implemented |
| NFR-04 | No raw values or personal data in logs or error responses | `CLAUDE.md` OPS-09, NO-07 | [§8](../architecture/08-crosscutting-concepts.md) | `nrw/common/logs.py`, `nrw/common/http.py` | `tests/test_skeleton.py` (test_pii_filter_drops_text_and_masks_phone_and_email), `tests/test_ingest.py` (test_reject_log_has_no_raw_values), `tests/test_observability.py` (test_marker_and_phone_never_logged_or_echoed) | Implemented |
| NFR-05 | Datastore errors: retry three times, then read-only mode, with recovery by a trial write | `CLAUDE.md` RES-04 | [§8](../architecture/08-crosscutting-concepts.md), [§11](../architecture/11-risks-and-technical-debt.md) | `nrw/api/state.py` | `tests/test_api.py` (test_read_only_mode), `tests/test_ui.py` (test_read_only_disables_actions) | Implemented |
| NFR-06 | The queue keeps being served when the model service is down, and recovery is detected by a probe | `CLAUDE.md` RES-01 | [§6.3](../architecture/06-runtime-view.md) | `nrw/api/state.py`, `nrw/fusion/recompute.py` | `tests/test_observability.py` (test_probe_engages_and_clears_the_fallback), `tests/test_fusion.py` (test_probe_change_rule) | Implemented |
| NFR-07 | Generated text avoids verdicts and certainty, and avoids theft or fraud words | `CLAUDE.md` NO-01, GRD-02, GRD-06 | [§8](../architecture/08-crosscutting-concepts.md) | `nrw/fusion/explain.py`, `nrw/api/templates/` | `tests/test_wording_lint.py` | Implemented |
| NFR-08 | Times stored in UTC and shown in UTC and UTC+6 with the zone label | `CLAUDE.md` CNV-03 | [§8](../architecture/08-crosscutting-concepts.md) | `nrw/common/clock.py` | `tests/test_scenarios.py` and `tests/test_ui.py` (zone label checks) | Implemented |
| NFR-09 | History tables cannot be updated or deleted | `CLAUDE.md` CASE-04 | [§8](../architecture/08-crosscutting-concepts.md), [ADR-0015](../../doc/adr/0015-baseline-epochs-keep-audit-append-only.md) | `nrw/ingest/store.py` | `tests/test_ingest.py` (test_history_tables_are_append_only) | Implemented |
| NFR-10 | Policy and model versions on every fusion record and audit event | `CLAUDE.md` DLV-12 | [§8](../architecture/08-crosscutting-concepts.md), [ADR-0017](../../doc/adr/0017-fusion-policy-in-one-versioned-file.md) | `nrw/common/policy.py`, `config/policy-0.1.0.yaml` | `tests/test_skeleton.py` (test_versions_come_from_policy_file) | Implemented |
| NFR-11 | No secrets in the repository. Settings come from environment variables with safe defaults | `CLAUDE.md` OPS-07, NO-10 | [§2](../architecture/02-architecture-constraints.md), [§7](../architecture/07-deployment-view.md) | `nrw/common/config.py`, `.env.example` | None (no automated test) | Implemented |
| NFR-12 | Generated history is labelled, and the starter rows are not changed | `CLAUDE.md` DAT-07, NO-11, RDM-12 | [§8](../architecture/08-crosscutting-concepts.md), [ADR-0010](../../doc/adr/0010-row-origin-label-for-generated-rows.md) | `nrw/ingest/baseline.py`, `nrw/ingest/store.py` | `tests/test_ingest.py` (test_starter_rows_stored_unchanged, test_generator_run_record_checks) | Implemented |

## Coverage summary

| Measure | Count |
|---|---|
| Functional requirements (FR) | 24 |
| Non-functional requirements (NFR) | 12 |
| Total | 36 |
| With at least one automated test file | 33 (23 FR and 10 NFR) |
| Without an automated test | 3 (FR-24, NFR-01 and NFR-11) |
| Implemented | 35 |
| Partial | 0 |
| Not implemented | 1 (FR-24) |
| Unverified | 0 |

## Gaps

Requirements without an automated test:

- NFR-01 (CPU only). The check is a launch run, recorded in `ops/evidence/run/`, not a test.
- NFR-11 (no secrets). No test scans the repository for secrets.
- FR-24 (rainfall context). Not built.

Documented features missing from the code:

- Rainfall context (FN-12, optional). No rainfall data is used.
- Asset graph (FN-14, optional). Not built.

Points to check that the tests do not prove directly:

- NFR-02 has a test for the load script and the step maths, not a pass or fail limit on latency. The latency figures come from the recorded run only (inferred from the test names).
- The Bangla alert (FR-15) is marked for native-speaker review in its module docstring. The review is not recorded.
- The map (FR-20) draws shapes for two of eight DMAs. The data has no more shapes (RDM-09).
- Tests were not run for this matrix. The statuses rely on the test names and the code.
