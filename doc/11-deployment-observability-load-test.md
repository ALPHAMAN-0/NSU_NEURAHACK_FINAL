# Deployment, observability and load test

> **Status:** Built (2026-12-04). The design below is implemented and tested. Results of the recorded run are in
> [`ops/evidence/`](../ops/evidence/) and are linked where a section asked for them; [15](15-requirements-traceability.md) maps every requirement to its tests and evidence.
> **Requirements source:** [`CLAUDE.md`](../CLAUDE.md). IDs in brackets, such as (AI-05), refer to it.

## What this document covers

This document holds the planned setup and launch instructions (DLV-02), the observability design (OPS-04, OPS-05, OPS-09), the load-test method (OPS-06, DLV-09) and the hygiene rules (OPS-07, OPS-08, OPS-09). It also lists the evidence that still has to be captured after the build (DLV-07, DLV-09). It covers the deploy, observability and load-test parts of FN-08; the resilience demonstration is in [10-resilience.md](10-resilience.md).

Every command below has been run. The results come from the recorded run of 2026-12-04 (`ops/evidence/capture.sh`, commit `1df8b97`) and are linked where a section asked for them. The one step not done is a launch on a second, clean machine (section 5).

Terms used here:

| Term | Meaning |
|---|---|
| `api` | The service that holds ingest, fusion, ranking, cases, the operator UI and the JSON API |
| `intelligence` | The stateless service that runs the four intelligence roles. Also called the model service |
| Snapshot | One complete ranking: one fusion record per DMA (district metering area) |
| Recompute | One run that reads the stored data, scores it and writes a new snapshot |
| `as_of` | The data clock: the latest event time in the stored data. See [02-architecture.md](02-architecture.md) |
| Epoch | One baseline load. `reset-baseline` starts a new one |
| `nrwctl` | The planned command-line tool, run inside the `api` container |

## 1. Setup and launch (planned)

### 1.1 Prerequisites (OPS-02)

| Needed | Detail |
|---|---|
| Docker | Docker Engine or Docker Desktop, with the Compose plugin |
| One free port | Default 8000. Change it with `API_PORT` (section 3) |
| Internet | For the first build only: the base image and the Python packages |
| Nothing else | No Python and no Node on the host |
| No GPU | Every technique is CPU-only (EVT-02) |

### 1.2 The one command (OPS-01)

**Decision:** the launch path is `docker compose`. OPS-01 names it as an accepted path. Kubernetes is not planned.

```bash
docker compose up --build
```

- No `.env` file is needed. Every setting has a default (section 3).
- The command builds one image and starts two services, `api` and `intelligence` (section 2).
- The repository path contains a space, so the compose file will use relative paths only.

### 1.3 What happens on first start

The same steps run on every start. Only step 3 differs on the first start, when no epoch exists yet.

```mermaid
flowchart TD
    up["docker compose up --build"]
    starting["api answers /health at once with status starting"]
    store{"Can the store be opened?"}
    readonly["api stays up in read-only mode. /health says so. startup.failed is logged with the cause"]
    epoch{"Does a committed epoch exist?"}
    baseline["Load the baseline in one transaction. The epoch row is committed last"]
    snapshot["Load the latest snapshot of the current epoch into memory and serve it"]
    recompute["Run one recompute with trigger startup"]
    serving["The queue is served from the snapshot in memory"]

    up --> starting
    starting --> store
    store -->|"no"| readonly
    store -->|"yes"| epoch
    epoch -->|"no, first start"| baseline
    epoch -->|"yes"| snapshot
    baseline --> snapshot
    snapshot --> recompute
    recompute --> serving
```

- The automatic baseline load is what makes one command enough (OPS-01, OPS-02). It loads the 8 baseline files of DAT-01 in dependency order (`dma_master.csv` first), then `dma_boundaries.geojson`, then the generated metrics history, and creates one case per work order.
- An epoch exists only if the baseline load is complete, because the epoch row is committed last.
- Until a snapshot exists, `GET /api/v1/queue` returns 503 `no_snapshot_yet`. It never returns an empty queue with status 200.
- `api` does not wait for `intelligence`. If `intelligence` is not reachable during a recompute, the fallback ranker is used. See [10-resilience.md](10-resilience.md).

