# Build plan

> **Status:** Built (2026-12-04). The design below is implemented and tested. Results of the recorded run are in
> [`ops/evidence/`](../ops/evidence/) and are linked where a section asked for them; [15](15-requirements-traceability.md) maps every requirement to its tests and evidence.
> **Requirements source:** [`CLAUDE.md`](../CLAUDE.md). IDs in brackets, such as (AI-05), refer to it.

## What this document covers

This document says how the design in the other documents is planned to be built inside the 7 hours of the final (EVT-01). It gives the build order, the dependencies between the parts, three parallel workstreams, a proposed schedule, the integration checkpoints, the cut order, the build risks, and the list of evidence that must be written into the documents at the end. It was written as a plan before the build. What actually happened is recorded at the end, under section 9. The design itself is in [02-architecture.md](02-architecture.md) and the documents it links to.

Terms used below:

| Term | Meaning |
|---|---|
| Contract | A shape that two or more workstreams depend on: a record, a table, a request, a list of names |
| Fixture | A small hand-written test input or record in a frozen contract shape. Fixtures live in `tests/` only and are never loaded by the running system |
| Slot | One block of the proposed schedule |
| Checkpoint | A point where the workstreams merge their work and run it together |
| Core | The items on the never-cut list in section 7 |
| Green | Every check of the latest checkpoint passes |

## 1. Principles

| # | Principle | Why | IDs |
|---|---|---|---|
| 1 | Freeze the shared contracts first | Three workstreams can build in parallel only if the fusion record, the role output, the stored tables and the service names do not move. CLAUDE.md section 18 gives the first 30 minutes to this | EVT-01, EVT-07 |
| 2 | Get a ranked queue on screen early | A working operator UI is mandatory, and the demo shows the queue, the evidence and the case flow. The queue page is therefore started from a fixture record in the first parallel slot, before the real ranking exists | FN-06, NO-12, EVT-05 |
| 3 | Rehearse B and C before anything else | Both scenarios must be prepared because the judge picks one, and tied teams may be asked to replay B and C together on one baseline. B and C are also the scenarios the rubric scores. A, D and E come after them, in the order E, A, D | EVT-05, EVT-06, SCN-02, AMB-04 |
| 4 | Build every scored resilience behaviour; demonstrate one live | The fallback ranker, invalid-ingest rejection, human review and per-DMA degraded mode are all planned. The planned live demonstration is stopping the model service | AMB-06, RES-01, RES-02, RES-03, RES-06, RES-07 |
| 5 | Small steps that each end in something that runs | Each step has a "done when" check. A step that is not done does not block the others for long, because the cut order says what to drop | EVT-01, DLV-01 |
| 6 | Stretch items last | The CI workflow and the Prometheus profile are recommended, not mandatory. They start only when everything else is green | OPS-10 |
| 7 | Evidence is recorded from real runs only | Every "Pending" item stays pending until its run has happened. A run that did not happen is reported as not run | DLV-07, DLV-09 |

The design is kept small so that it fits the time. **Decision:** two backend services built from one image, one SQLite file and server-rendered pages. See [ADR 0001](adr/0001-api-plus-stateless-intelligence-service.md), [ADR 0002](adr/0002-sqlite-datastore-single-api-process.md), [ADR 0003](adr/0003-server-rendered-operator-ui.md) and [ADR 0007](adr/0007-python-fastapi-backend.md). The 7-hour limit is one of the drivers of each (EVT-01).

## 2. The seven steps of CLAUDE.md section 18

CLAUDE.md section 18 gives a critical path of seven steps. The table maps each step to what is planned, where it lives and how the team will know it is done. Every "done when" is a planned check, not a result. The slot numbers refer to section 5.

