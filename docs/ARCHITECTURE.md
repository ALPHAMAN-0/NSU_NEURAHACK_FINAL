# Architecture — Water Loss & Leak Prioritization Command Platform

> Branch `three` · Team `RED_APPLE` · NeuraHack 2026 Final
> **Status:** design of record. Nothing in this file is implemented yet.
> Every claim marked **[measured]** was verified by running code against the real
> `Data_Pack` on 2026-12-04; the numbers are reproducible and the verification
> commands are listed in `docs/VERIFICATION.md`.

---

## 0. The one-sentence product

> A control-room application that ranks which water zone deserves the crew next,
> explains its reasoning with inspectable evidence, refuses to act when the data
> does not support it, and keeps an auditable record of every case.

---

## 1. Design constraints that shaped everything

These are hard. They are not preferences.

| # | Constraint | Source | Consequence |
|---|---|---|---|
| C1 | **All 10 JSON schemas describe a single row** (`type: object`, no `items`) — even for CSVs | **[measured]** | Schema validation is applied **per row**, never per file |
| C2 | `DMA-XXX-999` **passes** the `dma_master` pattern regex | **[measured]** | Schema validation alone is insufficient → **referential integrity** check required |
| C3 | 5 of 8 DMAs have **exactly 1** metric row | **[measured]** | A 28-day baseline is impossible on starter data → the extension generator is **mandatory**, not optional |
| C4 | `ground_truth_tag` must never enter runtime features | statement §12 | Offline validation harness reads it; production code must not. Enforced by a test. |
| C5 | `illegal_connection_review` is a **review category**, never a finding | schema + §3/§15 | Accepted on ingest; rendered as a neutral label; never as a verdict |
| C6 | Docker is **not installed** on the build machine | **[measured]** | Ship compose (rubric requires it) **and** a native launcher; compose build is unverifiable locally and is labelled as such |
| C7 | The rubric scores **fallback ranker**, **per-DMA degraded mode** and **no-auto-dispatch** separately | §16 vs §10 | §10 asks for one failure demo; the rubric wants three. Build all three. |
| C8 | Three teammates build the **whole platform independently** | team model | Branch `three` must be **self-contained**. No runtime or import dependency on `origin/one`. |
| C9 | Demo must survive venue wifi | inference | **Zero CDN, zero external network calls** at runtime. Map rendered from local geojson. |

### Measured findings that changed the design

**F1 — The illustrative §8 card is fully reconstructible, so it is the UI contract.**

| Card field | Measured source |
|---|---|
| `WO-8831 open 13d` | opened 2025-11-18T08:00Z → **13.4 d** at platform-now ✓ |
| `NRW band 42-55 kL/day` | **exactly** the 11-29 / 11-30 apparent-loss values (42, 55) ✓ |
| `clinic within 400m` | SITE-001 clinic is **147 m** from the DMA centroid ✓ |
| `+18% vs 28d baseline` | needs the extension generator |
| `7 reports in 6h` | starter data has only **3 reports in 9 min** → needs generated report history |

**F2 — Two physically different leak signatures must not be conflated.**

| DMA | Night flow | Signature |
|---|---|---|
| `DMA-GUL-014` | 18.2 → 19.1 → 19.8 → **21.5** (strictly increasing, +4.9/+3.7/+8.6 %/day) | **progressive / incipient** leak; metered flat ≈ 700; loss 4.76 → 9.25 % |
| `DMA-MDP-007` | 15.0 → 15.2 → **22.8** (+56 % in one day) | **abrupt onset**; metered flat; loss 1.79 → 22.38 % |

A z-score over four trending points is meaningless. This is the strongest
argument for the extension, and it is why the temporal role reports a
*signature*, not just a score.

**F3 — char n-gram TF-IDF alone FAILS Scenario B.** **[measured]**

