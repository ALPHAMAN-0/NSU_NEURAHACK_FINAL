# Responsible-design note

> **Status:** Built (2026-12-04). The design below is implemented and tested. Results of the recorded run are in
> [`ops/evidence/`](../ops/evidence/) and are linked where a section asked for them; [15](15-requirements-traceability.md) maps every requirement to its tests and evidence.
> **Requirements source:** [`CLAUDE.md`](../CLAUDE.md). IDs in brackets, such as (AI-05), refer to it.

## What this document covers

This is the required responsible-design note (DLV-06). It says where the human review boundaries are, what the system will never do, how it stays honest about what it does not know, how it words its output, how it treats identities and personal data, and which false positives the team expects. It ends with the limits of the design and the open questions.

It does not repeat the rules in full. The fusion policy is in [05-fusion-and-ranking.md](05-fusion-and-ranking.md), the case rules in [06-case-workflow.md](06-case-workflow.md), the screens in [07-operator-ui.md](07-operator-ui.md), the failure behaviour in [10-resilience.md](10-resilience.md) and the data method in [12-data-note.md](12-data-note.md).

All numbers quoted here (caps, bands, weights) are initial policy values, version `policy-0.1.0`. They are not validated. All times are UTC; Bangladesh time is UTC+6 (CNV-03).

| Term | Meaning |
|---|---|
| DMA | District metering area. The Data_Pack has 8 |
| Fusion record | The stored result for one DMA in one ranking run. The queue, the evidence card and the alert sample are all rendered from it |
| `confidence` | A number from 0 to 0.90 that says how sure the system is about one item |
| `review_required` | A true or false value. True means a human must look at the evidence before the item is assigned |
| Degraded | The state of one DMA whose pressure feed is `stale` or `offline`, or whose metric flags include `stale` |
| Data clock (`as_of`) | The latest event time among the stored records. It stands in for "now" |
| System text | Any text the platform writes itself: labels, templates, alerts, messages |

## 1. Purpose

The platform is a decision-support prototype for a water utility control room. It ranks 8 DMAs for investigation and shows the evidence. People decide what happens next.

The problem statement asks for a system that stays "honest about uncertainty when data or models fail" and helps a coordinator "choose the next crew safely, with evidence". This note is the place where the team states, in one document, the lines the design will not cross and the mechanism behind each line. A promise with no mechanism is not listed here.

Three principles guide the design:

1. **The system advises; a human decides.** No output of the system starts an action.
2. **The system says what it does not know.** Stale, missing and conflicting data lower the confidence and are shown, never hidden (CAP-17).
3. **The system describes patterns, not people.** Its unit is the DMA. Its words are "suspected loss", "needs verification" and "unusual pattern" (GRD-02).

## 2. What the system does versus what humans decide

```mermaid
flowchart TB
    subgraph SYS["System: computes and shows"]
        S1["Ingest and validate files"]
        S2["Four roles and the fusion policy"]
        S3["Ranked queue, evidence card, confidence, review flag"]
        S1 --> S2
        S2 --> S3
    end
    subgraph HUM["Humans: decide and act"]
        H1["Coordinator: assign, escalate, close"]
        H2["Crew lead: acknowledge, escalate, close"]
        H3["NRW analyst: validate signal, mark false positive, escalate, close"]
    end
    F1["Work-order update file"]
    AUD["Append-only audit log"]
    S3 -->|"advice only"| H1
    S3 -->|"advice only"| H2
    S3 -->|"advice only"| H3
    H1 --> AUD
    H2 --> AUD
    H3 --> AUD
    F1 -->|"applied as supplied, source recorded"| AUD
```

