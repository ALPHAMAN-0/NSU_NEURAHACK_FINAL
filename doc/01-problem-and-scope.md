# Problem and scope

> **Status:** Built (2026-12-04). The design below is implemented and tested. Results of the recorded run are in
> [`ops/evidence/`](../ops/evidence/) and are linked where a section asked for them; [15](15-requirements-traceability.md) maps every requirement to its tests and evidence.
> **Requirements source:** [`CLAUDE.md`](../CLAUDE.md). IDs in brackets, such as (AI-05), refer to it.

## What this document covers

This is the first document to read. It states the operational problem, who the users are, what the platform must do and must never do, and what is inside and outside the planned build. It also shows how the design responds to the event constraints and where each scoring dimension is addressed. It is part of the documentation that shows problem understanding, assumptions and limitations (DLV-14). Detail lives in the linked documents; this one gives the map.

## 1. The operational problem

A city water utility loses a large share of its water before it is billed. This is **non-revenue water (NRW)**: leaks, failed joints, metering errors and boundary problems between metering zones. A **district metering area (DMA)** is one such zone, where inflow is balanced against consumption.

The control room has to decide where to send a small number of crews. It decides from several signals, and every one of them is imperfect:

| Signal | What it shows | Why it cannot be trusted alone |
|---|---|---|
| **Night flow** (the minimum overnight flow of a DMA) | A rise over several days suggests suspected loss | Starter history is short: four days for three DMAs and one day for the other five |
| **Apparent loss** (`inflow_kl - metered_consumption_kl`) | Widens when a leak starts (RDM-05) | A billing batch raises metered consumption only, so apparent loss goes negative (Q-07, RDM-07). A heat demand surge raises consumption and inflow together (RDM-08). Neither is a leak |
| Pressure events | A drop in pressure in a DMA | The sensor feed can be delayed, stale or offline. Only 3 sensors exist for 8 DMAs |
| Work orders open a long time | Unresolved field work | Age alone does not say what is happening now |
| Citizen reports | People without water or with low pressure | Reports are duplicated, vague about location, and written in Bangla, English and Banglish (Q-02, Q-03, Q-06) |

Two kinds of mistake are costly:

- **Wrong priority.** A crew goes to the wrong DMA. Crew time is wasted and people stay on low pressure for longer.
- **False confidence.** The system looks sure while its data is late or missing, and the operator is misled.

The problem statement gives one picture of a busy evening: low-pressure complaints are climbing, one DMA's night flow has been rising for a week, a billing batch is distorting readings elsewhere, social media repeats the same rumour, and only one night crew is free. The Data_Pack makes this concrete. On the evening of 2025-12-01 only `CREW-N1` is available, with `max_jobs_per_shift = 2` (RDM-10, CAP-04). Scenario B adds 10 reports in 18 minutes, 8 of them from the `social` channel, while the metrics stay flat. Scenario C marks one pressure sensor `stale` and one `offline` while a third stays `live`.

The platform is a **decision-support prototype** for that control room. It helps a coordinator choose the next crew with evidence, and it says what it does not know. The humans decide.

```mermaid
flowchart LR
    signals["Imperfect signals: DMA metrics, pressure, work orders, citizen reports"]
    ingest["Ingest: validate, reject and log"]
    roles["Four intelligence roles"]
    fusion["Fusion policy and ranking"]
    app["Operator application: queue, evidence card, cases and audit"]
    people["Coordinator, crew lead and NRW analyst decide"]
    mon["Monitoring: health, logs, metrics"]
    signals --> ingest --> roles --> fusion --> app --> people
    ingest --> mon
    roles --> mon
    fusion --> mon
    app --> mon
```

The full architecture is in [02-architecture.md](02-architecture.md).

## 2. Users and what each needs

There are three users (CLAUDE.md section 7). Each need is served by a named design element (USR-02).

