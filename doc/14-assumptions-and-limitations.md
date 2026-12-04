# Assumptions and limitations

> **Status:** Built (2026-12-04). The design below is implemented and tested. Results of the recorded run are in
> [`ops/evidence/`](../ops/evidence/) and are linked where a section asked for them; [15](15-requirements-traceability.md) maps every requirement to its tests and evidence.
> **Requirements source:** [`CLAUDE.md`](../CLAUDE.md). IDs in brackets, such as (AI-05), refer to it.

## What this document covers

CLAUDE.md asks the documentation to state key assumptions and limitations (DLV-14) and to document false positives and limitations honestly (GRD-05). This document is the one place where every interpretation, added mechanism, assumption, limitation and open question of the design is listed, so that nothing is hidden inside another document. It does not repeat the design: each row links to the document or ADR that owns the detail. The data-specific assumptions and limits, including the baseline extension (EXP-05), are written in full in [12-data-note.md](12-data-note.md); the human review boundaries are in [13-responsible-design-note.md](13-responsible-design-note.md).

All times are UTC. Bangladesh time is UTC+6 (CNV-03). All numbers quoted from the design (weights, thresholds, caps) are initial policy parameters, version `policy-0.1.0`. Their only check is the offline harness, which measures agreement with the synthetic tags (section 4.2). They are not calibrated on real data.

| Term | Meaning in this document |
|---|---|
| Interpretation | How the design reads a point that CLAUDE.md leaves open (section 1) |
| Mechanism | Something CLAUDE.md does not name but one of its requirements needs (section 2) |
| Assumption | Something the design treats as true without being able to check it (section 3) |
| Limitation | Something the design will not do, or will do only roughly (section 4) |
| **Decision** | A design choice CLAUDE.md does not dictate. It has an ADR. All 15 ADRs have the status `proposed`: the team has not confirmed any of them yet |
| **Open** | A point that needs a human decision. It has a working default, so it does not stop the build (section 5) |
| Deferred | An item CLAUDE.md recommends or allows that is not planned, optional, or cut first (section 6) |

Row labels that start with M-, A- and OQ- belong to this document only. They number the mechanisms, assumptions and open questions below and are not CLAUDE.md IDs.

```mermaid
flowchart TD
    point["A point CLAUDE.md does not fix"]
    amb["Listed in CLAUDE.md section 17 (AMB-01 to AMB-09)"]
    mech["Needed by a requirement, but not named"]
    choice["A choice between design options"]
    gap["Cannot be settled from the documents or the data"]
    s1["Section 1: interpretation"]
    s2["Section 2: mechanism"]
    adr["Decision, recorded in an ADR"]
    s5["Section 5: Open, with a working default"]
    point --> amb --> s1
    point --> mech --> s2
    point --> choice --> adr
    point --> gap --> s5
```

## 1. How the open points of CLAUDE.md are read

CLAUDE.md section 17 lists nine points that the problem statement leaves open, each with an interpretation to take. The design follows all nine. The table shows how each one is carried into the design.

| ID | What is open | Interpretation taken in the design | Designed in |
|---|---|---|---|
| AMB-01 | Five roles are listed, at least three are required, and all must affect rank | The explanation role does not count, because it does not affect rank. The design has four rank-affecting roles: Temporal, Hydraulic, Citizen and Impact. Each has its own weight in the priority score, so "one role down" still leaves three (AMB-01). Explanations are templates, not a role | [04-intelligence-roles.md](04-intelligence-roles.md), [05-fusion-and-ranking.md](05-fusion-and-ranking.md), [ADR 0001](adr/0001-api-plus-stateless-intelligence-service.md), [ADR 0009](adr/0009-template-explanations-no-llm.md) |
| AMB-02 | Scenario C names one file, yet speaks of a metric overlay | There is no separate overlay file. `pressure_feed_status.json` is read as three parts: `sensors` (status and `last_live_at` per sensor), `dma_metric_overlay` (flags only, never a metric value) and `global_ingest_status`. The global status drives a banner only. It never changes the confidence of any DMA. Degradation stays per DMA: `DMA-GUL-014` stale, `DMA-MDP-007` offline, `DMA-DHN-003` live and unaffected (AMB-02) | [03-data-and-ingest.md](03-data-and-ingest.md), [05-fusion-and-ranking.md](05-fusion-and-ranking.md), [09-scenarios-and-demo.md](09-scenarios-and-demo.md) |
| AMB-03 | "`confidence` value or `review_required`" | Both are always emitted: a numeric `confidence`, a band (high, medium, low), a boolean `review_required` and the list `review_reasons[]`. The design sets `review_required` on low confidence, a degraded feed and any conflict, as AMB-03 says, and also on any role gap, on the fallback ranker and on a billing artifact (AMB-03) | [05-fusion-and-ranking.md](05-fusion-and-ranking.md) |
| AMB-04 | Scenarios A, D and E have expected behaviour, but only B and C are demo-picked and scored | All five scenarios are planned and can be replayed with the documented command. Build and rehearsal order is B, C, then E, then A, then D. Replay of B, C and B plus C is on the never-cut list; polish on A and D is the last item of the cut order (AMB-04) | [09-scenarios-and-demo.md](09-scenarios-and-demo.md), [16-build-plan.md](16-build-plan.md) |
| AMB-05 | Ranking by SLA is required, but the problem statement names no SLA source | `sla_hours_remaining` and `priority_hint` from `work_orders.csv` are both visible ranking factors. Both are optional in the schema, so the design has documented defaults: no non-closed work order gives SLA urgency 0; a missing `sla_hours_remaining` gives the SLA term 0.5; a missing `priority_hint` counts as 0.6. Every default used is listed in the role's `assumptions[]` and shown on the evidence card (AMB-05) | [04-intelligence-roles.md](04-intelligence-roles.md), [12-data-note.md](12-data-note.md) |
| AMB-06 | One failure case must be demonstrated, but the rubric scores three behaviours | RES-01, RES-02, RES-03 and RES-06 are all designed. RES-01 is the planned live demonstration: the model service is stopped with `docker compose stop intelligence` and started again. RES-04 and RES-05 are designed too and are shown by automated tests (AMB-06) | [10-resilience.md](10-resilience.md), [ADR 0001](adr/0001-api-plus-stateless-intelligence-service.md) |
| AMB-07 | "Rank frozen" appears only in an example; no rule defines it | Per DMA. While a DMA is degraded, its score is held, its confidence is capped and the UI shows "rank frozen" with the freeze time. The other DMAs keep re-ranking around it. One refinement: the held score is computed, not looked up. The normal scoring runs for that DMA with the evaluation time set to the freeze time, using only records observed up to then. This keeps the result the same in any replay order (AMB-07). **Decision:** [ADR 0014](adr/0014-rank-freeze-score-as-of-freeze-time.md) | [05-fusion-and-ranking.md](05-fusion-and-ranking.md) |
| AMB-08 | "At least two source types" against the duty to load all eight baseline files | Two is the floor. The baseline load reads all eight files of DAT-01, then `dma_boundaries.geojson`, then the generated history (AMB-08) | [03-data-and-ingest.md](03-data-and-ingest.md) |
| AMB-09 | "Recover" in the end-to-end flow is not defined | Both meanings are covered. Flow 1 ends with Scenario E: the work order is closed, the metrics return to normal, the ranking refreshes. Flow 2 ends with a stale feed returning live: a generated "feed restored" status file is replayed as `c-restore` and the confidence is restored. The file is labelled as generated and documented in the data note (AMB-09) | [09-scenarios-and-demo.md](09-scenarios-and-demo.md), [12-data-note.md](12-data-note.md) |