| Topic | The system will | A human decides |
|---|---|---|
| Patterns | Flag unusual patterns per DMA, from six named types, each with stored evidence and a statement of uncertainty (CAP-02, CAP-12) | Whether the signal is real. The NRW analyst can validate it or mark it as a false positive, with a reason (USR-04) |
| Order of work | Rank the 8 DMAs by a priority score and show the factors behind the score (FN-03) | Which item to act on. The queue recommends an order; it starts nothing |
| Next step | Suggest one of three safe steps, `verify`, `acoustic_survey` or `dma_review`, or no step (CAP-16) | Whether to send a crew, and whether to excavate after verification (EXP-04) |
| Crew capacity | Show which items fit the free crew slots, for example "CREW-N1, slot 1 of 2 – coordinator decides", and "no crew this shift" for the rest (CAP-04) | Which item gets a scarce slot (EXP-04). In the platform, only a coordinator's `assign` creates an assignment |
| Cases | Store each ingested work order as one case. Apply a work-order update file as supplied and audit it with its source | Opening a case, `assign`, `acknowledge`, `escalate`, `close`, and who owns the case (EXP-04, CAP-13) |
| Uncertain items | Label the item "Needs human review", list the reasons, and refuse an `assign` that has no review note (RES-03, CASE-05) | Whether to go ahead, after reading the evidence and writing the review note |
| False positives | List the alternatives it considered on every card (EXP-03). Record the analyst's review in the audit and show the latest review on the queue row and the card | Whether the alert is a false positive (EXP-04, USR-04) |
| Alert text | Render a Bangla alert sample on the evidence card, labelled as a sample for operators (EXP-06) | Any message to a crew or to the public. The design has no function that sends one |
| Network, billing, customers | Nothing. See section 3 | Everything. The platform has no part in it |

The evidence card will carry a panel "What humans still decide" (EXP-04). It lists four decisions, taken from `human_decisions[]` in the fusion record:

- whether to send a crew, and which item gets a scarce slot
- whether to excavate after verification
- whether the alert is a false positive
- who owns the case

### 2.1 How a human decision is recorded

Every human action will be written to an append-only audit log (CASE-04). Each event stores the acting role and operator name, the wall-clock time, the data clock, the reason, a reference to the fusion record the operator saw, the confidence and the review flag at that moment, and the policy and model versions. Rows are only ever inserted. A reset of the baseline keeps the audit log. **Decision:** [ADR 0015](adr/0015-baseline-epochs-keep-audit-append-only.md).

### 2.2 Analyst reviews change nothing by themselves

`validate_signal` and `mark_false_positive` are audit events on the DMA's current alert. They never change a case status, never change a score and never trigger a new ranking run. **Decision:** [ADR 0005](adr/0005-work-orders-stored-as-cases.md). A case that was opened for the alert can then be closed by a person with `resolution_code = false_positive`.

**Open:** CLAUDE.md does not say whether a false-positive mark should lower the rank. In this design it does not; the humans decide.

## 3. What the system never does

CLAUDE.md lists these as MUST NOT items; GRD-03 states NO-06 again as a guardrail. Each row names the design element that enforces the rule, so the rule does not depend on good intentions.

| ID | The system never | Design element that enforces it |
|---|---|---|
| NO-01 | States that use is illegal, or gives a fraud or theft verdict | The design has no customer or account entity; everything is per DMA. None of the six pattern types describes a person. System text follows the wording rules of section 5 and a planned lint checks it. Every card lists alternatives |
| NO-02 | Changes billing or service | Nothing is ever written back to utility systems. Input is files only. Billing data appears only as the ingested `metered_consumption_kl` value, which is read as evidence. No next step is a billing action |
| NO-03 | Controls valves or shuts off supply | The design has no interface to the physical network. `next_step` has exactly three values and none is a valve operation or an excavation. The acoustic step is worded "Acoustic crew – verify before excavation" |
| NO-04 | Shows high confidence on stale or missing data | Every confidence cap sits below the high band (section 4). A planned test checks this for every scenario and with each role disabled in turn |
| NO-05 | Dispatches a crew or moves a case on its own | Only a human request can `assign`, `acknowledge`, `escalate` or `close`. A planned test checks that ingest, fusion and replay code cannot reach the case-transition functions, apart from the file-driven work-order update. The crew plan is advice: it does not reorder the queue and never creates an assignment. Storing a work order as a case is record keeping, not dispatch |
| NO-06, GRD-03 | Automates a punishment | The system produces no penalty, disconnection or enforcement output. It acts on no customer and no account, because it holds none |
| NO-07 | Holds or shows real customer personal data | All Data_Pack data is synthetic. Operator names come from a fixed synthetic list. Free text is never written to logs. See section 7 |
| NO-15 | Presents the work-order type `illegal_connection_review` as a finding | Ingest accepts it as a valid type. It is shown only on the case panel, as "Connection review – needs verification". Its weight in the Hydraulic role is 0: it adds nothing to any score and raises no pattern. A planned test ingests one and checks that no score and no pattern changes |

