# Solution — NRW Command Platform

**Branch `three` · NeuraHack 2026 AI Hackathon Final**

This document explains **what solution we are submitting**, **why it is shaped
the way it is**, and **how the platform is structured** — module by module,
layer by layer.

It is the entry point for a reviewer who has not seen the project before.
For the specific obligations the problem statement imposes, see
[`RUBRIC_SELFCHECK.md`](RUBRIC_SELFCHECK.md) (where each requirement is
satisfied) and [`RESPONSIBLE_DESIGN.md`](RESPONSIBLE_DESIGN.md) (what the
platform refuses to do). For the data, see
[`DATA_NOTE.md`](DATA_NOTE.md). For the failure behaviour, see
[`RESILIENCE.md`](RESILIENCE.md).

Every number quoted here was **measured** by running the code against the
real Data_Pack. Nothing is estimated.

---

## Table of contents

1. [The problem, in one paragraph](#1-the-problem-in-one-paragraph)
2. [Our solution in one paragraph](#2-our-solution-in-one-paragraph)
3. [The five design decisions that define this solution](#3-the-five-design-decisions-that-define-this-solution)
4. [What the platform actually produces](#4-what-the-platform-actually-produces)
5. [The structure of the platform](#5-the-structure-of-the-platform)
6. [Layer 1 — Ingest](#6-layer-1-ingest)
7. [Layer 2 — The four intelligence roles](#7-layer-2-the-four-intelligence-roles)
8. [Layer 3 — The fusion policy](#8-layer-3-the-fusion-policy)
9. [Layer 4 — The API](#9-layer-4-the-api)
10. [Layer 5 — The operator UI](#10-layer-5-the-operator-ui)
11. [Layer 6 — Observability, resilience and deployment](#11-layer-6-observability-resilience-and-deployment)
12. [How a request flows through the whole platform](#12-how-a-request-flows-through-the-whole-platform)
13. [The repository layout](#13-the-repository-layout)
14. [How to run and verify it](#14-how-to-run-and-verify-it)
15. [What we built that the problem statement did not ask for](#15-what-we-built-that-the-problem-statement-did-not-ask-for)
16. [The honest limits](#16-the-honest-limits)

---

## 1. The problem, in one paragraph

A city water utility watches a set of **DMAs** (district metering areas —
zones where water flows in and is billed out). Somewhere in those zones is
water being lost. The utility cannot simply dig everywhere: crews are scarce,
excavation is expensive and disruptive, and **digging in the wrong place is
worse than not digging at all**. So the operational question is not "where is
the leak?" but **"where should the next crew go, and can we justify it?"**

The difficulty is that the available signals are weak, partial and sometimes
contradictory. The meters may show a loss; the residents may say there is no
water; the pressure sensor may be offline; a social media post may go viral
and generate forty complaints that are all about the same incident. Any one
of these signals on its own is a bad basis for sending a crew. And the cost
of being confidently wrong is very high — a crew dispatched on bad evidence
means an excavation in the wrong street, a night of work, and a loss of trust
in the system the next time a real leak appears.

## 2. Our solution in one paragraph

We built an **NRW Command Platform**: a control-room application that reads
the imperfect signals, **fuses** four independent forms of intelligence into a
single ranked queue, **explains** every ranking with evidence a human can
check, **refuses to act** when the evidence does not support acting, and
keeps an **auditable record** of every case a human opens from it.

The system is a **decision-support platform, not an actuator**. It never
closes a valve, never touches billing, and never dispatches a crew on its
own authority when the evidence is incomplete or contradictory. The two
things it produces — a **priority** and a **confidence** — are deliberately
kept apart, because they answer different questions:

| | Question | Meaning |
|---|---|---|
| **Priority** (0–1) | *Is this worth looking at?* | Orders the queue |
| **Confidence** (0–1) | *Are we sure?* | Gates the action |

A high-priority, low-confidence DMA needs a person. Collapsing both into one
red/green scale is how a dashboard misleads its operator, so the UI colours
by priority and badges by confidence — two channels, never one.

The platform's honesty is engineered, not promised. It has a **rules-only
fallback** when the intelligent path fails, a **cached snapshot** when the
database fails, a **per-DMA degraded mode** when one feed is down, and a
**three-reason review gate** that holds an assessment for a human when the
evidence is low, contradictory, or incomplete. All five of these are
demonstrated by **inducing the failure on a live database and measuring the
response** — see [`RESILIENCE.md`](RESILIENCE.md).

## 3. The five design decisions that define this solution

These are the choices that make this platform *this* platform. Each one was
made for a reason, and each was tested.

### 3.1 The fusion layer is a policy, not a weighted sum

A weighted average is the obvious way to combine four signals. We rejected
it, because a weighted average **cannot express the two situations that
matter most in this domain**:

- **The roles disagree.** If the meter says there is no loss and forty
  residents say there is no water, a weighted average simply produces a
  middling score — as if the contradiction were a fact about the DMA rather
  than a fact about *our data*. The correct behaviour is to say "we do not
  know which story is true" and ask a human.

- **A role could not see its data.** If the pressure feed is offline, the
  hydraulic role has nothing to contribute. Averaging in a zero from a role
  that was *blind* is worse than useless — it looks like a measurement.

So `app/fusion/policy.py` is a **dedicated layer** that does four things a
weighted sum cannot: detect **conflict**, cap **confidence**, detect
**degradation**, and choose a **safe next step**.

**This was a real defect we found and fixed.** The review gate originally
held an assessment on low confidence *or* conflict. But a conflict caps
confidence at 0.45 — **above** the 0.35 floor — and a degraded role caps it
at 0.60 — also above the floor. A gate that only checked the number would
therefore have auto-dispatched Scenario B's report flood and any DMA with a
blind feed, on partial evidence. The gate now has **three independent
reasons**, any one of which is sufficient.

### 3.2 Evidence is traceable to a stored field

Every claim the platform makes can be traced back to the field it came from.
Each evidence item carries a `label`, a `value`, a `detail` and a `source`,
and **there is no LLM in the production path**. Every sentence the operator
reads is built from a stored measurement by template.

This is a deliberate trade. A template explanation cannot be wrong about a
number, because it does not generate numbers. The statement permits an LLM
provided its text cites evidence fields; we removed the failure mode
entirely instead of constraining it.

The UI shows not only the reading the platform chose but the **alternatives
it considered and rejected**, and the **decisions it left to a human**.

### 3.3 The platform degrades loudly and never silently

The statement's guardrail is blunt: *must not show high confidence on stale or
missing data*. We enforce it at three levels:

| Level | Mechanism |
|---|---|
| Per-role | A blind role returns `degraded=True` with a reason, and contributes at a reduced weight |
| Per-assessment | A degraded role caps the whole assessment's confidence at 0.60 |
| Per-decision | A degraded assessment is **always** held for a human, regardless of its number |

And the platform's **mode** (`full` · `degraded` · `cached` · `fallback`)
travels with every API response and appears in the header badge, so the
operator always knows whether they are looking at the intelligent path or a
rescue path.

### 3.4 The history is extended, labelled, and physically constrained

The starter pack gives 17 metric rows for 8 DMAs — 5 of the 8 have exactly
**one** row. A baseline cannot be computed from one observation, so the
extension is **mandatory**, not optional. We generate 35 days per DMA
(271 rows) with four physical invariants asserted on every generated row,
and label them `source = "generated_baseline"` so the originals stay
authoritative.

The subtle part: events are anchored to **timestamps**, not to window
offsets. The pack puts GUL-014's leak onset on the platform clock — the very
**end** of the extended window. Anchoring to an offset would have placed the
leak 35 days early, so the DMA would have looked like it had been leaking for
a month and the temporal role would have ranked it for a reason already
resolved.

### 3.5 No build step, no CDN, no network at runtime

The UI is vanilla JS and CSS served from the repository. There is no npm, no
Vite, no React, no CDN, no web font. The venue wifi is treated as an
untrusted dependency: **the UI ships every byte it needs**, so a network
outage degrades nothing except the video call. A build toolchain would have
been pure demo-day risk for zero rubric gain.

## 4. What the platform actually produces

For each of the 8 DMAs, the fusion layer emits one **fused assessment** —
the spine of the whole system. The queue, the evidence drawer, the map, the
case detail and the audit all render from it.

Measured baseline (platform clock `2025-12-01T18:00:00Z`):

| Rank | DMA | Priority | Confidence | Review | Next step |
|---:|---|---:|---:|:--:|---|
| 1 | `DMA-MDP-007` | 0.743 | 0.855 | — | `acoustic_survey` |
| 2 | `DMA-GUL-014` | 0.717 | 0.847 | — | `acoustic_survey` |
| 3 | `DMA-DHN-003` | 0.276 | 0.450 | ✅ | `verify_first` |
| 4 | `DMA-MDP-019` | 0.177 | 0.630 | — | `monitor` |
| 5 | `DMA-JTR-002` | 0.159 | 0.675 | — | `monitor` |
| 6 | `DMA-MOT-012` | 0.153 | 0.660 | — | `monitor` |
| 7 | `DMA-UTT-011` | 0.149 | 0.660 | — | `monitor` |
| 8 | `DMA-BRD-005` | 0.147 | 0.660 | — | `monitor` |

Read that table and the design is visible in it. The two leaky DMAs are at
the top with high confidence, because the meter and the physics agree. The
third row is the interesting one: it is **held for review** at a confidence of
0.450 — *above* the 0.35 floor — because the roles disagree. A system that
gated only on the number would have dispatched it.

## 5. The structure of the platform

Six layers, each with one job, each independently testable:

```
┌───────────────────────────────────────────────────────────────────┐
│  LAYER 6 — OBSERVABILITY · RESILIENCE · DEPLOYMENT               │
│  /api/health · /api/metrics · fusion_events · case_events        │
│  fallback ranker · cached snapshot · degraded mode · Docker      │
└───────────────────────────────────────────────────────────────────┘
┌───────────────────────────────────────────────────────────────────┐
│  LAYER 5 — OPERATOR UI   (app/web — vanilla JS, no build step)   │
│  Queue │ Map │ Cases │ Scenarios │ Health  + evidence drawer    │
└───────────────────────────────────────────────────────────────────┘
┌───────────────────────────────────────────────────────────────────┐
│  LAYER 4 — API   (app/api — FastAPI)                             │
│  routes · case workflow · scenario replay · ranking service      │
└───────────────────────────────────────────────────────────────────┘
┌───────────────────────────────────────────────────────────────────┐
│  LAYER 3 — FUSION POLICY   (app/fusion)                          │
│  conflict detection · confidence caps · review gate · next step  │
│  rules-only FALLBACK ranker                                      │
└───────────────────────────────────────────────────────────────────┘
┌───────────────────────────────────────────────────────────────────┐
│  LAYER 2 — FOUR INTELLIGENCE ROLES   (app/roles)                 │
│  temporal_nrw │ hydraulic_stress │ citizen_nlp │ impact_ranker   │
└───────────────────────────────────────────────────────────────────┘
┌───────────────────────────────────────────────────────────────────┐
│  LAYER 1 — INGEST   (app/ingest → SQLite, WAL)                   │
│  per-row schema validation · referential integrity · quirk       │
│  normalisation · history extension generator · REJECT LOG         │
└───────────────────────────────────────────────────────────────────┘
```

The dependency direction is strictly downward: **layer 6 depends on 5, 5 on 4,
4 on 3, 3 on 2, 2 on 1.** Nothing below points back up. This is what makes
each layer independently verifiable — the ingest gate never needs the API, the
fusion gate never needs the UI.

Two consequences worth naming:

- **The data contract lives in one place.** `app/models.py` defines
  `Evidence`, `RoleSignal`, `FusedAssessment`, `Case` and `AuditEvent`. Every
  layer speaks in these types, so the UI renders generically and the API
  needs no per-DMA special-casing.
- **Connection handling is a leaf.** `app/storage.py` owns the schema, WAL
  mode, thread-local connections, the transaction helper and the reject log.
  The layers above it *do* write SQL — each module queries the tables it
  owns — but they all go through `storage.query()` / `storage.query_one()`,
  so no module above the leaf manages a connection, a cursor or a
  transaction. That is the boundary that matters: **SQL is local, connection
  management is not.**

### 5.1 The domain model in one page

```python
Evidence(
    key: str,        # "night_flow_vs_baseline"
    label: str,      # "Night flow vs baseline"
    value: str,      # "+13.8%"
    detail: str,     # "21.5 kL/h vs baseline 18.9 kL/h"
    source: str,     # "dma_metrics"   ← the table the number came from
)

RoleSignal(
    role: str,                # "temporal_nrw" | "hydraulic_stress" | ...
    dma_id: str,
    score: float,             # 0..1  how strongly this role says "look here"
    confidence: float,        # 0..1  this role's OWN certainty  (≠ score)
    patterns: list[str],      # named risk patterns detected
    evidence: list[Evidence], # every claim traceable to a stored field
    metrics: dict[str, float],# role-specific numbers for the factor bars
    degraded: bool,
    degrade_reason: str,
    notes: list[str],
)

FusedAssessment(
    dma_id: str,
    priority_score: float,    # orders the queue
    confidence: float,        # gates the action
    rank: int,
    risk_patterns: list[str],
    next_step: str,           # a slug, not a sentence
    next_step_reason: str,
    review_required: bool,
    review_reason: str,
    conflicts: list[dict],
    degraded: bool,
    degraded_roles: list[str],
    factor_breakdown: list[dict],   # role × score × weight = contribution
    role_signals: list[RoleSignal],
    evidence: list[Evidence],
    data_state: dict,
    suggested_owner_role: str,
    alternatives: list[dict],       # the readings considered and REJECTED
    human_decisions: list[str],     # what the machine did NOT decide
    alert_bn: str, alert_en: str,   # template-rendered from the fields above
)
```

Note that `score` and `confidence` are separate **on the role as well as on
the assessment**. A role can be very sure it has *no* signal (score 0, high
confidence) or unsure about a weak one (score 0.4, low confidence). Fusing
these into one number per role would throw away information the policy needs.

## 6. Layer 1 — Ingest

**Directory:** `app/ingest/` · **Storage:** `app/storage.py` (362 lines)

The pack is explicitly **not pre-cleaned**, and the statement lists the
quirks. Ingest is where the platform earns the right to be believed
downstream: if a row is malformed, it is rejected and **logged**, never
silently coerced into a plausible-looking number.

| File | Lines | Responsibility |
|---|---:|---|
| `schema.py` | 172 | Wraps `jsonschema`; **per-row** validation; the six `Reason` constants; numeric-range checks |
| `referential.py` | 63 | `dma_id ∈ dma_master`, `sensor_id`/`wo_id` cross-references; caches the known id sets |
| `quirks.py` | 96 | The named quirk handlers, each a small function |
| `loader.py` | 548 | Reads the eight baseline files + geojson; `load_all()`; `run_invalid_ingest_test()` |
| `generator.py` | 499 | The 35-day history extension; the four physical invariants |
| `verify_phase1.py` | 340 | The ingest gate — 23 checks |
| `incident_generator.py` | 1083 | The synthetic incident catalogue (14 declared cases) and the synthetic-DMA builder — a **sibling** of `generator.py`, deliberately separate so the baseline generator is untouched |
| `verify_incidents.py` | 910 | The known-answer bench — the independent `predict_patterns()`, Phase A, Phase B, the detection-floor derivation, the containment assertions. 144 checks |

### 6.1 Three facts that forced the design

1. **All 10 JSON schemas describe a single row**, not a file (no `items`
   keyword anywhere) — 8 entity schemas plus `pressure_feed_status` and
   `work_order_update`. So validation is applied **per row**, never per file.
2. **`DMA-XXX-999` passes the `dma_master` pattern regex.** Schema validation
   alone is therefore insufficient — a **referential check** against the
   master table is mandatory, and it is what actually catches the unknown
   DMA in `invalid_ingest.csv`.
3. **`data_quality_flags` is a string in the CSV but an array in the
   schema.** We validate against the **array** form (the schema's own
   contract) and persist the pipe-joined string, because the SQLite column is
   `TEXT`.

### 6.2 The reject log

A rejected row is by definition the row most likely to contain malformed or
sensitive content. So the log keeps the **reason code**, the **offending
field** and a **detail string** — and the table has **no column that could
hold the raw payload**. The privacy property is structural: a future
maintainer cannot log the raw row without adding a column, which is a visible
change rather than a silent one.

| Reason code | Meaning |
|---|---|
| `VALUE_NOT_NUMERIC` | a numeric field held something that is not a number |
| `VALUE_NEGATIVE` | a value was negative where it cannot be |
| `TIMESTAMP_INVALID` | the timestamp is not ISO-8601 UTC |
| `REQUIRED_FIELD_MISSING` | a required field was absent or empty |
| `FLAG_NOT_IN_ENUM` | a `data_quality_flags` token is not in the schema's enum |
| `DMA_UNKNOWN` | the `dma_id` is not in `dma_master` |

**Measured:** the pack's `invalid_ingest.csv` has 6 rows. **6 rejected, 0
accepted**, and the metrics table is unchanged (288 → 288). The log is
readable at `GET /api/ingest/rejects` and countable at `GET /api/ingest/stats`.

### 6.3 The history extension

| | |
|---|---|
| Rows generated | **271** (35 days × 8 DMAs, less the starter days) |
| Window | 35 days ending at the platform clock `2025-12-01T18:00:00Z` |
| Label | `source = "generated_baseline"`, `generator_version = "history-generator-1.0.0"` |
| Reports generated | **24**, volume proportional to whether the DMA actually has a fault |

**Determinism** uses `hashlib.blake2b` over `(purpose, dma_id, generator_version)`
— **not** Python's `hash()`, which is salted per process. Two machines would
otherwise produce two different histories, and the demo would be
irreproducible.

**Four invariants**, asserted on every generated row:

| | Invariant |
|---|---|
| I1 | night flow is below the hourly average inflow |
| I2 | metered consumption ≤ inflow × 0.995 — a zone cannot produce water |
| I3 | a leak still shows as a rising night flow after the guards are applied |
| I4 | values rounded to one decimal, matching the pack's convention |

I2 has a subtlety worth recording: a small *negative* apparent loss **is** a
metering artefact, and the pack contains one on purpose. The generator
deliberately does not produce such values routinely — a role that learns to
treat an impossible value as normal would then **miss** the real
billing-batch scenario, which is exactly what that scenario exists to test.

Full detail in [`DATA_NOTE.md`](DATA_NOTE.md).

## 7. Layer 2 — The four intelligence roles

**Directory:** `app/roles/`

Each role answers a *different* question, and each returns the same
`RoleSignal` type, so the fusion layer can treat them uniformly and the UI
can render them generically.

| Role | Question it answers | Key mechanism | Lines |
|---|---|---|---:|
| `temporal_nrw` | *Is this zone losing water, and what kind of loss?* | baseline vs recent window; **signature** classification | 350 |
| `hydraulic_stress` | *Is the network under stress, and is the sensor even alive?* | pressure events; work-order age/SLA; per-DMA sensor freshness | 206 |
| `citizen_nlp` | *What are people actually reporting, about which zone?* | symptom lexicon → within-tag TF-IDF clustering | 752 |
| `impact_ranker` | *What would it cost to be wrong here?* | critical sites, NRW band, population, **crew availability** | 217 |

All four **affect rank** — which is what the rubric asks for, and it is why
the weights are `temporal_nrw` 0.40, `hydraulic_stress` 0.25,
`citizen_nlp` 0.20, `impact_ranker` 0.15. The weights are applied to the
**priority** score only; they never touch confidence.

### 7.1 `temporal_nrw` — a signature, not a score

The role compares a **baseline window** (the older part of the series)
against a **recent trailing window**. It does **not** take a z-score over the
whole series, because the two leak DMAs in the pack have fundamentally
different signatures and a single z-score over four trending points is
meaningless:

| DMA | Night flow | Signature |
|---|---|---|
| `DMA-GUL-014` | 18.2 → 19.1 → 19.8 → **21.5** (strictly increasing) | **progressive / incipient** leak |
| `DMA-MDP-007` | 15.0 → 15.2 → **22.8** (+56% in one day) | **abrupt onset** |

It emits eight named patterns, including `loss_step_up`,
`loss_spike_latest_day`, `night_flow_step_up`, `loss_trending_up`,
`loss_without_night_signature` (the **billing-artefact** signature),
`impossible_negative_loss` and `insufficient_history`.

It **never** reads `ground_truth_tag` — the statement reserves that for
offline validation only.

### 7.2 `hydraulic_stress` — degradation is a first-class result

When a DMA's pressure feed is stale or offline, this role returns
`degraded=True` with the age in minutes. It lowers its own confidence rather
than silently scoring — which is what lets the fusion layer report a **gap**
instead of a **conflict**.

### 7.3 `citizen_nlp` — two stages, because one does not work

Measured: char n-gram TF-IDF alone **fails** on this corpus.

| Pair | TF-IDF cosine |
|---|---|
| `ধানমন্ডি ২৭-এ পানি নেই` vs `Dhanmondi 27 no water` | **0.00** |
| `চাপ একদম কম` vs `low pressure dhanmondi` | **0.00** |
| `help dhanmondi water` vs `Dhanmondi 27 no water` | 0.66 ← *false merge* |

Cross-lingual similarity is zero, and a generic plea merges into the outage.
So the role is two-stage:

1. **Symptom lexicon** (Bangla + English + Banglish) → `no_water`,
   `low_pressure`, `intermittent`, `quality`. The matcher works on the
   **text**, never on the `language` column — the pack's language label is
   sometimes wrong, and trusting it would misclassify Banglish reports.
2. **Within-tag TF-IDF clustering** → identical and near-identical posts
   collapse into one cluster.

Plus `duplicate_of` links, gazetteer resolution (**longest-alias → token →
ambiguous**, because ambiguity is token-level, not exact-alias), and reporting
of `raw_count` vs `deduped_count` so a viral flood is never counted as many
problems.

**Performance:** the role memoises on a **corpus key** — a digest of the
report rows it was given. Without it, every ranking recomputation re-clustered
the whole corpus; this was the platform's real bottleneck, found by the load
test (see §11.3).

### 7.4 `impact_ranker` — ranking under real constraints

Only **one crew** is dispatchable at the platform clock: `CREW-N1` (acoustic,
available, max 2 jobs). `CREW-N2` (excavation) is busy; all day crews are
off-shift. `CREW-N1` and `CREW-N2` share `assignee_role = crew_lead_night`,
so a role alone cannot identify a crew — `crew_type` must be matched too.

⇒ **At most 2 DMAs can receive a crew tonight.** Everything below rank 2
needs an explicit *"no crew this shift"* state, and the role supplies the
next step matched to the `crew_type` that is actually available.

This role also supplies the **rules-only fallback ranker** for the
model-service-down case.

## 8. Layer 3 — The fusion policy

**Directory:** `app/fusion/` (`policy.py` 531 lines, `fallback.py` 185 lines)

This is where the 25 rubric points live.

```
for each DMA:
    roles      = run all four roles (a role may come back degraded)
    conflicts  = detect_conflict(roles)
    priority   = weighted combination of role scores
    confidence = weighted combination of role confidences, then CAPPED
    review     = confidence < FLOOR  OR  conflict  OR  any degraded role
    next_step  = policy.next_step(roles, conflicts, crew_state)
```

### 8.1 The confidence caps, applied in order

| Condition | Cap | Constant |
|---|---|---|
| a role is degraded | 0.60 | `STALE_CONF_CAP_MAX` |
| the roles conflict | 0.45 | `CONFLICT_CONF_CAP` |
| fewer than two non-degraded roles contribute | 0.50 | inline |

All of them are constants in `app/config.py`, so they can be changed and
re-measured.

### 8.2 The conflict rules

| Condition | Detected by | Effect |
|---|---|---|
| **Reports spike, metrics flat** (Scenario B) | citizen score ≥ 0.45 with ≥ 3 reports, while the temporal role shows no loss step or spike | conflict; next step `verify_first`; confidence capped at 0.45 |
| **Confirmed loss, no complaints** | temporal rose, citizen count 0 | recorded as a *low-visibility* fault — noted, but it does **not** cap confidence |
| **Pressure stress, flat metrics** | hydraulic score ≥ 0.5 while temporal shows no loss rise | conflict recorded |
| **Billing artefact** (Scenario A) | `billing_batch` flag, or metered↑ while inflow flat ⇒ loss < 0 | the `loss_without_night_signature` pattern fires; offered as an alternative reading, not a conflict |
| **Demand surge** (Scenario D) | metered↑ **and** inflow↑ together, night flow flat | not a leak on its own; documented false positive |

**Two rules in here are load-bearing, and both were defects until the
resilience demonstration forced them out:**

1. **A degraded role cannot supply conflict evidence.** Before the fix, "no
   citizen reports" read from a *blind* NLP role was interpreted as "the
   public is not complaining", and the platform reported that as a
   *disagreement with the metrics*. A feed outage was being reported as a
   data contradiction — a false alarm manufactured by the platform's own
   blindness. Absence of evidence is not evidence of absence. The guard
   (`citizen_live` / `hydraulic_live`) makes a degraded role a **gap**, not a
   conflict.

2. **A loss spike on the latest day counts as a loss rise.** Checking only
   for the sustained-step form would misread a fresh confirmed leak as "no
   loss increase" and invent a conflict that is not there.

### 8.3 The three review gates

| Gate | Trigger | What it means |
|---|---|---|
| **Low confidence** | `confidence < 0.35` | We are not sure |
| **Conflict** | the roles disagree | We are not even sure *which* story is true, so we must not pick a side |
| **Degradation** | a role could not see its data | The assessment rests on partial evidence |

Any one is sufficient. The floor alone is **not** sufficient — see §3.1.

### 8.4 The `next_step` enum

`next_step` is a **slug**, not a sentence, because the UI renders it as a
badge and a judge may switch on it. The rules are evaluated in order and the
**first match wins**:

| `next_step` | Trigger | Owner |
|---|---|---|
| `verify_first` | the roles conflict | `zone_engineer_mirpur` |
| `manual_review` | `confidence < CONF_FLOOR` | `zone_engineer_mirpur` |
| `acoustic_survey` | `night_flow_step_up` or `night_flow_spike_latest_day` | `crew_lead_night` |
| `meter_audit` | `impossible_negative_loss`, or `loss_without_night_signature` | `meter_audit_team` |
| `pressure_survey` | an open pressure event with no loss trend | `zone_engineer_mirpur` |
| `site_visit` | ≥ 3 reports, no metric change and no conflict | `zone_engineer_mirpur` |
| `monitor` | nothing actionable | — |

**The ordering is the substance.** `verify_first` and `manual_review` come
first, so **no uncertain or disputed assessment can ever route to a repair
crew**. A conflict routes to *verification*, not excavation: sending a crew
to a DMA where the meter and the residents disagree means digging in the
wrong place, and verification is what actually resolves the disagreement.

### 8.5 The fallback ranker

`app/fusion/fallback.py` is the rules-only path used when the intelligent
path is unavailable. It uses **no learning and no statistical machinery** —
plain threshold rules over the raw tables.

It is **much weaker than fusion**. That is the point: it keeps the platform
alive, not accurate. Every fallback assessment is marked degraded, capped at
0.45 confidence, routed to `manual_review`, and carries evidence saying it
came from the fallback path. **It is never silent.**

## 9. Layer 4 — The API

**Directory:** `app/api/` (`main.py` 669, `cases.py` 593, `scenarios.py` 773, `ranking.py` 319) — **28 routes**.

| Route | Purpose |
|---|---|
| `GET /api/health` | the health payload: platform mode, versions, counters — the same endpoint the container healthcheck uses |
| `GET /api/metrics` · `GET /api/metrics/prometheus` | JSON metrics · Prometheus text |
| `GET /api/queue` | **the load-tested path** — the ranked queue with the factor breakdown; `?force=true` bypasses the snapshot |
| `GET /api/dma/{dma_id}` | full fused assessment + evidence + alternatives + the Bangla alert |
| `GET /api/map` | DMA boundaries, centres, critical sites, report points |
| `GET /api/crews` | crew roster and availability |
| `GET`/`POST /api/cases`, `GET /api/cases/{id}` | the case workflow |
| `POST /api/cases/{id}/assign` · `/acknowledge` · `/escalate` · `/resolve` · `/close` | the legal transitions, each audited |
| `POST /api/cases/{id}/false-positive` | the analyst marks a false positive, with a required reason |
| `POST /api/cases/{id}/next-step` | record the operator's chosen next step |
| `GET /api/cases/{id}/audit` · `GET /api/audit/export` | the append-only trail and its export |
| `GET /api/scenarios` · `POST /api/scenarios/{id}/replay` · `POST /api/scenarios/reset` | scenario replay and reset |
| `GET /api/ingest/rejects` · `GET /api/ingest/stats` | the reject log and its counts |
| `GET /api/fusion/events` | the structured fusion event log |
| `POST /api/refresh` | force a recompute |
| `GET /` | the operator UI |

**The case transitions are separate routes, not one generic
`/transition`.** The legal-transition set differs per verb — `escalate` is
legal at any non-terminal status, `resolve` requires an assigned case,
`close` requires a resolution. A generic verb would have meant encoding the
legality inside a request body, where it is easy to bypass.

Every response carries `policy_version` and `pipeline_version`, and the
**platform mode**, so the operator can see what they are looking at.

### 9.1 The ranking service and its snapshot

`app/api/ranking.py` holds the `RankingService` with a cached `Snapshot`.
`compute()` uses **double-checked locking**: the lock protects the *cache*,
not the *computation*, so a slow recompute does not serialise the read path.

The preference order on failure is:

**fresh fusion → cached snapshot → rules-only fallback**

The cached snapshot is preferred over the fallback because it is the *real*
ranking computed moments ago; the fallback is a last resort.

There was a real bug here. The original code served the stale snapshot only
on the not-forced, TTL-expired path — and then **overwrote** the snapshot
with the fallback. So the first failure destroyed the last known good
ranking, and `MODE_CACHED` could never be reached again. The snapshot now
survives the outage and is replaced only by a successful computation.

### 9.2 The case workflow

```
open → assigned → in_progress → resolved / closed
                   ↕              ↕
                escalated ─────────┘
```

`closed` and `resolved` are terminal. **Re-assignment is legal** — handing a
case to a different crew is a real operation, not a backwards step. Every
transition is written to `case_events`, an **append-only** table, with the
actor, the from-state, the to-state, the reason and the timestamp.

`app.api.verify_api` asserts **72** behaviours, including the **illegal**
transitions, which must fail. A workflow that only proves what it allows is
not a workflow.

## 10. Layer 5 — The operator UI

**Directory:** `app/web/` — `index.html` (136 lines), `app.css` (665),
`app.js` (1,149). **No build step, no npm, no CDN.**

Five tabs:

| Tab | What it does |
|---|---|
| **Queue** | one row per DMA: rank, priority and confidence as two separate channels, the `review_required` pill, per-role factor bars, next step |
| **Map** | SVG from `dma_boundaries.geojson` (polygons for the 2 DMAs that have them) **plus centre markers for all 8**, with critical-site pins |
| **Cases** | list, detail, assign, acknowledge, escalate, resolve, close; the full audit trail |
| **Scenarios** | replay B or C, see the before/after findings, reset |
| **Health** | the platform's mode, versions and counters |

Clicking a queue row opens the **evidence drawer**: the four roles with
`score × weight = contribution`, the alternatives that were considered and
rejected, the review reason, what the machine did **not** decide, and the
Bangla operator alert — every claim built from a stored measurement by
template.

The drawer's **"Decided by a person, not by the platform"** block is the
machine/human boundary written on screen. It is generated per assessment by
`app/fusion/policy.py:_human_decisions()`, and it changes with the state of
the assessment:

- always — whether to send a crew and which one; whether a complaint cluster
  is about the DMA's mains or one service line; whether an apparent loss is a
  physical leak or a billing artefact;
- on **conflict** — which reading of a disputed signal to act on ("the
  platform refuses to pick a side");
- on **degradation** — whether to accept an assessment that rests on partial
  evidence, naming the roles that could not see their data;
- on a **conservative next step** (`verify_first`, `manual_review`,
  `meter_audit`) — whether that step is proportionate or a different check is
  wanted first;
- always, when `impact_ranker` contributed — whether a critical site nearby
  justifies displacing another DMA from the queue.

The platform ranks, explains and holds. It does not dispatch. This block is
where that promise stops being a slogan and becomes a list.

Two gates guard the UI: `app.web.verify_ui` (150 checks — asset wiring, DOM
ids, the endpoint contract, every payload field the UI renders, the **WCAG
contrast ratio** of every colour pair computed from the stylesheet itself,
and the map's DOM contract) and `app.web.verify_browser` (56 checks — a
**real Chromium** drives the whole operator path, any console error fails the
run, and the map's labels are **measured** for overlap and for containment
inside the canvas rather than eyeballed).

## 11. Layer 6 — Observability, resilience and deployment

### 11.1 Observability

- `GET /api/health` — the mode, the versions, the counters.
- `GET /api/metrics` and `GET /api/metrics/prometheus`.
- `fusion_events` and `case_events` — **append-only** tables; readable at
  `GET /api/fusion/events`.
- **PII redaction happens in the logging layer**, not at call sites. Report
  text is never logged. The application logs counts, timings, reasons and DMA
  identifiers — never a complaint.

### 11.2 Resilience

All **five** failure conditions are induced on a live database and the
platform's response is **measured**. The statement asks for at least one; we
demonstrate all five, because demonstrating three of them is what found three
real defects. We demonstrate a **sixth** of our own — three of the four
roles down at once — because it reaches a rule the other five do not.

| Condition | Mode | Behaviour |
|---|---|---|
| Model service unavailable | `fallback` | rules-only ranker, every item degraded and held for `manual_review`, confidence ≤ 0.45 |
| Invalid ingest | — | 6 rows rejected with 6 reason codes, logged; the metrics table unchanged |
| Low confidence | — | held for a human; next step `verify_first` or `manual_review`, never a crew |
| DB / cache issue | `cached` | the last known good ranking served complete, with its age disclosed; with no snapshot, `fallback` |
| One role down | `degraded` | the remaining roles still contribute, the blind role is named, and **no conflict is manufactured** from the gap |
| Three roles down (ours) | `degraded` | one contributor left; all 8 held, confidence capped at **0.276**, all three downed roles named, no dispatch requested |

The harness also proves it left **no residue**: the baseline ranking is
re-measured at the end and asserted identical.

Full detail, including the three defects the demonstration exposed, in
[`RESILIENCE.md`](RESILIENCE.md).

### 11.3 Load test

`app/loadtest/load_test.py` measures the path a coordinator actually uses,
`/api/queue`, over **real HTTP**, measuring **cached and uncached
separately** at concurrency 1 / 4 / 8 / 16. **600 requests, 0 errors.**

The first hypothesis was that concurrent ranking recomputations serialised on
a lock. Adding double-checked locking changed **nothing** (still ~13 rps).
Measuring rather than guessing is what found the real cause: the citizen-NLP
corpus was being re-clustered on every request. The memoisation described in
§7.3 fixed it — uncached p50 went **73 ms → 29 ms**, and throughput at
concurrency 1 went **13 → 35.7 rps**.

Full method, tables and limitations in
[`LOAD_TEST_REPORT.md`](LOAD_TEST_REPORT.md).

### 11.4 Deployment

| Path | Command |
|---|---|
| Docker | `docker compose up --build` |
| Native | `./run.sh` (Linux/macOS/git-bash) or `run.bat` (Windows) |

Both stage the Data_Pack, load the baseline and serve on port 8000. The
healthcheck is the same endpoint the operator uses, so "the container is
healthy" and "the platform is serving" are one test.

## 12. How a request flows through the whole platform

A single `GET /api/queue`, end to end:

1. **Layer 1** — the baseline was loaded at start-up: 8 CSV sources validated
   **per row**, referential checks run, quirks normalised, 271 generated rows
   appended with `source = "generated_baseline"`. Rejected rows went to
   `ingest_rejects` with a reason code and never reached a table.
2. **Layer 2** — the fusion layer asks each of the four roles for a signal
   for each DMA. `temporal_nrw` compares the baseline window to the recent
   window; `hydraulic_stress` checks sensor freshness first; `citizen_nlp`
   classifies symptoms then clusters within each tag (memoised on the corpus
   key); `impact_ranker` weighs critical sites against the crew roster.
3. **Layer 3** — the policy detects conflict, caps confidence, applies the
   review gate, computes the factor breakdown and picks the next step.
   A degraded role is reported as a **gap**; it never becomes a conflict.
4. **Layer 4** — `ranking.py` returns the cached snapshot if it is fresh
   (20-second TTL), otherwise it recomputes under double-checked locking and
   publishes the result. If the recomputation raises, it serves the stale
   snapshot (`cached`) or the rules-only fallback (`fallback`) — never an
   error page.
5. **Layer 5** — the UI renders the queue, colours by priority and badges by
   confidence, and shows the mode badge. Clicking a row fetches the same
   assessment and renders the evidence drawer.
6. **Layer 6** — the fusion event is written to `fusion_events`; the mode and
   counters are visible on `/api/health` and `/api/metrics`.

## 13. The repository layout

```
nsu_nuro_clone/
├── app/
│   ├── config.py            paths, confidence policy, versions, the platform clock
│   ├── models.py            Evidence, RoleSignal, FusedAssessment, Case, AuditEvent
│   ├── storage.py           SQLite schema, WAL, transactions, the reject log
│   ├── ingest/              strict loader, quirks, referential checks, generator
│   ├── roles/               the four intelligence roles
│   ├── fusion/              the conflict-aware policy, the fallback ranker
│   ├── api/                 FastAPI app, case workflow, scenario replay, ranking
│   ├── web/                 the operator UI (HTML/CSS/JS) and its two gates
│   ├── resilience/          the five-condition failure demonstration
│   └── loadtest/            the load-test harness and its raw results
├── docs/                    the documentation set (7 documents)
├── docker/                  the container entrypoint and the Data_Pack stager
├── data_pack/               the organisers' pack, staged
├── data/                    the SQLite database
├── Dockerfile · docker-compose.yml
├── run.sh · run.bat
├── requirements.txt
└── README.md
```

## 14. How to run and verify it

```bash
# Docker
python docker/stage_data_pack.py
docker compose up --build
# → http://localhost:8000

# Native
./run.sh          # Linux / macOS / git-bash on Windows
run.bat           # Windows
```

Then confirm health:

```bash
curl http://localhost:8000/api/health
```

Run **every** gate:

```bash
./run.sh verify
```

| Gate | Checks | What it proves |
|---|---:|---|
| `app.ingest.verify_phase1` | 23 | Schema validation, referential integrity, the reject log, the generated history's invariants |
| `app.fusion.verify_fusion` | 25 | The policy: weights, conflict detection, confidence caps, the review gate |
| `app.roles.verify_nlp` | 14 | Symptom classification, landmark resolution, deduplication |
| `app.api.verify_api` | 72 | Every endpoint, the case workflow's legal **and illegal** transitions, scenario replay and reset |
| `app.web.verify_ui` | 150 | Asset wiring, DOM ids, the endpoint contract, every payload field the UI renders, the WCAG contrast of every colour pair, the map's DOM contract |
| `app.web.verify_browser` | 56 | A real Chromium drives the whole operator path; any console error fails the run; **no map label overlaps** and every label is inside the canvas. The gate starts **its own server on a throwaway database** |
| `app.resilience.verify_resilience` | 51 | All six failure conditions induced on a live database and measured, with a no-residue proof |
| `app.ingest.verify_incidents` | 144 | The known-answer bench — 14 synthetic incidents with a declared ground truth, scored against an independent answer key; 22 DMAs in one combined world; the demo database proven content-identical afterwards |
| `app.ingest.verify_containment` | 11 | The gates must not touch the artefact — every gate runs as a subprocess against its own throwaway database, and a negative control proves the containment check can actually fail |

**546 checks across 9 gates. All passing.**

The browser gate needs Chromium:

```bash
python -m playwright install chromium
```

The incident gate needs neither Chromium nor a running server: it builds its
own database at `data/nrw_test.db` and never touches the demo database. Full
write-up in [`SYNTHETIC_VALIDATION.md`](SYNTHETIC_VALIDATION.md).

## 15. What we built that the problem statement did not ask for

Four things, each of which turned out to matter:

1. **The resilience demonstration found three real defects** — the
   unreachable cached snapshot, the degraded role that did not force review,
   and the blind role that manufactured a conflict. Two of those would have
   broken the exact behaviour the rubric scores. Writing the demonstration as
   *code that induces failures* rather than as prose that describes them was
   what surfaced them.

2. **The load test found the real bottleneck** — and the first hypothesis was
   **wrong**. Adding locking changed nothing, which is exactly what proved
   the lock was not the constraint and forced a profile instead of a second
   guess.

3. **A corpus-keyed memo** in the citizen role, which took uncached p50 from
   73 ms to 29 ms. It exists because a measurement demanded it.

4. **The synthetic incident bench** — 14 incidents with a *declared* ground
   truth, scored against an **independent** answer key that never imports
   `app.roles.*`, so a shared bug cannot cancel itself out. It found one real
   scoring defect (priority saturates above ~24 kL/h of night flow), proved
   one suspected defect was structurally impossible, and bracketed the
   detection floor from both sides so the platform's sensitivity is *measured*
   rather than asserted. Full write-up in
   [`SYNTHETIC_VALIDATION.md`](SYNTHETIC_VALIDATION.md).

## 16. The honest limits

We would rather be marked down for an honest gap than find out in the demo.
The full list is in [`RUBRIC_SELFCHECK.md`](RUBRIC_SELFCHECK.md) §7; the four
that matter most:

1. **The Docker image has never been built.** Docker is not installed on this
   machine. The compose file and entrypoint are validated by YAML parse and
   `sh -n`, and the native path **has** been run end to end — but the image
   itself is unverified. *If the image fails at the venue, `run.sh` is the
   fallback.*
2. **Six of the eight DMAs have no map polygon.** The pack ships 2 for 8. We
   did not fabricate the missing six — the map says so on screen, draws the
   two measured boundaries as filled discs and the six point estimates as
   dashed rings, and still draws all 8 centres. For the same reason there is
   no basemap, river or coastline: the Data_Pack carries none, so the map
   invents none.
3. **No rainfall integration.** Optional in the statement, and we left it out
   rather than integrate a partial, uncited dataset. It is a real gap for
   production: without it, a storm could read as a leak.
4. **No measured precision/recall.** `ground_truth_tag` exists on **five**
   rows in the whole dataset. That supports a sanity check, not an accuracy
   figure; anything computed from five labelled rows would be noise, so we
   publish none. **What we have instead** is a known-answer bench with a
   declared ground truth on 14 synthetic incidents — a stronger claim than a
   sanity check, a weaker one than an accuracy evaluation, and described that
   way.
5. **The priority score saturates on very large leaks.** Measured: the fused
   priority stops responding to night-flow magnitude at **24 kL/h**, so a
   24 kL/h catastrophe scores the same as an 18 kL/h one (0.557 on both). The fix is a
   magnitude-out-of-range rule that forces verification before dispatch —
   not an unbounded score. We did not implement it, because changing the
   scoring policy would invalidate the ranking behaviour the rest of the
   platform is validated against. Numbers in
   [`SYNTHETIC_VALIDATION.md`](SYNTHETIC_VALIDATION.md) §7.1.

---

## The document set

| Document | What it covers |
|---|---|
| **README.md** | quick start, the two numbers, the verification table, the demo path |
| **docs/SOLUTION.md** | **this file** — what we are submitting and how it is structured |
| docs/ARCHITECTURE.md | the layers, the data flow, the fusion policy, the API surface |
| docs/DATA_NOTE.md | how the history was extended, the assumptions, the limitations |
| docs/RESPONSIBLE_DESIGN.md | the human-review boundaries, the safe wording, the known false positives |
| docs/RESILIENCE.md | the five conditions, the platform's modes, the three defects the demonstration exposed |
| docs/SYNTHETIC_VALIDATION.md | the known-answer bench: 14 declared incidents, the independent answer key, the measured detection floor, and the two findings it surfaced |
| docs/LOAD_TEST_REPORT.md | the method, the measured latency and errors, the bottleneck, the limitations |
| docs/RUBRIC_SELFCHECK.md | where each rubric item is satisfied, and the honest gaps |
