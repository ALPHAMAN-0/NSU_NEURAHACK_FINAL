# Case workflow and audit trail

> **Status:** Built (2026-12-04). The design below is implemented and tested. Results of the recorded run are in
> [`ops/evidence/`](../ops/evidence/) and are linked where a section asked for them; [15](15-requirements-traceability.md) maps every requirement to its tests and evidence.
> **Requirements source:** [`CLAUDE.md`](../CLAUDE.md). IDs in brackets, such as (AI-05), refer to it.

## What this document covers

A case is the platform's record of one investigation item that a human owns. This document describes the planned case model, its statuses and transitions, who may do what, the guards that keep every dispatch decision with a human, the analyst's signal reviews, the append-only audit log, the way Scenario E closes a case, and the planned demo walk-through on `CASE-WO-8831`.

Thresholds quoted here are initial policy values (version `policy-0.1.0`). They are not validated. Ranking is described in [05-fusion-and-ranking.md](05-fusion-and-ranking.md), the screens in [07-operator-ui.md](07-operator-ui.md) and the endpoints in [08-api.md](08-api.md).

Terms used below:

| Term | Meaning |
|---|---|
| Case | The platform's human-owned record for one investigation item |
| Owner | The role that owns the case now (field `owner`) |
| Sent to | The role, and the crew when one was chosen, that the case was assigned to (field `assigned_to`) |
| UI role | The acting role chosen in the role switch: coordinator, crew lead or NRW analyst |
| Data clock (`as_of`) | The latest event time in the stored data; see [ADR 0006](adr/0006-data-clock-as-of.md) |
| Snapshot | The result of one ranking recompute: one fusion record per DMA |
| Epoch | One baseline load. `reset-baseline` starts a new one; see [ADR 0015](adr/0015-baseline-epochs-keep-audit-append-only.md) |
| `review_required` | The flag fusion sets when a human must confirm first. Shown as "Needs human review" |

## 1. What a case is and how it relates to work orders

**Decision:** every ingested work order is stored as exactly one case. See [ADR 0005](adr/0005-work-orders-stored-as-cases.md).

- The case id is `CASE-<wo_id>`, for example `CASE-WO-8831`.
- There is one record and one status. Nothing has to be kept in sync between a "work order" and a "case".
- Storing a work order as a case is record keeping. It is not dispatch (NO-05).
- An operator can also open a case for a DMA that has no non-closed case. Its id is `CASE-OP-<epoch>-<n>`, its status is `open`, and the event is audited as `case_opened`. This is needed because only 4 of the 8 DMAs in `samples/work_orders.csv` have a work order. Without it, a highly ranked DMA with no work order could never be assigned (CAP-04, CASE-02, USR-03).
- Nothing is ever written back to utility systems.
- A case record holds no customer or account identifier. The platform produces no penalty, disconnection or enforcement output (NO-06).

Planned baseline cases, from `samples/work_orders.csv` (4 rows):

| Case | DMA | Type | Status | `priority_hint` | `sla_hours_remaining` | `assignee_role` in the file | Owner | Sent to |
|---|---|---|---|---|---|---|---|---|
| `CASE-WO-8831` | `DMA-GUL-014` | `suspected_leak` | `open` | `high` | 36 | `crew_lead_night` | `crew_lead_night` | `crew_lead_night` |
| `CASE-WO-9012` | `DMA-MDP-007` | `pressure_survey` | `assigned` | `medium` | 72 | `zone_engineer_mirpur` | `zone_engineer_mirpur` | `zone_engineer_mirpur` |
| `CASE-WO-9100` | `DMA-DHN-003` | `meter_audit` | `open` | `low` | 120 | literal `null` | `control_room_coordinator` (default) | not set |
| `CASE-WO-9155` | `DMA-JTR-002` | `suspected_leak` | `open` | `medium` | 48 | literal `null` | `control_room_coordinator` (default) | not set |

The file writes a missing `assignee_role` as the literal string `null`. Ingest treats it as missing, not as a role (Q-05).

The work-order type `illegal_connection_review` is a valid value in the schema. No starter row uses it. If one is ingested, the case panel shows it only under the neutral label "Connection review – needs verification". It is a review category, never a finding (NO-15).