Notes:

- The file-driven work-order update (Scenario E) is the one case where a status changes without a click in the application. It copies the status, closure time, resolution code and notes that the file supplies, and it is audited with `source = ingest:work_order_update.json`. It never sets `assigned_to` or `owner`.
- No starter row uses `illegal_connection_review`. The four rows in `samples/work_orders.csv` have the types `suspected_leak` (two rows), `pressure_survey` and `meter_audit`. The rule matters for files the team or a judge may supply.
- Under the fallback ranker every item is `review_required`, so a failure of the model service adds human review and never removes it (RES-01).

## 4. Honesty about uncertainty

### 4.1 Three separate answers

The design keeps three values apart and shows all three on every queue row. **Decision:** the weights are fixed and documented, with no learned model, so an operator can read why an item is where it is. See [ADR 0008](adr/0008-fixed-weights-transparent-impact-score.md).

| Value | Question it answers |
|---|---|
| Rank and `priority_score` | Where should we look first? |
| `confidence` | How sure is the system about this item? |
| `review_required` | Must a human confirm before anyone is assigned? |

Confidence does not scale the score. A DMA with weak data can still rank high because its possible impact is high; the confidence and, when it is set, the review flag tell the coordinator how far to trust the item. Both `confidence` and `review_required` are always emitted (AI-06, AMB-03).

### 4.2 Confidence bands and caps

- `confidence` never exceeds 0.90. The system never claims to be fully sure.
- Bands: high is 0.75 and above; medium is 0.50 up to, but not including, 0.75; low is below 0.50.
- Confidence values come from fixed rules. They are not calibrated probabilities (section 9).

| Situation | Cap on `confidence` | Highest band possible |
|---|---|---|
| Fallback ranker in use (model service unavailable) | 0.30 | low |
| Pressure feed `offline` | 0.40 | low |
| Reports spike while metrics stay flat (conflict) | 0.55 | medium |
| Pressure feed `stale`, or metric flags include `stale` | 0.60 | medium |
| Missing or late data: a role unavailable, no pressure sensor, an `estimated` or `interpolated` row, `inflow_kl` missing, or a newest daily row or sensor status more than one day older than `as_of` | 0.70 | medium |

Every cap is below 0.75, so no stale, missing or late input can reach the high band (NO-04, FN-04). A role that is unavailable counts as 0 and the other weights are not rescaled, so a missing role can lower a score and a confidence but can never raise them (RES-05). The rules are in [05-fusion-and-ranking.md](05-fusion-and-ranking.md).

One consequence follows from the data. Only three pressure sensors exist (`SNS-GUL-14A`, `SNS-MDP-07B`, `SNS-DHN-03`). The five DMAs with no sensor cannot reach the high band, and their card says "no pressure telemetry".

### 4.3 `review_required`

`review_required` is true when any of these holds. The reasons are stored in `review_reasons[]` and shown next to the label "Needs human review".

- `confidence` is below 0.50
- the DMA is degraded
- a conflict rule fired
- a role is unavailable (a gap)
- the fallback ranker is in use
- a billing artifact is present

Low-confidence items go to human review and are never dispatched automatically (CASE-05, RES-03). An `assign` on a `review_required` item is refused unless it carries a review note. The server checks the flag against the latest ranking at the time of the request. The note, the confidence and the flag are stored in the audit event.

### 4.4 Degraded mode, per DMA

When pressure data stops updating, the UI has to admit what it does not know (CAP-17). The design does this per DMA, not globally (RES-06).

| What the operator sees | Where it comes from |
|---|---|
| A freshness badge per feed (metrics, pressure): live, stale, offline or none, with the last live time | `freshness` in the fusion record |
| "rank frozen `<frozen_at>`", in UTC and UTC+6 | The DMA's score is computed as of the freeze time, from records observed up to then. **Decision:** [ADR 0014](adr/0014-rank-freeze-score-as-of-freeze-time.md) |
| The last known readings, with their own observation times | A flags-only overlay never changes a stored reading or its timestamp |
| A list of changes since the freeze that are not counted in the score | `frozen.changes_since_freeze[]` |
| A caveat with the feed timestamps, a capped confidence and "Needs human review" | The `degraded_feed` rule |

