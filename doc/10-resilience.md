# Resilience

> **Status:** Built (2026-12-04). The design below is implemented and tested. Results of the recorded run are in
> [`ops/evidence/`](../ops/evidence/) and are linked where a section asked for them; [15](15-requirements-traceability.md) maps every requirement to its tests and evidence.
> **Requirements source:** [`CLAUDE.md`](../CLAUDE.md). IDs in brackets, such as (AI-05), refer to it.

## What this document covers

This document describes how the platform is designed to behave when something fails, and how each failure is made visible to the operator. It covers the seven resilience items of CLAUDE.md (RES-01 to RES-07), the start-up failures, the planned live demonstration (DLV-08, FN-08) and the real limits of the design. Rules, weights and caps are described in [05-fusion-and-ranking.md](05-fusion-and-ranking.md); this document links to them and does not repeat them at length. All numbers are initial policy parameters (`policy-0.1.0`).

Terms used below:

| Term | Meaning |
|---|---|
| Model service | The `intelligence` container. It holds the four roles (Temporal, Hydraulic, Citizen, Impact) behind `POST /v1/score` |
| `api` | The container that holds ingest, the fusion policy, the fallback ranker, cases, the audit and the operator UI |
| Snapshot | The result of one recompute: one fusion record per DMA, in rank order. The latest one is kept in memory |
| Fallback ranker | A rules-only ranker inside `api`. It uses stored data and no role code |
| Degraded | A DMA whose pressure feed is `stale` or `offline`, or whose effective metric flags include `stale` |
| `as_of` | The data clock: the latest event time in the stored data. See [02-architecture.md](02-architecture.md) |
| Probe | The check `api` makes on the model service's `/health` every 5 s |

## 1. Principles

| Principle | What it means in this design | IDs |
|---|---|---|
| Fail visibly | Every fallback, gap, default and degraded state will be visible in four places: the fusion record, the UI, a log event and a metric. A fallback that hides its cause is treated as a defect. `/health`, the logs and `/metrics` stay available when ingest rejects a file or the model service is down | CAP-08 |
| Degrade per DMA | A stale or offline feed changes only the DMA it belongs to. The other DMAs keep normal scoring and normal confidence | RES-06, SCN-C5 |
| Never raise confidence on missing data | A missing role counts as 0 and the other weights are not rescaled. Every confidence cap sits below the high band (0.75). Missing input can lower a score or a confidence value; it can never raise one | NO-04, FN-04 |
| Humans decide | The platform never assigns, dispatches or closes a case on its own. An item with low confidence is labelled "Needs human review" and can only be assigned with a review note | NO-05, RES-03, CASE-05 |
| Keep working | The queue is always served from the latest stored snapshot. Late, incomplete or contradictory feeds lower confidence; they do not stop the queue | CAP-10 |

### 1.1 Typed reasons

Each failure is recorded as a fixed code, not as free text. The UI, `/health`, the logs and the metrics all use the same codes.

| Where | Field | Values |
|---|---|---|
| Snapshot | `ranker`, `ranker_reason` | `fusion` or `fallback`; reason one of `transport_error`, `timeout`, `http_error`, `invalid_response`, `all_roles_unavailable`, `unexpected_error` |
| Role output | `status` | `ok`, `unavailable` |
| Fusion record | `gaps[]`, `conflicts[]`, `caveats[]`, `review_reasons[]`, `policy_trace[]` | The roles that are missing, the conflicts found, the caveats shown, why review is required, and each rule that fired with the stored values it used |
| Ingest rejection | `reason_code` | `missing_required_field`, `schema_violation`, `invalid_timestamp`, `not_a_number`, `malformed_row`, `unknown_dma_id`, `unknown_wo_id`, `conflicting_duplicate`, `file_invalid` |
| Ingest batch | `status` | `running`, `complete`, `failed` |
| `/health` | `status`, `reasons[]` | `ok`, `degraded`, `read_only`, `starting`, with machine-readable reasons |
| API error | `error.code` in the envelope `{ "error": { "code", "message", "details" } }` | For example `no_snapshot_yet` and `internal_error`. HTTP 422 validation, 404 unknown id, 409 invalid transition or crew at capacity, 403 role not allowed, 503 while read-only or before the first snapshot |

### 1.2 Messages the operator sees

Operator messages are short and say what the system does not know. Technical detail goes to the logs, not to the screen.

| State | Planned text |
|---|---|
| Fallback ranking in use | "Model service unavailable – fallback ranking – every item needs human review" |
| No next step under the fallback ranker | "Not assessed – model service unavailable" |
| Item needs review | "Needs human review", with the reasons |
| Degraded DMA | "rank frozen `<frozen_at>`", in UTC and UTC+6 (CNV-03), plus a caveat with the feed timestamps |
| DMA with no pressure sensor | "no pressure telemetry" |
| Sensor with no feed time | "no feed timestamp" |
| Too few baseline rows | "insufficient baseline" |
| A DMA that could not be scored at all | "could not be assessed" |
| A committed scoring input (any ingested record or case change) is newer than the snapshot. Analyst reviews do not count | "recompute pending" |
| Last recompute failed | "recompute failed: `<reason>`" |
| Page cannot reach `api` twice in a row | "Connection lost – data shown is from `<snapshot time>`" |
| Datastore cannot be written | A read-only banner. Every action button is disabled. **Open:** the banner wording is fixed at build |

