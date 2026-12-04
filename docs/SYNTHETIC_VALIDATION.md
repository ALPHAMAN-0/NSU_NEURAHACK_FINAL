# Synthetic incident validation — the known-answer bench

**Branch `three` · NeuraHack 2026 Final**

This file documents the synthetic-incident bench: the harness that generates
incidents with a **declared ground truth**, runs the platform's own detection
against them, and scores the result against an **independent answer key**.

It exists to answer one question honestly:

> Is this platform suitable for real-world implementation, or does it merely
> produce plausible-looking output?

The answer this bench gives is **yes for the cases it covers, and here are the
two places where it does not**. Both gaps are stated with measured numbers in
§7, and neither is patched — `app/fusion/` was out of scope for this change.

Every number in this file was produced by running the gate. Nothing is
estimated.

```
.venv/Scripts/python.exe -m app.ingest.verify_incidents
```

**Result: 144 passed, 0 failed.**

---

## 1. Why a bench and not more rows

The Data_Pack is a *sample*, and it is a small one. It cannot answer "does the
platform tell a progressive leak from a billing artefact?" because the sample
contains no billing artefact, no heat surge, and no sub-threshold leak. It
contains one abrupt leak (MDP-007) and one progressive leak (GUL-014) and
nothing else.

So the bench does not add rows to the sample. It builds a **known-answer
test**: for each synthetic incident we know the answer *before the platform
sees it*, we ask the platform what it thinks, and we compare.

The comparison is only meaningful if the answer key is independent. If the
bench imported `app.roles.temporal_nrw` to compute the expected patterns, a
shared bug would cancel out and the gate would pass while the platform was
wrong. **The bench never imports `app.roles.*`.** Its `predict_patterns()`
recomputes the thresholds from the raw generated rows, from the rules written
out in §4.

The bench is also **opt-in and isolated**. The demo database is never touched:
the harness sets `NRW_DB_PATH` to `data/nrw_test.db` *before the first `app`
import* (because `app/storage.py` caches its connection in a
`threading.local()`, so mutating `config.DB_PATH` at runtime is a no-op), and
then asserts that the demo database's **content fingerprint** is unchanged
before and after the run.

The fingerprint is taken over the database's *logical content* — every row of
every table, in a stable order — not over the bytes of the `.db` file.
That distinction is not pedantry: `data/nrw.db` runs in WAL mode, so a
write is appended to the `-wal` sidecar and the main file's bytes do not
change. An earlier version of this harness hashed the file and the
containment check **passed while a synthetic row was demonstrably in the
demo database** — a negative control that inserted one row found the file
hash unchanged. The content fingerprint was introduced to fix that, and the
same negative control now confirms it fires. Measured:
`a04ad11112b26702efed913a1d9e9459` both times.

---

## 2. How a synthetic DMA is built

Each incident gets **its own new DMA** in a reserved range (`DMA-SYN-###`),
never an overlay on a real one. Two reasons:

1. `dma_metrics` has `UNIQUE (dma_id, ts, source)` (`app/storage.py:49`), so an
   overlay on a real DMA would collide.
2. An overlay would confound the incident with the baseline's own leak
   signature — the synthetic DMA would be measured against a dirty control.

Each synthetic DMA is built in two steps:

1. a **clean baseline series**, drawn exactly like a baseline DMA, with night
   flow strictly below `inflow_kl / 24` on every row (a negative apparent loss
   is impossible on a clean day) and night flow inside a tight band;
2. the **incident**, applied as an explicit offset derived from
   `stable_offset(...)` / `stable_seed(...)` — *not* as an extra draw from the
   shared RNG.

Step 2 matters and was measured. The generator's RNG is **sequential per DMA**
(`rng = random.Random(stable_seed("metrics", dma_id, config.GENERATOR_VERSION))`
at `app/ingest/generator.py:198`), so consuming an extra draw shifts every
later day and destroys the match between a synthetic DMA and its control. The
incident generator uses a distinct seed namespace so the synthetic series
cannot collide with the baseline series.

Every synthetic row carries `source = "generated_incident"`, which is what
makes the rows separable from `generated_baseline` rows and removable by a
reset.

