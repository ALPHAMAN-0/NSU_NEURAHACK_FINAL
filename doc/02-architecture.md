# System architecture

> **Status:** Built (2026-12-04). The design below is implemented and tested. Results of the recorded run are in
> [`ops/evidence/`](../ops/evidence/) and are linked where a section asked for them; [15](15-requirements-traceability.md) maps every requirement to its tests and evidence.
> **Requirements source:** [`CLAUDE.md`](../CLAUDE.md). IDs in brackets, such as (AI-05), refer to it.

## What this document covers

This document describes the architecture of the Water Loss & Leak Prioritization Command Platform: the required diagram (DLV-03), the containers, the modules, the data flow of one ranking run, the clock, the technology choices and the repository layout. Together with the documents it links to, it is the "architecture and data flow" part of the documentation (DLV-14). Details of each part live in the sibling documents; this one shows how the parts fit.

Terms used throughout:

| Term | Meaning |
|---|---|
| DMA | District metering area. The Data_Pack has 8 (`samples/dma_master.csv`) |
| Role | One of the four intelligence modules: Temporal, Hydraulic, Citizen, Impact |
| Fusion record | The single result for one DMA: scores per role, rules that fired, `confidence`, `review_required`, next step |
| Snapshot | One complete ranking: one fusion record per DMA, written by one recompute |
| Recompute | One run that reads the stored data, scores it and writes a new snapshot |
| `as_of` | The data clock: the latest event time in the stored data (section 7) |
| Epoch | One baseline load. `reset-baseline` starts a new one |

## 1. Architecture at a glance

The diagram follows the chain DLV-03 asks for: ingest, roles, fusion, app, monitoring.

```mermaid
flowchart TD
    files["Data_Pack files, mounted read-only"]
    gen["Generated metrics history, labelled as generated"]

    subgraph s1["INGEST - stage 1, inside api"]
        ingest["ingest: normalise, validate against the schemas, reject and log"]
        store[("STORE: one SQLite file")]
    end

    subgraph s2["ROLES - stage 2, intelligence service, stateless"]
        score["POST /v1/score"]
        temporal["Temporal / NRW anomaly role"]
        hydraulic["Hydraulic / stress role"]
        citizen["Citizen reports role"]
        impact["Impact role"]
    end

    subgraph s3["FUSION - stage 3, inside api"]
        fusion["Fusion policy and ranking"]
        fallback["Fallback ranker: rules only, no role code"]
        snapshot["Ranking snapshot: one fusion record per DMA"]
    end

    subgraph s4["APP - stage 4, inside api"]
        app["Operator UI and JSON API: queue, evidence card, cases and audit, ward context"]
    end

    subgraph s5["MONITORING - stage 5: logs + /health + /metrics"]
        mon["JSON logs, /health and /metrics on both services"]
        prom["Prometheus (optional, compose profile obs)"]
    end

    files --> ingest
    gen --> ingest
    ingest --> store
    store -->|"shared context and one input bundle per DMA"| score
    score --> temporal
    score --> hydraulic
    score --> citizen
    score --> impact
    temporal -->|"role output"| fusion
    hydraulic -->|"role output"| fusion
    citizen -->|"role output"| fusion
    impact -->|"role output"| fusion
    store -->|"stored data only"| fallback
    fusion -.->|"scoring call fails or all four roles unavailable"| fallback
    fusion --> snapshot
    fallback --> snapshot
    snapshot --> app
    app -->|"case actions and audit events"| store
    app --> mon
    ingest -.-> mon
    score -.-> mon
    fusion -.-> mon
    mon -.->|"scraped only when the profile is on"| prom
```

| Stage | Runs in | What it will do | Detail |
|---|---|---|---|
| Ingest | `api` | Parse, normalise and validate every file; reject bad rows with a logged reason; store the rest | [03-data-and-ingest.md](03-data-and-ingest.md) |
| Roles | `intelligence` | Four separate role modules score each DMA. Each role is one named module behind one endpoint, so it is easy to point at (AI-02) | [04-intelligence-roles.md](04-intelligence-roles.md) |
| Fusion | `api` | A dedicated policy layer combines the role outputs and handles conflict (AI-04), and emits `confidence` and `review_required` (AI-06). All roles feed one snapshot with one fusion record per DMA (AI-03) | [05-fusion-and-ranking.md](05-fusion-and-ranking.md) |
| App | `api` | Queue, evidence card, cases with audit, ward context. HTML pages and the JSON API call the same service functions | [07-operator-ui.md](07-operator-ui.md), [06-case-workflow.md](06-case-workflow.md), [08-api.md](08-api.md) |
| Monitoring | both services | `/health`, JSON logs and `/metrics` for the API, ingest and the intelligence service (OPS-04). Prometheus is optional | [11-deployment-observability-load-test.md](11-deployment-observability-load-test.md) |

