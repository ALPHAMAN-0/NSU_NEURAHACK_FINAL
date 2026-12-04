# NeuraHack 2026 Finals — Workspace Audit & Live State Tracker (`Team RED_APPLE`)

> **Last Updated:** `2026-12-04 10:51 BST` (Competition Window: `09:30–16:30 BST`, **0 min post-close grace**)  
> **Live Build & Verification Checklist:** [../TRACKING.md](../TRACKING.md)  
> **Branch:** `one` (`https://github.com/ALPHAMAN-0/NSU_NURO_Final`)  
> **Problem:** **Water Loss & Leak Prioritization Command Platform** (City Water Utility / WASA-style NRW Command Center)  
> **Authoritative Sources:** [NeuraHack_2026___AI_Hackathon_Problem_Statement.pdf](../HackathonInfo/NeuraHack_2026___AI_Hackathon_Problem_Statement.pdf) · [Data_Pack/README.md](../data/Data_Pack/README.md) · [finals_pivot_assessment.md](../HackathonInfo/Qwen4MAX_Verdicts/finals_pivot_assessment.md)

---

## 1. Executive Audit & Strategic Pivot

* **Q1 (Deliverable Type):** **WORKING SOFTWARE PLATFORM** (CPU-only web application + backend API + `>=3` intelligence roles + fusion policy + operator case workflow + reproducible deploy + observability + load test + docs/data note/responsible-design note). **Not** a Kaggle prediction `.csv` or notebook-only submission.
* **Q2 (Data & Leakage Rules):** No hidden `test.csv` or Kaggle LB exists. Data is `finals/data/Data_Pack/` (`schemas/`, `samples/`, `scenarios/` A–E). `ground_truth_tag` is **strictly offline validation only** — must never enter production ranking features. Starter history is intentionally short (`1–4` days) and **must be extended** (keeping starter rows untouched, marking generated rows clearly, and documenting in `data_note.md`).
* **Q3 (Evaluation & Demo Mechanics):**
  * **100-pt Rubric:** Intelligence & Fusion (`25`) · Operator App & Case Workflow (`20`) · Data Ingest & Scenarios (`15`) · Resilience & Safe Behavior (`15`) · Deployment, Observability & Load Test (`15`) · Documentation & Problem Understanding (`10`).
  * **Live Demo:** Operator queue/map, evidence & conflict panel, case lifecycle (`assign -> ack -> act -> resolve/escalate`), and **live judge-selected replay of Scenario B or C** (or **both on a tie**).
  * **Puku:** Optional assistance tool/editor; not a mandatory submission runtime.

### Readiness Delta (`~12/100` Baseline → `100/100` Target)
| Dimension | Weight | Before Pivot | Current State | Gap to Close |
|---|---:|---:|---|---|
| Intelligence & Fusion (`>=3` roles, conflict, confidence) | 25 | ~4 | Toolkit ready; 0 domain roles | Build `temporal`, `hydraulic`, `reports`, `impact`, `fusion` |
| Operator App & Case Workflow | 20 | 0 | 0 | Build SQLite WAL + FastAPI + Operator UI + Case Audit |
| Data Ingest & Scenarios (`B` & `C` + rejects + extended history) | 15 | 3 | `Data_Pack` unpacked & audited; `safe_language.py` ready | Build `ingest.py`, `extend_history.py`, replay CLI/API |
| Resilience & Safe Behavior | 15 | 1 | `safe_language.py` ready | Build degraded mode, role breaker/fallback, human-review gates |
| Deployment, Observability & Load Test | 15 | 0 | Python 3.14 FastAPI verified; no Docker locally | Build `Dockerfile`, `compose.yaml`, `/health`, `/metrics`, `loadtest.py` |
| Documentation & Problem Understanding | 10 | 4 | Problem statement + audit saved | Write `architecture.md`, `data_note.md`, `responsible_design.md`, `README.md` |

---

## 2. Verified Local Environment & Infrastructure

