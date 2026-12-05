# 4. Solution strategy

The strategy is to keep each decision small, visible and testable. Every key choice has an ADR in
[../../doc/adr/](../../doc/adr/README.md). Each row below links to its record.

| Area | Choice | Why, in brief | ADR |
|---|---|---|---|
| Structure | Two services: `api` and a stateless `intelligence` service | The model service can be stopped live while `api` keeps serving | [0001](../../doc/adr/0001-api-plus-stateless-intelligence-service.md) |
| Language | Python 3.12 with FastAPI and Pydantic | One toolchain for both services, typed inputs | [0007](../../doc/adr/0007-python-fastapi-backend.md) |
| Storage | One SQLite file, WAL mode, one writer | No extra container. State survives a restart | [0002](../../doc/adr/0002-sqlite-datastore-single-api-process.md) |
| History | Append-only audit and rejection tables, tagged by epoch | Audit survives a baseline reset | [0015](../../doc/adr/0015-baseline-epochs-keep-audit-append-only.md) |
| Cases | Each work order is one case. Analyst reviews are audit events | One mechanism for ownership and audit | [0005](../../doc/adr/0005-work-orders-stored-as-cases.md) |
| UI | Server-rendered pages with Jinja2 and HTMX, vendored assets | One process serves UI and API | [0003](../../doc/adr/0003-server-rendered-operator-ui.md) |
| Clock | Data clock `as_of` from the stored data. Roles never read the wall clock | Same data gives the same queue | [0006](../../doc/adr/0006-data-clock-as-of.md) |
| Role methods | Statistics and fixed-weight rules, character n-gram TF-IDF, transparent impact score. No learned model | Every factor can be shown and explained | [0008](../../doc/adr/0008-fixed-weights-transparent-impact-score.md) |
| Explanations | Templates filled from stored fusion fields. No LLM | No invented readings | [0009](../../doc/adr/0009-template-explanations-no-llm.md) |
| Generated data | Rows marked with a `row_origin` value | Generated history is never mistaken for source data | [0010](../../doc/adr/0010-row-origin-label-for-generated-rows.md) |
| Offline validation | `ground_truth_tag` dropped at ingest | Ground truth cannot leak into ranking | [0011](../../doc/adr/0011-ground-truth-tag-dropped-at-ingest.md) |
| Monitoring | Logs, health and metrics always on. Prometheus optional | Plain logs meet the minimum | [0004](../../doc/adr/0004-monitoring-logs-health-metrics-optional-prometheus.md) |
| Load test | Locust on the queue endpoint | One meaningful, documented path | [0012](../../doc/adr/0012-locust-load-test-on-queue-endpoint.md) |
| Access | No authentication. A role switch and ports on 127.0.0.1 | Demo scope. Stated as a limitation | [0013](../../doc/adr/0013-no-authentication-role-switch.md) |
| Ranking | Rank freeze: a degraded DMA's score is computed as of its freeze time | Stale feeds do not move the order | [0014](../../doc/adr/0014-rank-freeze-score-as-of-freeze-time.md) |
| Launch | One image, Docker Compose, optional profiles | One command on a clean machine | [0016](../../doc/adr/0016-docker-compose-one-image-launch.md) |
| Policy | All weights, caps and points in one versioned YAML file | Reviewable, and every ranking carries its version | [0017](../../doc/adr/0017-fusion-policy-in-one-versioned-file.md) |
| Outage | Rules-only fallback ranker when the model service is down | The queue is served, and the outage is visible | [0018](../../doc/adr/0018-rules-only-fallback-ranker.md) |
| Ingest errors | Row-level rejection with reason codes, valid rows kept | Partial data is still useful | [0019](../../doc/adr/0019-row-level-ingest-rejection.md) |

## Structure choices

The code is split by stage. Ingest, roles, fusion, cases and the API each have a package under `nrw/`. The fusion
layer may not import the role code. A test enforces this rule (`tests/test_fusion.py`). The roles are one module
each, behind one scoring endpoint. The architecture is described in [05-building-block-view.md](05-building-block-view.md).
