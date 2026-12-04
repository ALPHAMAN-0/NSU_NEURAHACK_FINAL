# ADR-0005: Work orders stored as cases; analyst reviews as audit events

**Date**: 2026-12-04  
**Status**: proposed  
**Deciders**: Project team — proposed in the architecture design session, pending team confirmation

## Context

Requirement IDs in brackets refer to [`CLAUDE.md`](../../CLAUDE.md). The decision recorded here is implemented (2026-12-04); its status stays `proposed` until the team confirms it.

Every case needs an owner and a status (CASE-01, CAP-13). The workflow is assign → act → resolve/escalate, with an audit history (FN-05, CASE-02, CASE-04). The system must never dispatch by itself (NO-05). The NRW analyst must be able to validate a signal and mark an alert as a false positive, with a reason (USR-04).

Scenario E must work end to end on a fresh baseline (CASE-07):

| Step | Requirement |
|---|---|
| Merge `work_order_update.json` into the existing work order by `wo_id` | (SCN-E1) |
| Preserve its owner | (SCN-E2) |
| Record the status change, closure time, resolution code and notes in the audit history | (SCN-E3) |
| Ingest `dma_metrics_normalize.csv` as a new observation | (SCN-E4) |
| Refresh the ranking; the case shows as closed | (SCN-E5) |

The data does not line up neatly with this. The queue ranks 8 DMAs, but `work_orders.csv` has only 4 work orders, and 2 of them (`WO-9100`, `WO-9155`) have no assignee.

## Decision

The design stores every ingested work order as exactly one case: one record, one status.

- An operator can also open a case for a DMA that has no non-closed case. It starts `open`, with the opening operator's role as owner.
- A missing assignee defaults to `control_room_coordinator`, and the default is written to the audit.
- The human transition table guards human actions only. An ingested work-order update is applied as supplied and audited with its source.
- Analyst reviews are audit events on the DMA's alert. They never change a status or a score.
- Storing a work order as a case is record keeping, not dispatch (NO-05).

## Alternatives Considered

### Alternative 1: Cases exist only when a human opens one
- **Pros**: None recorded.
- **Cons**: On a fresh baseline nobody has opened a case for `WO-8831`.
- **Why not**: Scenario E has nothing to close (CASE-07).

### Alternative 2: The work order is the case and nothing else
- **Pros**: None recorded.
- **Cons**: A high-priority DMA with no work order could never get a case (8 DMAs, 4 work orders). Two starter work orders have no owner.
- **Why not**: A high-ranked DMA without a work order could never be assigned, and two cases would have no owner (CASE-01).

### Alternative 3: The system opens a case automatically for every alert
- **Pros**: Every alert has a case.
- **Cons**: System-created work items with no real owner and no defined life cycle.
- **Why not**: Cases are meant to be human-owned (CAP-06). The analyst review does not need a case.

### Alternative 4: Two tables, work orders and cases, kept in sync
- **Pros**: None recorded.
- **Cons**: Two statuses and two owners can drift.
- **Why not**: With one record there is nothing to keep in sync.

## Review input

Two of the three architecture proposals prefer Alternative 3. All three review voices choose "work order as case", with five conditions. All five are adopted:

1. One record instead of two.
2. Ingest may change the status but never the owner.
3. The human workflow guard does not apply to ingested updates. Scenario E moves `WO-8831` from `open` straight to `closed`.
4. Acknowledgement does not become a sixth status. It moves a case from `assigned` to `in_progress`.
5. The default owner is audited as a default.

## Consequences

### Positive
- The design lets Scenario E work on a fresh baseline.
- Every case has an owner.
- The status values are the work-order schema's own.

### Negative
- The platform's status can differ from the utility's, because nothing is written back to utility systems.

### Risks
- An ingested update overrides a human action. Mitigation: every change is audited with its source, and the rule is stated openly: ingest wins on status for work-order cases.

### Open
- **Open:** whether `control_room_coordinator` is the right default owner.
- **Open:** whether a false-positive mark should lower the rank. The design says no: the humans decide.

## Related

- [06-case-workflow.md](../06-case-workflow.md): the case model, statuses and transitions, analyst signal reviews, audit events and the Scenario E closure path.
- [09-scenarios-and-demo.md](../09-scenarios-and-demo.md): the Scenario E replay.
- [08-api.md](../08-api.md): the case, transition and review endpoints.
- [14-assumptions-and-limitations.md](../14-assumptions-and-limitations.md): the open points and the default owner.
- [ADR-0015](0015-baseline-epochs-keep-audit-append-only.md): how the audit stays append-only across a reset.
- [ADR-0013](0013-no-authentication-role-switch.md): where the audit actor comes from.