---

## 3. The 14 cases

Fourteen cases: every incident shape the platform claims to handle, plus the
traps that a demo would never show.

| ID | DMA | Incident | Expected detection | Why it exists |
|---|---|---|---|---|
| INC-01 | `DMA-SYN-001` | abrupt leak: night flow +6.72 kL/h in one day | loss step-up + night step-up → `acoustic_survey` | the MDP-007 shape (abrupt onset) |
| INC-02 | `DMA-SYN-002` | progressive leak: night 18.2 → 21.5 over 4 days, monotonic | loss trending up + night step-up → `acoustic_survey` | the GUL-014 shape (progressive) |
| INC-03 | `DMA-SYN-003` | billing over-charge: metered consumption exceeds inflow, loss negative | `impossible_negative_loss` → `meter_audit` | the JTR-002 shape; also probes whether `loss_without_night_signature` mis-fires on a negative recent mean |
| INC-04 | `DMA-SYN-004` | billing batch artefact: metered jumps, loss ≈ 0 | **no** leak pattern → `monitor` | the documented "suppress leak urgency" case |
| INC-05 | `DMA-SYN-005` | report flood: 10 citizen reports, metrics flat | conflict → confidence ≤ 0.45, `verify_first` | the Scenario B shape |
| INC-06 | `DMA-SYN-006` | stale pressure feed | degraded `hydraulic_stress`, review required | the Scenario C shape |
| INC-07 | `DMA-SYN-007` | heat surge: inflow +36, consumption +40, night +0.2 | **no** leak pattern (thermal, not a leak) | the Scenario D dual-cause shape, heat leg |
| INC-08 | `DMA-SYN-008` | dual cause: night +3% / loss 22.5% **and** heat surge | both narratives present → `acoustic_survey` | the Scenario D dual-cause shape |
| INC-09 | `DMA-SYN-009` | duplicate citizen reports, no hint, no geo | dedup clusters, not N reports | the Scenario B dedup leg |
| INC-10 | `DMA-SYN-010` | closed work order, prior leak | rank refresh, prior WO merged, assignee preserved | the Scenario E shape |
| INC-11 | `DMA-SYN-011` | sub-noise leak: night +0.12 kL/h | **no** pattern (below the detection floor) | the false-negative boundary |
| INC-12 | `DMA-SYN-012` | just-above-floor leak | pattern fires | the true-positive boundary — pairs with INC-11 |
| INC-13 | `DMA-SYN-013` | extreme leak: night +24.00 kL/h | pattern fires — **magnitude saturates the score** | a known policy gap to *report*, not fix (§7.1) |
| CTL-01 | `DMA-SYN-014` | no incident (control) | no pattern, quiet, lowest priority | the matched control for every incident above |

**INC-11 and INC-12 are the pair that make the bench honest.** A single
"the platform detects a leak" case proves only that *something* fired. These
two bracket the detection floor from both sides, so the bench proves the
threshold is where it claims to be.

---

## 4. The independent answer key

The key is re-implemented inside the harness. It **never imports
`app.roles.*`**. It recomputes, from the raw generated rows:

- `night_flow_step_up` — recent night mean minus baseline night mean exceeds
  `max(std(baseline nights) × 2.0, baseline night mean × 0.05)`;
- `night_flow_spike_latest_day` — last night exceeds
  `baseline + max(baseline × 0.10, 1.0)`;
- `loss_step_up` — step change exceeds `max(baseline std × 2.0, baseline mean × 0.05)`;
- `loss_spike_latest_day` — last loss exceeds `baseline mean + max(baseline mean × 0.25, 15.0)`;
- `loss_trending_up` — slope per day > 0, n ≥ 7, and `slope × 7 > max(baseline std, baseline mean × 0.05)`;
- `impossible_negative_loss` — any row where `inflow_kl − metered_consumption_kl < 0`.

These are the rules as stated in `app/roles/temporal_nrw.py:78`. Where the
harness had to reproduce a rule the role implements differently, the harness
says so in its own docstring rather than silently diverging.

The gate asserts three things per case, and the third is the important one:

