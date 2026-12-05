# ADR-0016: Docker Compose launch with one image for both services

**Date**: 2026-12-04  
**Status**: proposed  
**Deciders**: Project team — proposed in the architecture design session, pending team confirmation  
**Backfilled**: yes, reconstructed from the code on 2026-12-05. The original decision date is unknown; the date above is the date of the earliest evidence (the design documents in `doc/` are dated 2026-12-04).

## Context

The stack must start with one command on a clean machine (OPS-01, OPS-03), and it must need no secrets (OPS-07). It has two services that must start and stop separately: `api` and `intelligence`. The model service is stopped live in the failure demo (RES-01). Two optional parts sit beside them: a Prometheus profile (ADR 0004) and a Locust load-test run (ADR 0012). The build has a fixed time budget (EVT-01).

## Decision

We launch the stack with Docker Compose (`docker-compose.yml`). One Dockerfile builds one image, the `app` target, and both services run from it with different start commands. The optional parts are compose profiles: `obs` for Prometheus and `loadtest` for a separate `loadtest` target that adds Locust to the same image.

## Alternatives Considered

### Alternative 1: Kubernetes manifests or a Helm chart
- **Pros**: Closer to a production deployment. Scaling and probes are built in.
- **Cons**: Extra tooling on the launch path. A cluster is needed for a demo on one laptop.
- **Why not**: Kubernetes is not planned in the design ([doc/11](../../doc/11-deployment-observability-load-test.md), section 1.2). OPS-01 names compose as an accepted launch path.

### Alternative 2: One image per service
- **Pros**: Each image holds only what its service needs.
- **Cons**: Two build definitions that can drift. Both services import the same shared packages (`nrw/common`, `nrw/contracts`) and read the same policy file.
- **Why not**: One image avoids version skew between the two services (inferred).

### Alternative 3: Host Python virtual environments, no containers
- **Pros**: No Docker needed. Shortest edit cycle.
- **Cons**: Depends on the host Python version. `pyproject.toml` requires Python 3.12 or later. Each judge or reviewer must set up the environment by hand.
- **Why not**: The launch must work on a clean machine (OPS-03). The README keeps a virtual environment only for running the tests.

## Consequences

### Positive
- One build and one command. The model service can be stopped alone with `docker compose stop intelligence`.
- The optional profiles cost nothing when they are not used.
- The image runs as a non-root user (uid 10001), as the `Dockerfile` shows.

### Negative
- Docker with the Compose plugin is a prerequisite. The first build needs internet access.
- Both services get every dependency, including the one that only the other service uses.

### Risks
- Drift: a service-only dependency added to the shared requirements file. Mitigation: the import rule that keeps the operator side away from the role code is tested (`tests/test_fusion.py`).
- The base image is pinned by tag (`python:3.12-slim`), not by digest (inferred). Mitigation: pin the digest before a long-lived deployment.

**Revisit when**: the stack must run on a cluster, or the two services need separate release cycles.

## Related

- [11 deployment, observability and load test](../../doc/11-deployment-observability-load-test.md): launch and profiles.
- [02 system architecture](../../doc/02-architecture.md): runtime containers and the one-image rule.
- [ADR-0001](0001-api-plus-stateless-intelligence-service.md): why there are two services.
- [ADR-0004](0004-monitoring-logs-health-metrics-optional-prometheus.md): the optional Prometheus profile.
- [ADR-0007](0007-python-fastapi-backend.md): the runtime in the image.
- [ADR-0012](0012-locust-load-test-on-queue-endpoint.md): the load-test profile.
