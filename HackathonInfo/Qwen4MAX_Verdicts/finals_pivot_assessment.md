RED_APPLE — Finals Pivot Assessment
Problem statement received: Water Loss & Leak Prioritization Command Platform · 7 h · CPU only · working application, not a prediction file.
1. Blunt verdict
We are prepared for the wrong competition. Our toolkit is a Kaggle/NLP/GPU prediction pipeline. The Finals is a deployed software system with an operator UI, a case workflow, and a live judge-selected replay.
Rubric dimension
Wt
Demonstrable today
Why
Intelligence & fusion (≥3 roles, conflict policy, confidence)
25
~4
Generic ML utilities exist; zero domain roles, no fusion layer
Operator app + case workflow (queue, evidence, assign→act→close, audit)
20
0
No backend, no UI, no persistence, no cases
Data ingest & scenarios (schema validation, rejects logged, B+C replay, extended history)
15
3
eda_universal + secret scan only; no entity validation, no replay, no history extension
Resilience & safe behavior (per-DMA degraded mode, fallback, review, wording)
15
1
Design discipline only; nothing implemented
Deployment, observability, load test
15
0
No Dockerfile/compose, no /health, no /metrics, no load test
Documentation & problem understanding
10
4
Strong doc/audit habits; wrong documents
Total
100
≈12
Code reuse: ~25–30 %. Application reuse: 0 %.
Two consequences to accept immediately:
Most of last night's Wave-2 audit is now moot. The Kaggle-bundle secret-scan blocker, the fail-open notebook packaging gate, the 38 RPM bucket, dual-GPU sharding, AMP/fp16 fallback, PartMIL, EMA/AWP, determinism re-runs, 2/2 selection — do not spend a minute on these today.
CPU-only is good news. No GPU quota, no Colab lottery, no 40-min parallel determinism window. That frees ~90 min of the old plan, which must be re-spent on UI + deploy + load test + rehearsal.
2. Keep / Adapt / Retire
Module
Verdict
New role
guard.near_dup_mask / groupify / shingles
KEEP — highest value
Scenario B report dedup (duplicate_of is only partially set). Apply the bucket-cap fix first (see §6).
text_views.light_canon, ZW_RE, CONFUSABLES, _script_bucket
KEEP
Bangla/Banglish/EN report normalization; do not trust the lang column (PS says it's wrong).
guard.FitGuard
ADAPT
Reframe: ground_truth_tag and holdout_injection are offline-only. Guard the feature matrix, not text hashes.
tabular_baseline (HGB + LR Pipeline, leakage_scan)
ADAPT
Impact ranker (CPU-friendly, explicitly recommended). Needs purged temporal split, not StratifiedKFold.
metrics_zoo.compute_composite / per_slice_metrics
ADAPT
Rubric self-scoring + per-DMA/per-scenario slices. Add precision@k, lead-time, FP-rate.
governor
ADAPT
Same enforcement, new gates (§7).
schema_validate.scan_secrets / scan_notebook
KEEP
Repo hygiene: "no hard-coded secrets" is scored.
manifest.build_manifest / file_hash
KEEP
Model/policy version in API + artifact hashes (recommended deliverable).
eda_universal
ADAPT
Extend to Data_Pack/{schemas,samples,scenarios}, GeoJSON, and the quirk list.
make_plots
KEEP
Deck + load-test/latency charts.
calibrate (OOF discipline)
PARTIAL
Keep OOF rigor for the ranker. Confidence here is policy-driven (freshness/conflict), not isotonic-on-logits.
genclient / nim_client
DEMOTE to optional
Explanations only, cached, non-blocking. Venue network must not be a demo dependency.
schema_validate.validate_submission
RETIRE
No submission.csv. Replace with deliverable-completeness gate.
build_notebook, emit_eval_and_final, PAIR_*.json
RETIRE
Notebook is evidence, not the deliverable.
longctx, losses, PartMIL, transformer pins
RETIRE
CPU-only; no encoder training in 7 h.
3. Target architecture (build this)
Data_Pack/ ──► ingest.py ──► SQLite (WAL)
  schemas/      • JSON-schema validate         observations, dmas, reports,
  samples/      • normalize quirks             work_orders, pressure_status,
  scenarios/    • REJECT + LOG bad rows        cases, case_audit, alerts,
                • replay A–E                   ingest_rejections, role_outputs,
                                               fusion_decisions, rank_snapshots
                       │
        ┌──────────────┼──────────────┬───────────────┐
        ▼              ▼              ▼               ▼
  roles/temporal  roles/hydraulic  roles/reports   roles/impact
  baseline+CUSUM  pressure/demand  dedup+cluster   HGB or constrained
  night-flow      WO age           landmark→DMA    multi-criteria
  billing artifact rules+weights   TF-IDF          crew/SLA/critical sites
        └──────────────┴──────────────┴───────────────┘
                       ▼
                  fusion.py  ← per-DMA freshness gate (scenario C)
                  • conflict policy (reports↑ / SCADA flat → verify-first)
                  • confidence + review_required + alternatives + next safe step
                       ▼
                  FastAPI: /health /metrics /queue /dma/{id}
                           /cases /ingest/replay /explain /audit
                       ▼
                  Operator UI: ranked queue + factor chips + confidence
                               + staleness banner + evidence + case actions



Stack decision (de-risk at 09:30): pin a Python 3.12 venv, not the local 3.14 — FastAPI/pydantic-core wheels for 3.14 are a real risk and clean-machine deploy is 15 points. Deps: fastapi, uvicorn, jinja2, scikit-learn, httpx, jsonschema. Storage: stdlib sqlite3. No pandas, no LightGBM, no torch. Fallback if Docker is unavailable: documented python -m app sequence (the PS allows "or an equivalent").
4. New modules required (nothing here exists yet)

#
Module
LOC est.
Owner
Rubric
1
app/db.py — SQLite schema + WAL + audit table
120
C
20
2
app/ingest.py — schema validate, quirk normalize, reject+log, scenario replay CLI/API
250
A
15
3
app/extend_history.py — multi-week per-DMA baseline, labelled generated, originals untouched
150
A
15
4
roles/temporal.py — per-DMA baseline, CUSUM, night-flow uplift, billing-artifact detector
150
B
25
5
roles/hydraulic.py — pressure vs demand, WO age, rules + learned weights
120
B
25
6
roles/reports.py — dedup (reuse MinHash), time/text cluster, landmark→DMA fuzzy, TF-IDF
180
B
25
7
roles/impact.py — constrained multi-criteria + optional HGB; crew shift, SLA, critical sites
150
B
25
8
app/fusion.py — conflict policy, freshness gate, confidence, review_required, alternatives
180
B
25+15
9
app/api.py — routes, latency histogram, counters, policy version
200
C
15
10
app/ui/ — queue page, evidence panel, case actions, staleness banner
250
C
20
11
app/cases.py — assign→ack→act→escalate/close, owner preserved, audit export
120
C
20
12
app/resilience.py — role timeout/breaker, fallback ranker, cached snapshot, gap surfacing
120
C
15
13
app/safe_language.py — wording linter over all templates
40
A
15
14
loadtest.py — asyncio/httpx, avg/p50/p95/p99 + error rate → JSON+MD
60
C
15
15
Dockerfile + compose.yaml + Makefile + pinned requirements.txt
80
C
15
16
tests/test_scenarios.py — A–E acceptance (§5)
180
A
15
17
Docs: architecture diagram, data note, responsible-design note, setup, role evidence
—
A
10
~2,300 LOC of new code. Feasible in 3 tracks × ~5 h only if the API contract is frozen by 10:30 and the UI is built against a stub, not last.
5. Scenario acceptance tests — write these verbatim from the PS
These are the highest-density points in the whole rubric. Encode them as tests before implementing.
ID
Assertion
A
billing_batch row: metered_consumption_kl ↑, inflow_kl flat ⇒ apparent loss negative ⇒ classified artifact, not leak; leak confidence ↓; no crew dispatch.
B
Many duplicate reports + flat DMA metrics ⇒ report-driven suspicion, verification-first, dedup collapses the burst, hydraulic confidence reduced, review_required=True.
C
Apply per-sensor status + last_live_at: DMA-GUL-014 stale, DMA-MDP-007 offline, DMA-DHN-003 live. Overlay carries flags but no metric values ⇒ retain last known readings and their original observation timestamps; overlay timestamp = when flags apply. Confidence lowered per affected DMA; rank frozen + timestamps shown; no high certainty.
D
Heat demand + real leak in one DMA ⇒ multi-cause narrative, both causes in evidence.
E
Merge work_order_update.json by wo_id, preserve owner, record status change + closure time + resolution code + notes in audit; ingest dma_metrics_normalize.csv as a new observation; refresh ranking.
Reject
samples/invalid_ingest.csv ⇒ rows rejected AND logged (invalid timestamps, DMA IDs absent from master).
Leak
ground_truth_tag never present in any production feature matrix / ranking path.
Wording
No theft/fraud proof, no auto-dispatch, no billing/valve action; hedges present ("suspected", "needs verification", "unusual pattern").
Prepare B and C. Judge picks one; on a tie they may ask for both on the same baseline. Provide a reset-and-replay command that restores baseline state in seconds.
6. Fixes from the Wave-2 audit that still matter
ID
Why it matters now
Cost
W2-54 groupify quadratic buckets
Scenario B is a template-heavy report flood — this will hang the dedup path
7 LOC
W2-47 MinHash bottom-64 cap → missed dups
Dedup recall is scored behavior in B
2 LOC
W2-05 noise_score ord(ch)
Confusable detection dead otherwise; reports are mixed-script
1 char
W2-18 _aligned_proba
Impact ranker with non-contiguous labels
9 LOC
W2-06 multilabel argmax in score_metric
Risk patterns are multi-label
12 LOC
W2-114 / new make_splits
Must add purged temporal split + embargo (time-series, group by DMA)
20 LOC
W2-115 PSI ±inf edges
Stale/shift diagnostics
1 line
W2-01 32-hex secret false positive
Only if you keep repo-wide scan_secrets; contextualize
1 line
Skip everything else from that audit.
7. Revised clock (gates replace the Kaggle gates)
Window
Track A (data/spec/truth)
Track B (roles/fusion/API logic)
Track C (app/deploy/evidence)
09:30–10:00
Read PS + Data_Pack/README + schemas; save verbatim; rubric→owner map
Quirk inventory; role design
Puku mechanics, Docker check, pin 3.12 venv, repo skeleton, /health smoke
10:00–10:30
EDA on Data_Pack; rejection rules
Freeze API contract v1
SQLite schema; UI stub from contract
10:30–12:00
ingest.py + normalize + reject log + history extension
temporal + hydraulic + fusion v1
queue UI + case API + audit
12:00–12:30
—
—
INTEGRATION GATE #1: thin slice green (ingest→roles→fusion→/queue→UI)
12:30–13:30
Scenario replay A–E + tests
reports role + impact ranker + crew/SLA
case workflow complete; resilience paths
13:30–14:15
Data note + responsible-design note
conflict/freshness tuning on B/C
/metrics, counters, safe-wording linter
14:15
—
—
GATE #2: B and C acceptance tests green
14:15–15:00
Architecture diagram; role evidence
freeze fusion policy version
compose + clean deploy #1 + load test
15:00
—
—
CODE FREEZE
15:00–15:30
Docs completion
—
clean deploy #2 from scratch; record resilience + 90 s B/C screen capture
15:30–16:10
Rehearsal #1 (B+E and C+E)
—
Deliverable completeness gate (fail-closed) + package
16:10–16:30
Rehearsal #2
—
Upload + confirm receipt + USB/cloud backup
12:30 simplify rule: if the thin slice isn't green, immediately cut — map, learned ranker (rules-only multi-criteria), Prometheus/Grafana (plain logs + /metrics), NIM explanations. Those are recommended, not mandatory.
New governor gates: thin_slice 12:30, scenarios_green 14:15, code_freeze 15:00, clean_deploy 15:30, uploaded 16:10, done 16:30.
8. Four small pieces to write first (highest points-per-line)
Fusion freshness + conflict policy (the 25-pt core):
python

def fuse(role_out, freshness, cfg):
    avail = [r for r in role_out if r["available"]]
    gaps  = [r["role"] for r in role_out if not r["available"]]
    agree = sum(r["score"] * r["weight"] for r in avail) / max(1e-9, sum(r["weight"] for r in avail))
    conf  = agree
    review, next_step, alts = False, "acoustic survey — verify before excavation", []
    if freshness["status"] == "stale":
        conf *= 0.6; conf = min(conf, 0.55); review = True; alts.append("wait for live pressure")
    elif freshness["status"] == "offline":
        conf *= 0.3; conf = min(conf, 0.35); review = True; next_step = "manual review — feed offline"
    if role_out["reports"]["z"] > 2 and abs(role_out["temporal"]["z"]) < 1:
        conf *= 0.5; review = True; next_step = "verification-first (reports unconfirmed by SCADA)"
    if role_out["temporal"]["billing_artifact"]:
        return {"pattern": "billing artifact", "confidence": 0.15, "review_required": True,
                "next_step": "NRW analyst — confirm billing batch", "gaps": gaps}
    return {"pattern": "suspected physical loss", "confidence": round(conf, 3),
            "review_required": review or conf < cfg.min_conf, "next_step": next_step,
            "alternatives": alts, "gaps": gaps, "policy_version": cfg.version}


Purged temporal split (replaces StratifiedKFold for the ranker):
python

def purged_time_split(times, groups, n=5, embargo_h=24):
    order = np.argsort(times); folds = np.array_split(order, n)
    for k in range(n):
        te = folds[k]; t0, t1 = times[te].min(), times[te].max()
        gap = np.timedelta64(embargo_h, "h")
        tr = np.array([i for i in order if not (t0 - gap <= times[i] <= t1 + gap)])
        yield tr, te

Safe-wording linter (15-pt guardrail, runs as a test):
python

BANNED = re.compile(r"(?i)\b(theft|stolen|fraud proven|guilty|illegal use|shut off|close valve|adjust billing)\b")
def assert_safe(text):
    assert not BANNED.search(text), f"unsafe wording: {text[:80]}"
    assert re.search(r"(?i)(suspected|needs verification|unusual pattern|review)", text), "missing hedge"

Load test (15 pts, no new deps):
python

async def run(url, n=2000, c=30):
    lat, err = [], 0
    async with httpx.AsyncClient(timeout=10) as cli:
        sem = asyncio.Semaphore(c)
        async def one():
            nonlocal err
            async with sem:
                t = time.perf_counter()
                try:
                    r = await cli.get(url); err += (r.status_code >= 400)
                except Exception: err += 1
                lat.append((time.perf_counter() - t) * 1000)
        await asyncio.gather(*[one() for _ in range(n)])
    q = np.percentile(lat, [50, 95, 99])
    return {"n": n, "concurrency": c, "avg_ms": round(float(np.mean(lat)), 2),
            "p50": q[0], "p95": q[1], "p99": q[2], "error_rate": err / n}


9. Top risks, ranked
#
Risk
Mitigation
1
No working UI at demo (20 pts + mandatory)
Build UI first, against a frozen stub contract at 10:30. Never leave it to 15:00.
2
Clean-machine deploy fails (15 pts)
Pin 3.12, ≤6 deps, no GPU/network at runtime; verify deploy twice, second from scratch.
3
Scenario C misread
Encode the per-DMA stale/offline/live + retain-last-readings-and-original-timestamps rule as a test before coding.
4
Scenario B overconfidence
Verification-first + dedup + reduced hydraulic confidence, asserted.
5
Python 3.14 wheel failures
3.12 venv at 09:35; stdlib http.server fallback if FastAPI won't install.
6
Docker unavailable on venue laptop
Documented python -m app sequence, tested; PS permits "an equivalent".
7
ML over-engineering eats the clock
CUSUM + STL + TF-IDF + dedup + constrained ranking already satisfies "meaningful AI/ML/statistics/optimization". Learned ranker is a bonus.
8
LLM invents readings
Template explanations bound to stored evidence fields; NIM optional/cached only.
9
ground_truth_tag leaks into ranking
Feature-matrix assertion + test.
10
Judge asks B and C on tie
Both rehearsed + fast reset-and-replay command.
10. Next 30 minutes (09:30–10:00)
Confirm Data_Pack/ is in hand and read README.md + all schemas/*.json. Save the PS verbatim to finals/docs/problem_statement.md.
Answer Puku mechanics: what is submitted, where, by when, and is there a sandbox/package allowlist?
Check Docker Desktop on the demo laptop; create a Python 3.12 venv; install the 6 deps; commit a lockfile.
Assign the 17 modules in §4 to A/B/C and write the rubric→owner map.
Rewrite governor.GATES to §7 and delete the Kaggle gates.
Do not touch the retired modules. Archive them under finals/_prelims_toolkit/ so nobody imports them by habit.
Bottom line: the toolkit gives us a real head start on report dedup, mixed-script normalization, leakage discipline, tabular ranking, and engineering rigor — roughly a quarter of the code and a good chunk of the documentation points. It gives us nothing toward the 50 points sitting in operator app + resilience + deployment/observability/load test. Those must be built from zero, starting now, UI-first.