| User | Need | Design element that serves it | IDs | Document |
|---|---|---|---|---|
| Control-room coordinator | Ranked priorities | Queue with one row per DMA, a priority score and a stacked bar of the four ranking factors | FN-03 | [05](05-fusion-and-ranking.md), [07](07-operator-ui.md) |
| | Confidence | A `confidence` value with a band, and a `review_required` flag with reasons, on every row | AI-06 | [05](05-fusion-and-ranking.md) |
| | Assign cases | `assign` action on a case, with a crew capacity check and a review note when the item needs human review | CASE-02 | [06](06-case-workflow.md) |
| Crew / leak detection lead | Why this site | Evidence card: patterns, evidence values, impact, next step, caveats | EXP-01 | [07](07-operator-ui.md) |
| | Where | DMA name, the landmark named in reports, critical sites with distances, the ward-context list and the map. The design locates suspected loss to a DMA, not to a pipe | EXP-01, FN-09 | [07](07-operator-ui.md) |
| | Update status | `acknowledge`, `escalate` and `close` actions; status visible on the queue and the case page | CASE-02 | [06](06-case-workflow.md) |
| NRW analyst | Validate signals | `validate_signal` review on a DMA's current alert, recorded in the audit history | USR-04 | [06](06-case-workflow.md) |
| | Document false positives | `mark_false_positive` with a reason, recorded in the audit history; the written false-positive cases are in the limitations document | USR-04, GRD-05 | [06](06-case-workflow.md), [14](14-assumptions-and-limitations.md) |

Roles are simplified, which CLAUDE.md allows (USR-01). **Decision:** there is no login. A role switch selects one of the three roles and a synthetic operator name from a fixed list. It decides which actions are offered and gives the audit an actor. It is not a security control. See [ADR 0013](adr/0013-no-authentication-role-switch.md).

## 3. Capability contract

### 3.1 Capability

A control-room coordinator, a crew lead and an NRW analyst get one ranked investigation queue for the 8 DMAs in the Data_Pack. The platform will ingest imperfect DMA-level data, run four intelligence roles, fuse their outputs in a policy layer, and show each DMA with evidence, a confidence value and a `review_required` flag. It will support cases that a human owns, with an audit trail. The outcome that changes: the coordinator can choose where the scarce crew goes first, can see why, and can see where the data is weak. The platform never acts on the physical network, on billing, on crews, or against any customer or account by itself (NO-02, NO-03, NO-05, NO-06).

### 3.2 Constraints

**Fixed rules.** These come from CLAUDE.md and are not open to design.

| Rule | IDs |
|---|---|
| A human makes every assignment, dispatch and closure. Low-confidence items go to human review | NO-05, CAP-06 |
| No action on valves, billing or service. No penalty, disconnection or enforcement output | NO-02, NO-03, NO-06 |
| System text says "suspected loss", "needs verification", "unusual pattern". It never states a verdict | NO-01, NO-15 |
| No high confidence on stale or missing data | NO-04, CAP-17 |
| Every alert has evidence. Every case has an owner and a status | CAP-12, CAP-13 |
| `ground_truth_tag` never reaches the ranking logic | NO-08 |
| Starter rows are never changed. Generated rows are labelled | NO-11, DAT-07 |
| Only synthetic identities. Zone codes such as `GUL` are never expanded into place names | NO-07, GRD-01, RDM-01 |
| CPU only. Seven hours to build | EVT-01, EVT-02 |
| Scenarios B and C must replay correctly, alone and together on one baseline | EVT-05, EVT-06 |
| Explanations use stored values only | NO-09 |

**Design invariants.** Each is a **Decision** that CLAUDE.md leaves open. All ADRs have status `proposed`. The full list is in [adr/README.md](adr/README.md).