Rules for error text (OPS-09):

- An error response or log line never repeats an input value. A validation error carries the field path and a reason code only.
- An unexpected error returns `internal_error`. The log holds the exception class, the component and the request id, not the exception text.
- All system-generated text passes the wording lint (GRD-02, GRD-06). See section 11.

## 2. Failure-mode table

Log events are JSON lines; fallbacks, gaps, freezes and rejections are logged at WARNING, errors at ERROR, recoveries at INFO. Metrics are described here by what they measure; the observability design is in [11-deployment-observability-load-test.md](11-deployment-observability-load-test.md).

| ID | Condition | How it is detected | Behaviour | What the operator sees | Log event | Metric | How it is shown |
|---|---|---|---|---|---|---|---|
| RES-01 | Model service unavailable | The probe of the model service's `/health` (every 5 s, two equal results), and the catch-all around the scoring call in every recompute | Fallback ranker; every item `review_required`; confidence capped at 0.30. The queue keeps being served from the stored snapshot throughout | Banner with the reason; every row "Needs human review"; all four roles listed as gaps; ranker and reason on the status strip and in `/health` | `health.change`, `fallback.engaged`, `fallback.cleared`, `fusion.decision` | Model-service-up gauge; fallback-active gauge; recompute count by ranker and reason | **Live demonstration** (AMB-06), section 12 |
| RES-02 | Invalid ingest | Normalisation and validation in ingest: required fields, JSON Schema, timestamps, numbers, references, natural keys | The row is rejected with a reason code; valid rows are kept; the ranking is untouched when nothing was accepted | Batch result with accepted / rejected / unchanged counts; the reject table (row number, field, reason code) | `ingest.reject`, `ingest.batch`, `ingest.failed` | Ingest rows by entity and result; rejections by reason | `nrwctl ingest dma_metrics` on `invalid_ingest.csv`: by design 6 rejected, 0 accepted |
| RES-03 | Low confidence | The fusion policy: confidence below 0.50, a degraded feed, a conflict, a gap, the fallback ranker or a billing artifact | `review_required = true`. No automatic assignment exists anywhere. A review note is required to assign | "Needs human review" with reasons; the review-note prompt on assign | `fusion.decision`, `case.transition` | `review_required` count; case transitions by action | Scenario B and Scenario C items |
| RES-04 | Datastore issue | An operational error on a datastore operation: database locked after the busy timeout, disk full, I/O error, unreadable file | Retried 3 times with backoff; then read-only mode: reads from the snapshot in memory, writes refused with 503. A periodic trial write ends the mode | Read-only banner; action buttons disabled; datastore health on the status strip; `/health` status `read_only` | `datastore.error`, `write.refused`, `datastore.recovered` | Recompute failures. **Open:** no separate datastore metric is defined yet | Automated test (there is no separate database container to stop) |
| RES-05 | One role down | The role raises, runs over its 0.5 s budget, or is listed in `DISABLED_ROLES`; the model service returns it as `unavailable` | The other three roles are fused; the missing term counts as 0; confidence capped at 0.70; `review_required` | The gap on the queue row, on the evidence card, on the status strip and in `/health` | `role.unavailable`, `fusion.decision` | Role status and duration per role | Automated test; optional live demonstration with `DISABLED_ROLES=citizen` |
| RES-06 | Stale data | The supplied sensor status (`stale` / `offline`) or effective metric flags that include `stale` | Per-DMA degraded mode and rank freeze; confidence capped; `review_required`; other DMAs unaffected | Freshness badges, "rank frozen `<time>`", a caveat with timestamps, last known readings with their observation times | `freeze.applied`, `freeze.released`, `fusion.decision` | Degraded-DMA gauge | Scenario C replay, then `c-restore` |
| RES-07 | At least one of RES-01 to RES-05 shown live | Not applicable | RES-01 is the planned live demonstration; evidence is kept for the others | See section 12 | See RES-01 | See RES-01 | Section 12 (DLV-08, PDC-13) |

One more guard sits under all of these. Fusion, the crew plan and the fallback ranker run inside a guard per DMA. If fusion raises for one DMA, that DMA is scored by the fallback rules. If those raise too, the DMA is emitted as an error record: ranked last, `review_required`, all roles in `gaps`, caveat "could not be assessed". The snapshot therefore always has one record per DMA, and `fusion.error` is logged.

## 3. Model service unavailable (RES-01)