| Step | What is built | Module and document | Done when (planned check) | Slot |
|---|---|---|---|---|
| 1. First 30 minutes: read the Data_Pack, freeze the fusion output record | The README facts and the schema-required fields are read (RDM-01 to RDM-12; AMB-02 and AMB-05 are already resolved). The shared contracts of section 4.2 are frozen. The proposed schedule also starts the compose skeleton here | Fusion record: [05-fusion-and-ranking.md](05-fusion-and-ranking.md). Role output: [04-intelligence-roles.md](04-intelligence-roles.md). Tables: [03-data-and-ingest.md](03-data-and-ingest.md) | The contracts are written down and agreed by all three workstreams. A fixture fusion record exists. `docker compose up --build` starts `api` and `intelligence`, and `/health` answers on both (OPS-01, OPS-04) | 1 |
| 2. Ingest spine | Normalisation, validation against the unmodified schemas, the reject log, the history generator, the baseline load and the data clock `as_of`. **Decision:** [ADR 0006](adr/0006-data-clock-as-of.md), [ADR 0010](adr/0010-row-origin-label-for-generated-rows.md), [ADR 0011](adr/0011-ground-truth-tag-dropped-at-ingest.md) | Modules `ingest`, `scenarios`, the history generator in `tools/`. [03-data-and-ingest.md](03-data-and-ingest.md), [12-data-note.md](12-data-note.md) | The baseline loads the eight files of DAT-01 through validation (DAT-05). `samples/invalid_ingest.csv`, run separately, gives six rejections, each with a reason code, and no accepted row (DAT-03, RES-02, Q-08, INV-01 to INV-06). The 224 generated rows are stored with `row_origin = generated` and the starter rows are unchanged (DAT-06, DAT-07, NO-11). One planned test per quirk (Q-01 to Q-08, DLV-11) | 2 |
| 3. Roles, then fusion | The four roles behind `POST /v1/score`; the fusion policy with `confidence` and `review_required`; the crew plan; the rules-only fallback ranker. **Decision:** [ADR 0008](adr/0008-fixed-weights-transparent-impact-score.md) | Modules `roles.*` in `intelligence`; `fusion` and `ranking` in `api`. [04-intelligence-roles.md](04-intelligence-roles.md), [05-fusion-and-ranking.md](05-fusion-and-ranking.md) | Each role returns the contract output and has its own term in the priority score (AI-01, AI-02). Each snapshot has one fusion record per DMA, 8 in total, with both `confidence` and `review_required` (AI-03, AI-04, AI-06). The conflict rule is in the fusion trace (AI-05). With the model service stopped, the fallback ranker produces the queue (RES-01). The import-rule test passes: code in `api` never imports role code | 2, 3 |
| 4. Operator UI | The queue with factor bars, the evidence card, the case pages with the audit timeline, freshness badges per feed. **Decision:** [ADR 0003](adr/0003-server-rendered-operator-ui.md), [ADR 0005](adr/0005-work-orders-stored-as-cases.md), [ADR 0013](adr/0013-no-authentication-role-switch.md) | Modules `explain`, `cases`, the pages in `api`. [07-operator-ui.md](07-operator-ui.md), [06-case-workflow.md](06-case-workflow.md), [08-api.md](08-api.md) | The queue shows every ranking factor (FN-03). A high-impact item opens to its evidence card (EXP-01). One case transition is made in the UI and appears in the audit timeline (CASE-03, CASE-04). A case shows who it was sent to, its owner, the next step and its status (USR-03) | 2, 3 |
| 5. Scenario replay: B, C and B+C on one baseline; then E, A, D | `nrwctl reset-baseline` and `nrwctl replay`, idempotent; the rank freeze; the replay-order tests. **Decision:** [ADR 0014](adr/0014-rank-freeze-score-as-of-freeze-time.md), [ADR 0015](adr/0015-baseline-epochs-keep-audit-append-only.md) | Modules `scenarios`, `ranking`, `nrwctl`. [09-scenarios-and-demo.md](09-scenarios-and-demo.md) | The acceptance checks of B and C pass (SCN-B1 to SCN-B5, SCN-C1 to SCN-C6). The planned tests show the same queue for B then C and for C then B, and no change when B is replayed twice (EVT-06, SCN-02). After that: E (CASE-07, SCN-E1 to SCN-E5), then A (SCN-A1 to SCN-A3), then D (SCN-D1, SCN-D2), in the order of AMB-04 | 3, 4, 5 |
| 6. Evidence pack | The load-test run, the stop-the-model resilience demonstration, the architecture diagram checked against the build, the data note and the responsible-design note. **Decision:** [ADR 0012](adr/0012-locust-load-test-on-queue-endpoint.md) | [11-deployment-observability-load-test.md](11-deployment-observability-load-test.md), [10-resilience.md](10-resilience.md), [02-architecture.md](02-architecture.md), [12-data-note.md](12-data-note.md), [13-responsible-design-note.md](13-responsible-design-note.md) | The load-test table holds latency and errors for each step (OPS-06, DLV-09). The model-service stop and start has been rehearsed and its evidence captured (AMB-06, RES-07, DLV-08). The observability evidence is captured (DLV-07). The Pending items of section 9 are filled or reported as not run | 6, 7 |
| 7. Last 15 minutes: clean-machine deploy run, then PDC-01 to PDC-13 | Nothing new is built | [11-deployment-observability-load-test.md](11-deployment-observability-load-test.md), [09-scenarios-and-demo.md](09-scenarios-and-demo.md) | The documented launch works from a fresh clone on a clean machine (OPS-01 to OPS-03, PDC-09). Each of PDC-01 to PDC-13 is ticked only if it is built and can be shown live. The application runs end to end and the demo has been rehearsed (DLV-01, DLV-10) | 8 |

