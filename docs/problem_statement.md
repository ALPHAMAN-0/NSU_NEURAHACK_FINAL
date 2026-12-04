# NSUCEC NeuraHack 2026 Final: Problem Statement

**Water Loss & Leak Prioritization Command Platform**  
*Build. Fuse. Prioritize. Deploy. Observe.*

* **Final duration:** 7 hours
* **Compute:** CPU only (GPU not required)
* **Dataset:** `Data_Pack/` (schemas, samples, scenario replays)
* **Simulator:** None. You integrate the provided data and may extend it (documented).

---

## The Challenge

Your job is to build and run an intelligent **decision-support platform** for the operations center of a city water utility (think WASA in Bangladesh, or any comparable utility). It should help control-room and field staff **understand non-revenue water (NRW) risk**, **spot loss patterns as they emerge**, **combine citizen reports with meter and hydraulic signals**, **decide what to investigate first when crews are limited**, and **keep working** when feeds arrive late, arrive incomplete, or contradict each other.

| Track | Focus |
|---|---|
| **Application** | Operator queue/map, case workflow, explanations |
| **AI / decision intelligence** | `>= 3` intelligence roles, fusion, ranking, uncertainty |
| **Deployment and testing** | Deploy, observe, degrade safely, load test |

### Challenge at a Glance
* **Core goal:** NRW / leak prioritization command platform with multi-signal intelligence
* **Must include:** Operator app, backend, `>= 3` roles, fusion, ranked queue, case workflow, deployment and testing evidence
* **Intelligence:** Multiple ML / statistical / NLP / optimization parts that **jointly** drive prioritization
* **Demo:** Show the queue, evidence, and case flow. **Prepare both B and C. The judge picks one to replay.**

---

## 1. Executive Summary
City utilities lose a large share of the water they produce **before it is ever billed**. The causes include leaks, failed joints, metering errors and DMA boundary problems. Crews are **limited**, and the control room has to work from **several imperfect signals that overlap**: night-flow drift, pressure events, work orders that have been open a long time, and citizen complaints that are often duplicated or vague.

Prioritizing wrongly wastes crew time and leaves people with low pressure for longer. And when SCADA ingest is delayed, automation that is **overconfident** will mislead the operators who rely on it.

Build a platform that:
* watches DMA-level indicators and open work;
* flags **more than one type** of risk pattern, with evidence and a statement of uncertainty;
* reads citizen reports without mistaking a viral post for the truth;
* **ranks** what to investigate (taking SLA, critical sites and crew limits into account);
* **fuses** signals that agree and signals that **conflict**, and says how confident it is;
* supports **cases that a human owns** (assign, acknowledge, escalate, close, audit);
* explains each recommendation with evidence the operator can inspect;
* stays observable even when ingest or a model fails;
* shows it can handle modest load on one documented API path.

## 2. Background
Picture a **busy evening** in a crowded ward. Complaints about low pressure keep climbing. In one DMA the night flow has been rising for a week. Somewhere else, a **billing batch** has thrown the readings off. Only **one** night crew is free. Social media feeds repeat the same rumors, and a few posts mention a landmark the control room recognizes.

The coordinator has to make several calls. Is this physical loss or a **data artifact**? What is the **impact** on nearby schools and clinics? What is the **safe next step** (verify, acoustic survey, or DMA review)? And does the UI **admit what it doesn't know** when pressure data stops updating?

## 3. Problem Statement
Deliver a prototype that helps utility staff **prioritize leak investigation and NRW response** using **several imperfect data streams**. The trade-offs it makes must be easy to understand, every alert needs evidence behind it, and every case needs an owner and a status.

**Must not:** prove illegal use; change billing or service automatically; control physical valves; show high confidence on stale or missing data.

## 4. Users (you may simplify roles in the UI)
| Role | Need |
|---|---|
| Control room coordinator | Ranked priorities, confidence, assign cases |
| Crew / leak detection lead | Why this site, where, update status |
| NRW analyst | Validate signals, document false positives |

Show **ownership** on at least one high-priority case: who it was sent to, who owns it, the next step, and its status.

