# 11. Risks and technical debt

Each item was seen in the code or in the design documents, and each has a suggested mitigation. The list is ordered by
priority within each table.

## Risks

| ID | Risk | Evidence | Mitigation |
|----|------|----------|------------|
| R-01 | No authentication. Anyone who can reach the port can change cases and upload files | No auth code in `nrw/`. [ADR-0013](../../doc/adr/0013-no-authentication-role-switch.md) | Keep the ports on 127.0.0.1. Add authentication before any shared deployment |
| R-02 | One SQLite writer. A second `api` process would cause lock errors and break the in-memory snapshot | [ADR-0002](../../doc/adr/0002-sqlite-datastore-single-api-process.md) | Keep one worker. Revisit the store if more processes are needed |
| R-03 | Thresholds and weights are initial values, not validated on real data | Header of `config/policy-0.1.0.yaml`: "Initial values, not validated values" | Run `tools/validate_offline.py`. Bump `policy_version` for each change, and record the reason |
| R-04 | Synthetic data only. Baselines are short and partly generated | [doc/12-data-note.md](../../doc/12-data-note.md), RDM-12 | Keep the `row_origin` label. Do not use the output for real decisions |
| R-05 | Citizen role: a keyword list and a landmark list. Vague or new landmarks may be missed or wrongly matched | `nrw/intelligence/roles/citizen.py`, [ADR-0008](../../doc/adr/0008-fixed-weights-transparent-impact-score.md) | Vague locations go to review, not to a guessed DMA. Extend the gazetteer |
| R-06 | The Bangla alert is marked for native-speaker review, and that review is not recorded | Module docstring of `nrw/fusion/alert_bn.py` (review marker OQ-08) | Get a native-speaker review and record it in the data note |
| R-07 | Fallback and fusion use different point scales. One snapshot can hold both when fusion fails for a single DMA | `max_score` 100 in the fallback section, fusion weights between 0 and 1 | Show the ranker on each item. Consider one scale in a later version (inferred) |
| R-08 | The SLA hours shown are as supplied at ingest. They do not count down as the data clock moves | [doc/05-fusion-and-ranking.md](../../doc/05-fusion-and-ranking.md), section 7 (marked Open) | Document it, or count down from the data clock |
| R-09 | The design documents claim 243 tests. A static count of test functions in `tests/` gives 155. The difference may be parametrised cases. Tests were not run for this documentation | `doc/README.md` and `tests/` | Rerun the tests and update the claim |
| R-10 | Base image pinned by tag, not digest. Dependencies pinned for direct packages only | `Dockerfile`, `requirements.txt` | Pin the digest. Add a lock file with transitive dependencies (inferred) |

## Technical debt

| ID | Debt | Where | Suggested action |
|----|------|-------|------------------|
| D-01 | Read-only mode ends by a trial write only. Leaving read-only mode does not trigger a recompute. The operator must run refresh | [doc/10-resilience.md](../../doc/10-resilience.md), section 6.2 (marked Open) | Trigger a recompute when read-only mode ends |
| D-02 | The design documents mix planned and built wording. Many say "will" for things already built | `doc/03-data-and-ingest.md` opens with "describes the planned" | Update the wording in the next documentation pass. Do not edit the files in place without a review |
| D-03 | Read-only mode: the queue cannot show case details if the store is unreadable at all | [doc/10-resilience.md](../../doc/10-resilience.md), section 8 (marked Open) | Decide what the queue shows in that state |
| D-04 | The README branch table lists `one`, `two` and `three` without a purpose | `README.md`, Branches section | Describe each branch or remove the table |
| D-05 | No continuous integration. The repository has no workflow folder, so the tests and the checks run only when someone runs them by hand | Repository root (no `.github/` folder) | Add a workflow that runs `tests/` and the docs checker on each change (inferred) |
| D-06 | The project's ADR index intro says it "lists all 15 records". The folder holds 19 | `doc/adr/README.md` | Update the intro in the project's own ADR index (not changed by this documentation) |

**Evidence:** `config/policy-0.1.0.yaml`, `nrw/`, `tests/`, `doc/README.md`, `doc/adr/README.md`, `Dockerfile`,
`requirements.txt`, `README.md`
