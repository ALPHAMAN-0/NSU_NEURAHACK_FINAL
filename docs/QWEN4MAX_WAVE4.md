Wave 4 Audit — 11:40 BST (4h 50m remaining)
A. Section-by-Section Compliance Sweep
PS §
Requirement
Status
Action
§3
Prototype prioritizes investigation; no illegal-use proof, no auto billing/valve, no high confidence on stale data
✅
—
§6
≥2 ingest sources, ranked queue, cases with owner + status + next step, audit
⚠️
Owner is in the inspector only — surface owner_role + assigned_crew_id as a queue column
§7
≥3 roles all affecting rank, fusion on conflict, confidence, review_required
✅
LORO table is excellent evidence
§8
Explainability + Bangla/Banglish alert sample
🔴 MISSING
See A1 — the single real feature gap
§9
Scenarios A–E
✅
Tests green
§10
Role down / DB issue / low confidence → review / invalid ingest rejected+logged
✅
4 fault modes
§11
Deploy, logs for API + ingest + intelligence workers, fusion/case events logged, load test, no secrets, validate input, redact PII
⚠️
Verify event logs exist (not just /metrics counters); verify FormatChecker
§12
Match schemas; document any extensions; holdout as partial input supplying required fields
⚠️
A2 — field-level normalizations + holdout completion undocumented
§13
10 deliverables
⚠️
#10 live-demo-ready unchecked
§14
Pre-demo checklist
🔴
"Deploy verified on clean start" unchecked
§15
Synthetic IDs, hedged wording, no punitive automation, LLM cites evidence, honest FPs
⚠️
Wording linter is English-only — breaks the moment you add Bangla
§16
100-pt rubric
—
Score below
A1 🔴 Bangla alert — and the trap that comes with it
Your safe_language.py hedge check is (?i)(suspected|needs verification|unusual pattern|review). Adding a Bangla alert will fail your own linter, and since assert_safe_text runs inside fusion, that 500s /queue mid-demo.
Ship both together:
python

HEDGE_BN  = re.compile(r"(সন্দেহ|যাচাই|নিশ্চিত নয়|অনিশ্চিত|পর্যালোচনা)")
BANNED_BN = re.compile(r"(চুরি প্রমাণ|অবৈধ প্রমাণিত|ভালভ বন্ধ|বিল পরিবর্তন|স্বয়ংক্রিয় পাঠান)")

def check_safe_text(t: str) -> bool:
    hedged = bool(HEDGE_EN.search(t) or HEDGE_BN.search(t))
    banned = bool(BANNED_EN.search(t) or BANNED_BN.search(t))
    return hedged and not banned

Metric-bound Bangla template (satisfies §15 "cite evidence fields", no LLM needed):
python

ALERT_BN = (
    "সন্দেহজনক পানি অপচয় — যাচাই প্রয়োজন। "
    "রাতের প্রবাহ {night:.1f} কি.লি./ঘণ্টা, স্বাভাবিক {base:.1f} "
    "(প্রায় {ratio:.1f} গুণ)। চাপ ফিড: {status_bn}, {age:.0f} মিনিট পুরনো। "
    "নিশ্চিত নয় — যাচাই ছাড়া খনন করবেন না।"
)
# status_bn: live→"সচল", stale→"পুরনো", offline→"বন্ধ"

