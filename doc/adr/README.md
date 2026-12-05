# Architecture Decision Records

> **Status:** Built (2026-12-04). The design below is implemented and tested. Results of the recorded run are in
> [`ops/evidence/`](../../ops/evidence/) and are linked where a section asked for them; [15](../15-requirements-traceability.md) maps every requirement to its tests and evidence.
> **Requirements source:** [`CLAUDE.md`](../../CLAUDE.md). IDs in brackets, such as (AI-05), refer to it.

## What this document covers

This folder holds the architecture decision records of the project. This page explains what a record is, what its status means, how to change one, and lists all 15 records.

## What an ADR is

An architecture decision record (ADR) is a short document about one design choice. It answers four questions:

| Section | Question it answers |
|---|---|
| Context | What problem and which requirements force a choice? |
| Decision | What does the design choose? |
| Alternatives Considered | What else was looked at, and why was it not chosen? |
| Consequences | What becomes easier, what becomes harder, and what can go wrong? |

Each rejected option is listed with its pros, its cons and the reason it was not chosen. "None recorded" means that the decision record holds no benefit for that option.

Some records also have a "Review input" section (who agreed, and the strongest dissent), a "Revisit when" line (the condition that should reopen the decision) and **Open** points (questions the team still has to answer). Every record ends with "Related" links to the documents that describe the decision in detail.

An ADR is written only for a choice that `CLAUDE.md` leaves open. In the other documents such a choice is marked **Decision** and links to its record here. The summary of all choices is in [02-architecture.md](../02-architecture.md), section "Decision index".

## Status of the records

**Every ADR in this folder has the status `proposed`.** The team has not confirmed any of them yet. A record becomes `accepted` only when the team confirms it.

| Status | Meaning |
|---|---|
| `proposed` | Under discussion. The design documents are written as if it holds, but the team can still change it |
| `accepted` | Confirmed by the team and followed |
| `deprecated` | No longer relevant, for example because the feature was removed |
| `superseded by ADR-NNNN` | Replaced by a newer record, which is always linked |

Each record notes that its decision is implemented (2026-12-04). Measured results are kept in [`ops/evidence/`](../../ops/evidence/), not in the records; only [ADR 0012](0012-locust-load-test-on-queue-endpoint.md) links its results.

## How the decisions were reached

Each structural decision was compared across three independent architecture proposals (delivery-first, rubric-first, failure-first) and challenged by a three-voice design review (a skeptic, a pragmatist and a critic). Where they disagreed, the ADR records the strongest dissent.

## How to change an ADR

| Situation | What to do |
|---|---|
| The team confirms a proposed record | Change its status to `accepted` in the file and in the index below |
| The team wants to change a proposed record | Edit the record in place, keep the rejected option under "Alternatives Considered", and update the documents listed in its "Related" section |
| The team wants to change an accepted record | Do not rewrite it. Write a new record with the next free number, and set the old record's status to `superseded by ADR-NNNN` |
| A new design choice appears | Copy [template.md](template.md) to `NNNN-short-title.md`, fill it in, and add a row to the index below |

Rules for every record:

- One decision per record.
- Short enough to read in about two minutes.
- The Context cites the requirement IDs that drive the decision.
- Alternatives are never deleted: a reader must be able to see what was considered.

## Index

| ADR | Title | Status | Date |
|-----|-------|--------|------|
| [0001](0001-api-plus-stateless-intelligence-service.md) | `api` plus one stateless `intelligence` service | proposed | 2026-12-04 |
| [0002](0002-sqlite-datastore-single-api-process.md) | SQLite datastore, single `api` process | proposed | 2026-12-04 |
| [0003](0003-server-rendered-operator-ui.md) | Server-rendered operator UI | proposed | 2026-12-04 |
| [0004](0004-monitoring-logs-health-metrics-optional-prometheus.md) | Monitoring: logs, health and metrics always on; optional Prometheus profile | proposed | 2026-12-04 |
| [0005](0005-work-orders-stored-as-cases.md) | Work orders stored as cases; analyst reviews as audit events | proposed | 2026-12-04 |
| [0006](0006-data-clock-as-of.md) | Data clock `as_of` | proposed | 2026-12-04 |
| [0007](0007-python-fastapi-backend.md) | Python 3.12 and FastAPI for both services | proposed | 2026-12-04 |
| [0008](0008-fixed-weights-transparent-impact-score.md) | Fixed, documented weights and a transparent impact score; no learned model | proposed | 2026-12-04 |
| [0009](0009-template-explanations-no-llm.md) | Template explanations, no LLM | proposed | 2026-12-04 |
| [0010](0010-row-origin-label-for-generated-rows.md) | `row_origin` label for generated rows | proposed | 2026-12-04 |
| [0011](0011-ground-truth-tag-dropped-at-ingest.md) | `ground_truth_tag` dropped at ingest | proposed | 2026-12-04 |
| [0012](0012-locust-load-test-on-queue-endpoint.md) | Locust load test on the queue endpoint | proposed | 2026-12-04 |
| [0013](0013-no-authentication-role-switch.md) | No authentication; role switch | proposed | 2026-12-04 |
| [0014](0014-rank-freeze-score-as-of-freeze-time.md) | Rank freeze: score computed as of the freeze time | proposed | 2026-12-04 |
| [0015](0015-baseline-epochs-keep-audit-append-only.md) | Baseline epochs keep the audit append-only | proposed | 2026-12-04 |
| [0016](0016-docker-compose-one-image-launch.md) | Docker Compose launch with one image for both services | proposed | 2026-12-04 |
| [0017](0017-fusion-policy-in-one-versioned-file.md) | Role, fusion and fallback parameters in one versioned policy file | proposed | 2026-12-04 |
| [0018](0018-rules-only-fallback-ranker.md) | Rules-only fallback ranker when the model service is unavailable | proposed | 2026-12-04 |
| [0019](0019-row-level-ingest-rejection.md) | Ingest rejects bad rows one by one, with a reason code, and keeps the valid rows | proposed | 2026-12-04 |
