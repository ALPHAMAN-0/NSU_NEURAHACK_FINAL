# NRW Command Platform

A non-revenue-water (NRW) prioritisation command platform for a city water
utility's operations centre. It watches DMA-level indicators, fuses four
independent forms of intelligence, ranks what to investigate first under
crew constraints, supports human-owned cases with an audit trail, and stays
honest about what it does not know.

**It is a decision-support platform, not an actuator.** It never closes a
valve, never touches billing, and never dispatches a crew on its own
authority when the evidence is incomplete or contradictory.

---

## Quick start

### With Docker (recommended)

```bash
python docker/stage_data_pack.py    # copy the organisers' Data_Pack into ./data_pack
docker compose up --build
```

Then open **http://localhost:8000**.

The healthcheck is the same endpoint the operator uses, so "the container is
healthy" and "the platform is serving" are one test:

```bash
curl http://localhost:8000/api/health
```

### Without Docker

```bash
./run.sh          # Linux / macOS / git-bash on Windows
run.bat           # Windows
```

The launcher creates a virtual environment, installs the dependencies,
stages the Data_Pack, loads the baseline and serves. Use `./run.sh verify`
to run every gate instead of serving.

**On Windows, run `run.bat` from a Command Prompt in the project folder.**
`run.sh` is a bash script and Windows will report *"'run.sh' is not
recognized as an internal or external command"* if you type it at a `cmd>`
prompt — that is the shell, not a missing file. Two ways to launch:

```
run.bat                    # from cmd, in the project folder
.\run.bat                  # from PowerShell, in the project folder
```

If the launcher cannot find Python, either install Python 3.11+ and tick
**"Add python.exe to PATH"**, or run the one-liner below with the full path
to your interpreter.

The launcher also needs the organisers' Data_Pack. It looks for it in
`data_pack/`; if it is not there, `docker/stage_data_pack.py` says where it
expects to find it and what to copy where.

### Prerequisites

| | |
|---|---|
| Python | 3.11+ (measured on 3.14.5) |
| Docker | Optional — Compose v2 for the container path |
| RAM | ~500 MB is enough; there is no GPU requirement |
| Network | **None at runtime.** The UI ships every byte it needs; see below |

The runtime dependency set is **four packages** — `fastapi`, `uvicorn`,
`jsonschema` and (for the verification gates only) `httpx`. There is no
numeric stack: the four intelligence roles are rule-based over stored
metrics rather than fitted models, and the history generator uses
`random.Random` seeded with a `hashlib.blake2b` digest. The install is
**157 MB** and no wheel needs compiling, so the Docker image needs no build
toolchain.

The venue wifi is treated as an untrusted dependency: there is no CDN, no
web font and no CDN-hosted library in the operator UI. A network outage
degrades nothing except the video call.

---

## What the platform does

```
Data_Pack ──> ingest ──> storage ──> four intelligence roles ──> fusion
    (strict,                  (SQLite,     temporal_nrw            policy
     validated,                WAL)        hydraulic_stress         (conflict
     reject-                            citizen_nlp               detection,
     logged)                             impact_ranker            confidence,
                                          │                       review gate)
                                          └──────────────> ranked queue
                                                                    │
                              operator UI <── evidence + reasons ──┤
                                    │                               │
                              case workflow                        │
                                    │                               │
                              audit trail <─── scenario replay ────┘
```

| | |
|---|---|
| **Ingest** | Schema-validated, referential checks, every bad row rejected and logged with a reason code |
| **Four roles** | `temporal_nrw` (night-flow / loss trend), `hydraulic_stress` (pressure, work-order age), `citizen_nlp` (Bangla/English/Banglish complaint clustering), `impact_ranker` (population, critical sites, crews) |
| **Fusion** | A dedicated policy layer, not a weighted sum. Detects **conflict**, caps **confidence**, and emits `review_required` |
| **Queue** | Ranked by **priority**; **confidence** is a separate number that gates whether a case may be dispatched |
| **Cases** | `open → assigned → in_progress → resolved/closed`, plus `escalated` and a false-positive path, every transition in an append-only audit log |
| **Scenarios** | A–E replayable and reversible through the API or the UI |
| **Resilience** | Fallback ranker, cached snapshot, per-DMA degraded mode, human review on conflict |

