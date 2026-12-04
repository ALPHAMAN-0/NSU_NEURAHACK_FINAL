# Resilience

**Required by the problem statement (section 10, deliverable 8):** *a
resilience demonstration.*

The problem statement lists five failure conditions and asks for **at least
one** to be demonstrated. We demonstrate **all five**, and the method
matters more than the count. We demonstrate a **sixth** of our own — three
of the four intelligence roles down at once — because it exercises a rule
the other five do not reach.

---

## 1. The method

Every condition is **induced on a live database** and the platform's
response is **measured**. Nothing in this document asserts that the
platform "handles" something — each claim below is a value the platform
actually produced while the failure was live, and each is asserted by a
check in `app/resilience/verify_resilience.py`.

```bash
python -m app.resilience.verify_resilience
# RESILIENCE GATE: 51 passed, 0 failed
```

The harness also proves it left **no residue**: the baseline ranking is
re-measured at the end and must be identical, and no overlay rows may
remain.

This approach found three real defects. See section 4.

---

## 2. The conditions

### 2.1 Model service unavailable → fallback ranker + manual review flag

**Induced by:** making the fusion policy raise, exactly as a missing model
file or a broken dependency would.

**Measured:**

| Property | Value |
|---|---|
| Platform mode | `fallback` |
| Queue length | 8 assessments — the same as the healthy queue |
| Every assessment degraded | yes |
| Next step | `manual_review` for all 8 — **never a repair crew** |
| Maximum confidence | 0.45 (ceiling 0.60) |
| Note | "the intelligent path is unavailable, so the rules-only fallback ranker produced this queue" |
| Error surfaced | `RuntimeError: model service unavailable: …` — disclosed, not swallowed |

The fallback ranker (`app/fusion/fallback.py`) uses **no learning and no
statistical machinery** — plain threshold rules over the raw tables. It is
not as good as fusion; the point is that it is **never silent**. Every
fallback assessment is degraded, capped, routed to a human, and carries
evidence saying it came from the fallback path.

### 2.2 Invalid ingest → reject + log

**Induced by:** loading `samples/invalid_ingest.csv` separately, as the
problem statement requires.

**Measured:**

| Property | Value |
|---|---|
| Rows | 6 |
| Rejected | **6** |
| Accepted | **0** |
| Metrics table | 288 rows before, 288 after — unchanged |
| Reason codes | `DMA_UNKNOWN`, `FLAG_NOT_IN_ENUM`, `REQUIRED_FIELD_MISSING`, `TIMESTAMP_INVALID`, `VALUE_NEGATIVE`, `VALUE_NOT_NUMERIC` |

Every rejection names the field that was wrong. The **raw row is never
stored** — only the reason code, the field and a detail string. The reject
log is readable at `GET /api/ingest/rejects` and countable at
`GET /api/ingest/stats`.

### 2.3 Low confidence → human review, no auto-dispatch

**Induced by:** two independent mechanisms, because there are two different
things to prove.

**(a) A conflict above the confidence floor.** Replaying Scenario B:

| Property | Value |
|---|---|
| Conflicted DMAs | 1 (`DMA-DHN-003`) |
| Confidence | 0.45 — capped by `CONFLICT_CONF_CAP` |
| Confidence floor | 0.35 |
| `review_required` | **true**, even though 0.45 > 0.35 |
| Next step | `verify_first`, not a repair crew |
| Review reason | names the disagreement and the floor |
| Alternatives shown | yes |

This is the case the floor alone would have missed: a conflicted
assessment sitting **above** the confidence threshold would have been
auto-dispatched.

**(b) The floor itself.** Raising `CONF_FLOOR` to 0.90 holds **8 of 8**
items, and every held item's next step is `verify_first` or
`manual_review` — never a straight dispatch to a crew.

### 2.4 DB / cache issue → retry, cached snapshot, degraded read-only UI

**Induced by:** ageing the cached snapshot past its TTL (so the service
tries to recompute) and making the recomputation fail with a
`sqlite3.OperationalError`.

**Measured:**

| Property | Value |
|---|---|
| Platform mode | `cached` |
| Queue length | 8 — complete, not truncated |
| Snapshot age | 21.0 s — recent, not stale garbage |
| Error disclosed | `OperationalError: unable to open database file` |
| Note | "the fresh computation failed, so the last known good ranking is being served" |

