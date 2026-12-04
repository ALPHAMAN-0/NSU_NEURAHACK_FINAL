# Data note

> **Status:** Built (2026-12-04). The design below is implemented and tested. Results of the recorded run are in
> [`ops/evidence/`](../ops/evidence/) and are linked where a section asked for them; [15](15-requirements-traceability.md) maps every requirement to its tests and evidence.
> **Requirements source:** [`CLAUDE.md`](../CLAUDE.md). IDs in brackets, such as (AI-05), refer to it.

## What this document covers

This is the required data note (DAT-09, DLV-06). It says what the `Data_Pack/` provides, what data this project plans to add, how the added data will be made and labelled, which assumptions the design makes about the data, and what the limits are. It also lists the false-positive sources that are present in the data (GRD-05). How files are parsed, validated and stored is in [03-data-and-ingest.md](03-data-and-ingest.md). How the roles use the data is in [04-intelligence-roles.md](04-intelligence-roles.md).

All times in this note are UTC. Bangladesh time is UTC+6 (CNV-03).

| Term | Meaning |
|---|---|
| DMA | District metering area. The Data_Pack has 8 |
| Apparent loss | `inflow_kl - metered_consumption_kl` for one day |
| Starter row | A row from `Data_Pack/samples/` |
| Generated row | A row written by this project, not by the organisers |
| Anchor row | The first starter metrics row of a DMA. Generated values are built around it |
| Data clock (`as_of`) | The latest event time among the stored records. It stands in for "now" |

## 1. Purpose

CLAUDE.md asks for a data note that explains how data was augmented or generated, the assumptions, and the limitations, including the baseline extension (DAT-09, EXP-05). It is one of the two notes of deliverable DLV-06. The other is [13-responsible-design-note.md](13-responsible-design-note.md).

The note answers three questions: which data comes from the organisers and which from this project; what the design assumes; and how far a result built on this data can be trusted.

| Data | Made by | Used by the running system | Label (`row_origin`) |
|---|---|---|---|
| `Data_Pack/samples/` baseline files | Organisers | Yes | `starter` |
| `Data_Pack/scenarios/` A to E | Organisers | Yes, when replayed | `scenario_a` to `scenario_e` |
| `data/generated/dma_metrics_history.csv` | This project | Yes, in the baseline load | `generated` |
| `data/generated/scenario_c_restore/pressure_feed_status.json` | This project | Yes, on `replay c-restore` | `generated_restore` |
| `samples/holdout_injection.csv` | Organisers | No. Offline test only (section 5) | Not ingested |
| `ground_truth_tag` column | Organisers | No. Dropped at ingest (section 6) | Not stored |
| Public data (weather, map data) | Nobody | None used (section 9) | Not applicable |

```mermaid
flowchart LR
    pack["Data_Pack (read-only, never edited)"]
    gen["History generator (offline tool)"]
    hist["data/generated/dma_metrics_history.csv"]
    rest["data/generated/scenario_c_restore/pressure_feed_status.json"]
    ingest["Ingest: validate, set row_origin, drop ground_truth_tag"]
    store["Store of the running system"]
    harness["Offline validation harness"]
    pack -->|"anchor row per DMA"| gen
    gen --> hist
    pack --> ingest
    hist --> ingest
    rest -->|"replay c-restore"| ingest
    ingest --> store
    pack -->|"ground_truth_tag and holdout file"| harness
    hist --> harness
```

## 2. What the Data_Pack provides and its limits

The facts below are read from the files. Row counts are data rows without the header. The full file list is in [03-data-and-ingest.md](03-data-and-ingest.md).

