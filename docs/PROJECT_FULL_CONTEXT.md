# Dhaka NRW Desk — Full Project Context (`Team RED_APPLE`)

> **Competition:** NSUCEC NeuraHack 2026 Final Round (`4 Dec 2026`, `09:30–16:30 BST`, CPU-only, 7-hour build)  
> **Project:** Water Loss & Leak Prioritization Command Platform (`policy_version = fusion-1.0`)  
> **Repository Branch:** `one` (`https://github.com/ALPHAMAN-0/NSU_NURO_Final`)  
> **Purpose of This Document:** Complete engineering reference explaining **what** was built, **how** every component works, and **why** each architectural, algorithmic, data, and UX decision was made.

---

## 1. Problem Framing & Design Philosophy

City water utilities lose significant treated water before billing (**Non-Revenue Water — NRW**) across District Metering Areas (**DMAs**) due to physical pipe leaks, failed joints, pressure transients, metering errors, and billing artifacts. Control rooms must decide which DMA to investigate first when:
* **Field crew capacity is strictly limited** (`CREW-N1`, `max_jobs_per_shift = 2` during night window `16:00–02:00 UTC`; `CREW-N2` is busy; daytime crews `CREW-D1/D2/D3` are off-shift at baseline evening).
* **Signals are noisy, incomplete, or contradictory** (only `3/8` DMAs have pressure sensors, only `2/8` have GeoJSON polygons, citizen complaints mix Bengali, English, and Romanized Banglish with wrong language tags, duplicates, vague locations, and negations).
* **Automation must never be overconfident or punitive** (no auto-dispatch, no theft/fraud verdicts, no automated valve/billing actions, honest confidence penalties and rank freezing when telemetry goes stale or offline).

### Core Architectural Principles ("Why We Built It This Way")
1. **CPU-Only Deterministic Intelligence + Zero Network Dependency:** Runs strictly on CPU (`fastapi`, `uvicorn`, `sqlite3`, `numpy`, `scikit-learn`, `jsonschema`) with zero GPU requirements and zero live external LLM API calls during inference. This eliminates venue Wi-Fi failure risk and keeps all explanations deterministically bound to stored database telemetry.
2. **Evidence-Bound Multi-Role Decomposition:** Rather than a single black-box classifier, scoring is separated into **4 inspectable roles** (`temporal`, `hydraulic`, `reports`, `impact`) combined in a pure policy function `fuse()`.
3. **Strict Data & Clock Discipline:** Every temporal check (`obs_age_minutes`, `feed_age_minutes`, 24h report window, 6h dedup window, crew shifts) runs strictly against `meta.as_of` (the scenario clock), never wall-clock `datetime.now()`.
4. **Strict Offline Label Quarantine:** `ground_truth_tag` and `holdout_injection.csv` are stripped at ingest into isolated SQLite tables (`offline_labels`, `offline_holdout`). Production serializers enforce column allowlists (`OBS_PUBLIC_COLS`) rather than `SELECT *`.
5. **Precomputed Materialized Queue (`_QUEUE_CACHE`):** Heavy role/fusion work happens only on startup, ingest, scenario replay, case transition, or fault toggle—never on `GET /queue`, eliminating SQLite read/write lock contention under concurrency.

---

## 2. Repository Structure & File Inventory

