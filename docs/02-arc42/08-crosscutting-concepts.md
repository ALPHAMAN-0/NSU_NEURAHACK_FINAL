# 8. Crosscutting concepts

These concepts apply across the building blocks. Each one says how it works and where it lives in the code.

## Authentication and roles

There is no login. The UI has a role switch that sets a cookie. The role selects the acting operator name and the actions
it may take. The server checks every action again, so the switch is not a security control. Ports bind to 127.0.0.1 by
default. See [ADR-0013](../../doc/adr/0013-no-authentication-role-switch.md). Sources: `nrw/api/routes_ui.py`,
`nrw/cases/transitions.py`.

## Validation

| Layer | Rule | Source |
|---|---|---|
| API input | Every request body is a typed model. Unknown fields are refused | `nrw/api/routes_api.py` |
| Upload | Size limit (`MAX_UPLOAD_BYTES`), UTF-8, parseable, and required columns. A failure writes nothing | `nrw/ingest/pipeline.py` |
| Rows | Normalise, then the checks in a fixed order. The first failure gives the reason code | `nrw/ingest/pipeline.py`, [ADR-0019](../../doc/adr/0019-row-level-ingest-rejection.md) |
| Schemas | JSON Schema (draft 2020-12) from the unchanged `Data_Pack/schemas/` files | `nrw/ingest/pipeline.py`, `nrw/ingest/entities.py` |
| Timestamps | Strict UTC form. A timestamp more than 24 hours after the host clock is rejected | `nrw/common/clock.py`, `nrw/ingest/pipeline.py` |
| Scoring contract | The role input types forbid the ground-truth field | `nrw/contracts/role_io.py` |

The invalid-ingest file has six rows, each breaking a different rule. The tests check that all six are rejected with
their reason codes (`tests/test_ingest.py`, test_invalid_ingest_rejects_all_six_with_reasons).

## Error handling

Errors use one envelope, built in `nrw/common/http.py`. Typical codes:

| Code | When |
|---|---|
| 404 `dma_not_found` | Unknown DMA |
| 422 `file_invalid` | A whole file cannot be read. Nothing is written |
| 503 `read_only` | The datastore is read-only, so writes are refused |
| 503 `no_snapshot_yet` | Queue requested before the first snapshot |
| 500 `internal_error` | Any unhandled exception. The request ID is logged |

Error responses never echo a value the caller sent (OPS-09). The scoring call is wrapped so that any failure leads to
the fallback ranker. Nothing aborts a recompute ([ADR-0018](../../doc/adr/0018-rules-only-fallback-ranker.md)).

## Logging

Logs are JSON lines. Each event name comes from a closed list in `nrw/common/logs.py`. A test checks that the list is
closed. One PII filter sits on the log handler. It drops free-text and location fields and masks phone and e-mail patterns
in any other string. Each HTTP request has a request ID, returned in the `x-request-id` header. Rejections are logged at
WARNING, errors at ERROR and recoveries at INFO.

## Metrics and health

Both services expose a health endpoint (`/health`). Its status reads `ok`, `degraded`, `read_only` or `starting`, with
reasons. Both services expose a Prometheus metrics endpoint, defined in `nrw/common/metrics.py`. Health, logs and metrics
stay up when a file is rejected or the model service is down.

## Persistence

One SQLite file in WAL mode with a busy timeout. State tables are cleared and rebuilt by a baseline load. History tables
(epochs, batches, rejections, snapshots, fusion records and audit events) are kept. Triggers abort any UPDATE or DELETE on
them ([ADR-0015](../../doc/adr/0015-baseline-epochs-keep-audit-append-only.md)). A datastore error is retried three
times with backoff (0.1, 0.3 and 0.9 seconds). Then the process enters read-only mode, and a trial write ends it.
Source: `nrw/api/state.py`, `nrw/ingest/store.py`.

## Time

Everything is stored and computed in UTC. The display shows UTC and UTC+6 with the zone label. The roles and fusion never
read the wall clock. Only audit timestamps, logs, metrics and the computed-at time do
([ADR-0006](../../doc/adr/0006-data-clock-as-of.md)). Source: `nrw/common/clock.py`.

## Versions

`policy_version` and `model_version` come from the policy file (`policy-0.1.0`, `roles-0.1.0` at this commit). The API
version comes from the code. They appear in the version endpoint, in fusion records, in audit events and in fusion log
events ([ADR-0017](../../doc/adr/0017-fusion-policy-in-one-versioned-file.md)).

## Wording and language

Generated text uses the terms "suspected loss", "needs verification" and "unusual pattern". Templates and UI copy are
checked by `tests/test_wording_lint.py`. The work-order type `illegal_connection_review` appears as a review label
("Connection review – needs verification"), not as a finding. Templates use stored values only
([ADR-0009](../../doc/adr/0009-template-explanations-no-llm.md)). Stored text is escaped by the template engine. Bangla
and Banglish text is handled by character n-grams, with no per-language tokenizer
([ADR-0008](../../doc/adr/0008-fixed-weights-transparent-impact-score.md)).

## Fusion and explanation

The fusion record is the single source for the queue, the evidence card, the Bangla alert and the audit reference. Each
record has one entry per DMA, and every rule that fires leaves a trace entry with the stored values it used
(`nrw/fusion/policy.py`, `nrw/contracts/fusion_record.py`). The fusion record is described in
[C4 Level 4](../03-c4-model/04-code.md).

## Ground truth

The ground-truth tag is dropped at ingest and never stored. It cannot be sent to the roles. It is used only by the offline
validation tool (`tools/validate_offline.py`) ([ADR-0011](../../doc/adr/0011-ground-truth-tag-dropped-at-ingest.md)).

**Evidence:** `nrw/common/http.py`, `nrw/common/logs.py`, `nrw/common/metrics.py`, `nrw/common/clock.py`,
`nrw/api/state.py`, `nrw/ingest/store.py`, `nrw/fusion/policy.py`, `nrw/contracts/role_io.py`, `tests/test_wording_lint.py`
