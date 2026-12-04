# NeuraHack 2026 Finals — Master Execution & Zero-Miss Tracking Checklist (`Team RED_APPLE`)

> **Competition:** Water Loss & Leak Prioritization Command Platform (`4 Dec 2026`, `09:30–16:30 BST`, **zero post-close grace**)  
> **Mode:** Solo full-stack track on branch `one` (teammates working separately) · **CPU only**  
> **Sources:** [problem_statement.md](docs/problem_statement.md) · [AUDIT_AND_STATE.md](docs/AUDIT_AND_STATE.md) · [QWEN4_BLUNT_VERDICT.md](docs/QWEN4_BLUNT_VERDICT.md) · [Data_Pack/README.md](data/Data_Pack/README.md)

---

## 1. Clock Gates & Immediate Cut List (`scripts/governor.py`)

| Gate (BST) | Target | Simplify / Fallback Rule | Status |
|---|---|---|---:|
| `10:50` | Prep & Audit Complete | Local commit of baseline docs, `Data_Pack`, `safe_language.py`, `TRACKING.md` | `[x]` |
| `11:05` | **Contract & DB/Ingest Ready** | `app/contract.py`, `app/db.py`, `app/ingest.py`, `app/extend_history.py` | `[ ]` |
| `12:30` | **GATE #1: Thin Slice Green** | `ingest -> roles -> fusion -> /queue -> UI -> assign CREW-N1 -> audit`. If behind at `12:30`, verify core queue/case flow first before polishing extras. | `[ ]` |
| `14:15` | **GATE #2: Scenarios & Tests Green** | `tests/test_scenarios.py`: Scenarios A–E, 6 `invalid_ingest` rejects, `ground_truth_tag` leak check, `safe_language`, fault injection | `[ ]` |
| `15:00` | **CODE FREEZE** | `/health`, `/metrics`, `loadtest.py`, `Dockerfile`, `compose.yaml`, `README.md`, `docs/*` complete | `[ ]` |
| `15:30` | **Clean Deploy & Capture** | Clean launch from scratch (`python -m app` + `--reset`), capture 90s **Scenario B & C** backup video | `[ ]` |
| `16:10` | **Hygiene & Package Gate** | `scan_secrets` clean, all 10 deliverables verified, rehearsal `×2` done | `[ ]` |
| `16:30` | **SUBMITTED / DONE** | Upload + receipt confirmed + USB/cloud backup | `[ ]` |

### Hard Cuts (Do NOT Build Today)
- `[x]` **Cut** Leaflet/GeoJSON map (`2/8` polygons; queue table satisfies *"queue and/or map"* — show `has_geometry` badge only)
- `[x]` **Cut** HGB/LightGBM learned ranker (CUSUM + MAD + hydraulic rules + MinHash/TF-IDF + greedy `CREW-N1` capacity optimization satisfies *"AI/ML/NLP/stats/optimization"*)
- `[x]` **Cut** NIM/LLM runtime calls (evidence-bound templates satisfy citation rules with zero venue-Wi-Fi risk)
- `[x]` **Cut** Prometheus/Grafana server (`/metrics` Prometheus text + JSON logs suffice)
- `[x]` **Cut** Auth/RBAC login (role selector dropdown per PS §4), WebSockets (poll/Refresh button), Alembic (`CREATE TABLE IF NOT EXISTS` + `--reset`)
- `[x]` **Keep** `src/longctx.py`, `src/losses.py`, `scripts/build_notebook.py` untouched in place so `tests/test_finals_toolkit.py` stays green; never import them in `app/` or `roles/`.

---

## 2. Critical Traps & Non-Negotiable Invariants (Verify Every One)

