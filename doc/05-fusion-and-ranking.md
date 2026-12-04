# Fusion policy and ranking

> **Status:** Built (2026-12-04). The design below is implemented and tested. Results of the recorded run are in
> [`ops/evidence/`](../ops/evidence/) and are linked where a section asked for them; [15](15-requirements-traceability.md) maps every requirement to its tests and evidence.
> **Requirements source:** [`CLAUDE.md`](../CLAUDE.md). IDs in brackets, such as (AI-05), refer to it.

## What this document covers

This document describes the planned fusion policy layer and the ranking step. It explains how the outputs of the four intelligence roles become one priority order, how conflicting, late and missing data are handled, how `confidence` and `review_required` are produced, how a rank is frozen when a feed goes stale, how crew limits are shown, and what the fallback ranker does when the roles cannot be used. The roles themselves are described in [04-intelligence-roles.md](04-intelligence-roles.md). All numbers are initial policy parameters (`policy-0.1.0`); they are listed in one table in section 10.

Terms used below:

| Term | Meaning |
|---|---|
| DMA | District metering area. The data has 8 DMAs |
| `as_of` | The data clock: the latest event time in the stored data. See [02-architecture.md](02-architecture.md) |
| Evaluation time | The time a DMA is scored at: `as_of`, or its freeze time when it is degraded |
| Snapshot | The result of one recompute: one fusion record per DMA, in rank order |
| Fusion record | The single record per DMA that holds everything the policy decided (section 9) |
| Degraded | A DMA whose effective sensor status is `stale` or `offline`, or whose effective metric flags include `stale` |

## 1. Why fusion is a separate layer and where it lives

Each role looks at one kind of evidence and does not know about the other roles. The fusion policy is the only place where role outputs are combined, where disagreement between them is handled, and where one order is produced (AI-03, AI-04).

| Property | Design | Reason |
|---|---|---|
| Location | The `fusion` and `ranking` modules run inside the `api` service, not inside the `intelligence` (model) service. **Decision:** [ADR 0001](adr/0001-api-plus-stateless-intelligence-service.md) | The policy still produces an outcome when the roles are unavailable (RES-01) |
| Single outcome | Every recompute writes one ranking snapshot with one fusion record per DMA. The queue always has 8 items | All roles feed one fusion and ranking outcome (AI-03) |
| Pure function | The result depends only on the stored data, `as_of` and the policy file. It never depends on which earlier snapshots exist | The same data gives the same queue, whatever order the scenarios were replayed in (EVT-06) |
| No wall clock | Fusion, ranking and the fallback ranker never read the wall clock. The snapshot's `computed_at` is stamped from the wall clock and is never used in scoring. **Decision:** [ADR 0006](adr/0006-data-clock-as-of.md) | The data is dated 2025; a wall clock would make every record look stale |
| Independence | Code in `api` will never import the role code. A test enforces this (`test_import_rule_app_side_never_imports_roles`, passes) | The fallback ranker is truly independent of the model service (RES-01) |
| Fixed rules | Weights and rules are fixed and documented. No learned model. **Decision:** [ADR 0008](adr/0008-fixed-weights-transparent-impact-score.md) | Every ranking factor can be shown and explained (FN-03) |

```mermaid
flowchart LR
    M["Model service: Temporal, Hydraulic, Citizen, Impact"] -->|"role outputs"| F["Fusion policy"]
    S["Stored data: freshness, flags, work orders, crews"] --> F
    F --> R["Ranking: order, rank freeze, crew plan"]
    FB["Fallback ranker, when the roles cannot be used"] --> R
    R --> Q["Ranking snapshot: one fusion record per DMA"]
```

Fusion runs only during a recompute. The queue page and `GET /api/v1/queue` read the latest snapshot and never call the model service. The recompute triggers are listed in [02-architecture.md](02-architecture.md).

## 2. Priority score, order and visible factors

### 2.1 Score

```text
priority_score = 100 x (0.35 x Temporal + 0.20 x Hydraulic + 0.15 x Citizen + 0.30 x Impact)
```

Each role score is between 0 and 1, so `priority_score` is between 0 and 100. All four roles affect rank (AI-01).

| Role | Weight | Most points it can add | Sub-factors shown on the queue row |
|---|---|---|---|
| Temporal | 0.35 | 35 | Night-flow % vs baseline, apparent-loss change |
| Hydraulic | 0.20 | 20 | Pressure severity, work-order age |
| Citizen | 0.15 | 15 | Distinct vs raw reports, channels |
| Impact | 0.30 | 30 | Critical site and distance, population, NRW band, SLA hours and `priority_hint` |

The Citizen weight is the smallest on purpose. Reports alone can add at most 15 points, so a flood of reports moves the score little (SCN-B5, CAP-03).

### 2.2 Three separate answers

**Decision** (policy design, no separate ADR): confidence does not scale the score. The record gives three separate answers:

| Field | Question it answers |
|---|---|
| `rank` and `priority_score` | Where should staff look first? |
| `confidence` | How sure is the system about this item? |
| `review_required` | Must a human confirm before anything is assigned? |

### 2.3 Order

1. `priority_score`, highest first.
2. Tie: higher Impact score. This step is skipped when Impact is unavailable or the ranker is `fallback`.
3. Tie: lower `sla_hours_remaining` of the DMA's most urgent work order that is not closed. A DMA with no such work order sorts after those that have one.
4. Tie: `dma_id`.

The tie-breaks are deterministic, so the same data always gives the same order.

### 2.4 Visible ranking factors (FN-03)

Each queue row will show the four weighted terms as a stacked bar, with the sub-factors of the table above. The values come from `factors[]` in the fusion record (`name`, `value`, `weight`, `contribution`). The screen design is in [07-operator-ui.md](07-operator-ui.md).

SLA and critical sites enter the rank through the Impact role. Crew limits are applied in the crew plan after the order is fixed (section 7). Together these cover "SLA, critical sites and crew limits" (CAP-04).

## 3. Policy rules

### 3.1 The rules

Each rule that fires is written to `policy_trace` together with the stored values it used. The evidence card shows this trace, so the policy can be shown live on conflicting or multi-role signals (AI-07).

