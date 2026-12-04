# ADR-0007: Python 3.12 and FastAPI for both services

**Date**: 2026-12-04  
**Status**: proposed  
**Deciders**: Project team — proposed in the architecture design session, pending team confirmation

## Context

Requirement IDs in brackets refer to [`CLAUDE.md`](../../CLAUDE.md). The decision recorded here is implemented (2026-12-04); its status stays `proposed` until the team confirms it.

The backend language and framework must fit these requirements:

| Force | Requirement |
|---|---|
| CPU only; every technique must be CPU-friendly | (EVT-02) |
| Ingest must match the JSON Schemas in `Data_Pack/schemas/` | (DAT-05) |
| All input must be validated | (OPS-08) |
| One API path must be documented and load-tested | (CAP-09) |
| The build is 7 hours | (EVT-01) |

The CPU-friendly techniques that `CLAUDE.md` section 8 lists (CUSUM, isolation forest, TF-IDF, scikit-learn) come from the Python ecosystem.

## Decision

The design uses Python 3.12 with FastAPI and Pydantic for both services (`api` and `intelligence`). They are built as one image and started with two different commands.

| Purpose | Library |
|---|---|
| HTTP services and typed request models | FastAPI, Pydantic |
| Role computations | numpy, scikit-learn |
| Ingest validation against the provided schemas | a JSON Schema validator |

## Alternatives Considered

### Alternative 1: A Node/TypeScript API with a Python model service
- **Pros**: None recorded.
- **Cons**: Two languages and duplicated data models.
- **Why not**: Too much for a 7-hour build (EVT-01).

### Alternative 2: Django
- **Pros**: None recorded.
- **Cons**: A large framework.
- **Why not**: It is more framework than a small JSON API with a few pages needs.

### Alternative 3: Flask
- **Pros**: None recorded.
- **Cons**: No built-in request validation and no generated API description.
- **Why not**: Input validation (OPS-08) and a documented API path (CAP-09) are requirements. With FastAPI both come with the framework.

## Consequences

### Positive
- One language and one image for both services.
- Request validation and an API description come with the framework.

### Negative
- CPU-bound scoring would block the request loop. So scoring runs only during a recompute, and never on the queue read path.

### Risks
- A JSON Schema validator silently skips `format: date-time` unless format checking is enabled with its extra dependency. The invalid-timestamp row (INV-02) would then pass. Mitigation: the INV-02 test is written in the first hour of the build.
- Python packages can differ between arm64 and x86 machines, which can break the clean-machine launch. It is listed as a build risk and is checked in the planned clean-machine run (OPS-03).

## Related

- [02-architecture.md](../02-architecture.md): the technology stack and the runtime containers.
- [08-api.md](../08-api.md): the API conventions, input validation and the documented load-test path.
- [03-data-and-ingest.md](../03-data-and-ingest.md): schema validation in the ingest pipeline.
- [04-intelligence-roles.md](../04-intelligence-roles.md): the techniques the roles use.
- [16-build-plan.md](../16-build-plan.md): build risks and their order.
- [ADR-0001](0001-api-plus-stateless-intelligence-service.md): the two services built from the one image.
- [ADR-0003](0003-server-rendered-operator-ui.md): the server-rendered pages served by the same framework.
- [ADR-0008](0008-fixed-weights-transparent-impact-score.md): which techniques the roles use, and that no model is trained.
