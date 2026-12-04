# NeuraHack 2026 Finals — Master Execution & Zero-Miss Tracking Checklist (`Team RED_APPLE`)

> **Competition:** Water Loss & Leak Prioritization Command Platform (`4 Dec 2026`, `09:30–16:30 BST`, **zero post-close grace**)  
> **Mode:** Solo full-stack track on branch `one` (teammates working separately) · **CPU only**  
> **Sources:** [problem_statement.md](docs/problem_statement.md) · [AUDIT_AND_STATE.md](docs/archive_notes/AUDIT_AND_STATE.md) · [QWEN4_BLUNT_VERDICT.md](docs/archive_notes/QWEN4_BLUNT_VERDICT.md) · [Data_Pack/README.md](data/Data_Pack/README.md)

---

## 1. Clock Gates & Immediate Cut List (`scripts/governor.py`)

| Gate (BST) | Target | Simplify / Fallback Rule | Status |
|---|---|---|---:|
| `10:50` | Prep & Audit Complete | Local commit of baseline docs, `Data_Pack`, `safe_language.py`, `TRACKING.md` | `[x]` |
| `11:05` | **Contract & DB/Ingest Ready** | `app/contract.py`, `app/db.py`, `app/ingest.py`, `app/extend_history.py` | `[x]` |
| `12:30` | **GATE #1: Thin Slice Green** | `ingest -> roles -> fusion -> /queue -> UI -> assign CREW-N1 -> audit`. Completed early (`11:10` BST). | `[x]` |
| `14:15` | **GATE #2: Scenarios & Tests Green** | `tests/test_scenarios.py`: Scenarios A–E, 6 `invalid_ingest` rejects, `ground_truth_tag` leak check, `safe_language`, fault injection, holdout self-test | `[x]` |
| `15:00` | **CODE FREEZE** | `/health`, `/metrics`, `loadtest.py`, `Dockerfile`, `compose.yaml`, `README.md`, `docs/*` complete | `[x]` |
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

- [x] **T1 — Scenario Clock (`meta.as_of`):** NEVER use `datetime.now()` for staleness, crew shifts, or report recency. Set `meta.as_of = max(observations.ts)` on ingest (`2025-12-01` baseline; updated by scenario replay).
- [x] **T2 — Crew Shift vs `as_of`:** Evaluate `crews.csv` shifts/availability against `meta.as_of` (`CREW-N1` `acoustic_survey`, `max_jobs_per_shift=2` is the ONLY available crew at `2025-12-01` evening; `CREW-N2` is `busy`; `CREW-D1/D2/D3` are `off_shift`).
- [x] **T3 — Negative Apparent Loss is VALID:** `apparent_loss = inflow_kl - metered_consumption_kl < 0` is Scenario A's billing artifact (`612.0 > 462.0`). Reject ONLY `metered_consumption_kl < 0`, `inflow_kl < 0`, or `night_flow_kl_h < 0`.
- [x] **T4 — No Polygon Drop:** All 8 DMAs rank in `/queue` even though only 2 (`GUL-014`, `MDP-007`) are in `dma_boundaries.geojson`.
- [x] **Schema Catch — Pressure Lives in `pressure_events`:** `dma_metrics.csv` has no `avg_pressure_bar`; ingest `pressure_events.csv` into `pressure_events` (`pressure_kpa`, `severity`, `sensor_id`, `feed_status`) + maintain `pressure_status` separately.
- [x] **Pre-Event Extended History:** Generate synthetic baseline rows strictly **before** starter days (`2025-11-01..27`), leaving all starter `dma_metrics.csv` rows untouched and marking generated rows `is_synthetic = 1` (`source = 'extended_baseline'`).
- [x] **`ground_truth_tag` & `holdout_injection.csv` Isolation:** Ingest `holdout_injection.csv` ONLY into `offline_holdout` (never `observations`). Assert `ground_truth_tag` never enters production features, roles, or ranking.
- [x] **All `Data_Pack` Quirks Handled in Ingest:**
  - [x] Pipe-split `data_quality_flags` (`"stale|estimated"` → `["stale", "estimated"]`)
  - [x] Literal `"null"` / `""` in `work_orders.assignee_role` → `None`
  - [x] Unreliable `citizen_reports.language` ignored in favor of `_script_bucket` / `light_canon`
  - [x] Cross-lingual + MinHash dedup (`RPT-B-0001` BN ↔ `RPT-B-0003` EN) inside `(dma or landmark) × 6h` window
  - [x] `"Mirpur"` alone or missing lat/lon / unknown landmark → `dma_id=None`, `ambiguity_flag=1`, `review_required=1` (NEVER guess between `DMA-MDP-007` and `DMA-MDP-019`)
  - [x] `invalid_ingest.csv` 6 rows rejected row-by-row without crashing batch and logged to `ingest_rejections` (`-50.0`, `"not-a-timestamp"`, `"DMA-XXX-999"`, `"unknown_flag"`, `"abc"`, empty `dma_id`)