| Pair | TF-IDF cosine |
|---|---|
| `ধানমন্ডি ২৭-এ পানি নেই` vs `Dhanmondi 27 no water` | **0.00** |
| `চাপ একদম কম` vs `low pressure dhanmondi` | **0.00** |
| `help dhanmondi water` vs `Dhanmondi 27 no water` | **0.66** ← *false merge* |

Cross-lingual similarity is zero, and a generic plea merges into the no-water
outage. Since Scenario B is demo-picked and rubric-scored, the citizen role is
**two-stage**: a symptom lexicon (BN + EN + Banglish) first, then TF-IDF
*within* each symptom tag. A validated lexicon yields:
`no_water` (6) · `low_pressure` (2) · `dry_line` (1) · `flooding` (1) ·
`generic_help` (1).

**F4 — Gazetteer ambiguity is token-level, not exact-alias.** **[measured]**
Exact-alias collisions = **0**. Collisions are `mirpur` / `মিরপুর` →
`MDP-007`+`MDP-019`, and `road` → `BRD-005`+`DHN-003`.
Resolution order: **longest-alias match → unique token → ambiguous (review)**.

**F5 — Only one crew is dispatchable.** **[measured]** At platform-now
`2025-12-01T18:00Z`: `CREW-N1` (acoustic, available, max 2 jobs) is the only
crew on shift. `CREW-N2` (excavation) is busy; all day crews are off-shift.
`CREW-N1` and `CREW-N2` **share** `assignee_role = crew_lead_night`, so a role
alone cannot identify a crew — `crew_type` must be matched too.
⇒ **at most 2 DMAs can receive a crew tonight**; everything below rank 2 needs
an explicit *"no crew this shift"* state.

---

## 2. System shape

```
                       ┌──────────────────────────────────────────────┐
   Data_Pack/          │                INGEST                       │
   samples/  ─────────▶│  schema validation (PER ROW, C1)             │
   scenarios/ ────────▶│  + referential integrity vs dma_master (C2) │
   (CLI / API /        │  + quirk normalisation (Q-01 … Q-08)         │
    file watcher)       │  + history extension generator (C3)         │
                       │  → REJECT LOG (reason code + row no.)        │
                       └───────────────────┬──────────────────────────┘
                                           │  SQLite (single file)
                                           ▼
              ┌────────────────────────────────────────────────────────┐
              │              4 INTELLIGENCE ROLES                      │
              │  each → RoleSignal{score, confidence, evidence[],      │
              │                     degraded, patterns[]}              │
              │                                                        │
              │  ┌──────────────┐ ┌──────────────┐ ┌───────────────┐  │
              │  │ temporal_nrw │ │hydraulic_str │ │ citizen_nlp   │  │
              │  │ stats/CUSUM  │ │ ess + rules  │ │ 2-stage NLP   │  │
              │  └──────┬───────┘ └──────┬───────┘ └───────┬───────┘  │
              │         │                │                 │          │
              │         │        ┌───────┴────────┐        │          │
              │         │        │  impact_ranker │        │          │
              │         │        │  crew/SLA/IC   │        │          │
              │         │        └───────┬────────┘        │          │
              └─────────┼────────────────┼─────────────────┼──────────┘
                        └────────────────┴─────────────────┘
                                           ▼
              ┌────────────────────────────────────────────────────────┐
              │            FUSION POLICY  (dedicated layer)            │
              │  · conflict detection      · per-DMA degradation      │
              │  · confidence cap          · review_required          │
              │  · safe next step          · rules-only FALLBACK      │
              └───────────────────┬────────────────────────────────────┘
                                  ▼
              ┌────────────────────────────────────────────────────────┐
              │        FUSED ASSESSMENT  (one record per DMA)          │
              │  rank · priority_score · confidence · review_required  │
              │  risk_patterns · conflicts · factor_breakdown          │
              │  role_signals[] · evidence[] · data_state · alert_bn   │
              └──────┬─────────────────────────────────┬────────────────┘
                     ▼                                 ▼
      ┌──────────────────────────┐      ┌───────────────────────────────┐
      │   OPERATOR UI (vanilla   │      │  CASE WORKFLOW + AUDIT       │
      │   JS, no build step)     │      │  assign→ack→escalate→close   │
      │  queue · evidence drawer │      │  append-only event log       │
      │  map · scenario bar      │      │  audit export                │
      └──────────────────────────┘      └───────────────────────────────┘
                     │                                 │
                     └───────────────┬─────────────────┘
                                     ▼
              ┌────────────────────────────────────────────────────────┐
              │  OBSERVABILITY  ·  structured JSON logs (fusion + case │
              │  events, PII-redacted at the logging layer)  ·  /health│
              │  /metrics (Prometheus text)  ·  latency histogram     │
              └────────────────────────────────────────────────────────┘
```