### The two numbers

The platform keeps **priority** and **confidence** apart, on purpose:

- **Priority** (0–1) orders the queue. It answers *"is this worth looking at?"*
- **Confidence** (0–1) gates the action. It answers *"are we sure?"*

A high-priority, low-confidence DMA needs a person. Collapsing both into
one red/green scale is how a dashboard misleads its operator, so the UI
colours by priority and badges by confidence — two channels, never one.

---

## Verification

Every gate is a script that asserts against measured behaviour, not against
a description. Run them all:

```bash
./run.sh verify
```

| Gate | Checks | What it proves |
|---|---:|---|
| `app.ingest.verify_phase1` | 23 | Schema validation, referential integrity, the reject log, the generated history's invariants |
| `app.fusion.verify_fusion` | 25 | The policy: weights, conflict detection, confidence caps, the review gate |
| `app.roles.verify_nlp` | 14 | Symptom classification, landmark resolution, deduplication |
| `app.api.verify_api` | 72 | Every endpoint, the case workflow's legal and illegal transitions, scenario replay and reset |
| `app.web.verify_ui` | 150 | Asset wiring, DOM ids, the endpoint contract, every payload field the UI renders, the WCAG contrast of every colour pair, the map's DOM contract |
| `app.web.verify_browser` | 56 | A real Chromium drives the whole operator path; any console error fails the run; **no map label overlaps**. The gate starts **its own server on a throwaway database** |
| `app.resilience.verify_resilience` | 51 | All six failure conditions induced on a live database and measured |
| `app.ingest.verify_incidents` | 144 | **The known-answer bench** — 14 synthetic incidents with a declared ground truth, scored against an *independent* answer key; 22 DMAs ranked in one combined world; the demo database proven content-identical afterwards |
| `app.ingest.verify_containment` | 11 | The gates must not touch the artefact — every gate runs against its own throwaway database, and a negative control proves the containment check can actually fail |

**546 checks across 9 gates. All passing.**

The browser gate needs Chromium. It starts its own server on a throwaway
database, so no server has to be running beforehand:

```bash
python -m playwright install chromium
```

---

## Is the platform actually right? — the known-answer bench

The gates above prove the platform does what it says. They do **not** prove
the platform is *correct*. The synthetic incident bench does that, and it is
the reason to trust the ranking.

**What it is.** Fourteen synthetic incidents, each with a **declared ground
truth**, scored against an **independent answer key**. The key never imports
`app.roles.*` — it recomputes the thresholds from the raw generated rows — so
a shared bug cannot cancel itself out and let a wrong platform pass.

**What it covers.** Every incident shape the platform claims to handle: an
abrupt leak (the MDP-007 shape), a progressive leak (the GUL-014 shape), a
billing over-charge, a billing batch artefact, a report flood (Scenario B), a
stale feed (Scenario C), a heat surge, a dual cause, duplicate reports, a
closed work order — plus **two cases that bracket the detection floor from
both sides**, so the bench proves the threshold is where the policy claims it
is rather than merely that "something fired".

**What it found.**

- The platform **tells a leak from a billing artefact correctly**, and the
  reason is structural rather than lucky: a billing artefact moves the
  apparent loss *down*, and the leak rule requires it to move *up*.
- A **real scoring defect**: the fused priority stops responding to night-flow
  magnitude at **24 kL/h**, so a 24 kL/h catastrophe and an 18 kL/h one score
  identically (0.557 on both). Reported with measured numbers, **not patched** —
  the fix belongs in the fusion policy, which was out of scope for this change.

**What it does not claim.** Fourteen cases is a known-answer test, not a
statistical benchmark; it does not put a number on the platform's error rate
in the field. Coverage limits are listed in the doc.