And with **no** cached snapshot to fall back on:

| Property | Value |
|---|---|
| Platform mode | `fallback` |
| Queue length | 8 — the platform still serves a queue |

The order of preference is: **fresh fusion → cached snapshot → rules-only
fallback**. The cached snapshot is preferred over the fallback because it
is the real ranking, computed moments ago; the fallback is a last resort.

### 2.5 One role down → fuse the remaining roles, surface the gap

**Induced by:** taking the citizen report feed away entirely, so the NLP
role has nothing to read.

**Measured:**

| Property | Value |
|---|---|
| Queue length | 8 — every DMA still present |
| Every assessment degraded | yes |
| Degraded role named | `citizen_nlp` — in `degraded_roles` **and** in the factor breakdown, marked degraded |
| Maximum confidence | 0.60 — capped |
| `review_required` | **true** for every assessment |
| Review reason | "citizen_nlp could not see its data; the citizen report feed did not return any data" |
| Priority score | still 0.625 at the top — **the remaining roles still contribute** |
| Conflicts | **none** — see below |

The last row is the subtle one, and it is section 3.2 below.

### 2.6 Three roles down → only one contributor survives

**Not in the problem statement.** This is our own sixth condition, added
because it exercises a rule the other five never reach: in
`app/fusion/policy.py`, **fewer than two contributing roles caps the
confidence at 0.50**, independently of any single role's degradation. With
one role down, three contributors remain and that rule never fires.

**Induced by:** taking down `citizen_nlp`, `hydraulic_stress` and
`temporal_nrw` at once, so only `impact_ranker` can still contribute.

**Measured:**

| Property | Value |
|---|---|
| Queue length | 8 — every DMA still present |
| Every assessment degraded | yes |
| Every assessment held | `review_required` = **true** for all 8 |
| Maximum confidence | **0.276** — below both the 0.50 two-role cap and the 0.60 degradation ceiling |
| Downed roles named | `citizen_nlp`, `hydraulic_stress`, `temporal_nrw` — all three, in `degraded_roles` and in the review reason |
| Conflicts | **none** — missing data does not manufacture a disagreement |
| Next step | `manual_review` for every assessment — **no assessment asks for a dispatch** |

The platform does not fall over and does not pretend. It ranks, says plainly
that three of its four intelligences could not see their data, and hands
the result to a person.

---

## 3. The platform's modes

The mode travels with every API response, so the operator can see what they
are looking at, and the load test can assert it.

| Mode | Meaning | Badge |
|---|---|---|
| `full` | Fusion ran over all four roles | green |
| `degraded` | Fusion ran, but one or more roles could not see their data | amber |
| `cached` | A stale-but-valid snapshot is being served because the fresh computation failed | blue |
| `fallback` | The rules-only ranker produced the queue | purple |

The mode appears in the header badge, in the queue payload, in the health
payload and in the map payload.

---

## 4. Three real defects the demonstration exposed

This is the strongest argument for writing the demonstration as **code that
induces failures** rather than as prose that describes them. (Two further
defects were found by the same habit applied to the gates themselves; those
are in section 5.)

### 4.1 The cached snapshot was unreachable

`RankingService.compute()` served the stale snapshot only on the
not-forced, TTL-expired path — and then **overwrote** `self._snapshot`
with the fallback. So the first failure destroyed the last known good
ranking, and `MODE_CACHED` could never be reached again.

**Fixed:** the stale snapshot now survives the outage and is replaced only
by a successful computation.

### 4.2 A degraded role did not force review

The review gate held an assessment on low confidence or on conflict, but a
**missing role** only capped the confidence at 0.60 — which is *above* the
0.35 floor. A DMA with a blind feed could therefore be auto-dispatched on
partial evidence.

The problem statement forbids exactly this: *"must not show high confidence
on stale or missing data."*

**Fixed:** degradation is now a third independent reason to hold for review,
on the same footing as conflict.

### 4.3 A blind role manufactured a conflict

The conflict detector read *"no citizen reports"* from a degraded NLP role
as *"the public is not complaining"*, and then reported that as a
**disagreement** with the metrics.

Absence of evidence is not evidence of absence. A feed outage was being
reported as a data contradiction — a false alarm manufactured by the
platform's own blindness.

**Fixed:** a degraded role can no longer supply conflict evidence. The gap
is reported as a gap (degradation, review required), not as a conflict.