---

## 3. Module-by-module

### 3.1 `app/ingest/` — validation & loading

| File | Responsibility |
|---|---|
| `schema.py` | Wraps `jsonschema`. **Per-row** validation (C1). Normalises CSV → JSON shape before validating: `data_quality_flags` split on `|` (Q-01), `""` → `null`. |
| `referential.py` | Checks `dma_id ∈ dma_master` (C2), `sensor_id`/`wo_id` cross-references, `landmark_gazetteer.dma_id` consistency. |
| `loader.py` | Reads all eight baseline files (DAT-01) + geojson (DAT-02). Emits typed records. |
| `rejects.py` | Rejection log: **reason code + row number + field**, never the full raw row (OPS-09). |
| `quirks.py` | The eight known quirks, each a named function with its own unit test. |
| `generator.py` | **History extension** (C3). Seeded, deterministic, per-DMA. |
| `scenarios.py` | Replay of A–E. Idempotent; `reset-baseline` restores the starter state. |

**Rejection reason codes** (one per `invalid_ingest.csv` row — a ready-made test):

| Row | Reason code |
|---|---|
| `metered_consumption_kl = -50.0` | `VALUE_NEGATIVE` |
| `ts = not-a-timestamp` | `TIMESTAMP_INVALID` |
| `DMA-XXX-999` | `DMA_UNKNOWN` *(passes the pattern — caught only by C2)* |
| `data_quality_flags = unknown_flag` | `FLAG_NOT_IN_ENUM` |
| `metered_consumption_kl = abc` | `VALUE_NOT_NUMERIC` |
| empty `dma_id` | `REQUIRED_FIELD_MISSING` |

### 3.2 `app/ingest/generator.py` — the extension (highest-risk module)

**Why it exists.** 5 of 8 DMAs have one metric row. A 28-day baseline — which
the §8 card cites and the temporal role needs — cannot be computed without it.

**Hard constraint (verified against Scenario E).** `DMA-GUL-014`'s generated
pre-leak night-flow band must be **18.2 – 19.8 kL/h**, because Scenario E
normalises it to **18.9** and the demo must show the zone returning to normal
*inside* its own historical band. A generator that put GUL-014's baseline
anywhere else would silently break the Scenario E replay.

**Rules.**
- Every DMA gets a per-DMA anchor: `median` night flow and `mean` loss ratio of its starter rows (or, for single-row DMAs, a level derived from `population_est`/`pipe_km_est`).
- **Shape:** weekday/weekend seasonality + a slow drift + small bounded noise, all from one seeded RNG (`numpy.random.default_rng(SEED)`), so two runs are byte-identical.
- **Invariant enforced by assertion:** `night_flow_kl_h < inflow_kl / 24` in every generated row (RDM-06).
- **Original rows are never modified** (NO-11, DAT-07). Generated rows carry `source = "generated_baseline"` and `generator_version`; originals carry `source = "starter_pack"`. The distinction is queryable and is what the data note reports.
- A labelled **leak-onset generator** is available for scenarios, producing the two measured signatures (progressive ramp and abrupt step) — used to validate the temporal role, never to score it in production.
- Historical **citizen reports** are also generated, so the `7 reports in 6h` field on the §8 card has a real basis.