---

## 3. Build Checklist (Module by Module)

### Step A — Contract, SQLite WAL & Ingest (`10:50–11:40`)
- [x] `app/contract.py` — `POLICY_VERSION = "fusion-1.0"`, `ROLES`, `RoleOut`, `QueueItem` dataclasses/TypedDicts
- [x] `app/db.py` — SQLite (`PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000; check_same_thread=False`), 20 tables (`meta`, `dmas`, `observations`, `dma_flags`, `pressure_events`, `reports`, `work_orders`, `work_order_audit`, `crews`, `landmark_aliases`, `critical_sites`, `pressure_status`, `cases`, `case_audit`, `ingest_rejections`, `role_outputs`, `fusion_decisions`, `rank_snapshots`, `offline_labels`, `offline_holdout`), `reset_db()`
- [x] `app/extend_history.py` — Pre-event `2025-11-01..27` per-DMA generator (seeded, deterministic, clearly marked `is_synthetic=1`, starter rows untouched)
- [x] `app/ingest.py` — Load all `samples/`, validate against `schemas/*.json` + DMA referential integrity, log rejections, `python -m app.ingest --reset` CLI (<2s reset), Scenario A–E replay loaders

### Step B — 4 Intelligence Roles, Fusion, Cases & Resilience (`11:40–12:20`)
- [x] `roles/temporal.py` — Pre-event median/MAD robust z (`0.6745 * (x - med) / mad`), CUSUM sustained shift, `billing_batch` / `metered > inflow` artifact gate, heat-demand surge detector (consumption↑ + inflow↑ + night_flow flat)
- [x] `roles/hydraulic.py` — `pressure_events` severity + pressure drop vs demand, open work-order age & SLA urgency, reads `pressure_status` without mutating `observations`
- [x] `roles/reports.py` — `light_canon` + BN digit folding + `duplicate_of` + `near_dup_mask` + cross-lingual pressure/no-water alias collapse inside `(dma, 6h)`, gazetteer lookup with `"Mirpur"` & semantic negation (`না`) ambiguity tray
- [x] `roles/impact.py` — Constrained multi-criteria score + greedy capacity-constrained crew allocator (`CREW-N1` `max_jobs_per_shift=2`, recurring shift check vs `as_of`, `slots_free`, `blocked`)
- [x] `app/fusion.py` — Pure `fuse()` function: fixed denominator, billing artifact short-circuit, conflict policy, Scenario C per-DMA `stale`/`offline` gate (`rank_snapshots` freeze, `feed_age_min` vs `obs_age_min`), `gaps`, `alternatives`, `next_step`
- [x] `app/cases.py` — Create/list/transition cases (`assign -> ack -> act -> escalate -> close`), preserve owner on partial updates (Scenario E), release `CREW-N1` slot on close & promote next queued item, append `case_audit` & `work_order_audit`, JSON audit export
- [x] `app/resilience.py` — Component fault switches (`/admin/fault` for role down / model service down / DB fallback snapshot), role-breaker surfacing `gaps`, fallback ranker + `review_required=True`

