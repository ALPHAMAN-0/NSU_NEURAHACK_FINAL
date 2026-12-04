# Documentation index

> **Status:** Built (2026-12-04). The design below is implemented and tested. Results of the recorded run are in
> [`ops/evidence/`](../ops/evidence/) and are linked where a section asked for them; [15](15-requirements-traceability.md) maps every requirement to its tests and evidence.
> **Requirements source:** [`CLAUDE.md`](../CLAUDE.md). IDs in brackets, such as (AI-05), refer to it.

## What this folder is

These documents describe the design of the Water Loss & Leak Prioritization Command Platform for the NeuraHack 2026 final. They are written from the rules in [`CLAUDE.md`](../CLAUDE.md) and the files in [`Data_Pack/`](../Data_Pack/). Every requirement they cite carries its ID.

They were written as design documents before the build. The system is now built as designed and tested (243 automated tests). Where a deliverable needs evidence from a running system (load-test results, logs, resilience drills), the document gives the method and the result of the recorded run of 2026-12-04, with a link to the raw output in [`ops/evidence/`](../ops/evidence/). A result that no run has produced is still marked **Pending** or "not run".

The original problem statement is [`NeuraHack_2026___AI_Hackathon_Problem_Statement.pdf`](NeuraHack_2026___AI_Hackathon_Problem_Statement.pdf).

## Reading order

| # | Document | What it answers |
|---|---|---|
| 01 | [Problem and scope](01-problem-and-scope.md) | What problem is solved, for whom, what the platform must do and must never do, what is planned and what is deferred |
| 02 | [System architecture](02-architecture.md) | The ingest → roles → fusion → app → monitoring diagram, the containers, the modules, the data flow, the clock, the technology choices |
| 03 | [Data model and ingest](03-data-and-ingest.md) | What is stored, how files are validated, how the six invalid rows are rejected, how the data quirks are handled |
| 04 | [Intelligence roles](04-intelligence-roles.md) | The four roles, their methods, patterns, scores and confidence, and how they are validated |
| 05 | [Fusion policy and ranking](05-fusion-and-ranking.md) | How the roles become one ranked queue, how conflict and missing data are handled, confidence and review, rank freeze, fallback ranker |
| 06 | [Case workflow and audit trail](06-case-workflow.md) | Cases, owners, transitions, human review, the audit log, the Scenario E closure path |
| 07 | [Operator application](07-operator-ui.md) | The pages, where each value on screen comes from, how uncertainty is shown, the Bangla alert sample |
| 08 | [API](08-api.md) | The operator API, the internal model-service API and the `nrwctl` command line |
| 09 | [Scenario replays and demo](09-scenarios-and-demo.md) | How scenarios A to E are replayed, what each must make the platform do, the demo sequence, the pre-demo checklist |
| 10 | [Resilience](10-resilience.md) | What happens when something fails and how the operator sees it |
| 11 | [Deployment, observability and load test](11-deployment-observability-load-test.md) | Setup and launch, health, logs and metrics, the load-test method and results, hygiene |
| 12 | [Data note](12-data-note.md) | How data is generated or added, the assumptions, the limitations |
| 13 | [Responsible-design note](13-responsible-design-note.md) | Human review boundaries, what the system never does, honesty about uncertainty, expected false positives |
| 14 | [Assumptions and limitations](14-assumptions-and-limitations.md) | Every interpretation, assumption, limitation and open question in one place |
| 15 | [Requirements traceability](15-requirements-traceability.md) | Every requirement ID in `CLAUDE.md`, the tests that check it and the evidence that shows it |
| 16 | [Build plan](16-build-plan.md) | The build order for the 7 hours, the workstreams, the cut order, the risks, and what actually happened |
| ADR | [Architecture decision records](adr/README.md) | The 15 design decisions, each with the alternatives that were rejected |

A new teammate should read 01, 02 and 16 first. A judge looking for a specific deliverable can use the table below.

