# Operator application

> **Status:** Built (2026-12-04). The design below is implemented and tested. Results of the recorded run are in
> [`ops/evidence/`](../ops/evidence/) and are linked where a section asked for them; [15](15-requirements-traceability.md) maps every requirement to its tests and evidence.
> **Requirements source:** [`CLAUDE.md`](../CLAUDE.md). IDs in brackets, such as (AI-05), refer to it.

## What this document covers

The operator application is the working user interface that control-room and field staff will use (FN-06, NO-12, PDC-11). This document describes its planned pages, what each page shows, where every shown value comes from, how uncertainty is shown, the wording rules, and the Bangla alert sample. Everything below is planned behaviour. Numbers called "initial" are policy values of version `policy-0.1.0`; they are not validated.

Related documents: scoring and policy rules in [05-fusion-and-ranking.md](05-fusion-and-ranking.md), cases and audit in [06-case-workflow.md](06-case-workflow.md), endpoints in [08-api.md](08-api.md), the demo path in [09-scenarios-and-demo.md](09-scenarios-and-demo.md).

Terms used below:

| Term | Meaning |
|---|---|
| Snapshot | The result of one ranking recompute: one fusion record per DMA (8 records) |
| Fusion record | The stored record for one DMA in one snapshot. The queue row, the evidence card and the alert are rendered from it |
| Read-time join | A value that is not in the fusion record and is looked up when the page is rendered: the DMA's cases, the latest analyst review, and stored master data such as the DMA name |
| Data time (`as_of`) | The latest event time in the stored data. See [ADR 0006](adr/0006-data-clock-as-of.md) |
| Badge, chip | A small label on a row. A chip names a pattern; a badge names a state such as `stale` |
| UI role | The acting role chosen in the role switch: coordinator, crew lead or NRW analyst |

## 1. Principles

| Principle | Planned rule | IDs |
|---|---|---|
| Real values only | Every colour, badge, chip and number is rendered from a fusion-record field or a stored record. There are no static colours and no colouring from a fixed threshold alone | NO-13, CAP-12 |
| Open to inspection | Every queue row opens an evidence card that shows the stored values behind the recommendation | EXP-01, CAP-07 |
| Admit uncertainty | Confidence (number and band), the review flag with its reasons, per-feed freshness, role gaps, caveats and "cannot assess" are always shown. A fallback, a gap, a default or a degraded state is never hidden | CAP-17, SCN-C6, NO-04 |
| Safe wording | System text says "suspected loss", "needs verification", "unusual pattern". A lint test checks all templates and UI copy (section 11) | GRD-02, GRD-06, NO-15 |
| Both time zones | Times are stored in UTC. Every displayed timestamp shows UTC and Bangladesh time (UTC+6), each with its zone label | CNV-03 |
| Works with no network | All static files are in the image. Nothing is fetched at run time | OPS-03 |
| Synthetic data | Zone codes such as `GUL` and `MDP` are shown as codes and are never expanded into place names | RDM-01 |
| Humans decide | The UI offers actions to people. It never assigns, dispatches or closes by itself | NO-05 |
| Stored text is text | Report text, notes and landmarks are rendered as text, never as markup. Template auto-escaping stays on | — |

Example of the time format (a file fact: the baseline data time is the `ts` of report `RPT-1003`):

```text
Data time: 2025-12-01 16:14 UTC | 2025-12-01 22:14 UTC+6
```

The date is printed in both zones because it can differ: 2025-12-01 18:00 UTC is 2025-12-02 00:00 UTC+6.

## 2. Technology

**Decision:** the UI is server-rendered HTML (Jinja2 templates with HTMX), served by the `api` service. See [ADR 0003](adr/0003-server-rendered-operator-ui.md).

- HTML routes and JSON routes are thin wrappers over the same service functions. The UI therefore cannot show something the JSON API does not return, and `GET /api/v1/queue`, the path planned for the load test, returns the same data as the queue page.
- The queue page will refresh itself every 5 seconds, so a scenario replay shows up without a reload. Auto-refresh is low in the cut order; the fallback is a manual reload ([16-build-plan.md](16-build-plan.md)).
- The queue page never calls the model service. It reads the latest snapshot from memory. Scoring happens only during a recompute ([02-architecture.md](02-architecture.md)).
- Static files are vendored into the image: HTMX, the map library, and a Bengali font such as Noto Sans Bengali (SIL Open Font License). No CDN, no map tiles, no network at run time (OPS-03).
- In read-only mode (datastore problem, see [10-resilience.md](10-resilience.md)) every action button is disabled and the pages show the last snapshot with a banner.
- Until the first snapshot exists the queue page shows a "no snapshot yet" state, never an empty queue. The API returns 503 `no_snapshot_yet` in the same situation.

