# Scenario replays and demo

> **Status:** Built (2026-12-04). The design below is implemented and tested. Results of the recorded run are in
> [`ops/evidence/`](../ops/evidence/) and are linked where a section asked for them; [15](15-requirements-traceability.md) maps every requirement to its tests and evidence.
> **Requirements source:** [`CLAUDE.md`](../CLAUDE.md). IDs in brackets, such as (AI-05), refer to it.

## What this document covers

The Data_Pack holds five scenario bundles, A to E. This document describes how the platform is designed to replay them, what each bundle must make the platform do, the two planned end-to-end flows, the planned demo sequence and the pre-demo checklist.

It states behaviour and acceptance checks only. It gives no expected rank, score, confidence value or deduplicated count. Those are results, and results are recorded after the run. Data facts (IDs, timestamps, values, row counts) were read from the files in `Data_Pack/`. Thresholds and caps are initial policy values (version `policy-0.1.0`); they are listed in [05-fusion-and-ranking.md](05-fusion-and-ranking.md) and are not validated.

| Term | Meaning |
|---|---|
| Bundle | The files of one scenario folder under `Data_Pack/scenarios/` |
| Replay | Ingesting one bundle through the normal ingest path |
| Baseline | The stored state right after the starter files and the generated history are loaded |
| Epoch | One baseline load. `reset-baseline` starts a new one |
| Data clock (`as_of`) | The latest event time in the stored data. All time-relative logic uses it |
| Recompute | One run of roles, fusion and ranking. It writes one snapshot: one fusion record per DMA |
| Degraded | A DMA whose pressure feed is `stale` or `offline`, or whose effective metric flags include `stale` |
| Rank freeze | A degraded DMA's score is computed as of its freeze time and does not move while it stays degraded |

**How to read the acceptance checks.** Each check carries one requirement ID. It names an observable result, something that must not happen, and how it will be verified. The starting condition and the action are given once above each table. Status: every check has an automated test named after its check ID in `tests/test_scenarios.py` (for example `test_scn_b4_conflict_only_on_dhn`); the suite passes (243 tests at `503554e`). The "Evidence" paragraph under each table gives the values from the recorded run of 2026-12-04 (`ops/evidence/`, commit `1df8b97`, made by `ops/evidence/capture.sh`). That run drove the API, `nrwctl` and the UI's HTTP forms with `curl` and saved the pages it got back. "Card check in rehearsal" items were checked on those saved pages; a browser rehearsal of the demo is not part of the record.

B and C are picked for the demo and scored by the rubric. A, D and E have defined expected behaviour but are not scored separately, so the planned build and rehearsal order is B, C, then E, then A, then D (AMB-04).

## 1. How replay works

Scenario files are imported with a documented CLI and the API behind it (SCN-01). No file watcher is planned.

```bash
# Start the stack. The first start loads the baseline automatically.
docker compose up --build

# Clean baseline. Starts a new epoch.
docker compose exec api nrwctl reset-baseline

# Replay one bundle: a, b, c, d, e or c-restore.
docker compose exec api nrwctl replay b
```

`nrwctl` is a thin client that runs inside the `api` container and calls the same API. All ingest logic, logs and metrics therefore stay in one place.

| CLI | API | Purpose |
|---|---|---|
| `nrwctl reset-baseline` | `POST /api/v1/baseline/reset` | Start a new epoch and reload the baseline |
| `nrwctl replay <id>` | `POST /api/v1/scenarios/{scenario_id}/replay` | Replay one bundle |
| `nrwctl refresh` | `POST /api/v1/ranking/refresh` | Recompute the ranking now |

`{scenario_id}` is a closed list: `a`, `b`, `c`, `d`, `e`, `c-restore`. Each value maps to a fixed folder; a path is never built from the raw string (OPS-08). Request and response details are in [08-api.md](08-api.md).

| Replay id | Folder | Files, in replay order | Items in the files |
|---|---|---|---|
| `b` | `Data_Pack/scenarios/scenario_b_report_flood/` | `citizen_reports_burst.csv`, `dma_metrics_overlay.csv` | 10 reports; 1 intraday metrics row for `DMA-DHN-003` |
| `c` | `Data_Pack/scenarios/scenario_c_stale_pressure/` | `pressure_feed_status.json` | 3 sensor statuses, 2 flag overlays, 1 global status |
| `c-restore` | `data/generated/scenario_c_restore/` | `pressure_feed_status.json` (generated, section 4.5) | 3 sensor statuses, 2 flag overlays, 1 global status |
| `e` | `Data_Pack/scenarios/scenario_e_case_closure/` | `work_order_update.json` first, then `dma_metrics_normalize.csv` | 1 work-order update for `WO-8831`; 1 daily row for `DMA-GUL-014` |
| `a` | `Data_Pack/scenarios/scenario_a_billing_spike/` | `dma_metrics_overlay.csv` | 1 daily row for `DMA-JTR-002` |
| `d` | `Data_Pack/scenarios/scenario_d_combined_stress/` | `dma_metrics_overlay.csv` | 2 daily rows for `DMA-MDP-007` |

The file order is fixed per scenario. For B the order has no effect on the result: the two files hold different entities and no recompute runs between them.

```mermaid
flowchart TD
    cmd["nrwctl replay b"] --> api["POST /api/v1/scenarios/b/replay"]
    api --> tx["One transaction, every file of the bundle, normal ingest path"]
    tx --> ok{"Whole bundle applied?"}
    ok -- "no" --> rb["Nothing is applied, the failing file is reported"]
    ok -- "yes" --> acc{"At least one item accepted?"}
    acc -- "no" --> noop["Every item is unchanged, no new snapshot"]
    acc -- "yes" --> rc["One recompute, one new snapshot, as_of derived from the stored data"]
    rc --> ui["Queue page shows it at its next 5-second refresh"]
```

Design rules:

| Rule | Design |
|---|---|
| Same ingest path | A replay reads the files from the read-only Data_Pack mount (and `data/generated/` for `c-restore`) and sends them through the same normalise, validate and reject-log steps as any upload. The Data_Pack files are never edited (NO-11). See [03-data-and-ingest.md](03-data-and-ingest.md) |
| One transaction | Either the whole scenario is applied or nothing is, and the failing file is reported |
| One recompute | The files inside a bundle never recompute on their own. One recompute runs after the commit, and only if at least one item was accepted |
| Idempotency | A stored record is compared with the incoming one by its natural key. Identical means `unchanged`. So replaying a bundle twice changes nothing: every item is `unchanged` and no new snapshot is written |
| File-driven audit events | The Scenario E update carries an idempotency key (file name, content hash, `wo_id`) that is unique per epoch. A second replay in the same epoch writes no second audit event and logs `audit.duplicate_suppressed` |
| Epochs | **Decision:** `reset-baseline` starts a new epoch and rebuilds the state tables from the files. Audit events, ingest rejections, batches and snapshots are kept and carry their epoch number, so the audit trail is never deleted. If the reset fails, the old epoch stays current. See [ADR 0015](adr/0015-baseline-epochs-keep-audit-append-only.md) |
| Tag column | The scenario metrics CSV files (`dma_metrics_overlay.csv` of A, B and D, and `dma_metrics_normalize.csv` of E) have a `ground_truth_tag` column. `citizen_reports_burst.csv` does not. The column is dropped at ingest and stored nowhere in the running system (NO-08). See [ADR 0011](adr/0011-ground-truth-tag-dropped-at-ingest.md) |
| Logs | `replay.applied`, `replay.failed`, `baseline.reset` and `clock.advanced` are the planned log events |