From the Scenario C file: `SNS-GUL-14A` is `stale` with `last_live_at` 2025-12-01T14:32:00Z, `SNS-MDP-07B` is `offline` with 2025-12-01T10:05:00Z, and `SNS-DHN-03` is `live`. The file also sets `global_ingest_status` to `degraded`. In the design that value drives a banner only. It never changes the confidence of any DMA, so `DMA-DHN-003` keeps its normal treatment.

Other states that are shown, never hidden (CAP-08):

| State | Planned text |
|---|---|
| Model service unavailable | "Model service unavailable – fallback ranking – every item needs human review" |
| No next step under the fallback ranker | "Not assessed – model service unavailable" |
| One role unavailable | The gap is named on the queue row, on the card and in `/health` |
| Stored data newer than the ranking | "recompute pending" |
| Page cannot reach the server twice in a row | "Connection lost – data shown is from `<snapshot time>`" |

The header shows "Data time" (`as_of`) and "System time" separately, because the data is dated 2025 and the demo runs later. See [ADR 0006](adr/0006-data-clock-as-of.md).

### 4.5 Baseline mix and assumptions shown

The starter data has four days of metrics for three DMAs and one day for the other five. The design extends it with generated rows (EXP-05). An honest card must say so.

- Evidence text states the baseline mix from the rows actually used and names any excluded row. Planned form, for `DMA-GUL-014` on 2025-12-01: "28-day baseline: 25 generated days + 3 starter days".
- Generated days are marked in the UI. **Decision:** generated rows carry the label `row_origin = generated`. See [ADR 0010](adr/0010-row-origin-label-for-generated-rows.md).
- The share of generated rows in the baseline lowers the Temporal role's confidence.
- Every default used in place of a missing input is written to `assumptions[]` and shown on the card. Examples: no open work order, a missing `sla_hours_remaining`, a missing `priority_hint`.
- The NRW band is always shown as a range and called an estimate.
- SLA hours are shown as "SLA as supplied"; the design does not count them down (**Open**).
- With fewer than 7 usable baseline rows the Temporal role returns score 0 and the caveat "insufficient baseline".

The method and its limits are in [12-data-note.md](12-data-note.md).

## 5. Wording rules and the scope of the lint

System text will use careful words (GRD-02) and will make no theft-proof claim (GRD-06, PDC-12).

| System text uses | System text never uses as its own statement |
|---|---|
| "suspected loss", "needs verification", "unusual pattern" | "theft", "fraud", "illegal", "confirmed leak", "certain" |

Display rules:

- `review_required` is shown as "Needs human review".
- The work-order type `illegal_connection_review` is shown as "Connection review – needs verification" (NO-15).
- The pattern `billing_artifact` is shown as "Billing-cycle data artifact". It is never worded as a suspected loss.
- A zone code such as `GUL` or `MDP` is never expanded into a place name. The codes are invented (RDM-01).

The lint is a planned automated test that fails when one of the five listed words or phrases appears.

| Text | Checked by the lint | Why |
|---|---|---|
| Templates and UI copy, including the evidence card and the Bangla alert template | Yes | This is text the system generates |
| Enum keys, such as the stored value `illegal_connection_review` | No | Ingest must accept the value as supplied. Only its display label is shown |
| Notes entered by people: crew notes, review notes, close notes | No | A human field finding is not a system claim. It is shown as a quoted note |

Example of a human note: the Scenario E update file carries the crew note "Acoustic survey confirmed joint leak; clamped." The design shows it as a quoted field note from the crew. The system does not repeat it as its own statement.

The full label table is in [07-operator-ui.md](07-operator-ui.md).

## 6. Explanations bound to stored data

An explanation must not invent a reading (NO-09).

**Decision:** explanations are deterministic templates filled only from stored fusion-record fields. No LLM is used. See [ADR 0009](adr/0009-template-explanations-no-llm.md).