```mermaid
flowchart LR
    browser["Browser: operator pages"] --> html["HTML routes and templates"]
    client["API clients and the load test"] --> json["JSON routes under /api/v1"]
    html --> svc["Shared service functions"]
    json --> svc
    svc --> snap["Latest snapshot in memory: 8 fusion records"]
    svc --> store["Stored cases, audit events, master data"]
```

## 3. Status strip

A status strip is planned at the top of every page.

| Element | Source | Notes |
|---|---|---|
| Data time | Snapshot `as_of` | Shown separately from system time, in both zones (CNV-03) |
| System time | Wall clock of `api` | The data is dated 2025; the demo runs later |
| Snapshot time and age | Snapshot `computed_at` | |
| Ranker in use | Snapshot `ranker` (`fusion` / `fallback`) and `ranker_reason` | Under the fallback ranker a banner reads "Model service unavailable – fallback ranking – every item needs human review" |
| Model service and datastore health | The same component status that `GET /health` returns | |
| Role gaps | Roles reported as `unavailable` | Also shown per row from `gaps[]` |
| Global ingest status | Stored `ingest_status` (from Scenario C: `global_ingest_status`) | Banner only. It never changes any DMA's confidence; degradation is per DMA (section 9) |
| Recompute state | "recompute pending" while stored data is newer than the snapshot; "recompute failed: <reason>" after a failed attempt | |
| Versions | `policy_version`, `model_version` | |
| Role switch | Section 4 | |

If two refreshes in a row fail, the page says "Connection lost – data shown is from <snapshot time>". The UI then admits that what it shows may be old (CAP-17).

## 4. Role switch

CLAUDE.md allows simplified roles (USR-01). **Decision:** there is no login. A role switch selects one of three UI roles and a synthetic operator name from a fixed list. See [ADR 0013](adr/0013-no-authentication-role-switch.md).

- The choice decides which actions are offered, and it is sent with every action so the audit has an actor.
- The server checks that the role is allowed for the action. This is a consistency check, not a security control.
- Operator names are synthetic; a name outside the fixed list is refused (NO-07, GRD-01).

How each user's need from CLAUDE.md section 7 is served (USR-02):

| UI role | Need | Where in the UI | Actions offered |
|---|---|---|---|
| Coordinator | Ranked priorities, confidence, assign cases | Queue with factors (FN-03), confidence and review flag on every row, crew plan, cases page | `assign`, `escalate`, `close` |
| Crew lead | Why this site, where, update status | Evidence card (EXP-01), ward context and critical sites, cases page | `acknowledge`, `escalate`, `close` |
| NRW analyst | Validate signals, document false positives | Evidence card: role panels, fusion trace, alternatives, and the two review actions (USR-04) | `validate_signal`, `mark_false_positive`, `escalate`, `close` |

The full transition table and the guards are in [06-case-workflow.md](06-case-workflow.md).

## 5. Pages

| Page | Route | Shows | Build priority |
|---|---|---|---|
| Queue | `/` | Ranked queue, ward-context list, reports needing location review | Never cut |
| Evidence card | `/dma/{dma_id}` | Everything behind one DMA's recommendation, the Bangla alert sample, the analyst's review actions | Never cut |
| Cases | `/cases`, `/cases/{case_id}` | Sent to, owner, next step, status, allowed actions, audit timeline, export | One live transition and the audit are never cut |
| Map | `/map` | Polygons, centroid markers, critical sites | Cut first among the pages |
| Ingest log | `/ingest` | Ingest batches and the reject table | Cut second among the pages |

The queue, the cases pages and the explanations on the evidence card are the operator UI deliverable (DLV-05).

### 5.1 Queue

The queue always has one row per DMA (8 rows), in rank order. Each row links to its evidence card. Fields named below are fusion-record fields unless the source says "read-time join".