**Decision:** the fusion policy and the fallback ranker live in `api`, and the four roles live in a separate, stateless service. This is what lets `api` rank without the roles. See [ADR 0001](adr/0001-api-plus-stateless-intelligence-service.md). CLAUDE.md does not name a probe; it is a mechanism added only to meet RES-01 and is listed in [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md).

### 3.1 Sequence: stop, fallback, recovery

```mermaid
sequenceDiagram
    autonumber
    participant op as Operator browser
    participant api as api process
    participant mem as Snapshot in memory
    participant intel as intelligence service

    Note over api,intel: Normal state. Probe result is up. The snapshot ranker is fusion.
    loop Every 5 s
        api->>intel: GET /health
        intel-->>api: 200 with per-role status
    end
    Note over intel: The service stops
    api-xintel: GET /health, first failed probe
    api-xintel: GET /health, second failed probe
    Note over api: Two equal results. The probe result changes. health.change is logged. One recompute is triggered.
    api-xintel: POST /v1/score
    Note over api: Catch-all. Any failure leads to the fallback ranker. ranker_reason is recorded.
    api->>api: Fallback ranker scores all 8 DMAs from stored data with rules only
    api->>mem: Write the snapshot to the store, then swap it into memory
    Note over api: fallback.engaged is logged. The fallback-active gauge is set.
    op->>api: Queue page refresh, every 5 s
    api->>mem: Read the latest snapshot
    mem-->>api: One fusion record per DMA, ranker is fallback
    api-->>op: Banner, fallback ranking, every row Needs human review
    Note over intel: The service starts again
    api->>intel: GET /health
    intel-->>api: 200
    api->>intel: GET /health
    intel-->>api: 200
    Note over api: The probe says up while the snapshot is fallback. One recompute is triggered.
    api->>intel: POST /v1/score
    intel-->>api: Role outputs per DMA
    api->>api: Fusion policy and ranking
    api->>mem: Write the snapshot to the store, then swap it into memory
    Note over api: fallback.cleared is logged. The fallback-active gauge is cleared.
    op->>api: Queue page refresh
    api-->>op: No banner, fusion ranking
```

Planned timing: the banner should appear within about 20 s of the stop. That is two probes (5 s each), the client timeout of the scoring call (3 s, setting `INTELLIGENCE_TIMEOUT_S`) and one page refresh (5 s). Measured in the recorded run (2026-12-04): the fallback ranker was serving 7 s after `docker compose stop intelligence`, and the fusion ranker was back 10 s after `docker compose start intelligence`, with no operator command ([time to fallback](../ops/evidence/resilience/02-time-to-fallback.txt), [time to recovery](../ops/evidence/resilience/07-time-to-recovery.txt)). The times are measured by polling `/api/v1/queue` once a second, so they exclude the page refresh.

### 3.2 Rules that make it work

| Rule | Design | Why |
|---|---|---|
| Catch-all on the scoring call | Connection refused, name not resolved, timeout, any HTTP error, an invalid response or any other exception all lead to the fallback ranker. Nothing may abort a recompute | A recompute started by a replay or a case action while the service is down still ends with a snapshot, even before the probe has noticed |
| `api` starts without the model service | `api` does not wait for `intelligence` to be healthy | A model-service fault at start-up must not stop the queue (section 10) |
| The queue never calls the model service | `GET /api/v1/queue` and the queue page read the latest snapshot from memory. Scoring happens only during a recompute | Serving the queue does not depend on the model service at all |
| No role code in `api` | Code in `api` (ingest, fusion, ranking, cases) never imports the role code. A planned test enforces this | The fallback ranker is truly independent of the model service |
| Probe with two equal results | The probe result is the service status plus the set of available roles. It starts as `unknown`. A change needs two consecutive equal results | A single failed probe does not switch the ranker |
| Automatic return | A recompute is triggered when the probe result changes (the first result always counts, and a changed `DISABLED_ROLES` counts). One more runs once when the probe says `up` with at least one role available while the current snapshot is `fallback`. If that recompute falls back again, the next automatic attempt waits for the next change in the probe result; `POST /api/v1/ranking/refresh` can always retry | The queue switches to the fallback ranking and back without an operator command |
| `/health` stays 200 | `/health` returns HTTP 200 with status `degraded` and reasons while the process can serve. The compose health check tests for the 200 only | A degraded but serving `api` is not restarted during the demonstration |

### 3.3 What the fallback snapshot contains

- `ranker = fallback`, a `ranker_reason`, and all four roles in `gaps`.
- Confidence capped at 0.30 and `review_required = true` on every item. This is the manual review flag of RES-01.
- Next step `verify` when a signal rule scored; otherwise null, shown as "Not assessed – model service unavailable".
- Freshness, the degraded rule, the rank freeze and the crew plan still apply.

The fallback rules and their points are in [05-fusion-and-ranking.md](05-fusion-and-ranking.md).

## 4. One role down (RES-05)