## 3. Dependency graph

An arrow means "must exist before". Parts with no path between them can be built at the same time. The dashed arrow marks optional work.

```mermaid
flowchart TD
    C0["Freeze contracts: fusion record, role output, tables"]
    SK["Compose skeleton with /health"]
    GEN["History generator: 224 labelled rows"]
    ING["Ingest spine: normalise, validate, reject log"]
    BASE["Baseline load and epochs"]
    CLK["Data clock as_of"]
    RFX["Roles against fixtures"]
    UFX["Queue page and evidence card from a fixture record"]
    MS["Model service with the four roles"]
    FUS["Fusion policy: rules, confidence, review_required"]
    FB["Fallback ranker and model-service probe"]
    CREW["Crew plan"]
    SNAP["Recompute and ranking snapshot"]
    UI["Queue and evidence card on real snapshots"]
    CASE["Cases, audit, review note"]
    RPL["Replay of B and C"]
    FRZ["Rank freeze"]
    ORD["Replay-order tests"]
    CP["Integration checkpoint: rehearse B, C and B+C"]
    SE["Scenario E path"]
    SAD["Scenarios A and D"]
    REV["Analyst review and Bangla alert"]
    OBS["Logs, metrics, PII filter"]
    DRILL["Resilience drills"]
    LOAD["Load-test run"]
    EVID["Fill evidence into the documents"]
    STR["Stretch items"]
    CLEAN["Clean-machine run, PDC-01 to PDC-13, final rehearsal"]

    C0 --> SK
    C0 --> RFX
    C0 --> UFX
    SK --> ING
    ING --> BASE
    GEN --> BASE
    BASE --> CLK
    BASE --> CASE
    RFX --> MS
    SK --> MS
    MS --> FUS
    CLK --> FUS
    CLK --> FB
    FUS --> CREW
    FUS --> SNAP
    FB --> SNAP
    CREW --> SNAP
    SNAP --> UI
    UFX --> UI
    UFX --> CASE
    ING --> RPL
    BASE --> RPL
    RPL --> FRZ
    FUS --> FRZ
    FRZ --> ORD
    SNAP --> ORD
    UI --> CP
    CASE --> CP
    ORD --> CP
    CP --> SE
    CP --> SAD
    CP --> REV
    CP --> OBS
    CP --> LOAD
    OBS --> DRILL
    SE --> EVID
    SAD --> EVID
    REV --> EVID
    DRILL --> EVID
    LOAD --> EVID
    EVID -.-> STR
    EVID --> CLEAN
```

What the graph shows:

| Point | Detail |
|---|---|
| Main chain | Contracts, skeleton, ingest, baseline, data clock, fusion, snapshot, replay-order tests, checkpoint, load test, evidence, clean-machine run. A delay on this chain delays the end |
| Independent of the roles | The fallback ranker needs only the stored data and the data clock. It is planned without any role code, so it can be written while the roles are still being finished (RES-01) |
| Needs both B and C | The load test is planned to run after baseline, B and C, so that the queue contains frozen and degraded rows. It cannot start before the checkpoint (OPS-06) |
| Needs cases and replay | Scenario E merges a work-order update into `CASE-WO-8831`. It needs the case model and the replay path (CASE-07) |
| First hand-over between workstreams | The Temporal role is designed to return score 0 with the caveat "insufficient baseline" when it has fewer than 7 usable baseline rows. Its fixtures therefore need baseline rows, and the generated history CSV is passed to the Intelligence workstream as soon as it exists |

## 4. Three workstreams

### 4.1 Who owns what

EVT-07 names three tracks: Application; AI / decision intelligence; Deployment and testing. The plan uses one workstream per track. A workstream is a set of work, not a head count.

**Proposal, the team can adjust it.** EVT-07 names no track for ingest and replay. The plan places them in the Deployment and testing workstream, next to "degrade safely", because the stale-data path and the replays are tested together.

