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

## 4. Schema & Field Extensions Table (`PS §12`)

| Official Field / Addition | Transformation / Schema Extension | Reason |
|---|---|---|
| `dma_metrics.data_quality_flags` | Pipe-separated string (`stale|estimated`) → JSON array | Reconciles CSV string convention with JSON schema `array` |
| `work_orders.assignee_role` | Literal `"null"` → SQL `NULL` | Normalizes CSV literal string encoding |
| `citizen_reports.text` / `landmark` | Bengali digit fold (`০–৯ → 0–9`) + `light_canon` | Enables cross-lingual gazetteer & burst clustering (`ধানমন্ডি ২৭ ↔ Dhanmondi 27`) |
| `observations.source`, `observations.is_synthetic` | Added provenance columns | Keeps starter rows (`is_synthetic=0`) cleanly separated from `extended_baseline` (`is_synthetic=1`) and prevents scenario overlays from polluting baseline statistics |
| `reports.cluster_id`, `ambiguity_flag`, `semantic_ambiguous` | Added NLP & safety columns | Tracks deduplication clusters, `"Mirpur"` location ambiguity, and `না` negation traps |
| `offline_labels`, `offline_holdout` | Isolated tables | Strips `ground_truth_tag` at ingest and stores `holdout_injection.csv` strictly offline |

### Holdout Completion Self-Test (`samples/holdout_injection.csv`)
* `holdout_injection.csv` provides partial records (`dma_id`, `ts`, `night_flow_kl_h`, `ground_truth_tag`, `notes_for_team_validation`), omitting `inflow_kl`, `metered_consumption_kl`, and `data_quality_flags`.
* In our documented self-test (`tests/test_scenarios.py`), `night_flow_kl_h` is evaluated against each DMA's own `27`-day pre-event baseline median/MAD (equivalent to supplying baseline `inflow_kl`, `metered_consumption_kl`, and `["ok"]` flags):
  * `DMA-BRD-005` (`14.2` kL/h vs `~8.5` baseline, `physical_leak_onset`) triggers robust `z >= 4.0` (ranked `#1` of `2`, `precision@1 = 1.0`).
  * `DMA-UTT-011` (`11.1` kL/h vs `~11.2` baseline, negative control `ok`) stays normal (`|z| < 2.0`).

---

## 5. Known Limitations
* Baseline seasonality (`±3%`) and 27-day variance are synthetic approximations until real multi-week utility telemetry is connected.
* Cross-lingual clustering uses curated BN/Banglish/EN water-loss & low-pressure alias axes plus MinHash rather than live multilingual neural embeddings (deliberately avoided for CPU latency and offline resilience).
* `pressure_events.csv` covers 3 of 8 DMAs; the remaining 5 DMAs operate with `hydraulic` marked unavailable in `gaps` and appropriately discounted confidence.