| Component | Verified Status | Action / Fallback |
|---|---|---|
| `C:\Python314\python.exe` | **Working** (`fastapi==0.136.1`, `uvicorn==0.46.0`, `pydantic==2.13.4`, `jsonschema==4.26.0`, `httpx==0.28.1`, `scikit-learn==1.8.0`, `numpy==2.4.4`, `jinja2==3.1.6`, `python-dotenv==1.2.2`, `filelock==3.29.0`, `sqlite3`) | Primary local runtime (`TestClient` verified). |
| `Python 3.12` (`py -3.12`) | Installed at `Local\Programs\Python\Python312\python.exe`, missing `fastapi`/`uvicorn`/`httpx`/`sklearn` | Pin Python 3.12 in `Dockerfile` + `requirements.txt` for clean container builds. |
| `docker` / `docker compose` | **NOT installed** on this laptop (`docker` command not found) | Ship tested `Dockerfile` + `compose.yaml` + `Makefile` (verify on teammate laptop if Docker Desktop is present) AND documented `python -m app` sequence (PS §11 permits *"or an equivalent"*). |
| NIM API Keys (`finals/.env`) | **2 distinct account keys** (`NVIDIA_API_KEY`, `NVIDIA_API_KEY_2`) loaded via `load_nim_keys()`, per-key `38 RPM` lock/ledger | **Demoted to optional/cached/non-blocking** (`ALLOW_API_FAILURE=True`). Never depend on venue Wi-Fi during live demo; deterministic metric-bound templates are primary. |
| Git Repo (`NSU_NURO_Final`) | Private repo, local `finals/` initialized on branch `one`, tracking `origin/one` | `.env`, `*.zip`, `outputs/` stay git-ignored. |

---

## 3. Exact `Data_Pack/` Audit & Verified Traps

Unpacked from `finals/data/Data_Pack.zip` into `finals/data/Data_Pack/`:
* **8 DMAs (`dma_master.csv`):** `DMA-GUL-014`, `DMA-DHN-003`, `DMA-MDP-007`, `DMA-UTT-011`, `DMA-JTR-002`, `DMA-BRD-005`, `DMA-MOT-012`, `DMA-MDP-019`.
* **Geometry (`dma_boundaries.geojson`):** Only **2 of 8** DMAs have polygons (`DMA-GUL-014`, `DMA-MDP-007`); remaining 6 must fall back cleanly to `(centroid_lat, centroid_lon)` in any map view.
* **Starter Metrics (`dma_metrics.csv`):** Only `4` days (`2025-11-28` to `2025-12-01`) for `GUL-014`, `DHN-003`, `MDP-007`, and `1` day (`2025-12-01`) for the other 5 DMAs. Must extend history (e.g. 28-day baseline) with `is_synthetic=True` / clearly labeled rows while keeping starter rows untouched.
* **Known Quirks & Traps Verified in Data:**
  1. `data_quality_flags` is a single token (`ok`, `billing_batch`) or pipe-separated (`stale|estimated`) in CSV, vs. `array` in JSON schema — split on `|` on ingest.
  2. `work_orders.csv` encodes missing `assignee_role` as literal string `"null"` (`WO-9100`, `WO-9155`) — normalize `"null"` / `""` to `None`.
  3. `work_orders.schema.json` includes `type="illegal_connection_review"` with explicit schema note: *"review category only. It is never a finding or verdict; do not present it as proof of illegal use."*
  4. `citizen_reports.csv` & `scenario_b`: `language` tag is unreliable (Banglish `"Mirpur 10 e shower e pani kom"`, `"Dhanmondi road e matro trickle"` tagged `"en"`), `duplicate_of` is incomplete, and `RPT-B-0003` (`"Dhanmondi 27 no water"`, `en`) has `duplicate_of=RPT-B-0001` (`"ধানমন্ডি ২৭-এ পানি নেই"`, `bn`) — **cross-lingual clustering is required** alongside `near_dup_mask`. `RPT-B-0006` (`"জলাবদ্ধতা না পানি নেই"`) mixes waterlogging ambiguity.
  5. `landmark_gazetteer.csv` (`Data_Pack/README.md` trap): `"Mirpur"` alone or unmatched landmarks **must be flagged for review, never guessed** between `DMA-MDP-007` (Mirpur-10) and `DMA-MDP-019` (Mirpur-12).
  6. `crews.csv`: On `2025-12-01` evening, **only `CREW-N1` (`acoustic_survey`, `crew_lead_night`, `max_jobs_per_shift=2`) is `available`** (`CREW-N2` is `busy`, `CREW-D1/D2/D3` are `off_shift`).
  7. `invalid_ingest.csv` (6 exact rows to reject & log): `-50.0` negative consumption, `"not-a-timestamp"`, `"DMA-XXX-999"` unknown DMA, `"unknown_flag"` enum violation, `"abc"` non-numeric, empty `dma_id`.
  8. `holdout_injection.csv`: Partial columns (`dma_id`, `ts`, `night_flow_kl_h`, `ground_truth_tag`, `notes_for_team_validation`) — used only in a documented offline self-test.