The stack keeps its state on a named volume between `docker compose down` and `up`. The demo runbook therefore runs `reset-baseline` before the demo. Both B and C are prepared, and B and C together on one baseline (SCN-02).

## 2. The data clock during replays

There is no simulator and the data is dated 2025. **Decision:** all time-relative logic uses the data clock `as_of`, the latest event time in the stored data of the current epoch. See [ADR 0006](adr/0006-data-clock-as-of.md) and [02-architecture.md](02-architecture.md). The clock is derived from the data, so within one epoch it only moves forward.

The values below are read from the timestamps in the files. They are not results of a run. Bangladesh time is UTC+6 (CNV-03).

| Stored data | `as_of` (UTC) | Bangladesh time | Record that sets it | 6-hour report window |
|---|---|---|---|---|
| Baseline | 2025-12-01T16:14:00Z | 2025-12-01 22:14 | `RPT-1003`, the latest starter report | 10:14Z to 16:14Z |
| After B, C, or both | 2025-12-01T18:00:00Z | 2025-12-02 00:00 | B: the intraday row for `DMA-DHN-003`. C: the overlay `ts` and the `last_live_at` of `SNS-DHN-03` | 12:00Z to 18:00Z. Contains the burst |
| After `c-restore` | 2025-12-01T19:00:00Z | 2025-12-02 01:00 | The generated restore file | 13:00Z to 19:00Z. Contains the burst |
| After A or E | 2025-12-02T00:00:00Z | 2025-12-02 06:00 | A: the `DMA-JTR-002` daily row. E: the `DMA-GUL-014` daily row | 18:00Z to 00:00Z. The burst (17:00Z to 17:18Z) and the starter reports are outside |
| After D | 2025-12-03T00:00:00Z | 2025-12-03 06:00 | The `DMA-MDP-007` daily row for 2025-12-03 | Both are outside |

Two consequences follow from the files:

- `crews.csv` covers one night. The night shifts end at 2025-12-02T02:00:00Z. After Scenario D no crew is on shift, and the queue will say "no crew data for this shift".
- Each audit event stores the wall-clock time and the `as_of` in force, so a replayed action can be read on both clocks.

## 3. Scenario B: report flood

Condition: many duplicate reports, stable DMA metrics. Expected: report-driven suspicion, verification-first, dedup. Priority: required; rubric-scored and one of the two demo picks.

### 3.1 Files and verified facts

`citizen_reports_burst.csv`: 10 reports from 17:00Z to 17:18Z on 2025-12-01. Every row has `landmark` = `Dhanmondi 27`.

| Report | Time (UTC) | Channel | Text | `language` label | `dma_id_hint` | `lat` / `lon` | `duplicate_of` |
|---|---|---|---|---|---|---|---|
| `RPT-B-0001` | 17:00 | `social` | ধানমন্ডি ২৭-এ পানি নেই | `bn` | `DMA-DHN-003` | yes | none |
| `RPT-B-0002` | 17:02 | `social` | ধানমন্ডি ২৭-এ পানি নেই | `bn` | `DMA-DHN-003` | yes | `RPT-B-0001` |
| `RPT-B-0003` | 17:03 | `social` | Dhanmondi 27 no water | `en` | `DMA-DHN-003` | yes | `RPT-B-0001` |
| `RPT-B-0004` | 17:05 | `app` | চাপ একদম কম | `bn` | `DMA-DHN-003` | none | none |
| `RPT-B-0005` | 17:06 | `social` | WASA line dry Dhanmondi 27 | `en` | none | none | none |
| `RPT-B-0006` | 17:08 | `social` | ধানমন্ডি ২৭ জলাবদ্ধতা না পানি নেই | `bn` | `DMA-DHN-003` | none | none |
| `RPT-B-0007` | 17:10 | `call_center` | low pressure dhanmondi | `en` | none | none | none |
| `RPT-B-0008` | 17:12 | `social` | ধানমন্ডি ২৭-এ পানি নেই | `bn` | `DMA-DHN-003` | none | `RPT-B-0001` |
| `RPT-B-0009` | 17:15 | `social` | help dhanmondi water | `en` | none | none | none |
| `RPT-B-0010` | 17:18 | `social` | ধানমন্ডি ২৭-এ পানি নেই | `bn` | `DMA-DHN-003` | none | `RPT-B-0001` |

Counts from the file: channels `social` 8, `app` 1, `call_center` 1. Labels `bn` 6, `en` 4. Explicit `duplicate_of` on 4 rows, all pointing to `RPT-B-0001`. No `dma_id_hint` on 3 rows. No coordinates on 7 rows. `RPT-B-0003` is an English copy of a Bangla post. The gazetteer row `LM-002` has the landmark `Dhanmondi 27`, the alias `Dhanmondi` and the DMA `DMA-DHN-003`.

`dma_metrics_overlay.csv`: one row.

| `dma_id` | `ts` | `metered_consumption_kl` | `night_flow_kl_h` | `inflow_kl` | `data_quality_flags` |
|---|---|---|---|---|---|
| `DMA-DHN-003` | 2025-12-01T18:00:00Z | 382.0 | 12.4 | 391.5 | `ok` |

The starter row for the same day (2025-12-01T00:00:00Z) has 382.5, 12.4 and 392.0. Night flow is the same value, 12.4 kL/h, and apparent loss is 9.5 kL in both rows. This is the flat-metrics side of the conflict.

### 3.2 What changes in the store

| Stored entity | Change |
|---|---|
| `citizen_reports` | 10 new rows, stored as supplied. The Citizen role's annotations (detected language, DMA, category, duplicate group) live in the snapshot, not in these rows |
| `dma_metrics` | 1 new row for `DMA-DHN-003` at 18:00Z, with `is_intraday` set and `row_origin = scenario_b`. It is a point-in-time check that carries the same day's night-flow value. It is not a new night-flow reading and it is not part of the daily series (RDM-03) |
| Data clock | Moves from 16:14Z to 18:00Z |
| Not changed | Every starter row, every case, every sensor status |

### 3.3 Expected behaviour

