# Evidence from the recorded run

Everything in this folder except this file and `capture.sh` was written by one run of

```bash
NRW_PROJECT=nrwev API_PORT=8010 LOADTEST_MODEL_DOWN=1 ops/evidence/capture.sh --yes
```

on 2026-12-04, at the commit named in [`run/context.txt`](run/context.txt) (Apple M2, 16 GiB, macOS, Docker
Desktop with 8 CPUs and 7.7 GiB for containers). The files are the raw output of the running stack and are not
edited. The run used its own compose project and port so that it started from an empty volume. To reproduce it, run
the same command (it begins with `docker compose down -v` on that project).

| Folder | What it shows | Requirement |
|---|---|---|
| [`run/`](run/) | Host and versions, the clean start (`down -v`, `up --build`), the time until `/health` is ok, `docker compose ps`, a timestamped step log | OPS-01, OPS-03 |
| [`health/`](health/) | `/health` of `api` and `intelligence` at baseline and after Scenario C, `/api/v1/version` | OPS-04, DLV-12 |
| [`metrics/`](metrics/) | `/metrics` of both services at baseline, with the model service down, and at the end | OPS-04, DLV-07 |
| [`ingest/`](ingest/) | `invalid_ingest.csv` run on its own: response, the six rejections (row, field, reason code only), the ingest page | DAT-03, RES-02 |
| [`scenarios/`](scenarios/) | B alone, C alone, B+C in both orders with a per-DMA comparison, replays repeated with no change, A and D. `*.txt` files are one-line-per-DMA summaries of the saved queue JSON | SCN-*, EVT-06 |
| [`cases/`](cases/) | The case flow through the UI forms: refusal without a review note, assign, analyst refused, crew lead acknowledges; case before and after, audit events, pages | CASE-01 to CASE-05, USR-03 |
| [`resilience/`](resilience/) | Model service stopped (fallback ranker, health, queue, page) and started again; one role disabled and restored, with the time each change took | RES-01, RES-05, RES-07 |
| [`flows/`](flows/) | Flow 1: assign, acknowledge, Scenario E closes the case, ranking refreshes. Flow 2: `c-restore` ends the freeze | SCN-03, CASE-07, AMB-09 |
| [`audit/`](audit/) | Audit export across every epoch of the run (resets keep the audit) | CASE-04, DLV-13 |
| [`logs/`](logs/) | Full JSON logs of both services, event counts by level, excerpts per event group | OPS-05, OPS-09, DLV-07 |
| [`loadtest/`](loadtest/) | Per-step results ([`steps.md`](loadtest/steps.md)), Locust's cumulative CSV and HTML, and the optional run with the model service stopped (`model-down/`) | OPS-06, DLV-09 |
| [`validation/`](validation/) | Offline validation harness: tagged rows, holdout, Citizen recovery, role ablation ([`validation.md`](validation/validation.md)) | AI-08, DAT-04, DLV-04 |

[doc/15](../../doc/15-requirements-traceability.md) links each requirement to the file here that shows it.
