# Bundle 3: Complete Documentation, Agents Rules & Load Test Evidence (Post-Wave-3)

## AGENTS.md

``markdown
# AGENTS.md — NSUCEC NeuraHack 2026 Final Competition (`Team RED_APPLE`)

This file orients any AI coding assistant / agent working in `C:\Users\Asus\Desktop\Neurahack NSU HACKATHON\finals\` for the **NeuraHack 2026 Final Round (4 December 2026, `09:30–16:30` BST)**.

---

## 1. Mission, Deliverable Pivot & Team Context
* **Event:** NSUCEC NeuraHack 2026 — **Final Round (7-hour in-person AI Hackathon, NSU Campus)** on **4 December 2026** (`09:30–16:30` BST, zero post-close grace · `17:00` Top 10 · `17:30–19:30` Presentations · `20:00+` Top 5 & Awards).
* **Actual Finals Challenge (Locked at Intake):** **Water Loss & Leak Prioritization Command Platform** — **CPU-only deployed software system** (NOT a Kaggle prediction `.csv` or GPU notebook competition).
* **Authoritative State & Spec Docs:**
  * [docs/AUDIT_AND_STATE.md](docs/AUDIT_AND_STATE.md) — Live readiness audit, `Data_Pack` trap register, module checklist, and gate status.
  * [docs/problem_statement.md](docs/problem_statement.md) — Verbatim Problem Statement & 100-pt Evaluation Rubric (`25` Intelligence/Fusion, `20` App/Case Workflow, `15` Ingest/Scenarios, `15` Resilience/Safe Behavior, `15` Deploy/Observability/Load Test, `10` Docs).
  * [HackathonInfo/Qwen4MAX_Verdicts/finals_pivot_assessment.md](HackathonInfo/Qwen4MAX_Verdicts/finals_pivot_assessment.md) — Pivot analysis & architecture blueprint.
* **Team:** `RED_APPLE` on private repo `https://github.com/ALPHAMAN-0/NSU_NURO_Final` (branch `one`).

---

## 2. Active Workspace Architecture (`finals/`)
* `app/` — FastAPI + SQLite WAL application:
  * `app/safe_language.py` — Banned-phrase & hedge linter (`assert_safe_text`, `sanitize_work_order_type_label`).
  * *(Planned)* `app/db.py`, `app/ingest.py`, `app/extend_history.py`, `app/fusion.py`, `app/cases.py`, `app/resilience.py`, `app/api.py`, `app/ui/`.
* `roles/` — `>=3` distinct CPU-friendly intelligence roles (`temporal.py`, `hydraulic.py`, `reports.py`, `impact.py`).
* `data/Data_Pack/` — Unpacked official schemas, samples, `invalid_ingest.csv`, `holdout_injection.csv`, and scenarios A–E.
* `src/` & `scripts/` — Reusable Wave-2 utilities:
  * **Active / Reused:** `src/guard.py` (MinHash `near_dup_mask`, `groupify`, `FitGuard`), `src/text_views.py` (`light_canon`, `noise_score`, `_script_bucket`), `src/manifest.py`, `scripts/schema_validate.py` (`scan_secrets`), `scripts/governor.py` (`APP_GATES`), `scripts/tabular_baseline.py`, `scripts/metrics_zoo.py`, `scripts/make_plots.py`.
  * **Optional Only:** `scripts/nim_client.py`, `src/genclient.py` (non-blocking cached explanation polish only; never depend on network during live demo).
  * **Retired for Finals (Keep Only So `test_finals_toolkit.py` Passes):** `scripts/build_notebook.py`, `schema_validate.validate_submission`, `src/longctx.py`, `src/losses.py`, `scripts/data_factory_template.py`.
* `tests/`
  * `tests/test_scenarios.py` — Acceptance suite for Scenarios A–E, `invalid_ingest`, `ground_truth_tag` leak guard, and safe wording.
  * `tests/test_finals_toolkit.py` — Toolkit regression suite.

---