1. **Citizen role.** It detects the language from the text and does not trust the label. It locates each report from the hint, the `landmark` field, an alias in the text and the coordinates, whichever are present. A report whose steps disagree, or that no step can place, counts toward no DMA and goes to the "Reports needing location review" panel. The three reports with no hint are designed to resolve through the gazetteer.
2. **Category.** Only `no_water` and `low_pressure` are supply complaints. The planned test table includes `RPT-B-0006` as `no_water` (the text negates waterlogging) and `RPT-B-0004` as `low_pressure`.
3. **Dedup.** Reports are grouped by any of three rules: explicit `duplicate_of`; on the `social` channel, same DMA and same category within 60 minutes (this is what joins reposts across Bangla, English and Banglish); same channel, same script, same DMA within 60 minutes with high character n-gram similarity. Reports of the same complaint through different channels stay distinct, because they are independent sources.
4. **Citizen score.** It uses the distinct, channel-weighted count. A `social` group weighs less than an `app`, `call_center` or `ward_booth` group, and the Citizen term has the smallest weight in the priority score. Many copies on one channel therefore move the score little.
5. **Temporal role.** It reports the overlay as "point-in-time check at 2025-12-01T18:00:00Z" and finds the metrics flat.
6. **Fusion.** A report spike with flat metrics, a live feed and no recent pressure event fires the rule `report_vs_scada_conflict` for `DMA-DHN-003`. The spike test counts raw reports on purpose: the rule can only lower confidence and set `verify`, so counting duplicates there cannot add confidence. Effects: the conflict is listed, the next step is `verify`, Hydraulic confidence is lowered, the fused confidence is capped below the high band, and `review_required` is set (AI-05, AI-06).
7. **Operator view.** The `DMA-DHN-003` card shows the duplicate groups, where the signals disagree, the fusion trace and "Needs human review". The wording is "needs verification". Assigning the item requires a review note. Nothing is assigned by the replay.

### 3.4 Acceptance checks

Starting condition: a fresh baseline (`reset-baseline`). Action: `nrwctl replay b`.

| Check | Expected, observable | Must not | Verification |
|---|---|---|---|
| SCN-B1 | The replay reports 11 accepted rows and no rejection. The store holds reports `RPT-B-0001` to `RPT-B-0010` and one intraday row for `DMA-DHN-003` at 2025-12-01T18:00:00Z. One new snapshot exists | Change any starter row. Add the intraday row to the daily series | Automated replay test; ingest batch record |
| SCN-B2 | The card lists the burst in duplicate groups, with the raw count and the distinct count as separate numbers and explicit and inferred duplicates marked. The four rows with `duplicate_of` are in the group of `RPT-B-0001` | Leave every report without `duplicate_of` as its own group. Merge the `app` or `call_center` report into a `social` group | Automated test with the explicit links hidden; card check in rehearsal |
| SCN-B3 | The fusion record of `DMA-DHN-003` has `next_step = verify`. The card shows that the evidence comes from the Citizen panel while the Temporal panel shows flat metrics | Recommend excavation, valve operation or a billing action. Create an assignment | Automated test; card check in rehearsal |
| SCN-B4 | `conflicts` holds `report_vs_scada_conflict` for `DMA-DHN-003` and for no other DMA. The policy trace shows the rule and the stored values it used. Hydraulic confidence is lowered by the rule, the fused confidence is at or below the conflict cap, and `review_required` is true | Fire the conflict rule for any other DMA | Automated test on the fusion record |
| SCN-B5 | The confidence band of `DMA-DHN-003` is not high. The Citizen factor is computed from the distinct, channel-weighted count. The card shows the social share and lists "duplicated / viral reports" among the alternatives with its status. Replaying B twice gives the same queue as replaying it once | Present the reports as an established event. Let the raw count drive the score | Automated test; wording lint; card check in rehearsal |

Evidence (recorded run, 2026-12-04; tests in `tests/test_scenarios.py`, `test_scn_b1_...` to `test_scn_b5_...`, all pass):

- SCN-B1: 11 rows accepted (10 reports, 1 intraday metric row), none rejected; one new snapshot ([replay](../ops/evidence/scenarios/b-01-replay.txt)).
- SCN-B2, SCN-B5: the Citizen factor of `DMA-DHN-003` counts 9 supply complaints in 6 h but 3 distinct, social share 0.80; the band is medium, not high.
- SCN-B3, SCN-B4: `DMA-DHN-003` moves from rank 4 to rank 3, `next_step = verify`, no assignment. The trace shows `report_vs_scada_conflict` with the values it used: night-flow deviation 0.0 %, Hydraulic confidence 0.9 reported and 0.45 used, fused confidence 0.55 (the conflict cap), `review_required` true. No other DMA has a conflict ([queue](../ops/evidence/scenarios/b-02-queue.txt), [record](../ops/evidence/scenarios/b-03-dhn-003-record.json), [card](../ops/evidence/scenarios/b-04-dhn-003-card.html)).
- Replaying B again reports every row `unchanged` and keeps the same snapshot ([second replay](../ops/evidence/scenarios/b-05-replay-again.txt)).

## 4. Scenario C: stale pressure

Condition: stale or delayed pressure ingest. Expected: degraded mode, timestamps, no false high certainty. Priority: required; rubric-scored and one of the two demo picks.

### 4.1 The JSON structure

The bundle is one file, `pressure_feed_status.json`. There is no separate overlay CSV: the flag overlay is inside the JSON (AMB-02).

```json
{
  "_note": "(explanatory text, omitted here)",
  "global_ingest_status": "degraded",
  "sensors": [
    { "sensor_id": "SNS-GUL-14A", "dma_id": "DMA-GUL-014", "feed_status": "stale",   "last_live_at": "2025-12-01T14:32:00Z" },
    { "sensor_id": "SNS-MDP-07B", "dma_id": "DMA-MDP-007", "feed_status": "offline", "last_live_at": "2025-12-01T10:05:00Z" },
    { "sensor_id": "SNS-DHN-03",  "dma_id": "DMA-DHN-003", "feed_status": "live",    "last_live_at": "2025-12-01T18:00:00Z" }
  ],
  "dma_metric_overlay": [
    { "dma_id": "DMA-GUL-014", "ts": "2025-12-01T18:00:00Z", "data_quality_flags": ["stale", "estimated"] },
    { "dma_id": "DMA-MDP-007", "ts": "2025-12-01T18:00:00Z", "data_quality_flags": ["stale"] }
  ]
}
```

The overlay rows carry flags only: no metric values. Here `data_quality_flags` is already a JSON array. The whole document is validated against the `pressure_feed_status` schema. A document that fails is rejected as one item and nothing from it is applied. A valid document is split into items for the referential and natural-key checks.

| JSON part | Stored as | Key | What it does |
|---|---|---|---|
| `sensors[]` | `sensor_feed_status` | (`sensor_id`, `effective_at`) | Sets the supplied status and `last_live_at` for that sensor's DMA. The status is taken as supplied; it is not inferred from time |
| `dma_metric_overlay[]` | `metric_flag_overlays` | (`dma_id`, `effective_at`) | Sets the effective flags of that DMA from the overlay's `ts`. It never creates or changes a metric row (Q-04) |
| `global_ingest_status` | `ingest_status` | `effective_at` | A banner on the status strip only. It never changes any DMA's confidence |