## 2. Fields; owner versus sent to

| Group | Fields | Notes |
|---|---|---|
| Platform fields | `case_id`, `epoch`, `dma_id`, `source` (`work_order` / `operator`), `status`, `owner`, `assigned_to`, `opened_by`, `opened_at`, `updated_at` | `owner` is a role. `assigned_to` is a role, plus a `crew_id` when a crew was chosen |
| Work-order fields | `wo_id`, `type`, `priority_hint`, `sla_hours_remaining`, `assignee_role`, `closed_at`, `resolution_code`, `notes` | Kept exactly as supplied. The starter CSV has no `closed_at`, `resolution_code` or `notes` columns, so these start as null |

Every case has an owner and a status at all times (CASE-01, CAP-13). A transition that would leave `owner` empty is refused.

**Decision:** when a work order has no `assignee_role`, the owner defaults to `control_room_coordinator`, and the default is written to the audit as `owner_defaulted`. See [ADR 0005](adr/0005-work-orders-stored-as-cases.md) and [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md).

Owner and sent-to are two separate fields, because USR-03 asks the UI to show both:

| Moment | `owner` | `assigned_to` (sent to) |
|---|---|---|
| Case created from a work order | The work order's `assignee_role`; otherwise `control_room_coordinator` | The work order's `assignee_role` when present (role only, no crew) |
| Case opened by an operator | The opening operator's role | Empty until an `assign` (design reading) |
| `assign` | Not changed | Set to the chosen role, and crew if one was chosen |
| `acknowledge` | Becomes the role in `assigned_to` | Not changed |
| `escalate` | Becomes `escalated_to` | No change listed in the design |
| `close` | Not changed | No change listed in the design |
| Work-order update from a file | Never changed | Never changed |

So "sent to" answers "who was asked to act", and "owner" answers "who holds the case now". They differ between `assign` and `acknowledge`, and after an `escalate`.

The case page shows four things together: sent to, owner, next step and status (USR-03). The next step is not a case field. It is read from the DMA's fusion record in the latest snapshot and joined at read time; see [05-fusion-and-ranking.md](05-fusion-and-ranking.md).

## 3. Statuses and transitions

**Decision:** the statuses are the work-order schema's own five values: `open`, `assigned`, `in_progress`, `closed`, `escalated`. See [ADR 0005](adr/0005-work-orders-stored-as-cases.md).

The workflow is assign → act → resolve or escalate, with the status visible on the queue row and the case page (FN-05, CASE-02). The actions are assign, acknowledge, escalate and close, and every one is audited (CAP-06).

| Action | From | To | Who (UI role) | Required input | Effect |
|---|---|---|---|---|---|
| `assign` | `open`, `escalated` | `assigned` | coordinator | `assigned_to`; a review note when the item is `review_required` | `assigned_to` is set ("sent to"). `owner` is not changed. Assigning to a crew is refused if the crew is not available, not on shift at `as_of`, or already at `max_jobs_per_shift` |
| `acknowledge` | `assigned` | `in_progress` | crew lead | none | The crew lead accepts the case and work starts. `owner` becomes the role in `assigned_to`. This is the "act" step |
| `escalate` | `open`, `assigned`, `in_progress` | `escalated` | any role | `reason`, `escalated_to` (a role) | `owner` becomes `escalated_to` |
| `close` | any status except `closed` | `closed` | crew lead, coordinator, analyst | `resolution_code` (`leak_repaired`, `no_leak_found`, `false_positive`, `other`); optional notes | `owner` is not changed |
| work-order update (file) | any | the update's `status` | source `ingest:<file>` | none | Merged by `wo_id`. Sets status, `closed_at`, `resolution_code`, `notes`. Never changes `owner`, `assigned_to` or `assignee_role` (SCN-E1, SCN-E2) |

Human transitions:

```mermaid
stateDiagram-v2
    state "open" as Open
    state "assigned" as Assigned
    state "in_progress" as InProgress
    state "escalated" as Escalated
    state "closed" as Closed

    [*] --> Open: case created
    Open --> Assigned: assign
    Escalated --> Assigned: assign
    Assigned --> InProgress: acknowledge
    Open --> Escalated: escalate
    Assigned --> Escalated: escalate
    InProgress --> Escalated: escalate
    Open --> Closed: close
    Assigned --> Closed: close
    InProgress --> Closed: close
    Escalated --> Closed: close
```