| Rule | When | Effect | IDs |
|---|---|---|---|
| `role_unavailable` | A role returned `unavailable` | Its term counts as 0. The other weights are not rescaled, so a missing role can never raise a score. The role is added to `gaps`. `review_required` | RES-05 |
| `degraded_feed` | The DMA's effective sensor status is `stale` or `offline`, or its effective metric flags include `stale` | `degraded = true` for that DMA only. Rank freeze (section 6). Confidence cap 0.60 (`stale`) or 0.40 (`offline`). `review_required`. Caveat text with the timestamps. The last known readings and their observation times are kept and shown | RES-06, SCN-C5, AMB-07, NO-04, Q-04 |
| `missing_or_late_data` | Any of: a role is unavailable; the DMA has no pressure sensor; the evaluated row's flags include `estimated` or `interpolated`; `inflow_kl` is missing on the evaluated row; the DMA's newest daily row is more than one day older than `as_of`, or the `last_live_at` of its newest sensor status is more than one day older than `as_of` (a status with no `last_live_at`, such as a baseline row derived from `pressure_events.csv`, is not tested for lateness) | Confidence cap 0.70, which is below the high band. The reason is added to `caveats[]`. This rule does not set `review_required` by itself | NO-04, FN-04, CAP-10, CAP-17 |
| `billing_artifact` | Temporal reports `billing_artifact` on the evaluated day | Evidence derived from metered consumption is excluded. Temporal confidence x 0.5. The alternative "billing-cycle data artifact" is marked supported. Next step `dma_review` unless `night_flow_uplift` is also present. Open work orders and impact still count. `review_required` | SCN-A2, SCN-A3, Q-07, RDM-07, CAP-14 |
| `report_vs_scada_conflict` | A report spike while the metrics stay flat. Report spike: at least 5 raw supply-complaint reports located to the DMA in the 6 h window, counted before dedup, or a `report_cluster`. All of these must also hold: Temporal score below 0.2; the DMA is not degraded; its metrics are flat; no pressure event is ongoing or ended within 24 h | Added to `conflicts`. Next step `verify` (verification-first). Hydraulic confidence x 0.5. Fused confidence capped at 0.55. `review_required` | AI-05, SCN-B3, SCN-B4, SCN-B5, CAP-03 |
| `demand_surge` | Temporal reports `demand_surge` | Without `night_flow_uplift`: not a suspected loss by itself; the alternative "demand surge (heat)" is marked supported. With `night_flow_uplift`: both causes are reported (multi-cause narrative) and the night-flow evidence stands | SCN-D2, RDM-08 |
| `agreement` | At least two of: Temporal `night_flow_uplift`, Hydraulic score at or above 0.5, Citizen `report_cluster`. And no other rule in this table fired for the DMA | `agreement = true`. Confidence +0.10 | CAP-05 |

"Effective" status and flags mean the value in force at `as_of`; the rule for that is in [03-data-and-ingest.md](03-data-and-ingest.md). "Flat metrics" is defined by the Temporal role in [04-intelligence-roles.md](04-intelligence-roles.md).

Together the rules cover signals that agree and signals that conflict (CAP-05), and they lower confidence or fall back safely when data is missing, late or conflicting (FN-04).

### 3.2 How the rules are evaluated for one DMA

The diagram shows the checks in table order. Two rules depend on the others: the conflict rule needs the DMA to be not degraded, and `agreement` fires only when no other rule fired for the DMA. A degraded DMA is scored at its freeze time (section 6); every other DMA is scored at `as_of`.

```mermaid
flowchart TD
    A["Role outputs for one DMA, scored at its evaluation time"] --> D1{"Any role unavailable?"}
    D1 -->|"yes"| E1["role_unavailable: term counts as 0, role added to gaps, review_required"]
    D1 -->|"no"| D2
    E1 --> D2{"Sensor stale or offline, or effective metric flags include stale?"}
    D2 -->|"yes"| E2["degraded_feed: degraded, rank freeze, cap 0.60 or 0.40, review_required"]
    D2 -->|"no"| D3
    E2 --> D3{"Any missing or late data condition?"}
    D3 -->|"yes"| E3["missing_or_late_data: cap 0.70, reason added to caveats"]
    D3 -->|"no"| D4
    E3 --> D4{"Temporal reports billing_artifact?"}
    D4 -->|"yes"| E4["billing_artifact: Temporal confidence x 0.5, alternative supported, review_required"]
    D4 -->|"no"| D5
    E4 --> D5{"Report spike, flat metrics, Temporal score below 0.2, not degraded, no recent pressure event?"}
    D5 -->|"yes"| E5["report_vs_scada_conflict: next step verify, Hydraulic confidence x 0.5, cap 0.55, review_required"]
    D5 -->|"no"| D6
    E5 --> D6{"Temporal reports demand_surge?"}
    D6 -->|"yes"| E6["demand_surge: alternative supported, both causes reported when night_flow_uplift is present"]
    D6 -->|"no"| D7
    E6 --> D7{"At least two signals agree and no rule above fired?"}
    D7 -->|"yes"| E7["agreement: confidence +0.10"]
    D7 -->|"no"| C1
    E7 --> C1["Confidence: weighted mean, rule adjustments, lowest cap, never above 0.90"]
    C1 --> C2["review_required and review_reasons"]
    C2 --> C3["next_step, alternatives, human_decisions, caveats"]
    C3 --> C4["Fusion record with policy_trace"]
```

Notes on the conflict rule:

- The spike test uses raw counts on purpose. The rule only lowers confidence and sets `verify`, so counting duplicates there cannot make the system more sure. The score still uses the deduplicated, channel-weighted count from the Citizen role (SCN-B5).
- If the metrics are stale and reports spike, the conflict rule does not fire, because flat metrics cannot be asserted. The item gets `review_required` through `degraded_feed`, and its next step follows section 5 from the retained evidence.

### 3.3 Per-DMA guard

Fusion, the crew plan and the fallback ranker will run inside a guard for each DMA, so one failing DMA cannot remove the others from the queue.

```mermaid
flowchart LR
    G1["Fusion for one DMA"] -->|"succeeds"| G2["Fusion record"]
    G1 -->|"raises an error"| G3["Fallback rules for that DMA"]
    G3 -->|"succeeds"| G4["Record scored by the fallback rules"]
    G3 -->|"raises an error"| G5["Error record"]
```

The error record is ranked last, has `review_required = true`, lists all four roles in `gaps` and carries the caveat "could not be assessed". The snapshot always has one record per DMA, and a `fusion.error` event is logged.

