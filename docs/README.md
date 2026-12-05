# Documentation index

This folder holds the architecture summary (arc42), the requirements traceability matrix and the docs-as-code rules
for the Water Loss & Leak Prioritization Command Platform. Decisions are in the existing ADR folder, `doc/adr/`.
The detailed design documents are in `doc/`, and this folder links to them rather than repeating them.

Snapshot date: 2026-12-05.

## What each folder holds

| Folder or file | What it holds | Start here |
|---|---|---|
| [architecture/](architecture/README.md) | arc42 sections 1 to 12: goals, constraints, context, building blocks, runtime, deployment, concepts, decisions, quality, risks, glossary | [architecture/README.md](architecture/README.md) |
| [architecture/09-architecture-decisions.md](architecture/09-architecture-decisions.md) | Table of every ADR | the ADR list |
| [doc/adr/](../doc/adr/README.md) | Architecture decision records (ADR 0001 to 0019) | [doc/adr/README.md](../doc/adr/README.md) |
| [requirements/traceability-matrix.md](requirements/traceability-matrix.md) | Functional and non-functional requirements with design, code, tests and status | [requirements/traceability-matrix.md](requirements/traceability-matrix.md) |
| [../doc/](../doc/README.md) | Detailed design documents 01 to 16 (problem, architecture, data, roles, fusion, UI, API, resilience, deployment, evidence) | [../doc/README.md](../doc/README.md) |
| [../doc/15-requirements-traceability.md](../doc/15-requirements-traceability.md) | Full list of the 183 requirement IDs from the event rules, with tests and evidence | the full matrix |

Other entry points: the repository [README](../README.md) (quick start and scenarios), the raw recorded run in
[ops/evidence/](../ops/evidence/README.md), and the problem statement PDF in [doc/](../doc/NeuraHack_2026___AI_Hackathon_Problem_Statement.pdf).

## Docs as code

The rules for these documents:

- Docs live in the repository, next to the code they describe.
- Docs are Markdown. Diagrams are Mermaid, so they render on GitHub.
- A change to the code and the docs that describe it goes in the same pull request.
- A new architectural decision gets a new ADR. An accepted ADR is never rewritten. A later decision supersedes it, and the old record links to the new one.
- Every new requirement gets a row in the traceability matrix.
- Docs state only what the code, the configuration and the README show. Where something is inferred, the text says so.
- No secrets or personal data in docs. Environment variables are named, never valued.