The design covers every part the core goal requires (EVT-08):

| Part required by EVT-08 | Where it is in this design |
|---|---|
| Operator app | Server-rendered pages served by `api` |
| Backend | `api` and `intelligence` |
| At least 3 intelligence roles | Four roles in `intelligence` |
| Fusion | `fusion` module in `api` |
| Ranked queue | `ranking` module; served from the latest snapshot |
| Case workflow | `cases` module with append-only audit events |
| Deployment and testing evidence | Compose launch, health, logs, metrics, load test |

The design does not rely on anything listed as not sufficient (NO-13). There is no single global anomaly score: four roles produce separate outputs and the fusion policy combines them with fixed, documented weights. Every colour and badge in the UI will come from a fusion-record value, never from a static threshold. The design contains no chatbot.

**Checked against the build (DLV-03, PDC-10).** The diagram above and the deployment view of section 9 were compared with commit `503554e` on 2026-12-04, and they match:

- `docker-compose.yml` starts `api` (port 8000 on 127.0.0.1, no `depends_on` on `intelligence`) and `intelligence` (port 8001 exposed on the internal network only); `prometheus` is in profile `obs` (9090 on 127.0.0.1, scraping both services from `ops/prometheus.yml`) and `loadtest` in profile `loadtest`.
- Ingest and replay are in `nrw/ingest/`; the four roles are one file each in `nrw/intelligence/roles/`, behind `POST /v1/score` in `nrw/intelligence/app.py`; fusion, ranking, crew plan, rank freeze, fallback ranker, recompute and the explanation templates are in `nrw/fusion/`; cases and audit in `nrw/cases/`; the UI and the JSON API in `nrw/api/`; health, JSON logs and metrics in `nrw/common/`.
- The recorded run shows each stage working end to end: the `intelligence` `/health` reports a status per role ([health](../ops/evidence/health/intelligence-baseline.json)), the queue served by fusion and by the fallback ranker ([fusion](../ops/evidence/scenarios/00-queue-baseline.txt), [fallback](../ops/evidence/resilience/04-queue-fallback.txt)), and `/metrics` and JSON logs of both services ([metrics](../ops/evidence/metrics/), [logs](../ops/evidence/logs/)).

Four details differed from the written design and are corrected in place: the `loadtest` container is a separate build target (the app image plus Locust), not the app image itself (sections 2 and 9); `.env.example` also lists `MAX_UPLOAD_BYTES` (section 9); no map library is vendored, because the map is an inline SVG drawn on the server (section 11); and the repository holds `config/`, `nrw/contracts/`, `ops/evidence/`, `tools/generate_restore.py`, `tools/trace_requirements.py` and `ops/loadtest/steps.py`, which the planned layout did not list (section 10).

## 2. Runtime containers

**Decision:** two backend services, `api` and one stateless `intelligence` service ([ADR 0001](adr/0001-api-plus-stateless-intelligence-service.md)). **Decision:** one SQLite file, opened only by `api` ([ADR 0002](adr/0002-sqlite-datastore-single-api-process.md)).

| Container | Started by | Holds | Published |
|---|---|---|---|
| `api` | default `docker compose up` | ingest, fusion policy, ranking, fallback ranker, cases, audit, explain templates, operator UI, JSON API, `nrwctl` | one port, default 8000, bound to 127.0.0.1 |
| `intelligence` | default `docker compose up` | the four roles behind `POST /v1/score` | internal network only |
| `prometheus` | profile `obs` | scrapes `/metrics` of both services | default 9090, bound to 127.0.0.1 |
| `loadtest` | profile `loadtest`, one-off run | Locust script; a separate build target: the app image plus Locust | none |

`nrwctl` is the command-line tool. It is a thin client over the same API and runs inside the `api` container.

Rules for the containers:

1. **One image.** Both services will be built from one image (same Dockerfile, different start command). `Data_Pack/` is mounted read-only. `data/generated/` is copied into the image.
2. **`api` does not depend on `intelligence` being up.** `api` must start and serve even when `intelligence` is down; it does not wait for `intelligence` to be healthy. The scoring call is wrapped in a catch-all: connection refused, name not resolved, timeout, any HTTP error, an invalid response or any other exception all lead to the fallback ranker (RES-01). Nothing may abort a recompute.
3. **The queue never calls `intelligence`.** `GET /api/v1/queue` and the queue page read the latest snapshot from memory. Scoring happens only during a recompute.
4. **One `api` process.** `api` runs as exactly one process with one worker. SQLite has one writer, and the in-memory snapshot must exist as one copy. The SQLite file is on a named volume, not a bind mount, in WAL mode (write-ahead logging).
5. **No secrets.** The stack needs none. Configuration comes from environment variables with defaults, so `docker compose up --build` works without creating a `.env` file.

## 3. Start-up sequence

The same sequence will run on every start of `api`.

1. `/health` answers at once with status `starting`.
2. `api` opens the store. If the store cannot be opened, `api` stays up in read-only mode, `/health` says so, and `startup.failed` is logged with the cause.
3. If no committed epoch exists, `api` loads the baseline. The baseline load is one transaction and the epoch row is committed last, so an epoch exists only if the baseline is complete ([ADR 0015](adr/0015-baseline-epochs-keep-audit-append-only.md)). This automatic load is what makes one launch command enough (OPS-01).
4. `api` loads the latest snapshot of the current epoch into memory and serves it. Then it runs one recompute (trigger `startup`). On first start this is the only recompute: the baseline load of step 3 does not run one of its own.
5. Until a snapshot exists, `GET /api/v1/queue` returns 503 `no_snapshot_yet`. It never returns an empty queue with status 200.

The baseline load itself is described in [03-data-and-ingest.md](03-data-and-ingest.md). Read-only mode is described in [10-resilience.md](10-resilience.md).

## 4. Logical modules

| Module | Where | Responsibility | Key IDs |
|---|---|---|---|
| `ingest` | api | Parse CSV/JSON, normalise, validate against `Data_Pack/schemas/*.json`, referential checks, write, reject log, batch record | FN-01, DAT-01 – DAT-05, CNV-01 – CNV-04, Q-01 – Q-08, INV-01 – INV-06, RES-02 |
| `scenarios` | api | Baseline load, `reset-baseline`, `replay <a–e, c-restore>`; idempotent | SCN-01 – SCN-03, EVT-06 |
| `roles.temporal` | intelligence | Per-DMA baseline, night-flow uplift, CUSUM drift, billing-artifact and demand-surge signatures, NRW band | AI-01, FN-02, Q-07, RDM-05 – RDM-08 |
| `roles.hydraulic` | intelligence | Pressure events vs demand, work-order age, feed freshness | AI-01, FN-02 |
| `roles.citizen` | intelligence | Language and script detection, landmark to DMA, dedup, clustering | AI-01, FN-10, Q-02, Q-03, Q-06, RDM-11 |
| `roles.impact` | intelligence | Multi-criteria impact score: critical sites, population, loss volume, SLA urgency | AI-01, CAP-04, CAP-15 |
| `fusion` | api | Dedicated policy layer: combine roles, handle conflict, emit `confidence` and `review_required`, next step, alternatives | AI-03 – AI-07, FN-04, EXP-02 – EXP-04 |
| `ranking` | api | Priority order, visible factors, crew plan (the one place crew availability is computed), rank freeze, fallback ranker | FN-03, CAP-04, RDM-10, AMB-07, RES-01 |
| `explain` | api | Evidence card and Bangla alert templates, rendered only from the fusion record | EXP-01, EXP-06, AI-09, NO-09 |
| `cases` | api | Case state machine, append-only audit events, export | CASE-01 – CASE-07, USR-03, USR-04, DLV-13 |
| `observability` | both | Health, JSON logs with PII redaction, metrics | OPS-04, OPS-05, OPS-09, CAP-08 |
| history generator | offline tool | Deterministic extended metrics history | DAT-06, DAT-07, EXP-05, RDM-06, RDM-12 |
| validation harness | offline tool | Scores roles and fusion against `ground_truth_tag` and the holdout file, read from the Data_Pack files | AI-08, DAT-04, NO-08 |

How this structure meets the three intelligence requirements and the CPU-only constraint:

- **Roles are easy to identify (AI-02).** Each role is one module with one entry point, in one file. The `intelligence` service reports a status per role on its `/health`, and each role logs under its own component name `intelligence.<role>`.
- **One outcome (AI-03).** All four roles feed one fusion step, which writes one snapshot with one fusion record per DMA. The queue, the evidence card, the alert and the audit reference all render from that record.
- **Fusion is its own layer (AI-04).** It is a separate module from the roles and lives in `api`, not in `intelligence`, so it still produces an outcome when the roles cannot be reached (RES-01).
- **CPU only (EVT-02).** Roles are pure functions of their input and an evaluation time: no stored state, no database access, no network calls, no GPU.