| UI element | Source | Notes |
|---|---|---|
| Rank | `rank` | |
| DMA id and name | `dma_id`; name by read-time join from the DMA master (`name`) | `zone_code` is shown as a code only (RDM-01) |
| Pattern chips | `patterns[].type` | One chip per pattern; display labels in section 11 |
| Priority score | `priority_score` (0–100) | |
| Stacked factor bar | `factors[]`: `name`, `value`, `weight`, `contribution` | Four segments: Temporal, Hydraulic, Citizen, Impact. These are the explicit ranking factors (FN-03). **Decision:** fixed, documented weights, see [ADR 0008](adr/0008-fixed-weights-transparent-impact-score.md) |
| Sub-factors under the bar | `patterns[].evidence`, `impact`, `factors[]` | Night-flow % and apparent-loss change; pressure severity and work-order age; distinct against raw reports and channels; critical site and distance, population, NRW band, SLA hours and `priority_hint` |
| Confidence | `confidence` (number), `confidence_band` (low / medium / high) | Both always shown |
| "Needs human review" | `review_required`, `review_reasons[]` | The reasons are listed, not only the flag |
| Next step | `next_step` | Wording in section 7 |
| Freshness badge, metrics | `freshness.metrics`: `status`, `last_observation_ts`, `flags`, `flags_effective_at` | Section 9 |
| Freshness badge, pressure | `freshness.pressure`: `sensor_id`, `status`, `last_live_at` | Section 9 |
| "rank frozen <time>" | `frozen.is_frozen`, `frozen.frozen_at` | Both zones |
| Degraded marker | `degraded` | Per DMA only |
| Role gap | `gaps[]` | Names each unavailable role |
| Crew slot | `crew`: `required_crew_type`, `feasible`, `crew_id`, `slot`, `reason` | For example "CREW-N1, slot 1 of 2 – coordinator decides", or "no crew this shift" with the reason. The crew plan is advice: it does not reorder the queue and never creates an assignment |
| Capacity line | `crew.feasible` down the list | The queue draws a capacity line that separates the items inside crew capacity from the rest (CAP-04) |
| Case status and owner | Read-time join: the DMA's non-closed cases (`case_id`, `status`, `owner`) | Not in the fusion record, because cases change without a recompute |
| Latest analyst review | Read-time join: the latest `signal_validated` or `false_positive_marked` audit event for the DMA in the current epoch | Shown with the snapshot it referred to. A review never changes the score |

Also on the queue page:

| Panel | Source | Notes |
|---|---|---|
| Ward-context list | Stored `dma`, `critical_sites` and `dma_boundaries` (the data behind `GET /api/v1/dmas`) | Per DMA: zone code, population, critical sites, polygon available or not (FN-09, RDM-09). Always shown, also when the map page is cut |
| Reports needing location review | Snapshot `unresolved_reports[]` | Each report with its candidate DMAs. Such a report counts toward no DMA; the location is never guessed (RDM-11) |

Facts from the Data_Pack that this list will show: `samples/dma_boundaries.geojson` has polygons for `DMA-GUL-014` and `DMA-MDP-007` only; `samples/critical_sites.csv` has 5 sites in 4 DMAs, and `DMA-BRD-005`, `DMA-MDP-019`, `DMA-MOT-012` and `DMA-UTT-011` have none.

### 5.2 Evidence card

The card is the inspection view for one DMA (EXP-01, CAP-07, CAP-12). It exists for every DMA, not only the top ones. **Decision:** all card text comes from deterministic templates filled only from stored fusion-record fields; there is no LLM. See [ADR 0009](adr/0009-template-explanations-no-llm.md) (AI-09, NO-09).

| Card element | Source | Notes |
|---|---|---|
| The six reference-card lines | See the next table | |
| Panel per role (4 panels) | `roles.<role>`: `status`, `score`, `confidence`, `patterns[]`, `assumptions[]` | `assumptions[]` lists every default used in place of a missing input. An unavailable role is shown as unavailable, not as zero risk |
| Where signals disagree | `conflicts[]` with the four per-role scores side by side | EXP-02, section 8 |
| Fusion trace | `policy_trace[]` | Each fired policy rule with the stored values it used |
| Alternatives considered | `alternatives[]`: `hypothesis`, `status`, `evidence_fields` | EXP-03, section 8 |
| What humans still decide | `human_decisions[]` | EXP-04, section 8 |
| Last 7 daily rows | Read-time join: stored `dma_metrics` rows with `row_origin`; baseline median from the Temporal role's evidence | Generated days are marked. An intraday row is labelled "point-in-time check at <ts>" |
| Baseline mix | Temporal pattern evidence | Stated from the rows actually used, for example "28-day baseline: 25 generated days + 3 starter days" for `DMA-GUL-014` on 2025-12-01 (EXP-05) |
| Report list | Read-time join: stored `citizen_reports`; duplicate groups and detected language from the Citizen role's output in the snapshot | Text is shown to operators but never written to logs (OPS-09) |
| Critical sites with distances | `impact.critical_sites[]`: `site_id`, `site_type`, `distance_m`; site name by read-time join | Distance is to the DMA centroid, because the leak location is not known |
| Freshness and freeze | `freshness`, `frozen`, `caveats[]` | Section 9 |
| Bangla alert sample | Rendered from the same fusion record | Section 10 |
| Review actions | `validate_signal`, `mark_false_positive` (with a reason and a note) | Offered to the NRW analyst role (USR-04) |
| Record identity | `snapshot_id`, `as_of`, `computed_at`, `policy_version`, `model_version`, `ranker` | Lets an audit event point back to what the operator saw |