| Data | What the pack holds |
|---|---|
| DMAs | 8, in `samples/dma_master.csv` |
| Daily metrics | 17 rows in `samples/dma_metrics.csv`. 4 days (2025-11-28 to 2025-12-01) for `DMA-GUL-014`, `DMA-DHN-003`, `DMA-MDP-007`. One day (2025-12-01) for `DMA-JTR-002`, `DMA-UTT-011`, `DMA-BRD-005`, `DMA-MOT-012`, `DMA-MDP-019` |
| Citizen reports | 5 starter rows; 10 more in the Scenario B burst |
| Work orders | 4, one each for `DMA-GUL-014`, `DMA-MDP-007`, `DMA-DHN-003`, `DMA-JTR-002` |
| Pressure events | 3, one each for 3 DMAs. They name the only 3 sensors: `SNS-GUL-14A`, `SNS-MDP-07B`, `SNS-DHN-03` |
| Critical sites | 5, in 4 DMAs |
| Crews | 5 rows covering one night; the night shifts end at 2025-12-02T02:00:00Z |
| Landmarks | 8 gazetteer rows, one per DMA |
| Polygons | 2 of 8 DMAs (`DMA-GUL-014`, `DMA-MDP-007`) |
| Scenario metrics | A: 1 daily row. B: 1 intraday check row. D: 2 daily rows. E: 1 daily row. C carries flags only, no metric values |
| `ground_truth_tag` | Filled on 5 starter metrics rows and 3 scenario rows (A: 1, D: 2), and on the 2 holdout rows |
| Holdout | 2 partial rows in `samples/holdout_injection.csv` |
| Schemas | 10 JSON Schema files. None sets `additionalProperties: false` |

Limits that shape the design:

- **All data is synthetic.** IDs, zone codes, coordinates and polygons are invented (RDM-01). Values are not meant to match a real network, so change is measured against each DMA's own baseline, never against an absolute level (CNV-04).
- **The metrics history is too short for a baseline.** A DMA has at most 3 days before its latest starter day, and five DMAs have none. The pack itself says baselines are short and must be extended and labelled (RDM-12).
- **Coverage is partial.** Five DMAs have no pressure sensor. Four have no critical site (`DMA-BRD-005`, `DMA-MDP-019`, `DMA-MOT-012`, `DMA-UTT-011`). Four have no work order (`DMA-UTT-011`, `DMA-BRD-005`, `DMA-MOT-012`, `DMA-MDP-019`).
- **There is no file in which a stale feed returns to live.** Scenario C only degrades the feeds.
- **Few rows carry a ground-truth tag.** Eight tagged metrics rows and two holdout rows cannot support a statement about accuracy.
- **The pack is not pre-cleaned.** The known quirks and their planned handling are in [03-data-and-ingest.md](03-data-and-ingest.md).

## 3. What we add, part 1: the generated metrics history

### 3.1 Why it is needed

The Temporal role compares each day with a baseline made from the 28 daily rows before it. With fewer than 7 usable baseline rows it returns "insufficient baseline". The starter data cannot give such a window, so the design extends the metrics history with generated rows (DAT-06, RDM-12). Evidence baselines therefore come from this extended history (EXP-05). CLAUDE.md allows small generators when they are documented (DAT-11).

### 3.2 Method

| Item | Design |
|---|---|
| Tool | `tools/generate_history.py`, an offline tool. It is not part of the running system |
| Determinism | A fixed seed and a `generator_version`. The same seed and version are designed to give the same file |
| Window | 28 daily rows per DMA, ending the day before that DMA's first starter row |
| Dates | 2025-10-31 to 2025-11-27 for `DMA-GUL-014`, `DMA-DHN-003`, `DMA-MDP-007`. 2025-11-03 to 2025-11-30 for the other five |
| Size | 224 rows by design (28 rows for each of 8 DMAs). Every evaluated day then has 28 earlier days |
| Anchoring | Each value is built around the DMA's own anchor row (section 3.3), so the baseline is the DMA's own level (CNV-04) |
| Noise | Small random noise: metered consumption about ±1.5 %, night flow about ±2 %. These are initial values |
| Apparent loss | Kept close to the anchor row's apparent loss. A widening loss is the leak signature in the pack (RDM-05), so the history must not contain one |
| Shape | Stable on purpose. No weekly pattern, no leak, no billing artifact, no demand surge. The events in the starter and scenario rows then stand out |
| Constraints kept | Night flow below `inflow_kl / 24` in every row (RDM-06). No negative value. `data_quality_flags` is `ok` in every row |
| Timestamps | Daily rows at `T00:00:00Z`; each describes the day starting at that time (RDM-02) |
| No overlap | Generated dates never equal a starter date or a scenario date for the same DMA |
| No leakage | The generator never reads `ground_truth_tag` (NO-08, CNV-02) |

