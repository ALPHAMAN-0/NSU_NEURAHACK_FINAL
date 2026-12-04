# ADR-0011: `ground_truth_tag` dropped at ingest

**Date**: 2026-12-04  
**Status**: proposed  
**Deciders**: Project team — proposed in the architecture design session, pending team confirmation

## Context

Requirement IDs in brackets refer to [`CLAUDE.md`](../../CLAUDE.md). This record describes a design; nothing in it is built or tested yet.

- `ground_truth_tag` is for offline validation only. It must not feed production ranking (NO-08, CNV-02). The `dma_metrics` schema describes the field as "Team validation only; not for inference".
- Evidence for the roles and a validation approach are required (AI-08). The tags are the natural input for that validation.
- The column is present in `samples/dma_metrics.csv`, in `samples/invalid_ingest.csv` and in the scenario metric CSV files, all of which go through ingest. It is also in `samples/holdout_injection.csv`, which is used only by an offline test and is never loaded into the running system.
- Ingest runs inside the serving process (`api`).

The question is what the running system does with the column.

## Decision

In this design, ingest removes `ground_truth_tag` from every record and discards it. Nothing in the running system stores it.

- The offline validation harness reads the tags straight from the Data_Pack CSV files, which are mounted read-only.
- The input type of the roles has no such field.
- A planned test fails if any module of the running system refers to `ground_truth_tag` outside the single line that drops it.

```mermaid
flowchart LR
    files["Data_Pack CSV files, mounted read-only"]
    ingest["Ingest in api: removes ground_truth_tag"]
    store["Store: no ground_truth_tag anywhere"]
    scoring["Roles, fusion and ranking"]
    harness["Offline validation harness"]
    files --> ingest
    ingest --> store
    store --> scoring
    files --> harness
```

## Alternatives Considered

### Alternative 1: Keep the column in the metrics table and simply not use it
- **Pros**: The tags sit next to their rows, so the harness would need no join.
- **Cons**: The tag is stored inside the running system, and only discipline keeps it out of ranking.
- **Why not**: One careless query breaks NO-08.

### Alternative 2: Move the tags into a separate validation store written by ingest
- **Pros**: The tags are kept out of the metrics table.
- **Cons**: Ingest is part of the serving process, so the rule "serving code never opens it" could not hold.
- **Why not**: The store adds nothing that the Data_Pack files do not already provide.

## Review input

The first design had a separate validation store. The design review showed that it contradicted itself: the serving process would have to write the store that it must never open. The store was removed.

## Consequences

### Positive
- NO-08 holds by structure, not by discipline.
- One less store.

### Negative
- The harness must join tags to rows by `dma_id` and `ts` from the files each time it runs.

### Risks
- None recorded beyond the negative above.

## Related

- [03-data-and-ingest.md](../03-data-and-ingest.md): the normalisation step that drops the column.
- [04-intelligence-roles.md](../04-intelligence-roles.md): the offline validation approach and the role input type.
- [12-data-note.md](../12-data-note.md): how the tags and the holdout file are used.
- [ADR-0008](0008-fixed-weights-transparent-impact-score.md): why no model is trained on the tags.