The six lines of the CLAUDE.md section 9 reference card, mapped to fields. The figures on that card are examples only.

| Reference-card line | Fusion-record fields | Notes |
|---|---|---|
| `PRIORITY CASE: DMA-GUL-014 \| Rank #2` | `dma_id`, `rank` | |
| `Pattern: Night-flow uplift + report cluster` | `patterns[].type` | Several patterns can be present together |
| `Evidence: +18% vs 28d baseline; 7 reports in 6h; WO-8831 open 13d` | `evidence` of the patterns `night_flow_uplift` (% against the 28-day baseline, baseline mix), `report_cluster` (raw count, distinct count, window), `long_open_work_order` (`wo_id`, age in days) | Each part is printed only when its pattern is present |
| `Impact: NRW band 42-55 kL/day; clinic within 400m` | `impact.nrw_band_kl_day`, `impact.critical_sites[]` (`site_type`, `distance_m`), `impact.population_est` | The band is always a range and is called an estimate (CAP-15) |
| `Next step: Acoustic crew - verify before excavation` | `next_step` | CAP-16 |
| `Caveat: Pressure feed delayed 45 min (rank frozen 14:32)` | `caveats[]`, `freshness.pressure.last_live_at`, `as_of` (delay = `as_of` − `last_live_at`), `frozen.frozen_at` | Times in both zones (CNV-03) |

### 5.3 Cases

The cases pages make the workflow assign → act → resolve/escalate visible, with the status always on screen (FN-05).

| Element | Source | Notes |
|---|---|---|
| Sent to | Case `assigned_to` (a role, and a `crew_id` when a crew was chosen) | USR-03 |
| Owner | Case `owner` | USR-03 |
| Next step | Read-time join: `next_step` of the DMA's fusion record in the latest snapshot | USR-03 |
| Status | Case `status`: `open`, `assigned`, `in_progress`, `closed`, `escalated` | USR-03 |
| Work-order fields | `wo_id`, `type`, `priority_hint`, `sla_hours_remaining`, `closed_at`, `resolution_code`, `notes` | SLA is labelled "SLA as supplied": it is not counted down as data time moves (**Open**, see [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md)) |
| Work-order type label | Display label of `type` | `illegal_connection_review` is shown only as "Connection review – needs verification" (NO-15) |
| Action buttons | The actions allowed for the selected UI role and the case's current status | The server repeats every check |
| Review-note prompt | Shown on `assign` when the item is `review_required` | Assigning such an item needs a note. The request carries the `snapshot_id` the page showed |
| Audit timeline | Audit events of the case in the current epoch | Times in both zones |
| Export | CSV export of audit events | |

An operator can also open a case for a DMA that has no non-closed case. Notes typed by people, such as the Scenario E crew note, are shown as quoted human field notes and are outside the wording lint. Details are in [06-case-workflow.md](06-case-workflow.md).

### 5.4 Map (cut first)

The map page is the first page cut if time is short. The ward-context list on the queue page then still gives the ward context that FN-09 recommends.

- It uses `samples/dma_boundaries.geojson`, which is loaded with the baseline (DAT-02).
- It draws polygons for the 2 DMAs that have them and centroid markers for the other 6 (RDM-09), plus critical-site markers.
- There is no basemap, and the page is labelled "synthetic coordinates" (RDM-01).
- Colour comes from the fused priority and the confidence band, with an outline for degraded DMAs. It never comes from a static threshold (NO-13).

### 5.5 Ingest log (cut first, after the map)

The page lists ingest batches with accepted / rejected / unchanged counts, and the reject table with row number, field and reason code. It never shows the rejected row or the offending value. If the page is cut, the same data stays available from `GET /api/v1/ingest/batches`, `GET /api/v1/ingest/rejections` and the logs. See [03-data-and-ingest.md](03-data-and-ingest.md).