## 4. Confidence, bands, caps and review_required

### 4.1 How confidence is computed

| Step | What happens |
|---|---|
| 1 | Weighted mean of the four role confidences, using the weights of section 2. An unavailable role counts as 0 |
| 2 | Rule adjustments from section 3: `billing_artifact` multiplies Temporal confidence by 0.5; `report_vs_scada_conflict` multiplies Hydraulic confidence by 0.5; `agreement` adds 0.10 |
| 3 | The lowest applicable cap from the table below |
| 4 | The result never exceeds 0.90. The system never claims to be fully sure |

| Cap | Applies when |
|---|---|
| 0.30 | The fallback ranker is in use |
| 0.40 | `degraded_feed`, status `offline` |
| 0.55 | `report_vs_scada_conflict` |
| 0.60 | `degraded_feed`, status `stale` |
| 0.70 | `missing_or_late_data` |

| Band | Range |
|---|---|
| high | 0.75 and above |
| medium | 0.50 up to, but not including, 0.75 |
| low | below 0.50 |

### 4.2 Why stale or missing data can never show high confidence (NO-04)

Every cap is below 0.75, the lower edge of the high band. Each kind of stale or missing data triggers at least one cap:

| Condition | Rule that fires | Cap | Highest band possible |
|---|---|---|---|
| Sensor `stale`, or effective metric flags include `stale` | `degraded_feed` | 0.60 | medium |
| Sensor `offline` | `degraded_feed` | 0.40 | low |
| A role is unavailable | `role_unavailable` and `missing_or_late_data` | 0.70 | medium |
| The DMA has no pressure sensor | `missing_or_late_data` | 0.70 | medium |
| Evaluated row is `estimated` or `interpolated` | `missing_or_late_data` | 0.70 | medium |
| `inflow_kl` missing on the evaluated row | `missing_or_late_data` | 0.70 | medium |
| Newest daily row, or the `last_live_at` of the newest sensor status (when it has one), more than one day older than `as_of` | `missing_or_late_data` | 0.70 | medium |
| Model service unavailable | fallback ranker | 0.30 | low |

So the high band needs every role available, every feed live, a pressure sensor, and an evaluated row that is on time, has flags `ok` and has inflow present. In addition, an unavailable role contributes 0 to the weighted mean, so a missing role lowers confidence and can never raise it.

One consequence follows from the data: only three sensors exist (`SNS-GUL-14A`, `SNS-MDP-07B`, `SNS-DHN-03`), so the five DMAs with no pressure sensor cannot reach the high band. The evidence card says "no pressure telemetry" for them.

A planned test checks that no degraded, gapped or late item is in the high band, for every scenario and for each role disabled in turn. Result: `tests/test_fusion.py::test_no_high_band_with_gap_degraded_or_late` passes for every combination of the states baseline, B, C, B+C, A, D and E with no role or one of the four roles disabled (35 cases). Recorded run (2026-12-04): every degraded, gapped or fallback item was low or medium: Scenario C 0.60 (`DMA-GUL-014`, stale) and 0.40 (`DMA-MDP-007`, offline), Citizen role down at most 0.70, fallback ranker 0.30 on every item. On the baseline three DMAs reached the high band (`DMA-GUL-014` 0.90, `DMA-MDP-007` 0.799, `DMA-DHN-003` 0.797), and the five DMAs with no pressure sensor stayed at 0.692, medium ([baseline queue](../ops/evidence/scenarios/00-queue-baseline.txt), [C queue](../ops/evidence/scenarios/c-02-queue.txt), [role down](../ops/evidence/resilience/13-queue-role-down.txt), [fallback](../ops/evidence/resilience/04-queue-fallback.txt)).

### 4.3 review_required

`review_required` is true when any of these holds. The reasons are written to `review_reasons[]`.

- `confidence` is below 0.50
- the DMA is `degraded`
- there is any conflict
- there is any gap (a role is unavailable)
- the fallback ranker is in use
- `billing_artifact` is present

Both `confidence` and `review_required` are always emitted (AI-06, AMB-03).

### 4.4 Human review, no auto-dispatch (RES-03, NO-05)

- The system never assigns, dispatches or closes a case on its own (NO-05).
- An item with `review_required` is labelled "Needs human review" in the queue and on the evidence card.
- Assigning such an item requires a review note. The server checks this against the latest snapshot at the time of the request, and stores the note, the confidence and the review flag in the audit. The case rules are in [06-case-workflow.md](06-case-workflow.md).

## 5. Next step, alternatives, disagreements, human decisions

### 5.1 Next step (CAP-16)

`next_step` has exactly the three values CLAUDE.md names, or null. The table applies under the fusion ranker; the fallback ranker sets the next step as described in section 8.

| Evidence on the DMA | `next_step` |
|---|---|
| `billing_artifact` without `night_flow_uplift` | `dma_review` |
| `report_vs_scada_conflict`; or a report cluster, pressure event or long-open work order without `night_flow_uplift` | `verify` |
| `night_flow_uplift` | `acoustic_survey`, worded "Acoustic crew – verify before excavation" |
| None of the above | null |

- A degraded DMA keeps the next step its retained evidence supports and adds the staleness caveat.
- Null is shown as "No investigation recommended" under the fusion ranker and as "Not assessed – model service unavailable" under the fallback ranker.
- The platform never recommends excavation, valve operation or a billing action (NO-02, NO-03).
- All wording comes from templates filled from the fusion record. **Decision:** [ADR 0009](adr/0009-template-explanations-no-llm.md). System text uses "suspected loss", "needs verification" and "unusual pattern" (GRD-02).

**Open:** the first two rows can both hold on one DMA (a billing artifact together with a report cluster, pressure event or long-open work order, without `night_flow_uplift`). The order between them will be fixed in the policy file before the validation run.

### 5.2 Alternatives considered (EXP-03)

`alternatives[]` always lists the same five hypotheses. Each has a status (`supported`, `not_supported` or `cannot_assess`) and the evidence fields that were used.

1. Physical loss
2. Billing-cycle data artifact
3. Demand surge (heat)
4. Duplicated or viral reports
5. Sensor or data fault

Two statuses are set directly by policy rules: the `billing_artifact` rule marks "billing-cycle data artifact" as supported, and the `demand_surge` rule marks "demand surge (heat)" as supported. The list is how the card helps the coordinator answer "is this physical loss or a data artifact?" (CAP-14).

