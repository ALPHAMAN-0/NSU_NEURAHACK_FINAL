# Top-10 Finals Presentation Flow — Dhaka NRW Desk (`Team RED_APPLE`)

> **Purpose:** Complete start-to-finish stage presentation script & flow (~6–7 minutes + Q&A buffer) for **Water Loss & Leak Prioritization Command Platform** (`policy_version = fusion-1.0`, CPU-only).  
> **Audience:** Final judging panel (mix of technical, data, and utility-operations evaluators). Keep explanations crisp, natural, and jargon-light while showing full engineering mastery.

---

## Presentation Flow at a Glance (Start to Finish)

```text
1. Opening & Real-World Stakes  ──►  2. Problems & Data Traps We Found  ──►  3. How We Cleaned & Synthesized Data
        (0:00 – 1:00)                         (1:00 – 2:00)                          (2:00 – 3:00)
                                                                                           │
5. Live Demo: Crew Assignment, Workflows & Faults  ◄──  4. 4-Role Ranking, Fusion & Safe Responses
                (4:15 – 6:15)                                       (3:00 – 4:15)
        │
        ▼
6. Engineering Proof, Scale & Closing Takeaway
                (6:15 – 7:00)
```

---

## Stage 1 — Opening & The Real-World Problem (`0:00 – 1:00`)

**What to say (high level):**
* City water utilities like Dhaka WASA lose a huge share of treated water before it ever reaches a customer's bill — known as **Non-Revenue Water (NRW)** — from underground leaks, pipe bursts, and metering or billing errors.
* Imagine a busy night shift in the control room monitoring **8 District Metering Areas (DMAs)** across Dhaka:
  * **Crews are tightly limited:** Only **1 night crew (`CREW-N1`)** is active on shift (maximum `2` jobs, and `1` is already committed to `WO-8831`), leaving **only 1 free dispatch slot**.
  * **Sending a crew to the wrong zone is expensive:** If we dig up a street because of a billing typo or viral social-media complaints, we waste the whole night while a real leak near a hospital or school goes untouched.
  * **Our goal:** Build a fast, CPU-only, human-in-the-loop command platform that fuses imperfect signals, ranks where to inspect first, explains *why* clearly in **English and Bangla**, stays honest when data is stale or conflicting, and never makes automated accusations or blind dispatches.

---

## Stage 2 — Hidden Problems & Data Traps We Uncovered (`1:00 – 2:00`)

When we audited the official `Data_Pack` (`8` DMAs, `10` validation schemas, baseline CSVs, and `5` scenario bundles), we discovered six real-world engineering problems that would break naive dashboards:

1. **Starter history was too short (`1–4` days):** Worse, active leak onset already existed inside those starter days (`Nov 28–Dec 1`), meaning comparing against starter averages alone would mistake active leaks for "normal" usage.
2. **Partial sensors and partial map coverage:** Only **`3 of 8`** DMAs had pressure sensors, and only **`2 of 8`** had map polygons (`dma_boundaries.geojson`). A naive pipeline would either silently drop the other 6 DMAs or hide missing sensors.
3. **Dirty records (`invalid_ingest.csv`):** Negative metered consumption (`-50`), broken timestamps, unknown DMA IDs, non-numeric strings, and invalid flags would crash a brittle batch loader.
4. **Misleading "false-positive" signatures:**
   * *Billing glitch (Scenario A):* Metered consumption jumps higher than inflow (`apparent loss = -150 kL`). That is neither invalid input nor a pipe leak — it is a billing-batch error.
   * *Hot-weather surge vs leak (Scenario D):* Both metered usage and inflow rise together (`>=4%`) during heat waves while overnight minimum flow stays flat — unless a real leak happens alongside it.
5. **Noisy multilingual citizen complaints:** Reports mix **Bangla, English, and Romanized Banglish** (`"ধানমন্ডি ২৭"` vs `"Dhanmondi 27"`), the `language` tag itself is unreliable, social bursts contain duplicates, vague mentions like `"Mirpur"` cannot safely guess between Mirpur-10 (`MDP-007`) and Mirpur-12 (`MDP-019`), and phrasing traps like `"জলাবদ্ধতা না পানি নেই"` (`waterlogging or no water`) are semantically ambiguous.
6. **Stale telemetry & answer-key traps:** `ground_truth_tag` / `holdout_injection.csv` must never leak into live ranking, and when a pressure sensor goes stale or offline (Scenario C), systems often either crash or keep showing high confidence on old numbers.