| Workstream | EVT-07 track | Owns | Planned folders |
|---|---|---|---|
| Application | Operator queue/map, case workflow, explanations | Queue page, evidence card, status strip, role switch, case pages, case state machine, audit events and export, review note, analyst reviews, Bangla alert sample, wording lint. Cut-first pages: map, ingest log | `nrw/api/` (routes, templates, static), `nrw/cases/`, the explain templates in `nrw/fusion/` |
| Intelligence | At least 3 intelligence roles, fusion, ranking, uncertainty | The four roles, the model service, the fusion policy and policy file, confidence and `review_required`, the crew plan, the recompute that builds the scoring request and writes the snapshot, the fallback ranker and the model-service probe, the offline validation harness | `nrw/intelligence/`, `nrw/fusion/`, `tools/validate_offline.py` |
| Deployment and testing | Deploy, observe, degrade safely, load test | Compose file and image, settings, ingest and the reject log, history generator, baseline load and epochs, data clock, `nrwctl`, replay, the rank freeze with the replay-order tests, logs, metrics and the PII filter, resilience drills, load test, clean-machine run | `docker-compose.yml`, `Dockerfile`, `.env.example`, `nrw/ingest/`, `nrw/common/`, `nrw/cli.py`, `tools/generate_history.py`, `data/generated/`, `ops/` |

Two shared places need care:

- `nrw/fusion/` is used by all three workstreams: the policy and the fallback ranker (Intelligence), the rank freeze (Deployment and testing) and the explain templates (Application). **Proposal:** each of these is kept in its own file, so the workstreams do not edit the same file.
- `tests/` is shared. A test is written with the code it guards, by the workstream that owns that code. There is no separate test slot.

The repository `README.md` lists three working branches, `one`, `two` and `three`, beside `main`. **Proposal:** one working branch per workstream, merged into `main` at each checkpoint of section 6, so that `main` always holds the last version that ran end to end. **Open:** which workstream uses which branch, and who works in which workstream.

### 4.2 Contracts the workstreams share

These are frozen in slot 1. After that, a change to any of them is agreed by all three workstreams before it is made.

| # | Contract | Written by | Read by | Defined in |
|---|---|---|---|---|
| 1 | The fusion record: one per DMA per snapshot | Intelligence (`fusion`) | Application (queue, evidence card, alert, audit reference); Deployment and testing (tests, logs) | [05-fusion-and-ranking.md](05-fusion-and-ranking.md), section 9 |
| 2 | The role output, and the request and response of `POST /v1/score` | Intelligence (roles) | Intelligence (`fusion`, and the recompute that builds the request from the stored tables) | [04-intelligence-roles.md](04-intelligence-roles.md), section 2; [08-api.md](08-api.md), section 5 |
| 3 | The stored tables and their natural keys | Deployment and testing | All | [03-data-and-ingest.md](03-data-and-ingest.md), section 2 |
| 4 | The operator API paths and the error envelope; HTML and JSON routes call the same service functions | The workstream that owns the function behind each path | All; the load test uses `GET /api/v1/queue` (CAP-09) | [08-api.md](08-api.md) |
| 5 | The case transition table and the audit event fields | Application | Deployment and testing (the Scenario E merge) | [06-case-workflow.md](06-case-workflow.md) |
| 6 | The policy file and the two version strings, `policy-0.1.0` and `roles-0.1.0` (DLV-12) | Intelligence | All | [05-fusion-and-ranking.md](05-fusion-and-ranking.md), section 10 |
| 7 | Reason codes, log event names and log fields | Deployment and testing | All | [03-data-and-ingest.md](03-data-and-ingest.md), [11-deployment-observability-load-test.md](11-deployment-observability-load-test.md) |
| 8 | Compose service names (`api`, `intelligence`), the published port and the settings | Deployment and testing | All | [11-deployment-observability-load-test.md](11-deployment-observability-load-test.md) |

Two rules of the design make parallel work safer:

- A role that returns `unavailable` is already a handled case: its term counts as 0 and the gap is shown (RES-05). So the real chain can run end to end before all four roles are finished, with an unfinished role reported as `unavailable`, for example by listing it in the `DISABLED_ROLES` setting.
- Every module logs through one shared helper from the start, using the frozen event names. The PII filter is one filter on the log handler (OPS-09), so it is added later without changing any call site.

## 5. Proposed schedule

**This schedule is a proposal. The team can adjust it.** CLAUDE.md section 18 names a time for only two steps: the first 30 minutes and the last 15 minutes. Everything between them is this plan's proposal. The slots add up to 7 hours (EVT-01).