## 2. Mechanisms the requirements need but do not name

These are not extra features. Each exists only to satisfy the requirement in the second column. They are listed here so that a reader can see every part of the design that CLAUDE.md does not mention by name.

| # | Mechanism | Needed for | What it will do | Side effect to know | Designed in |
|---|---|---|---|---|---|
| M-01 | Data clock `as_of` | EVT-04, EVT-06, AMB-07, RDM-10 | "Now" is the latest event time among the stored records. The data is dated 2025 and the demo runs later, so a wall clock would make every record look old | Two clocks to explain: data time and system time. The header shows both | [02-architecture.md](02-architecture.md), [ADR 0006](adr/0006-data-clock-as-of.md) |
| M-02 | Baseline epoch | EVT-06 with CASE-04 | `reset-baseline` starts a new epoch and rebuilds the state from the files. Audit events, rejections, batches and snapshots are kept and tagged with their epoch | Case IDs repeat across epochs, so every event carries its epoch | [03-data-and-ingest.md](03-data-and-ingest.md), [ADR 0015](adr/0015-baseline-epochs-keep-audit-append-only.md) |
| M-03 | Model-service health probe | RES-01 | `api` checks the model service every 5 s. A change needs two equal results in a row. The queue then switches to the fallback ranking and back without an operator command | The switch is not instant: about 20 s planned; 7 s to the fallback and 10 s back in the recorded run ([10](10-resilience.md), section 3.1) | [05-fusion-and-ranking.md](05-fusion-and-ranking.md), [10-resilience.md](10-resilience.md) |
| M-04 | `DISABLED_ROLES` setting on the model service | RES-05 | Makes one role unavailable for a demonstration or a test | "One role down" is shown by a setting, not by stopping a container | [10-resilience.md](10-resilience.md), [ADR 0001](adr/0001-api-plus-stateless-intelligence-service.md) |
| M-05 | Bilingual complaint keyword list | Q-02, Q-03, SCN-B2 | Gives each report a complaint category in Bangla, English and Banglish. Character n-grams cannot match Bangla script against English, so cross-language duplicates need it | The list is small. See section 4.2 | [04-intelligence-roles.md](04-intelligence-roles.md) |
| M-06 | Role switch without login, with a fixed list of synthetic operator names | CASE-04 and CASE-06 need an actor; USR-01 allows simplified roles; NO-07, GRD-01 | The UI role and operator name are sent with every action, so the audit has an actor | The actor is self-declared, not verified. See section 4.6 | [07-operator-ui.md](07-operator-ui.md), [ADR 0013](adr/0013-no-authentication-role-switch.md) |
| M-07 | Operator-opened case for a DMA with no non-closed case | CAP-04, CASE-02, USR-03 | Only 4 of the 8 DMAs have a work order. Without this, a high-ranked DMA with no work order could never be assigned | A human opens it. The system never opens a case for an alert by itself (NO-05) | [06-case-workflow.md](06-case-workflow.md), [ADR 0005](adr/0005-work-orders-stored-as-cases.md) |
| M-08 | Vendored static assets and a bundled Bengali font | OPS-03, FN-11 | The UI will work on a clean machine with no network at run time | No map basemap | [07-operator-ui.md](07-operator-ui.md), [ADR 0003](adr/0003-server-rendered-operator-ui.md) |
| M-09 | Automatic baseline load on first start | OPS-01, OPS-02 | One launch command is enough to get a queue | The volume keeps state between runs, so `reset-baseline` is run before the demo | [11-deployment-observability-load-test.md](11-deployment-observability-load-test.md) |
| M-10 | Default owner `control_room_coordinator` | CASE-01 | Two starter work orders (`WO-9100`, `WO-9155`) have no assignee. The default is written to the audit as `owner_defaulted` | **Open:** see OQ-03 in section 5 | [06-case-workflow.md](06-case-workflow.md), [ADR 0005](adr/0005-work-orders-stored-as-cases.md) |
| M-11 | Review note required to assign a `review_required` item | RES-03, CASE-05 | A human must write why the item is assigned despite the review flag. The note is stored in the audit | One more input for the coordinator | [06-case-workflow.md](06-case-workflow.md) |
| M-12 | Crew availability and capacity check on assign | CAP-04, RDM-10 | Assigning to a crew is refused if the crew is not available, not on shift at `as_of`, or already at `max_jobs_per_shift` | Depends on the data clock. See section 4.1 | [05-fusion-and-ranking.md](05-fusion-and-ranking.md), [06-case-workflow.md](06-case-workflow.md) |
| M-13 | Upper bound on ingested timestamps | OPS-08 | A timestamp later than the host's wall-clock time plus 24 hours is rejected as `invalid_timestamp`. One far-future value would otherwise move the data clock for every DMA | This is the one place where ingest reads the wall clock. Scoring never reads it | [03-data-and-ingest.md](03-data-and-ingest.md) |

