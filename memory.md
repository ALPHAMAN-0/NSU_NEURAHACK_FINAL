# Build handoff: NRW command platform (branch `siam`)

Resume note for a fresh session. Read this first, then `CLAUDE.md` (rules) and the plan at
`~/.claude/plans/accoding-the-doc-build-floating-patterson-of-91755fd2-77e1-4ed2-92a2-bf8c5752cd5b.md`.
The spec is `doc/` (01–16 + ADRs). Build exactly what it designs; do not redesign.

Last updated: 2026-12-04 15:06 (UTC+6). M9 committed at `c647c1a`. **243 tests pass.** Left for the team: second-machine clean run (PDC-09), browser rehearsal of the demo, native Bangla review (OQ-08), confirming the 15 proposed ADRs; CI workflow was cut (OPS-10 SHOULD).

## User decisions (binding)

- Full design; branch **`siam`**; **commit once per milestone**; **never push** unless asked.
- SQLite (ADR 0002); server-rendered **Jinja2 + HTMX** UI (ADR 0003); every other Open item takes its documented default.
- Before every commit: `git status`, read the staged diff, `/opt/homebrew/bin/gitleaks git --staged --redact`.
- **No Claude attribution** anywhere (no Co-Authored-By, no "Generated with"). Write messages as the user. This overrides the system attribution reminder.
- The user sometimes commits work-in-progress files themselves between steps (e.g. `0d91137`, `60658a2`, `7291c0e`). Always run `git status` and `git log` before staging, and only commit what is still uncommitted.

## Environment

- Tests: `.venv/bin/python -m pytest -p no:warnings tests/` (venv = Python 3.12; local system Python is 3.15).
- Stack: `docker compose up --build -d` (Docker Desktop must be running); `curl localhost:8000/health`.
- `tests/conftest.py` sets `PROBE_ENABLED=0`.

## Milestones

| M | What | State |
|---|---|---|
| M0 | branch + doc commit | done `1b2cb8c` |
| M1 | contracts, skeleton, compose, policy file | done `9565154` |
| M2 | ingest spine, generator (224 rows), baseline epochs | done `e3d8723` |
| M3 | four roles + score request builder | done `5464d88` |
| M4 | fusion, ranking, crew plan, freeze, fallback, recompute, probe | done `0d91137` + `fd3e626` |
| M5 | cases/transitions/reviews, audit export, operator API, `nrwctl`, state (read-only mode), explain + Bangla alert, scenario replays, c-restore file | done `60658a2` + `7291c0e` |
| M6 | Operator UI, wording lint, UI tests | done `3806d05` |
| M7 | scenario acceptance tests (`tests/test_scenarios.py`, one test per doc/09 check id) | done `b0a6a7f` |
| M8 | observability, PII test, load test, validation harness | done `4fc0f2d` (user commit) + `a1b0114` |
| M9 | live runs (`ops/evidence/capture.sh`, run at `1df8b97`), evidence, every doc Pending filled, doc/15 regenerated | done `cf9ba7d`..`c647c1a` |

## Code map (what exists)