### 1.4 How to load the Data_Pack (OPS-02)

`Data_Pack/` is mounted read-only into the `api` container. It is never copied by hand and never edited.

| Task | Planned command |
|---|---|
| Load the baseline | Nothing to do: it loads on first start |
| Return to a clean baseline | `docker compose exec api nrwctl reset-baseline` |
| Replay a scenario | `docker compose exec api nrwctl replay <id>`, where `<id>` is `a`, `b`, `c`, `d`, `e` or `c-restore` |
| Ingest one file | `docker compose exec api nrwctl ingest <entity> <file>`. The file must be under the mounted Data_Pack or under `data/generated/` |
| Run the invalid-row file separately (DAT-03) | `docker compose exec api nrwctl ingest dma_metrics <path of samples/invalid_ingest.csv in the container>`. Designed result: all 6 data rows are rejected and logged, none is accepted |
| Recompute the ranking now | `docker compose exec api nrwctl refresh` |

- `nrwctl` is a thin client over the same API, so the commands above and the endpoints in [08-api.md](08-api.md) share one ingest path, one set of logs and one set of metrics.
- The named volume keeps state between `docker compose down` and `docker compose up`. The demo runbook therefore runs `reset-baseline` before the demo. `reset-baseline` starts a new epoch and keeps the audit history. See [03-data-and-ingest.md](03-data-and-ingest.md).
- The order of replays matters for scenarios A, D and E. See [09-scenarios-and-demo.md](09-scenarios-and-demo.md).

### 1.5 How to confirm health (OPS-02)

| Check | Planned command | What it should show |
|---|---|---|
| Service health | `curl localhost:8000/health` | HTTP 200, a `status` and the component statuses (section 6.1) |
| Container health | `docker compose ps` | Both services reported as healthy |
| Operator UI | Open `http://localhost:8000/` in a browser | The ranked queue with 8 rows, one per DMA |
| Logs | `docker compose logs api` and `docker compose logs intelligence` | JSON lines (section 6.2) |

If `API_PORT` was changed, use that port instead of 8000.

## 2. Compose services, volume, mount and profiles

The deployment diagram is in [02-architecture.md](02-architecture.md), section 9. This table is the service list the compose file will hold.

| Service | Started by | Holds | Published port |
|---|---|---|---|
| `api` | default `docker compose up` | ingest, fusion policy, ranking, fallback ranker, cases, audit, explain templates, operator UI, JSON API, `nrwctl` | one port, default 8000, bound to 127.0.0.1 |
| `intelligence` | default `docker compose up` | the four roles behind `POST /v1/score` | none: internal network only |
| `prometheus` | profile `obs` | scrapes `/metrics` of both services | default 9090, bound to 127.0.0.1 |
| `loadtest` | profile `loadtest`, one-off run | the Locust script, same image as the app | none |

Design points:

| Topic | Design |
|---|---|
| Image | **Decision:** both services are built from one image: the same Dockerfile with a different start command, Python 3.12, CPU only (EVT-02). See [ADR 0007](adr/0007-python-fastapi-backend.md) |
| Named volume | **Decision:** the datastore is one SQLite file on a named volume, not a bind mount, in WAL mode (write-ahead logging). Only `api` opens it. See [ADR 0002](adr/0002-sqlite-datastore-single-api-process.md) |
| One `api` process | `api` runs as exactly one process with one worker. SQLite has one writer, and the in-memory snapshot must exist as one copy |
| Read-only mount | `Data_Pack/` is mounted read-only into `api`. The provided files can therefore not be changed by the running system (NO-11) |
| Generated files | `data/generated/` is copied into the image |
| Static assets | The UI's scripts and the Bengali font are vendored into the image. No CDN, no map tiles and no network are needed at run time. See [ADR 0003](adr/0003-server-rendered-operator-ui.md) |
| Health checks | `api` and `intelligence` each have a compose health check: an HTTP GET on `/health` that passes on status 200 only (section 6.1) |
| Start order | `api` does not wait for `intelligence` to be healthy. It must start and serve even when `intelligence` is down |
| Profile `obs` | Optional Prometheus (section 7) |
| Profile `loadtest` | One-off load-test run (section 8) |

