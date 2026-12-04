# Data model and ingest

> **Status:** Built (2026-12-04). The design below is implemented and tested. Results of the recorded run are in
> [`ops/evidence/`](../ops/evidence/) and are linked where a section asked for them; [15](15-requirements-traceability.md) maps every requirement to its tests and evidence.
> **Requirements source:** [`CLAUDE.md`](../CLAUDE.md). IDs in brackets, such as (AI-05), refer to it.

## What this document covers

This document describes the planned data model and the planned ingest pipeline. It says what the `Data_Pack/` contains, what will be stored, how each file will be normalised and validated, how invalid rows will be rejected and logged, how the known data quirks will be handled, and how baseline load, scenario replay and epochs will work. The ingest module is planned to run inside the `api` service (see [02-architecture.md](02-architecture.md)). What the intelligence roles do with the stored data is in [04-intelligence-roles.md](04-intelligence-roles.md).

Terms used here:

| Term | Meaning |
|---|---|
| DMA | District metering area. The Data_Pack has 8 |
| Starter row | A row from `Data_Pack/samples/` |
| Generated row | A row written by the planned history generator, never by the organisers |
| `as_of` | The data clock: the latest event time among the records stored in the current epoch (section 2.1) |
| Epoch | One baseline load. A reset starts a new epoch (section 11) |
| Batch | One ingest call for one file |

## 1. What the Data_Pack contains

Row counts are data rows (the header is not counted). They are read from the files.

| File | Rows | Purpose |
|---|---|---|
| `samples/dma_master.csv` | 8 | The 8 DMAs: name, zone code, centroid, population, pipe length |
| `samples/dma_metrics.csv` | 17 | Daily metrics. 4 days (2025-11-28 to 2025-12-01) for `DMA-GUL-014`, `DMA-DHN-003`, `DMA-MDP-007`; one day (2025-12-01) for the other five |
| `samples/citizen_reports.csv` | 5 | Reports in Bangla, English and Banglish |
| `samples/work_orders.csv` | 4 | `WO-8831`, `WO-9012`, `WO-9100`, `WO-9155`, one each for 4 DMAs |
| `samples/pressure_events.csv` | 3 | One event each for 3 DMAs; names the 3 sensors `SNS-GUL-14A`, `SNS-MDP-07B`, `SNS-DHN-03` |
| `samples/critical_sites.csv` | 5 | Clinics, schools and one hospital in 4 DMAs |
| `samples/crews.csv` | 5 | Crew shifts and availability: 2 night-shift crews and 3 off-shift day crews |
| `samples/landmark_gazetteer.csv` | 8 | Landmark and alias to DMA lookup, one landmark per DMA |
| `samples/dma_boundaries.geojson` | 2 features | Polygons for `DMA-GUL-014` and `DMA-MDP-007` only |
| `samples/invalid_ingest.csv` | 6 | Rows that must be rejected and logged (section 6) |
| `samples/holdout_injection.csv` | 2 | Optional offline self-test. Never loaded into the running system (DAT-04) |
| `scenarios/scenario_a_billing_spike/dma_metrics_overlay.csv` | 1 | Daily row for `DMA-JTR-002`, 2025-12-02, flag `billing_batch` |
| `scenarios/scenario_b_report_flood/citizen_reports_burst.csv` | 10 | Reports from 17:00Z to 17:18Z on 2025-12-01, all with landmark `Dhanmondi 27` |
| `scenarios/scenario_b_report_flood/dma_metrics_overlay.csv` | 1 | Intraday check for `DMA-DHN-003` at 2025-12-01T18:00:00Z |
| `scenarios/scenario_c_stale_pressure/pressure_feed_status.json` | 1 document | 3 sensor statuses, 2 flag-only overlays, `global_ingest_status` = `degraded` |
| `scenarios/scenario_d_combined_stress/dma_metrics_overlay.csv` | 2 | Daily rows for `DMA-MDP-007`, 2025-12-02 and 2025-12-03 |
| `scenarios/scenario_e_case_closure/work_order_update.json` | 1 document | Closes `WO-8831` |
| `scenarios/scenario_e_case_closure/dma_metrics_normalize.csv` | 1 | Daily row for `DMA-GUL-014`, 2025-12-02 |
| `schemas/*.schema.json` | 10 files | One JSON Schema per CSV entity (8) and per scenario JSON file (2) |

The design ingests all eight baseline CSV files, the GeoJSON file and both scenario JSON formats. This is well above the floor of two source types (FN-01, AMB-08, DAT-01).

Limits of the pack that shape the design:

- All data is synthetic (RDM-01). Values are not meant to match a real network (CNV-04).
- The metrics history is short: 4 days for three DMAs and one day for five. Baselines need an extended history (RDM-12; see [12-data-note.md](12-data-note.md)).
- Only 3 DMAs have a pressure sensor. Only 4 have a critical site. Only 4 have a work order. Only 2 have a polygon (RDM-09).
- Crew data covers one night: the night shifts end at 2025-12-02T02:00:00Z.
- `work_orders.csv` has no `closed_at`, `resolution_code` or `notes` columns, although the schema defines them. They will be stored as null.
- `dma_boundaries.geojson` has no schema in the pack.
- The pack is not pre-cleaned. Section 7 lists the known quirks.

## 2. Stored entities and natural keys

**Decision:** all entities are stored in one SQLite file opened only by `api` ([ADR 0002](adr/0002-sqlite-datastore-single-api-process.md)). Every natural key will be a UNIQUE constraint.