### Step C — FastAPI, Operator UI & Entrypoint (`12:20–12:35`)
- [x] `app/api.py` — `uvicorn --workers 1`, `/health`, `/metrics`, `/queue`, `/dma/{dma_id}`, `/reports/unassigned`, `/ingest/rejections`, `/cases`, `/audit/export`, `/admin/replay`, `/admin/fault`, `/`
- [x] `app/__main__.py` — `python -m app` clean startup (auto-initializes baseline if DB missing, binds `0.0.0.0:8000`)
- [x] `app/ui/index.html` — Single-file control-room UI (Role dropdown, `as_of`, `CREW-N1` slots, Scenario A–E + Reset + Fault buttons, Ranked Queue + Review/Ambiguous/Rejections tabs, Inspector + Case workflow + Audit trail)

---

## 4. Verification, Scenarios & Pre-Demo Checklist (`12:50–16:10`)

### Automated Tests (`tests/test_scenarios.py`)
- [x] `Data_Pack` integrity & `safe_language` unit checks
- [x] **Scenario A:** `DMA-JTR-002` `billing_batch` (`apparent_loss = -150`) → classified `billing artifact`, `confidence <= 0.25`, `review_required=True`, no crew dispatch
- [x] **Scenario B:** Report burst (`DMA-DHN-003`) + flat SCADA → `raw=10`, `explicit_dups=4`, `ambiguous=1`, `unique=4`, `reports↑ / temporal↓` conflict triggers verification-first, reduced confidence, `review_required=True`
- [x] **Scenario C:** `pressure_feed_status.json` (`GUL-014` stale `208m`, `MDP-007` offline `475m`, `DHN-003` live) → `observations` last known values & original `obs_ts` **unchanged**, `pressure_status` tracks `last_live_at` & `applied_at`, confidence lowered (`<=0.55` stale / `<=0.35` offline), `rank_frozen=True`
- [x] **Scenario D:** `DMA-MDP-007` leak + heat surge → multi-cause narrative citing `2025-12-02` & `2025-12-03`
- [x] **Scenario E:** `WO-8831` closed → `assignee_role=crew_lead_night` preserved, `case_audit` records transition/closure/resolution/notes, `dma_metrics_normalize.csv` ingested, `CREW-N1` slot freed, queue re-ranked
- [x] **Reject Test:** `invalid_ingest.csv` → all 6 rows rejected & logged in `ingest_rejections`
- [x] **Leak Test:** `ground_truth_tag` and `offline_holdout` never present in role inputs, features, or API responses
- [x] **Wording Test:** `assert_safe_text()` passes on every generated queue `next_step`, pattern explanation, and case text
- [x] **Resilience Test:** `/admin/fault` (`reports=down`, `model=down`, `db=down`) returns HTTP 200 with `gaps` / `degraded fallback` / `stale_snapshot=True` + `review_required=True`