| Slot | Time | Minutes | Mode | Work | The slot ends when |
|---|---|---|---|---|---|
| 1 | 0:00–0:30 | 30 | Together | Read the Data_Pack README and schemas. Freeze the contracts: fusion record, role output, tables. Compose skeleton with `/health` | Checkpoint 1 |
| 2 | 0:30–1:45 | 75 | Parallel | See the split below | Checkpoint 2 |
| 3 | 1:45–3:45 | 120 | Parallel | See the split below | All three workstreams are merged and ready to rehearse |
| 4 | 3:45–4:30 | 45 | Together | Integration checkpoint: rehearse B, C and B+C. The core must be demo-able here | Checkpoint 3 |
| 5 | 4:30–5:15 | 45 | Parallel | Scenario E path, then A and D; analyst review; Bangla alert | Checkpoint 4 |
| 6 | 5:15–5:50 | 35 | Led by Deployment and testing; the others support | Logs, metrics, PII filter; resilience drills; the load-test run | Checkpoint 5 |
| 7 | 5:50–6:40 | 50 | Together | Fill the evidence into the documents (section 9). Stretch items only if everything is green | Checkpoint 6 |
| 8 | 6:40–7:00 | 20 | Together | Clean-machine run, PDC-01 to PDC-13, final rehearsal. This slot contains the last 15 minutes that CLAUDE.md section 18 names | The demo is ready (DLV-10) |

The split of the parallel slots:

| Slot | Application | Intelligence | Deployment and testing |
|---|---|---|---|
| 2 | Queue page and evidence card from a fixture record | Roles against fixtures | Ingest spine with the reject log, history generator, baseline load and data clock |
| 3 | Cases, audit, review note | Roles complete and the model service, fusion policy, fallback ranker, crew plan | Replay for B and C, rank freeze, replay-order tests |
| 5 | Analyst review, Bangla alert; the case side of Scenario E (closure shown in the audit timeline) | The checks for Scenarios A and D; any fusion rule outside the never-cut set that is not in yet (`billing_artifact`, `demand_surge`, `agreement`) | The Scenario E replay path |

Notes on the schedule:

- **Order inside slot 5.** E comes first, then A, then D (AMB-04). If the slot runs short, "polish on Scenarios A and D" is the last item of the cut order.
- **Slot 3, first target.** The fixture record behind the queue page is replaced by a real snapshot as soon as the model service returns its first role outputs. The remaining roles and rules are then added in small steps.
- **Slot 6, drills.** The model-service stop and start is rehearsed as it will be shown live (RES-01, AMB-06). The invalid-ingest run is repeated (RES-02). The planned tests for RES-04 and RES-05 are run. Scenario C covers RES-06.
- **Slot 6, load test.** Three steps of 10, 25 and 50 users, 60 seconds each, on `GET /api/v1/queue`, after baseline, B and C (OPS-06, CAP-09). The method is in [11-deployment-observability-load-test.md](11-deployment-observability-load-test.md).
- **Slot 7, stretch items.** The CI workflow and the optional Prometheus profile (OPS-10). **Decision:** [ADR 0004](adr/0004-monitoring-logs-health-metrics-optional-prometheus.md). The Prometheus profile is time-boxed, run once end to end, and removed from the repository if it does not work.
- **Slot 8, final rehearsal.** The demo sequence of [09-scenarios-and-demo.md](09-scenarios-and-demo.md), section 11: the queue, the evidence card, the judge's pick of B or C, one case flow, the resilience demonstration (EVT-05). `reset-baseline` is run before it, because the volume keeps state between runs.
- **Two items have no named slot.** The generated `c-restore` file is proposed for slot 3, with the Scenario C replay, because the end of the freeze is tested with it (AMB-09); if slot 3 is full it moves to slot 5. The offline validation harness is proposed for the Intelligence workstream during slot 6, so that its output is ready for slot 7 (AI-08); its role-ablation run and holdout test are on the cut order.

## 6. Integration checkpoints

At a checkpoint the workstreams merge and run the stack together with the documented launch command. The checks are planned; their outcomes are recorded only when they happen.

