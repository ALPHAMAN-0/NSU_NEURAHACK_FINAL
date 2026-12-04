CRITICAL
C1 · capacity.blocked is hardcoded False — the crew constraint is invisible
In the QueueItem builder: "capacity": {..., "blocked": False}. slots_free can be 0 and the UI still shows "not blocked". This is the constraints half of Intelligence-25 and the no auto-dispatch half of Resilience-15.
python

open_case = bool(case_row and case_row["status"] not in ("closed", "resolved"))
blocked = (slots_free <= 0) and not open_case
"capacity": {..., "blocked": blocked}

UI: render blocked ? "queued — no crew capacity this shift" : f"{slots_free}/2 free". Add a test: assign 2 cases → third DMA shows blocked=True.
C2 · MIN_CONF_FOR_AUTO_PROMOTE = 0.65 — verify it never writes assigned_crew_id
If this threshold auto-creates a case or auto-assigns a crew, that is auto-dispatch, a direct PS §15 guardrail violation, and the name will read that way to a judge. Grep every use. If it only reorders the queue, rename to MIN_CONF_FOR_PRIORITY_BOOST and add a comment + a test asserting assigned_crew_id IS NULL for every case not created by an operator POST.
C3 · tests/test_scenarios.py writes RPT-TEST-M into the live demo DB
The Mirpur test calls get_connection() and ingest_reports_csv(...) against the app DB, then never cleans up. Run tests → /reports/unassigned shows a fake test row during the live demo.
python

# top of test_scenarios.py, before importing app modules
os.environ["NRW_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test_nrw.db")

And make app/db.py honour NRW_DB_PATH. Add python -m app.ingest --reset as the last line of the test run regardless.
C4 · assert_safe_text() inside fuse() can 500 the whole queue
A single generated string that trips the linter kills /queue mid-demo. Never raise in the request path.
python

ok, why = check_safe_text(txt)
if not ok:
    log.warning("unsafe_text_replaced kind=%s", why)
    txt = "Unusual pattern — needs verification by the NRW analyst."


Keep assert_safe_text for tests only.
C5 · Scenario replay is not double-click safe
UI scenario buttons fire POST /admin/replay with no in-flight guard. Two concurrent replays of A hit UNIQUE(dma_id, ts, source) on observations → IntegrityError → 500. Also rank_snapshots for C may be overwritten with post-C ranks on the second apply, silently unfreezing.
observations: add ON CONFLICT(dma_id, ts, source) DO UPDATE SET … (mirror the reports upsert).
rank_snapshots: INSERT … ON CONFLICT(dma_id, scenario) DO NOTHING.
UI: disable all scenario/fault buttons until the fetch resolves.
C6 · Dockerfile base image does not match your verified environment
FROM python:3.12-slim but every pin (numpy 2.4.4, scikit-learn 1.8.0, pydantic 2.13.4) was verified on 3.14. You cannot build locally, so a missing cp312 wheel = source build = no compiler in slim = failed build you discover at 15:30.
Change to FROM python:3.14-slim (matches verified env exactly).
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt → fails fast and loudly rather than half-building.
Verify src/__init__.py and scripts/__init__.py are empty. src/longctx.py and src/losses.py import torch, which is not in your CPU requirements. Any re-export in __init__ = ImportError at container start.
Confirm the Dockerfile ends with a real CMD ["uvicorn","app.api:app","--host","0.0.0.0","--port","8000","--workers","1"] — the excerpt terminates at HEALTHCHECK … CMD, which is not the app entrypoint.
C7 · The three unchecked boxes are your remaining rubric exposure
clean-start verification, 90s backup recording, rehearsal ×2. Everything else is marked done. Do these before any further code polish — they are worth more than every item below combined.
HIGH
H1 · p99 = 1745 ms is lock contention, not COUNT(*)
COUNT(*) over ~250 observation rows is microseconds. Your own numbers prove a broad tail: 421.7 req/s at c=30 ⇒ mean ≈ 71 ms vs p50 8.47 ms. Twenty cold-start outliers cannot produce that mean. Something is taking a write lock on a read path.
Audit _get_db() for these three, in order of likelihood:
init_schema() / CREATE TABLE IF NOT EXISTS × 14 + CREATE INDEX executed per request — each is a write transaction.
PRAGMA journal_mode=WAL per connect — takes a lock even when already WAL.
/queue calling recompute() when stale (your _FUSION_METRICS["conflicts"] += 1 firing on reads would confirm this).
Clean fix — unify the queue cache with the resilience snapshot you already have:
python

_QUEUE_CACHE: dict = {"payload": None, "ts": 0.0}
def refresh_queue_cache(con): _QUEUE_CACHE.update(payload=build_queue(con), ts=time.time())
# call ONLY from: replay, case transition, fault, reset
@app.get("/queue")
async def queue(): return _QUEUE_CACHE["payload"]      # zero SQLite on the hot path