| Area | File | Role & Purpose |
|---|---|---|
| **Contract & Config** | `app/contract.py` | Frozen `POLICY_VERSION = "fusion-1.0"`, `BASELINE_SEED = 42`, `ROLE_WEIGHTS`, `OBS_PUBLIC_COLS`, and `TypedDict` schemas (`RoleOut`, `QueueItem`, `FreshnessInfo`, `CaseSummary`, `FactorItem`, `EvidenceItem`). |
| **Database Layer** | `app/db.py` | SQLite WAL layer (`outputs/nrw_command.db`, overrideable via `NRW_DB_PATH`) defining all **20 tables**, idempotent initialization, scenario replay state (`applied_scenarios`), fault switches (`faults`), and `meta.as_of`. |
| **Baseline Generator** | `app/extend_history.py` | Deterministic 27-day pre-event generator (`2025-11-01..27`, `SEED=42`, `216` rows across 8 DMAs, tagged `is_synthetic=1`, `source='extended_baseline'`). |
| **Ingest & Replay** | `app/ingest.py` | JSON Schema Draft 2020-12 + ISO date-time validation, DMA referential integrity checks, normalization of all Data_Pack quirks, row-level quarantine to `ingest_rejections`, and composable CLI/API scenario replays (`--reset`, `--replay A..E`). |
| **Role 1 (Temporal)** | `roles/temporal.py` | Pre-event median + MAD robust z-scores, CUSUM sustained shift detection, billing-batch / negative apparent-loss detector, and co-occurring heat-demand surge detector. |
| **Role 2 (Hydraulic)** | `roles/hydraulic.py` | Pressure event severity & kPa drop evaluation, open work-order age & SLA urgency, consistency/contradiction checks vs night-flow uplift, honest `available=False` gap reporting for unsensored DMAs. |
| **Role 3 (Reports NLP)** | `roles/reports.py` | Lossless canonicalization (`light_canon`) + Bengali digit folding (`০–৯ → 0–9`), `duplicate_of` + MinHash (`near_dup_mask`) + cross-lingual BN/Banglish/EN alias collapse inside 6h windows, TF-IDF keyword extraction, ambiguity/negation exclusion. |
| **Role 4 (Impact & Crew)** | `roles/impact.py` | Clipped domain-scaled multi-criteria impact scoring (`pop`, `pipe_km`, `critical_sites`, `apparent_loss`, `SLA`, `reports`) + recurring-shift `CREW-N1` capacity computation against `cases` & `meta.as_of`. |
| **Fusion Engine** | `app/fusion.py` | Pure `fuse()` policy combining role scores with fixed weight denominator, coverage discounting, Scenario A billing short-circuit, Scenario B conflict policy, Scenario C `rank_snapshots` freeze & timestamps, greedy crew slot allocator, and bilingual `alert_bn`. |
| **Case Workflow** | `app/cases.py` | Human-owned case creation (`409` duplicate active-case protection), transition state machine (`assign -> ack -> act -> escalate -> close/resolve`), owner preservation (`Scenario E`), `CREW-N1` slot release & re-ranking, `case_audit` & `work_order_audit` trails, full JSON export. |
| **Safe Wording Guard** | `app/safe_language.py` | Bilingual EN+BN guardrail banning punitive/autonomous phrases (`theft`, `illegal use`, `close valve`, `চুরি প্রমাণ`, etc.), enforcing uncertainty hedging, and sanitizing `illegal_connection_review` labels. Runtime `ensure_safe_text()` substitutes safe fallback rather than raising HTTP 500. |
| **Resilience & Health** | `app/resilience.py` | Component fault state evaluation, DB fault fallback serving last-good cached queue snapshot (`stale_snapshot=True`, `snapshot_age_s`), and `/health` reporting. |
| **API & Server** | `app/api.py`, `app/__main__.py` | Single-worker FastAPI service exposing REST endpoints, Prometheus `/metrics`, PII-safe structured JSON logs, and `/` operator UI. |
| **Operator UI** | `app/ui/index.html` | Single-file offline-ready HTML/CSS/JS control-room console (**Dhaka NRW Desk**) with neutral Dark/Light mode toggle, EN/বাংলা toggle, scannable ranked queue + inspector brief + case workflow + audit trail + Ambiguous/Rejects/Cases tabs + bottom Demo Scenarios & Fault Simulation dock. |
| **Load & Acceptance** | `tests/test_scenarios.py`, `loadtest.py`, `scripts/schema_validate.py` | Automated acceptance suite covering Scenarios A–E, 6 ingest rejects, leak guard, safe wording, fault injection, holdout validation; concurrent async-style load tester (`2,000` reqs @ `c=30`); secret scanner & submission validator. |
| **Deploy & Docs** | `Dockerfile`, `compose.yaml`, `.dockerignore`, `requirements.txt`, `README.md`, `docs/*`, `TRACKING.md` | Python 3.14-slim reproducible container with separate `/app/var` volume for writable SQLite WAL DB, plus all PS §13 documentation. |

---

## 3. Data Pipeline, Extension & Quirk Handling