| Rule | Effect |
|---|---|
| One source | The queue row, the evidence card and the Bangla alert sample are rendered from the same fusion record |
| A sentence needs its fields | Each sentence is rendered only when its fields exist in the fusion record. A missing field removes the sentence; it is never filled with a default number |
| Patterns carry their evidence | Each entry in `patterns[]` has an `evidence` object made of stored values |
| Rules leave a trace | Each fired policy rule is written to `policy_trace` with the stored values it used. The card shows the trace |
| Colours and badges are data | Every colour and badge comes from a real fusion-record value |
| The record is kept | Fusion records are kept for every ranking run and never overwritten. An audit event points to the record the operator saw (`evidence_ref`) |
| Versions are stamped | `policy_version` and `model_version` are on every fusion record and every audit event |

GRD-04 says that LLM text must cite evidence fields or be labelled generic guidance. The design has no LLM text, so the rule is met by construction: every sentence is a template whose slots are evidence fields (AI-09). If an LLM were added later, GRD-04 would apply to its output. That is not planned.

The validation answer key never reaches an explanation or a score. `ground_truth_tag` is dropped at ingest and stored nowhere in the running system (NO-08). See [ADR 0011](adr/0011-ground-truth-tag-dropped-at-ingest.md).

Planned shape of the evidence card lines. Values in angle brackets are slots filled from the fusion record:

```text
PRIORITY CASE: <dma_id> | Rank #<rank>
Pattern: <labels of patterns[]>
Evidence: <stored values from each pattern's evidence, with the baseline mix>
Impact: NRW band <low>-<high> kL/day (estimate); <site_type> within <distance_m> m of the DMA centroid
Next step: <label of next_step>
Caveat: <caveats[], with feed timestamps and "rank frozen <frozen_at>" when degraded>
```

The card shows the confidence (a number `<0-0.90>` and a band, low, medium or high) and, when set, "Needs human review" with its reasons next to these lines.

## 7. Synthetic identities and personal data

### 7.1 The data

- All Data_Pack data is synthetic. Its README says that IDs, zone codes, coordinates and polygons are invented and do not map to real utility assets (RDM-01). The planned demo loads only the Data_Pack and two small generated files (GRD-01, NO-07).
- `samples/citizen_reports.csv` has no column for a reporter's name, phone number or account. Its columns are `report_id`, `ts`, `channel`, `text`, `language`, `landmark`, `dma_id_hint`, `lat`, `lon`, `duplicate_of`.
- Crews are teams (`crew_id`, `crew_name`). Work orders name a role (`assignee_role`), not a person.
- The design has no customer or account entity.

Personal data could still arrive in free text or in coordinates, for example in a file that someone else supplies. The design treats these fields with care:

| Field | Shown to operators in the UI | Written to logs or error responses |
|---|---|---|
| Report `text` | Yes, as text | Never |
| Work-order `notes`, review notes | Yes, as quoted notes | Never |
| Landmarks | Yes | Never |
| Coordinates | DMA centroids and critical sites, as map markers labelled "synthetic coordinates" | Never |
| A rejected ingest row | Row number, field and reason code only | Reason code and row number only. Neither the raw row nor the offending value is stored or logged |

### 7.2 Redaction in logs (OPS-09)

- One filter sits on the log handler, so redaction does not depend on each call site.
- Free-text fields and coordinates are never logged. Phone-number and e-mail patterns are masked in any other string.
- Exception text is not logged, only the exception class.
- An error response never repeats an input value. It carries the field path and a reason code.
- Log lines for case transitions and analyst reviews carry no free text.
- A planned test sends a report that contains a marker string and a phone number through every route and through a failing role. It checks that neither appears in any log line or error response. Result: `tests/test_observability.py::test_marker_and_phone_never_logged_or_echoed` passes. It sends a marker, two Bangladesh phone-number forms (`017…`, `+880…`) and an e-mail address through the ingest, case, review, replay, reset and lookup routes, the UI forms and a Citizen role that raises an exception holding the marker; none of them appears in any log line or in any of the error bodies (the test asserts that at least 15 refusals happened), and the role failure is logged with its exception class only. The filter itself is tested by `tests/test_skeleton.py::test_pii_filter_drops_text_and_masks_phone_and_email`.

Details are in [11-deployment-observability-load-test.md](11-deployment-observability-load-test.md).

### 7.3 Operator identities: the fixed list and its limit