Four roles are planned so that one can fail and three still affect rank (AMB-01).

| Step | Design |
|---|---|
| Inside the model service | Each role runs inside its own error guard with a time budget of 0.5 s, so the four together stay below the client timeout of 3 s. A role that raises, runs over its budget, or is listed in `DISABLED_ROLES` is returned as `unavailable`. The other roles still run |
| Fusion rule `role_unavailable` | The role's term counts as 0. The other weights are not rescaled, so a missing role can never raise a score. The role is added to `gaps` and `review_required` is set |
| Confidence | The unavailable role counts as 0 in the weighted mean. Rule `missing_or_late_data` also applies, with a cap of 0.70, below the high band (NO-04) |
| Side effects | If Temporal is unavailable, the NRW band is unknown and Impact's own confidence is reduced. If Impact is unavailable, the Impact tie-break is skipped |
| All four unavailable | The fallback ranker is used, with `ranker_reason = all_roles_unavailable` (section 3) |
| Visibility | The gap is shown on the queue row, on the evidence card, on the status strip ("role gaps") and in `/health` (per-role status). `role.unavailable` is logged and the per-role status metric changes (CAP-08) |
| Recovery | The probe result includes the set of available roles. A change in that set triggers one recompute |

The most a missing role can remove from the 0–100 priority score follows from the initial weights: Temporal 35 points, Impact 30, Hydraulic 20, Citizen 15.

`DISABLED_ROLES` is a setting on the model service. It exists only to make one role unavailable for a demonstration or a test of RES-05. It is listed in [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md).

## 5. Invalid ingest (RES-02)

Ingest rejects bad input and keeps going. The full rules are in [03-data-and-ingest.md](03-data-and-ingest.md).

| Case | Behaviour |
|---|---|
| A bad row in a CSV file | That row is rejected with one reason code. The valid rows in the same file are accepted |
| A scenario JSON file that fails its schema | The document is rejected as one item. Nothing from it is applied |
| A file that cannot be used at all | `file_invalid`: not UTF-8, unparseable, a required column missing from the header, or over the size limit. The batch writes nothing and is recorded as `failed` |
| A replay in which one file fails | The replay is one transaction: either the whole scenario is applied or nothing is, and the failing file is reported (`replay.failed`) |
| A batch with zero accepted items | No recompute. The ranking is untouched |

What is recorded for each rejection:

- one `ingest_rejections` row and one log line with `batch_id`, safe file name, `row_number`, `reason_code` and `field`;
- never the raw row and never the offending value (OPS-09);
- one count in the rejections-by-reason metric.

The planned check uses `Data_Pack/samples/invalid_ingest.csv`, run separately from the baseline (DAT-03, Q-08). The file has 6 data rows on lines 2 to 7. By design all six are rejected and none is accepted:

| ID | Line | What is wrong in the row | Reason code |
|---|---|---|---|
| INV-01 | 2 | `metered_consumption_kl` is `-50.0` | `schema_violation` |
| INV-02 | 3 | `ts` is `not-a-timestamp` | `invalid_timestamp` |
| INV-03 | 4 | `dma_id` is `DMA-XXX-999`, not in `dma_master.csv` | `unknown_dma_id` |
| INV-04 | 5 | `data_quality_flags` is `unknown_flag` | `schema_violation` |
| INV-05 | 6 | `metered_consumption_kl` is `abc` | `not_a_number` |
| INV-06 | 7 | `dma_id` is empty | `missing_required_field` |

Result (recorded run, 2026-12-04): 0 accepted, 6 rejected, each with the row number, field and reason code above, and no recompute; six `ingest.reject` lines at WARNING carry the same codes and no value ([response](../ops/evidence/ingest/01-invalid-ingest-response.json), [log lines](../ops/evidence/logs/excerpts/ingest-rejections.jsonl)). Tests: `test_invalid_ingest_rejects_all_six_with_reasons`, `test_each_invalid_row_alone`.

The reject table will be on the ingest-log page. That page is cut first if time is short; the same data is always available from `GET /api/v1/ingest/rejections` and from the logs.

## 6. Datastore issue and read-only mode (RES-04)

**Decision:** the datastore is one SQLite file on a named volume, opened only by the single `api` process. See [ADR 0002](adr/0002-sqlite-datastore-single-api-process.md). RES-04 offers three answers: retry, cached snapshot, or a degraded read-only UI. The design uses all three, in that order.

### 6.1 Which errors are retried

| Error class | Examples | Retried | Result |
|---|---|---|---|
| Operational | Database locked after the busy timeout, disk full, I/O error, unreadable file | Yes: 3 times with backoff | If the retries fail, `api` enters read-only mode. `datastore.error` is logged |
| Constraint | A database constraint is violated, for example a unique natural key | No | An ordinary 409 or 422 response. It never changes the mode |

Only errors that can pass on their own are retried. A constraint error would fail again in the same way, so retrying it would only hide it.