Notes on the diagram:

- It shows human actions only. No human action leaves `closed`.
- A case made from a work order starts in the status the file carries. `WO-9012` arrives as `assigned`.
- A work-order update from a file is not drawn. It is applied as supplied, from any status to the update's status. Scenario E moves `WO-8831` from `open` straight to `closed` (section 9).

Each completed case action (open, `assign`, `acknowledge`, `escalate`, `close`, a file-driven work-order update) is followed by one ranking recompute, because non-closed work orders and crew slots feed the ranking. See [ADR 0006](adr/0006-data-clock-as-of.md).

## 4. Who can do what

**Decision:** there is no login. A role switch selects one of three UI roles and a synthetic operator name from a fixed list. The choice decides which actions are offered and is sent with every action, so the audit has an actor (USR-01). It is not a security control. See [ADR 0013](adr/0013-no-authentication-role-switch.md).

| Action | Coordinator | Crew lead | NRW analyst |
|---|---|---|---|
| `assign` | yes | no | no |
| `acknowledge` | no | yes | no |
| `escalate` | yes | yes | yes |
| `close` | yes | yes | yes |
| `validate_signal`, `mark_false_positive` (section 7) | no | no | yes |

Opening a case for a DMA is available to an operator; the design sets no role limit for it (see section 11).

How this serves each user's need from CLAUDE.md section 7 (USR-02):

| User | Need | Served in the case workflow by | Rest of the need |
|---|---|---|---|
| Control room coordinator | Assign cases | `assign`, with the crew check and the review note | Ranked priorities and confidence: [05-fusion-and-ranking.md](05-fusion-and-ranking.md), [07-operator-ui.md](07-operator-ui.md) |
| Crew / leak detection lead | Update status | `acknowledge`, `close`, `escalate` | Why this site and where: the evidence card in [07-operator-ui.md](07-operator-ui.md) |
| NRW analyst | Validate signals, document false positives | `validate_signal`, `mark_false_positive`; `close` with `false_positive` | Written false-positive cases: [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md) |

## 5. Guards

All guards run on the server. The UI only hides actions that would be refused.

| Guard | Rule | Result when it fails |
|---|---|---|
| Human actions only | Only a human request can `assign`, `acknowledge`, `escalate` or `close`. The transition table guards human actions; a file-driven work-order update is applied as supplied and always audited with its source | No code path exists (section 6) |
| Role check | The acting UI role must be one the table allows for the action. This is a consistency check, not authentication | HTTP 403; nothing written |
| Invalid transition | The action must be allowed from the case's current status. Examples of refused requests: `acknowledge` on an `open` case, `assign` on an `in_progress` case, any action on a `closed` case | HTTP 409; nothing written |
| Review note | Assigning a `review_required` item needs a review note. The request carries the `snapshot_id` the page showed. The server checks the flag against the latest snapshot at the time of the request | Refused; nothing written |
| Crew availability and capacity | Assigning to a crew is refused unless the crew's `status` is `available`, its shift contains `as_of`, and it has fewer non-closed cases assigned to it through the platform than `max_jobs_per_shift` | Refused; nothing written. The API conventions list 409 for a crew at capacity |
| Owner never empty | A transition that would leave `owner` empty is refused, for example an `escalate` with no `escalated_to` | Refused; nothing written |
| Actor name | `actor_name` must be one of the fixed list of synthetic operator names (NO-07, GRD-01) | Refused; nothing written |

The review note and the crew check are mechanisms CLAUDE.md does not name. Each exists only to meet a requirement: the review note for RES-03 and CASE-05, the crew check for CAP-04. Both are listed in [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md).

More on the crew check:

- It calls the same function as the crew plan in the ranking step, so the queue and the `assign` guard cannot disagree. See [05-fusion-and-ranking.md](05-fusion-and-ranking.md).
- Crews are identified by `crew_id`, never by role. In `samples/crews.csv`, `CREW-N1` and `CREW-N2` share `assignee_role = crew_lead_night`.
- From the file: `CREW-N1` is `available`, type `acoustic_survey`, shift 2025-12-01T16:00:00Z to 2025-12-02T02:00:00Z, `max_jobs_per_shift` 2. `CREW-N2` is `busy`. `CREW-D1`, `CREW-D2` and `CREW-D3` are `off_shift`.
- Only assignments made in the platform count against a crew's capacity. A closed case no longer counts.

When the datastore cannot be written, the platform is in read-only mode: every action button is disabled and writes are refused with HTTP 503. See [10-resilience.md](10-resilience.md).

## 6. No automatic dispatch

The platform never assigns, dispatches or closes on its own (NO-05). Low-confidence items go to human review (CASE-05, RES-03). The design guarantees this in several independent ways:

| Guarantee | How |
|---|---|
| No code path | Ingest, fusion and replay code cannot reach the case-transition functions, apart from the file-driven work-order update. A test checks this (`test_no_auto_dispatch_code_path`, passes) |
| The file-driven update only records | It copies the status, `closed_at`, `resolution_code` and `notes` supplied in the file. It never sets `assigned_to` or `owner`, and it is always audited with `source = ingest:<file>` |
| A stored work order is a record | Creating a case from a work order sends nothing to anyone |
| The crew plan is advice | It is shown next to the rank, for example "CREW-N1, slot 1 of 2 – coordinator decides". It does not reorder the queue and never creates an assignment |
| Review flag | An item is `review_required` when any of these holds: confidence below 0.50 (initial value), a degraded feed, any conflict, any gap, the fallback ranker in use, or a billing artifact present. It is labelled "Needs human review" |
| Review note | A `review_required` item can only be assigned with a review note. The note, the confidence and the review flag at that moment are stored in the audit event |
| Fallback ranker | When the model service is unavailable, every item is `review_required`, so every assignment needs a note |
| Analyst reviews change nothing | A review never changes a case status or a score (section 7) |
| Every human action has a named actor | Each human action carries a UI role and an operator name and is written to the audit |
| Nothing leaves the platform | No command goes to a crew system, the network, billing or a customer account (NO-06) |

The evidence card lists what humans still decide: whether to send a crew and which item gets a scarce slot, whether to excavate after verification, whether the alert is a false positive, and who owns the case. See [13-responsible-design-note.md](13-responsible-design-note.md).

## 7. Analyst signal reviews

The NRW analyst can validate a signal and mark an alert as a false positive in the application, with a reason (USR-04).

| Action | Required input | Audit event |
|---|---|---|
| `validate_signal` | A note | `signal_validated` |
| `mark_false_positive` | A reason (`billing_spike`, `demand_surge`, `duplicate_reports`, `sensor_or_data_fault`, `other`) and a note | `false_positive_marked` |

**Decision:** a review is an audit event on the DMA's current alert. It is not a case transition. See [ADR 0005](adr/0005-work-orders-stored-as-cases.md).

- The event references the fusion record the analyst saw and, when the DMA has a non-closed case, that case. For a DMA with no case, `case_id` is null.
- A review never changes a case status, never changes the score and never triggers a recompute.
- The latest review per DMA in the current epoch is joined onto the queue row and the evidence card at read time, together with the snapshot it referred to.
- A case that was opened for that alert can then be closed with `resolution_code = false_positive` through a normal `close`.
- **Open:** CLAUDE.md does not say whether a false-positive mark should lower the rank. In this design it does not; the humans decide.

The reasons match the false-positive cases the documentation must describe honestly: billing spike, demand surge, duplicated or viral reports, stale or offline sensor (GRD-05). The written list is in [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md).

## 8. Audit events

One append-only table, `audit_events`, records every case transition and every analyst review (CASE-04). It is the case-event log that CLAUDE.md section 7 suggests, widened to hold analyst reviews.