1. the **declared** expected patterns are present;
2. the **forbidden** patterns are absent;
3. the **independent key** agrees with the declaration.

Check 3 is what makes checks 1 and 2 mean something. If the key and the
declaration disagree, the case is reported as a failure — the harness does not
get to decide which of them is right.

---

## 5. The detection floor, computed rather than assumed

The floor is **derived from the baseline the generator actually produced** —
the observed `std(baseline nights)` and the observed baseline night mean — and
then the two bracketing incidents are placed relative to it.

| | INC-11 (must stay silent) | INC-12 (must be found) |
|---|---:|---:|
| night-flow floor | 0.5972 kL/h | 0.6000 kL/h |
| apparent-loss floor | 3.2134 kL/day | 2.7108 kL/day |
| declared floor multiple | 0.8× | 1.6× |
| **measured** night step | +0.1367 kL/h | +0.9200 kL/h |
| **measured** loss step | +2.6467 kL/day | +23.0667 kL/day |

Both cases sit on the correct side of both floors, and the harness asserts it
rather than trusting the numbers above. This is the measurement that says the
platform's sensitivity is where the policy says it is, and not merely that
"something fired".

**The loss rule is the tighter detector**: ≈ 3.21 kL/day of apparent loss,
against a night-flow floor of ≈ 0.60 kL/h, which expressed as a daily rate
is ≈ 14.33 kL/day. So a leak has to move the apparent loss by roughly a
quarter of what it has to move the night flow by, measured in the same
units. A leak that does not move night flow but does move apparent loss is
detectable — that is exactly the billing-artefact ambiguity, and
INC-03/INC-04 exercise it.

---

## 6. Results

### Phase A — 14 isolated cases, each on its own

All 14 pass. Measured outcomes:

| Case | Priority | Confidence | `next_step` | Conflict | Degraded | Review |
|---|---:|---:|---|:--:|:--:|:--:|
| INC-01 | 0.527 | 0.600 | `acoustic_survey` | no | yes | yes |
| INC-02 | 0.514 | 0.600 | `acoustic_survey` | no | yes | yes |
| INC-03 | 0.179 | 0.545 | `meter_audit` | no | yes | yes |
| INC-04 | 0.043 | 0.545 | `monitor` | no | yes | yes |
| INC-05 | 0.237 | **0.450** | `verify_first` | **yes** | no | yes |
| INC-06 | 0.074 | 0.589 | `monitor` | no | yes | yes |
| INC-07 | 0.043 | 0.545 | `monitor` | no | yes | yes |
| INC-08 | 0.339 | 0.545 | `acoustic_survey` | no | yes | yes |
| INC-09 | 0.185 | **0.450** | `verify_first` | **yes** | no | yes |
| INC-10 | 0.046 | 0.545 | `monitor` | no | yes | yes |
| INC-11 | 0.086 | 0.545 | `monitor` | no | yes | yes |
| INC-12 | 0.504 | 0.600 | `acoustic_survey` | no | yes | yes |
| INC-13 | 0.557 | 0.600 | `acoustic_survey` | no | yes | yes |
| CTL-01 | 0.046 | 0.545 | `monitor` | no | yes | yes |

Read the confidence column as the platform's own honesty about itself:

- **Conflict caps at 0.45.** INC-05 and INC-09 both land exactly on 0.450 —
  ten citizen reports against flat metrics produce *a conflict and a
  verification*, never a repair crew.
- **Degradation caps at 0.60.** INC-01/02/06/12/13 all land at or below 0.600.
- **A single contributing role caps at 0.50**; the floor is 0.35.

Two specific results worth naming:

- **INC-03 does not mis-fire.** The concern was that `loss_without_night_signature`
  would fire on a recent mean that has gone *negative*, sending a billing
  artefact to a leak crew. It does not: the platform observes exactly
  `['impossible_negative_loss']` and routes to `meter_audit`. The negative
  apparent loss is read as the data-integrity signal it is. The rule cannot
  fire here for a structural reason, not a lucky threshold — see §7.2.
