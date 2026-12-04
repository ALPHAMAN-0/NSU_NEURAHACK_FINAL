# Load test report -- the prioritisation path

**Measured:** 2026-12-04T05:54:16Z
**Harness:** `app/loadtest/load_test.py` (re-runnable; raw results in `app/loadtest/results.json`)
**Target:** `GET /api/queue`

---

## 1. What was measured, and why this path

The problem statement (section 11) asks for **one meaningful path**
(prioritisation API, ingest, or dashboard backend) with latency and
errors reported at modest concurrency.

We chose **`GET /api/queue`** — the prioritisation path. It is the
endpoint the operator UI hits on every refresh and every tab switch, and
it is the endpoint that does real work: a four-role fusion over eight
DMAs, scored, ranked and serialised into the response the operator
reads.

The ingest path was not chosen because it is write-heavy and
batch-shaped: it is exercised by the scenario replay and the ingest
gates, and hammering it with synthetic inserts would measure SQLite
rather than the platform.

## 2. Method

Three decisions make the numbers honest rather than flattering.

### 2.1 The cached and uncached paths are measured separately

The queue is served from a short-TTL snapshot (`SNAPSHOT_TTL_SECONDS =
20.0` in `app/api/ranking.py`), so a naive load test measures **how fast
the cache is**, not how fast the platform is. Reporting only the cached
number would hide the real cost of a fusion.

Both paths are measured and both are reported:

| Path | URL | What it exercises |
|---|---|---|
| Cached | `/api/queue` | What the UI hits on a refresh — snapshot read + serialise |
| Uncached | `/api/queue?force=true` | The real cost — a full four-role fusion **per request** |

### 2.2 The client is real HTTP

The harness opens real TCP connections with `urllib` and runs a thread
pool against the running uvicorn server. It does **not** call the
handler in-process via `TestClient`, which would exclude the socket, the
JSON serialisation and the event loop's contention.

### 2.3 The results are written out, not transcribed

`app/loadtest/results.json` holds the raw numbers. The tables below are
generated from that file. A load-test claim that cannot be re-run cannot
be checked.

**Parameters**

| Parameter | Value | Why |
|---|---|---|
| Concurrency levels | 1, 4, 8, 16 | A control room has a handful of operators. 16 is comfortably more than the venue will see. |
| Requests per level (cached) | 120 | Enough for a stable p95 without taking minutes. |
| Requests per level (uncached) | 30 | Each request does a full fusion; 30 keeps the run under a minute while still giving a p95. |
| Percentile | nearest-rank | Conservative: never interpolates below a measured value. |

**Environment**

| | |
|---|---|
| CPU | AMD64, 12 logical cores |
| OS | Windows 11 10.0.26300 |
| Python | 3.14.5 |
| Server | uvicorn 0.55.0, single worker, FastAPI 0.165.1 |
| Libraries | none beyond the runtime set — fastapi 0.165.1, uvicorn 0.55.0, jsonschema 4.26.0, plus the Python 3.14.5 stdlib |
| Database | SQLite, WAL journal mode |

**Reproduce**

```bash
python -m app.api.main                 # in one terminal
python -m app.loadtest.load_test       # in another
# or, to have the harness start its own server:
python -m app.loadtest.load_test --spawn
```

---

## 3. Results

### 3.1 Cached path — `GET /api/queue`

| Concurrency | Requests | p50 | p95 | p99 | max | Throughput | **Errors** |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 120 | 4.23 ms | 27.13 ms | 31.16 ms | 150.63 ms | 105.2 rps | **0** |
| 4 | 120 | 12.14 ms | 30.82 ms | 33.27 ms | 33.99 ms | 281.7 rps | **0** |
| 8 | 120 | 24.90 ms | 38.95 ms | 45.78 ms | 49.61 ms | 292.8 rps | **0** |
| 16 | 120 | 49.92 ms | 64.65 ms | 72.29 ms | 74.22 ms | 303.6 rps | **0** |

**600 requests, 0 errors.** Throughput saturates at ~300 rps, which is
the point where the single uvicorn worker's event loop saturates.

### 3.2 Uncached path — `GET /api/queue?force=true` (a full fusion per request)

| Concurrency | Requests | p50 | p95 | p99 | max | Throughput | **Errors** |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 30 | 29.30 ms | 41.60 ms | 44.68 ms | 44.68 ms | 35.7 rps | **0** |
| 4 | 30 | 61.17 ms | 104.56 ms | 123.04 ms | 123.04 ms | 59.0 rps | **0** |
| 8 | 30 | 167.57 ms | 215.30 ms | 243.09 ms | 243.09 ms | 44.5 rps | **0** |
| 16 | 30 | 420.55 ms | 964.67 ms | 1063.46 ms | 1063.46 ms | 28.1 rps | **0** |

**120 requests, 0 errors.** Throughput peaks at concurrency 4 (59 rps)
and then falls: at 16 concurrent forced fusions the queue is CPU-bound
and the workers contend. The p95 of 964 ms is the honest cost of asking
16 clients to re-rank simultaneously.

---

## 4. What the first run found, and what changed

