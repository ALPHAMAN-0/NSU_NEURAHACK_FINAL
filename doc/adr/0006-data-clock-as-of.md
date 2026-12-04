# ADR-0006: Data clock `as_of`

**Date**: 2026-12-04  
**Status**: proposed  
**Deciders**: Project team — proposed in the architecture design session, pending team confirmation

## Context

Requirement IDs in brackets refer to [`CLAUDE.md`](../../CLAUDE.md). The decision recorded here is implemented (2026-12-04); its status stays `proposed` until the team confirms it.

There is no simulator (EVT-04). The metric rows of the Data_Pack are dated 2025-11-28 to 2025-12-03, and the demo runs on a later real date. Yet many things in the design need a "now":

- feed delay and the "rank frozen <time>" display (AMB-07);
- the report window;
- the age of an open work order;
- which crew is on shift. The crew data describes the evening of 2025-12-01, when only one night crew is available (RDM-10).

Two more forces:

- Replays must be idempotent, and B and C must stack on one baseline (EVT-06). So the result must not depend on when or in which order the files are replayed.
- Scenario C separates observation time from the time at which the flags apply (SCN-C4). So data time has to be modelled explicitly.

## Decision

The design uses a data clock called `as_of`. It is the latest event time among the stored records of the current epoch, and it is derived from the data at every recompute. It is not a setting that an operator types.

- Daily metric rows count at their own `ts`.
- The wall clock is used only for audit time, logs, metrics, the snapshot's `computed_at`, and as an upper bound on ingested timestamps (host clock plus 24 hours).
- The ranking is recomputed once per completed operation.

| Recompute trigger | Note |
|---|---|
| An ingest call that accepted something | One recompute per call |
| A whole replay or reset | Never per file inside it |
| A case action | |
| A change in the model-service probe result | |
| A manual refresh | |
| Start-up | |

An analyst review is not a trigger.

Timestamps that move the clock: `dma_metrics.ts`, the `ts` of a metric-flag overlay, `citizen_reports.ts`, `pressure_events.ts_start` and `ts_end`, a sensor's `last_live_at`, and a work order's `opened_at` and `closed_at`. Crew shift bounds do not count: they are a schedule, not an observation.

## Alternatives Considered

### Alternative 1: Wall clock with a periodic recompute
- **Pros**: None recorded.
- **Cons**: On the demo date every report is about a year old, every feed looks stale and no crew is on shift. A timer also makes replays non-deterministic.
- **Why not**: Time windows would mean nothing on this data, and EVT-06 needs replays that always give the same result.

### Alternative 2: Operator-set clock on each replay
- **Pros**: None recorded.
- **Cons**: One more input to mistype live. Two replays with different clocks would overwrite each other.
- **Why not**: It adds a manual step to the live demo and breaks the stacking of replays (EVT-06).

## Review input

Every architecture proposal and every review voice chooses a data clock.

Dissent, recorded: the three review voices want daily metric rows excluded from advancing the clock, so that rows dated 2025-12-02 or 2025-12-03 cannot push "now" past the night shift. This is not adopted, for two reasons:

- Scenarios A, D and E consist of exactly those rows. If they could not advance the clock, replaying them would either do nothing or feed future data into the ranking.
- All three proposals count a daily row at its own `ts`. The Data_Pack behaves the same way: the daily rows for 2025-12-01 sit beside reports from the evening of the same day.

Mitigations taken from the dissent:

1. `as_of` is derived from stored data. It is not a mutable setting.
2. The list of timestamps that count is written down (see Decision) and covered by a planned test.
3. The page header always shows the data time.
4. The replay guidance says: A, D and E come after B and C, or on a fresh baseline.

## Consequences

### Positive
- Replays are deterministic and independent of order, by design.
- Time windows mean something on historical data.
- No scheduler is needed.

### Negative
- There are two clocks to explain: data time and system time.
- After Scenario D no crew is on shift, because the crew file covers one night (its last shift ends at 2025-12-02T02:00:00Z).
- One far-future timestamp would move the clock for every DMA. So ingest refuses timestamps later than the host clock plus 24 hours, and every move of the clock is logged.

### Risks
- A wall-clock call leaks into scoring. Mitigation: a planned test forbids it in the roles, in fusion and in the fallback ranker.

### Open
- **Open:** should a daily row move the clock to its `ts` (chosen) or to the end of its day?
- **Open:** should `sla_hours_remaining` be counted down as the clock moves? Chosen: no. It is used as supplied.

## Related

- [02-architecture.md](../02-architecture.md): recompute triggers and the evaluation clock.
- [09-scenarios-and-demo.md](../09-scenarios-and-demo.md): the data clock during replays and the replay order.
- [05-fusion-and-ranking.md](../05-fusion-and-ranking.md): how the ranking and the crew plan use `as_of`.
- [03-data-and-ingest.md](../03-data-and-ingest.md): the upper bound on ingested timestamps.
- [14-assumptions-and-limitations.md](../14-assumptions-and-limitations.md): the data clock as an assumption, and the open points.
- [ADR-0014](0014-rank-freeze-score-as-of-freeze-time.md): the rank freeze uses the same clock.
- [ADR-0015](0015-baseline-epochs-keep-audit-append-only.md): the epoch that `as_of` is computed in.
