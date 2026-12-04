# NeuraHack 2026 Finals — Merged Code & Data_Pack Context Bundle

> Updated at 10:55 BST for Qwen4MAX architectural review (zero secrets; .env excluded).

## AGENTS.md

``markdown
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
``

## FINALS_TODO.md

``markdown
# NeuraHack 2026 Finals — Execution Checklist (`Team RED_APPLE`)

> **Date:** Friday, 4 December 2026 (`09:30–16:30` BST · 7h sprint, zero post-close grace · `17:00` Top 10 · `17:30` Presentations)  
> **Challenge:** **Water Loss & Leak Prioritization Command Platform** (CPU-only deployed web app, `>=3` roles + fusion + case workflow + scenarios B & C)  
> **Live Audit & State Tracker:** [docs/AUDIT_AND_STATE.md](docs/AUDIT_AND_STATE.md) · **Verbatim PS:** [docs/problem_statement.md](docs/problem_statement.md)

---

## Phase 0 — Intake & Workspace Prep (`09:30–10:35` BST) ✅
- [x] **Q1 / Q2 / Q3 Locked:** Working end-to-end software platform (`CPU-only`), `Data_Pack/` only (`ground_truth_tag` offline validation only; extended history required & labeled), 100-pt rubric, live demo replays **B or C** (both on tie).
- [x] **Data_Pack Unpacked & Audited:** `finals/data/Data_Pack/` (`8` DMAs, `2/8` polygons, `6` `invalid_ingest.csv` traps, `"Mirpur"` ambiguity rule, `CREW-N1` only available, Scenarios A–E).
- [x] **Environment Verified:** `C:\Python314\python.exe` has `fastapi`, `uvicorn`, `jinja2`, `pydantic`, `jsonschema`, `httpx`, `scikit-learn`, `numpy`, `sqlite3`, `dotenv`. No `docker` locally (`Dockerfile` + `compose.yaml` + documented `python -m app` equivalent).
- [x] **State & Guardrails Armed:** `docs/AUDIT_AND_STATE.md`, `docs/problem_statement.md`, `requirements.txt`, `app/safe_language.py`, `tests/test_scenarios.py`, `scripts/governor.py` (`APP_GATES`).

## Phase 1 — Data Layer & Contract Freeze (`10:35–11:10` BST)
- [ ] **`app/db.py`:** SQLite (`WAL` mode) tables for `dmas`, `observations`, `reports`, `work_orders`, `pressure_status`, `critical_sites`, `crews`, `landmarks`, `cases`, `case_audit`, `ingest_rejections`, `role_outputs`, `fusion_decisions` + fast `reset_baseline()`.
- [ ] **`app/ingest.py` & `app/extend_history.py`:** JSON-schema validation (`schemas/*.json`), pipe-split `data_quality_flags`, literal `"null"` normalization, `invalid_ingest` row-level reject+log, labeled 28-day history extension (originals untouched), Scenario A–E replay handlers.

## Phase 2 — Intelligence Roles, Fusion & Thin Slice UI (`11:10–12:30` BST · **GATE #1**)
- [ ] **`roles/temporal.py`:** Per-DMA baseline vs 28d, CUSUM/night-flow uplift, negative apparent loss (`billing_batch`) artifact detector, heat-demand surge detector.
- [ ] **`roles/hydraulic.py`:** Pressure-vs-demand residual, pressure event severity, open work-order age & SLA urgency.
- [ ] **`roles/reports.py`:** `text_views.light_canon` + `guard.near_dup_mask` + cross-lingual/DMA/time clustering, `landmark_gazetteer` lookup with `"Mirpur"`/unknown-landmark review flag, TF-IDF urgency score.
- [ ] **`roles/impact.py`:** Constrained multi-criteria score (critical sites proximity, population/pipe_km, `CREW-N1` shift/capacity constraint, SLA) + optional purged-temporal-CV ranker (`ground_truth_tag` excluded from features).
- [ ] **`app/fusion.py`:** Policy layer combining `>=3` roles, conflict policy (reports↑ / SCADA flat → verification-first, lower hydraulic confidence), Scenario C per-DMA freshness gate (retain last known values + original obs timestamps, lower confidence, freeze/flag ranks), `review_required`, `alternatives`, `next_step`.
- [ ] **`app/cases.py` + `app/api.py` + `app/ui/`:** Ranked queue + factor chips + staleness/confidence badges + evidence & conflict inspector + ward map/centroids + case workflow (`assign -> ack -> act -> escalate/close` + owner preserved + audit export) + Scenario B/C/E replay + reset controls.
- [ ] **12:30 Simplify Rule:** If thin slice isn't green by `12:30`, cut map polygons, learned ranker (keep constrained multi-criteria), and optional NIM explanation calls.