| Field | Meaning |
|---|---|
| `event_id` | Unique id of the event |
| `epoch` | The baseline epoch in which the event was written |
| `dma_id` | The DMA concerned |
| `case_id` | The case; null for a review on a DMA with no case |
| `event_type` | `case_opened`, `owner_defaulted`, `assigned`, `acknowledged`, `escalated`, `closed`, `work_order_update`, `signal_validated`, `false_positive_marked` |
| `from_status`, `to_status` | Case status before and after |
| `actor_role`, `actor_name` | One of the three UI roles; a name from the fixed synthetic list. Both are self-declared, not verified |
| `source` | `ui`, `api`, `cli`, `ingest:<file>`, `system` |
| `ts` | Wall-clock time of the event, UTC |
| `as_of` | The data clock in force |
| `reason` | The reason given, for example for an `escalate` or a false-positive mark |
| `evidence_ref` | `snapshot_id` + `dma_id`: the fusion record the action refers to |
| `confidence_at_action`, `review_required_at_action` | The fused confidence and the review flag at the time of the action |
| `policy_version`, `model_version` | Versions in force (initial `policy-0.1.0`, `roles-0.1.0`) |
| `details` | JSON: `assigned_to`, `escalated_to`, `review_note`, `closed_at`, `resolution_code`, `notes` |
| `idempotency_key` | Set on file-driven events |

For events with `source = ingest:<file>` or `system`, the actor fields, `evidence_ref` and the two "at action" fields are empty.

**Append-only.** Rows are only ever inserted. The table has triggers that abort any UPDATE or DELETE, and a test attempts both (`test_history_tables_are_append_only` in `tests/test_ingest.py`, passes). See [ADR 0002](adr/0002-sqlite-datastore-single-api-process.md).

**Epochs.** **Decision:** `reset-baseline` starts a new epoch and rebuilds the cases from the files, but audit events are kept and carry their epoch number. The audit log is therefore never deleted, not even by a reset. See [ADR 0015](adr/0015-baseline-epochs-keep-audit-append-only.md). The case timeline and `GET /api/v1/cases/{case_id}/events` show the current epoch.

**Idempotency key.** A file-driven event carries `idempotency_key` = source file name + content hash + `wo_id`, unique per epoch.

- Replaying the same file in the same epoch writes nothing more and logs `audit.duplicate_suppressed`.
- Replaying it after a `reset-baseline` writes its event in the new epoch.

**Logging.** Each insert is also written as one JSON log line and counted in a metric (CASE-06, OPS-05):

| Log event | Written for |
|---|---|
| `case.transition` | Every case event |
| `signal.review` | Every analyst review |
| `audit.duplicate_suppressed` | A replayed file-driven event that was already recorded |

These lines carry identifiers such as `case_id` and `dma_id`, never free text: notes and review notes are not logged (OPS-09). Fusion decisions are logged beside them as `fusion.decision`, so case events and fusion events can be read in one stream. See [11-deployment-observability-load-test.md](11-deployment-observability-load-test.md).

**Time display.** Audit times are stored in UTC and shown in UTC and Bangladesh time (UTC+6), each with its zone label (CNV-03).

**Export (DLV-13).** The audit can be exported as CSV through `GET /api/v1/audit/export` or `nrwctl export-audit`. The export has an `epoch` column and can include all epochs. A per-case export from the case page is planned too; it is on the cut list if time is short, and the all-cases export stays. See [08-api.md](08-api.md) and [16-build-plan.md](16-build-plan.md).

## 9. Scenario E: the closure path

Scenario E closes a work order from a file and adds a normalised metrics row (CASE-07). It is the "recover" step of the first planned end-to-end flow (AMB-09); see [09-scenarios-and-demo.md](09-scenarios-and-demo.md).

Files in `Data_Pack/scenarios/scenario_e_case_closure/`:

| File | Content |
|---|---|
| `work_order_update.json` | `wo_id` `WO-8831`, `status` `closed`, `closed_at` 2025-12-01T20:15:00Z, `resolution_code` `leak_repaired`, `notes` "Acoustic survey confirmed joint leak; clamped." |
| `dma_metrics_normalize.csv` | One row: `DMA-GUL-014`, `ts` 2025-12-02T00:00:00Z, `metered_consumption_kl` 707.0, `night_flow_kl_h` 18.9, `inflow_kl` 745.0, flags `ok` |

Planned steps on a fresh baseline:

| Step | What happens | ID |
|---|---|---|
| 1 | An operator runs `nrwctl replay e` (or the replay endpoint). The two files are read in a fixed order, the work-order update first, in one transaction: either the whole scenario is applied or nothing is | CASE-07 |
| 2 | The update is validated as a whole document against the `work_order_update` schema. Its `wo_id` must exist; otherwise it is rejected as `unknown_wo_id` | SCN-E1 |
| 3 | The update is merged into `CASE-WO-8831` by `wo_id`. It sets `status = closed`, `closed_at`, `resolution_code` and `notes`. These three fields were null, because the starter CSV has no such columns | SCN-E1 |
| 4 | `owner`, `assigned_to` and `assignee_role` are not touched. The owner stays `crew_lead_night`. The update file omits `assignee_role` on purpose | SCN-E2 |
| 5 | One audit event is written: `event_type = work_order_update`, `from_status = open`, `to_status = closed`, `source = ingest:work_order_update.json`, and `details` holding the closure time, the resolution code and the notes | SCN-E3 |
| 6 | `dma_metrics_normalize.csv` goes through the normal ingest path and is stored as a new daily observation for 2025-12-02. No starter row is changed | SCN-E4 |
| 7 | After the commit, one recompute runs. The data clock moves to 2025-12-02T00:00:00Z. The closed work order is no longer among the non-closed work orders used in scoring | SCN-E5 |
| 8 | The case page shows `CASE-WO-8831` as `closed`, with the closure event in its audit timeline. The queue row for `DMA-GUL-014` no longer lists it as a non-closed case | SCN-E5 |

The planned audit event (computed and run-time values are placeholders):

```json
{
  "event_id": "<generated>",
  "epoch": "<current epoch>",
  "dma_id": "DMA-GUL-014",
  "case_id": "CASE-WO-8831",
  "event_type": "work_order_update",
  "from_status": "open",
  "to_status": "closed",
  "actor_role": null,
  "actor_name": null,
  "source": "ingest:work_order_update.json",
  "ts": "<wall-clock UTC>",
  "as_of": "<data clock in force>",
  "reason": null,
  "evidence_ref": null,
  "confidence_at_action": null,
  "review_required_at_action": null,
  "policy_version": "policy-0.1.0",
  "model_version": "roles-0.1.0",
  "details": {
    "closed_at": "2025-12-01T20:15:00Z",
    "resolution_code": "leak_repaired",
    "notes": "Acoustic survey confirmed joint leak; clamped."
  },
  "idempotency_key": "<file name + content hash + WO-8831>"
}
```

Points to note:

- The crew's note is a human field note. It is shown as a quoted note, not as a system statement, and it is outside the wording lint. System-generated text keeps to "suspected loss" and "needs verification".
- The file-driven update is not checked against the human transition table. If the case had been assigned and acknowledged before the replay, the event's `from_status` would be the status at that time.
- Replaying Scenario E a second time in the same epoch changes nothing: no second audit event and no new snapshot.
- Scenario E moves the data clock forward by its 2025-12-02 row, so the 6-hour report window no longer contains the Scenario B burst. Replay E after B and C, or on a fresh baseline.
- While `DMA-GUL-014` is frozen (after Scenario C and before `c-restore`), the closure and the new row are recorded and the case does close in the audit, but they do not move that DMA's score. Replay E on a baseline where the DMA is not frozen, or after `c-restore`. See [ADR 0014](adr/0014-rank-freeze-score-as-of-freeze-time.md).

Planned acceptance checks:

- `CASE-WO-8831` has status `closed`, and `closed_at`, `resolution_code` and `notes` equal the file's values.
- `owner`, `assigned_to` and `assignee_role` equal their values before the replay.
- Exactly one `work_order_update` event exists for the case in the epoch, also after a second replay.
- One new metrics row exists for `DMA-GUL-014`, and the stored starter rows still match the Data_Pack files.
- A new snapshot exists, and the normalised row raises no `night_flow_uplift` pattern.