**Open:** the backoff delays and the interval of the trial write are not fixed in this design. They will be set at build and recorded in [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md).

### 6.2 Read-only mode

| Aspect | Design |
|---|---|
| Reads | Served from the last snapshot held in memory, with a banner |
| Writes | Ingest, replay, baseline reset, case actions and analyst reviews are refused with HTTP 503. A refused write leaves nothing half-written, because each write is one transaction. `write.refused` is logged |
| UI | Every action button is disabled. The status strip shows datastore health and the snapshot's time and age |
| `/health` | HTTP 200 with status `read_only` and a reason, because the process can still serve |
| Recompute | A snapshot is written to the store first and only then swapped into memory. If it cannot be written, nothing is swapped: the last good snapshot stays in memory and the status strip shows "recompute failed: `<reason>`" |
| Leaving the mode | A periodic trial write ends read-only mode when it succeeds. `datastore.recovered` is logged |

**Open:** leaving read-only mode is not in the list of recompute triggers. After recovery the operator can run `nrwctl refresh` (`POST /api/v1/ranking/refresh`).

RES-04 will be shown by an automated test, not live: there is no separate database container to stop. Result: `tests/test_api.py::test_read_only_mode` and `tests/test_ui.py::test_read_only_disables_actions` pass (writes refused with 503, reads served from the last snapshot, the trial write ends the mode).

## 7. Stale data: per-DMA degraded mode and rank freeze (RES-06)

Stale data is handled per DMA, never globally (SCN-C5). The rule is `degraded_feed`. CLAUDE.md shows a frozen rank only in its example card, so the freeze rule is an interpretation (AMB-07). **Decision:** a degraded DMA's score is computed as of its freeze time. See [ADR 0014](adr/0014-rank-freeze-score-as-of-freeze-time.md).

| Aspect | Design |
|---|---|
| Trigger | The DMA's effective sensor status is `stale` or `offline`, or its effective metric flags include `stale`. Feed status is the supplied status; it is not inferred from time (SCN-C1) |
| Scope | `degraded = true` for that DMA only. The other DMAs are scored at `as_of` and re-sorted around it |
| Confidence | Capped at 0.60 for `stale` and 0.40 for `offline`. Both caps are below the high band (NO-04). `review_required` is set |
| Readings | The last known readings and their original observation times are kept and shown. A flags-only overlay never writes over a metric value (Q-04) |
| Rank freeze | `frozen_at` = the earliest `last_live_at` of the DMA's stale or offline sensors; with no sensor time, the observation time of its last metric reading. The score is computed with the evaluation time set to `frozen_at`, from records observed up to then. Its position can move; its score cannot |
| Display | Freshness badge per feed, "rank frozen `<frozen_at>`" in UTC and UTC+6, a caveat with the timestamps, and the list of changes since the freeze that are not counted in the score (CAP-17) |
| Global status | `global_ingest_status` drives a banner only. It never changes any DMA's confidence (AMB-02) |
| End of the freeze | When a later status shows the feed live again and the effective flags no longer include `stale`. The DMA is scored at `as_of` again and its confidence is restored. `freeze.released` is logged |

Scenario C, read from `Data_Pack/scenarios/scenario_c_stale_pressure/pressure_feed_status.json`:

| DMA | Sensor | `feed_status` | `last_live_at` | Overlay flags at 2025-12-01T18:00:00Z | Designed state |
|---|---|---|---|---|---|
| `DMA-GUL-014` | `SNS-GUL-14A` | `stale` | 2025-12-01T14:32:00Z | `stale`, `estimated` | Degraded; frozen at 14:32Z; the `stale` cap applies |
| `DMA-MDP-007` | `SNS-MDP-07B` | `offline` | 2025-12-01T10:05:00Z | `stale` | Degraded; frozen at 10:05Z; the `offline` cap applies |
| `DMA-DHN-003` | `SNS-DHN-03` | `live` | 2025-12-01T18:00:00Z | none | Not degraded, although the file sets `global_ingest_status` to `degraded` |

The recovery is driven by a generated file, `data/generated/scenario_c_restore/pressure_feed_status.json`, replayed as `c-restore` (AMB-09). It sets all three sensors to `live` with `last_live_at` 2025-12-01T19:00:00Z and the flags of the two DMAs to `ok`. It is labelled as generated. Scenario C is the rehearsal for handling stale or missing data safely (PDC-07). Recorded values (2026-12-04): during C, `DMA-MDP-007` #1 at 0.40 (frozen 10:05Z) and `DMA-GUL-014` #2 at 0.60 (frozen 14:32Z); after `c-restore`, `DMA-GUL-014` #1 at 0.90 and `DMA-MDP-007` #2 at 0.799, both live again ([C queue](../ops/evidence/scenarios/c-02-queue.txt), [after c-restore](../ops/evidence/flows/2-02-queue-after-restore.txt)). See [09-scenarios-and-demo.md](09-scenarios-and-demo.md).