**Acceptance test.** After generation + Scenario E replay, `DMA-GUL-014` must: drop out of the top 2, show night flow **18.9**, show apparent loss **38.0 kL/day**, and show `WO-8831` closed in the audit with `assignee_role` preserved.

### 3.3 `app/roles/` — the four rank-affecting roles

Every role has the same contract, so fusion can treat them uniformly and the UI can render them generically:

```python
RoleSignal(
    role: str,            # "temporal_nrw" | "hydraulic_stress" | "citizen_nlp" | "impact_ranker"
    dma_id: str,
    score: float,         # 0..1  how strongly this role says "look here"
    confidence: float,    # 0..1  this role's own certainty  (≠ score)
    patterns: list[str],  # named risk patterns detected
    evidence: list[Evidence],   # every claim traceable to a stored field
    metrics: dict[str, float],  # role-specific numbers for the factor bars
    degraded: bool,
    degrade_reason: str,
)
```

**`temporal_nrw`** — per-DMA 28-day baseline of night flow; CUSUM on night flow;
apparent-loss ratio z-score; **signature classifier** separating
`physical_loss_suspected` (night flow up **and** loss widening) from
`billing_artifact` (`billing_batch` flag, or metered up while inflow flat ⇒ loss
goes **negative**) from `demand_surge` (metered **and** inflow up together,
night flow flat). Reports the *signature* (progressive vs abrupt), per F2.
**Never** reads `ground_truth_tag` (C4).

**`hydraulic_stress`** — open pressure events and severity; pressure vs demand;
work-order age and SLA remaining; critical-site proximity (haversine from the
DMA centroid); **per-DMA sensor freshness**. When a sensor is stale or offline
this role returns `degraded=True` with the age in minutes — it lowers its own
confidence rather than silently scoring.

**`citizen_nlp`** — two-stage (F3):
1. **Symptom lexicon** (BN + EN + Banglish) → `no_water`, `low_pressure`, `dry_line`, `flooding`, `generic_help`.
2. **Within-tag TF-IDF clustering** (char n-grams) → dedup clusters, so identical and near-identical posts collapse.
Plus `duplicate_of` links (Q-02), gazetteer resolution **longest-alias → token → review** (F4, RDM-11), and reporting of `raw_count` vs `deduped_count` so a viral flood is never counted as many problems.

**`impact_ranker`** — multi-criteria score under real constraints: critical sites weighted `hospital > clinic > school`, NRW band, SLA remaining, `priority_hint`, population served, and **crew availability** from `crews.csv` (F5). Recommends the safe next step matched to `crew_type`. Also serves as the **fallback ranker** for RES-01.

### 3.4 `app/fusion/policy.py` — the dedicated policy layer

This is where the 25 rubric points live. It is **not** a weighted average.

```
for each DMA:
    roles      = run all non-down roles
    conflicts  = detect(roles)                     # see below
    score      = combine(roles)                    # weighted, but with conflict damping
    confidence = combine_confidence(roles)         # then CAPPED
    review     = confidence < FLOOR or any conflict or any degradation
    next_step  = policy.next_step(roles, conflicts, crew_state)
```

**Conflict rules** (the ones the statement names, plus the measured ones):