**Decision** (data design, no separate ADR): a 28-day window, a stable shape and anchoring on the first starter row. CLAUDE.md asks only for a meaningful, clearly labelled window (DAT-06). The reference card in CLAUDE.md uses a "28d baseline", which is why 28 days was chosen.

**Resolved during the build:** the noise is Gaussian, with a standard deviation of 1.5 % for metered consumption, 2 % for night flow and 5 % for the apparent loss added on top of metered consumption, each clipped at 3 standard deviations. It is recorded in `tools/generate_history.py` with `generator_version` `gen-0.1.0`.

### 3.3 Anchor rows

These are the first starter rows, copied from `samples/dma_metrics.csv`. Apparent loss is inflow minus metered consumption.

| DMA | Anchor date | `metered_consumption_kl` | `night_flow_kl_h` | `inflow_kl` | Apparent loss (kL) |
|---|---|---|---|---|---|
| `DMA-GUL-014` | 2025-11-28 | 700.0 | 18.2 | 735.0 | 35.0 |
| `DMA-DHN-003` | 2025-11-28 | 380.2 | 12.4 | 390.0 | 9.8 |
| `DMA-MDP-007` | 2025-11-28 | 510.0 | 15.0 | 520.0 | 10.0 |
| `DMA-JTR-002` | 2025-12-01 | 445.0 | 14.1 | 460.0 | 15.0 |
| `DMA-UTT-011` | 2025-12-01 | 398.0 | 11.2 | 405.0 | 7.0 |
| `DMA-BRD-005` | 2025-12-01 | 378.0 | 8.5 | 400.0 | 22.0 |
| `DMA-MOT-012` | 2025-12-01 | 238.0 | 7.1 | 250.0 | 12.0 |
| `DMA-MDP-019` | 2025-12-01 | 590.0 | 16.2 | 600.0 | 10.0 |

For the five DMAs with one starter day, the anchor row is also the only observed day. Section 10 states what that means.

### 3.4 Data contract of the generated file

| Item | Value |
|---|---|
| Location | `data/generated/dma_metrics_history.csv`. It is committed to the repository so that it can be inspected, and copied into the image |
| Grain | One row per DMA per day |
| Natural key | (`dma_id`, `ts`), the same key as every metrics row |
| Columns | The `dma_metrics` schema fields `dma_id`, `ts`, `metered_consumption_kl`, `night_flow_kl_h`, `inflow_kl`, `data_quality_flags`, plus `generator_version` and a `row_origin` column with the value `generated`. That column is a visible label for a reader of the file; ingest does not trust it and sets `row_origin` from the file's location |
| Units | As in the Data_Pack: kL per day for consumption and inflow, kL/h for night flow |
| Validation | Loaded through the same validator as every other file, against the unmodified `dma_metrics` schema |
| Load | Part of the baseline load, after the starter files |

### 3.5 Labelling