The two profiles are off by default. The one command of section 1.2 starts only `api` and `intelligence`.

## 3. Settings and secrets

Settings are environment variables with defaults. `.env.example` will list them (OPS-07).

| Variable | Purpose | Default |
|---|---|---|
| `API_PORT` | Host port of `api` | 8000 |
| `BIND_ADDRESS` | Host address the ports are published on | 127.0.0.1 |
| `LOG_LEVEL` | Lowest log level written | Set in `.env.example` |
| `INTELLIGENCE_URL` | Where `api` reaches the model service on the internal network | Set in `.env.example` |
| `INTELLIGENCE_TIMEOUT_S` | Time limit of the scoring call from `api` | 3 seconds |
| `DISABLED_ROLES` | Roles the model service reports as unavailable, for a demonstration or a test of RES-05 | Empty: all four roles run |

**The stack has no secrets (OPS-07, NO-10).**

- The datastore is a local file with no password. There is no login, no external service and no API key.
- `.env.example` holds settings only. None of them is a secret.
- `.env` is already git-ignored by the repository's `.gitignore`. If a secret is ever needed, it goes in `.env`, never in code, the compose file or the image.

## 4. No authentication and the localhost binding

**Decision:** the prototype has no authentication. A role switch selects the acting operator. See [ADR 0013](adr/0013-no-authentication-role-switch.md).

This is a limitation, stated openly:

- Anyone who can reach the published port can read all data and call every endpoint, including ingest, replay and reset.
- The actor written to the audit is self-declared, not verified. It is a synthetic operator name from a fixed list (NO-07).
- For this reason the published ports bind to 127.0.0.1 by default, so only the host itself can reach them.
- Setting `BIND_ADDRESS=0.0.0.0` is only for a closed demo network.

The limitation is also listed in [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md).

## 5. Clean-machine notes (OPS-03, PDC-09)

The design aims at a machine that has only Docker.

| Point | Design |
|---|---|
| Host needs | Docker with the Compose plugin. Nothing else |
| Network | Needed for the first build only. Nothing is fetched at run time |
| Configuration | No `.env` has to be created |
| Data | The baseline loads automatically from the read-only mount |
| Paths | Relative paths only in the compose file, because the repository path contains a space |

Known risks to check during the clean-machine run:

- A path with a space breaks a mount.
- A Python package has no build for the machine's CPU architecture (arm64 or x86).
- Port 8000 is already in use. Set `API_PORT`.
- The machine has no network during the first build.
- The optional `prometheus` service uses its own image, so the first start of profile `obs` also needs the network.

Planned check: clone the repository on a clean machine, run the one command, then run every row of section 1.5 and one `reset-baseline` and one `replay`.

**Verified run (partial).** Not yet run on a second machine. On the build machine (Apple M2, macOS, Docker Desktop 29.9.2 with Compose 5.6.1, arm64) the evidence run used a separate compose project with `down -v`, so it started from an empty volume: `up --build -d` returned after 2 s, `/health` was `ok` with the model service `up` 12 s later, both services were healthy, and `reset-baseline` and every replay completed ([context](../ops/evidence/run/context.txt), [time to healthy](../ops/evidence/run/03-time-to-healthy.txt), [compose ps](../ops/evidence/run/04-compose-ps.txt)). The image build used the local layer cache, so this is not a substitute for the clean-machine run (OPS-03, PDC-09).

## 6. Observability