### 5.3 Where signals disagree (EXP-02)

`conflicts[]` names each conflict rule that fired. The per-role scores and confidences in `roles{}` are shown side by side on the evidence card, so an operator can see which role points which way.

### 5.4 What humans still decide (EXP-04)

`human_decisions[]` lists the decisions the platform leaves to people:

- whether to send a crew, and which item gets a scarce slot
- whether to excavate after verification
- whether the alert is a false positive
- who owns the case

## 6. Rank freeze

The CLAUDE.md reference card shows "rank frozen 14:32" but no rule defines it (AMB-07). **Decision:** [ADR 0014](adr/0014-rank-freeze-score-as-of-freeze-time.md). The freeze is the planned per-DMA degraded mode for stale data (RES-06).

| Aspect | Design |
|---|---|
| Scope | Per DMA only. Other DMAs are never frozen because of it |
| `frozen_at` | The earliest `last_live_at` of the DMA's stale or offline sensors. With no sensor time: the observation time of its last metric reading |
| Score while degraded | Computed, not looked up. The same scoring runs for that DMA with the evaluation time set to `frozen_at`, using only records observed up to then. A work order counts as not closed when it was not closed at that time: `opened_at` at or before it, and `closed_at` null or later than it |
| Why computed | The score is a function of the stored data. It is the same whichever order the scenarios were replayed in, and it contains nothing newer than the time shown (EVT-06) |
| Ranker | Computed with whichever ranker is in use (fusion or fallback) |
| Position | The other DMAs are scored at `as_of` and re-sorted around the frozen DMA. Its position can move; its score cannot |
| Display | "rank frozen" followed by the `frozen_at` time, in UTC and UTC+6 (CNV-03). The card lists the changes since the freeze that are not counted in the score (`changes_since_freeze[]`) |
| Confidence | Capped by `degraded_feed` (section 4); `review_required` is set |
| End of freeze | When a later status shows the feed live again and the effective flags no longer include `stale`. The DMA is scored at `as_of` again and its confidence is restored |

The end of the freeze is the "recover" step of the second end-to-end flow (AMB-09). It is driven by the generated `c-restore` file described in [09-scenarios-and-demo.md](09-scenarios-and-demo.md).

Scenario C on the baseline, read from `pressure_feed_status.json`:

| DMA | Sensor | `feed_status` | `frozen_at` (= `last_live_at`) | Overlay flags at 2025-12-01T18:00:00Z |
|---|---|---|---|---|
| `DMA-GUL-014` | `SNS-GUL-14A` | `stale` | 2025-12-01T14:32:00Z (208 minutes before the flag time) | `stale`, `estimated` |
| `DMA-MDP-007` | `SNS-MDP-07B` | `offline` | 2025-12-01T10:05:00Z (475 minutes before the flag time) | `stale` |
| `DMA-DHN-003` | `SNS-DHN-03` | `live` | not frozen | none in this file |

`DMA-DHN-003` is unaffected even though the file sets `global_ingest_status` to `degraded`: degradation is per DMA (SCN-C5).

Consequences to keep in mind:

- The starter reports for `DMA-GUL-014` (`RPT-1001` to `RPT-1003`, 16:05Z to 16:14Z) arrive after 14:32Z. They are listed as received after the freeze and are not in its frozen score.
- While `DMA-GUL-014` stays frozen, Scenario E's normalised metrics and work-order closure are recorded (the case does close in the audit) but do not move its score. Replay E on a baseline where the DMA is not frozen, or after `c-restore`.

## 7. Crew plan

The crew plan shows crew limits next to the rank (CAP-04, RDM-10). It is computed in one place, in `ranking`. The `assign` check in [06-case-workflow.md](06-case-workflow.md) calls the same function.

| Step | Rule |
|---|---|
| Crew type needed | Next step `verify` or `acoustic_survey` needs an `acoustic_survey` crew. `dma_review` needs no field crew |
| Free slot | A crew has a free slot when its status is `available`, its shift contains `as_of`, and it has fewer non-closed cases assigned to it through the platform than `max_jobs_per_shift` |
| Allocation | After the order is fixed, slots are allocated down the list |
| Identity | Crews are identified by `crew_id`, never by role, because `CREW-N1` and `CREW-N2` share `crew_lead_night` |
| Display, inside capacity | Crew and slot, for example "CREW-N1, slot 1 of 2 – coordinator decides" |
| Display, outside capacity | "no crew this shift" with the reason. The queue draws the capacity line |

Crews on the baseline, from `samples/crews.csv` (shift times are UTC):

| `crew_id` | `crew_type` | `status` | Shift | `max_jobs_per_shift` | Has a free slot on the baseline |
|---|---|---|---|---|---|
| `CREW-N1` | `acoustic_survey` | `available` | 2025-12-01T16:00:00Z to 2025-12-02T02:00:00Z | 2 | Yes |
| `CREW-N2` | `excavation_repair` | `busy` | 2025-12-01T16:00:00Z to 2025-12-02T02:00:00Z | 1 | No: busy |
| `CREW-D1` | `acoustic_survey` | `off_shift` | 2025-12-01T02:00:00Z to 2025-12-01T12:00:00Z | 2 | No: off shift |
| `CREW-D2` | `pressure_survey` | `off_shift` | 2025-12-01T02:00:00Z to 2025-12-01T12:00:00Z | 2 | No: off shift |
| `CREW-D3` | `meter_audit` | `off_shift` | 2025-12-01T02:00:00Z to 2025-12-01T12:00:00Z | 3 | No: off shift |

The baseline `as_of` is 2025-12-01T16:14:00Z, which is inside the night shift. So on the baseline only `CREW-N1` qualifies, with 2 slots (RDM-10).

**Decision** (policy design, no separate ADR): the crew plan is advice next to the rank. It does not reorder the queue and it never creates an assignment (NO-05). Which item gets a scarce slot stays a human decision (EXP-04).

The crew data covers one night. After Scenario D moves `as_of` to 2025-12-03T00:00:00Z no crew is on shift, and the queue says "no crew data for this shift".

**Open:** starter work orders do not consume crew slots; only assignments made in the platform do.

## 8. Fallback ranker and the model-service probe

### 8.1 When the fallback ranker is used (RES-01)