Startup-only: init_schema(), journal_mode=WAL. Per-connect only: busy_timeout=5000, synchronous=NORMAL, temp_store=MEMORY, cache_size=-20000.
Then add 50 warmup requests to loadtest.py and report cold and warm p99 separately in docs/load_test_report.md — honest, and it will drop p99 below ~20 ms.
H2 · role_outputs / fusion_decisions grow without bound
Every recompute inserts 8 + 8 rows. After a 2000-request load test that may be tens of thousands of rows, and /dma/{id} slows down for the live demo.
sql

CREATE INDEX IF NOT EXISTS idx_role_outputs_dma_run ON role_outputs(dma_id, run_id);
CREATE INDEX IF NOT EXISTS idx_fusion_run ON fusion_decisions(run_id);

Plus retention after each recompute: keep the last 5 run_ids, delete older. Run --reset after the load test regardless.
H3 · Reset wipes the rejection evidence you just demoed
reset_db() clears ingest_rejections and _METRICS_COUNTER. Demo flow "show 6 rejects → reset → replay B" leaves /ingest/rejections empty and ingest_rejected_total=0. Fix: reset_baseline() re-runs invalid_ingest.csv at the end, so 6 rejects always exist. Keep Prometheus counters monotonic across scenario reset (only zero on full --reset).
H4 · Duplicate open cases per DMA are possible
Operator-created cases insert wo_id = NULL; SQLite UNIQUE permits unlimited NULLs. Double-click "Create case" → two open cases on one DMA → capacity double-counted.
sql

CREATE UNIQUE INDEX IF NOT EXISTS uniq_open_case_per_dma
ON cases(dma_id) WHERE status NOT IN ('closed','resolved');

Return 409 with the existing case_id instead of creating a second one.
H5 · Reports role down ⇒ report_summary shows raw: 0
The fallback {"raw":0,"explicit_dups":0,"unique":0,"ambiguous":0} is false evidence — there are 10 reports in the DB. During your resilience demo a judge sees the count vanish. Serve real DB counts regardless of role health, and let gaps:["reports"] carry the outage.
H6 · jsonschema.validate does not enforce format: date-time by default
Your 6 rejects pass because of manual checks, but a judge typing a new bad timestamp will slip through.
python

jsonschema.validate(obj, schema, format_checker=jsonschema.FormatChecker())

H7 · Scenario D advances as_of to 2025-12-03 — does CREW-N1 survive?
Shift is 12-01T16:00 → 12-02T02:00. If availability is computed from absolute datetimes, D yields slots_free=0 and the whole queue reads "blocked". Add a test asserting slots_free >= 1 after D; if it fails, evaluate the shift as a recurring 16:00–02:00 time-of-day window anchored to as_of's date, and document the assumption in data_note.md.
H8 · ingest_rejections.raw_json stores full citizen text — contradicts your docs claim
docs/responsible_design.md says rejection logs never contain raw complaint text. They do. Either redact the text field for report-sourced rejections ({"text": "<redacted>", "text_sha256": …}) or soften the doc sentence. A judge who reads both will find it.
H9 · /metrics histogram buckets must be cumulative
Prometheus le buckets are cumulative counts, not per-bucket. Verify _bucket emission is count(lat <= le) and that # TYPE … histogram plus _sum / _count are present. A non-cumulative histogram is silently wrong evidence.
H10 · UI fetch does not check res.ok
await fetch(...) resolves on 4xx/5xx; catch(e){alert(e.message)} never fires, so a failed transition looks successful and the UI shows stale state.
js

const r = await fetch(url, opts);
if (!r.ok) throw new Error(`${r.status}: ${(await r.text()).slice(0,200)}`);

Add a persistent error banner (not alert) and disable the acting button while in flight.
POLISH
P1 · Deterministic rank ordering. Frozen Scenario-C ranks can collide with recomputed ranks. Sort by (rank, dma_id) everywhere so the queue never reorders between identical refreshes.
P2 · Prove "all roles affect rank" with a delta table. Cheapest possible add: for each role, compute the queue with that role faulted and show rank_all → rank_without. Render it in the UI inspector and paste it into docs/roles_evidence.md. This directly answers the Intelligence-25 clause "≥3 distinct roles that all affect rank".
P3 · loadtest.py can lose its own report. proc.wait(timeout=5) inside finally raises TimeoutExpired on Windows and skips the JSON/MD/PNG writes. Wrap: except subprocess.TimeoutExpired: proc.kill().
P4 · compose.yaml. Add a named volume for the SQLite directory, restart: unless-stopped, and an explicit NRW_DB_PATH env so --reset and the healthcheck agree on the file.
P5 · /health must not fail when db=down is simulated. It should return 200 status:"degraded" with db_writable:false from the fault flag, not attempt a real write. Confirm the fault path short-circuits before touching SQLite.
P6 · as_of fallback constant is inconsistent. Default "2025-12-01T18:00:00Z" vs the baseline assertion 16:14:00Z. Use the baseline constant so an empty-DB state doesn't silently shift the clock.
P7 · Add a "reset after tests" hook and a make demo-reset target so you can restore a pristine demo state in one command between judge runs.
Order for the next 40 minutes: C1 → C2 (grep) → C3 → C4 → C5 → H1 (connection audit only) → C6 (Dockerfile edits) → C7 clean-start + recording + rehearsal. Everything in HIGH below H1 and all POLISH is optional once the recording exists.