## Required deliverables and where they are

The deliverable list is CLAUDE.md §15 (DLV-01 to DLV-14).

| ID | Deliverable | Where | State |
|---|---|---|---|
| DLV-01 | Working end-to-end application | [02](02-architecture.md); the root [README](../README.md) | Built; recorded run in [`ops/evidence/`](../ops/evidence/) |
| DLV-02 | Setup and deployment instructions | [11](11-deployment-observability-load-test.md), section 1; the root [README](../README.md) | Written and run on the build machine from an empty volume; a second, clean machine not yet run (PDC-09) |
| DLV-03 | Architecture diagram: ingest → roles → fusion → app → monitoring | [02](02-architecture.md), section 1 | Written; checked against the build ([02](02-architecture.md)) |
| DLV-04 | Evidence for at least three intelligence roles and a validation approach | [04](04-intelligence-roles.md), sections 3 to 6 and 9 | Built; results in [validation](../ops/evidence/validation/validation.md) |
| DLV-05 | Operator UI: queue, cases, explanations | [07](07-operator-ui.md) | Built; rendered pages saved in [`ops/evidence/`](../ops/evidence/) |
| DLV-06 | Data note and responsible-design note | [12](12-data-note.md), [13](13-responsible-design-note.md) | Written, with the generator values and check results |
| DLV-07 | Observability evidence | [11](11-deployment-observability-load-test.md), sections 6 and 11 | Recorded: [`health/`](../ops/evidence/health/), [`metrics/`](../ops/evidence/metrics/), [`logs/`](../ops/evidence/logs/) |
| DLV-08 | Resilience demonstration | [10](10-resilience.md), section 12 | Recorded: [`resilience/`](../ops/evidence/resilience/) |
| DLV-09 | Load-test method and results | [11](11-deployment-observability-load-test.md), section 8 | Recorded: [steps](../ops/evidence/loadtest/steps.md) |
| DLV-10 | Live demonstration ready | [09](09-scenarios-and-demo.md), sections 11 and 12 | Demo sequence recorded by `ops/evidence/capture.sh`; a rehearsal in a browser is not recorded |
| DLV-11 | Automated ingest tests (recommended) | [03](03-data-and-ingest.md), section 13 | Built (`tests/test_ingest.py`) |
| DLV-12 | Model and policy version in the API (recommended) | [08](08-api.md), [02](02-architecture.md) section 11 | Built: `GET /api/v1/version` |
| DLV-13 | Case audit export (recommended) | [06](06-case-workflow.md) section 8, [08](08-api.md) | Built: CSV, all cases or one |
| DLV-14 | Documentation of the operational challenges, architecture and data flow, assumptions, limitations and setup | [01](01-problem-and-scope.md), [02](02-architecture.md), [14](14-assumptions-and-limitations.md), [11](11-deployment-observability-load-test.md) | Written; updated with the build and the recorded run |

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
- **Pending** marks a result that no run has produced yet. Results from the recorded run say "recorded run, 2026-12-04" and link the raw file.
- Numbers such as weights, thresholds and caps are values of policy version `policy-0.1.0` in `config/policy-0.1.0.yaml`. They were fixed before the validation run and checked with the offline harness ([04](04-intelligence-roles.md), section 9). Any later change gets a new policy version.

## What is still pending

| Item | Where it will be recorded |
|---|---|
| Team confirmation of the 15 decisions | [adr/](adr/README.md) |
| The launch on a second, clean machine (PDC-09) | [11](11-deployment-observability-load-test.md) |
| A rehearsal of the demo in a browser | [09](09-scenarios-and-demo.md), sections 11 and 12 |
| A native-speaker review of the Bangla alert wording | [07](07-operator-ui.md), section 10; [14](14-assumptions-and-limitations.md) OQ-08 |
| The CI workflow (OPS-10, a SHOULD; not built) | [14](14-assumptions-and-limitations.md), section 6.2 |