| Entity | Source | Natural key | Notes |
|---|---|---|---|
| `epochs` | One row per baseline load or reset | `epoch` | Wall-clock start, trigger (`startup`, `cli`, `api`), actor if supplied |
| `dma` | `dma_master.csv` (8 rows) | `dma_id` | |
| `dma_metrics` | `dma_metrics.csv` (17 rows), generated history (224 rows by design), Scenario A / B / D overlays, Scenario E `dma_metrics_normalize.csv` | (`dma_id`, `ts`) | `data_quality_flags` stored as an array. Extension fields in section 10 |
| `metric_flag_overlays` | Scenario C JSON `dma_metric_overlay[]`; `c-restore` | (`dma_id`, `effective_at`) | Flags only. `effective_at` is the overlay's `ts`. Never creates or changes a metric row (Q-04) |
| `sensor_feed_status` | Baseline: derived from `pressure_events.csv` (`sensor_id`, `dma_id`, `feed_status`). Scenario C JSON `sensors[]`; `c-restore` | (`sensor_id`, `effective_at`) | 3 sensors exist. The other 5 DMAs have no pressure sensor in the data |
| `ingest_status` | Scenario C JSON `global_ingest_status` | `effective_at` | Used for a banner only. It never changes any DMA's confidence |
| `citizen_reports` | `citizen_reports.csv` (5 rows), Scenario B burst (10 rows) | `report_id` | Stored as supplied. What the Citizen role concludes about a report is kept in the ranking snapshot, not here |
| `cases` | `work_orders.csv` (4 rows), Scenario E update, operator-opened cases | `case_id`; `wo_id` unique when present | **Decision:** each work order is stored as one case ([ADR 0005](adr/0005-work-orders-stored-as-cases.md), [06-case-workflow.md](06-case-workflow.md)). Keeps a hash of the work-order row as last ingested |
| `pressure_events` | `pressure_events.csv` (3 rows) | `event_id` | |
| `critical_sites` | `critical_sites.csv` (5 rows) | `site_id` | `DMA-BRD-005`, `DMA-MDP-019`, `DMA-MOT-012`, `DMA-UTT-011` have none |
| `crews` | `crews.csv` (5 rows) | `crew_id` | |
| `landmark_gazetteer` | `landmark_gazetteer.csv` (8 rows) | `landmark_id` | `aliases` kept as the pipe-separated string the schema declares (RDM-11) |
| `dma_boundaries` | `dma_boundaries.geojson` | `dma_id` | 2 polygons (RDM-09, DAT-02) |
| `ingest_batches` | One row per ingest call | `batch_id` | Epoch, source, entity, safe file name, content hash, status (`running`, `complete`, `failed`), accepted / rejected / unchanged counts, times |
| `ingest_rejections` | One row per rejected item | (`batch_id`, `row_number`) | `reason_code`, `field`. Never the raw row or the offending value (OPS-09) |
| `ranking_snapshots` | One per recompute | `snapshot_id` | See [05-fusion-and-ranking.md](05-fusion-and-ranking.md) |
| `fusion_records` | One per DMA per snapshot | (`snapshot_id`, `dma_id`) | Kept for every snapshot, never overwritten |
| `audit_events` | Append-only | `event_id` | Triggers abort any UPDATE or DELETE; `test_ingest.py::test_history_tables_are_append_only` attempts both and passes. See [06-case-workflow.md](06-case-workflow.md) |

There is no stored entity or column for `ground_truth_tag` (section 12).

### 2.1 Which value is in force at `as_of`

**Decision:** the system uses a data clock, not the wall clock ([ADR 0006](adr/0006-data-clock-as-of.md)). The data is dated 2025 and the demo runs later, so "now" must come from the data.

- `as_of` is the latest event time among the records stored in the current epoch. It is derived at every recompute. No operator types it.
- Only data-supplied timestamps count: `dma_metrics.ts` (daily rows and intraday checks), metric-flag-overlay `ts`, `citizen_reports.ts`, `pressure_events.ts_start` and `ts_end`, sensor `last_live_at`, and work-order `opened_at` and `closed_at` as supplied in a work-order file or a work-order update (cases with `source = work_order` only). Crew shift bounds do not count: they are a schedule, not an observation.
- Human case actions never move the data clock. An operator-opened case and a human `close` record the wall-clock time only in the audit `ts`, together with the `as_of` in force.
- A daily row describes the day starting at its `ts` (RDM-02). By design it counts as available at that `ts`. The pack itself does this: the starter row for 2025-12-01T00:00:00Z sits beside reports from that evening.
- On the baseline, `as_of` is 2025-12-01T16:14:00Z, the `ts` of `RPT-1003`, the latest starter report.

Rules for the entities that change over time:

| Question | Rule |
|---|---|
| What is `effective_at`? | It comes from the data, never from the wall clock. For a feed-status document it is the latest timestamp inside the document: 2025-12-01T18:00:00Z for Scenario C. It applies to that document's sensor rows and to its `global_ingest_status` |
| Baseline sensor rows | A row derived from `pressure_events.csv` takes `effective_at` = that event's `ts_start` and `last_live_at` = null. It is shown as "no feed timestamp" and no delay is computed. The `effective_at` of such a row only orders the rows; it is not an observation time and is not used for the one-day late-data test of the `missing_or_late_data` rule, which uses `last_live_at` and skips a null value (see [05-fusion-and-ranking.md](05-fusion-and-ranking.md)) |
| Effective sensor status | The row with the greatest `effective_at` that is not later than `as_of`. The status is the supplied one; it is not inferred from time |
| Effective metric flags of a DMA | The flags of whichever is newer: its newest daily row up to `as_of`, or its newest overlay with `effective_at` up to `as_of`. A later overlay replaces an earlier one. A later daily row replaces an earlier overlay |
| Last known reading | The newest daily row. It keeps its own `ts` as the observation time (SCN-C3, SCN-C4) |
| What effective flags are used for | The DMA's freshness only. Baseline statistics use each row's own stored flags |

Overlays are never merged into `dma_metrics` rows. They never change a row's `ts`, values or own flags.

**Open:** `sla_hours_remaining` is used as supplied at ingest. It is not counted down as `as_of` moves. See [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md).

## 3. The ingest pipeline