| Invariant | ADR |
|---|---|
| Two backend services: `api` and a stateless `intelligence` service. `api` keeps serving a ranked queue when `intelligence` is down | [0001](adr/0001-api-plus-stateless-intelligence-service.md) |
| Scoring uses a data clock `as_of` (the latest event time in the stored data), never the wall clock | [0006](adr/0006-data-clock-as-of.md) |
| The priority score uses fixed, documented weights. No learned model | [0008](adr/0008-fixed-weights-transparent-impact-score.md) |
| Explanations are templates filled from the stored fusion record. No LLM | [0009](adr/0009-template-explanations-no-llm.md) |
| Generated rows carry the extension field `row_origin`. `ground_truth_tag` is dropped at ingest | [0010](adr/0010-row-origin-label-for-generated-rows.md), [0011](adr/0011-ground-truth-tag-dropped-at-ingest.md) |
| Every ingested work order is stored as one case. An analyst review never changes a case status or a score | [0005](adr/0005-work-orders-stored-as-cases.md) |
| A degraded DMA's score is computed as of its freeze time | [0014](adr/0014-rank-freeze-score-as-of-freeze-time.md) |
| A baseline reset starts a new epoch. Audit events are never deleted | [0015](adr/0015-baseline-epochs-keep-audit-append-only.md) |

All weights, thresholds and caps in these documents are initial policy parameters, version `policy-0.1.0`. They are tunable, will be fixed before the validation run, and are not validated yet.

**Supporting mechanisms.** CLAUDE.md does not name these, but its requirements need them. They are not extra features. Each is explained in [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md).

| Mechanism | Needed for |
|---|---|
| Data clock `as_of` | EVT-04, EVT-06, AMB-07, RDM-10: the data is dated 2025 and the demo runs later |
| Baseline epoch | EVT-06 (clean baseline for replays) together with CASE-04 (audit is never deleted) |
| Model-service health probe | RES-01: detect that the model service is unavailable and recover without an operator command |
| `DISABLED_ROLES` setting on the model service | RES-05: make one role unavailable for a demonstration or a test |
| Bilingual complaint keyword list | Q-02, Q-03, SCN-B2: character n-grams cannot match Bangla script against English |
| Role switch without login, fixed list of synthetic operator names | CASE-04 and CASE-06 need an actor; USR-01 permits simplified roles; NO-07, GRD-01 |
| Operator-opened case for a DMA with no non-closed case | CAP-04, CASE-02, USR-03: only 4 of 8 DMAs have a work order |
| Vendored static assets and a bundled Bengali font | OPS-03, FN-11: the UI must work on a clean machine with no network at run time |
| Automatic baseline load on first start | OPS-01, OPS-02: one launch command |
| Default owner `control_room_coordinator` | CASE-01: two starter work orders (`WO-9100`, `WO-9155`) have no assignee |
| Review note required to assign a `review_required` item | RES-03, CASE-05 |
| Crew availability and capacity check on assign | CAP-04, RDM-10 |
| Upper bound on ingested timestamps | OPS-08: one far-future timestamp would move the data clock for every DMA |

### 3.3 Actors and surfaces

| Actor | Surfaces |
|---|---|
| Control-room coordinator | Queue page, evidence card, case pages (`assign`, `escalate`, `close`) |
| Crew / leak detection lead | Evidence card, case pages (`acknowledge`, `escalate`, `close`) |
| NRW analyst | Evidence card (the two review actions), case pages (`escalate`, `close`) |
| Whoever runs the stack | `docker compose`, the `nrwctl` command line tool (baseline reset, scenario replay, ingest), `/health`, `/metrics`, logs |

Other planned surfaces are the ward-context list on the queue page, a map page and an ingest-log page. The map and the ingest-log page are cut first if time is short. The pages are described in [07-operator-ui.md](07-operator-ui.md).

### 3.4 States and transitions

A case has one of the five statuses of the work-order schema (`open`, `assigned`, `in_progress`, `closed`, `escalated`), and only a human request can `assign`, `acknowledge`, `escalate` or `close` it: see [06-case-workflow.md](06-case-workflow.md).

### 3.5 Interface

The operator pages and a JSON API under `/api/v1` call the same service functions. `GET /api/v1/queue` is the one documented load-test path (CAP-09). `nrwctl` is a thin client over the same API. See [08-api.md](08-api.md).

### 3.6 Data implications

