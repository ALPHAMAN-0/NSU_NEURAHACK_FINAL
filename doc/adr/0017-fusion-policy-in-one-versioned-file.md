# ADR-0017: Role, fusion and fallback parameters in one versioned policy file

**Date**: 2026-12-04  
**Status**: proposed  
**Deciders**: Project team — proposed in the architecture design session, pending team confirmation  
**Backfilled**: yes, reconstructed from the code on 2026-12-05. The original decision date is unknown; the date above is the date of the earliest evidence (the design documents in `doc/` are dated 2026-12-04).

## Context

The four roles, the fusion layer and the fallback ranker use dozens of weights, thresholds, caps and point values. The design marks them as initial values that are checked with an offline harness and never tuned by eye after a result is seen ([doc/05](../../doc/05-fusion-and-ranking.md), section 10). Every ranking must carry the versions that produced it (DLV-12). Two services use the numbers: `intelligence` runs the roles, and `api` runs fusion and the fallback ranker.

## Decision

All weights, thresholds, caps and points live in `config/policy-0.1.0.yaml`. Both services load that file at start through `nrw/common/policy.py`, and its path comes from the environment variable `POLICY_PATH`. The file sets `policy_version` and `model_version`. Those two versions appear in the version endpoint, in every fusion record and in every audit event.

## Alternatives Considered

### Alternative 1: Python constants in each module
- **Pros**: Type checks and editor support. No file parsing.
- **Cons**: A tuning change is mixed with code changes. The two services would each need a copy of the numbers, or one would import the other's code.
- **Why not**: The versions would have to be set in code too. A separate file is easier to diff and to cite in a validation run (inferred).

### Alternative 2: Parameters in the database, editable in the UI
- **Pros**: Changes without a restart.
- **Cons**: A change is not in version control. It is harder to show which numbers produced a ranking. The audit trail would have to record parameter changes.
- **Why not**: The design never changes a parameter after seeing results, and a file keeps that visible (inferred from doc/05, section 10).

### Alternative 3: Weights learned from the data
- **Pros**: Could fit the data better.
- **Cons**: Not transparent to the operator. The data is small and synthetic.
- **Why not**: The design rejects a learned model ([ADR-0008](0008-fixed-weights-transparent-impact-score.md)).

## Consequences

### Positive
- One file to review. Every value has a name and a comment.
- Every fusion record can cite the policy and model versions (NFR-10 in the [traceability matrix](../../docs/requirements/traceability-matrix.md)).

### Negative
- The loader caches the file (`lru_cache` in `nrw/common/policy.py`). A changed file needs a restart (inferred from the code).
- The loader checks only the top-level keys. A misspelt value key is found when it is first used.

### Risks
- The values are initial and not validated: the file header says "Initial values, not validated values". Mitigation: run the offline harness (`tools/validate_offline.py`) and bump `policy_version` for each change.
- A number changed without a new version makes old rankings hard to trace. Mitigation: a new version string for every change.

**Revisit when**: the policy must change while the service runs, or two policy versions must run side by side.

## Related

- [05 fusion and ranking](../../doc/05-fusion-and-ranking.md): section 10 lists the parameters.
- [04 intelligence roles](../../doc/04-intelligence-roles.md): the role parameters.
- [ADR-0008](0008-fixed-weights-transparent-impact-score.md): fixed, documented weights.
- [ADR-0018](0018-rules-only-fallback-ranker.md): the fallback values come from the same file.
