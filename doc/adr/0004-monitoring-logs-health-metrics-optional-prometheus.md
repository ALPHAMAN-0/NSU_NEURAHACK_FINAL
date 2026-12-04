# ADR-0004: Monitoring: logs, health and metrics always on; optional Prometheus profile

**Date**: 2026-12-04  
**Status**: proposed  
**Deciders**: Project team — proposed in the architecture design session, pending team confirmation

## Context

Requirement IDs in brackets refer to [`CLAUDE.md`](../../CLAUDE.md). The decision recorded here is implemented (2026-12-04); its status stays `proposed` until the team confirms it.

The minimum is health and logs or metrics for the API, ingest and intelligence workers (OPS-04), with fusion and case events logged (OPS-05). `CLAUDE.md` says that plain logs meet the minimum, and it recommends Prometheus/Grafana-style tooling as a SHOULD item (OPS-10). Observability evidence is a deliverable (DLV-07). The launch must work on a clean machine (OPS-03).

The question is how much monitoring tooling to put on the launch path.

## Decision

| Part | Content | When it runs |
|---|---|---|
| Always on | `GET /health`, JSON logs and a Prometheus-format `GET /metrics`, on both services | Every launch |
| Optional | A compose profile `obs` that starts Prometheus only | Only when the profile is selected |

The design has no Grafana.

## Alternatives Considered

### Alternative 1: Logs, health and metrics only
- **Pros**: Cheapest. Meets the minimum.
- **Cons**: No visual evidence.
- **Why not**: It leaves the recommended tooling (OPS-10) uncovered. An opt-in profile covers it without changing the default launch. The argument for this option is kept as guardrails (see Review input).

### Alternative 2: Prometheus and Grafana in the default launch
- **Pros**: None recorded.
- **Cons**: Two large image pulls and dashboard provisioning on the launch path.
- **Why not**: It puts the clean-machine launch (OPS-03) at risk for a SHOULD item.

### Alternative 3: Prometheus and Grafana behind a profile
- **Pros**: None recorded.
- **Cons**: Grafana adds an image and provisioning.
- **Why not**: Little gain. The graph page that Prometheus has built in is enough evidence.

## Review input

All three architecture proposals use a Prometheus-only profile. Two review voices choose an opt-in profile. One chooses logs and metrics only, and argues that an opt-in profile gets built, is never re-tested and is then documented as working.

Guardrails taken from this dissent:

1. Build the always-on part first.
2. Time-box the profile.
3. Run the profile once end to end and capture evidence.
4. Remove the profile from the repository if it does not work.
5. Label the monitoring box of the architecture diagram "logs + /health + /metrics".

## Consequences

### Positive
- The default launch stays lean.
- The SHOULD item (OPS-10) is still covered.

### Negative
- A second launch variant has to be tested.

### Risks
- The optional profile is documented but does not work. Mitigation: the guardrails above.

Note: the rubric line "latency and errors reported" is answered by the load-test report, not by a dashboard. See [ADR-0012](0012-locust-load-test-on-queue-endpoint.md).

## Related

- [11-deployment-observability-load-test.md](../11-deployment-observability-load-test.md): health, logs, metrics, the optional Prometheus profile and the evidence to capture.
- [02-architecture.md](../02-architecture.md): the monitoring stage of the architecture diagram.
- [10-resilience.md](../10-resilience.md): how each failure state stays visible in health, logs and metrics.
- [ADR-0012](0012-locust-load-test-on-queue-endpoint.md): the load test that reports latency and errors.
