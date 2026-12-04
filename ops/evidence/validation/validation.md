# Offline validation results

Policy `policy-0.1.0`, roles `roles-0.1.0`, commit `1df8b97`. Produced by `tools/validate_offline.py`; raw output in `validation.json`.

## 1. Tagged rows (Temporal role, evaluated at each row's `ts`)

Expected pattern detected on **8 of 8** tagged rows (8 of 8 against the doc/04 expectations).

| Source | DMA | ts | Tag | Expected (tag) | Expected (doc/04) | Detected | Match |
|---|---|---|---|---|---|---|---|
| starter | DMA-GUL-014 | 2025-12-01T00:00:00Z | physical_leak_onset | night_flow_uplift | night_flow_uplift | night_flow_uplift | yes |
| starter | DMA-DHN-003 | 2025-11-30T00:00:00Z | billing_batch_artifact | billing_artifact | billing_artifact | billing_artifact | yes |
| starter | DMA-MDP-007 | 2025-11-29T00:00:00Z | heat_demand_surge | demand_surge | demand_surge | demand_surge | yes |
| starter | DMA-MDP-007 | 2025-11-30T00:00:00Z | physical_leak_onset | night_flow_uplift | night_flow_uplift | night_flow_uplift | yes |
| starter | DMA-MDP-007 | 2025-12-01T00:00:00Z | physical_leak_onset | night_flow_uplift | night_flow_uplift | night_flow_uplift | yes |
| scenario_a | DMA-JTR-002 | 2025-12-02T00:00:00Z | billing_batch_artifact | billing_artifact | billing_artifact | billing_artifact | yes |
| scenario_d | DMA-MDP-007 | 2025-12-02T00:00:00Z | physical_leak_onset | night_flow_uplift | night_flow_uplift | night_flow_uplift | yes |
| scenario_d | DMA-MDP-007 | 2025-12-03T00:00:00Z | heat_demand_surge | demand_surge | demand_surge, night_flow_uplift | demand_surge, night_flow_uplift | yes |

Patterns on the other daily rows (untagged rows up to 3 days before a `physical_leak_onset` tag are counted apart):

| Rows | Count | night_flow_uplift | billing_artifact | demand_surge |
|---|---|---|---|---|
| generated | 224 | 0 | 0 | 0 |
| untagged_other | 8 | 0 | 0 | 0 |
| untagged_before_leak_onset | 4 | 0 | 0 | 0 |

## 2. Holdout (DAT-04)

Completed rows accepted: 2, rejected: 0. Store: in-memory only, row_origin=upload; never loaded into the running system. Data clock after injection: 2025-12-02T00:00:00Z.

| DMA | ts | Night flow | Metered / inflow (from) | RDM-06 | Tag | Expected | Detected | Match | Fused rank / conf |
|---|---|---|---|---|---|---|---|---|---|
| DMA-BRD-005 | 2025-12-02T00:00:00Z | 14.2 | 378.0 / 400.0 (2025-12-01) | yes | physical_leak_onset | night_flow_uplift | night_flow_uplift | yes | #3 / 0.694 |
| DMA-UTT-011 | 2025-12-02T00:00:00Z | 11.1 | 398.0 / 405.0 (2025-12-01) | yes | ok | nothing | nothing | yes | #7 / 0.694 |

## 3. Citizen role with the links and hints hidden

- Explicit `duplicate_of` links recovered: **4 of 5**
- `dma_id_hint` values recovered: **12 of 12** (needs review: 0, different DMA: 0)
- Duplicates per rule, links visible: {'explicit': 5, 'social_repost': 2}; hidden: {'social_repost': 6}
- Reports whose detected language differs from the supplied label: 3 of 15
- RPT-1010 (label `en`): detected `banglish`, expected `banglish` -> yes
- RPT-1020 (label `en`): detected `banglish`, expected `banglish` -> yes

## 4. Role ablation (each role's term removed from the priority score)

Every role changes the order in at least one state (AI-01): yes (temporal: yes, hydraulic: yes, citizen: yes, impact: yes). Removing a term always lowers scores; whether the order changes depends on the state.

**baseline** (as_of 2025-12-01T16:14:00Z): order DMA-GUL-014 > DMA-MDP-007 > DMA-JTR-002 > DMA-DHN-003 > DMA-MDP-019 > DMA-UTT-011 > DMA-BRD-005 > DMA-MOT-012; crew slots DMA-GUL-014, DMA-MDP-007.

| Role removed | Order changed | DMAs moved | Footrule | New top 2 | Top 2 changed | Max score drop |
|---|---|---|---|---|---|---|
| temporal | no | none | 0 | DMA-GUL-014, DMA-MDP-007 | no | 35.0 |
| hydraulic | yes | DMA-MDP-007 -1, DMA-GUL-014 +1 | 2 | DMA-MDP-007, DMA-GUL-014 | yes | 14.63 |
| citizen | yes | DMA-MDP-007 -1, DMA-GUL-014 +1 | 2 | DMA-MDP-007, DMA-GUL-014 | yes | 4.5 |
| impact | yes | DMA-DHN-003 -1, DMA-JTR-002 +1 | 2 | DMA-GUL-014, DMA-MDP-007 | no | 23.16 |

**baseline_b_c** (as_of 2025-12-01T18:00:00Z): order DMA-MDP-007 > DMA-GUL-014 > DMA-DHN-003 > DMA-JTR-002 > DMA-MDP-019 > DMA-UTT-011 > DMA-BRD-005 > DMA-MOT-012; crew slots DMA-MDP-007, DMA-GUL-014.

| Role removed | Order changed | DMAs moved | Footrule | New top 2 | Top 2 changed | Max score drop |
|---|---|---|---|---|---|---|
| temporal | yes | DMA-GUL-014 -1, DMA-MDP-007 +1 | 2 | DMA-GUL-014, DMA-MDP-007 | yes | 35.0 |
| hydraulic | no | none | 0 | DMA-MDP-007, DMA-GUL-014 | no | 14.63 |
| citizen | yes | DMA-JTR-002 -1, DMA-DHN-003 +1 | 2 | DMA-MDP-007, DMA-GUL-014 | no | 7.5 |
| impact | yes | DMA-GUL-014 -1, DMA-MDP-007 +1 | 2 | DMA-GUL-014, DMA-MDP-007 | yes | 23.16 |

