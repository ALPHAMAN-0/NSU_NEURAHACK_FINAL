# Documentation index

> **Status:** Built (2026-12-04). The design below is implemented and tested. Results of the recorded run are in
> [`ops/evidence/`](../ops/evidence/) and are linked where a section asked for them; [15](15-requirements-traceability.md) maps every requirement to its tests and evidence.
> **Requirements source:** [`CLAUDE.md`](../CLAUDE.md). IDs in brackets, such as (AI-05), refer to it.

## What this folder is

These documents describe the planned design of the Water Loss & Leak Prioritization Command Platform for the NeuraHack 2026 final. They are written from the rules in [`CLAUDE.md`](../CLAUDE.md) and the files in [`Data_Pack/`](../Data_Pack/). Every requirement they cite carries its ID.

They are design documents. No code exists yet. Where a deliverable needs evidence from a running system (load-test results, logs, a clean-machine run), the document gives the method and marks the result as **Pending**.

The original problem statement is [`NeuraHack_2026___AI_Hackathon_Problem_Statement.pdf`](NeuraHack_2026___AI_Hackathon_Problem_Statement.pdf).

## Reading order

| # | Document | What it answers |
|---|---|---|
| 01 | [Problem and scope](01-problem-and-scope.md) | What problem is solved, for whom, what the platform must do and must never do, what is planned and what is deferred |
| 02 | [System architecture](02-architecture.md) | The ingest → roles → fusion → app → monitoring diagram, the containers, the modules, the data flow, the clock, the technology choices |
| 03 | [Data model and ingest](03-data-and-ingest.md) | What is stored, how files are validated, how the six invalid rows are rejected, how the data quirks are handled |
| 04 | [Intelligence roles](04-intelligence-roles.md) | The four roles, their methods, patterns, scores and confidence, and how they will be validated |
| 05 | [Fusion policy and ranking](05-fusion-and-ranking.md) | How the roles become one ranked queue, how conflict and missing data are handled, confidence and review, rank freeze, fallback ranker |
| 06 | [Case workflow and audit trail](06-case-workflow.md) | Cases, owners, transitions, human review, the audit log, the Scenario E closure path |
| 07 | [Operator application](07-operator-ui.md) | The pages, where each value on screen comes from, how uncertainty is shown, the Bangla alert sample |
| 08 | [API](08-api.md) | The operator API, the internal model-service API and the `nrwctl` command line |
| 09 | [Scenario replays and demo](09-scenarios-and-demo.md) | How scenarios A to E are replayed, what each must make the platform do, the demo sequence, the pre-demo checklist |
| 10 | [Resilience](10-resilience.md) | What happens when something fails and how the operator sees it |
| 11 | [Deployment, observability and load test](11-deployment-observability-load-test.md) | Planned setup and launch, health, logs and metrics, the load-test method, hygiene |
| 12 | [Data note](12-data-note.md) | How data is generated or added, the assumptions, the limitations |
| 13 | [Responsible-design note](13-responsible-design-note.md) | Human review boundaries, what the system never does, honesty about uncertainty, expected false positives |
| 14 | [Assumptions and limitations](14-assumptions-and-limitations.md) | Every interpretation, assumption, limitation and open question in one place |
| 15 | [Requirements traceability](15-requirements-traceability.md) | Every requirement ID in `CLAUDE.md` and where the design covers it |
| 16 | [Build plan](16-build-plan.md) | The build order for the 7 hours, the workstreams, the cut order, the risks |
| ADR | [Architecture decision records](adr/README.md) | The 15 design decisions, each with the alternatives that were rejected |

A new teammate should read 01, 02 and 16 first. A judge looking for a specific deliverable can use the table below.

## Required deliverables and where they are

The deliverable list is CLAUDE.md §15 (DLV-01 to DLV-14).