| # | Time | What is integrated | Planned check | If it fails |
|---|---|---|---|---|
| 1 | 0:30 | The frozen contracts and the compose skeleton | Every workstream has the same written fusion record, role output and tables. Both containers start and `/health` answers (OPS-01, OPS-04). The skeleton builds and starts on every team machine | Do not start slot 2 on a contract that is still disputed; settle it first |
| 2 | 1:45 | Ingest, generated history, baseline, data clock; role functions; fixture-driven pages | The baseline loads through validation and `as_of` is derived from the stored data (expected from the files: 2025-12-01T16:14:00Z, the time of the latest starter report, `RPT-1003`). The six rows of `invalid_ingest.csv` are rejected with reasons. Each role returns contract-shaped output on its fixtures. The queue page and the evidence card render the fixture record | Ingest and baseline come first: the other two workstreams help until the baseline loads |
| 3 | 3:45–4:30 | The whole chain on real data: ingest, roles, fusion, snapshot, queue, evidence card, cases | `nrwctl reset-baseline`, then `replay b`; reset, then `replay c`; reset, then B and C in both orders. The acceptance checks of [09-scenarios-and-demo.md](09-scenarios-and-demo.md), sections 3 to 5, are walked through on the UI (SCN-B1 to SCN-B5, SCN-C1 to SCN-C6, EVT-06). One case transition is made and appears in the audit (CASE-03). The model service is stopped once to see the fallback banner (RES-01) | Nothing from slot 5 starts until B, C and B+C pass. Apply the cut order of section 7 |
| 4 | 5:15 | Scenario E, A and D; analyst review; Bangla alert | The acceptance checks of [09-scenarios-and-demo.md](09-scenarios-and-demo.md), sections 6 to 8. A review is recorded in the audit and changes no score (USR-04). The alert renders only from fusion-record fields (EXP-06) | Keep E; cut the polish on A and D |
| 5 | 5:50 | Observability, drills, load test | The log, `/health` and `/metrics` samples and the load-test output are saved as raw files. The PII test passes (OPS-09) | The load test and the logs are on the never-cut list: they take priority over any stretch item |
| 6 | 6:40 | The documents with their evidence | Every Pending item of section 9 is either filled from a real run or reported as not run | Leave an item as Pending; never fill it with an estimate |

Checkpoint 3 is the point where the application must work end to end (DLV-01). From checkpoint 5 on, only evidence, fixes and stretch items are worked on.

The demo sequence has one **Open** point of its own, recorded in [09-scenarios-and-demo.md](09-scenarios-and-demo.md), section 10: the order of `c-restore` and the case flow when the judge picks C. It is decided in rehearsal at checkpoint 3.

## 7. Cut order and never-cut list

### 7.1 Cut order

If the build is behind at a checkpoint, items are dropped in this order, first cut first. Each cut is written into [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md) and into the affected document.

| Cut | Item | What still holds after the cut | IDs |
|---|---|---|---|
| 1 | CI workflow | Nothing mandatory is lost; the tests are run by hand | OPS-10 |
| 2 | Prometheus profile | `/health`, JSON logs and `/metrics` stay always on. Plain logs meet the minimum | OPS-10, OPS-04 |
| 3 | Map page | The ward-context list on the queue page is always shown. Loading the boundary file is mandatory only if a map is used | FN-09, DAT-02 |
| 4 | Ingest-log page | The same data stays available from the API and the logs | RES-02 |
| 5 | Role-ablation run | The validation approach keeps the tagged-row comparison and the scenario acceptance checks | AI-08 |
| 6 | Holdout test | The holdout file is optional | DAT-04 |
| 7 | Dedup rule (c), text similarity | Rules (a) and (b) still meet the dedup requirement | Q-02 |
| 8 | The CUSUM | The percentage deviation alone still raises `night_flow_uplift` | FN-02 |
| 9 | Per-case audit export | The all-cases export stays | DLV-13 |
| 10 | Queue auto-refresh | The operator reloads the page by hand; a replay or the fallback banner then shows after a reload. No requirement depends on the auto-refresh | none |
| 11 | Polish on Scenarios A and D | B, C and E are unaffected. A and D are not separately scored | AMB-04 |

### 7.2 Never cut

These items are the core. No cut may remove or weaken them. When time is short they take priority over every item of the cut order.

| Never cut | IDs |
|---|---|
| Validated ingest with the reject log | DAT-05, DAT-03, RES-02 |
| The labelled generated history | DAT-06, DAT-07, EXP-05 |
| The core signal of each of the four roles (for example, the night-flow deviation without the CUSUM, and dedup rules (a) and (b) without rule (c)) | AI-01, AI-02, AMB-01 |
| Fusion with `role_unavailable`, `degraded_feed`, `missing_or_late_data`, `report_vs_scada_conflict`, confidence and `review_required` | AI-04, AI-05, AI-06, RES-05, RES-06, FN-04, NO-04 |
| The fallback ranker | RES-01, AMB-06 |
| The rank freeze | AMB-07, RES-06 |
| The queue, the evidence card, one live case transition and the audit | FN-03, EXP-01, CASE-03, CASE-04 |
| Replay of B, C and B+C | SCN-02, EVT-05, EVT-06 |
| Compose launch with health and logs | OPS-01, OPS-04 |
| The load test | OPS-06, DLV-09 |
| The required documents | DLV-02, DLV-03, DLV-06, DLV-14 |

## 8. Build risks and first-hour mitigations