| Condition | Detected by | Effect |
|---|---|---|
| **Reports spike, SCADA flat** (Scenario B) | citizen score high **and** temporal/hydraulic scores low | `pattern = report_driven_unverified`; next step = **verification-first, do not excavate**; hydraulic confidence lowered; overall confidence **capped**; `review_required = true` |
| **Billing artifact** (Scenario A) | `billing_batch` flag or metered↑ while inflow flat ⇒ loss < 0 | `pattern = billing_artifact`; physical-loss urgency suppressed; route to meter audit, not excavation; confidence lowered on the metered signal only |
| **Demand surge** (Scenario D) | metered↑ **and** inflow↑ together, night flow flat | `pattern = demand_surge`; not a leak on its own; documented false positive |
| **Multi-cause** (Scenario D) | leak signature **and** surge signature both present | dual-cause narrative, both patterns named, confidence reduced (a mixed cause is a weaker diagnosis) |
| **Stale / offline feed** (Scenario C) | sensor `feed_status != live` | per-DMA degradation; that DMA's hydraulic weight frozen/damped; confidence capped by staleness age (208 min / 475 min); `review_required = true`; UI shows "rank frozen <ts>" |
| **Role down** (RES-05) | role disabled by fault injection | remaining roles fused; **the gap is surfaced in the UI**, not hidden |
| **All models down** (RES-01) | model service unavailable | rules-only **fallback ranker** + `review_required = true` on everything |

**Confidence is separate from priority.** `priority_score` orders the queue;
`confidence` gates action. Low confidence ⇒ human review, never auto-dispatch
(NO-05, RES-03).

**Proposed thresholds** — these are *our policy choices* and will be documented as such:

| Constant | Value | Rationale |
|---|---|---|
| `CONF_FLOOR` | 0.35 | below this, no auto-dispatch |
| `CONF_DEGRADED` | 0.60 | at/below this, degraded badge |
| report-vs-metrics conflict cap | 0.45 | Scenario B |
| stale-feed cap (scaled by age) | 0.35 – 0.60 | Scenario C |

### 3.5 `app/api/` — FastAPI backend

| Route | Purpose |
|---|---|
| `GET /health`, `GET /ready` | liveness / readiness, upstream status |
| `GET /metrics` | Prometheus text: request latency histogram, ingest rejects, fusion `review_required` counter, active-case gauge, role-health |
| `GET /api/queue` | **the load-tested path** — the ranked queue with factor breakdown |
| `GET /api/dmas/{id}` | full fused assessment + evidence + alternatives + Bangla alert |
| `GET /api/cases`, `POST /api/cases/{id}/transition` | case workflow with audit |
| `POST /api/cases/{id}/false-positive` | analyst marks a false positive with a reason (USR-04) |
| `GET /api/ingest/rejections` | the reject log |
| `POST /api/scenarios/{a..e}/replay` | idempotent scenario replay |
| `POST /api/scenarios/reset` | back to baseline |
| `POST /api/admin/fault` | fault injection for the resilience demo |
| `GET /api/export/cases` | audit export (DLV-13) |

Every response carries `policy_version` and `pipeline_version` (DLV-12).

### 3.6 `app/ui/` — operator UI

**Vanilla JS + CSS. No build step, no npm, no CDN.** Rationale: the rubric
rewards a working queue with visible factors, evidence and audit — not component
architecture — and a Vite/npm toolchain is pure demo-day risk against C9 and
the 7-hour clock.

Panels:
1. **System banner** — ingest status, per-DMA sensor freshness pills, crew capacity, scenario replay bar.
2. **Ranked queue** — one row per DMA: rank, score, confidence badge, `review_required` pill, per-role factor bars, next step.
3. **Evidence drawer** — click a DMA: every number with its source field, **where signals disagree**, **alternatives considered and ruled out**, what humans still decide, and a **Bangla alert** (BN + EN) built only from stored values.
4. **Map** — SVG rendered from `dma_boundaries.geojson` (polygons for the 2 DMAs that have them) **plus centroid markers for the other 6**, with critical-site pins and report dots.
5. **Cases** — list, detail, assign (respecting crew limits), acknowledge, escalate, close with resolution code, full audit trail.
6. **Observability** — live metrics and recent structured log events.

---

## 4. Data contracts

The **single fused assessment record** is the spine: the queue, the evidence
card, the case detail and the audit all render from it. This is what makes
"≥3 roles that all affect rank" visibly true.