| ID | Deliverable | Where | State |
|---|---|---|---|
| DLV-01 | Working end-to-end application | Design in [02](02-architecture.md); build order in [16](16-build-plan.md) | Not built |
| DLV-02 | Setup and deployment instructions | [11](11-deployment-observability-load-test.md), section 1 | Planned steps written; verified run Pending |
| DLV-03 | Architecture diagram: ingest → roles → fusion → app → monitoring | [02](02-architecture.md), section 1 | Design |
| DLV-04 | Evidence for at least three intelligence roles and a validation approach | [04](04-intelligence-roles.md), sections 3 to 6 and 9 | Method written; results Pending |
| DLV-05 | Operator UI: queue, cases, explanations | [07](07-operator-ui.md) | Design |
| DLV-06 | Data note and responsible-design note | [12](12-data-note.md), [13](13-responsible-design-note.md) | Written as design; generator values Pending |
| DLV-07 | Observability evidence | [11](11-deployment-observability-load-test.md), sections 6 and 11 | Design; evidence Pending |
| DLV-08 | Resilience demonstration | [10](10-resilience.md), section 12 | Script written; demonstration Pending |
| DLV-09 | Load-test method and results | [11](11-deployment-observability-load-test.md), section 8 | Method written; results Pending |
| DLV-10 | Live demonstration ready | [09](09-scenarios-and-demo.md), sections 11 and 12 | Pending |
| DLV-11 | Automated ingest tests (recommended) | [03](03-data-and-ingest.md), section 13 | Planned |
| DLV-12 | Model and policy version in the API (recommended) | [08](08-api.md), [02](02-architecture.md) section 11 | Planned |
| DLV-13 | Case audit export (recommended) | [06](06-case-workflow.md) section 8, [08](08-api.md) | Planned |
| DLV-14 | Documentation of the operational challenges, architecture and data flow, assumptions, limitations and setup | [01](01-problem-and-scope.md), [02](02-architecture.md), [14](14-assumptions-and-limitations.md), [11](11-deployment-observability-load-test.md) | Written as design |

## Where each scored dimension is addressed

The weights are from CLAUDE.md §2.

| Dimension | Points | Documents |
|---|---|---|
| Intelligence and fusion | 25 | [04](04-intelligence-roles.md), [05](05-fusion-and-ranking.md) |
| Operator app and case workflow | 20 | [07](07-operator-ui.md), [06](06-case-workflow.md), [08](08-api.md) |
| Data ingest and scenarios | 15 | [03](03-data-and-ingest.md), [09](09-scenarios-and-demo.md), [12](12-data-note.md) |
| Resilience and safe behavior | 15 | [10](10-resilience.md), [13](13-responsible-design-note.md) |
| Deployment, observability and load test | 15 | [11](11-deployment-observability-load-test.md) |
| Documentation and problem understanding | 10 | [01](01-problem-and-scope.md), [02](02-architecture.md), [12](12-data-note.md), [14](14-assumptions-and-limitations.md), setup instructions in [11](11-deployment-observability-load-test.md) |

## How to read these documents

- An ID in brackets, such as (RES-06), points to one rule in `CLAUDE.md`. [15](15-requirements-traceability.md) lists all of them.
- **Decision** marks a design choice that `CLAUDE.md` leaves open. Each one links to its record in [adr/](adr/README.md). Every record has the status `proposed`: the team has not confirmed any of them yet.
- **Open** marks a point that still needs a human decision. They are collected in [14](14-assumptions-and-limitations.md), section 5.
- **Pending** marks a result that can only be recorded after the system is built and run.
- Numbers such as weights, thresholds and caps are initial values of policy version `policy-0.1.0`. They may be adjusted before the validation run, are then fixed, and are to be checked with the offline harness ([04](04-intelligence-roles.md), section 9). Any change made after seeing results will be recorded.

## What is still pending

| Item | Where it will be recorded |
|---|---|
| The system itself | [16](16-build-plan.md) gives the build order |
| Team confirmation of the 15 decisions | [adr/](adr/README.md) |
| The generated metrics history: seed, generator version, row checks | [12](12-data-note.md) |
| Validation results for the roles and the fusion policy | [04](04-intelligence-roles.md), section 9 |
| Load-test results | [11](11-deployment-observability-load-test.md), section 8 |
| Observability evidence and the clean-machine run | [11](11-deployment-observability-load-test.md), sections 5 and 11 |
| The live resilience demonstration | [10](10-resilience.md), section 12 |
| The pre-demo checklist | [09](09-scenarios-and-demo.md), section 12 |
| A native-speaker review of the Bangla alert wording | [07](07-operator-ui.md), section 10 |