- The Data_Pack is the only data source (EVT-03). It is mounted read-only and never edited.
- Starter data is small: 8 DMAs, 17 metric rows, 5 citizen reports, 4 work orders, 3 pressure events, 5 critical sites, 5 crews, 8 gazetteer landmarks, and polygons for 2 DMAs.
- The design adds a generated, clearly labelled metrics history of 28 daily rows per DMA, so each DMA has a baseline of its own (DAT-06, DAT-07).
- Every stored record has a natural key, so replaying a file twice changes nothing (EVT-06).

See [03-data-and-ingest.md](03-data-and-ingest.md) and [12-data-note.md](12-data-note.md).

### 3.7 Non-goals

- Anything on the out-of-scope list in section 6.
- Locating a leak on a pipe. The platform ranks DMAs.
- Dispatching, scheduling or closing work without a human request.
- Writing anything back to utility systems.
- The items marked "Not planned" in section 7.

### 3.8 Open questions

Each point is marked **Open** in the document that owns it and has a working default, so none of them stops the build.

| **Open** point | Working default | Document |
|---|---|---|
| Should `sla_hours_remaining` count down as the data clock moves? | Used as supplied; the card says "SLA as supplied" | [12](12-data-note.md), [14](14-assumptions-and-limitations.md) |
| Do starter work orders consume crew slots? | No. Only assignments made in the platform do | [05](05-fusion-and-ranking.md) |
| Should a false-positive mark lower the rank? | No. The mark is recorded and shown; the humans decide | [06](06-case-workflow.md) |
| Is the Bangla alert wording natural? | The template needs a review by a native Bangla speaker | [07](07-operator-ui.md) |

### 3.9 Handoff

- The design is ready to build once the team accepts the proposed ADRs.
- Build order, risks and cut order are in [16-build-plan.md](16-build-plan.md).
- Evidence (recorded run, 2026-12-04, commit `1df8b97`, all raw output in [`ops/evidence/`](../ops/evidence/)):
  - Load test on `GET /api/v1/queue`, 10 / 25 / 50 users for 60 s each: p95 12.5 / 15.2 / 13.9 ms, p99 20.8 / 38.4 / 33.8 ms, 0 errors ([steps](../ops/evidence/loadtest/steps.md)).
  - Observability: `/health` of both services, `/metrics` at baseline, with the model service down and at the end, and the full JSON logs with excerpts per event group ([health](../ops/evidence/health/), [metrics](../ops/evidence/metrics/), [logs](../ops/evidence/logs/)).
  - Validation: the expected pattern on 8 of 8 tagged rows; the holdout leak on `DMA-BRD-005` found and the negative control `DMA-UTT-011` clean; 4 of 5 hidden `duplicate_of` links and 12 of 12 hidden `dma_id_hint` values recovered; every role changes the order in at least one state ([validation](../ops/evidence/validation/validation.md)).
  - Clean-machine run: not run on a second machine. The recorded run started from an empty volume (`down -v`) but built the image with the local layer cache, so it does not replace the clean-machine run (OPS-03, PDC-09); see [11](11-deployment-observability-load-test.md).

## 4. What the platform must do