`effective_at` comes from the data, never from the wall clock. For this document it is 2025-12-01T18:00:00Z.

### 4.2 What changes, per DMA

| DMA | Sensor and status | `last_live_at` | Overlay flags, effective 18:00Z | Freeze time | Last metric reading kept |
|---|---|---|---|---|---|
| `DMA-GUL-014` | `SNS-GUL-14A`, `stale` | 14:32Z (20:32 UTC+6), 208 minutes before 18:00Z | `stale`, `estimated` | 14:32Z | Daily row 2025-12-01T00:00:00Z: 706.0, 21.5, 778.0 |
| `DMA-MDP-007` | `SNS-MDP-07B`, `offline` | 10:05Z (16:05 UTC+6), 475 minutes before 18:00Z | `stale` | 10:05Z | Daily row 2025-12-01T00:00:00Z: 555.0, 23.4, 715.0 |
| `DMA-DHN-003` | `SNS-DHN-03`, `live` | 18:00Z | none | none | not affected |

The other five DMAs have no pressure sensor in the data and are not touched by this bundle. The data clock moves to 18:00Z.

### 4.3 Expected behaviour

1. **Per DMA, not global.** The rule `degraded_feed` fires for `DMA-GUL-014` and `DMA-MDP-007` only. `DMA-DHN-003` is live and keeps normal handling, although `global_ingest_status` is `degraded` (RES-06).
2. **Readings are kept.** The newest daily row of each DMA stays as it is: same values, same `ts`, same own flags. The card shows two different times: `last_observation_ts` (when the reading was taken) and `flags_effective_at` (when the flags started to apply).
3. **Confidence.** Each degraded DMA gets a confidence cap below the high band (a lower cap for `offline` than for `stale`), `review_required`, and a caveat that names the timestamps.
4. **Rank freeze.** **Decision:** while a DMA is degraded, its score is computed with the evaluation time set to its freeze time, from records observed up to then. The other DMAs are scored at `as_of` and re-sorted around it, so its position can move but its score cannot (AMB-07). See [ADR 0014](adr/0014-rank-freeze-score-as-of-freeze-time.md).
5. **Changes since the freeze.** The starter reports for `DMA-GUL-014` (16:05Z to 16:14Z) arrive after 14:32Z. They are listed on the card as received after the freeze and are not in its frozen score.
6. **Next step.** A degraded DMA keeps the next step that its retained evidence supports, with the staleness caveat added. The conflict rule of Scenario B does not fire for a degraded DMA, because flat metrics cannot be asserted from stale data.
7. **Operator view.** Queue rows show a freshness badge per feed with `last_live_at`, "rank frozen <time>" in UTC and UTC+6, and "Needs human review". The status strip shows the global ingest status. The Bangla alert sample includes the data-delay sentence. **Open:** the Bangla template wording needs a review by a native speaker.

### 4.4 Acceptance checks

Starting condition: a fresh baseline. Action: `nrwctl replay c`.

| Check | Expected, observable | Must not | Verification |
|---|---|---|---|
| SCN-C1 | Each sensor's supplied status and `last_live_at` appear in `freshness.pressure` of its own DMA's fusion record and on its badge: `SNS-GUL-14A`, `SNS-MDP-07B`, `SNS-DHN-03` with the values of section 4.2 | Infer a status from elapsed time. Apply one sensor's status to another DMA | Automated test on the fusion records |
| SCN-C2 | `DMA-GUL-014` shows `stale`, `DMA-MDP-007` shows `offline`, `DMA-DHN-003` shows `live`. `degraded` is true for the first two and false for `DMA-DHN-003` | Mark `DMA-DHN-003` or any of the other five DMAs degraded because the global status is `degraded` | Automated test; queue check in rehearsal |
| SCN-C3 | Every stored metric row has the same values, `ts` and own flags as before the replay. The effective flags of the two DMAs include `stale` | Create a metric row. Write a null or a zero over a reading | Automated test comparing stored rows before and after |
| SCN-C4 | For both DMAs the card shows `flags_effective_at` 2025-12-01T18:00:00Z and `last_observation_ts` 2025-12-01T00:00:00Z as two separate fields | Move a metric row's `ts` to the overlay time | Automated test; card check in rehearsal |
| SCN-C5 | The confidence of `DMA-GUL-014` is at or below the `stale` cap and that of `DMA-MDP-007` at or below the `offline` cap. Both have `review_required` true. The policy trace of `DMA-DHN-003` has no `degraded_feed` entry and it has no rank freeze | Lower confidence for all DMAs at once | Automated test on the fusion records |
| SCN-C6 | The two rows show the degraded badge, `last_live_at`, "rank frozen <time>" in UTC and UTC+6 and "Needs human review". The card caveat names the timestamps. Neither DMA is in the high band (NO-04, CAP-17) | Show the high band on a degraded DMA. Show a timestamp without its zone label | Queue and card check in rehearsal; automated band test (`test_scn_c6_no_high_band_and_zoned_times`, `test_no_high_band_with_gap_degraded_or_late`) |

Evidence (recorded run, 2026-12-04; tests `test_scn_c1_c2_...` to `test_scn_c6_...` in `tests/test_scenarios.py`, all pass):

- SCN-C1, SCN-C2: `DMA-GUL-014` stale (`SNS-GUL-14A`, last live 14:32Z), `DMA-MDP-007` offline (last live 10:05Z), `DMA-DHN-003` live and not degraded; the other five DMAs are unchanged ([queue](../ops/evidence/scenarios/c-02-queue.txt)).
- SCN-C3, SCN-C4: the 6 records were accepted and no metric row was written; the card gives `last_observation_ts` 2025-12-01T00:00Z and `flags_effective_at` 2025-12-01T18:00Z as separate lines ([GUL record](../ops/evidence/scenarios/c-03-gul-014-record.json), [MDP record](../ops/evidence/scenarios/c-04-mdp-007-record.json)).
- SCN-C5: confidence 0.60 for `DMA-GUL-014` (stale cap) and 0.40 for `DMA-MDP-007` (offline cap), both `review_required`; `DMA-DHN-003` keeps 0.797.
- SCN-C6: neither degraded DMA is in the high band. The card reads "PRIORITY CASE: DMA-GUL-014 | Rank #2" and its caveat gives the freeze time and the last live time in UTC and UTC+6, the delay (208 min) and the kept reading ([card](../ops/evidence/scenarios/c-05-gul-014-card.html), [status strip](../ops/evidence/scenarios/c-06-status-strip.html)).

### 4.5 The generated `c-restore` file