Every file takes the same path, whether it arrives through the baseline load, a scenario replay, the CLI or the API (`POST /api/v1/ingest/{entity}`, see [08-api.md](08-api.md)).

```mermaid
flowchart TD
    entry["Ingest call: one file for one entity"] --> read["1 Read: UTF-8, size limit, header has the required columns"]
    read --> fileok{"File usable?"}
    fileok -->|"no"| failed["Batch recorded as failed with file_invalid. Nothing written"]
    fileok -->|"yes"| norm["2 Normalise each row or item"]
    norm --> normok{"Cell count, numbers and timestamps valid?"}
    normok -->|"no"| reject["Reject this item only"]
    normok -->|"yes"| req{"3 Required fields present?"}
    req -->|"no"| reject
    req -->|"yes"| schema{"4 Valid against the Data_Pack schema?"}
    schema -->|"no"| reject
    schema -->|"yes"| ref{"5 Referenced dma_id or wo_id exists?"}
    ref -->|"no"| reject
    ref -->|"yes"| key{"6 Natural key already stored?"}
    key -->|"no"| write["7 Write the record: accepted"]
    key -->|"yes, identical"| same["Count as unchanged. Write nothing"]
    key -->|"yes, different"| reject
    reject --> rejlog["7 Write ingest_rejections row and one ingest.reject log line"]
    write --> batch["8 Batch record: status and accepted, rejected, unchanged counts"]
    same --> batch
    rejlog --> batch
    batch --> any{"9 At least one item accepted?"}
    any -->|"yes"| recompute["One recompute after the commit"]
    any -->|"no"| none["No recompute. Ranking untouched"]
```

Notes on the diagram:

- The numbers 1 to 9 are the diagram's own. Sections 4 and 5 number the normalisation steps and the validation checks separately.
- Each row gets one reason code: the code of the first check that fails.
- Within a CSV file, valid rows are accepted and invalid rows are rejected one by one (RES-02).
- Each batch is one transaction. A batch that fails as a whole writes no data and is recorded as `failed`.
- A scenario JSON file takes the same steps with one difference. Diagram step 4 validates the whole document. A document that fails is rejected as one item and nothing from it is applied. A valid document is then split into items (each sensor, each overlay, the global status) for diagram steps 5 and 6.
- Inside a baseline load, a reset or a replay, the files do not recompute on their own. The whole operation is followed by one recompute (section 11).

## 4. Normalisation steps

Normalisation runs before validation, in this order.

| Step | What happens | IDs |
|---|---|---|
| 1 | Read the CSV as UTF-8 (a byte-order mark is tolerated). Every cell is read as a string. A row whose cell count differs from the header is rejected as `malformed_row`. `row_number` is the 1-based line number, with the header as line 1. Cells are trimmed. An empty string becomes null | OPS-08 |
| 2 | A null in an optional field whose schema type does not allow null is removed, so the field is absent. A null where the schema allows null stays null. Steps 3 to 5 are skipped for null and absent values. This keeps the starter files valid (empty `parent_dma_id`, `ts_end`, `lat`, `lon`, `duplicate_of`, `dma_id_hint`) | DAT-05 |
| 3 | The literal string `null` in `assignee_role` becomes null | Q-05 |
| 4 | Numeric fields: the cell must be a plain ASCII decimal number and the value must be finite. Anything else (`abc`, `nan`, `inf`, `1_000`, Bangla digits) is rejected as `not_a_number`. Latitude must be within -90 to 90 and longitude within -180 to 180 | INV-05, OPS-08 |
| 5 | `data_quality_flags`: the CSV string is split on the pipe character into an array. The Scenario C JSON already supplies an array | Q-01, CNV-01 |
| 6 | Timestamps must have the form `YYYY-MM-DDTHH:MM:SSZ` (UTC) and must parse. Otherwise the row is rejected as `invalid_timestamp`. A timestamp later than the host's wall-clock time plus 24 hours is also `invalid_timestamp`, because one far-future value would move the data clock for every DMA | INV-02, CNV-03, OPS-08 |
| 7 | `ground_truth_tag` is removed from the record and discarded. Only the count per batch is logged. `notes_for_team_validation` and any other undeclared column are ignored; the number of unknown columns is logged, not their names | NO-08, CNV-02 |
| 8 | `row_origin` is set from where the file came from, never from the file's content (section 10). `generator_version` is kept from the generated CSV | DAT-07 |
| 9 | `is_intraday` is derived: true when the time part of `ts` is not `00:00:00Z` | RDM-03 |

Example with a real starter row (line 8 of `samples/dma_metrics.csv`):

```text
DMA-DHN-003,2025-11-30T00:00:00Z,520.8,12.5,391.5,billing_batch,billing_batch_artifact
```

Planned record after normalisation. The tag is gone and the flags are an array:

```json
{
  "dma_id": "DMA-DHN-003",
  "ts": "2025-11-30T00:00:00Z",
  "metered_consumption_kl": 520.8,
  "night_flow_kl_h": 12.5,
  "inflow_kl": 391.5,
  "data_quality_flags": ["billing_batch"],
  "row_origin": "starter",
  "is_intraday": false,
  "batch_id": "<batch id>"
}
```

## 5. Validation rules and reason codes

Validation runs after normalisation, in this order.

| Order | Check | Result when it fails |
|---|---|---|
| 1 | Required-field check. A required field that is null or absent | `missing_required_field`. It runs before schema validation so that an empty `dma_id` gets this code (INV-06) |
| 2 | JSON Schema validation against the matching, unmodified file in `Data_Pack/schemas/` (DAT-05) | `schema_violation` with the schema path. Covers the minimum of INV-01 and the enum of INV-04 |
| 3 | Referential checks. `dma_id` must exist in `dma`. A work-order update's `wo_id` must exist | `unknown_dma_id` (INV-03), `unknown_wo_id` |
| 4 | Natural-key check against the record as last ingested from a file (its stored hash) | Identical: counted as `unchanged`, nothing written. Different: rejected as `conflicting_duplicate` |

