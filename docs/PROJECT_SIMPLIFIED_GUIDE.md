# Dhaka NRW Desk — Simple Explanation Guide (`Team RED_APPLE`)

> **One-Sentence Summary:** A CPU-only control-room assistant that helps Dhaka WASA prioritize where to send **one** limited night crew first — by combining meter trends, pipe pressure, citizen complaints, and critical-site impact — while staying honest when data is missing, late, or conflicting.

---

## 1. The Real-World Problem (30-Second Pitch)
City utilities lose huge amounts of water (**Non-Revenue Water / NRW**) through underground leaks, broken meters, and billing glitches.  
On a busy night shift:
1. **Crews are scarce:** Only **1 crew (`CREW-N1`, 2 job slots max)** is on duty; `CASE-WO-8831` already holds 1 slot, leaving **1 free slot**.
2. **Data is messy:** Only `3/8` areas have pressure sensors, complaints mix **Bangla / English / Banglish** with duplicates and vague locations (`"Mirpur"`), and bad CSV rows arrive.
3. **Mistakes are costly:** Sending an excavation team for a billing typo or fake rumor burst wastes a whole shift — and pretending stale sensors are fresh misleads operators.

**Our rule:** *Support humans with clear evidence and confidence — never auto-dispatch, never accuse theft, never hide stale data.*

---

## 2. How the System Works (4 Simple Steps)

```text
  1. Clean & Check Data  ──►  2. Four Specialists Score  ──►  3. Policy Combines Them  ──►  4. Human Decides & Audits
   (ingest + 27d base)        (Temporal, Hydraulic,          (Conflict + Stale gates      (UI Queue + Case workflow
                               Reports, Impact)               + Crew limits + বাংলা)       assign → ack → close)
```

### Step 1 — Data Intake & Protection (`app/ingest.py`, `app/extend_history.py`)
* **Rejects junk at the door:** All `6` corrupted rows in `invalid_ingest.csv` (negative usage, bad dates, unknown zone IDs/flags) are blocked and logged without crashing valid data.
* **Extends short history safely:** Starter data only covers `1–4` days (with active leaks already happening). We generated **27 earlier clean days** (`2025-11-01..27`, `216` synthetic rows, `SEED=42`, tagged `is_synthetic=1`) so the detector learns what "normal" looks like without contaminating real data.
* **Zero answer-key leakage:** `ground_truth_tag` and `holdout_injection.csv` are isolated in separate offline tables and never seen by the live scoring code.

### Step 2 — The 4 Intelligence Roles (`roles/`)
Each DMA gets scored independently by 4 CPU-only specialists:
1. **Night-Flow Trend (`temporal`, 38%):** Checks if overnight water flow jumped vs the 27-day normal using robust median/MAD + CUSUM. Spots **billing spikes** (`metered > inflow`) and **hot-weather surges** separately from physical leaks.
2. **Pressure & Open Work (`hydraulic`, 17%):** Checks pressure drop (`kPa`) and overdue work orders. If a zone has no sensor (`5/8` DMAs), it honestly says *unavailable* instead of faking a score.
3. **Citizen Complaints (`reports`, 22%):** Reads Bangla, English, and Banglish (`ধানমন্ডি ২৭ = Dhanmondi 27`), groups duplicate posts within 6 hours via MinHash + meaning, and quarantines vague (`"Mirpur"`) or negated (`"জলাবদ্ধতা না পানি নেই"`) posts so rumors don't inflate priority.
4. **People & Crew Impact (`impact`, 23%):** Weighs population, pipe length, hospitals/clinics/schools, estimated water loss, and checks how many `CREW-N1` slots are free right now against scenario time (`meta.as_of`).

### Step 3 — Honest Policy Fusion (`app/fusion.py`)
Combines the 4 scores **without inflating weights when a sensor is missing**, then applies safety rules:
* **Billing glitch (Scenario A):** Score capped low, flagged *Billing artifact — review only (no crew)*.
* **Rumors vs quiet meters (Scenario B):** Confidence cut in half, forces **Verification-first (acoustic check before digging)**.
* **Dead/stale pressure sensors (Scenario C):** Keeps last known readings with their **original timestamps**, freezes rank positions, lowers confidence, and marks *Review needed* — without affecting live zones.
* **Both heat & leak (Scenario D):** Writes a multi-cause brief explaining both signals clearly.

### Step 4 — Operator Desk & Case Workflow (`app/ui/index.html`, `app/cases.py`)
* **Clean Dark/Light UI + `EN | বাংলা`:** Ranks all `8` DMAs (never drops zones missing map polygons), explains *why* in plain language + 4-color bar, and shows ambiguous reports and rejected CSV rows in dedicated tabs.
* **Human ownership:** Every action (`Create Case -> Assign CREW-N1 -> Acknowledge -> In Progress -> Escalate -> Close`) requires an operator role, tracks `case_audit`, and automatically frees `CREW-N1`'s slot when closed.
* **Safe wording:** `app/safe_language.py` blocks words like `"theft"` or `"close valve"` in both English and Bangla.

---

## 3. Live Demo Cheat Sheet (What Each Button Shows)

| Button in Bottom Bar | What Happens (Say This to Judges) |
|---|---|
| **Reset** | Loads clean baseline (`8` DMAs, `1` free `CREW-N1` slot, `6` blocked CSV rows visible in **Rejects**). |
| **A · Billing spike** | `DMA-JTR-002` gets negative apparent loss (`-150 kL`). System catches it as a **billing artifact** — does **not** waste a field crew. |
| **B · Report flood** | `DMA-DHN-003` gets `10` mixed BN/EN complaints while meters stay flat. System deduplicates them (`4` unique), quarantines the `না` negation in **Ambiguous**, cuts confidence, and asks for **verification first**. |
| **C · Stale pressure** | `GUL-014` goes **stale (`208m`)** and `MDP-007` goes **offline (`475m`)**. Original timestamps stay untouched, ranks freeze, confidence drops — while live `DHN-003` stays live. |
| **D · Combined** | `MDP-007` detects both a **hot-weather surge** and an **active night-flow jump** across `Dec 2–3`, giving a multi-cause story. |
| **E · Closure** | Closes `WO-8831` / `CASE-WO-8831` (keeping `crew_lead_night` ownership in **Audit**), ingests normal meter readings for `GUL-014`, frees `CREW-N1`'s slot, and re-ranks the queue. |
| **Fault Buttons** | Turning **Reports / Model / DB** `DOWN` keeps the dashboard running (`HTTP 200`), clearly showing missing signals or cached read-only snapshot (`stale_snapshot`). |

---

## 4. Key Numbers to Keep Handy
* **Throughput / Load Test:** `403.8 req/s` on `/queue` across `2,000` requests (`c=30`), `p50 = 53.25 ms`, `p95 = 190.45 ms`, **`0.0%` errors**.
* **Fast Reset:** Clean DB wipe + reload + 216 synthetic rows takes **`0.42s`** (`python -m app.ingest --reset`).
* **Ablation Proof:** Faulting any one of the 4 roles measurably changes priority scores/rankings (verified in [roles_evidence.md](roles_evidence.md)).
* **Zero Cloud / Zero GPU:** Runs locally or in Docker (`compose.yaml` + `Dockerfile`) with live `/health` and Prometheus `/metrics`.
