# 2. Architecture constraints

## Technical constraints

| Constraint | Detail | Source |
|---|---|---|
| Python 3.12 or later | `requires-python` in the project file; the image uses `python:3.12-slim` | `pyproject.toml`, `Dockerfile` |
| FastAPI and Pydantic | Both services are FastAPI applications with typed models | `requirements.txt`, [ADR-0007](../../doc/adr/0007-python-fastapi-backend.md) |
| CPU only | No GPU code. Statistics, rules and character n-gram TF-IDF run on CPU | EVT-02, [ADR-0008](../../doc/adr/0008-fixed-weights-transparent-impact-score.md) |
| No LLM | Explanations are templates filled from stored fields | NO-09, [ADR-0009](../../doc/adr/0009-template-explanations-no-llm.md) |
| One SQLite file, one writer | Only the `api` process opens the file, and it runs one worker | [ADR-0002](../../doc/adr/0002-sqlite-datastore-single-api-process.md) |
| Docker Compose launch | One command starts the stack. Kubernetes is not planned | OPS-01, [ADR-0016](../../doc/adr/0016-docker-compose-one-image-launch.md) |
| No network at run time | Scripts and fonts are vendored. The map is drawn on the server. Internet is needed for the first build only | `nrw/api/static/VENDORED.md`, [../../doc/02-architecture.md](../../doc/02-architecture.md) section 11 |
| Read-only input data | `Data_Pack/` is mounted read-only into the `api` container | `docker-compose.yml` |
| No authentication | A role switch selects the acting operator. Ports bind to 127.0.0.1 | [ADR-0013](../../doc/adr/0013-no-authentication-role-switch.md) |
| Configuration by environment variables | Each setting has a default. No secrets are needed | `nrw/common/config.py`, `.env.example` |

## Organisational constraints

| Constraint | Detail | Source |
|---|---|---|
| Fixed build time | The event fixed a 7-hour build. The design was sized to it | EVT-01, [../../doc/16-build-plan.md](../../doc/16-build-plan.md) |
| Synthetic data only | No real customer data. Generated history is labelled | RDM-01, GRD-01, [ADR-0010](../../doc/adr/0010-row-origin-label-for-generated-rows.md) |
| Scope | No SCADA or billing-system integration, and no simulator | NO-14, [../../doc/01-problem-and-scope.md](../../doc/01-problem-and-scope.md) |

## Conventions

| Convention | Rule | Source |
|---|---|---|
| Time | Stored and computed in UTC. Shown in UTC and UTC+6 with the zone label | CNV-03, `nrw/common/clock.py` |
| Wording | Generated text says "suspected loss", "needs verification", "unusual pattern". It never states a verdict about a customer | GRD-02, NO-01, `tests/test_wording_lint.py` |
| Logs | Reason codes and row numbers only. No raw values, no free text, no contact details | OPS-09, `nrw/common/logs.py` |
| History | Audit events, rejections and snapshots are append-only | [ADR-0015](../../doc/adr/0015-baseline-epochs-keep-audit-append-only.md) |
| Ground truth | The `ground_truth_tag` field is dropped at ingest and never used for ranking | NO-08, [ADR-0011](../../doc/adr/0011-ground-truth-tag-dropped-at-ingest.md) |
| Versions | `policy_version` and `model_version` appear in every fusion record and audit event | DLV-12, [ADR-0017](../../doc/adr/0017-fusion-policy-in-one-versioned-file.md) |