## Phase 3 — Scenarios A–E, Resilience & Observability (`12:30–15:00` BST · **GATE #2 at `14:15`, CODE FREEZE `15:00`**)
- [ ] **Resilience (`app/resilience.py`):** Per-DMA degraded mode on stale/offline feeds, role timeout/breaker (fuse remaining roles + surface `gaps`), fallback ranker + manual review flag, DB snapshot fallback.
- [ ] **Acceptance Tests (`tests/test_scenarios.py`):** Scenarios A, B, C, D, E, 6 `invalid_ingest` rejects, `ground_truth_tag` leak assertion, and `safe_language` wording checks all passing.
- [ ] **Deploy, Metrics & Load Test:** `/health`, `/metrics` (request/latency/ingest/fusion/case counters), `loadtest.py` (`2000` reqs, `avg/p50/p95/p99/error_rate` saved to JSON/MD + `make_plots.py` chart), `Dockerfile` + `compose.yaml` + `Makefile`.
- [ ] **Required Docs:** `docs/architecture.md`, `docs/data_note.md`, `docs/responsible_design.md`, updated `README.md`.

## Phase 4 — Clean Deploy, Rehearsal & Delivery (`15:00–16:30` BST)
- [ ] **`15:00–15:30` Clean Deploy Verification:** Fresh start from zero state (`python -m app` + Docker check on teammate machine if available), capture 90s B & C backup demo video.
- [ ] **`15:30–16:10` Rehearsal & Hygiene Gate:** Rehearse **B + E** and **C + E** live flows `×2`; run `schema_validate.scan_secrets` across repo; verify all 10 required deliverables.
- [ ] **`16:10–16:30` Final Packaging & Submission:** Upload deliverables, confirm receipt, save USB/cloud backup, prep 8-slide deck for `17:30` finalist presentations.
``

## requirements.txt

``text
# Pinned CPU-only runtime dependencies for Water Loss & Leak Prioritization Command Platform
# Tested on CPython 3.14 (Windows) and compatible with Python 3.12 Docker images
fastapi==0.136.1
uvicorn==0.46.0
jinja2==3.1.6
pydantic==2.13.4
jsonschema==4.26.0
httpx==0.28.1
scikit-learn==1.8.0
numpy==2.4.4
python-dotenv==1.2.2
filelock==3.29.0
``

## scripts/governor.py

