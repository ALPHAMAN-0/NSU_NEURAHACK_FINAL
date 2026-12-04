# Intelligence roles

> **Status:** Built (2026-12-04). The design below is implemented and tested. Results of the recorded run are in
> [`ops/evidence/`](../ops/evidence/) and are linked where a section asked for them; [15](15-requirements-traceability.md) maps every requirement to its tests and evidence.
> **Requirements source:** [`CLAUDE.md`](../CLAUDE.md). IDs in brackets, such as (AI-05), refer to it.

## What this document covers

This document describes the four planned intelligence roles: what each one does, what it reads, how it works, which risk patterns it raises, how it sets its score and confidence, and how it moves the rank. It also describes how the roles will be validated (AI-08, DLV-04). How the role outputs are combined is in [05-fusion-and-ranking.md](05-fusion-and-ranking.md). Where the roles run is in [02-architecture.md](02-architecture.md).

Terms used here:

| Term | Meaning |
|---|---|
| DMA | District metering area: a zone where inflow is balanced against consumption |
| NRW | Non-revenue water: water lost before it is billed |
| Apparent loss | `inflow_kl - metered_consumption_kl` for one day |
| Role | One module that turns stored data into a score, a confidence and named patterns for each DMA |
| Evaluation time | The time a DMA is scored at. Normally the data clock `as_of` (the latest event time in the stored data); for a DMA with a stale or offline feed it is the freeze time `frozen_at` |
| Pattern | A named unusual pattern with its evidence. It is a reason to look, not a statement about the cause |

