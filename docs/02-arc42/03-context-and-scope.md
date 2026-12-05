# 3. Context and scope

## Business context

A water utility loses part of its supply between treatment and billing. The control room sees night flow, pressure,
work orders and citizen complaints, often late or duplicated. The platform sits between those signals and the people
who decide where crews go. Its output is a ranked list, not a dispatch order. Details are in
[doc/01-problem-and-scope.md](../../doc/01-problem-and-scope.md).

| Partner | Input to the platform | Output from the platform |
|---|---|---|
| Control room coordinator | Assigns cases, reads the queue and evidence | Ranked queue, confidence, next step |
| Crew lead | Acknowledges cases, records status | Case status, the crew plan as advice |
| NRW analyst | Validates signals, marks false positives with a reason | Audit events. Analyst reviews never change a score |
| Data files (organisers' Data_Pack and generated history) | DMA metrics, pressure feed status, work orders, reports, crews, sites, gazetteer, boundaries | Stored records and rejection reports |
| Monitoring (optional Prometheus) | Scrapes the metrics endpoints | Metrics |

## Technical context

The diagram is in [C4 Level 1: System Context](../03-c4-model/01-system-context.md). The interfaces are:

| Interface | Protocol | Where it is defined |
|---|---|---|
| Browser pages | HTTP, server-rendered HTML | `nrw/api/routes_ui.py` |
| Operator JSON API under `/api/v1` | HTTP JSON | `nrw/api/routes_api.py` |
| Scoring call from the API Service to the Intelligence Service (`POST /v1/score`) | HTTP JSON | `nrw/intelligence/app.py`, `nrw/contracts/role_io.py` |
| Health, version and metrics | HTTP | `nrw/api/app.py`, `nrw/intelligence/app.py`, `nrw/common/metrics.py` |
| Ingest and replay | File upload, or files from the mounted folder, through the command-line tool | `nrw/cli.py`, `nrw/ingest/scenarios.py` |
| Endpoint addresses | Environment variables (`INTELLIGENCE_URL`); values are not recorded here | `nrw/common/config.py` |

## Scope

**Inside the system:** ingest of the Data_Pack files and the generated history; the four roles; fusion and ranking; the
fallback ranker; the operator UI; case workflow and audit; scenario replay; health, logs, metrics and the load test.

**Outside the system:** SCADA or customer-information-system integration, real customer data, automatic valve or billing
action, fraud or theft verdicts, and an organiser world simulator ([doc/01-problem-and-scope.md](../../doc/01-problem-and-scope.md)).
The repository holds no rainfall data and no asset graph. Both are optional items that were not built (see FR-24 in the
[RTM](../05-rtm/README.md#functional-requirements)).

**Evidence:** `README.md`, `nrw/api/routes_api.py`, `nrw/api/routes_ui.py`, `nrw/intelligence/app.py`, `nrw/cli.py`,
`doc/01-problem-and-scope.md`
