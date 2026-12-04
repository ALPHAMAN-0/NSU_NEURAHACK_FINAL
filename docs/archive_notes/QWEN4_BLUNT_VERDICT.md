BLUNT VERDICT — 10:38 BST, 5h52m remaining
You are in good shape on discipline and bad shape on clock. You have spent 68 minutes on audit/docs and have zero application code. Audit quality is now above the point of diminishing returns. Stop auditing. The 100-point rubric gives 50 points to app + resilience + deploy — none of which exist.
Push to origin/one right now (after scan_secrets + confirm .env gitignored). Then freeze the contract in the next 12 minutes and start writing. Every minute spent re-reading Data_Pack from here is a minute not spent on the 50 points.
1. Gaps, Traps, Over-Engineering
🔴 Four things your audit does NOT contain — each can break the live demo
T1 — Wall-clock staleness will mark all 8 DMAs offline.
Data timestamps are 2025-12-01..03. Today is 2026-12-04. Any datetime.now() - last_live_at makes every feed ~368 days stale → scenario C's whole point (GUL-014 stale / MDP-007 offline / DHN-003 live) collapses, and the queue shows 8 offline DMAs.
Fix: a single scenario clock in meta.as_of. All age/staleness/crew-shift/report-recency math reads it. Never now().
python
def as_of(con) -> str:   # ISO ts
    return con.execute("SELECT value FROM meta WHERE key='as_of'").fetchone()[0]
# set on ingest: max(observations.ts); scenario replay may advance it

T2 — crews.csv availability is dated 2025-12-01 evening. Same bug class: filtering by today's date/weekday yields zero available crews. Resolve availability against as_of.
T3 — Negative apparent loss is VALID; negative consumption is INVALID.
Scenario A is metered 612 > inflow 462 → apparent_loss = −150. A validator that rejects apparent_loss < 0 deletes the exact signal scenario A is testing. The −50.0 in invalid_ingest.csv is negative consumption — reject that field only.
T4 — Only 2/8 DMAs have polygons. Any JOIN geometry in the queue path silently drops 6 DMAs. Queue-table-first; geometry is an optional badge. A DMA with no polygon must still rank.
🟠 Three more you have partially covered
Trap
Concrete failure
Fix
CREW-N1 max_jobs_per_shift=2, only available crew
Auto-assigning top-5 violates capacity → loses "constraints" + "safe behavior"
Capacity-constrained assignment; show slots_free, mark rest queued — no capacity
Scenario E closes WO-8831
You refresh ranking but not capacity
Closing a WO frees a CREW-N1 slot → next candidate promoted. This is your best demo beat.
holdout_injection.csv has only dma_id, ts, night_flow_kl_h
Ingesting into observations creates NULL inflow/consumption → NaN apparent loss poisons ranking
Separate offline_holdout table, never joined into features
Also: baseline must be built from a pre-event window. If your 28-day synthetic baseline absorbs the leak days, the anomaly vanishes.
✂️ CUT IMMEDIATELY (do not write these today)
Cut
Why
Leaflet/GeoJSON map
2/8 polygons; queue table satisfies "queue and/or map"
HGB learned ranker
Rules+stats+greedy optimization already satisfies "ML/statistical/NLP/optimization"
NIM/LLM explanations
Templates bound to evidence fields satisfy the citation rule with zero network risk
Prometheus/Grafana
/metrics text + structured JSON logs is sufficient
Installing Docker locally
Not installed; ship simple Dockerfile + tested python -m app (PS §11 allows equivalent)
Auth/RBAC/login
PS: "you may simplify roles in the UI" → role dropdown
WebSockets
5s poll or Refresh button
Alembic/migrations
CREATE TABLE IF NOT EXISTS + --reset
src/longctx.py, losses.py, build_notebook.py
Move to _retired/ now so nobody imports them
12:30 thin slice must include case assign — it's 20 points and it's what judges see. Reports role may be a stub at 12:30; cases may not.
2. Contract & Role Design (45 pts) — Cleanest CPU Implementation
Freeze this in the next 12 minutes: app/contract.py
One file, one owner, changed only by 30-second team sync. Everything else imports it.
python

POLICY_VERSION = "fusion-1.0"
ROLES = ("temporal", "hydraulic", "reports", "impact")

# Every role returns EXACTLY this. Pure function, no DB writes.
RoleOut = {
  "role": str, "dma_id": str, "available": bool,
  "score": float,          # 0..1 normalized anomaly/impact signal
  "confidence": float,     # 0..1 role-local certainty
  "pattern": str | None,   # "billing_artifact" | "physical_loss" | "report_burst" | None
  "evidence": [{"kind": str, "text": str, "refs": [{"table": str, "id": str, "field": str}]}],
  "meta": dict,            # z, baseline_median, mad, window, counts...
}

