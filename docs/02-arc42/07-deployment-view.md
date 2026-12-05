# 7. Deployment view

The diagram is in [C4 Deployment](../03-c4-model/05-deployment.md). This page lists the parts.

## Infrastructure

The whole stack runs on one host with Docker and the Compose plugin. Nothing runs outside containers at run time. No
production hosting is defined in the repository, so the stack is described as it runs on a developer or demo machine.

## Build

The `Dockerfile` has two stages from one base image, `python:3.12-slim`:

| Target | Contents | Used by |
|---|---|---|
| `app` | Dependencies from `requirements.txt`, the `nrw`, `config`, `tools`, `data/generated` and `ops` folders, and the `nrwctl` wrapper. Runs as a non-root user with uid 10001 | `api` and `intelligence` services |
| `loadtest` | The `app` target plus the packages in `requirements-loadtest.txt` | the `loadtest` profile |

The image is built once, and the two services differ only in their start command. See
[ADR-0016](../../doc/adr/0016-docker-compose-one-image-launch.md).

## Services

| Service | Start command (from compose) | Published port | Health check |
|---|---|---|---|
| `api` (API Service) | uvicorn for `nrw.api.app:app`, one worker, no access log | 8000, bound to 127.0.0.1 by default | an HTTP request to its own `/health` every 10 seconds |
| `intelligence` (Intelligence Service) | uvicorn for `nrw.intelligence.app:app`, one worker | none, internal network only | an HTTP request to its own `/health` every 10 seconds |
| `prometheus` (profile `obs`) | Prometheus image, version pinned by tag | 9090, bound to 127.0.0.1 | none |
| `loadtest` (profile `loadtest`) | Locust, headless, against the queue endpoint | none | none |

The `api` service has no start-order dependency on `intelligence`. It starts and serves even when the model service is
down.

## Volumes

| Volume | Mount | Purpose |
|---|---|---|
| `Data_Pack` folder | `/data_pack` in the `api` container, read-only | The input files |
| Named volume `nrw-data` | `/var/lib/nrw` in the `api` container | The SQLite file. Kept between restarts |
| `ops/evidence` folder | `/app/ops/evidence` in the `loadtest` container | Load-test output |

## Environment variables

Settings are environment variables with defaults. The names below are in `nrw/common/config.py` and
`docker-compose.yml`. Their values are not recorded here. `.env.example` lists the names with safe defaults.

| Variable | Default in code | Used by |
|---|---|---|
| `API_PORT` | 8000 | API port mapping |
| `BIND_ADDRESS` | 127.0.0.1 | published ports |
| `LOG_LEVEL` | INFO | both services |
| `INTELLIGENCE_URL` | internal address of the Intelligence Service | API Service |
| `INTELLIGENCE_TIMEOUT_S` | 3 | API Service scoring call |
| `DISABLED_ROLES` | empty | Intelligence Service, for the one-role-down demo |
| `MAX_UPLOAD_BYTES` | 2 MiB | API Service ingest |
| `DATA_PACK_DIR`, `GENERATED_DIR`, `DB_PATH`, `POLICY_PATH` | paths inside the image | API Service |
| `PROBE_INTERVAL_S`, `PROBE_ENABLED` | 5 seconds, enabled | API Service probe |
| `AUTOLOAD_BASELINE` | enabled | API Service, loads the baseline on first start |
| `GIT_COMMIT`, `HOST_SPEC`, `LOADTEST_STEPS`, `LOADTEST_STEP_SECONDS` | see compose file | `loadtest` container |

No secret is needed. An env file is optional.

## Launch, checks and load test

The launch command, the health check and the load-test steps are in the repository [README](../../README.md) and in
[doc/11-deployment-observability-load-test.md](../../doc/11-deployment-observability-load-test.md). The recorded launch
timing is in [ops/evidence/run/](../../ops/evidence/run/).

**Evidence:** `Dockerfile`, `docker-compose.yml`, `.env.example` (names only), `nrw/common/config.py`, `README.md`,
`ops/evidence/run/`
