# Dhaka NRW Desk — Water Loss & Leak Prioritization Command Platform

> **Team `RED_APPLE`** · NSUCEC NeuraHack 2026 Finals · **CPU-Only** · `policy_version = fusion-1.0`

A fast, CPU-only operational decision-support platform for city water utility **Non-Revenue Water (NRW)** control rooms. It ingests and cleans multi-source imperfect utility data across 8 Dhaka District Metering Areas (**DMAs**), fuses **4 specialized intelligence roles** into an explainable ranked investigation queue, respects scarce night-crew capacity (`CREW-N1`), enforces human case ownership, and degrades honestly when telemetry is missing, stale, or contradictory.

---

## Key Highlights
* **Clean Schema-Guarded Ingest (`app/ingest.py`):** Validates every CSV/JSON row against JSON Schemas (`Draft 2020-12`) + DMA foreign keys, quarantines bad rows (`6/6` in `invalid_ingest.csv` logged to `ingest_rejections`), fixes CSV quirks (`|` quality flags, literal `"null"` roles, Bengali numerals `০–৯ → 0–9`), and isolates `ground_truth_tag` / `holdout_injection.csv` offline.
* **Synthetic 27-Day Pre-Event Baseline (`app/extend_history.py`):** Extends the short `1–4` day starter history cleanly with `27` earlier baseline days (`2025-11-01` → `2025-11-27`, `216` rows, `SEED = 42`, tagged `is_synthetic = 1`), keeping original starter and scenario telemetry untouched (`is_synthetic = 0`).
* **4 Distinct CPU Intelligence Roles + Policy Fusion:** `temporal`, `hydraulic`, `reports`, and `impact` each drive rankings and scores (proven via Leave-One-Role-Out ablation), combined under fixed weights without silent gap renormalization, with explicit conflict, staleness, and crew-limit handling.
* **Human-Owned Workflows & Safe Wording (`app/cases.py`, `app/safe_language.py`):** Supports `create → assign → acknowledge → act → escalate → close` with immutable `case_audit` & `work_order_audit` trails, duplicate open-case guards (`HTTP 409`), and bilingual **English + বাংলা** alerts that never accuse theft or auto-dispatch crews.
* **Operator Console (`app/ui/index.html`):** Split-screen `Dhaka NRW Desk` with Dark/Light theme, `EN | বাংলা` toggle, ranked queue (`Queue`, `Needs review`, `Ambiguous`, `Rejects`, `Cases`), PS §8 zone investigation brief, and a dedicated bottom Demo & Fault Simulation dock.

---

## System Architecture

```text
  Data_Pack/ (8 DMAs, schemas, samples, scenarios A–E)
         │
         ▼
  [app/ingest.py] ──► JSON Schema & FK validation · normalization · bad rows -> ingest_rejections (6/6)
         │            ground_truth_tag / holdout -> isolated offline_labels & offline_holdout
         ▼
  [app/extend_history.py] ──► Deterministic 27-day pre-event baseline (2025-11-01..27, 216 rows, is_synthetic=1)
         │
         ▼
  [SQLite WAL (app/db.py)] ──► 20 tables + scenario clock `meta.as_of` + rank_snapshots + case_audit
         │
         ├───────────────────┬───────────────────┬───────────────────┐
         ▼                   ▼                   ▼                   ▼
  [roles/temporal]    [roles/hydraulic]   [roles/reports]     [roles/impact]
   (Weight 0.38)       (Weight 0.17)       (Weight 0.22)       (Weight 0.23)
   • 27d median/MAD    • pressure_events   • BN/EN/Banglish    • Pop, pipe km,
   • Robust z & CUSUM    kPa & severity      canon + BN digits   critical sites,
   • Billing spike &   • Open WO & SLA     • MinHash + 6h        NRW & SLA urgency
     heat-surge split  • Explicit gaps       intent dedup      • Recurring CREW-N1
                         on 5/8 DMAs       • "Mirpur"/না guard   shift vs as_of
         └───────────────────┴───────────────────┴───────────────────┘
                                       │
                                       ▼
                     [app/fusion.py + app/safe_language.py]
                     • Fixed weight denominator (gaps discounted, never inflated)
                     • Scenario A billing artifact · Scenario B verification-first
                     • Scenario C per-DMA stale/offline rank freeze & timestamps
                     • Greedy CREW-N1 allocation · Materialized `_QUEUE_CACHE`
                                       │
         ┌─────────────────────────────┼─────────────────────────────┐
         ▼                             ▼                             ▼
  [FastAPI Backend]          [Operator UI (GET /)]        [Observe & Resilience]
  /queue, /dma/{id},         Dhaka NRW Desk (Dark/Light,  /health, /metrics (Prometheus),
  /cases, /audit/export,     EN/বাংলা alerts, Scenario    JSON event logs, /admin/fault
  /reports/unassigned        A–E + Fault Demo Dock)       (role/model/DB snapshot fallback)
```

