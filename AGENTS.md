# AGENTS.md — NSUCEC NeuraHack 2026 Final Competition (`Team RED_APPLE`)

This file orients any AI coding assistant / agent working in `C:\Users\Asus\Desktop\Neurahack NSU HACKATHON\finals\` for the **NeuraHack 2026 Final Hackathon (4 December 2026, `09:30–16:30` BST)**.

---

## 1. Mission & Team Context
* **Event:** NSUCEC NeuraHack 2026 — **Final Round (7-hour in-person AI Hackathon, NSU Campus)** on **4 December 2026** (`09:30–16:30` competition, zero post-close grace · `17:00` Top 10 · `17:30–19:30` Presentations · `20:00+` Top 5 & Awards).
* **Team:** `RED_APPLE` (Kaggle account: `tafhimurrahman`).
  * **Modeling & Notebook Track:** Handles final `.ipynb` notebooks, modeling, OOF blending/calibration, Kaggle submissions, and packaging.
  * **Teammates 2 & 3 (+ Their Agents — Data & Spec Team):** Own training data generation/curation, blind cross-verification, dedup/shortcut audits, `GOLD`/`GOLD-2`, and `17:30` slide prep. **Never share `finals/.env` or `test.csv` with teammates.**
* **Prelims Result (Verified Clean Baseline):** Advanced to Finals after clean notebook audit (`v4` submitted package: `0.91782` Public / `0.91712` Private; Rank #24 overall).
* **Core Upgrade Doctrine:** Apply [docs/MASTER_UPGRADE_PLAYBOOK.md](docs/MASTER_UPGRADE_PLAYBOOK.md) (v2.0) **from `09:30`**, fixing *deliverable/modality intake*, *spec fidelity*, *validation fidelity*, *signal truncation*, and *train/serve symmetry* BEFORE touching model capacity.

---

## 2. Directory Map (`finals/` + Sibling References)

### Active Finals Workspace (`finals/`)
* `AGENTS.md` *(this file)* — Authoritative session context, hardware/API inventory, 7h methodology, and compliance guardrails.
* `README.md` — Human quick-start, folder map, and `kaggle` CLI commands.
* `FINALS_TODO.md` — Phase-by-phase 7-hour execution checklist (synced with Wave-2 workflow).
* `NEW_CHAT_PROMPT.md` — Bootstrap prompt for teammates' Data & Spec AI sessions.
* `.env` / `.env.example` — API keys (`NVIDIA_API_KEY` present in `.env`; **never print, log, commit, or share `.env`**).
* `docs/`
  * `docs/FINALS_UPGRADE_CHECKLIST.md` — Authoritative 7-hour (`09:30–16:30` BST) sprint checklist, `governor.py` clocks, cut list, and 8-slide presentation blueprint.
  * `docs/METHODOLOGY_AND_PITCH_GUIDE.md` — Top-level system methodology, accuracy rationale, and `17:30` Judge Q&A cheat sheet.
  * `docs/TEAMMATE_DATA_HANDOVER.md` — Teammate data-factory workflow, JSONL schema, drop schedule (`10:15`/`11:45`/`12:50`/`14:30`), and strict rules.
  * `docs/MASTER_UPGRADE_PLAYBOOK.md` — Complete 24-section end-to-end playbook (8 Laws, §19 Modality Translation, §20 Code Library).
  * `docs/PRELIMS_LESSONS.md` — Verified Rule-5-clean Prelims progression (`v1` `0.751` → `v2` `0.867` → `v4` `0.917` → `v5` `0.898`) and defect register.
  * `docs/NIM_API_REFERENCE.md` — Verified NVIDIA NIM chat & embedding helpers (`38–40 RPM`, `10,000 req/day`).
  * `docs/archive/` — Historical Wave-1/Wave-2 audit notes & Prelims-era `NeuraHack_2026_Rulebook_v1.1.pdf` / `RULEBOOK_ANALYSIS.md`.
* `src/` — Wave-2 hardened, verified domain-agnostic toolkit:
  * `src/guard.py` — `FitGuard` (additive named sets + raw/NFKC/`light_canon` `_variants`, `register_frame`), fail-loud `checked_fit`, stride-sampled vectorized `near_dup_mask`, `prune_train_against_val`, `assert_group_disjoint`, bounded `groupify` (bans `test`), and multiclass/tree-safe `shortcut_audit`.
  * `src/longctx.py` — `split_parts`, length-normalized `select_parts` (+ single-part fallback), clamped `head_tail_truncate`, dynamic `length_buckets`/`bucket_batches` (`max_bs=256`), deterministic `PartMIL` (`cls|mean` pool, non-empty check).
  * `src/text_views.py` — Parameterized `light_canon` (newline-safe, `FOLD_CONFUSABLES=False` shared opt-in, ASCII-only repeats outside URLs), `canon_light(un_defang=False)`, `ord(ch)`-fixed `noise_score`, FitGuard+LRU `ViterbiRespace`, lexicon-verified `canon_aggr`, `make_view`, protected-span `apply_noise` (Bangla consonant-only, natural case).
  * `src/losses.py` — `view_kl`, `rdrop_kl`, `focal_bce`, fp32-safe `logit_adjust`, `distill_loss`, vectorized head-filtered `AWP`, device-safe `EMA` (`store`/`restore` + warmup ramp), `SWA`.
  * `src/calibrate.py` — Deterministic 1D `TempScaler(objective="brier_correct"|"nll"|"brier")`, nested cross-fitted `fit_confidence` (`StandardScaler` LR + `prior_acc` single-class guard), bin-0-inclusive `calibration_report`, array-slicing `oof_predict`, masked cross-fitted `oof_thresholds`.
  * `src/genclient.py` — Global-bucketed `GenClient`, `NIM_CAPS` (`response_format` disabled on `ultra-550b`), `parse_json_lenient`, index-keyed `extract_indexed_items`, aligned `get_nim_embeddings` + `embed_cache_key`.
  * `src/manifest.py` — Secret-redacted `build_manifest` (45s `pip freeze` timeout), `file_hash`, `route`, `tune_route`.
* `scripts/` — Operational Day-0, Data, Validation & Packaging harness:
  * `scripts/day0_card.md` — Printable 1-page `09:30` intake & modality table card.
  * `scripts/governor.py` — Deadline-aware launch guard (`set_inference_budget()`, `prewarm` `14:30`, `rerun_launch` `14:45`, `rerun_abort` `15:30`, `upload_start` `16:10`, `submit` `16:30`, `determinism_verdict()`).
  * `scripts/schema_validate.py` — Submission validator (auto ID regex, inferred numeric bounds, BOM/newline safe) + deep `.ipynb`/HTML/bundle secret scanner (`_key` allowlisted).
  * `scripts/eda_universal.py` — Zero-`pandas` CSV/JSONL/extension EDA + `probe_media()` (PNG/JPEG/WAV).
  * `scripts/metrics_zoo.py` — Unified metrics (`macro_f1`, `multilabel_f1_*`, `roc_auc`, `qwk`, `rmsle`, `recall_at_k`, `compute_ece`, `compute_composite`, `per_slice_metrics`).
  * `scripts/nim_client.py` — Cross-process `FileLock` singleton `get_bucket()` (`GLOBAL_RPM=38.0`, UTC ledger `9500/10000`), non-blocking async `batch_chat_async`, L2-normalized float16 `.npz` `cached_nim_embeddings`.
  * `scripts/tabular_baseline.py` — Attested train-only `leakage_scan`, `shift_train_only`, diagnostic-only `drift_report_train_fitted`, `_aligned_proba` inside-CV `Pipeline` HGB+LR OOF blend.
  * `scripts/build_notebook.py` — Fail-closed 10-cell packer (`40 MB` bundle cap, pre-encode secret scan, `emit_skeletons`, `finalize_pair`, `verify_pair`).
  * `scripts/make_plots.py` — Auto-dumps slide PNGs (`plot_slices`, `plot_robustness`, `plot_confusion`, `plot_reliability`, `plot_ablation_log`).
  * `scripts/data_factory_template.py` — Tested teammate batched NIM generation, blind cross-verification, `GOLD` dedup, and `shortcut_audit` script.
* `tests/test_finals_toolkit.py` — Full Wave-2 CPU & adversarial verification suite for `finals/src/` and `finals/scripts/`.
* `data/`, `notebooks/`, `submissions/`, `outputs/` — Competition data, private notebooks, validated CSVs, and logs/manifests.

### Sibling Reference Workspace (`../prelims/`)
Reuse only if Finals is NLP/Bangla/multilingual (apply `S1–S4`, `F5–F15`, `V7` fixes if porting):
* `../prelims/src/v5_clean.py` — Clean direct multi-task trainer & chunked inference pattern.
* `../prelims/src/canon.py` & `../prelims/src/augment.py` — Reference text helpers.
* `../prelims/scripts/build_kaggle_v5_clean.py` — Reference notebook packing pattern.

---

## 3. Local Environment, Compute & API Inventory
* **OS / Shell:** Windows PowerShell 5.1. Chain commands with `;` (never `&&`).
* **Python:** `C:\Python314\python.exe` (Python 3.14).
  * Installed locally: `torch 2.11.0+cpu`, `transformers 5.8.0`, `scikit-learn 1.8.0`, `scipy 1.17.1`, `python-dotenv 1.2.2`, `httpx`, `filelock`, `RapidFuzz`.
  * **NOT installed locally:** `pandas`, `lightgbm` (use `csv`/`json` locally; use `pandas`/`lightgbm` inside Kaggle/Colab notebooks).
* **Local GPU:** NVIDIA GeForce MX330 (2 GB VRAM, `torch` CPU-only locally). Use local machine ONLY for EDA, data generation scripts, `src/`/`scripts/` tests, schema validation, notebook building, and Kaggle CLI.
* **Cloud GPUs:**
  * **Kaggle Notebooks:** `GPU T4 x2` (16 GB VRAM each — check remaining quota at `09:30` and stop idle sessions). Datasets mount at `/kaggle/input/competitions/<slug>/` or `/kaggle/input/<slug>/`.
  * **Google Colab:** `T4` (15 GB VRAM, ~12.7 GB system RAM) as parallel/backup runner.
* **Kaggle CLI (`2.2.5`):** `python -m kaggle ...` (`C:\Users\Asus\AppData\Roaming\Python\Python314\Scripts\kaggle.exe`, authenticated as `tafhimurrahman`).
* **Hosted APIs (Declared + `.env` Only):**
  * **NVIDIA NIM** (`https://integrate.api.nvidia.com/v1`, `NVIDIA_API_KEY` in `finals/.env`, global singleton `get_bucket()` at `38 RPM`, `9500/10000` UTC daily safety cap):
    * `nvidia/nemotron-3.5-super-vl-120b-a12b` (`123.6B/12B`, `256K` ctx, `response_format` supported, `enable_thinking: False`)
    * `nvidia/nemotron-3-ultra-550b-a55b` (`560.5B/55B`, `1M` ctx, **`response_format` NOT supported**, `enable_thinking: False`)
    * `nvidia/nemotron-3.5-embed-8b` (`/v1/embeddings`, requires `"input_type": "passage"|"query"`)
  * **Google AI Studio (Optional Backup):** `Gemini` free-tier models if `GEMINI_API_KEY` is added to `.env`.