## 3. Verified Local Environment & Runtime
* **OS / Shell:** Windows PowerShell 5.1 (chain commands with `;`, never `&&`).
* **Primary Python:** `C:\Python314\python.exe` (Python 3.14) — has `fastapi==0.136.1`, `uvicorn==0.46.0`, `jinja2==3.1.6`, `pydantic==2.13.4`, `jsonschema==4.26.0`, `httpx==0.28.1`, `scikit-learn==1.8.0`, `numpy==2.4.4`, `python-dotenv==1.2.2`, `filelock==3.29.0`, `sqlite3` (all verified).
* **Python 3.12:** Installed at `C:\Users\Asus\AppData\Local\Programs\Python\Python312\python.exe` (missing web deps locally; used as target base image in `Dockerfile` / `requirements.txt`).
* **Docker:** **Not installed** on this laptop. Provide `Dockerfile` + `compose.yaml` + `Makefile` (verify on a Docker-capable machine if available) **and** a documented `python -m app` clean launch sequence (`PS §11` allows *"or an equivalent"*).
* **Secrets:** `NVIDIA_API_KEY` & `NVIDIA_API_KEY_2` live strictly in `finals/.env` (git-ignored; **never read, print, log, or hardcode `.env` keys**).

---

## 4. Non-Negotiable Finals Rules & Guardrails
1. **Live Judge Replay Readiness (Scenarios B & C):** Both **Scenario B** (duplicate report flood + flat SCADA → dedup, verification-first, lower hydraulic confidence, `review_required=True`) and **Scenario C** (stale/offline pressure feeds → retain last known readings + original observation timestamps, lower confidence per affected DMA, no high certainty) must work cleanly with a fast **reset-to-baseline** command/button.
2. **Strict `ground_truth_tag` Isolation:** Never feed `ground_truth_tag` or `holdout_injection.csv` into production feature matrices or ranking logic (offline validation only).
3. **Extended History Labeling:** Starter `dma_metrics.csv` (`1–4` days) must be extended (e.g., 28-day baseline per DMA) with starter rows unchanged and generated rows explicitly tagged and documented in `docs/data_note.md`.
4. **Safe Language & No Punitive Automation:** Enforce `app/safe_language.py` across all alerts, UI, and explanations (`suspected`, `needs verification`, `unusual pattern`). Never assert theft/fraud verdicts (`illegal_connection_review` is a review category only), auto-dispatch crews, adjust billing, or control physical valves.
5. **Ambiguity & Ingest Safety:** Reject and log all invalid rows (`invalid_ingest.csv` 6 error modes) without failing the batch; never guess ambiguous landmarks like `"Mirpur"` alone between `DMA-MDP-007` and `DMA-MDP-019` — flag for review.
6. **Software Clock Gates (`scripts/governor.py` `APP_GATES`):**
   * `10:45` `contract_freeze` → `12:30` `thin_slice` (if missed, simplify immediately: cut map polygons, learned ranker, NIM explanations) → `14:15` `scenarios_green` → `15:00` `code_freeze` → `15:30` `clean_deploy` + 90s B/C backup capture → `16:10` `upload_start` → `16:30` `submit`.
7. **Mandatory `TRACKING.md` Non-Skippable Checklist Gate:**
   * Always treat [TRACKING.md](TRACKING.md) (especially **§2 Critical Traps** and **§5 Non-Skippable PDF Compliance Matrix** covering PS §§13–16) as a hard gate. Never mark a phase or deliverable complete without verifying every applicable checkbox in `TRACKING.md`, updating its status immediately after any code/doc/test change, and ensuring zero unchecked PS §13/§14 items remain before `16:10` packaging.
``

## FINALS_TODO.md

``markdown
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
``

## README.md

``markdown
# Water Loss & Leak Prioritization Command Platform (`Team RED_APPLE`)

CPU-only intelligent decision-support platform for city water utility Non-Revenue Water (NRW) and leak prioritization (`NSUCEC NeuraHack 2026 Finals`).

---

## 1. Quick Start (Local Clean Run — Tested Primary Sequence)

Prerequisites: Python `3.12+` (verified on CPython `3.14` with CPU-only dependencies in [requirements.txt](requirements.txt)).

```powershell
# 1. Install pinned CPU dependencies (if using a fresh virtualenv)
pip install -r requirements.txt

# 2. Reset SQLite WAL database & load Data_Pack baseline + 27-day pre-event history (<2s)
python -m app.ingest --reset

# 3. Launch FastAPI backend + Operator UI (single worker for SQLite consistency)
python -m app
```