### 3.1 Official Inputs (`data/Data_Pack/`)
* **`samples/` (11 files):** `dma_master.csv` (8 Dhaka DMAs across Mirpur, Dhanmondi, Gulshan/Mohammadpur, Jatrabari, Uttara, Johnson Rd, Motijheel), `dma_metrics.csv` (17 starter rows: 4 days for `GUL-014`, `DHN-003`, `MDP-007`; 1 day for the other 5 DMAs), `citizen_reports.csv` (5 rows), `work_orders.csv`, `pressure_events.csv` (3 sensored DMAs), `critical_sites.csv` (hospitals, clinics, schools), `crews.csv`, `landmark_gazetteer.csv`, `dma_boundaries.geojson` (2/8 polygons), `invalid_ingest.csv` (6 deliberately malformed rows), and `holdout_injection.csv` (2 offline test rows).
* **`scenarios/` (A–E):** `scenario_a_billing_spike`, `scenario_b_report_flood`, `scenario_c_stale_pressure`, `scenario_d_combined_stress`, `scenario_e_case_closure`.
* **`schemas/` (10 JSON Schemas):** Strict Draft 2020-12 schema validation for entities and scenario payloads.

### 3.2 Pre-Event Synthetic Baseline (`app/extend_history.py`)
* **Why:** Starter telemetry has only 1–4 days per DMA, including leak onset on `2025-11-28..12-01` in `GUL-014` and `MDP-007`. Computing baseline medians/MADs on starter rows alone would absorb active leaks into "normal" behavior.
* **How:** `extend_pre_event_history()` generates **27 pre-event days** (`2025-11-01T00:00:00Z` to `2025-11-27T00:00:00Z`) × `8` DMAs = **216 rows**, deterministically seeded (`SEED = 42` + DMA index).
  * Anchored on each DMA's earliest starter observation (`inflow_kl`, `metered_consumption_kl`, `night_flow_kl_h`) with clean `2–6%` apparent loss, mild `±3%` weekly sinusoidal curve, and Gaussian jitter (`σ = 3.5%` night flow, `3.0%` inflow) strictly clamped so `night_flow_kl_h < 0.92 * (inflow_kl / 24.0)`.
  * Explicitly marked `is_synthetic = 1`, `source = 'extended_baseline'`. Starter and scenario rows stay untouched (`is_synthetic = 0`) and clearly badged in both `/dma/{dma_id}` and UI Technical Detail.

### 3.3 Data Quirks Explicitly Resolved in `app/ingest.py`
1. **Pipe-separated CSV quality flags (`"stale|estimated"`):** Split on `|` into JSON arrays validated against `VALID_QUALITY_FLAGS`.
2. **Literal `"null"` strings (`work_orders.csv` `WO-9100`, `WO-9155`):** Normalized via `_clean_null()` to SQL `NULL`.
3. **Invalid rows quarantine (`invalid_ingest.csv`):** All **6 rows** (negative consumption `-50.0`, invalid timestamp `"not-a-timestamp"`, unknown DMA `"DMA-XXX-999"`, invalid flag `"unknown_flag"`, non-numeric `"abc"`, missing `dma_id`) fail schema/referential checks row-by-row, never crash the ingest batch, and log cleanly to `ingest_rejections`.
4. **Negative apparent loss is valid (Scenario A):** Only negative `metered_consumption_kl`, `inflow_kl`, or `night_flow_kl_h` is rejected; `inflow_kl - metered_consumption_kl < 0` is kept as a critical billing-artifact signal.
5. **Untrusted `language` tag & mixed BN/EN/Banglish text:** `detect_script_lang()` inspects Unicode blocks; `normalize_report_text()` applies Bengali digit folding (`০–৯ → 0–9`) + `light_canon` so `"ধানমন্ডি ২৭"` matches `"Dhanmondi 27"` in `landmark_aliases`.
6. **Ambiguity & Negation Guards:**
   * Generic landmark tokens (`"Mirpur"` without `10`/`12`/`Pallabi`) or missing location stay unassigned (`dma_id = NULL`, `ambiguity_flag = 1`, `review_required = 1`) and route to `/reports/unassigned` rather than guessing between `DMA-MDP-007` and `DMA-MDP-019`.
   * Semantic negation (`RPT-B-0006`: `"জলাবদ্ধতা না পানি নেই"`) is flagged `semantic_ambiguous = 1`, excluded from automated burst cluster inflation, and surfaced in `/reports/unassigned`.