**Decision:** there is no login. A role switch selects one of three UI roles (coordinator, crew lead, NRW analyst) and a synthetic operator name. CLAUDE.md allows simplified roles (USR-01). See [ADR 0013](adr/0013-no-authentication-role-switch.md).

- The operator name must be one of a fixed list of synthetic names. Any other value is refused and nothing is written. The actor field of the audit therefore cannot hold a real person's name typed during a demo (GRD-01, NO-07).
- The role and the name are sent with every human action, so every audit event for a human action has an actor.
- Events that come from a file or from the system itself have empty actor fields and a `source` that says where they came from.
- **Open:** the names on the list are not chosen yet. The rule for choosing them is fixed: invented names that belong to no real person.

The limitation, stated plainly:

- The actor is **self-declared, not verified**. The audit records who the operator said they were, not who they were.
- The role check on each action (for example, only a coordinator may `assign`) is a consistency check. It is not a security control.
- Anyone who can reach the published port can read all data and call every endpoint under any listed name. For this reason the ports bind to 127.0.0.1 by default. Setting `BIND_ADDRESS=0.0.0.0` is only for a closed demo network.

## 8. False positives we expect and how the design handles each

A false positive here is an alert that looks like a suspected loss but has another cause. The Data_Pack contains several on purpose. The team documents them openly (GRD-05) instead of presenting the ranking as always right. Where each appears in the data is described in more detail in [12-data-note.md](12-data-note.md).

### 8.1 Billing spike

- **In the data:** `DMA-DHN-003` on 2025-11-30 (metered 520.8, inflow 391.5, apparent loss −129.3, flag `billing_batch`). Scenario A: `DMA-JTR-002` on 2025-12-02 (metered 612.0, inflow 462.0, apparent loss −150.0).
- **Why it can mislead:** metered consumption jumps while inflow does not move. This is a billing-cycle artifact, not a leak (Q-07, RDM-07).
- **What the design does:** raises the pattern `billing_artifact` from the signature (the `billing_batch` flag with negative apparent loss), never from a hard-coded DMA. The pattern adds nothing to the score. Evidence derived from metered consumption is excluded, the Temporal confidence is halved, the item needs human review, and the next step is `dma_review` unless `night_flow_uplift` is also present. Open work orders and impact still count.
- **What the operator sees:** "Billing-cycle data artifact", marked as a supported alternative on the card (CAP-14).
- **What can still go wrong:** a real loss that starts on a billing day is harder to see in the metered figures. The night-flow evidence is still used.

### 8.2 Demand surge (heat)

- **In the data:** `DMA-MDP-007` on 2025-11-29 in the starter rows, and its 2025-12-03 row in Scenario D.
- **Why it can mislead:** consumption and inflow rise together. A rule that looks only at inflow would see a rise (RDM-08).
- **What the design does:** raises `demand_surge` when both rise and night flow stays flat. It adds nothing to the score and is not a suspected loss by itself. A pressure event on a surge day counts as weaker evidence. When night flow is also up, both causes are reported and the night-flow evidence stands.
- **What the operator sees:** "Demand surge (heat)" as a supported alternative; in Scenario D, a card that names both causes.
- **What can still go wrong:** the thresholds are initial values. A slow loss that starts during a hot spell could be read as demand alone until night flow moves.

### 8.3 Duplicated or viral reports

- **In the data:** Scenario B has 10 reports from 17:00Z to 17:18Z on 2025-12-01, all with the landmark "Dhanmondi 27". 8 come from `social`, 1 from `app` and 1 from `call_center`. Only 4 carry `duplicate_of`, all pointing to `RPT-B-0001`. The 18:00Z check row for `DMA-DHN-003` shows night flow 12.4 kL/h, the same as its starter row for that day.
- **Why it can mislead:** many copies of one post look like many independent complaints (CAP-03).
- **What the design does:** groups duplicates by explicit link and by similarity, across Bangla, English and Banglish. `social` reports weigh half. The Citizen term has the smallest weight, so reports alone can add at most 15 of 100 points. A report spike with flat metrics fires the conflict rule: next step `verify`, lower Hydraulic confidence, a capped confidence and human review (AI-05, SCN-B5).
- **What the operator sees:** raw count next to distinct count, the duplicate groups, the channel mix, and the conflict in the fusion trace.
- **What can still go wrong:** a real outage reported mostly on social media gets a low Citizen score. It still gets the `verify` step and a human look. On the `social` channel, separate posts with the same complaint in the same DMA within 60 minutes are grouped as one.