- **INC-04 produces no pattern at all** and routes to `monitor`. A billing
  batch that moves the apparent loss *down* is correctly not read as a leak,
  and correctly not read as an urgent event either.
- **The dedup works.** INC-05 declares 10 report rows with 4 duplicates and
  the platform counts **6** distinct observations. INC-09 declares 8 rows with
  4 duplicates and the platform counts **4**. The count of rows is never
  mistaken for the count of observations.

### Phase B — one combined world

All 13 incident DMAs plus the control plus the 8 baseline DMAs live in the
same database simultaneously — **22 DMAs**. This is the real-world test: a
detection that only works in isolation is not a detection.

| Rank | DMA | Priority | Confidence | Review | Degraded | `next_step` |
|---:|---|---:|---:|:--:|:--:|---|
| 1 | `DMA-MDP-007` | 0.743 | 0.855 | no | no | `acoustic_survey` |
| 2 | `DMA-GUL-014` | 0.717 | 0.847 | no | no | `acoustic_survey` |
| 3 | `DMA-SYN-013` | 0.557 | 0.600 | yes | yes | `acoustic_survey` |
| 4 | `DMA-SYN-001` | 0.527 | 0.600 | yes | yes | `acoustic_survey` |
| 5 | `DMA-SYN-002` | 0.514 | 0.600 | yes | yes | `acoustic_survey` |
| 6 | `DMA-SYN-012` | 0.504 | 0.600 | yes | yes | `acoustic_survey` |
| 7 | `DMA-SYN-008` | 0.339 | 0.545 | yes | yes | `acoustic_survey` |
| 8 | `DMA-DHN-003` | 0.276 | 0.450 | yes | no | `verify_first` |
| 9 | `DMA-SYN-005` | 0.237 | 0.450 | yes | no | `verify_first` |
| 10 | `DMA-SYN-009` | 0.185 | 0.450 | yes | no | `verify_first` |
| 11 | `DMA-SYN-003` | 0.179 | 0.545 | yes | yes | `meter_audit` |
| 12 | `DMA-MDP-019` | 0.177 | 0.630 | no | no | `monitor` |
| 13 | `DMA-JTR-002` | 0.159 | 0.675 | no | no | `monitor` |
| 14 | `DMA-MOT-012` | 0.153 | 0.660 | no | no | `monitor` |
| 15 | `DMA-UTT-011` | 0.149 | 0.660 | no | no | `monitor` |
| 16 | `DMA-BRD-005` | 0.147 | 0.660 | no | no | `monitor` |
| 17 | `DMA-SYN-011` | 0.086 | 0.545 | yes | yes | `monitor` |
| 18 | `DMA-SYN-006` | 0.074 | 0.589 | yes | yes | `monitor` |
| 19 | `DMA-SYN-010` | 0.046 | 0.545 | yes | yes | `monitor` |
| 20 | `DMA-SYN-014` | 0.046 | 0.545 | yes | yes | `monitor` |
| 21 | `DMA-SYN-004` | 0.043 | 0.545 | yes | yes | `monitor` |
| 22 | `DMA-SYN-007` | 0.043 | 0.545 | yes | yes | `monitor` |

What the combined world shows:

- **All 22 DMAs are ranked.** Nothing is dropped when the world gets busy.
- **All 14 synthetic DMAs survive** — every detection from Phase A is intact
  in the presence of the other 21 DMAs. The bench asserts this per incident.
- **The four true leaks (INC-01, INC-02, INC-12, INC-13) sit at ranks 3–6**,
  immediately below the two real baseline leaks and immediately above
  everything quiet.
- **The conflict cases sit in the middle** (ranks 8–10, `verify_first`), not at
  the top. The platform does not let a report flood outrank a measured
  physical signature.
- **The billing artefact (INC-03) sits at rank 11**, below the real leaks and
  routed to `meter_audit` — not to a leak crew.
- **The sub-threshold leak (INC-11) and the heat surge (INC-07) sit at ranks
  17 and 22**, in `monitor` — the platform is quiet where it should be quiet.
- **The control (CTL-01, rank 20) does not outrank the quiet baseline DMAs**
  (max quiet baseline = 0.276), and carries no risk pattern in the combined
  world.