Open **`http://127.0.0.1:8000/`** in a browser.

### Docker / Compose Launch
```bash
docker compose up --build
```
*(See [Dockerfile](Dockerfile), [compose.yaml](compose.yaml), and [.dockerignore](.dockerignore); note `docker` is not installed on the local demo laptop so `python -m app` is the verified local equivalent per PS §11.)*

---

## 2. Reproducing & Replaying Scenarios (UI, API, or CLI)

Use the top bar buttons in the Operator UI (`http://127.0.0.1:8000/`), `POST /admin/replay`, or CLI:

```powershell
# Fast reset to clean baseline (<2s)
python -m app.ingest --reset

# Replay any scenario (composable: e.g. B then C, or C then E)
python -m app.ingest --replay B
python -m app.ingest --replay C
```

* **Scenario A (`billing_spike`):** `DMA-JTR-002` negative apparent loss (`-150 kL`) detected as `billing artifact`, confidence `0.15`, `review_required=true`, no crew dispatch.
* **Scenario B (`report_flood`):** `10` mixed BN/EN `DMA-DHN-003` burst reports (`4` explicit dups, `1` semantic negation `RPT-B-0006` routed to Ambiguous tray, `4–5` unique clusters) + flat SCADA → **verification-first**, reduced confidence, `review_required=true`.
* **Scenario C (`stale_pressure`):** `DMA-GUL-014` (`stale`, `208m` old), `DMA-MDP-007` (`offline`, `475m` old), `DMA-DHN-003` (`live`). Retains last known metrics & original `obs_ts`, freezes ranks via `rank_snapshots`, lowers confidence per affected DMA.
* **Scenario D (`combined_stress`):** `DMA-MDP-007` aggregates window across `2025-12-02` & `2025-12-03` to produce multi-cause evidence (`physical loss + heat demand surge`).
* **Scenario E (`case_closure`):** Closes `WO-8831` & `CASE-WO-8831` while preserving `owner_role=crew_lead_night`, records `case_audit` & `work_order_audit`, ingests `DMA-GUL-014` normalized metrics, frees `CREW-N1` slot (`1/2 -> 2/2`), and refreshes ranking without clearing Scenario C pressure staleness.

---

## 3. Observability, Testing & Load Test

* **Health & Metrics:** `GET /health` (per-component status + `as_of` + `policy_version`), `GET /metrics` (Prometheus latency histogram + `ingest_ok_total`, `ingest_rejected_total`, `role_failure_total`, `fusion_conflict_total`, `case_transition_total`, `degraded_dma_count`).
* **Acceptance Suite (Scenarios A–E, 6 Invalid Rejects, Leak Guard, Safe Wording, Fault Resilience, Holdout Self-Test):**
  ```powershell
  python tests/test_scenarios.py
  ```
* **Load Test (`2,000` requests @ `30` concurrency):**
  ```powershell
  python loadtest.py --self-host --n 2000 --concurrency 30
  ```
  Results & latency distribution plot are saved to [docs/load_test_report.md](docs/load_test_report.md) and `outputs/loadtest_report.json`.

---

## 4. Required Documentation Index
* [Architecture & Data Flow](docs/architecture.md)
* [Intelligence Roles & Validation Evidence](docs/roles_evidence.md)
* [Data Methodology & Assumptions Note](docs/data_note.md)
* [Responsible Design & Human Review Boundaries](docs/responsible_design.md)
* [Load Test Evidence](docs/load_test_report.md)
* [Master Tracking & PDF Compliance Checklist](TRACKING.md)
``

## docs/architecture.md

``markdown
# Architecture — Water Loss & Leak Prioritization Command Platform

> **Team RED_APPLE** · CPU-Only Decision-Support System (`policy_version = fusion-1.0`)

---

## 1. End-to-End Architecture Diagram