The fallback ranker is used when the roles cannot be used: any failure of the scoring call, or all four roles unavailable. The scoring call is wrapped in a catch-all, so nothing can abort a recompute. The snapshot records the cause in `ranker_reason`, and the banner and `/health` show it.

| `ranker_reason` | Meaning |
|---|---|
| `transport_error` | Connection refused or name not resolved |
| `timeout` | No answer within the client timeout |
| `http_error` | The model service answered with an HTTP error |
| `invalid_response` | The answer could not be used |
| `all_roles_unavailable` | The call worked but every role returned `unavailable` |
| `unexpected_error` | Any other exception |

### 8.2 Fallback rules

Rules only, from stored data, with no role code. Points out of 100:

| Rule | Points |
|---|---|
| Night flow at least +10 % vs the median of the prior 28 daily rows whose flags are `ok` | 30, and 10 more at +20 % or above |
| Work order not closed with `priority_hint` high / medium | 15 / 8 |
| `sla_hours_remaining` at or below 48 | 10 |
| Work order open 7 days or more | 10 |
| Hospital or clinic in the DMA / school | 15 / 10 |
| At least 3 reports in the last 6 h after removing explicit `duplicate_of` (located by `dma_id_hint` or exact alias only) | 10 |

Every item ranked by the fallback has:

- `ranker = fallback` and all four roles in `gaps`
- confidence capped at 0.30 and `review_required = true` (the manual review flag of RES-01)
- next step `verify` when a signal rule scored (night flow, work order, SLA, reports); otherwise null, shown as "Not assessed – model service unavailable"
- ties broken by lower `sla_hours_remaining`, then `dma_id`

Freshness, the `degraded_feed` rule, the rank freeze and the crew plan still apply. The banner reads: "Model service unavailable – fallback ranking – every item needs human review".

`sla_hours_remaining` is used as supplied at ingest, here and in the tie-break of section 2. It is not counted down as `as_of` moves (**Open**; see [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md)).

### 8.3 Model-service probe

CLAUDE.md does not name a probe; RES-01 needs one so that the queue can switch to the fallback ranking and back without an operator command. It is listed with the other added mechanisms in [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md).

| Aspect | Design |
|---|---|
| What is probed | The model service's `/health`, every 5 s |
| Probe result | The service status plus the set of available roles. It starts as `unknown` |
| Change rule | A change needs two consecutive equal results |
| Recompute trigger | When the result changes (the first result always counts, and a changed `DISABLED_ROLES` counts). Also once when the probe says `up` with at least one role available while the current snapshot is `fallback`. If that recompute falls back again, the next automatic attempt waits for the next change in the probe result; `POST /api/v1/ranking/refresh` can always retry |
| Visibility | Both changes are logged and counted in a metric |

`DISABLED_ROLES` is a setting on the model service that makes one role unavailable for a demonstration or a test of RES-05. The live demonstration of RES-01 is described in [10-resilience.md](10-resilience.md).

## 9. The fusion record

There is one fusion record per DMA per snapshot. The queue, the evidence card, the alert and the audit reference all render from it.

### 9.1 Fields by purpose

| Purpose | Fields |
|---|---|
| Identity and versions | `snapshot_id`, `dma_id`, `as_of`, `computed_at`, `policy_version`, `model_version` |
| Which ranker | `ranker` (`fusion` or `fallback`), `ranker_reason` |
| Rank and factors | `rank`, `priority_score`, `factors[]` {`name`, `value`, `weight`, `contribution`} |
| Role outputs | `roles` {`temporal`, `hydraulic`, `citizen`, `impact`}, each with `status`, `score`, `confidence`, `patterns[]`, `assumptions[]` |
| Patterns | `patterns[]` {`type`, `role`, `evidence`} |
| Policy outcome | `conflicts[]`, `gaps[]`, `policy_trace[]` |
| Confidence and review | `confidence`, `confidence_band`, `review_required`, `review_reasons[]` |
| Freshness and freeze | `degraded`, `freshness` {`metrics` {`status`, `last_observation_ts`, `flags`, `flags_effective_at`}, `pressure` {`sensor_id`, `status`, `last_live_at`}}, `frozen` {`is_frozen`, `frozen_at`, `changes_since_freeze[]`} |
| Guidance | `next_step`, `alternatives[]` {`hypothesis`, `status`, `evidence_fields`}, `human_decisions[]`, `caveats[]` |
| Impact | `impact` {`nrw_band_kl_day`, `critical_sites[]` {`site_id`, `site_type`, `distance_m`}, `population_est`} |
| Crew plan | `crew` {`required_crew_type`, `feasible`, `crew_id`, `slot`, `reason`} |

Versions (DLV-12): `policy_version` identifies the fusion policy file (initial `policy-0.1.0`). `model_version` identifies the role code and its parameters (initial `roles-0.1.0`). Both will appear in `GET /api/v1/version`, in every fusion record, in `fusion.decision` log events and in every audit event. See [08-api.md](08-api.md).

### 9.2 JSON skeleton

The example uses `DMA-GUL-014`. IDs, site types and the population are real Data_Pack facts. Every computed value is a placeholder in angle brackets.

