# ADR-0015: Baseline epochs keep the audit append-only

**Date**: 2026-12-04  
**Status**: proposed  
**Deciders**: Project team — proposed in the architecture design session, pending team confirmation

## Context

Requirement IDs in brackets refer to [`CLAUDE.md`](../../CLAUDE.md). This record describes a design; nothing in it is built or tested yet.

- Judges may ask for Scenarios B and C to be replayed together on the same baseline (EVT-06). Both must be prepared (SCN-02). A reset to a clean baseline is therefore needed.
- Case transitions must be recorded in an audit history (CASE-04). The design treats that history as append-only: rows are inserted and never changed or removed.

These two needs pull against each other. A reset wants to clear state; the audit must never be cleared.

## Decision

In this design, `reset-baseline` starts a new epoch. An epoch is one baseline load, identified by a number.

| On reset | Tables |
|---|---|
| Rebuilt from the files | State tables |
| Kept and tagged with their epoch | Audit events, ingest rejections, ingest batches, ranking snapshots |

The case timeline shows the current epoch. The audit export has an `epoch` column and can include all epochs.

## Alternatives Considered

### Alternative 1: Truncate everything, including the audit
- **Pros**: No epoch filter is needed in queries.
- **Cons**: The audit history is deleted at every reset.
- **Why not**: The audit would not be append-only.

### Alternative 2: Export the audit to a file, then truncate
- **Pros**: The history is still kept, in a file.
- **Cons**: The store no longer holds its own audit history.
- **Why not**: The history leaves the store.

### Alternative 3: No reset
- **Pros**: Nothing is ever deleted.
- **Cons**: Replays would stack for ever.
- **Why not**: B and C could not be shown on a clean baseline (EVT-06, SCN-02).

## Consequences

### Positive
- The audit is never deleted, with no exception (CASE-04).
- Replays start from a clean baseline (EVT-06).

### Negative
- Every query filters by the current epoch.
- Case IDs repeat across epochs, so audit events carry the epoch.

### Risks
- A reset fails part of the way. Mitigation: the reset is a transaction, never a deletion of the database file while it is open, and if it fails the old epoch stays current.
- State from an earlier run stays on the volume. Mitigation: the demo runbook runs `reset-baseline` before the demo.

## Related

- [03-data-and-ingest.md](../03-data-and-ingest.md): baseline load, reset, replay and idempotency.
- [06-case-workflow.md](../06-case-workflow.md): the append-only audit events and their epoch field.
- [08-api.md](../08-api.md): the reset and replay endpoints.
- [09-scenarios-and-demo.md](../09-scenarios-and-demo.md): replaying B and C on one baseline.
- [ADR-0002](0002-sqlite-datastore-single-api-process.md): the datastore that holds the epochs.
