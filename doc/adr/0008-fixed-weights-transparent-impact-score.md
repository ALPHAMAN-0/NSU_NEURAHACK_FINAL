# ADR-0008: Fixed, documented weights and a transparent impact score; no learned model

**Date**: 2026-12-04  
**Status**: proposed  
**Deciders**: Project team — proposed in the architecture design session, pending team confirmation

## Context

Requirement IDs in brackets refer to [`CLAUDE.md`](../../CLAUDE.md). This record describes a design; nothing in it is built or tested yet.

- The intelligence must be meaningful, not decorative (FN-07, NO-13).
- The ranked queue must show explicit ranking factors (FN-03).
- `ground_truth_tag` is for offline validation only and must not feed production ranking (NO-08).
- The policy version should be visible in the API (DLV-12).
- The data is small: 8 DMAs and only a handful of tagged rows. Read from the files: 5 tagged rows in `samples/dma_metrics.csv`, 1 in the Scenario A file, 2 in the Scenario D file and 2 in `samples/holdout_injection.csv`.

The question is how the roles and the fusion layer turn evidence into a score: with fixed rules and weights, or with a model trained on data.

## Decision

In this design, all weights, thresholds and caps live in one versioned policy file. The Impact role is a multi-criteria weighted score, and a crew-capacity constraint is applied as a crew plan in the ranking step that follows fusion. No model is trained.

The policy file carries a `policy_version` (initial value `policy-0.1.0`), which the API exposes (DLV-12). The numbers are initial policy parameters: they are tunable, they are fixed before the validation run, and they are not validated yet.

| Score | Initial weights |
|---|---|
| `priority_score` (0–100) | 0.35 Temporal, 0.20 Hydraulic, 0.15 Citizen, 0.30 Impact |
| Impact score | 0.30 `critical_sites`, 0.25 `population`, 0.25 `loss_volume`, 0.20 `sla_urgency` |

## Alternatives Considered

### Alternative 1: A LightGBM or scikit-learn ranker trained on labels
- **Pros**: CLAUDE.md lists LightGBM/sklearn among its example techniques for the Impact ranker.
- **Cons**: The only labels in the data are `ground_truth_tag` values, and these may not be used in production logic (NO-08).
- **Why not**: A model fitted to so few rows would be decoration (NO-13), and training it would need the tags.

### Alternative 2: Weights learned from the generated history
- **Pros**: The weights would not be set by hand.
- **Cons**: The generated history comes from the project's own generator.
- **Why not**: It is circular. The model would learn the generator.

### Alternative 3: Isolation forest or STL for the Temporal role
- **Pros**: CLAUDE.md lists both among its CPU-friendly example techniques for this role.
- **Cons**: Harder to explain to an operator than a median and a cumulative sum.
- **Why not**: Not needed with a stable 28-day baseline. A per-DMA median and a CUSUM (a running sum of deviations from the baseline) are easier to explain.

## Consequences

### Positive
- Every factor on the queue can be inspected (FN-03).
- The offline validation harness can check the policy without touching production (NO-08).
- The techniques are still meaningful (FN-07): statistics (per-DMA baseline, CUSUM), NLP (script detection, character n-gram TF-IDF deduplication, landmark matching) and constrained optimisation (the crew plan).

### Negative
- The weights are judgment. They need tuning before the rehearsal.

### Risks
- The initial values are not validated yet. Mitigation: they are fixed before the validation run, the offline harness is planned to check them, and any change made after seeing results is recorded.
- **Open:** whether the team accepts hand-set weights.

## Related

- [04-intelligence-roles.md](../04-intelligence-roles.md): the four roles, their formulas and the validation approach.
- [05-fusion-and-ranking.md](../05-fusion-and-ranking.md): the priority score, the policy rules and the crew plan.
- [08-api.md](../08-api.md): where `policy_version` is exposed.
- [ADR-0011](0011-ground-truth-tag-dropped-at-ingest.md): why the tags are not available to the running system.
