# NRW Command Platform: documentation

The Water Loss & Leak Prioritization Command Platform is a decision-support platform for a city water utility's control
room. It ranks district metering areas (DMAs) for leak investigation from imperfect signals, shows the evidence behind
each rank, and keeps a person in charge of every case. It is built with Python 3.12, FastAPI, SQLite and Docker Compose.

## The five pillars

| # | Pillar | What it answers | Start here |
|---|--------|-----------------|------------|
| 1 | Docs as Code | How these docs are written, reviewed and kept current | [01-docs-as-code](01-docs-as-code/README.md) |
| 2 | arc42 | The whole architecture, in 12 standard sections | [02-arc42](02-arc42/README.md) |
| 3 | C4 model | Architecture diagrams: context, containers, components, code, deployment | [03-c4-model](03-c4-model/README.md) |
| 4 | ADR (MADR) | Why each significant technical decision was made | [doc/adr](../doc/adr/README.md) (the project's ADR folder, reused) |
| 5 | RTM | Requirement → design → code → test, and the gaps | [05-rtm](05-rtm/README.md) |

The ADR pillar uses the project's existing folder, [`doc/adr/`](../doc/adr/README.md), which holds ADR-0001 to ADR-0019.
No second ADR folder was created.

## Where to start

| You are… | Read |
|----------|------|
| New to the project | [arc42 §1 Introduction](02-arc42/01-introduction-and-goals.md), then [C4 Level 1](03-c4-model/01-system-context.md) and [Level 2](03-c4-model/02-container.md) |
| About to change the code | [Docs as Code guide](01-docs-as-code/README.md) and [ADR index](../doc/adr/README.md) |
| Reviewing or testing | [Traceability matrix](05-rtm/README.md) |
| Running or deploying it | [arc42 §7 Deployment view](02-arc42/07-deployment-view.md) and [C4 Deployment](03-c4-model/05-deployment.md) |
| Checking the data | [arc42 §8 Crosscutting concepts](02-arc42/08-crosscutting-concepts.md#validation) and the [data note](../doc/12-data-note.md) |

## Other documentation

The project's own design documents and files are not part of this docs folder. They are linked here and were not edited.

- [`README.md`](../README.md): quick start, scenarios and branches.
- [`CLAUDE.md`](../CLAUDE.md): the event rules and the requirement IDs (FN-, CAP-, NO-, DAT- and others) used in the RTM.
- [`doc/`](../doc/README.md): the detailed design documents, 01 to 16:
  - [01 problem and scope](../doc/01-problem-and-scope.md), [02 architecture](../doc/02-architecture.md),
    [03 data and ingest](../doc/03-data-and-ingest.md), [04 intelligence roles](../doc/04-intelligence-roles.md),
    [05 fusion and ranking](../doc/05-fusion-and-ranking.md), [06 case workflow](../doc/06-case-workflow.md),
    [07 operator UI](../doc/07-operator-ui.md), [08 API](../doc/08-api.md),
    [09 scenarios and demo](../doc/09-scenarios-and-demo.md), [10 resilience](../doc/10-resilience.md),
    [11 deployment, observability and load test](../doc/11-deployment-observability-load-test.md),
    [12 data note](../doc/12-data-note.md), [13 responsible design note](../doc/13-responsible-design-note.md),
    [14 assumptions and limitations](../doc/14-assumptions-and-limitations.md),
    [15 requirements traceability](../doc/15-requirements-traceability.md), [16 build plan](../doc/16-build-plan.md).
  - [Project overview (HTML)](../doc/project-overview.html) and the [problem statement (PDF)](../doc/NeuraHack_2026___AI_Hackathon_Problem_Statement.pdf).
- [`doc/adr/`](../doc/adr/README.md): the architecture decision records, ADR-0001 to ADR-0019, and the ADR template.
- [`Data_Pack/README.md`](../Data_Pack/README.md): units, metric conventions and the data pack inventory.
- [`ops/evidence/`](../ops/evidence/README.md): the raw output of the recorded run (launch, resilience, load test, ingest and scenario replays).

## Docs as code

These documents follow the rules in the [Docs as Code guide](01-docs-as-code/README.md). In short: they live in the
repository, they are Markdown with Mermaid diagrams, a change to the code and the docs that describe it goes in the same
commit (or pull request), an accepted ADR is never rewritten, and no secret or personal data appears in them.

## Status

| Generated | Commit | Scope |
|-----------|--------|-------|
| 2026-12-06 | `3739b17` | Whole repository. Earlier arc42, ADR and RTM files were migrated to the five-pillar layout |