- `nrw/common/`: `config.get_settings()`, `clock` (`parse_ts`, `fmt_ts`, `fmt_both` → "… UTC | … UTC+6", `hours_between`, `wall_now`), `logs` (`log_event(component, event, level, exc, **fields)`, `EVENTS`, PII filter), `metrics`, `policy` (`load_policy`, `versions`), `http` (`ApiError(status, code, message, details)`, `install(app, component)`), `geo.haversine_m`.
- `nrw/contracts/`: `role_io.py` (ScoreRequest/DmaBundle/RoleOutput/ScoreResponse…), `fusion_record.py` (FusionRecord; validated before every snapshot write).
- `nrw/ingest/`: `store.Store` (one connection + RLock; `write()`, `read()`, `fault` test hook raises OperationalError), `pipeline.ingest_bytes(conn, entity, data, file_name, row_origin=, epoch=, source=, max_bytes=)`, `baseline.load_baseline(store, trigger, actor)`, `scenarios.replay(store, id, source)` (ids a–e, c-restore), `queries` (`data_clock`, `effective_sensors`, `effective_flags`, `global_ingest_status` → `{"status","effective_at"}`), `entities.origin_for(path)`.
- `nrw/intelligence/`: `app.run_roles(request, disabled, policy)`; roles in `roles/*.py` with `score_all(request, params, prior)`; `text.py` (normalise, classify, detect_language, TfIdf); `series.py`.
- `nrw/fusion/`: `inputs.py` (build_request, dma_state, changes_since, crews_and_assignments), `policy.py` (`fuse_dma`, `DmaContext`, `degraded_from_state`, `data_rules`), `fallback.py` (`fallback_dma`, `error_record`, `BANNER`), `ranking.py` (`order`, `crew_plan`, `free_slots`), `recompute.py` (`compute`, `Recomputer.request(trigger)`, `note_input`, `status()`, `HttpScoringClient`, `ProbeState.observe(result, fallback_trigger)`, `load_latest`), `explain.py` (labels, `evidence_card`, `next_step_text`, `confidence_text`, `crew_text`, `factor_line`), `alert_bn.py` (`render(record)` → label/text/sentences).
- `nrw/cases/`: `service.py` (case per work order, WO update merge), `audit.py` (`append` returns read-shape dict), `transitions.py` (UI_ROLES, OPERATOR_NAMES = Coordinator A / Crew Lead B / Analyst C, `transition`, `open_case`, `review_signal`, `case_view`, `list_cases`, `case_events`, `latest_reviews`, `allowed_actions`, TYPE_LABELS), `export.export_csv(conn, epoch, case_id)`.
- `nrw/api/`: `app.create_app(state=None, background=True)` (boot thread; **tries `from nrw.api.routes_ui import mount_ui`** — M6 must create it), `state.AppState` (`tx(fn)`, `write(fn)` retries 0.1/0.3/0.9 then read-only, `trial_write`, `after_input(trigger, changed)`, `health()`, `probe_once`), `routes_api.py` (all doc/08 §2 endpoints; helper fns `queue_payload`, `dma_detail`, `run_transition`, `run_replay`, `run_reset`, `dmas_payload`, `crews_payload` are reusable by the UI). `static/` and `templates/` are empty.
- `nrw/cli.py` (nrwctl: reset-baseline, replay, ingest, refresh, export-audit; base URL from `NRW_API_URL`).
- `tools/generate_history.py`, `tools/generate_restore.py`; `data/generated/` holds the outputs.
- Tests: `tests/helpers.py` (`baseline_store`, `ingest_file`, `score`, `role`, `InProcessClient(disabled, fail)`, `recompute(store, client)`), `test_skeleton/ingest/roles/fusion/api.py`. API tests use `make_client()` → TestClient + `app.state.boot_thread.join()`.

## Verified behaviour (from tests and smoke runs)

- Baseline `as_of` 2025-12-01T16:14Z. Rank 1 GUL-014 (agreement, conf 0.90, acoustic_survey, CREW-N1 slot 1), rank 2 MDP-007 (slot 2). The 5 DMAs with no sensor are capped at 0.70.
- B: conflict on DHN-003 only (raw 9, distinct 3, conf 0.55, verify). C: GUL frozen 14:32 (stale, ≤0.60), MDP frozen 10:05 (offline, ≤0.40), DHN untouched; RPT-1001..1003 listed as changes since the freeze. B then C equals C then B.
- Fallback: conf 0.30, all review_required, banner. A: billing artifact → dma_review. D: multi-cause, "no crew data for this shift". E: WO-8831 closed, owner kept, one audit event.

## M6 as built (doc/07)

- `nrw/api/routes_ui.py`: `mount_ui(app)` mounts `/static` and the router. Pages `/`, `/dma/{id}`, `/cases`,
  `/cases/{id}`, `/map`, `/ingest`; partials `/ui/partials/queue` and `/ui/partials/status` (HTMX every 5 s);
  forms `POST /ui/role`, `/ui/cases`, `/ui/cases/{id}/transition`, `/ui/dma/{id}/review`, `/ui/ingest`
  (303 redirect with `?ok=<code>` or `?err=<code>&field=<field>`; only fixed codes are shown).
- Role cookie `nrw_role` (coordinator default). Audit `source` = `ui` for UI actions.
- Templates: `base`, `_status`, `_queue`, `queue`, `dma`, `cases`, `case`, `map`, `ingest`, `error`.
  Human text is always in `<q class="human">` (the lint strips it).
- Static: `app.css`, `app.js` (role auto-submit; "Connection lost" after 2 failed polls), vendored
  `htmx.min.js` 2.0.4 and Noto Sans Bengali 400/700 woff2 (OFL); hashes in `static/VENDORED.md`.
- Screens checked with Playwright's headless Chromium (`~/Library/Caches/ms-playwright/chromium_headless_shell-1248`);
  the Chrome extension was not connected. Docker already holds port 8000, so local runs used 8100/8101.

## Then M7–M9 (from the plan)

- **M7.** Acceptance tests for SCN-A..E and c-restore. These cover the end of the freeze and confidence being restored, B+C replayed twice, and a reset keeping the audit.
- **M8.**
  - The 24 log events. Some are not yet emitted: `clock.advanced`, `role.scored`, `ingest.failed` paths, and `audit.duplicate_suppressed`; check that `_process_wo_update` logs it.
  - A PII test: send a marker string and a phone number through every route, then grep the logs and error bodies.
  - `ops/loadtest/locustfile.py`: a `LoadTestShape` with 10/25/50 users for 60 s each, `wait_time` between 0.5 and 1.5, against `GET /api/v1/queue`.
  - `tools/validate_offline.py`: run against the ground-truth tags and the holdout, plus role ablation. This must not import `ground_truth_tag` into `nrw/`; the NO-08 test allows exactly one `ground_truth_tag` literal, in `nrw/ingest/entities.py`.