- [ ] **T1 — Scenario Clock (`meta.as_of`):** NEVER use `datetime.now()` for staleness, crew shifts, or report recency. Set `meta.as_of = max(observations.ts)` on ingest (`2025-12-01` baseline; updated by scenario replay).
- [ ] **T2 — Crew Shift vs `as_of`:** Evaluate `crews.csv` shifts/availability against `meta.as_of` (`CREW-N1` `acoustic_survey`, `max_jobs_per_shift=2` is the ONLY available crew at `2025-12-01` evening; `CREW-N2` is `busy`; `CREW-D1/D2/D3` are `off_shift`).
- [ ] **T3 — Negative Apparent Loss is VALID:** `apparent_loss = inflow_kl - metered_consumption_kl < 0` is Scenario A's billing artifact (`612.0 > 462.0`). Reject ONLY `metered_consumption_kl < 0`, `inflow_kl < 0`, or `night_flow_kl_h < 0`.
- [ ] **T4 — No Polygon Drop:** All 8 DMAs rank in `/queue` even though only 2 (`GUL-014`, `MDP-007`) are in `dma_boundaries.geojson`.
- [ ] **Schema Catch — Pressure Lives in `pressure_events`:** `dma_metrics.csv` has no `avg_pressure_bar`; ingest `pressure_events.csv` into `pressure_events` (`pressure_kpa`, `severity`, `sensor_id`, `feed_status`) + maintain `pressure_status` separately.
- [ ] **Pre-Event Extended History:** Generate synthetic baseline rows strictly **before** starter days (`2025-11-01..27`), leaving all starter `dma_metrics.csv` rows untouched and marking generated rows `is_synthetic = 1` (`source = 'extended_baseline'`).
- [ ] **`ground_truth_tag` & `holdout_injection.csv` Isolation:** Ingest `holdout_injection.csv` ONLY into `offline_holdout` (never `observations`). Assert `ground_truth_tag` never enters production features, roles, or ranking.
- [ ] **All `Data_Pack` Quirks Handled in Ingest:**
  - [ ] Pipe-split `data_quality_flags` (`"stale|estimated"` → `["stale", "estimated"]`)
  - [ ] Literal `"null"` / `""` in `work_orders.assignee_role` → `None`
  - [ ] Unreliable `citizen_reports.language` ignored in favor of `_script_bucket` / `light_canon`
  - [ ] Cross-lingual + MinHash dedup (`RPT-B-0001` BN ↔ `RPT-B-0003` EN) inside `(dma or landmark) × 6h` window
  - [ ] `"Mirpur"` alone or missing lat/lon / unknown landmark → `dma_id=None`, `ambiguity_flag=1`, `review_required=1` (NEVER guess between `DMA-MDP-007` and `DMA-MDP-019`)
  - [ ] `invalid_ingest.csv` 6 rows rejected row-by-row without crashing batch and logged to `ingest_rejections` (`-50.0`, `"not-a-timestamp"`, `"DMA-XXX-999"`, `"unknown_flag"`, `"abc"`, empty `dma_id`)

---

## 3. Build Checklist (Module by Module)

### Step A — Contract, SQLite WAL & Ingest (`10:50–11:25`)
- [ ] `app/contract.py` — `POLICY_VERSION = "fusion-1.0"`, `ROLES`, `RoleOut`, `QueueItem` dataclasses/TypedDicts
- [ ] `app/db.py` — SQLite (`PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000; check_same_thread=False`), 15 tables (`meta`, `dmas`, `observations`, `pressure_events`, `reports`, `work_orders`, `crews`, `landmark_aliases`, `critical_sites`, `pressure_status`, `cases`, `case_audit`, `ingest_rejections`, `role_outputs`, `fusion_decisions`, `offline_holdout`), `reset_db()`
- [ ] `app/extend_history.py` — Pre-event `2025-11-01..27` per-DMA generator (seeded, deterministic, clearly marked `is_synthetic=1`, starter rows untouched)
- [ ] `app/ingest.py` — Load all `samples/`, validate against `schemas/*.json` + DMA referential integrity, log rejections, `python -m app.ingest --reset` CLI (<2s reset), Scenario A–E replay loaders