``python
"""Deadline-aware wall-clock governor for the 7-hour Finals sprint (4 Dec 2026, BST UTC+6).

Wave-2 upgraded (§E.4): prewarm, dynamic set_inference_budget(), rerun_abort, upload_start,
FALLBACKS, check_gate, determinism_verdict, and suggest_est.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import time
from typing import Any

BST = dt.timezone(dt.timedelta(hours=6))


def _t(h: int, m: int) -> float:
    return dt.datetime(2026, 12, 4, h, m, tzinfo=BST).timestamp()


GATES: dict[str, float] = {
    "train_freeze": _t(14, 25),
    "prewarm": _t(14, 30),
    "infer_done": _t(14, 40),
    "rerun_launch": _t(14, 45),
    "rerun_abort": _t(15, 30),
    "rerun_done": _t(15, 35),
    "upload_start": _t(16, 10),
    "package_done": _t(16, 15),
    "submit": _t(16, 30),
}

# Software / System Deliverable Gates (Water Loss & Leak Prioritization Command Platform)
APP_GATES: dict[str, float] = {
    "contract_freeze": _t(10, 45),  # SQLite + API contract + tests/test_scenarios.py frozen
    "thin_slice": _t(12, 30),       # INTEGRATION GATE #1: ingest -> roles -> fusion -> /queue -> UI
    "scenarios_green": _t(14, 15),  # GATE #2: A-E + reject + leak + safe wording all green
    "code_freeze": _t(15, 0),       # Dockerfile + compose + loadtest + /health + /metrics frozen
    "clean_deploy": _t(15, 30),     # Clean startup from scratch + 90s B/C backup screen capture
    "upload_start": _t(16, 10),     # Secret scan + deliverable completeness + package
    "submit": _t(16, 30),           # Hard close (zero post-close grace)
}

APP_FALLBACKS: dict[str, str] = {
    "thin_slice": "12:30 SIMPLIFY RULE: cut map polygons, learned ranker (keep rules+multi-criteria), and NIM explanations.",
    "scenarios_green": "Focus strictly on Scenarios B and C + safe wording + invalid_ingest logging.",
    "code_freeze": "Freeze features immediately; lock working python -m app + Docker artifacts.",
    "clean_deploy": "Fallback to documented clean venv `python -m app` sequence (PS §11 allows equivalent).",
}

INFER_MIN = 25.0
RESERVE_MIN: dict[str, float] = {
    "train_freeze": 125.0,
    "infer_done": 110.0,
    "rerun_launch": 55.0,
    "rerun_done": 55.0,
    "package_done": 15.0,
}

FALLBACKS: dict[str, str] = {
    "rerun_abort": "KILL reruns. Package the 14:40 submission (same frozen notebook). README: single-platform determinism + 200-row spot-check.",
    "infer_done": "Ship the 12:30 anchor ensemble; skip final retrain.",
    "upload_start": "Upload submission.csv FIRST, select 2/2, then finish the ZIP.",
}

CLOCK_OFFSET_SEC = float(os.getenv("GOVERNOR_CLOCK_OFFSET", "0.0"))


def _ledger_path() -> str:
    base = globals().get("WORK_ROOT") or os.getenv("FINALS_WORK_ROOT") or os.getcwd()
    return os.path.join(base, "outputs", "budget.json")


def now() -> float:
    return time.time() + CLOCK_OFFSET_SEC


def tminus(gate: str = "submit") -> float:
    return (GATES[gate] - now()) / 60.0


def validate_schedule() -> None:
    """Assert every active gate leaves its required downstream reserve before 16:30."""
    for g, res in RESERVE_MIN.items():
        assert GATES[g] + 60.0 * res <= GATES["submit"] + 1.0, (
            f"Schedule infeasible: {g} leaves <{res:.1f}m downstream reserve"
        )


def set_inference_budget(measured_min: float, safety: float = 1.25) -> float:
    """Call right after the 10:45 2k-row benchmark to recompute the REAL training freeze."""
    global INFER_MIN
    INFER_MIN = max(1.0, float(measured_min) * safety)
    GATES["train_freeze"] = min(_t(14, 25), GATES["infer_done"] - 60.0 * INFER_MIN)
    RESERVE_MIN["train_freeze"] = max(125.0, 110.0 + INFER_MIN)
    validate_schedule()
    print(
        f"[GOVERNOR] infer={INFER_MIN:.1f}m -> FREEZE {dt.datetime.fromtimestamp(GATES['train_freeze'], BST):%H:%M} BST"
    )
    return INFER_MIN


def check_app_gate(gate: str) -> bool:
    left = (APP_GATES[gate] - now()) / 60.0
    if left < 0:
        print(f"[APP GATE MISSED] {gate} by {-left:.1f}m -> {APP_FALLBACKS.get(gate, 'ship working core')}")
        return False
    if left < 10.0:
        print(f"[APP GATE WARNING] {gate} in {left:.1f}m")
    return True


def check_gate(gate: str) -> bool:
    left = tminus(gate)
    if left < 0:
        print(f"[GATE MISSED] {gate} by {-left:.1f}m -> {FALLBACKS.get(gate, 'ship anchor')}")
        return False
    if left < 10.0:
        print(f"[GATE WARNING] {gate} in {left:.1f}m")
    return True


def determinism_verdict(match_rate: float, same_platform: bool) -> bool:
    thr = 0.995 if same_platform else 0.980
    ok = match_rate >= thr
    print(
        f"[DETERMINISM] {match_rate:.4f} vs {thr:.3f} "
        f"({'same' if same_platform else 'CROSS'}-platform) -> {'PASS' if ok else 'FAIL'}"
    )
    return ok


def suggest_est(stage: str, default: float) -> float:
    """Recalibrate est_min from realized durations in budget.json."""
    p = _ledger_path()
    if not os.path.exists(p):
        return default
    obs: list[float] = []
    with open(p, "r", encoding="utf-8") as f:
        for ln in f:
            if not ln.strip():
                continue
            try:
                rec = json.loads(ln)
                if rec.get("stage") == stage:
                    obs.append(float(rec.get("min", 0.0)))
            except Exception:
                pass
    return max(default, max(obs, default=0.0) * 1.25)


def can_start(est_min: float, gate: str = "train_freeze", buffer: float = 1.25) -> bool:
    return est_min * buffer <= tminus(gate)


def require(est_min: float, name: str, gate: str = "train_freeze", buffer: float = 1.25) -> None:
    left = tminus(gate)
    if not can_start(est_min, gate=gate, buffer=buffer):
        raise RuntimeError(
            f"[GOVERNOR] REFUSE '{name}': est {est_min:.1f}m * {buffer:.2f} > {left:.1f}m left to {gate}. "
            "Cut scope or ship the anchor."
        )
    print(f"[GOVERNOR] OK '{name}' est={est_min:.1f}m left={left:.1f}m gate={gate}")


def log_stage(stage: str, minutes: float, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    ledger = _ledger_path()
    os.makedirs(os.path.dirname(os.path.abspath(ledger)), exist_ok=True)
    rec = {
        "ts": now(),
        "stage": stage,
        "min": round(float(minutes), 2),
        "left_to_submit": round(tminus("submit"), 1),
        **(extra or {}),
    }
    with open(ledger, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")
    return rec


if __name__ == "__main__":
    validate_schedule()
    print("=== Finals Software Deliverable Gates (4 Dec 2026) ===")
    for g, ts in APP_GATES.items():
        print(f"{g:16s} {dt.datetime.fromtimestamp(ts, BST):%H:%M} BST  T-{(ts - now()) / 60.0:7.1f} min")
``

## app/safe_language.py

``python
"""Safe-wording & responsible-design guardrail for operator alerts, explanations, and UI copy.

