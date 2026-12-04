# ADR-0014: Rank freeze: score computed as of the freeze time

**Date**: 2026-12-04  
**Status**: proposed  
**Deciders**: Project team — proposed in the architecture design session, pending team confirmation

## Context

Requirement IDs in brackets refer to [`CLAUDE.md`](../../CLAUDE.md). This record describes a design; nothing in it is built or tested yet.

- Stale data must give a per-DMA degraded mode (RES-06), with confidence lowered for the affected DMAs only (SCN-C5) and no high confidence on stale or missing data (NO-04).
- Rank freezing appears only in an example in the problem statement ("rank frozen 14:32"); no rule defines it. CLAUDE.md's reading (AMB-07): hold that DMA's score at its last fully-live computation, lower its confidence, show "rank frozen <time>", and keep re-ranking the other DMAs.
- Judges may ask for Scenarios B and C together on the same baseline, so the result must not depend on the replay order (EVT-06).

The question is what "hold the score" means in a way that gives the same result in any replay order.

## Decision

In this design, `frozen_at` is the earliest `last_live_at` of the DMA's stale or offline sensors. With no sensor time, it is the observation time of the DMA's last metric reading. While the DMA is degraded, its score is computed, not looked up: the normal scoring runs for that DMA with the evaluation time set to `frozen_at`, using only records observed up to then.

The other DMAs are scored at the current data time and sorted around it, so the frozen DMA's position can move but its score cannot. The UI shows "rank frozen <frozen_at>".

From the Scenario C file: `DMA-GUL-014` is `stale` with `last_live_at` 2025-12-01T14:32:00Z, `DMA-MDP-007` is `offline` with 2025-12-01T10:05:00Z, and `DMA-DHN-003` is `live` and is not frozen.

## Alternatives Considered

### Alternative 1: Keep the score stored in the most recent snapshot in which the DMA was not degraded
This is the choice of two of the three architecture proposals, and of the first design.
- **Pros**: The score visibly holds. Trivial to build.
- **Cons**: The value depends on which snapshots happened to exist, so B then C and C then B can differ. The held score can contain data newer than the freeze time shown. With the fallback ranker it can mix two scoring scales.
- **Why not**: The design review showed these three faults.

### Alternative 2: Freeze only the stale feed's evidence and let live channels keep moving the score
This is the choice of one architecture proposal.
- **Pros**: Evidence from live channels would still count.
- **Cons**: The score keeps moving while the DMA is labelled as frozen.
- **Why not**: AMB-07 says to hold the DMA's score, and "rank frozen" would mislead.

## Review input

The design review flagged the stored-score version as order-dependent three times, independently. The decision was changed to the computed version.

## Consequences

### Positive
- The frozen score is a function of stored data only. It is designed to be the same in any replay order and after a restart (EVT-06).
- It shows nothing newer than the freeze time.

### Negative
- Evidence that arrives after the feed went stale is left out, so the score can step at the moment of freezing. Example from the data: the starter reports for `DMA-GUL-014` are timed 16:05Z to 16:14Z, after its 14:32Z freeze time. The evidence card lists what is not counted.
- A frozen DMA ignores later evidence until it recovers. Scenario E replayed after Scenario C records the closure but does not move the score.

### Risks
- Anything order-dependent breaks EVT-06. Mitigation: fusion and the freeze are functions of the stored data only, and a planned test compares B then C with C then B.

## Related

- [05-fusion-and-ranking.md](../05-fusion-and-ranking.md): the rank-freeze rule and the `degraded_feed` policy rule.
- [10-resilience.md](../10-resilience.md): the per-DMA degraded mode.
- [09-scenarios-and-demo.md](../09-scenarios-and-demo.md): Scenario C, the restore step and the replay order.
- [ADR-0006](0006-data-clock-as-of.md): the data clock that the evaluation time comes from.