Details:

- None of the provided schemas sets `additionalProperties: false`, so the extension fields of section 10 are schema-valid.
- `dma_boundaries.geojson` has no schema in the pack. Ingest will check that it is a FeatureCollection of Polygon features with in-range coordinates.
- A citizen report with an unknown `dma_id_hint` is not rejected. The report is kept, the hint is ignored, and the report is flagged for location review (Q-06).
- The work-order `type` value `illegal_connection_review` is a valid enum value and is accepted. It is shown as "Connection review – needs verification" and is a review category only (NO-15).
- Natural-key identity compares the schema's own fields after normalisation: numbers by value, flags as a set. Extension fields and `ground_truth_tag` are excluded. The comparison is against what a file last supplied, never against state an operator has changed.
- Because a differing row is rejected and never overwrites, a starter row can never be altered by a later file (NO-11, DAT-07).
- A work-order update is not subject to the natural-key rule. It is a separate entity with its own idempotency key (see [06-case-workflow.md](06-case-workflow.md)).

Reason codes:

| Code | Meaning |
|---|---|
| `file_invalid` | The file is not UTF-8, cannot be parsed, lacks a required column in the header, or is over the size limit (default 2 MiB). The whole batch fails |
| `malformed_row` | The row's cell count differs from the header |
| `not_a_number` | A numeric cell is not a plain finite decimal number, or a coordinate is out of range |
| `invalid_timestamp` | A timestamp is not UTC `YYYY-MM-DDTHH:MM:SSZ`, does not parse, or is too far in the future |
| `missing_required_field` | A required field is null or absent |
| `schema_violation` | The record fails the Data_Pack JSON Schema |
| `unknown_dma_id` | The `dma_id` is not in the DMA master list |
| `unknown_wo_id` | A work-order update names a `wo_id` that is not stored |
| `conflicting_duplicate` | The natural key exists with different content |

Input validation beyond the rows (OPS-08): the entity name and the scenario id are closed lists mapped to a fixed folder and schema, so a path is never built from a raw string. Stored file names are reduced to a safe base name. See [08-api.md](08-api.md).

What a rejection records (OPS-09): an `ingest_rejections` row and one log line with `batch_id`, the safe file name, `row_number`, `reason_code` and `field`. Neither the raw row nor the offending value is stored or logged. Illustrative shape of the log line for INV-01 (key names may differ in the build):

```json
{
  "level": "WARNING",
  "service": "api",
  "component": "ingest",
  "event": "ingest.reject",
  "batch_id": "<batch id>",
  "file": "invalid_ingest.csv",
  "row_number": 2,
  "reason_code": "schema_violation",
  "field": "metered_consumption_kl"
}
```

### 5.1 Field contract per source file

Read from the files in `Data_Pack/schemas/`. "Nullable" means the schema type includes null.

| Schema | One record is | Required fields | Optional fields | Enums, ranges, units |
|---|---|---|---|---|
| `dma_master` | One DMA | `dma_id`, `name`, `zone_code`, `centroid_lat`, `centroid_lon` | `population_est`, `pipe_km_est`, `parent_dma_id` (nullable) | `dma_id` pattern `^DMA-[A-Z]{3}-[0-9]{3}$`; `population_est` integer, minimum 0; `pipe_km_est` minimum 0 |
| `dma_metrics` | One DMA at one `ts` | `dma_id`, `ts`, `metered_consumption_kl`, `night_flow_kl_h`, `data_quality_flags` | `inflow_kl`, `ground_truth_tag` (nullable) | The three metric values have minimum 0. Flags: `ok`, `estimated`, `stale`, `interpolated`, `billing_batch`. Units: kL per day, kL per hour for night flow (RDM-04) |
| `citizen_reports` | One report | `report_id`, `ts`, `channel`, `text`, `language` | `landmark`, `dma_id_hint`, `lat`, `lon`, `duplicate_of` (all nullable) | `channel`: `app`, `call_center`, `social`, `ward_booth`. `language`: `bn`, `en`, `mixed`. `text` at most 2000 characters |
| `work_orders` | One work order | `wo_id`, `dma_id`, `opened_at`, `type`, `status` | `priority_hint`, `sla_hours_remaining`, `assignee_role`, `closed_at`, `resolution_code`, `notes` (last four nullable) | `type`: `suspected_leak`, `meter_audit`, `pressure_survey`, `illegal_connection_review`. `status`: `open`, `assigned`, `in_progress`, `closed`, `escalated`. `priority_hint`: `low`, `medium`, `high` |
| `pressure_events` | One event | `event_id`, `dma_id`, `ts_start`, `severity`, `pressure_kpa` | `ts_end` (nullable), `sensor_id`, `feed_status` | `severity`: `low`, `medium`, `high`. `feed_status`: `live`, `stale`, `offline`. Unit: kPa |
| `critical_sites` | One site | `site_id`, `name`, `site_type`, `dma_id`, `lat`, `lon` | none | `site_type`: `school`, `clinic`, `hospital`, `other` |
| `crews` | One crew | `crew_id`, `crew_name`, `crew_type`, `shift`, `shift_start`, `shift_end`, `status` | `assignee_role`, `base_zone_code` (both nullable), `max_jobs_per_shift` | `crew_type`: `acoustic_survey`, `excavation_repair`, `pressure_survey`, `meter_audit`. `shift`: `day`, `night`. `status`: `available`, `busy`, `off_shift`. `max_jobs_per_shift` integer, minimum 1 |
| `landmark_gazetteer` | One landmark | `landmark_id`, `landmark`, `aliases`, `dma_id`, `lat`, `lon` | none | `dma_id` pattern as in `dma_master`. `aliases` is one string |
| `pressure_feed_status` | One status document | `global_ingest_status`, `sensors`, `dma_metric_overlay` | `_note` | Status: `ok`, `degraded`, `down`. Each sensor needs `sensor_id`, `dma_id`, `feed_status`, `last_live_at`. Each overlay needs `dma_id`, `ts`, `data_quality_flags` (array) |
| `work_order_update` | One partial update | `wo_id`, `status` | `closed_at`, `resolution_code`, `notes` (all nullable) | `status` as in `work_orders` |