---

## Stage 3 — How We Performed Data Cleansing & Synthetic History (`2:00 – 3:00`)

### A. Strict Intake & Data Cleansing Pipeline (`app/ingest.py`)
* **Doorstep Schema Quarantine:** Every incoming CSV/JSON row is validated row-by-row against official JSON Schemas and our DMA master list. All **6 corrupted rows** in `invalid_ingest.csv` are blocked cleanly and logged into a visible **Rejects** audit tab without crashing valid rows.
* **Format Repair:** Pipe-separated flags (`"stale|estimated"`) are parsed into clean arrays; literal `"null"` strings (`work_orders.csv`) become true nulls; negative apparent loss (`metered > inflow`) is intentionally kept valid as a billing-artifact detector.
* **Multilingual Report Cleansing & Dedup:** We ignore the unreliable `language` column, normalize Unicode scripts, convert Bengali numerals (`০–৯ → 0–9`), match landmarks against a normalized gazetteer, and collapse duplicate bursts within **6-hour windows** using fast similarity hashing and cross-lingual intent matching (`low pressure` vs `no water`).
* **Ambiguity Quarantine & Leak Guard:** Vague `"Mirpur"` reports and negated sentences (`RPT-B-0006`) are kept out of burst scoring and routed into an **Ambiguous** human-review tray. `ground_truth_tag` and `holdout_injection.csv` are stripped at ingest into completely separate offline tables never touched by live endpoints.

### B. Deterministic Synthetic Pre-Event Baseline (`app/extend_history.py`)
* **Why before starter dates:** We needed ~4 weeks of healthy normal behavior strictly **before** `Nov 28` so starter leak days never pollute normal statistics.
* **How we built it:** Using a fixed seed (`SEED = 42`), we generated **27 pre-event days (`Nov 1–27, 2025`) × 8 DMAs = 216 rows**, anchored to each zone's earliest clean readings:
  * Starts from realistic `2–6%` baseline water loss, adds gentle `±3%` weekly seasonality + small random noise, and enforces physical limits (night flow strictly below `92%` of average hourly inflow).
  * Every generated row is explicitly tagged **`is_synthetic = 1` (`extended_baseline`)** in SQLite and clearly badged in the UI's Technical Detail panel, keeping original starter/scenario rows completely untouched (`is_synthetic = 0`).

---

## Stage 4 — Our 4-Role Intelligence, Fusion & Safe Response Policy (`3:00 – 4:15`)

Instead of one opaque score, we built **4 specialized CPU-only intelligence roles** plus a policy fusion layer:

1. **Night-Flow Trend (`38%`):** Measures sustained overnight flow drift (`median/MAD` + `CUSUM`) against each DMA's own 27-day baseline, while separating billing glitches (`Scenario A`) and heat surges (`Scenario D`).
2. **Pressure & Work Orders (`17%`):** Evaluates pressure severity/drop (`kPa`) and overdue work orders/SLAs — and honestly reports itself **unavailable** on the 5 DMAs without pressure sensors rather than guessing.
3. **Citizen Reports (`22%`):** Measures unique, deduplicated complaint bursts (`EN/BN/Banglish`) inside 24h windows without letting viral duplicates dominate.
4. **Impact & Capacity (`23%`):** Weighs population served, pipe length, critical sites (hospitals, clinics, schools), estimated kL/day gap, and SLA urgency.

### How Fusion Decides Confidence & Never Over-Promises (`app/fusion.py`)
* **No Hidden Gaps:** Weights stay fixed (`denominator = 1.00`) even when a sensor is missing — confidence is discounted cleanly (`(n_available / 4)^0.5`) and **`Needs review`** is flagged automatically.
* **Tailored Response Posture (How We Respond to Upper-Rank Issues):**
  * **High-confidence physical leak (`#1 Mirpur-10 Block A` / `#2 Mohammadpur Beribadh`):** Recommend **acoustic survey to verify leak before excavation** — never blind street digging.
  * **Scenario A — Billing spike (`DMA-JTR-002`):** Short-circuits to low confidence (`15%`), **`NRW analyst review`**, **no crew dispatched**.
  * **Scenario B — Complaint flood vs flat meters (`DMA-DHN-003`):** Cuts confidence in half, highlights **`Signals disagree`**, and forces **verification-first acoustic check**.
  * **Scenario C — Stale or offline sensors (`GUL-014` stale `208m`, `MDP-007` offline `475m`):** Retains last known meter values with **original observation timestamps untouched**, freezes rank snapshots, caps confidence (`<=55%` stale / `<=35%` offline), and requires telemetry check — while keeping live zones (`DHN-003`) live.
  * **Scenario D — Combined heat + leak (`MDP-007`):** Explains both the hot-weather consumption jump and co-occurring night-flow leak across `Dec 2–3`.

