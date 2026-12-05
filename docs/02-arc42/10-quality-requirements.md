# 10. Quality requirements

The quality goals in [§1](01-introduction-and-goals.md) are broken down here into a tree and into concrete scenarios.
Each scenario names the requirement it supports in the [RTM](../05-rtm/README.md#non-functional-requirements).

## Quality tree

```mermaid
flowchart TD
    q["Quality of the platform"]
    q --> a["Trustworthy ranking"]
    q --> b["Safe operation"]
    q --> c["Resilience"]
    q --> d["Performance and operability"]
    a --> a1["Explainable evidence"]
    a --> a2["Confidence capped for stale, late or conflicting data"]
    a --> a3["Reproducible: versions and deterministic order"]
    b --> b1["No automatic dispatch, billing or valve action"]
    b --> b2["Safe wording, no verdicts"]
    b --> b3["No PII in logs"]
    c --> c1["Queue served when the model service is down"]
    c --> c2["Bad rows rejected, good rows kept"]
    c --> c3["Read-only mode on datastore failure"]
    d --> d1["Queue latency under modest load"]
    d --> d2["One-command launch and health checks"]
```

## Quality scenarios

Each scenario reads as source, stimulus and response. The measure is a value from the recorded run only where the project
states one. Otherwise it says `Target not defined`.

| ID | Quality | Scenario | Measure | Related requirement |
|----|---------|----------|---------|---------------------|
| QS-01 | Resilience | Model service stopped during normal operation → the queue stays served, with a fallback banner and every item needs review | Fallback engaged about 7 seconds after the stop (recorded run) | [NFR-06](../05-rtm/README.md#non-functional-requirements), [FR-12](../05-rtm/README.md#functional-requirements) |
| QS-02 | Resilience | Model service restarts while the fallback is in use → fusion returns once the probe confirms the service is up | Fusion back about 10 seconds after the restart (recorded run) | [NFR-06](../05-rtm/README.md#non-functional-requirements) |
| QS-03 | Resilience | One role disabled (demo setting) → the other roles are fused and the gap is shown on every item | Target not defined. The gap is listed in the health response and on items | [FR-09](../05-rtm/README.md#functional-requirements) |
| QS-04 | Data quality | Invalid file with six bad rows → six rows rejected with reason codes, none accepted, no recompute | Counts and reason codes in the response | [FR-02](../05-rtm/README.md#functional-requirements) |
| QS-05 | Trust | Stale or offline pressure feed (Scenario C) → that DMA's confidence is capped, its rank is frozen, the other DMAs are unchanged | Caps: 0.60 for stale, 0.40 for offline (`config/policy-0.1.0.yaml`) | [FR-11](../05-rtm/README.md#functional-requirements) |
| QS-06 | Safety | Reports spike while metrics stay flat (Scenario B) → verification first, confidence capped, review required | Conflict cap 0.55 (`config/policy-0.1.0.yaml`) | [FR-10](../05-rtm/README.md#functional-requirements) |
| QS-07 | Safety | Any attempt to dispatch automatically | No automatic dispatch code path exists; a test checks it | [FR-23](../05-rtm/README.md#functional-requirements) |
| QS-08 | Performance | Queue read at 10, 25 and 50 concurrent users, 60 seconds each | p95 12.5 ms, 15.2 ms and 13.9 ms; zero errors (recorded run) | [NFR-02](../05-rtm/README.md#non-functional-requirements) |
| QS-09 | Operability | Clean machine, one command → both services healthy and data loaded on first start | Time to healthy in the recorded run ([ops/evidence/run/03-time-to-healthy.txt](../../ops/evidence/run/03-time-to-healthy.txt)) | [NFR-03](../05-rtm/README.md#non-functional-requirements), OPS-03 |
| QS-10 | Traceability | Any ranking is read later → the policy and model versions are shown | Versions present on each record. Target not defined | [NFR-10](../05-rtm/README.md#non-functional-requirements) |

## Notes on the measures

- QS-01, QS-02, QS-08 and QS-09 come from one recorded run at commit `1df8b97` (2026-12-04), in `ops/evidence/`. Since
  that commit, six UI template and style files under `nrw/api/` have changed. The load test calls the JSON queue endpoint,
  not the HTML pages. The figures are not guarantees; a rerun can differ.
- QS-05 and QS-06 are policy values from `config/policy-0.1.0.yaml`, which the header calls "Initial values, not validated
  values" (see [§11](11-risks-and-technical-debt.md)).

**Evidence:** `config/policy-0.1.0.yaml`, `ops/evidence/loadtest/steps.md`, `ops/evidence/resilience/`,
`ops/evidence/ingest/`, `ops/evidence/run/`, `tests/test_scenarios.py`, `tests/test_api.py`, `tests/test_roles.py`