## 6. The six invalid rows (INV-01 to INV-06)

`samples/invalid_ingest.csv` has 6 data rows on lines 2 to 7. By design all six are rejected and none is accepted (Q-08, RES-02). The file is not part of the baseline load. It is run separately (DAT-03):

```text
docker compose exec api nrwctl ingest dma_metrics <path to invalid_ingest.csv under the mounted Data_Pack>
```

The planned result is a batch with 6 rejected and 0 accepted, six `ingest_rejections` rows, six log lines, and no recompute.

Result (recorded run, 2026-12-04): batch status `complete` with 0 accepted, 6 rejected and 0 unchanged; the six rejections carry exactly the line numbers, fields and reason codes of the table below, and six `ingest.reject` log lines at WARNING carry the same codes and no value ([response](../ops/evidence/ingest/01-invalid-ingest-response.json), [stored rejections](../ops/evidence/ingest/02-rejections.json), [log lines](../ops/evidence/logs/excerpts/ingest-rejections.jsonl)).

| ID | Line | Row as it is in the file | Rule it breaks | Reason code | Caught at |
|---|---|---|---|---|---|
| INV-01 | 2 | `DMA-GUL-014,2025-12-02T00:00:00Z,-50.0,18.9,745.0,ok,` | `metered_consumption_kl` below the schema `minimum: 0` | `schema_violation` | Validation 2 (schema) |
| INV-02 | 3 | `DMA-GUL-014,not-a-timestamp,707.0,18.9,745.0,ok,` | `ts` is not a UTC timestamp (schema `format: date-time`) | `invalid_timestamp` | Normalisation 6 |
| INV-03 | 4 | `DMA-XXX-999,2025-12-02T00:00:00Z,707.0,18.9,745.0,ok,` | `dma_id` is not in `dma_master.csv` | `unknown_dma_id` | Validation 3 (referential) |
| INV-04 | 5 | `DMA-DHN-003,2025-12-02T00:00:00Z,382.5,12.4,392.0,unknown_flag,` | Flag is not one of the five allowed tokens (CNV-01) | `schema_violation` | Validation 2 (schema), after the split of normalisation 5 |
| INV-05 | 6 | `DMA-MDP-007,2025-12-02T00:00:00Z,abc,23.4,715.0,ok,` | `metered_consumption_kl` is not a number | `not_a_number` | Normalisation 4 |
| INV-06 | 7 | `,2025-12-02T00:00:00Z,400.0,15.0,410.0,ok,` | Required field `dma_id` is empty | `missing_required_field` | Validation 1 (required), after empty becomes null in normalisation 1 |

Why a simpler check would miss three of them:

| ID | The simpler check | Why it would let the row through | What the design does instead |
|---|---|---|---|
| INV-02 | Rely on `format: date-time` in the schema | JSON Schema validators do not enforce `format` unless format checking is switched on with its extra dependency. The row would pass as a plain string | Ingest checks every timestamp explicitly in normalisation step 6 |
| INV-03 | Schema validation, or a pattern check on the ID | In the `dma_metrics` schema `dma_id` is only `type: string`. `DMA-XXX-999` also matches the pattern `^DMA-[A-Z]{3}-[0-9]{3}$` of the `dma_master` schema. It looks like a valid ID | A referential check against the stored DMA master list |
| INV-06 | Schema `required` and `type: string` | In a CSV the column is present and the cell is an empty string. An empty string is a string, so both rules pass | Empty becomes null first; then the required-field check runs before the schema check |

The natural-key check runs last. So the reason code of each of the six rows does not depend on which scenarios were replayed before the file is run.

## 7. Data quirks (Q-01 to Q-08)

"Where" names the normalisation (N) or validation (V) step. Role behaviour is described in [04-intelligence-roles.md](04-intelligence-roles.md).

| ID | Quirk | Planned handling | Where | Planned test |
|---|---|---|---|---|
| Q-01 | `data_quality_flags` is a string in CSV and an array in the schema | Split on the pipe character before validation. The array is then checked against the five-token enum | N5, V2 | `ok` becomes `["ok"]`; `stale\|estimated` becomes two tokens; all 17 starter rows pass the schema |
| Q-02 | `duplicate_of` is set on only some duplicates | Ingest stores `duplicate_of` as supplied, null when empty. Finding the other duplicates is the Citizen role's work | N1, N2; Citizen role | The burst keeps its 4 explicit links to `RPT-B-0001` and stores the other 6 rows with null. Role test with the explicit links hidden |
| Q-03 | Mixed languages; the `language` label is not always right; some reports lack `lat` / `lon` | The label is validated against the enum and stored, but no logic trusts it. Empty `lat` / `lon` become null, which the schema allows | N2, V2; Citizen role | `RPT-1010` and `RPT-1020` (Banglish text labelled `en`) are accepted with the label kept; the role must detect `banglish`. `RPT-1003` and the 7 burst reports without coordinates are accepted |
| Q-04 | Scenario C overlays carry flags but no metric values | Overlays go to `metric_flag_overlays`. They never write to `dma_metrics`. The last known readings keep their own `ts` (SCN-C3, SCN-C4) | V2 (whole document), then a separate entity | After Scenario C every stored metric value and `ts` is unchanged. Effective flags are `stale`, `estimated` for `DMA-GUL-014` and `stale` for `DMA-MDP-007`, effective 2025-12-01T18:00:00Z |
| Q-05 | A missing `assignee_role` is written as the literal string `null` | Converted to null | N3 | `WO-9100` and `WO-9155` are stored with no assignee role, and their cases get the default owner (see [06-case-workflow.md](06-case-workflow.md)) |
| Q-06 | Some reports have no `dma_id_hint` | An empty hint is null and the report is accepted. An unknown hint is ignored and flagged. The Citizen role maps landmark or text to a DMA, or marks the report for review; it never guesses (RDM-11) | N2, V3; Citizen role | `RPT-B-0005`, `RPT-B-0007`, `RPT-B-0009` are accepted with a null hint. Role test: the text "Mirpur" alone goes to review |
| Q-07 | A `billing_batch` row raises `metered_consumption_kl` but not `inflow_kl`, so apparent loss is negative | The row is valid and is accepted with its flag. Negative apparent loss is not a rejection reason. The Temporal role reads it as a billing artifact, not as suspected loss | V2; Temporal role | `DMA-DHN-003` on 2025-11-30 (metered 520.8, inflow 391.5) and the Scenario A row for `DMA-JTR-002` (612.0, 462.0) are accepted and keep the flag |
| Q-08 | `invalid_ingest.csv` holds rows that must be rejected | Reject and log each row with its reason (section 6) | N4, N6, V1, V2, V3 | One assertion per row: line number, reason code and field; 0 accepted; stored data unchanged; no recompute |