The bench runs against its own database and **proves the demo database's
content is unchanged** before and after. The fingerprint is a digest of the
database's *rows*, not of the `.db` file's bytes -- `data/nrw.db` runs in WAL
mode, where a write leaves the main file's bytes untouched, so a file hash
would not detect contamination.

```bash
python -m app.ingest.verify_incidents
```

Full write-up, with every measured number:
[`docs/SYNTHETIC_VALIDATION.md`](docs/SYNTHETIC_VALIDATION.md).

---

## The gates do not touch the demo database

`data/nrw.db` is the submission artefact: it is what the operator sees when
the platform starts, and what the judge opens after running the checks. It
must therefore be exactly the baseline the Data_Pack describes.

The gates are the risk. They replay scenarios, open cases and walk a case
through its workflow -- Scenario C in particular has to attach data-quality
flags to a *retained* baseline reading, which means it edits a row in place,
because a sibling row with the same `(dma_id, ts)` would double-count the
final day in the temporal role's series.

So every gate now runs against **its own throwaway database**
(`app/ingest/gate_db.py`), and `app/ingest/verify_containment.py` proves it:

- it runs all seven other gates as subprocesses and requires the demo
  database's **logical** content to be identical afterwards;
- and it runs a **negative control** -- deliberately corrupting the demo
  database and requiring the check to catch it.

The negative control is the point. The containment check compares *logical*
content (every row of every table), not the `.db` file's bytes, because
`data/nrw.db` runs in WAL mode: a write is appended to the `-wal` sidecar and
the main file's bytes do not change. Measured -- a deliberate `UPDATE` left
the byte hash identical while the row was demonstrably changed. A check that
cannot fail proves nothing, so this one is shown to fire.

```bash
python -m app.ingest.verify_containment
```

---

## Documentation

| Document | What it covers |
|---|---|
| [`docs/SOLUTION.md`](docs/SOLUTION.md) | **Start here.** What we are submitting, why it is shaped this way, and how the platform is structured layer by layer |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | The layers, the data flow, the fusion policy, the API surface |
| [`docs/DATA_NOTE.md`](docs/DATA_NOTE.md) | **Required by the problem statement.** How the history was extended, the assumptions, the limitations |
| [`docs/RESPONSIBLE_DESIGN.md`](docs/RESPONSIBLE_DESIGN.md) | The human-review boundaries, the safe wording, the known false positives |
| [`docs/RESILIENCE.md`](docs/RESILIENCE.md) | The five failure conditions (plus one of our own), what the platform does, and how it was demonstrated |
| [`docs/SYNTHETIC_VALIDATION.md`](docs/SYNTHETIC_VALIDATION.md) | The known-answer bench: 14 declared incidents, the independent answer key, the measured detection floor, the two findings |
| [`docs/LOAD_TEST_REPORT.md`](docs/LOAD_TEST_REPORT.md) | The method, the measured latency and errors, the bottleneck it found, the limitations |
| [`docs/RUBRIC_SELFCHECK.md`](docs/RUBRIC_SELFCHECK.md) | Where each rubric item is satisfied, and the honest gaps |

---

## Demonstration path

The judge picks **B** or **C**. Both are one click in the UI.

**Scenario B — the report flood.** Many duplicate citizen reports arrive
while the DMA metrics stay flat. The platform must not read a viral post as
the truth: the reports are deduplicated and clustered, the conflict against
flat metrics is detected, confidence is capped at 0.45, and the DMA is
routed to **verify first** — held for a human, not dispatched to a crew.

**Scenario C — the stale feed.** One DMA's pressure feed is stale, one is
offline, one is live. The metric overlay carries **flags only**: the last
known readings and their **original timestamps** are retained, the overlay
timestamp records when the flags apply, and the affected DMAs are degraded
with confidence capped at 0.60 and held for review.

A useful demo order:

