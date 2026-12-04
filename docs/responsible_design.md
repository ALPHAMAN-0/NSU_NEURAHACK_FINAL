# Responsible Design & Human-in-the-Loop Guardrails

> **Enforced programmatically in [../app/safe_language.py](../app/safe_language.py) and [../app/fusion.py](../app/fusion.py)**

---

## 1. Hard Operational Boundaries (PS §§3, 15)
The platform is an **advisory decision-support tool**, never an autonomous enforcement engine:
* **No Theft / Fraud Verdicts (Bilingual EN + BN Guard):** Prohibited English and Bengali phrases (`theft`, `stolen`, `fraud proven`, `guilty`, `illegal use`, `চুরি প্রমাণ`, `অবৈধ প্রমাণিত`, `ভালভ বন্ধ`, `বিল পরিবর্তন`) are enforced by `app/safe_language.py` (`assert_safe_text()` in tests and non-raising runtime fallback `ensure_safe_text()` in `fusion.py`). `work_orders.type = "illegal_connection_review"` is surfaced explicitly as *"Unaccounted connection review (needs verification — not a finding)"*.
* **No Punitive / Autonomous Physical or Billing Actions:** The system never adjusts customer billing, suspends service, controls physical valves, or auto-dispatches field crews.
* **Mandatory Uncertainty Hedging & Metric-Bound Bangla Alerts:** Every English and Bengali operator alert (`next_step` & `alert_bn`) requires explicit uncertainty hedging (`suspected`, `needs verification`, `unusual pattern`, `review`, `সন্দেহ`, `যাচাই`, `নিশ্চিত নয়`) and cites stored metrics rather than ungrounded prose, while naming the human owner (`control_room_coordinator`, `crew_lead_night`, `nrw_analyst`).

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