## 8. CSV conventions (CNV-01 to CNV-04)

| ID | Convention | How the design follows it |
|---|---|---|
| CNV-01 | `data_quality_flags` is one token or pipe-separated tokens. Only `ok`, `estimated`, `stale`, `interpolated`, `billing_batch` are allowed | Normalisation step 5 splits the string. The schema enum rejects any other token (INV-04). Generated rows are not marked with a new flag token; they use `row_origin` (section 10) |
| CNV-02 | `ground_truth_tag` is for offline validation only | Dropped in normalisation step 7 and stored nowhere (section 12, NO-08) |
| CNV-03 | All timestamps are UTC (`Z`). Bangladesh local time is UTC+6 | Normalisation step 6 accepts only the `Z` form. Storage and computation are in UTC. Display shows UTC and UTC+6 with the zone label (see [07-operator-ui.md](07-operator-ui.md)) |
| CNV-04 | All values are synthetic. Measure change against each DMA's own baseline | Ingest applies no rule based on real-network levels to the metric values; their only limit is the schema minimum of 0. The roles compare each DMA with its own baseline (see [04-intelligence-roles.md](04-intelligence-roles.md)) |

## 9. Data_Pack README facts (RDM-01 to RDM-12)

| ID | Fact | How the design honours it |
|---|---|---|
| RDM-01 | All data is synthetic. A zone code is not an area abbreviation | `zone_code` is stored as supplied and is never expanded into a place name. No basemap is used; the map is labelled "synthetic coordinates" |
| RDM-02 | `ts` is UTC. A daily row at `T00:00:00Z` describes the day starting then | The natural key is (`dma_id`, `ts`). A daily row counts as available at its own `ts`. Baselines are per day |
| RDM-03 | `night_flow_kl_h` is the day's minimum overnight flow. An intraday overlay is a point-in-time check | `is_intraday` is derived at ingest. Intraday rows are kept out of the daily series. The only one in the pack is the Scenario B row at 2025-12-01T18:00:00Z |
| RDM-04 | `inflow_kl` is measured inflow per day. `metered_consumption_kl` is billed or metered consumption per day | Values are stored as supplied, under the pack's field names, with no unit conversion |
| RDM-05 | Apparent loss = `inflow_kl - metered_consumption_kl`. It widens when a leak starts | Both values are stored. The Temporal role computes apparent loss from them |
| RDM-06 | Night flow stays below `inflow_kl / 24` in every row | Every generated row keeps this true (see [12-data-note.md](12-data-note.md)) |
| RDM-07 | A `billing_batch` row raises metered consumption only; apparent loss goes negative. It is not a leak | Such rows are accepted (Q-07). Starter example: `DMA-DHN-003` on 2025-11-30. The Scenario A file itself targets `DMA-JTR-002` on 2025-12-02, so nothing is tied to one DMA |
| RDM-08 | A demand surge raises metered consumption and inflow together, with night flow flat | The rows are stored as normal daily rows. Telling surge from loss is the Temporal role's work |
| RDM-09 | `dma_boundaries.geojson` has polygons for 2 of 8 DMAs | The 2 polygons are loaded (DAT-02). The other 6 DMAs are shown from the centroids in `dma_master.csv` |
| RDM-10 | On the evening of 2025-12-01 only `CREW-N1` is available. Shift times are UTC. `assignee_role` matches `work_orders.csv` | Crews are stored as supplied and keyed by `crew_id`, because `CREW-N1` and `CREW-N2` share one role. Shift bounds do not move `as_of`. Availability is evaluated at `as_of` (see [05-fusion-and-ranking.md](05-fusion-and-ranking.md)) |
| RDM-11 | `aliases` is pipe-separated. Vague text should be flagged for review, not guessed | `aliases` is stored as one string, as the schema declares. The Citizen role reads the single aliases when matching and sends unclear locations to review |
| RDM-12 | Baselines are short. Extend them and label generated rows | A generated history is loaded through the same pipeline and labelled `row_origin = generated` (section 10) |

## 10. Schema extensions (DAT-05)

The Data_Pack schema files are used unmodified. The design adds the items below. All are outside the provided schemas and none changes a supplied value.

| Extension | On | Value | Why |
|---|---|---|---|
| `row_origin` | Ingested records; on `dma_metrics` it is the label that marks generated rows | `starter` (`Data_Pack/samples/`), `scenario_a` to `scenario_e` (`Data_Pack/scenarios/`), `generated` (`data/generated/dma_metrics_history.csv`), `generated_restore` (`c-restore`). Set from the source of the file, never from its content | DAT-07, NO-11, RDM-12 |
| `generator_version` | Generated `dma_metrics` rows | Kept from the generated CSV | DAT-07 |
| `is_intraday` | `dma_metrics` | True when the time part of `ts` is not `00:00:00Z` | RDM-03 |
| `batch_id` | `dma_metrics` | The ingest batch that wrote the row | Traceability to `ingest_batches` |
| `metric_flag_overlays` | New entity | Flag-only overlays with `effective_at` | Q-04, SCN-C3, SCN-C4 |
| `sensor_feed_status` | New entity | Status per sensor with `effective_at` and `last_live_at` | SCN-C1 |
| `ingest_status` | New entity | `global_ingest_status` with `effective_at`; banner only | AMB-02 |