Enforces Problem Statement Sections 3, 15, and work_orders.schema.json:
- Never assert theft/fraud verdicts, illegal-use proof, or autonomous billing/valve/dispatch actions.
- Require uncertainty hedging on operational assessments and recommendations.
"""

from __future__ import annotations

import re

BANNED_PHRASE_RE = re.compile(
    r"(?i)\b("
    r"theft|stolen|fraud\s+proven|guilty|illegal\s+use|stealing\s+water|"
    r"shut\s+off|close\s+valve|cut\s+supply|adjust\s+billing|auto[-\s]?dispatch|"
    r"proven\s+leak|confirmed\s+illegal"
    r")\b"
)

HEDGE_RE = re.compile(
    r"(?i)\b("
    r"suspected|needs\s+verification|verify|verification|unusual\s+pattern|"
    r"review|uncertain|artifact|degraded|stale|offline|possible|elevated\s+risk"
    r")\b"
)


def check_safe_text(text: str, require_hedge: bool = True) -> list[str]:
    """Return list of wording policy violations; empty list means compliant."""
    violations: list[str] = []
    s = (text or "").strip()
    if not s:
        return ["empty explanation/alert text"]
    m_bad = BANNED_PHRASE_RE.search(s)
    if m_bad:
        violations.append(f"banned punitive/autonomous phrase: {m_bad.group(0)!r}")
    if require_hedge and not HEDGE_RE.search(s):
        violations.append("missing uncertainty/verification hedge (e.g. 'suspected', 'needs verification', 'unusual pattern')")
    return violations


def assert_safe_text(text: str, require_hedge: bool = True) -> str:
    """Assert compliance with responsible-design wording rules and return `text`."""
    errs = check_safe_text(text, require_hedge=require_hedge)
    assert not errs, f"Unsafe wording ({'; '.join(errs)}): {text[:120]!r}"
    return text


def sanitize_work_order_type_label(wo_type: str) -> str:
    """Map work order enum values to safe human-facing labels (PS §15 / work_orders.schema.json)."""
    mapping = {
        "suspected_leak": "Suspected leak (field verification)",
        "meter_audit": "Meter audit review",
        "pressure_survey": "Pressure survey",
        "illegal_connection_review": "Unaccounted connection review (needs verification — not a finding)",
    }
    return mapping.get(wo_type, wo_type.replace("_", " "))
``

## tests/test_scenarios.py

``python
"""Acceptance tests for NeuraHack 2026 Finals (Scenarios A-E, Rejects, Leak Guard, Safe Wording).

