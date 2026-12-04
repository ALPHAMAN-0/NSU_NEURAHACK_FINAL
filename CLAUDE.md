# NeuraHack 2026 Final — Rules & Requirements Coverage

**Water Loss & Leak Prioritization Command Platform** — *Build. Fuse. Prioritize. Deploy. Observe.*

Source: NSUCEC NeuraHack 2026 Final problem statement, `NeuraHack_2026___AI_Hackathon_Problem_Statement.pdf` — 9 pages: cover, §1–§17, Glossary. Compiled 2026-12-04.

Every rule in the PDF is captured below with a stable ID and a source reference (`§n` = PDF section, `p1` = cover page). Rules that matter in two places are cross-referenced by ID. No page carries strike-outs or annotations. The §8 Bangla alert is re-typed from the rendered page because the PDF text layer garbles it. Facts from `Data_Pack/README.md`, which §12 names as the source for units and metric conventions, are in §10 and tagged `README`. Rules that appear only in a schema file or in the data rows themselves are tagged `schema` or `data` (NO-15, CNV-01, INV-01 – INV-06, and the "Checked against the Data_Pack" notes under DAT-04, CAP-04 and Scenarios A, B, E). Ambiguities checked against the real Data_Pack files are marked **Resolved** in §17.

| Tag | Meaning |
|---|---|
| **MUST** | Mandatory in the PDF, or explicitly scored in the §16 rubric |
| **MUST NOT** | Prohibited (tick = verified absent) |
| **SHOULD** | "Recommended" in the PDF |
| **MAY** | "Optional" or "you may" in the PDF |
| **Derived:** | Interpretation or implication added here — not PDF text |

Tick a box only when the item is built **and** you can show it live.

## Coverage index — PDF section → primary IDs

| PDF | Topic | Primary IDs |
|---|---|---|
| p1 | Duration, compute, dataset, simulator, tracks, challenge at a glance | EVT-01 – EVT-08, CAP-10 |
| §1 | Executive summary | CAP-01 – CAP-09, operational context |
| §2 | Background | CAP-14 – CAP-17, operational context |
| §3 | Problem statement + "Must not" | CAP-11 – CAP-13, NO-01 – NO-04 |
| §4 | Users (+ case ownership) | USR-01 – USR-04, CASE-01 – CASE-07 |
| §5 | Scope | Scope lists, NO-07, NO-14 |
| §6 | Functional expectations | FN-01 – FN-14, NO-12, NO-13 |
| §7 | Intelligence roles + fusion | AI-01 – AI-09, NO-09, NO-13 |
| §8 | Decision support and explainability | EXP-01 – EXP-06, reference card, Bangla alert |
| §9 | Scenarios A–E | SCN-01 – SCN-03, SCN-A1 – SCN-E5, EVT-05, EVT-06 |
| §10 | Application resilience | RES-01 – RES-07, NO-05 |
| §11 | Deployment and testing | OPS-01 – OPS-10, NO-10 |
| §12 | Data pack and how to use it | Data_Pack inventory, RDM-01 – RDM-12, DAT-01 – DAT-11, CNV-01 – CNV-04, Q-01 – Q-08, NO-08, NO-11 |
| §13 | Required deliverables | DLV-01 – DLV-13 |
| §14 | Pre-demo checklist | PDC-01 – PDC-13 |
| §15 | Guardrails | GRD-01 – GRD-06, NO-06 |
| §16 | Evaluation rubric | Score map, RES-06, DLV-14 |
| §17 | Final challenge statement | Final challenge statement |
| Appendix | Glossary | Glossary |
| Data_Pack | README, schema notes and the rows themselves | RDM-01 – RDM-12, NO-15, INV-01 – INV-06, "Checked against the Data_Pack" notes |

---

## 1. Event constraints

| ID | Constraint | Source |
|---|---|---|
| EVT-01 | Final duration: **7 hours** | p1 |
| EVT-02 | Compute: **CPU only** (GPU not required); every technique must be CPU-friendly | p1, §7 |
| EVT-03 | Dataset: `Data_Pack/` (schemas, samples, scenario replays) | p1 |
| EVT-04 | Simulator: **none**. You integrate the provided data and may extend it (documented) | p1 |
| EVT-05 | Demo: show the **queue, evidence, and case flow**. Prepare **both B and C**; the judge picks one to replay | p1, §9 |
| EVT-06 | Tie-break: if scores are tied, judges may ask tied teams to replay **B and C together on the same baseline** | §9 |
| EVT-07 | Tracks — **Application:** operator queue/map, case workflow, explanations · **AI / decision intelligence:** ≥3 intelligence roles, fusion, ranking, uncertainty · **Deployment and testing:** deploy, observe, degrade safely, load test | p1 |
| EVT-08 | Core goal: NRW / leak **prioritization command platform** with multi-signal intelligence. Must include: operator app, backend, ≥3 roles, fusion, ranked queue, case workflow, deployment and testing evidence. Intelligence: multiple ML / statistical / NLP / optimization parts that **jointly** drive prioritization | p1 |

**Derived:** EVT-06 makes replay a correctness requirement, not a demo trick. Build `reset-baseline` + `replay <A–E>` early and keep replays idempotent, so B and C can be stacked on one baseline without corrupting each other.

## 2. Score map (§16)

| Dimension | Pts | What is judged | Covered by |
|---|---|---|---|
| Intelligence and fusion | 25 | ≥3 distinct roles that **all affect rank**; fusion policy handles conflict; `confidence` or `review_required` is emitted | AI-01 – AI-09, FN-07, NO-13 |
| Operator app and case workflow | 20 | Ranked queue with visible factors; evidence and explanations; case assign → act → resolve/escalate **with audit** | FN-03, FN-05, FN-06, USR-01 – USR-04, CASE-01 – CASE-07, EXP-01 – EXP-06 |
| Data ingest and scenarios | 15 | ≥2 source types; schema validation; invalid rows rejected and logged; scenarios **B and C replay correctly**; extended history labelled | FN-01, DAT-01 – DAT-11, CNV-01 – CNV-04, Q-01 – Q-08, SCN-01 – SCN-03, SCN-B1 – SCN-C6 |
| Resilience and safe behavior | 15 | **Per-DMA** degraded mode on stale data; fallback ranker; human review and no auto-dispatch; safe wording | RES-01 – RES-07, NO-04, NO-05, GRD-01 – GRD-06 |
| Deployment, observability and load test | 15 | Reproducible launch (compose or Kubernetes); health, logs or metrics; latency and errors reported | OPS-01 – OPS-10 |
| Documentation and problem understanding | 10 | Understanding of operational challenges, documented architecture and data flow, key assumptions, limitations, and setup instructions | DLV-02, DLV-03, DLV-06, DLV-14, DAT-09 |
| **Total** | **100** | | |

