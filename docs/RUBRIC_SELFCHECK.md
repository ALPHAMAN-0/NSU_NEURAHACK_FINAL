# Rubric self-check

**Branch `three` · NeuraHack 2026 Final**

This file maps every requirement in the problem statement to the artefact that
satisfies it, and then lists what we did **not** do.

It is written against the statement's own wording, not against a wish-list.
Where a claim in this file is a number, that number was measured by running
the code, not estimated. The gates are reproducible with `./run.sh verify`.

---

## 1. The six rubric dimensions (§16, 100 points)

| Dimension | Weight | What we built | Where it is visible | Honest gap |
|---|---:|---|---|---|
| **Intelligence and fusion** | 25 | 4 roles, all of which affect rank; a dedicated fusion policy with conflict detection, confidence caps and a three-reason review gate; **a known-answer bench** that scores the platform against an independent answer key on 14 synthetic incidents | `app/roles/`, `app/fusion/policy.py`, `app/ingest/verify_incidents.py`; the evidence drawer shows `score × weight = contribution` per role; `docs/SYNTHETIC_VALIDATION.md` | No measured precision/recall — `ground_truth_tag` exists on 5 rows in the whole dataset, so any figure would be noise. **Priority saturates above ~18 kL/h of night flow** — measured, documented, unpatched (`docs/SYNTHETIC_VALIDATION.md` §7.1) |
| **Operator app and case workflow** | 20 | Ranked queue with visible factors; evidence drawer with per-role contributions, alternatives and the review reason; cases with assign → acknowledge → escalate → resolve/close, every transition in an append-only audit log | `app/web/`, `app/api/cases.py` | — |
| **Data ingest and scenarios** | 15 | 8 CSV sources + geojson + 5 scenario bundles; per-row schema validation; referential integrity; reject log; B and C replay correctly; 271 generated rows labelled `source = "generated_baseline"` | `app/ingest/`, `app/api/scenarios.py` | — |
| **Resilience and safe behaviour** | 15 | All **five** failure conditions induced on a live database and measured, plus a sixth of our own (three roles down at once); per-DMA degraded mode; rules-only fallback ranker; no auto-dispatch ever; safe wording | `app/resilience/verify_resilience.py` (51 checks), `docs/RESILIENCE.md` | One-role-down and three-roles-down are both measured; the intermediate two-role case is bounded by them but not itself induced |
| **Deployment, observability and load test** | 15 | `docker compose up --build` **and** a native launcher; health endpoint, Prometheus metrics, append-only fusion/case event logs; 600-request load test with latency and errors reported | `Dockerfile`, `docker-compose.yml`, `run.sh`/`run.bat`, `app/loadtest/`, `docs/LOAD_TEST_REPORT.md` | **The Docker image has never been built locally** — Docker is not installed on this machine. The native path *has* been run end to end |
| **Documentation and problem understanding** | 10 | Architecture, data note, responsible-design note, resilience note, load-test report, this file | `docs/` | — |

---

## 2. The ten required deliverables (§13)

