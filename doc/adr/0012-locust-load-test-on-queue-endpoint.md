# ADR-0012: Locust load test on the queue endpoint

**Date**: 2026-12-04  
**Status**: proposed  
**Deciders**: Project team — proposed in the architecture design session, pending team confirmation

## Context

Requirement IDs in brackets refer to [`CLAUDE.md`](../../CLAUDE.md). This record describes a design; nothing in it is built or tested yet.

- The platform must show that it handles modest load on one documented API path (CAP-09).
- One meaningful path must be load-tested, with latency and errors reported at modest concurrency, and the method and results submitted (OPS-06, DLV-09).
- CLAUDE.md suggests the ranked-queue API, with p50 / p95 / p99 latency and error rate at stepped concurrency, for example 10 / 25 / 50 virtual users.
- Deploy steps must work on a clean machine (OPS-03), so the test should not add to what the machine has to download.

The question is which tool runs the test, against which path, and what is reported.

## Decision

In this design, the load test uses Locust in headless mode. It runs from the same image as the application, through the compose profile `loadtest`, against `GET /api/v1/queue`. It runs after the baseline plus Scenarios B and C are loaded, so the queue contains frozen and degraded rows.

| Step | Users | Duration |
|---|---|---|
| 1 | 10 | 60 s |
| 2 | 25 | 60 s |
| 3 | 50 | 60 s |

Reported per step: requests per second, p50 / p95 / p99 latency, error count and error rate. The report also states the host specification and the commit.

No latency target is set, because CLAUDE.md asks for reported numbers, not a threshold. An optional extra run with the model service stopped is planned.

Results: Pending: recorded after the run.

## Alternatives Considered

### Alternative 1: k6
- **Pros**: None recorded. One of the three architecture proposals chose it.
- **Cons**: An extra image to pull. A second scripting language next to Python.
- **Why not**: Locust runs from the application image and its script is Python, so it avoids both costs.

### Alternative 2: `ab` or `hey`
- **Pros**: None recorded.
- **Cons**: No user steps. No percentile report per step.
- **Why not**: The report needs stepped concurrency and percentiles per step.

## Consequences

### Positive
- Nothing extra to pull: the test runs from the application image (OPS-03).
- The script is a few lines of Python.

### Negative
- Locust has its own overhead on a small machine.

### Risks
- If the queue read called the model service, the test would measure model latency. Mitigation: `GET /api/v1/queue` is served from the latest stored snapshot and never calls the model service.
- The operator UI shares its process with the load-test target. Mitigation: no demo during a load run.

## Related

- [11-deployment-observability-load-test.md](../11-deployment-observability-load-test.md): the load-test method and the report format.
- [08-api.md](../08-api.md): the `GET /api/v1/queue` endpoint.
- [ADR-0001](0001-api-plus-stateless-intelligence-service.md): why the queue read never calls the model service.
- [ADR-0003](0003-server-rendered-operator-ui.md): why the UI and the API share one process.
