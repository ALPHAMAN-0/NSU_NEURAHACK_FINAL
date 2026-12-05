# arc42: architecture of the NRW Command Platform

The NRW Command Platform is a decision-support platform for the control room of a city water utility. It reads
imperfect signals (DMA metrics, pressure feed status, work orders, citizen reports) and ranks where a crew should
investigate water loss first. Four intelligence roles (Temporal, Hydraulic, Citizen and Impact) score each DMA. A fusion
policy combines them into one ranked queue, with a confidence value and a review flag. Staff handle each item as a case
with an owner and an audit trail. Two services run from one Docker image: the **API Service** (ingest, fusion, UI, cases)
and the stateless **Intelligence Service** (the four roles). Data is kept in one SQLite file.

This folder follows the arc42 template, one file per section. It summarises the system for this project. The detailed
design is in the project's `doc/` folder, and each section links to it. The diagrams are in
[03-c4-model](../03-c4-model/README.md). The decisions are in [doc/adr](../../doc/adr/README.md), which is the project's
own ADR folder.

| § | Section | Summary |
|---|---|---|
| 1 | [01-introduction-and-goals.md](01-introduction-and-goals.md) | Purpose, key features, five quality goals, stakeholders by role |
| 2 | [02-architecture-constraints.md](02-architecture-constraints.md) | Technical constraints (Python 3.12, CPU only, one SQLite writer, no network at run time), organisational and conventions |
| 3 | [03-context-and-scope.md](03-context-and-scope.md) | Business partners, technical interfaces, scope and what is out of scope |
| 4 | [04-solution-strategy.md](04-solution-strategy.md) | The main technology and structure choices, each linked to its ADR |
| 5 | [05-building-block-view.md](05-building-block-view.md) | The stages, the API Service and Intelligence Service blocks, and their source paths |
| 6 | [06-runtime-view.md](06-runtime-view.md) | Four run-time scenarios: queue read, ingest and recompute, model outage, case transition |
| 7 | [07-deployment-view.md](07-deployment-view.md) | Docker Compose services, ports, volumes, environment variable names |
| 8 | [08-crosscutting-concepts.md](08-crosscutting-concepts.md) | Roles, validation, errors, logging, metrics and health, persistence, time, versions, wording |
| 9 | [09-architecture-decisions.md](09-architecture-decisions.md) | Table of every ADR in `doc/adr/` |
| 10 | [10-quality-requirements.md](10-quality-requirements.md) | Quality tree and concrete quality scenarios with their recorded measures |
| 11 | [11-risks-and-technical-debt.md](11-risks-and-technical-debt.md) | Real risks and debt seen in the code, with mitigations |
| 12 | [12-glossary.md](12-glossary.md) | Domain, technical and documentation terms |

## Quick tour

For a ten-minute overview, read §1 (what it is for), then §3 and §4 (context and the main choices), then §5 (the
building blocks). The C4 pages [Level 1](../03-c4-model/01-system-context.md) and
[Level 2](../03-c4-model/02-container.md) show the same structure as pictures.

The requirements and their tests are in the [requirements traceability matrix](../05-rtm/README.md). The docs index is
[../README.md](../README.md).

**Evidence:** `docs/02-arc42/`, `README.md`, `doc/README.md`
