# ADR-0018: Rules-only fallback ranker when the model service is unavailable

**Date**: 2026-12-04  
**Status**: proposed  
**Deciders**: Project team — proposed in the architecture design session, pending team confirmation  
**Backfilled**: yes, reconstructed from the code on 2026-12-05. The original decision date is unknown; the date above is the date of the earliest evidence (the design documents in `doc/` are dated 2026-12-04).

## Context

The operator queue must keep working when the model service is stopped (RES-01). The queue reads a stored snapshot, so the outage must not change what the operator sees without a clear sign. CAP-08 requires the platform to stay observable when a model fails, and the design treats a fallback that hides its cause as a defect ([doc/10](../../doc/10-resilience.md), section 1). The four roles live in the separate `intelligence` service, so `api` must rank without them.

## Decision

When the scoring call fails, when every role is unavailable, or when fusion fails for one DMA, a rules-only fallback ranker ranks from the stored data (`nrw/fusion/fallback.py`). It uses no role code. Every item it ranks gets confidence 0.30, lists all four roles as gaps and needs review. The UI shows a banner on every page and the status strip names the reason.

## Alternatives Considered

### Alternative 1: Keep serving the last good snapshot unchanged
- **Pros**: No second code path. The order stays the same.
- **Cons**: A stale ranking looks current. The outage is hidden from the operator.
- **Why not**: It breaks the rule that every fallback is visible (CAP-08, [doc/10](../../doc/10-resilience.md), section 1).

### Alternative 2: Return an error for the queue during the outage
- **Pros**: Simplest and fully honest.
- **Cons**: The operator loses the queue for the whole outage.
- **Why not**: RES-01 requires the queue to keep being served ([doc/10](../../doc/10-resilience.md), section 3).

### Alternative 3: Run the roles inside the `api` process
- **Pros**: No failure between services, so no fallback is needed.
- **Cons**: Removes the separately stoppable model service. The live RES-01 demo would have nothing to stop.
- **Why not**: The split is [ADR-0001](0001-api-plus-stateless-intelligence-service.md).

## Consequences

### Positive
- The queue is served during the outage, and each item says why it needs review.
- The fallback also covers one DMA when fusion raises an error, so one bad record does not stop the whole snapshot.

### Negative
- Two ranking methods to keep. The fallback has its own rules and points in the `fallback` section of the policy file.
- The fallback points run on a 0 to 100 scale (`max_score` in the policy file). Fusion scores are between 0 and 1. A snapshot can hold both, when fusion fails for one DMA (inferred from the code).
- The fallback sees fewer signals. It has no citizen-report cluster and no role-based confidence.

### Risks
- An operator may read a fallback rank as a fusion rank. Mitigation: the banner, the reason in the status strip and the review flag on every item.

**Revisit when**: the model service is no longer optional for the queue, or the fallback starts to differ from fusion in ways that change the order of the critical items.

## Related

- [10 resilience](../../doc/10-resilience.md): RES-01 and the failure table.
- [05 fusion and ranking](../../doc/05-fusion-and-ranking.md): section 8.2 on the fallback ranker.
- [ADR-0001](0001-api-plus-stateless-intelligence-service.md): the service split that makes the fallback necessary.
- [ADR-0017](0017-fusion-policy-in-one-versioned-file.md): where the fallback values are stored.