## 8. Missing or late data (FN-04, CAP-10)

Missing, late and conflicting input lowers confidence. It never stops the recompute and never raises confidence (NO-04).

| Condition | Where it is handled | Effect | What the operator sees |
|---|---|---|---|
| The DMA has no pressure sensor (5 of the 8 DMAs: only `SNS-GUL-14A`, `SNS-MDP-07B` and `SNS-DHN-03` exist) | Hydraulic role; rule `missing_or_late_data` | Lower Hydraulic confidence; fused confidence capped at 0.70 | "no pressure telemetry" (CAP-17) |
| The evaluated row is flagged `estimated` or `interpolated` | Temporal role; rule `missing_or_late_data` | Lower Temporal confidence; cap 0.70 | The flags and a caveat |
| `inflow_kl` is missing on the evaluated row | Temporal role; rule `missing_or_late_data` | Lower Temporal confidence; cap 0.70 | A caveat |
| The newest daily row, or the `last_live_at` of the newest sensor status, is more than one day older than `as_of`. A status with no `last_live_at`, such as a baseline row derived from `pressure_events.csv`, is not tested for lateness | Rule `missing_or_late_data` | Cap 0.70 | A caveat with the observation time |
| Fewer than 7 usable baseline rows | Temporal role | Temporal score 0 and Temporal confidence at most 0.40 | "insufficient baseline" |
| A work order has no SLA or priority, or the DMA has no open work order | Impact role | A documented default is used and listed in `assumptions[]` | The assumption on the evidence card |
| A report cannot be located to exactly one DMA | Citizen role | The report counts toward no DMA | The "Reports needing location review" panel |
| Reports spike while the metrics stay flat (conflicting signals) | Rule `report_vs_scada_conflict` | Next step `verify`; lower Hydraulic confidence; fused confidence capped at 0.55; `review_required` | The conflict on the evidence card |
| A timestamp later than the host time plus 24 hours | Ingest | Rejected as `invalid_timestamp`, because it would move the data clock for every DMA | The reject table |

All caps in one place, lowest first: fallback ranker 0.30, `offline` 0.40, conflict 0.55, `stale` 0.60, missing or late data 0.70. The lowest applicable cap is used. The high band starts at 0.75, and confidence never exceeds 0.90. So the high band needs every role available, every feed live, a pressure sensor, and an evaluated row that is on time with flags `ok` and inflow present.

`missing_or_late_data` does not set `review_required` by itself. It adds its reason to `caveats[]`.

A planned test checks that no item with a gap, a degraded feed or missing data is in the high band, for every scenario and for each role disabled in turn. Result: `tests/test_fusion.py::test_no_high_band_with_gap_degraded_or_late` passes. In the recorded run every degraded, gapped or fallback item was low or medium (Scenario C 0.60 / 0.40, citizen role down, fallback 0.30), while the baseline reached the high band for three DMAs (0.90, 0.799, 0.797).

## 9. Low confidence: human review and no automatic dispatch (RES-03)

The platform never assigns, dispatches or closes a case on its own (NO-05). Low-confidence items go to a human (CASE-05).

`review_required` is true when any of these holds: confidence below 0.50, a degraded DMA, any conflict, any gap, the fallback ranker in use, or a billing artifact present. The reasons are stored in `review_reasons[]`. Both `confidence` and `review_required` are always emitted (AMB-03).

| Guarantee | Design | IDs |
|---|---|---|
| The label | A `review_required` item is labelled "Needs human review" on the queue and on the evidence card | RES-03, CASE-05 |
| The review note | Assigning such an item requires a review note. The server checks the flag against the latest snapshot at the time of the request. The note, the confidence and the review flag are stored in the audit event | RES-03, CASE-05 |
| No code path | Only a human request can `assign`, `acknowledge`, `escalate` or `close`. A planned test checks that ingest, fusion and replay code cannot reach the case-transition functions, apart from the file-driven work-order update | NO-05 |
| The crew plan is advice | It is shown next to the rank. It does not reorder the queue and never creates an assignment | NO-05 |
| A stored work order is a record | Storing an ingested work order as a case is record keeping, not dispatch | NO-05 |
| Failures add review, never remove it | Under the fallback ranker every item is `review_required`. A degraded DMA and a DMA with a role gap are `review_required` too | RES-01, RES-05, RES-06 |

The review note is a mechanism CLAUDE.md does not name; it exists only to make the human review step explicit (RES-03, CASE-05). The case rules are in [06-case-workflow.md](06-case-workflow.md) and the human review boundaries in [13-responsible-design-note.md](13-responsible-design-note.md).

## 10. Start-up failures

The same start-up sequence will run on every start of `api` ([02-architecture.md](02-architecture.md)). Each step has a designed failure behaviour.