- Every generated row is stored with `row_origin = generated` and its `generator_version` (DAT-07). **Decision:** the label is an extension field, not a sixth `data_quality_flags` token; see [ADR 0010](adr/0010-row-origin-label-for-generated-rows.md).
- `row_origin` is set from where the file came from, never from the file's content. A file cannot label itself as starter data.
- Evidence text will always state the baseline mix from the rows actually used and name any excluded row. Example for `DMA-GUL-014` on 2025-12-01: "28-day baseline: 25 generated days + 3 starter days". For the five single-day DMAs on 2025-12-01, all 28 baseline days are generated.
- Generated days are marked in the operator UI: the daily-rows table of the DMA page marks them "G = generated history (labelled)" ([07-operator-ui.md](07-operator-ui.md)).
- The share of generated rows in a baseline lowers the Temporal role's confidence ([04-intelligence-roles.md](04-intelligence-roles.md)).

### 3.6 Reproducibility and run record

The generator ran with `python tools/generate_history.py`; it checks its own output and prints the record below. Running it again writes a byte-identical file (checked 2026-12-04 with `cmp`).

| Item | Design | Actual |
|---|---|---|
| Seed | One fixed value | 20251201 |
| `generator_version` | One string, written in every generated row | `gen-0.1.0` |
| Rows written | 224 | 224 (8 DMAs x 28 days) |
| Check: night flow below `inflow_kl / 24` in every row (RDM-06) | Must hold | Holds. Largest ratio of night flow to hourly inflow: 0.819 |
| Check: no negative value; flags `ok` in every row | Must hold | Holds (0 negative values, apparent loss never negative, every flag `ok`) |
| Check: no generated (`dma_id`, `ts`) equals a starter or scenario key | Must hold | Holds (0 collisions) |
| Check: the file passes ingest validation | No rejected row | 224 accepted, 0 rejected ([reset log](../ops/evidence/scenarios/b-00-reset.txt)) |
| Test: stored starter rows equal the Data_Pack files (NO-11) | Must hold | Passes (`tests/test_ingest.py::test_starter_rows_stored_unchanged`) |
| Deviation of `DMA-GUL-014` on 2025-12-01 against its baseline | Expected close to +18 % (21.5 kL/h against an anchor of 18.2 kL/h) | +18.1 % against a baseline median of 18.2 kL/h (25 generated days + 3 starter days); CUSUM alarm, 3 days rising ([baseline queue](../ops/evidence/scenarios/00-queue-baseline.json)) |

Roles and fusion contain no randomness, so the generator seed is the only random input in the design. Thresholds are fixed before the validation run; any change made after seeing results will be recorded ([04-intelligence-roles.md](04-intelligence-roles.md)). None was made: `config/policy-0.1.0.yaml` has not changed since commit `9565154`, which is earlier than the validation run (commit `1df8b97`).

## 4. What we add, part 2: the generated feed-restored file

CLAUDE.md asks, where possible, for an end-to-end flow that ends with "recover" and reads this in two ways (AMB-09). One way is Scenario E. The other is a stale feed that returns to live, and the pack has no file for that. The design adds one small file and documents it here.

| Item | Design |
|---|---|
| Location | `data/generated/scenario_c_restore/pressure_feed_status.json` |
| Made by | This project. It is a fixed document with no random part |
| Shape | The same as the Scenario C file. Valid against the unmodified `pressure_feed_status` schema (result below) |
| Content | All three sensors `live` with `last_live_at` 2025-12-01T19:00:00Z. Flags `ok` for `DMA-GUL-014` and `DMA-MDP-007`, effective 19:00Z. `global_ingest_status` `ok`. No metric values |
| Label | `row_origin = generated_restore` |
| How it is applied | `nrwctl replay c-restore`, through the same ingest path as Scenario C |
| Effect on the data clock | Its latest timestamp is 2025-12-01T19:00:00Z, one hour after the Scenario C flag time. The data clock moves to that time |
| Designed effect | The two degraded DMAs are scored at the data clock again, the rank freeze ends, and confidence is restored ([05-fusion-and-ranking.md](05-fusion-and-ranking.md), [10-resilience.md](10-resilience.md)) |

Content of the committed file. It also carries a `_note` field that says it is generated and not part of the Data_Pack; the schema allows `_note`.