**Decision:** three things are always on, in both services: `/health`, JSON logs and Prometheus-format `/metrics`. See [ADR 0004](adr/0004-monitoring-logs-health-metrics-optional-prometheus.md). Plain logs already meet the minimum of OPS-10.

OPS-04 asks for health and logs or metrics for the API, ingest and the intelligence workers. The design gives all three to each part:

| Part | Health | Logs | Metrics |
|---|---|---|---|
| API | `GET /health` on `api` | JSON lines with a `request_id` | Request count and latency per route template |
| Ingest | The last ingest batch is a component of the `api` health response | `ingest.batch`, `ingest.reject`, `ingest.failed` | Ingest rows by entity and result; rejections by reason |
| Intelligence workers | `GET /health` on `intelligence`, with a status per role | `role.scored`, `role.unavailable`, under the component `intelligence.<role>` | Role status and duration per role; model-service-up gauge |

### 6.1 Health semantics

`GET /health` returns HTTP 200 while the process can serve. It returns 503 only when it cannot.

| `status` | HTTP | Meaning |
|---|---|---|
| `starting` | 200 | The service has started and is not ready yet. `api` answers this at once on start-up |
| `ok` | 200 | Every component is working |
| `degraded` | 200 | The service is serving, but a part is not working, for example the model service is unavailable and the fallback ranker is in use |
| `read_only` | 200 | `api` cannot write to the datastore. Reads come from the last snapshot in memory; writes are refused with 503 |
| (none) | 503 | The process cannot serve |

- Every response also carries machine-readable `reasons[]`.
- The `api` response holds: the overall status; the components datastore, model service (with a status per role) and last ingest batch; the ranker in use and the reason; `as_of`; the snapshot time.
- The `intelligence` response holds a status per role.
- Compose health checks test for the 200 only. A degraded but serving `api` is therefore not restarted while the model service is stopped for the RES-01 demonstration.

Shape of the two fields every response has (the full response is defined in [08-api.md](08-api.md)):

```json
{ "status": "<ok|degraded|read_only|starting>", "reasons": ["<machine-readable reason>"] }
```

### 6.2 Log fields

Logs are JSON lines on stdout, read with `docker compose logs`.

| Field | Kind | Meaning |
|---|---|---|
| `ts` | base field | Wall-clock time, UTC |
| `level` | base field | `INFO`, `WARNING` or `ERROR` for the events of section 6.3 |
| `service` | base field | `api` or `intelligence` |
| `component` | base field | `api`, `ingest`, `fusion`, `fallback`, `cases` or `intelligence.<role>` |
| `event` | base field | A name from the catalogue in section 6.3 |
| `request_id` | base field | Links the lines of one request |
| `snapshot_id`, `batch_id`, `case_id`, `dma_id` | where they apply | Identifiers only |
| `as_of` | where it applies | The data clock in force. It is not the same as `ts` |
| `policy_version`, `model_version` | where they apply | Stamped on every `fusion.decision` event (DLV-12) |

Example of one planned line, for the second data row of `samples/invalid_ingest.csv` (line 3 of the file, `ts` = `not-a-timestamp`). The key that holds the file name is illustrative:

```json
{"ts": "<wall-clock UTC>", "level": "WARNING", "service": "api", "component": "ingest", "event": "ingest.reject", "request_id": "<id>", "batch_id": "<id>", "file": "invalid_ingest.csv", "row_number": 3, "reason_code": "invalid_timestamp", "field": "ts"}
```

The line names the row and the field. It does not contain the row or the rejected value (OPS-09).

### 6.3 Event catalogue

Level rule: fallbacks, gaps, freezes and rejections are logged at WARNING; errors at ERROR; recoveries at INFO. Events outside these classes are routine and are planned at INFO.