| Situation | Designed behaviour | What is visible |
|---|---|---|
| `api` has just started | `/health` answers at once with status `starting` | `/health` |
| The store cannot be opened | `api` stays up in read-only mode. No snapshot can be loaded, so the queue returns 503 `no_snapshot_yet` | `/health` says so; `startup.failed` is logged with the cause |
| No committed epoch exists (first start) | The baseline is loaded automatically, as one transaction; the epoch row is committed last. It is followed only by the start-up recompute (trigger `startup`): one recompute, one snapshot | The queue appears once the first snapshot exists |
| The baseline load fails part-way | Nothing partial is stored: an epoch exists only if the baseline is complete. The next start finds no committed epoch and loads the baseline again | 503 `no_snapshot_yet` on the queue. **Open:** the log event for this case and whether `api` retries without a restart |
| No snapshot exists yet | `GET /api/v1/queue` returns 503 `no_snapshot_yet`. It never returns an empty queue with status 200 | The 503 and its error code |
| A restart on an existing volume | The latest snapshot of the current epoch is loaded into memory and served; then one recompute runs (trigger `startup`) | Snapshot time and age on the status strip |
| The model service is not up when `api` starts | `api` does not wait for it. The start-up recompute goes through the catch-all and produces a fallback snapshot. The probe brings back the fusion ranking when the service answers | The fallback banner (section 3) |
| The start-up recompute fails | The loaded snapshot stays in memory | "recompute failed: `<reason>`" on the status strip |

An empty queue with status 200 would look like "nothing to investigate". That is why the design returns an error instead (CAP-08).

## 11. How the four things scored under Resilience are covered

The rubric line "Resilience and safe behavior" names four things.

| Scored item | Design | IDs | Where it is shown | Evidence |
|---|---|---|---|---|
| Per-DMA degraded mode on stale data | Rule `degraded_feed` and the rank freeze, for the affected DMA only (section 7) | RES-06, SCN-C5, AMB-07, PDC-07 | Scenario C replay, then `c-restore` | [C queue](../ops/evidence/scenarios/c-02-queue.txt), [after c-restore](../ops/evidence/flows/2-02-queue-after-restore.txt) |
| Fallback ranker | Rules-only ranker inside `api`, engaged by the catch-all and the probe (section 3) | RES-01, AMB-06, RES-07 | Live: stop and start the model service (section 12) | [fallback queue](../ops/evidence/resilience/04-queue-fallback.txt), [page](../ops/evidence/resilience/05-queue-page-fallback.html), [timings](../ops/evidence/resilience/02-time-to-fallback.txt) |
| Human review and no automatic dispatch | `review_required`, the "Needs human review" label, the review note, and no code path from ingest, fusion or replay to a case transition (section 9) | RES-03, NO-05, CASE-05 | Scenario B and C items; an assign with a review note | [refused without a note, then assigned](../ops/evidence/cases/02-ui-transitions.txt); `test_no_auto_dispatch_code_path` |
| Safe wording | System text says "suspected loss", "needs verification" and "unusual pattern". Failure messages say what is not known (section 1.2). A planned wording lint covers templates and UI copy. The work-order type `illegal_connection_review` is displayed as "Connection review – needs verification" and adds nothing to any score (NO-15) | GRD-02, GRD-06, NO-15 | Every page; the lint in the test run | `tests/test_wording_lint.py` passes over every template, system text source and every rendered page after all scenarios |

CLAUDE.md asks for at least one of RES-01 to RES-05 live (RES-07) and notes that the rubric scores more than that (AMB-06). The plan is therefore: RES-01 live; RES-02 live as a short command; RES-03 and RES-06 through Scenarios B and C; RES-04 and RES-05 by automated tests.

## 12. Live demonstration script for RES-01 (AMB-06)

This is step 4 of the demo sequence in [09-scenarios-and-demo.md](09-scenarios-and-demo.md). It needs the running stack and a terminal in the repository folder. The default port is 8000.

```text
# Before: the stack is running (docker compose up --build).
# Run the reset only when this script is used on its own; the full demo has already run it at step 1.
docker compose exec api nrwctl reset-baseline
curl localhost:8000/health

# 1. Stop the model service
docker compose stop intelligence

# 2. Watch the queue page at http://localhost:8000/ , then check from the terminal
curl localhost:8000/health
docker compose logs api | grep fallback.engaged
curl localhost:8000/metrics

# 3. Start the model service again
docker compose start intelligence

# 4. Check the recovery
curl localhost:8000/health
docker compose logs api | grep fallback.cleared
```

| Step | What should be visible (planned) | Covers |
|---|---|---|
| Before | `/health` with status `ok`; the status strip shows ranker `fusion` | OPS-04 |
| 1 | The queue page stays up and keeps showing the last snapshot with its time and age | CAP-10 |
| 2, on the page | Within about 20 s: the banner "Model service unavailable – fallback ranking – every item needs human review"; every row "Needs human review"; all four roles shown as gaps; ranker `fallback` with its reason on the status strip | RES-01, RES-03 |
| 2, in the terminal | `/health` still answers 200, with status `degraded`, the model service down and the ranker reason; a `fallback.engaged` log line; the fallback-active gauge in `/metrics` | CAP-08 |
| 3 and 4 | With no operator command: the banner goes, the ranker is `fusion` again, `/health` returns to `ok`, and a `fallback.cleared` log line appears | RES-01, RES-07 |

