# 5. Building block view

The chain is ingest, roles, fusion, app and monitoring. The Intelligence Service holds only the roles. Every other stage
runs inside the API Service. The diagrams are in the C4 model, so this page gives tables only.

## Level 1: the stages and the two services

Level 1 is the whole system. See [C4 Level 2: Container](../03-c4-model/02-container.md) for the picture.

| Building block | Responsibility | Source path |
|---|---|---|
| API Service | Ingest, store, fusion, ranking, fallback, cases, UI and JSON API. One uvicorn worker | `nrw/api/`, `nrw/ingest/`, `nrw/fusion/`, `nrw/cases/` |
| Intelligence Service | The four intelligence roles behind one scoring endpoint | `nrw/intelligence/` |
| SQLite Store | Baseline, metrics, snapshots, fusion records, cases and append-only history | `nrw/ingest/store.py` |
| Shared contracts | Data-only types for role input and output, and the fusion record | `nrw/contracts/` |
| Common modules | Settings, policy loader, clock, geometry, logs with a PII filter, metrics, HTTP helpers | `nrw/common/` |

## Level 2: the API Service

The detailed picture is in [C4 Level 3: Component](../03-c4-model/03-component.md#api-service).

| Building block | Responsibility | Source path |
|---|---|---|
| App factory | Starts the API, the UI, health and the background probe | `nrw/api/app.py` |
| JSON API | Queue, DMA detail, cases, ingest, replay, reset, refresh, audit export, under `/api/v1` | `nrw/api/routes_api.py` |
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

## Level 2: the Intelligence Service

The detailed picture is in [C4 Level 3: Component](../03-c4-model/03-component.md#intelligence-service).

| Building block | Responsibility | Source path |
|---|---|---|
| Service app | `POST /v1/score`, health, version. Runs each role in its own guard | `nrw/intelligence/app.py` |
| Temporal role | Night-flow deviation, CUSUM, apparent loss, billing and surge signatures | `nrw/intelligence/roles/temporal.py` |
| Hydraulic role | Pressure events, feed confidence, work-order age | `nrw/intelligence/roles/hydraulic.py` |
| Citizen role | Language, location, classification, de-duplication, clusters | `nrw/intelligence/roles/citizen.py`, `nrw/intelligence/text.py` |
| Impact role | Critical sites, population, loss volume, SLA urgency. Reads the Temporal band | `nrw/intelligence/roles/impact.py` |
| Helpers | Numeric helpers shared by the roles | `nrw/intelligence/series.py` |

## Important interfaces between blocks

| Interface | Between | Form |
|---|---|---|
| Scoring request and role outputs | Recompute and the Intelligence Service | HTTP JSON, types in `nrw/contracts/role_io.py` |
| Fusion record | Fusion and the queue, the evidence card, the Bangla alert and the audit | One record per DMA, type in `nrw/contracts/fusion_record.py` |
| Policy file | Roles, fusion and fallback | `config/policy-0.1.0.yaml`, read by `nrw/common/policy.py` |

## Offline tools (not part of the running stack)

`tools/` holds the history generator, the restore generator, the offline validation tool (`tools/validate_offline.py`,
which is the only tool that uses the ground-truth tag; the history generator states that it never reads it) and the requirements trace (`tools/trace_requirements.py`).
`ops/` holds the Prometheus configuration, the Locust script and the evidence capture script.

## Tests

The test files in `tests/` cover these blocks. The requirement-to-test mapping is in the
[traceability matrix](../05-rtm/README.md).

**Evidence:** `nrw/` (directory listing and module names), `tools/`, `ops/`, `tests/`