**Derived:**
- B and C carry points in three dimensions: B exercises the §7 conflict rule (Intelligence), C exercises per-DMA degraded mode (Resilience), and both must replay correctly (Data & scenarios). Rehearse them before anything else.
- The rubric is stricter than §10. §10 asks you to demo at least one failure case; the rubric scores fallback ranker, per-DMA degraded mode and no-auto-dispatch separately. Build all three.

## 3. MUST NOT

**There is no disqualification clause.** The PDF never says a team is disqualified for anything (checked against the full text). The hard lines are the §3 "Must not" list, the §7 "Not sufficient" list and the §6 Mandatory items. Breaking one costs points under the §16 rubric, and some would sink a whole dimension: a notebook-only submission (NO-12) fails FN-06 and most of the 20-point app dimension. Treat every NO-* item as a hard line anyway.

- [ ] **NO-01** · Prove illegal use. No fraud/theft verdicts; no theft-proof claims. (§3, §5, §14)
- [ ] **NO-02** · Change billing or service automatically; no billing action. (§3, §5)
- [ ] **NO-03** · Control physical valves; no autonomous shutoffs. (§3, §5)
- [ ] **NO-04** · Show high confidence on stale or missing data. (§3)
- [ ] **NO-05** · Auto-dispatch. Low confidence → human review. (§10, §16)
- [ ] **NO-06** · Punitive automation. (§15)
- [ ] **NO-07** · Real customer PII. Use synthetic or anonymized identities only in demos. (§5, §15)
- [ ] **NO-08** · Feed `ground_truth_tag` into production ranking logic — it is for offline validation only. (§12)
- [ ] **NO-09** · Invent readings in explanations. LLM text must cite evidence fields or be labelled generic guidance. (§7, §15)
- [ ] **NO-10** · Hard-code secrets. (§11)
- [ ] **NO-11** · Alter original starter rows when extending history. (§12)
- [ ] **NO-12** · Submit by notebook alone — a working operator-facing UI is mandatory. (§6, §14)
- [ ] **NO-13** · Rely on what the PDF calls **not sufficient**: a single global anomaly score; static dashboard colors that do not reflect real signals; threshold coloring only; a chatbot that has nothing to do with the queue; decorative AI. (§6, §7)
- [ ] **NO-14** · Build out-of-scope items: production SCADA/CIS integration, an organizer world simulator. (§5) Research-grade hydraulics simulation is not banned, only advised against (§12 effort guidance; see Scope below).
- [ ] **NO-15** · Present the work-order type `illegal_connection_review` as a finding or verdict. It is a review category only and is never proof of illegal use. Ingest must still accept it as a valid enum value; show it in the UI as a neutral review label (e.g. "connection review – needs verification"). (`schema` work_orders.type, citing §3 and §15) No starter row uses it, but your generators or a judge's file may.

## 4. Scope (§5)

- **In scope:** synthetic IDs; DMA geometry; time-series metrics; pressure; work orders; citizen reports; multi-model fusion; case audit; operator UI; deploy; health/metrics; load test; data methodology note.
- **Out of scope:** production SCADA/CIS; real customer PII; autonomous shutoffs or billing action; fraud/theft verdicts; organizer world simulator.
- **Effort guidance (§12):** spend engineering time on the command platform and fusion, not on research-grade hydraulics simulation.

## 5. Platform capabilities (p1, §1–§3)

**Operational context** (understanding it is scored under Documentation, §16): build **and run** an intelligent decision-support platform for the operations center of a city water utility (think WASA in Bangladesh, or any comparable utility), used by control-room and field staff. Utilities lose a large share of water before it is ever billed — leaks, failed joints, metering errors, DMA boundary problems. Crews are limited. The control room works from several imperfect, overlapping signals: night-flow drift, pressure events, work orders open a long time, citizen complaints that are often duplicated or vague. Wrong prioritization wastes crew time and leaves people with low pressure for longer; overconfident automation during delayed SCADA ingest misleads operators. The §2 picture: a busy evening in a crowded ward, low-pressure complaints climbing, one DMA's night flow rising for a week, a billing batch throwing readings off elsewhere, only one night crew free, social media repeating the same rumors, a few posts naming a landmark the control room recognizes.

The platform MUST:

- [ ] **CAP-01** · Watch DMA-level indicators and open work; help staff understand NRW risk and spot loss patterns as they emerge. (p1, §1)
- [ ] **CAP-02** · Flag **more than one type** of risk pattern, each with evidence and a statement of uncertainty. (§1)
- [ ] **CAP-03** · Combine citizen reports with meter and hydraulic signals, reading reports without mistaking a viral post for the truth. (p1, §1)
- [ ] **CAP-04** · Decide what to investigate first when crews are limited — rank taking **SLA, critical sites and crew limits** into account. (p1, §1) Data: `sla_hours_remaining` and `priority_hint` in `work_orders.csv` (AMB-05), `critical_sites.csv`, `crews.csv`. **Checked against the Data_Pack (`data`):** crew limits are concrete. `CREW-N1` (the only available crew, `acoustic_survey`) has `max_jobs_per_shift = 2`, so at most two DMAs can get a crew tonight; everything below rank 2 needs an explicit "no crew this shift" state. Match `crew_type` to the next step (verify → `acoustic_survey`; repair → `excavation_repair`, which is `CREW-N2`, busy). `CREW-N1` and `CREW-N2` share `assignee_role = crew_lead_night`, so the role alone doesn't identify a crew.
- [ ] **CAP-05** · Fuse signals that agree **and** signals that conflict, and say how confident it is. (§1)
- [ ] **CAP-06** · Support cases that a human owns: assign, acknowledge, escalate, close, audit. (§1)
- [ ] **CAP-07** · Explain each recommendation with evidence the operator can inspect. (§1)
- [ ] **CAP-08** · Stay observable even when ingest or a model fails. (§1)
- [ ] **CAP-09** · Show it can handle modest load on **one documented API path**. (§1)
- [ ] **CAP-10** · Keep working when feeds arrive late, arrive incomplete, or contradict each other. (p1)
- [ ] **CAP-11** · Deliver a **prototype** that helps utility staff prioritize leak investigation and NRW response using several imperfect data streams, with trade-offs that are easy to understand. (§3)
- [ ] **CAP-12** · **Every alert has evidence** behind it. (§3)
- [ ] **CAP-13** · **Every case has an owner and a status.** (§3)