| ID | Requirement in short | Design element | Document |
|---|---|---|---|
| CAP-01 | Watch DMA indicators and open work; show NRW risk and emerging loss patterns | Ingest of all baseline files; a per-DMA baseline in the Temporal role; a queue with one row per DMA; every work order stored as a case | [03](03-data-and-ingest.md), [04](04-intelligence-roles.md), [07](07-operator-ui.md) |
| CAP-02 | More than one risk pattern type, each with evidence and uncertainty | Six pattern types: `night_flow_uplift`, `report_cluster`, `pressure_event`, `long_open_work_order`, `billing_artifact`, `demand_surge`. Each carries the stored values it used; each role returns a confidence | [04](04-intelligence-roles.md) |
| CAP-03 | Combine citizen reports with meter and hydraulic signals; a viral post is not the truth | Citizen role removes duplicates and gives the `social` channel a lower weight. The Citizen term has the smallest weight in the score. The rule `report_vs_scada_conflict` sets the next step to `verify` | [04](04-intelligence-roles.md), [05](05-fusion-and-ranking.md) |
| CAP-04 | Rank under SLA, critical sites and crew limits | Impact role scores critical sites and SLA urgency. A crew plan allocates the free slots down the ranked list and marks the rest "no crew this shift". It is advice and never creates an assignment | [04](04-intelligence-roles.md), [05](05-fusion-and-ranking.md) |
| CAP-05 | Fuse agreeing and conflicting signals; say how confident it is | Fusion policy rules, including `agreement` and `report_vs_scada_conflict`; `confidence`, a band and `review_required` on every record | [05](05-fusion-and-ranking.md) |
| CAP-06 | Human-owned cases: assign, acknowledge, escalate, close, audit | Case state machine with those four human actions and append-only audit events | [06](06-case-workflow.md) |
| CAP-07 | Explain each recommendation with inspectable evidence | Evidence card rendered from the fusion record, with a panel per role and the list of policy rules that fired | [05](05-fusion-and-ranking.md), [07](07-operator-ui.md) |
| CAP-08 | Stay observable when ingest or a model fails | `/health`, JSON logs and `/metrics` on both services. Every fallback, gap, default and degraded state is visible in the record, the UI, a log event and a metric | [10](10-resilience.md), [11](11-deployment-observability-load-test.md) |
| CAP-09 | Handle modest load on one documented API path | `GET /api/v1/queue`, with a planned load test in three steps of 10, 25 and 50 users. **Decision:** [ADR 0012](adr/0012-locust-load-test-on-queue-endpoint.md). Result (recorded run, 2026-12-04): p95 12.5 / 15.2 / 13.9 ms and 0 errors at 10 / 25 / 50 users ([steps](../ops/evidence/loadtest/steps.md)) | [08](08-api.md), [11](11-deployment-observability-load-test.md) |
| CAP-10 | Keep working when feeds are late, incomplete or contradictory | Rules `degraded_feed`, `missing_or_late_data` and `report_vs_scada_conflict`; a fallback ranker; the queue is always served from the latest stored snapshot | [05](05-fusion-and-ranking.md), [10](10-resilience.md) |
| CAP-11 | A prototype that helps staff prioritise, with trade-offs that are easy to understand | A transparent score with fixed weights. Each row shows how much each factor contributed. **Decision:** [ADR 0008](adr/0008-fixed-weights-transparent-impact-score.md) | [05](05-fusion-and-ranking.md) |
| CAP-12 | Every alert has evidence | Every pattern carries an evidence object of stored values. Templates render only stored fields | [04](04-intelligence-roles.md), [07](07-operator-ui.md) |
| CAP-13 | Every case has an owner and a status | A case always has an owner; a transition that would leave it empty is refused. A missing assignee defaults to `control_room_coordinator` and the default is audited | [06](06-case-workflow.md) |
| CAP-14 | Physical loss or data artifact? | The `billing_artifact` pattern (a `billing_batch` flag with negative apparent loss) and a list of alternatives considered on every card | [04](04-intelligence-roles.md), [05](05-fusion-and-ranking.md) |
| CAP-15 | Impact on nearby schools and clinics | Impact role: site type and distance to the DMA centroid. The card lists the critical sites with distances | [04](04-intelligence-roles.md), [07](07-operator-ui.md) |
| CAP-16 | Safe next step: verify, acoustic survey or DMA review | `next_step` has exactly three values: `verify`, `acoustic_survey`, `dma_review`, or none. Excavation is never recommended | [05](05-fusion-and-ranking.md) |
| CAP-17 | Admit what it does not know when pressure data stops | Freshness badge per feed, "rank frozen" with the time, a caveat with timestamps, and a confidence cap below the high band | [05](05-fusion-and-ranking.md), [07](07-operator-ui.md), [10](10-resilience.md) |

## 5. What the platform must never do

The problem statement has **no disqualification clause** (CLAUDE.md section 3). Breaking one of these rules costs points under the rubric, and some would lose most of a dimension. The design treats every rule below as a hard line.