QueueItem = {
  "dma_id": str, "name": str, "rank": int, "priority_score": float,
  "pattern": str, "confidence": float, "review_required": bool,
  "freshness": {"feed_status": str, "last_live_at": str, "age_minutes": float, "stale": bool},
  "factors": [{"key": str, "label": str, "value": float, "weight": float, "contribution": float}],
  "evidence": [...], "gaps": [str], "alternatives": [str], "next_step": str,
  "capacity": {"slots_free": int, "available_crews": [str], "blocked": bool},
  "report_summary": {"raw": int, "unique": int, "ambiguous": int},
  "case": {"case_id": str, "status": str, "owner_role": str, "assigned_crew_id": str} | None,
  "rank_frozen": bool, "as_of": str, "policy_version": str,
}


Also write fixtures/queue_sample.json (2 items) at the same time. That single file lets Track C build the entire UI before Track B finishes. It is the highest-leverage artifact you can produce in the next 10 minutes.
Role implementations (all numpy/stdlib, no training)
roles/temporal.py (~120 LOC)
Per-DMA baseline from pre-event window: median + MAD of night_flow_kl_h and apparent_loss.
Robust z: 0.6745 * (latest − median) / MAD. CUSUM over window for sustained shift.
Billing artifact gate first: billing_batch flag OR metered > inflow → pattern="billing_artifact", score suppressed, next_step="NRW analyst — confirm billing batch".
Evidence: baseline median/MAD, window dates, latest value, z, flag.
roles/hydraulic.py (~100 LOC)
Consistency: night-flow ↑ and pressure ↓ → physical-loss-consistent. Night-flow ↑ and pressure flat → metering/billing suspicion.
Work-order age factor. Reads pressure_status for freshness, never mutates observations.
roles/reports.py (~150 LOC) — reuse your existing toolkit
light_canon + _script_bucket (do not trust lang label).
Dedup order: explicit duplicate_of → then near_dup_mask/groupify within (dma or landmark) × 6h window. Apply the bucket cap fix first.
Cross-lingual collapse via a ~30-entry alias lexicon: pani|jol|water|পানি, leak|লিক|ফুটছে|burst, pressure|চাপ|chap.
Landmark → DMA via gazetteer; "Mirpur" maps to 2 DMAs → dma_id=None, ambiguity=True. Missing lat/lon → same. Never guess.
Output raw / unique / ambiguous counts + burst z vs baseline report rate. Show the counts in the UI — that is your demonstrable dedup evidence.
roles/impact.py (~120 LOC)
Multi-criteria: population, critical sites, estimated loss kl/day, report burst, WO age → normalized weighted score with visible factors.
Optimization = greedy capacity-constrained assignment: sort by priority, assign only if crew skill matches, shift active at as_of, and open_jobs < max_jobs_per_shift. Everything else → blocked=True.
app/fusion.py (~180 LOC) — pure function
python

def fuse(dma_id, role_outs, freshness, capacity, cfg) -> dict:
    avail = [r for r in role_outs if r["available"]]
    gaps  = [r["role"] for r in role_outs if not r["available"]]
    base  = sum(r["score"]*cfg.w[r["role"]] for r in avail) / max(1e-9, sum(cfg.w[r["role"]] for r in avail))
    conf, review, frozen, alts = base, False, False, []
    temporal = next(r for r in role_outs if r["role"]=="temporal")
    reports  = next(r for r in role_outs if r["role"]=="reports")

    if temporal["pattern"] == "billing_artifact":
        return dict(pattern="billing artifact", confidence=0.15, review_required=True,
                    next_step="NRW analyst — confirm billing batch", gaps=gaps, rank_frozen=False)
    if reports["score"] > 0.6 and temporal["score"] < 0.3:
        conf *= 0.5; review = True
        pattern = "report-driven suspicion"; next_step = "verification-first — acoustic survey"
        alts.append("await SCADA confirmation")
    else:
        pattern = "suspected physical loss"; next_step = "acoustic survey — verify before excavation"

    if freshness["feed_status"] == "stale":
        conf = min(conf*0.6, 0.55); review = frozen = True; alts.append("wait for live pressure")
    elif freshness["feed_status"] == "offline":
        conf = min(conf*0.3, 0.35); review = frozen = True
        next_step = "manual review — feed offline"
    if capacity["blocked"]: alts.append("queued — no crew capacity this shift")
    return dict(pattern=pattern, confidence=round(conf,3),
                review_required=review or conf < cfg.min_conf,
                rank_frozen=frozen, alternatives=alts, gaps=gaps, next_step=next_step)

No DB writes inside fuse → testable, and Track B never touches api.py.
3. Minimum DB + Routes + Team Split
app/db.py — SQLite WAL, 14 tables