---

## Quick Start

### Option 1 — Local Python Launch (Verified Primary Sequence)
Prerequisites: Python `3.12+` (verified on CPython `3.14` with CPU-only packages in [requirements.txt](requirements.txt)).

```powershell
# 1. Install pinned CPU dependencies
pip install -r requirements.txt

# 2. Reset SQLite WAL database & load Data_Pack + 27-day pre-event history (<1s)
python -m app.ingest --reset

# 3. Start FastAPI backend + Operator UI (single worker for SQLite consistency)
python -m app
```

Windows shortcut: double-click or run [start_nrw_desk.bat](start_nrw_desk.bat) to reset baseline, launch `http://127.0.0.1:8000/`, and open the browser automatically.

### Option 2 — Docker Compose
```bash
docker compose up --build
```
* Defined in [Dockerfile](Dockerfile) (`python:3.14-slim`, `--only-binary=:all:`, `--workers 1`, `/health` healthcheck) and [compose.yaml](compose.yaml) (persists writable SQLite WAL state in volume `nrw_var:/app/var` via `NRW_DB_PATH=/app/var/nrw.db` separate from `/app/data/Data_Pack/`).
* *Note:* Docker CLI is not installed on the local Windows demo laptop, so local end-to-end execution was verified via Option 1 (`python -m app.ingest --reset` + `python -m app` equivalent per Problem Statement §11).

---

## Scenarios & Replay Controls

Use the bottom **Demo Scenarios** bar at **`http://127.0.0.1:8000/`**, `POST /admin/replay`, or CLI (`python -m app.ingest --replay <A..E>` / `--reset`):

| Scenario | Trigger | Expected Platform Behavior |
|---|---|---|
| **Baseline (`reset`)** | `Reset` | Clean baseline (`as_of = 2025-12-01T16:14:00Z`), `8` DMAs ranked, `CREW-N1` `1/2` slots free (`CASE-WO-8831` seeded), `6/6` corrupted rows in **Rejects**. |
| **A — Billing Spike** | `A` | `DMA-JTR-002` negative apparent loss (`-150 kL`) detected as `billing artifact`, confidence `0.15`, `review_required = true`, **no field dispatch**. |
| **B — Report Flood** | `B` | `DMA-DHN-003` receives `10` BN/EN/Banglish reports (`4` explicit dups, `RPT-B-0006` semantic negation quarantined in **Ambiguous**, `4` unique clusters) vs flat SCADA → **verification-first**, confidence halved, `review_required = true`. |
| **C — Stale Pressure** | `C` | Composable with `B`. `DMA-GUL-014` (`stale`, `208m`) and `DMA-MDP-007` (`offline`, `475m`) retain original `obs_ts`, freeze ranks in `rank_snapshots`, lower confidence (`<=0.55` / `<=0.35`); live `DMA-DHN-003` stays unaffected. |
| **D — Combined Stress** | `D` | `DMA-MDP-007` aggregates across `2025-12-02` & `2025-12-03` to produce multi-cause narrative (`suspected physical loss + heat demand surge`). |
| **E — Case Closure** | `E` | Closes `WO-8831` / `CASE-WO-8831` preserving `owner_role = crew_lead_night` in `case_audit` & `work_order_audit`, normalizes `DMA-GUL-014` metrics, frees `CREW-N1` slot (`1/2 → 2/2`), and refreshes ranking without clearing Scenario `C` staleness. |

---

## API & Observability Endpoints

