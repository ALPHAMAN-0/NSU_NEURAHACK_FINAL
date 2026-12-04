1 · Scenario & Data Edge Cases
🔴 ground_truth_tag is in the scenario overlays, not just holdout. scenario_a carries billing_batch_artifact, scenario_d carries physical_leak_onset / heat_demand_surge. Your leak test will fail on /dma/{id}. Fix: strip ground_truth_tag at ingest for every source into offline_labels(dma_id, ts, source, tag); never joined to features.
🔴 Never SELECT * in API serializers. Explicit column allowlist per route. is_synthetic should be exposed (labeling requirement); ground_truth_tag must not.
🔴 Baseline contamination across replays. If overlay rows enter the baseline window, replay A → reset → replay B leaves a polluted median. Fix: baseline filter source IN ('starter','extended_baseline'); overlays get source='scenario_a'…'scenario_e' and are excluded permanently.
🔴 Crew shift is absolute-dated; as_of advances. CREW-N1 window is 12-01T16:00 → 12-02T02:00. Scenario A sets as_of=12-02T00:00 (OK), Scenario D sets 12-03T00:00 → zero available crews → everything blocked. Fix: evaluate shift as a recurring time-of-day window (16:00–02:00, crosses midnight) + status, anchored to as_of's date. Document the assumption in data_note.md.
🔴 Scenario C: do not insert NULL-metric observation rows. ORDER BY ts DESC LIMIT 1 will return the flags-only row → all metrics NULL → NaN rank. Fix: separate dma_flags(dma_id, applied_at, flags, source); observations is never written by C. If you must insert, every read needs WHERE inflow_kl IS NOT NULL.
Pin the three timestamps explicitly: feed_age_min = applied_at − last_live_at (GUL = 208, MDP = 475); obs_age_min = as_of − obs_ts; flag_ts = applied_at. Show feed age and obs age separately — never substitute one for the other.
global_ingest_status="degraded" is informational. DMA-DHN-003 is live and must stay undegraded. Per-DMA feed_status governs; do not broadcast the global flag.
rank_frozen needs a stored value. Add rank_snapshots(dma_id, scenario, rank, ts) written before overlay apply. Setting a boolean while still recomputing rank is not freezing.
Bengali digit folding is mandatory for dedup/landmark match. ধানমন্ডি ২৭ will not match Dhanmondi 27 without ২৭→27. Add digit folding to landmark lookup and report normalization.
RPT-B-0006 is a negation, not a complaint. জলাবদ্ধতা না পানি নেই contrasts waterlogging vs no-water. Detect না between two phenomenon tokens → semantic_ambiguous=True, exclude from the no-water cluster, route to review tray. Otherwise you inflate the burst.
RPT-B-0004 (চাপ একদম কম) must cluster with RPT-B-0007 (low pressure dhanmondi). Add a pressure-synonym axis (চাপ|pressure|chap × কম|low|kom) alongside the no-water axis. Assert raw=10, explicit_dups=4, unique≈5, ambiguous=1 — unique < raw is too weak a test.
Scenario D: latest-row-only reads it as pure heat surge. 12-02 night 24.1/inflow 725/metered 562; 12-03 night 24.3/inflow 765/metered 598 → night flow +0.8% while both inflow and metered +5.5%. Fix: aggregate the scenario window; two detectors — demand_surge (Δmetered ≈ Δinflow, Δnight flat) and physical_loss (night-flow z high, apparent loss rising). Narrative must cite both days.
🔴 Scenario E cold replay has no case to close. If the judge replays E without creating a case, "case closed in audit" fails. Fix: cases.wo_id (nullable, unique); auto-create a system case for open WOs at baseline ingest so WO-8831 always resolves. Also write work_order_audit independently of cases.
Capacity must count cases.assigned_crew_id, not work_orders.assignee_role. Both CREW-N1 and CREW-N2 are crew_lead_night; role→crew is ambiguous. Attribute pre-existing WOs to the available matching crew and store assigned_crew_id explicitly, or closing WO-8831 frees nothing.
Metric freshness ≠ pressure-feed freshness. E normalizes dma_metrics for GUL-014 but does not restore the pressure feed. Keep both indicators; do not auto-clear stale.
2 · Pre-Event Extended History
Baseline window = synthetic 11-01..27 only; recent window = starter days + overlays. If starter days leak into the baseline, GUL's already-elevated night flow is absorbed and the anomaly disappears.
σ must scale with each DMA's own level. Use σ = 0.03–0.05 × median(night_flow); min_mad = max(0.02 × median, 0.3 kL/h). Too small → z explodes for the 5 single-day DMAs; too large → nothing is anomalous.
Cap robust z at ±8 before it enters fusion, otherwise one thin-history DMA dominates the queue.
Seed the generator (SEED=42) and store the seed in meta. --reset must regenerate a byte-identical baseline or your load test and demo comparisons drift.
Add a mild weekly sinusoid (±3%) so CUSUM has something real to accumulate; document it as an assumption, not observed seasonality.
3 · Roles + Fusion Math
🔴 Do not renormalize weights over available roles. With hydraulic missing for 5 of 8 DMAs, renormalizing to 1 makes less-data DMAs rank higher — a direct violation of "no false high certainty on missing data." Fix: fixed denominator = sum of all role weights; missing roles contribute 0, reduce confidence, and append to gaps.
Confidence must fall with coverage: conf *= (n_available / n_roles) ** 0.5 on top of the freshness gate.
Hydraulic is corroboration, not an independent alarm. Only 3 DMAs have pressure_events; a high severity with flat temporal signal must not drive rank. Bound its contribution (≤25%) and make it contradict when night-flow↑ but pressure flat.
Guard every denominator: MAD, baseline report rate (B burst z with ~0 starter reports), max−min in min-max normalization, population, pipe_km, and sum(weights) when all roles are faulted down.
Replace cross-DMA min-max with clipped z or ratio-to-own-baseline for impact factors — population/pipe_km span orders of magnitude and one DMA will dominate.
All-roles-down must return HTTP 200 with a degraded banner, deterministic impact-only fallback ordering, and review_required=True — not 500, not an empty queue.
Replay must be idempotent and composable. Track applied_scenarios in meta; re-applying C twice must not double-degrade, and B+C on the same baseline (tie case) must both hold.
4 · Resilience & Observability
🔴 Materialize /queue; do not recompute roles per request. Compute on ingest/replay/case-transition, persist to fusion_decisions, serve read-only. Otherwise 2000 reqs × 30 concurrency will hammer SQLite and your p95 collapses.
/health must be component-level: db_writable, ingest_last_run, each role's up/down, fusion, plus as_of, scenario, applied_scenarios, policy_version, degraded_dma_count. Return 200 + status="degraded"; reserve 503 for truly unusable.
/metrics: latency must be a histogram, not a gauge. Required counters: ingest_ok_total, ingest_rejected_total, role_failure_total, fusion_conflict_total, case_transition_total, degraded_dma_count. Emit # HELP/# TYPE.
Snapshot fallback must flag itself. Cache last-good queue JSON in memory; on DB error serve it with stale_snapshot=True and snapshot_age_s. Silent stale service is worse than an error.
/admin/fault needs a db mode to demo the snapshot path, and must be reversible + idempotent. Decide whether --reset clears faults (recommend: yes).
PII hygiene is scored: never log raw citizen-report text. Log report_id + hash only. Add a redaction helper and use it in every log call.
Dockerfile must not COPY .env; add .dockerignore. Load test must record status-code distribution and note cold vs warm start.
5 · Scope / Clock (solo, 5h35m)
Cut now: map/Leaflet entirely (2/8 polygons → show centroid as text), Prometheus/Grafana, Makefile, optional HGB ranker, separate ambiguity page (make it a queue filter), role-selector logic (static label).
Keep hydraulic but cap it at ~60 LOC — it exists to justify ingesting pressure_events and to produce the reports↑/SCADA-flat conflict. Nothing more.
One HTML file, vanilla fetch, no build step. Queue table + inspector + case panel + rejections drawer on a single page.
Ship Dockerfile/compose.yaml unverified but simple; python -m app is the tested primary path (PS §11 permits an equivalent). Do not spend a minute installing Docker.
Revised solo gates: contract+db+ingest 11:40 → roles+fusion 12:20 → api+UI thin slice 12:30 → scenarios A–E + tests 13:45 → resilience+/metrics 14:15 → loadtest+4 docs 15:00 FREEZE → clean-start verify + 90s B/C/E capture 15:30 → rehearsal ×2 + secret scan + package 16:10 → submit 16:30.
If behind at 12:30: drop hydraulic to a stub returning available=False (fusion already handles gaps), drop the ambiguity drawer, keep ingest→temporal+reports+impact→fusion→queue→assign→audit. That spine alone carries Intelligence 25 + App 20.