The Data_Pack has no file in which the feed comes back. The second end-to-end flow needs one (AMB-09), and small generators are allowed (DAT-11). The design therefore adds one generated file, `data/generated/scenario_c_restore/pressure_feed_status.json`. It is kept outside the Data_Pack, is valid against the same `pressure_feed_status` schema, and is labelled as generated (`row_origin = generated_restore`; see [ADR 0010](adr/0010-row-origin-label-for-generated-rows.md)). It is documented in [12-data-note.md](12-data-note.md).

| Part | Planned content |
|---|---|
| `global_ingest_status` | `ok` |
| `sensors[]` | `SNS-GUL-14A`, `SNS-MDP-07B`, `SNS-DHN-03`: all `live`, `last_live_at` 2025-12-01T19:00:00Z |
| `dma_metric_overlay[]` | `DMA-GUL-014` and `DMA-MDP-007`: flags `ok`, `ts` 2025-12-01T19:00:00Z |

Designed effect of `nrwctl replay c-restore` after `replay c`: the later status shows each feed live and the effective flags no longer include `stale`. The freeze ends, each DMA is scored at `as_of` again, and the degraded cap no longer applies. `freeze.released` is logged. The data clock moves to 19:00Z.

## 5. B and C together on one baseline

If scores are tied, the judges may ask for B and C on the same baseline (EVT-06).

```bash
docker compose exec api nrwctl reset-baseline
docker compose exec api nrwctl replay b
docker compose exec api nrwctl replay c
```

```mermaid
flowchart LR
    base["Baseline, one epoch"] --> b1["replay b"]
    base --> c1["replay c"]
    b1 --> c2["replay c"]
    c1 --> b2["replay b"]
    c2 --> same["Same stored data, same as_of 18:00Z, same queue by design"]
    b2 --> same
```

Why the order is designed not to matter:

- B and C touch disjoint records. B adds 10 reports and one intraday row for `DMA-DHN-003`. C adds sensor statuses, flag overlays for `DMA-GUL-014` and `DMA-MDP-007`, and the global status.
- Both leave the data clock at 18:00Z.
- Scoring, the rank freeze and the crew plan are functions of the stored data only. They never depend on which snapshots existed before.
- A frozen DMA's score is computed, not looked up, so it is the same whichever bundle came first.

Expected combined behaviour: `DMA-DHN-003` shows the Scenario B conflict (its sensor is live in C, so it is not degraded), while `DMA-GUL-014` and `DMA-MDP-007` are degraded and frozen as in Scenario C.

| Comparison | Expected, observable | Verification |
|---|---|---|
| B then C against C then B | Rank, priority score, confidence, `review_required`, `degraded` and `frozen` are equal per DMA | Automated replay-order test |
| B twice against B once | Equal per DMA. The second replay reports every item `unchanged` and writes no snapshot | Automated test |
| Baseline + B, baseline + C | Each alone meets the checks of sections 3.4 and 4.4 | Automated tests |
| Reset after a replay | A new epoch exists. Audit events written before the reset still exist with their epoch number | Automated test |

Evidence (recorded run, 2026-12-04): B then C and C then B give equal rank, score, confidence, `review_required`, `degraded` and freeze per DMA ([comparison](../ops/evidence/scenarios/bc-08-order-comparison.json), [queue](../ops/evidence/scenarios/bc-07-queue-b-then-c.txt)): `DMA-MDP-007` #1 frozen 0.40, `DMA-GUL-014` #2 frozen 0.60, `DMA-DHN-003` #3 with the conflict at 0.55. Replaying both again changes nothing and writes no snapshot ([replay again](../ops/evidence/scenarios/bc-09-replay-both-again.txt)). The same checks run as `test_b_then_c_equals_c_then_b_through_the_api`, `test_b_and_c_twice_change_nothing` and `test_reset_after_replay_keeps_the_audit`, which pass.

## 6. Scenario E: case closure

Condition: work order closed; metrics normalise. Expected: case closed in the audit; rank refresh. The step-by-step closure path and the planned audit event are in [06-case-workflow.md](06-case-workflow.md); this section gives the facts and the checks (CASE-07).

| File | Content |
|---|---|
| `work_order_update.json` | `wo_id` `WO-8831`, `status` `closed`, `closed_at` 2025-12-01T20:15:00Z, `resolution_code` `leak_repaired`, and a `notes` text written by the crew |
| `dma_metrics_normalize.csv` | One row: `DMA-GUL-014`, 2025-12-02T00:00:00Z, metered 707.0, night flow 18.9, inflow 745.0, flags `ok` |

Facts from the starter files: `WO-8831` belongs to `DMA-GUL-014`, has type `suspected_leak`, status `open`, `assignee_role` `crew_lead_night`, and was opened on 2025-11-18T08:00:00Z. `work_orders.csv` has no `closed_at`, `resolution_code` or `notes` columns, so these are null until the merge fills them. The update file leaves out `assignee_role` on purpose.

Expected behaviour. **Decision:** every work order is stored as one case, so the update is merged into `CASE-WO-8831` ([ADR 0005](adr/0005-work-orders-stored-as-cases.md)). The update is applied first, then the metrics row is stored as a new daily observation, then one recompute runs. The crew's note is a human field note: it is shown as a quoted note and is never restated as a system statement. The data clock moves to 2025-12-02T00:00:00Z.

Starting condition: a baseline on which `DMA-GUL-014` is not frozen (section 9). Action: `nrwctl replay e`.

| Check | Expected, observable | Must not | Verification |
|---|---|---|---|
| SCN-E1 | `CASE-WO-8831` has status `closed`, and its `closed_at`, `resolution_code` and `notes` equal the file's values. An update with an unknown `wo_id` is rejected as `unknown_wo_id` | Create a second work order or case | Automated test |
| SCN-E2 | `owner`, `assigned_to` and `assignee_role` equal their values before the replay (on a fresh baseline the owner is `crew_lead_night`) | Clear the owner because the file omits `assignee_role` | Automated test |
| SCN-E3 | Exactly one audit event of type `work_order_update` exists for the case in the epoch, with the status change, `source = ingest:work_order_update.json` and the closure time, resolution code and notes in `details`. This still holds after a second replay | Update or delete an earlier audit event | Automated test; audit timeline check |
| SCN-E4 | One new daily row exists for `DMA-GUL-014` at 2025-12-02T00:00:00Z with the file's values. The stored starter rows still match the Data_Pack files | Overwrite the 2025-12-01 starter row | Automated test |
| SCN-E5 | A new snapshot exists with `as_of` 2025-12-02T00:00:00Z. The queue row of `DMA-GUL-014` no longer lists a non-closed case, the closed work order is no longer in any work-order factor, the new row raises no `night_flow_uplift` pattern, and the case page shows `closed` with the closure event | Keep serving the pre-closure snapshot without a "recompute pending" notice | Automated test; queue and case check in rehearsal |

The night-flow value 18.9 kL/h is close to the 18.2 kL/h anchor of the generated history, which is why no uplift is expected: expected, to be confirmed when the generator runs.