## 3. Key assumptions

Each row is something the design treats as true. The last column says where the detail is.

| # | Assumption | Basis | Effect in the design |
|---|---|---|---|
| A-01 | All data is synthetic. A zone code is not a place name | RDM-01, CNV-04 | Zone codes are never expanded. The map has no basemap and is labelled "synthetic coordinates". No planned result says anything about a real network |
| A-02 | "Now" is the data clock `as_of`, not the wall clock | There is no simulator (EVT-04) and the data is dated 2025 | For the starter files `as_of` is 2025-12-01T16:14:00Z, the time of report `RPT-1003`. **Decision:** [ADR 0006](adr/0006-data-clock-as-of.md) |
| A-03 | A daily metrics row counts as available at its own `ts` | The starter row for 2025-12-01T00:00:00Z sits beside reports from the evening of the same day (RDM-02) | Scenarios A, D and E move `as_of` forward. **Open:** OQ-02 |
| A-04 | A feed's status is the supplied status. It is never inferred from the age of a timestamp | SCN-C1 | A feed that stops without a status file is not marked stale. See section 4.3 |
| A-05 | `sla_hours_remaining` is correct as supplied and is not counted down | The file gives one number and no time at which it was measured | The card says "SLA as supplied". **Open:** OQ-01 |
| A-06 | Before the starter rows, each DMA behaved steadily at the level of its first starter row, with no weekly pattern | The Data_Pack gives no earlier data (DAT-06, EXP-05) | The 28-day baseline is mostly generated. Full detail in [12-data-note.md](12-data-note.md) |
| A-07 | Change is measured against each DMA's own baseline. Absolute levels are not interpreted | CNV-04 | Pressure uses the supplied `severity`, not the kPa value |
| A-08 | The place of a suspected loss inside a DMA is not known | Only 2 of the 8 DMAs have a polygon (RDM-09) and no data locates a loss | Distance to a critical site is measured from the DMA centroid |
| A-09 | The defaults of AMB-05 are acceptable for missing SLA data | Both fields are optional in the schema | Listed in `assumptions[]` and shown on the card. All four starter work orders carry both fields |
| A-10 | The `language` label cannot be trusted, and a vague location must not be guessed | Q-03, Q-06, RDM-11 | Language is detected from the text. A report whose location is unclear counts toward no DMA and goes to a review panel |
| A-11 | The same complaint through different channels comes from independent sources. Copies on `social` are weaker evidence | CAP-03, SCN-B5 | Reports through different channels stay distinct unless an explicit `duplicate_of` links them. A `social` report has the initial weight 0.5 |
| A-12 | A work order with no assignee is owned by the control-room coordinator | CASE-01 needs an owner | Audited as `owner_defaulted`. **Open:** OQ-03 |
| A-13 | A work-order update that arrives in a file is applied as supplied. It never changes the owner | SCN-E1, SCN-E2 | The file wins on status, even over an earlier human action. Every change is audited with its source |
| A-14 | Only assignments made in the platform use a crew slot | The starter work orders name a role, and `CREW-N1` and `CREW-N2` share the role `crew_lead_night` (RDM-10) | **Open:** OQ-05 |
| A-15 | Operators are synthetic and self-declared, and roles are simplified (USR-01) | CLAUDE.md names no login requirement; GRD-01, NO-07 | A role switch replaces login. Ports bind to 127.0.0.1 by default. **Decision:** [ADR 0013](adr/0013-no-authentication-role-switch.md) |
| A-16 | The data stays small: 8 DMAs and a queue of 8 items | Data_Pack size | One `api` process and one SQLite file are enough. **Decision:** [ADR 0002](adr/0002-sqlite-datastore-single-api-process.md) |
| A-17 | Hand-set weights, thresholds and caps are an acceptable starting point | The only labels are `ground_truth_tag`, which must not feed ranking (NO-08) | Values live in one policy file and are fixed before the validation run. **Decision:** [ADR 0008](adr/0008-fixed-weights-transparent-impact-score.md). **Open:** OQ-07 |
| A-18 | The demo machine has Docker with the Compose plugin, one free port, and internet for the first build only | OPS-02, OPS-03 | Nothing is fetched at run time |
| A-19 | In the optional holdout test, the missing fields can be copied from the DMA's 2025-12-01 starter row | `holdout_injection.csv` supplies only `dma_id`, `ts` and `night_flow_kl_h` (DAT-04) | The test checks the night-flow signal only and is never loaded into the running system |

## 4. Known limitations by area

### 4.1 Data

