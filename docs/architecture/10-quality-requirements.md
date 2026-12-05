# 10. Quality requirements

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

| Quality | Stimulus | Environment | Expected response | Measure | Evidence |
|---|---|---|---|---|---|
| Resilience | The model service is stopped | Normal operation | The queue stays served. Fallback banner. Every item needs review | Fallback engaged after about 7 seconds in the recorded run | [README](../../README.md) evidence table, [../../ops/evidence/resilience/](../../ops/evidence/resilience/) |
| Resilience | The model service restarts | Fallback in use | Fusion returns after the probe confirms the service is up | Fusion back about 10 seconds after restart in the recorded run | same |
| Resilience | One role is disabled | Demo setting | The other roles are fused. The gap is shown on every item | Gap listed in the health response and on items | `tests/test_roles.py` |
| Data quality | An invalid file with six bad rows | Ingest | Six rows rejected with reason codes, none accepted, no recompute | Counts and reason codes in the response | `tests/test_ingest.py`, [../../ops/evidence/ingest/](../../ops/evidence/ingest/) |
| Trust | A stale or offline pressure feed | Scenario C replay | That DMA's confidence is capped, its rank is frozen, and the other DMAs are unchanged | Caps 0.60 for stale, 0.40 for offline | `tests/test_scenarios.py` |
| Safety | Reports spike while metrics stay flat | Scenario B replay | Verification first, confidence capped at 0.55, review required | Conflict cap | `tests/test_scenarios.py` |
| Safety | Any attempt to dispatch automatically | Code path | No such path exists | Test finds no automatic dispatch code | `tests/test_api.py` |
| Performance | Queue read at 10, 25 and 50 concurrent users for 60 seconds each | Recorded run | Latency and error counts reported. No errors in the recorded run | p95 12.5, 15.2 and 13.9 ms in the recorded run | [../../ops/evidence/loadtest/steps.md](../../ops/evidence/loadtest/steps.md) |
| Operability | Clean machine, one command | Docker host | Both services healthy, data loaded on first start | Time to healthy in the recorded run | [../../ops/evidence/run/03-time-to-healthy.txt](../../ops/evidence/run/03-time-to-healthy.txt) |
| Traceability | Any ranking is read later | Any time | The policy and model versions are shown | Versions present on each record | `tests/test_skeleton.py` |

The latency and resilience numbers are from one recorded run (2026-12-04). They are not guarantees. A rerun can differ.