| # | Deliverable | Status | Evidence |
|---:|---|---|---|
| 1 | **Working end-to-end application** | ✅ | `run.sh` / `run.bat` → `http://localhost:8000`. Verified end to end. |
| 2 | **Setup and deployment instructions** | ✅ | `README.md` § Quick start; `docs/LOAD_TEST_REPORT.md` for the runtime facts. Docker Compose **and** a native path. |
| 3 | **Architecture diagram: ingest → roles → fusion → app → monitoring** | ✅ | `docs/ARCHITECTURE.md` §2. The diagram names every stage, and §3 gives the module-by-module. |
| 4 | **Evidence for ≥3 intelligence roles and validation approach** | ✅ | **4** roles, not 3: `temporal_nrw`, `hydraulic_stress`, `citizen_nlp`, `impact_ranker`. Each returns a `RoleSignal` with its own evidence list. Validation: 546 automated checks across 9 gates, including a **known-answer bench** that scores the platform against an independent answer key on 14 synthetic incidents (`docs/SYNTHETIC_VALIDATION.md`). |
| 5 | **Operator UI: queue and/or map, cases, explanations** | ✅ | Five tabs — Queue, Map, Cases, Scenarios, Health — plus the evidence drawer that opens from a queue row. `app.web.verify_browser` drives the whole operator path in a real Chromium (56 checks, any console error fails the run, and the map's labels are measured for overlap). |
| 6 | **Data note and responsible-design note (human review boundaries)** | ✅ | `docs/DATA_NOTE.md` and `docs/RESPONSIBLE_DESIGN.md`. |
| 7 | **Observability evidence (metrics/logs/dashboards)** | ✅ | `GET /api/health`, `GET /api/metrics`, `GET /api/metrics/prometheus`, and the append-only `fusion_events` / `case_events` tables with `GET /api/fusion/events` and `GET /api/audit/export`. |
| 8 | **Resilience demonstration** | ✅ | **All five** conditions, not one. `docs/RESILIENCE.md`; 51 checks in `app/resilience/verify_resilience.py`. |
| 9 | **Load-test method and results** | ✅ | `docs/LOAD_TEST_REPORT.md` — method, environment, both result tables, the bottleneck it found, and five limitations. |
| 10 | **Live demonstration ready** | ✅ | Scenario **B** and Scenario **C** are one click in the Scenarios tab. The demo order is in `README.md` § Demonstration path. |

**Recommended extras (§13):** automated ingest tests ✅ (`app.ingest.verify_phase1`,
23 checks) · model/policy version in the API ✅ (`policy_version` and
`pipeline_version` on every response) · case audit export ✅
(`GET /api/audit/export`).

---

## 3. The pre-demo checklist (§14), line by line

| Check | Status | Evidence |
|---|:--:|---|
| ≥2 ingest source types operational | ✅ | 8 CSVs + geojson + 5 scenario bundles; `source` column distinguishes `starter_pack` / `generated_baseline` / `scenario_overlay` |
| ≥3 intelligence roles named and demonstrated | ✅ | 4 roles, each named in the queue's factor breakdown |
| Fusion policy shown on conflicting or multi-role signals | ✅ | Scenario B (reports vs metrics) and Scenario D (leak + surge) both produce a conflict and a review |
| Ranked queue with visible factors | ✅ | The queue shows per-role factor bars; the drawer shows `score × weight = contribution` |
| ≥2 risk pattern types with evidence | ✅ | Eight named temporal patterns plus the citizen, hydraulic and impact patterns; each carries evidence with a `source` field |
| Case: owner, status, ≥1 transition | ✅ | `assign` → `acknowledge` → `escalate` → `resolve`/`close`, each audited |
| Stale or missing data handled safely (rehearse C) | ✅ | `DMA-MDP-007` and `DMA-GUL-014` both degrade, confidence caps at 0.60, review required |
| Report flood without over-certainty (rehearse B) | ✅ | `DMA-DHN-003` confidence 0.45, one conflict, next step `verify_first` — never a repair crew |
| Deploy steps work on a clean machine | ⚠️ | The **native** path has been run end to end. The **Docker** path has not been built locally — Docker is not installed here |
| Architecture diagram and load-test results | ✅ | `docs/ARCHITECTURE.md` §2; `docs/LOAD_TEST_REPORT.md` |
| Operator-facing application (not notebook-only) | ✅ | A FastAPI application with a vanilla-JS UI. There is no notebook in the deliverable |
| Safe language; no theft-proof claims | ✅ | *Suspected loss*, *needs verification*, *unusual pattern*. No "theft", "fraud", "proved" anywhere in the output |
| Resilience and load-test evidence available | ✅ | Both are scripts you can run live, and both reports are in `docs/` |

---

## 4. §10 application resilience — all five conditions

| Condition | Expected behaviour | We demonstrate | Mode |
|---|---|:--:|---|
| Model service unavailable | Fallback ranker + manual review flag | ✅ | `fallback` |
| Invalid ingest | Reject + log | ✅ | — |
| Low confidence | Human review; no auto-dispatch | ✅ (two independent mechanisms) | — |
| DB/cache issue | Retry, cached snapshot, or degraded read-only UI | ✅ | `cached`, then `fallback` with no snapshot |
| One role down | Fuse remaining roles; surface gap | ✅ | `degraded` |

Every one is **induced on a live database** and the platform's response is
**measured**. Nothing in the documentation asserts that the platform "handles"
something. The harness also proves it left **no residue**: the baseline ranking
is re-measured at the end and asserted identical.

The statement asks for **at least one**. We demonstrate all five, because
demonstrating three of them is what found three real defects.

---

## 5. §11 deployment and testing

| Area | Minimum | Status |
|---|---|---|
| Deploy | Reproducible launch with one documented command | ✅ `docker compose up --build`, and `run.sh`/`run.bat` as the native path. Prereqs, Data_Pack loading and the health check are all documented |
| Observe | Health and logs or metrics; fusion/case events logged | ✅ `/api/health`, `/api/metrics`, `/api/metrics/prometheus`, `fusion_events`, `case_events` |
| Load test | One meaningful path; latency/errors at modest concurrency | ✅ `/api/queue`, cached **and** uncached, concurrency 1/4/8/16, 600 requests, **0 errors** |
| Hygiene | No hard-coded secrets; validate input; redact PII in logs | ✅ No credential, token or key anywhere in the repo. Every API body is validated by a Pydantic model, every ingested row by a JSON Schema. The reject log has **no column** that could hold a raw row. Report text is never logged |

---

## 6. Guardrails (§15)

| Guardrail | How it is honoured |
|---|---|
| Synthetic or anonymized identities only | All identities are synthetic — the pack's names are fictional ward and landmark names. There is no customer data because no customer data exists |
| Wording: *suspected loss*, *needs verification*, *unusual pattern* | These are the words the platform uses. It never emits a theft or fraud verdict; nothing in the codebase classifies behaviour as criminal |
| No punitive automation | No billing write path, no service write path, no actuator interface. The platform writes to the data tables plus its own case and audit tables, and never dispatches a crew |
| LLM text must cite evidence fields or be labelled generic guidance | **There is no LLM in the production path.** Every sentence is built from a stored measurement by template, and every evidence item carries its `label`, `value`, `detail` and `source`. A template explanation cannot be wrong about a number, because it does not generate numbers |
| Document false positives and limitations honestly | Six documented false positives in `docs/RESPONSIBLE_DESIGN.md` §5; limitations in every note |

---

## 7. The honest gaps

These are the things we did **not** do. Each is a real limitation, not a
polishing item.

1. **The Docker image has never been built.** Docker is not installed on this
   machine. The compose file and the entrypoint have been checked by YAML
   parse and `sh -n`, and the native launcher path **has** been run end to
   end — but the image has not been built, and we do not claim that it has.
   *If the image fails at the venue, `run.sh` is the fallback.*

2. **Six of the eight DMAs have no map polygon.** The starter pack ships 2
   polygons for 8 DMAs. We did **not** fabricate the missing six — a made-up
   boundary is worse than an honest gap. The map says so on screen ("Only 2 of
   8 DMAs carry a measured boundary in the Data_Pack — those are drawn as
   filled discs, the other six as dashed rings") and still draws all 8 DMA
   centres, so every DMA is locatable. For the same reason there is **no
   basemap, river or coastline**: the Data_Pack carries none, so the map
   invents none. The only context layer is a graticule derived from the
   data's own extent, labelled as such on screen.

3. **No rainfall integration.** The statement lists public weather data as
   optional and permitted. We did not need it, and a partial, uncited dataset
   is a liability in a demo. **This is a real gap for production**: a heavy
   rain day raises inflow and depresses night flow, and without rainfall the
   temporal role could misread a storm as a leak.

4. **No measured precision/recall.** `ground_truth_tag` exists on **five**
   rows in the whole dataset. We can ask "does the platform rank the DMA with
   a known leak above the DMAs without one?" and the answer is yes — but that
   is a sanity check, not an accuracy evaluation with a confidence interval.
   Any such figure from five labelled rows would be noise, so we publish none.
   **What we have instead** is a known-answer bench with a *declared* ground
   truth on 14 synthetic incidents, scored against an independent answer key
   (`docs/SYNTHETIC_VALIDATION.md`). That is a stronger claim than a sanity
   check and a weaker one than an accuracy evaluation, and it is described
   that way.

5. **Only 8 DMAs, so the evaluation surface is small.** With 8 DMAs the
   ordering is easy to get right by accident. The mechanisms are general — the
   policy reads roles, not DMA ids — and the synthetic bench now puts **22
   DMAs in one world** (8 baseline + 14 synthetic) and checks that every
   detection survives the crowding. But 14 declared cases is still a small
   evaluation surface, and we do not claim otherwise.

6. **The extended history is synthetic.** The baseline is generated, not
   observed. It is internally consistent and physically plausible, and the
   four invariants are asserted on every row — but a real deployment's
   baselines come from real SCADA history.

7. **Two roles down is not measured.** The demonstration covers one blind
   role and three blind roles (`docs/RESILIENCE.md` §2.5 and §2.6). With
   three roles blind, the confidence falls to 0.276 and every assessment is
   held for a human — that is measured. The intermediate two-role case is
   bounded by the two measured cases but was not itself induced, so we do
   not claim it as demonstrated.

8. **A failure during ingest is not a failure during fusion.** The reject log
   covers malformed rows. There is no transaction spanning the whole baseline
   load, so a partially-applied multi-table ingest is not covered.

9. **The cached snapshot can be arbitrarily old.** The TTL is 20 seconds, but
   if the database fails the platform will keep serving the last good snapshot
   for as long as it lives. The `age_seconds` field is on every response so the
   operator can see it, but nothing stops a very old snapshot from being
   shown. A production version would put a hard maximum age on it.

10. **The load test is a single-process measurement on a laptop.** It is not a
    capacity plan. The uncached p95 of **964 ms** at concurrency 16 is
    reported as measured rather than omitted, because a latency figure that
    was quietly left out would be the most dishonest line in the report.

11. **The noise model is Gaussian-ish and independent per day.** Real network
    noise has autocorrelation — a dry week, a cold snap, a sensor drifting.
    We did not model that, so the temporal role's baselines are cleaner than
    reality.

12. **The priority score saturates on very large leaks.** Measured by
    sweeping the magnitude of an abrupt leak through the real pipeline: the
    fused priority stops responding to night-flow magnitude at **24 kL/h**.
    A 24 kL/h catastrophe and an 18 kL/h one score identically (0.557), and
    the whole range from 1 to 48 kL/h moves the score only from 0.361 to
    0.557. The platform therefore cannot express "this is far worse than
    anything we have seen" in the rank. The correct fix is a
    magnitude-out-of-range rule that forces verification before dispatch —
    **not** an unbounded score, which would let one outlier DMA monopolise
    the top of the queue. We have **not** implemented it, because changing the
    scoring policy would invalidate the ranking behaviour the rest of the
    platform is validated against. Measured numbers and the full sweep are in
    `docs/SYNTHETIC_VALIDATION.md` §7.1.

13. **The synthetic bench is a known-answer test, not a statistical
    benchmark.** 14 cases is not a sample that supports a confidence
    interval, and the bench says so. It proves the platform handles these
    fourteen incident shapes correctly; it does **not** put a number on the
    platform's error rate in the field. The synthetic series are also
    generated, not historical, and there is no hydraulic-network simulation
    behind them. Coverage limits are listed in
    `docs/SYNTHETIC_VALIDATION.md` §7.3.

---

## 8. The verification gates

Every claim in this document that is a number came out of one of these.

```bash
./run.sh verify
```

| Gate | Checks | What it proves |
|---|---:|---|
| `app.ingest.verify_phase1` | 23 | Schema validation, referential integrity, the reject log, the generated history's invariants |
| `app.fusion.verify_fusion` | 25 | The policy: weights, conflict detection, confidence caps, the review gate |
| `app.roles.verify_nlp` | 14 | Symptom classification, landmark resolution, deduplication |
| `app.api.verify_api` | 72 | Every endpoint, the case workflow's legal **and illegal** transitions, scenario replay and reset |
| `app.web.verify_ui` | 150 | Asset wiring, DOM ids, the endpoint contract, every payload field the UI renders, the **WCAG contrast** of every colour pair, and the map's DOM contract |
| `app.web.verify_browser` | 56 | A real Chromium drives the whole operator path; any console error fails the run; **no map label overlaps** and every label is inside the canvas. The gate starts **its own server on a throwaway database**, so it cannot contaminate the demo artefact |
| `app.resilience.verify_resilience` | 51 | All six failure conditions induced on a live database and measured, with a no-residue proof |
| `app.ingest.verify_incidents` | 144 | **The known-answer bench.** 14 synthetic incidents with a declared ground truth, scored against an **independent** answer key that never imports `app.roles.*`; 22 DMAs ranked in one combined world; the demo database proven content-identical afterwards |
| `app.ingest.verify_containment` | 11 | **The gates must not touch the artefact.** Every gate is run as a subprocess and the demo database's *logical* content must be identical afterwards; a **negative control** deliberately corrupts the demo database and the check is required to catch it |

**546 checks across 9 gates. All passing.**

The browser gate needs Chromium. It starts its own server on a throwaway
database, so it needs no server running beforehand:

```bash
python -m playwright install chromium
```

The incident gate needs neither — it builds its own database at
`data/nrw_test.db` and never touches the demo database. It is wired into
`./run.sh verify` and `.\run.bat verify` alongside the other seven.

---

## 9. What we would add next

In priority order, if there were more time:

1. **Build and run the Docker image** on any machine with Docker. That closes
   gap 1, which is the only gap that could cost points on deployment.
2. **Record dispatch outcomes** — who was dispatched, what they found, whether
   the finding was confirmed — so the platform can learn from its own false
   positives instead of repeating them. The `false_positive` path in the case
   workflow is the seed of that loop, and it exists now, while there is no
   consequence to record.
3. **Rainfall**, with a citation, integrated into the temporal role.
4. **A real accuracy evaluation**, on a labelled set large enough to support a
   precision figure.
