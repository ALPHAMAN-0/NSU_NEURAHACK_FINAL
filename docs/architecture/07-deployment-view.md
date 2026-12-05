# 7. Deployment view

## Infrastructure

The whole stack runs on one host with Docker and the Compose plugin. Nothing runs outside containers at run time.

```mermaid
flowchart LR
    browser["Browser and curl on the host"]
    datapack["Data_Pack folder, read-only mount"]

    subgraph default["Default services"]
        api["api container, one worker, port 8000 on 127.0.0.1"]
        intel["intelligence container, internal port 8001"]
    end

    vol[("Named volume for the SQLite file")]

    subgraph obs["Profile obs, optional"]
        prom["prometheus, port 9090 on 127.0.0.1"]
    end

    subgraph lt["Profile loadtest, one-off run"]
        locust["loadtest container, Locust headless"]
    end

    browser -->|"HTTP"| api
    api -->|"scoring call and health probe"| intel
    api --> vol
    datapack -.-> api
    prom -.->|"scrapes metrics"| api
    prom -.->|"scrapes metrics"| intel
    locust -->|"GET queue"| api
```

## Build

The `Dockerfile` has two stages from one base image, `python:3.12-slim`:

| Target | Contents | Used by |
|---|---|---|
| `app` | Dependencies from `requirements.txt`, the `nrw`, `config`, `tools`, `data/generated` and `ops` folders, and the `nrwctl` wrapper. Runs as a non-root user with uid 10001 | `api` and `intelligence` |
| `loadtest` | The `app` target plus the packages in `requirements-loadtest.txt` | the load-test profile |

The image is built once, and the two services differ only in their start command. See [ADR-0016](../../doc/adr/0016-docker-compose-one-image-launch.md).

## Services

| Service | Start command (from compose) | Published port | Health check |
|---|---|---|---|
| `api` | uvicorn for the API app, one worker, no access log | 8000, bound to 127.0.0.1 by default | an HTTP request to its own health endpoint every 10 seconds |
| `intelligence` | uvicorn for the intelligence app, one worker | none, internal network only | an HTTP request to its own health endpoint every 10 seconds |
| `prometheus` (profile `obs`) | Prometheus image, version pinned by tag | 9090, bound to 127.0.0.1 | none |
| `loadtest` (profile `loadtest`) | Locust, headless, queue endpoint | none | none |

`api` has no start-order dependency on `intelligence`. It starts and serves even when the model service is down.

## Volumes

| Volume | Mount | Purpose |
|---|---|---|
| `Data_Pack` folder | the container path /data_pack in api, read-only | The input files |
| Named volume `nrw-data` | the container path /var/lib/nrw in api | The SQLite file. Kept between restarts |
| `ops/evidence` folder | the container path /app/ops/evidence in loadtest | Load-test output |

## Settings

Settings are environment variables with defaults. The names below are in `nrw/common/config.py` and `docker-compose.yml`.
Their values are not recorded here. `.env.example` lists the variables with safe defaults.

| Variable | Default in code | Used by |
|---|---|---|
| `API_PORT` | 8000 | api port mapping |
| `BIND_ADDRESS` | 127.0.0.1 | published ports |
| `LOG_LEVEL` | INFO | both services |
| `INTELLIGENCE_URL` | internal address of the intelligence service | api |
| `INTELLIGENCE_TIMEOUT_S` | 3 | api scoring call |
| `DISABLED_ROLES` | empty | intelligence, for the one-role-down demo |
| `MAX_UPLOAD_BYTES` | 2 MiB | api ingest |
| `DATA_PACK_DIR`, `GENERATED_DIR`, `DB_PATH`, `POLICY_PATH` | paths inside the image | api |
| `PROBE_INTERVAL_S`, `PROBE_ENABLED` | 5 seconds, enabled | api probe |
| `AUTOLOAD_BASELINE` | enabled | api, loads the baseline on first start |
| `GIT_COMMIT`, `HOST_SPEC`, `LOADTEST_STEPS`, `LOADTEST_STEP_SECONDS` | see compose file | loadtest container |

No secret is needed. An env file is optional.

## Launch and checks

The launch command, the health check and the load-test steps are in the repository [README](../../README.md) and
[../../doc/11-deployment-observability-load-test.md](../../doc/11-deployment-observability-load-test.md). The recorded
launch timing is in [../../ops/evidence/run/](../../ops/evidence/run/).