```text
  Data_Pack/ (schemas/, samples/, scenarios/ A–E)
         │
         ▼
  [app/ingest.py]  ──► Schema validate (jsonschema Draft 2020-12 + ISO date-time + DMA ref check)
         │             Quirk normalize (| flags, literal "null", BN digits ২৭→27, light_canon)
         │             Strip ground_truth_tag ──► offline_labels / offline_holdout (ISOLATED)
         │             Bad rows ──────────────────► ingest_rejections (row-level log, no batch crash)
         ▼
  [app/extend_history.py] ──► Pre-event 27d baseline (`2025-11-01..27`, SEED=42, is_synthetic=1)
         │
         ▼
  [SQLite WAL (app/db.py)] ──► `meta.as_of` scenario clock, `dmas`, `observations`, `dma_flags`,
         │                     `pressure_events`, `pressure_status`, `reports`, `work_orders`,
         │                     `crews`, `landmark_aliases`, `critical_sites`, `cases`, `case_audit`
         │
         ├───────────────────┬───────────────────┬───────────────────┐
         ▼                   ▼                   ▼                   ▼
  [roles/temporal]    [roles/hydraulic]   [roles/reports]     [roles/impact]
  • Pre-event median  • pressure_events   • BN/EN/Banglish    • Clipped domain factors
    & MAD (floor)       severity + kPa      canon + BN digits   (pop, pipe, sites, SLA)
  • Robust z (±8)     • Night-flow vs     • duplicate_of +    • Recurring shift check
  • CUSUM shift         pressure check      MinHash + axis      vs `meta.as_of`
  • Billing artifact  • Open WO age         dedup in 6h       • Greedy capacity alloc
  • Heat surge (D)    • Reads staleness   • "Mirpur"/না guard   (`CREW-N1`, max 2/shift)
         └───────────────────┴───────────────────┴───────────────────┘
                                       │
                                       ▼
                           [app/fusion.py (pure fuse)]
                           • Fixed weight denominator (gaps NOT renormalized away)
                           • Coverage penalty: conf *= (n_avail / 4)^0.5
                           • Conflict policy: reports↑ & SCADA flat → verification-first
                           • Scenario C gate: per-DMA stale/offline → rank_snapshots freeze
                             + separate feed_age_min, obs_age_min, flag_ts
                           • Safe-wording linter (app/safe_language.py)
                                       │
                                       ▼
                        [Materialized `fusion_decisions` + In-Memory Snapshot]
                                       │
         ┌─────────────────────────────┼─────────────────────────────┐
         ▼                             ▼                             ▼
  [FastAPI (app/api.py)]     [Operator UI (app/ui/)]       [Observability & Resilience]
  • GET /queue (read-only)   • Ranked queue + chips        • GET /health (per-component)
  • GET /dma/{id}            • Evidence & conflict view    • GET /metrics (Prometheus)
  • POST /cases (+audit)     • Ambiguity & Rejects tabs    • POST /admin/fault (db/role)
  • POST /admin/replay       • Scenario A–E + Reset        • Cached snapshot fallback
```

---

## 2. Key Design Decisions
1. **Materialized Queue (`fusion_decisions`):** Role computation runs on ingest, replay, case transitions, and fault toggles—not inside `GET /queue`. `GET /queue` performs a single fast indexed SQLite read (`~1–5 ms`), sustaining high concurrent dashboard/API load.
2. **Scenario Clock (`meta.as_of`):** All staleness (`applied_at - last_live_at`), observation age (`as_of - obs_ts`), report recency (`24h`), and crew shift windows (`16:00–02:00` UTC recurring) are evaluated strictly against `meta.as_of`, never `datetime.now()`.
3. **Zero Silent Gap Renormalization:** 5 of 8 DMAs lack `pressure_events`. `fusion.py` keeps the denominator fixed across all 4 roles, marks missing/faulted roles in `gaps`, and discounts confidence by `(n_available / 4)^0.5`.
4. **Offline Validation Isolation:** `ground_truth_tag` is stripped at ingest into `offline_labels`, and `holdout_injection.csv` lives in `offline_holdout`. Production serializers use explicit column allowlists (`OBS_PUBLIC_COLS`) and never `SELECT *`.
``

## docs/roles_evidence.md

``markdown
# Intelligence Roles & Validation Evidence (`PS §7 & §13`)

> **Team RED_APPLE** · Policy Version: `fusion-1.0` · **4 Distinct CPU-Friendly Roles + Dedicated Fusion Policy**

---

## 1. Intelligence Role Inventory (All Affect Rank & Evidence)