---

## 4. Core 7-Hour Methodology & Guardrails (`09:30–16:30` BST)

1. **`09:30–10:00` Intake & Modality Routing (Do NOT Code Models First):**
   * Answer **Q1 (Deliverable: `PREDICTION FILE` / `WORKING SYSTEM` / `BOTH`)**, **Q2 (Rule 5 / eval & train data rules)**, **Q3 (metric, submission/ZIP format, and Puku CLI/Editor role)**.
   * Default to **strict zero `test` data touching** unless written Finals rules explicitly permit declared pseudo-labeling. Never give `test.csv` to teammates.
   * Run `eda_universal.py` (`probe_media()` for vision/audio) and mine seed cross-tabs + destroying constants (`MAX_SEQ_LEN`, resolution, lookback).
2. **`10:00–10:45` Leak-Free Validation & Cheap Anchor:**
   * Register eval sets in `FitGuard.register(...)`, run capped train-only `groupify()` + `prune_train_against_val()` + `assert_group_disjoint()`, run attested train-only `leakage_scan(..., _attest_train_only=True)` if tabular, and use `SEED-HOLDOUT` + Cross-LLM `GOLD` (if tiny seed) + sealed `GOLD-2`.
   * Submit a fast cheap anchor (`<=10:40`) and time `2,000` rows at `10:45` → `governor.set_inference_budget(measured_min)` to lock the real `train_freeze` (`~13:55–14:10`, capped `<=14:25`).
