# NeuraHack 2026 Finals — 7-Hour Upgrade Checklist (`Team RED_APPLE`)

> **Date:** Friday, 4 December 2026 (`09:30 – 16:30` BST competition | `17:00` Top 10 | `17:30` Presentations)  
> **Companion Docs:** [day0_card.md](../scripts/day0_card.md) · [MASTER_UPGRADE_PLAYBOOK.md](MASTER_UPGRADE_PLAYBOOK.md) · [PRELIMS_LESSONS.md](PRELIMS_LESSONS.md) · Archives: [WAVE2_AUDIT_SUMMARY.md](archive/WAVE2_AUDIT_SUMMARY.md) · [QWEN4MAX_BRIEF_AUDIT.md](archive/QWEN4MAX_BRIEF_AUDIT.md)  
> **Critical Clock Rule:** At `10:45`, run a `2,000`-row benchmark and call `governor.set_inference_budget(measured_min)` to set the real `train_freeze` (`~13:55–14:10` if inference is `25–35 min`, capped at `14:25`). Drop Seed 2. Prewarm parallel reruns at `14:30`, launch at `14:45`, hard-abort lagging reruns at `15:30`, and start upload by `16:10`.

---

## Pre-Competition Readiness (3 Dec Tonight & `08:00–09:30` Check-In)
- [x] **All `finals/src/` (`B1–B18`, `W2-*`) & `finals/scripts/` P0 Tools Hardened & Tested** (`test_finals_toolkit.py` + `schema_validate.py`).
- [ ] **Puku Enrollment (Mandatory per member):** Submit `https://forms.gle/3fkpsyRT8PUgbHoQ7` **before 3 Dec 10:00 PM**; verify **Puku CLI** and **Puku Editor**.
- [ ] **Venue Essentials:** Valid university student ID card for **every** member, **1+ team power strip**, laptops + chargers, mobile hotspot backup.
- [ ] **Check Compute & API Quota:** Kaggle (`T4 x2` / `P100`), Colab (`T4`), `NVIDIA_API_KEY` inside `finals/.env` (never print `.env`). All tracks share **one global `38 RPM` singleton bucket (`nim_client.get_bucket()`)**.

---

