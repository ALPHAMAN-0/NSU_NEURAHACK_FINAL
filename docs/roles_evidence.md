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
  * **Fault Resilience:** `reports=down` surfaces `gaps=["reports"]` while preserving 24h DB report counts; `model=down` serves deterministic degraded fallback (`HTTP 200`, `review_required=True`); `db=down` serves cached snapshot (`HTTP 200`, `stale_snapshot=True`, `/health` `200 degraded`, `POST /cases` `503`).
  * **Bilingual Operator Alerts (`alert_bn`):** Verified non-empty, metric-bound (digits + stored baseline ratio + feed status), and compliant with `HEDGE_BN_RE` / `BANNED_BN_RE`.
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