## 5. Scope
* **In scope:** synthetic IDs; DMA geometry; time-series metrics; pressure; work orders; citizen reports; multi-model fusion; case audit; operator UI; deploy; health/metrics; load test; data methodology note.
* **Out of scope:** production SCADA/CIS; real customer PII; autonomous shutoffs or billing action; fraud/theft verdicts; organizer world simulator.

## 6. Functional Expectations
| Priority | Capability |
|---|---|
| Mandatory | Ingest `>= 2` source types (e.g. DMA metrics + reports or work orders) |
| Mandatory | `>= 2` risk pattern types with evidence (not only threshold coloring) |
| Mandatory | **Ranked queue** with explicit ranking factors |
| Mandatory | Lower confidence or safe fallback when data is missing, late, or conflicting |
| Mandatory | **Case workflow:** assign -> act -> resolve/escalate with visible status |
| Mandatory | **Operator-facing application** (working UI; not submission by notebook alone) |
| Mandatory | Meaningful **AI / ML / NLP / statistics / optimization** (not decorative) |
| Mandatory | Reproducible deploy, observability, **resilience demo**, **load-test** evidence |
| Recommended | Map or ward context; citizen report NLP (BN/EN); Bengali/Banglish alert sample |
| Optional | Rainfall context, crew scheduling sketch, asset graph |

## 7. Intelligence: at least three roles + fusion
Each role must be easy to identify in your architecture and in your demo, whether it is a module, a service or a pipeline stage. All of them feed a single **fusion + ranking** outcome.

| Role | Example techniques (CPU-friendly) |
|---|---|
| Temporal / NRW anomaly | Baseline, CUSUM, STL, isolation forest, night-flow regression |
| Hydraulic / stress | Pressure vs demand; work-order age; hybrid rules + learned weights |
| Citizen reports | Dedup, cluster, landmark->DMA; TF-IDF / small text models |
| Impact ranker | LightGBM/sklearn; multi-criteria score with constraints |
| Explanation (optional) | Template or RAG/LLM **bound to stored metrics** (do not invent readings) |

* **Fusion (mandatory):** a dedicated policy layer combines the outputs of the roles and deals with **conflict**. For example, if reports spike while SCADA stays flat, it should go verification-first and lower its hydraulic confidence. It then emits a **confidence** value or `review_required`.
* **Not sufficient:** a single global anomaly score; static dashboard colors that do not reflect real signals; a chatbot that has nothing to do with the queue.

## 8. Decision Support and Explainability
High-impact items must be open to inspection. Starter data has only a few days of history, so you must extend your baseline and document it in your data note:

```text
PRIORITY CASE: DMA-GUL-014 | Rank #2
Pattern: Night-flow uplift + report cluster
Evidence: +18% vs 28d baseline; 7 reports in 6h; WO-8831 open 13d
Impact: NRW band 42-55 kL/day; clinic within 400m
Next step: Acoustic crew - verify before excavation
Caveat: Pressure feed delayed 45 min (rank frozen 14:32)
```

Show where signals **disagree**, show the **alternatives** you considered, and make clear what **humans** still have to decide.

## 9. Scenarios
Import or ingest files under `Data_Pack/scenarios/` using a CLI, an API, or a file watcher that you document. **Prepare both B and C.** The judge picks one for the live demo. If scores are tied, judges may ask tied teams to replay B and C together on the same baseline.

| ID | Condition | Expected behavior | Files |
|---|---|---|---|
| **A** | Billing-cycle consumption spike | Distinguish artifact vs physical loss; adjust confidence | `scenario_a_billing_spike/dma_metrics_overlay.csv` |
| **B** | Many duplicate reports, stable DMA metrics | Report-driven suspicion; **verification-first**; dedup | `scenario_b_report_flood/{citizen_reports_burst.csv, dma_metrics_overlay.csv}` |
| **C** | Stale / delayed pressure ingest | Degraded mode; timestamps; no false high certainty | `scenario_c_stale_pressure/pressure_feed_status.json` |
| **D** | Heat demand + real leak in one DMA | Multi-cause narrative | `scenario_d_combined_stress/dma_metrics_overlay.csv` |
| **E** | Work order closed; metrics normalize | Case closed in audit; rank refresh | `scenario_e_case_closure/{work_order_update.json, dma_metrics_normalize.csv}` |