**Decision:** generated rows are marked with the extension field `row_origin`, not with a new `data_quality_flags` token ([ADR 0010](adr/0010-row-origin-label-for-generated-rows.md)). A sixth token would break the five-token enum (CNV-01) and would be rejected like INV-04.

The generated history, in short (details and limitations in [12-data-note.md](12-data-note.md)):

- 28 daily rows per DMA, ending the day before that DMA's first starter row: 2025-10-31 to 2025-11-27 for `DMA-GUL-014`, `DMA-DHN-003`, `DMA-MDP-007`; 2025-11-03 to 2025-11-30 for the other five. 224 rows by design.
- The CSV is planned at `data/generated/dma_metrics_history.csv`. It holds the `dma_metrics` schema columns plus `generator_version`, and a `row_origin` column with the value `generated` as a visible label. Ingest does not trust that column: it sets `row_origin = generated` from the file's location. It is loaded through the same validator as every other file.
- Generated dates never overlap starter or scenario dates. Starter rows are never edited. A test compares the stored starter rows with the Data_Pack files (NO-11; `test_ingest.py::test_starter_rows_stored_unchanged`, passes).

Other differences from the pack, stated for completeness: work orders are stored as cases ([ADR 0005](adr/0005-work-orders-stored-as-cases.md)); `ground_truth_tag` is not stored (section 12); `epochs`, `ingest_batches` and `ingest_rejections` are the platform's own records.

## 11. Baseline load, replay, idempotency and epochs

**Decision:** a reset starts a new epoch and keeps the audit trail ([ADR 0015](adr/0015-baseline-epochs-keep-audit-append-only.md)). The scenario walk-through and the demo order are in [09-scenarios-and-demo.md](09-scenarios-and-demo.md).

| Operation | What it does |
|---|---|
| Baseline load | Runs automatically when no committed epoch exists, and as part of `reset-baseline`. One transaction: the 8 files of DAT-01 in dependency order (`dma_master` first), then `dma_boundaries.geojson`, then the generated history; one case is created per work order; the new epoch row is committed last. `reset-baseline` is followed by one recompute (trigger `cli` or `api`). On first start the automatic baseline load is followed only by the start-up recompute (trigger `startup`): one recompute, one snapshot |
| `reset-baseline` | Starts a new epoch. The state tables are rebuilt from the files. Audit events, ingest rejections, batches and snapshots are kept and carry their epoch number, so the audit log is never deleted (CASE-04). If the reset fails, the old epoch stays current. Logged as `baseline.reset` |
| `replay <scenario>` | Reads the scenario folder from the read-only Data_Pack mount (and `data/generated/` for `c-restore`) in a fixed file order (E: the work-order update first, then the metrics), through the same ingest path, in one transaction. Either the whole scenario is applied or nothing is, and the failing file is reported. Then one recompute if at least one item was accepted |

What each replay adds, read from the files:

| Replay | Records | `as_of` after it, on a fresh baseline |
|---|---|---|
| `a` | 1 daily row for `DMA-JTR-002`, 2025-12-02 | 2025-12-02T00:00:00Z |
| `b` | 10 reports and 1 intraday row for `DMA-DHN-003` | 2025-12-01T18:00:00Z |
| `c` | 3 sensor statuses, 2 flag overlays (`DMA-GUL-014`, `DMA-MDP-007`), the global status | 2025-12-01T18:00:00Z |
| `c-restore` (generated, labelled; AMB-09) | 3 sensors `live` with `last_live_at` 2025-12-01T19:00:00Z, flags `ok` for the two DMAs, global status `ok` | 2025-12-01T19:00:00Z |
| `d` | 2 daily rows for `DMA-MDP-007`, 2025-12-02 and 2025-12-03 | 2025-12-03T00:00:00Z |
| `e` | 1 work-order update for `WO-8831` (`closed_at` 2025-12-01T20:15:00Z) and 1 daily row for `DMA-GUL-014`, 2025-12-02 | 2025-12-02T00:00:00Z |

Idempotency and order (EVT-06):

- Replaying a scenario twice changes nothing. Every item is `unchanged` and no new snapshot is written.
- B and C touch disjoint records and both leave `as_of` at 18:00Z. Scoring is a function of the stored data only, so the design goal is that B then C gives the same queue as C then B. Planned tests compare the queue per DMA for both orders.
- Recorded run (2026-12-04): B then C and C then B gave the same rank, score, confidence, review flag, degraded flag, freeze time and conflicts for every DMA (`equal_per_dma: true`). Replaying B alone, and then B and C together, a second time reported every item `unchanged` and kept the same snapshot id ([order comparison](../ops/evidence/scenarios/bc-08-order-comparison.json), [B again](../ops/evidence/scenarios/b-05-replay-again.txt), [B and C again](../ops/evidence/scenarios/bc-09-replay-both-again.txt)).
- Replays A, D and E carry rows for 2025-12-02 or 2025-12-03, so they move `as_of` forward. The 6-hour report window then no longer contains the Scenario B burst. Replay A, D and E after B and C, or on a fresh baseline.
- Writes go through one in-process writer; each write is one short transaction.

## 12. `ground_truth_tag`: dropped at ingest

**Decision:** `ground_truth_tag` is removed at ingest and stored nowhere in the running system ([ADR 0011](adr/0011-ground-truth-tag-dropped-at-ingest.md)). This is how the design keeps the tag out of ranking logic (NO-08, CNV-02).