Coordinator questions the UI must help answer (§2):

- [ ] **CAP-14** · Is this physical loss or a **data artifact**?
- [ ] **CAP-15** · What is the impact on nearby **schools and clinics**?
- [ ] **CAP-16** · What is the **safe next step** — verify, acoustic survey, or DMA review?
- [ ] **CAP-17** · Does the UI **admit what it doesn't know** when pressure data stops updating?

## 6. Functional expectations (§6)

- [ ] **FN-01** · MUST · Ingest **≥2 source types** (e.g. DMA metrics + reports or work orders).
- [ ] **FN-02** · MUST · **≥2 risk pattern types** with evidence — not only threshold coloring.
- [ ] **FN-03** · MUST · **Ranked queue** with explicit ranking factors.
- [ ] **FN-04** · MUST · Lower confidence or safe fallback when data is **missing, late, or conflicting**.
- [ ] **FN-05** · MUST · Case workflow: **assign → act → resolve/escalate** with visible status.
- [ ] **FN-06** · MUST · Operator-facing application — working UI; not submission by notebook alone.
- [ ] **FN-07** · MUST · Meaningful AI / ML / NLP / statistics / optimization — not decorative.
- [ ] **FN-08** · MUST · Reproducible deploy, observability, resilience demo, load-test evidence.
- [ ] **FN-09** · SHOULD · Map or ward context.
- [ ] **FN-10** · SHOULD · Citizen report NLP (BN/EN).
- [ ] **FN-11** · SHOULD · Bengali/Banglish alert sample (template: EXP-06).
- [ ] **FN-12** · MAY · Rainfall context.
- [ ] **FN-13** · MAY · Crew scheduling sketch.
- [ ] **FN-14** · MAY · Asset graph.

**Derived — risk pattern types the PDF itself names** (pick ≥2 for FN-02): night-flow uplift/drift (§1, §8); report cluster (§8); pressure event / pressure vs demand (§1, §7); long-open work order (§1, §8); billing-cycle artifact (§9 A, Q-07); heat demand surge (§9 D, §15).

## 7. Users and case workflow (§4)

| User | Needs from the UI |
|---|---|
| Control room coordinator | Ranked priorities, confidence, assign cases |
| Crew / leak detection lead | Why this site, where, update status |
| NRW analyst | Validate signals, document false positives |

- [ ] **USR-01** · MAY · Roles can be simplified in the UI.
- [ ] **USR-02** · MUST · Each need above is served — coordinator: FN-03, AI-06, CASE-02 · crew lead: EXP-01, CASE-02 · analyst: USR-04, GRD-05.
- [ ] **USR-03** · MUST · On **at least one high-priority case**, show who it was **sent to**, who **owns** it, the **next step**, and its **status**.
- [ ] **USR-04** · MUST · The NRW analyst can **validate a signal** and **mark an alert as a false positive** in the app, with a reason (e.g. billing spike, demand surge). The action is recorded in the audit history (CASE-04). GRD-05 covers the written documentation of false positives. (§4)

Case workflow:

- [ ] **CASE-01** · MUST · Every case has an **owner** and a **status**. (§3)
- [ ] **CASE-02** · MUST · Workflow **assign → act → resolve/escalate** with visible status (§6); actions: assign, **acknowledge**, escalate, close, audit (§1).
- [ ] **CASE-03** · MUST · At least **one transition** shown live (assign/ack/close/escalate). (§14)
- [ ] **CASE-04** · MUST · Transitions recorded in an **audit** history. (§5 "case audit", §16 "with audit")
- [ ] **CASE-05** · MUST · Low-confidence items go to human review — never auto-dispatched. (§10)
- [ ] **CASE-06** · MUST · Case events are logged, alongside fusion events. (§11)
- [ ] **CASE-07** · MUST · Scenario E closure path works end to end — SCN-E1 – SCN-E5. (§9)

**Derived:** one append-only case-event log (`case_id, from_status, to_status, actor, ts, reason, evidence_ref, policy_version`) satisfies CASE-04, CASE-06, SCN-E3 and DLV-13 (audit export) with a single mechanism.

## 8. Intelligence: ≥3 roles + fusion (§7)

| Role | Example techniques (CPU-friendly) | Counts toward ≥3? |
|---|---|---|
| Temporal / NRW anomaly | Baseline, CUSUM, STL, isolation forest, night-flow regression | Yes |
| Hydraulic / stress | Pressure vs demand; work-order age; hybrid rules + learned weights | Yes |
| Citizen reports | Dedup, cluster, landmark→DMA; TF-IDF / small text models | Yes |
| Impact ranker | LightGBM/sklearn; multi-criteria score with constraints | Yes |
| Explanation *(optional)* | Template or RAG/LLM **bound to stored metrics** (do not invent readings) | **Derived:** no — it does not affect rank (AMB-01) |

- [ ] **AI-01** · MUST · **≥3 distinct intelligence roles**, and **all of them affect rank**. (§7, §16)
- [ ] **AI-02** · MUST · Each role is **easy to identify** in your architecture and in your demo — as a module, a service, or a pipeline stage. (§7)
- [ ] **AI-03** · MUST · All roles feed a **single** fusion + ranking outcome. (§7)
- [ ] **AI-04** · MUST · **Fusion is a dedicated policy layer** that combines role outputs and deals with **conflict**. (§7)
- [ ] **AI-05** · MUST · Conflict rule from the PDF: reports spike while SCADA stays flat → go **verification-first** and **lower hydraulic confidence**. (§7)
- [ ] **AI-06** · MUST · Fusion emits a **`confidence`** value or **`review_required`**. (§7, §16)
- [ ] **AI-07** · MUST · Fusion policy **shown live** on conflicting or multi-role signals. (§14)
- [ ] **AI-08** · MUST · Submit evidence for the ≥3 roles **and a validation approach**. (§13)
- [ ] **AI-09** · MUST · An explanation role, if built, is template or RAG/LLM **bound to stored metrics** (NO-09). (§7)