| ID | Rule | How the design enforces it | Where documented |
|---|---|---|---|
| NO-01 | No verdict of illegal use, fraud or theft; no claim of proof | System text uses "suspected loss", "needs verification", "unusual pattern". A planned wording check runs over templates and UI copy. Every card lists alternatives | [13](13-responsible-design-note.md), [07](07-operator-ui.md) |
| NO-02 | No automatic change to billing or service | The platform writes nothing back to utility systems. No next step is a billing action | [13](13-responsible-design-note.md), [05](05-fusion-and-ranking.md) |
| NO-03 | No control of physical valves | The platform has no interface to the network. No next step is a valve operation | [13](13-responsible-design-note.md), [05](05-fusion-and-ranking.md) |
| NO-04 | No high confidence on stale or missing data | Every confidence cap sits below the high band. A planned test checks this for every scenario and with each role disabled in turn | [05](05-fusion-and-ranking.md), [10](10-resilience.md) |
| NO-05 | No auto-dispatch; low confidence goes to human review | Only a human request can `assign`, `acknowledge`, `escalate` or `close`. A planned test checks that ingest, fusion and replay code cannot reach those functions. Assigning a `review_required` item needs a review note | [06](06-case-workflow.md), [13](13-responsible-design-note.md) |
| NO-06 | No punitive automation | No output is a penalty, a disconnection or an enforcement step. The design ranks DMAs and has no customer or account entity | [13](13-responsible-design-note.md) |
| NO-07 | No real customer PII | All data is synthetic (RDM-01). Operator names come from a fixed synthetic list. Free text is never written to logs (OPS-09) | [13](13-responsible-design-note.md), [11](11-deployment-observability-load-test.md) |
| NO-08 | `ground_truth_tag` never feeds ranking | Dropped at ingest and stored nowhere. A planned test fails if any running module refers to it. Only the offline validation tool reads it, straight from the Data_Pack files. **Decision:** [ADR 0011](adr/0011-ground-truth-tag-dropped-at-ingest.md) | [03](03-data-and-ingest.md), [04](04-intelligence-roles.md) |
| NO-09 | No invented readings in explanations | Templates filled only from stored fusion-record fields. A sentence is rendered only when its fields exist. No LLM. **Decision:** [ADR 0009](adr/0009-template-explanations-no-llm.md) | [07](07-operator-ui.md) |
| NO-10 | No hard-coded secrets | The stack needs no secrets. Settings are environment variables with defaults, listed in `.env.example` | [11](11-deployment-observability-load-test.md) |
| NO-11 | Starter rows are not altered | The Data_Pack is mounted read-only. A row that differs from a stored row with the same key is rejected. Generated rows are labelled `row_origin = generated`. **Decision:** [ADR 0010](adr/0010-row-origin-label-for-generated-rows.md) | [03](03-data-and-ingest.md), [12](12-data-note.md) |
| NO-12 | No submission by notebook alone | A server-rendered operator application is part of `api`. **Decision:** [ADR 0003](adr/0003-server-rendered-operator-ui.md) | [07](07-operator-ui.md) |
| NO-13 | No single global anomaly score, static colours, threshold-only colouring, unrelated chatbot or decorative AI | Four roles, each a visible term of the priority score. Every colour and badge comes from a fusion-record value. The design has no chat feature | [04](04-intelligence-roles.md), [05](05-fusion-and-ranking.md), [07](07-operator-ui.md) |
| NO-14 | No production SCADA/CIS integration; no world simulator | Input is files only: the Data_Pack and two small generated files, both documented. Nothing is written back to utility systems | [03](03-data-and-ingest.md), [12](12-data-note.md) |
| NO-15 | `illegal_connection_review` is never shown as a finding | Ingest accepts it as a valid work-order type. The UI shows "Connection review – needs verification". It adds nothing to any score and raises no pattern; a planned test checks this. No starter row uses it | [04](04-intelligence-roles.md), [06](06-case-workflow.md), [13](13-responsible-design-note.md) |