Evidence (recorded run, 2026-12-04, as the end of flow 1 on a fresh baseline, after the UI assign and acknowledge of section 10). Tests `test_scn_e1_e2_merge_by_wo_id_keeps_owner`, `test_scn_e3_one_audit_event_even_after_a_second_replay`, `test_scn_e4_new_row_and_starter_rows_unchanged` and `test_scn_e5_rank_refresh` in `tests/test_scenarios.py` pass.

- `CASE-WO-8831` is `closed` with `closed_at` 2025-12-01T20:15:00Z, `resolution_code` `leak_repaired` and the crew's note as in the file. `owner` (`crew_lead_night`), `assigned_to` (`crew_lead_night`, crew `CREW-N1`, set by the earlier UI assign) and `assignee_role` (`crew_lead_night`) are unchanged ([closed case](../ops/evidence/flows/1-05-case-closed.json)).
- The audit holds one `work_order_update` event, `in_progress → closed`, source `ingest:work_order_update.json`, with the closure fields in `details`. A second replay of E reports every row `unchanged`, adds no event and keeps the same snapshot; the audit export of the whole run holds exactly one `work_order_update` event ([events](../ops/evidence/flows/1-06-case-events.json), [second replay](../ops/evidence/flows/1-04-replay-e-again.txt), [audit export](../ops/evidence/audit/audit-all-epochs.csv)).
- One metrics row was accepted for `DMA-GUL-014` ([replay](../ops/evidence/flows/1-03-replay-e.txt)). The starter rows are checked unchanged by the test only.
- The new snapshot `SNAP-6-00004` has `as_of` 2025-12-02T00:00:00Z. Its `DMA-GUL-014` row has no `night_flow_uplift` (deviation 3.85 %), a work-order component of 0 and no open case: #1 (70.73) before, #2 (24.05) after, next step `verify` for the ongoing pressure event ([queue after](../ops/evidence/flows/1-07-queue-after-e.txt)). The case page shows `closed`, the closure fields and the crew's note marked "human field note, quoted" ([case page](../ops/evidence/flows/1-08-case-page.html)).

## 10. Ownership walk-through on `CASE-WO-8831` (planned demo path)

This is the planned live case flow for the demo (USR-03, CASE-03). The table describes what the design should show; the recorded outcome is under "Evidence" at the end of this section.

Why this case: `WO-8831` has `priority_hint = high` and `sla_hours_remaining = 36` in `samples/work_orders.csv`. It was opened on 2025-11-18T08:00:00Z for `DMA-GUL-014`, so it has been open 13 whole days at the baseline data clock.

| Step | UI role | Action | Sent to | Owner | Status | Audit event |
|---|---|---|---|---|---|---|
| 0 | none | Baseline load | `crew_lead_night` (role only) | `crew_lead_night` | `open` | no `owner_defaulted` event: the file names a role |
| 1 | coordinator | `assign` to `CREW-N1`, with a review note | `crew_lead_night`, crew `CREW-N1` (section 11, point 4) | `crew_lead_night` (not changed) | `assigned` | `assigned` |
| 2 | crew lead | `acknowledge` | not changed | the role in `assigned_to`: `crew_lead_night` | `in_progress` | `acknowledged` |
| 3 | any | Open the case page | shown | shown | shown | timeline shows steps 1 and 2 |

What each step is meant to show:

- **Step 1.** The server runs the guards of section 5. From `samples/crews.csv`, `CREW-N1` is `available` and its shift starts at 2025-12-01T16:00:00Z, before the baseline data clock of 2025-12-01T16:14:00Z. No platform assignment exists on a fresh baseline. The crew check should therefore pass; it did in the recorded run, both on a fresh baseline and after B and C. The demo enters a review note either way; the server requires it only when the item is flagged "Needs human review" at that moment. The audit event stores `details.assigned_to`, `details.review_note`, `confidence_at_action` as `<0-0.90>` and `review_required_at_action` as `<true|false>`.
- **Step 2.** The status becomes `in_progress`: the "act" step. In this case the owner value is the same before and after, because the work order already named `crew_lead_night`. The owner field visibly changes on a case whose owner was defaulted, or after an `escalate`.
- **Step 3.** The case page shows who the case was sent to, who owns it, the next step and the status, with the audit timeline below (USR-03). The next step is read from the fusion record: `<verify|acoustic_survey|dma_review>`.