**Import rule.** Code in `api` (ingest, fusion, ranking, cases) never imports the role code. `tests/test_fusion.py::test_import_rule_app_side_never_imports_roles` enforces this. The rule is what makes the fallback ranker truly independent of the model service.

## 5. Data flow of one recompute

```mermaid
sequenceDiagram
    autonumber
    participant caller as Operator or nrwctl
    participant api as api process
    participant db as SQLite store
    participant intel as intelligence service
    participant mem as Snapshot in memory

    caller->>api: Operation, for example an ingest call, a replay or a case action
    api->>db: Write the operation in one transaction
    db-->>api: Committed
    Note over api: Recompute starts after the commit. Recomputes run one at a time.
    api->>db: Read inputs in one read transaction
    db-->>api: Stored data. This read fixes as_of.
    alt Scoring call succeeds
        api->>intel: POST /v1/score with shared context and one bundle per DMA
        intel-->>api: Role outputs per DMA, model_version, unresolved_reports
        api->>api: Fusion policy applies rules, confidence and review_required
    else Scoring call fails or all four roles are unavailable
        api->>intel: POST /v1/score
        Note over api,intel: The one scoring call gives no usable role output. Transport error, timeout, HTTP error, invalid response, any other exception, or all four roles unavailable.
        api->>api: Fallback ranker scores from stored data with rules only
        Note over api: Snapshot marked ranker = fallback with ranker_reason. Every item review_required.
    end
    api->>api: Ranking, rank freeze for degraded DMAs, crew plan
    api->>db: Write snapshot and fusion records in one transaction
    db-->>api: Committed
    api->>mem: Swap the new snapshot into memory
    caller->>api: GET /api/v1/queue
    api->>mem: Read the latest snapshot
    mem-->>api: One fusion record per DMA
    api-->>caller: Ranked queue, with no call to intelligence
```

Points to note:

| Step | Design rule |
|---|---|
| Read inputs | One read transaction. It fixes `as_of` for the whole recompute |
| Scoring call | Made with no database transaction open. The request carries shared context (DMA master, gazetteer, and all citizen reports with `ts` from 24 h before the earliest evaluation time in the request up to `as_of`) and one bundle per DMA with its evaluation time. The Citizen role counts reports for each DMA against that DMA's own evaluation time |
| Fusion | A pure function of the stored data, `as_of` and the policy file. It never depends on which snapshots happened to exist |
| Ranking | Order, crew plan and rank freeze are computed in one place. **Decision:** a degraded DMA is scored as of its freeze time ([ADR 0014](adr/0014-rank-freeze-score-as-of-freeze-time.md)) |
| Failure branch | The fallback ranker uses rules and stored data only. The snapshot records why in `ranker_reason`, and the banner and `/health` show it (RES-01, CAP-08). See [10-resilience.md](10-resilience.md) |
| Write then swap | The snapshot is written in one transaction and only then swapped into memory. Every snapshot is kept; none is overwritten |
| Serving | The queue is read from memory. The queue page will refresh itself every 5 seconds, so a new snapshot shows up without a reload |