## 6. In scope and out of scope

From CLAUDE.md section 4.

| In scope | Where the design covers it |
|---|---|
| Synthetic IDs | [12](12-data-note.md) |
| DMA geometry | Ward-context list and map: [07](07-operator-ui.md) |
| Time-series metrics, pressure, work orders, citizen reports | [03](03-data-and-ingest.md), [04](04-intelligence-roles.md) |
| Multi-model fusion | [05](05-fusion-and-ranking.md) |
| Case audit | [06](06-case-workflow.md) |
| Operator UI | [07](07-operator-ui.md) |
| Deploy, health and metrics, load test | [11](11-deployment-observability-load-test.md) |
| Data methodology note | [12](12-data-note.md) |

| Out of scope | Consequence for the design |
|---|---|
| Production SCADA/CIS (the utility's live telemetry and customer systems) | File ingest only; nothing is written back (NO-14) |
| Real customer PII | Synthetic identities only (NO-07) |
| Autonomous shutoffs or billing action | No such output exists (NO-02, NO-03) |
| Verdicts of fraud or theft | Safe wording only (NO-01) |
| Organizer world simulator | Not built (NO-14, EVT-04) |

Effort guidance from the problem statement: spend time on the command platform and on fusion, not on research-grade hydraulics simulation. In line with this, the Hydraulic role uses the supplied event severity and rules with fixed weights. It does not simulate the network.

## 7. Planned versus deferred

"Planned" means the design includes it. It does not mean it exists.

| Item | CLAUDE.md | Plan |
|---|---|---|
| All MUST and MUST NOT items | — | Planned |
| Map or ward context | FN-09 SHOULD | Planned. The ward-context list is always shown. The map (2 polygons and 6 centroid markers, no basemap) is cut first if time is short |
| Citizen report NLP (Bangla and English) | FN-10 SHOULD | Planned, in the Citizen role |
| Bangla alert sample | FN-11, EXP-06 SHOULD | Planned, as a template |
| Two end-to-end flows | SCN-03 SHOULD | Planned. Flow 1 ends with Scenario E. Flow 2 ends with a feed returning live (AMB-09) |
| Automated ingest tests | DLV-11 SHOULD | Planned |
| Model and policy version in the API | DLV-12 SHOULD | Planned |
| Case audit export | DLV-13 SHOULD | Planned, as CSV |
| Prometheus/Grafana-style tooling | OPS-10 SHOULD | Optional compose profile with Prometheus only, built last and time-boxed. No Grafana. **Decision:** [ADR 0004](adr/0004-monitoring-logs-health-metrics-optional-prometheus.md) |
| CI/CD | OPS-10 SHOULD | Stretch: one workflow that runs the tests and builds the image |
| Extend map geography | DAT-08 SHOULD | Not planned. Centroid markers cover the 6 DMAs without polygons |
| Holdout validation | DAT-04 MAY | Planned as an offline test only. Never loaded into the running system |
| Public weather or OSM data | DAT-10 MAY | Not used. No basemap tiles: the coordinates are synthetic (RDM-01) and tiles would need a network at run time |
| Small generators | DAT-11 MAY | Two: the stable metrics history, and one "feed restored" status file for the recover flow (AMB-09) |
| Rainfall context | FN-12 MAY | Not planned |
| Crew scheduling sketch | FN-13 MAY | Not planned beyond the crew-capacity plan that CAP-04 needs |
| Asset graph | FN-14 MAY | Not planned |
| Kubernetes | OPS-01 (alternative) | Not planned. `docker compose` is the launch path |
| LLM-written explanations | AI-09 (allowed) | Not planned. Templates only. **Decision:** [ADR 0009](adr/0009-template-explanations-no-llm.md) |
| Login / authentication | Not in CLAUDE.md | Not built. A role switch selects the acting operator (USR-01). **Decision:** [ADR 0013](adr/0013-no-authentication-role-switch.md) |

## 8. Event constraints and the design response

| ID | Constraint | Design response | Document |
|---|---|---|---|
| EVT-01 | Seven hours | Few moving parts: two services that share one image, one SQLite file, server-rendered pages. A cut order says what is dropped first and what is never cut | [02](02-architecture.md), [16](16-build-plan.md) |
| EVT-02 | CPU only | The roles are statistics, rules and character n-gram text matching, run as pure functions on CPU. No learned model and no LLM | [04](04-intelligence-roles.md) |
| EVT-03 | Dataset is `Data_Pack/` | Mounted read-only. Ingest validates against the unmodified schema files and loads every baseline file | [03](03-data-and-ingest.md) |
| EVT-04 | No simulator; integrate the data and extend it, documented | The stored data drives everything. A data clock `as_of` stands in for "now", because the data is dated 2025. Extensions are two small generated files, labelled and documented. **Decision:** [ADR 0006](adr/0006-data-clock-as-of.md) | [03](03-data-and-ingest.md), [12](12-data-note.md) |
| EVT-05 | Demo the queue, evidence and case flow; prepare both B and C | A planned demo sequence: baseline queue and evidence card, the judge's pick of B or C, one case flow, then the resilience demonstration | [09](09-scenarios-and-demo.md) |
| EVT-06 | Tie-break: replay B and C together on the same baseline | `reset-baseline` plus idempotent `replay`. Scoring is a function of the stored data only, so B then C is designed to give the same queue as C then B. Planned tests compare both orders. **Decision:** [ADR 0014](adr/0014-rank-freeze-score-as-of-freeze-time.md), [ADR 0015](adr/0015-baseline-epochs-keep-audit-append-only.md) | [09](09-scenarios-and-demo.md), [03](03-data-and-ingest.md) |
| EVT-07 | Three tracks: application; AI / decision intelligence; deployment and testing | Application: [07](07-operator-ui.md), [06](06-case-workflow.md). Intelligence: [04](04-intelligence-roles.md), [05](05-fusion-and-ranking.md). Deployment and testing: [10](10-resilience.md), [11](11-deployment-observability-load-test.md) | as listed |
| EVT-08 | Core goal: operator app, backend, at least 3 roles, fusion, ranked queue, case workflow, deployment and testing evidence; the parts jointly drive prioritisation | Four roles (Temporal, Hydraulic, Citizen, Impact). Their four scores are the four terms of one priority score, so all of them affect rank. Fusion is a separate policy layer | [02](02-architecture.md), [05](05-fusion-and-ranking.md) |

## 9. Score map

This table shows where each scoring dimension is addressed. It does not predict a score.

| Dimension | Weight | Documents that address it |
|---|---|---|
| Intelligence and fusion | 25 | [04-intelligence-roles.md](04-intelligence-roles.md), [05-fusion-and-ranking.md](05-fusion-and-ranking.md) |
| Operator app and case workflow | 20 | [07-operator-ui.md](07-operator-ui.md), [06-case-workflow.md](06-case-workflow.md), [08-api.md](08-api.md) |
| Data ingest and scenarios | 15 | [03-data-and-ingest.md](03-data-and-ingest.md), [09-scenarios-and-demo.md](09-scenarios-and-demo.md), [12-data-note.md](12-data-note.md) |
| Resilience and safe behavior | 15 | [10-resilience.md](10-resilience.md), [13-responsible-design-note.md](13-responsible-design-note.md) |
| Deployment, observability and load test | 15 | [11-deployment-observability-load-test.md](11-deployment-observability-load-test.md) |
| Documentation and problem understanding | 10 | This document, [02-architecture.md](02-architecture.md), [12-data-note.md](12-data-note.md), [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md), setup instructions in [11-deployment-observability-load-test.md](11-deployment-observability-load-test.md) (DLV-14) |
| **Total** | **100** | Requirement-by-requirement mapping: [15-requirements-traceability.md](15-requirements-traceability.md) |

Scenarios B and C carry points in three dimensions: B exercises the conflict rule, C exercises per-DMA degraded mode, and both must replay correctly. The build plan therefore puts them first.