| Role | Module | Core Method (CPU-Only) | Weight | Key Signals & Guards |
|---|---|---|---:|---|
| **Temporal / NRW** | `roles/temporal.py` | Pre-event median + MAD (`min_mad = max(0.02·med, 0.3)`), robust z capped `±8`, CUSUM | `0.38` | Strictly baseline `source='extended_baseline'` (`11-01..27`); Scenario A `billing_batch`/negative apparent loss detector; Scenario D window-aggregated demand surge + leak onset |
| **Hydraulic / Stress** | `roles/hydraulic.py` | `pressure_events` severity + kPa drop + open work-order age & SLA urgency | `0.17` | Corroboration / contradiction vs night-flow; returns `available=False` for 5 DMAs lacking pressure sensors (`gaps` surfaced, never renormalized away) |
| **Citizen Reports NLP** | `roles/reports.py` | `light_canon` + BN digit folding (`২৭→27`) + MinHash (`near_dup_mask`) + BN/EN axis collapse in 6h + TF-IDF keywords | `0.22` | Ignores unreliable `language` column; excludes `"জলাবদ্ধতা না পানি নেই"` semantic negation; flags `"Mirpur"` alone / missing coords to review tray |
| **Impact & Capacity** | `roles/impact.py` | Clipped domain-scaled multi-criteria score + recurring-shift greedy crew allocator | `0.23` | Population, pipe km, weighted critical sites (`hospital`/`clinic`/`school`), est. NRW loss, SLA; evaluates `CREW-N1` (`max_jobs_per_shift=2`, `16:00–02:00` UTC) vs `meta.as_of` & `cases.assigned_crew_id` |

---

## 2. Fusion Policy Layer (`app/fusion.py`)
1. **Fixed Denominator (No Gap Inflation):** `priority_score = sum(w_i * s_i) / sum(ROLE_WEIGHTS.values())`. Missing/down roles contribute `0`, appear in `gaps`, and discount confidence by `(n_available / 4)^0.5`.
2. **Billing Artifact Gate (Scenario A):** `billing_batch` or `apparent_loss < -10 kL` → `billing artifact (needs verification)`, `confidence = 0.15`, `review_required = True`, no field dispatch.
3. **Cross-Signal Conflict (Scenario B):** `reports.score >= 0.55` while `temporal.score < 0.30` → `confidence *= 0.50`, `review_required = True`, `Verification-first — acoustic survey / field check (SCADA flat)`.
4. **Per-DMA Freshness Gate (Scenario C):** Uses `pressure_status` per DMA (never broadcasts global flag to live `DMA-DHN-003`):
   * `stale` → `conf = min(conf * 0.60, 0.55)`, `rank_frozen = True`, `review_required = True`.
   * `offline` → `conf = min(conf * 0.30, 0.35)`, `rank_frozen = True`, `review_required = True`.
   * Separate timestamps tracked: `obs_ts` (retained unchanged), `last_live_at`, `flag_ts` (`feed_age_minutes` vs `obs_age_minutes`).

---

## 3. Observed Validation & Offline Holdout Self-Test (`tests/test_scenarios.py`)

* **Automated Acceptance Suite (`python tests/test_scenarios.py`):**
  * **Baseline + 2/8 Geometry Guard:** All `8` DMAs ranked (`as_of = 2025-12-01T16:14:00Z`), `CREW-N1` `slots_free = 1` (1 held by seeded `CASE-WO-8831`), `6/6` `invalid_ingest.csv` rows rejected & logged.
  * **Scenario A:** `DMA-JTR-002` negative apparent loss (`-150 kL`) accepted by ingest and flagged `billing artifact (needs verification)` (`confidence = 0.15`, `review_required = True`).
  * **Scenario B:** `DMA-DHN-003` burst `raw = 10`, `explicit_dups = 4`, `ambiguous = 1` (`RPT-B-0006` routed to unassigned/review tray), `unique = 4`, conflict triggers verification-first (`confidence <= 0.45`, `review_required = True`).
  * **Scenario C (Composable `B+C` & Idempotent):** `DMA-GUL-014` (`stale`, `feed_age_minutes = 208.0`, `obs_ts = 2025-12-01T00:00:00Z`, `rank_frozen = True`), `DMA-MDP-007` (`offline`, `feed_age_minutes = 475.0`, `rank_frozen = True`), `DMA-DHN-003` stays `live` (`rank_frozen = False`).
  * **Scenario D:** `DMA-MDP-007` emits multi-cause pattern (`suspected physical loss + heat demand surge`) citing both `2025-12-02` and `2025-12-03`.
  * **Scenario E (`C -> E`):** `WO-8831` & `CASE-WO-8831` closed preserving `owner_role = crew_lead_night` in `case_audit` & `work_order_audit`, `DMA-GUL-014` score drops after normalized metric (`18.9 kL/h`), `CREW-N1` slot freed (`0 -> 1`), and `DMA-GUL-014` retains `stale` pressure status.
  * **Fault Resilience:** `reports=down` surfaces `gaps=["reports"]`; `model=down` serves deterministic degraded fallback (`HTTP 200`, `review_required=True`); `db=down` serves cached snapshot (`HTTP 200`, `stale_snapshot=True`).