Which `ranker_reason` appears depends on how the stopped container looks to the client: `transport_error` or `timeout`.

Other demonstrations that can be run on request:

| Item | Command | Planned result |
|---|---|---|
| RES-02 | `docker compose exec api nrwctl ingest dma_metrics <path to invalid_ingest.csv under the mounted Data_Pack>` | 6 rejected with reasons, 0 accepted, no recompute |
| RES-06 | `docker compose exec api nrwctl replay c`, then `docker compose exec api nrwctl replay c-restore` | Degraded badges and "rank frozen" on `DMA-GUL-014` and `DMA-MDP-007`; `DMA-DHN-003` untouched; then the freeze ends |
| RES-05 (optional) | Restart the model service with `DISABLED_ROLES=citizen`, for example `DISABLED_ROLES=citizen docker compose up -d intelligence` | The Citizen role shown as a gap; the other three roles fused. The exact command form is fixed when the compose file is written |

Evidence for PDC-13 and DLV-08: the `/health` output, a `/metrics` sample and log excerpts captured during the model-service-stop run, plus the test results for RES-04 and RES-05. **Recorded 2026-12-04** in [`ops/evidence/resilience/`](../ops/evidence/resilience/): with the model service stopped, `/health` answered 200 with status `degraded`, reasons `fallback_ranker:transport_error` and `model_service_down`; every item had confidence 0.30, `review_required` and all four roles as gaps, and the page showed the banner; `/metrics` had `nrw_fallback_active 1.0` ([metrics](../ops/evidence/metrics/api-model-down.txt)); the log has `fallback.engaged` at WARNING and `fallback.cleared` after the restart ([log excerpt](../ops/evidence/logs/excerpts/fallback-and-health.jsonl)). RES-05 was also run live: with `DISABLED_ROLES=citizen`, the other three roles were fused, every item showed the gap `citizen`, and `/health` was `degraded` with `roles_unavailable:citizen`; all four roles were back 9 s after the restart ([queue](../ops/evidence/resilience/13-queue-role-down.txt), [health](../ops/evidence/resilience/11-health-role-down.json)). They will be filed with the observability evidence in [11-deployment-observability-load-test.md](11-deployment-observability-load-test.md).

## 13. What is not handled

These are the real limits of the design. They are also listed in [14-assumptions-and-limitations.md](14-assumptions-and-limitations.md).

| Limit | Why | Effect |
|---|---|---|
| `api` is a single process with one datastore file | SQLite has one writer and the snapshot in memory must be one copy ([ADR 0002](adr/0002-sqlite-datastore-single-api-process.md)) | If `api` itself stops, nothing is served until it restarts. State survives on the named volume. No backup or restore of the file is designed |
| A feed that stops without a status file is not marked `stale` | Feed status is the supplied status; it is not inferred from time (SCN-C1) | Only the weaker `missing_or_late_data` rule can catch it, and only when other data moves `as_of` more than one day ahead |
| The data clock moves only when data arrives | `as_of` is the latest event time in the stored data; scoring never reads the wall clock ([ADR 0006](adr/0006-data-clock-as-of.md)) | If every feed stops at once, nothing looks late. The status strip shows data time and system time side by side so a person can see the difference |
| A frozen score ignores newer evidence | The freeze uses only records observed up to `frozen_at` ([ADR 0014](adr/0014-rank-freeze-score-as-of-freeze-time.md)) | A change after the freeze is listed on the card but does not move the score. Example from the data: the starter reports for `DMA-GUL-014` (16:05Z to 16:14Z) arrive after its 14:32Z freeze time in Scenario C |
| The fallback ranker is coarse | Rules only: no text dedup beyond explicit `duplicate_of`, reports located by `dma_id_hint` or exact alias only | Its order is a starting point for a human, which is why every item needs review and confidence is capped at 0.30 |
| A short gap before the fallback shows | Two probes, the call timeout and one page refresh | For about 20 s the page shows the last fusion snapshot, with its time and age |
| Five DMAs can never reach the high band | They have no pressure sensor in the data | Their confidence is capped at 0.70 and the card says "no pressure telemetry" |
| RES-04 is not shown live | There is no separate database container to stop | An automated test is the evidence. The backoff delays and the trial-write interval are **Open** |
| Case details in read-only mode | Case status and the latest analyst review are joined from the store at read time, not held in the snapshot | **Open:** what the queue shows for them when the store cannot be read at all |
| Valid but wrong values are accepted | Ingest checks form, range and references, not truth | A wrong reading that passes validation is scored like any other. The evidence card shows the stored values so a person can question them |
