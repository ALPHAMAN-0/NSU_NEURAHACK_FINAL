# Architecture — Water Loss & Leak Prioritization Command Platform

> **Team RED_APPLE** · CPU-Only Decision-Support System (`policy_version = fusion-1.0`)

---

## 1. End-to-End Architecture Diagram

```text
  Data_Pack/ (schemas/, samples/, scenarios/ A–E)
         │
         ▼
  [app/ingest.py]  ──► Schema validate (jsonschema Draft 2020-12 + ISO date-time + DMA ref check)
         │             Quirk normalize (| flags, literal "null", BN digits ২৭→27, light_canon)
         │             Strip ground_truth_tag ──► offline_labels / offline_holdout (ISOLATED)
         │             Bad rows ──────────────────► ingest_rejections (row-level log, no batch crash)
         ▼
  [app/extend_history.py] ──► Pre-event 27d baseline (`2025-11-01..27`, SEED=42, is_synthetic=1)
         │
         ▼
  [SQLite WAL (app/db.py)] ──► `meta.as_of` scenario clock, `dmas`, `observations`, `dma_flags`,
         │                     `pressure_events`, `pressure_status`, `reports`, `work_orders`,
         │                     `crews`, `landmark_aliases`, `critical_sites`, `cases`, `case_audit`
         │
         ├───────────────────┬───────────────────┬───────────────────┐
         ▼                   ▼                   ▼                   ▼
  [roles/temporal]    [roles/hydraulic]   [roles/reports]     [roles/impact]
  • Pre-event median  • pressure_events   • BN/EN/Banglish    • Clipped domain factors
    & MAD (floor)       severity + kPa      canon + BN digits   (pop, pipe, sites, SLA)
  • Robust z (±8)     • Night-flow vs     • duplicate_of +    • Recurring shift check
  • CUSUM shift         pressure check      MinHash + axis      vs `meta.as_of`
  • Billing artifact  • Open WO age         dedup in 6h       • Greedy capacity alloc
  • Heat surge (D)    • Reads staleness   • "Mirpur"/না guard   (`CREW-N1`, max 2/shift)
         └───────────────────┴───────────────────┴───────────────────┘
                                       │
                                       ▼
                           [app/fusion.py (pure fuse)]
                           • Fixed weight denominator (gaps NOT renormalized away)
                           • Coverage penalty: conf *= (n_avail / 4)^0.5
                           • Conflict policy: reports↑ & SCADA flat → verification-first
                           • Scenario C gate: per-DMA stale/offline → rank_snapshots freeze
                             + separate feed_age_min, obs_age_min, flag_ts
                           • Bilingual safe-wording guard (`app/safe_language.py`) + `alert_bn`
                                       │
                                       ▼
                     [Materialized `fusion_decisions` + In-Memory `_QUEUE_CACHE`]
                                       │
         ┌─────────────────────────────┼─────────────────────────────┐
         ▼                             ▼                             ▼
  [FastAPI (app/api.py)]     [Operator UI (app/ui/)]       [Observability & Resilience]
  • GET /queue (_QUEUE_CACHE)• Ranked queue + owner col    • GET /health (per-component)
  • GET /dma/{id}            • EN / বাংলা alert toggle     • GET /metrics (Prometheus)
  • POST /cases (+audit/409) • Ambiguity & Rejects tabs    • JSON event logs (PII-safe)
  • POST /admin/replay       • Scenario A–E + Reset        • POST /admin/fault (db/role)
```

---

## 2. Key Design Decisions
1. **Materialized Queue (`fusion_decisions` + `_QUEUE_CACHE`):** Role computation runs on startup, ingest, replay, case transitions, and fault toggles—not inside `GET /queue`. `GET /queue` serves directly from the in-memory `_QUEUE_CACHE` (`0` SQLite read/write lock contention on hot paths), sustaining `403.8 req/s` (`0.0%` errors across `2,000` concurrent requests).
2. **Scenario Clock (`meta.as_of`):** All staleness (`applied_at - last_live_at`), observation age (`as_of - obs_ts`), report recency (`24h`), and crew shift windows (`16:00–02:00` UTC recurring) are evaluated strictly against `meta.as_of`, never `datetime.now()`.
3. **Zero Silent Gap Renormalization:** 5 of 8 DMAs lack `pressure_events`. `fusion.py` keeps the denominator fixed across all 4 roles, marks missing/faulted roles in `gaps`, and discounts confidence by `(n_available / 4)^0.5`.
4. **Offline Validation Isolation:** `ground_truth_tag` is stripped at ingest into `offline_labels`, and `holdout_injection.csv` lives in `offline_holdout`. Production serializers use explicit column allowlists (`OBS_PUBLIC_COLS`) and never `SELECT *`.