## 6. Wireframes

Plain-text sketches of the planned layout. Values copied from the starter files (ids, names, population, SLA) are real. Everything in angle brackets is computed at run time and is a placeholder.

One queue row:

```text
+------------------------------------------------------------------------------------------+
| #<rank>  DMA-GUL-014  Mohammadpur Beribadh        [<pattern label>] [<pattern label>]    |
|                                                                                          |
| Priority <0-100>   [TTTTTTTT|HHHH|CC|IIIIII]                                             |
|   T Temporal   <points>  night flow <+/-n>% vs baseline; apparent loss <change>          |
|   H Hydraulic  <points>  pressure severity <low|medium|high>; WO-8831 open <n> d         |
|   C Citizen    <points>  <distinct> distinct of <raw> reports; channels <mix>            |
|   I Impact     <points>  <site type> <distance> m; population 42000;                     |
|                          NRW band <low>-<high> kL/day (estimate);                        |
|                          SLA 36 h as supplied; priority_hint high                        |
|                                                                                          |
| Confidence <0.00-0.90> (<low|medium|high>)     [Needs human review: <reasons>]           |
| Next step: <next step text>                                                              |
| Metrics:  <live|stale|offline|none>  last reading <UTC> | <UTC+6>                        |
| Pressure: <live|stale|offline|none>  SNS-GUL-14A last live <UTC> | <UTC+6>               |
| [rank frozen <UTC> | <UTC+6>]                     (only while frozen)                    |
| Crew: <CREW-N1, slot <k> of 2 - coordinator decides | no crew this shift: <reason>>      |
| Case: CASE-WO-8831  <status>  owner <role>        Review: <latest analyst review>        |
+------------------------------------------------------------------------------------------+
```

One evidence card:

```text
PRIORITY CASE: DMA-GUL-014 | Rank #<rank>             Data time <UTC> | <UTC+6>
Pattern:   <pattern label> + <pattern label>
Evidence:  <+/-n>% vs 28d baseline (<g> generated + <s> starter days);
           <distinct> distinct of <raw> reports in 6h; WO-8831 open <n>d
Impact:    NRW band <low>-<high> kL/day (estimate); <site type> within <distance> m
Next step: <next step text>
Caveat:    <caveat text, for example: pressure feed delayed <n> min
           (rank frozen <UTC> | <UTC+6>)>
Confidence <0.00-0.90> (<low|medium|high>)     [Needs human review: <reasons>]

ROLES        status              score   confidence   evidence and assumptions
Temporal     <ok|unavailable>    <0-1>   <0-0.9>      <patterns, baseline mix, assumptions>
Hydraulic    <ok|unavailable>    <0-1>   <0-0.9>      <patterns, feed status, assumptions>
Citizen      <ok|unavailable>    <0-1>   <0-0.9>      <patterns, duplicate groups, assumptions>
Impact       <ok|unavailable>    <0-1>   <0-0.9>      <criteria, defaults used>

WHERE SIGNALS DISAGREE     <conflicts, or a plain statement that none was recorded>
FUSION TRACE               <rule name>: <stored values used>
ALTERNATIVES CONSIDERED
  Physical loss                  <supported|not_supported|cannot_assess>  <evidence fields>
  Billing-cycle data artifact    <supported|not_supported|cannot_assess>  <evidence fields>
  Demand surge                   <supported|not_supported|cannot_assess>  <evidence fields>
  Duplicated / viral reports     <supported|not_supported|cannot_assess>  <evidence fields>
  Sensor or data fault           <supported|not_supported|cannot_assess>  <evidence fields>
WHAT HUMANS STILL DECIDE
  - Whether to send a crew, and which item gets a scarce slot
  - Whether to excavate after verification
  - Whether this alert is a false positive
  - Who owns the case

LAST 7 DAILY ROWS          baseline median <kL/h>; generated days marked G
  <date>  <night flow kL/h>  <apparent loss kL>  <flags>  <G | starter | scenario>
REPORTS
  <report_id>  <UTC> | <UTC+6>  <channel>  <detected language>  <duplicate group>  <text>
CRITICAL SITES             distance to the DMA centroid
  SITE-001  Mohammadpur Community Clinic   clinic   <distance> m
  SITE-002  Beribadh Govt Primary School   school   <distance> m
CHANGES SINCE FREEZE       <records received after the freeze, not counted in the score>
BANGLA ALERT (sample for operators)
  <rendered template, section 10>
ANALYST REVIEW             [Validate signal]  [Mark false positive]   (NRW analyst role)
snapshot <snapshot_id> | <policy_version> | <model_version> | ranker <fusion|fallback>
```