### Step B — 4 Intelligence Roles, Fusion, Cases & Resilience (`11:25–12:15`)
- [ ] `roles/temporal.py` — Pre-event median/MAD robust z (`0.6745 * (x - med) / mad`), CUSUM sustained shift, `billing_batch` / `metered > inflow` artifact gate, heat-demand surge detector (consumption↑ + inflow↑ + night_flow flat)
- [ ] `roles/hydraulic.py` — `pressure_events` severity + pressure drop vs demand, open work-order age & SLA urgency, reads `pressure_status` without mutating `observations`
- [ ] `roles/reports.py` — `light_canon` + `_script_bucket`, `duplicate_of` + `near_dup_mask` + ~30-word BN/Banglish/EN alias collapse inside `(dma/landmark, 6h)`, gazetteer lookup with `"Mirpur"` ambiguity tray (`raw`, `unique`, `ambiguous`, `burst_z`)
- [ ] `roles/impact.py` — Constrained multi-criteria score (population, `pipe_km_est`, `critical_sites` schools/clinics/hospitals, est. NRW loss band, report burst, WO age) + greedy capacity-constrained crew allocator (`CREW-N1` `max_jobs_per_shift=2`, `slots_free`, `blocked`)
- [ ] `app/fusion.py` — Pure `fuse()` function: billing artifact short-circuit (`conf=0.15`, `review_required=True`), conflict policy (`reports↑ / SCADA flat` → verification-first, lower confidence), Scenario C per-DMA `stale`/`offline` gate (retain last readings + original `obs_ts`, lower confidence, `rank_frozen=True`, no high certainty), `gaps`, `alternatives`, `next_step`
- [ ] `app/cases.py` — Create/list/transition cases (`assign -> ack -> act -> escalate -> close`), preserve owner on partial updates (Scenario E), release `CREW-N1` slot on close & promote next queued item, append `case_audit`, JSON/CSV audit export
- [ ] `app/resilience.py` — Component fault switches (`/admin/fault` for role down / model service down / DB fallback snapshot), role-breaker fusing remaining roles + surfacing `gaps`, fallback ranker + `review_required=True`

### Step C — FastAPI, Operator UI & Entrypoint (`12:15–12:50`)
- [ ] `app/api.py` — `uvicorn --workers 1`, routes:
  - `GET /health` (component statuses, `as_of`, `scenario`, `policy_version`)
  - `GET /metrics` (Prometheus text: request count/latency, ingest ok/rejected, fusion conflicts, case transitions)
  - `GET /queue`, `GET /dma/{dma_id}`, `GET /reports/unassigned`, `GET /ingest/rejections`
  - `POST /cases`, `POST /cases/{case_id}/transition`, `GET /cases`, `GET /cases/{case_id}/audit`, `GET /audit/export`
  - `POST /admin/replay` (`A|B|C|D|E|reset`), `POST /admin/fault` (`component`, `up|down`)
  - `GET /` (Operator UI)
- [ ] `app/__main__.py` — `python -m app` clean startup (auto-initializes baseline if DB missing, binds `0.0.0.0:8000`)
- [ ] `app/ui/index.html` — Control-room UI:
  - Role selector dropdown (`Control Room Coordinator` / `Crew Lead` / `NRW Analyst`)
  - Global `as_of` clock, `policy_version`, `CREW-N1` slots free (`2/2` / `1/2` / `0/2`), Scenario A–E + Reset + Fault buttons
  - Ranked Queue table: Rank, DMA, Pattern badge, Confidence & `review_required` pill, Freshness status (`last_live_at` vs `obs_ts` + `rank_frozen` badge), Factor chips, Capacity (`blocked` vs `slots_free`), `next_step`
  - Inspector panel: Role breakdown (`temporal`, `hydraulic`, `reports` raw/unique/ambiguous, `impact`), disagreements, alternatives, evidence table refs, Scenario C/E audit view
  - Case workflow panel: Create / Assign / Ack / Act / Escalate / Close (`owner_role`, `assigned_crew_id`, `status`, audit trail)
  - Ambiguity & Rejections drawer: `reports/unassigned` (`"Mirpur"`, missing coords) + `ingest_rejections` (`invalid_ingest.csv` 6 errors)