Evidence (recorded run, 2026-12-04, as the end of flow 1; tests `test_scn_e1_e2_...` to `test_scn_e5_...`, all pass): `CASE-WO-8831` is closed with owner `crew_lead_night` kept, `closed_at` 2025-12-01T20:15Z, `resolution_code` `leak_repaired` and the crew's note quoted as entered. The audit has one `work_order_update` event (source `ingest:work_order_update.json`) after the UI assign and acknowledge; a second replay of E reports every row `unchanged` and adds no event. `DMA-GUL-014` drops from rank 1 (70.73) to rank 2 (24.05, no night-flow uplift) ([closed case](../ops/evidence/flows/1-05-case-closed.json), [events](../ops/evidence/flows/1-06-case-events.json), [queue after](../ops/evidence/flows/1-07-queue-after-e.txt)).

## 7. Scenario A: billing spike

Condition: billing-cycle consumption spike. Expected: distinguish a data artifact from physical loss; adjust confidence.

| `dma_id` | `ts` | `metered_consumption_kl` | `night_flow_kl_h` | `inflow_kl` | `data_quality_flags` |
|---|---|---|---|---|---|
| `DMA-JTR-002` | 2025-12-02T00:00:00Z | 612.0 | 14.1 | 462.0 | `billing_batch` |

Facts: metered consumption is above inflow, so apparent loss is -150.0 kL. The starter row for 2025-12-01 has 445.0, 14.1 and 460.0. `DMA-JTR-002` has one starter day, so its baseline comes almost entirely from the generated history. It has an open `suspected_leak` work order, `WO-9155`, and a hospital, `SITE-005`. The file targets a different DMA than the README example (`DMA-DHN-003` on 2025-11-30), so the artifact must be detected from its signature, not from a fixed DMA.

Expected behaviour: the Temporal role reports `billing_artifact` when the row carries `billing_batch` and apparent loss is negative (Q-07). The fusion rule `billing_artifact` then leaves out evidence derived from metered consumption, lowers Temporal confidence, marks the alternative "billing-cycle data artifact" as supported and sets `review_required`. The next step is `dma_review` unless `night_flow_uplift` is also present. The open work order and the hospital still count. The analyst can record the alert as a false positive with the reason `billing_spike`.

Starting condition: a fresh baseline, or after B and C. Action: `nrwctl replay a`.

| Check | Expected, observable | Must not | Verification |
|---|---|---|---|
| SCN-A1 | One new daily row exists for `DMA-JTR-002` at 2025-12-02T00:00:00Z, with its flag stored as an array and `row_origin = scenario_a`. One new snapshot exists | Store the tag column | Automated test |
| SCN-A2 | The fusion record of `DMA-JTR-002` lists the pattern `billing_artifact` with the flag and the metered and inflow values as evidence, and marks "billing-cycle data artifact" as supported | Describe the row as suspected loss. Detect it from the DMA id | Automated test; card check in rehearsal |
| SCN-A3 | The policy trace shows the `billing_artifact` rule lowering Temporal confidence, and `review_required` is true. `WO-9155` and `SITE-005` still appear among the ranking factors | Put the rule in another DMA's policy trace. Remove the work order or the hospital from the factors | Automated test on the fusion record |

Evidence (recorded run, 2026-12-04; tests `test_scn_a1_...` and `test_scn_a2_a3_...` pass): `DMA-JTR-002` on 2025-12-02 has metered 612.0 above inflow 462.0 (apparent loss -150.0) with `billing_batch`. Its record shows the `billing_artifact` pattern and no `night_flow_uplift`; the alternatives mark "billing-cycle data artifact" supported and "physical loss" not supported; confidence 0.567 with `review_required`, next step `dma_review`. The Temporal term is 0, while the hospital `SITE-005` at 143 m (Impact 18.79 points) and the open work order still count: rank 3 ([record](../ops/evidence/scenarios/a-02-jtr-002-record.json), [queue](../ops/evidence/scenarios/a-03-queue.txt)).

## 8. Scenario D: combined stress

Condition: heat demand and a real leak in one DMA. Expected: a multi-cause narrative.

| `dma_id` | `ts` | `metered_consumption_kl` | `night_flow_kl_h` | `inflow_kl` | `data_quality_flags` |
|---|---|---|---|---|---|
| `DMA-MDP-007` | 2025-12-02T00:00:00Z | 562.0 | 24.1 | 725.0 | `ok` |
| `DMA-MDP-007` | 2025-12-03T00:00:00Z | 598.0 | 24.3 | 765.0 | `ok` |

Facts computed from the rows: from 2025-12-02 to 2025-12-03 metered consumption rises about 6.4 % and inflow about 5.5 %, while night flow changes about 0.8 %. This matches the demand-surge signature (RDM-08). The 2025-12-02 row against the 2025-12-01 starter row (555.0, 23.4, 715.0) rises about 1.3 % and 1.4 % and does not match it. The starter night flow of this DMA was 15.0 kL/h on 2025-11-28 and 22.8 kL/h on 2025-11-30.

Expected behaviour: on the 2025-12-03 row the Temporal role is expected to report both `demand_surge` and `night_flow_uplift`. The fusion rule `demand_surge` then reports both causes, and the night-flow evidence stands. A demand surge alone is not treated as a leak and adds nothing to the score. The data clock moves to 2025-12-03T00:00:00Z, so no crew is on shift (section 2). DMAs whose newest daily row is then more than one day older than `as_of` fall under the rule `missing_or_late_data` and get its caveat and cap; this is to be confirmed in the run.

Starting condition: a baseline on which `DMA-MDP-007` is not frozen (section 9). Action: `nrwctl replay d`.

| Check | Expected, observable | Must not | Verification |
|---|---|---|---|
| SCN-D1 | Two new daily rows exist for `DMA-MDP-007`, 2025-12-02 and 2025-12-03, with `row_origin = scenario_d`. The starter rows are unchanged. One new snapshot exists | Recompute between the two rows | Automated test |
| SCN-D2 | The fusion record of `DMA-MDP-007` lists both `demand_surge` and `night_flow_uplift`, and the card narrative names both causes. "Demand surge (heat)" and "physical loss" each appear among the alternatives with a status. The wording is "suspected loss" and "needs verification" | Give one cause only. Let the surge remove the night-flow evidence, or count the surge as loss evidence | Automated test; card check in rehearsal |

Evidence (recorded run, 2026-12-04; tests `test_scn_d1_...` and `test_scn_d2_...` pass): `DMA-MDP-007` on 2025-12-03 carries both `demand_surge` (metered +6.4 %, inflow +5.5 %, night flow +0.8 % day on day) and `night_flow_uplift` (+60.4 % against its 28-day baseline, CUSUM alarm, 6 days rising), plus the pressure event and the open work order. The caveat names both causes; it is rank 1 at confidence 0.803 ([record](../ops/evidence/scenarios/d-02-mdp-007-record.json), [queue](../ops/evidence/scenarios/d-03-queue.txt)). `crews.csv` describes only the 2025-12-01 evening, so at this data time the three items with a next step show "no crew data for this shift", the others "no investigation recommended", and no DMA gets a crew slot.

