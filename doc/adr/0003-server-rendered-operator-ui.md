# ADR-0003: Server-rendered operator UI

**Date**: 2026-12-04  
**Status**: proposed  
**Deciders**: Project team — proposed in the architecture design session, pending team confirmation

## Context

Requirement IDs in brackets refer to [`CLAUDE.md`](../../CLAUDE.md). The decision recorded here is implemented (2026-12-04); its status stays `proposed` until the team confirms it.

A working operator-facing UI is mandatory (FN-06), and a submission by notebook alone is not allowed (NO-12). The operator app and case workflow carry 20 of the 100 points.

The UI has to show:

| What | Requirement |
|---|---|
| The ranked queue with explicit ranking factors | (FN-03) |
| The evidence card: high-impact items open to inspection | (EXP-01) |
| Where signals disagree | (EXP-02) |
| The alternatives considered | (EXP-03) |
| What humans still have to decide | (EXP-04) |
| Freshness badges, the case workflow with audit, the analyst review, a role switch | see [07-operator-ui.md](../07-operator-ui.md) |
| Ward context and a Bangla alert sample (both recommended) | (FN-09), (FN-11) |

The UI must also start with the rest of the system on a clean machine (OPS-03), and it must be built inside the 7 hours (EVT-01).

## Decision

The design uses server-rendered HTML: Jinja2 templates, with HTMX for the queue refresh and the workflow actions. `api` itself serves the pages. All static files are vendored into the image, so nothing is loaded from a CDN.

## Alternatives Considered

### Alternative 1: React + Vite + TypeScript single-page app behind an nginx container
- **Pros**: Richest interaction. Widely known.
- **Cons**: A Node build stage, a second container, proxy configuration, and client types that can drift from the API models.
- **Why not**: Every required screen is a list, a card, a badge or a form. A second toolchain puts the one-command launch at risk.

### Alternative 2: Streamlit
- **Pros**: None recorded.
- **Cons**: It reads as a notebook. Its rerun model fights a multi-step case workflow. It bypasses the JSON API that is load-tested.
- **Why not**: NO-12 warns against a notebook-style submission, and the case workflow is a core part of the app.

## Review input

Unanimous: all three architecture proposals and all three review voices choose server-rendered pages. The first position in the design session was the React app; this review changed it.

Dissent to keep: if the team's strongest skill is React, a single-page app over the same JSON API is a valid swap, because the API does not change.

## Consequences

### Positive
- One language, one container, no build step and no CORS setup.
- Pages render from server state, so by design they cannot show a stale rank.

### Negative
- Less interactive than a single-page app.

### Risks

| Risk | Mitigation |
|---|---|
| HTML routes drift from the JSON API | Both call the same service functions |
| Partial-update bugs | HTMX is used only for the queue refresh and the action forms |
| The UI shares its process with the load-test target | Do not demo during a load run |
| Bangla text without a Bengali font | A Bengali font is bundled in the image |
| A CDN or a map tile server is unreachable | Everything is vendored; the map has no basemap |

## Related

- [07-operator-ui.md](../07-operator-ui.md): technology, pages, status strip, role switch and the Bangla alert sample.
- [08-api.md](../08-api.md): the JSON API that the pages share their service functions with.
- [02-architecture.md](../02-architecture.md): where the UI sits inside `api`.
- [11-deployment-observability-load-test.md](../11-deployment-observability-load-test.md): the launch command and the clean-machine notes.
- [ADR-0007](0007-python-fastapi-backend.md): the backend language and framework that serve the pages.
- [ADR-0013](0013-no-authentication-role-switch.md): the role switch.
