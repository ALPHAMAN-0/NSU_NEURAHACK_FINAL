# 3. Context and scope

## Business context

A water utility loses part of its supply between treatment and billing. The control room sees night flow, pressure,
work orders and citizen complaints, often late or duplicated. The platform sits between those signals and the people
who decide where crews go. Its output is a ranked list, not a dispatch order. Details are in
[../../doc/01-problem-and-scope.md](../../doc/01-problem-and-scope.md).

| Partner | Input to the platform | Output from the platform |
|---|---|---|
| Control room coordinator | Assigns cases, reads the queue and evidence | Ranked queue, confidence, next step |
| Crew lead | Acknowledges cases, records status | Case status, the crew plan as advice |
| NRW analyst | Validates signals, marks false positives with a reason | Audit events. Analyst reviews never change a score |
| Data files (organisers' Data_Pack and generated history) | DMA metrics, pressure feed status, work orders, reports, crews, sites, gazetteer, boundaries | Stored records and rejection reports |
| Monitoring (optional Prometheus) | Scrapes the metrics endpoint | Metrics |

## Technical context

```mermaid
flowchart LR
    operator["Operator in a browser"]
    cli["nrwctl command-line tool"]
    files["Data_Pack files and generated history"]
    prom["Prometheus optional profile"]
    locust["Locust load test optional profile"]

    subgraph platform["Command platform, one compose stack"]
        api["api service"]
        intel["intelligence service"]
        db[("SQLite file on a named volume")]
    end

    operator -->|"HTTP on 127.0.0.1 port 8000"| api
    cli -->|"runs inside the api container"| api
    files -->|"read-only mount and baseline load"| api
    api -->|"POST scoring request"| intel
    api -->|"read and write"| db
    prom -->|"scrapes metrics"| api
    prom -->|"scrapes metrics"| intel
    locust -->|"GET queue"| api
```

| Interface | Protocol | Where it is defined |
|---|---|---|
| Browser pages | HTTP, server-rendered HTML | `nrw/api/routes_ui.py` |
| Operator JSON API under the api version prefix | HTTP JSON | `nrw/api/routes_api.py` |
| Scoring call from api to intelligence | HTTP JSON | `nrw/intelligence/app.py`, `nrw/contracts/role_io.py` |
| Health, version, metrics | HTTP | both app modules, `nrw/common/metrics.py` |
| Ingest and replay | File upload, or files from the mounted folder, through the command-line tool | `nrw/cli.py`, `nrw/ingest/scenarios.py` |

## Out of scope

SCADA or customer-information-system integration, real customer data, automatic valve or billing action, fraud or
theft verdicts, and a world simulator ([../../doc/01-problem-and-scope.md](../../doc/01-problem-and-scope.md)). The
repository holds no rainfall data and no asset graph. Both are optional items that were not built.
