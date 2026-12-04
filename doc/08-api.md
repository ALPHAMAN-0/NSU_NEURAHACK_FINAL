# API: operator API, model-service API and command line

> **Status:** Built (2026-12-04). The design below is implemented and tested. Results of the recorded run are in
> [`ops/evidence/`](../ops/evidence/) and are linked where a section asked for them; [15](15-requirements-traceability.md) maps every requirement to its tests and evidence.
> **Requirements source:** [`CLAUDE.md`](../CLAUDE.md). IDs in brackets, such as (AI-05), refer to it.

## What this document covers

This document describes the three planned programming interfaces of the platform: the operator API served by the `api` service, the internal model-service API served by the `intelligence` service, and the `nrwctl` command line. For each it gives the planned paths, request bodies, response shapes, status codes and guards. It also names the one documented load-test path (CAP-09) and lists what is deliberately left out.

How to read the examples:

- Values in angle brackets, such as `<0-100>`, are placeholders for computed values. They are written as strings here; the build will use numbers and booleans.
- Field names that come from the fusion record, the audit table or the Data_Pack schemas are fixed by the design. Where the design fixes a name but not its inner layout (for example `actor`, `evidence`, `nrw_band_kl_day`), and for response bodies of write endpoints, the layout shown is illustrative and will be fixed in the build.
- Values copied from the Data_Pack (IDs, timestamps, names) are real file contents.

```mermaid
flowchart LR
    pages["Browser: operator pages"] -->|"HTML routes"| api["api service: HTML routes and JSON routes under /api/v1, over the same service functions"]
    cli["nrwctl, run inside the api container"] -->|"JSON routes under /api/v1"| api
    load["Load test (Locust)"] -->|"GET /api/v1/queue"| api
    api -->|"POST /v1/score, during a recompute only"| intel["intelligence service: model-service API"]
    api -->|"GET /health probe every 5 s"| intel
```

**Decision:** two backend services, `api` and one stateless `intelligence` service. See [ADR 0001](adr/0001-api-plus-stateless-intelligence-service.md). **Decision:** the HTML routes and the JSON routes under `/api/v1` are sibling thin wrappers over the same service functions. The pages do not call `/api/v1`, and they cannot show something the API does not return. See [ADR 0003](adr/0003-server-rendered-operator-ui.md) and [07-operator-ui.md](07-operator-ui.md).

## 1. Conventions

### 1.1 Format and naming

| Topic | Planned convention |
|---|---|
| Format | JSON requests and responses. Exceptions: file uploads to ingest, the CSV audit export, and `/metrics` (Prometheus text format) |
| Prefix | `/api/v1` for the operator API; `/v1` for the model-service API. `/health` and `/metrics` have no prefix |
| Resource names | Lower-case plural nouns: `queue`, `cases`, `dmas`, `crews`, `scenarios`. Actions that are not plain reads or creates are sub-paths: `/transitions`, `/reviews`, `/replay`, `/reset`, `/refresh` |
| Field names | `snake_case`, the same names as the fusion record, the audit table and the Data_Pack schemas |
| Timestamps | UTC, `YYYY-MM-DDTHH:MM:SSZ`. Rendered text (evidence card lines, the Bangla alert) and the pages show UTC and Bangladesh time (UTC+6) with the zone label (CNV-03) |
| Versions | `policy_version` and `model_version` are returned by `GET /api/v1/version` and inside every queue response (DLV-12) |

### 1.2 Status codes and the error envelope

Every error uses one envelope:

```json
{
  "error": {
    "code": "<short snake_case code>",
    "message": "<fixed text for this code>",
    "details": [
      { "field": "<field path>", "reason": "<reason code>" }
    ]
  }
}
```

| Status | When |
|---|---|
| 200 | Successful read or action. 201 when `POST /api/v1/cases` creates a case. The design fixes the error codes below; the success codes follow ordinary HTTP use |
| 403 | The acting UI role is not allowed for the action. This is a consistency check, not authentication |
| 404 | Unknown id (`dma_id`, `case_id`) |
| 409 | Invalid case transition, or a crew already at capacity |
| 422 | Validation failure |
| 503 | A write while the datastore is read-only, or a queue read before the first snapshot exists (`code` = `no_snapshot_yet`) |

- The codes `no_snapshot_yet`, `internal_error` and `file_invalid` are named in the design. Other `code` values in this document are illustrative.
- An unexpected error returns `internal_error`. The response carries no detail about the cause.
- The API never answers an error with status 200, and never returns an empty queue with 200 while no snapshot exists.
- A write response reports the committed operation. The ranking recompute it triggers runs after the commit ([ADR 0006](adr/0006-data-clock-as-of.md)). **Open:** whether a write response waits for that recompute is not fixed.

### 1.3 Input validation (OPS-08)

**Decision:** Python, FastAPI and Pydantic for both services, so every input is checked by a typed model. See [ADR 0007](adr/0007-python-fastapi-backend.md).

| Rule | Detail |
|---|---|
| Typed models | Every path parameter, query parameter and body field is validated by a typed model |
| Unknown fields | Refused (422) |
| ID patterns | IDs must match their patterns. `dma_id` follows the Data_Pack pattern `^DMA-[A-Z]{3}-[0-9]{3}$`; case ids are `CASE-<wo_id>` or `CASE-OP-<epoch>-<n>` |
| Free text | At most 2000 characters per field (notes, reasons, review notes) |
| Closed lists | `{entity}` and `{scenario_id}` are closed lists mapped to a fixed folder and schema. A file path is never built from the raw string |
| Uploads | Size limit, default 2 MiB. The file must be UTF-8 and parseable, otherwise `file_invalid`. Stored file names are reduced to a safe base name |
| Actor | `actor.name` must be on the fixed list of synthetic operator names; `actor.role` must be one of the three UI roles (NO-07, GRD-01) |
| Row checks | Rows inside an uploaded file are checked by the ingest pipeline in [03-data-and-ingest.md](03-data-and-ingest.md) |

