# Architecture (arc42)

This folder follows the arc42 template, one file per section. It summarises the system. The detailed design is in
the `doc/` folder and each section links to it.

The system is a decision-support platform for a city water utility's control room. It reads imperfect signals (DMA
metrics, pressure feeds, work orders, citizen reports). Four intelligence roles score each DMA: Temporal, Hydraulic,
Citizen and Impact. A fusion policy combines them into one ranked queue with confidence and a review flag. Staff
handle each item as a case with an owner and an audit trail. Two services run from one image: `api` (ingest, fusion,
UI, cases) and a stateless `intelligence` service (the four roles). Data is in one SQLite file.

| Section | File | Content |
|---|---|---|
| 1 | [01-introduction-and-goals.md](01-introduction-and-goals.md) | Purpose, features, quality goals, stakeholders |
| 2 | [02-architecture-constraints.md](02-architecture-constraints.md) | Technical, organisational and convention constraints |
| 3 | [03-context-and-scope.md](03-context-and-scope.md) | Business and technical context, context diagram |
| 4 | [04-solution-strategy.md](04-solution-strategy.md) | Key technology and structure choices, each linked to its ADR |
| 5 | [05-building-block-view.md](05-building-block-view.md) | Level 1 and level 2 building blocks |
| 6 | [06-runtime-view.md](06-runtime-view.md) | Four main scenarios as sequence diagrams |
| 7 | [07-deployment-view.md](07-deployment-view.md) | Docker Compose services, ports, volumes, settings |
| 8 | [08-crosscutting-concepts.md](08-crosscutting-concepts.md) | Auth, validation, errors, logging, persistence, time, wording |
| 9 | [09-architecture-decisions.md](09-architecture-decisions.md) | Table linking every ADR in the `doc/adr/` folder |
| 10 | [10-quality-requirements.md](10-quality-requirements.md) | Quality tree and concrete quality scenarios |
| 11 | [11-risks-and-technical-debt.md](11-risks-and-technical-debt.md) | Real risks seen in the code, with mitigations |
| 12 | [12-glossary.md](12-glossary.md) | Domain and technical terms |

Requirements and their tests are in the [traceability matrix](../requirements/traceability-matrix.md). The docs index
is [../README.md](../README.md).