---

## 5. Two latent failures in the gates themselves

Worth recording because they are the kind of thing that fails on a demo
machine and not on a developer's.

### 5.1 A UnicodeEncodeError on a passing result

All six verification scripts print Bangla. On a Windows console the default
encoding is cp1252, which cannot represent those characters, so the `print`
raised `UnicodeEncodeError` and **the gate died on a passing result**.

Setting `PYTHONIOENCODING` inside `__main__` does not fix it — the stream
is already bound by then. The fix is to reconfigure the stream itself:

```python
def _force_utf8_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
```

### 5.2 The gates were running against the wrong Python

The same failure shape, found by the same habit: **check it the way a
stranger will.**

The verification gates were run with the system interpreter, which happened
to have `httpx` in its user site-packages. The project's own `.venv`
disables user site-packages by default (that is what `venv` does), so the
project environment could not import it — and `starlette.testclient`
refuses to load without it:

```
RuntimeError: The starlette.testclient module requires the httpx2 package
to be installed.
```

FastAPI does **not** depend on `httpx`, so nothing pulled it in. The
consequence: `run.bat verify` would have failed for anyone who ran it on a
clean machine, while passing on the developer's — and the failure would
have looked like a broken project rather than a missing line in
`requirements.txt`.

The fix was to declare `httpx` explicitly and then **re-run all seven
gates inside a freshly created virtualenv**, which is now the only claim
the gate counts in this document rest on. A gate that only passes on the
machine that wrote it is not a gate.

---

## 6. What the platform does *not* promise

Honest limits of the resilience work.

1. **The fallback is much weaker than fusion.** It is threshold rules with
   no corroboration, so it is capped at 0.45 confidence and always routed
   to a human. It keeps the platform alive, not accurate.

2. **The cached snapshot can be arbitrarily old.** The TTL is 20 seconds,
   but if the database fails the platform will keep serving the last good
   snapshot for as long as it lives. The `age_seconds` field is on every
   response so the operator can see it, but nothing stops a very old
   snapshot from being shown — a production version would put a hard
   maximum age on it.

3. **Two roles down is still not demonstrated.** The demonstration covers
   one blind role and three blind roles (§2.5 and §2.6). Two roles down is
   the one intermediate case not measured — it is bounded by the two
   measured cases, since the two-role cap fires at exactly two
   contributors, but "bounded by" is not "measured", and we do not claim it
   as demonstrated.

4. **A failure during ingest is not a failure during fusion.** The reject
   log covers malformed rows. It does not cover a partially-applied
   multi-table ingest — there is no transaction spanning the whole
   baseline load.

5. **The Docker path is untested locally.** Docker is not installed on
   this machine, so the compose file and the entrypoint have been checked
   by inspection and by shell syntax validation, but the image has not
   been built. The native launcher path **has** been run end to end. If
   the image fails at the venue, `run.sh` is the fallback.

6. **The priority score saturates on very large leaks.** This is a scoring
   limitation rather than a resilience one, but it was found by the
   synthetic incident bench (`docs/SYNTHETIC_VALIDATION.md` §7.1) and it
   belongs here because the degraded path shares it. Measured: the fused
   priority stops responding to night-flow magnitude at **24 kL/h**, so a
   24 kL/h catastrophe and an 18 kL/h one score identically (0.557). The
   platform can *detect* and *localise* such a leak — it cannot rank it
   above other large leaks, because the magnitude term saturates. The fix
   is an explicit magnitude-out-of-range rule that forces verification
   before dispatch, not an unbounded score that would let one outlier DMA
   monopolise the top of the queue. Not implemented: it would change the
   ranking behaviour the rest of the platform is validated against.

7. **The synthetic bench is not a resilience test.** It measures whether the
   platform's *detection* is correct on declared incidents. It does not
   induce infrastructure failures, and it says so in its own coverage
   section rather than being counted as resilience evidence.

---

## 7. Reproducing this

```bash
python -m app.resilience.verify_resilience
```

| | |
|---|---|
| Checks | 51 |
| Conditions demonstrated | 5 of 5 from the statement, plus 1 of our own |
| Residue left behind | none — the baseline ranking is re-measured and asserted identical |

The demo can also be driven live from the UI: the **Health** tab shows
the current mode, and the **Scenarios** tab replays B and C with their
before/after findings.