3. **`10:45–14:05` Signal, Symmetry, Diversity & Nested Calibration (`12:30` Abort Gate):**
   * Enforce `12:30` abort gate (`GOLD < anchor + 0.01` → ship anchor + constraints + calibration). Respect the 7h cut list (skip DAPT, 4B+ LoRA, `>5k` synthetic rows, View-KL/R-Drop, distillation, Seed 2).
   * Preserve late signal (`head_tail_truncate`, `select_parts`, `bucket_batches`), enforce lossless train/serve symmetry (`canon_light(un_defang=False)`, shared `FOLD_CONFUSABLES=False`), keep weights OSI-permissive with pinned `revision`, and keep every blend/threshold/`TempScaler` strictly nested OOF (`oof_predict`, `oof_thresholds`, `fit_confidence`).
4. **`14:05–16:30` Freeze, Parallel Verification & Fail-Closed Packaging:**
   * Prewarm Kaggle #2 + Colab at `14:30`; run final inference (`<=14:40`); launch parallel determinism checks at `14:45` (`same-platform strict >=0.995`, `cross-platform >=0.980` reported) with hard **`15:30` `rerun_abort`** fallback to the `14:40` artifact.
   * Complete Cell 0 Markdown declarations, `make_plots.py` slide PNGs, `build_manifest`, `scan_notebook` on **executed** `.ipynb`, `finalize_pair()`/`verify_pair()`, upload `submission.csv` first by `16:10`, manually select `2/2` on Kaggle, and rehearse the `17:30` 8-slide deck + Judge Q&As.
