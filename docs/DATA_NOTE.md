# Data note

**Required by the problem statement (section 12.4):** *how you augmented or
generated data, your assumptions, and the limitations.*

This note describes exactly what the platform consumes, what we added, why,
and where the result should not be trusted.

---

## 1. What the starter pack gives us, and why it is not enough

The `Data_Pack` is small by design. The problem statement says so plainly:

> Starter data is intentionally small: metrics cover four days for three
> DMAs and a single day for the rest, and map polygons cover only a subset
> of DMAs. You are required to extend the history (generated or public
> data, clearly labelled) so your temporal baselines cover a meaningful
> window.

Measured, after loading the baseline unchanged:

| Table | Rows in the starter pack |
|---|---|
| `dma_master` | 8 DMAs |
| `dma_metrics` | 17 rows (4 days for 3 DMAs, 1 day for the rest) |
| `citizen_reports` | 5 rows |
| `work_orders` | 4 |
| `pressure_events` | 3 |
| `critical_sites` | 5 |
| `crews` | 5 |
| `landmark_gazetteer` | 8 |
| `dma_boundaries` | 2 polygons |

**Why this is a problem, specifically.** The `temporal_nrw` role measures a
DMA's loss against *its own baseline*. With one observation there is no
baseline. A one-day DMA cannot have a trend, so the role can only ever say
"I have no history" — which makes it useless for exactly the DMAs a
coordinator most needs to compare. A CUSUM or a least-squares slope needs
a window; four days is barely a window.

**Two days before the platform clock.** The starter pack's rows sit at the
*end* of the extended window, so the generated history has to run
*backwards* from the clock to give those rows a past.

---

## 2. What we added

### 2.1 The extended metric history — 35 days per DMA

`app/ingest/generator.py`, configured by `EXTENDED_HISTORY_DAYS = 35` in
`app/config.py`.

| | |
|---|---|
| Rows generated | **271** |
| Window | 35 days ending at the platform clock, `2025-12-01T18:00:00Z` |
| Label | `source = "generated_baseline"` |
| Generator version | `history-generator-1.0.0` |

**The starter rows are never modified.** The generator *skips* any date the
starter pack already covers, so the original row stays the authoritative
record for its own date. The originals are also left byte-unchanged and
kept under `source = "starter_pack"`. A reviewer can separate the two
with a single query:

```sql
SELECT source, COUNT(*) FROM dma_metrics GROUP BY source;
-- generated_baseline | 271
-- starter_pack       |  17
```

### 2.2 The extended report history — 24 additional reports

| | |
|---|---|
| Rows generated | **24** |
| Label | `source = "generated_baseline"` |

Report **volume is proportional to whether the DMA actually has a fault**:
six for a DMA with a leak, two for a DMA without one. This matters more
than it looks. If every DMA generated the same number of complaints, the
citizen role would fire everywhere and stop carrying information — a
complaint volume that is the same everywhere tells the operator nothing
about where the problem is.

Every generated report is anchored to a **real landmark from the
gazetteer**, so the text resolves to a real DMA. A synthetic landmark
would simply never resolve, and the role would look broken rather than
quiet.

### 2.3 Nothing else was added

