# 1. Introduction and goals

## Purpose

The platform helps the operations centre of a city water utility decide which district metering area (DMA) to
investigate first for water loss. Loss here means water that enters a zone but is not billed. Crews are few, and the
signals are imperfect and sometimes contradict each other. The platform ranks the work, shows the evidence behind each
item, states how sure it is, and keeps a person in charge of every case. It does not dispatch crews, change bills or
control valves. Sources: [../../README.md](../../README.md), [../../doc/01-problem-and-scope.md](../../doc/01-problem-and-scope.md).

All data in the repository is synthetic. Zone codes such as `GUL` are not real places.

## Key features

- Ingest of the Data_Pack files, validated against their schemas. Bad rows are rejected with a reason code and logged.
- Four intelligence roles that all affect the rank: Temporal (night flow and apparent loss against each DMA's own
  baseline), Hydraulic (pressure events and work-order age), Citizen (Bangla, English and Banglish reports, located and
  de-duplicated) and Impact (critical sites, population, loss band, SLA).
- A fusion policy with fixed, documented weights. It caps confidence for stale, offline, conflicting or late data and
  sets `review_required`.
- A rules-only fallback ranker when the model service is down.
- An operator UI: ranked queue, evidence card, map, ingest page and case pages. A JSON API sits under the same service
  functions.
- Case workflow (assign, acknowledge, escalate, close) with an append-only audit history and CSV export.
- Scenario replay (A to E and a restore file) from a command-line tool or the API, idempotent so scenarios can be
  stacked on one baseline.
- Health, JSON logs and Prometheus metrics on both services. A load test on the queue endpoint.

## Quality goals

| Priority | Goal | What it means here | Source |
|---|---|---|---|
| 1 | Explainable | Every item shows its evidence, alternatives, disagreements and what humans must still decide | CAP-07, CAP-12, EXP-01 to EXP-04 |
| 2 | Human in control | No automatic dispatch, billing change or valve action. Low confidence goes to review | NO-02, NO-03, NO-05, CASE-05 |
| 3 | Honest about uncertainty | Stale, late or conflicting data lowers confidence per DMA. The UI shows timestamps and a freeze time | FN-04, CAP-10, CAP-17, RES-06 |
| 4 | Keeps working when parts fail | The queue is served during a model outage, with a visible banner. Ingest rejects bad rows and keeps going | CAP-08, RES-01, RES-02 |
| 5 | Reproducible run | One command starts the stack on a clean machine. Versions appear in every record | OPS-01, OPS-03, DLV-12 |

## Stakeholders

| Stakeholder | Interest | Source |
|---|---|---|
| Control room coordinator | Ranked priorities, confidence, assigning cases | [../../doc/01-problem-and-scope.md](../../doc/01-problem-and-scope.md), `nrw/cases/transitions.py` (role names) |
| Crew lead (day and night) | Why a site is ranked, what to check, status updates | same |
| NRW analyst | Validating signals, marking false positives with a reason | same |
| Utility management and the field crews | Indirect: they act on the queue, and they are not users of the app (inferred) | (inferred) |
| Competition judges | Run the demo, replay scenarios B and C, read the documents and evidence | [../../doc/09-scenarios-and-demo.md](../../doc/09-scenarios-and-demo.md) |
| Maintainers | Build, test, deploy and extend the code | [../../README.md](../../README.md) |
