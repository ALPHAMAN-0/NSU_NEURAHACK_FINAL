# Water Loss & Leak Prioritization Command Platform

NeuraHack 2026 final (NSU). A decision-support platform for a water utility's control room: it reads imperfect
signals (DMA metrics, pressure feeds, work orders, citizen reports), fuses four kinds of intelligence into one
ranked investigation queue, explains every item with the evidence behind it, and keeps a human in charge of every
case. It says how sure it is, and says less when data is late, stale or contradictory.

All data is synthetic (the organisers' `Data_Pack/`). Zone codes such as `GUL` or `MDP` are not real places.

## Quick start

Prerequisites: Docker with the Compose plugin, one free port (8000), internet for the first build only. No Python,
Node or GPU on the host.

```bash
docker compose up --build
```

- Open <http://127.0.0.1:8000/>: the ranked queue of the 8 DMAs.
- The Data_Pack baseline loads by itself on the first start. Nothing to copy, no `.env` needed (every setting has a
  default; `.env.example` lists them). The stack has no secrets.
- Health: `curl http://127.0.0.1:8000/health` shows `status: ok` and the model service `up`
  (about 12 s after start in the recorded run); `docker compose ps` shows both services healthy.
- Logs are JSON lines: `docker compose logs api` / `docker compose logs intelligence`. Metrics: `/metrics`.

Ports bind to 127.0.0.1 only. There is no login: the UI role (coordinator, crew lead, analyst) is a switch for the
demo, not a security control ([ADR 0013](doc/adr/0013-no-authentication-role-switch.md)).

## Scenarios and demo commands

`nrwctl` runs inside the `api` container and calls the same API as the UI.

```bash
docker compose exec api nrwctl reset-baseline     # new epoch, clean baseline (the audit trail is kept)
docker compose exec api nrwctl replay b           # a | b | c | d | e | c-restore
docker compose exec api nrwctl replay c           # B and C stack on one baseline, in either order
docker compose exec api nrwctl ingest dma_metrics /data_pack/samples/invalid_ingest.csv   # 6 rows rejected and logged
docker compose exec api nrwctl export-audit --epoch all > audit.csv
docker compose stop intelligence                  # fallback ranker within seconds; start it again to recover
```

| Scenario | What the platform does |
|---|---|
| B: report flood | 10 reports (8 social), 9 of them supply complaints, dedup to 3 distinct; `DMA-DHN-003` rises on report evidence only, confidence capped at 0.55, next step **verify**, human review required (reports vs flat metrics conflict) |
| C: stale pressure | `DMA-GUL-014` stale and `DMA-MDP-007` offline: rank frozen at each feed's last live time, confidence capped (0.60 / 0.40), caveats with UTC and UTC+6 times. `DMA-DHN-003` stays live and untouched |
| E: case closure | `WO-8831` closes from the file with its owner kept; one audit event; the ranking refreshes |
| A: billing spike | Detected from the signature (metered above inflow + `billing_batch`), not from the DMA id; the open work order and the hospital still count |
| D: heat + leak | Both causes reported: demand surge and night-flow uplift |

Replay order and the data clock are explained in [doc/09](doc/09-scenarios-and-demo.md).

## How it works

```text
Data_Pack + generated history ──> ingest (schema validation, reject log) ──> SQLite (append-only history, epochs)
        ──> 4 intelligence roles (model service)  ──> fusion policy layer ──> ranked snapshot ──> operator UI + API
            Temporal · Hydraulic · Citizen · Impact      conflict rules, caps,     crew plan,           cases + audit
                                                         rank freeze, fallback     confidence           health/logs/metrics
```

- **Temporal**: night flow and apparent loss against each DMA's own 28-day baseline (CUSUM + deviation); billing
  artifact and demand-surge signatures.
- **Hydraulic**: pressure events, feed freshness, work-order age, SLA and priority hints.
- **Citizen**: Bangla / English / Banglish reports; language detected from the text, location from hint, landmark,
  gazetteer alias or coordinates (vague ones go to review), dedup by explicit link, social repost and character
  n-gram TF-IDF.
- **Impact**: critical sites (clinic, school, hospital) by distance, population, NRW band.
- **Fusion** (one policy file, `config/policy-0.1.0.yaml`): weighted priority score, confidence with caps for
  stale / offline / conflict / late data, `review_required`, next step (verify, acoustic survey, DMA review), crew
  plan for the one night crew (2 jobs). If the model service is down, a rules-only fallback ranker takes over with
  low confidence and review on every item.

No item is ever dispatched automatically. Explanations are templates filled from stored values (no LLM). The full
architecture diagram is in [doc/02](doc/02-architecture.md).

## Evidence

`ops/evidence/capture.sh --yes` replays the whole demo sequence on a clean stack and saves every output unedited
(see [ops/evidence/README.md](ops/evidence/README.md)). From the recorded run:

| What | Result |
|---|---|
| Load test, `GET /api/v1/queue`, 10 / 25 / 50 users x 60 s | p95 12.5 / 15.2 / 13.9 ms, p99 20.8 / 38.4 / 33.8 ms, 0 errors ([steps.md](ops/evidence/loadtest/steps.md)) |
| Model service stopped | Fallback ranker serving after 7 s; fusion back 10 s after restart |
| One role down (`DISABLED_ROLES=citizen`) | Remaining roles fused, gap shown on every item |
| B then C vs C then B | Equal for every DMA |
| Validation harness | Tagged rows 8 / 8, holdout leak found and negative control clean, every role moves the order ([validation.md](ops/evidence/validation/validation.md)) |

## Tests

```bash
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
python tools/validate_offline.py        # offline validation against ground-truth tags, holdout, ablation
python tools/trace_requirements.py      # regenerates doc/15 (requirement -> tests -> evidence)
```

The suite covers ingest and every invalid row, the roles, fusion, every scenario acceptance check, the case
workflow and audit, the UI, wording, log redaction and the event catalogue.

## Documentation

Start with [doc/README.md](doc/README.md). Key documents: [problem and scope](doc/01-problem-and-scope.md),
[architecture](doc/02-architecture.md), [deployment, observability and load test](doc/11-deployment-observability-load-test.md),
[data note](doc/12-data-note.md), [responsible-design note](doc/13-responsible-design-note.md),
[assumptions and limitations](doc/14-assumptions-and-limitations.md),
[requirements traceability](doc/15-requirements-traceability.md), [ADRs](doc/adr/README.md).

## Branches

| Branch  | Purpose            |
|---------|--------------------|
| `main`  | Stable, default    |
| `one`   | Working branch one |
| `two`   | Working branch two |
| `three` | Working branch three |