---

## 4. Verification, Scenarios & Pre-Demo Checklist (`12:50–16:10`)

### Automated Tests (`tests/test_scenarios.py`)
- [x] `Data_Pack` integrity & `safe_language` unit checks
- [ ] **Scenario A:** `DMA-JTR-002` `billing_batch` (`apparent_loss = -150`) → classified `billing artifact`, `confidence <= 0.25`, `review_required=True`, no crew dispatch
- [ ] **Scenario B:** Report burst (`DMA-DHN-003`) + flat SCADA → `raw=10`, `unique < raw`, `reports↑ / temporal↓` conflict triggers verification-first, reduced confidence, `review_required=True`
- [ ] **Scenario C:** `pressure_feed_status.json` (`GUL-014` stale `14:32Z`, `MDP-007` offline `10:05Z`, `DHN-003` live `18:00Z`) → `observations` last known values & original `obs_ts` **unchanged**, `pressure_status` tracks `last_live_at` & `applied_at`, confidence lowered (`<=0.55` stale / `<=0.35` offline), `rank_frozen=True`
- [ ] **Scenario D:** `DMA-MDP-007` leak + heat surge → multi-cause narrative mentioning both physical loss and demand surge
- [ ] **Scenario E:** `WO-8831` closed → `assignee_role=crew_lead_night` preserved, `case_audit` records transition/closure/resolution/notes, `dma_metrics_normalize.csv` ingested, `CREW-N1` slot freed, queue re-ranked
- [ ] **Reject Test:** `invalid_ingest.csv` → all 6 rows rejected & logged in `ingest_rejections`
- [ ] **Leak Test:** `ground_truth_tag` and `offline_holdout` never present in role inputs, features, or API responses
- [ ] **Wording Test:** `assert_safe_text()` passes on every generated queue `next_step`, pattern explanation, and case text
- [ ] **Resilience Test:** `POST /admin/fault` turning `reports` or `hydraulic` down still produces ranked queue with `gaps` surfaced + `review_required=True`

### Deployment, Load Test, Docs & Pre-Demo (`PS §§11, 13, 14`)
- [ ] `loadtest.py` (`httpx` async, `n=2000`, `concurrency=30` against `/queue` & `/health`) → JSON + MD report (`avg`, `p50`, `p95`, `p99`, `error_rate`) + `make_plots.py` latency chart
- [ ] `Dockerfile` + `compose.yaml` + `Makefile` (Python 3.12-slim, `uvicorn app.api:app --host 0.0.0.0 --port 8000 --workers 1`, `--reset` documented)
- [ ] `docs/architecture.md` (ASCII/Mermaid `ingest -> roles -> fusion -> app -> monitoring` diagram)
- [ ] `docs/data_note.md` (starter limitations, 28-day pre-event extension assumptions, quirks, false positives: billing spike & heat surge)
- [ ] `docs/responsible_design.md` (human-in-the-loop review boundaries, no auto-dispatch/valve/billing/theft verdicts, safe wording, staleness honesty)
- [ ] `README.md` (1-command Docker & `python -m app` equivalent launch, Data_Pack load/reset, `/health`, `/metrics`, load test instructions)
- [ ] **Clean-start verification:** Fresh start from zero DB (`--reset` + `python -m app`) verified at `15:00–15:30`
- [ ] **90s Backup Recording:** Screen capture of **Scenario B** + **Scenario C** + **Scenario E** + fault resilience
- [ ] **Secret Hygiene:** `schema_validate.scan_secrets` / `scan_bundle_members` clean across entire repo; `.env` excluded
- [ ] **Live Rehearsal `×2`:** Full 7-min judge walkthrough rehearsed (`B+E` and `C+E`, queue, evidence, assign→close, reset, `/metrics`, load-test results)
