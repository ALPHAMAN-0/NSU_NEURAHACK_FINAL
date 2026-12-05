# C4 Level 4: Code, the fusion record

Level 4 is optional. This page shows only the core data shape: the fusion record. Every queue row, every evidence card,
the Bangla alert and the audit reference read from one fusion record per DMA. The other entities (cases, audit events,
work orders, DMA metrics) are described in the data note and in the ingest code, not here.

```mermaid
classDiagram
    class FusionRecord {
        +string snapshot_id
        +string dma_id
        +string as_of
        +string policy_version
        +string model_version
        +string ranker
        +int rank
        +float priority_score
        +float confidence
        +string confidence_band
        +bool review_required
        +bool degraded
        +string next_step
    }
    class Factor {
        +string name
        +float value
        +float weight
        +float contribution
    }
    class RoleSummary {
        +string status
        +float score
        +float confidence
    }
    class Freshness {
        +string status
        +string last_observation_ts
        +string flags_effective_at
    }
    class Frozen {
        +bool is_frozen
        +string frozen_at
    }
    class Impact {
        +int population_est
    }
    class CrewPlan {
        +bool feasible
        +string crew_id
        +int slot
    }
    FusionRecord "1" *-- "many" Factor : factors
    FusionRecord "1" *-- "4" RoleSummary : roles
    FusionRecord "1" *-- "1" Freshness : freshness
    FusionRecord "1" *-- "1" Frozen : frozen
    FusionRecord "1" *-- "1" Impact : impact
    FusionRecord "1" *-- "1" CrewPlan : crew
```

## Elements

| Element | Type | Source path | Responsibility |
|---------|------|-------------|----------------|
| FusionRecord | Pydantic model | `nrw/contracts/fusion_record.py` | One DMA's result in one snapshot, with the versions it was computed with |
| Factor | Pydantic model | `nrw/contracts/fusion_record.py` | One visible ranking factor: value, weight and contribution |
| RoleSummary | Pydantic model | `nrw/contracts/fusion_record.py` | One role's status, score and confidence. The roles are keyed by name |
| Freshness | Pydantic model | `nrw/contracts/fusion_record.py` | Metric and pressure feed freshness for the DMA |
| Frozen | Pydantic model | `nrw/contracts/fusion_record.py` | Whether the DMA's rank is frozen, and since when |
| Impact | Pydantic model | `nrw/contracts/fusion_record.py` | NRW band in kL/day, critical sites nearby, population estimate |
| CrewPlan | Pydantic model | `nrw/contracts/fusion_record.py` | Advisory crew slot for the DMA. It never assigns a crew |

The record also holds the patterns, the conflicts, the gaps, the policy trace (one entry for each rule that fired, with
the values it used), the alternatives, the human decisions and the caveats. See `nrw/contracts/fusion_record.py` for
the full list.

## Relationships

| From | To | Multiplicity | Meaning |
|------|----|--------------|---------|
| FusionRecord | Factor | 1 to many | The ranking factors shown on the queue |
| FusionRecord | RoleSummary | 1 to 4 | One per intelligence role; a role that is down has status `unavailable` |
| FusionRecord | Freshness | 1 to 1 | Freshness of the metrics and the pressure feed |
| FusionRecord | Frozen | 1 to 1 | Rank-freeze state |
| FusionRecord | Impact | 1 to 1 | Impact figures |

**Evidence:** `nrw/contracts/fusion_record.py`, `nrw/fusion/policy.py`, `nrw/fusion/ranking.py`
