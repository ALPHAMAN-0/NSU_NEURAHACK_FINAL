# 5. Building block view

## Level 1: the stages

The chain is ingest, roles, fusion, app and monitoring (DLV-03). The `intelligence` service holds only the roles. Every
other stage runs inside `api`.

```mermaid
flowchart TD
    files["Data_Pack files and generated history"]

    subgraph api["api service"]
        ingest["Ingest: normalise, validate, reject and log"]
        store[("SQLite store")]
        fusion["Fusion, ranking, crew plan and fallback ranker"]
        cases["Cases and audit"]
        app["Operator UI and JSON API"]
    end

    subgraph intel["intelligence service"]
        roles["Four roles: Temporal, Hydraulic, Citizen, Impact"]
    end

    mon["Health, JSON logs and metrics on both services"]

    files --> ingest
    ingest --> store
    store --> fusion
    fusion -->|"scoring request"| roles
    roles -->|"role outputs"| fusion
    fusion -->|"snapshot and fusion records"| store
    store --> app
    app --> cases
    cases --> store
    ingest -.-> mon
    roles -.-> mon
    fusion -.-> mon
```

## Level 2: the api service

| Block | Responsibility | Source path |
|---|---|---|
| App factory | Starts the API, the UI, health and the background loops | `nrw/api/app.py` |
| JSON API | Queue, DMA detail, cases, ingest, replay, reset, refresh, audit export | `nrw/api/routes_api.py` |
| Operator UI | Server-rendered pages and forms that call the same service functions | `nrw/api/routes_ui.py`, `nrw/api/templates/` |
| Runtime state | Snapshot in memory, model probe, retries, read-only mode | `nrw/api/state.py` |
| Ingest | Reads each file, checks each row, writes or rejects it | `nrw/ingest/pipeline.py` |
| Store | SQLite schema, WAL, append-only triggers | `nrw/ingest/store.py` |
| Baseline, scenarios, queries | Baseline load, scenario replay, the data clock and feed state | `nrw/ingest/baseline.py`, `nrw/ingest/scenarios.py`, `nrw/ingest/queries.py` |
| Recompute | Builds requests, calls the roles, fuses, writes a snapshot | `nrw/fusion/recompute.py`, `nrw/fusion/inputs.py` |
| Fusion policy | Combines the four roles for one DMA, with conflict rules | `nrw/fusion/policy.py` |
| Ranking | Deterministic order and the advisory crew plan | `nrw/fusion/ranking.py` |
| Fallback ranker | Rules only, used when a role call fails | `nrw/fusion/fallback.py` |
| Explanations | Templates and the Bangla alert, filled from stored fields | `nrw/fusion/explain.py`, `nrw/fusion/alert_bn.py` |
| Cases | Human transitions and guards, audit events, CSV export | `nrw/cases/transitions.py`, `nrw/cases/service.py`, `nrw/cases/audit.py`, `nrw/cases/export.py` |

## Level 2: the intelligence service

```mermaid
flowchart LR
    req["Scoring request for all DMAs"] --> temporal["Temporal role"]
    temporal --> hydraulic["Hydraulic role"]
    hydraulic --> citizen["Citizen role"]
    citizen --> impact["Impact role, reads the Temporal band"]
    impact --> out["Role outputs per DMA"]
```

| Block | Responsibility | Source path |
|---|---|---|
| Service app | `POST /v1/score`, health, version. Runs each role in its own guard | `nrw/intelligence/app.py` |
| Temporal role | Night-flow deviation, CUSUM, apparent loss, billing and surge signatures | `nrw/intelligence/roles/temporal.py` |
| Hydraulic role | Pressure events, feed confidence, work-order age | `nrw/intelligence/roles/hydraulic.py` |
| Citizen role | Language, location, classification, de-duplication, clusters | `nrw/intelligence/roles/citizen.py`, `nrw/intelligence/text.py` |
| Impact role | Critical sites, population, loss volume, SLA | `nrw/intelligence/roles/impact.py` |
| Helpers | Numeric helpers shared by the roles | `nrw/intelligence/series.py` |

## Shared code

| Block | Responsibility | Source path |
|---|---|---|
| Contracts | Data-only types: role input and output, fusion record, scoring request | `nrw/contracts/role_io.py`, `nrw/contracts/fusion_record.py` |
| Common | Settings, policy loader, clock, geometry, logs with a PII filter, metrics, HTTP middleware | `nrw/common/` |
| Command-line tool | `nrwctl` commands that call the API | `nrw/cli.py` |
| Offline tools | History generator, restore generator, offline validation, requirements trace | `tools/` |
| Policy file | Every weight, threshold and cap | `config/policy-0.1.0.yaml` |
| Operations | Prometheus config, Locust script, evidence capture | `ops/` |

The UI and the API call the same functions. The queue reads the snapshot in memory and never calls the intelligence
service. Scoring happens only during a recompute.

## Tests

The test files in `tests/` cover these blocks. The requirement-to-test mapping is in [../requirements/traceability-matrix.md](../requirements/traceability-matrix.md).
