# 9. Architecture decisions

The decision records are in the project's own folder, [doc/adr/](../../doc/adr/README.md). That folder is the single ADR
folder of this repository, so the records are not copied here, and this documentation does not add a second ADR folder.
Its index lists all 19 records. Every record has the status `proposed` until the team confirms it. Records 0016 to 0019
were written on 2026-12-05 from the code, and their own text says so. Their dates in the table are the dates of the
design documents, as the project's index gives them.

| ADR | Title | Status | Date |
|-----|-------|--------|------|
| [0001](../../doc/adr/0001-api-plus-stateless-intelligence-service.md) | `api` plus one stateless `intelligence` service | proposed | 2026-12-04 |
| [0002](../../doc/adr/0002-sqlite-datastore-single-api-process.md) | SQLite datastore, single `api` process | proposed | 2026-12-04 |
| [0003](../../doc/adr/0003-server-rendered-operator-ui.md) | Server-rendered operator UI | proposed | 2026-12-04 |
| [0004](../../doc/adr/0004-monitoring-logs-health-metrics-optional-prometheus.md) | Monitoring: logs, health and metrics always on; optional Prometheus profile | proposed | 2026-12-04 |
| [0005](../../doc/adr/0005-work-orders-stored-as-cases.md) | Work orders stored as cases; analyst reviews as audit events | proposed | 2026-12-04 |
| [0006](../../doc/adr/0006-data-clock-as-of.md) | Data clock `as_of` | proposed | 2026-12-04 |
| [0007](../../doc/adr/0007-python-fastapi-backend.md) | Python 3.12 and FastAPI for both services | proposed | 2026-12-04 |
| [0008](../../doc/adr/0008-fixed-weights-transparent-impact-score.md) | Fixed, documented weights and a transparent impact score; no learned model | proposed | 2026-12-04 |
| [0009](../../doc/adr/0009-template-explanations-no-llm.md) | Template explanations, no LLM | proposed | 2026-12-04 |
| [0010](../../doc/adr/0010-row-origin-label-for-generated-rows.md) | `row_origin` label for generated rows | proposed | 2026-12-04 |
| [0011](../../doc/adr/0011-ground-truth-tag-dropped-at-ingest.md) | `ground_truth_tag` dropped at ingest | proposed | 2026-12-04 |
| [0012](../../doc/adr/0012-locust-load-test-on-queue-endpoint.md) | Locust load test on the queue endpoint | proposed | 2026-12-04 |
| [0013](../../doc/adr/0013-no-authentication-role-switch.md) | No authentication; role switch | proposed | 2026-12-04 |
| [0014](../../doc/adr/0014-rank-freeze-score-as-of-freeze-time.md) | Rank freeze: score computed as of the freeze time | proposed | 2026-12-04 |
| [0015](../../doc/adr/0015-baseline-epochs-keep-audit-append-only.md) | Baseline epochs keep the audit append-only | proposed | 2026-12-04 |
| [0016](../../doc/adr/0016-docker-compose-one-image-launch.md) | Docker Compose launch with one image for both services | proposed | 2026-12-04 |
| [0017](../../doc/adr/0017-fusion-policy-in-one-versioned-file.md) | Role, fusion and fallback parameters in one versioned policy file | proposed | 2026-12-04 |
| [0018](../../doc/adr/0018-rules-only-fallback-ranker.md) | Rules-only fallback ranker when the model service is unavailable | proposed | 2026-12-04 |
| [0019](../../doc/adr/0019-row-level-ingest-rejection.md) | Ingest rejects bad rows one by one, with a reason code, and keeps the valid rows | proposed | 2026-12-04 |

**Evidence:** `doc/adr/README.md`, `doc/adr/`
