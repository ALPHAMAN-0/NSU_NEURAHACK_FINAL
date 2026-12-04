# NeuraHack 2026 Finals — Day-0 Table Card (`4 Dec 2026`)

> **Print or keep open at `09:30 AM` sharp.**

## 09:30 Intake Questions (Answer Before Coding)
- **Q1 Deliverable Type:**
  - `PREDICTION FILE` → standard ML pipeline (`schema_validate.py`, `2/2` Kaggle picks)
  - `WORKING SYSTEM` → `agent_harness.py` + live/recorded demo + rubric self-eval + trajectory logs
  - `BOTH` → Track B owns model/CSV, Track C owns demo + rubric + packaging, Track A owns spec/eval/slides
- **Q2 Rule 5 (Eval Data):** May `test` text touch `.fit()` / vocab / thresholds / clustering? (**Default: NO.**)
- **Q3 Exact Mechanics:** Metric formula, submission cap, exact ZIP/deliverable rules by `16:30`, and **what Puku is** (`CLI` vs `sandboxed allowlist` vs `agent framework` — check `pip install` fallback immediately).

## 09:35 Modality → First Action Branch
| Modality | Immediate Pipeline & First Check |
|---|---|
| **TEXT / NLP** | `src/text_views.light_canon` (`FOLD_CONFUSABLES=False` default; opt-in only if spec/data warrants) + patched `v5_clean` (`head_tail_truncate`, true token bucketing) |
| **TABULAR** | `scripts/tabular_baseline.py` → **`leakage_scan(..., _attest_train_only=True)` FIRST**, `shift_train_only`, `GroupKFold`, `_aligned_proba` HGB + LR OOF blend |
| **VISION** | `eda_universal.probe_media()` → `torchvision` `convnext_tiny`/`resnet18`, AMP, `4` epochs, resolution/crop audit, flip-TTA |
| **AUDIO** | `eda_universal.probe_media()` → `torchaudio` 64-bin mel + 4-layer CNN, `3s` chunk + mean-pool, per-utterance CMVN |
| **TIME SERIES** | Lag/rolling features + HGB, **purged temporal split with embargo**, train-only scaler |
| **RETRIEVAL / RAG** | BM25 + L2-normalized `.npz` NIM embeds (`nemotron-3.5-embed-8b`) + RRF; measure `recall_at_k` BEFORE tuning generator |
| **AGENT / APP** | `agent_harness`: strict JSON tool loop (`parse_json_lenient`) + schema validate + replay cache + rubric scorer |

## Hard Clocks, Shared NIM Bucket & Fallbacks (BST, UTC+6)
* **NIM Rate Limit:** **One global `38 RPM` singleton bucket (`nim_client.get_bucket()`)** shared across all tracks (no artificial per-track split).
* **Every Launch:** `governor.require(est_min, name)` (`est_min * 1.25 <= mins_to_freeze`)
* **`10:40`** Submit **cheap anchor** (`Hashing + LogReg` / fast baseline, `~5m` train / `~3m` infer)
* **`10:45`** Run **2,000-row benchmark** → `governor.set_inference_budget(measured_min)` (auto-sets real `train_freeze`, typically `~13:55–14:10`; skip Seed 2!)
* **`12:30` ABORT GATE:** If `GOLD composite < anchor + 0.01` → **abandon new architecture**, ship anchor + exact spec constraints + OOF calibration.
* **CUT LIST (decide by `12:30`):** No DAPT · No 4B+ LoRA · No `>5k` synthetic rows · No View-KL / R-Drop · No PartMIL (unless explicitly multi-part) · No distillation · No Seed 2 · No TTA on `>10%` rows.
* **`train_freeze` (~`14:00–14:25`)** → **`14:30` `prewarm`** Kaggle #2 + Colab (`if Colab fails: run both on Kaggle`) → **`14:40` `infer_done`**
* **`14:45` `rerun_launch`** → **`15:30` `rerun_abort` (HARD):** kill lagging reruns and package the `14:40` submission (`same-platform strict >= 0.995`; `cross-platform >= 0.980` reported).
* **`16:10` `upload_start`:** Upload `submission.csv` + select `2/2` FIRST, then finish ZIP + `verify_pair()` → **`16:30` DONE**.
* **`17:00`** Top 10 → plug numbers/PNGs into 8-slide deck → **`17:30` Presentations**.

## 5 Judge Q&As (Pre-Prepare Before 16:30)
1. How do you know your validation isn't leaking? (`groupify` + `FitGuard._variants` + `SEED-HOLDOUT` + `leakage_scan` + `assert_group_disjoint`)
2. Why this model/ensemble and not a bigger one? (Signal/symmetry/spec gains > raw capacity; 420m budget math)
3. What breaks on unseen entities / domain shift? (`GOLD-2` + `NOVEL-ENTITY` / `ADV` slice diagnostics + root-cause fixes)
4. How is confidence calibrated and verified? (Nested OOF `TempScaler(brier_correct)` + Brier/NLL/ECE on untouched split)
5. What would you do with 24 more hours? (Cut-list items: hard-negative SupCon, distillation, DAPT, `PartMIL`)