| Limitation | Why | Effect |
|---|---|---|
| The baseline is synthetic and flat by construction | 224 generated rows (28 per DMA) are anchored on each DMA's first starter row, with no weekly pattern and no seasonality (EXP-05) | A percentage deviation is a deviation from an assumed level, not from observed behaviour. Evidence text states how many baseline days are generated |
| Five DMAs have one observed day; three have four | `dma_metrics.csv` has 17 rows | For five DMAs the whole baseline is generated around that one day |
| Only 3 of the 8 DMAs have a pressure sensor | The sensors are `SNS-GUL-14A`, `SNS-MDP-07B` and `SNS-DHN-03` | The other five show "no pressure telemetry". Their confidence is capped below the high band (NO-04) |
| Critical sites exist in 4 DMAs; work orders exist for 4 DMAs | `critical_sites.csv` has 5 rows, `work_orders.csv` has 4 | For the other DMAs these factors add nothing to the score |
| Crew data covers one night | The night shifts end at 2025-12-02T02:00:00Z | After Scenario D the data clock is 2025-12-03T00:00:00Z, no crew is on shift, and the queue says "no crew data for this shift" |
| Replay order matters for A, D and E | Their daily rows are dated 2025-12-02 and 2025-12-03 and move the data clock forward | The 6-hour report window then no longer contains the Scenario B burst. Replay A, D and E after B and C, or on a fresh baseline |
| Baseline sensors have no feed time | Baseline sensor status is derived from `pressure_events.csv`, which has no `last_live_at` | The UI shows "no feed timestamp" and computes no delay |
| The gazetteer is not complete | Q-06, RDM-11 | Some reports will go to "Reports needing location review" and count toward no DMA |
| Valid but wrong values are accepted | Ingest checks form, range and references, not truth | A wrong reading that passes validation is scored like any other. The card shows the stored values so a person can question them |
| No public data | Weather, rainfall and map data are not used (DAT-10, FN-12) | No rainfall context and no basemap |

### 4.2 Intelligence roles

| Limitation | Why | Effect |
|---|---|---|
| No learned model | Fixed, documented weights ([ADR 0008](adr/0008-fixed-weights-transparent-impact-score.md)) | Confidence values come from fixed rules. They are not calibrated probabilities |
| Validation can show consistency, not field accuracy | The tagged set is small and synthetic: eight tagged metric rows and two holdout rows | A pass means the rules agree with the tags. It says nothing about a real network. Result (recorded run, 2026-12-04): the expected pattern on 8 of 8 tagged rows; the holdout leak `DMA-BRD-005` raised `night_flow_uplift` and the negative control `DMA-UTT-011` raised nothing; none of the 224 generated rows raised a pattern ([validation](../ops/evidence/validation/validation.md)) |
| Two roles have no ground truth | The Data_Pack has no tags for the Hydraulic and Impact roles | Their evidence is the ablation and the acceptance checks (AI-08). In the recorded run, removing the Hydraulic term changed the order on the baseline, and removing the Impact term changed it both on the baseline and after B and C ([validation](../ops/evidence/validation/validation.md), section 4) |
| The Temporal role needs history | With fewer than 7 usable baseline rows it returns score 0 and the caveat "insufficient baseline" | A DMA without history cannot raise `night_flow_uplift` |
| The NRW band is a rough estimate | It is the range between two simple estimates | It is always shown as a range and called an estimate |
| The keyword and Banglish word lists are small | The design uses one small bilingual keyword list and a short Banglish word list (M-05) | A complaint worded outside the list falls into the category `other` and is not counted as a supply complaint |
| Negation is handled for one category only | The negation rule applies to `waterlogging` only, which is the case in the data (`RPT-B-0006`) | Supply phrases such as "no water" are matched whole, including their own negation. No other negation is understood |
| Cross-language duplicates without an explicit link rely on one rule | On the `social` channel, reports with the same DMA and the same complaint category within 60 minutes of each other are grouped | Two separate social posts of the same kind are then counted as one. The design accepts this so that a viral post cannot dominate (SCN-B5) |
| The report cluster threshold is close | With the initial parameters the Scenario B burst sits near the `report_cluster` threshold | The conflict rule also accepts a raw-count spike, so it does not depend on the cluster alone |
| Two mislabelled reports are outside the live window | `RPT-1010` and `RPT-1020` (Banglish text labelled `en`) are older than the 24-hour window at every `as_of` | Language detection on them is exercised by the offline harness, not by the live queue |
| Impact uses the centroid | See A-08 | "Within N m" means N metres from the DMA centroid |

### 4.3 Fusion and ranking

| Limitation | Why | Effect |
|---|---|---|
| Weights and caps are judgment | See A-17 | They need tuning before the rehearsal. Any change after seeing results is recorded |
| Confidence does not scale the score | Rank says where to look first; confidence says how sure the system is | An item can rank high with low confidence. It then shows "Needs human review" |
| A missing role can lower a DMA's score | An unavailable role counts as 0 and the other weights are not rescaled, so a missing role can never raise a score | Scores under a role gap are not comparable with normal scores. The gap is shown |
| A frozen score ignores newer evidence | The freeze uses only records observed up to the freeze time ([ADR 0014](adr/0014-rank-freeze-score-as-of-freeze-time.md)) | The score can step at the moment of freezing. In Scenario C the starter reports for `DMA-GUL-014` (16:05Z to 16:14Z) come after its 14:32Z freeze time. They are listed on the card and not counted |
| Scenario E after C does not move a frozen DMA | Same rule | The closure is recorded in the audit, but the score of `DMA-GUL-014` stays frozen. Replay E on a baseline where it is not frozen, or after `c-restore` |
| A feed that stops silently is not marked stale | See A-04 | Only the weaker `missing_or_late_data` rule can catch it, and only once the newest row or status is more than one day older than `as_of` |
| The data clock moves only when data arrives | `as_of` comes from the stored data | If every feed stops at once, nothing looks late. The status strip shows data time and system time side by side |
| The conflict rule needs fresh metrics | "Metrics stayed flat" cannot be asserted on stale data | If reports spike while a DMA is degraded, the conflict rule does not fire. The item still needs human review through the degraded rule |
| The fallback ranker is coarse | Rules only. No text dedup beyond explicit `duplicate_of`. Reports located by `dma_id_hint` or exact alias only | Every item needs human review and has the lowest confidence cap |
| The crew plan is advice | It does not reorder the queue and never creates an assignment (NO-05) | The coordinator decides who gets a scarce slot |
| Only clean, live items reach the high band | Every cap sits below the high band (0.75) | In the recorded run three DMAs reached it on the baseline: `DMA-GUL-014` 0.90, `DMA-MDP-007` 0.799 and `DMA-DHN-003` 0.797. The five DMAs without a pressure sensor stayed at 0.692, below the 0.70 cap. No degraded, gapped, conflicting or fallback item was high ([baseline queue](../ops/evidence/scenarios/00-queue-baseline.txt); `tests/test_fusion.py::test_no_high_band_with_gap_degraded_or_late`) |

