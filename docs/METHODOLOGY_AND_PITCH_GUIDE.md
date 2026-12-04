# Team `RED_APPLE` — End-to-End Methodology & Presentation Q&A Guide

> **Purpose:** Plain-language + engineering reference explaining **every step our system takes**, **why each step raises real-world accuracy**, and **how to answer judging questions** at the `17:30` Finals presentation (`4 Dec 2026`).

---

## Core Engineering Philosophy
In our Preliminary Round, our verified Rule-5-clean `v4` system (`0.91782` Public / `0.91712` Private) taught us a decisive lesson: **teams rarely lose points because their neural network is too small — they lose 3–6+ points to broken validation, destroyed signal, train/inference mismatch, and unverified data.**

Our Finals architecture follows a strict priority order:
> **Spec Fidelity &rarr; Honest Leak-Free Validation &rarr; Signal Preservation &rarr; Train/Serve Symmetry &rarr; Spec-Faithful Data &rarr; True Model Diversity &rarr; Out-of-Fold Calibration &rarr; Deadline Governance**

---

## Step-by-Step System Breakdown (What We Do & Why)

### Step 1 — Day-0 Intake, Modality Routing & Destroying-Constant Audit (`09:30–10:15`)
* **What we do:** Before training any model, we classify the exact deliverable (`Prediction File` vs. `Working System` vs. `Both`), confirm Rule-5 boundaries, cross-tabulate all seed labels to find hard rules, and run `eda_universal.py` (`probe_media` + length/script/missingness quantiles).
* **Why we do it:** Every pipeline hides an *information-destroying constant* (e.g., in Prelims, truncating multi-turn chats at `192` tokens silently chopped off late scam requests). Auditing `p50/p95/max` lengths, image resolutions, audio clip durations, or feature cardinalities first ensures `>=99%` of decisive signal survives before we spend GPU minutes.

### Step 2 — Honest, Leak-Free Validation Stack (`guard.py`, `tabular_baseline.py`)
* **What we do:**
  1. Register all held-out/eval sets into **`FitGuard`** (additive named SHA-256 hash sets covering raw, NFKC, and canonicalized text variants) and wrap fitters in **`checked_fit()`**.
  2. Cluster near-duplicate records via bounded LSH union-find (**`groupify()`**, strictly banning `test` rows) so augmentation/template siblings stay in the same fold, and run **`prune_train_against_val()`** + **`assert_group_disjoint()`**.
  3. On tabular tasks, run attested train-only **`leakage_scan()`** (catching ID-like or single-column target leaks via AUC/normalized MI) and train-side **`shift_train_only()`** + train-quantile **`drift_report_train_fitted()`** (diagnostic-only, never touching `test` during `.fit()`).
  4. Validate on a stack rather than one split: **`SEED-HOLDOUT`** (untouched real labeled rows), **`GOLD`** (spec-driven + boundary pairs grouped by `pair_id`), and **`GOLD-2`** (sealed until late evaluation to detect overfitting to `GOLD`).
* **Why we do it:** In Prelims `v4`, validating on self-generated templates gave `99.78` locally while Private LB was `0.9171`. If CV lies, every hyperparameter you tune hurts Private score. Zero `test` involvement + grouped splits guarantee our local score tracks hidden Private LB.

### Step 3 — Fast Clean Anchor Baseline & Dynamic Budget (`10:30–10:45`)
* **What we do:** Ship a fast, clean baseline first (`HashingVectorizer + LogisticRegression` or `HistGradientBoosting` Pipeline inside folds, `~5 min` train / `~3 min` infer) and time a `2,000`-row inference probe (`governor.set_inference_budget()`).
* **Why we do it:**
  1. Verifies end-to-end submission schema (`validate_submission`) and locks an early Kaggle tie-break timestamp.
  2. Replaces guessed deadlines with measured `T_infer * 1.25` so **`governor.py`** computes the exact safe training freeze (`~13:55–14:10` for a `16:30` hard cutoff).