| Event | Written when | Level | Class |
|---|---|---|---|
| `ingest.batch` | An ingest call ends, with its accepted, rejected and unchanged counts | INFO | routine |
| `ingest.reject` | One row or item is rejected. Carries `batch_id`, the safe file name, `row_number`, `reason_code`, `field` | WARNING | rejection |
| `ingest.failed` | A whole file is refused (`file_invalid`) and nothing is written | WARNING | rejection |
| `replay.applied` | A scenario replay is applied | INFO | routine |
| `replay.failed` | A replay is not applied; the failing file is reported and nothing from the scenario is kept | WARNING | rejection |
| `baseline.reset` | `reset-baseline` starts a new epoch | INFO | routine |
| `clock.advanced` | `as_of` moves. Carries the old and the new value | INFO | routine |
| `role.scored` | A role returns its output | INFO | routine |
| `role.unavailable` | A role raises, runs over its time budget or is listed in `DISABLED_ROLES` | WARNING | gap |
| `fusion.run` | A recompute runs | INFO | routine |
| `fusion.decision` | One per DMA per recompute. Carries rank, score, confidence, `review_required`, conflicts, gaps, ranker, `policy_version`, `model_version` | INFO | routine |
| `fusion.error` | Fusion raises for one DMA; that DMA is scored by the fallback rules or emitted as an error record | ERROR | error |
| `freeze.applied` | A DMA becomes degraded and its rank is frozen | WARNING | freeze |
| `freeze.released` | The DMA is no longer degraded and the freeze ends | INFO | recovery |
| `fallback.engaged` | The fallback ranker takes over | WARNING | fallback |
| `fallback.cleared` | The fusion ranker is back | INFO | recovery |
| `case.transition` | Every case event is inserted in the audit. No free text | INFO | routine |
| `signal.review` | Every analyst review is inserted in the audit. No free text | INFO | routine |
| `audit.duplicate_suppressed` | A replayed file-driven event was already recorded in this epoch | INFO | routine |
| `health.change` | The health status changes | WARNING when it leaves `ok`, INFO when it returns to `ok` | fallback or recovery |
| `datastore.error` | A datastore operation fails | ERROR | error |
| `datastore.recovered` | A trial write succeeds and read-only mode ends | INFO | recovery |
| `write.refused` | A write is refused in read-only mode | WARNING | fallback |
| `startup.failed` | The store cannot be opened at start-up. Carries the cause | ERROR | error |

- Fusion events and case events are both in this catalogue, in one stream (OPS-05). The case events are described in [06-case-workflow.md](06-case-workflow.md) and the fusion events in [05-fusion-and-ranking.md](05-fusion-and-ranking.md).

### 6.4 PII redaction (OPS-09)

All Data_Pack data is synthetic (NO-07). Redaction is still built in, because a file supplied during the demo may hold anything.

| Rule | Design |
|---|---|
| One place | One filter on the log handler, not code at each call site |
| Never logged | Free-text fields (report `text`, work-order `notes`, review notes, landmarks) and coordinates |
| Masked | Phone-number and e-mail patterns in any other string |
| Exceptions | Only the exception class is logged, never the exception text |
| Reject logs | Reason code and row number, never the row or the rejected value |
| Error responses | A validation error carries the field path and a reason code only. No input value is echoed |

Planned test: a report that contains a marker string and a phone number is sent through every route and through a failing role. The test checks that neither appears in any log line or error response.

### 6.5 Metrics catalogue

Both services expose `GET /metrics` in Prometheus format. Exact metric names are fixed at build and will appear in the `/metrics` sample of section 11.

| Metric | Split by | Part it describes |
|---|---|---|
| Request count | route template | both services |
| Request latency histogram | route template | both services |
| Ingest rows | entity, result | `api` (ingest) |
| Rejections | reason code | `api` (ingest) |
| Recompute count | ranker, reason | `api` (fusion) |
| Recompute duration | | `api` (fusion) |
| Recompute failures | | `api` (fusion) |
| Snapshot age | | `api` |
| Role status | role | `intelligence` (roles) |
| Role duration | role | `intelligence` (roles) |
| Model-service-up gauge | | `api` (probe of the model service) |
| Fallback-active gauge | | `api` (ranking) |
| Degraded-DMA gauge | | `api` (fusion) |
| `review_required` count | | `api` (fusion) |
| Case transitions | action | `api` (cases) |