### 1.4 No echo of input values (OPS-09)

- An error response never repeats a value the caller sent. A validation error carries the field path and a reason code only.
- Logs follow the same rule. An unexpected error logs the exception class, the component and the request id, not the exception text.
- Report text, notes and review notes are returned to operators by the API, because operators need to read them. They are never written to logs or error messages. See [11-deployment-observability-load-test.md](11-deployment-observability-load-test.md).
- A framework default may include the rejected value in a validation error, so a custom validation-error handler is planned.

Illustrative 422 response for a `close` with a `resolution_code` outside its list:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed",
    "details": [ { "field": "body.resolution_code", "reason": "not_in_allowed_values" } ]
  }
}
```

## 2. Operator API: endpoint table

Served by `api` on one published port (default 8000, bound to 127.0.0.1).

| Method and path | Purpose | Section |
|---|---|---|
| `GET /health` | Overall status and components | 3.9 |
| `GET /metrics` | Prometheus-format metrics | 3.9 |
| `GET /api/v1/version` | `api_version`, `policy_version`, `model_version` (DLV-12) | 3.9 |
| `GET /api/v1/queue` | Ranked queue from the latest snapshot, with cases and the latest analyst review joined, and `unresolved_reports`. **The documented load-test path** (CAP-09, OPS-06) | 3.1, 4 |
| `GET /api/v1/queue/{dma_id}` | Full fusion record, rendered evidence card and Bangla alert | 3.1 |
| `POST /api/v1/queue/{dma_id}/reviews` | Analyst review of a signal (USR-04) | 3.2 |
| `GET /api/v1/cases`, `GET /api/v1/cases/{case_id}` | Cases | 3.3 |
| `POST /api/v1/cases` | Open a case for a DMA | 3.3 |
| `POST /api/v1/cases/{case_id}/transitions` | `assign`, `acknowledge`, `escalate`, `close` (CASE-02) | 3.3 |
| `GET /api/v1/cases/{case_id}/events` | Audit history of one case | 3.3 |
| `POST /api/v1/ingest/{entity}` | Upload one CSV or JSON file for an entity (FN-01) | 3.4 |
| `GET /api/v1/ingest/batches`, `GET /api/v1/ingest/rejections` | Ingest history and reject log | 3.4 |
| `POST /api/v1/scenarios/{scenario_id}/replay` | Replay bundle `a` to `e`, or `c-restore` (SCN-01) | 3.5 |
| `POST /api/v1/baseline/reset` | Start a new epoch and reload the baseline | 3.5 |
| `POST /api/v1/ranking/refresh` | Recompute the ranking now | 3.6 |
| `GET /api/v1/audit/export` | CSV export of audit events (DLV-13) | 3.7 |
| `GET /api/v1/dmas` | DMA master with centroid, polygon if any, current status | 3.8 |
| `GET /api/v1/crews` | Crews with availability and free slots at `as_of` | 3.8 |

## 3. Details by group

### 3.1 Queue

Both queue endpoints read the latest snapshot from memory. They never call the model service; scoring happens only during a recompute. This is why the queue keeps answering while the model service is down (RES-01) and while the datastore cannot be written (RES-04). See [10-resilience.md](10-resilience.md).

**`GET /api/v1/queue`** returns one item per DMA (8 items), ordered by `rank`.

```json
{
  "snapshot_id": "<snapshot id>",
  "epoch": "<epoch number>",
  "as_of": "2025-12-01T16:14:00Z",
  "computed_at": "<UTC wall-clock time>",
  "trigger": "<what started this recompute, for example startup>",
  "policy_version": "policy-0.1.0",
  "model_version": "roles-0.1.0",
  "ranker": "<fusion|fallback>",
  "ranker_reason": "<null, or the reason the fallback ranker is in use>",
  "items": [
    {
      "dma_id": "DMA-GUL-014",
      "name": "Mohammadpur Beribadh",
      "rank": "<1-8>",
      "priority_score": "<0-100>",
      "factors": [
        { "name": "<temporal|hydraulic|citizen|impact>", "value": "<0-1>", "weight": "<weight>", "contribution": "<points>" }
      ],
      "patterns": [
        { "type": "<one of the six pattern types>", "role": "<role>", "evidence": { "<stored field>": "<stored value>" } }
      ],
      "confidence": "<0-0.90>",
      "confidence_band": "<low|medium|high>",
      "review_required": "<true|false>",
      "review_reasons": ["<reason>"],
      "next_step": "<verify|acoustic_survey|dma_review|null>",
      "degraded": "<true|false>",
      "freshness": {
        "metrics": { "status": "<status>", "last_observation_ts": "2025-12-01T00:00:00Z", "flags": ["ok"], "flags_effective_at": "<UTC timestamp>" },
        "pressure": { "sensor_id": "SNS-GUL-14A", "status": "live", "last_live_at": null }
      },
      "frozen": { "is_frozen": "<true|false>", "frozen_at": "<UTC timestamp or null>", "changes_since_freeze": [] },
      "impact": {
        "nrw_band_kl_day": { "low": "<kL/day>", "high": "<kL/day>" },
        "critical_sites": [
          { "site_id": "SITE-001", "site_type": "clinic", "distance_m": "<metres>" },
          { "site_id": "SITE-002", "site_type": "school", "distance_m": "<metres>" }
        ],
        "population_est": 42000
      },
      "crew": { "required_crew_type": "<crew type or null>", "feasible": "<true|false>", "crew_id": "<crew id or null>", "slot": "<slot or null>", "reason": "<text>" },
      "cases": [
        { "case_id": "CASE-WO-8831", "status": "open", "owner": "crew_lead_night", "assigned_to": { "role": "crew_lead_night", "crew_id": null } }
      ],
      "latest_review": null
    }
  ],
  "unresolved_reports": [
    { "report_id": "<report id>", "candidate_dma_ids": ["<dma_id>"] }
  ]
}
```

The example shows the baseline state of `DMA-GUL-014` for the fields that come straight from the files. On the baseline its pressure status is taken from `pressure_events.csv`, which carries no feed timestamp, so `last_live_at` is null.

| Part | Source | Notes |
|---|---|---|
| Header fields | The snapshot | `as_of` is the data clock, not the wall clock ([ADR 0006](adr/0006-data-clock-as-of.md)). `ranker` and `ranker_reason` tell the caller when the fallback ranker is in use (RES-01). `ranker_reason` is one of `transport_error`, `timeout`, `http_error`, `invalid_response`, `all_roles_unavailable`, `unexpected_error` |
| `rank`, `priority_score`, `factors[]`, `patterns[]`, `next_step`, `impact`, `crew` | The DMA's fusion record | The visible ranking factors of the queue row. See [05-fusion-and-ranking.md](05-fusion-and-ranking.md) |
| `confidence`, `confidence_band`, `review_required`, `review_reasons[]` | The DMA's fusion record | Both `confidence` and `review_required` are always present on every item (AI-06). Under the fallback ranker every item has `review_required` = true |
| `degraded`, `freshness`, `frozen` | The DMA's fusion record | Per DMA. **Decision:** a degraded DMA's score is computed as of `frozen_at`. See [ADR 0014](adr/0014-rank-freeze-score-as-of-freeze-time.md) |
| `name` | DMA master | Joined at read time |
| `cases[]` | Current cases | Joined at read time: the DMA's non-closed cases. The Data_Pack has at most one per DMA |
| `latest_review` | Audit events | Joined at read time: the latest analyst review for the DMA in the current epoch, with the snapshot it referred to. Null when there is none |
| `unresolved_reports[]` | The snapshot | Reports whose location could not be resolved to one DMA, with their candidate DMAs. They count toward no DMA |

Case information and the latest analyst review are not part of the fusion record. Analyst reviews never trigger a recompute, and a case change is committed before the snapshot that follows it (which may fail or be queued). So both are joined onto the queue row and the evidence card at read time, from the current cases and audit events. Nothing is scored at read time.

**Open:** the queue item carries at least the fields above, which are the ones the queue row shows. Whether it also carries the rest of the fusion record is fixed in the build. The detail endpoint always returns the full record.

**`GET /api/v1/queue/{dma_id}`** returns one DMA in full.

```json
{
  "record": { "<the full fusion record for this DMA>": "..." },
  "cases": [ { "<as in the queue item>": "..." } ],
  "latest_review": null,
  "evidence_card": {
    "rank": "<text>", "pattern": "<text>", "evidence": "<text>",
    "impact": "<text>", "next_step": "<text>", "caveat": "<text>"
  },
  "bangla_alert": "<Bangla text rendered from this record, labelled as a sample for operators>"
}
```

| Part | Content |
|---|---|
| `record` | Every fusion-record field: `snapshot_id`, `dma_id`, `as_of`, `computed_at`, `policy_version`, `model_version`, `ranker`, `ranker_reason`, `rank`, `priority_score`, `roles` (per role: `status`, `score`, `confidence`, `patterns[]`, `assumptions[]`), `factors[]`, `patterns[]`, `conflicts[]`, `gaps[]`, `policy_trace[]`, `confidence`, `confidence_band`, `review_required`, `review_reasons[]`, `degraded`, `freshness`, `frozen`, `next_step`, `alternatives[]` (`hypothesis`, `status`, `evidence_fields`), `human_decisions[]`, `caveats[]`, `impact`, `crew` |
| `evidence_card` | The six lines of the reference card in CLAUDE.md section 9, rendered by templates from the record only. **Decision:** templates, no LLM. See [ADR 0009](adr/0009-template-explanations-no-llm.md) |
| `bangla_alert` | The Bangla alert sample. Each sentence is rendered only when its fields exist in the record |
| `cases[]`, `latest_review` | The same read-time joins as on the queue |

**Open:** the evidence card page also shows supporting rows (the last 7 daily rows, the report list). Whether this JSON response carries them is not fixed.

| Error | Status |
|---|---|
| No snapshot exists yet (both endpoints) | 503 `no_snapshot_yet` |
| `dma_id` does not match the pattern | 422 |
| `dma_id` is not in the DMA master | 404 |

### 3.2 Analyst reviews

**`POST /api/v1/queue/{dma_id}/reviews`** lets the NRW analyst validate a signal or mark an alert as a false positive, with a reason (USR-04).

| `action` | Required fields | Audit event written |
|---|---|---|
| `validate_signal` | `actor`, `note` | `signal_validated` |
| `mark_false_positive` | `actor`, `reason` (`billing_spike`, `demand_surge`, `duplicate_reports`, `sensor_or_data_fault`, `other`), `note` | `false_positive_marked` |

```json
{
  "action": "mark_false_positive",
  "actor": { "role": "<UI role: NRW analyst>", "name": "<name from the fixed list>" },
  "reason": "billing_spike",
  "note": "<free text, at most 2000 characters>"
}
```

- The review is one audit event on the DMA's current alert. It references the fusion record the analyst saw and, when the DMA has a non-closed case, that case. **Decision:** see [ADR 0005](adr/0005-work-orders-stored-as-cases.md).
- It never changes a case status, never changes a score and never triggers a recompute. The next queue read shows it as `latest_review`.
- Planned response: the audit event that was written.
- Errors: 403 when the acting role is not the analyst; 404 for an unknown `dma_id`; 422 for a missing or invalid field; 503 in read-only mode.
- **Open:** the design's field list for this request has no `snapshot_id`. Whether the request carries it, as a case transition does, or the server takes the latest snapshot is fixed in the build.

### 3.3 Cases and transitions

The case model, the guards and the audit fields are described in [06-case-workflow.md](06-case-workflow.md). This section gives the request and response shapes only.

**`GET /api/v1/cases`** returns the list of cases; **`GET /api/v1/cases/{case_id}`** returns one. Baseline example, with values from `samples/work_orders.csv`:

```json
{
  "case_id": "CASE-WO-8831",
  "epoch": "<epoch number>",
  "dma_id": "DMA-GUL-014",
  "source": "work_order",
  "status": "open",
  "owner": "crew_lead_night",
  "assigned_to": { "role": "crew_lead_night", "crew_id": null },
  "opened_by": "<null for a case made from a work order>",
  "opened_at": "2025-11-18T08:00:00Z",
  "updated_at": "<UTC timestamp>",
  "wo_id": "WO-8831",
  "type": "suspected_leak",
  "priority_hint": "high",
  "sla_hours_remaining": 36,
  "assignee_role": "crew_lead_night",
  "closed_at": null,
  "resolution_code": null,
  "notes": null,
  "next_step": "<joined at read time from the DMA's fusion record>"
}
```

- Every case has an `owner` and a `status` (CASE-01). The planned response shows who the case was sent to (`assigned_to`), who owns it, the next step and the status together (USR-03). `next_step` is not a stored case field: it is joined at read time from the DMA's fusion record, so the JSON carries what the Cases page shows.
- `type` is returned as the schema's enum key. The key `illegal_connection_review` is a review category only and is displayed as "Connection review – needs verification" (NO-15).

**`POST /api/v1/cases`** opens a case for a DMA that has no non-closed case.

| Item | Design |
|---|---|
| Body | `dma_id`, `actor` |
| Result | 201. `case_id` = `CASE-OP-<epoch>-<n>`, `source` = `operator`, `status` = `open`, `owner` = the opening operator's role. Audit event `case_opened`. One recompute follows |
| Refused | The DMA already has a non-closed case (planned 409, as a state conflict); unknown `dma_id` (404); invalid field (422); read-only mode (503) |

**`POST /api/v1/cases/{case_id}/transitions`** carries every human case action (CASE-02). One of these calls is the live transition planned for the demo (CASE-03): as coordinator, assign `CASE-WO-8831` to `CREW-N1`; then, as crew lead, acknowledge it. See [09-scenarios-and-demo.md](09-scenarios-and-demo.md).

Every request carries `action`, `actor` and `snapshot_id` (the snapshot the page showed). The extra fields depend on the action:

| `action` | From status | To status | UI role | Extra body fields | Effect |
|---|---|---|---|---|---|
| `assign` | `open`, `escalated` | `assigned` | coordinator | `assigned_to` (a role, and a `crew_id` when a crew is chosen); `review_note`, required when the item is `review_required` | `assigned_to` set; `owner` not changed |
| `acknowledge` | `assigned` | `in_progress` | crew lead | none | `owner` becomes the role in `assigned_to` |
| `escalate` | `open`, `assigned`, `in_progress` | `escalated` | any role | `reason`, `escalated_to` (a role) | `owner` becomes `escalated_to` |
| `close` | any except `closed` | `closed` | crew lead, coordinator, analyst | `resolution_code` (`leak_repaired`, `no_leak_found`, `false_positive`, `other`); optional `notes` | `owner` not changed |

Request for the planned demo step:

```json
{
  "action": "assign",
  "actor": { "role": "<UI role: coordinator>", "name": "<name from the fixed list>" },
  "snapshot_id": "<snapshot id the page showed>",
  "assigned_to": { "role": "crew_lead_night", "crew_id": "CREW-N1" },
  "review_note": "<free text, required when the item is review_required>"
}
```

Guards, all checked on the server:

| Guard | Result when it fails |
|---|---|
| The action is allowed from the case's current status | 409; nothing written |
| The acting UI role is allowed for the action | 403; nothing written |
| `assign` to a crew: the crew is `available`, its shift contains `as_of`, and it has fewer non-closed platform-assigned cases than `max_jobs_per_shift` (CAP-04) | Refused; nothing written. The design lists 409 for a crew at capacity. **Open:** the status for a crew that is not available or not on shift (planned 409, the same guard) |
| `assign` of a `review_required` item carries a `review_note`. The server checks the flag against the latest snapshot at the time of the request (RES-03, CASE-05) | Refused; nothing written. **Open:** the status (planned 422, as a missing required input) |
| `escalate` names an `escalated_to`, so the owner is never empty | 422 |
| Fields valid, no unknown field, `actor.name` on the fixed list | 422 |
| The `case_id` exists | 404 |
| The datastore can be written | 503 |

- A successful transition writes one audit event with the actor, `evidence_ref` (`snapshot_id` + `dma_id`), `confidence_at_action`, `review_required_at_action` and both versions (CASE-04). One recompute follows. Planned response: the case after the transition and the audit event written.
- **Open:** what happens when the `snapshot_id` sent is no longer the latest snapshot is not defined beyond the review-flag check above.
- There is no endpoint, and no other code path, that assigns, dispatches or closes without a human request (NO-05). The only non-human status change is a work-order update from a file (section 3.4), which copies the supplied status and is audited with `source` = `ingest:<file>`.
- Human case actions never move the data clock. An operator-opened case and a human `close` record the wall-clock time only in the audit `ts`, together with the `as_of` in force. Only the `opened_at` and `closed_at` supplied in a work-order file or a work-order update (cases with `source` = `work_order`) count toward `as_of` ([ADR 0006](adr/0006-data-clock-as-of.md)).
- **Decision:** there is no login; `actor` is self-declared. See [ADR 0013](adr/0013-no-authentication-role-switch.md) and section 7.

**`GET /api/v1/cases/{case_id}/events`** returns the audit events of one case in the current epoch. Each event has the fields of the audit table in [06-case-workflow.md](06-case-workflow.md).

### 3.4 Ingest

**`POST /api/v1/ingest/{entity}`** takes one file for one entity and runs it through the ingest pipeline of [03-data-and-ingest.md](03-data-and-ingest.md). The same path serves the baseline load, scenario replays and the CLI.

`{entity}` is a closed list of 11 values: the ten Data_Pack schemas plus `dma_boundaries`. This covers more than two source types (FN-01).

| Kind | Entities |
|---|---|
| CSV | `dma_master`, `dma_metrics`, `citizen_reports`, `work_orders`, `pressure_events`, `critical_sites`, `crews`, `landmark_gazetteer` |
| JSON document | `pressure_feed_status`, `work_order_update` |
| GeoJSON | `dma_boundaries` |

Each record is validated against the matching, unmodified schema file in `Data_Pack/schemas/` (DAT-05). The response is the batch result. Planned result for `samples/invalid_ingest.csv` sent as `dma_metrics` (Q-08, RES-02, DAT-03):

```json
{
  "batch_id": "<batch id>",
  "epoch": "<epoch number>",
  "entity": "dma_metrics",
  "file": "invalid_ingest.csv",
  "content_hash": "<hash>",
  "status": "complete",
  "accepted": 0,
  "rejected": 6,
  "unchanged": 0,
  "rejections": [
    { "row_number": 2, "reason_code": "schema_violation", "field": "metered_consumption_kl" },
    { "row_number": 3, "reason_code": "invalid_timestamp", "field": "ts" },
    { "row_number": 4, "reason_code": "unknown_dma_id", "field": "dma_id" },
    { "row_number": 5, "reason_code": "schema_violation", "field": "data_quality_flags" },
    { "row_number": 6, "reason_code": "not_a_number", "field": "metered_consumption_kl" },
    { "row_number": 7, "reason_code": "missing_required_field", "field": "dma_id" }
  ]
}
```

| Rule | Design |
|---|---|
| Row-level result | Within a CSV file valid rows are accepted and invalid rows are rejected one by one. Rejected rows are a normal result, not an HTTP error |
| What a rejection carries | `row_number` (the header is line 1), `reason_code` and `field`. Never the raw row or the offending value (OPS-09) |
| `status` | `running`, `complete` or `failed` |
| Whole-file failure | `file_invalid`: nothing is written and the batch is recorded as `failed`. **Open:** the HTTP status (planned 422 with `code` = `file_invalid`) |
| JSON documents | A document that fails its schema is rejected as one item and nothing from it is applied |
| Recompute | One recompute after the batch commits, only when at least one item was accepted |
| Work-order update | Merged into the existing case by `wo_id`; sets status, `closed_at`, `resolution_code`, `notes`; never changes `owner`, `assigned_to` or `assignee_role` (SCN-E1, SCN-E2) |
| Read-only mode | 503; nothing half-written |

Reason codes: `missing_required_field`, `schema_violation`, `invalid_timestamp`, `not_a_number`, `malformed_row`, `unknown_dma_id`, `unknown_wo_id`, `conflicting_duplicate`, `file_invalid`. Their meanings are in [03-data-and-ingest.md](03-data-and-ingest.md).

**Open:** `row_origin` is set from the folder a file comes from. The design does not define its value for a file uploaded through this endpoint from another location.

**`GET /api/v1/ingest/batches`** returns the batch records (the fields above without `rejections`, plus times). **`GET /api/v1/ingest/rejections`** returns the reject log: `batch_id`, `row_number`, `reason_code`, `field`.

### 3.5 Scenarios and baseline

**`POST /api/v1/scenarios/{scenario_id}/replay`** replays one bundle (SCN-01). `{scenario_id}` is a closed list:

| `scenario_id` | Files read, from the read-only Data_Pack mount unless noted | Entities |
|---|---|---|
| `a` | `scenarios/scenario_a_billing_spike/dma_metrics_overlay.csv` | `dma_metrics` |
| `b` | `scenarios/scenario_b_report_flood/citizen_reports_burst.csv`, `dma_metrics_overlay.csv` | `citizen_reports`, `dma_metrics` |
| `c` | `scenarios/scenario_c_stale_pressure/pressure_feed_status.json` | `pressure_feed_status` |
| `d` | `scenarios/scenario_d_combined_stress/dma_metrics_overlay.csv` | `dma_metrics` |
| `e` | `scenarios/scenario_e_case_closure/work_order_update.json`, then `dma_metrics_normalize.csv` | `work_order_update`, `dma_metrics` |
| `c-restore` | `data/generated/scenario_c_restore/pressure_feed_status.json`, a generated file (AMB-09) | `pressure_feed_status` |

- The files of a scenario are read in a fixed order through the same ingest path, in one transaction. Either the whole scenario is applied, or nothing is and the failing file is reported.
- One recompute follows if at least one item was accepted.
- Replaying a scenario twice changes nothing: every item is counted as `unchanged` and no new snapshot is written. This is what allows B and C to be replayed together on one baseline (SCN-02, EVT-06). See [09-scenarios-and-demo.md](09-scenarios-and-demo.md).
- No request body is needed. Planned response: the `scenario_id`, whether it was applied, and one batch result per file (the shape of section 3.4).
- Errors: 422 for a `scenario_id` outside the list, because the id is validated against the closed list (section 1.3); 503 in read-only mode.

**`POST /api/v1/baseline/reset`** starts a new epoch and reloads the baseline.

- The state tables are rebuilt from the files. Audit events, ingest rejections, batches and snapshots are kept and carry their epoch number. **Decision:** see [ADR 0015](adr/0015-baseline-epochs-keep-audit-append-only.md).
- If the reset fails, the old epoch stays current. One recompute follows a successful reset.
- An `actor` may be supplied; it is stored on the epoch row. Planned response: the new epoch number and the batch results of the baseline files.

### 3.6 Ranking refresh

**`POST /api/v1/ranking/refresh`** asks for one recompute now. It needs no body.

- Recomputes run one at a time. A request that arrives while one is running sets a flag, and one more recompute runs afterwards.
- A recompute never fails because the model service cannot be reached: the fallback ranker is used and the snapshot says so (RES-01).
- Planned response: the header fields of the snapshot in force (`snapshot_id`, `as_of`, `computed_at`, `ranker`, `ranker_reason`).

### 3.7 Audit export

**`GET /api/v1/audit/export`** returns the audit events as CSV (DLV-13).

- One row per audit event, with the columns of the audit table in [06-case-workflow.md](06-case-workflow.md), including `epoch`, `policy_version` and `model_version`.
- The export can include all epochs. A per-case export is planned too and is on the cut list in [16-build-plan.md](16-build-plan.md).
- **Open:** the names of the options that select all epochs or one case are fixed in the build.

### 3.8 Reference data

**`GET /api/v1/dmas`** returns the 8 DMAs for the ward-context list and the map. Example item, with values from `samples/dma_master.csv` and `samples/critical_sites.csv`:

```json
{
  "dma_id": "DMA-GUL-014",
  "name": "Mohammadpur Beribadh",
  "zone_code": "GUL",
  "centroid_lat": 23.7563,
  "centroid_lon": 90.3689,
  "population_est": 42000,
  "critical_sites": [
    { "site_id": "SITE-001", "name": "Mohammadpur Community Clinic", "site_type": "clinic" },
    { "site_id": "SITE-002", "name": "Beribadh Govt Primary School", "site_type": "school" }
  ],
  "polygon": { "type": "Polygon", "coordinates": "<from samples/dma_boundaries.geojson>" },
  "status": "<current status from the latest snapshot>"
}
```

`polygon` is null for the 6 DMAs that have no shape in `dma_boundaries.geojson`; only `DMA-GUL-014` and `DMA-MDP-007` have one (RDM-09). Zone codes are returned as they are and are never expanded into place names (RDM-01).

**`GET /api/v1/crews`** returns the 5 crews with their state at `as_of`. Example item, with values from `samples/crews.csv`:

```json
{
  "crew_id": "CREW-N1",
  "crew_name": "Night Acoustic Crew 1",
  "crew_type": "acoustic_survey",
  "assignee_role": "crew_lead_night",
  "shift": "night",
  "shift_start": "2025-12-01T16:00:00Z",
  "shift_end": "2025-12-02T02:00:00Z",
  "status": "available",
  "max_jobs_per_shift": 2,
  "on_shift_at_as_of": "<true|false>",
  "free_slots": "<0-2>"
}
```

Free slots come from the same crew-plan function that the `assign` guard calls, so this endpoint, the queue and the guard cannot disagree (CAP-04). Crews are identified by `crew_id`, because `CREW-N1` and `CREW-N2` share one `assignee_role`.

### 3.9 System

**`GET /health`** (OPS-04, CAP-08). It returns HTTP 200 while the process can serve, and 503 only when it cannot. It answers from the first moment of start-up, with status `starting`.

```json
{
  "status": "<ok|degraded|read_only|starting>",
  "reasons": ["<machine-readable reason>"],
  "components": {
    "datastore": { "status": "<status>" },
    "model_service": {
      "status": "<probe result>",
      "roles": { "temporal": "<ok|unavailable>", "hydraulic": "<ok|unavailable>", "citizen": "<ok|unavailable>", "impact": "<ok|unavailable>" }
    },
    "last_ingest_batch": { "batch_id": "<batch id>", "status": "<running|complete|failed>" }
  },
  "ranker": "<fusion|fallback>",
  "ranker_reason": "<null or reason>",
  "as_of": "<UTC timestamp>",
  "snapshot_computed_at": "<UTC timestamp>"
}
```

| State | What `/health` and the API do |
|---|---|
| Model service unavailable (RES-01) | `status` = `degraded`, with the reason. `ranker` = `fallback`. The queue is still served |
| One role unavailable | The role is shown as `unavailable`; each fusion record lists it in `gaps` and sets `review_required` |
| Datastore cannot be written (RES-04) | After 3 retries with backoff, `status` = `read_only`. Reads are served from the in-memory last snapshot. Every write endpoint returns 503 and leaves nothing half-written. A periodic trial write ends the mode when it succeeds |
| Starting | `status` = `starting`; queue reads return 503 `no_snapshot_yet` until a snapshot exists |

**`GET /metrics`** returns Prometheus-format metrics, among them request count and latency per route template, which the load test report can be compared with. **Decision:** see [ADR 0004](adr/0004-monitoring-logs-health-metrics-optional-prometheus.md). The metric list is in [11-deployment-observability-load-test.md](11-deployment-observability-load-test.md).

**`GET /api/v1/version`** (DLV-12):

```json
{ "api_version": "<api version>", "policy_version": "policy-0.1.0", "model_version": "roles-0.1.0" }
```

`policy_version` identifies the fusion policy file and `model_version` the role code and parameters. Both also appear in every fusion record, in `fusion.decision` log events and in every audit event. The values shown are the initial ones.

## 4. The documented load-test path

`GET /api/v1/queue` is the one documented API path for the load test (CAP-09, OPS-06).

| Point | Design |
|---|---|
| Why this path | It is the prioritisation API the coordinator uses, it returns the fusion output, and the queue page is built from the same service function |
| What one request does | Reads the latest snapshot from memory and joins the current cases and latest reviews. It makes no call to the model service |
| State under test | After the baseline plus Scenarios B and C, so the queue contains degraded and frozen rows |
| Method | Locust in headless mode, compose profile `loadtest`. Three steps of 10, 25 and 50 users, 60 s each. **Decision:** see [ADR 0012](adr/0012-locust-load-test-on-queue-endpoint.md) |
| Reported per step | Requests per second; p50, p95 and p99 latency; error count and error rate; host specification and commit |
| Optional extra run | The same test with the model service stopped |
| Target | None is set. CLAUDE.md asks for reported latency and errors at modest concurrency, not a threshold |
| Results | Recorded run, 2026-12-04, commit `1df8b97`, state baseline + B + C; see the tables below |

Result (recorded run, 2026-12-04, Apple M2, Docker Desktop with 8 CPUs and 7.7 GiB for containers, Locust 2.32.5, wait time 0.5-1.5 s; [steps](../ops/evidence/loadtest/steps.md), [raw](../ops/evidence/loadtest/steps.json)):

| Step | Users | Requests | Requests per second | p50 | p95 | p99 | Max | Errors |
|---|---|---|---|---|---|---|---|---|
| 1 | 10 | 595 | 9.92 | 7.5 ms | 12.5 ms | 20.8 ms | 38.5 ms | 0 (0.00 %) |
| 2 | 25 | 1457 | 24.28 | 8.2 ms | 15.2 ms | 38.4 ms | 63.5 ms | 0 (0.00 %) |
| 3 | 50 | 2988 | 49.8 | 5.2 ms | 13.9 ms | 33.8 ms | 56.8 ms | 0 (0.00 %) |

The optional run with the model service stopped (same steps and state; the queue was served by the fallback ranker: the `api` log has `fallback.engaged` at 08:48:22Z, before the run started at 08:48:24Z, and `fallback.cleared` at 08:51:33Z, after it; [steps](../ops/evidence/loadtest/model-down/steps.md), [log](../ops/evidence/logs/api.jsonl)):

| Step | Users | Requests | Requests per second | p50 | p95 | p99 | Max | Errors |
|---|---|---|---|---|---|---|---|---|
| 1 | 10 | 595 | 9.92 | 8.6 ms | 12.4 ms | 19.1 ms | 31.7 ms | 0 (0.00 %) |
| 2 | 25 | 1487 | 24.78 | 7.5 ms | 14.1 ms | 29.4 ms | 47.2 ms | 0 (0.00 %) |
| 3 | 50 | 2982 | 49.7 | 5.5 ms | 12.7 ms | 26.3 ms | 56.8 ms | 0 (0.00 %) |

The method and the result table are in [11-deployment-observability-load-test.md](11-deployment-observability-load-test.md).

## 5. Model-service API (internal)

Served by `intelligence` on the internal compose network only. No port is published. The service is stateless: it has no database access and reads no wall clock.

| Method and path | Purpose |
|---|---|
| `GET /health` | Status, reasons and per-role status. `api` probes it every 5 s; a change needs two equal results in a row |
| `GET /metrics` | Prometheus-format metrics |
| `GET /v1/version` | `model_version` |
| `POST /v1/score` | Run the four roles for all DMAs. Called once per recompute |

**`POST /v1/score` request.** `shared` holds what every role may need; `dmas[]` holds one bundle per DMA. Shortened example with baseline values from the Data_Pack:

```json
{
  "shared": {
    "dma_master": [
      { "dma_id": "DMA-GUL-014", "centroid_lat": 23.7563, "centroid_lon": 90.3689, "population_est": 42000 }
    ],
    "gazetteer": [
      { "landmark_id": "LM-001", "landmark": "Beribadh", "aliases": "<pipe-separated aliases>", "dma_id": "DMA-GUL-014", "lat": 23.7563, "lon": 90.3689 }
    ],
    "citizen_reports": [
      { "report_id": "RPT-1001", "ts": "2025-12-01T16:05:00Z", "channel": "social", "text": "<report text>", "language": "bn", "landmark": "Beribadh", "dma_id_hint": "DMA-GUL-014", "lat": 23.7568, "lon": 90.3685, "duplicate_of": null }
    ]
  },
  "dmas": [
    {
      "dma_id": "DMA-GUL-014",
      "evaluation_time": "2025-12-01T16:14:00Z",
      "daily_rows": [
        { "ts": "2025-12-01T00:00:00Z", "metered_consumption_kl": 706.0, "night_flow_kl_h": 21.5, "inflow_kl": 778.0, "data_quality_flags": ["ok"], "row_origin": "starter" }
      ],
      "intraday_rows": [],
      "effective_flags": ["ok"],
      "sensor_status": { "sensor_id": "SNS-GUL-14A", "feed_status": "live", "last_live_at": null },
      "pressure_events": [
        { "event_id": "PE-4401", "ts_start": "2025-12-01T14:00:00Z", "ts_end": null, "severity": "medium", "pressure_kpa": 142 }
      ],
      "work_orders": [
        { "wo_id": "WO-8831", "opened_at": "2025-11-18T08:00:00Z", "type": "suspected_leak", "status": "open", "closed_at": null, "priority_hint": "high", "sla_hours_remaining": 36 }
      ],
      "critical_sites": [
        { "site_id": "SITE-001", "site_type": "clinic", "lat": 23.7551, "lon": 90.3695 }
      ]
    }
  ]
}
```

| Part | Content |
|---|---|
| `shared` | DMA master (ids, centroids, `population_est`), the landmark gazetteer, and all citizen reports with `ts` from 24 h before the earliest evaluation time in the request up to `as_of`. The Citizen role counts reports for each DMA against that DMA's own evaluation time. Reports are shared because the Citizen role itself decides which DMA a report belongs to |
| `dmas[]` | One bundle per DMA: its evaluation time, daily and intraday metric rows, effective flags, effective sensor status, pressure events, critical sites, and the work orders that were not closed at the DMA's evaluation time: `opened_at` at or before it, and `closed_at` null or later than it. A case closed by a human counts as closed from the `as_of` recorded on its `closed` audit event. Work-order objects carry `closed_at`. This keeps a frozen DMA's score unchanged when a closure arrives later |
| Evaluation time | `as_of`, or `frozen_at` for a degraded DMA, with only records observed up to that time |
| Not in the request | `ground_truth_tag`. The role input type has no such field (NO-08). **Decision:** see [ADR 0011](adr/0011-ground-truth-tag-dropped-at-ingest.md) |

**`POST /v1/score` response.**

```json
{
  "model_version": "roles-0.1.0",
  "dmas": [
    {
      "dma_id": "DMA-GUL-014",
      "roles": {
        "temporal": { "status": "ok", "score": "<0-1>", "confidence": "<0-0.9>", "patterns": [ { "type": "<pattern type>", "evidence": { "<stored field>": "<stored value>" } } ], "assumptions": ["<default used>"] },
        "hydraulic": { "status": "ok", "score": "<0-1>", "confidence": "<0-0.9>", "patterns": [], "assumptions": [] },
        "citizen": { "status": "unavailable" },
        "impact": { "status": "ok", "score": "<0-1>", "confidence": "<0-0.9>", "patterns": [], "assumptions": [] }
      }
    }
  ],
  "unresolved_reports": [ { "report_id": "<report id>", "candidate_dma_ids": ["<dma_id>"] } ]
}
```

- Each role returns `status` (`ok` or `unavailable`), `score`, `confidence`, `patterns[]`, `assumptions[]` and its role-specific fields. See [04-intelligence-roles.md](04-intelligence-roles.md).
- A role that raises an error, runs over its time budget of 0.5 s, or is listed in the `DISABLED_ROLES` setting is returned as `unavailable`, and the other roles still run. The example shows that case for the Citizen role.
- The response carries role outputs only. Fused `confidence`, `review_required`, rank and next step are produced by the fusion policy inside `api` (AI-06). See [05-fusion-and-ranking.md](05-fusion-and-ranking.md).

How `api` treats the call (RES-01):

| Outcome of the call | Result |
|---|---|
| Valid response with at least one role available | Fusion runs. An unavailable role counts as 0, is listed in `gaps`, and sets `review_required` |
| Connection refused, name not resolved, timeout (client timeout 3 s), any HTTP error, invalid response, any other exception | Fallback ranker. `ranker_reason` records which |
| All four roles `unavailable` | Fallback ranker, `ranker_reason` = `all_roles_unavailable` |

Nothing may abort a recompute. The queue endpoints are served from the stored snapshot throughout.

## 6. The `nrwctl` command line

`nrwctl` is the documented way to import the files under `Data_Pack/scenarios/` (SCN-01). It is a thin client over the operator API and runs inside the `api` container, so all ingest logic, logs and metrics stay in one place.

| Command | Endpoint it calls | Purpose |
|---|---|---|
| `nrwctl reset-baseline` | `POST /api/v1/baseline/reset` | New epoch, baseline reloaded |
| `nrwctl replay <a\|b\|c\|d\|e\|c-restore>` | `POST /api/v1/scenarios/{scenario_id}/replay` | Replay one bundle |
| `nrwctl ingest <entity> <file>` | `POST /api/v1/ingest/{entity}` | Ingest one file. The file must be under the mounted Data_Pack or `data/generated/` |
| `nrwctl refresh` | `POST /api/v1/ranking/refresh` | Recompute the ranking now |
| `nrwctl export-audit` | `GET /api/v1/audit/export` | CSV export of audit events (DLV-13) |

Planned use:

```text
docker compose exec api nrwctl reset-baseline
docker compose exec api nrwctl replay b
docker compose exec api nrwctl replay c
docker compose exec api nrwctl replay c-restore
docker compose exec api nrwctl ingest dma_metrics <path to invalid_ingest.csv under the mounted Data_Pack>
```

- `<entity>` and the scenario id are the same closed lists as in the API.
- The baseline loads automatically on first start, so `reset-baseline` is needed only to return to a clean baseline. The stored state survives `docker compose down` and `up`.
- The demo order of these commands is in [09-scenarios-and-demo.md](09-scenarios-and-demo.md).

## 7. What is deliberately absent

| Absent | Why | Consequence |
|---|---|---|
| Authentication and authorisation | CLAUDE.md does not ask for them and allows simplified roles (USR-01). **Decision:** [ADR 0013](adr/0013-no-authentication-role-switch.md) | Anyone who can reach the published port can read all data and call every endpoint, including ingest, replay and reset. Ports therefore bind to 127.0.0.1 by default. `actor` is self-declared and not verified. The 403 role check is a consistency check only |
| Pagination | CLAUDE.md does not ask for it. The queue always has 8 items | List endpoints return everything |
| Rate limiting | CLAUDE.md does not ask for it | None. The load test reports what the queue path does at modest concurrency |

These limits are restated in [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md).

## 8. Requirements covered here

| ID | Where |
|---|---|
| CAP-09, OPS-06 | Sections 2 and 4: `GET /api/v1/queue` is the documented load-test path |
| OPS-08 | Section 1.3; closed lists in sections 3.4 and 3.5 |
| OPS-09 | Section 1.4; rejection shape in section 3.4 |
| DLV-12 | `GET /api/v1/version` and the version fields of the queue response |
| DLV-13 | Section 3.7 and `nrwctl export-audit` |
| SCN-01 | Sections 3.5 and 6 |
| CASE-02, CASE-03 | Section 3.3 |
| AI-06 | Section 3.1: `confidence` and `review_required` on every item |
| RES-01 | Sections 3.1, 3.9 and 5 |
| RES-04 | Sections 3.1 and 3.9 |
| USR-04 | Section 3.2 |
| FN-01 | Section 3.4 |