| Method & Path | Purpose |
|---|---|
| `GET /` | Serves the single-file Operator UI (`app/ui/index.html`) |
| `GET /queue?limit=20` | Ranked DMA investigation queue served from zero-lock `_QUEUE_CACHE` (falls back to flagged cached snapshot if `db=down`) |
| `GET /dma/{dma_id}` | Full DMA packet (`observations`, `pressure_events`, `pressure_status`, `critical_sites`, `work_orders`, `reports`, `role_outputs`, `decision`) |
| `GET /crews` | Recurring-shift `CREW-N1` capacity evaluated against `meta.as_of` |
| `GET /reports/unassigned` | Ambiguous location (`"Mirpur"`) and semantic negation (`"জলাবদ্ধতা না পানি নেই"`) quarantine tray |
| `GET /ingest/rejections` | Schema/referential validation rejections (`invalid_ingest.csv` `6/6`) |
| `GET /cases`, `POST /cases`, `POST /cases/{id}/transition`, `GET /cases/{id}/audit`, `GET /audit/export` | Human-owned case lifecycle (`409` duplicate open-case guard, `503` write block when `db=down`) and full audit JSON export |
| `GET /health` | Component status (`ok`/`degraded`), `db_writable`, per-role health, `degraded_dma_count`, `policy_version`, `as_of` |
| `GET /metrics` | Prometheus metrics (`http_requests_total`, `http_errors_total`, `http_request_duration_ms`, `ingest_ok_total`, `ingest_rejected_total`, `role_failure_total`, `fusion_conflict_total`, `case_transition_total`, `degraded_dma_count`) |
| `POST /admin/replay`, `POST /admin/fault` | Scenario replay (`A–E`, `reset`) and runtime component fault simulation (`temporal`, `hydraulic`, `reports`, `impact`, `model`, `db`) |

---

## Repository Layout

```text
├── app/                     # FastAPI backend, SQLite WAL DB, ingest, baseline ext, fusion, cases, resilience, UI
├── roles/                   # 4 CPU-only intelligence modules: temporal, hydraulic, reports, impact
├── src/                     # Shared lossless text canonicalizer (text_views.py) & MinHash dedup (guard.py)
├── data/Data_Pack/          # Starter CSVs/GeoJSON (samples/), replay bundles (scenarios/ A–E), 10 JSON schemas
├── tests/test_scenarios.py  # Automated acceptance suite (Scenarios A–E, rejects, leak guard, wording, faults, holdout)
├── docs/                    # Architecture, role ablation evidence, data note, responsible design, load-test & guides
├── loadtest.py              # Concurrent load test runner
├── start_nrw_desk.bat       # One-click Windows local demo launcher
├── Dockerfile               # Single-container CPU deployment (python:3.14-slim)
├── compose.yaml             # Docker Compose service with separated writable /app/var volume
└── requirements.txt         # Pinned CPU-only dependencies
```

---

## Testing, Validation & Load Benchmark

* **Acceptance & Resilience Suite:**
  ```powershell
  python tests/test_scenarios.py
  ```
  Covers baseline ranking (`2/8` GeoJSON preservation), `6/6` `invalid_ingest.csv` rejections, `ground_truth_tag` / `offline_holdout` isolation, Scenarios `A–E` (`B+C`, `C->E`), bilingual `assert_safe_text()` compliance, `/admin/fault` resilience (`reports=down`, `model=down`, `db=down`), case lifecycle audit export, and offline holdout self-test (`DMA-BRD-005` positive vs `DMA-UTT-011` negative control).
* **Concurrent Load Test (`python loadtest.py --self-host --n 2000 --concurrency 30`):**
  * `GET /queue?limit=20` (`2,000` warm requests @ `30` concurrency): **`403.8 req/s`**, `p50 = 53.25 ms`, `p95 = 190.45 ms`, `p99 = 281.41 ms`, **`0.0000%` error rate**.
  * `GET /health` (`300` requests @ `15` concurrency): **`626.2 req/s`**, `p50 = 21.68 ms`, `p99 = 48.13 ms`, **`0.0000%` error rate**.

---

## Documentation Index
* [Architecture & Data Flow](docs/architecture.md)
* [Intelligence Roles & Leave-One-Role-Out Evidence](docs/roles_evidence.md)
* [Data Methodology, Synthetic Baseline & Assumptions](docs/data_note.md)
* [Responsible Design & Human Review Boundaries](docs/responsible_design.md)
* [Load Test Method & Latency Report](docs/load_test_report.md)
* [Full Technical Context](docs/PROJECT_FULL_CONTEXT.md) · [Simplified 2-Minute Overview](docs/PROJECT_SIMPLIFIED_GUIDE.md)