**Derived:**
- Ship **four** rank-affecting roles (Temporal, Hydraulic, Citizen, Impact). A "one role down" demo (RES-05) then still leaves ≥3, and no role can be argued decorative.
- Validation approach (AI-08) without breaking NO-08: an offline harness scores the roles against `ground_truth_tag` and `holdout_injection.csv`; production code never reads `ground_truth_tag` — enforce with a test.
- Make the fusion output one record per DMA: per-role score + confidence + data freshness, conflict flags, final `confidence`, `review_required`, recommended next step, `policy_version`. Queue, evidence card and audit all render from that record.

## 9. Decision support and explainability (§8)

- [ ] **EXP-01** · MUST · High-impact items are **open to inspection**.
- [ ] **EXP-02** · MUST · Show where signals **disagree**.
- [ ] **EXP-03** · MUST · Show the **alternatives** you considered.
- [ ] **EXP-04** · MUST · Make clear what **humans still have to decide**.
- [ ] **EXP-05** · MUST · Evidence baselines come from **extended history** (starter data has only a few days), documented in the data note.
- [ ] **EXP-06** · SHOULD · Bengali/Banglish alert sample (FN-11), modelled on the Bangla alert below.

Reference card from the PDF (figures are examples only):

```text
PRIORITY CASE: DMA-GUL-014 | Rank #2
Pattern: Night-flow uplift + report cluster
Evidence: +18% vs 28d baseline; 7 reports in 6h; WO-8831 open 13d
Impact: NRW band 42-55 kL/day; clinic within 400m
Next step: Acoustic crew - verify before excavation
Caveat: Pressure feed delayed 45 min (rank frozen 14:32)
```

**Derived — what each card field implies you compute and store:**

| Card field | Implication |
|---|---|
| Rank #N | Position in the ranked queue (FN-03) |
| Pattern | Named pattern type(s); several can co-occur (FN-02) |
| Evidence | % change vs a per-DMA N-day baseline; report count in a time window; age of open work order |
| Impact | NRW **band** (a range, not a point) in kL/day; distance to nearest critical site |
| Next step | A safe, non-destructive action ("verify before excavation") |
| Caveat | Per-feed data freshness; **rank-freeze timestamp** when a feed is stale (AMB-07) |

Illustrative Bangla alert (wording may vary):

> মোহাম্মদপুরের বেড়িবাঁধ এলাকায় গত ৬ ঘণ্টায় পানির চাপ কম থাকার ৭টি অভিযোগ এসেছে। DMA-GUL-014 এলাকায় রাতে পানির প্রবাহ স্বাভাবিকের চেয়ে ১৮% বেশি। পানির চাপ মাপার সেন্সর থেকে তথ্য আসতে ৪৫ মিনিট দেরি হচ্ছে। তাই এই মূল্যায়নের ওপর আস্থা মাঝারি। পরবর্তী নিরাপদ পদক্ষেপ হলো শব্দ শনাক্তকারী যন্ত্র দিয়ে পাইপে লিক আছে কি না যাচাই করতে মাঠে দল পাঠানো।

**Derived — template order:** landmark/area → report count in window → night-flow deviation vs normal → data-delay caveat → explicit confidence level (মাঝারি = medium) → safe next step (acoustic verification in the field).

## 10. Data pack and ingest (§12)

### Data_Pack inventory

| Path | Contents |
|---|---|
| `schemas/` | JSON schema per entity — `dma_master`, `dma_metrics`, `citizen_reports`, `work_orders`, `pressure_events`, `critical_sites`, `crews`, `landmark_gazetteer` — and per scenario JSON file — `pressure_feed_status`, `work_order_update` |
| `samples/` | Starter CSVs; `dma_boundaries.geojson`; `critical_sites.csv`; `crews.csv` (shift and availability, for crew limits); `landmark_gazetteer.csv` (landmark/alias to DMA); optional `holdout_injection.csv` for your own validation; `invalid_ingest.csv` (rows that must be rejected) |
| `scenarios/` | Replay bundles A–E (SCN-*) |
| `README.md` | Units, metric conventions, and how apparent loss (`inflow_kl - metered_consumption_kl`) behaves |

**Starter data is intentionally small:** metrics cover **four days for three DMAs** and **a single day for the rest**; map polygons cover **only a subset** of DMAs.

### Data_Pack README facts (`README`)

`Data_Pack/README.md` holds the units and metric conventions §12 refers to. Ingest, the roles and the data note must follow these. The *Why it matters* column is **Derived**.

| ID | Fact | Why it matters |
|---|---|---|
| RDM-01 | All data is synthetic. IDs, zone codes (e.g. `GUL`, `MDP`), coordinates and polygons are invented. **Do not read a zone code as an area abbreviation.** | Never map `GUL`/`MDP` to real places in UI or text (GRD-01) |
| RDM-02 | `ts` is UTC. A daily row at `T00:00:00Z` describes the day starting at that time. | Baselines are per day (CNV-03) |
| RDM-03 | `night_flow_kl_h` is the minimum overnight flow for that day, in kL/h; it does not change within a day. An overlay with an intraday `ts` (Scenario B at 18:00Z) is a point-in-time check carrying the same day's night-flow value. | Don't treat an intraday overlay as a new night-flow reading |
| RDM-04 | `inflow_kl` = measured DMA inflow per day. `metered_consumption_kl` = billed or metered consumption per day. | Units for apparent loss |
| RDM-05 | Apparent loss (`inflow_kl - metered_consumption_kl`) stays small and steady when nothing is wrong and **widens when a leak starts** (see `DMA-GUL-014`, `DMA-MDP-007`). | Leak signature for the Temporal role |
| RDM-06 | Night flow stays below average hourly inflow (`inflow_kl / 24`) in every row. | Generated rows (DAT-06) must keep this true |
| RDM-07 | `billing_batch` raises `metered_consumption_kl` only; inflow doesn't move, so apparent loss goes negative — `DMA-DHN-003` on 2025-11-30 (Scenario A). **Not a leak.** | Same as Q-07 |
| RDM-08 | **Demand surge (heat)** raises metered consumption **and** inflow together, with night flow **flat**; apparent loss stays about the same. | Not a leak by itself. Scenario D must separate heat from the real leak; document it as a false-positive case (GRD-05) |
| RDM-09 | `dma_boundaries.geojson` has polygons for **only 2 of 8 DMAs**. | A map must show the other 6 DMAs without shapes (e.g. a list or a marker) |
| RDM-10 | On the evening of 2025-12-01 **only one** night acoustic crew is available (`CREW-N1`); `CREW-N2` is busy; day crews are off shift. Shift times are UTC. `assignee_role` in `crews.csv` matches `assignee_role` in `work_orders.csv`. | This is the "only one night crew is free" limit for CAP-04 |
| RDM-11 | `landmark_gazetteer.csv` `aliases` is pipe-separated. Matching is a starting point: text such as `Mirpur` alone, or a landmark with no alias match, should be **flagged for review rather than guessed**. | Citizen role: vague location → `review_required`, never a guessed DMA (Q-06) |
| RDM-12 | Baselines are short; extend them yourself and label generated rows. | Same as DAT-06, DAT-07 |