| # | Risk | What goes wrong | First-hour mitigation | Later check |
|---|---|---|---|---|
| 1 | A JSON Schema validator skips `format: date-time` unless format checking is switched on with its extra dependency | The row with `ts = not-a-timestamp` would be accepted (INV-02) | Ingest checks timestamps explicitly. Write the INV-02 test in the first hour | Checkpoint 2: the invalid-ingest run |
| 2 | An empty `dma_id` passes `type: string` | The row with no `dma_id` would be accepted or would get the wrong reason (INV-06) | Build the "empty becomes null" step and the required-field check before the schema check, with the INV-06 test | Checkpoint 2 |
| 3 | Character n-grams cannot match Bangla script against English | Reposts across languages would not be grouped (Q-02, SCN-B2). With the initial parameters the Scenario B burst is also close to the `report_cluster` threshold; this is a design estimate, not a result | Start the bilingual keyword list and its test table (the 10 burst texts and the 5 starter texts) with the Citizen role at the start of slot 2. The conflict rule is designed to also accept a raw-count spike, so it does not depend on the cluster alone | Checkpoint 3: the Scenario B checks |
| 4 | Anything that depends on replay order | B then C would differ from C then B (EVT-06) | Keep fusion and the rank freeze pure functions of the stored data, the data clock and the policy file. **Decision:** [ADR 0014](adr/0014-rank-freeze-score-as-of-freeze-time.md), [ADR 0015](adr/0015-baseline-epochs-keep-audit-append-only.md) | Slot 3: the replay-order tests are written as soon as replay exists |
| 5 | A wall clock leaking into scoring | Every record dated 2025 would look about a year stale | Freeze the rule in slot 1: roles, fusion and the fallback ranker take an evaluation time and never read the wall clock. **Decision:** [ADR 0006](adr/0006-data-clock-as-of.md) | The planned clock-guard test |
| 6 | An overlay that writes nulls or zeros over readings | The last known readings would be lost in Scenario C (Q-04, SCN-C3) | Freeze flag overlays as their own table in slot 1; they never change a metric row | Planned test: after Scenario C every stored metric value is unchanged |
| 7 | `review_required` set on every row | The flag would carry no information | Freeze in slot 1 that every weight, threshold and cap lives in the one policy file, so they can be tuned without code changes. The aim is that a live DMA whose roles agree can reach the high band | Checkpoint 3: read the baseline queue for this. The parameters are fixed before the validation run, and any later change is recorded |
| 8 | Clean-machine failures: a path with a space, arm64 against x86 packages, a port already in use, the network needed for the first build | The launch would fail in front of the judges (OPS-03, PDC-09) | At checkpoint 1, build and start the skeleton on every team machine from the real repository path, which contains a space. The compose file uses relative paths only; the port is the `API_PORT` setting | Slot 8: the clean-machine run. The first build needs internet access, so the run starts at the beginning of the slot |

Two more risks come from the schedule itself:

| Risk | Mitigation |
|---|---|
| A contract changes after slot 1 | The change rule of section 4.2. The fixture record and the fixtures are updated in the same change |
| The clean-machine run is late and short | Checkpoint 1 already builds on every team machine. Any dependency added later is added to `requirements.txt` at once, so the image always builds from the repository alone |

## 9. Evidence to fill into the documents at the end

Every item below is written today as "Pending: recorded after the run". Slot 7 fills them. The rules:

- A value is copied from a real run: a command output, a log line, a test report, a screen.
- An item whose run did not happen keeps its Pending mark, or says "not run" with the reason.
- An item that was cut is recorded as cut, with what still holds (section 7.1).
- No expected rank, score, confidence value or deduplicated count is written in advance.

