# ADR-0013: No authentication; role switch

**Date**: 2026-12-04  
**Status**: proposed  
**Deciders**: Project team — proposed in the architecture design session, pending team confirmation

## Context

Requirement IDs in brackets refer to [`CLAUDE.md`](../../CLAUDE.md). This record describes a design; nothing in it is built or tested yet.

- CLAUDE.md names no login or authentication requirement.
- Roles may be simplified in the UI (USR-01).
- Case transitions must be recorded in an audit history (CASE-04). An audit entry needs an actor.
- Only synthetic or anonymised identities may be used; no real customer PII (GRD-01, NO-07).

The question is how the platform knows who acts, without building something CLAUDE.md does not ask for.

## Decision

In this design, there is no login. A role switch selects one of three roles (coordinator, crew lead, NRW analyst) and a synthetic operator name from a fixed list. Both are sent with every action.

- The server refuses a name that is not on the list.
- The server refuses a role that the action does not allow.
- This is a consistency check, not authentication.
- Published ports bind to 127.0.0.1 by default.

## Alternatives Considered

### Alternative 1: Login with accounts
- **Pros**: The audit actor would be verified.
- **Cons**: It costs build time. It introduces secrets.
- **Why not**: CLAUDE.md does not ask for it.

### Alternative 2: No actor at all
- **Pros**: None recorded.
- **Cons**: Audit entries would not say who acted.
- **Why not**: The audit would be meaningless (CASE-04).

## Consequences

### Positive
- No accounts and no secrets to manage.
- Real names cannot enter the audit, because only names from the fixed synthetic list are accepted (NO-07, GRD-01).

### Negative
These are limitations and are stated as such in the documentation.
- The audit actor is self-declared, not verified.
- Anyone who can reach the published port can read all data and call every endpoint, including ingest, replay and reset.

### Risks
- The port is published beyond the local machine. Mitigation: ports bind to 127.0.0.1 by default, and `BIND_ADDRESS=0.0.0.0` is only for a closed demo network.

## Related

- [06-case-workflow.md](../06-case-workflow.md): who may take which case action, and the audit actor fields.
- [07-operator-ui.md](../07-operator-ui.md): the role switch.
- [08-api.md](../08-api.md): the `actor` input and the role check on each action.
- [11-deployment-observability-load-test.md](../11-deployment-observability-load-test.md): the `BIND_ADDRESS` setting.
- [14-assumptions-and-limitations.md](../14-assumptions-and-limitations.md): the limitation as stated to readers.