1. **Queue** — the ranked list, priority and confidence as two separate numbers
2. Click the top DMA — the evidence drawer: the four roles with `score × weight = contribution`, the alternatives considered, the Bangla operator alert
3. **Map** — the DMA boundaries and critical sites, coloured by priority
4. Open a case — assign it, acknowledge it, escalate it; the audit trail records every step
5. **Scenarios** — replay B or C and watch the ranking change
6. **Health** — the platform's mode, versions and counters

---

## The operator UI

**Light, orange-and-white.** A white ground with `#ea580c` orange accents.
Every colour pair in the stylesheet is **measured against WCAG 2.1** by the
UI gate, which recomputes the contrast ratios from the stylesheet's own hex
values — so a future colour change cannot silently break legibility. The
gate found and fixed six real defects when the theme was changed.

**Two channels, never one.** Priority drives the *fill*; confidence drives the
*badge, the bar width and the number*. The severity ramp is ordered by
**contrast against the white ground**, not by raw luminance — on a light
background a bright saturated orange has *higher* luminance than a dark teal,
so the raw-luminance ordering would have inverted the ramp. The gate checks
the ramp is strictly monotonic under the correct axis.

**The map is honest.** Only 2 of the 8 DMAs carry a measured boundary in the
Data_Pack, so the map draws those two as **filled discs** and the other six
as **dashed rings** — a measured boundary is never confused with a point
estimate. There is **no basemap, river or coastline**, because the Data_Pack
carries none and the map does not invent any; the only context layer is a
graticule derived from the data's own extent, labelled as such on screen.
What the map *does* add is operational: a **ranked index** down the left
column (the same eight DMAs, in rank order, with both numbers), the gazetteer
landmarks as labelled points, a **scale bar** computed from the projection,
a **north arrow**, and a **legend whose numeric ticks are read from the same
CSS custom properties as the ramp**, so the legend cannot drift from the
colours.

The browser gate measures the rendered label boxes and asserts **zero
overlaps** and that **every label is inside the canvas** — an unreadable map
is a failed demo, and that is checked rather than eyeballed.

---

## Design decisions worth knowing

**No build step, no framework, no CDN.** The UI is vanilla JS and CSS
served from the repo. A CDN outage must not take the demo down.

**The Data_Pack is never modified.** Generated rows are marked
`source = "generated_baseline"` and the originals are untouched. Scenario
overlays are layered with `source = "scenario_overlay"`, so a replay is
reversible and the baseline survives.

**`ground_truth_tag` is not fed into the ranking.** It is in the data for
offline validation only, exactly as the problem statement requires.

**Everything is seeded.** The generator uses `blake2b`-derived seeds
rather than Python's `hash()`, which is salted per process and would make
the history differ between runs.

**The wording is careful.** *Suspected loss*, *needs verification*,
*unusual pattern*. No theft verdicts, no proof of anything.

---

## Repository layout

```
app/
  config.py            paths, confidence policy, versions, the platform clock
  storage.py           SQLite schema, WAL, transactions, the reject log
  models.py            RoleSignal, FusedAssessment, Evidence, case states
  ingest/              strict loader, quirks, referential checks, generator
                       + incident_generator.py  the synthetic incident catalogue
                       + verify_incidents.py   the known-answer bench (144 checks)
                       + verify_containment.py the gates must not touch the artefact (11 checks)
                       + gate_db.py           per-gate throwaway database redirect
  roles/               the four intelligence roles
  fusion/              the conflict-aware policy, the fallback ranker
  api/                 FastAPI app, case workflow, scenario replay, ranking
  web/                 the operator UI (HTML/CSS/JS) and its two gates
  resilience/          the five-condition failure demonstration
  loadtest/            the load-test harness and its raw results
docker/                the container entrypoint and the Data_Pack stager
docs/                  the documentation set
```

## Branch

This work lives on branch **`three`** and is self-contained: nothing here
depends on another branch of the repository.

| Branch | Purpose |
|---|---|
| `main` | Stable, default |
| `one` | Working branch one |
| `two` | Working branch two |
| `three` | **This branch** — the NRW Command Platform |