```json
{
  "snapshot_id": "<snapshot id>",
  "dma_id": "DMA-GUL-014",
  "as_of": "<data clock, UTC>",
  "computed_at": "<wall-clock time of the recompute, UTC>",
  "policy_version": "policy-0.1.0",
  "model_version": "roles-0.1.0",
  "ranker": "<fusion|fallback>",
  "ranker_reason": "<null, or the reason when the ranker is fallback>",
  "rank": "<1-8>",
  "priority_score": "<0-100>",
  "roles": {
    "temporal":  { "status": "<ok|unavailable>", "score": "<0-1>", "confidence": "<0-0.9>", "patterns": ["<pattern>"], "assumptions": ["<default used>"] },
    "hydraulic": { "status": "<ok|unavailable>", "score": "<0-1>", "confidence": "<0-0.9>", "patterns": ["<pattern>"], "assumptions": ["<default used>"] },
    "citizen":   { "status": "<ok|unavailable>", "score": "<0-1>", "confidence": "<0-0.9>", "patterns": ["<pattern>"], "assumptions": ["<default used>"] },
    "impact":    { "status": "<ok|unavailable>", "score": "<0-1>", "confidence": "<0-0.9>", "patterns": ["<pattern>"], "assumptions": ["<default used>"] }
  },
  "factors": [
    { "name": "<factor name>", "value": "<0-1>", "weight": "<weight>", "contribution": "<points>" }
  ],
  "patterns": [
    { "type": "<one of the six pattern types>", "role": "<role>", "evidence": { "<stored field>": "<stored value>" } }
  ],
  "conflicts": ["<conflict rule that fired>"],
  "gaps": ["<unavailable role>"],
  "policy_trace": ["<one entry per fired rule, with the stored values it used>"],
  "confidence": "<0-0.90>",
  "confidence_band": "<low|medium|high>",
  "review_required": "<true|false>",
  "review_reasons": ["<reason>"],
  "degraded": "<true|false>",
  "freshness": {
    "metrics": {
      "status": "<freshness status>",
      "last_observation_ts": "<ts of the newest daily row>",
      "flags": ["<effective flag>"],
      "flags_effective_at": "<time the effective flags apply from>"
    },
    "pressure": {
      "sensor_id": "SNS-GUL-14A",
      "status": "<live|stale|offline>",
      "last_live_at": "<timestamp or null>"
    }
  },
  "frozen": {
    "is_frozen": "<true|false>",
    "frozen_at": "<timestamp or null>",
    "changes_since_freeze": ["<change not counted in the score>"]
  },
  "next_step": "<verify|acoustic_survey|dma_review|null>",
  "alternatives": [
    { "hypothesis": "<one of the five hypotheses>", "status": "<supported|not_supported|cannot_assess>", "evidence_fields": ["<field>"] }
  ],
  "human_decisions": ["<decision left to a human>"],
  "caveats": ["<caveat text>"],
  "impact": {
    "nrw_band_kl_day": "<low and high estimate, or null>",
    "critical_sites": [
      { "site_id": "SITE-001", "site_type": "clinic", "distance_m": "<metres to the DMA centroid>" },
      { "site_id": "SITE-002", "site_type": "school", "distance_m": "<metres to the DMA centroid>" }
    ],
    "population_est": 42000
  },
  "crew": {
    "required_crew_type": "<acoustic_survey|null>",
    "feasible": "<true|false>",
    "crew_id": "<crew id or null>",
    "slot": "<slot or null>",
    "reason": "<reason when no crew is available>"
  }
}
```

### 9.3 What is stored and what is joined at read time

- Fusion records are kept for every snapshot and are never overwritten. Storage is described in [03-data-and-ingest.md](03-data-and-ingest.md).
- Case information and the latest analyst review are **not** in the fusion record. Analyst reviews never trigger a recompute, and a case change is committed before the snapshot that follows it (which may fail or be queued), so both are joined onto the queue row and the evidence card at read time, from the current cases and audit events.
- Every fusion decision, fusion error, freeze, release, fallback start and fallback end will be written as a log event (OPS-05), and the recompute, degraded-DMA and fallback-active metrics reflect them. No fallback, gap or degraded state is silent. See [11-deployment-observability-load-test.md](11-deployment-observability-load-test.md).
- An analyst review never changes a score and never triggers a recompute. **Open:** CLAUDE.md does not say whether a false-positive mark should lower the rank. The design is that it does not; the humans decide. See [06-case-workflow.md](06-case-workflow.md).

## 10. Initial policy parameters

All values below are the initial parameter set `policy-0.1.0`. They will live in one policy file, may be adjusted before the validation run, will then be fixed, and are to be checked (never tuned) with the offline harness described in [04-intelligence-roles.md](04-intelligence-roles.md). Any change made after seeing results is recorded. They are initial values, not validated values. The role parameters (the groups All roles, Temporal, Hydraulic, Citizen and Impact) are also covered by `model_version` (initial `roles-0.1.0`). The client timeout in the Scoring call group is a setting of `api`, not a role parameter. One aim when adjusting them before the validation run: `review_required` must not fire on every row, so that a live DMA whose roles agree can reach the high band.