## 9. Replay order and the frozen-DMA note

```mermaid
flowchart LR
    base["reset-baseline, as_of 16:14Z"] --> bc["replay b and replay c, any order, as_of 18:00Z"]
    bc --> cr["replay c-restore, as_of 19:00Z"]
    cr --> ea["replay e and replay a, as_of 2025-12-02 00:00Z"]
    ea --> d["replay d, as_of 2025-12-03 00:00Z"]
```

| Guidance | Reason |
|---|---|
| Replay A, D and E after B and C, or on a fresh baseline | A, D and E carry daily rows for 2025-12-02 or 2025-12-03. They move the data clock forward, and the 6-hour report window then no longer contains the Scenario B burst |
| To see B again after A, D or E, run `reset-baseline` first | The data clock does not move backward within an epoch |
| Replay D last | After D no crew is on shift |
| Run `reset-baseline` before the demo | The named volume keeps state between runs |

**Frozen-DMA note.** While a DMA is frozen, new records for it are stored but do not move its score. So after Scenario C and before `c-restore`:

- Scenario E's closure and normalised row for `DMA-GUL-014` are recorded, and the case does close in the audit, but the score of `DMA-GUL-014` does not move.
- By the same rule, Scenario D's rows for `DMA-MDP-007` are recorded but do not move its score.

A later daily row replaces the overlay flags, but the sensor status still decides: the DMA stays degraded until a later status shows the feed live. Replay E and D on a baseline where the DMA is not frozen: a fresh baseline, or after `c-restore`.

## 10. Two end-to-end flows

Two flows are planned (SCN-03). "Recover" is covered in both meanings (AMB-09): flow 1 ends with Scenario E, and flow 2 ends with a stale feed coming back live. Both use `DMA-GUL-014` and `CASE-WO-8831`. Each starts from `reset-baseline`, so they do not depend on each other. Computed values are placeholders.

**Flow 1: suspected loss, ending with case closure.**

| Step | Action | What the platform is designed to show |
|---|---|---|
| Detect | Baseline load | Starter facts for `DMA-GUL-014`: night flow 18.2, 19.1, 19.8, 21.5 kL/h over four days; apparent loss 35.0, 42.0, 55.0, 72.0 kL; three reports from 16:05Z to 16:14Z; pressure event `PE-4401` open since 14:00Z; `WO-8831` open since 2025-11-18. The roles turn these into patterns. `night_flow_uplift` is expected here; to be confirmed when the generator runs |
| Explain | Open the evidence card | Reference-card lines, a panel per role, the baseline mix (generated and starter days), where signals disagree, alternatives, what humans still decide |
| Prioritize | Read the queue | Rank `<n>`, the factor bar, confidence `<0-0.90>` with its band, the crew slot or "no crew this shift" with the capacity line |
| Assign | Coordinator assigns `CASE-WO-8831` to `CREW-N1` | Status `assigned`, sent to `CREW-N1`, audit event `assigned`. A review note is entered; the server requires it when the item needs human review |
| Monitor | Crew lead acknowledges | Status `in_progress` on the queue row and the case page, the audit timeline, the queue refreshing itself every 5 seconds |
| Recover | `nrwctl replay e` | The case closes from the file, the normalised row is stored, one recompute refreshes the ranking (section 6). The audit event's `from_status` is the status at that time |

**Flow 2: stale feed, ending with the feed live again.**

| Step | Action | What the platform is designed to show |
|---|---|---|
| Detect | `nrwctl replay c` | `degraded_feed` for `DMA-GUL-014` and `DMA-MDP-007`; `DMA-DHN-003` untouched |
| Explain | Open the `DMA-GUL-014` card | The caveat with `last_live_at` 14:32Z, the flag time 18:00Z and the last observation time; the reports received after the freeze; the Bangla alert sample |
| Prioritize | Read the queue | The frozen score with "rank frozen 2025-12-01 14:32 UTC (20:32 UTC+6)", a band that is not high, "Needs human review", the crew plan |
| Assign | Coordinator assigns `CASE-WO-8831` to `CREW-N1` | The server asks for a review note because the item needs human review. The note, the confidence and the review flag are stored in the audit event (RES-03) |
| Monitor | Watch the queue and the status strip | Freshness badges per feed, the global ingest status, data time and system time; `freeze.applied` in the logs |
| Recover | `nrwctl replay c-restore` | Feeds live at 19:00Z, the freeze ends, the degraded cap no longer applies (section 4.5) |

**Open:** the demo sequence below does not include `replay e`, and it places `c-restore` before the case flow. Whether flow 1 is shown in full, and whether the case flow is moved before `c-restore` when the judge picks C, is decided in rehearsal. Both flows stay available through the documented commands.

Evidence (recorded run, 2026-12-04; tests `test_flow_1_detect_to_case_closure` and `test_flow_2_stale_feed_back_live` pass):

- Flow 1: baseline `DMA-GUL-014` #1 with crew slot 1; coordinator assigns `CASE-WO-8831` to `CREW-N1` with a review note, the crew lead acknowledges (both through the UI forms, audit source `ui`), Scenario E closes the case and the ranking refreshes ([transitions](../ops/evidence/flows/1-02-ui-transitions.txt), [events](../ops/evidence/flows/1-06-case-events.json), [queue after](../ops/evidence/flows/1-07-queue-after-e.txt)).
- Flow 2: after B and C, `c-restore` sets the three sensors live at 19:00Z. The freeze ends and both DMAs return to their live values (`DMA-GUL-014` 0.90, `DMA-MDP-007` 0.799); `DMA-DHN-003` keeps its conflict ([replay](../ops/evidence/flows/2-01-replay-c-restore.txt), [queue after](../ops/evidence/flows/2-02-queue-after-restore.txt)).

## 11. Demo sequence

The demo shows the queue, the evidence and the case flow, with both B and C prepared and the judge picking one (EVT-05). This is the planned sequence for the live demonstration (DLV-10). Preparation: the stack is up, `/health` is checked, and `reset-baseline` has been run.