## 3-Track Parallel Schedule (`09:30 – 16:30` BST, Fixed Roles All Day)
| Window | Track A (Spec & Truth · Local) | Track B (Primary Model · Kaggle `T4×2`) | Track C (Diversity & Ship · Colab `T4`) | Gate |
|---|---|---|---|---|
| `09:30–10:00` | Read rules/spec → answer **Q1 (deliverable)**, **Q2 (Rule 5)**, **Q3 (metric/ZIP)**; save verbatim docs | Download data; run `eda_universal.py` (incl. `probe_media`) | Verify Puku role & `pip` allowlist (or stdlib fallback); check GPU quotas & toolkit tests | Deliverable & modality locked |
| `10:00–10:30` | Mine seed cross-tabs → hard invariants & priority ladder; write constraint validator | Destroying-constant audit; `leakage_scan(..., _attest_train_only=True)` + `drift_report_train_fitted` | `groupify` (capped) → `SEED-HOLDOUT`; `assert_group_disjoint`; `schema_validate` skeleton | Splits frozen, groups disjoint |
| `10:30–10:45` | Author **`GOLD`** (`100–200` rows, explicit `pair_id`, zero test peek) + twins | **Cheap anchor** (`Hashing+LogReg` / fast base, `~5m` train / `~3m` infer) → **submit `<= 10:40`** + **2k benchmark (`10:45`)** | `nim_client` smoke (20 rows via `get_bucket()`) + **author & seal `GOLD-2` (`50` rows)** until `12:50` | Anchor submitted; `set_inference_budget` called |
| `10:45–12:05` | Teacher-verify anchor errors → coverage holes list for B/C | **Family 1 end-to-end** (`~78m`, `governor.require` guarded; per-epoch `GOLD` ckpt) | **Family 2** on Colab (parallel) + lean NIM `1–3k` corpus (`~15m` at `38 RPM`) | `11:30`: `GOLD > anchor`? |
| `12:05–12:30` | Error taxonomy → update `decision_log` + draft diagnostic slides | Fill top-3 coverage holes (templates/features, not architecture) | Deterministic constraint decoder + validate `100%` of emitted rows | **`12:30` ABORT GATE** |
| `12:30–12:50` | Per-slice metrics + confusion + robustness → `make_plots.py` | Extract OOF logits from both families on `GOLD+OOD` (seconds) | `oof_thresholds(mask=...)` + OOF blend weight grid (`0..1`) | Composite improving? |
| `12:50–14:05` | Unseal **`GOLD-2`**; run final error analysis & overfit check | **ONE final training run (`~75m`)** — NO Seed 2; ends before dynamic `train_freeze` | Nested `fit_confidence(objective="brier_correct")` on `GOLD+OOF`; Brier/NLL/ECE + `P95` latency | **`train_freeze` (`~14:00–14:25`)** |
| `14:05–14:40` | Freeze Cell 0 Markdown declarations (incl. `MODEL_CARDS`, `CORPORA_PATHS`) | Final inference (`measured × 1.25`) → `submission.csv` written | `schema_validate` + `scan_secrets` / `scan_notebook` on built `.ipynb` | `14:40` submission exists |
| `14:30` | — | **Prewarm** Kaggle session #2 | **Prewarm** Colab (if Colab fails: run both determinism runs on Kaggle) | Sessions ready |
| `14:45–15:30` | Plug final JSON metrics & PNGs into 8-slide deck | **Determinism Run #1 (Kaggle)** | **Determinism Run #2** (`Kaggle #2` strict `>=0.995`; `Colab` `>=0.980` reported) | **`15:30` HARD ABORT RERUNS** |
| `15:30–16:10` | Rehearse 7-min presentation `×2` | Fix mismatch OR fall back to `14:40` artifact (`finalize_pair`) | `verify_pair` + exact ZIP build + secret scan on **executed** `.ipynb` | `16:10` upload ready |
| `16:10–16:30` | Screenshot submission confirmation | **Upload `submission.csv` FIRST (`16:10`)**, manually select **`2/2`** by `GOLD`/OOF CV | Finish ZIP upload + USB & cloud backup | **`16:30` DONE** |

---

## Modality & Deliverable Decision Tree (`09:30` Intake)
- [ ] **Q1 Deliverable Branch:**
  - **Prediction File:** Standard ML validation, `schema_validate`, OOF calibration, `2/2` manual selection.
  - **Working System (Puku/Agentic):** Switch `metrics_zoo` to rubric scoring; prioritize `agent_harness` (`parse_json_lenient` + replay cache + constraint checks), 90s live demo + `15:00` screen-capture fallback, and trajectory logs.
  - **Both:** Track B owns predictions, Track C owns demo + rubric + packaging, Track A owns spec/eval/slides.
- [ ] **Q2 Rule 5 Audit:** Confirm whether `test` may touch `.fit()` / vocab / thresholds / clustering (**default: strict zero eval-data touching**).
- [ ] **Q3 Modality Selection (§19):**
  - **Text/NLP:** `text_views.light_canon` (`FOLD_CONFUSABLES=False` default; set `text_views.FOLD_CONFUSABLES=True` at `09:40` only if spec/data calls for it) + patched `v5_clean` (`head_tail_truncate`, true token-length bucketing, `slot_aug` on legacy pools, level-3 noise + degenerate null rows, `float32` logits, length-sort before dual-GPU sharding).
  - **Tabular:** `tabular_baseline.py` (`leakage_scan(..., _attest_train_only=True)` + `shift_train_only`, `GroupKFold`, `_aligned_proba`, OOF grid HGB+LR blend, unique-ID assert).
  - **Vision:** `eda_universal.probe_media()` → `torchvision` `convnext_tiny`/`resnet18`, AMP, `4` epochs, resolution/crop audit, flip-TTA.
  - **Audio / Time-Series:** `probe_media()` → `torchaudio` mel-64 CNN (`3s` chunk + mean-pool, per-utterance CMVN) / lag+rolling HGB with **purged temporal split + embargo**.
  - **Retrieval / RAG:** BM25 + L2-normalized `.npz` NIM embeddings (`nemotron-3.5-embed-8b`) + RRF; measure `recall_at_k` BEFORE tuning generator.