### Responsibilities

- [ ] **DAT-01** · MUST · Load the baseline files from `samples/`: `dma_master.csv`, `dma_metrics.csv`, `citizen_reports.csv`, `work_orders.csv`, `pressure_events.csv`, `critical_sites.csv`, `crews.csv`, `landmark_gazetteer.csv`.
- [ ] **DAT-02** · MUST if you use a map · Load `dma_boundaries.geojson`.
- [ ] **DAT-03** · MUST · Run `invalid_ingest.csv` **separately** to test rejection and logging, including **invalid timestamps** and **DMA IDs absent from the master list**.
- [ ] **DAT-04** · MAY · For optional validation, apply `holdout_injection.csv` as a **partial input** to a documented test, supplying any fields required for a complete metric record. **Checked against the Data_Pack (`data`):** its rows carry only `dma_id`, `ts`, `night_flow_kl_h`, `ground_truth_tag` and an extra `notes_for_team_validation` column. The schema also requires `metered_consumption_kl` and `data_quality_flags`, so the test must supply those (and `inflow_kl`, which keeps apparent loss computable), document the values used, and keep the holdout's `ground_truth_tag` out of ranking (NO-08). `DMA-BRD-005` is the injected leak; `DMA-UTT-011` is the negative control.
- [ ] **DAT-05** · MUST · Implement ingest that matches the **schemas** (schema validation is scored); document any extensions.
- [ ] **DAT-06** · MUST · **Extend the metrics history** beyond the starter rows (e.g. a multi-week baseline per DMA) so temporal baselines cover a meaningful window — generated or public data, **clearly labelled**.
- [ ] **DAT-07** · MUST · Keep original rows unchanged; **mark generated rows** as such (NO-11).
- [ ] **DAT-08** · SHOULD · Extend map geography (recommended but optional).
- [ ] **DAT-09** · MUST · Write the **data note**: how you augmented or generated data, your assumptions, and the limitations — including the baseline extension (EXP-05).
- [ ] **DAT-10** · MAY · Use public weather/OSM data, **with citation**.
- [ ] **DAT-11** · MAY · Build small generators; document leak onset, billing artifact, report clusters, stale flags.

### CSV conventions (MUST follow)

- [ ] **CNV-01** · `data_quality_flags` in CSV is a single token (`ok`, `billing_batch`, `stale`, …), or pipe-separated tokens (`stale|estimated`) if you use more than one flag. The schema allows exactly five tokens: `ok`, `estimated`, `stale`, `interpolated`, `billing_batch` (`schema`). Any other token is invalid (INV-04).
- [ ] **CNV-02** · `ground_truth_tag`, when present, is for your offline validation only (NO-08).
- [ ] **CNV-03** · All timestamps are **UTC (`Z`)**. Bangladesh local time is **UTC+6**.
- [ ] **CNV-04** · All values are synthetic. Measure change against **each DMA's own baseline**, not absolute levels — night-flow figures here are not meant to match real network ratios.

**Derived:** store and compute in UTC; convert to Bangladesh time only at render time and label the zone on every displayed timestamp (freeze times, `last_live_at`).

### Known data quirks — the pack is not pre-cleaned; handle these in ingest (MUST)

| ID | Quirk | Required handling | Done |
|---|---|---|---|
| Q-01 | `data_quality_flags` is a **string** in CSV but an **array** in the schema | Normalise in ingest so rows validate against the schema | [ ] |
| Q-02 | `duplicate_of` is set on only **some** duplicate reports | The others need text/time similarity | [ ] |
| Q-03 | Reports mix Bangla, English and Banglish; the `language` label is not always right (some Banglish text is labelled `en`); some reports lack `lat`/`lon` or are ambiguous | Don't trust `language`; handle missing or ambiguous location | [ ] |
| Q-04 | Some scenario overlays carry **flags but no metric values** (scenario C) | Apply the flags; keep the last known readings and their original observation timestamps (SCN-C3) | [ ] |
| Q-05 | `work_orders.csv` writes a missing `assignee_role` as the literal string `null` | Treat as missing, not as a role | [ ] |
| Q-06 | Some reports have no `dma_id_hint` | Map the landmark or text to a DMA; `landmark_gazetteer.csv` is a starting point and **not complete** | [ ] |
| Q-07 | A `billing_batch` row raises `metered_consumption_kl` but not `inflow_kl`, so apparent loss goes **negative** | This is the **artifact signature, not a leak** | [ ] |
| Q-08 | `samples/invalid_ingest.csv` contains rows that must be rejected | **Reject and log** (DAT-03, RES-02) | [ ] |

**Derived:**
- Q-02, Q-03, Q-06: character n-gram TF-IDF handles dedup and landmark matching across Bangla / Banglish / English and transliteration variants on CPU, with no per-language tokenizer.
- Q-04: model observation time and flag-effective time as separate fields; an overlay must never write nulls or zeros over readings.
- Q-07: negative apparent loss + `billing_batch` → pattern "billing artifact", confidence down, never "suspected loss".
- Turn every quirk into an automated ingest test (DLV-11).