| Group | Parameter | Initial value |
|---|---|---|
| All roles | Role score range | 0 to 1 |
| All roles | Role confidence range | 0 to 0.9 |
| All roles | Time budget per role | 0.5 s |
| Temporal | Baseline window | 28 daily rows before the evaluated day; rows whose flags are not `ok` are left out |
| Temporal | Minimum usable baseline rows | 7; below that: score 0, confidence at most 0.40, caveat "insufficient baseline" |
| Temporal | CUSUM window, slack | Last 7 daily rows; slack 3 % of the baseline median |
| Temporal | CUSUM alarm | Sum above 10 % of the median and the evaluated day at least +5 % above the median |
| Temporal | Apparent loss "has widened" | Above the baseline median loss by at least the larger of 20 kL and the baseline median loss |
| Temporal | `night_flow_uplift` | Deviation at least +10 %, or a CUSUM alarm |
| Temporal | `billing_artifact` | Row carries `billing_batch` and apparent loss is negative |
| Temporal | `demand_surge` | Metered consumption and inflow both up at least 5 % day over day; night flow changes at most 3 % |
| Temporal | Flat metrics | Night flow within plus or minus 5 % of the baseline median and apparent loss has not widened |
| Temporal | Score | min(1, uplift % / 30 %); +0.15 on a CUSUM alarm; +0.15 when apparent loss has widened; capped at 1 |
| Temporal | Confidence base | 0.9 x (1 - 0.2 x generated share of the baseline rows used) |
| Temporal | Confidence multipliers | x 0.6 `estimated` or `interpolated`; x 0.5 `stale`; x 0.7 `inflow_kl` missing; x 0.7 newest daily row more than one day older than the evaluation time |
| Hydraulic | Severity values | `low` 0.3, `medium` 0.6, `high` 0.9 |
| Hydraulic | Demand-surge multiplier on the pressure component | x 0.6 |
| Hydraulic | Recency | Ongoing (no `ts_end`, started within 24 h) 1.0; ended less than 24 h ago 0.7; ended, or open-ended and started, 24 to 72 h ago 0.4; older 0 |
| Hydraulic | Work-order age term | min(1, age in days / 14) |
| Hydraulic | Work-order type weights | `suspected_leak` 1.0; `pressure_survey` 0.7; `meter_audit` 0.3; `illegal_connection_review` (shown as "Connection review – needs verification") 0 |
| Hydraulic | Score | 0.6 x pressure component + 0.4 x work-order component |
| Hydraulic | `long_open_work_order` | Open 7 days or more |
| Hydraulic | Confidence from the feed | `live` 0.9; `stale` 0.5; `offline` 0.2; no sensor 0.4 |
| Citizen | Report input window | 24 h before the evaluation time |
| Citizen | Landmark similarity | Character n-gram similarity at least 0.8 |
| Citizen | Coordinate match | Within 1 km of exactly one DMA centroid |
| Citizen | Keyword matching | Up to two words between the words of a multi-word keyword; waterlogging negation within two words |
| Citizen | Dedup window | 60 minutes, chained |
| Citizen | Text similarity for dedup | Character n-gram (2 to 4) TF-IDF cosine at least 0.8 |
| Citizen | Cluster window and threshold | 6 h before the evaluation time; `report_cluster` at 3 or more distinct supply complaints |
| Citizen | Channel weights | `social` 0.5; `app`, `call_center`, `ward_booth` 1.0 |
| Citizen | Score | min(1, U / 5), U = channel-weighted number of distinct supply complaints in the window |
| Citizen | Confidence | 0.9 - 0.3 x social share, floor 0.2; 0.6 with no reports in the window |
| Impact | Site type weights | `hospital` 1.0; `clinic` 0.8; `school` 0.6; `other` 0.3 |
| Impact | Proximity to the DMA centroid | Up to 400 m 1.0; up to 1000 m 0.5; else 0.2 |
| Impact | `population` | `population_est` divided by the largest `population_est` in the master list |
| Impact | `loss_volume` | Midpoint of the NRW band divided by 25 % of the DMA's own baseline inflow, capped at 1; 0 with no band |
| Impact | `sla_urgency` | 0.6 x (1 - min(1, `sla_hours_remaining` / 168)) + 0.4 x priority |
| Impact | Priority values | `high` 1.0; `medium` 0.6; `low` 0.3 |
| Impact | Defaults | No open work order 0; missing `sla_hours_remaining`: SLA term 0.5; missing `priority_hint` 0.6 |
| Impact | Criteria weights | `critical_sites` 0.30; `population` 0.25; `loss_volume` 0.25; `sla_urgency` 0.20 |
| Impact | Confidence | 0.9; x 0.8 when the NRW band is unknown because Temporal is unavailable |
| Fusion score | Role weights | Temporal 0.35; Hydraulic 0.20; Citizen 0.15; Impact 0.30; result x 100 |
| Fusion rules | `degraded_feed` caps | 0.60 `stale`; 0.40 `offline` |
| Fusion rules | `missing_or_late_data` cap | 0.70 |
| Fusion rules | "Late" threshold | Newest daily row, or the `last_live_at` of the newest sensor status (when it has one), more than one day older than `as_of` |
| Fusion rules | `billing_artifact` | Temporal confidence x 0.5 |
| Fusion rules | Report spike | At least 5 raw supply-complaint reports in the 6 h window, or a `report_cluster` |
| Fusion rules | Conflict conditions | Temporal score below 0.2; no pressure event ongoing or ended within 24 h |
| Fusion rules | Conflict effects | Hydraulic confidence x 0.5; fused confidence cap 0.55 |
| Fusion rules | `agreement` | Hydraulic score threshold 0.5; at least two agreeing signals; confidence +0.10 |
| Confidence | Fallback cap | 0.30 |
| Confidence | Upper limit | 0.90 |
| Confidence | Bands | high at 0.75 and above; medium 0.50 up to 0.75; low below 0.50 |
| Confidence | Review threshold | `review_required` when confidence is below 0.50 |
| Fallback points | Night flow at least +10 % / at least +20 % vs the median of the prior 28 `ok` daily rows | 30 / 10 more |
| Fallback points | `priority_hint` high / medium on a work order that is not closed | 15 / 8 |
| Fallback points | `sla_hours_remaining` at or below 48 | 10 |
| Fallback points | Work order open 7 days or more | 10 |
| Fallback points | Hospital or clinic / school in the DMA | 15 / 10 |
| Fallback points | At least 3 reports in the last 6 h after removing explicit `duplicate_of` | 10 |
| Scoring call | Client timeout for the scoring call | 3 s |
| Probe | Interval | 5 s |
| Probe | Results needed for a change | 2 consecutive equal results |

## 11. How each scenario exercises the policy

The table describes the designed behaviour and states no rank, score or confidence value. The values recorded in the run of 2026-12-04 are listed after the planned checks below. Replay steps and the demo order are in [09-scenarios-and-demo.md](09-scenarios-and-demo.md).

| Scenario | DMA and input | Policy behaviour to be shown | IDs |
|---|---|---|---|
| A, billing spike | `DMA-JTR-002`: one daily row flagged `billing_batch`, with metered consumption above inflow | Temporal reports `billing_artifact`, so the `billing_artifact` rule fires. Metered-derived evidence is excluded and Temporal confidence is lowered. The alternative "billing-cycle data artifact" is marked supported. Next step `dma_review` unless `night_flow_uplift` is also present. The open work order `WO-9155` and the hospital `SITE-005` still count toward the rank. `review_required` is set | SCN-A2, SCN-A3, CAP-14 |
| B, report flood | `DMA-DHN-003`: a burst of reports and a flat point-in-time metrics check | The spike test sees the raw reports while the metrics are flat, so `report_vs_scada_conflict` fires for this DMA and for no other. Next step `verify`. Hydraulic confidence is lowered and the fused confidence is capped. `review_required` is set. The Citizen term uses the deduplicated, channel-weighted count and the smallest weight, so the flood does not inflate the score | AI-05, AI-07, SCN-B3, SCN-B4, SCN-B5 |
| C, stale pressure | `DMA-GUL-014` (sensor `stale`), `DMA-MDP-007` (sensor `offline`), flag overlays for both | `degraded_feed` fires for these two DMAs only. Each gets a rank freeze, a confidence cap below the high band, `review_required` and a caveat with the timestamps. Last known readings are kept. `DMA-DHN-003` is scored normally | SCN-C5, RES-06, NO-04, AMB-07 |
| B and C together | The two bundles on one baseline | B and C touch disjoint records. Because fusion, the freeze and the crew plan are functions of the stored data only, B then C gives the same queue as C then B | EVT-06 |
| D, combined stress | `DMA-MDP-007`: two further daily rows | On the later row Temporal is expected to report both `demand_surge` and `night_flow_uplift`. The `demand_surge` rule then reports both causes as a multi-cause narrative, and the night-flow evidence stands. After this replay no crew is on shift, so the crew plan says "no crew data for this shift" | SCN-D2, RDM-08 |
| E, case closure | `DMA-GUL-014`: `WO-8831` closed by file, one normalised daily row | The closed work order no longer counts in any work-order factor, and the normalised row must not raise `night_flow_uplift`. One recompute refreshes the ranking (SCN-E5). If the DMA is still frozen from Scenario C, its score does not move until the freeze ends (section 6) | AMB-07 |