meta(key PK, value)                      -- as_of, scenario, policy_version, baseline_window
dmas(dma_id PK, name, zone, population, has_geometry, geom_json)
observations(obs_id PK, dma_id, ts, inflow_kl, metered_consumption_kl,
             night_flow_kl_h, avg_pressure_bar, flags, source, is_synthetic,
             UNIQUE(dma_id, ts, source))
reports(report_id PK, ts, dma_id, dma_id_hint, landmark_text, lang_label,
        lang_detected, text, text_norm, lat, lon, duplicate_of, cluster_id,
        ambiguity_flag, review_required)
work_orders(wo_id PK, dma_id, type, status, assignee_role, assigned_crew_id,
            opened_at, closed_at, resolution_code, notes)
crews(crew_id PK, crew_type, shift, available, max_jobs_per_shift, skills)
landmark_aliases(alias, dma_id)          -- MANY-to-many: Mirpur → 2 rows
critical_sites(site_id PK, dma_id, site_type, name)
pressure_status(dma_id PK, feed_status, last_live_at, applied_at)
cases(case_id PK, dma_id, status, owner_role, assigned_crew_id, next_step,
      priority_rank, confidence, review_required, created_at, updated_at)
case_audit(audit_id PK, case_id, ts, actor, action, from_status, to_status, payload_json)
ingest_rejections(id PK, source_file, row_no, reason, raw_json, ts)
role_outputs(id PK, run_id, dma_id, role, score, confidence, available, evidence_json, ts)
fusion_decisions(run_id, dma_id, pattern, confidence, review_required, rank,
                 factors_json, gaps_json, alternatives_json, next_step, policy_version, ts)
offline_holdout(dma_id, ts, night_flow_kl_h, ground_truth_tag, notes)  -- NEVER joined

Non-negotiables: PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000; · check_same_thread=False · uvicorn --workers 1 (SQLite + in-process state). Scenario C writes only pressure_status — observations are never mutated.
Routes (freeze at 10:50)
Method
Path
Purpose
GET
/health
per-component: db, ingest, each role, fusion + as_of, scenario, policy_version
GET
/metrics
Prometheus text: request count/latency histogram, ingest ok/rejected, fusion conflicts, case transitions
GET
/queue?limit=20&mock=1
{as_of, scenario, items:[QueueItem]} — mock=1 serves the fixture
GET
/dma/{id}
observations tail, role outputs, evidence, report clusters, WOs, pressure status
GET
/reports/unassigned
ambiguity tray (Mirpur / missing lat-lon)
POST
/cases
{dma_id, owner_role, assigned_crew_id?, next_step}
POST
/cases/{id}/transition
{action: ack|assign|act|escalate|close, actor, payload} → writes case_audit
GET
/cases, /cases/{id}/audit
list + audit trail
POST
/admin/replay
{scenario: A|B|C|D|E|reset} → {ok, as_of, affected_dmas}
POST
/admin/fault
{component, mode: up|down} — live resilience demo in 5 seconds
GET
/
UI
app/__main__.py must exist so python -m app works. Add python -m app.ingest --reset for sub-10-second demo reset.
File ownership — zero merge conflicts
Split by file, not by feature. Three people in api.py = conflicts.
Track
Owns exclusively
Branch
A
app/db.py, app/ingest.py, app/extend_history.py, tests/test_scenarios.py, docs/data_note.md
two
B
roles/*.py, app/fusion.py, docs/roles_evidence.md
three
C
app/api.py, app/cases.py, app/ui/*, app/__main__.py, loadtest.py, Dockerfile, compose.yaml, README.md, docs/architecture.md
one
Frozen, shared read-only
app/contract.py, fixtures/queue_sample.json, app/safe_language.py
owner: C
Merge into one at 12:30 / 14:15 / 15:00 only. Put this table in AGENTS.md.
Revised clock
Time
Action
10:38–10:50
scan_secrets → push origin/one → write contract.py + queue_sample.json → assign ownership
10:50–12:30
A: db+ingest+rejects · B: temporal+hydraulic+fuse · C: api+UI+cases (against mock=1)
12:30 GATE
ingest → roles → fusion → /queue → UI → assign to CREW-N1 → audit row
12:30–14:15
reports dedup+Mirpur · impact+capacity · replay A–E · fault injection · tests
14:15 GATE
Scenarios B, C, E green
14:15–15:00
/metrics, loadtest, docs, Dockerfile/compose
15:00 FREEZE
→ clean python -m app verify + 90s B/C backup video
15:30–16:10
docs, rehearsal ×2, secret scan, package
16:10–16:30
submit + USB/cloud backup
Push now. Freeze the contract. Write the fixture. Then code.
