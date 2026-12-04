# NeuraHack 2026 Finals — Execution Checklist (`Team RED_APPLE`)

> **Date:** Friday, 4 December 2026 (`09:30–16:30` BST · 7h sprint, zero post-close grace · `17:00` Top 10 · `17:30` Presentations)  
> **Companion Docs:** [docs/FINALS_UPGRADE_CHECKLIST.md](docs/FINALS_UPGRADE_CHECKLIST.md) · [scripts/day0_card.md](scripts/day0_card.md) · [docs/TEAMMATE_DATA_HANDOVER.md](docs/TEAMMATE_DATA_HANDOVER.md) · [docs/METHODOLOGY_AND_PITCH_GUIDE.md](docs/METHODOLOGY_AND_PITCH_GUIDE.md)  
> **Golden Rule:** Fix *spec fidelity*, *validation fidelity*, *signal truncation*, and *train/serve symmetry* BEFORE adding model capacity. Every launch must pass `governor.require(...)`.

---

## Phase 0 — Day-0 Intake & Rule Audit (`09:30–10:00`)
- [ ] **Answer Q1 / Q2 / Q3 First (`day0_card.md`):**
  - **Q1 Deliverable Type:** `PREDICTION FILE`, `WORKING SYSTEM` (Puku/agentic), or `BOTH`?
  - **Q2 Rule 5 (Eval & Train Data Policy):** Is `test` strictly banned from `.fit()`/vocab/thresholds/clustering/EDA? Are `train`/`sample` rows allowed in declared API prompts? (**Default: zero `test` touching anywhere; keep `test.csv` off teammates' machines.**)
  - **Q3 Exact Mechanics:** Metric formula, submission cap, exact `16:30` deliverable/ZIP rules, and **Puku CLI/Editor role** (`CLI` vs `sandboxed allowlist` vs `agent framework`; verify `PUKU_STDLIB_ONLY` fallback).
- [ ] **Check Compute & Save Verbatim Docs:** Verify Kaggle GPU (`T4 x2`/`P100`) & Colab `T4` quotas; save verbatim `rules_tab.md`, `overview.md`, `label_spec.md` in `finals/docs/`.
- [ ] **Download Data & Run `eda_universal.py` (`09:35`):** Inspect schema, missingness, length quantiles (`p50/p95/max`), script mix, or `probe_media()` (PNG/JPEG/WAV dimensions/duration) on `train`/`sample`.
- [ ] **Mine Labeled Seed & Destroying-Constant Audit (`10:00–10:30`):** Cross-tabulate output fields for hard invariants/tie-break ladders; measure where decisive evidence sits so `>=99%` of signal fits without truncation.

## Phase 1 — Honest Leak-Free Validation Stack (`10:00–10:30`)
- [ ] **Arm `FitGuard` (`src/guard.py`):** Call `FitGuard.register("test", ...)` and `FitGuard.register("gold", ...)` (hashes raw + NFKC + `light_canon` variants idempotently). Wrap fitters in `checked_fit(..., texts=...)`.
- [ ] **Group-Disjoint `SEED-HOLDOUT` (`20–35%`):** Run capped `groupify()` strictly on train-side splits (`source_tags <= {"train","seed","gold","ood"}` — NEVER `test`) + `assert_group_disjoint()`.
- [ ] **Tabular Leakage Check (if Tabular/TS):** Run `leakage_scan(..., _attest_train_only=True)` + `shift_train_only()` + diagnostic-only `drift_report_train_fitted()` (never branch on test).
- [ ] **Lean `GOLD` + Sealed `GOLD-2` (if seed `<500`):** Teammates author `100–150` `GOLD` rows (different model family from train + blind cross-verify + spot-check `10–20` disputes, explicit `pair_id`) + `50` sealed `GOLD-2` rows.
- [ ] **Define Scalar Composite (`scripts/metrics_zoo.py`):** Open append-only `decision_log.jsonl`.

## Phase 2 — Fast Clean Anchor & Dynamic Freeze (`10:30–10:45`)
- [ ] **Ship Cheap Anchor (`<=10:40`):** `HashingVectorizer + LogReg` or `tabular_baseline` (`~5m` train / `~3m` infer) + `schema_validate.validate_submission()`.
- [ ] **Run `2,000`-Row Benchmark (`10:45`):** Call `governor.set_inference_budget(measured_min)` to lock the real `train_freeze` (`~13:55–14:10`, capped `<=14:25`).

## Phase 3 — Teammates' Data Factory *(Only if Seed Is Small / Shifted — `10:45–12:50`)*
- [ ] **Verbatim Spec Oracle Gate:** Confirm `>=95%` blind teacher agreement on labeled seed rows before bulk generation; convert misses into explicit tie-break rules.
- [ ] **Coverage-Balanced Generation + Cross-Verify (`scripts/data_factory_template.py`):** Teammates run `nim_client.get_bucket()` (one global `38 RPM` singleton) with `extract_indexed_items()`, blind cross-model verify at `T=0`, label-independent entities/noise, and minimal boundary twins (`pair_id`).
- [ ] **Audit Every Drop (`11:45` & `12:50`):** Run `prune_train_against_val()` against `GOLD`/`SEED-HOLDOUT`, verify class/subtype balance, and inspect `shortcut_audit()` to remove generator catchphrases at source. Freeze cached `.jsonl` (`REGENERATE=False` default).

## Phase 4 — Iterative Upgrades (`10:45–14:05`, `governor`-Guarded)
Keep a change **only** if `GOLD`/OOD composite improves (`12:30` Abort Gate: if `GOLD < anchor + 0.01`, drop new architectures and ship anchor + constraints + OOF calibration):
1. [ ] **Restore Signal & Speed:** `head_tail_truncate`, length-normalized `select_parts` (single-part fallback), and `bucket_batches(..., max_bs=256)`.
2. [ ] **Train/Serve Symmetry & Lossless Noise:** `light_canon` / `canon_light(un_defang=False)` with shared `FOLD_CONFUSABLES=False` opt-in + single-pass protected-span `apply_noise`.
3. [ ] **Spec Constraints & Diverse Model Families:** Deterministic hard constraints + `GOLD`-tuned priority ladder; combine genuinely different OSI-licensed architectures (pinned `revision`) on Kaggle `T4×2` + Colab `T4` (add `char_wb` linear `~10m` if `ADV` drops `>5 pts`).
4. [ ] **Stabilizers (7h-Safe):** Best-epoch `GOLD` checkpoint, warmup `EMA` (device-safe `store`/`restore`) or `SWA`, vectorized head-filtered `AWP`, fp32 `logit_adjust` (only if balanced sampling is off). *(Cut: DAPT, 4B+ LoRA, View-KL/R-Drop, Distillation, Seed 2, `PartMIL` unless explicitly multi-part.)*
5. [ ] **Strictly Nested OOF Calibration (`src/calibrate.py`):** Blend `float32` logits, cross-fit `oof_thresholds(mask=...)`, and run nested `fit_confidence(objective="brier_correct")` reporting Brier/NLL/bin-0 ECE.

## Phase 5 — Freeze, Parallel Verification & Packaging (`14:05–16:30`)
- [ ] **Prewarm (`14:30`) & Final Inference (`<=14:40`):** Prewarm Kaggle #2 + Colab; run final inference (`schema_validate` + `avg/P95` latency logged).
- [ ] **Parallel Determinism Runs (`14:45–15:30`):** Launch frozen `.ipynb` on Kaggle #2 + Colab (`same-platform strict >=0.995`; `cross-platform >=0.980` reported). At **`15:30` `rerun_abort`**, kill lagging reruns and package the `14:40` artifact.
- [ ] **Fail-Closed Notebook & Secret Audit (`15:30–16:10`):** Complete Cell 0 declarations (`MODEL_CARDS`, `CORPORA_PATHS`, APIs, seeds), `make_plots.py` PNGs (`slice_bars`, `cm`, `robust`, `reliability`, `ablation`), `build_manifest`, `scan_notebook` on **executed** `.ipynb`, `finalize_pair()` + `verify_pair()`.
- [ ] **Upload & Backup (`16:10–16:30`):** Upload `submission.csv` FIRST at `16:10`, manually select **`2/2`** by CV/GOLD, finish ZIP upload, screenshot confirmation, and save USB/cloud backup.
- [ ] **Presentation Ready (`17:00` Top 10 → `17:30` Pitch):** Plug final JSON metrics/PNGs into the 8-slide deck and rehearse the 6 Judge Q&As (`docs/METHODOLOGY_AND_PITCH_GUIDE.md`).
