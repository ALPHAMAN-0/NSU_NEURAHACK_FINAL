# 4. Solution strategy

The strategy is to keep each decision small, visible and testable. Every key choice has an ADR in
[doc/adr/](../../doc/adr/README.md), and each row below links to its record. The quality goals in
[§1](01-introduction-and-goals.md) are met by the rows that follow the table.

| Goal or problem | Approach | Decision |
|---|---|---|
| Keep the queue served when the model fails | Two services. The API Service serves the queue while the Intelligence Service is stopped | [ADR-0001](../../doc/adr/0001-api-plus-stateless-intelligence-service.md) |
| One toolchain, typed inputs | Python 3.12 with FastAPI and Pydantic for both services | [ADR-0007](../../doc/adr/0007-python-fastapi-backend.md) |
| Simple, durable storage | One SQLite file in WAL mode, one writer, no extra container | [ADR-0002](../../doc/adr/0002-sqlite-datastore-single-api-process.md) |
| Audit that survives a reset | Append-only audit and rejection tables, tagged by epoch | [ADR-0015](../../doc/adr/0015-baseline-epochs-keep-audit-append-only.md) |
| One ownership and audit mechanism | Each work order is one case. Analyst reviews are audit events | [ADR-0005](../../doc/adr/0005-work-orders-stored-as-cases.md) |
| One process for UI and API | Server-rendered pages with Jinja2 and HTMX, vendored assets | [ADR-0003](../../doc/adr/0003-server-rendered-operator-ui.md) |
| The same data gives the same queue | Data clock `as_of` from the stored data. Roles never read the wall clock | [ADR-0006](../../doc/adr/0006-data-clock-as-of.md) |
| Every factor can be explained | Statistics and fixed-weight rules, character n-gram TF-IDF, transparent impact score. No learned model | [ADR-0008](../../doc/adr/0008-fixed-weights-transparent-impact-score.md) |
| No invented readings in text | Explanations are templates filled from stored fusion fields. No LLM | [ADR-0009](../../doc/adr/0009-template-explanations-no-llm.md) |
| Generated history is never taken for source data | Generated rows carry a `row_origin` value | [ADR-0010](../../doc/adr/0010-row-origin-label-for-generated-rows.md) |
| Ground truth cannot leak into ranking | `ground_truth_tag` is dropped at ingest | [ADR-0011](../../doc/adr/0011-ground-truth-tag-dropped-at-ingest.md) |
| Plain logs meet the minimum; Prometheus optional | Logs, health and metrics always on. Prometheus in the `obs` profile | [ADR-0004](../../doc/adr/0004-monitoring-logs-health-metrics-optional-prometheus.md) |
| One meaningful, documented load path | Locust on the queue endpoint | [ADR-0012](../../doc/adr/0012-locust-load-test-on-queue-endpoint.md) |
| Demo scope with a stated limit | No authentication. A role switch and ports on 127.0.0.1 | [ADR-0013](../../doc/adr/0013-no-authentication-role-switch.md) |
| A stale feed does not move the order | Rank freeze: a degraded DMA's score is computed as of its freeze time | [ADR-0014](../../doc/adr/0014-rank-freeze-score-as-of-freeze-time.md) |
| One command on a clean machine | One image, Docker Compose, optional profiles | [ADR-0016](../../doc/adr/0016-docker-compose-one-image-launch.md) |
| Every ranking can be reviewed and versioned | Every weight, cap and point value in one versioned YAML file | [ADR-0017](../../doc/adr/0017-fusion-policy-in-one-versioned-file.md) |
| The queue is served during an outage | Rules-only fallback ranker when the model service is down | [ADR-0018](../../doc/adr/0018-rules-only-fallback-ranker.md) |
| Partial data is still useful | Row-level rejection with reason codes; valid rows are kept | [ADR-0019](../../doc/adr/0019-row-level-ingest-rejection.md) |

## Structure choices

The code is split by stage. Ingest, roles, fusion, cases and the API each have a package under `nrw/`. The fusion
layer may not import the role code. A test enforces this rule (`tests/test_fusion.py`). The roles are one module each,
behind one scoring endpoint. The building blocks are described in [05-building-block-view.md](05-building-block-view.md).

**Evidence:** `doc/adr/`, `nrw/`, `tests/test_fusion.py`, `config/policy-0.1.0.yaml`
