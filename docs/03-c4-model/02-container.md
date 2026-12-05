# C4 Level 2: Container, inside the NRW Command Platform

This diagram opens the platform box. It shows the two services that run from one image and the SQLite Store they
share. It is for technical readers who need to know what runs and how the parts talk.

```mermaid
flowchart TB
    coord(["<b>Control room coordinator</b><br/>[Person]"])
    crew(["<b>Crew lead</b><br/>[Person]"])
    analyst(["<b>NRW analyst</b><br/>[Person]"])
    files["<b>Data_Pack files</b><br/>[External System]"]
    prom["<b>Prometheus</b><br/>[External System, optional]"]
    locust["<b>Locust</b><br/>[External System, optional]"]

    subgraph boundary ["NRW Command Platform [Software System]"]
        api["<b>API Service</b><br/>[Container: Python 3.12, FastAPI]<br/>Ingest, fusion, ranking, cases, operator UI and JSON API"]
        intel["<b>Intelligence Service</b><br/>[Container: Python 3.12, FastAPI]<br/>Runs the four intelligence roles for one scoring request"]
        db[("<b>SQLite Store</b><br/>[Container: SQLite, WAL]<br/>Baseline, metrics, cases, audit and snapshots")]
    end

    coord -->|"Uses the queue, cases and ingest<br/>[HTTP, port 8000 on 127.0.0.1]"| api
    crew -->|"Acknowledges and updates cases<br/>[HTTP forms]"| api
    analyst -->|"Reviews signals and marks false positives<br/>[HTTP forms]"| api
    files -->|"Read at start and by upload or replay<br/>[read-only mount]"| api
    api -->|"Requests scores and checks health<br/>[HTTP JSON, internal network]"| intel
    api -->|"Reads and writes state, history and audit<br/>[SQLite, one writer]"| db
    prom -->|"Scrapes metrics<br/>[HTTP]"| api
    prom -->|"Scrapes metrics<br/>[HTTP, internal network]"| intel
    locust -->|"Reads the ranked queue<br/>[HTTP JSON]"| api

    classDef c4person fill:#08427b,stroke:#052e56,color:#ffffff
    classDef c4container fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef c4external fill:#999999,stroke:#6b6b6b,color:#ffffff
    class coord,crew,analyst c4person
    class api,intel,db c4container
    class files,prom,locust c4external
    style boundary fill:none,stroke:#444444,stroke-dasharray:5 5
```

## Elements

| Element | Type | Technology | Responsibility |
|---------|------|------------|----------------|
| API Service | Container | Python 3.12, FastAPI, Jinja2, HTMX, one uvicorn worker | Ingests files, recomputes the snapshot, serves the UI and the JSON API, runs case transitions |
| Intelligence Service | Container | Python 3.12, FastAPI, one uvicorn worker | Scores every DMA with the four roles. Stateless; it stores nothing |
| SQLite Store | Container (data store) | SQLite in WAL mode, named Docker volume | Keeps the baseline, the snapshots, the fusion records, the cases and the append-only history |
| Control room coordinator | Person (role) | Browser | Uses the queue and assigns cases |
| Crew lead | Person (role) | Browser | Acknowledges and updates cases |
| NRW analyst | Person (role) | Browser | Reviews signals and marks false positives |
| Data_Pack files | External system | Folder, read-only | The input files |
| Prometheus | External system (optional) | `obs` profile | Scrapes metrics |
| Locust | External system (optional) | `loadtest` profile | Load test |

## Relationships

| From | To | Description | Protocol / technology |
|------|----|-------------|-----------------------|
| Control room coordinator | API Service | Uses the queue, cases and ingest | HTTP, port 8000 on 127.0.0.1 |
| Crew lead | API Service | Acknowledges and updates cases | HTTP forms |
| NRW analyst | API Service | Reviews signals and marks false positives | HTTP forms |
| Data_Pack files | API Service | Read at start, and by upload or replay | Read-only mount |
| API Service | Intelligence Service | Requests scores and checks health | HTTP JSON, internal network, `POST /v1/score` and `GET /health` |
| API Service | SQLite Store | Reads and writes state, history and audit | SQLite, one writer |
| Prometheus | API Service | Scrapes metrics | HTTP |
| Prometheus | Intelligence Service | Scrapes metrics | HTTP, internal network |
| Locust | API Service | Reads the ranked queue | HTTP JSON, `GET /api/v1/queue` |

## Behaviour that matters at this level

- The queue is read from the snapshot in memory. It does not call the Intelligence Service. Scoring runs only during
  a recompute.
- The API Service starts and serves even when the Intelligence Service is down. A rules-only fallback ranker then
  serves the queue, with a banner (see [ADR-0018](../../doc/adr/0018-rules-only-fallback-ranker.md)).
- The API Service probes the Intelligence Service every 5 seconds by default (`PROBE_INTERVAL_S`). A change counts
  after two equal results.
- Only the API Service opens the SQLite file (see [ADR-0002](../../doc/adr/0002-sqlite-datastore-single-api-process.md)).

**Evidence:** `docker-compose.yml`, `nrw/api/app.py`, `nrw/api/state.py`, `nrw/intelligence/app.py`, `nrw/ingest/store.py`