All weights, thresholds and caps in this document are **initial policy parameters** (version `policy-0.1.0`). They are tunable. They were fixed in `config/policy-0.1.0.yaml` before the validation run and have not changed since (the file's only commit is `9565154`). The validation run (section 9) shows that they agree with the tags in the Data_Pack; they are not validated against field data.

## 1. Overview

The design has four roles, and every one of them affects the rank (AI-01, AMB-01). Together they watch DMA-level indicators and open work so that staff can see loss patterns as they emerge (CAP-01).

| Role | Module | Technique (CPU only) | Weight in the priority score |
|---|---|---|---|
| Temporal / NRW anomaly | `roles.temporal` | Statistics: per-DMA 28-day median baseline, % deviation, one-sided CUSUM, billing-artifact and demand-surge signatures, NRW band | 0.35 |
| Hydraulic / stress | `roles.hydraulic` | Rules with fixed weights: pressure events vs demand, work-order age, feed freshness | 0.20 |
| Citizen reports | `roles.citizen` | NLP: language and script detection, landmark to DMA matching, character n-gram TF-IDF dedup, clustering | 0.15 |
| Impact | `roles.impact` | Multi-criteria score: critical sites, population, loss volume, SLA urgency | 0.30 |

`priority_score` (0 to 100) = 100 × (0.35 × Temporal + 0.20 × Hydraulic + 0.15 × Citizen + 0.30 × Impact). All four roles feed this one fusion and ranking outcome (AI-03). The rules that combine them are in [05-fusion-and-ranking.md](05-fusion-and-ranking.md).

**Not a role: explanation templates.** The evidence card and the Bangla alert sample will be rendered by the `explain` module inside `api`, from stored fusion-record fields only. They never change a score, so they do not count toward the role total (AMB-01). They are deterministic templates bound to stored values, with no LLM (AI-09).

```mermaid
flowchart LR
    IN["Input from api: shared context and one bundle per DMA"]
    T["roles.temporal"]
    H["roles.hydraulic"]
    C["roles.citizen"]
    I["roles.impact"]
    F["Fusion policy and ranking (in api)"]
    Q["Ranked queue: one fusion record per DMA"]
    X["Explanation templates (in api, not a role)"]
    IN --> T
    IN --> H
    IN --> C
    IN --> I
    T -->|"NRW band"| I
    T --> F
    H --> F
    C --> F
    I --> F
    F --> Q
    Q --> X
```

Design choices behind this overview:

- **Decision:** the four roles live in one stateless `intelligence` service, separate from `api`. See [ADR 0001](adr/0001-api-plus-stateless-intelligence-service.md).
- **Decision:** fixed, documented weights and a transparent multi-criteria score. No learned model. See [ADR 0008](adr/0008-fixed-weights-transparent-impact-score.md).
- **Decision:** explanations are templates, not LLM text. See [ADR 0009](adr/0009-template-explanations-no-llm.md).

## 2. The role contract

Every role follows the same contract. This makes each role easy to identify in the architecture and in the demo (AI-02): one module with one entry point (planned path `nrw/intelligence/roles/<role>.py`), its own log component `intelligence.<role>`, its own status on `/health`, and its own panel on the evidence card.

### 2.1 Inputs

`api` calls the model service once per recompute with `POST /v1/score` (see [08-api.md](08-api.md)).

| Part of the request | Content |
|---|---|
| `shared` | DMA master (ids, centroids, `population_est`), the landmark gazetteer, all citizen reports in the 24 h window |
| `dmas[]`, one bundle per DMA | Its evaluation time, daily and intraday metric rows, effective flags, effective sensor status, pressure events, work orders that are not closed, critical sites |

Input rules:

- **Point in time.** A role uses only records observed up to the DMA's evaluation time. Nothing newer can enter a score.
- **No wall clock.** Roles never read the system clock. A test enforces this (`test_fusion.py::test_clock_guard_scoring_never_reads_wall_clock`). **Decision:** see [ADR 0006](adr/0006-data-clock-as-of.md) for the data clock and [ADR 0014](adr/0014-rank-freeze-score-as-of-freeze-time.md) for the freeze time.
- **No `ground_truth_tag`.** The role input type has no such field, because the tag is for offline validation only (NO-08). **Decision:** it is dropped at ingest and stored nowhere. See [ADR 0011](adr/0011-ground-truth-tag-dropped-at-ingest.md).

### 2.2 Output shape

Each role returns one object per DMA. Computed values are shown as placeholders. The keys inside `evidence` are illustrative.

```json
{
  "status": "ok",
  "score": "<0-1>",
  "confidence": "<0-0.9>",
  "patterns": [
    {
      "type": "night_flow_uplift",
      "evidence": {
        "row_ts": "2025-12-01T00:00:00Z",
        "night_flow_kl_h": 21.5,
        "deviation_vs_28d_baseline_pct": "<number>",
        "baseline_mix": "<n> generated days + <n> starter days"
      }
    }
  ],
  "assumptions": ["<every default used in place of a missing input>"]
}
```

| Field | Rule |
|---|---|
| `status` | `ok` or `unavailable` |
| `score` | 0 to 1 |
| `confidence` | 0 to 0.9. No role ever reports more than 0.9 |
| `patterns[]` | Each has a `type` (one of the six in section 7) and an `evidence` object made of stored values |
| `assumptions[]` | Every default used in place of a missing input. Shown on the evidence card |
| Role-specific fields | For example the NRW band (Temporal) or the criteria values (Impact) |

The Citizen role also returns `unresolved_reports[]` for the whole request (section 5).

### 2.3 Behaviour rules

| Rule | Design |
|---|---|
| Pure function | Output depends only on the input and the evaluation time. No stored state, no database access, no network calls |
| CPU only | Every technique runs on a CPU (EVT-02) |
| Error guard | Each role runs inside its own guard. An exception in one role does not stop the others |
| Time budget | 0.5 s per role, so the four together stay below the client timeout of 3 s |
| Unavailable | A role that raises, runs over its budget, or is listed in the `DISABLED_ROLES` setting is returned as `unavailable`. The other roles still run (RES-05) |

When a role is `unavailable`, fusion counts its term as 0 without rescaling the other weights, adds the role to `gaps` and sets `review_required`. A missing role can therefore never raise a score. Details are in [05-fusion-and-ranking.md](05-fusion-and-ranking.md) and [10-resilience.md](10-resilience.md).

## 3. Temporal / NRW anomaly role

**Purpose.** Detect a rise in night flow and apparent loss against the DMA's own history, and separate it from a billing artifact and from a demand surge.

**Inputs.** The DMA's daily metric rows up to the evaluation time (starter, generated and scenario rows), their flags and `row_origin`, and the latest intraday check if there is one. An intraday row is a point-in-time check: it is never added to the daily series (RDM-03).

**Baseline.**

- The 28 daily rows before the evaluated day. Rows whose own flags are not `ok` are left out of the statistics.
- The role takes the median of `night_flow_kl_h` and the median of apparent loss.
- Change is always measured against the DMA's own baseline, never against an absolute level (CNV-04).
- The starter data has only a few days, so most baseline rows come from the generated history (EXP-05). The generator and its limits are described in [12-data-note.md](12-data-note.md). **Decision:** generated rows carry `row_origin = generated`. See [ADR 0010](adr/0010-row-origin-label-for-generated-rows.md).
- Generated rows will keep night flow below `inflow_kl / 24`, as the Data_Pack convention requires (RDM-06).
- With fewer than 7 usable baseline rows the role returns score 0, confidence at most 0.40 and the caveat "insufficient baseline".

**Signals.**

| Signal | Definition |
|---|---|
| Night-flow deviation | % difference between the evaluated day and the baseline median |
| CUSUM alarm | CUSUM is a cumulative sum of deviations that detects a slow drift. One-sided, over the last 7 daily rows, reference = baseline median, slack = 3 % of the median. It alarms when the sum exceeds 10 % of the median **and** the evaluated day is at least +5 % above the median. A day back near the baseline clears it |
| Apparent loss has widened | Apparent loss exceeds the baseline median loss by at least the larger of 20 kL and the baseline median loss itself (RDM-05) |
| Flat metrics | The latest values (daily row or intraday check) have night flow within ±5 % of the baseline median and apparent loss has not widened |

The flat test is what will let fusion say "metrics stayed flat" when reports spike (AI-05); see [05-fusion-and-ranking.md](05-fusion-and-ranking.md).

**Patterns and evidence.**

| Pattern | Condition | Evidence |
|---|---|---|
| `night_flow_uplift` | Deviation ≥ +10 %, or a CUSUM alarm | % vs 28-day baseline, days rising, apparent-loss change, baseline mix |
| `billing_artifact` | The row carries `billing_batch` and apparent loss is negative (Q-07, RDM-07). This is a data artifact signature, not a suspected loss | The flag, metered consumption, inflow, apparent loss |
| `demand_surge` | Metered consumption and inflow both up ≥ 5 % day over day while night flow changes ≤ 3 % (RDM-08). Not a suspected loss by itself | The three day-over-day changes |

Evidence text always states the baseline mix from the rows actually used, for example "28-day baseline: 25 generated days + 3 starter days" for `DMA-GUL-014` on 2025-12-01, and names any excluded row.

**NRW band.** Produced only when `night_flow_uplift` is present. Two estimates in kL/day are made: the rise in apparent loss vs the baseline, and the rise in night flow × 24 h. The low end is the smaller, the high end is the larger, and neither goes below 0. It is always shown as a range and called an estimate.

**Score.** `min(1, uplift % / 30 %)`, plus 0.15 on a CUSUM alarm, plus 0.15 when apparent loss has also widened, capped at 1. `billing_artifact` and `demand_surge` add nothing. On a `billing_batch` row the apparent-loss term is dropped.

**Confidence.** Start from 0.9 × (1 − 0.2 × generated share of the baseline rows used), then multiply:

| Condition | Factor |
|---|---|
| The evaluated row's flags include `estimated` or `interpolated` | × 0.6 |
| The evaluated row's flags include `stale` | × 0.5 |
| `inflow_kl` is missing | × 0.7 |
| The newest daily row is more than one day older than the evaluation time | × 0.7 |

**Planned checks against Data_Pack rows.** The figures are read or calculated from the files. The outcome column is the planned acceptance check. The last column is the role output from the recorded run (2026-12-04) and the role test that checks it; all the tests pass.

| Check | Row | Figures from the file | Planned outcome | Result (recorded run, 2026-12-04) |
|---|---|---|---|---|
| Billing artifact, starter | `samples/dma_metrics.csv`, `DMA-DHN-003`, 2025-11-30, flag `billing_batch` | 391.5 − 520.8 = −129.3 kL | `billing_artifact` | `billing_artifact` at the row's `ts` ([validation](../ops/evidence/validation/validation.md)); the row is left out of the DMA's baseline (`excluded_rows` in the [B record](../ops/evidence/scenarios/b-03-dhn-003-record.json)). `test_billing_artifact_starter_dhn_2025_11_30` |
| Billing artifact, Scenario A | `scenario_a_billing_spike/dma_metrics_overlay.csv`, `DMA-JTR-002`, 2025-12-02, flag `billing_batch` | 462.0 − 612.0 = −150.0 kL | `billing_artifact` | `billing_artifact`, apparent loss −150.0 kL, Temporal score 0, confidence 0.7264 ([A record](../ops/evidence/scenarios/a-02-jtr-002-record.json)). Found from the signature, not the DMA id: `test_billing_artifact_scenario_a_detected_from_signature` |
| Demand surge, starter | `DMA-MDP-007`, 2025-11-29 vs 2025-11-28 | Metered 510.0 → 548.0 (+7.5 %), inflow 520.0 → 558.0 (+7.3 %), night flow 15.0 → 15.2 (+1.3 %) | Meets the `demand_surge` condition | `demand_surge` ([validation](../ops/evidence/validation/validation.md)). `test_demand_surge_starter_mdp_2025_11_29` |
| Demand surge, Scenario D | `DMA-MDP-007`, 2025-12-03 vs 2025-12-02 | Metered 562.0 → 598.0 (+6.4 %), inflow 725.0 → 765.0 (+5.5 %), night flow 24.1 → 24.3 (+0.8 %) | Meets the `demand_surge` condition | `demand_surge` (metered +6.4 %, inflow +5.5 %, night flow +0.8 %), together with `night_flow_uplift` (24.3 vs the 28-day median 15.15 kL/h, +60.4 %) ([D record](../ops/evidence/scenarios/d-02-mdp-007-record.json)). `test_demand_surge_scenario_d` |
| No demand surge, Scenario D | `DMA-MDP-007`, 2025-12-02 vs 2025-12-01 | Metered 555.0 → 562.0 (+1.3 %), inflow 715.0 → 725.0 (+1.4 %) | Does not meet it | No `demand_surge`; only `night_flow_uplift` on this row ([validation](../ops/evidence/validation/validation.md)) |
| Uplift | `DMA-GUL-014`, 2025-12-01, night flow 21.5 | Close to +18 % against the 18.2 anchor (its first starter row). Expected, to be confirmed when the generator runs | `night_flow_uplift` | `night_flow_uplift`: 21.5 vs the 28-day median 18.2 kL/h, +18.1 %; CUSUM alarm; 3 days rising; apparent loss up 36.9 kL; baseline of 25 generated and 3 starter days; Temporal score 0.9044 ([baseline queue](../ops/evidence/scenarios/00-queue-baseline.json)). `test_uplift_gul_014_on_2025_12_01` |
| No uplift after normalising, Scenario E | `scenario_e_case_closure/dma_metrics_normalize.csv`, `DMA-GUL-014`, 2025-12-02, night flow 18.9 | About +3.8 % against the 18.2 anchor. Expected, to be confirmed when the generator runs | Must not raise `night_flow_uplift` | No `night_flow_uplift`: +3.85 % against the median, no CUSUM alarm, Temporal score 0.1282 ([queue after E](../ops/evidence/flows/1-07-queue-after-e.json)). `test_no_uplift_after_normalising_scenario_e` |
| Intraday check, Scenario B | `scenario_b_report_flood/dma_metrics_overlay.csv`, `DMA-DHN-003`, 2025-12-01T18:00:00Z | Night flow 12.4, the same as the daily row for 2025-12-01. Apparent loss 391.5 − 382.0 = 9.5 kL, the same as the daily row (392.0 − 382.5) | Reported as "point-in-time check at <ts>"; not added to the daily series | `latest_intraday` labelled "point-in-time check at 2025-12-01T18:00:00Z" (night flow 12.4, apparent loss 9.5 kL); the daily evaluation stays on the 2025-12-01 row, deviation 0.0 % ([B record](../ops/evidence/scenarios/b-03-dhn-003-record.json)). `test_intraday_check_is_point_in_time_not_daily` |

## 4. Hydraulic / stress role

**Purpose.** Measure network stress from pressure events and from investigation work that has stayed open, and say how much the pressure feed can be trusted.

**Inputs.** Pressure events for the DMA, the effective sensor status, the day-over-day demand change from the metrics, and work orders that are not closed.

**Method.** Score = 0.6 × pressure component + 0.4 × work-order component. These are rules with fixed, documented weights ([ADR 0008](adr/0008-fixed-weights-transparent-impact-score.md)).

*Pressure component* = severity × recency × 0.6 if the event day shows a `demand_surge`. A pressure drop that demand explains is weaker evidence (pressure vs demand).

| Factor | Values |
|---|---|
| Severity (as supplied) | `low` 0.3, `medium` 0.6, `high` 0.9 |
| Recency: no `ts_end` and started within the last 24 h (counts as ongoing) | 1.0 |
| Recency: ended less than 24 h ago | 0.7 |
| Recency: ended 24 to 72 h ago, or no `ts_end` and started 24 to 72 h ago | 0.4 |
| Recency: older | 0 |

Absolute kPa values are not interpreted. The role uses the supplied `severity`, because the values are synthetic (CNV-04).

*Work-order component* = `min(1, age_days / 14)` × type weight, for each work order that is not `closed`. The strongest work order is used. Age is in whole days at the evaluation time.

| Work-order `type` | Weight |
|---|---|
| `suspected_leak` | 1.0 |
| `pressure_survey` | 0.7 |
| `meter_audit` | 0.3 |
| `illegal_connection_review` | 0 |

The last type adds nothing to any score and raises no pattern. It appears only on the case panel under its neutral label "Connection review – needs verification" (NO-15). Test: ingesting one changes no score and no pattern (`test_roles.py::test_illegal_connection_review_changes_no_score_or_pattern`, passes).

**Patterns and evidence.**

| Pattern | Condition | Evidence |
|---|---|---|
| `pressure_event` | A pressure event for the DMA | Event id, severity, kPa, start, ongoing or ended |
| `long_open_work_order` | A work order open ≥ 7 days | `wo_id`, age in days, type label, SLA hours |

**Confidence.** From the effective feed status: `live` 0.9, `stale` 0.5, `offline` 0.2. A DMA with no pressure sensor gets 0.4 with the note "no pressure telemetry".

**Data_Pack rows this role reads.** Facts from the files; the third column applies the rules above at the baseline data time 2025-12-01T16:14:00Z. The last column is the role output from the recorded run (2026-12-04, [baseline queue](../ops/evidence/scenarios/00-queue-baseline.json)); `test_roles.py::test_hydraulic_rule_branches_at_baseline` checks the same branches and passes.

| Row | Facts from the file | Rule branch at the baseline data time | Recorded output |
|---|---|---|---|
| `PE-4401`, `DMA-GUL-014` | `medium`, 142 kPa, started 2025-12-01T14:00:00Z, no `ts_end`, sensor `SNS-GUL-14A`, `live` | Counts as ongoing | Pressure component 0.6 (0.6 × 1.0); `pressure_event` shown as ongoing |
| `PE-4402`, `DMA-MDP-007` | `high`, 128 kPa, ended 2025-11-30T22:00:00Z, sensor `SNS-MDP-07B`, `live` | Ended less than 24 h ago | Pressure component 0.63 (0.9 × 0.7); `pressure_event` shown as ended |
| `PE-4403`, `DMA-DHN-003` | `low`, 155 kPa, ended 2025-11-30T10:00:00Z, sensor `SNS-DHN-03`, `live` | Ended 24 to 72 h ago | Pressure component 0.12 (0.3 × 0.4) |
| `WO-8831`, `DMA-GUL-014` | `suspected_leak`, `open`, opened 2025-11-18T08:00:00Z | 13 whole days: meets the 7-day condition | Work-order component 0.9286; `long_open_work_order` (13 days). `DMA-GUL-014` Hydraulic score 0.7314, confidence 0.9 (feed `live`) |
| `WO-9012`, `DMA-MDP-007` | `pressure_survey`, `assigned`, opened 2025-11-25T10:00:00Z | 6 whole days | Work-order component 0.3; no `long_open_work_order`. `DMA-MDP-007` Hydraulic score 0.498 |
| `WO-9100`, `DMA-DHN-003` | `meter_audit`, `open`, opened 2025-11-29T14:00:00Z | 2 whole days | Work-order component 0.0429. `DMA-DHN-003` Hydraulic score 0.0891 |
| `WO-9155`, `DMA-JTR-002` | `suspected_leak`, `open`, opened 2025-11-30T06:00:00Z | 1 whole day | Work-order component 0.0714. `DMA-JTR-002` Hydraulic score 0.0286, confidence 0.4 with "no pressure telemetry" ([A record](../ops/evidence/scenarios/a-02-jtr-002-record.json)) |

Only three sensors exist in the data. The other five DMAs have no pressure sensor, so they take the "no pressure telemetry" confidence.

## 5. Citizen reports role

**Purpose.** Read citizen reports in Bangla, English and Banglish (FN-10), decide which DMA each one is about, remove duplicates, and raise a report cluster without treating a viral post as the truth (CAP-03).

**Inputs.** Shared, not per DMA, because the role itself decides which DMA a report belongs to: all reports with `ts` in the 24 h before the evaluation time, the gazetteer, and the DMA master.

**Method, in order.**

| Step | Design | IDs |
|---|---|---|
| 1. Normalise text | Unicode NFC, lower-case Latin, Bangla digits to ASCII digits, hyphens and punctuation to spaces | |
| 2. Detect language | From the text itself: Unicode script plus a short Banglish word list. Output `detected_language`: `bn`, `en`, `banglish`, `mixed`. The supplied `language` label is kept but not trusted | Q-03 |
| 3. Locate the DMA | See the location rules below | Q-06, RDM-11 |
| 4. Classify the complaint | A small bilingual keyword list (Bangla, English, Banglish). Categories: `no_water`, `low_pressure`, `waterlogging`, `other`. Only `no_water` and `low_pressure` are supply complaints | |
| 5. Remove duplicates | See the dedup rules below | Q-02 |
| 6. Cluster | Count distinct supply complaints (one per duplicate group) per DMA in the 6 h before the evaluation time | |

*Location rules.* Every step whose input is present is evaluated:

1. A valid `dma_id_hint`.
2. The `landmark` field matched against the gazetteer `landmark` and `aliases` (pipe-separated): exact after normalisation, then character n-gram similarity ≥ 0.8. A character n-gram is a short run of characters.
3. An alias found in the text.
4. `lat` / `lon` within 1 km of exactly one DMA centroid.

A report is marked `needs_review` and counts toward **no** DMA when no step yields a DMA, when one step yields more than one, or when two steps yield different DMAs. The role never guesses (RDM-11). Unresolved reports are returned as `unresolved_reports[]` with their candidate DMAs and shown in the "Reports needing location review" panel on the queue page.

*Keyword rules.* Supply phrases are matched whole, including their own negation ("পানি নেই", "পানি আসে না", "no water", "pani nai"). A multi-word keyword matches as an ordered sequence with up to two words in between, so "চাপ কম" matches "চাপ একদম কম". Negation handling applies only to `waterlogging`: a waterlogging word followed within two words by "না" or "নয়" is dropped.

*Dedup rules.* Reports are joined into one group by any of:

| Rule | Joins reports when |
|---|---|
| (a) Explicit | `duplicate_of` is set |
| (b) Social repost | `social` channel only: same resolved DMA and same complaint category within 60 minutes. This catches reposts across Bangla, English and Banglish |
| (c) Text similarity | Same channel, same script, same DMA, within 60 minutes, and character n-gram (2 to 4) TF-IDF cosine ≥ 0.8. TF-IDF weights each n-gram by how rare it is across the reports |

Windows chain: a report within 60 minutes of any group member joins the group. Reports of the same complaint through different channels stay distinct, because they are independent sources. Rules (b) and (c) exist because `duplicate_of` is set on only some duplicates (Q-02).

**Pattern and evidence.** `report_cluster` when a DMA has ≥ 3 distinct supply complaints in the 6 h window. Evidence: raw count, distinct count, explicit and inferred duplicates, window, channel mix, social share (social reports ÷ raw reports), landmark, report IDs.

**Score.** `min(1, U / 5)`, where U is the channel-weighted number of distinct supply complaints in the window: `social` 0.5; `app`, `call_center`, `ward_booth` 1.0. A group takes the highest weight among its members. Many copies on one channel therefore move the score little (CAP-03).

**Confidence.** 0.9 − 0.3 × social share, floor 0.2. With no reports in the window: 0.6.

**Privacy.** Report text is shown to operators in the UI but is never written to logs or error messages.

**Planned checks against Data_Pack rows.** Facts from the files. The last column is the role output from the recorded run (2026-12-04) or, where the live data cannot exercise the check, the role test that does; all the tests pass.

| Check | Facts from the file | Planned outcome | Result |
|---|---|---|---|
| Scenario B burst, `citizen_reports_burst.csv` | 10 reports from 17:00Z to 17:18Z on 2025-12-01, all with landmark "Dhanmondi 27". Channels: `social` 8, `app` 1, `call_center` 1. 4 have `duplicate_of` → `RPT-B-0001`. 3 have no `dma_id_hint` (`RPT-B-0005`, `RPT-B-0007`, `RPT-B-0009`). 7 have no coordinates. Labels: `bn` 6, `en` 4 | Reports without a hint are located through the gazetteer; duplicates are grouped by rules (a), (b), (c) | All 10 located to `DMA-DHN-003`; the 3 without a hint through the landmark and an alias in the text. 9 supply complaints (`RPT-B-0009` "help dhanmondi water" is `other`) in 3 distinct groups: one social group of 7 (`RPT-B-0001`; 4 joined by rule (a), `RPT-B-0005` and `RPT-B-0006` by rule (b)), `RPT-B-0004` (`app`) and `RPT-B-0007` (`call_center`). Rule (c) joined none. `RPT-B-0003` (English) is in the same group as the Bangla `RPT-B-0001`. U = 2.5, score 0.5, social share 0.8, confidence 0.66, `report_cluster` raised ([B record](../ops/evidence/scenarios/b-03-dhn-003-record.json)). `test_scenario_b_burst_dedup_and_cluster` |
| Category, `RPT-B-0006` | Text "ধানমন্ডি ২৭ জলাবদ্ধতা না পানি নেই" | `no_water`, not `waterlogging` | `no_water` ([B record](../ops/evidence/scenarios/b-03-dhn-003-record.json)) |
| Category, `RPT-B-0004` | Text "চাপ একদম কম" | `low_pressure` | `low_pressure` ([B record](../ops/evidence/scenarios/b-03-dhn-003-record.json)) |
| Category, `RPT-1003` | Text "বেড়িবাধে পানি আসে না পুরো রাত" | `no_water` | `no_water` (`test_category_table`). At the baseline `DMA-GUL-014` has 3 raw supply complaints and 2 distinct ones, because `RPT-1003` joins `RPT-1001` by its explicit link ([baseline queue](../ops/evidence/scenarios/00-queue-baseline.json)) |
| Category test table | All 10 burst texts and the 5 starter texts | Each text has an expected category, written down with the keyword list before the run | `test_roles.py::test_category_table` holds the 12 distinct texts of the 15 reports (`RPT-B-0001`, `-0002`, `-0008` and `-0010` share one text) with their expected categories; every case passes |
| Vague location | The text "Mirpur" alone. The gazetteer has "Mirpur 10" (`DMA-MDP-007`) and "Mirpur 12" (`DMA-MDP-019`) but no alias "Mirpur" | `needs_review`; counts toward no DMA | `test_vague_location_mirpur_alone_needs_review`: the report is listed in `unresolved_reports` and counts toward neither Mirpur DMA. No Data_Pack report is vague: the recorded queues list no unresolved report |
| Wrong language label | `RPT-1010` "Mirpur 10 e shower e pani kom" and `RPT-1020` "Dhanmondi road e matro trickle", both labelled `en` | Detected as `banglish` | Both detected as `banglish` ([validation](../ops/evidence/validation/validation.md)); `test_banglish_detected_despite_en_label` |

`RPT-1010` (2025-11-30T09:00:00Z) and `RPT-1020` (2025-11-28T11:30:00Z) are older than the 24 h window at every `as_of`, so the offline harness exercises them, not the live queue.

## 6. Impact role

**Purpose.** Say how much it matters if the suspected loss in a DMA is real: who is nearby, how many people are served, how much water may be involved, and how urgent the open work is. This is where the nearby schools and clinics enter the rank (CAP-15).

**Inputs.** DMA master, critical sites, the Temporal role's NRW band, and work orders that are not closed.

**Method.** Four criteria, each 0 to 1, each computed from that DMA's own data so that one DMA cannot shift another's score.

| Criterion | Weight | Definition |
|---|---|---|
| `critical_sites` | 0.30 | The strongest site in the DMA = type weight (`hospital` 1.0, `clinic` 0.8, `school` 0.6, `other` 0.3) × proximity to the DMA centroid (≤ 400 m 1.0; ≤ 1000 m 0.5; else 0.2). No site → 0 |
| `population` | 0.25 | `population_est` ÷ the largest `population_est` in the master list (61000, `DMA-MDP-019`). Static |
| `loss_volume` | 0.25 | Midpoint of the NRW band ÷ 25 % of the DMA's own baseline inflow, capped at 1. No band → 0 |
| `sla_urgency` | 0.20 | For the most urgent work order that is not closed: 0.6 × (1 − `min(1, sla_hours_remaining / 168)`) + 0.4 × priority (`high` 1.0, `medium` 0.6, `low` 0.3) |

Impact score = 0.30 × `critical_sites` + 0.25 × `population` + 0.25 × `loss_volume` + 0.20 × `sla_urgency`.

Defaults, each listed in `assumptions[]` and documented in [12-data-note.md](12-data-note.md):

| Missing input | Default |
|---|---|
| No open work order for the DMA | `sla_urgency` = 0 |
| `sla_hours_remaining` missing | SLA term 0.5 |
| `priority_hint` missing | Priority 0.6 |

- `sla_hours_remaining` is used as supplied at ingest. It is not counted down as the data clock moves, and the card says "SLA as supplied". **Open:** whether it should count down.
- The crew-limit constraint is not applied in this role. It is applied in the ranking step that follows fusion (section 8 and [05-fusion-and-ranking.md](05-fusion-and-ranking.md)).

**Patterns and evidence.** The Impact role raises no pattern. Its evidence is the criteria values: the critical site with its type and distance, `population_est`, the NRW band, SLA hours and `priority_hint`. They appear as visible ranking factors on the queue row.

**Confidence.** 0.9; × 0.8 when the NRW band is unknown because the Temporal role is unavailable.

**Data_Pack rows this role reads.** Facts from the files. Role outputs are in the table after this one.

| Fact | Detail |
|---|---|
| Critical sites, 5 rows | `SITE-001` clinic and `SITE-002` school in `DMA-GUL-014`; `SITE-003` clinic in `DMA-DHN-003`; `SITE-004` school in `DMA-MDP-007`; `SITE-005` hospital in `DMA-JTR-002` |
| Distance to the DMA centroid | All five sites are within 250 m (roughly 130 m to 240 m by great-circle distance), so all fall in the ≤ 400 m band |
| DMAs with no critical site | `DMA-BRD-005`, `DMA-MDP-019`, `DMA-MOT-012`, `DMA-UTT-011` |
| Work orders, 4 rows | All four carry `sla_hours_remaining` (36, 72, 120, 48) and `priority_hint`. Four of the eight DMAs have no work order and take the default |

Recorded outputs at the baseline (2026-12-04, [baseline queue](../ops/evidence/scenarios/00-queue-baseline.json)). The measured distances are 147 m (`SITE-001`), 240 m (`SITE-002`), 129 m (`SITE-004`), 143 m (`SITE-005`) and 188 m (`SITE-003`), all in the ≤ 400 m band. The NRW band comes from the Temporal role. Confidence is 0.9 for every DMA, with the assumption "SLA as supplied" where a work order exists. `test_roles.py::test_impact_criteria_and_defaults` and `test_impact_band_unknown_when_temporal_disabled` pass.

| DMA | `critical_sites` | `population` | `loss_volume` (NRW band, kL/day) | `sla_urgency` | Impact score |
|---|---|---|---|---|---|
| `DMA-GUL-014` | 0.8 (clinic) | 0.6885 | 0.3146 (36.9 to 79.2) | 0.8714 | 0.6651 |
| `DMA-MDP-007` | 0.6 (school) | 0.9016 | 1.0 (149.8 to 200.4) | 0.5829 | 0.772 |
| `DMA-JTR-002` | 1.0 (hospital) | 0.7705 | 0 (no band) | 0.6686 | 0.6263 |
| `DMA-DHN-003` | 0.8 (clinic) | 0.5082 | 0 (no band) | 0.2914 | 0.4253 |
| `DMA-MDP-019` | 0 | 1.0 | 0 | 0 (no work order) | 0.25 |
| `DMA-UTT-011` | 0 | 0.623 | 0 | 0 (no work order) | 0.1557 |
| `DMA-BRD-005` | 0 | 0.4754 | 0 | 0 (no work order) | 0.1188 |
| `DMA-MOT-012` | 0 | 0.1967 | 0 | 0 (no work order) | 0.0492 |

## 7. The six pattern types

The design uses exactly the six pattern types that `CLAUDE.md` names, which is more than the two required (FN-02). Each pattern carries evidence made of stored values, and the role that raises it reports a confidence, so every flag comes with its evidence and a statement of uncertainty (CAP-02).

| Pattern type | Raised by | Condition in short | Section |
|---|---|---|---|
| `night_flow_uplift` | Temporal | Night flow ≥ +10 % vs the DMA's 28-day baseline, or a CUSUM alarm | 3 |
| `billing_artifact` | Temporal | `billing_batch` flag and negative apparent loss | 3 |
| `demand_surge` | Temporal | Metered consumption and inflow both up ≥ 5 %, night flow within 3 % | 3 |
| `pressure_event` | Hydraulic | A pressure event for the DMA, shown as ongoing or ended | 4 |
| `long_open_work_order` | Hydraulic | A work order open ≥ 7 days | 4 |
| `report_cluster` | Citizen | ≥ 3 distinct supply complaints in 6 h | 5 |

- The Impact role raises no pattern. It affects rank through its score.
- Several patterns can be present for one DMA at the same time.
- `billing_artifact` and `demand_surge` are explanations that point away from physical loss. They add nothing to the Temporal score.
- A pattern is shown as an unusual pattern that needs verification. No pattern is presented as a finding about cause.

## 8. Why this is meaningful and not decorative

The requirement is meaningful statistics, NLP or optimisation (FN-07), and the "not sufficient" list rules out several shortcuts (NO-13).

| Kind of technique | Where it is used |
|---|---|
| Statistics | Temporal: per-DMA median baseline, CUSUM drift detection, two signature tests that combine several fields, an NRW band from two estimates |
| NLP | Citizen: script and language detection, gazetteer matching, bilingual keyword classification with negation, character n-gram TF-IDF dedup |
| Multi-criteria scoring | Impact: four criteria with fixed weights, each from the DMA's own data |
| Optimisation under constraints | The crew plan in the ranking step (CAP-04): slots are given down the ranked list under hard constraints. The crew type must match the next step, the crew must be `available`, its shift must contain `as_of`, and it must have fewer non-closed cases assigned through the platform than `max_jobs_per_shift`. This is a simple allocation in priority order, not a solver. It is advice next to the rank and never creates an assignment |

How the design avoids each "not sufficient" item:

| Not sufficient (NO-13) | Design answer |
|---|---|
| A single global anomaly score | Four separate role scores, each with its own confidence and named patterns, all visible per DMA as ranking factors |
| Static colours, threshold colouring only | Every colour and badge will come from a fusion-record value. Patterns are measured against each DMA's own baseline and carry evidence |
| A chatbot unrelated to the queue | No chatbot. Explanations are templates rendered from the same fusion record as the queue |
| Decorative AI | Every role has a non-zero weight in `priority_score`, so removing any role changes scores. The validation harness will measure this (section 9) |

Every role moves rank (AI-01):

- Temporal, Hydraulic, Citizen and Impact enter `priority_score` with weights 0.35, 0.20, 0.15 and 0.30.
- Temporal also feeds Impact through the NRW band (`loss_volume`).
- The Citizen weight is the smallest on purpose: reports alone can add at most 15 points.
- Confidence does not scale the score. Rank says where to look first; confidence says how sure the system is.

## 9. Validation approach

This section gives the method and the results (AI-08, DLV-04). The thresholds were fixed in `config/policy-0.1.0.yaml` before the run; the file has not changed since commit `9565154`. **Results (recorded run, 2026-12-04, commit `1df8b97`):** [validation](../ops/evidence/validation/validation.md), raw output in [validation.json](../ops/evidence/validation/validation.json). `tests/test_validate_offline.py` runs the same harness and passes.

**Harness.** An offline tool, `tools/validate_offline.py`, runs as a one-off container with the Data_Pack mounted read-only. It reads `ground_truth_tag` directly from the Data_Pack CSV files. Nothing in the running system stores the tag (NO-08).

**Tagged rows.** Eight metric rows carry a tag: five in `samples/dma_metrics.csv`, one in Scenario A and two in Scenario D. Each is evaluated with the evaluation time set to that row's `ts`.

| `ground_truth_tag` | Expected pattern |
|---|---|
| `physical_leak_onset` | `night_flow_uplift` |
| `billing_batch_artifact` | `billing_artifact` |
| `heat_demand_surge` | `demand_surge` |
| Scenario D, 2025-12-03 row | Both `demand_surge` and `night_flow_uplift` |

Output: detected vs expected per tagged row, plus the count of patterns raised on generated rows and on untagged rows that are not next to a day tagged `physical_leak_onset`. Rows next to such a day are counted apart because a drift can start before the tag. For example, `DMA-GUL-014` is tagged on 2025-12-01, but its night flow already rises over the days before (18.2, 19.1, 19.8, then 21.5 kL/h from 2025-11-28 to 2025-12-01).

| What is validated | Method | Result |
|---|---|---|
| Temporal patterns | The tagged-row comparison above, and the checks in section 3 | Expected pattern on **8 of 8** tagged rows. No pattern on any of the 224 generated rows, the 8 other untagged rows, or the 4 untagged rows in the 3 days before a `physical_leak_onset` tag. The section 3 checks: see its last column |
| Holdout (DAT-04) | `samples/holdout_injection.csv` supplies only `dma_id`, `ts`, `night_flow_kl_h`. The test fills `metered_consumption_kl` and `inflow_kl` from the DMA's 2025-12-01 starter row, sets flags `ok`, and documents that. `DMA-BRD-005` (14.2 vs 8.5 kL/h) should raise `night_flow_uplift`. `DMA-UTT-011` (11.1 vs 11.2 kL/h) is the negative control. The holdout is never loaded into the running system | Both completed rows accepted into an in-memory store (`row_origin = upload`), never the running system. Fills used: `DMA-BRD-005` metered 378.0 / inflow 400.0, `DMA-UTT-011` 398.0 / 405.0, from their 2025-12-01 starter rows. `DMA-BRD-005`: `night_flow_uplift` raised, fused rank #3, confidence 0.694. `DMA-UTT-011`: nothing raised, rank #7. `test_holdout_leak_found_and_negative_control_clean` |
| Citizen dedup and location | Hide the explicit `duplicate_of` links and the `dma_id_hint` values, then count how many the role recovers, and how many duplicates each of rules (a), (b), (c) found | Links recovered: **4 of 5**. The 4 burst links to `RPT-B-0001` were recovered by rule (b). `RPT-1003` → `RPT-1001` was not: `RPT-1001` is a `low_pressure` complaint and `RPT-1003` a `no_water` one, so rule (b) does not join them, and rule (c) did not join them either. Duplicates per rule with the links visible: (a) 5, (b) 2, (c) 0; hidden: (b) 6, (c) 0. Hints recovered: **12 of 12** (0 to review, 0 to another DMA). `test_citizen_recovery_and_language` |
| Citizen language (Q-03) | `RPT-1010` and `RPT-1020` must be detected as `banglish` | Both detected as `banglish` (label `en`). The detected language differs from the supplied label on 3 of the 15 reports |
| Hydraulic and Impact | They have no ground truth in the Data_Pack. Their evidence is the ablation: the harness recomputes the order with each role's term removed and reports the change (AI-01) | Every role changes the order in at least one state. Baseline: removing Hydraulic or Citizen swaps `DMA-GUL-014` and `DMA-MDP-007` (the two crew slots go to the same DMAs in the other order); removing Impact swaps `DMA-JTR-002` and `DMA-DHN-003`; removing Temporal changes no position, although it lowers scores by up to 35.0. After B and C: removing Temporal or Impact swaps the top two; removing Citizen swaps `DMA-DHN-003` and `DMA-JTR-002`; removing Hydraulic changes no position. `test_every_role_moves_the_order_somewhere`, `test_fusion.py::test_all_roles_affect_rank` |
| Fusion acceptance checks | The scenario checks listed below this table | All met; see the last column of the next table |
| NO-08 guard | The role input type has no `ground_truth_tag` field. A test fails if any module of the running system refers to the tag outside the single line that drops it | Pass: `test_ingest.py::test_ground_truth_tag_only_named_where_it_is_dropped` (exactly one literal, in `nrw/ingest/entities.py`), `test_ground_truth_tag_never_stored`, `test_skeleton.py::test_intelligence_rejects_ground_truth_tag` (the model service refuses the field with 422), `test_validate_offline.py::test_harness_is_outside_the_running_system` |
| Data quirks and invalid rows | One test per data quirk (Q-01 to Q-08) and per invalid row (INV-01 to INV-06); see [03-data-and-ingest.md](03-data-and-ingest.md) | All pass (list in [03-data-and-ingest.md](03-data-and-ingest.md), section 13). Recorded run of `invalid_ingest.csv`: 0 accepted, 6 rejected with the expected reason codes ([response](../ops/evidence/ingest/01-invalid-ingest-response.json)) |

With the holdout fills, both rows still keep night flow below `inflow_kl / 24` (RDM-06): 14.2 is below 400.0 / 24, and 11.1 is below 405.0 / 24.

Fusion acceptance checks. These describe behaviour to check, not values; the last column is what the recorded run showed (2026-12-04). Each check is also an automated test in `tests/test_scenarios.py` and `tests/test_fusion.py`, and all of them pass. The rules they refer to are in [05-fusion-and-ranking.md](05-fusion-and-ranking.md); the replays are in [09-scenarios-and-demo.md](09-scenarios-and-demo.md).

| Scenario | Check | Result (recorded run) |
|---|---|---|
| A | `billing_artifact` is raised for `DMA-JTR-002`, while `WO-9155` and the hospital still count toward rank | `billing_artifact` on `DMA-JTR-002`; its score stays 19.36 (rank #3) because `sla_urgency` 0.6686 and `critical_sites` 1.0 still count; confidence 0.567, review required, next step `dma_review` ([A queue](../ops/evidence/scenarios/a-03-queue.txt)) |
| B | `report_vs_scada_conflict` for `DMA-DHN-003` and for no other DMA; next step `verify`; confidence not above the conflict cap | Conflict on `DMA-DHN-003` only; next step `verify`; confidence 0.55; Hydraulic confidence used 0.45 instead of 0.9 ([B queue](../ops/evidence/scenarios/b-02-queue.txt), [record](../ops/evidence/scenarios/b-03-dhn-003-record.json)) |
| C | `DMA-GUL-014` and `DMA-MDP-007` are degraded and capped; `DMA-DHN-003` is untouched | `DMA-GUL-014` 0.60, frozen at 14:32Z; `DMA-MDP-007` 0.40, frozen at 10:05Z; `DMA-DHN-003` not degraded, 0.797 as at the baseline ([C queue](../ops/evidence/scenarios/c-02-queue.txt)) |
| D | Both `demand_surge` and `night_flow_uplift` are reported | `DMA-MDP-007` shows `night_flow_uplift`, `demand_surge`, `pressure_event` and `long_open_work_order` ([D queue](../ops/evidence/scenarios/d-03-queue.txt)) |
| E | No `night_flow_uplift` on the normalised row | `DMA-GUL-014` raises only `pressure_event`; score 24.05, rank #2 ([queue after E](../ops/evidence/flows/1-07-queue-after-e.txt)) |
| All | No DMA with a gap, a degraded feed or missing data is ever in the high confidence band | `test_fusion.py::test_no_high_band_with_gap_degraded_or_late` passes. In the recorded run such items were low or medium: Scenario C 0.60 and 0.40, Citizen role down at most 0.70 ([queue](../ops/evidence/resilience/13-queue-role-down.txt)), fallback 0.30 |

## 10. Reproducibility and versions

| Item | Design |
|---|---|
| Input data | The Data_Pack is mounted read-only and never edited. The generated history is committed at `data/generated/dma_metrics_history.csv` so it can be inspected |
| Generator | Deterministic: fixed seed and a `generator_version` kept on each generated row |
| Roles and fusion | No randomness. Pure functions of the input and the evaluation time. Deterministic tie-breaks |
| Clock | Roles never read the wall clock, so the same stored data gives the same output on any day |
| Parameters | All weights, thresholds and caps are initial policy parameters, kept in one policy file. They are fixed before the validation run. Any change made after seeing results is recorded |
| `model_version` | Identifies the role code and parameters. Initial value `roles-0.1.0` |
| `policy_version` | Identifies the fusion policy file. Initial value `policy-0.1.0` |
| Where versions appear | `/api/v1/version`, every fusion record, `fusion.decision` log events and every audit event |

## 11. Limitations

- **Synthetic, flat baseline.** The generated history is stable by construction, with no seasonality. Percentage deviations are measured against an assumed-stable history. Five DMAs have a single observed day.
- **What validation can show.** On such a baseline, validation shows that the rules are consistent with the tags. It does not show that they are accurate in the field. The tagged set is small: eight metric rows and two holdout rows.
- **No ground truth for two roles.** Hydraulic and Impact are supported by the ablation and the acceptance checks only.
- **Initial parameters.** Every weight, threshold and cap is an initial value. None is validated yet. Confidence values come from fixed rules; they are not calibrated probabilities.
- **No learned model.** Weights are fixed and documented, not learned from data ([ADR 0008](adr/0008-fixed-weights-transparent-impact-score.md)).
- **Pressure data.** Absolute kPa values are not interpreted. Five of the eight DMAs have no pressure sensor.
- **Location of the suspected loss is unknown.** Distance to a critical site is measured from the DMA centroid.
- **Language handling.** The keyword list and the Banglish word list are small. Character n-grams cannot match Bangla script against English, which is why dedup rule (b) and the keyword list exist. The gazetteer is not complete, so some reports will go to location review.
- **Report cluster threshold.** A burst of reposts can stay below the cluster threshold after dedup. The fusion conflict rule therefore also accepts a raw-count spike; see [05-fusion-and-ranking.md](05-fusion-and-ranking.md).
- **SLA.** `sla_hours_remaining` is used as supplied (**Open**, section 6).
- **False positives.** Billing spikes, demand surges, duplicated or viral reports, a stale or offline sensor and the flat synthetic baseline can all produce a flag that is not a physical loss. They are documented in [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md).
- **Time pressure.** The ablation run, the holdout test, dedup rule (c) and the CUSUM were on the cut list in [16-build-plan.md](16-build-plan.md). None was cut: all four were built and run (section 9). Rule (c) joined no report on this data, with or without the explicit links.