## 7. How the UI answers the coordinator questions

| Question | Where the UI answers it | Fields |
|---|---|---|
| Is this physical loss or a data artifact? (CAP-14) | Pattern chips separate night-flow uplift from the billing-cycle data artifact. The alternatives list marks "physical loss" and "billing-cycle data artifact" as supported, not supported or cannot assess. The fusion trace shows the `billing_artifact` rule when it fired. A billing artifact is never labelled "suspected loss" | `patterns[]`, `alternatives[]`, `policy_trace[]`, `roles.temporal` |
| What is the impact on nearby schools and clinics? (CAP-15) | The Impact line and the critical-sites list on the card, the Impact segment of the factor bar, the ward-context list, and the site markers on the map. For a DMA with no critical site the list is empty and the criterion counts as 0 | `impact.critical_sites[]`, `impact.population_est`, `impact.nrw_band_kl_day` |
| What is the safe next step? (CAP-16) | One next-step line on the queue row, the card and the case page. It has exactly three values, or none | `next_step` |
| Does the UI admit what it does not know when pressure data stops updating? (CAP-17) | Freshness badges with timestamps, "rank frozen <time>", the caveat line, the capped confidence band, "Needs human review" with reasons, and "cannot assess" in the alternatives list (section 9) | `freshness`, `frozen`, `caveats[]`, `confidence_band`, `review_reasons[]`, `gaps[]` |

Next-step wording:

| `next_step` | Shown as | Notes |
|---|---|---|
| `verify` | "Verify" | Verification first |
| `acoustic_survey` | "Acoustic crew – verify before excavation" | The platform never recommends excavation, valve operation or a billing action (NO-02, NO-03) |
| `dma_review` | "DMA review" | Needs no field crew |
| none, fusion ranker | "No investigation recommended" | |
| none, fallback ranker | "Not assessed – model service unavailable" | |

Other places where the UI states a limit instead of hiding it:

| Situation | What the UI says |
|---|---|
| The DMA has no pressure sensor in the data (5 of 8 DMAs) | Pressure badge `none`, with "no pressure telemetry" |
| A sensor status has no `last_live_at` (baseline rows derived from `pressure_events.csv`) | "no feed timestamp"; no delay is computed |
| Fewer than 7 usable baseline rows | Caveat "insufficient baseline" |
| A role is unavailable | The role is named as a gap on the row and the card, and the item needs human review |
| No crew is on shift at data time | "no crew data for this shift" |
| A DMA could not be scored at all | The row is ranked last with the caveat "could not be assessed" and needs human review |

## 8. Showing disagreement, alternatives and human decisions

| Requirement | Planned display | Fields |
|---|---|---|
| Show where signals disagree (EXP-02) | A "Where signals disagree" block lists each conflict in words, with the four per-role scores next to each other so the operator sees which role is high and which is low. The fusion trace shows which policy rule reacted. In Scenario B the planned content is the `report_vs_scada_conflict` entry for `DMA-DHN-003`: many reports against flat metrics | `conflicts[]`, `roles.<role>.score`, `policy_trace[]` |
| Show the alternatives considered (EXP-03) | Five hypotheses are always listed: physical loss, billing-cycle data artifact, demand surge, duplicated / viral reports, sensor or data fault. Each is marked supported, not supported or cannot assess, with the evidence fields used | `alternatives[]` |
| Make clear what humans still decide (EXP-04) | A fixed block on every card: whether to send a crew and which item gets a scarce slot; whether to excavate after verification; whether the alert is a false positive; who owns the case | `human_decisions[]` |

No expected score or confidence is stated here for any scenario. Acceptance checks are in [09-scenarios-and-demo.md](09-scenarios-and-demo.md).

## 9. Freshness badges and "rank frozen"

Each row and card will show one badge per feed (SCN-C6, CAP-17).

| Badge | Values | Timestamp shown | Source |
|---|---|---|---|
| Metrics | live, stale, offline, none | Time of the last reading (`last_observation_ts`) and the time from which the flags apply (`flags_effective_at`). These are two different times (SCN-C3, SCN-C4) | `freshness.metrics` |
| Pressure | live, stale, offline, none | `last_live_at` of the sensor | `freshness.pressure` |

Rules:

- A feed's status is the supplied status. The UI never infers it from elapsed time.
- Degraded mode is per DMA. A degraded DMA keeps its last known readings on screen with their original observation times; nothing is blanked or replaced by zeros.
- A degraded DMA's confidence is capped below the high band (initial caps: 0.60 for `stale`, 0.40 for `offline`) and the row shows "Needs human review". The UI therefore cannot show high confidence on stale data (NO-04).
- While a DMA is degraded, its row shows "rank frozen <time>" in UTC and UTC+6. **Decision:** the frozen score is computed as of the freeze time, from records observed up to then; see [ADR 0014](adr/0014-rank-freeze-score-as-of-freeze-time.md). Other DMAs are still re-sorted around it, so its position can move but its score cannot.
- The card lists "changes since freeze": records that arrived after the freeze time and are not counted in the score.
- When a later status shows the feed live again and the effective flags no longer include `stale`, the freeze ends: the badges return to live, the freeze label is removed and the DMA is scored at data time again. The generated `c-restore` file drives this step in the demo.

What Scenario C will put on screen, read from `scenarios/scenario_c_stale_pressure/pressure_feed_status.json`:

| DMA | Sensor | Supplied status | `last_live_at` | Flags in the overlay (apply from 2025-12-01 18:00 UTC) |
|---|---|---|---|---|
| `DMA-GUL-014` | `SNS-GUL-14A` | `stale` | 2025-12-01 14:32 UTC, 20:32 UTC+6 | `stale`, `estimated` |
| `DMA-MDP-007` | `SNS-MDP-07B` | `offline` | 2025-12-01 10:05 UTC, 16:05 UTC+6 | `stale` |
| `DMA-DHN-003` | `SNS-DHN-03` | `live` | 2025-12-01 18:00 UTC, 2025-12-02 00:00 UTC+6 | none |

Planned behaviour: `DMA-GUL-014` and `DMA-MDP-007` show degraded badges and "rank frozen" at their `last_live_at` times. `DMA-DHN-003` stays live and unaffected, even though the file sets `global_ingest_status` to `degraded`; that value only drives the banner in the status strip. For `DMA-GUL-014`, the three starter reports `RPT-1001` to `RPT-1003` (16:05 to 16:14 UTC) are later than its freeze time, so the card lists them under "changes since freeze".

## 10. Bangla alert sample

A Bangla alert sample is planned on the evidence card (FN-11, EXP-06). It is produced by a template, rendered from the same fusion record as the card, and returned by `GET /api/v1/queue/{dma_id}` as well. It is labelled as a sample for operators. The Bengali font is bundled, so the text renders with no network.

Illustrative alert, quoted from CLAUDE.md section 9. This is the example from the problem statement, not output of this system. Its figures (7 reports, 18 %, 45 minutes) are examples only, and the wording may vary.

> মোহাম্মদপুরের বেড়িবাঁধ এলাকায় গত ৬ ঘণ্টায় পানির চাপ কম থাকার ৭টি অভিযোগ এসেছে। DMA-GUL-014 এলাকায় রাতে পানির প্রবাহ স্বাভাবিকের চেয়ে ১৮% বেশি। পানির চাপ মাপার সেন্সর থেকে তথ্য আসতে ৪৫ মিনিট দেরি হচ্ছে। তাই এই মূল্যায়নের ওপর আস্থা মাঝারি। পরবর্তী নিরাপদ পদক্ষেপ হলো শব্দ শনাক্তকারী যন্ত্র দিয়ে পাইপে লিক আছে কি না যাচাই করতে মাঠে দল পাঠানো।

Template slots, in the sentence order given by CLAUDE.md:

| # | Sentence | Slots | Source in the fusion record |
|---|---|---|---|
| 1 | Area and reports | Area or landmark; window in hours; report count | `evidence` of the `report_cluster` pattern (landmark, window, count) |
| 2 | Night flow | DMA id; night-flow deviation in % against normal | `dma_id`; the Temporal role's night-flow evidence (% against the DMA's own 28-day baseline) |
| 3 | Data-delay caveat | Delay in minutes | `freshness.pressure.last_live_at` and `as_of` (delay = `as_of` − `last_live_at`), as stated in `caveats[]` |
| 4 | Confidence level | The Bangla word for high, medium or low (মাঝারি = medium in the sample) | `confidence_band` |
| 5 | Safe next step | Fixed phrase per next step | `next_step` |

Rules:

- **A sentence is omitted when its field is missing.** Each sentence is rendered only when its fields exist in the fusion record. For example, a DMA with no report cluster gets no sentence 1, and a DMA with no data-delay caveat gets no sentence 3.
- No number is ever invented or filled with a default (NO-09, AI-09).
- The area slot is filled from the landmark stored in the pattern evidence. A zone code is never turned into a place name (RDM-01).
- The alert template is system text, so the wording rules of section 11 apply to it: it describes a pattern and a verification step, never a verdict.
- **Open:** the template wording needs a review by a native Bangla speaker.

## 11. Wording rules and the lint

Wording that system-generated text will use (GRD-02, GRD-06):

| Use | Never use as a system statement |
|---|---|
| "suspected loss", "needs verification", "unusual pattern" | "theft", "fraud", "illegal", "confirmed leak", "certain" |

Planned display labels:

| Stored value | Shown as |
|---|---|
| `night_flow_uplift` | "Night-flow uplift" |
| `report_cluster` | "Report cluster" |
| `pressure_event` | "Pressure event" |
| `long_open_work_order` | "Long-open work order" |
| `billing_artifact` | "Billing-cycle data artifact" |
| `demand_surge` | "Demand surge (heat)" |
| `review_required` = true | "Needs human review" |
| Work-order type `illegal_connection_review` | "Connection review – needs verification" |

Rules for `illegal_connection_review` (NO-15): it is a review category only. It appears on the case panel under its neutral label, raises no pattern, adds nothing to any score, and is never shown as a finding or verdict. No starter row uses this type.

The lint is a planned automated test:

- It scans all templates and UI copy, including the alert template, and fails if any of the five listed words or phrases appears.
- It covers text the system generates. It does not cover enum keys (so the stored value `illegal_connection_review` is allowed; only its display label is shown) or notes entered by people.
- Human notes are shown as quoted field notes. The Scenario E crew note "Acoustic survey confirmed joint leak; clamped." is a human field finding and is shown as a quotation, not as a system statement.
- The confidence value never exceeds 0.90 (initial value), and the highest band is called "high": the system never claims certainty.

## 12. What the UI deliberately does not have

| Not in the UI | Reason |
|---|---|
| Login | CLAUDE.md does not ask for authentication and allows simplified roles (USR-01). The role switch gives the audit an actor; it is not a security control. Published ports bind to 127.0.0.1 by default. See [ADR 0013](adr/0013-no-authentication-role-switch.md) |
| Chatbot | A chatbot that has nothing to do with the queue is listed as not sufficient (NO-13). Explanations are templates bound to stored values. See [ADR 0009](adr/0009-template-explanations-no-llm.md) |
| Replay or reset buttons | Scenario replay and baseline reset go through the documented `nrwctl` commands, which call the API (SCN-01). The queue shows the result on its next refresh. See [09-scenarios-and-demo.md](09-scenarios-and-demo.md) |
| Basemap | The coordinates are synthetic (RDM-01), and map tiles would need a network at run time (OPS-03). The map shows shapes and markers only |

## 13. Open points and evidence

| Item | State |
|---|---|
| Bangla template wording | **Open:** needs a review by a native Bangla speaker |
| SLA display | **Open:** `sla_hours_remaining` is shown as supplied and is not counted down |
| False-positive mark and rank | **Open:** CLAUDE.md does not say whether a false-positive mark should lower the rank. In this design it does not |
| Screens of the queue, the evidence card and a case transition | Recorded run, 2026-12-04: the pages were saved as rendered HTML from the running stack. Image screenshots were not captured. Queue: [after B and C and the case flow](../ops/evidence/cases/06-queue-page.html), [fallback banner](../ops/evidence/resilience/05-queue-page-fallback.html). Evidence card: [`DMA-DHN-003` after B](../ops/evidence/scenarios/b-04-dhn-003-card.html), [`DMA-GUL-014` after C](../ops/evidence/scenarios/c-05-gul-014-card.html), [status strip after C](../ops/evidence/scenarios/c-06-status-strip.html). Case transition: [`CASE-WO-8831` after assign and acknowledge](../ops/evidence/cases/05-case-page.html) (form results in [ui-transitions](../ops/evidence/cases/02-ui-transitions.txt)), [closed by Scenario E](../ops/evidence/flows/1-08-case-page.html). Ingest log: [invalid file](../ops/evidence/ingest/03-ingest-page.html) |
| Wording-lint result | `tests/test_wording_lint.py` passes (20 tests): every template, the UI module, `app.js` and the explanation, alert, policy, fallback, ranking and transition text, and every page rendered after Scenarios A to E. The same lint function, applied on 2026-12-04 to the 8 saved pages of the recorded run (text inside `<q class="human">` removed), finds no banned word |