```jsonc
{
  "dma_id": "DMA-GUL-014",
  "rank": 2,
  "priority_score": 0.78,
  "confidence": 0.62,
  "review_required": true,
  "review_reason": "pressure feed stale 208 min",
  "risk_patterns": ["night_flow_uplift", "report_cluster", "long_open_work_order"],
  "next_step": "Acoustic survey — verify before excavation",
  "next_step_reason": "CREW-N1 is the only available crew (max 2 jobs); suspected loss needs acoustic verification, not excavation.",
  "conflicts": [ { "kind": "report_vs_metrics", "detail": "..." } ],
  "degraded": true,
  "degraded_roles": ["hydraulic_stress"],
  "factor_breakdown": [ { "role": "temporal_nrw", "score": 0.81, "weight": 0.30, "contribution": 0.24 }, ... ],
  "role_signals": [ { "role": "...", "score": 0.0, "confidence": 0.0, "evidence": [ ... ], "degraded": false } ],
  "evidence": [ { "key": "night_flow_vs_baseline", "label": "Night flow vs 28d baseline", "value": "+13.8%", "detail": "21.5 kL/h vs baseline 18.9 kL/h", "source": "dma_metrics" } ],
  "data_state": { "pressure_feed": "stale", "last_live_at": "2025-12-01T14:32:00Z", "age_minutes": 208 },
  "suggested_owner_role": "crew_lead_night",
  "alert_bn": "…"
}
```