* **Offline Holdout Self-Test (`offline_holdout`, strictly isolated from production):**
  * `DMA-BRD-005` (`night_flow_kl_h = 14.2` vs `27d` pre-event baseline `~8.5`, tagged `physical_leak_onset`) triggers robust `z >= 4.0`.
  * `DMA-UTT-011` (`11.1` vs `~11.2`, tagged `ok` negative control) remains normal (`|z| < 2.0`).

---

## 4. Leave-One-Role-Out Rank & Score Delta Proof (Scenario B)
Measured directly by faulting each role (`POST /admin/fault`) on Scenario B:

| Faulted Role | `DMA-MDP-007` (`Rank / ΔScore`) | `DMA-GUL-014` (`Rank / ΔScore`) | `DMA-DHN-003` (`Rank / ΔScore`) | `DMA-JTR-002` (`Rank / ΔScore`) | Rank Changed? |
|---|---|---|---|---|---|
| `temporal` down | `#1 -> #3 (-0.431)` | `#2 -> #2 (-0.357)` | `#3 -> #1 (-0.010)` | `#4 -> #4 (-0.006)` | **Yes** (`MDP` / `DHN` swap) |
| `hydraulic` down | `#1 -> #1 (-0.122)` | `#2 -> #2 (-0.107)` | `#3 -> #3 (-0.031)` | `#4 -> #4 (0.000)` | Score shifts on all 3 sensored DMAs |
| `reports` down | `#1 -> #1 (0.000)` | `#2 -> #2 (-0.046)` | `#3 -> #4 (-0.213)` | `#4 -> #3 (0.000)` | **Yes** (`DHN` / `JTR` swap) |
| `impact` down | `#1 -> #1 (-0.147)` | `#2 -> #2 (-0.156)` | `#3 -> #3 (-0.087)` | `#4 -> #8 (-0.118)` | **Yes** (`JTR` `#4 -> #8`) |
``

## docs/data_note.md

``markdown
# Data Methodology & Assumptions Note

> **Dataset:** `Data_Pack/` (Synthetic Dhaka-inspired WASA Utility Dataset)  
> **Tracker:** [../TRACKING.md](../TRACKING.md)

---

## 1. Starter Data Limitations & Why Extension Was Required
* `samples/dma_metrics.csv` provides only **4 daily observations** (`2025-11-28` to `2025-12-01`) for 3 DMAs (`DMA-GUL-014`, `DMA-DHN-003`, `DMA-MDP-007`) and **1 daily observation** (`2025-12-01`) for the remaining 5 DMAs (`DMA-JTR-002`, `DMA-UTT-011`, `DMA-BRD-005`, `DMA-MOT-012`, `DMA-MDP-019`).
* `samples/dma_boundaries.geojson` contains polygons for only **2 of 8** DMAs (`DMA-GUL-014`, `DMA-MDP-007`). Our queue treats polygon geometry strictly as an optional `has_geometry` badge and never filters out the remaining 6 DMAs.

---