---

## Stage 5 — Live Walkthrough: Crew Assignment, Case Ownership & Resilience (`4:15 – 6:15`)

*(Switch browser to **`http://127.0.0.1:8000/`** — Dark Mode active, bottom Demo Dock visible)*

1. **Ranked Queue & Crew Allocation (`Reset` baseline):**
   * Show all **8 DMAs** ranked in `Prioritized Investigation Queue` (`Night crews: 1/2 free`, because `CREW-N1` shift `16:00–02:00 UTC` has 2 slots max and `WO-8831` holds 1).
   * Top eligible unassigned zone shows `CREW-N1 (1 slot free)`; lower-ranked zones automatically show **`Queued (crew full)`** rather than over-booking.
   * Click **`Rejects (6)`** to prove dirty CSV rows were blocked at intake.

2. **How Humans Respond & Own Upper-Rank Issues (`Case Workflow`):**
   * On `#1 Mirpur-10 Block A`, walk through the fixed brief: **Pattern + Safe Next Step** → **Caveats** → **Plain Evidence + Critical Sites (`Mirpur-10 High School`)** → **4-Role Why This Rank Bar** → **Ownership**.
   * Click **`Create & Assign CREW-N1`** → **`Acknowledge`** → open **`Case audit trail`**. Show how every step requires a human role (`Control Room Coordinator`, `Crew Lead`, `NRW Analyst`), logs an immutable audit entry, prevents duplicate open cases (`HTTP 409`), and enforces **safe bilingual wording** (never claiming `"theft"` or `"close valve"`).

3. **Live Scenario Showcase (`B` → `C` → `E`):**
   * Click **`B Report flood`**: Inspect `DMA-DHN-003` (`10` raw → `4` unique clusters, **`Signals disagree`** callout), check **`Ambiguous (1)`** for `RPT-B-0006`, and toggle **`EN | বাংলা`** to show the metric-bound Bengali operator alert (`alert_bn`).
   * Click **`C Stale pressure`**: Point out **`FROZEN`** tags and stale/offline ages (`GUL-014`, `MDP-007`) while `DHN-003` remains **`Live`**.
   * Click **`E Closure`**: Show `CASE-WO-8831` closed while preserving original owner `crew_lead_night` in audit, normalized metrics lowering `GUL-014`'s score, **`Night crews: 2/2 free`** restored, and queue automatically re-ranked.

4. **Resilience Under Failure (`Fault Simulation`):**
   * Toggle **`Reports: DOWN`** or **`Model: DOWN`**: Dashboard stays live (`HTTP 200`), missing signals appear explicitly as gaps, and remaining intelligence continues ranking safely.
   * Toggle **`DB: DOWN`**: System serves cached snapshot (`HTTP 200`, banner shows snapshot age in seconds) and safely pauses mutations (`HTTP 503`) until DB recovers.
   * Open **`/health`**, **`/metrics`** (Prometheus), and **`Audit JSON`** modals right from the bottom dock.

---

## Stage 6 — Verification Proof & Closing Takeaway (`6:15 – 7:00`)

* **Fast & Reproducible:** Full baseline reload + 216 synthetic rows takes **`0.42s`**; single-container Docker (`compose.yaml` + persistent DB volume) or one-click Windows launcher (`start_nrw_desk.bat`) runs completely CPU-only with zero external API dependencies.
* **Proven Under Load & Ablation:**
  * Concurrent burst load test (`2,000` `/queue` requests at `30` concurrency): **`403.8 req/s`**, `p50 = 53.25 ms`, `p95 = 190.45 ms`, **`0.00%` error rate**.
  * Leave-One-Role-Out testing confirms all 4 roles materially change priority scores and rankings (`roles_evidence.md`), and isolated holdout validation (`BRD-005` positive vs `UTT-011` negative control) passes cleanly alongside all Scenarios `A–E` in `tests/test_scenarios.py`.
* **Closing Line:**  
  > *"Utilities don't fail because they lack dashboards — they fail when software guesses confidently on stale, messy, or conflicting data. Dhaka NRW Desk turns 4 imperfect signals into transparent priorities, honest confidence, and human-owned dispatch within real crew limits."*
