# ADR-0002: SQLite datastore, single `api` process

**Date**: 2026-12-04  
**Status**: proposed  
**Deciders**: Project team — proposed in the architecture design session, pending team confirmation

## Context

Requirement IDs in brackets refer to [`CLAUDE.md`](../../CLAUDE.md). The decision recorded here is implemented (2026-12-04); its status stays `proposed` until the team confirms it.

The data is tiny. The store has to give four things:

- an append-only audit history that survives a restart (CASE-04);
- idempotent replays keyed by natural IDs, and a reset to baseline, so that B and C can be replayed together on the same baseline (EVT-06);
- stored ranking snapshots;
- a launch with one command (OPS-01) that works on a clean machine (OPS-03), with no hard-coded secrets (OPS-07), inside a 7-hour build (EVT-01).

`CLAUDE.md` also lists "DB/cache issue → retry, cached snapshot, or degraded read-only UI" (RES-04). Its own reading (AMB-06) is to implement RES-01, RES-02, RES-03 and RES-06 and to demo RES-01. A live datastore-failure demo is therefore not planned.

## Decision

The design uses one SQLite file on a named volume, in WAL mode. Only `api` opens it, and `api` runs as exactly one process.

## Alternatives Considered

### Alternative 1: PostgreSQL in its own container
- **Pros**: A real database that can be stopped to show RES-04 live. Database-level roles and grants. Safe with several writer processes.
- **Cons**: A second container, a health-gated start order, connection handling and a password to manage.
- **Why not**: Its main gain is a live RES-04 demo, which is not planned. Its cost falls on the launch path (OPS-01, OPS-03) and on the 7 hours (EVT-01).

### Alternative 2: No database (in-memory state plus JSON snapshot files)
- **Pros**: None recorded.
- **Cons**: Durability, uniqueness and crash-safe appends would have to be hand-built.
- **Why not**: These are exactly what the audit (CASE-04) and the replays (EVT-06) need. Writing them by hand is extra work in a 7-hour build (EVT-01).

## Review input

The input is split.

- All three architecture proposals prefer PostgreSQL, mainly to show RES-04 by stopping the database. Two of them also assume a second writer process. This design has none: the command-line tool goes through the API, and the model service is stateless.
- All three review voices prefer SQLite.

The decision follows the review voices. Strongest dissent, recorded: with SQLite, RES-04 can be shown only by an automated test, not by stopping a container.

## Consequences

### Positive
- No database container, no credentials and no start-order race.
- Tests can use an in-memory database.

### Negative
- No live datastore-failure demo. The RES-04 behaviour (retry, last snapshot, read-only mode) is still designed, and is shown by a planned automated test.
- Exactly one `api` process.

### Risks
- "database is locked" if a second writer ever appears. Mitigation: a single process, WAL mode and a busy timeout.
- The volume keeps state between runs. Mitigation: `reset-baseline` is run before the demo.
- Two rules protect the file: a reset is a transaction, never a file deletion while the file is open; and the file is on a named volume, not a bind mount.

**Revisit when**: The team wants a live datastore-failure demo, or needs more than one `api` process. The tables are plain SQL, so the switch is contained.

## Related

- [02-architecture.md](../02-architecture.md): runtime containers and the start-up sequence.
- [03-data-and-ingest.md](../03-data-and-ingest.md): stored entities, natural keys, baseline load and replay.
- [10-resilience.md](../10-resilience.md): datastore issue and read-only mode (RES-04).
- [11-deployment-observability-load-test.md](../11-deployment-observability-load-test.md): compose services, the volume and the launch command.
- [ADR-0001](0001-api-plus-stateless-intelligence-service.md): `intelligence` is stateless, so `api` is the only writer.
- [ADR-0015](0015-baseline-epochs-keep-audit-append-only.md): how `reset-baseline` keeps the audit append-only.