7. **2/8 GeoJSON Geometry Guard:** `has_geometry` is stored as metadata (`DMA-GUL-014`, `DMA-MDP-007`) without ever filtering out the remaining 6 DMAs from `/queue`.

---

## 4. Database Schema (`app/db.py` — 20 SQLite WAL Tables)

Configured with `PRAGMA journal_mode=WAL`, `PRAGMA busy_timeout=5000`, `check_same_thread=False`, and `UNIQUE` constraints enabling idempotent `--reset` (`<2s`) and composable scenario replays:
* **Core Telemetry & Config:** `meta`, `dmas`, `observations`, `dma_flags`, `pressure_events`, `pressure_status`, `reports`, `work_orders`, `work_order_audit`, `crews`, `landmark_aliases`, `critical_sites`.
* **Decision, Workflow & Governance:** `cases`, `case_audit`, `ingest_rejections`, `role_outputs`, `fusion_decisions`, `rank_snapshots`.
* **Partial Index Guard:** `uniq_open_case_per_dma` (`UNIQUE INDEX ON cases(dma_id) WHERE status NOT IN ('closed', 'resolved')`) guarantees race-safe duplicate-case prevention (`HTTP 409`).
* **Strict Offline Validation Isolation:** `offline_labels`, `offline_holdout`.

---

## 5. Multi-Role Intelligence & Fusion Math

### 5.1 Four Distinct CPU Roles (`roles/`)
| Role | Weight | Inputs Read | Scoring & Decision Logic |
|---|---:|---|---|
| **`temporal`** (`roles/temporal.py`) | `0.38` | `observations` (`extended_baseline` vs starter/scenario rows `<= as_of`) | Computes baseline median & MAD (`min_mad = max(0.02·med, 0.3)`), robust `z = 0.6745*(x - med)/mad` capped `±8`, and one-sided CUSUM (`cusum = max(0, cusum + z - 0.5)`). Short-circuits on `billing_batch` or `apparent_loss < -10 kL` (`pattern = "billing_artifact"`). Detects co-occurring heat/demand surges (`inflow` & `metered` up `>= 4%` while `night_flow` flat `<= 2.5%`). Score: `0.50*sig_nf + 0.30*sig_loss + 0.20*sig_cusum`. |
| **`hydraulic`** (`roles/hydraulic.py`) | `0.17` | `pressure_events`, `pressure_status`, open `work_orders` | Combines latest severity (`low=0.25, med=0.55, high=0.88`) and kPa drop (`(160 - kPa)/40`) with oldest open WO age & remaining SLA (`0.65*p_score + 0.35*wo_score`). Checks corroboration vs contradiction against `temporal_z_nf`. Returns `available=False` when DMA lacks pressure telemetry (`5/8` DMAs). |
| **`reports`** (`roles/reports.py`) | `0.22` | `reports` (`dma_id = X`, `ts <= as_of`, `24h` window) | Excludes `duplicate_of` and `semantic_ambiguous=1`; clusters remaining reports inside 6h windows using both wave-2 MinHash (`src/guard.py::near_dup_mask`, `thr=0.65, k=4`) and cross-lingual BN/EN intent axes (`low_pressure`, `no_water`). Extracts top TF-IDF terms. Scores burst rate (`0.60*(uniq/4) + 0.40*(burst_z/5)`). |
| **`impact`** (`roles/impact.py`) | `0.23` | `dmas`, `critical_sites`, open `work_orders`, `crews`, `cases` | Clipped domain scaling (`f_pop`, `f_pipe`, `f_sites` weighted `hospital=1.0/clinic=0.75/school=0.55`, `f_loss` zeroed if billing artifact, `f_sla`, `f_rep`). `get_crew_capacity_snapshot()` checks recurring UTC shift windows (`_shift_active_at`) against `meta.as_of` and active open cases to compute exact `CREW-N1` `slots_free`. |

