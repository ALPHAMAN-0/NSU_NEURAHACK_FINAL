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

Use the bottom **Demo Scenarios** bar in the Operator UI (`http://127.0.0.1:8000/`), `POST /admin/replay`, or CLI:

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