The first run of this harness found a **real bottleneck**, and the fix is
the most useful thing in this report.

### 4.1 The symptom

Throughput was **flat at ~13 rps** on the uncached path at every
concurrency level, while latency grew linearly:

| Concurrency | p50 | Throughput |
|---:|---:|---:|
| 1 | 73.08 ms | 13.0 rps |
| 4 | 283.13 ms | 13.9 rps |
| 8 | 612.37 ms | 13.2 rps |
| 16 | 1259.15 ms | 12.2 rps |

Flat throughput with linearly growing latency is the signature of
requests **serialising behind a shared lock**.

### 4.2 The first hypothesis was wrong

`RankingService.compute()` held `self._lock` across the entire fusion,
so concurrent callers queued up behind one 70 ms fusion. That looked like
the cause, so it was fixed: the lock now protects only the **cache**, and
the computation happens outside it (double-checked locking).

**The numbers did not move.** Throughput was still ~13 rps.

That null result is what proved the lock was not the real constraint, and
it is why the next step was to *measure* rather than keep guessing.

### 4.3 Profiling found the actual cause

Timing each role over all eight DMAs:

```
fuse_all:             61.7 ms/call
  temporal           1.7 ms for 8 DMAs
  hydraulic          0.3 ms for 8 DMAs
  citizen           54.7 ms for 8 DMAs     <-- 89% of the fusion
  impact             1.7 ms for 8 DMAs
```

`citizen_nlp` was 54.7 ms of a 61.7 ms fusion. The reason: the role
classifies every report against the symptom matcher, resolves it against
the landmark gazetteer, and clusters the whole set — and that work
depends on the **report corpus**, not on which DMA is being asked about.
The fusion policy asks the role once per DMA, so the corpus was being
classified and clustered **eight times over to produce the same clusters**.

### 4.4 The fix

The corpus-wide pass is now computed once and cached, keyed on the
identity of the report set (`app/roles/citizen_nlp.py`). Because the key
includes the report ids, text, timestamps, landmarks and coordinates, any
change to the corpus — a scenario replay, a new ingest — produces a
different key and the cache misses naturally. There is no manual
invalidation path and therefore no way to serve a stale result.

### 4.5 The measured result

| | Before | After | Change |
|---|---:|---:|---|
| Fusion (one call) | 61.7 ms | **10.5 ms** | **5.9x faster** |
| Uncached p50 (concurrency 1) | 73.08 ms | **29.30 ms** | 2.5x faster |
| Uncached throughput (concurrency 1) | 13.0 rps | **35.7 rps** | 2.7x |
| Uncached throughput (concurrency 4) | 13.9 rps | **59.0 rps** | 4.2x |

**The ranking is unchanged to the last digit**, which is the check that
matters — this was a performance fix, not a behaviour change:

```
DMA-MDP-007  priority 0.743  confidence 0.855
DMA-GUL-014  priority 0.717  confidence 0.847
DMA-DHN-003  priority 0.276  confidence 0.450
```

All verification gates pass unchanged after the fix: resilience 51,
API 72, UI 150, browser 56, fusion 25, NLP 14, ingest 23, incidents 144,
containment 11 — 546 checks in total, 0 failed.

---

## 5. Honest limitations

These are real constraints on what the numbers above mean.

1. **Single machine, single process.** One uvicorn worker on one laptop,
   not a cluster. Throughput here is bounded by one Python process and
   the GIL. A production deployment would run several workers behind a
   reverse proxy; that is a deployment change, not an application change,
   because the ranking service is already thread-safe (thread-local
   SQLite connections, WAL mode).

2. **The corpus is small — 8 DMAs, ~29 reports.** The `citizen_nlp`
   cost is linear in the report count, so the 5.9x speedup is a
   constant-factor win on this corpus. The *shape* of the fix (compute
   the corpus pass once, not once per DMA) scales: the saving grows with
   the number of DMAs, because the wasted work was O(DMAs x reports).

3. **Latency is dominated by fusion, not I/O.** The database is local
   SQLite. A remote database would add network latency and change the
   profile entirely — the cached path would improve (smaller payload,
   fewer queries) and the uncached path would get worse.

4. **No endurance test.** The run is short (600 requests over ~90
   seconds). Memory leaks and slow degradation over hours are not
   covered by this report.

5. **The uncached p95 at concurrency 16 (964 ms) is poor.** It is
   reported as measured rather than omitted. The platform does not
   auto-dispatch on a forced re-rank, and the UI never issues 16
   concurrent forced re-ranks; but if it did, that latency would be
   visible to the operator.

---

## 6. Summary

| | |
|---|---|
| Path tested | `GET /api/queue` (cached and uncached) |
| Total requests | 720 |
| **Total errors** | **0** |
| Worst cached p95 | 64.65 ms (at concurrency 16) |
| Worst uncached p95 | 964.67 ms (at concurrency 16) |
| Cached throughput ceiling | ~300 rps |
| Uncached throughput ceiling | 59.0 rps (at concurrency 4) |
| Bottleneck found and fixed | `citizen_nlp` recomputed the corpus once per DMA — 5.9x speedup, ranking unchanged |
