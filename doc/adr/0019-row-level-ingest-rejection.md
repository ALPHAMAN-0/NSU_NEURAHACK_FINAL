# ADR-0019: Ingest rejects bad rows one by one, with a reason code, and keeps the valid rows

**Date**: 2026-12-04  
**Status**: proposed  
**Deciders**: Project team — proposed in the architecture design session, pending team confirmation  
**Backfilled**: yes, reconstructed from the code on 2026-12-05. The original decision date is unknown; the date above is the date of the earliest evidence (the design documents in `doc/` are dated 2026-12-04).

## Context

The organisers' data includes a file of deliberately invalid rows, `Data_Pack/samples/invalid_ingest.csv`, that must be rejected and logged (DAT-03). Real uploads will also contain bad rows, so the platform must not stop at the first one (RES-02). Logs and errors must never echo a value the caller sent (OPS-09). The schemas in `Data_Pack/schemas/` must be used unchanged (OPS-08).

## Decision

Each row is normalised and then validated in a fixed order. The first check that fails sets the reason code. That row is rejected and one rejection is stored and logged. The valid rows of the same file are stored. A file that cannot be read as a whole (for example, too large, not UTF-8 or missing required columns) is refused with the code `file_invalid`, and nothing from it is written. Scenario replays are the exception: they apply all or nothing.

## Alternatives Considered

### Alternative 1: Reject the whole file when one row is bad
- **Pros**: Simple. No partial state to explain.
- **Cons**: One bad row blocks every good row in the file. The operator has to fix and resend the whole file.
- **Why not**: RES-02 requires the valid rows to be kept ([doc/10](../../doc/10-resilience.md), section 5).

### Alternative 2: Skip bad rows silently
- **Pros**: No noise for the operator.
- **Cons**: Lost data is not visible anywhere.
- **Why not**: It breaks the no-silent-failure rule (CAP-08).

### Alternative 3: Repair or fill in bad values
- **Pros**: More rows are kept.
- **Cons**: A repaired value is an invented value. The citizen role is also forbidden to guess a location (`nrw/intelligence/roles/citizen.py`).
- **Why not**: Invented readings are not allowed in the system (NO-09).

## Consequences

### Positive
- A file with some bad rows still adds its good rows.
- Each rejection names a row number, a reason code and a field. Eight row codes and `file_invalid` are defined in `nrw/ingest/pipeline.py`.

### Negative
- The reject log never shows the value. To see what was wrong in a row, the operator must open the source file.
- The first failing check sets the only code. A row with two defects reports one of them.

### Risks
- A rejected row is not kept anywhere in the store, so the operator must fix and resend it. Mitigation: the reject list is on the ingest page and at the rejections API endpoint, and the row numbers match the source file.

**Revisit when**: operators need to see every defect in a row, or they need a holding area for rejected rows.

## Related

- [03 data and ingest](../../doc/03-data-and-ingest.md): the check order and the reason codes.
- [10 resilience](../../doc/10-resilience.md): section 5, invalid ingest (RES-02).
- [ADR-0011](0011-ground-truth-tag-dropped-at-ingest.md): another rule applied at ingest.
- [ADR-0015](0015-baseline-epochs-keep-audit-append-only.md): how rejections are kept across resets.