Steps 1 and 2 are two live transitions; CASE-03 needs at least one. The full demo order is in [09-scenarios-and-demo.md](09-scenarios-and-demo.md).

Evidence (recorded run, 2026-12-04). The capture script drove the UI's HTTP forms with `curl` under each UI role; a browser click-through is not part of the record. Tests `test_walkthrough_case_wo_8831` (`tests/test_api.py`) and `test_assign_then_acknowledge_through_forms` (`tests/test_ui.py`) pass.

- **Walk-through after B and C** (data clock 2025-12-01T18:00:00Z; `DMA-GUL-014` frozen at 0.60 and flagged "Needs human review: degraded feed"). Before: `open`, owner `crew_lead_night`, no crew ([case before](../ops/evidence/cases/01-case-before.json)). The four form posts ([transitions](../ops/evidence/cases/02-ui-transitions.txt)):
  1. Coordinator assigns to `CREW-N1` without a review note: refused with `review_note_required` (field `review_note`), nothing written.
  2. Coordinator assigns with a review note: `assigned`. The crew check passed.
  3. Analyst tries to acknowledge: refused with `role_not_allowed`, nothing written.
  4. Crew lead acknowledges: `in_progress`.
- The audit holds exactly the two accepted transitions ([events](../ops/evidence/cases/04-case-events.json)): `assigned` by "Coordinator A" (coordinator, source `ui`) with `details.assigned_to` (`CREW-N1`, `crew_lead_night`), the review note, `evidence_ref` `SNAP-5-00003/DMA-GUL-014`, `confidence_at_action` 0.6 and `review_required_at_action` true; then `acknowledged` by "Crew Lead B" (crew lead) with `evidence_ref` `SNAP-5-00004/DMA-GUL-014`. The owner stays `crew_lead_night` ([case after](../ops/evidence/cases/03-case-after.json)).
- The case page shows "Sent to: Crew lead (night) · crew CREW-N1", "Owner: Crew lead (night)", "Next step: Acoustic crew – verify before excavation", "Status: in progress", confidence 0.60 with "Needs human review: degraded feed", and the audit timeline (USR-03) ([case page](../ops/evidence/cases/05-case-page.html)).
- **The same walk-through on a fresh baseline** (flow 1, data clock 16:14Z, confidence 0.90, no review needed): assign with a note and acknowledge both accepted, `confidence_at_action` 0.9 and `review_required_at_action` false ([transitions](../ops/evidence/flows/1-02-ui-transitions.txt), [events](../ops/evidence/flows/1-06-case-events.json)).
- Resets keep the audit: the export of the whole run covers epochs 1 to 8 ([audit export](../ops/evidence/audit/audit-all-epochs.csv)).

## 11. Open questions

| # | Point | Current design position |
|---|---|---|
| 1 | **Open:** should a false-positive mark lower the rank? CLAUDE.md does not say | It does not. The mark is recorded and shown; the humans decide |
| 2 | **Open:** do starter work orders consume crew slots? `WO-8831` names `crew_lead_night`, a role that `CREW-N1` and `CREW-N2` share, so the file does not identify a crew | They do not. Only assignments made in the platform count |
| 3 | **Open:** `sla_hours_remaining` is a fixed number in the file, while the data clock moves | It is used as supplied and labelled "SLA as supplied". It is not counted down |
| 4 | **Open:** the three UI roles are not mapped to the role values in the data (`crew_lead_night`, `zone_engineer_mirpur`, `control_room_coordinator` and others). This affects which value is stored as `owner` when an operator opens a case, and which role goes with a chosen crew | Reading used in this document: the role stored with a crew is that crew's `assignee_role` from `crews.csv`. The role check uses the UI role only |
| 5 | **Open:** a transition request carries the `snapshot_id` the page showed, and the review check uses the latest snapshot. The design does not say what happens when the two differ | To be settled before the build; the check against the latest snapshot stands |
| 6 | **Open:** the design sets no role limit for opening a case, and does not say whether the two review actions are refused for other roles by the server | Reading used in this document: any operator can open a case; the review actions are offered to the NRW analyst |