Add alert_bn to QueueItem + the queue cache; render in the inspector with an EN / বাংলা toggle.
CSS: font-family: 'Nirmala UI', 'Kalpurush', system-ui so it renders on the venue laptop.
New test: alert_bn non-empty, passes check_safe_text, contains a digit (proves evidence-bound, not generic).
Also add a plain-language line — "স্বাভাবিকের চেয়ে ~৩ গুণ" beats z=4.2 for a non-technical operator (§8 explainability).
A2 ⚠️ §12 documentation gaps (10 minutes, real points)
data_note.md covers the 28-day extension but likely not the field-level extensions. Add an explicit table:
Official field
Transformation
Reason
data_quality_flags
pipe-string → array
CSV vs schema mismatch
work_orders.assignee_role
"null" → NULL
literal string in source
landmark text
Bengali digit fold ২৭→27
cross-lingual gazetteer match
(added) is_synthetic, source
new columns
provenance / baseline exclusion
(added) cluster_id, ambiguity_flag
new columns
dedup + Mirpur guard
And document the holdout completion explicitly: which fields holdout_injection.csv lacks, what you supplied (inflow/consumption from the DMA's own pre-event median), and the resulting precision@k. §12 asks for exactly this.
B. Remaining Flaws
CRITICAL
B1 · Load-test report is stale relative to the optimized code. TRACKING still reports 421.7 req/s, p95=137.74ms — those are pre-cache numbers. Judges comparing your zero-lock cache against a 137 ms p95 will ask. Re-run loadtest.py and regenerate all four artifacts (outputs/loadtest_report.json, docs/load_test_report.md, docs/assets/loadtest_latency.png, TRACKING line). Add warmup=50 and report cold vs warm.
B2 · Clean-start verification still unchecked (PS §14). This is the largest remaining rubric exposure. Do it before any further polish:

python -m app.ingest --reset
python -m app
# browser: queue renders 8 DMAs → B → C → E → fault reports=down → reset

Assert after reset: 6 rejects present, CASE-WO-8831 seeded, slots_free=1, no RPT-TEST-M.
B3 · Queue cache cold-start + invalidation coverage. If _QUEUE_CACHE["payload"] is None on first /queue (fresh DB, no mutation yet), you return null/500. Build it in the startup/lifespan hook. Then verify every mutation refreshes it: replay, fault, reset, case create, and case transition — a transition that doesn't refresh shows stale case status in the queue while the inspector shows the new one.
B4 · Test-DB isolation. Confirm tests/test_scenarios.py sets NRW_DB_PATH to a temp file before importing app modules. If it still writes RPT-TEST-M into the demo DB, your ambiguity tray shows a fake row to the judges.
HIGH
B5 · Docker volume can shadow Data_Pack. A bind mount ./data:/app/data hides the image's data/Data_Pack/; a named volume goes stale across rebuilds. De-risk by separating DB from data:
dockerfile

ENV NRW_DB_PATH=/app/var/nrw.db
RUN mkdir -p /app/var

yaml

volumes: [ nrw_var:/app/var ]      # NOT /app/data

Also: pip install --only-binary=:all: (fail fast, no compiler in slim), and .dockerignore must exclude *.db, outputs/, __pycache__, .git — a baked-in DB falsifies your clean-deploy claim.
B6 · Event logs, not just counters (§11). PS asks for logs on API + ingest + intelligence workers and "fusion/case events logged". Counters in /metrics are not logs. Emit structured JSON lines:
ingest_complete{source,ok,rejected}, role_failure{role,dma_id}, fusion_conflict{dma_id,pattern}, case_transition{case_id,from,to,actor}. Never include raw report text.
B7 · jsonschema FormatChecker. jsonschema.validate(obj, schema) ignores format: date-time unless you pass format_checker=jsonschema.FormatChecker(). Your 6 rejects pass via manual checks, but a judge typing a new bad timestamp will slip through.
B8 · Sanitize work-order labels at ingest, not at render. sanitize_work_order_type_label exists — if /dma/{id} returns the raw type (illegal_connection_review), a punitive phrase reaches the UI through a side door (§15).
B9 · PII claim vs ingest_rejections.raw_json. Docs assert rejection logs hold only report_id + hash. If raw_json still stores the full row for report-sourced rejects, the claim is false. Redact the text field or soften the sentence.
B10 · UI: 409 and busy-lock release. Treat 409 as success-with-existing-case (navigate to it), not a red banner. And ensure finally { busy = false; render(); } — a failed request must never leave buttons permanently disabled.
POLISH
B11 requirements.txt header still says "compatible with Python 3.12 Docker images" while the Dockerfile is now 3.14 — one-line drift fix.
B12 WAL doesn't work reliably on OneDrive-synced paths. Put the DB in finals/var/ (non-synced) and note it in README.
B13 Reset must keep Prometheus counters monotonic; only zero on full --reset, and re-ingest invalid_ingest.csv so the 6 rejects always exist for the demo.
B14 Sort queue by (rank, dma_id) so frozen Scenario-C ranks never reorder between identical refreshes.
B15 /cases POST during db=down should return 503 + clear message, not 500.
C. Honest Rubric Verdict
Dimension
Wt
Now
After fixes
What's missing
Intelligence & Fusion
25
23
24
LORO ✅; show per-role contribution in inspector
Operator App & Cases
20
16
19
Bangla alert, owner column in queue
Data Ingest & Scenarios
15
14
15
§12 extension + holdout-completion docs
Resilience & Safe Behavior
15
14
15
Bilingual linter, event logs
Deploy / Observe / Load
15
11
14
Clean start unverified, stale load report, Docker unbuilt
Documentation
10
9
10
3.12 drift, extensions table
Total
100
≈87
≈97
100/100 is not fully in your control. Two points sit outside it: the Docker build has never been executed on a Docker-capable machine, and judge weighting is subjective. Realistic ceiling with everything below done: 95–98.
High-ROI fix order (comfortable fit before freeze)
Window
Task
Points
11:40–12:10
A1 Bangla alert + bilingual linter + UI toggle + font + test
+3
12:10–12:30
A2 extensions table + holdout completion doc + B11 drift
+1
12:30–13:00
B2 clean-start verification + B3/B4 cache & test isolation
+2
13:00–13:20
B1 re-run load test, regenerate all 4 artifacts
+1
13:20–13:50
B5 Docker de-risk; attempt build on a teammate's Docker machine
+1
13:50–14:20
B6–B10 event logs, FormatChecker, ingest sanitize, PII, 409/busy
+1
14:20–15:00
90s recording: B → C → E → fault → reset
+2
15:00
CODE FREEZE
15:00–16:10
Rehearsal ×2 (B+E, C+E), secret scan, package
16:10–16:30
Submit + USB/cloud backup
Do A1 first. It is the only genuine unmet functional requirement, it is cheap, and it is the one thing a judge can point at and say "the Problem Statement asked for this and it isn't here."