* **5 Scenarios (`Data_Pack/scenarios/`):**
  * **A (`scenario_a_billing_spike`):** `DMA-JTR-002` `2025-12-02` `metered_consumption_kl=612.0 > inflow_kl=462.0` (`apparent_loss = -150.0`), `billing_batch` flag → billing artifact, NOT leak; lower leak confidence; no crew dispatch.
  * **B (`scenario_b_report_flood`):** 10 burst reports on `Dhanmondi 27` (`DMA-DHN-003` + missing `dma_id_hint` / missing `lat,lon`) while `dma_metrics_overlay` at `18:00Z` stays flat (`night_flow=12.4`, `inflow=391.5`) → dedup collapses burst, report-driven suspicion, verification-first, lower hydraulic confidence, `review_required=True`.
  * **C (`scenario_c_stale_pressure`):** `pressure_feed_status.json` (`global_ingest_status="degraded"`): `DMA-GUL-014` (`stale`, `14:32:00Z`), `DMA-MDP-007` (`offline`, `10:05:00Z`), `DMA-DHN-003` (`live`, `18:00:00Z`). `dma_metric_overlay` carries **flags only, no metric values** — retain last known metric readings **and their original observation timestamps**, store overlay `flag_ts` (`18:00:00Z`) + `last_live_at` separately, lower confidence per affected DMA, freeze/flag ranks, no high certainty.
  * **D (`scenario_d_combined_stress`):** `DMA-MDP-007` (`2025-12-02` leak onset + `2025-12-03` heat demand surge: consumption `562 -> 598`, inflow `725 -> 765`, night flow `24.1 -> 24.3`) → multi-cause narrative citing both causes in evidence.
  * **E (`scenario_e_case_closure`):** Merge `work_order_update.json` (`WO-8831` → `closed`, `closed_at`, `resolution_code=leak_repaired`, `notes`) preserving existing `assignee_role=crew_lead_night` and recording full transition in `case_audit`; ingest `dma_metrics_normalize.csv` (`DMA-GUL-014` night flow `21.5 -> 18.9`) and refresh ranking.

---

## 4. Keep / Adapt / Retire Module Register

* **KEEP (`src/` & `scripts/`):**
  * `src/guard.py` (`near_dup_mask`, `groupify`, `FitGuard` repurposed for `ground_truth_tag` / `holdout_injection` matrix guard)
  * `src/text_views.py` (`light_canon`, `_script_bucket` / `noise_score` for BN/EN/Banglish normalization)
  * `scripts/schema_validate.py` (`scan_secrets` / `scan_notebook` for zero-secret repo hygiene)
  * `src/manifest.py` (`build_manifest`, `file_hash` for policy/model version tracking)
  * `scripts/make_plots.py` (latency/load-test & diagnostic PNGs for pitch/evidence)
* **ADAPT:**
  * `scripts/governor.py` (added Finals Software Gates `APP_GATES`, kept `set_inference_budget` / `determinism_verdict` intact so `test_finals_toolkit.py` stays green)
  * `scripts/tabular_baseline.py` (use purged temporal split for optional CPU impact ranker; keep `leakage_scan` guard)
  * `scripts/metrics_zoo.py` & `scripts/eda_universal.py` (precision@k, lead-time, FP rate, `Data_Pack` quirk checks)