### 4.4 Cases and audit

| Limitation | Why | Effect |
|---|---|---|
| The audit actor is not verified | Role switch only ([ADR 0013](adr/0013-no-authentication-role-switch.md)) | The audit shows who the operator said they were |
| Nothing is written back to utility systems | Out of scope | The platform's status for a work order can differ from the utility's |
| An ingested update can override a human action | See A-13 | The audit shows both, each with its source |
| An owner is a role, not a person | The data names roles only | Two crews can share one role, so a crew is always named by `crew_id` |
| A false-positive mark changes no score | **Open:** OQ-04 | The mark is recorded and shown. The item keeps its rank until the data changes |
| Analyst reviews are shown for the current epoch only | Epoch design ([ADR 0015](adr/0015-baseline-epochs-keep-audit-append-only.md)) | Earlier epochs are available through the audit export |
| UI roles are not mapped to the role values in the data | The design has three UI roles; the data has values such as `crew_lead_night` and `zone_engineer_mirpur` | Settled during the build: the three UI roles stay simplified, and escalation targets are the role values found in the data (section 5.2) |

### 4.5 Operator UI

| Limitation | Why | Effect |
|---|---|---|
| Server-rendered pages are less interactive | [ADR 0003](adr/0003-server-rendered-operator-ui.md) | The queue refreshes every 5 seconds rather than instantly |
| The map is minimal and is cut first | Polygons exist for 2 DMAs only (RDM-09). No basemap | 2 polygons and 6 centroid markers. The ward-context list is always shown (FN-09) |
| The ingest-log page is cut first | Time | The same data stays available from the API and the logs |
| The Bangla alert is a template | [ADR 0009](adr/0009-template-explanations-no-llm.md) | The language is stiffer than a human would write. It is labelled as a sample for operators. **Open:** OQ-08 |
| The wording lint covers system text only | Enum keys and human-entered notes are excluded | A crew's own note is shown as a quoted human field note. The work-order type `illegal_connection_review` is shown as "Connection review – needs verification" (NO-15) |
| The UI shares its process with the load-test target | One `api` process | The demo is not run during a load run |

### 4.6 Deployment and operations

| Limitation | Why | Effect |
|---|---|---|
| No authentication | [ADR 0013](adr/0013-no-authentication-role-switch.md) | Anyone who can reach the published port can read all data and call every endpoint, including ingest, replay and reset. Ports therefore bind to 127.0.0.1 by default; `BIND_ADDRESS=0.0.0.0` is only for a closed demo network |
| One `api` process and one datastore file | [ADR 0002](adr/0002-sqlite-datastore-single-api-process.md) | If `api` itself stops, nothing is served until it restarts. State stays on the named volume |
| RES-04 is not shown live | There is no separate database container to stop | Shown by automated tests: `tests/test_api.py::test_read_only_mode` and `tests/test_ui.py::test_read_only_disables_actions` pass |
| RES-05 is shown by a setting | See M-04 | Run live in the recorded run: with `DISABLED_ROLES=citizen` the other three roles were fused and every item showed the gap `citizen`; all four roles were back 9 s after the restart ([queue](../ops/evidence/resilience/13-queue-role-down.txt)) |
| The first build needs internet | Base image and Python packages | Run time needs no network |
| Prometheus is optional; no Grafana; no CI | OPS-10 is a SHOULD ([ADR 0004](adr/0004-monitoring-logs-health-metrics-optional-prometheus.md)) | The always-on evidence is `/health`, JSON logs and `/metrics`. The `obs` compose profile (Prometheus scraping both services, `ops/prometheus.yml`) is in the repo but was not exercised in the recorded run. The CI workflow was not built (section 6.2) |
| The load test is small and has no latency target | CLAUDE.md asks for reported latency and errors, not a threshold ([ADR 0012](adr/0012-locust-load-test-on-queue-endpoint.md)) | Three steps of 10, 25 and 50 users on one path. Result (recorded run, 2026-12-04): p95 12.5 / 15.2 / 13.9 ms, p99 20.8 / 38.4 / 33.8 ms, 0 errors in 5,040 requests, on one laptop with the load generator on the same host ([steps](../ops/evidence/loadtest/steps.md)). The numbers say nothing about a production host |
| No Kubernetes | `docker compose` is the launch path (OPS-01) | One documented launch command |

### 4.7 False-positive sources (GRD-05)

A false positive here is an alert that looks like a suspected loss but has another cause. The Data_Pack contains such cases on purpose. The values behind each row are in [12-data-note.md](12-data-note.md); the policy rules are in [05-fusion-and-ranking.md](05-fusion-and-ranking.md).