### 8.4 Stale or offline sensor

- **In the data:** Scenario C (values in section 4.4), with flags-only overlays at 18:00Z for `DMA-GUL-014` (`stale`, `estimated`) and `DMA-MDP-007` (`stale`).
- **Why it can mislead:** an old reading can be taken for a current one, in either direction.
- **What the design does:** per-DMA degraded mode. The score is frozen as of the feed's last live time (the UI calls this "rank frozen"), confidence is capped below the high band, the item needs human review, and the last known readings stay on screen with their own timestamps (RES-06, NO-04). Other DMAs are scored as usual.
- **What the operator sees:** freshness badges, "rank frozen `<time>`", the caveat, and the list of changes since the freeze.
- **What can still go wrong:** a frozen score ignores newer evidence on purpose. The operator has to read the list of changes since the freeze. The frozen DMA's position can still move as the other DMAs are re-ranked around it.

### 8.5 Ambiguous location

- **In the data:** the README warns that text such as "Mirpur" alone should be flagged for review, not guessed. The gazetteer has "Mirpur-10" for `DMA-MDP-007` and "Mirpur-12" for `DMA-MDP-019`. In the Scenario B burst, 3 reports have no `dma_id_hint` and 7 have no coordinates; all 10 carry the landmark "Dhanmondi 27", which the gazetteer lists for `DMA-DHN-003`.
- **Why it can mislead:** a guessed DMA would add a complaint to the wrong area and could build a report cluster that is not there.
- **What the design does:** a report counts toward **no** DMA when no location step yields a DMA, when one step yields more than one, or when two steps disagree (RDM-11, Q-06). It is marked `needs_review`.
- **What the operator sees:** the panel "Reports needing location review" on the queue page, with the candidate DMAs.
- **What can still go wrong:** real complaints with a vague location do not count until a person reads them. A report whose only location clue is wrong is still attributed to that DMA. The gazetteer is not complete.

### 8.6 Synthetic flat baseline

- **In the data:** the planned 224 generated rows (28 days for each of 8 DMAs). They are stable on purpose: no weekly pattern, no season.
- **Why it can mislead:** on a real network a normal weekday or seasonal change would look like a deviation against a flat history. For the five DMAs with one starter day, the whole baseline is anchored on that single day.
- **What the design does:** lowers the Temporal confidence as the generated share of the baseline grows, states the baseline mix in the evidence text, and marks generated days in the UI (section 4.5).
- **What the operator sees:** for example "28-day baseline: 25 generated days + 3 starter days".
- **What can still go wrong:** a percentage against this baseline is a deviation from an assumed-stable history. It is not a deviation from observed behaviour.

### 8.7 Recording a false positive in the application

The NRW analyst can mark an alert as a false positive with a reason and a note (USR-04). The reasons are `billing_spike`, `demand_surge`, `duplicate_reports`, `sensor_or_data_fault` and `other`. The list has no dedicated code for an ambiguous location or a baseline effect; `other` with a note covers them. The mark is stored in the audit history with a reference to the fusion record the analyst saw. See [06-case-workflow.md](06-case-workflow.md).

## 9. Limitations, stated honestly

1. **Nothing is built or measured yet.** Every statement in this note is a design intention.
2. **The numbers are initial values.** Weights, caps and thresholds are version `policy-0.1.0`. They are to be fixed before the validation run and are not validated.
3. **Confidence is not a probability.** It is a rule-based number with caps. A confidence of 0.60 does not mean a 60 % chance of a loss.
4. **The data is synthetic and small.** Validation on it can show that the rules are consistent with the pack. It cannot show accuracy on a real network ([12-data-note.md](12-data-note.md)).
5. **The actor is self-declared.** There is no authentication, so the audit is a record of declared actions, not proof of identity (section 7.3).
6. **The review note is free text.** The design checks that a note is present. It cannot check that the reviewer read the evidence.
7. **The lint matches listed words.** It cannot judge the meaning of a sentence, and it does not cover notes entered by people.
8. **Redaction covers logs and error responses only.** Operators see report text and notes in the UI, and the audit export contains the notes people typed. Outside the free-text fields, only phone-number and e-mail patterns are masked.
9. **High confidence will be rare, and the review flag may be frequent.** Five DMAs have no pressure sensor and cannot reach the high band, although that alone does not set the review flag. If almost every row needs review, the flag loses meaning. The tuning goal is that a live DMA whose roles agree can reach high confidence.
10. **A false-positive mark does not change the rank** (section 2.2, **Open**).
11. **Impact is approximate.** Distance is measured to the DMA centroid, because the place of a suspected loss is not known. The NRW band is an estimate.
12. **The crew plan covers one night.** Crew data ends at 2025-12-02T02:00:00Z. Starter work orders do not consume crew slots in the plan (**Open**).
13. **The Bangla alert wording is not yet reviewed by a native speaker** (**Open**).