## 2. Pre-Event Baseline Extension (`app/extend_history.py`)
* **Window:** `2025-11-01T00:00:00Z` to `2025-11-27T00:00:00Z` (**27 pre-event days × 8 DMAs = 216 rows**), placed **strictly before** starter dates so starter leak-onset days (`11-28..12-01` in `GUL-014` and `MDP-007`) never contaminate baseline medians or MADs.
* **Reproducibility & Labeling:** Deterministic `SEED = 42` (`meta.baseline_seed`), `source = 'extended_baseline'`, `is_synthetic = 1`. Every starter and scenario row remains completely untouched (`is_synthetic = 0`) and is explicitly distinguishable in `/dma/{id}` and the UI.
* **Assumptions:**
  * Anchored on each DMA's earliest starter observation (`inflow_kl`, `metered_consumption_kl`, `night_flow_kl_h`) with positive baseline apparent loss (`2–6%` of inflow).
  * Synthetic weekly sinusoid (`±3%`, assumed rather than observed seasonality) plus DMA-scaled Gaussian jitter (`σ = 3.5%` night flow, `3.0%` inflow), clamped so `night_flow_kl_h < inflow_kl / 24.0` in every row per `Data_Pack/README.md`.
  * **Recurring Crew Shift Assumption:** `crews.csv` lists shift bounds dated `2025-12-01T16:00:00Z .. 2025-12-02T02:00:00Z`. Because `meta.as_of` advances to `2025-12-02` / `12-03` during Scenario A/D/E replays, shift windows are evaluated as recurring daily UTC time-of-day windows anchored to `as_of`.

---

## 3. Data Quirks & False Positives Handled in Ingest & Roles
1. **Pipe-Separated Quality Flags:** CSV strings like `"stale|estimated"` are split on `|` and validated against the schema enum before storage.
2. **Literal `"null"` Strings:** `work_orders.csv` encodes missing `assignee_role` as literal `"null"` (`WO-9100`, `WO-9155`); normalized to `NULL`/`None`.
3. **Unreliable `language` Column & Mixed Scripts:** Reports labeled `en` contain Romanized Banglish (`"Mirpur 10 e shower e pani kom"`). `roles/reports.py` ignores `language` and normalizes via `light_canon` + Bengali digit folding (`০–৯ → 0–9`) so `ধানমন্ডি ২৭` matches `Dhanmondi 27`.
4. **Incomplete `duplicate_of` & Cross-Lingual Bursts:** Combines explicit `duplicate_of`, MinHash (`src/guard.py::near_dup_mask`), and BN/EN pressure/no-water alias collapse inside `(dma, 6h)`.
5. **Ambiguous Location & Negation Guards:** `"Mirpur"` without `10`/`12`/`Pallabi` is never guessed between `DMA-MDP-007` and `DMA-MDP-019`. Semantic negation (`RPT-B-0006`: `"জলাবদ্ধতা না পানি নেই"`) is flagged `semantic_ambiguous=1`, excluded from burst inflation, and routed to `/reports/unassigned`.
6. **False Positives Documented:**
   * **Scenario A (`billing_batch`):** `metered_consumption_kl` spikes while `inflow_kl` stays flat (`apparent_loss < 0`). Treated as a valid observation signaling a billing artifact (`confidence = 0.15`, NRW analyst review, no field dispatch).
   * **Scenario D (Heat Demand Surge):** `metered_consumption_kl` and `inflow_kl` rise together (`>=4%`) while `night_flow_kl_h` stays flat (`<=2.5%`). Distinguished from physical loss and reported alongside co-occurring leak onset across the scenario window.
7. **Invalid Ingest Quarantine:** `invalid_ingest.csv` (negative consumption `-50.0`, invalid timestamp, unknown `DMA-XXX-999`, invalid flag `unknown_flag`, non-numeric `abc`, empty `dma_id`) is rejected row-by-row into `ingest_rejections` without interrupting valid rows.
8. **Strict Offline Label Isolation:** `ground_truth_tag` (across `dma_metrics.csv` and scenario overlays) is stripped at ingest into `offline_labels`, and `holdout_injection.csv` is loaded only into `offline_holdout`. Neither table is ever read by production roles, fusion, or API endpoints.

---

## 4. Known Limitations
* Baseline seasonality (`±3%`) and 27-day variance are synthetic approximations until real multi-week utility telemetry is connected.
* Cross-lingual clustering uses curated BN/Banglish/EN water-loss & low-pressure alias axes plus MinHash rather than live multilingual neural embeddings (deliberately avoided for CPU latency and offline resilience).
* `pressure_events.csv` covers 3 of 8 DMAs; the remaining 5 DMAs operate with `hydraulic` marked unavailable in `gaps` and appropriately discounted confidence.
``

