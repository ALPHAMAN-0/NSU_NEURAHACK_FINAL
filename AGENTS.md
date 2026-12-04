# AGENTS.md — NSUCEC NeuraHack 2026 Final Competition (`Team RED_APPLE`)

This file orients any AI coding assistant / agent working in `C:\Users\Asus\Desktop\Neurahack NSU HACKATHON\finals\` for the **NeuraHack 2026 Final Round (4 December 2026, `09:30–16:30` BST)**.

---

## 1. Mission, Deliverable Pivot & Team Context
* **Event:** NSUCEC NeuraHack 2026 — **Final Round (7-hour in-person AI Hackathon, NSU Campus)** on **4 December 2026** (`09:30–16:30` BST, zero post-close grace · `17:00` Top 10 · `17:30–19:30` Presentations · `20:00+` Top 5 & Awards).
* **Actual Finals Challenge (Locked at Intake):** **Water Loss & Leak Prioritization Command Platform** — **CPU-only deployed software system** (NOT a Kaggle prediction `.csv` or GPU notebook competition).
* **Authoritative State & Spec Docs:**
  * [docs/AUDIT_AND_STATE.md](docs/AUDIT_AND_STATE.md) — Live readiness audit, `Data_Pack` trap register, module checklist, and gate status.
  * [docs/problem_statement.md](docs/problem_statement.md) — Verbatim Problem Statement & 100-pt Evaluation Rubric (`25` Intelligence/Fusion, `20` App/Case Workflow, `15` Ingest/Scenarios, `15` Resilience/Safe Behavior, `15` Deploy/Observability/Load Test, `10` Docs).
  * [HackathonInfo/Qwen4MAX_Verdicts/finals_pivot_assessment.md](HackathonInfo/Qwen4MAX_Verdicts/finals_pivot_assessment.md) — Pivot analysis & architecture blueprint.
* **Team:** `RED_APPLE` on private repo `https://github.com/ALPHAMAN-0/NSU_NURO_Final` (branch `one`).

---

## 2. Active Workspace Architecture (`finals/`)
* `app/` — FastAPI + SQLite WAL application:
  * `app/safe_language.py` — Banned-phrase & hedge linter (`assert_safe_text`, `sanitize_work_order_type_label`).
  * *(Planned)* `app/db.py`, `app/ingest.py`, `app/extend_history.py`, `app/fusion.py`, `app/cases.py`, `app/resilience.py`, `app/api.py`, `app/ui/`.
* `roles/` — `>=3` distinct CPU-friendly intelligence roles (`temporal.py`, `hydraulic.py`, `reports.py`, `impact.py`).
* `data/Data_Pack/` — Unpacked official schemas, samples, `invalid_ingest.csv`, `holdout_injection.csv`, and scenarios A–E.
* `src/` & `scripts/` — Reusable Wave-2 utilities:
  * **Active / Reused:** `src/guard.py` (MinHash `near_dup_mask`, `groupify`, `FitGuard`), `src/text_views.py` (`light_canon`, `noise_score`, `_script_bucket`), `src/manifest.py`, `scripts/schema_validate.py` (`scan_secrets`), `scripts/governor.py` (`APP_GATES`), `scripts/tabular_baseline.py`, `scripts/metrics_zoo.py`, `scripts/make_plots.py`.
  * **Optional Only:** `scripts/nim_client.py`, `src/genclient.py` (non-blocking cached explanation polish only; never depend on network during live demo).
  * **Retired for Finals (Keep Only So `test_finals_toolkit.py` Passes):** `scripts/build_notebook.py`, `schema_validate.validate_submission`, `src/longctx.py`, `src/losses.py`, `scripts/data_factory_template.py`.
* `tests/`
  * `tests/test_scenarios.py` — Acceptance suite for Scenarios A–E, `invalid_ingest`, `ground_truth_tag` leak guard, and safe wording.
  * `tests/test_finals_toolkit.py` — Toolkit regression suite.

---

## 3. Verified Local Environment & Runtime
* **OS / Shell:** Windows PowerShell 5.1 (chain commands with `;`, never `&&`).
* **Primary Python:** `C:\Python314\python.exe` (Python 3.14) — has `fastapi==0.136.1`, `uvicorn==0.46.0`, `jinja2==3.1.6`, `pydantic==2.13.4`, `jsonschema==4.26.0`, `httpx==0.28.1`, `scikit-learn==1.8.0`, `numpy==2.4.4`, `python-dotenv==1.2.2`, `filelock==3.29.0`, `sqlite3` (all verified).
* **Python 3.12:** Installed at `C:\Users\Asus\AppData\Local\Programs\Python\Python312\python.exe` (missing web deps locally; used as target base image in `Dockerfile` / `requirements.txt`).
* **Docker:** **Not installed** on this laptop. Provide `Dockerfile` + `compose.yaml` + `Makefile` (verify on a Docker-capable machine if available) **and** a documented `python -m app` clean launch sequence (`PS §11` allows *"or an equivalent"*).
* **Secrets:** `NVIDIA_API_KEY` & `NVIDIA_API_KEY_2` live strictly in `finals/.env` (git-ignored; **never read, print, log, or hardcode `.env` keys**).

---

## 4. Non-Negotiable Finals Rules & Guardrails
1. **Live Judge Replay Readiness (Scenarios B & C):** Both **Scenario B** (duplicate report flood + flat SCADA → dedup, verification-first, lower hydraulic confidence, `review_required=True`) and **Scenario C** (stale/offline pressure feeds → retain last known readings + original observation timestamps, lower confidence per affected DMA, no high certainty) must work cleanly with a fast **reset-to-baseline** command/button.
2. **Strict `ground_truth_tag` Isolation:** Never feed `ground_truth_tag` or `holdout_injection.csv` into production feature matrices or ranking logic (offline validation only).
3. **Extended History Labeling:** Starter `dma_metrics.csv` (`1–4` days) must be extended (e.g., 28-day baseline per DMA) with starter rows unchanged and generated rows explicitly tagged and documented in `docs/data_note.md`.
4. **Safe Language & No Punitive Automation:** Enforce `app/safe_language.py` across all alerts, UI, and explanations (`suspected`, `needs verification`, `unusual pattern`). Never assert theft/fraud verdicts (`illegal_connection_review` is a review category only), auto-dispatch crews, adjust billing, or control physical valves.
5. **Ambiguity & Ingest Safety:** Reject and log all invalid rows (`invalid_ingest.csv` 6 error modes) without failing the batch; never guess ambiguous landmarks like `"Mirpur"` alone between `DMA-MDP-007` and `DMA-MDP-019` — flag for review.
6. **Software Clock Gates (`scripts/governor.py` `APP_GATES`):**
   * `10:45` `contract_freeze` → `12:30` `thin_slice` (if missed, simplify immediately: cut map polygons, learned ranker, NIM explanations) → `14:15` `scenarios_green` → `15:00` `code_freeze` → `15:30` `clean_deploy` + 90s B/C backup capture → `16:10` `upload_start` → `16:30` `submit`.
7. **Mandatory `TRACKING.md` Non-Skippable Checklist Gate:**
   * Always treat [TRACKING.md](TRACKING.md) (especially **§2 Critical Traps** and **§5 Non-Skippable PDF Compliance Matrix** covering PS §§13–16) as a hard gate. Never mark a phase or deliverable complete without verifying every applicable checkbox in `TRACKING.md`, updating its status immediately after any code/doc/test change, and ensuring zero unchecked PS §13/§14 items remain before `16:10` packaging.