Imperfect feeds do not stop this flow (CAP-10). A stale or offline feed (effective sensor status `stale` or `offline`, or effective metric flags that include `stale`) puts only the affected DMA into degraded mode, with a rank freeze and `review_required`. Late data (the DMA's newest daily row is more than one day older than `as_of`, or the `last_live_at` of its newest sensor status is more than one day older than `as_of`) applies the `missing_or_late_data` rule instead: confidence is capped below the high band and a caveat is added, with no degraded flag. A status with no `last_live_at`, such as a baseline row derived from `pressure_events.csv`, is not tested for lateness. An incomplete input lowers confidence and is listed as a gap or a caveat. Signals that contradict each other are handled by a conflict rule in the fusion policy. Fusion, the crew plan and the fallback ranker run inside a guard per DMA, so the snapshot always has one record per DMA.

Rules, weights and the fusion record are in [05-fusion-and-ranking.md](05-fusion-and-ranking.md). The request and response of `POST /v1/score` are in [08-api.md](08-api.md).

## 6. Recompute triggers and serialisation

**Decision:** one recompute per completed operation, after it commits ([ADR 0006](adr/0006-data-clock-as-of.md)).

| # | Trigger | Note |
|---|---|---|
| 1 | One ingest call with at least one accepted item | A batch with zero accepted items does not trigger a recompute |
| 2 | One whole `replay`, `reset-baseline` or first-start baseline load | The files inside it never recompute on their own. `reset-baseline` is followed by one recompute (trigger `cli` or `api`). On first start the automatic baseline load is followed only by the start-up recompute of row 6 (trigger `startup`): one recompute, one snapshot |
| 3 | One case action: open, `assign`, `acknowledge`, `escalate`, `close`, or a file-driven work-order update | |
| 4 | A change in the model-service probe result, or the probe says `up` while the current snapshot is `fallback` | `api` probes the model service's `/health` every 5 s. A recompute runs when the probe result changes: a change needs two consecutive equal results, the first result always counts, and a changed `DISABLED_ROLES` counts. A recompute also runs once when the probe says `up` with at least one role available while the current snapshot is `fallback`. If that recompute falls back again, the next automatic attempt waits for the next change in the probe result; `POST /api/v1/ranking/refresh` can always retry. This is how the queue switches to the fallback ranking and back without an operator command (RES-01). See [10-resilience.md](10-resilience.md) |
| 5 | `POST /api/v1/ranking/refresh` | |
| 6 | `api` start-up | Step 4 of section 3 |

- The snapshot records its trigger.
- An analyst review is not a trigger: it never changes a score.
- Replaying a scenario twice changes nothing: every item is counted as `unchanged` and no new snapshot is written.

Serialisation:

- Recomputes run one at a time.
- A trigger that arrives while one is running sets a flag, and one more recompute runs afterwards.
- The status strip on every page will show the snapshot's `computed_at` and age, "recompute pending" while a committed scoring input (any ingested record or case change) is newer than the snapshot, and "recompute failed: `<reason>`" if the last attempt failed. Analyst reviews do not count as a scoring input.

Why this matters for the tie-break (EVT-06): scoring, the rank freeze and the crew plan are functions of the stored data only. Scenario B then C is therefore designed to give the same queue as C then B on the same baseline. `tests/test_scenarios.py::test_b_then_c_equals_c_then_b_through_the_api` compares the two orders, and the recorded run found them equal for every DMA ([comparison](../ops/evidence/scenarios/bc-08-order-comparison.json)). See [09-scenarios-and-demo.md](09-scenarios-and-demo.md).

## 7. Evaluation clock

There is no simulator (EVT-04). The Data_Pack is dated late 2025 and the demo runs later, so the system cannot use the current time to decide what is "recent". **Decision:** the design uses two clocks ([ADR 0006](adr/0006-data-clock-as-of.md)).

| Clock | What it is | Used for |
|---|---|---|
| Data clock `as_of` | The latest event time among the records stored in the current epoch. Derived from the stored data at every recompute and written on the snapshot. It is not a setting an operator types | Everything time-relative: report windows, work-order age (whole days, rounded down), pressure-event recency, crew shift membership, feed delay (`as_of` minus `last_live_at`) |
| Wall clock | The host's real time | Audit `ts`, logs, metrics, snapshot `computed_at`, and an upper bound on ingested timestamps. Nothing else |

Only data-supplied timestamps move the data clock: `dma_metrics.ts` (daily rows and intraday checks), metric-flag-overlay `ts`, `citizen_reports.ts`, `pressure_events.ts_start` and `ts_end`, sensor `last_live_at`, and work-order `opened_at` and `closed_at` as supplied in a work-order file or a work-order update (cases with `source = work_order` only). Human case actions never move the data clock: an operator-opened case and a human `close` record the wall-clock time only in the audit `ts`, together with the `as_of` in force. Crew shift bounds do not count: they are a schedule, not an observation.

A daily row counts as available at its own `ts`. This follows the Data_Pack itself: the starter row for 2025-12-01T00:00:00Z sits beside reports from the evening of the same day.

The `as_of` values below are read from the timestamps in the Data_Pack files. They are not results of a run.

| Stored data | `as_of` (UTC) | Bangladesh time (UTC+6) | Record that sets it |
|---|---|---|---|
| Baseline | 2025-12-01T16:14:00Z | 2025-12-01 22:14 | `RPT-1003` in `samples/citizen_reports.csv`, the latest starter report |
| After Scenario B, C, or both | 2025-12-01T18:00:00Z | 2025-12-02 00:00 | B: the intraday check row for `DMA-DHN-003` in `scenario_b_report_flood/dma_metrics_overlay.csv`. C: the overlay `ts` and the `last_live_at` of `SNS-DHN-03` in `scenario_c_stale_pressure/pressure_feed_status.json` |
| After `c-restore` | 2025-12-01T19:00:00Z | 2025-12-02 01:00 | The generated file `data/generated/scenario_c_restore/pressure_feed_status.json` |
| After Scenario A or E | 2025-12-02T00:00:00Z | 2025-12-02 06:00 | A: the `DMA-JTR-002` daily row in `scenario_a_billing_spike/dma_metrics_overlay.csv`. E: the `DMA-GUL-014` daily row in `scenario_e_case_closure/dma_metrics_normalize.csv` |
| After Scenario D | 2025-12-03T00:00:00Z | 2025-12-03 06:00 | The `DMA-MDP-007` daily row for 2025-12-03 in `scenario_d_combined_stress/dma_metrics_overlay.csv` |

Rules:

- Roles, fusion and the fallback ranker never read the wall clock. `tests/test_fusion.py::test_clock_guard_scoring_never_reads_wall_clock` enforces this.
- Feed status itself is the supplied status in the data. It is not inferred from time.
- Each audit event stores both the wall-clock `ts` and the `as_of` in force.
- Whenever `as_of` moves, `clock.advanced` is logged with the old and new value. The page header will show "Data time" (`as_of`) and "System time" separately.
- **Open:** `sla_hours_remaining` is used as supplied at ingest. It is not counted down as `as_of` moves, and the evidence card will say "SLA as supplied". See [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md).

Consequences to keep in mind when replaying:

- Scenarios A, D and E carry daily rows for 2025-12-02 or 2025-12-03. Replaying them moves `as_of` forward, and the 6-hour report window then no longer contains the Scenario B burst (17:00Z to 17:18Z on 2025-12-01). Replay A, D and E after B and C, or on a fresh baseline.
- `crews.csv` covers one night: the night shifts end at 2025-12-02T02:00:00Z. After Scenario D no crew is on shift, and the queue will say "no crew data for this shift".

## 8. Technology stack

Each row marked with an ADR is a **Decision**: `CLAUDE.md` leaves the choice open. Alternatives and trade-offs are in the linked ADR.

| Component | Choice | Why | IDs | ADR |
|---|---|---|---|---|
| Service split | `api` plus one stateless `intelligence` service | The model service can be stopped live while `api` keeps serving; the roles stay visible as their own service | AMB-06, RES-01, AI-02, OPS-04, EVT-01 | [0001](adr/0001-api-plus-stateless-intelligence-service.md) |
| Backend | Python 3.12, FastAPI, Pydantic for both services; one image, two commands | CPU-friendly, typed input validation, one toolchain for a 7-hour build | EVT-02, OPS-08, DAT-05, CAP-09, EVT-01 | [0007](adr/0007-python-fastapi-backend.md) |
| Datastore | One SQLite file on a named volume, WAL mode, opened only by the single `api` process | No extra container, no credentials, state survives a restart | CASE-04, EVT-06, RES-04, OPS-01, OPS-03, OPS-07, EVT-01 | [0002](adr/0002-sqlite-datastore-single-api-process.md) |
| Operator UI | Server-rendered HTML (Jinja2 templates and HTMX) served by `api`; static assets vendored, no CDN | A working operator UI served by the same process as the API, with no network at run time | FN-06, NO-12, FN-03, EXP-01 – EXP-04, OPS-03, EVT-01 | [0003](adr/0003-server-rendered-operator-ui.md) |
| Role techniques | Statistics and rules on CPU: per-DMA baseline medians and CUSUM, rules with fixed weights, character n-gram TF-IDF with a bilingual keyword list, a multi-criteria impact score. No learned model | Every factor can be shown and explained to the operator | FN-07, NO-13, NO-08, FN-03, DLV-12, EVT-02 | [0008](adr/0008-fixed-weights-transparent-impact-score.md) |
| Explanations | Deterministic templates filled only from stored fusion-record fields. No LLM | Text cannot contain a reading that is not stored | AI-09, NO-09, GRD-04, EVT-02 | [0009](adr/0009-template-explanations-no-llm.md) |
| Ingest validation | JSON Schema validation against the unmodified files in `Data_Pack/schemas/`, plus explicit timestamp, number and referential checks | Schema validation is required | DAT-05, OPS-08 | none; required by `CLAUDE.md` |
| Monitoring | Always on: `/health`, JSON logs, Prometheus-format `/metrics` on both services. Optional profile `obs` with Prometheus only. No Grafana | Plain logs and health meet the minimum; the optional part is built last | OPS-04, OPS-05, OPS-10, DLV-07, OPS-03 | [0004](adr/0004-monitoring-logs-health-metrics-optional-prometheus.md) |
| Load test | Locust, headless, on `GET /api/v1/queue`, three steps of 10, 25 and 50 users | One documented, meaningful path | CAP-09, OPS-06, OPS-03 | [0012](adr/0012-locust-load-test-on-queue-endpoint.md) |
| Launch | `docker compose up --build`. Kubernetes is not planned | OPS-01 names compose as an accepted launch path | OPS-01 | none; allowed by `CLAUDE.md` |

## 9. Deployment view

```mermaid
flowchart LR
    client["Browser and curl on the host"]
    datapack["Data_Pack folder in the repository"]

    subgraph core["Default services: docker compose up --build"]
        api["api: one process, one worker, port 8000 on 127.0.0.1"]
        intel["intelligence: four roles, internal network only"]
    end

    vol[("Named volume: SQLite file, WAL mode")]

    subgraph obs["Profile obs (optional)"]
        prom["prometheus: port 9090 on 127.0.0.1"]
    end

    subgraph lt["Profile loadtest (one-off run)"]
        locust["loadtest: Locust, headless, app image plus Locust"]
    end

    client -->|"HTTP"| api
    api -->|"POST /v1/score during a recompute, /health probe every 5 s"| intel
    api -->|"only api opens the file"| vol
    datapack -.->|"read-only mount"| api
    prom -.->|"scrapes /metrics"| api
    prom -.->|"scrapes /metrics"| intel
    locust -->|"GET /api/v1/queue"| api
```

| Topic | Design |
|---|---|
| Launch (OPS-01) | One command: `docker compose up --build`. Start-up then follows section 3 |
| Prerequisites | Docker Engine or Docker Desktop with the Compose plugin; one free port (default 8000); internet for the first build only |
| State | The named volume keeps state between `docker compose down` and `up`. `Data_Pack/` is never written to |
| Settings | Environment variables with defaults, listed in `.env.example`: `API_PORT`, `BIND_ADDRESS`, `LOG_LEVEL`, `INTELLIGENCE_URL`, `INTELLIGENCE_TIMEOUT_S`, `DISABLED_ROLES`, `MAX_UPLOAD_BYTES` |
| Ports | Published ports bind to 127.0.0.1 by default. **Decision:** there is no authentication, only a role switch ([ADR 0013](adr/0013-no-authentication-role-switch.md)); this is stated as a limitation in [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md) |
| Paths | The repository path contains a space, so the compose file will use relative paths only |

Commands, health checks, observability and the load-test method are in [11-deployment-observability-load-test.md](11-deployment-observability-load-test.md).

## 10. Repository layout

```text
NSU_NURO_Final/
├── CLAUDE.md, README.md, .gitignore, .dockerignore
├── Data_Pack/                  provided files; mounted read-only; never edited (NO-11)
├── doc/                        this documentation
├── docker-compose.yml, Dockerfile, .env.example, pyproject.toml, requirements*.txt
├── config/                     policy-0.1.0.yaml: every weight, threshold and cap of the roles, fusion and fallback ranker
├── nrw/
│   ├── api/                    operator API and server-rendered UI (routes, templates, static)
│   ├── ingest/                 normalise, validate, reject log, baseline, replay
│   ├── fusion/                 policy, ranking, crew plan, freeze, fallback ranker, explain templates
│   ├── cases/                  state machine, audit events, export
│   ├── intelligence/           model service app and roles/{temporal,hydraulic,citizen,impact}.py
│   ├── contracts/              data-only types shared by both services: role input and output, fusion record
│   ├── common/                 clock, config, logging with the PII filter, metrics
│   └── cli.py                  nrwctl
├── tools/                      generate_history.py, generate_restore.py, validate_offline.py, trace_requirements.py
├── data/generated/             dma_metrics_history.csv, scenario_c_restore/pressure_feed_status.json
├── ops/                        prometheus.yml, loadtest/{locustfile,steps}.py, evidence/ (capture.sh and the recorded run)
└── tests/                      ingest, quirks, invalid rows, fusion policy, replay order, wording lint, NO-08 guard, clock guard
```

How the logical modules of section 4 map to the folders:

| Logical module | Folder |
|---|---|
| `ingest`, `scenarios` | `nrw/ingest/` |
| `fusion`, `ranking`, `explain` | `nrw/fusion/` |
| `cases` | `nrw/cases/` |
| `roles.*` | `nrw/intelligence/roles/`, one file per role (AI-02) |
| `observability` | `nrw/common/` |
| history generator, validation harness | `tools/` |

## 11. Cross-cutting rules

| Rule | Design |
|---|---|
| Versions (DLV-12) | `policy_version` identifies the fusion policy file (initial value `policy-0.1.0`). `model_version` identifies the role code and parameters (initial value `roles-0.1.0`). Both will appear in `GET /api/v1/version`, in every fusion record, in `fusion.decision` log events and in every audit event |
| Time display (CNV-03) | Store and compute in UTC. Display UTC and Bangladesh time (UTC+6), with the zone label on every timestamp |
| Wording | System-generated text says "suspected loss", "needs verification" and "unusual pattern". It never states a verdict about a customer or an account and never claims certainty. The work-order type `illegal_connection_review` is displayed as "Connection review – needs verification". The wording lint `tests/test_wording_lint.py` covers templates and UI copy |
| No network at run time | All static files (HTMX and a Bengali font, listed with their hashes in `nrw/api/static/VENDORED.md`) are vendored into the image. The map is an inline SVG drawn on the server, so no map library is needed. No CDN, no map tiles, no external service. Internet is needed for the first build only |
| No silent failure (CAP-08) | Every fallback, gap, default and degraded state will be visible in the fusion record, in the UI, in a log event and in a metric. `/health`, logs and `/metrics` stay available when ingest rejects a file or the model service is down. See [10-resilience.md](10-resilience.md) |

Illustration of the time display rule (the timestamp is `last_live_at` of `SNS-GUL-14A` in the Scenario C file):

```text
2025-12-01 14:32 UTC (20:32 UTC+6)
```

## 12. Decision index

All ADRs have status `proposed`. The ADR folder index is [adr/README.md](adr/README.md).

| ADR | Decision | Status |
|---|---|---|
| [0001](adr/0001-api-plus-stateless-intelligence-service.md) | Two backend services: `api` and one stateless `intelligence` service holding the four role modules | proposed |
| [0002](adr/0002-sqlite-datastore-single-api-process.md) | One SQLite file on a named volume, opened only by `api`, which runs as a single process | proposed |
| [0003](adr/0003-server-rendered-operator-ui.md) | Server-rendered operator UI (Jinja2 templates and HTMX) served by `api`; static assets vendored | proposed |
| [0004](adr/0004-monitoring-logs-health-metrics-optional-prometheus.md) | `/health`, JSON logs and `/metrics` always on; optional compose profile with Prometheus only; no Grafana | proposed |
| [0005](adr/0005-work-orders-stored-as-cases.md) | Every ingested work order is stored as one case; an operator can also open a case for a DMA that has no non-closed case; analyst signal reviews are audit events that never change a status | proposed |
| [0006](adr/0006-data-clock-as-of.md) | Data clock `as_of` is the latest event time in the stored data; one recompute per completed operation | proposed |
| [0007](adr/0007-python-fastapi-backend.md) | Python 3.12, FastAPI and Pydantic for both services; one image, two commands | proposed |
| [0008](adr/0008-fixed-weights-transparent-impact-score.md) | Fixed, documented weights and a transparent multi-criteria impact score; no learned model | proposed |
| [0009](adr/0009-template-explanations-no-llm.md) | Deterministic explanation templates filled only from stored fusion-record fields; no LLM | proposed |
| [0010](adr/0010-row-origin-label-for-generated-rows.md) | Generated rows are marked with the extension field `row_origin`, set from the source of the file | proposed |
| [0011](adr/0011-ground-truth-tag-dropped-at-ingest.md) | `ground_truth_tag` is dropped at ingest and stored nowhere in the running system | proposed |
| [0012](adr/0012-locust-load-test-on-queue-endpoint.md) | Load test with Locust, headless, on `GET /api/v1/queue`, three steps of 10, 25 and 50 users | proposed |
| [0013](adr/0013-no-authentication-role-switch.md) | No authentication; a role switch selects the acting operator; published ports bind to 127.0.0.1 by default | proposed |
| [0014](adr/0014-rank-freeze-score-as-of-freeze-time.md) | A degraded DMA's score is computed as of its freeze time, from records observed up to then | proposed |
| [0015](adr/0015-baseline-epochs-keep-audit-append-only.md) | `reset-baseline` starts a new epoch; audit events, rejections and snapshots are kept and tagged by epoch | proposed |