### 5.2 Dedicated Fusion Policy (`app/fusion.py::fuse()`)
1. **Fixed Denominator & Gap Honesty:** `priority_score = sum(w_i * s_i) / 1.00`. Missing or faulted roles contribute `0.0`, are recorded in `gaps`, discount base confidence by `(n_available / 4)^0.5`, and trigger `review_required = True`.
2. **Billing Artifact Short-Circuit (Scenario A):** `temporal.pattern == "billing_artifact"` caps `priority_score <= 0.18`, sets `confidence = 0.15`, `review_required = True`, `next_step = "NRW analyst review — confirm billing batch (no field dispatch)"`.
3. **Cross-Signal Conflict Policy (Scenario B):** When citizen complaints surge (`reports.score >= 0.55`) while SCADA remains flat (`temporal.score < 0.30`), `confidence *= 0.50`, `review_required = True`, `conflict = True`, switching action to `"Verification-first — acoustic survey / field check (SCADA flat)"`.
4. **Per-DMA Freshness Gate (Scenario C):** Evaluates `pressure_status` strictly per DMA (never contaminating live DMAs like `DMA-DHN-003`):
   * `stale` → `conf = min(conf * 0.60, 0.55)`, `rank_frozen = True`, `review_required = True`.
   * `offline` → `conf = min(conf * 0.30, 0.35)`, `rank_frozen = True`, `review_required = True`, `next_step` forced to manual telemetry verification.
   * Freezes affected DMA ranks via pre-C `rank_snapshots`, keeping `obs_ts` unchanged while exposing `feed_age_minutes`, `obs_age_minutes`, and `flag_ts` separately.
5. **Greedy Crew Capacity Allocation:** Allocates `CREW-N1` free shift slots top-down over ranked non-artifact unassigned DMAs; excess items receive `capacity.blocked = True` and alternative `"queued — no crew capacity this shift"`.
6. **Bilingual Operator Alerts (`alert_bn`):** Generated deterministically from stored metrics, baseline ratios, report counts, and feed status, and guarded by `ensure_safe_text()`.

---

## 6. API Surface, Case Workflow & UI Architecture

### 6.1 FastAPI Backend (`app/api.py`)
* `GET /` — Serves `app/ui/index.html` dynamically from disk.
* `GET /health` — Reports overall status (`ok`/`degraded`), `db_writable`, per-role states, `degraded_dma_count`, active `faults`, `as_of`, `scenario`, `policy_version`.
* `GET /metrics` — Prometheus exposition (`text/plain; version=0.0.4`) with `http_requests_total`, `http_errors_total`, `http_request_duration_ms` histogram (`5..500ms` + `+Inf`), `ingest_ok_total`, `ingest_rejected_total`, `role_failure_total`, `fusion_conflict_total`, `case_transition_total`, and `degraded_dma_count`.
* `GET /queue?limit=20` — Zero-lock serve from `_QUEUE_CACHE`; under simulated `db=down`, returns `HTTP 200` with `stale_snapshot=True`, `snapshot_age_s`, and `degraded_reason`.
* `GET /crews` — Crew capacity snapshot evaluated at `meta.as_of`.
* `GET /dma/{dma_id}` — Full zone packet: `dma`, `decision`, latest `observations` (`OBS_PUBLIC_COLS`, marked `is_synthetic`), `dma_flags`, `pressure_status`, `pressure_events`, `critical_sites`, `work_orders` (sanitized labels), `reports`, and `role_outputs`.
* `GET /reports/unassigned`, `GET /ingest/rejections` — Inspection endpoints for ambiguous/negated citizen reports and quarantined invalid CSV rows.
* `GET /cases`, `POST /cases`, `POST /cases/{case_id}/transition`, `GET /cases/{case_id}/audit`, `GET /audit/export` — Human case workflow (`open -> assigned -> acknowledged -> in_progress -> escalated -> closed/resolved`) enforcing crew slot checks, `409` open-case deduplication, `503` mutation guard when `db=down`, and full audit JSON export.
* `POST /admin/replay`, `POST /admin/fault` — Live Scenario `A–E`/`reset` replay and per-component fault injection (`temporal`, `hydraulic`, `reports`, `impact`, `model`, `db`).