```json
{
  "global_ingest_status": "ok",
  "sensors": [
    { "sensor_id": "SNS-GUL-14A", "dma_id": "DMA-GUL-014", "feed_status": "live", "last_live_at": "2025-12-01T19:00:00Z" },
    { "sensor_id": "SNS-MDP-07B", "dma_id": "DMA-MDP-007", "feed_status": "live", "last_live_at": "2025-12-01T19:00:00Z" },
    { "sensor_id": "SNS-DHN-03", "dma_id": "DMA-DHN-003", "feed_status": "live", "last_live_at": "2025-12-01T19:00:00Z" }
  ],
  "dma_metric_overlay": [
    { "dma_id": "DMA-GUL-014", "ts": "2025-12-01T19:00:00Z", "data_quality_flags": ["ok"] },
    { "dma_id": "DMA-MDP-007", "ts": "2025-12-01T19:00:00Z", "data_quality_flags": ["ok"] }
  ]
}
```

Schema validation of this file: passes. Replayed as `c-restore` in the recorded run, all 6 records (3 sensors, 2 overlays and the file status) were accepted and none rejected; the freeze ended and `DMA-GUL-014` and `DMA-MDP-007` returned to their live scores and confidence ([replay](../ops/evidence/flows/2-01-replay-c-restore.txt), [queue after](../ops/evidence/flows/2-02-queue-after-restore.txt)).

**What the two generated files do and do not contain (DAT-11):**

| Kind of event | In the generated history | In the feed-restored file |
|---|---|---|
| Leak onset | None | None |
| Billing artifact | None | None |
| Demand surge | None | None |
| Report cluster | None. No citizen report is generated | None |
| Stale flags | None. Every row is `ok` | None. It only sets flags to `ok` and sensors to `live` |

Every event the system reacts to therefore comes from an organiser file.

## 5. How the holdout file is completed for the offline test (DAT-04)

`samples/holdout_injection.csv` has 2 rows and 5 columns: `dma_id`, `ts`, `night_flow_kl_h`, `ground_truth_tag`, `notes_for_team_validation`. The `dma_metrics` schema also requires `metered_consumption_kl` and `data_quality_flags`, so a holdout row is a partial input. The test completes it as follows.

| Field | `DMA-BRD-005` | `DMA-UTT-011` | Source |
|---|---|---|---|
| `ts` | 2025-12-02T00:00:00Z | 2025-12-02T00:00:00Z | Holdout file |
| `night_flow_kl_h` | 14.2 | 11.1 | Holdout file |
| `metered_consumption_kl` | 378.0 | 398.0 | Copied from the DMA's 2025-12-01 starter row |
| `inflow_kl` | 400.0 | 405.0 | Copied from the DMA's 2025-12-01 starter row |
| `data_quality_flags` | `ok` | `ok` | Set by the test |
| `ground_truth_tag` | `physical_leak_onset` | `ok` | Holdout file. Read by the harness only, to compare with the result |
| `notes_for_team_validation` | Not used | Not used | Holdout file |

