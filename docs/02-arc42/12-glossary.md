# 12. Glossary

Terms are sorted alphabetically. Domain terms come from the code and the event rules in `CLAUDE.md`. The last rows
explain the documentation terms.

| Term | Meaning in this repository |
|---|---|
| ADR | Architecture decision record. One file per significant decision, in `doc/adr/` |
| API Service | The container that ingests files, recomputes the snapshot, serves the operator UI and the JSON API, and runs case transitions |
| Apparent loss | Inflow minus metered consumption for a day (`inflow_kl - metered_consumption_kl`). A widening value can mean a leak. A negative value can mean a billing batch |
| arc42 | The 12-section template for architecture documentation. Used in this folder, [§1 to §12](README.md) |
| As-of time (`as_of`) | The data clock: the latest event time in the stored data. Scoring uses it, not the wall clock |
| Audit event | An append-only record of a case action or an analyst review, with actor, time and versions |
| Baseline | The last 28 daily rows with exact `ok` flags, per DMA. Used for night-flow and loss comparisons |
| Billing artifact | A pattern where the metered reading rises but inflow does not. Not a leak |
| C4 model | The architecture diagrams at four zoom levels (context, container, component, code), plus deployment. See [the C4 pages](../03-c4-model/README.md) |
| Case | One work order (or one opened DMA case) with an owner, a status and an audit history |
| Confidence | A number from 0 to 1 that the fused result is reliable. Capped by data problems and conflicts |
| Critical site | A hospital, clinic or school near a DMA. Used by the Impact role |
| CUSUM | Cumulative sum: a statistic that detects a drift from a baseline. Used by the Temporal role |
| Data_Pack | The folder of synthetic input files: schemas, samples, scenario replays and a README with the units |
| Demand surge | A rise in metered use and inflow together, with night flow flat. Usually heat. Not a leak |
| DMA | District metering area. A zone with a meter on its inflow. Identifiers look like `DMA-GUL-014` |
| Epoch | A baseline generation. A reset starts a new epoch. History from earlier epochs is kept |
| Evidence card | The panel that shows the factors, role outputs, alternatives, disagreements and caveats for one DMA |
| Fallback ranker | The rules-only ranking used when the Intelligence Service is down. Every item needs review |
| Fusion | The policy layer that combines the four role outputs for one DMA into one record |
| Fusion record | The stored result for one DMA in one snapshot. The queue, the card and the audit read from it |
| Gazetteer | The landmark table (`landmark_gazetteer.csv`). Maps landmark names and aliases to DMAs |
| Intelligence Service | The stateless container that runs the four roles behind `POST /v1/score` |
| MADR | Markdown Architectural Decision Records, the ADR template used by the project |
| Night flow | The overnight minimum flow of a DMA, in kL per hour |
| NRW | Non-revenue water: water supplied but not billed. Includes leaks and metering loss |
| Policy file | `config/policy-0.1.0.yaml`. Every weight, threshold, cap and point value |
| Rank freeze | Holding a degraded DMA's score at the value it had at its freeze time |
| Read-only mode | The state in which writes are refused after repeated datastore errors. Reads still work |
| Reason code | A short code for why a row or file was rejected, for example `invalid_timestamp` |
| Recompute | One run of scoring, fusion, ordering and snapshot writing. Triggered by ingest, a replay, a reset, a refresh or the probe |
| Role | One of the four intelligence modules: Temporal, Hydraulic, Citizen, Impact |
| RTM | Requirements traceability matrix: requirement, design, code, test and status. See the [RTM](../05-rtm/README.md) |
| Row origin | The label that marks a row as starter, scenario, generated or uploaded |
| Snapshot | One complete ranked queue, with its ranker and reason |
| UTC+6 | Bangladesh local time. Displayed beside UTC, never stored |
| Work order | A maintenance or investigation item for a DMA. Stored as a case |

**Evidence:** `CLAUDE.md`, `Data_Pack/README.md`, `config/policy-0.1.0.yaml`, `nrw/contracts/fusion_record.py`,
`nrw/cases/transitions.py`