No public weather dataset, no OSM extract, no rainfall. The problem
statement allows them ("You may use public weather/OSM data with
citation"); we did not need them, and an uncited or half-integrated
dataset is a liability in a demo. The one optional input named in the
statement, `samples/holdout_injection.csv`, is **not** used by the
production path — the statement says it is "for your own validation".

---

## 3. How the generator works

### 3.1 The per-DMA profile is derived from the starter rows

Each DMA's steady state is computed from its own clean starter rows:

- `base_night_flow`, `base_inflow`, `base_consumption` — the means of the
  rows flagged `ok` with no anomaly tag.
- The noise band **brackets** the observed range rather than clustering
  around the mean. The band is `base ± spread/2`, with a floor of 0.6 so a
  single-row DMA cannot produce a zero-width band.

The bracketing matters concretely: Scenario E normalises `DMA-GUL-014` to a
night flow of 18.9, and that value must land inside the band with margin on
both sides. A band that merely *touched* its target would break the moment
the noise draw changed.

### 3.2 Events are anchored to timestamps, not to window offsets

This is the single most important detail in the generator.

The starter pack puts GUL-014's leak onset on `2025-12-01` — which is the
platform clock, i.e. at the very **end** of the generated window. Had we
anchored the onset to a window offset, the leak would have been placed at
the **start** of the window and back-dated by 35 days. The generated
history would then have quietly contradicted the starter pack: the DMA
would have looked like it had been leaking for a month, and the temporal
role would have ranked it for a reason that had already been resolved.

Instead, each event is anchored to the **timestamp of its first tagged
starter row**:

| DMA | Event | Anchored at |
|---|---|---|
| `DMA-GUL-014` | `physical_leak_onset` | the starter row's timestamp |
| `DMA-MDP-007` | `physical_leak_onset` | the starter row's timestamp |
| `DMA-MDP-007` | `heat_demand_surge` | the starter row's timestamp |
| `DMA-DHN-003` | `billing_batch_artifact` | the starter row's timestamp |

### 3.3 The three event effects

**A physical leak** ramps over the days that follow its onset:

```
growth = min(1.0, 0.35 + 0.16 * days_since_onset)
night_flow  += base_night_flow * 0.30 * growth
inflow      += (base_night_flow * 0.30 * growth) * 24 * 0.85
```

Night flow rises and inflow follows. This is what makes it *physical*: a
metering error would not move the night flow.

**A heat demand surge** raises consumption and inflow but **not** night
flow:

```
consumption *= 1.0 + 0.07 * min(3, days_since_onset + 1)
inflow     += (consumption - base_consumption)
```

The absence of a night-flow step is the discriminator between a demand
surge and a leak. The fusion policy leans on exactly this distinction.

**A billing-batch artefact** spikes consumption on one day with no
physical change at all, and is flagged `billing_batch`. This is the
artifact signature: consumption rises without inflow following, so
apparent loss goes **negative**.

### 3.4 Effects compose; the tag reports the dominant anomaly

A day can genuinely carry both a demand surge and a leak onset. The schema
has a single `ground_truth_tag`, so the tag reports the **dominant**
anomaly in the order leak > heat surge > billing artefact, while **every
effect is still applied**. Masking a leak behind a surge tag would hide a
real physical leak from the temporal role — the tag is a convenience for
validation, not a mechanism.

### 3.5 Determinism

Every stochastic component is seeded with a `blake2b` digest of
`(purpose, dma_id, generator_version)`, not with Python's built-in
`hash()`. `hash()` is salted per process, so the same run on two machines
would produce two different histories — which would make the demo
irreproducible and the load-test report meaningless.

```python
# app/ingest/generator.py
def stable_seed(*parts: str) -> int:
    digest = hashlib.blake2b("|".join(parts).encode("utf-8"), digest_size=8)
    return int.from_bytes(digest.digest(), "big")
```

The master seed is `RANDOM_SEED = 20261201` in `app/config.py`.

---

## 4. The physical invariants we enforce

The generator is not free to produce any numbers. Four invariants are
enforced on every generated row, and `app/ingest/generator.py`'s
`check_invariants` asserts them.

**I1 — night flow is below the hourly average inflow.** A zone cannot
supply more water at night than it supplies on average. Enforced *before*
rounding, and re-checked after.

**I2 — metered consumption cannot exceed total inflow.** Consumption above
inflow means the DMA produced water, which is impossible. The floor is a
small tolerance (consumption ≤ inflow × 0.995), so a genuine small loss
survives.

This one deserves a note. A small negative apparent loss *is* a metering
artefact, and the starter pack contains one on purpose (the
`billing_batch` row). We deliberately do **not** generate such values
routinely: if the generator produced negative losses every day, the
temporal role would learn to treat an impossible value as normal — and
would then **miss the real billing-batch scenario**, which is precisely
what that scenario exists to test.

**I3 — a leak must still show as a rising night flow.** The ramp is applied
before the guards, and the guards only ever shrink values, so the leak
signature survives.

**I4 — values are rounded to one decimal, matching the pack's convention.**

---

## 5. The quirks we handle rather than "clean"

The problem statement is explicit that *the pack is not pre-cleaned*. Every
quirk below is handled in `app/ingest/quirks.py` and `app/ingest/loader.py`,
and the handling is asserted by the ingest gate.

| Quirk | Handling |
|---|---|
| `data_quality_flags` is a string in CSV but an **array** in the schema | We validate against the **array** form (the schema's own contract) and persist the pipe-joined string, because the SQLite column is TEXT |
| `duplicate_of` is set on only some duplicate reports | The others are caught by text and time similarity in the NLP role's clustering |
| Reports mix Bangla, English and Banglish; the language label is sometimes wrong | The symptom matcher works on the **text**, not on the `language` column. The label is not trusted |
| Some reports lack `lat`/`lon`, or are ambiguous | Resolution falls through: gazetteer → explicit hint → nearest DMA by geography. Ambiguity is recorded, not guessed away |
| Some scenario overlays carry flags but no metric values (Scenario C) | The overlay applies **flags only**, retaining the last known readings and their **original** observation timestamps |
| `work_orders.csv` writes a missing assignee as the literal string `"null"` | `normalise_null_token` converts the string `"null"` to a real null |
| A `billing_batch` row raises consumption but not inflow, so apparent loss goes negative | Recognised as the artifact signature, not a leak. The temporal role's `loss_without_night_signature` pattern fires |
| `samples/invalid_ingest.csv` | Loaded **separately** from the baseline; every row must be rejected and logged |

---

## 6. The reject log

Rejections are recorded in `ingest_rejects` with a machine-readable
`reason_code`, the offending field, and a detail string. **The raw row is
never stored**, because a rejected row is by definition the row most
likely to contain malformed or sensitive content.

The reason codes in use:

| Code | Meaning |
|---|---|
| `VALUE_NOT_NUMERIC` | A numeric field held something that is not a number |
| `VALUE_NEGATIVE` | A value was negative where it cannot be |
| `TIMESTAMP_INVALID` | The timestamp is not ISO-8601 UTC |
| `REQUIRED_FIELD_MISSING` | A required field was absent or empty |
| `FLAG_NOT_IN_ENUM` | A `data_quality_flags` token is not in the schema's enum |
| `DMA_UNKNOWN` | The `dma_id` is not in `dma_master` |

Measured: the pack's `invalid_ingest.csv` has 6 rows; **6 rejected, 0
accepted**, and the metrics table is unchanged afterwards. The reject log
is readable at `GET /api/ingest/rejects`.

---

## 7. `ground_truth_tag` is not fed into the ranking

The problem statement says:

> `ground_truth_tag`, when present, is for your offline validation only – do
> not feed it into production ranking logic.

The tag is stored in the metrics table, because it is part of the schema
and removing it would break validation. **No role reads it.** The fusion
policy's inputs are the four role signals, and those roles read only the
measurement columns. The tag exists so that a human can ask "did the
platform rank the right DMA first?" and get an answer.

---

## 8. Assumptions

These are the things we decided that the data did not tell us.

1. **A 35-day window is a meaningful baseline.** Long enough to cover a
   weekly demand cycle and to give a least-squares slope something to fit,
   short enough that a leak onset is not diluted. The window is a
   constant in `app/config.py`, so it can be changed and re-measured.

2. **Night flow is sampled inside the DMA's own pre-leak band.** The band
   is derived from the observed range, not from a textbook NRW ratio. The
   problem statement warns that "night-flow figures here are not meant to
   match real network ratios", and we took that literally: **no absolute
   NRW ratio is used anywhere in the platform.** Every comparison is
   against a DMA's own history.

3. **Friday and Saturday draw ~4% more water.** A day-of-week shape, not a
   specific Bangladeshi holiday calendar. We have no holiday data, so we
   did not invent one.

4. **Complaints follow physical faults, not the other way round.** Only a
   leak makes residents complain; a demand surge or a billing artefact is
   invisible from the street. This is why a faulty DMA gets six generated
   reports and a healthy one gets two.

5. **The platform clock is pinned to `2025-12-01T18:00:00Z`.** It is
   overridable with `NRW_NOW`. Pinning it makes the demo, the tests and
   the load-test report agree on what "now" means, and keeps the leak
   onset at the end of the window rather than somewhere arbitrary.

6. **Two of the eight DMAs have no boundary polygon.** The starter pack
   ships 2 polygons for 8 DMAs. We did **not** fabricate the missing six:
   a made-up boundary is worse than an honest gap, and the map says so on
   screen ("Only 2 of 8 DMAs have polygons in the starter pack"). The map
   still draws all 8 DMA centres, so every DMA is locatable.

---

## 9. Limitations

Honest limits, in descending order of how much they should worry you.

1. **The history is synthetic and the platform can only be as good as it.**
   The extended baseline is generated, not observed. It is internally
   consistent and physically plausible, and it exercises the roles
   properly — but a real deployment's baselines come from real SCADA
   history. Nothing in the platform distinguishes generated history from
   observed history, because in production there would only be observed
   history.

2. **The validation is not a real accuracy evaluation.** We can ask "does
   the platform rank the DMA with a known leak above the DMAs without
   one?" and the answer is yes. But `ground_truth_tag` exists on **five**
   rows in the whole dataset, one or two per affected DMA. That is a
   sanity check, not a measured accuracy with a confidence interval. We
   have **not** computed a precision/recall figure, and any such figure
   from five labelled rows would be noise.

3. **Eight DMAs is a small evaluation surface.** With 8 DMAs, the
   platform's ordering is easy to get right by accident. The mechanisms
   are general — the policy reads roles, not DMA ids — but the *evidence*
   that they generalise is thin.

4. **The noise model is Gaussian-ish and independent per day.** Real
   network noise has autocorrelation (a dry week, a cold snap, a
   sensor drifting). We did not model that, so the temporal role's
   baselines are cleaner than reality.

5. **No rainfall.** A heavy rain day raises inflow and depresses night
   flow in reality. Rainfall is listed as *optional* in the problem
   statement, and we left it out rather than integrating a partial,
   uncited dataset. The temporal role would need rainfall to avoid
   misreading a storm as a leak.

6. **The billing artefact is generated once, on one day.** Real billing
   artefacts cluster around batch runs. Our generator reproduces the
   *signature* correctly but not the *frequency*.

7. **The report generator is simple.** It composes symptom phrases around
   a real landmark. Real reports are messier — typos, mixed scripts,
   sarcasm, posts about other DMAs. The generator produces text that the
   NLP role parses cleanly, so the role is tested on a kinder corpus than
   reality. The starter pack's own 5 reports, which are messier, are
   kept and do exercise the harder paths.

8. **No customer PII, deliberately.** All identities are synthetic, and
   the reject log does not store raw rows. This is a constraint we
   imposed to satisfy the guardrails, not a data limitation.

---

## 10. Reproducing the data

```bash
python -m app.ingest.loader          # loads the baseline + generates the history
python -m app.ingest.verify_phase1   # 23 checks: schemas, referential integrity, invariants
```

To rebuild from scratch:

```bash
rm -f data/nrw.db data/nrw.db-wal data/nrw.db-shm
python -m app.ingest.loader
```

The result is deterministic: the same pack and the same seed produce the
same 271 metric rows and the same 24 reports, on any machine.