| Step | Action | What is shown | IDs |
|---|---|---|---|
| 1 | `nrwctl reset-baseline` | The queue with its factor bars. The evidence card of the top item | FN-03, EXP-01, PDC-04, PDC-05 |
| 2, pick B | `nrwctl replay b` | The `DMA-DHN-003` card: duplicate groups, the fusion trace with `report_vs_scada_conflict`, next step `verify`, "Needs human review" | AI-05, AI-07, SCN-B1 to SCN-B5, PDC-03, PDC-08 |
| 2, pick C | `nrwctl replay c`, then `nrwctl replay c-restore` | Degraded badges and "rank frozen" on `DMA-GUL-014` and `DMA-MDP-007`; `DMA-DHN-003` untouched; the Bangla alert. After the restore, the freeze ends | SCN-C1 to SCN-C6, PDC-07, AMB-09 |
| 3 | As coordinator, assign `CASE-WO-8831` to `CREW-N1` with a review note. As crew lead, acknowledge | The case page: sent to, owner, next step, status, audit timeline | USR-03, CASE-03, PDC-06 |
| 4 | `docker compose stop intelligence`, then `docker compose start intelligence` | The banner "Model service unavailable – fallback ranking – every item needs human review", then the normal ranking again. Design estimate for the switch: about 20 seconds. Recorded run: fallback serving 7 s after the stop, fusion back 10 s after the start, measured on the API without the page refresh ([10](10-resilience.md)) | RES-01, RES-07, PDC-13 |
| 5 | `nrwctl ingest dma_metrics` on `samples/invalid_ingest.csv` | 6 rows rejected with a reason each, none accepted, ranking untouched | RES-02 |
| 6 | Open the documents | Architecture diagram, load-test report, observability evidence | PDC-10, PDC-13 |

If the judges ask for B and C together, the commands of section 5 are used. The screens are described in [07-operator-ui.md](07-operator-ui.md) and the resilience cases in [10-resilience.md](10-resilience.md).

## 12. Pre-demo checklist

A box is ticked only when the item is built and can be shown live. The ticks below come from the recorded run of 2026-12-04 on the running stack (`ops/evidence/`, commit `1df8b97`) and from the test suite. That run drove the API, `nrwctl` and the UI's HTTP forms with `curl`; a browser rehearsal of the demo sequence is not part of the record and is still to be done before the demo.

| Done | ID | Item | Where it is shown | Status |
|---|---|---|---|---|
| [x] | PDC-01 | At least 2 ingest source types operational | Step 1: the baseline loads all starter files; ingest batches. [03](03-data-and-ingest.md) | Shown in the recorded run: every reset ingests the 9 starter files plus the generated history, all complete with no rejection ([reset](../ops/evidence/scenarios/b-00-reset.txt)); scenarios add reports, metric overlays, a pressure-feed status and a work-order update |
| [x] | PDC-02 | At least 3 intelligence roles named and demonstrated | Step 1: one panel per role on the evidence card; per-role status in `/health`. [04](04-intelligence-roles.md) | Shown: four roles `ok` in the model service's `/health` ([health](../ops/evidence/health/intelligence-baseline.json)), one factor per role on every queue row and card ([card](../ops/evidence/scenarios/b-04-dhn-003-card.html)); the ablation shows each role changes the order in at least one state ([validation](../ops/evidence/validation/validation.md)) |
| [x] | PDC-03 | Fusion policy shown on conflicting or multi-role signals | Step 2, pick B: the fusion trace. [05](05-fusion-and-ranking.md) | Shown: `report_vs_scada_conflict` on `DMA-DHN-003` with its values in the trace, confidence 0.55 ([record](../ops/evidence/scenarios/b-03-dhn-003-record.json)); multi-cause rule in D ([record](../ops/evidence/scenarios/d-02-mdp-007-record.json)) |
| [x] | PDC-04 | Ranked queue with visible factors | Step 1: the queue page. [07](07-operator-ui.md) | Shown: queue page with the four factor bars, points and their inputs on each row ([queue page](../ops/evidence/cases/06-queue-page.html)); `test_queue_page` passes |
| [x] | PDC-05 | At least 2 risk pattern types with evidence | Step 1: pattern chips and the evidence card. [04](04-intelligence-roles.md) | Shown: `night_flow_uplift`, `pressure_event` and `long_open_work_order` on the baseline ([queue](../ops/evidence/scenarios/00-queue-baseline.txt)); `report_cluster` in B, `billing_artifact` in A, `demand_surge` in D |
| [x] | PDC-06 | Case: owner, status, at least one transition | Step 3: the case page. [06](06-case-workflow.md) | Shown: assign and acknowledge on `CASE-WO-8831` through the UI forms, owner and status on the case page, two audit events ([transitions](../ops/evidence/cases/02-ui-transitions.txt), [case page](../ops/evidence/cases/05-case-page.html)) |
| [x] | PDC-07 | Stale or missing data handled safely (rehearse C) | Step 2, pick C; section 4 | Shown: per-DMA degraded mode, rank freeze and caps 0.60 / 0.40, `DMA-DHN-003` untouched; `c-restore` ends the freeze ([C queue](../ops/evidence/scenarios/c-02-queue.txt), [after restore](../ops/evidence/flows/2-02-queue-after-restore.txt)) |
| [x] | PDC-08 | Report flood without over-certainty (rehearse B) | Step 2, pick B; section 3 | Shown: 9 raw, 3 distinct, next step `verify`, confidence 0.55, "Needs human review" ([queue](../ops/evidence/scenarios/b-02-queue.txt), [card](../ops/evidence/scenarios/b-04-dhn-003-card.html)) |
| [ ] | PDC-09 | Deploy steps work on a clean machine | [11](11-deployment-observability-load-test.md) | Partly: the recorded run started from an empty volume (`down -v`, then `up --build`) and was healthy after 12 s ([run](../ops/evidence/run/)), but the image build used the local layer cache and the steps have not been run on a second machine |
| [x] | PDC-10 | Architecture diagram and load-test results with latency and errors | Step 6. [02](02-architecture.md), [11](11-deployment-observability-load-test.md) | Diagram in [02](02-architecture.md) section 1. Load test recorded: 10 / 25 / 50 users, p95 12.5 / 15.2 / 13.9 ms, 0 errors ([steps](../ops/evidence/loadtest/steps.md)) |
| [x] | PDC-11 | Operator-facing application, not a notebook-only demo | Every step runs on the operator UI. [07](07-operator-ui.md) | Shown: the queue, card, case and ingest pages were served by the running stack and saved by the run ([case page](../ops/evidence/cases/05-case-page.html), [ingest page](../ops/evidence/ingest/03-ingest-page.html)); `test_pages_render` passes |
| [x] | PDC-12 | Safe language; no theft-proof claims | Every card and alert; the wording lint. [13](13-responsible-design-note.md) | `tests/test_wording_lint.py` passes, including `test_rendered_pages_after_all_scenarios`; `illegal_connection_review` is shown with a neutral label (`test_stored_text_is_escaped_and_neutral_labels`) |
| [x] | PDC-13 | Resilience and load-test evidence available for the live demonstration | Steps 4 and 6. [10](10-resilience.md), [11](11-deployment-observability-load-test.md) | Recorded: model service stopped and started, one role disabled, invalid ingest, load test ([resilience](../ops/evidence/resilience/), [load test](../ops/evidence/loadtest/steps.md)) |

Step 2 shows either B or C. The other one is rehearsed as well and can be replayed on request, so PDC-07 and PDC-08 must both be ready before the demo. The build order that leads to this checklist is in [16-build-plan.md](16-build-plan.md), and open points are collected in [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md).