## docs/responsible_design.md

``markdown
# Responsible Design & Human-in-the-Loop Guardrails

> **Enforced programmatically in [../app/safe_language.py](../app/safe_language.py) and [../app/fusion.py](../app/fusion.py)**

---

## 1. Hard Operational Boundaries (PS §§3, 15)
The platform is an **advisory decision-support tool**, never an autonomous enforcement engine:
* **No Theft / Fraud Verdicts:** Prohibited phrases (`theft`, `stolen`, `fraud proven`, `guilty`, `illegal use`, `stealing water`) are blocked by `app/safe_language.py::assert_safe_text()` and tested on every queue output. `work_orders.type = "illegal_connection_review"` is surfaced explicitly as *"Unaccounted connection review (needs verification — not a finding)"*.
* **No Punitive / Autonomous Physical or Billing Actions:** The system never adjusts customer billing, suspends service, controls physical valves, or auto-dispatches field crews.
* **Mandatory Uncertainty Hedging:** Every recommendation requires hedged operational language (`suspected`, `needs verification`, `unusual pattern`, `review`) and names the human owner (`control_room_coordinator`, `crew_lead_night`, `nrw_analyst`).

---

## 2. Uncertainty, Staleness & Conflict Honesty
* **Stale & Offline Feeds (Scenario C):** When `pressure_status` is `stale` or `offline`, `app/fusion.py` retains the last known metric readings **with their original observation timestamps (`obs_ts`)**, tracks overlay `flag_ts` and sensor `last_live_at` separately (`feed_age_minutes` vs `obs_age_minutes`), caps confidence (`<= 0.55` stale, `<= 0.35` offline), sets `rank_frozen = True` against pre-C `rank_snapshots`, and sets `review_required = True`. It **never** broadcasts `global_ingest_status = "degraded"` onto live DMAs (`DMA-DHN-003` stays live).
* **Conflicting Signals (Scenario B):** When citizen reports spike while SCADA night flow and inflow remain flat, confidence is halved (`×0.50`), `review_required = True`, and the recommended action switches to **verification-first** (*"Verification-first — acoustic survey / field check (SCADA flat)"*).
* **Missing Role Signals & Faults:** Missing `hydraulic` sensors or faulted roles reduce confidence by `(n_available / 4)^0.5`, list the missing role explicitly in `gaps`, and flag `review_required = True` rather than renormalizing weights to simulate full certainty.
* **DB Degradation:** When SQLite is unavailable, `/queue` serves the last-good in-memory snapshot explicitly marked `stale_snapshot = True` with `snapshot_age_s`.

---

## 3. Privacy & Security Hygiene
* **Synthetic Data Only:** All DMA IDs, landmarks, work orders, and reports come from synthetic `Data_Pack/` fixtures.
* **PII Redaction in Logs:** HTTP request logs, rejection logs (`ingest_rejections`), and role diagnostics never log raw citizen complaint text—only `report_id` and truncated SHA-256 content hashes.
* **Zero Hardcoded Secrets:** Verified via `scripts/schema_validate.py` (`scan_secrets`); `.env` is excluded from Git and Docker builds (`.dockerignore`).
``

## docs/load_test_report.md

``markdown
# Load Test Evidence — NRW & Leak Prioritization Command Platform

* **Command:** `python loadtest.py --self-host --n 2000 --concurrency 30`
* **Target:** `GET /queue?limit=20` (materialized SQLite WAL queue) + `GET /health`
* **Note:** Cold first request (`5.61 ms`) and 50-request warm-up (`90.69 ms` total) measured separately prior to the `2000`-request warm burst.

| Endpoint | Requests | Concurrency | Throughput (req/s) | Avg (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) | Error Rate | Status Codes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `/queue?limit=20` | 2000 | 30 | 403.8 | 72.11 | 53.25 | 190.45 | 281.41 | 671.14 | 0.0000% | `{"200": 2000}` |
| `/health` | 300 | 15 | 626.2 | 23.33 | 21.68 | 39.24 | 48.13 | 59.56 | 0.0000% | `{"200": 300}` |

![Load Test Latency Distribution](assets/loadtest_latency.png)
``
