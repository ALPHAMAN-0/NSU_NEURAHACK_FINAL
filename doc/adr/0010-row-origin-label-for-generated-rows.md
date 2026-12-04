# ADR-0010: `row_origin` label for generated rows

**Date**: 2026-12-04  
**Status**: proposed  
**Deciders**: Project team — proposed, pending team confirmation

## Context

Requirement IDs in brackets refer to [`CLAUDE.md`](../../CLAUDE.md). The decision recorded here is implemented (2026-12-04); its status stays `proposed` until the team confirms it.

- The metrics history must be extended beyond the starter rows and the added rows clearly labelled (DAT-06).
- Original rows must stay unchanged and generated rows must be marked (DAT-07, NO-11).
- `data_quality_flags` allows exactly five tokens: `ok`, `estimated`, `stale`, `interpolated`, `billing_batch` (CNV-01). Any other token is invalid. `samples/invalid_ingest.csv` has a row for `DMA-DHN-003` with `unknown_flag` that must be rejected for this reason (INV-04).
- Ingest must match the provided schemas, and any extension must be documented (DAT-05).

The question is where the "this row is generated" mark lives.

## Decision

In this design, stored rows carry a separate extension field, `row_origin`. The committed generated CSV, `data/generated/dma_metrics_history.csv`, holds the `dma_metrics` schema columns plus `generator_version`. It has no `row_origin` column: ingest sets `row_origin = generated` from the file's location, so a file cannot label itself.

Ingest sets the stored value from where the file comes from, never from the file's content.

| `row_origin` value | Source of the row |
|---|---|
| `starter` | `Data_Pack/samples/` |
| `scenario_a` … `scenario_e` | `Data_Pack/scenarios/` |
| `generated` | `data/generated/dma_metrics_history.csv` |
| `generated_restore` | The generated "feed restored" file used by `c-restore` |

## Alternatives Considered

### Alternative 1: A new flag token `generated`
- **Pros**: None recorded.
- **Cons**: It breaks the closed five-token enum (CNV-01).
- **Why not**: The row would be rejected by the platform's own validator, exactly as the INV-04 row is.

### Alternative 2: Reusing `estimated` or `interpolated`
- **Pros**: None recorded.
- **Cons**: It changes what those flags mean.
- **Why not**: It would lower confidence for the wrong reason.

### Alternative 3: A separate table for generated rows
- **Pros**: None recorded.
- **Cons**: Every baseline query would need a union of two tables.
- **Why not**: The union cost is paid on every baseline read, and a field gives the same separation.

## Consequences

### Positive
- Rows stay schema-valid: no provided schema forbids extra properties.
- Starter rows are never touched (DAT-07, NO-11).
- The operator UI can mark generated days.

### Negative
- One extension field that must be documented (DAT-05).

### Risks
- None recorded beyond the negative above.

## Related

- [03-data-and-ingest.md](../03-data-and-ingest.md): the extension fields, normalisation and validation order.
- [12-data-note.md](../12-data-note.md): how the history is generated, with its assumptions and limits.
- [07-operator-ui.md](../07-operator-ui.md): how generated days are marked on the evidence card.