Role outage and model-service outage use the same policy:

- One role down: `role_unavailable` fires, the remaining roles are fused, the gap is shown, confidence is capped and `review_required` is set (RES-05).
- Model service down: the fallback ranker takes over, every item needs human review, and the normal ranking returns when the probe sees the service again (RES-01).

Planned checks, taken from the validation approach in [04-intelligence-roles.md](04-intelligence-roles.md):

- B: `report_vs_scada_conflict` for `DMA-DHN-003` and for no other DMA, next step `verify`, confidence not above the conflict cap.
- C: `DMA-GUL-014` and `DMA-MDP-007` degraded and capped; `DMA-DHN-003` untouched.
- A: `billing_artifact`, while `WO-9155` and the hospital still count.
- D: both patterns. E: no `night_flow_uplift` on the normalised row.
- Replay order: rank, score, confidence, `review_required`, `degraded` and `frozen` per DMA are compared for B then C against C then B.
- No DMA with a gap, a degraded feed or missing data is in the high band.

Results. Tests in `tests/test_fusion.py` (`test_scenario_b_conflict_only_on_dhn`, `test_scenario_c_per_dma_degraded`, `test_b_then_c_equals_c_then_b`, `test_scenario_a_billing_artifact`, `test_scenario_d_multi_cause_and_no_crew_data`, `test_scenario_e_refresh`, `test_e_while_frozen_does_not_move_score`, `test_one_role_down_fuses_the_rest`, `test_fallback_when_scoring_fails`, `test_no_high_band_with_gap_degraded_or_late`) all pass. Values from the recorded run (2026-12-04, commit `1df8b97`, each scenario on a fresh baseline unless stated):

| Scenario | Recorded behaviour | Evidence |
|---|---|---|
| Baseline | `DMA-GUL-014` #1 (70.73, 0.90, agreement), `DMA-MDP-007` #2 (68.12, 0.799), both `acoustic_survey` and given the two `CREW-N1` slots | [queue](../ops/evidence/scenarios/00-queue-baseline.txt) |
| B | `report_vs_scada_conflict` on `DMA-DHN-003` and no other DMA. The trace records 9 supply reports in 6 h (3 distinct), night-flow deviation 0.0 %, metrics flat, Hydraulic confidence 0.9 reported and 0.45 used. Fused confidence 0.55 (the conflict cap), `review_required` ("reports conflict with flat metrics"), next step `verify`, no crew slot. The alternative "duplicated or viral reports" is supported and "physical loss" is not. The DMA moves from #4 (14.54) to #3 (22.04) | [record](../ops/evidence/scenarios/b-03-dhn-003-record.json), [queue](../ops/evidence/scenarios/b-02-queue.txt) |
| C | `degraded_feed` on `DMA-GUL-014` (stale, frozen 14:32Z, cap 0.60) and `DMA-MDP-007` (offline, frozen 10:05Z, cap 0.40), both `review_required` with the timestamps in the caveats. `DMA-GUL-014` is scored as of its freeze time, so the three reports that arrived after 14:32Z are listed under "changes since freeze" and not counted: 66.23 instead of 70.73, and it falls to #2 behind `DMA-MDP-007`. `DMA-DHN-003` keeps 0.797 with no `degraded_feed` entry | [GUL record](../ops/evidence/scenarios/c-03-gul-014-record.json), [MDP record](../ops/evidence/scenarios/c-04-mdp-007-record.json), [queue](../ops/evidence/scenarios/c-02-queue.txt) |
| B and C | B then C and C then B give equal rank, score, confidence, `review_required`, `degraded` and freeze for every DMA; replaying both again writes no snapshot | [comparison](../ops/evidence/scenarios/bc-08-order-comparison.json) |
| A | `billing_artifact` on `DMA-JTR-002` (metered 612.0, inflow 462.0, apparent loss -150.0, flag `billing_batch`). Temporal term 0, metered-derived evidence excluded, "billing-cycle data artifact" supported, confidence 0.567, `review_required`, next step `dma_review`. `WO-9155` and the hospital `SITE-005` (143 m) still count: score 19.36, as on the baseline, rank #3 | [record](../ops/evidence/scenarios/a-02-jtr-002-record.json), [queue](../ops/evidence/scenarios/a-03-queue.txt) |
| D | `DMA-MDP-007` on 2025-12-03 reports `demand_surge` and `night_flow_uplift` together; the `demand_surge` rule records the multi-cause narrative (metered +6.4 %, inflow +5.5 %, night flow +0.8 % day on day) and the Temporal term stays at its full 35.0 points. #1 at 0.803. The three items with a next step show "no crew data for this shift" and no DMA gets a crew slot | [record](../ops/evidence/scenarios/d-02-mdp-007-record.json), [queue](../ops/evidence/scenarios/d-03-queue.txt) |
| E | After the closure of `WO-8831`, the work-order component of `DMA-GUL-014` is 0 and the normalised 2025-12-02 row raises no `night_flow_uplift` (deviation 3.85 %). One recompute: the DMA goes from #1 (70.73) to #2 (24.05), next step `verify` for the ongoing pressure event. The "E while frozen" case is covered by the test only | [queue after E](../ops/evidence/flows/1-07-queue-after-e.txt) |
| One role down | With `DISABLED_ROLES=citizen` the other three roles are fused, every item shows the gap `citizen` and `review_required`, and no confidence is above 0.70. The B conflict needs the Citizen role, so `DMA-DHN-003` shows the gap and no conflict while the role is down | [queue](../ops/evidence/resilience/13-queue-role-down.txt) |
| Model service down | The fallback ranker serves every item at 0.30 with `review_required` and all four roles as gaps; the fusion ranking was back 10 s after the service was started again | [queue](../ops/evidence/resilience/04-queue-fallback.txt), [recovery](../ops/evidence/resilience/07-time-to-recovery.txt) |