- The test is part of the offline harness `tools/validate_offline.py`. The harness reads the Data_Pack files directly. The holdout file is never loaded into the running system.
- The tag is never given to a role: the role input type has no such field (NO-08).
- Each row is evaluated with the evaluation time set to its own `ts`.
- Expected behaviour: `DMA-BRD-005` (14.2 kL/h against 8.5 kL/h on its starter day) should raise `night_flow_uplift`. `DMA-UTT-011` (11.1 against 11.2) is the negative control and should raise nothing.
- Limit of this completion: the copied values keep apparent loss the same as on the day before. The test therefore exercises the night-flow signal only.
- Result (recorded run, 2026-12-04): the test was kept and run; it was on the cut list in [16-build-plan.md](16-build-plan.md) because it is optional (DAT-04). Both completed rows were accepted (0 rejected) into an in-memory store with `row_origin = upload`, never into the running system, and both keep RDM-06. `DMA-BRD-005` raised `night_flow_uplift` (fused rank #3, confidence 0.694). `DMA-UTT-011` raised nothing (rank #7) ([validation](../ops/evidence/validation/validation.md), section 2). `tests/test_validate_offline.py::test_holdout_leak_found_and_negative_control_clean` passes.

## 6. What we never do

| Rule | How the design keeps it | IDs |
|---|---|---|
| Never edit a starter row | `Data_Pack/` is mounted read-only. The generator writes only under `data/generated/`. Generated dates never overlap starter or scenario dates. At ingest, a row that has the key of a stored row but different values is rejected as `conflicting_duplicate`. A flags-only overlay (Scenario C) never changes a stored metric value. A test compares the stored starter rows with the Data_Pack files (`test_ingest.py::test_starter_rows_stored_unchanged`, and the replay tests listed in [03-data-and-ingest.md](03-data-and-ingest.md), section 13; all pass) | NO-11, DAT-07 |
| Never use `ground_truth_tag` in the running system | Ingest removes the column and stores it nowhere; only a count per batch is logged. The role input type has no such field. A test fails if any module of the running system refers to it outside the single line that drops it (`test_ingest.py::test_ground_truth_tag_only_named_where_it_is_dropped`, passes). Only the offline harness reads it, straight from the Data_Pack files. **Decision:** [ADR 0011](adr/0011-ground-truth-tag-dropped-at-ingest.md) | NO-08, CNV-02 |
| Never read a zone code as a place | Zone codes are stored and shown as supplied and are never expanded into a place name. The pack itself shows why: `DMA-GUL-014` has zone code `GUL` and the name "Mohammadpur Beribadh". The map has no basemap and is labelled "synthetic coordinates" | RDM-01 |

## 7. Assumptions

Each assumption is a design choice made because the data or CLAUDE.md leaves the point open. The full list for the whole system is in [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md).

| # | Assumption | Why | Consequence |
|---|---|---|---|
| 1 | **Data clock.** "Now" is `as_of`: the latest event time among the stored records. The wall clock is never used for scoring. **Decision:** [ADR 0006](adr/0006-data-clock-as-of.md) | The data is dated 2025 and the demo runs later. A wall clock would make every record look stale | For the starter files the rule gives 2025-12-01T16:14:00Z (report `RPT-1003`). The generated history never moves the clock, because its dates are earlier. The feed-restored file moves it to 19:00Z. Crew shift bounds do not count: they are a schedule, not an observation |
| 2 | **A daily row counts as available at its own `ts`.** | A daily row at `T00:00:00Z` describes the day starting then (RDM-02). The pack puts the 2025-12-01 row beside reports from the evening of the same day, so the row is treated as known during that day | A day's night flow is used on that day. An intraday row is a point-in-time check, not a new daily reading |
| 3 | **SLA is used as supplied.** `sla_hours_remaining` is not counted down as the data clock moves | The file gives one fixed number and no time at which it was measured | The card will say "SLA as supplied". **Open:** whether it should count down |
| 4 | **Defaults for missing SLA data (AMB-05).** No non-closed work order: SLA urgency 0. Missing `sla_hours_remaining`: SLA term 0.5. Missing `priority_hint`: 0.6 | Both fields are optional in the schema, and four DMAs have no work order | These are initial values. Each default used is listed in the role's `assumptions[]` and shown on the evidence card. All four starter work orders carry both fields, so the two missing-field defaults matter only for other files |
| 5 | **Distance is measured to the DMA centroid.** Critical-site proximity uses the centroid. A report's coordinates are also compared with centroids | The location of a suspected loss inside a DMA is not known, and only 2 DMAs have a polygon | "Clinic within N m" means N metres from the centroid, not from a pipe. All five sites are within 250 m of their DMA centroid |
| 6 | **Ages are whole days, rounded down,** measured at `as_of` | Work-order times and the data clock are exact, but a day count is what the operator reads | `WO-8831`, opened 2025-11-18T08:00:00Z, is 13 days old at the baseline data clock |
| 7 | **The history before the starter rows was stable,** at the level of each DMA's anchor row, with no weekly pattern | The pack gives no earlier data and all values are synthetic (CNV-04) | A percentage deviation is a deviation from an assumed level. See section 10 |
| 8 | **Feed status is the supplied status.** It is never inferred from how old a timestamp is | CLAUDE.md asks for each sensor's supplied status to be applied (SCN-C1) | The delay `as_of` minus `last_live_at` is shown as information only. A baseline sensor has no `last_live_at`; it is shown as "no feed timestamp" and no delay is computed |

## 8. Schema extensions (DAT-05)

The Data_Pack schema files are used unmodified. None of them sets `additionalProperties: false`, so the added fields are schema-valid. No extension changes a supplied value. Details are in [03-data-and-ingest.md](03-data-and-ingest.md).

| Extension | On | Meaning |
|---|---|---|
| `row_origin` | Ingested records | `starter`, `scenario_a` to `scenario_e`, `generated`, `generated_restore`. Set from the file's location |
| `generator_version` | Generated metrics rows | Kept from the generated CSV |
| `is_intraday` | Metrics rows | True when the time part of `ts` is not `00:00:00Z` |
| `batch_id` | Metrics rows | The ingest batch that wrote the row |
| `metric_flag_overlays` | New stored entity | Flags-only overlays with the time from which they apply |
| `sensor_feed_status` | New stored entity | Status per sensor with `last_live_at` and the time from which it applies |
| `ingest_status` | New stored entity | `global_ingest_status`; used for a banner only |

One field is removed, not added: `ground_truth_tag` is not stored (section 6).

## 9. Public data: none used (DAT-10)

**Decision** (scope, no separate ADR): the design uses no public data. There is no weather or rainfall data, no OpenStreetMap data and no basemap tiles. CLAUDE.md makes public data optional and asks for a citation only when it is used (DAT-10), so there is nothing to cite.

Reasons: the coordinates in the pack are synthetic, so real map data would suggest places that the data does not describe (RDM-01); and tiles would need a network connection at run time. All added data is generated by this project as described in sections 3 and 4.

## 10. Limitations

1. **The baseline is synthetic and flat by construction.** A percentage deviation is measured against an assumed-stable history with no weekly pattern and no seasonality. It is not a deviation from observed behaviour.
2. **Five DMAs have a single observed day.** Their whole baseline is generated and anchored on that same day. The design cannot show whether that day was itself unusual.
3. **Three DMAs have four observed days.** Their history is anchored on the first of them, which is treated as a normal day.
4. **Validation shows consistency, not field accuracy.** The offline checks show that the rules agree with the tags in a small synthetic pack (8 of 8 tagged rows, holdout as expected; [validation](../ops/evidence/validation/validation.md)). With eight tagged metrics rows and two holdout rows, they say nothing about accuracy on a real network.
5. **Noise levels are initial values.** They were chosen to keep the history stable, not taken from a real network.
6. **Two roles have no ground truth in the pack.** The Hydraulic and Impact roles are checked by an ablation and by acceptance checks only ([04-intelligence-roles.md](04-intelligence-roles.md)).
7. **Coverage is partial.** A DMA without a pressure sensor has its confidence capped below the high band ([05-fusion-and-ranking.md](05-fusion-and-ranking.md)). Crew data covers one night only.
8. **The feed-restored file is our own construction.** It shows that the designed recovery path can be exercised. It is not evidence about how a real feed recovers.
9. **The holdout completion copies values,** so it tests the night-flow signal only (section 5).
10. **SLA hours do not count down** (assumption 3, **Open**).
11. **Distances are to a centroid,** not to the place of a suspected loss (assumption 5).
12. **No generated value is a measurement.** Generated rows exist only to give the baseline a window. They are labelled wherever they are used.

## 11. False-positive sources in the data (GRD-05)

A false positive here is an alert that looks like a suspected loss but has another cause. The pack contains several such cases on purpose. The table shows where each appears and how the design treats it. The policy rules are in [05-fusion-and-ranking.md](05-fusion-and-ranking.md).

| Source | Where it appears in the data | Why it can mislead | Planned treatment |
|---|---|---|---|
| Billing spike | `DMA-DHN-003` on 2025-11-30 (metered 520.8, inflow 391.5, apparent loss -129.3, flag `billing_batch`). Scenario A: `DMA-JTR-002` on 2025-12-02 (metered 612.0, inflow 462.0, apparent loss -150.0) | Metered consumption jumps while inflow does not move. A rule that looks only at consumption would see an unusual pattern | Pattern `billing_artifact` when the row carries `billing_batch` and apparent loss is negative (Q-07). It adds nothing to the score. Evidence derived from metered consumption is excluded, confidence in the metered signal is lowered, the item needs human review, and the alternative "billing-cycle data artifact" is shown as supported. Open work orders and impact still count. A row whose flags are not `ok` is left out of baseline statistics |
| Demand surge (heat) | `DMA-MDP-007` on 2025-11-29 (starter). Scenario D: `DMA-MDP-007` on 2025-12-03 | Consumption and inflow rise together. A rule that looks only at inflow would see a rise | Pattern `demand_surge` when both rise and night flow stays flat. It adds nothing to the score and is not treated as a suspected loss by itself. When night flow is also up, both causes are reported. A pressure event on a surge day counts as weaker evidence |
| Duplicated or viral reports | Scenario B: 10 reports from 17:00Z to 17:18Z, 8 from `social`, 4 with `duplicate_of` pointing to `RPT-B-0001`, while the 18:00Z check row for `DMA-DHN-003` shows night flow 12.4 kL/h, the same as its starter rows for 2025-11-28 and 2025-12-01 | Many copies of one post look like many independent complaints | Duplicates are grouped by explicit link and by similarity. `social` reports weigh less. The Citizen term has the smallest weight. A report spike with flat metrics fires the conflict rule: next step `verify`, lower confidence, human review (AI-05, SCN-B5) |
| Stale or offline sensor | Scenario C: `SNS-GUL-14A` `stale` (last live 14:32Z), `SNS-MDP-07B` `offline` (last live 10:05Z), `SNS-DHN-03` `live`; flags-only overlays for `DMA-GUL-014` and `DMA-MDP-007` | An old reading can be mistaken for a current one, in either direction | Per-DMA degraded mode: the rank is frozen, confidence is capped below the high band, the item needs human review, and the last known readings are shown with their own timestamps (RES-06, NO-04). `DMA-DHN-003` is not affected. **Decision:** [ADR 0014](adr/0014-rank-freeze-score-as-of-freeze-time.md) |
| Synthetic flat baseline | The 224 generated rows (section 3) | A real network has weekday and seasonal changes. Against a flat history, such a normal change would look like a deviation | The generated share lowers the Temporal role's confidence. Evidence text states the baseline mix. Generated days are marked in the UI. The limit is stated in section 10 |

In the application, the NRW analyst can mark an alert as a false positive with a reason (`billing_spike`, `demand_surge`, `duplicate_reports`, `sensor_or_data_fault`, `other`). The mark is recorded in the audit history and changes no score ([06-case-workflow.md](06-case-workflow.md)). Tests: `test_api.py::test_analyst_review_changes_nothing` and `test_ui.py::test_analyst_review_through_form_changes_no_score` pass. The recorded run did not include a false-positive mark.

No system text presents any of these cases as a finding. The wording is "suspected loss", "needs verification" and "unusual pattern". The human review boundaries are in [13-responsible-design-note.md](13-responsible-design-note.md), and the full list of limitations is in [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md).
