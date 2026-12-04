# NeuraHack 2026 Finals — Execution Checklist (`Team RED_APPLE`)

> **Date:** Friday, 4 December 2026 (`09:30–16:30` BST · 7h sprint, zero post-close grace · `17:00` Top 10 · `17:30` Presentations)  
> **Challenge:** **Water Loss & Leak Prioritization Command Platform** (CPU-only deployed web app, `>=3` roles + fusion + case workflow + scenarios B & C)  
> **Live Audit & State Tracker:** [docs/AUDIT_AND_STATE.md](docs/AUDIT_AND_STATE.md) · **Verbatim PS:** [docs/problem_statement.md](docs/problem_statement.md)

---

## Phase 0 — Intake & Workspace Prep (`09:30–10:35` BST) ✅
- [x] **Q1 / Q2 / Q3 Locked:** Working end-to-end software platform (`CPU-only`), `Data_Pack/` only (`ground_truth_tag` offline validation only; extended history required & labeled), 100-pt rubric, live demo replays **B or C** (both on tie).
- [x] **Data_Pack Unpacked & Audited:** `finals/data/Data_Pack/` (`8` DMAs, `2/8` polygons, `6` `invalid_ingest.csv` traps, `"Mirpur"` ambiguity rule, `CREW-N1` only available, Scenarios A–E).
- [x] **Environment Verified:** `C:\Python314\python.exe` has `fastapi`, `uvicorn`, `jinja2`, `pydantic`, `jsonschema`, `httpx`, `scikit-learn`, `numpy`, `sqlite3`, `dotenv`. No `docker` locally (`Dockerfile` + `compose.yaml` + documented `python -m app` equivalent).
- [x] **State & Guardrails Armed:** `docs/AUDIT_AND_STATE.md`, `docs/problem_statement.md`, `requirements.txt`, `app/safe_language.py`, `tests/test_scenarios.py`, `scripts/governor.py` (`APP_GATES`).

## Phase 1 — Data Layer & Contract Freeze (`10:35–11:10` BST)
- [ ] **`app/db.py`:** SQLite (`WAL` mode) tables for `dmas`, `observations`, `reports`, `work_orders`, `pressure_status`, `critical_sites`, `crews`, `landmarks`, `cases`, `case_audit`, `ingest_rejections`, `role_outputs`, `fusion_decisions` + fast `reset_baseline()`.
- [ ] **`app/ingest.py` & `app/extend_history.py`:** JSON-schema validation (`schemas/*.json`), pipe-split `data_quality_flags`, literal `"null"` normalization, `invalid_ingest` row-level reject+log, labeled 28-day history extension (originals untouched), Scenario A–E replay handlers.

## Phase 2 — Intelligence Roles, Fusion & Thin Slice UI (`11:10–12:30` BST · **GATE #1**)
- [ ] **`roles/temporal.py`:** Per-DMA baseline vs 28d, CUSUM/night-flow uplift, negative apparent loss (`billing_batch`) artifact detector, heat-demand surge detector.
- [ ] **`roles/hydraulic.py`:** Pressure-vs-demand residual, pressure event severity, open work-order age & SLA urgency.
- [ ] **`roles/reports.py`:** `text_views.light_canon` + `guard.near_dup_mask` + cross-lingual/DMA/time clustering, `landmark_gazetteer` lookup with `"Mirpur"`/unknown-landmark review flag, TF-IDF urgency score.
- [ ] **`roles/impact.py`:** Constrained multi-criteria score (critical sites proximity, population/pipe_km, `CREW-N1` shift/capacity constraint, SLA) + optional purged-temporal-CV ranker (`ground_truth_tag` excluded from features).
- [ ] **`app/fusion.py`:** Policy layer combining `>=3` roles, conflict policy (reports↑ / SCADA flat → verification-first, lower hydraulic confidence), Scenario C per-DMA freshness gate (retain last known values + original obs timestamps, lower confidence, freeze/flag ranks), `review_required`, `alternatives`, `next_step`.
- [ ] **`app/cases.py` + `app/api.py` + `app/ui/`:** Ranked queue + factor chips + staleness/confidence badges + evidence & conflict inspector + ward map/centroids + case workflow (`assign -> ack -> act -> escalate/close` + owner preserved + audit export) + Scenario B/C/E replay + reset controls.
- [ ] **12:30 Simplify Rule:** If thin slice isn't green by `12:30`, cut map polygons, learned ranker (keep constrained multi-criteria), and optional NIM explanation calls.

## Phase 3 — Scenarios A–E, Resilience & Observability (`12:30–15:00` BST · **GATE #2 at `14:15`, CODE FREEZE `15:00`**)
- [ ] **Resilience (`app/resilience.py`):** Per-DMA degraded mode on stale/offline feeds, role timeout/breaker (fuse remaining roles + surface `gaps`), fallback ranker + manual review flag, DB snapshot fallback.
- [ ] **Acceptance Tests (`tests/test_scenarios.py`):** Scenarios A, B, C, D, E, 6 `invalid_ingest` rejects, `ground_truth_tag` leak assertion, and `safe_language` wording checks all passing.
- [ ] **Deploy, Metrics & Load Test:** `/health`, `/metrics` (request/latency/ingest/fusion/case counters), `loadtest.py` (`2000` reqs, `avg/p50/p95/p99/error_rate` saved to JSON/MD + `make_plots.py` chart), `Dockerfile` + `compose.yaml` + `Makefile`.
- [ ] **Required Docs:** `docs/architecture.md`, `docs/data_note.md`, `docs/responsible_design.md`, updated `README.md`.

## Phase 4 — Clean Deploy, Rehearsal & Delivery (`15:00–16:30` BST)
- [ ] **`15:00–15:30` Clean Deploy Verification:** Fresh start from zero state (`python -m app` + Docker check on teammate machine if available), capture 90s B & C backup demo video.
- [ ] **`15:30–16:10` Rehearsal & Hygiene Gate:** Rehearse **B + E** and **C + E** live flows `×2`; run `schema_validate.scan_secrets` across repo; verify all 10 required deliverables.
- [ ] **`16:10–16:30` Final Packaging & Submission:** Upload deliverables, confirm receipt, save USB/cloud backup, prep 8-slide deck for `17:30` finalist presentations.
