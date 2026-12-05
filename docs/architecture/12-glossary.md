# 12. Glossary

| Term | Meaning in this repository |
|---|---|
| Apparent loss | Inflow minus metered consumption for a day. A widening value can mean a leak. A negative value can mean a billing batch |
| As-of time (`as_of`) | The data clock: the latest event time in the stored data. Scoring uses it, not the wall clock |
| Audit event | An append-only record of a case action or an analyst review, with actor, time and versions |
| Baseline | The last 28 daily rows with exact `ok` flags, per DMA. Used for night-flow and loss comparisons |
| Billing artifact | A pattern where the metered reading rises but inflow does not. Not a leak |
| Case | One work order (or one opened DMA case) with an owner, a status and an audit history |
| Confidence | A number from 0 to 1 that the fused result is reliable. Capped by data problems and conflicts |
| Critical site | A hospital, clinic or school near a DMA. Used by the Impact role |
| CUSUM | Cumulative sum: a statistic that detects a drift from a baseline. Used by the Temporal role |
| DMA | District metering area. A zone with a meter on its inflow. Identifiers look like `DMA-GUL-014` |
| Demand surge | A rise in metered use and inflow together, with night flow flat. Usually heat. Not a leak |
| Epoch | A baseline generation. A reset starts a new epoch. History from earlier epochs is kept |
| Evidence card | The panel that shows the factors, role outputs, alternatives, disagreements and caveats for one DMA |
| Fallback ranker | The rules-only ranking used when the model service is down. Every item needs review |
| Fusion | The policy layer that combines the four role outputs for one DMA into one record |
| Fusion record | The stored result for one DMA in one snapshot. The queue, the card and the audit read from it |
| Gazetteer | The landmark table. Maps landmark names and aliases to DMAs |
| Intelligence service | The stateless service that runs the four roles |
| Night flow | The overnight minimum flow of a DMA, in kL per hour |
| NRW | Non-revenue water: water supplied but not billed. Includes leaks and metering loss |
| Policy file | `config/policy-0.1.0.yaml`. Every weight, threshold, cap and point value |
| Rank freeze | Holding a degraded DMA's score at the value it had at its freeze time |
| Read-only mode | The state in which writes are refused after repeated datastore errors. Reads still work |
| Recompute | One run of scoring, fusion, ordering and snapshot writing. Triggered by ingest, a replay, a reset, a refresh or the probe |
| Reason code | A short code for why a row or file was rejected, for example `invalid_timestamp` |
| Role | One of the four intelligence modules: Temporal, Hydraulic, Citizen, Impact |
| Row origin | The label that marks a row as starter, scenario, generated or uploaded |
| Snapshot | One complete ranked queue, with its ranker and reason |
| Work order | A maintenance or investigation item for a DMA. Stored as a case |
| UTC+6 | Bangladesh local time. Displayed beside UTC, never stored |