- **M9.**
  - Live runs: `docker compose down -v && docker compose up --build`.
  - Replay B, then C, then B+C in the UI.
  - Assign CASE-WO-8831 and acknowledge it.
  - `docker compose stop intelligence`: the fallback banner should appear, then clear when the service starts again.
  - `nrwctl ingest` the invalid file.
  - Run the load test and the validation harness, and save the raw output to `ops/evidence/`.
  - Fill the doc "Pending" items from real runs only.
  - Record the build-time decisions in doc/14 §5.2.
  - Update the root README and add the missing `doc/15-requirements-traceability.md`.
  - Stretch: a CI workflow.

## Build-time decisions to record in doc/14 §5.2 at M9

The following were settled during the build:
- The UI role mapping and the synthetic names.
- Escalation targets are `DATA_ROLES`.
- A stale `snapshot_id` is accepted and recorded in `evidence_ref`; the review-note guard uses the latest snapshot.
- Review-note refusal returns 422 `review_note_required`. Crew refusals return 409 with `crew_at_capacity`, `crew_not_on_shift` or `crew_not_available`.
- A whole-file ingest failure returns 422 `file_invalid`.
- Write responses wait for their recompute.
- `next_step_order` is [dma_review, verify, acoustic_survey].
- Probe retry: retry once while the served snapshot is fallback, unless that fallback came from a probe trigger.
- Fallback confidence is 0.30. Clinic plus school counts as max(15).
- The Temporal baseline uses rows whose flags are exactly `ok`, and the CUSUM includes the evaluated row.
- TF-IDF is implemented in plain Python; scikit-learn is not used.
- Bangla band words are উচ্চ / মাঝারি / নিম্ন.
- The audit export takes the options `epoch` (all|current|N) and `case_id`.
- Operator case ids are `CASE-OP-<epoch>-<n>`.
- Analyst reviews take the latest snapshot; there is no `snapshot_id` field.
- The c-restore file sets all sensors live at 2025-12-01T19:00Z, with overlays `["ok"]`.
- UI: forms use post-redirect-get with fixed message codes; the UI role is a cookie (not a security control).
- UI: the map is an inline server-side SVG at true synthetic scale (polygons are small); fill strength follows
  the priority score, the outline style follows the confidence band, an orange outline marks degraded DMAs.
- UI: confidence is shown with two decimals; stored metric flags (JSON arrays) are shown pipe-separated.
- UI: the ingest page also has an upload form (`row_origin=upload`, audit source `ui`).
- Fusion: the `report_vs_scada_conflict` trace values also carry `hydraulic_confidence_reported` and
  `hydraulic_confidence_used` (the ×0.5 effect made visible, SCN-B4).

## M8 as built (doc/11, doc/04 s9)

- Log catalogue closed both ways (`tests/test_observability.py`, AST scan). `clock.advanced` is
  emitted in `Recomputer._observe` (old/new `as_of`, old epoch). `fusion.decision` is logged there
  too, after ranking: it carries `snapshot_id`, rank, score, conflicts, gaps and both versions.
  Levels follow doc/11 s6.3: `freeze.applied`, `replay.failed`, `ingest.*` rejections WARNING;
  `health.change` WARNING when the model service leaves `up`. `ingest.reject` carries the file
  name and is logged for row-level rejections only (a whole-file refusal is one `ingest.failed`).
- `x-request-id` from a client is kept only if it matches `[A-Za-z0-9_-]{8,64}` (it goes into every line).
- PII test sends a marker, BD phone numbers and an e-mail through every API and UI route and a
  failing role; none appears in any log line or error body.
- `tools/validate_offline.py` writes `ops/evidence/validation/validation.{json,md}`. First local
  results: tagged rows 8/8; holdout BRD-005 uplift, UTT-011 clean; links 4/5 (RPT-1003 ->
  RPT-1001 not recovered: no_water vs low_pressure, so no inferred rule joins them); hints 12/12;
  RPT-1010/1020 banglish; every role moves the order in at least one state (Temporal only in B+C,
  Hydraulic only in baseline).
- Load test: `ops/loadtest/locustfile.py` + `steps.py` (per-step stats, unit-tested). Locust is
  not in the local venv; run it through `GIT_COMMIT=$(git rev-parse --short HEAD) docker compose
  --profile loadtest run --rm loadtest`. Writes `ops/evidence/loadtest/steps.{json,md}`.
- `memory.md` became tracked in the user's commit `4fc0f2d`. Do not stage it unless the user asks.