### Containment

Three assertions guard the demo artefact:

- the demo database's **content fingerprint** is identical before and after
  the run — `a04ad11112b26702efed913a1d9e9459` both times;
- **0 synthetic metric rows** are found in the demo database;
- **0 synthetic rows survive** a reset of the test database.

The fingerprint is a **content** digest, not a file-bytes digest. That is a
measured correction, not a preference. `data/nrw.db` runs in WAL mode, so a
write lands in the `-wal` sidecar and the main `.db` file's bytes are
unchanged. A negative control that inserted one synthetic row into the demo
database found the **file** hash identical before and after — the containment
check passed while the demo artefact was contaminated. The content digest
(every row of every table, in a stable order) catches it, and the same
control confirms all three assertions fire and that the gate exits non-zero
on a contaminated demo database.

The gate also asserts, for every DMA in both phases, that **no
`ground_truth_tag` reached the runtime features**. The answer key lives in the
harness and nowhere else.

---

## 7. What the bench found — the honest gaps

### 7.1 Priority saturates above ~24 kL/h of night flow (real, unpatched)

**This is a genuine defect in the scoring policy, and it is reported here
rather than patched** — `app/fusion/` was out of scope for this change.

The magnitude term in the temporal role is
`0.25 × clamp((step_ratio − 1.0) / 0.5, 0, 1)`
(`app/roles/temporal_nrw.py:258`), which saturates once the step ratio
reaches 1.5. Measured, by sweeping the magnitude of an abrupt leak through
the real pipeline — the INC-01 incident with its `night_offset` set to each
value and its `loss_offset` held at the same proportion (the ratio
135.0 / 6.72 = 20.09 that INC-01 itself uses), so the leak keeps its
realistic shape as it grows:

| night-flow step | loss step | step ratio | role score | fused priority |
|---:|---:|---:|---:|---:|
| 1.00 kL/h | 20.09 kL/day | 1.273 | 0.686 | 0.361 |
| 2.00 kL/h | 40.18 kL/day | 1.546 | 1.000 | 0.508 |
| 3.00 kL/h | 60.27 kL/day | 1.820 | 1.000 | 0.512 |
| 4.00 kL/h | 80.36 kL/day | 2.093 | 1.000 | 0.516 |
| 6.72 kL/h | 135.00 kL/day | 2.835 | 1.000 | 0.527 |
| 9.00 kL/h | 180.80 kL/day | 3.458 | 1.000 | 0.536 |
| 12.00 kL/h | 241.07 kL/day | 4.278 | 1.000 | 0.548 |
| **18.00 kL/h** | 361.61 kL/day | 5.917 | 1.000 | **0.557** |
| **24.00 kL/h** | 482.14 kL/day | 7.556 | 1.000 | **0.557** |
| **48.00 kL/h** | 964.29 kL/day | 14.113 | 1.000 | **0.557** |

**The fused priority stops responding to magnitude at 24 kL/h.** A 24 kL/h
catastrophe and an 18 kL/h one score *identically* — 0.557 on both, to three
decimal places. Across the whole range from 1 to 48 kL/h the fused priority
moves only from 0.361 to 0.557, because the magnitude term is one of four
weighted contributions and it saturates.

Two consequences, stated plainly:

1. **The platform cannot express "catastrophe".** There is no rule that says
   "this leak is 4× the largest leak we have seen, escalate before dispatch".
   The magnitude information is in the evidence drawer but it is not in the
   rank.
2. **INC-13 illustrates it.** A +24 kL/h leak scores 0.557, only 0.030 above
   the +6.72 kL/h INC-01 at 0.527. A nearly fourfold increase in the leak
   buys 0.030 of priority.

The correct fix is a magnitude-out-of-range rule in the fusion policy — an
explicit "verify before dispatch, this is outside our experience" branch for
steps beyond the historical envelope — rather than an unbounded score, which
would let one outlier DMA monopolise the top of the queue. **We have not
implemented it**, because changing the scoring policy mid-project would
invalidate the ranking behaviour that the rest of the platform is validated
against, and because it is better to ship a documented gap than an untested
patch.