The request latency histogram of `GET /api/v1/queue` measures the same path as the load test in section 8.

### 6.6 Staying observable when something fails (CAP-08)

No fallback is silent. Every fallback, gap, default and degraded state is visible in the fusion record, in the UI, in a log event and in a metric.

| Failure | Health | Log events and metrics |
|---|---|---|
| Ingest rejects rows or a file | Last ingest batch in the `api` health response | `ingest.reject`, `ingest.failed`; rejections by reason |
| Model service unavailable | `api` stays up with status `degraded`; the ranker in use and the reason are shown | `fallback.engaged`, later `fallback.cleared`; model-service-up gauge, fallback-active gauge |
| One role unavailable | Status per role in both health responses | `role.unavailable`; role status |
| Datastore problem | `api` stays up with status `read_only` | `datastore.error`, `write.refused`, later `datastore.recovered` |
| Stale or offline feed for a DMA | Not a service fault: shown per DMA in the queue | `freeze.applied`, later `freeze.released`; degraded-DMA gauge |

The designed behaviour behind each row is in [10-resilience.md](10-resilience.md).

## 7. Optional Prometheus profile (OPS-10)

OPS-10 is a SHOULD. **Decision:** a compose profile `obs` adds Prometheus only. There is no Grafana. See [ADR 0004](adr/0004-monitoring-logs-health-metrics-optional-prometheus.md).

Planned command:

```bash
docker compose --profile obs up --build
```

| Topic | Design |
|---|---|
| What it does | Prometheus scrapes `/metrics` of `api` and `intelligence`. Its configuration is `ops/prometheus.yml` |
| Port | Default 9090, bound to 127.0.0.1 |
| Dashboard evidence | The built-in graph page of Prometheus |

Guardrails:

- It is built last and is time-boxed.
- It is run once end to end before it is kept.
- It is removed from the repository if it is not working.
- The default launch never depends on it. `/health`, logs and `/metrics` work without it.
- It is second in the cut order, after the CI workflow. See [16-build-plan.md](16-build-plan.md).

## 8. Load test (OPS-06, CAP-09, DLV-09)

**Decision:** Locust, headless, on `GET /api/v1/queue`, in three steps of 10, 25 and 50 users. See [ADR 0012](adr/0012-locust-load-test-on-queue-endpoint.md).

### 8.1 Method

| Item | Design |
|---|---|
| Path | `GET /api/v1/queue`: the one documented API path (CAP-09). It is the prioritization API, the path the coordinator uses |
| Tool | Locust in headless mode, compose profile `loadtest`, same image as the app, script `ops/loadtest/locustfile.py` |
| Data state | Baseline, then Scenario B, then Scenario C, so the queue contains frozen and degraded rows |
| Steps | 10, 25 and 50 users, 60 seconds each |
| Reported per step | Requests per second; p50, p95 and p99 latency; error count and error rate |
| Reported once | Host specification and commit |
| Optional extra run | The same steps with the model service stopped |
| Target | None. `CLAUDE.md` asks for reported latency and errors, not a threshold |

### 8.2 What the test does and does not measure

- `GET /api/v1/queue` never calls `intelligence`. It reads the latest snapshot from memory and joins the current cases and the latest analyst review at read time. The test measures this serving path.
- The test does not measure scoring. Scoring happens only during a recompute; its cost is reported by the recompute duration metric (section 6.5).
- `api` is one process with one worker, so the figures describe that single process.
- The load generator runs on the same host as the services. The host specification is reported for this reason.
- Locust counts a request as failed when the response has an error status or the connection fails. These are the errors in the results table.
- User wait time and the scripting of the three steps are set in the Locust script and will be written into the report with the results.

### 8.3 How to run (planned)

With the stack running (section 1.2), in a second terminal:

```bash
docker compose exec api nrwctl reset-baseline
docker compose exec api nrwctl replay b
docker compose exec api nrwctl replay c
docker compose --profile loadtest run --rm loadtest
```

