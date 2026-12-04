# ADR-0001: `api` plus one stateless `intelligence` service

**Date**: 2026-12-04  
**Status**: proposed  
**Deciders**: Project team — proposed in the architecture design session, pending team confirmation

## Context

Requirement IDs in brackets refer to [`CLAUDE.md`](../../CLAUDE.md). The decision recorded here is implemented (2026-12-04); its status stays `proposed` until the team confirms it.

The planned live resilience demo is "Model service unavailable → fallback ranker + manual review flag" (RES-01). It is shown by stopping the model service during the demo (AMB-06). So the model service has to be something that can really be stopped, and the fallback ranker has to sit in a part that keeps running.

Other forces:

- Each intelligence role must be easy to identify "as a module, a service, or a pipeline stage" (AI-02).
- Health and logs or metrics are needed for the API, ingest and intelligence workers (OPS-04).
- The build is 7 hours (EVT-01) and the data is tiny: 8 DMAs.

## Decision

The design has two backend services.

| Service | Holds |
|---|---|
| `api` | Ingest, the fusion policy layer, the fallback ranker, the ranked queue, cases, audit and the operator UI |
| `intelligence` | The four role modules (temporal, hydraulic, citizen, impact) behind one scoring endpoint. It is stateless: it stores nothing |

## Alternatives Considered

### Alternative 1: One container per role (four role services)
- **Pros**: Stopping one container shows "one role down" physically.
- **Cons**: Four more services, health checks and start-order rules in a 7-hour build.
- **Why not**: AI-02 accepts a module. "One role down" is handled by per-role isolation inside one service.

### Alternative 2: One backend process with the roles as in-process modules
- **Pros**: Fewest parts.
- **Cons**: Nothing can be stopped for the RES-01 demo, so the failure would have to be faked. The intelligence workers have no separate health.
- **Why not**: It fails the planned demo (AMB-06).

### Alternative 3: The chosen option plus a separate ingest worker
- **Pros**: None recorded.
- **Cons**: One more service, for a few hundred rows.
- **Why not**: Ingest health and reject logs fit inside `api`.

## Review input

All three architecture proposals and all three review voices choose this option. The review adds four warnings. All four are adopted into the design:

| Warning | Rule in the design |
|---|---|
| If the ranked-queue read calls the model service, the load test measures model latency, and a stopped service makes every request wait | The queue is served from the stored snapshot. Scoring happens only during a recompute. The queue read never calls the model service |
| A stopped container's name stops resolving, so the failure is a connection error, not a timeout | The client in `api` catches every transport error, not only timeouts |
| If `api` waits for `intelligence` to be healthy at start, it cannot start in fallback mode | `api` does not wait for `intelligence` at start |
| One role's exception must not fail the whole service | Each role has its own guard, its own time budget and its own status in the response |

## Consequences

### Positive
- One real container stop is enough to demonstrate RES-01. Nothing is faked.
- Fusion and the fallback ranker are on the side that keeps running.
- Few moving parts for a 7-hour build.

### Negative
- "One role down" (RES-05) is shown by a setting that disables a role (`DISABLED_ROLES`), not by stopping a container.
- Every recompute makes one HTTP call from `api` to `intelligence`.

### Risks
- The four roles share one process, so one role could affect the others. Mitigation: the per-role guard and time budget. A role that fails is returned as `unavailable` while the others still run.

## Related

- [02-architecture.md](../02-architecture.md): containers, start-up sequence and logical modules.
- [04-intelligence-roles.md](../04-intelligence-roles.md): the role contract and the four role modules.
- [05-fusion-and-ranking.md](../05-fusion-and-ranking.md): the fallback ranker and the model-service probe.
- [10-resilience.md](../10-resilience.md): the planned RES-01 demonstration and the RES-05 behaviour.
- [ADR-0002](0002-sqlite-datastore-single-api-process.md): the datastore is opened only by `api`.
- [ADR-0007](0007-python-fastapi-backend.md): both services are built from one image.