### 7.2 The negative-loss mis-fire risk: structurally cleared

The bench was written expecting `loss_without_night_signature` to fire on
INC-03, where the recent mean apparent loss goes negative — a billing
artefact dressed up as a leak. **It does not.** The platform observes exactly
`['impossible_negative_loss']` and routes to `meter_audit`.

The important question is *why*, because "the threshold happened to fall the
right way" is a different claim from "the rule cannot mis-fire". Measured, by
probing the role's preconditions directly:

| Case | `step_change` | `loss_step_up` needs | `last_loss` | spike needs | flags |
|---|---:|---:|---:|---:|---|
| INC-03 as generated | −126.100 | > 3.432 | −126.100 | > 29.823 | `['impossible_negative_loss']` |
| adversarial: baseline mean 0.544, last loss −12.0 | −12.544 | > 0.027 | −12.000 | > 15.544 | `['impossible_negative_loss']` |

**The rule is structurally unable to mis-fire here, not merely lucky:**

- `loss_spike_latest_day` requires `last_loss > baseline_mean + max(baseline_mean × 0.25, 15.0)`.
  A negative `last_loss` cannot exceed a positive baseline mean plus a
  positive constant.
- `loss_step_up` requires `step_change > max(baseline_std × 2.0, baseline_mean × 0.05)`.
  A *fall* in the loss makes `step_change` negative, and the floor is
  non-negative.

Both preconditions require the loss to have gone **up**. Every billing
artefact — whether metered consumption overshoots into a negative apparent
loss (INC-03) or jumps so the loss falls (INC-04) — moves the loss **down**,
so `loss_without_night_signature` cannot fire. The only way to fire it is a
loss that genuinely rises while the night flow stays flat, which is a
different fault shape entirely.

This is recorded here as a *cleared* risk rather than a silent pass: the
check runs on every gate execution, so a future change to the temporal role
that reintroduced the mis-fire would fail the gate rather than be missed.

### 7.3 What the bench does not cover

Stated so the result is not read as broader than it is:

- **One leak shape family per rule.** The bench generates synthetic series;
  it does not replay *historical* real incidents, because no labelled history
  exists in the Data_Pack.
- **No real hydraulic-network simulation.** `hydraulic_stress` is exercised
  through degraded and stale feeds (INC-06) and through the heat surge
  (INC-07), not through a modelled network.
- **No NLP accuracy measurement.** The citizen role is exercised through
  synthetic report clusters (INC-05, INC-09), not through a labelled corpus.
  `docs/RUBRIC_SELFCHECK.md` already records that `ground_truth_tag` exists on
  only 5 rows in the whole dataset, so any precision/recall figure computed
  from the sample would be noise.
- **Fourteen cases is not a statistical sample.** The bench is a
  known-answer test, not a benchmark with a confidence interval. It says the
  platform handles these fourteen shapes correctly; it does not put a number on
  its error rate in the field.

---

## 8. Reproducing it

The bench is a standard gate and is wired into the launcher:

```
./run.sh verify          # bash
.\run.bat verify         # Windows
```

The bench needs no server and no network. It creates its own database at
`data/nrw_test.db` and drops it between phases. To run it alone:

```
.venv/Scripts/python.exe -m app.ingest.verify_incidents
```

**Runtime dependencies: unchanged.** The bench uses only the standard library
plus the four packages already in `requirements.txt` (`fastapi`, `uvicorn`,
`jsonschema`, `httpx`). No numpy, no pandas, no sklearn, no pytest. The
Docker image still needs no build toolchain.

---

## 9. File map

| File | What it is |
|---|---|
| `app/ingest/incident_generator.py` | the incident catalogue and the synthetic-DMA builder — a sibling of `app/ingest/generator.py`, deliberately separate so the baseline generator is untouched |
| `app/ingest/verify_incidents.py` | the known-answer harness: the independent `predict_patterns()`, Phase A, Phase B, the floor derivation, the containment assertions |
| `app/ingest/verify_phase1` | the existing baseline ingest gate — **not** modified |
| `app/fusion/policy.py` | **not** modified — the two findings above are reported, not patched |