Optional extra run: `docker compose stop intelligence`, wait for the fallback banner, run the last command again, then `docker compose start intelligence`.

### 8.4 Results

Recorded 2026-12-04 by `ops/evidence/capture.sh` after a fresh baseline plus Scenarios B and C ([steps.md](../ops/evidence/loadtest/steps.md), raw numbers in `steps.json`, Locust's own report in `queue.html` and `queue_stats.csv`).

| Step | Users | Duration | Requests per second | p50 | p95 | p99 | Error count | Error rate |
|---|---|---|---|---|---|---|---|---|
| 1 | 10 | 60 s | 9.92 | 7.5 ms | 12.5 ms | 20.8 ms | 0 | 0.00 % |
| 2 | 25 | 60 s | 24.28 | 8.2 ms | 15.2 ms | 38.4 ms | 0 | 0.00 % |
| 3 | 50 | 60 s | 49.8 | 5.2 ms | 13.9 ms | 33.8 ms | 0 | 0.00 % |

| Run context | Value |
|---|---|
| Host specification | Apple M2 (8 cores), 16 GiB, macOS 27.2.1; Docker Desktop 29.9.2 with 8 CPUs and 7.7 GiB for containers. Load generator and target on the same host |
| Commit | `1df8b97` (no uncommitted changes at capture time) |
| Optional run with the model service stopped | Done ([model-down/steps.md](../ops/evidence/loadtest/model-down/steps.md)): fallback ranker serving; p95 12.4 / 14.1 / 12.7 ms, p99 19.1 / 29.4 / 26.3 ms, 0 errors at 10 / 25 / 50 users. The queue is served from the snapshot in memory, so latency does not depend on the model service |

## 9. Hygiene checklist (OPS-07, OPS-08, OPS-09)

Each line is a rule of the design. The status column was checked against the code on 2026-12-04.

| # | Rule | Source | Status |
|---|---|---|---|
| 1 | No secret in code, in the compose file, in the image or in the documents. The stack has none | OPS-07, NO-10 | Holds. gitleaks finds no leak in any commit |
| 2 | Settings are environment variables with defaults; `.env.example` lists them; `.env` is git-ignored | OPS-07 | Holds (`nrw/common/config.py`, `.env.example`, `.gitignore`) |
| 3 | Every ingested row is normalised and validated against the unmodified `Data_Pack/schemas/` files; invalid rows are rejected with a reason code. See [03-data-and-ingest.md](03-data-and-ingest.md) | OPS-08 | Holds; the six rows of `invalid_ingest.csv` are rejected with their codes ([rejections](../ops/evidence/ingest/02-rejections.json)) |
| 4 | A timestamp later than the host's wall-clock time plus 24 hours is rejected, so one bad row cannot move the data clock | OPS-08 | Holds (`nrw/ingest/pipeline.py`) |
| 5 | Every path parameter, query parameter and body field of the API is validated by a typed model; unknown fields are refused; IDs must match their patterns. See [08-api.md](08-api.md) | OPS-08 | Holds (pydantic models with `extra="forbid"`; `tests/test_api.py::test_guards`) |
| 6 | `{entity}` and `{scenario_id}` are closed lists mapped to a fixed folder and schema. A path is never built from the raw string | OPS-08 | Holds (`Literal` types in `nrw/api/routes_api.py`, fixed table in `nrw/ingest/scenarios.py`; `test_scenario_ids_are_a_closed_list`) |
| 7 | An upload is limited in size (default 2 MiB) and must be UTF-8 and parseable; free-text fields are limited to 2000 characters; stored file names are reduced to a safe base name | OPS-08 | Holds (`MAX_UPLOAD_BYTES`; report text limited by the schema's `maxLength` 2000, notes by the API model; `test_oversize_file_rejected`) |
| 8 | One redaction filter on the log handler; free text and coordinates are never logged (section 6.4) | OPS-09 | Holds (`PiiFilter` in `nrw/common/logs.py`); no report text, coordinate or phone number in the recorded logs |
| 9 | Error responses and logs never echo an input value | OPS-09 | Holds (`test_reject_log_has_no_raw_values`, `test_ingest_page_shows_reason_codes_never_values`) |
| 10 | The redaction test with a marker string and a phone number passes | OPS-09 | Passes (`tests/test_observability.py::test_marker_and_phone_never_logged_or_echoed`) |
| 11 | Published ports bind to 127.0.0.1 by default (section 4) | ADR 0013 | Holds (`BIND_ADDRESS` default in `docker-compose.yml`) |

## 10. CI as a stretch item (OPS-10)

OPS-10 is a SHOULD. The plan is one workflow that runs the tests and builds the image. It is a stretch item and the first thing to cut if time is short. See [16-build-plan.md](16-build-plan.md). Nothing in the launch, the demo or the evidence depends on it.

## 11. Evidence to capture after the build

Captured on 2026-12-04 by `ops/evidence/capture.sh`, except where the status says otherwise. The index of all files is [ops/evidence/README.md](../ops/evidence/README.md). The demo sequence that produces most of it is in [09-scenarios-and-demo.md](09-scenarios-and-demo.md).

| # | Evidence | Captured during | ID | Status |
|---|---|---|---|---|
| 1 | `/health` output of `api` and `intelligence` | The Scenario B run, the Scenario C run and the model-service-stop run | DLV-07, OPS-04 | [api baseline](../ops/evidence/health/api-baseline.json), [api after C](../ops/evidence/health/api-after-c.json), [intelligence](../ops/evidence/health/intelligence-baseline.json), [model down](../ops/evidence/resilience/03-health-model-down.json), [role down](../ops/evidence/resilience/11-health-role-down.json) |
| 2 | `/metrics` sample of both services | The same three runs | DLV-07, OPS-04 | [api baseline](../ops/evidence/metrics/api-baseline.txt), [api model down](../ops/evidence/metrics/api-model-down.txt), [api end](../ops/evidence/metrics/api-end.txt), [intelligence](../ops/evidence/metrics/intelligence-end.txt) |
| 3 | Log excerpts with fusion events and case events | The same three runs and one case transition | DLV-07, OPS-05 | [fusion](../ops/evidence/logs/excerpts/fusion.jsonl), [cases and audit](../ops/evidence/logs/excerpts/cases-and-audit.jsonl), [fallback and health](../ops/evidence/logs/excerpts/fallback-and-health.jsonl), [counts per event](../ops/evidence/logs/event-counts.txt) |
| 4 | Log excerpt of the six rejections of `invalid_ingest.csv` | The separate invalid-ingest run | DLV-07, OPS-09 | [ingest.reject lines](../ops/evidence/logs/excerpts/ingest-rejections.jsonl): row, field and reason code only |
| 5 | Prometheus graph page, only if profile `obs` is kept | A run with profile `obs` | DLV-07, OPS-10 | Not run. Profile `obs` is defined but was not part of the evidence run |
| 6 | Load-test results table of section 8.4, with host specification and commit | The load-test run | DLV-09, OPS-06, PDC-10 | Section 8.4, [steps.md](../ops/evidence/loadtest/steps.md) |
| 7 | Optional load-test run with the model service stopped | The optional extra run | DLV-09 | [model-down/steps.md](../ops/evidence/loadtest/model-down/steps.md) |
| 8 | Clean-machine run record: machine, operating system, CPU architecture, commit and the result of each step of section 5 | The clean-machine run | OPS-03, PDC-09 | Partial: empty-volume run on the build machine only (section 5) |
| 9 | Architecture diagram of [02-architecture.md](02-architecture.md) checked against the built system | After the build | DLV-03, PDC-10 | Checked 2026-12-04: the services, stages and the `POST /v1/score` call match the build |
| 10 | Hygiene checklist of section 9 filled in | After the build | OPS-07, OPS-08, OPS-09 | Section 9 |