### 6.2 Operator UI (`app/ui/index.html`) — Design & Evolution
After iterating on layout density and visual contrast, the final **Dhaka NRW Desk** UI uses a clutter-free two-column split:
* **Theme & Language Controls:** True-neutral carbon Dark Mode (`#0c0c0e`/`#141417`, persisted in `localStorage`) with instant **Dark | Light** toggle and **EN | বাংলা** alert switcher, plus role selector (`Control Room Coordinator`, `Crew / Leak Lead`, `NRW Analyst`).
* **Left Pane (`Prioritized Investigation Queue`):** Dedicated tabs (`Queue`, `Needs review`, `Ambiguous`, `Rejects`, `Cases`), search/zone filters, scannable rows displaying Rank + HIGH/MED/LOW stripe, pattern summary, 4-signal stacked contribution meter, Confidence/Review + Freshness + Case status.
* **Right Pane (PS §8 Investigation Brief):** Fixed visual hierarchy with one teal-bordered focal **Pattern + Safe Next Step** callout, conditional amber/blue/red **Caveats & Disagreements** notices, deduplicated plain-language **Evidence + Critical Sites & Apparent Loss**, **Why This Rank** percentage breakdown, inline-action **Case Ownership & Audit Trail** (highlighting the next logical workflow step above the fold), and collapsed-by-default **Technical Detail** appendix.
* **Fixed Bottom Demo Dock:** Separates judge replay (`Reset`, `A–E`) and live fault simulation (`Reports`, `Hydraulic`, `Model`, `DB`) plus modal raw viewers (`/health`, `/metrics`, `/audit/export`) from operational operator controls.

---

## 7. Verification, Load Test & Deliverable Compliance (`PS §§11–16`)

### 7.1 Automated Verification Results
1. **Scenario, Resilience & Guardrail Suite (`C:\Python314\python.exe tests\test_scenarios.py`):**
   * Verifies `2/8` GeoJSON geometry preservation, baseline ranking, `6/6` `invalid_ingest.csv` rejections, `ground_truth_tag`/`offline_holdout` leak isolation, Scenarios `A`, `B`, composable `B+C`, `D`, `C -> E` owner preservation & slot release, `assert_safe_text()` on all EN/BN texts, `/admin/fault` degradation (`reports`, `model`, `db`), and full case lifecycle + audit export + holdout self-test.
2. **Toolkit Verification (`C:\Python314\python.exe tests\test_finals_toolkit.py`):**
   * Verifies Wave-2 `src/` and `scripts/` utilities including multi-key RPM bucket isolation and secret scanner.
3. **Concurrent Load Test (`C:\Python314\python.exe loadtest.py --self-host --n 2000 --concurrency 30`):**
   * **`GET /queue?limit=20` (`2,000` reqs @ `c=30`):** `403.8 req/s`, avg `72.11 ms`, `p50 = 53.25 ms`, `p95 = 190.45 ms`, `p99 = 281.41 ms`, `0.0000%` error rate (`2,000 × HTTP 200`).
   * **`GET /health` (`300` reqs @ `c=15`):** `626.2 req/s`, `p50 = 21.68 ms`, `p99 = 48.13 ms`, `0.0000%` error rate (`300 × HTTP 200`).
   * Evidence saved to `outputs/loadtest_report.json`, `docs/load_test_report.md`, and `docs/assets/loadtest_latency.png`.

### 7.2 PS §13 Deliverables Mapping (10/10)
1. **Working end-to-end application:** `app/`, `roles/`, `src/guard.py`, `src/text_views.py` (`python -m app`).
2. **Setup & deployment instructions:** `README.md`, `requirements.txt`, `Dockerfile`, `compose.yaml`, `.dockerignore`.
3. **Architecture diagram:** `docs/architecture.md`.
4. **Evidence for `>=3` intelligence roles & validation:** `docs/roles_evidence.md` (includes Leave-One-Role-Out rank/score delta table proving all 4 roles affect rank/score) + `tests/test_scenarios.py`.
5. **Operator UI (queue, cases, explanations):** `app/ui/index.html` (`GET /`).
6. **Data note & responsible-design note:** `docs/data_note.md`, `docs/responsible_design.md`.
7. **Observability evidence:** `GET /health`, `GET /metrics` (Prometheus), JSON structured event logs (PII-redacted).
8. **Resilience demonstration:** `POST /admin/fault` + `invalid_ingest.csv` quarantine + DB cached snapshot fallback.
9. **Load-test method and results:** `loadtest.py`, `outputs/loadtest_report.json`, `docs/load_test_report.md`, `docs/assets/loadtest_latency.png`.
10. **Live demonstration ready:** Local server live on `http://127.0.0.1:8000/` with deterministic Scenario `A–E` + `Reset` controls (`B`, `C`, `E` + faults one click away).