* **Scenario C (JSON):** apply each sensor's supplied `status` and `last_live_at` per DMA. `DMA-GUL-014` is `stale`, `DMA-MDP-007` is `offline`, and `DMA-DHN-003` is `live`. Apply `dma_metric_overlay` flags while retaining the last known readings and their original observation timestamps. The overlay timestamp records when the flags apply. Lower confidence for the affected DMAs.
* **Scenario E:** merge `work_order_update.json` into the existing work order by `wo_id`. Preserve its owner and record the status change, closure time, resolution code, and notes in the audit history. Ingest `dma_metrics_normalize.csv` as a new observation and refresh the ranking.

## 10. Application Resilience
Demo at least one of these cases:
* **Model service unavailable:** Fallback ranker + manual review flag
* **Invalid ingest:** Reject + log
* **Low confidence:** Human review; no auto-dispatch
* **DB/cache issue:** Retry, cached snapshot, or degraded read-only UI
* **One role down:** Fuse remaining roles; surface gap

## 11. Deployment and Testing
* **Deploy:** Reproducible launch with one documented command or short documented sequence: `docker compose up`, Kubernetes, or an equivalent. Document prerequisites, how to load `Data_Pack`, and how to confirm health.
* **Observe:** Health and logs or metrics (API, ingest, intelligence workers); fusion/case events logged.
* **Load:** Test one meaningful path (prioritization API, ingest, or dashboard backend); report latency/errors at modest concurrency.
* **Hygiene:** No hard-coded secrets; validate input; redact PII in logs.

## 12. Data Pack & Responsibilities
1. Load baseline files from `samples/` (`dma_master.csv`, `dma_metrics.csv`, `citizen_reports.csv`, `work_orders.csv`, `pressure_events.csv`, `critical_sites.csv`, `crews.csv`, `landmark_gazetteer.csv`, `dma_boundaries.geojson`). Run `invalid_ingest.csv` separately to test rejection and logging. Apply `holdout_injection.csv` as an optional documented offline self-test.
2. Implement ingest matching `schemas/`; document any extensions.
3. **Extend the metrics history** beyond the starter rows (e.g. a multi-week baseline per DMA). Keep original rows unchanged; mark generated rows as such.
4. Write a **data note** (required): how you augmented or generated data, your assumptions, and the limitations.
5. Public weather/OSM data with citation and small documented generators are allowed.

## 13–15. Deliverables, Pre-Demo Checklist & Guardrails
* Deliverables: Working end-to-end app, setup/deploy docs, architecture diagram, `>=3` intelligence roles + validation evidence, Operator UI, data note + responsible-design note, observability evidence, resilience demo, load-test results, live demo ready. (Recommended: automated ingest tests, model/policy version in API, case audit export.)
* Guardrails: Synthetic/anonymized IDs only; wording (`suspected loss`, `needs verification`, `unusual pattern`); no punitive automation; LLM text must cite evidence fields or be labeled generic guidance; document false positives honestly.

## 16. Evaluation Rubric (`100` pts)
| Dimension | What is judged | Weight |
|---|---|---:|
| **Intelligence and fusion** | `>=3` distinct roles that all affect rank; fusion policy handles conflict; `confidence` or `review_required` emitted | 25 |
| **Operator app and case workflow** | Ranked queue with visible factors; evidence & explanations; case `assign -> act -> resolve/escalate` with audit | 20 |
| **Data ingest and scenarios** | `>=2` source types; schema validation; invalid rows rejected and logged; scenarios B and C replay correctly; extended history labelled | 15 |
| **Resilience and safe behavior** | Per-DMA degraded mode on stale data; fallback ranker; human review and no auto-dispatch; safe wording | 15 |
| **Deployment, observability and load test** | Reproducible launch (compose or Kubernetes / equivalent); health, logs or metrics; latency and errors reported | 15 |
| **Documentation and problem understanding** | Operational challenges, architecture/data flow, assumptions, limitations, setup instructions | 10 |