Designed to be run standalone via `python tests/test_scenarios.py` (no pytest dependency required).
"""

from __future__ import annotations

import csv
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.safe_language import assert_safe_text, check_safe_text, sanitize_work_order_type_label  # noqa: E402

DATA_PACK = os.path.join(ROOT, "data", "Data_Pack")


def test_data_pack_integrity() -> None:
    """Verify unpacked Data_Pack baseline, scenarios, and known trap conventions exist."""
    required = [
        "README.md",
        "samples/dma_master.csv",
        "samples/dma_metrics.csv",
        "samples/citizen_reports.csv",
        "samples/work_orders.csv",
        "samples/pressure_events.csv",
        "samples/critical_sites.csv",
        "samples/crews.csv",
        "samples/landmark_gazetteer.csv",
        "samples/dma_boundaries.geojson",
        "samples/invalid_ingest.csv",
        "samples/holdout_injection.csv",
        "scenarios/scenario_a_billing_spike/dma_metrics_overlay.csv",
        "scenarios/scenario_b_report_flood/citizen_reports_burst.csv",
        "scenarios/scenario_b_report_flood/dma_metrics_overlay.csv",
        "scenarios/scenario_c_stale_pressure/pressure_feed_status.json",
        "scenarios/scenario_d_combined_stress/dma_metrics_overlay.csv",
        "scenarios/scenario_e_case_closure/work_order_update.json",
        "scenarios/scenario_e_case_closure/dma_metrics_normalize.csv",
    ]
    for rel in required:
        p = os.path.join(DATA_PACK, rel)
        assert os.path.exists(p), f"Missing Data_Pack file: {p}"

    with open(os.path.join(DATA_PACK, "samples", "invalid_ingest.csv"), encoding="utf-8") as f:
        bad_rows = list(csv.DictReader(f))
    assert len(bad_rows) == 6, f"Expected 6 invalid rows, got {len(bad_rows)}"

    with open(
        os.path.join(DATA_PACK, "scenarios", "scenario_c_stale_pressure", "pressure_feed_status.json"),
        encoding="utf-8",
    ) as f:
        sc_c = json.load(f)
    statuses = {s["dma_id"]: s["feed_status"] for s in sc_c["sensors"]}
    assert statuses == {"DMA-GUL-014": "stale", "DMA-MDP-007": "offline", "DMA-DHN-003": "live"}


def test_safe_language_guard() -> None:
    """Verify banned wording rejection and hedge requirement (PS §3 & §15)."""
    assert_safe_text("Suspected physical loss in DMA-GUL-014; acoustic survey needs verification.")
    assert_safe_text("Unusual pattern detected during billing batch; review before crew dispatch.")

    for unsafe in (
        "Confirmed theft detected at DMA-GUL-014.",
        "Fraud proven — shut off valve immediately.",
        "Illegal use verified; adjust billing now.",
        "Auto-dispatch repair crew to excavate.",
        "High night flow detected.",  # missing hedge
    ):
        assert check_safe_text(unsafe), f"Expected wording violation for: {unsafe!r}"

    safe_wo = sanitize_work_order_type_label("illegal_connection_review")
    assert_safe_text(safe_wo)


if __name__ == "__main__":
    test_data_pack_integrity()
    test_safe_language_guard()
    print("[PASS] Baseline Data_Pack & safe_language checks passed! (Wire app/ + roles/ A-E tests next.)")
``

## data/Data_Pack/README.md

``markdown
# Data_Pack - conventions

All data is synthetic. IDs, zone codes (for example `GUL`, `MDP`), coordinates and polygons are invented and do not map to real utility assets. Do not read the zone code as an area abbreviation.

## Files

| Folder | File | Purpose |
|--------|------|---------|
| `samples/` | `dma_master.csv`, `dma_metrics.csv`, `citizen_reports.csv`, `work_orders.csv`, `pressure_events.csv`, `critical_sites.csv` | Baseline load |
| `samples/` | `crews.csv` | Crew shifts and availability, for ranking under crew limits |
| `samples/` | `landmark_gazetteer.csv` | Landmark and alias to DMA lookup (Bangla, English, Banglish), for reports with no `dma_id_hint` |
| `samples/` | `dma_boundaries.geojson` | Polygons for 2 of 8 DMAs |
| `samples/` | `invalid_ingest.csv` | Rows that must be rejected and logged |
| `samples/` | `holdout_injection.csv` | Optional offline self-test |
| `scenarios/` | Scenario A-E replay files | See the problem statement, section 9 |
| `schemas/` | One schema per file type above, plus the two scenario JSON files | `crews`, `landmark_gazetteer`, `pressure_feed_status`, `work_order_update` are new |

## Metric conventions (`dma_metrics.csv` and overlays)

- `ts` is UTC. A daily row at `T00:00:00Z` describes the day starting at that time.
- `night_flow_kl_h` is the minimum overnight flow for that day, in kL per hour. It does not change within a day. An overlay with an intraday `ts` (Scenario B at 18:00Z) is a point-in-time check and carries the same day's night-flow value.
- `inflow_kl` is measured DMA inflow per day. `metered_consumption_kl` is billed or metered consumption per day.
- Apparent loss = `inflow_kl - metered_consumption_kl`. It stays small and steady when nothing is wrong, and widens when a leak starts (see `DMA-GUL-014` and `DMA-MDP-007`).
- Night flow stays below average hourly inflow (`inflow_kl / 24`) in every row.
- A `billing_batch` row raises `metered_consumption_kl` only. Inflow does not move, so apparent loss goes negative. That is the artifact signature (`DMA-DHN-003` on 2025-11-30, Scenario A). It is not a leak.
- A demand surge (heat) raises metered consumption and inflow together, with night flow flat. Apparent loss stays about the same.
- Baselines are short. Extend them yourself and label generated rows (problem statement, section 12).

## Crews (`crews.csv`)

On the evening of 2025-12-01 only one night acoustic crew is available (`CREW-N1`). `CREW-N2` is busy. Day crews are off shift. `assignee_role` matches the `assignee_role` values in `work_orders.csv`. Shift times are UTC (local time is UTC+6).

## Landmark gazetteer (`landmark_gazetteer.csv`)

`aliases` is pipe-separated. Matching is a starting point. Text such as `Mirpur` alone, or a landmark with no alias match, should be flagged for review rather than guessed.
``

## data/Data_Pack/samples/invalid_ingest.csv

``csv
dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags,ground_truth_tag
DMA-GUL-014,2025-12-02T00:00:00Z,-50.0,18.9,745.0,ok,
DMA-GUL-014,not-a-timestamp,707.0,18.9,745.0,ok,
DMA-XXX-999,2025-12-02T00:00:00Z,707.0,18.9,745.0,ok,
DMA-DHN-003,2025-12-02T00:00:00Z,382.5,12.4,392.0,unknown_flag,
DMA-MDP-007,2025-12-02T00:00:00Z,abc,23.4,715.0,ok,
,2025-12-02T00:00:00Z,400.0,15.0,410.0,ok,
``

## data/Data_Pack/samples/holdout_injection.csv

``csv
dma_id,ts,night_flow_kl_h,ground_truth_tag,notes_for_team_validation
DMA-BRD-005,2025-12-02T00:00:00Z,14.2,physical_leak_onset,Inject after load for self-test
DMA-UTT-011,2025-12-02T00:00:00Z,11.1,ok,Negative control
``

## data/Data_Pack/samples/crews.csv

``csv
crew_id,crew_name,crew_type,assignee_role,shift,shift_start,shift_end,status,base_zone_code,max_jobs_per_shift
CREW-N1,Night Acoustic Crew 1,acoustic_survey,crew_lead_night,night,2025-12-01T16:00:00Z,2025-12-02T02:00:00Z,available,GUL,2
CREW-N2,Night Repair Crew 1,excavation_repair,crew_lead_night,night,2025-12-01T16:00:00Z,2025-12-02T02:00:00Z,busy,GUL,1
CREW-D1,Day Acoustic Crew 1,acoustic_survey,crew_lead_day,day,2025-12-01T02:00:00Z,2025-12-01T12:00:00Z,off_shift,DHN,2
CREW-D2,Mirpur Pressure Survey Team,pressure_survey,zone_engineer_mirpur,day,2025-12-01T02:00:00Z,2025-12-01T12:00:00Z,off_shift,MDP,2
CREW-D3,Meter Audit Team,meter_audit,meter_audit_team,day,2025-12-01T02:00:00Z,2025-12-01T12:00:00Z,off_shift,JTR,3
``

## data/Data_Pack/samples/landmark_gazetteer.csv

``csv
landmark_id,landmark,aliases,dma_id,lat,lon
LM-001,Beribadh,বেড়িবাঁধ|বেড়িবাধ|Beribadh|Beri Bandh|Beribandh|মোহাম্মদপুর|Mohammadpur,DMA-GUL-014,23.7563,90.3689
LM-002,Dhanmondi 27,ধানমন্ডি ২৭|ধানমন্ডি 27|Dhanmondi 27|Dhanmondi Road 27|Dhanmondi|ধানমন্ডি,DMA-DHN-003,23.7461,90.3824
LM-003,Mirpur-10,মিরপুর ১০|মিরপুর-১০|Mirpur 10|Mirpur-10,DMA-MDP-007,23.8066,90.3683
LM-004,Jatrabari,যাত্রাবাড়ী|কদমতলী|Jatrabari|Kadamtali,DMA-JTR-002,23.7102,90.4431
LM-005,Uttara Sector 7,উত্তরা সেক্টর ৭|Uttara Sector 7|Uttara,DMA-UTT-011,23.8748,90.3985
LM-006,Johnson Road,জনসন রোড|Johnson Road,DMA-BRD-005,23.7240,90.4112
LM-007,Motijheel,মতিঝিল|Motijheel,DMA-MOT-012,23.7308,90.4175
LM-008,Mirpur-12,মিরপুর ১২|মিরপুর-১২|পল্লবী|Mirpur 12|Pallabi,DMA-MDP-019,23.8221,90.3567
``

## data/Data_Pack/scenarios/scenario_a_billing_spike/dma_metrics_overlay.csv

``csv
dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags,ground_truth_tag
DMA-JTR-002,2025-12-02T00:00:00Z,612.0,14.1,462.0,billing_batch,billing_batch_artifact
``

## data/Data_Pack/scenarios/scenario_b_report_flood/citizen_reports_burst.csv

``csv
report_id,ts,channel,text,language,landmark,dma_id_hint,lat,lon,duplicate_of
RPT-B-0001,2025-12-01T17:00:00Z,social,ধানমন্ডি ২৭-এ পানি নেই,bn,Dhanmondi 27,DMA-DHN-003,23.7463,90.3822,
RPT-B-0002,2025-12-01T17:02:00Z,social,ধানমন্ডি ২৭-এ পানি নেই,bn,Dhanmondi 27,DMA-DHN-003,23.7464,90.3821,RPT-B-0001
RPT-B-0003,2025-12-01T17:03:00Z,social,Dhanmondi 27 no water,en,Dhanmondi 27,DMA-DHN-003,23.7462,90.3823,RPT-B-0001
RPT-B-0004,2025-12-01T17:05:00Z,app,চাপ একদম কম,bn,Dhanmondi 27,DMA-DHN-003,,,
RPT-B-0005,2025-12-01T17:06:00Z,social,WASA line dry Dhanmondi 27,en,Dhanmondi 27,,,,
RPT-B-0006,2025-12-01T17:08:00Z,social,ধানমন্ডি ২৭ জলাবদ্ধতা না পানি নেই,bn,Dhanmondi 27,DMA-DHN-003,,,
RPT-B-0007,2025-12-01T17:10:00Z,call_center,low pressure dhanmondi,en,Dhanmondi 27,,,,
RPT-B-0008,2025-12-01T17:12:00Z,social,ধানমন্ডি ২৭-এ পানি নেই,bn,Dhanmondi 27,DMA-DHN-003,,,RPT-B-0001
RPT-B-0009,2025-12-01T17:15:00Z,social,help dhanmondi water,en,Dhanmondi 27,,,,
RPT-B-0010,2025-12-01T17:18:00Z,social,ধানমন্ডি ২৭-এ পানি নেই,bn,Dhanmondi 27,DMA-DHN-003,,,RPT-B-0001
``

## data/Data_Pack/scenarios/scenario_b_report_flood/dma_metrics_overlay.csv

``csv
dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags,ground_truth_tag
DMA-DHN-003,2025-12-01T18:00:00Z,382.0,12.4,391.5,ok,
``

## data/Data_Pack/scenarios/scenario_c_stale_pressure/pressure_feed_status.json

``json
{
  "_note": "dma_metric_overlay rows carry only flags, not metric values. Keep the last known metered_consumption_kl, night_flow_kl_h and inflow_kl for the DMA, set data_quality_flags to include stale, and lower confidence. Do not show high certainty.",
  "global_ingest_status": "degraded",
  "sensors": [
    { "sensor_id": "SNS-GUL-14A", "dma_id": "DMA-GUL-014", "feed_status": "stale", "last_live_at": "2025-12-01T14:32:00Z" },
    { "sensor_id": "SNS-MDP-07B", "dma_id": "DMA-MDP-007", "feed_status": "offline", "last_live_at": "2025-12-01T10:05:00Z" },
    { "sensor_id": "SNS-DHN-03", "dma_id": "DMA-DHN-003", "feed_status": "live", "last_live_at": "2025-12-01T18:00:00Z" }
  ],
  "dma_metric_overlay": [
    {
      "dma_id": "DMA-GUL-014",
      "ts": "2025-12-01T18:00:00Z",
      "data_quality_flags": ["stale", "estimated"]
    },
    {
      "dma_id": "DMA-MDP-007",
      "ts": "2025-12-01T18:00:00Z",
      "data_quality_flags": ["stale"]
    }
  ]
}
``

## data/Data_Pack/scenarios/scenario_d_combined_stress/dma_metrics_overlay.csv

``csv
dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags,ground_truth_tag
DMA-MDP-007,2025-12-02T00:00:00Z,562.0,24.1,725.0,ok,physical_leak_onset
DMA-MDP-007,2025-12-03T00:00:00Z,598.0,24.3,765.0,ok,heat_demand_surge
``

## data/Data_Pack/scenarios/scenario_e_case_closure/work_order_update.json

``json
{
  "wo_id": "WO-8831",
  "status": "closed",
  "closed_at": "2025-12-01T20:15:00Z",
  "resolution_code": "leak_repaired",
  "notes": "Acoustic survey confirmed joint leak; clamped."
}
``

## data/Data_Pack/scenarios/scenario_e_case_closure/dma_metrics_normalize.csv

``csv
dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags,ground_truth_tag
DMA-GUL-014,2025-12-02T00:00:00Z,707.0,18.9,745.0,ok,
``