- Where the column appears: `samples/dma_metrics.csv` (5 of 17 rows carry a value), the four scenario metric CSV files, `samples/invalid_ingest.csv` (always empty) and `samples/holdout_injection.csv`.
- Normalisation step 7 removes the field. Only the count per batch is logged, never a value.
- There is no column for it in any table. The input type of the roles has no such field.
- The natural-key comparison ignores it, so a tagged and an untagged copy of the same row count as identical.
- Dropping it keeps the record schema-valid: the schema lists the field as optional.
- The offline validation harness reads the tag straight from the Data_Pack files. It is not part of the running system (see [04-intelligence-roles.md](04-intelligence-roles.md)).
- Guard: a test fails if any module of the running system refers to `ground_truth_tag` outside the single line that drops it (`test_ingest.py::test_ground_truth_tag_only_named_where_it_is_dropped`, passes).

## 13. Planned ingest tests (DLV-11)

All tests are automated tests under `tests/`. Result (test run, 2026-12-04, commit `503554e`): the whole suite passes, 243 tests (`.venv/bin/python -m pytest`). The last column names the tests that cover each group; all of them pass.

| Group | Planned assertions | IDs | Tests |
|---|---|---|---|
| Baseline load | Stored starter-row counts equal the file counts of section 1, with generated rows counted separately; 2 polygons; 3 baseline sensor rows; 4 cases; the generated rows carry `row_origin = generated` | DAT-01, DAT-02, DAT-07 | `test_ingest.py::test_baseline_counts` (8 DMAs, 17 starter and 224 generated metric rows, 2 polygons, 3 sensor rows, 4 cases) |
| Starter rows unchanged | Stored starter rows equal the Data_Pack files, after the baseline and after every replay | NO-11, DAT-07 | `test_ingest.py::test_starter_rows_stored_unchanged` after the baseline; `test_scenarios.py::test_scn_b1_replay_counts_and_store`, `test_scn_d1_two_rows_one_snapshot` and `test_scn_e4_new_row_and_starter_rows_unchanged` after the B, D and E replays; `test_scn_c3_readings_kept` after C |
| Invalid rows | One test per row of section 6: line number, reason code, field. 6 rejected, 0 accepted, no recompute | INV-01 to INV-06, DAT-03, RES-02, Q-08 | `test_ingest.py::test_invalid_ingest_rejects_all_six_with_reasons`, `test_each_invalid_row_alone` (one case per row); recorded run in section 6 |
| Quirks | One test per quirk, as listed in section 7 | Q-01 to Q-08 | `test_ingest.py::test_q01_flags_string_normalised_to_array`, `test_q02_duplicate_of_stored_as_supplied`, `test_q03_language_kept_and_missing_coordinates_null`, `test_q04_overlay_never_changes_metric_rows`, `test_q05_literal_null_assignee_is_missing_and_owner_defaulted`, `test_q06_reports_without_hint_accepted`, `test_q07_negative_apparent_loss_is_accepted`; Q-08 by the invalid-row tests |
| Conventions | A flag outside the five tokens is rejected; a timestamp without `Z` is rejected; a timestamp beyond wall clock plus 24 hours is rejected | CNV-01, CNV-03, OPS-08 | `test_ingest.py::test_conventions_rejected` (a sixth flag token, a timestamp without `Z`, a `+06:00` offset, a year-2999 timestamp, `1e3`, a short row) |
| Whole-file failures | Not UTF-8, unparseable, a required column missing from the header, over the size limit: batch `failed`, nothing written | OPS-08 | `test_ingest.py::test_whole_file_failures_write_nothing`, `test_oversize_file_rejected`, `test_invalid_json_document_is_file_invalid` |
| Mixed file | A file with valid and invalid rows: valid rows accepted, invalid rows rejected one by one | RES-02 | `test_ingest.py::test_mixed_file_keeps_valid_rows` |
| Reject log content | No log line and no `ingest_rejections` row holds a raw row or an offending value | OPS-09 | `test_ingest.py::test_reject_log_has_no_raw_values`; `test_ui.py::test_ingest_page_shows_reason_codes_never_values` |
| Natural keys | The same row again is `unchanged`; a changed row with a starter key is `conflicting_duplicate` and the stored row is unchanged | NO-11, DAT-07 | `test_ingest.py::test_same_row_unchanged_changed_row_conflicting` |
| Overlay | After Scenario C every stored metric value and `ts` is unchanged | Q-04, SCN-C3 | `test_ingest.py::test_q04_overlay_never_changes_metric_rows`; `test_scenarios.py::test_scn_c3_readings_kept` |
| Replay | A scenario replayed twice writes no new snapshot; B then C equals C then B | EVT-06 | `test_ingest.py::test_feed_status_replayed_twice_is_unchanged`; `test_scenarios.py::test_b_and_c_twice_change_nothing`, `test_b_then_c_equals_c_then_b_through_the_api`; `test_fusion.py::test_b_then_c_equals_c_then_b` |
| Epochs | After a reset, audit events, rejections, batches and snapshots of the old epoch still exist; a failed reset leaves the old epoch current | CASE-04 | `test_ingest.py::test_reset_keeps_history_and_starts_new_epoch`, `test_failed_reset_keeps_old_epoch`, `test_history_tables_are_append_only` |
| Tag guard | No module of the running system refers to `ground_truth_tag` outside the drop line | NO-08, CNV-02 | `test_ingest.py::test_ground_truth_tag_only_named_where_it_is_dropped` (exactly one literal, in `nrw/ingest/entities.py`), `test_ground_truth_tag_never_stored` |
| Review category | A work order of type `illegal_connection_review` is accepted and changes no score and no pattern | NO-15 | `test_ingest.py::test_illegal_connection_review_type_accepted`; `test_roles.py::test_illegal_connection_review_changes_no_score_or_pattern` |