**Every `evidence[].value` must be traceable to a stored field.** A lint test
asserts that no evidence value appears in the output that does not appear in
the ingested data — this is the mechanical form of NO-09 ("do not invent
readings").

---

## 5. Storage

SQLite, one file, WAL mode. Tables:

`dma_master` · `dma_metrics` (with `source` column: `starter_pack` | `generated_baseline` | `scenario_overlay`) · `citizen_reports` · `work_orders` · `pressure_events` · `critical_sites` · `crews` · `landmark_gazetteer` · `ingest_rejects` · `cases` · `case_events` (append-only) · `fusion_events` · `feed_status`.

Why SQLite: zero-install, single file, trivially reproducible on a clean
machine (C6), and it satisfies the "DB/cache issue → cached snapshot or
degraded read-only UI" resilience case (RES-04) via a read-only fallback.

---

## 6. Observability, resilience, deployment

**Logs.** Structured JSON. Every fusion decision, confidence cap, conflict
detection and case transition is an event. **PII redaction happens in the
logging layer** (one filter), not at call sites — citizen report text is the
PII vector. Report text is never logged raw.

**Metrics** (`/metrics`, Prometheus text format): request latency histogram,
ingest rows accepted/rejected by reason, fusion `review_required` counter,
active cases gauge, per-role health.

**Resilience demos** (all one-click, all rubric-scored):

| # | Demo | Behaviour |
|---|---|---|
| R1 | Stop the model service | fallback ranker + manual review flag on every row |
| R2 | Feed `invalid_ingest.csv` | 6 rows rejected with 6 distinct reason codes, logged, state untouched |
| R3 | Low confidence | human review, **no auto-dispatch** |
| R4 | Scenario C | per-DMA degraded mode; DHN-003 stays normal while GUL-014/MDP-007 degrade |
| R5 | Disable one role | remaining roles fused, gap surfaced in the UI |

**Deployment.** `docker compose up` (one command, rubric requirement) **and**
`python -m app.run` / `start.ps1` (native, since Docker is unavailable on the
build machine). Health check documented. Dockerfiles are written and
lint-checked, but **the compose build is not verifiable locally** — the docs
will say exactly that rather than claim it works.

**Load test.** `scripts/load_test.py` against `/api/queue` — the path the
coordinator actually uses. Stepped concurrency (10 / 25 / 50), reporting
p50 / p95 / p99, RPS and error rate. Real measured numbers go into
`docs/LOAD_TEST_REPORT.md`; nothing is estimated.

---

## 7. Build sequence

Ordered by **risk**, not by convenience. Phases 1–2 are the two things that can
still invalidate the design.

| Phase | Deliverable | Gate |
|---|---|---|
| **1** | Extension generator | GUL-014 baseline band = 18.2–19.8; `night_flow < inflow/24` on every row; two runs byte-identical; Scenario E's 18.9 lands inside the band |
| **2** | Strict ingest + reject log + SQLite | all 6 invalid rows rejected with 6 distinct codes; starter rows unchanged; `holdout_injection` self-test passes (BRD-005 leak detected, UTT-011 control not flagged) |
| **3** | 4 roles + fusion | the §8 card reproduces field-for-field; Scenario A artifact correctly suppressed; D gives a dual-cause narrative |
| **4** | API + UI | queue renders with factor bars; evidence drawer shows conflict + alternatives; case transition + audit work |
| **5** | Scenario replay B and C (+E, A, D) | **B**: 10 raw → deduped, verification-first, capped confidence. **C**: per-DMA degradation with ages. **B+C stacked on one baseline** (EVT-06). |
| **6** | Resilience + deploy + load test + docs | 5 resilience demos; compose + native launcher; measured load-test numbers; data note, architecture diagram, responsible-design note |
| **7** | Polish | rubric line-by-line self-check against the teammate's ID matrix |

**Gate discipline:** phase N+1 does not start until phase N's gate passes. The
UI is not started until ranking and confidence caps are correct — cosmetics are
the last thing that should consume the clock.

---

## 8. Documentation deliverables

| File | Rubric item |
|---|---|
| `README.md` | setup, one-command run, Data_Pack load, health check, scenario guide |
| `docs/ARCHITECTURE.md` | this file — DLV-03, DLV-14 |
| `docs/DATA_NOTE.md` | how history was generated, assumptions, limitations, holdout results — DAT-09, EXP-05 |
| `docs/RESPONSIBLE_DESIGN.md` | human-review boundaries, false positives (billing spike, demand surge), safe wording — DLV-06, GRD-05 |
| `docs/LOAD_TEST_REPORT.md` | method + measured latency/errors — OPS-06, DLV-09 |
| `docs/RESILIENCE.md` | the five demos, how to reproduce each — DLV-08 |
| `docs/RUBRIC_SELFCHECK.md` | line-by-line check against the teammate's ID matrix |

---

## 9. Explicit non-goals

- No production SCADA/CIS integration, no organizer simulator (NO-14).
- No autonomous shutoff, no billing action, no punitive automation (NO-02, NO-03, NO-06).
- No fraud/theft verdicts; `illegal_connection_review` is a review label only (NO-01, NO-15).
- No notebook-only submission — the UI is the deliverable (NO-12).
- No research-grade hydraulics simulation — effort belongs in the platform (statement §12).
- No CDN, no external network call at runtime (C9).
- No dependency on `origin/one` at runtime or import time (C8).

---

## 10. Open decisions

| # | Decision | Current stance | Needs |
|---|---|---|---|
| 1 | Confidence thresholds | `CONF_FLOOR=0.35`, `CONF_DEGRADED=0.60`, conflict cap `0.45` | confirmation that these are acceptable to present as our policy |
| 2 | Rank freezing | **Do not freeze the score.** Recompute from retained last-known values, lower confidence, show "rank frozen <ts>". Freezing the score risks presenting a stale number as current. | confirm |
| 3 | Ship 4 roles or 3 | **4.** Then "one role down" still leaves ≥3 (AMB-01) and the impact ranker doubles as the fallback ranker (RES-01). | confirm |
| 4 | UI stack | vanilla JS, no build step | confirm |
| 5 | Scenario coverage | build all five; B and C are the rehearsed pair | confirm |
