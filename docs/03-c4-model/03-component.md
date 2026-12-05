# C4 Level 3: Component, inside the two services

Two containers have enough internal structure to diagram: the API Service and the Intelligence Service. The SQLite
Store is a single data store and has no component diagram. This page is for developers who change the code.

## API Service

The API Service holds the whole chain except the roles: ingest, the snapshot, fusion, ranking, the fallback and the
cases. The UI and the JSON API call the same service functions.

```mermaid
flowchart TB
    coord(["<b>Control room coordinator</b><br/>[Person]"])
    crew(["<b>Crew lead</b><br/>[Person]"])
    analyst(["<b>NRW analyst</b><br/>[Person]"])
    files["<b>Data_Pack files</b><br/>[External System]"]
    intel["<b>Intelligence Service</b><br/>[Container: FastAPI]"]
    db[("<b>SQLite Store</b><br/>[Container: SQLite]")]

    subgraph apiBoundary ["API Service [Container: Python, FastAPI]"]
        ui["<b>Operator UI</b><br/>[Component: Jinja2, HTMX]<br/>Queue, DMA, case, map and ingest pages"]
        api["<b>JSON API</b><br/>[Component: FastAPI router]<br/>Queue, cases, ingest, replay, reset, audit export"]
        ingest["<b>Ingest Pipeline</b><br/>[Component: Python, jsonschema]<br/>Normalises, validates, rejects and logs rows"]
        recompute["<b>Recompute</b><br/>[Component: Python]<br/>Builds requests, calls roles, fuses, writes the snapshot"]
        fusion["<b>Fusion Policy</b><br/>[Component: Python, policy YAML]<br/>Combines four role outputs per DMA and applies conflict caps"]
        ranking["<b>Ranking</b><br/>[Component: Python]<br/>Deterministic order and the advisory crew plan"]
        fallback["<b>Fallback Ranker</b><br/>[Component: Python]<br/>Rules-only ranking when scoring fails"]
        explain["<b>Explanations</b><br/>[Component: Python templates]<br/>Evidence card and Bangla alert from stored fields"]
        cases["<b>Case Service</b><br/>[Component: Python]<br/>Transitions, guards, audit events and CSV export"]
        state["<b>Runtime State</b><br/>[Component: Python]<br/>In-memory snapshot, model probe, read-only mode"]
    end

    coord -->|"Uses the queue and cases<br/>[HTTP]"| ui
    crew -->|"Updates cases<br/>[HTTP]"| ui
    analyst -->|"Marks false positives<br/>[HTTP]"| ui
    coord -->|"Calls the queue endpoint<br/>[HTTP JSON]"| api
    files -->|"Read by<br/>[file]"| ingest
    ui -->|"Calls the same functions as"| api
    api -->|"Uploads go to"| ingest
    api -->|"Transitions go to"| cases
    api -->|"Reads the snapshot from"| state
    ingest -->|"Triggers a recompute after accepted rows"| recompute
    recompute -->|"Fuses each DMA with"| fusion
    recompute -->|"Orders the DMAs with"| ranking
    recompute -->|"Ranks without roles through"| fallback
    recompute -->|"Renders text with"| explain
    recompute -->|"Stores the snapshot in"| state
    recompute -->|"Calls the roles through<br/>[HTTP JSON]"| intel
    ingest -->|"Writes rows and rejections to"| db
    cases -->|"Writes case and audit rows to"| db
    state -->|"Reads and writes through<br/>[SQLite]"| db

    classDef c4person fill:#08427b,stroke:#052e56,color:#ffffff
    classDef c4container fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef c4external fill:#999999,stroke:#6b6b6b,color:#ffffff
    classDef c4component fill:#85bbf0,stroke:#5d82a8,color:#000000
    class coord,crew,analyst c4person
    class intel,db c4container
    class files c4external
    class ui,api,ingest,recompute,fusion,ranking,fallback,explain,cases,state c4component
    style apiBoundary fill:none,stroke:#444444,stroke-dasharray:5 5
```

### Elements

| Element | Type | Technology | Responsibility | Source path |
|---------|------|------------|----------------|-------------|
| Operator UI | Component | Jinja2, HTMX | Server-rendered pages and forms | `nrw/api/routes_ui.py`, `nrw/api/templates/` |
| JSON API | Component | FastAPI router | Typed JSON endpoints under `/api/v1` | `nrw/api/routes_api.py` |
| Ingest Pipeline | Component | Python, jsonschema | Reads each file, checks each row, writes or rejects it | `nrw/ingest/pipeline.py` |
| Recompute | Component | Python | One scoring, fusion, ordering and snapshot run | `nrw/fusion/recompute.py`, `nrw/fusion/inputs.py` |
| Fusion Policy | Component | Python, YAML policy | Combines the four roles for one DMA with conflict rules | `nrw/fusion/policy.py` |
| Ranking | Component | Python | Deterministic order and the advisory crew plan | `nrw/fusion/ranking.py` |
| Fallback Ranker | Component | Python | Rules-only ranking used when a role call fails | `nrw/fusion/fallback.py` |
| Explanations | Component | Python templates | Evidence card and Bangla alert, filled from stored fields | `nrw/fusion/explain.py`, `nrw/fusion/alert_bn.py` |
| Case Service | Component | Python | Human transitions, guards, audit events, CSV export | `nrw/cases/transitions.py`, `nrw/cases/service.py`, `nrw/cases/audit.py`, `nrw/cases/export.py` |
| Runtime State | Component | Python | In-memory snapshot, model probe, retries, read-only mode | `nrw/api/state.py` |