### The six rows in `invalid_ingest.csv` — each must be rejected and logged with its reason (`data`)

The PDF names only two causes (invalid timestamps, DMA IDs absent from the master list). The file has six rows, each breaking a different rule. One assertion per row makes a ready-made ingest test (DAT-03, RES-02, DLV-11).

| ID | Row | Rule it breaks |
|---|---|---|
| INV-01 | `DMA-GUL-014`, `metered_consumption_kl = -50.0` | Schema `minimum: 0` |
| INV-02 | `DMA-GUL-014`, `ts = not-a-timestamp` | `format: date-time` |
| INV-03 | `DMA-XXX-999` | DMA ID not in `dma_master.csv` (the ID matches the pattern, so a pattern check alone won't catch it) |
| INV-04 | `DMA-DHN-003`, `data_quality_flags = unknown_flag` | Flag not in the five-token enum (CNV-01) |
| INV-05 | `DMA-MDP-007`, `metered_consumption_kl = abc` | Not a number |
| INV-06 | empty `dma_id` | Required field missing |

Log the reason code and row number, never the full raw row (OPS-09).

## 11. Scenarios A–E (§9)

- [ ] **SCN-01** · MUST · Import or ingest the files under `Data_Pack/scenarios/` using a **CLI, an API, or a file watcher that you document**.
- [ ] **SCN-02** · MUST · Prepare **B and C**; the judge picks one for the live demo. Be ready to replay **B and C together on the same baseline** (EVT-06).
- [ ] **SCN-03** · SHOULD · Where you can, show **≥2 end-to-end flows**: detect → explain → prioritize → assign → monitor → recover (AMB-09).

| ID | Folder | File(s) | Condition | Expected behavior |
|---|---|---|---|---|
| A | `scenarios/scenario_a_billing_spike/` | `dma_metrics_overlay.csv` | Billing-cycle consumption spike | Distinguish artifact vs physical loss; adjust confidence |
| **B** | `scenarios/scenario_b_report_flood/` | `citizen_reports_burst.csv`, `dma_metrics_overlay.csv` (flat metrics) | Many duplicate reports, stable DMA metrics | Report-driven suspicion; **verification-first**; dedup |
| **C** | `scenarios/scenario_c_stale_pressure/` | `pressure_feed_status.json` only — the flag overlay is inside it (AMB-02) | Stale / delayed pressure ingest | Degraded mode; timestamps; no false high certainty |
| D | `scenarios/scenario_d_combined_stress/` | `dma_metrics_overlay.csv` | Heat demand + real leak in one DMA | Multi-cause narrative |
| E | `scenarios/scenario_e_case_closure/` | `work_order_update.json`, `dma_metrics_normalize.csv` | Work order closed; metrics normalize | Case closed in audit; rank refresh |

B and C are demo-picked and rubric-scored (MUST). A, D and E have defined expected behavior but are not separately scored (AMB-04).

### Scenario A — billing spike

- [ ] **SCN-A1** · Ingest `dma_metrics_overlay.csv`.
- [ ] **SCN-A2** · Distinguish billing artifact from physical loss (signature: Q-07).
- [ ] **SCN-A3** · Adjust confidence accordingly.

**Checked against the Data_Pack (`data`):** the Scenario A file targets **`DMA-JTR-002` on 2025-12-02** (metered 612.0 > inflow 462.0, so apparent loss is −150), not the README's example (`DMA-DHN-003` on 2025-11-30, which is already in `samples/`). Your code must detect the artifact from the signature (Q-07), not from a hard-coded DMA. `DMA-JTR-002` has only one starter day, so its baseline comes almost entirely from generated history (DAT-06). It also has an open `suspected_leak` work order (`WO-9155`) and a hospital (`SITE-005`). Lower confidence in the metered signal only. The open work order and hospital impact must still count toward rank.

### Scenario B — report flood (rehearse)

- [ ] **SCN-B1** · Ingest `citizen_reports_burst.csv` and the flat-metrics `dma_metrics_overlay.csv`.
- [ ] **SCN-B2** · **Dedup** the burst — explicit `duplicate_of` plus text/time similarity (Q-02).
- [ ] **SCN-B3** · Suspicion is **report-driven**; next step is **verification-first**.
- [ ] **SCN-B4** · Report spike vs stable metrics is a conflict: fusion lowers hydraulic confidence and emits reduced `confidence` / `review_required` (AI-05, AI-06).
- [ ] **SCN-B5** · No over-certainty from the flood; a viral post is not mistaken for the truth. (§1, §14)

**Checked against the Data_Pack (`data`):** the burst is 10 reports in 18 minutes, all about `DMA-DHN-003`. Eight come from `social`. Only 4 carry `duplicate_of` (all → `RPT-B-0001`). `RPT-B-0003` is an English duplicate of a Bangla post, so dedup must work across languages. 3 reports have no `dma_id_hint` and map through the gazetteer alias `Dhanmondi`. `RPT-B-0006` reads "জলাবদ্ধতা না পানি নেই" (waterlogging? no, no water). Don't let the keyword "waterlogging" classify it as a flooding report. The overlay at 18:00Z is flat (night flow 12.4, same as baseline), which is the conflict that should trigger verification-first.

### Scenario C — stale pressure (rehearse)

- [ ] **SCN-C1** · From `pressure_feed_status.json`, apply each sensor's supplied status (JSON field `feed_status`) and `last_live_at` **per DMA**.
- [ ] **SCN-C2** · Expected states: `DMA-GUL-014` **stale** · `DMA-MDP-007` **offline** · `DMA-DHN-003` **live**.
- [ ] **SCN-C3** · Apply the `dma_metric_overlay` flags while **retaining the last known readings and their original observation timestamps**.
- [ ] **SCN-C4** · The **overlay timestamp** records **when the flags apply** — keep it distinct from observation time.
- [ ] **SCN-C5** · **Lower confidence for the affected DMAs** — per DMA, not globally (§16 "per-DMA degraded mode").
- [ ] **SCN-C6** · UI shows degraded mode and timestamps, with **no false high certainty** (NO-04, CAP-17).

### Scenario D — combined stress

- [ ] **SCN-D1** · Ingest `dma_metrics_overlay.csv`.
- [ ] **SCN-D2** · Produce a **multi-cause narrative** (heat demand + real leak in the same DMA).

### Scenario E — case closure

- [ ] **SCN-E1** · Merge `work_order_update.json` into the existing work order **by `wo_id`**.
- [ ] **SCN-E2** · **Preserve its owner**.
- [ ] **SCN-E3** · Record the **status change, closure time, resolution code, and notes** in the audit history.
- [ ] **SCN-E4** · Ingest `dma_metrics_normalize.csv` as a **new observation**.
- [ ] **SCN-E5** · **Refresh the ranking**; the case shows as closed in the audit.

**Checked against the Data_Pack (`data`):** the update closes `WO-8831` (`DMA-GUL-014`, owner `crew_lead_night`, opened 2025-11-18, so 13 days open on 2025-12-01, matching the §8 card). `work_orders.csv` has no `closed_at`, `resolution_code` or `notes` columns even though the schema defines them, so ingest must default them to null and the merge must fill them. Keep `assignee_role` as it was; the update file omits it on purpose (`schema` work_order_update).

## 12. Resilience (§10)

Decide how the platform behaves when things fail and **demo at least one** case. Clear, demonstrable behavior matters more than exotic infrastructure.

- [ ] **RES-01** · Model service unavailable → **fallback ranker + manual review flag**. *Rubric-scored.*
- [ ] **RES-02** · Invalid ingest → **reject + log**. *Rubric-scored (Data ingest).*
- [ ] **RES-03** · Low confidence → **human review; no auto-dispatch**. *Rubric-scored.*
- [ ] **RES-04** · DB/cache issue → retry, cached snapshot, or degraded read-only UI.
- [ ] **RES-05** · One role down → fuse remaining roles; **surface the gap**.
- [ ] **RES-06** · Stale data → **per-DMA degraded mode**. *Rubric-scored (§16); exercised by SCN-C1 – SCN-C6.*
- [ ] **RES-07** · MUST · At least one of RES-01 – RES-05 demonstrated live, with evidence available. (§10, §13, §14)

## 13. Deployment, observability, load test, hygiene (§11)

- [ ] **OPS-01** · MUST · **Reproducible launch** with one documented command or a short documented sequence: `docker compose up`, Kubernetes (manifests, Helm chart or Kustomize, e.g. on kind, minikube or k3s), or an equivalent.
- [ ] **OPS-02** · MUST · Document **prerequisites**, **how to load the Data_Pack**, and **how to confirm health**.
- [ ] **OPS-03** · MUST · Deploy steps work on a **clean machine**. (§14)
- [ ] **OPS-04** · MUST · **Health** and **logs or metrics** for the API, ingest, and intelligence workers.
- [ ] **OPS-05** · MUST · **Fusion and case events logged**.
- [ ] **OPS-06** · MUST · Load-test **one meaningful path** (prioritization API, ingest, or dashboard backend); report **latency and errors at modest concurrency**; submit method and results. (§11, §13)
- [ ] **OPS-07** · MUST · **No hard-coded secrets** (NO-10).
- [ ] **OPS-08** · MUST · **Validate input**.
- [ ] **OPS-09** · MUST · **Redact PII in logs**.
- [ ] **OPS-10** · SHOULD · CI/CD and Prometheus/Grafana-style tooling. Plain logs meet the minimum.

**Derived:**
- Load-test the prioritization (ranked-queue) API: it exercises fusion output and is the path the coordinator actually hits. Report p50/p95/p99 and error rate at stepped concurrency (e.g. 10/25/50 virtual users).
- Free-text citizen reports are the PII vector. Redact in the logging layer (one filter), not at call sites.
- Expose `model_version` / `policy_version` on the API (DLV-12) and stamp it on every fusion log event.

## 14. Guardrails and wording (§15, §14) — MUST

- [ ] **GRD-01** · Use synthetic or anonymized identities only in demos (NO-07).
- [ ] **GRD-02** · Wording: **"suspected loss"**, **"needs verification"**, **"unusual pattern"**.
- [ ] **GRD-03** · **No punitive automation** (NO-06).
- [ ] **GRD-04** · LLM text must **cite evidence fields** or be **labelled generic guidance** (NO-09).
- [ ] **GRD-05** · Document **false positives** (e.g. billing spike, demand surge) and **limitations** honestly.
- [ ] **GRD-06** · Safe language; **no theft-proof claims** (§14, NO-01).

**Derived:** add a string-lint test over UI copy, alert templates and LLM output that fails on "theft", "illegal", "fraud", "confirmed leak", "certain". Cheap insurance for GRD-02 and GRD-06. Scope it to text the system generates. It must not reject the enum value `illegal_connection_review` (relabel it for display, NO-15) or crew-entered notes: Scenario E's note says "Acoustic survey confirmed joint leak", which is a human field finding, quoted as such.

## 15. Required deliverables (§13)

Submit all deliverables, including load-test results, for review. Judges can review the load-test report and other required artifacts separately. Weights: Score map.

- [ ] **DLV-01** · MUST · Working end-to-end application
- [ ] **DLV-02** · MUST · Setup and deployment instructions (dependencies, how to run)
- [ ] **DLV-03** · MUST · Architecture diagram: **ingest → roles → fusion → app → monitoring**
- [ ] **DLV-04** · MUST · Evidence for **≥3 intelligence roles** and validation approach
- [ ] **DLV-05** · MUST · Operator UI: queue and/or map, cases, explanations
- [ ] **DLV-06** · MUST · **Data note** and **responsible-design note** (human review boundaries)
- [ ] **DLV-07** · MUST · Observability evidence (metrics/logs/dashboards)
- [ ] **DLV-08** · MUST · Resilience demonstration
- [ ] **DLV-09** · MUST · Load-test method and results
- [ ] **DLV-10** · MUST · Live demonstration ready
- [ ] **DLV-11** · SHOULD · Automated ingest tests
- [ ] **DLV-12** · SHOULD · Model/policy version in API
- [ ] **DLV-13** · SHOULD · Case audit export
- [ ] **DLV-14** · MUST · Documentation shows understanding of operational challenges and covers architecture and data flow, key assumptions, limitations, and setup instructions. (§16)

## 16. Pre-demo checklist (§14, in PDF order)

- [ ] **PDC-01** · ≥2 ingest source types operational → FN-01, DAT-01
- [ ] **PDC-02** · ≥3 intelligence roles named and demonstrated → AI-01, AI-02
- [ ] **PDC-03** · Fusion policy shown on conflicting or multi-role signals → AI-04, AI-05, AI-07
- [ ] **PDC-04** · Ranked queue with visible factors → FN-03
- [ ] **PDC-05** · ≥2 risk pattern types with evidence → FN-02
- [ ] **PDC-06** · Case: owner, status, at least one transition (assign/ack/close/escalate) → CASE-01, CASE-03, USR-03
- [ ] **PDC-07** · Stale or missing data handled safely (rehearse **C**) → SCN-C1 – SCN-C6, RES-06
- [ ] **PDC-08** · Report flood without over-certainty (rehearse **B**) → SCN-B1 – SCN-B5
- [ ] **PDC-09** · Deploy steps work on a clean machine → OPS-01 – OPS-03
- [ ] **PDC-10** · Architecture diagram and load-test results showing latency and errors → DLV-03, OPS-06
- [ ] **PDC-11** · Operator-facing application (not notebook-only demo) → FN-06, NO-12
- [ ] **PDC-12** · Safe language; no theft-proof claims → GRD-02, GRD-06
- [ ] **PDC-13** · Resilience and load-test evidence available for live demonstration → RES-07, DLV-08, DLV-09

## 17. Ambiguities and interpretations (Derived)

| ID | What the PDF leaves open | Interpretation to take |
|---|---|---|
| AMB-01 | Five roles are listed, ≥3 are required, and the rubric requires roles that **all affect rank** | Explanation doesn't count. Ship 4 rank-affecting roles (Temporal, Hydraulic, Citizen, Impact) so "one role down" still leaves ≥3 |
| AMB-02 | Scenario C lists only `pressure_feed_status.json`, yet its note says to apply "`dma_metric_overlay` flags", and Q-04 says C's overlays carry flags without values | **Resolved against the Data_Pack:** there is **no separate overlay CSV**. `pressure_feed_status.json` holds a `sensors` list (`sensor_id`, `dma_id`, `feed_status`, `last_live_at`) and a `dma_metric_overlay` list of flags-only rows (`dma_id`, `ts`, `data_quality_flags` as a JSON **array**, e.g. `["stale", "estimated"]`). It also sets `global_ingest_status: "degraded"`, but degradation stays **per DMA** — `DMA-DHN-003` is live and must keep normal confidence |
| AMB-03 | "`confidence` value **or** `review_required`" | Emit both: numeric `confidence` plus boolean `review_required` (set by low confidence, stale/offline feed, or role conflict) |
| AMB-04 | A, D, E have expected behavior, but only B and C are demo-picked and rubric-scored | Order: B, C → E → A → D. E is mostly case workflow you need anyway; A rides on Q-07 |
| AMB-05 | §1 ranks by **SLA**, but the PDF's Data_Pack inventory names no SLA source | **Resolved against the Data_Pack:** `work_orders.csv` has `sla_hours_remaining` (number) and `priority_hint` (`low` / `medium` / `high`). Use both as visible ranking factors. Both are optional in the schema, so a work order without them, and a DMA with no open work order, need a documented default in the data note |
| AMB-06 | §10 asks to demo **one** failure case; §16 scores fallback ranker, per-DMA degraded mode and no-auto-dispatch | Implement RES-01, RES-02, RES-03, RES-06; demo RES-01 by stopping the model service live |
| AMB-07 | Rank freezing appears only in the §8 example ("rank frozen 14:32"); no rule defines it | Per DMA: when a feed driving its score goes stale/offline, hold that DMA's score at its last fully-live computation, lower confidence, display "rank frozen <time>". Other DMAs keep re-ranking |
| AMB-08 | "Ingest ≥2 source types" vs the responsibility to load all eight baseline files | ≥2 is the rubric floor; load all eight (DAT-01) |
| AMB-09 | "Recover" in the end-to-end flow is undefined | Cover both meanings: one flow ends with scenario E (WO closed, metrics normalize, rank refresh); one ends with a stale feed returning live and confidence restoring (document the generated "feed restored" status) |

## 18. Derived: critical path for the 7 hours

1. **First 30 min — read the real Data_Pack.** AMB-02 and AMB-05 are already resolved (§17); read the README facts (RDM-01 – RDM-12), confirm schema-required fields, and freeze the fusion output record (AI derived notes) so the team can build in parallel.
2. **Ingest spine:** validation + reject log (Q-01 – Q-08, DAT-03), history generator with a generated-row flag (DAT-06, DAT-07), `docker compose up` skeleton with health endpoints from the start (OPS-01, OPS-04).
3. **Roles → fusion:** Temporal (per-DMA night-flow baseline + CUSUM), Hydraulic (pressure vs demand, WO age, feed freshness), Citizen (char n-gram TF-IDF dedup + gazetteer mapping), Impact (critical-site distance, NRW band, SLA, crew limits). Fusion policy with conflict rules, `confidence`, `review_required`, plus a rules-only fallback ranker (RES-01).
4. **Operator UI:** ranked queue with factors, §8-style evidence card, case workflow with audit, per-DMA freshness badges.
5. **Scenario replay CLI:** rehearse B, C, and B+C on one baseline; then E, A, D.
6. **Evidence pack:** load test on the prioritization API, stop-the-model resilience demo, architecture diagram, data note, responsible-design note.
7. **Last 15 min:** clean-machine deploy run, then PDC-01 – PDC-13.

## 19. Final challenge statement (§17) and glossary

> Build a **Water Loss & Leak Prioritization Command Platform** that observes imperfect utility signals, fuses multiple forms of intelligence, ranks investigation work under operational constraints, supports human case ownership, and remains **deployed, observable, and honest about uncertainty** when data or models fail.
>
> **Help a coordinator choose the next crew safely, with evidence, while the system is still running.**

| Term | Meaning |
|---|---|
| NRW | Non-revenue water — loss not billed (leaks, overflows, metering error, etc.) |
| DMA | District metering area — zone balancing inflow vs consumption |
| Night flow | Overnight minimum flow; often used as a physical loss indicator |
| Apparent loss | `inflow_kl - metered_consumption_kl` (Data_Pack `README.md`, §12) |