### Step 4 — Spec-Faithful, Cross-Verified Data Engine (`nim_client.py`, `data_factory_template.py`)
*(Activated when labeled seed data is small or shifted)*
* **What we do:**
  1. Put the **verbatim** specification into teacher prompts (no paraphrasing) and verify `>=95%` agreement on known seed rows first.
  2. Fill an explicit **coverage matrix** (`class × subtype × style/register × language × noise`) evenly inside every batch, sampling entities, links, and noise **independently of the label**.
  3. Author **minimal contrast twins** (same surface text, 1 decisive clause flipped, or "about vs. doing" reported speech) tagged with a shared `pair_id`.
  4. Generate via a single global **`38 RPM`** cross-process token bucket (`get_bucket()`, UTC ledger, index-keyed JSON salvage `extract_indexed_items` — never positional `zip`), **blind cross-verify** with a *different* LLM family at `T=0`, and run **`shortcut_audit()`** to catch and randomize any LLM catchphrases at the source.
* **Why we do it:** Models fail on rare registers, unseen entities, and subtle boundaries—not common easy examples. Cross-model verification removes single-model oracle bias, `shortcut_audit` stops models from memorizing generator quirks, and `pair_id` + twins sharpen decision boundaries where real accuracy gains live.

### Step 5 — Signal Preservation, Lossless Views & Train/Serve Symmetry (`longctx.py`, `text_views.py`)
* **What we do:**
  1. Preserve late/multi-part evidence via **`head_tail_truncate()`** and length-normalized **`select_parts()`** (or `PartMIL` attention+max+last pooling if explicitly multi-part), accelerated `2–4×` via **`bucket_batches()`**.
  2. Keep preprocessing lossless and symmetric between training and inference: parameterized `light_canon` / `canon_light` (`un_defang=False` and `FOLD_CONFUSABLES=False` defaults so URLs, newlines, math/Greek symbols, and Bangla vowel conjuncts aren't broken).
  3. Apply **single-pass, label-agnostic corruption (`apply_noise`)** with **offset-based protected spans** (preserving URLs, masked phones, amounts, decimals, code fences, and separators) and script-aware Bangla/ASCII substitution.
* **Why we do it:** In Prelims `v4`, training on raw text while inferring on aggressively stripped text (`D2`), plus double-noising `40%` of samples, created a systematic train/serve gap. Symmetry eliminates that silent drop.

### Step 6 — True Model Diversity, Spec Constraints & Stabilizers (`losses.py`, `tabular_baseline.py`)
* **What we do:**
  1. Combine **genuinely different model families** (distinct tokenizers/pretraining/modalities — e.g., multilingual `mDeBERTa` + `BGE-M3` + `char_wb` linear/GBM, or `HistGradientBoosting` + scaled `LogisticRegression` via `_aligned_proba`). Every model uses OSI-permissive weights with pinned `revision` hashes.
  2. Enforce **known hard spec rules deterministically in the decoder** (post-hoc invariants), rather than wasting model capacity or tuning brittle cascades (`v4`'s `18 atoms`/`stick-breaking` shifted thousands of rows).
  3. Stabilize training with best-epoch `GOLD` checkpointing, warmup **`EMA`** (with `store/restore` + device safety) / **`SWA`**, vectorized head-filtered **`AWP`**, and balanced sampling or fp32 **`logit_adjust`** (never both).
* **Why we do it:** Averaging different representations reduces variance and fixes blind spots (subword vs. char/tabular), while deterministic constraints guarantee `0` illegal predictions.

### Step 7 — Strictly Out-of-Fold Blending, Thresholding & Calibration (`calibrate.py`, `manifest.py`)
* **What we do:**
  1. Blend **`float32` logits** (never quantized `float16` or pre-averaged probabilities) using OOF-selected grid weights.
  2. Cross-fit per-class/per-label thresholds inside CV folds (**`oof_thresholds`** with conditional `mask` support) before refitting on the full OOF pool.
  3. Fit **`TempScaler(objective="brier_correct")`** + scaled correctness regression/isotonic (**`fit_confidence`**, nested cross-fitted, with single-class `prior_acc` fallback) using uncertainty + inter-model agreement features, evaluated by Brier, NLL, and ECE.
* **Why we do it:** Fitting thresholds, stackers, or calibrators on the same data used to score them inflates local CV and causes overconfidence on hidden shifts (like `v4`'s `cal_clf` stuck at `0.980`). Nested OOF calibration keeps both predictions and confidences honest.

### Step 8 — Governance, Determinism Re-Runs & Fail-Closed Packaging (`governor.py`, `build_notebook.py`, `schema_validate.py`)
* **What we do:**
  * Enforce **`12:30` abort gate** (drop new architectures if `GOLD < anchor + 0.01`), **`governor.require()`** before every launch, **`14:30` prewarm**, **`15:30` `rerun_abort`** fallback, and **`16:10` `upload_start`**.
  * Run **`schema_validate.validate_submission()`** (auto ID check, numeric bounds, zero NaNs), deep **`scan_notebook()`** (walking JSON + HTML outputs + base64 bundle members pre-encode), and fail-closed Cell 9 + **`finalize_pair()` / `verify_pair()`** + redacted **`build_manifest()`**.
* **Why we do it:** In a 7-hour hackathon with zero post-close grace window, shipping a verified, secret-clean, deterministic submission on time beats an unfinished model every single time.

---

## Judge Presentation Q&A Cheat Sheet (`17:30`)

Use these concise, direct answers if judges ask technical questions:

1. **"How do you know your validation isn't leaking?"**
   * *"We enforce `FitGuard` across all fitters using raw, NFKC, and canonicalized hashes, group near-duplicates via bounded LSH union-find (`groupify`) strictly excluding test data, keep boundary twins tied by an explicit `pair_id`, and cross-fit all downstream thresholds and calibrators inside `StratifiedGroupKFold` (`oof_predict` / `oof_thresholds`). We also hold back an untouched `SEED-HOLDOUT` and a sealed `GOLD-2` set."*

2. **"Why this ensemble/model size instead of a much larger LLM/backbone?"**
   * *"Our Prelims post-mortem proved that fixing context truncation, train/serve symmetry, spec constraints, and data coverage beats raw parameter scaling by 3–5× under a tight T4 compute budget. Combining genuinely different representations (diverse tokenizers or tree + linear/neural families) gives real error diversity while fitting comfortably inside our `governor.py` 420-minute runtime budget."*

3. **"What happens when your model faces unseen entities, new formats, or heavy noise?"**
   * *"First, we remove generator shortcuts during data creation using `shortcut_audit()` and sample entities/noise independently of labels. Second, our lossless canonicalization (`light_canon`) + protected-span noise training and optional `char_wb`/invariant branch preserve structure under typos, casing, and Unicode lookalikes, which we measure explicitly via per-slice metrics and robustness curves."*

4. **"How is your confidence score calibrated, and how did you verify it?"**
   * *"We use nested out-of-fold temperature scaling (`TempScaler` optimizing `brier_correct`) combined with a `StandardScaler`-normalized logistic/isotonic correctness model fed with entropy, top-2 margin, and inter-model agreement. We report Brier score, NLL, and bin-0-inclusive ECE on held-out OOF slices rather than training rows."*

5. **"How do you ensure your notebook is 100% reproducible and rule-compliant?"**
   * *"All seeds (`SEED=42`), tokenizer/transformer versions, pinned Hugging Face revisions, OSI licenses, and SHA-256 dataset/submission hashes are logged in `manifest.json` (`build_manifest`), secrets are loaded solely via `.env` and deep-scanned across notebook JSON/outputs/bundles (`scan_notebook` + `scan_bundle_members`), and Cell 9 fails closed unless schema, secret, and determinism gates all pass."*

6. **"If you had 24 more hours, what would you add next?"**
   * *"We deliberately cut high-runtime steps for the 7-hour window—specifically domain-adaptive continued pretraining (DAPT), teacher logit distillation (`distill_loss`), full multi-seed bagging, and selective expensive-tier cascade routing (`route` / `tune_route`) on the lowest-margin 5–8% of records."*