* **RETIRE (Do NOT Use for Finals Deliverable, Keep Untouched Only for Toolkit Regression Tests):**
  * `scripts/build_notebook.py` (`emit_eval_and_final`, `PAIR_*.json`), `schema_validate.validate_submission`, `src/longctx.py` (`PartMIL`), `src/losses.py` (`EMA`/`AWP`/`View-KL`), and bulk NIM generation in `scripts/data_factory_template.py` / `scripts/nim_client.py` (optional cached explanations only).

---

## 5. Live Build Tracker & Clock Gates (`09:30–16:30 BST`)

### Clock Gates (`governor.APP_GATES`)
* [x] `10:00` — Intake complete (`Data_Pack` unpacked, Problem Statement parsed, multi-key NIM ready, branch `one` pushed)
* [ ] `10:45` — **Contract & Test Freeze:** `app/db.py`, `app/ingest.py`, `app/extend_history.py`, `app/safe_language.py`, `tests/test_scenarios.py` written (A–E + Reject + Leak + Wording)
* [ ] `12:30` — **INTEGRATION GATE #1 (Thin Slice Green):** `ingest -> roles -> fusion -> /queue -> Operator UI` end-to-end working *(12:30 simplify rule: if thin slice isn't green, cut map polygons, learned ranker, NIM explanations)*
* [ ] `14:15` — **GATE #2 (Scenarios Green):** All `tests/test_scenarios.py` (A–E + Reject + Leak + Wording) + resilience demos passing
* [ ] `15:00` — **CODE FREEZE:** `Dockerfile`, `compose.yaml`, `loadtest.py`, `/health`, `/metrics`, docs complete
* [ ] `15:30` — **Clean Deploy & Capture:** Clean launch verified (`python -m app` + Docker if available), 90s B & C backup video captured
* [ ] `16:10` — **Package & Final Checks:** Secret scan clean, deliverables verified, rehearsal complete
* [ ] `16:30` — **DONE / SUBMITTED** (Zero post-close grace)

### Module Checklist
- [x] `docs/AUDIT_AND_STATE.md` — State & audit tracker
- [x] `docs/problem_statement.md` — Verbatim PS reference
- [x] `requirements.txt` — Pinned CPU dependencies
- [x] `app/safe_language.py` — Safe-wording & hedge linter (`assert_safe_text`)
- [x] `tests/test_scenarios.py` — Scenario A–E, Reject, Leak, Wording acceptance test scaffold
- [ ] `app/db.py` — SQLite WAL schema (`dmas`, `observations`, `reports`, `work_orders`, `pressure_status`, `critical_sites`, `crews`, `landmarks`, `cases`, `case_audit`, `ingest_rejections`, `role_outputs`, `fusion_decisions`) + baseline reset
- [ ] `app/ingest.py` + `app/extend_history.py` — Schema-validated ingest, quirk normalization, rejection logger, replay A–E, labeled multi-week history extension
- [ ] `roles/temporal.py` — Baseline, CUSUM, night-flow uplift, billing-artifact detector, heat-surge detector
- [ ] `roles/hydraulic.py` — Pressure-demand ratio, open work-order age, hybrid rules + weights
- [ ] `roles/reports.py` — Cross-lingual + MinHash dedup, DMA/time clustering, gazetteer + `"Mirpur"` ambiguity guard, TF-IDF signal
- [ ] `roles/impact.py` — Constrained multi-criteria + crew/SLA/critical-site scoring (+ optional purged-CV ranker)
- [ ] `app/fusion.py` — Policy layer: conflict handling, Scenario C per-DMA freshness gate, `confidence`, `review_required`, `alternatives`, `next_step`
- [ ] `app/cases.py` + `app/resilience.py` — Case ownership & audit history; role breaker, fallback ranker, cached snapshot
- [ ] `app/api.py` + `app/ui/` — FastAPI (`/health`, `/metrics`, `/queue`, `/dma/{id}`, `/cases`, `/ingest/replay`, `/ingest/reset`, `/ingest/rejections`, `/audit/export`) + Operator UI (ranked queue, chips, staleness banners, conflict/evidence inspector, ward map/centroids, case actions)
- [ ] `loadtest.py` + `Dockerfile` + `compose.yaml` + `Makefile`
- [ ] `docs/architecture.md`, `docs/data_note.md`, `docs/responsible_design.md`, `README.md` (updated setup & deploy guide)