| Document | Pending item | Source of the evidence |
|---|---|---|
| [03-data-and-ingest.md](03-data-and-ingest.md) | Results of the planned ingest tests (DLV-11) | The test run |
| [04-intelligence-roles.md](04-intelligence-roles.md) | Role outputs for the planned checks of each role; the validation results table (AI-08, DLV-04) | The offline validation harness; the test run |
| [05-fusion-and-ranking.md](05-fusion-and-ranking.md) | The high-band test (NO-04); how each scenario exercised the policy | The test run; the scenario replays |
| [06-case-workflow.md](06-case-workflow.md) | Scenario E closure; the walk-through on `CASE-WO-8831` | The Scenario E replay; the case flow of the rehearsal |
| [07-operator-ui.md](07-operator-ui.md) | Screens of the queue, the evidence card and a case transition; the wording-lint result (GRD-02, GRD-06) | The rehearsal; the test run |
| [08-api.md](08-api.md) | Results on the documented load-test path (CAP-09) | The load-test run |
| [09-scenarios-and-demo.md](09-scenarios-and-demo.md) | Evidence for B, C, B+C, E, A, D and the two end-to-end flows; the status of PDC-01 to PDC-13 | The replays; slot 8 |
| [10-resilience.md](10-resilience.md) | Results for RES-04 and RES-05; the four scored behaviours; the model-service stop run (DLV-08) | The test run; the drills of slot 6 |
| [11-deployment-observability-load-test.md](11-deployment-observability-load-test.md) | The clean-machine run record (PDC-09); the load-test table with host specification and commit (DLV-09); the hygiene checklist; `/health`, `/metrics` and log excerpts (DLV-07) | Slots 6 and 8 |
| [12-data-note.md](12-data-note.md) | Generator seed, `generator_version`, rows written and the generator checks; schema validation of the `c-restore` file; the holdout result if the test is kept | The generator run; the ingest run |
| [13-responsible-design-note.md](13-responsible-design-note.md) | Results of the planned checks behind the note (its section 9.1), such as the wording lint and the PII check (OPS-09) | The test run |
| [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md) | Its Pending rows; each **Open** item resolved during the build; each cut that was made | The runs above; the build itself |
| [15-requirements-traceability.md](15-requirements-traceability.md) | Any change caused by a cut | Section 7.1 |
| [02-architecture.md](02-architecture.md) | The architecture diagram checked against the built system (DLV-03, PDC-10) | The built stack |

### 9.1 What actually happened (2026-12-04)

**Schedule followed.** The build did not use the three parallel workstreams or the branch split of section 4.1. It ran as one stream on the branch `siam`, in ten milestones (M0 to M9), each committed when its tests passed. The milestone order kept the dependency order of section 3: contracts first, then ingest, roles, fusion, cases and API, UI, scenario tests, observability and load test, and evidence last. Commit times (UTC+6) from `git log`:

| Milestone | What it added | Commit | Time |
|---|---|---|---|
| M0 | Design documents and ADRs | `1b2cb8c`, `6f76722` | 13:30, 13:34 |
| M1 | Service skeleton, shared contracts, compose file, policy file | `9565154` | 13:40 |
| M2 | Validated ingest, generated history (224 rows), baseline epochs | `e3d8723` | 13:46 |
| M3 | The four intelligence roles and the scoring request builder | `5464d88` | 13:51 |
| M4 | Fusion policy, ranking, crew plan, rank freeze, fallback ranker, recompute, probe | `0d91137`, `fd3e626` | 13:57, 13:58 |
| M5 | Cases, transitions, analyst reviews, audit export, operator API, `nrwctl`, scenario replays | `60658a2`, `7291c0e` | 14:03, 14:08 |
| M6 | Operator UI, wording lint | `3806d05` | 14:24 |
| M7 | Scenario acceptance tests, one per check of [09](09-scenarios-and-demo.md) | `b0a6a7f` | 14:26 |
| M8 | Log catalogue, PII test, load test, offline validation harness | `4fc0f2d`, `a1b0114` | 14:34, 14:36 |
| M9 | Probe fix, evidence capture script, recorded run, results in the documents | `cf9ba7d` to `503554e` and later | 14:41 onward |

The design documents took most of the time before 13:30. The commit times show when each milestone was finished, not how long its work took.

**Checkpoint outcomes.** The checkpoints of section 6 were replaced by the test suite, which grew at every milestone and was run before every commit. At the end it has 243 tests, and all of them pass. The recorded run of 2026-12-04 (08:43Z to 08:51Z, commit `1df8b97`) took the place of checkpoints 3 to 6 on the running stack: B, C and B+C in both orders, the case flow, the model-service stop and start, one role down, both end-to-end flows, A, D, the load test and the validation harness ([step log](../ops/evidence/run/steps.log)). One defect was found in a live run of the stack and fixed before the recorded run: the model-service probe thread stopped on its first status change, so stopping the model service did not engage the fallback ranker. The tests had run with the probe disabled. The fix added a test that drives the probe through a model service that goes down and comes back (`cf9ba7d`).

**Cuts.** Only the first item of the cut order, the CI workflow, was not built. Everything else in section 7.1 is in the build. The list is recorded in [14](14-assumptions-and-limitations.md), section 6.2.

**Not done.** The clean-machine run on a second machine (slot 8, PDC-09) has not happened. The recorded run started from an empty volume but used the local image cache ([11](11-deployment-observability-load-test.md)). No rehearsal in a browser is recorded either: the evidence run drove the UI through its HTTP forms.