| Source | Where it appears in the data | Planned treatment | What can still go wrong |
|---|---|---|---|
| Billing spike | `DMA-DHN-003` on 2025-11-30 (starter, flag `billing_batch`); Scenario A: `DMA-JTR-002` on 2025-12-02 | Pattern `billing_artifact` when the row carries `billing_batch` and apparent loss is negative. It adds nothing to the score. The item needs human review. Open work orders and impact still count | The rule needs the `billing_batch` flag. A billing spike that arrives without the flag is not recognised as an artifact |
| Demand surge (heat) | `DMA-MDP-007` on 2025-11-29 (starter); Scenario D: `DMA-MDP-007` on 2025-12-03 | Pattern `demand_surge` when consumption and inflow rise together and night flow stays flat. Not treated as a suspected loss by itself. With a night-flow uplift, both causes are reported | The rule uses fixed day-over-day thresholds. A slower surge would not match it |
| Duplicated or viral reports | Scenario B: 10 reports in 18 minutes, 8 from `social`, 4 with `duplicate_of` | Duplicates are grouped. `social` reports weigh less. The Citizen term has the smallest weight. A report spike with flat metrics gives the next step `verify` and a human review (AI-05) | Reposts through other channels stay distinct, by A-11 |
| Stale or offline sensor | Scenario C: `SNS-GUL-14A` stale, `SNS-MDP-07B` offline | Per-DMA degraded mode: rank frozen, confidence capped below the high band, human review, last known readings shown with their own times (RES-06) | A feed that stops without a status file. See section 4.3 |
| Synthetic flat baseline | The 224 generated rows | The generated share lowers the Temporal role's confidence. Evidence text states the baseline mix. Generated days are marked in the UI | A normal weekday or seasonal change would look like an unusual pattern against a flat history |

In the application, the NRW analyst will be able to mark an alert as a false positive with a reason: `billing_spike`, `demand_surge`, `duplicate_reports`, `sensor_or_data_fault` or `other` (USR-04). No system text presents any of these cases as a finding. The wording is "suspected loss", "needs verification" and "unusual pattern".

### 4.8 Evidence and what it does not cover

The evidence comes from one recorded run on 2026-12-04 at commit `1df8b97` (Apple M2 laptop, Docker Desktop), described in [`ops/evidence/README.md`](../ops/evidence/README.md).

| Evidence | Status |
|---|---|
| Validation results for the roles and the fusion policy | Recorded: [validation](../ops/evidence/validation/validation.md) and the scenario acceptance tests in `tests/test_scenarios.py` |
| Load-test results | Recorded: [steps](../ops/evidence/loadtest/steps.md), plus a run with the model service stopped ([model-down](../ops/evidence/loadtest/model-down/steps.md)) |
| Observability evidence (health output, metrics sample, log excerpts) | Recorded: [`health/`](../ops/evidence/health/), [`metrics/`](../ops/evidence/metrics/), [`logs/`](../ops/evidence/logs/) |
| Clean-machine launch | Partial. The recorded run started from an empty volume in its own compose project, but the image build used the local layer cache, and it was not repeated on a second machine (OPS-03, PDC-09). See [11](11-deployment-observability-load-test.md) |
| Screens | The recorded run saved the rendered HTML pages, not image screenshots. A rehearsal in a browser is not recorded |

## 5. Open questions that need a human decision

### 5.1 Questions for the team

Each question has a working default, so none of them stops the build. The team should answer them before the rehearsal.

**How they were settled for the build (2026-12-04).** Before the build the team chose SQLite (OQ-11) and server-rendered pages (OQ-12), and decided that every other question takes its working default. The system is built and tested that way. The questions stay listed because a different answer is still possible; the "What a different answer would change" column says what it would touch. Notes from the build and the recorded run are added to OQ-08, OQ-09 and OQ-10.