The full list of assumptions and limits for the whole project is in [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md).

### 9.1 Planned checks behind this note

| Check | Covers | Result |
|---|---|---|
| Wording lint over templates and UI copy | GRD-02, GRD-06, PDC-12 | Passes: `tests/test_wording_lint.py` (20 tests) over every template, the UI module, `app.js`, the explanation, alert, policy, fallback, ranking and transition text, and every page rendered after Scenarios A to E. The same lint finds no banned word in the 8 pages saved by the recorded run (2026-12-04) |
| No degraded, gapped or late item in the high band, for every scenario and with each role disabled in turn | NO-04 | Passes: `tests/test_fusion.py::test_no_high_band_with_gap_degraded_or_late` (35 cases: baseline, B, C, B+C, A, D, E, each with no role and with each role disabled). In the recorded run (2026-12-04) every degraded, gapped or fallback item was low or medium: Scenario C 0.60 and 0.40, Citizen role down at most 0.70, fallback 0.30 ([C](../ops/evidence/scenarios/c-02-queue.txt), [role down](../ops/evidence/resilience/13-queue-role-down.txt), [fallback](../ops/evidence/resilience/04-queue-fallback.txt)) |
| Ingest, fusion and replay code cannot reach the case-transition functions | NO-05 | Passes: `tests/test_api.py::test_no_auto_dispatch_code_path` (no module in `nrw/ingest`, which holds the replay code, `nrw/fusion` or `nrw/intelligence` imports `nrw.cases.transitions`). `tests/test_scenarios.py::test_scn_b3_verification_first_and_no_assignment` checks that Scenario B creates no assignment |
| Ingesting an `illegal_connection_review` work order changes no score and no pattern | NO-15 | Passes: `tests/test_roles.py::test_illegal_connection_review_changes_no_score_or_pattern` (all four role scores and patterns unchanged); `tests/test_ingest.py::test_illegal_connection_review_type_accepted` (the enum value is accepted and stored as a case) |
| Marker string and phone number never appear in a log line or an error response | OPS-09 | Passes: `tests/test_observability.py::test_marker_and_phone_never_logged_or_echoed` (section 7.2) |
| UPDATE and DELETE on the audit table are both refused | CASE-04 | Passes: `tests/test_ingest.py::test_history_tables_are_append_only`, which also covers the reject log and the batch table. In the recorded run the audit export holds 21 events from epochs 1 to 8, every epoch that existed when it was taken, because a reset keeps the audit ([export](../ops/evidence/audit/audit-all-epochs.csv)) |

## 10. Open questions for the team

| # | Question | Current design |
|---|---|---|
| 1 | Should a false-positive mark by the analyst lower the rank of that DMA? | **Open.** It does not. The mark is shown on the queue row and the card |
| 2 | Which names go on the fixed list of synthetic operators? | **Open.** Not chosen yet. They must be invented names |
| 3 | Who reviews the Bangla alert template? | **Open.** A native Bangla speaker is needed |
| 4 | Should `sla_hours_remaining` count down as the data clock moves? | **Open.** It is used as supplied and labelled "SLA as supplied" |
| 5 | Should starter work orders consume crew slots in the crew plan? | **Open.** Only assignments made in the platform do |
| 6 | How does the lint match its word list? The list contains "certain", and system text also needs words such as "uncertainty" | **Open.** The matching rule is to be fixed when the lint test is written |