### Relationships

| From | To | Description | Protocol / technology |
|------|----|-------------|-----------------------|
| Operator UI | JSON API | Calls the same service functions | In-process |
| Ingest Pipeline | Recompute | Triggers a recompute when at least one row is accepted | In-process |
| Recompute | Fusion Policy | Fuses the role outputs for each DMA | In-process |
| Recompute | Ranking | Orders the DMAs and builds the crew plan | In-process |
| Recompute | Fallback Ranker | Ranks from stored data when scoring fails | In-process |
| Recompute | Intelligence Service | Sends the scoring request | HTTP JSON |
| Runtime State | SQLite Store | Reads and writes the snapshot and the history | SQLite |
| Case Service | SQLite Store | Writes one audit event per action | SQLite |

**Evidence:** `nrw/api/app.py`, `nrw/api/routes_api.py`, `nrw/api/routes_ui.py`, `nrw/fusion/recompute.py`, `nrw/fusion/policy.py`, `nrw/cases/transitions.py`

## Intelligence Service

The Intelligence Service has one endpoint that scores every DMA. It runs the four roles in a fixed order. Each role
runs in its own guard, so one failing role does not stop the others.

```mermaid
flowchart LR
    req["<b>Scoring request</b><br/>[Input]<br/>All DMAs and their stored inputs"]
    app["<b>Service App</b><br/>[Component: FastAPI]<br/>POST /v1/score, health and version"]
    temporal["<b>Temporal Role</b><br/>[Component: Python]<br/>Night-flow deviation, CUSUM, apparent loss"]
    hydraulic["<b>Hydraulic Role</b><br/>[Component: Python]<br/>Pressure events, feed confidence, work-order age"]
    citizen["<b>Citizen Role</b><br/>[Component: Python, character n-grams]<br/>Language, location, duplicates and clusters"]
    impact["<b>Impact Role</b><br/>[Component: Python]<br/>Critical sites, population, loss band, SLA"]
    out["<b>Role outputs</b><br/>[Output]<br/>One summary per role and DMA"]

    req -->|"Posted to<br/>[HTTP JSON]"| app
    app -->|"Runs first"| temporal
    temporal -->|"Passes its output to"| hydraulic
    hydraulic -->|"Passes its output to"| citizen
    citizen -->|"Passes its output to"| impact
    temporal -->|"Gives the NRW band to"| impact
    impact -->|"Returns"| out

    classDef c4component fill:#85bbf0,stroke:#5d82a8,color:#000000
    classDef c4external fill:#999999,stroke:#6b6b6b,color:#ffffff
    class app,temporal,hydraulic,citizen,impact c4component
    class req,out c4external
```

### Elements

| Element | Type | Technology | Responsibility | Source path |
|---------|------|------------|----------------|-------------|
| Service App | Component | FastAPI | `POST /v1/score`, health, version; runs each role in its own guard | `nrw/intelligence/app.py` |
| Temporal Role | Component | Python, statistics | Night-flow deviation against each DMA's own baseline, CUSUM, apparent loss, billing and surge signatures | `nrw/intelligence/roles/temporal.py` |
| Hydraulic Role | Component | Python, fixed rules | Pressure events, feed confidence, work-order age | `nrw/intelligence/roles/hydraulic.py` |
| Citizen Role | Component | Python, character n-gram TF-IDF | Language, location, classification, de-duplication, clusters | `nrw/intelligence/roles/citizen.py`, `nrw/intelligence/text.py` |
| Impact Role | Component | Python, fixed weights | Critical sites, population, loss volume, SLA urgency | `nrw/intelligence/roles/impact.py` |

### Relationships

| From | To | Description | Protocol / technology |
|------|----|-------------|-----------------------|
| Service App | Temporal Role | Runs first | In-process |
| Temporal Role | Hydraulic Role | Passes its output on | In-process |
| Hydraulic Role | Citizen Role | Passes its output on | In-process |
| Citizen Role | Impact Role | Passes its output on | In-process |
| Temporal Role | Impact Role | Gives the NRW band that the Impact Role reads | In-process |

The order is fixed in `nrw/intelligence/app.py` (the comment reads "Impact reads Temporal's band"). If the Temporal Role
is down, the Impact Role records that the NRW band is unknown (`nrw/intelligence/roles/impact.py`).

**Evidence:** `nrw/intelligence/app.py`, `nrw/intelligence/roles/temporal.py`, `nrw/intelligence/roles/hydraulic.py`, `nrw/intelligence/roles/citizen.py`, `nrw/intelligence/roles/impact.py`, `nrw/contracts/role_io.py`