| # | Question | Working default in the design | What a different answer would change | Owner |
|---|---|---|---|---|
| OQ-01 | **Open:** should `sla_hours_remaining` be counted down as the data clock moves? | No. It is used as supplied and the card says "SLA as supplied" | The SLA factor and the tie-break would change after every replay that moves the clock. A reference time for the supplied value would have to be assumed | [05-fusion-and-ranking.md](05-fusion-and-ranking.md), [ADR 0006](adr/0006-data-clock-as-of.md) |
| OQ-02 | **Open:** should a daily row move the data clock to its `ts` or to the end of its day? | To its `ts` | The data clock would be later whenever a daily row is the newest record. Report windows, work-order age and crew shift membership would be measured from that later time | [ADR 0006](adr/0006-data-clock-as-of.md) |
| OQ-03 | **Open:** is `control_room_coordinator` the right default owner for a work order with no assignee? | Yes. The default is audited as `owner_defaulted` | The initial owner of `CASE-WO-9100` and `CASE-WO-9155` | [06-case-workflow.md](06-case-workflow.md), [ADR 0005](adr/0005-work-orders-stored-as-cases.md) |
| OQ-04 | **Open:** should a false-positive mark lower the rank? CLAUDE.md does not say | No. The mark is recorded and shown; the humans decide | An analyst review would become a recompute trigger and a new policy rule would be needed | [06-case-workflow.md](06-case-workflow.md) |
| OQ-05 | **Open:** should starter work orders consume crew slots? | No. Only assignments made in the platform do | The free slots of `CREW-N1` on the baseline. A rule to link a work order's role to one crew would be needed, because two crews share `crew_lead_night` | [05-fusion-and-ranking.md](05-fusion-and-ranking.md) |
| OQ-06 | **Open:** who is the escalation target? CLAUDE.md does not name one | The acting operator chooses a role and gives a reason. The owner becomes that role | A fixed escalation path would replace the free choice | [06-case-workflow.md](06-case-workflow.md) |
| OQ-07 | **Open:** does the team accept hand-set weights? | Yes. They are in one versioned policy file and will be checked by the offline harness | The scoring design and its validation approach | [ADR 0008](adr/0008-fixed-weights-transparent-impact-score.md) |
| OQ-08 | **Open:** is the Bangla alert wording natural and correct? | The template follows the sentence order of the CLAUDE.md example. It needs a review by a native Bangla speaker. Built as a template (`nrw/fusion/alert_bn.py`); the native-speaker review is not recorded | Template text only | [07-operator-ui.md](07-operator-ui.md), [ADR 0009](adr/0009-template-explanations-no-llm.md) |
| OQ-09 | **Open:** will judges supply their own files? | The design supports it through the same ingest path: a file upload on the API (default size limit 2 MiB), with the same validation and reject log. All parameters are set for the Data_Pack only | Whether an upload is rehearsed. To know in advance: a row for a DMA that is not in the master list is rejected; a row with a stored key and different values is rejected; a work order of type `illegal_connection_review` is accepted, shown as "Connection review – needs verification" and adds nothing to any score (NO-15). Such a file gets `row_origin` `upload` (section 5.2); the ingest page also has an upload form. An upload of an outside file was not rehearsed in the recorded run | [08-api.md](08-api.md), [03-data-and-ingest.md](03-data-and-ingest.md) |
| OQ-10 | **Open:** should Scenarios A and D be rehearsed for a live replay? | They are planned and can be replayed, but they are not in the demo sequence, and polish on them is the last item of the cut order | Rehearsal time. Both move the data clock, so they are replayed after B and C or on a fresh baseline. In the recorded run each was replayed on its own fresh baseline ([A](../ops/evidence/scenarios/a-03-queue.txt), [D](../ops/evidence/scenarios/d-03-queue.txt)) | [09-scenarios-and-demo.md](09-scenarios-and-demo.md) |
| OQ-11 | **Open:** SQLite or PostgreSQL? | SQLite, one file, one `api` process | PostgreSQL would allow a live datastore-failure demo (RES-04) and more than one `api` process. It adds a container, a start order and a password. The tables are plain SQL, so the switch is contained | [ADR 0002](adr/0002-sqlite-datastore-single-api-process.md) |
| OQ-12 | **Open:** server-rendered pages or a React app? | Server-rendered pages served by `api` | If the team's strongest skill is React, a single-page app over the same JSON API is a valid swap, because the API does not change. It adds a build stage and a second container | [ADR 0003](adr/0003-server-rendered-operator-ui.md) |

OQ-11 and OQ-12 are the two decisions that depend most on the team: its skills and whether it wants a live datastore-failure demo. The team chose SQLite and server-rendered pages before the build, as noted above. The ADR files ([0002](adr/0002-sqlite-datastore-single-api-process.md), [0003](adr/0003-server-rendered-operator-ui.md)) still carry the status `proposed` until the team sets them to `accepted`.

### 5.2 Details settled during the build

These smaller points were left **Open** in the design. Each was settled during the build as follows. They are build
choices, not team decisions, and can be changed in one place.

| Point | How the build settles it | Where |
|---|---|---|
| Backoff delays and the trial-write interval in read-only mode (RES-04) | Three retries after 0.1, 0.3 and 0.9 s, then read-only mode; a trial write every 10 s ends it | `nrw/api/state.py` |
| Whether a write response waits for the recompute it triggers | It waits: the response carries the new `snapshot_id` | `nrw/api/state.py` (`after_input`) |
| A case action sent with a `snapshot_id` that is no longer the latest | Accepted. The sent id is stored in the audit `evidence_ref`, the latest id is returned, and the review-note guard uses the latest snapshot | `nrw/cases/transitions.py` |
| The three UI roles and the data roles; escalation targets | Coordinator, crew lead and analyst, shown with synthetic names (Coordinator A, Crew Lead B, Analyst C). Escalation targets are the role values found in the data | `nrw/cases/transitions.py`, [ADR 0013](adr/0013-no-authentication-role-switch.md) |
| Which UI roles may open a case | Any of the three, when the DMA has no case that is not closed (otherwise 409 `case_already_open`). Operator cases are numbered `CASE-OP-<epoch>-<n>` | `nrw/cases/transitions.py` |
| Refusal codes | A missing review note: 422 `review_note_required`. Crew limits: 409 `crew_at_capacity`, `crew_not_on_shift` or `crew_not_available`. A whole-file ingest failure: 422 `file_invalid` | [08](08-api.md), tests in `tests/test_api.py` |
| Order between next-step rules | `next_step_order` = `dma_review`, `verify`, `acoustic_survey`: the first rule that applies wins, so a billing artifact without a night-flow uplift gives `dma_review` | `config/policy-0.1.0.yaml` |
| `row_origin` of a file uploaded from outside the Data_Pack and `data/generated/` | `upload` | `nrw/ingest/entities.py` |
| Noise of the history generator | Seed 20251201, version `gen-0.1.0`. Metered consumption x (1 + N(0, 1.5 %)), night flow x (1 + N(0, 2 %)), apparent loss x (1 + N(0, 5 %)), each clipped at 3 sigma | `tools/generate_history.py`, [12](12-data-note.md) |
| Whether flow 1 (ending with Scenario E) is shown in full | Both flows are recorded in full by `ops/evidence/capture.sh`; in the live demo the presenter picks after the judge's B or C choice | [09](09-scenarios-and-demo.md) |

Other choices made while building:

| Topic | Choice |
|---|---|
| Probe retry | While the served snapshot is a fallback, one retry is asked for, unless that fallback came from a probe-triggered recompute |
| Fallback ranker | Confidence 0.30 for every item; a clinic plus a school counts as the larger of the two (15 points), not the sum |
| Temporal baseline | Only rows whose flags are exactly `ok` form the baseline; the CUSUM includes the evaluated row |
| Text similarity | Character n-gram TF-IDF written in plain Python; scikit-learn is not used |
| Bangla confidence words | উচ্চ (high), মাঝারি (medium), নিম্ন (low) |
| Audit export | `GET /api/v1/audit/export` takes `epoch` (`all`, `current` or a number) and `case_id` |
| Analyst reviews | Recorded against the latest snapshot; the request has no `snapshot_id` |
| `c-restore` file | All three sensors live at 2025-12-01T19:00Z; both overlays set to `["ok"]` |
| UI forms | Post-redirect-get with fixed message codes; no input value is echoed back |
| Map | Inline server-side SVG at the true synthetic scale; fill follows the priority score, the outline follows the confidence band, an orange outline marks a degraded DMA |
| Numbers on screen | Confidence with two decimals; stored flags (JSON arrays) shown pipe-separated |
| Ingest page | Also has an upload form (`row_origin = upload`, audit source `ui`) |
| Conflict trace | `report_vs_scada_conflict` records the Hydraulic confidence the role reported and the value fusion used after the rule |
| Logs | `fusion.decision` is written after ranking, so it carries the rank; a client `x-request-id` is kept only if it is a plain token of 8 to 64 characters |

## 6. Deferred items

### 6.1 What is planned, optional or not planned

All MUST and MUST NOT items of CLAUDE.md are planned. The table lists the items CLAUDE.md recommends (SHOULD) or allows (MAY), and one item it does not mention.

| Item | CLAUDE.md | Plan | Outcome of the build |
|---|---|---|---|
| Map or ward context | FN-09 SHOULD | Planned. The ward-context list is always shown. The map page is cut first if time is short | Built: `/map` (2 polygons, 6 centroid markers) and the ward-context list |
| Citizen report NLP in Bangla and English | FN-10 SHOULD | Planned, in the Citizen role | Built, with dedup rules (a), (b) and (c) |
| Bangla alert sample | FN-11, EXP-06 SHOULD | Planned, as a template | Built as a template (`nrw/fusion/alert_bn.py`) |
| Two end-to-end flows | SCN-03 SHOULD | Planned (AMB-09) | Built and recorded ([`flows/`](../ops/evidence/flows/)) |
| Automated ingest tests | DLV-11 SHOULD | Planned | Built (`tests/test_ingest.py`) |
| Model and policy version in the API | DLV-12 SHOULD | Planned | Built: `GET /api/v1/version` ([recorded](../ops/evidence/health/version.json)) |
| Case audit export | DLV-13 SHOULD | Planned, as CSV | Built: `GET /api/v1/audit/export`, all cases or one ([recorded](../ops/evidence/audit/audit-all-epochs.csv)) |
| Prometheus/Grafana-style tooling | OPS-10 SHOULD | Optional compose profile with Prometheus only, built last and time-boxed. No Grafana | Profile `obs` in the repo; not exercised in the recorded run |
| CI/CD | OPS-10 SHOULD | Stretch: one workflow that runs the tests and builds the image | Not built |
| Extended map geography | DAT-08 SHOULD | Not planned. Centroid markers cover the 6 DMAs without polygons | Not built, as planned |
| Holdout validation | DAT-04 MAY | Planned as an offline test only. Never loaded into the running system | Built in `tools/validate_offline.py` and run ([validation](../ops/evidence/validation/validation.md), section 2) |
| Public weather or map data | DAT-10 MAY | Not used. The coordinates are synthetic (RDM-01) and tiles would need a network at run time | Not used |
| Small generators | DAT-11 MAY | Two: the stable metrics history, and one "feed restored" status file (AMB-09) | Built: `tools/generate_history.py`, `tools/generate_restore.py` |
| Rainfall context | FN-12 MAY | Not planned | Not built |
| Crew scheduling sketch | FN-13 MAY | Not planned beyond the crew plan that CAP-04 needs | Crew plan only |
| Asset graph | FN-14 MAY | Not planned | Not built |
| Kubernetes | OPS-01, as an alternative | Not planned. `docker compose` is the launch path | Not built |
| LLM-written explanations | AI-09, allowed | Not planned. Templates only ([ADR 0009](adr/0009-template-explanations-no-llm.md)) | Templates only |
| Login or authentication | Not in CLAUDE.md | Not built. A role switch selects the acting operator (USR-01) | Role switch only |

### 6.2 What is cut first if the build runs short

The cut order below comes from the build plan. An item that is cut becomes a limitation and must be recorded here after the build.

1. CI workflow.
2. Prometheus profile.
3. Map page.
4. Ingest-log page.
5. Role-ablation run.
6. Holdout test.
7. Dedup rule (c). Rules (a) and (b) still meet Q-02.
8. The CUSUM. The percentage deviation alone still raises `night_flow_uplift`.
9. Per-case audit export. The all-cases export stays.
10. Queue auto-refresh. A manual reload replaces it.
11. Polish on Scenarios A and D.

The list of items that are never cut, and the build risks, are in [16-build-plan.md](16-build-plan.md).

**What was cut (2026-12-04).** Only item 1, the CI workflow, was not built. Items 2 to 11 are in the build: the Prometheus profile (not exercised in the recorded run), the map page, the ingest-log page, the role-ablation run, the holdout test, dedup rule (c), the CUSUM, the per-case audit export, the queue auto-refresh (every 5 s) and Scenarios A and D. The cut leaves no MUST item open: CI is part of OPS-10, a SHOULD.

## 7. Status of this document

- The design is built and tested (243 automated tests pass). The limitations and assumptions above describe the built system; where a run measured something, the row says so and links the evidence.
- Section 5 records how the open questions were settled for the build, section 6.2 records the cut, and section 4.8 says what the evidence does not cover.
- Still to do by the team: confirm the proposed ADRs, have a native Bangla speaker review the alert template (OQ-08), and run the launch on a second, clean machine (PDC-09).