### Deployment, Load Test, Docs & Pre-Demo (`PS §§11, 13, 14`)
- [x] `loadtest.py` (`2000` reqs @ `c=30`, 50-req warm-up → `403.8 req/s`, `p50=53.25ms`, `p95=190.45ms`, `p99=281.41ms`, `0.0%` errors) → `outputs/loadtest_report.json` + `docs/load_test_report.md` + `docs/assets/loadtest_latency.png`
- [x] `Dockerfile` + `compose.yaml` + `.dockerignore` (Python 3.14-slim, `--only-binary=:all:`, `NRW_DB_PATH=/app/var/nrw.db` volume separated from `/app/data`, `--workers 1`)
- [x] `docs/architecture.md`
- [x] `docs/roles_evidence.md`
- [x] `docs/data_note.md`
- [x] `docs/responsible_design.md`
- [x] `docs/PROJECT_FULL_CONTEXT.md` (complete end-to-end project context: what, how, why)
- [x] `README.md` (1-command Docker & `python -m app` equivalent launch, Data_Pack load/reset, `/health`, `/metrics`, load test instructions)
- [ ] **Clean-start verification:** Fresh start CLI `--reset` verified (`0.42s`); remaining: fresh `python -m app` restart + browser click-through (`Dockerfile`/`compose.yaml` untested locally without Docker CLI)
- [ ] **90s Backup Recording:** Screen capture of **Scenario B** + **Scenario C** + **Scenario E** + fault resilience
- [x] **Secret Hygiene:** `scan_secrets` / pre-commit scan clean across repo; `.env` excluded
- [ ] **Live Rehearsal `×2`:** Full 7-min judge walkthrough rehearsed (`B+E` and `C+E`, queue, evidence, assign→close, reset, `/metrics`, load-test results) + 8-slide deck sync with teammates

---

## 5. Non-Skippable PDF Compliance Matrix (`PS §§13, 14, 15, 16`)

### PS §13 Required Deliverables (10/10)
| # | PDF Deliverable | Concrete Artifact / Route | Status |
|---:|---|---|---:|
| 1 | Working end-to-end application | `app/api.py`, `app/__main__.py`, `app/ui/index.html`, `roles/*` | `[x]` |
| 2 | Setup & deployment instructions | `README.md`, `requirements.txt`, `Dockerfile`, `compose.yaml` | `[x]` |
| 3 | Architecture diagram (`ingest -> roles -> fusion -> app -> monitoring`) | `docs/architecture.md` | `[x]` |
| 4 | Evidence for `>=3` intelligence roles & validation approach | `docs/roles_evidence.md` + `tests/test_scenarios.py` | `[x]` |
| 5 | Operator UI (queue/map, cases, explanations) | `app/ui/index.html` (`GET /`) | `[x]` |
| 6 | Data note & responsible-design note (human review boundaries) | `docs/data_note.md`, `docs/responsible_design.md` | `[x]` |
| 7 | Observability evidence (metrics/logs/dashboards) | `GET /health`, `GET /metrics` (Prometheus), JSON logs | `[x]` |
| 8 | Resilience demonstration | `POST /admin/fault` (`reports`, `hydraulic`, `model`, `db` snapshot) | `[x]` |
| 9 | Load-test method and results | `loadtest.py`, `docs/load_test_report.md`, `docs/assets/loadtest_latency.png` | `[x]` |
| 10 | Live demonstration ready (Rehearse B & C + E) | Live browser walkthrough + 90s backup recording | `[ ]` |

### PS §14 Pre-Demo Checklist (13/13 — Never Skip Before Presenting)
- [x] `>=2` ingest source types operational (`8` entity types + scenarios A–E)
- [x] `>=3` intelligence roles named and demonstrated (`temporal`, `hydraulic`, `reports`, `impact`)
- [x] Fusion policy shown on conflicting or multi-role signals (`Scenario B`, `Scenario D`, `gaps`)
- [x] Ranked queue with visible factors (`factors` chips in `/queue` & UI)
- [x] `>=2` risk pattern types with evidence (`suspected physical loss`, `billing artifact`, `report-driven suspicion`, `combined heat surge + physical loss`)
- [x] Case: owner, status, at least one transition (`assign/ack/act/escalate/close` + `case_audit`)
- [x] Stale or missing data handled safely (**rehearse C** live)
- [x] Report flood without over-certainty (**rehearse B** live)
- [ ] Deploy steps verified on a clean start (`python -m app.ingest --reset` + `python -m app` + browser check; Docker build on Docker-capable machine if available)
- [x] Architecture diagram & load-test results showing latency and errors
- [x] Operator-facing application (not notebook-only demo)
- [x] Safe language; no theft-proof claims (`app/safe_language.py` enforced)
- [x] Resilience and load-test evidence available for live demonstration