---

## Legitimate Upgrades Toward `~1.00` (Apply in Strict Order, `governor`-Guarded)
1. **Leak-Free Signal & Symmetry Hygiene:**
   - `FitGuard.register` (raw + NFKC + `light_canon` variants via `_variants`) & `checked_fit(..., texts=...)`; `groupify()` + `prune_train_against_val()` + `assert_group_disjoint()`.
   - `leakage_scan(..., _attest_train_only=True)` & `drift_report_train_fitted` (diagnostic-only, unbounded tails).
   - `head_tail_truncate` / `select_parts` (single-part char fallback + length-normalized salience) + `bucket_batches(..., max_bs=256)`.
   - `canon_light(un_defang=False)` + shared `FOLD_CONFUSABLES` + protected-span `apply_noise` (`0` = identity, natural case, Bangla consonant-only `_alpha_for`).
2. **Spec Fidelity & Lean Data Engine *(If Seed Is Small / Shifted)*:**
   - Verbatim spec oracle gate (`>= 95%` on seed before bulk generation) → encode misses as tie-break rules.
   - Coverage matrix + blind cross-model verification + `shortcut_audit` (train-only) + minimal-pair twins (`pair_id` grouped).
   - Lean `1–3k` async NIM cache via global `38 RPM` singleton `get_bucket()` + `extract_indexed_items()` (never positional `zip`).
3. **Model Diversity, Stabilizers & Nested OOF Calibration:**
   - Best-epoch checkpoint on `GOLD`, `EMA` (decay ramp + `store/restore` + device-safe) or `SWA`, `float32` logit blending, deterministic hard constraints + `GOLD`-tuned ladder.
   - Cross-fitted `oof_thresholds(mask=...)` + nested `fit_confidence(objective="brier_correct")` (`StandardScaler` LR + Platt fallback `<300` + `prior_acc` guard).
   - `char_wb` TF-IDF linear (`~10m`) if `ADV` slice drops `> 5 pts`.

---

## Hard 7-Hour Cut List & Fallbacks
* **Cut List (decide by `12:30`):** ❌ DAPT · ❌ 4B+ LoRA · ❌ `>5k` synthetic rows · ❌ View-KL / R-Drop · ❌ `PartMIL` (unless explicitly multi-part) · ❌ Distillation · ❌ Seed 2 · ❌ TTA on `>10%` rows.
* **`12:30` Abort Rule:** If `GOLD composite < anchor + 0.01` → stop new architecture and ship anchor + exact spec constraints + OOF calibration.
* **`14:30` / `14:45` / `15:30` Re-Run Fallbacks:** Colab fail → both runs on Kaggle; Kaggle queue slow → full run #1 + 200-row spot check; `15:30` incomplete → **kill reruns and package the `14:40` submission (`finalize_pair` + `verify_pair`)**.

---

## Packaging & `17:30` Presentation Blueprint (Ready by `16:30`)
- [ ] **Fail-Closed 10-Cell Notebook:** `build_notebook.py` (`40 MB` bundle cap, pre-encode secret scan, Cell 1 `.env` search, Cell 5 `ALLOW_API_FAILURE=True` live demo, Cell 9 `schema_ok/secrets_clean/determinism_ok/sub_path` strict asserts, `finalize_pair` + `verify_pair`, executed `.ipynb` `scan_notebook`).
- [ ] **8-Slide Deck (`17:30`):** `(1)` Problem + 3 spec traps · `(2)` Validation & leakage guard · `(3)` Ablation table (`plot_ablation_log`) · `(4)` Architecture + constrained decode · `(5)` `slice_bars.png` + `cm.png` + `plot_robustness` *(or 90s demo)* · `(6)` `plot_reliability` + Brier/NLL/ECE · `(7)` 3 real `GOLD-2` misses & fixes · `(8)` Operational (`avg/P95` latency, throughput, VRAM, cost, roadmap).
- [ ] **5 Judge Q&As:** Leakage proof · Model choice & budget · Unseen entity/shift behavior · Calibration proof · 24h roadmap.
