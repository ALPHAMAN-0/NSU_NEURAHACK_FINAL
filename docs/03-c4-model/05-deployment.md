# C4 Deployment: one Docker host with Docker Compose

This supplementary diagram shows where the containers run. The only deployment evidence in the repository is
`Dockerfile` and `docker-compose.yml`, so the diagram shows a single Docker host. No production hosting is defined.

```mermaid
flowchart TB
    browser["<b>Web browser</b><br/>[External System]<br/>Runs on the host"]

    subgraph build ["Build step [Deployment node: docker compose build]"]
        image["<b>nrw-platform image</b><br/>[Artifact: python:3.12-slim]<br/>One image; the two services differ only in their start command"]
    end

    subgraph host ["Docker host [Deployment node: developer or demo machine]"]
        api["<b>API Service</b><br/>[Container: uvicorn, one worker]<br/>Port 8000 bound to 127.0.0.1"]
        intel["<b>Intelligence Service</b><br/>[Container: uvicorn, one worker]<br/>Internal port 8001, not published"]
        vol[("<b>SQLite Store</b><br/>[Container: named volume nrw-data]<br/>Kept between restarts")]
        data["<b>Data_Pack files</b><br/>[External System]<br/>Read-only mount"]
        prom["<b>Prometheus</b><br/>[Container: obs profile]<br/>Port 9090 bound to 127.0.0.1"]
        locust["<b>Locust</b><br/>[Container: loadtest profile]<br/>One-off headless run"]
    end

    image -.->|"Starts the containers<br/>[docker compose up]"| api
    image -.->|"Starts the containers<br/>[docker compose up]"| intel
    browser -->|"Uses the UI and JSON API<br/>[HTTP]"| api
    api -->|"Requests scores and checks health<br/>[HTTP JSON]"| intel
    api -->|"Reads and writes<br/>[SQLite file]"| vol
    data -.->|"Mounted read-only into<br/>[bind mount]"| api
    prom -.->|"Scrapes metrics<br/>[HTTP]"| api
    prom -.->|"Scrapes metrics<br/>[HTTP]"| intel
    locust -->|"Reads the queue<br/>[HTTP JSON]"| api

    classDef c4container fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef c4external fill:#999999,stroke:#6b6b6b,color:#ffffff
    classDef c4artifact fill:#ffffff,stroke:#438dd5,color:#000000,stroke-dasharray:3 3
    classDef c4person fill:#08427b,stroke:#052e56,color:#ffffff
    class api,intel,vol,prom,locust c4container
    class data,browser c4external
    class image c4artifact
    style build fill:none,stroke:#444444
    style host fill:none,stroke:#444444
```

Legend for this page: the dashed box with a dashed border is the build artifact (the image). Dashed arrows are start-up
or read-only links; solid arrows are run-time calls.

## Elements

| Element | Type | Where | Responsibility |
|---------|------|-------|----------------|
| Build step | Deployment node | Any machine with Docker | Builds the image from `Dockerfile` (stage `app`, and stage `loadtest` for the load test) |
| nrw-platform image | Artifact | Local Docker image store | One image, `nrw-platform:local`, used by both services |
| Docker host | Deployment node | Developer or demo machine | Runs the Compose stack; no other host is defined |
| API Service | Container | Docker host | Serves the UI and the JSON API on port 8000, bound to 127.0.0.1 by default |
| Intelligence Service | Container | Docker host | Scores the DMAs; not published to the host |
| SQLite Store | Data store (named volume) | Docker host | The SQLite file, kept between restarts |
| Data_Pack files | External system | Host folder, read-only | The input files |
| Prometheus | Container (optional) | `obs` profile | Scrapes metrics from both services |
| Locust | Container (optional) | `loadtest` profile | Runs the load test against the queue endpoint |

## Relationships

| From | To | Description | Protocol / technology |
|------|----|-------------|-----------------------|
| Build step | nrw-platform image | Produces the image | Docker build |
| nrw-platform image | API Service and Intelligence Service | Starts each service with its own command | `docker compose up` |
| Web browser | API Service | Uses the UI and the JSON API | HTTP, port 8000 |
| API Service | Intelligence Service | Scores and health checks | HTTP JSON on the internal Compose network |
| API Service | SQLite Store | Reads and writes state | SQLite |
| Data_Pack files | API Service | Read-only mount | Bind mount |

The API Service has no start-order dependency on the Intelligence Service. It starts and serves while the model is
down. The environment variables are listed in [07-deployment-view.md](../02-arc42/07-deployment-view.md).

**Evidence:** `Dockerfile`, `docker-compose.yml`, `.env.example` (names only)
