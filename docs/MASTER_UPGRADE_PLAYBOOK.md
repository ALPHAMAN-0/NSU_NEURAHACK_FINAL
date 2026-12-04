# MASTER UPGRADE PLAYBOOK
### A reusable, end-to-end system for closing accuracy gaps in data-limited, synthetic-eval competitions
**Version 2.0 — consolidated edition**
Distilled from a real 0.917 → 0.975+ gap analysis (ScamShield BD, NSUCEC NeuraHack 2026).
Domain-agnostic core + modality appendices + a fully worked case study.

---

## How to use this document

| Situation | Read |
|---|---|
| New competition, day 0 | §1 Laws → §2 Intake → §3 Diagnosis → §4 Validation |
| Stuck at a plateau | §3 Diagnosis worksheet → §17 Error taxonomy → §16 Ablation order |
| Building the data engine | §5 (all) + §20.6 generation client |
| Model/recipe decisions | §6–§9 |
| Output has rules/structure | §10 |
| Confidence is scored | §11 |
| Runtime/compute planning | §14 |
| Submission deadline | §15 + §21 checklists |
| Need code now | §20 Code Library |
| Worked example | §22 Case study |

**Golden rule of ordering:** fix *information loss*, *spec fidelity*, and *validation* before
touching architecture. Capacity buys 0.5–1 point; a destroyed signal costs 3–6.

---

# PART I — FOUNDATIONS

## 1. The Eight Laws

1. **Spec fidelity beats model capacity.**
   If an authoritative annotation/labeling specification exists, keep it *verbatim* in the loop.
   Every paraphrase into your own rules loses information the grader still has.

2. **Validation fidelity beats everything.**
   If your validation set does not mirror the hidden distribution, every hyperparameter you tune
   is fitted to noise. Rebuild validation *first*.

3. **Match the generator, not your idea of the task.**
   Synthetic eval data was produced by *some* process. Your training data must match that
   process's style, edge cases, tie-breaks, and artifacts — not your reconstruction of it.

4. **Find the information-destroying constant.**
   Every pipeline has one hardcoded limit that silently discards the decisive signal:
   max length, resolution, sample rate, feature cap, top-k, truncation rule. Hunt it first.

5. **Train/serve symmetry.**
   Any transform applied at inference must appear in training, and vice versa. Asymmetry produces
   a silent, systematic, public≈private gap.

6. **Coverage before volume.**
   Enumerate the cross-product of decision-relevant axes and fill cells. Blind sampling leaves
   holes that hidden slices target precisely.

7. **Never let evaluation data enter a `fit()`.**
   Not the vocabulary, not the scaler, not the thresholds, not the calibrator, not the segmenter.
   Assert it in code.

8. **Constrain what you know; learn what you don't.**
   Hard rules from the spec belong in the decoder, not in the loss. Free capacity spent
   re-learning a known rule is capacity wasted.

---

## 2. Day-0 Intake Checklist

Do this before writing any model code. Budget 2–4 hours. It pays for itself ten times over.

- [ ] **Metric**: write the exact optimization target. Macro vs micro? Per-task weights?
      Calibration term (Brier / NLL / ECE)? Robustness slices scored separately? Tie-breakers?
- [ ] **Spec**: read the annotation guide end to end. Extract into a machine-readable file:
      - hard constraints ("class X always has field Y = Z")
      - priority / tie-break ladders
      - explicit counter-examples ("A with B is class 1, not 2")
      - "about vs. doing" distinctions (quoted/reported content ≠ enacted content)
      - ambiguity list (things the prose does *not* resolve → must be mined from the seed data)
- [ ] **Data description**: list every hidden slice named (domain shift, novel scenarios,
      adversarial/noisy, unknown priors, longer registers, unseen entities).
- [ ] **Seed size**: if labeled data is tens–hundreds of rows, your problem is
      *data generation + validation*, not architecture. Plan accordingly.
- [ ] **Constant audit**: list every hard limit in the baseline. Each is a suspect (§6).
- [ ] **Compute budget**: sessions × hours × devices − inference − preprocessing − 30% buffer.
- [ ] **Rules**: permitted / must-declare / disqualifying. Write the compliance checklist now (§15).
- [ ] **Ablation infrastructure**: one-command run, fixed seeds, one scalar selection metric,
      append-only results log, decision log (§16.3).
- [ ] **Timeline**: work backwards from the deadline. Reserve the last 20% for packaging,
      verification, and a clean re-run.

---

## 3. Diagnosis Worksheet

Interpret your current score correctly before spending compute.

| Observation | Diagnosis | Primary action |
|---|---|---|
| Public ≈ Private, both mediocre | **Systematic generalization gap** | Spec fidelity, coverage, context limits, train/serve symmetry |
| Public ≫ Private | Overfitting the probe / leakage in validation | Rebuild validation, nested CV, cut LB probes |
| Both very low | Wrong objective, wrong decoding, or spec misread | Re-read metric + spec; audit decoder end to end |
| One sub-task drags the composite | Constraint/decoding problem, not representation | Hard constraints + per-task thresholds |
| Good mean, bad on one slice | Coverage hole on that axis | Enumerate + fill that coverage cell |
| Confidence term weak | Calibration fitted on the wrong distribution | OOF calibration on real-ish data (§11) |
| Score jumps around between seeds | High variance, under-ensembled | Multi-seed + EMA/SWA + logit averaging |
| Long inputs fail, short inputs fine | Information-destroying constant | §6 truncation audit |
| Clean inputs fine, noisy inputs fail | Representation fragility + view mismatch | §7 |

**Discipline:** never add capacity until systematic causes are eliminated.

### 3.1 Gap attribution template

Before implementing anything, write down a hypothesis for where the points are:

| Lever | Est. gain | Effort | Risk | Evidence for the hypothesis |
|---|---|---|---|---|
| … | +0.0XX | S/M/L | none/low/med | (slice metric, code defect, spec clause) |

Estimates **overlap** — never sum them naively. Use the table to *order work*, not to promise scores.

---

# PART II — THE SYSTEM

## 4. Validation Architecture (build this first)

### 4.1 The validation stack

Build a *stack*, not a split. Each suite answers a different question.

| Suite | Size | Source | Never trained on | Answers |
|---|---|---|---|---|
| **GOLD** | 300–1500 | Team-authored from the spec, stratified over every decision axis | ✅ | "Do we actually solve the task?" |
| **SEED-HOLDOUT** | 20–35% of seed | Provided labeled seed, never augmented | ✅ | "Real-distribution smoke test" |
| **OOD-X** | 1000–5000 | Different generator / different author / different model family | ✅ | "Novel scenarios" |
| **ADV** | GOLD × corruptions | Derived from GOLD | ✅ | "Robustness degradation curve" |
| **LONG / SHIFT** | 200–600 | Long inputs, formal registers, late decisive signal | ✅ | "Domain shift" |
| **NOVEL-ENTITY** | 200–500 | Entities absent from training | ✅ | "Entity generalization" |
| **L1GO** | — | Leave-one-generator-out | ✅ | "Artifact dependence" |

### 4.2 GOLD authoring protocol

The highest-ROI human labor in the whole project. 4–8 person-hours.

1. **Do not open the eval set** while authoring. Write from the spec only.
2. Stratify: every `class × register/style × language × corruption level` cell gets ≥ 5 rows.
3. For every spec counter-example, author **a matched pair** (positive + boundary twin).
4. Two authors label independently; a third adjudicates disagreements. Log every disagreement —
   those are the spec's genuine ambiguities and your highest-value training targets.
5. Freeze GOLD. Version it. Hash it. Never let it into training or augmentation.
6. Author a second, smaller **GOLD-2** later, *after* seeing model errors, to detect GOLD overfit.

### 4.3 Leakage control (non-negotiable)

- [ ] **Group-disjoint splits** by base/origin id — never random splits when augmentations share a base.
- [ ] **Full-corpus** near-dup pruning between train and every val suite (MinHash/SimHash, §20.7).
      Not a prefix of the corpus. The whole thing.
- [ ] Augmentations of a held-out seed row must not appear anywhere in the training pool,
      including "background" pools.
- [ ] Different generator seed **and** different entity families **and** different authoring model
      for OOD-X.
- [ ] Assert: `set(train_group_ids) ∩ set(val_group_ids) == ∅`.

### 4.4 Out-of-fold discipline

Every downstream fitted object must be OOF:

- blend weights
- stacker / meta-model
- per-class / per-task thresholds
- temperature / isotonic / correctness calibrator
- decoder gates and bonuses

**The classic silent bug:** fit a stacker on half the val set, then evaluate it on *all* of it.
The reported number is inflated and every decision downstream inherits the inflation.

```
for fold in KFold(val_pool, k=5, groups=base_id):
    fit downstream object on val_pool[~fold]
    predict on val_pool[fold]
collect OOF predictions → evaluate → this is your honest number
refit on full val_pool only for the final test-time object
```

### 4.5 Selection protocol

- Define **one scalar predicted composite** over the stack, weighted by your best guess at the
  real metric. Every decision uses that number.
- Log per-slice metrics alongside it — a change that raises the mean but destroys a slice is
  usually a bad change.
- Budget **≤ 10–15 leaderboard probes** total, each tied to a pre-written hypothesis (§16.4).

---

## 5. Data Engine

### 5.1 Coverage matrix (the core artifact)

Write the cross-product of every decision-relevant axis and set a **minimum count per cell**.

| Axis | Example values |
|---|---|
| class | all classes |
| subtype | 20–40 **per class** (this is what "novel scenarios" attacks) |
| tactic/attribute set | all spec-consistent combinations |
| claimed entity | 60 real + 60 fictional + **no entity** (absence must be represented) |
| register/channel | sms, chat, group chat, formal email, casual email, call transcript, notice, IVR, push, portal, marketplace |
| language/style | formal, informal, transliterated, code-switched, mixed-script |
| length | minimal → typical → long → extreme |
| structure | 1 part … N parts; **position of decisive signal ∈ 1..N** |
| corruption | none / light / medium / heavy, composed |
| hard-negative flag | boundary twin present |
| degenerate | noise-only / empty / trivial (usually mapped to the null class) |

**Target:** every `(class × register × language × corruption)` cell ≥ 300 rows.
Fill cells deliberately; do not sample blindly and hope.

### 5.2 Subtype expansion

Classes are easy; subtypes are hard. Enumerate 20–40 distinct *stories* per class. Write them as a
declarative bank so the generator can compose them with entities, registers, and tactics.

### 5.3 Hard-negative contrast bank

Boundaries are learned from **pairs**, not from more positives.

For every spec rule and counter-example, author:
- a positive that satisfies the rule
- a **near-identical negative** that fails it by one clause
- a "about vs. doing" twin (reported/quoted/warned-about content)
- a benign version containing the same keywords

Put pairs **in the same batch** and add a supervised-contrastive or pairwise-margin term (§8.4).

### 5.4 Generation mix

| Source | Share | Purpose |
|---|---|---|
| Compositional grammar (programmatic) | 40–60% | volume, exact coverage, free aux labels |
| Strong-model authoring (few-shot from seed) | 20–25% | style fidelity, lexical diversity |
| Paraphrase / back-translation / style transfer | 15–20% | surface diversity, cross-lingual coverage |
| Human-authored | 3–5% | boundaries, GOLD, spec ambiguities |
| Public external corpora (auxiliary objectives only) | 0–5% | pretraining robustness, not direct labels |

### 5.5 Quality gates (run every gate, every build)

1. **Teacher relabel** every row against the verbatim spec (§5.7). Log disagreement rate.
2. **Cross-model audit** on a stratified sample with a *different* model family.
3. **Constraint validator**: every spec hard rule checked programmatically.
4. **Near-dup removal** across train ∪ val ∪ seed (§20.7).
5. **Leakage guard**: OOD uses disjoint entities, subtypes, seeds, authoring models.
6. **Difficulty tagging**: baseline-score the corpus; upweight the misclassified ~20% ×2 later.
7. **Artifact audit** (§5.6).
8. **Manifest**: record counts per coverage cell, generator version, model ids, hashes.

### 5.6 Shortcut / artifact audit

Your generator has fingerprints. If a fixed identifier, amount, URL shape, or phrase perfectly
predicts a class in your synthetic data, the model learns *your artifact* instead of the concept.

Procedure:
1. Fit a cheap linear probe on the synthetic corpus.
2. Dump top-k discriminative features per class (§20.8).
3. Manually inspect. Every artifact → become a **randomized slot**.
4. Confirm with **leave-one-generator-out**: train on generator A, evaluate on generator B.
   A drop > 5 points means artifact dependence.
5. If you find yourself writing a "scrub artifacts" function for *validation*, that is proof the
   artifacts exist in *training*. Remove them at the source instead.

### 5.7 Teacher–student pipeline (highest leverage)

```
verbatim spec ──► strong teacher model ──► labels + rationale + evidence position
                                              │
                        ┌─────────────────────┼─────────────────────┐
                        ▼                     ▼                     ▼
                 relabel corpus        author new data       audit disagreements
                        │                     │                     │
                        └────────► student training ◄──────── hard-case bank
```

- Feed the **verbatim** spec. Do not summarize.
- Ask for structured output: label, auxiliary fields, **position of decisive evidence**, and the
  spec clause that decided it. The evidence position is free supervision for part-level models (§6.3).
- **Self-consistency**: 3 samples at low temperature, majority vote; keep vote margin as a
  per-row training weight.
- **Cross-model audit**: a second family relabels a stratified sample. Rows where both disagree
  with your generator are your highest-value hard cases.
- **Distill** into cheap students (§8.6). This captures teacher quality with zero inference-time
  API dependency — the safest, most reproducible deployment path.

Teacher prompt skeleton: §20.9.

### 5.8 Making generation fast (the throughput playbook)

Generation is usually the bottleneck people accept unnecessarily. Fix all four layers:

**Layer 1 — generate less**
- Templates are free and instant. Use the LLM only for what templates cannot do.
- **One call → k items.** Ask for 8–12 variants per response. Same latency, k× data.
- **One call → k labels.** Send 10–16 unlabeled rows per call for relabeling.
- **Coverage-driven**: only call the API for cells below quota.

**Layer 2 — call faster**
- Async concurrency 32–64 in flight, not a sequential loop.
- Two tiers: **fast/cheap model for bulk**, **strong model for audit + hard cases only**.
- Structured output / JSON schema → zero parse failures, zero wasted retries.
- Cap output tokens. No long reasoning for bulk.
- Exponential backoff + jitter, per-request timeout, circuit breaker.

**Layer 3 — never lose work**
- Append-only JSONL, write each result immediately.
- `done_ids` set → resume after crash.
- Prompt-hash cache → skip identical calls across runs.
- Live token/$ counter with a hard stop.

**Layer 4 — move it off the critical path**
- Generation is an **authoring-time** activity. Generate once over days; never regenerate per run.
- Version + hash the corpus; ship it as data.
- `REGENERATE=False` default; `True` runs the full path.
- **Compliance pattern** (when rules require programmatic API use by the notebook):
  1. ship the generation scripts,
  2. include a small **live demo generation** in the notebook (~50–200 rows, seconds, pennies)
     that exercises the identical code path,
  3. declare in README: bulk corpus pre-generated with the shipped script, model ids, dates,
     token counts, cost; cached for runtime; fully reproducible via the flag.
- Optional: **local inference with continuous batching** (vLLM + a permissively-licensed 4–8B
  instruct model) for bulk. No rate limits, no cost, fully offline-reproducible.

Client implementation: §20.6.

### 5.9 Rate-limit math

```
rows_per_min ≈ min(RPM, TPM / tokens_per_call) × rows_per_call
```
Concurrency above the rate limit buys nothing. Compute this before choosing a semaphore size.

---

## 6. Representation & Context

### 6.1 The destroying-constant audit

For each hardcoded limit, answer: **does the decisive signal fit inside it?**

| Modality | Constant to audit |
|---|---|
| Text | max sequence length, tokenizer truncation side |
| Vision | input resolution, crop strategy, patch size |
| Tabular | feature cap, category cardinality cap, tree depth |
| Audio | sample rate, clip length, frame hop |
| Time series | lookback window, horizon, resampling |
| Retrieval | chunk size, top-k, rerank cutoff |

**Measure**, don't guess: compute the distribution of *where the decisive evidence lives*
(turn index, character offset, frame, timestamp) on GOLD, and check what fraction survives
your limit.

### 6.2 Truncation strategies (text/general sequence)

Replace head-only truncation with:
- **head + tail** (first H + last L−H) — decisive content is often late
- **salience selection** — always keep first and last parts; fill remaining budget by cue density
- **sliding window + pool** — encode overlapping windows, max/attention-pool the logits
- **per-part encoding** — never truncate; encode parts and aggregate (§6.3)

### 6.3 Part-level / multiple-instance modeling

When the input is a bag of parts (turns, sentences, patches, frames, windows):

```
encode each part → attention-pool over parts → classify the whole
                 ↘ auxiliary head: per-part evidence (free label from generator/teacher)
```

This directly targets "the decisive signal may appear anywhere" and gives interpretable
"which part triggered it" output — valuable for notebook-review criteria.
Implementation: §20.2.

### 6.4 Bucketing (what pays for the larger context)

Sort by length, batch homogeneously, pad to bucket. Typically **2–4× throughput**, which is
exactly the budget you need to raise the context limit. Never fixed-length-pad a corpus that is
80% short inputs. Implementation: §20.10.

### 6.5 Tokenizer / featurizer coverage

Poor coverage inflates sequence length and destroys rare-but-decisive tokens.
- Measure tokens-per-record on your actual domain vs. the pretraining domain.
- Options: vocabulary extension (**fit on train only**) + embedding resize with subword-average
  warm start; or a byte/character-level model; or a domain-specialist encoder.

### 6.6 Domain-adaptive continued pretraining (DAPT)

MLM / denoising continued pretraining on **train-side** unlabeled text (your synthetic corpus +
declared public corpora). Cheap, legal, and effective when the domain differs from pretraining.
Budget it offline if the session cannot hold it (§14).

---

## 7. Robustness & Train/Serve Symmetry

### 7.1 Symmetry rule

Enumerate every view/transform used at inference. Train on the **same mixture**.
A common silent bug: train on raw, infer on canonicalized. The model never sees the distribution
it is asked to predict on.

Recommended mixture (tune on GOLD):
```
{"raw": 0.40, "canonical_light": 0.35, "canonical_aggressive": 0.25}
```

### 7.2 Consistency regularization

Same training item, two views, one batch, KL between the two output distributions.
Free robustness, entirely train-side, unambiguously legal. §20.5.

### 7.3 Corruption taxonomy

Implement **every** corruption named in the data description, and **compose** them.
Match the severity distribution — do not train mostly-clean.

Generic text taxonomy (adapt per modality):
character insertion / deletion / substitution / repetition · missing or irregular separators ·
random casing · decorative symbols · Unicode lookalikes · zero-width characters ·
deliberate misspelling of decisive tokens · defang/re-fang variation ·
degenerate meaningless strings.

Severity mixture recommendation: `[none .30, light .25, medium .28, heavy .17]`.
Implementation: §20.3.

### 7.4 Canonicalization + learned repair

- Light: Unicode normalize, strip invisibles, map confusables, normalize digits, un-defang,
  collapse extreme repeats.
- Aggressive: de-leetspeak, dictionary/byte-LM **re-segmentation** of separator-stripped tokens,
  domain lexicon repair.
- **All learned repair components fit on TRAIN ONLY.** §20.4.

### 7.5 Corruption-invariant path

Add one model whose representation is inherently robust to your corruption class:
byte/char-level encoder, char n-gram linear model, multi-scale/augmentation-heavy branch,
rank/quantile features. This is diversity that *matters*, not another copy of the same model.

### 7.6 Optional denoiser

Seq2seq trained on `(corrupted, clean)` pairs from your own corpus. Route only high-corruption
inputs to it (estimate corruption from confusable ratio, invisible count, dictionary hit rate).

### 7.7 Test-time augmentation

Deterministic views at inference, averaged. No learning involved → legal.
Cost-control by routing only uncertain items (§13.3).

### 7.8 Weight/embedding perturbation

Adversarial weight perturbation (AWP) or embedding FGM during fine-tuning improves robustness
slices measurably. §20.5.

---

## 8. Training Recipe

### 8.1 Defaults that generalize

| Component | Default |
|---|---|
| Optimizer | AdamW, β=(0.9, 0.98), wd 0.01 |
| LR schedule | linear warmup 5–8% → cosine decay |
| Layer-wise LR decay | 0.90–0.95 (large models), 0.95 (base) |
| Precision | fp16/bf16 autocast |
| Grad checkpointing | only if memory-bound |
| Effective batch | 32–96 (encoder), 16–32 (large) |
| Epochs | 2–4 on large synthetic corpora; early-stop on GOLD composite |
| EMA | decay 0.999 |
| SWA | average last 30% of steps |
| Seeds | ≥ 3 for the two best architectures |
| Label smoothing | 0.03–0.05 on the main head |
| Rare multi-label heads | focal γ=1.5 or class-balanced pos-weight |
| Dropout | 0.1–0.2 on heads |
| Pooling | CLS+mean concat, or attention pooling |

### 8.2 Loss composition (multi-task template)

```
L = 1.0 * CE_main            (class-balanced / logit-adjusted, smoothed)
  + 0.6 * BCE_aux_multilabel (focal, pos-weighted)
  + 0.6 * CE_aux_categorical
  + 0.4 * BCE_evidence_atoms
  + 0.3 * KL(view_A || view_B)          # §7.2
  + 0.2 * R-Drop KL                     # two dropout passes
  + 0.3 * BCE(part_evidence)            # §6.3
  + 0.1 * SupCon(main label) on hard-negative pairs
```
Tune the weights coarsely on GOLD; they are not sensitive to 2× changes.

### 8.3 Auxiliary free-label heads

Your generator knows things the annotation does not: corruption level, style, register, part count,
position of decisive evidence, source template. Predict them as auxiliary tasks.
Benefits: strong regularization, better representations, and **routing signals at inference**.

### 8.4 Contrastive / pairwise term

Hard-negative pairs in the same batch + supervised contrastive or pairwise margin on the
decision boundary. This is where boundary accuracy comes from.

### 8.5 Prior robustness (unknown test priors)

If the target class distribution is undisclosed or stated to differ:
- train with **balanced softmax / logit adjustment**: `logits + τ·log(train_prior)`, τ≈1.0
- at inference **remove the prior**: use raw logits → prior-agnostic argmax (macro-optimal)
- tune per-class thresholds for the actual metric on GOLD
- ❌ do **not** estimate target priors from your own predictions and correct for them —
  that is domain adaptation on the eval set.

### 8.6 Distillation

Train the student on teacher soft labels over the large synthetic corpus:
```
L = α * KL(student || teacher_soft, T=2.0) * T²
  + (1-α) * CE(student, hard_label)
```
α ≈ 0.7 for clean teacher labels, 0.4 when teacher agreement is low. Weight per-row by teacher
vote margin. This is how you deploy teacher quality inside a reproducible, offline notebook.

### 8.7 Ensembling

- ≥ 3 seeds × 2 best architectures + 1 long-context + 1 domain-specialist + 1 corruption-invariant
  + 1 cheap linear/GBM family.
- **Average temperature-normalized logits**, not raw probabilities.
- Per-task weights fit **out-of-fold** on GOLD + OOD.
- Diversity comes from **different tokenization, pretraining, and objectives** — not another
  model from the same family.
- Snapshot/SWA averaging: near-free variance reduction.

---

## 9. Model Zoo Template

Choose by role, not by leaderboard. Verify licenses at download; pin revisions.

| Role | What to look for | License posture |
|---|---|---|
| Primary discriminative encoder | strong multilingual/domain base, permissive | MIT / Apache-2.0 / BSD |
| Long-context specialist | context ≥ 4× your median need | permissive |
| Efficient long-context | base-sized with modern positional scheme | permissive |
| Domain/language specialist | pretraining covers your domain & transliteration | permissive |
| Corruption-invariant | byte/char-level or char n-gram | permissive |
| High-capacity teacher | strong instruct model, structured output | permissive for weights; API declared |
| Cheap structured family | TF-IDF/hashing + linear + GBM on engineered features | permissive |

**Rules of thumb**
- Prefer OSI-approved licenses for anything in the model path.
- Non-commercial weights break "commercial-friendly" declarations.
- Pin the exact revision hash and record it in the manifest.
- Verify the license text yourself; model cards are sometimes wrong.

---

## 10. Structured Decoding & Constraints

When outputs have rules, this is usually the cheapest large gain.

### 10.1 Procedure

1. **Mine the seed data first.** Cross-tabulate every output field against every other.
   The data resolves what the prose leaves ambiguous. Write the discovered conventions down.
2. **List every hard constraint** from the spec. Enforce deterministically post-hoc.
3. **Implement the priority ladder** as evidence-gated overrides, not free-form argmax.
4. **Learn soft co-occurrence priors** between output fields from the large teacher-labeled corpus;
   apply as log-priors, **not hard masks** (over-constraining punishes novel scenarios).
5. **Tune gates/bonuses/thresholds on GOLD**, per task, respecting the actual metric.
6. **Validate every emitted row** against the constraint set before writing the submission.

### 10.2 Soft priority ladder (pattern)

```
logits = log(p_class)
for each class c in ladder order:
    evidence_c = max(relevant evidence atoms)
    logits[c] += bonus * clip((evidence_c - gate_c) / (1 - gate_c), 0, 1)
apply hard overrides for degenerate/reported cases
enforce hard field constraints
```
Bonuses and gates are tuned on GOLD. Never grid-search them on self-generated validation alone.
Implementation: §20.11.

---

## 11. Calibration (when confidence is scored)

### 11.1 Requirements

- Fit on **out-of-fold predictions only**. Never on rows used to tune upstream components.
- Never derive the correctness target from a decoder that was itself tuned on the same rows.
- Report **Brier, NLL, ECE-15** on an untouched split. Put the numbers in the notebook.

### 11.2 Method

```
temperature scaling (on OOF logits)
   → isotonic on max-prob  ─┐
   → correctness model      ─┴→ learned blend → clip to [1e-3, 1-1e-3]
```

Correctness-model features:
max prob · top-2 margin · entropy · **inter-model agreement mean/std** · **view disagreement** ·
corruption estimate · length bucket · novel-entity flag · constraint-consistency flag ·
auxiliary-head confidence.

These are exactly the axes where the model will be wrong on the hidden set, so the calibrator
can learn to be humble there.

### 11.3 Anti-patterns

- Arbitrary clamps and magic shrinkage constants (`0.9*p + 0.1*prior`, `clip(.05,.98)`).
  Learn the blend; drop the clamps.
- Fitting on synthetic-only correctness → systematic overconfidence on the real distribution.
- Fitting the calibrator on the same half used to accept the stacker.

Implementation: §20.12.

---

## 12. Unknown Priors — quick reference

| Do | Don't |
|---|---|
| Balanced sampling / class-balanced loss | Assume seed priors match target |
| Logit adjustment during training, removed at inference | Estimate target priors from your predictions |
| Per-class macro-F1 thresholds tuned on GOLD | Global argmax with heavy prior bias |
| Report per-class recall on GOLD | Report only accuracy |

---

## 13. Inference Engineering

### 13.1 Throughput levers (ordered by typical payoff)

1. **Length/size bucketing + dynamic batching** — 2–4×
2. **Cascade routing** — 3–5× on the expensive models
3. **Exact-duplicate caching** by content hash — 5–15% of rows free
4. Mixed precision + efficient attention kernels appropriate to your GPU generation
5. Compiler / export runtime with a permissive license
6. Manual multi-device sharding — ~2×
7. Quantize the cheap CPU tier
8. **Single-pass feature extraction** — grep for the same expensive parse called 2–3× per row

### 13.2 Preprocessing is not free

Pure-Python preprocessing over a large eval set can rival GPU time.
Cache it, compile regexes, multiprocess it, and **measure it separately**.

### 13.3 Cascade router

```
item
 ├─ duplicate cache hit → reuse
 ├─ cheap tier (linear + small encoder, short context)
 │     high margin AND model agreement AND constraints consistent → emit   (~80–88%)
 └─ else → full ensemble, long context, multi-view TTA
       margin ≥ τ_mid → emit                                               (~10–17%)
       else → expensive tier (large model / API), same constrained decoder  (~2–5%)
```
Tune `τ_hi`, `τ_mid` on GOLD to hit a target escalation rate. Log the rate and cost.
Implementation: §20.13.

### 13.4 Operational metrics to log

Average latency · P95 latency · throughput (rows/s) · peak memory per device ·
escalation rate · API cost. Often a separately scored deliverable.

---

## 14. Compute Budgeting & Runtime Estimation

### 14.1 The estimation method (use this, not guesses)

```
1. Run the exact pipeline on 2,000 rows. Time each stage separately.
2. T_full ≈ T_2000 × (N_full / 2000) × 1.25      # I/O, tokenizer, GC overhead
3. Training ≈ inference_cost × epochs × 3        # fwd+bwd ≈ 3× fwd
4. Sanity floor:
     FLOPs/sample ≈ 2 × non_embedding_params × tokens_per_sample
     training ×3; divide by (0.20 × peak_device_FLOPS)
5. If (2) and (4) disagree by >2×, you have a bottleneck:
     padding, dataloader, Python preprocessing, disk. Find it before scaling.
```

### 14.2 Budget template

```
available  = sessions × hours_per_session × devices
reserve    = 30% buffer + full inference + preprocessing + packaging
trainable  = available − reserve
```
If the plan exceeds one session: **pretrain offline → attach checkpoints as a declared dataset →
notebook runs inference + a `RETRAIN=True` reproduction path.**

### 14.3 Reference numbers (2×T4 16GB, fp16, bucketed, ~140 tokens avg, 500k eval rows)

**Training, single device**

| Model class | 100k × 3 ep | 250k × 3 ep | 400k × 3 ep |
|---|---|---|---|
| Base encoder (~90M non-emb) | 30–45 min | 1.2–1.7 h | 2.0–2.6 h |
| Large encoder (~300M non-emb) | 1.5–2.2 h | 3.5–4.5 h | **6–8 h** ⚠️ |
| Domain/Indic base | 30–50 min | 1.3–1.8 h | 2.2–2.8 h |
| Byte/char model | 1.0–1.5 h | 2.5–3.5 h | 4–5 h |
| 0.6B decoder + LoRA @512 | 2.5–4 h (2 ep) | 6–9 h (2 ep) | not viable |
| 4B+ decoder + LoRA | offline only | — | — |
| Linear / GBM (CPU) | 5–15 min | 10–20 min | 15–30 min |

**Inference on 500k, single device**

| Component | Time |
|---|---|
| Base encoder | 20–35 min |
| Large encoder | 50–90 min |
| Byte/char model | 40–80 min |
| 0.6B decoder (full pass) | 3–5 h — cascade only |
| Linear/GBM (CPU) | 5–15 min |
| Preprocessing (simple) | 1–3 min |
| Preprocessing (multi-view + regex + repair) | **5–15 min** |
| 3-view TTA on 10% | +10–20% of one model pass |
| API cascade on 3–5% (batched) | 5–12 min |

**End-to-end wall clock**

| Config | Train (2 dev) | Infer | Other | Total |
|---|---|---|---|---|
| Baseline (30k rows, short fixed ctx) | 1.0–1.8 h | 1.2–2.0 h | 0.3 h | **2.5–4 h** |
| Lean upgrade (2 base × 2 seeds, 250k) | 2.5–3.5 h | 0.8–1.2 h | 0.5 h | **4–5.5 h** |
| Standard (+ large long-ctx 150k/2ep + specialist + byte, 400k) | 5–7 h | 1.5–2.5 h | 0.7 h | **7–10 h** |
| Max (+3 seeds + MIL + cascade) | 8–12 h | 2–3 h | 1 h | **11–16 h** ⚠️ split |
| DAPT add-on | +2 h (T4, 6k steps) or +1.5–2.5 h (A100, 30k steps) | — | — | add-on |

**Data generation**

| Method | Volume | Wall |
|---|---|---|
| Sequential, 1 row/call | 7k | 3–8 h |
| Sequential, 1 row/call | 100k | 2–5 days ❌ |
| Async 32–64, 10 rows/call | 100k | **30–90 min** |
| Async, batched | 400k | **2–5 h** |
| Teacher relabel, batch 12 | 400k | **1.5–3 h** |
| Local continuous batching, 4B, L4/A100 | 100k | 45–90 min |
| Human GOLD authoring | 600–1200 | **4–8 person-hours** |

⚠️ Fixed-length padding instead of bucketing multiplies GPU time by ~3–4×.
⚠️ A large encoder on 400k × 3 epochs does not fit a single T4 session — reduce epochs or subsample.

---

## 15. Compliance, Reproducibility & Packaging

Treat this as a **scored deliverable**, not paperwork.

### 15.1 Declaration checklist

- [ ] Every model: name, provider, **license**, **pinned revision**.
- [ ] Every dataset: source, license, purpose.
- [ ] Every API: provider, model id, purpose, **expected cost**, concurrency.
- [ ] Libraries + versions or install instructions.
- [ ] Methodology: preprocessing, training, inference, validation strategy.
- [ ] Seeds and reproduction instructions.
- [ ] API-dependent steps and model/version info.

### 15.2 Hard guardrails

- [ ] Keys in `.env` only. Restricted, spend-capped, revoked after.
- [ ] **Ship the code you declare.** Declared-but-missing generation scripts are a verification failure.
- [ ] API calls made programmatically by the notebook (with the cached-corpus pattern, §5.8).
- [ ] `FitGuard` assertion: no eval text reaches any `.fit()` (§20.1).
- [ ] No manual/hardcoded predictions. Confidence comes from a fitted model.
- [ ] No pseudo-labeling, self-training, label propagation, clustering-based labeling,
      or domain adaptation on the eval set.
- [ ] No vocabulary/scaler/threshold/calibrator fitting on eval data.

### 15.3 Notebook must print

Per-slice metrics · confusion matrix · robustness degradation curve · calibration metrics
(Brier/NLL/ECE) · latency (avg + P95) · throughput · peak memory · escalation rate · cost.
These map 1:1 onto typical notebook-review criteria.

### 15.4 Package

Exactly the required files, named exactly as specified. Include a run manifest (§20.14) with
corpus hashes, model revisions, seeds, and stage timings.

---

## 16. Ablation Discipline

### 16.1 Rules

- **One change at a time.** One scalar selection metric. Log everything.
- Order by **(expected gain) / (effort × risk)** — not by how interesting it is.
- Keep a change only if the GOLD composite improves. Not a single slice. Not the leaderboard.
- Pre-register a hypothesis before each leaderboard probe.

### 16.2 Recommended order

| # | Change | Typical gain | Effort |
|---|---|---|---|
| 1 | Restore destroyed signal (context/resolution) | large | low |
| 2 | Train/serve view symmetry | large | low |
| 3 | Spec-faithful hard constraints + priority ladder | medium–large | low |
| 4 | Validation rebuild (GOLD + OOF) | indirect, unlocks everything | medium |
| 5 | Teacher relabel + artifact audit | medium–large | medium |
| 6 | Data engine scale + hard negatives | large | medium–high |
| 7 | Corruption robustness (views, consistency, invariant path, TTA) | medium | medium |
| 8 | Model diversity + seeds + EMA/SWA + recipe | small–medium | medium |
| 9 | Part-level MIL + aux heads + DAPT | small–medium | medium–high |
| 10 | Prior robustness + macro thresholds | small | low |
| 11 | Proper OOF calibration | small–medium | low |
| 12 | Optional expensive-tier cascade | small–medium | medium |
| — | Raw capacity increase | small | high |

### 16.3 Decision log template

```
| date | change | hypothesis | GOLD Δ | slice Δ | cost | keep? | note |
```

### 16.4 Probe pre-registration template

```
Hypothesis: <one sentence>
Change: <exact diff>
Predicted GOLD Δ: <number>
Predicted LB Δ: <number>
Decision rule: keep if GOLD Δ > X and no slice drops > Y
```

---

## 17. Error Taxonomy → Fix Map

| Symptom | Root cause | Fix |
|---|---|---|
| Late-signal inputs predicted null | truncation | §6.1–6.3 |
| Formal/long registers wrong | register coverage + truncation | §5.1, §6 |
| Noisy inputs collapse | subword fragility + view mismatch | §7 |
| Higher-priority class missed | ladder not enforced | §10 |
| Lower-priority class over-predicted | gates tuned on synthetic | §10, GOLD |
| Genuine notification flagged | warning-scope detection | §5.3 pairs + scope atom |
| Warning *about* the phenomenon flagged | reported-speech detection | dedicated aux head + pairs |
| Benign item with a link gets an action | missing hard constraint | §10 |
| Unseen entity → null | entity-artifact overfit | §5.6 + entity-disjoint val |
| Auxiliary labels under-predicted | thresholds tuned on synthetic | §10 + GOLD |
| Confidence overconfident on hard slices | synthetic-fit calibrator | §11 |
| Rare classes crushed | unknown target prior | §8.5 |
| Score varies wildly by seed | under-ensembled | §8.7 |

---

## 18. Anti-Patterns

- ❌ Bigger hyperparameter grids on a validation set you generated yourself.
- ❌ More copies of the same tiny seed instead of new diverse data.
- ❌ Another model from the same family/tokenizer/pretraining.
- ❌ Tuning constants against the public leaderboard.
- ❌ Adding parameters before auditing the truncation constant.
- ❌ Fitting a stacker/calibrator on data used to tune its inputs.
- ❌ Near-dup pruning against a prefix of the corpus.
- ❌ Random splits when augmentations share a base id.
- ❌ Fixed-length padding for a corpus that's mostly short inputs.
- ❌ Scrubbing artifacts in validation instead of removing them from training.
- ❌ Declaring resources you don't ship.
- ❌ Anything that touches eval data for fitting.

---

## 19. Modality Translation

| Concept | Text/NLP | Vision | Tabular | Audio | Time series | Retrieval |
|---|---|---|---|---|---|---|
| Destroying constant | max seq len | resolution / crop | feature & category caps | sample rate, clip len | lookback | chunk size, top-k |
| Late decisive signal | last turns | small object in frame | rare interaction | event near clip end | regime change | answer in deep chunk |
| Bag-of-parts MIL | turns/sentences | patches/tiles | grouped rows | frames | windows | chunks |
| Coverage axes | class×register×lang×noise | class×view×light×scale | segment×regime×missingness | speaker×channel×SNR | horizon×season×regime | query type×doc type |
| Corruption taxonomy | char/unicode/space | blur/jpeg/weather/occlusion | missingness/drift/units | codec/noise/clipping | gaps/outliers/resample | OCR noise/truncation |
| Invariant path | byte/char model | multi-scale aug branch | rank/quantile feats | spectrogram invariance | differencing/norm | hybrid sparse+dense |
| Bucketing | token length | aspect/resolution | — | clip duration | series length | doc length |
| Hard constraints | label↔field rules | exclusive classes | monotonicity, ranges | valid label sets | non-negativity, sums | citation required |
| Leakage risk | augmentation groups | near-dup / patient id | time/entity groups | speaker/recording id | temporal split | doc overlap |

---

# PART III — CODE LIBRARY

## 20. Drop-in modules

All modules are self-contained and domain-agnostic where possible. Adapt the marked constants.

### 20.1 `guard.py` — eval-data leakage assertion

```python
import hashlib

class FitGuard:
    """Wrap every estimator. Hard-fail if eval text reaches a .fit()."""
    EVAL_HASHES = None

    @classmethod
    def register_eval(cls, texts):
        cls.EVAL_HASHES = {hashlib.sha256(t.encode("utf-8")).hexdigest() for t in texts}

    @classmethod
    def check(cls, texts):
        if not cls.EVAL_HASHES:
            return
        for t in texts:
            h = hashlib.sha256(t.encode("utf-8")).hexdigest()
            assert h not in cls.EVAL_HASHES, "RULE VIOLATION: eval text reached a .fit() call"

# usage: FitGuard.register_eval(test_texts) once; call FitGuard.check(train_texts) before every fit
```

### 20.2 `longctx.py` + `mil.py` — context & part-level modeling

```python
# longctx.py
import re

PART_SEP = "|||"                      # ADAPT to your delimiter
_MARKER = re.compile(
    r"^\s*(?:\[[^\]\n]{1,32}\]|[A-Za-z][A-Za-z ._-]{0,20}\s*:|[ABSR]\s*:)\s*")

def split_parts(text):
    parts = [p.strip() for p in text.split(PART_SEP)]
    parts = [p for p in parts if p]
    return parts or [text]

def strip_marker(t):
    prev = None
    while prev != t:
        prev, t = t, _MARKER.sub("", t, count=1)
    return t.strip()

# ADAPT: cue lexicon for your task's decisive evidence
_CUE = re.compile(r"(otp|pin|password|credential|fee|pay|send|refund|click|link|install|"
                  r"join|claim|prize|won|gift|parcel|delivery|verify|suspend|block|"
                  r"salary|income|task|invest|double|deposit)", re.I)

def salience(t):
    return len(_CUE.findall(strip_marker(t)))

def head_tail_truncate(ids, max_len, head=128, sep_id=None):
    """ids: token ids WITHOUT special tokens."""
    if len(ids) <= max_len - 2:
        return ids
    tail = max_len - 2 - head - (sep_id is not None)
    mid = [sep_id] if sep_id is not None else []
    return ids[:head] + mid + ids[-tail:]

def select_parts(text, max_parts=12, keep_chars=1400):
    """Order-preserving salient selection; always keep first and last."""
    parts = split_parts(text)
    if len(parts) <= max_parts and sum(map(len, parts)) <= keep_chars:
        return parts
    order = sorted(range(len(parts)), key=lambda i: (-salience(parts[i]), i))
    keep, budget = {0, len(parts) - 1}, keep_chars
    for i in order:
        if len(keep) >= max_parts: break
        if budget - len(parts[i]) < 0: continue
        keep.add(i); budget -= len(parts[i])
    return [parts[i] for i in sorted(keep)]
```

```python
# mil.py
import torch, torch.nn as nn

def segment_softmax(scores, seg_idx, n_seg):
    mx = torch.full((n_seg,), -1e9, device=scores.device)
    mx = mx.scatter_reduce(0, seg_idx, scores, reduce="amax", include_self=True)
    e = torch.exp(scores - mx[seg_idx])
    Z = torch.zeros(n_seg, device=scores.device).index_add_(0, seg_idx, e)
    return e / (Z[seg_idx] + 1e-9)

class PartMIL(nn.Module):
    """Encode each part; attend; classify the whole.
    Supervise part evidence with generator/teacher `trigger_part` (free label)."""
    def __init__(self, encoder, hid, n_main=6, n_aux_multi=6, n_aux_cat=6, n_atoms=16):
        super().__init__()
        self.enc = encoder
        self.att = nn.Sequential(nn.Linear(hid, 256), nn.Tanh(), nn.Linear(256, 1))
        self.part_ev = nn.Linear(hid, 1)
        self.drop = nn.Dropout(0.15)
        out = hid * 3
        self.main = nn.Linear(out, n_main)
        self.aux_multi = nn.Linear(out, n_aux_multi)
        self.aux_cat = nn.Linear(out, n_aux_cat)
        self.atoms = nn.Linear(out, n_atoms)

    def forward(self, ids, mask, seg_idx, n_whole):
        h = self.drop(self.enc(input_ids=ids, attention_mask=mask).last_hidden_state[:, 0])
        a = segment_softmax(self.att(h).squeeze(-1), seg_idx, n_whole)
        ctx = torch.zeros(n_whole, h.size(-1), device=h.device).index_add_(0, seg_idx, a[:, None] * h)
        mx = torch.full((n_whole, h.size(-1)), -1e9, device=h.device)
        mx = mx.scatter_reduce(0, seg_idx[:, None].expand_as(h), h, reduce="amax", include_self=True)
        last = torch.zeros(n_whole, dtype=torch.long, device=h.device)
        last.scatter_(0, seg_idx, torch.arange(h.size(0), device=h.device))
        z = torch.cat([ctx, mx, h[last]], -1)
        return dict(main=self.main(z), aux_multi=self.aux_multi(z), aux_cat=self.aux_cat(z),
                    atoms=self.atoms(z), part_logit=self.part_ev(h).squeeze(-1), attn=a)
```

### 20.3 `noise.py` — composed corruption engine

```python
import random, re

ZW    = ["\u200b", "\u200c", "\u200d", "\u2060", "\ufeff"]
HOMO  = {'a':'а','e':'е','o':'о','c':'с','p':'р','x':'х','y':'у','i':'і','s':'ѕ','j':'ј',
         'A':'А','B':'В','E':'Е','K':'К','M':'М','H':'Н','O':'О','P':'Р','C':'С','T':'Т','X':'Х'}
LEET  = {'o':'0','i':'1','l':'1','e':'3','a':'@','s':'$','t':'+','g':'9'}
DECO  = ["🎉","💰","✅","🔥","🎁","⚠️","📦","🏦","👉","💵","📲"]
SENSITIVE = ["otp","pin","password","credential","verify","claim","prize","parcel"]  # ADAPT

def _char_ops(s, rng, p):
    out = []
    for ch in s:
        r = rng.random()
        if   r < p*.30: continue
        elif r < p*.55: out += [ch, rng.choice("abcdefghijklmnopqrstuvwxyz")]
        elif r < p*.75: out.append(rng.choice("abcdefghijklmnopqrstuvwxyz"))
        elif r < p*.90: out.append(ch * rng.randint(2, 4))
        else:           out.append(ch)
    return "".join(out)

def _misspell(s, rng, p):
    for w in SENSITIVE:
        i = s.lower().find(w)
        if i >= 0 and rng.random() < p:
            s = s[:i] + _char_ops(s[i:i+len(w)], rng, .6) + s[i+len(w):]
    return s

def apply_noise(text, rng, level=2, kinds=None):
    """level 0=none 1=light 2=medium 3=heavy; corruptions compose."""
    if level == 0: return text
    p = {1:.03, 2:.08, 3:.16}[level]
    K = kinds or ["char","sens","space","case","homo","zw","deco","leet","defang"]
    s = text
    if "char" in K: s = _char_ops(s, rng, p)
    if "sens" in K: s = _misspell(s, rng, .35*level)
    if "space" in K:
        s = re.sub(r" ", lambda m: "" if rng.random()<p*2 else ("  " if rng.random()<.2 else " "), s)
    if "case" in K: s = "".join(c.upper() if rng.random()<p*2 else c.lower() for c in s)
    if "homo" in K: s = "".join(HOMO.get(c,c) if rng.random()<p*1.5 else c for c in s)
    if "zw"   in K: s = "".join(c + (rng.choice(ZW) if rng.random()<p else "") for c in s)
    if "leet" in K: s = "".join(LEET.get(c.lower(),c) if rng.random()<p*.8 else c for c in s)
    if "deco" in K and level>=2:
        for _ in range(rng.randint(1, level*2)):
            i = rng.randrange(len(s)+1); s = s[:i] + rng.choice(DECO) + s[i:]
    if "defang" in K and level>=2:
        s = s.replace("http","hxxp").replace(".", rng.choice(["[.]"," dot ","."]))
    return s

def noise_only(rng, lo=4, hi=40):
    return "".join(rng.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(rng.randint(lo,hi)))

# training severity mixture
def sample_level(rng):
    return rng.choices([0,1,2,3], weights=[.30,.25,.28,.17])[0]
```

### 20.4 `views.py` — canonicalization + train-only learned repair

```python
import re, math, unicodedata
from collections import Counter

_ZW = re.compile(r"[\u200b-\u200d\u2060\ufeff\u00ad]")
_CONF = str.maketrans({
 'а':'a','е':'e','о':'o','с':'c','р':'p','х':'x','у':'y','і':'i','ѕ':'s','ј':'j',
 'А':'A','В':'B','Е':'E','К':'K','М':'M','Н':'H','О':'O','Р':'P','С':'C','Т':'T','Х':'X',
 'α':'a','ο':'o','ρ':'p','τ':'t','υ':'u','ν':'v','κ':'k','ι':'i','ε':'e',
})
_DEFANG = [(r"hxxps?","http"), (r"\[\.\]","."), (r"\s+dot\s+","."),
           (r"\[\s*at\s*\]","@"), (r"\(\.\)",".")]
_LEET = str.maketrans({'0':'o','1':'i','3':'e','@':'a','$':'s','+':'t','9':'g'})

def canon_light(t):
    t = unicodedata.normalize("NFKC", t)
    t = _ZW.sub("", t).translate(_CONF)
    for a,b in _DEFANG: t = re.sub(a, b, t, flags=re.I)
    t = re.sub(r"(.)\1{3,}", r"\1\1", t)
    return re.sub(r"[ \t]{2,}", " ", t).strip()

class ViterbiRespace:
    """Re-insert missing separators. FIT ON TRAINING TEXT ONLY."""
    def __init__(self, maxlen=24): self.maxlen=maxlen; self.c=Counter(); self.N=0
    def fit(self, texts):
        for t in texts:
            for w in re.findall(r"[a-z]{2,}", canon_light(t).lower()):
                self.c[w]+=1; self.N+=1
        self.logp={w: math.log(n/self.N) for w,n in self.c.items()}
        self.unk=math.log(1.0/(self.N*10))-3.0
        return self
    def _cost(self,w): return self.logp.get(w, self.unk-1.2*(len(w)-1))
    def segment(self, tok):
        n=len(tok)
        if n<=3 or tok in self.logp: return tok
        best=[1e18]*(n+1); back=[0]*(n+1); best[0]=0
        for i in range(1,n+1):
            for j in range(max(0,i-self.maxlen), i):
                c=best[j]+self._cost(tok[j:i])
                if c<best[i]: best[i],back[i]=c,j
        out,i=[],n
        while i>0:
            j=back[i]; out.append(tok[j:i]); i=j
        return " ".join(reversed(out))
    def __call__(self,t):
        return re.sub(r"[A-Za-z]{6,}", lambda m: self.segment(m.group(0)), t)

def canon_aggr(t, respacer=None, lexicon=None):
    t = canon_light(t)
    t = re.sub(r"\b([A-Za-z]*\d[A-Za-z]*)\b",
               lambda m: m.group(0).translate(_LEET) if len(m.group(0))<=8 else m.group(0), t)
    if respacer is not None: t = respacer(t)
    if lexicon: t = " ".join(lexicon.get(w.lower(), w) for w in t.split())
    return t

VIEW_MIX = {"raw":0.40, "canon_light":0.35, "canon_aggr":0.25}

def make_view(t, rng, respacer=None, lexicon=None):
    v = rng.choices(list(VIEW_MIX), weights=list(VIEW_MIX.values()))[0]
    if v=="raw": return t
    if v=="canon_light": return canon_light(t)
    return canon_aggr(t, respacer, lexicon)
```

### 20.5 `losses.py` — robustness & balance

```python
import torch, torch.nn as nn, torch.nn.functional as F

def view_kl(la, lb, T=1.0):
    return F.kl_div(F.log_softmax(la/T,-1), F.softmax(lb/T,-1), reduction="batchmean") * T*T

def rdrop_kl(l1, l2):
    return 0.5*(view_kl(l1,l2) + view_kl(l2,l1))

def focal_bce(logits, targets, gamma=1.5, pos_weight=None):
    p = torch.sigmoid(logits)
    ce = F.binary_cross_entropy_with_logits(logits, targets, reduction="none", pos_weight=pos_weight)
    pt = p*targets + (1-p)*(1-targets)
    return (((1-pt)**gamma) * ce).mean()

def logit_adjust(logits, prior, tau=1.0, train=True):
    """Balanced softmax during training; remove prior at inference."""
    lp = torch.log(torch.as_tensor(prior, dtype=logits.dtype, device=logits.device).clamp_min(1e-8))
    return logits + tau*lp if train else logits

def distill_loss(student_logits, teacher_logits, hard_y, alpha=0.7, T=2.0):
    soft = F.kl_div(F.log_softmax(student_logits/T,-1),
                    F.softmax(teacher_logits/T,-1), reduction="batchmean") * T*T
    hard = F.cross_entropy(student_logits, hard_y)
    return alpha*soft + (1-alpha)*hard

class AWP:
    """Adversarial weight perturbation. Enable after warmup."""
    def __init__(self, model, eps=1e-3, start_epoch=1):
        self.model, self.eps, self.start = model, eps, start_epoch
        self.backup = {}
    def attack(self, epoch):
        if epoch < self.start: return
        for n,p in self.model.named_parameters():
            if p.requires_grad and p.grad is not None and "bias" not in n and "norm" not in n.lower():
                self.backup[n] = p.data.clone()
                norm = p.grad.norm() + 1e-8
                p.data.add_(self.eps * p.grad / norm)
    def restore(self):
        for n,p in self.model.named_parameters():
            if n in self.backup: p.data = self.backup[n]
        self.backup = {}

class EMA:
    def __init__(self, model, decay=0.999):
        self.decay = decay
        self.shadow = {k: v.detach().clone() for k,v in model.state_dict().items()}
    @torch.no_grad()
    def update(self, model):
        for k,v in model.state_dict().items():
            if v.dtype.is_floating_point:
                self.shadow[k].mul_(self.decay).add_(v.detach(), alpha=1-self.decay)
            else:
                self.shadow[k] = v.detach().clone()
    def copy_to(self, model): model.load_state_dict(self.shadow, strict=True)
```

### 20.6 `genclient.py` — fast, resumable, cached generation

```python
import asyncio, hashlib, json, os, random, time
import httpx

class GenClient:
    """Async, batched, resumable, cached, budget-capped generation client."""
    def __init__(self, url, key, model, out_path, concurrency=48, rpm=None,
                 max_retries=6, timeout=60, budget_usd=None, price_in=0.0, price_out=0.0):
        self.url, self.key, self.model = url, key, model
        self.out_path = out_path
        self.sem = asyncio.Semaphore(concurrency)
        self.rpm = rpm; self.max_retries = max_retries; self.timeout = timeout
        self.budget = budget_usd; self.pin = price_in; self.pout = price_out
        self.spent = 0.0; self.done = set(); self._lock = asyncio.Lock()
        self._fh = None
        if os.path.exists(out_path):
            with open(out_path, encoding="utf-8") as f:
                for ln in f:
                    try: self.done.add(json.loads(ln)["_key"])
                    except Exception: pass

    @staticmethod
    def key_of(model, payload, params):
        blob = json.dumps([model, payload, params], sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(blob.encode()).hexdigest()[:32]

    async def _post(self, client, body):
        for a in range(self.max_retries):
            try:
                r = await client.post(self.url, json=body,
                                      headers={"Authorization": f"Bearer {self.key}"},
                                      timeout=self.timeout)
                if r.status_code in (429, 500, 502, 503, 504):
                    raise httpx.HTTPError(f"retryable {r.status_code}")
                r.raise_for_status()
                return r.json()
            except Exception:
                if a == self.max_retries - 1: raise
                await asyncio.sleep(min(60, (2 ** a) + random.random()))

    async def _one(self, client, payload, params, rows_per_call):
        k = self.key_of(self.model, payload, params)
        if k in self.done: return None
        if self.budget is not None and self.spent >= self.budget: return None
        async with self.sem:
            body = {"model": self.model, "messages": payload, **params}
            js = await self._post(client, body)
            u = js.get("usage", {}) or {}
            async with self._lock:
                self.spent += (u.get("prompt_tokens",0)/1e6)*self.pin + \
                              (u.get("completion_tokens",0)/1e6)*self.pout
                rec = {"_key": k, "model": self.model, "ts": time.time(),
                       "content": js["choices"][0]["message"]["content"], "usage": u}
                self._fh.write(json.dumps(rec, ensure_ascii=False) + "\n"); self._fh.flush()
                self.done.add(k)
            if self.rpm: await asyncio.sleep(60.0 / self.rpm)
            return rec

    async def run(self, payloads, params):
        self._fh = open(self.out_path, "a", encoding="utf-8")
        limits = httpx.Limits(max_connections=128, max_keepalive_connections=64)
        async with httpx.AsyncClient(limits=limits) as client:
            tasks = [self._one(client, p, params, None) for p in payloads]
            for i in range(0, len(tasks), 512):
                await asyncio.gather(*tasks[i:i+512], return_exceptions=True)
                print(f"[gen] {min(i+512,len(tasks))}/{len(tasks)} spent=${self.spent:.2f}")
        self._fh.close()
```

**Usage pattern**
- Build payloads that each request **8–12 items** (authoring) or label **10–16 items** (relabel).
- Force JSON schema / structured output in `params`.
- Cap `max_tokens` aggressively for bulk.
- Parse `content` downstream into your corpus schema; run all quality gates (§5.5).

### 20.7 `dedup.py` — MinHash near-duplicate pruning

```python
import random, re
from collections import defaultdict

def shingles(text, k=5):
    s = re.sub(r"\s+", " ", text.lower())
    return {s[i:i+k] for i in range(max(1, len(s)-k+1))}

class MinHasher:
    def __init__(self, num_perm=64, seed=7):
        rng = random.Random(seed)
        self.a = [rng.randrange(1, 2**31-1) for _ in range(num_perm)]
        self.b = [rng.randrange(0, 2**31-1) for _ in range(num_perm)]
        self.P = (1 << 31) - 1
    def sig(self, sh):
        if not sh: return [0]*len(self.a)
        hs = [hash(x) & 0xffffffff for x in sh]
        return [min(((a*h+b) % self.P) for h in hs) for a,b in zip(self.a,self.b)]

def near_dup_mask(train_texts, cand_texts, thr=0.85, num_perm=64, bands=16):
    """True = keep. LSH-banded Jaccard estimate; O(n) practical."""
    mh = MinHasher(num_perm)
    rows = num_perm // bands
    buckets = defaultdict(set)
    for i, t in enumerate(train_texts):
        s = mh.sig(shingles(t))
        for b in range(bands):
            buckets[(b, tuple(s[b*rows:(b+1)*rows]))].add(i)
    train_sh = {}
    keep = []
    for t in cand_texts:
        s = mh.sig(shingles(t)); hit = set()
        for b in range(bands):
            hit |= buckets.get((b, tuple(s[b*rows:(b+1)*rows])), set())
        if not hit: keep.append(True); continue
        cs = shingles(t); dup = False
        for i in hit:
            if i not in train_sh: train_sh[i] = shingles(train_texts[i])
            ts = train_sh[i]
            j = len(cs & ts) / max(1, len(cs | ts))
            if j >= thr: dup = True; break
        keep.append(not dup)
    return keep
```

### 20.8 `audit.py` — shortcut / artifact audit

```python
import numpy as np

def shortcut_audit(vectorizer, clf, class_names, k=30):
    V = np.asarray(vectorizer.get_feature_names_out())
    report = {}
    for c in range(clf.coef_.shape[0]):
        top = V[np.argsort(clf.coef_[c])[-k:]]
        report[class_names[c]] = list(top)
        print(class_names[c], "→", list(top))
    return report
# Manually inspect. Every generator fingerprint becomes a randomized slot.
# Confirm with leave-one-generator-out: train on A, evaluate on B. Drop > 5 pts = artifact dependence.
```

### 20.9 `teacher.py` — verbatim-spec teacher prompt

```python
SYSTEM_TMPL = """You are the labeling engine for this dataset.
Apply the specification EXACTLY. Output only JSON.

=== SPECIFICATION (VERBATIM — DO NOT PARAPHRASE) ===
{SPEC_VERBATIM}
=== END SPECIFICATION ===

Field code definitions (calibrate against the few-shot examples):
{FIELD_CODES}

Rules of engagement:
- Classify the record AS A WHOLE. Decisive evidence may appear in any part.
- Structural markers are unreliable; do not assume a fixed role mapping.
- Reported / quoted / warned-about content is NOT enacted content.
- Degenerate / meaningless input maps to the null class with null auxiliary fields.
"""

USER_TMPL = """Label these {n} records. Return a JSON array of exactly {n} objects, in order:
{{"i": <int>, "label": <int>, "aux_multi": [<codes>] or ["NONE"], "aux_cat": <int>,
  "trigger_part": <int or -1>, "rule": "<which spec clause decided it>"}}

FEW-SHOT EXAMPLES (from the provided labeled seed):
{FEWSHOT}

RECORDS:
{PAYLOAD}
"""

# Run: 3 samples @ T=0.3, majority vote on label, keep vote margin as training weight.
# Audit: second model family on a stratified 3k sample; disagreements -> hard-case bank.
```

### 20.10 `bucket.py` — length-bucketed batching

```python
import numpy as np

def length_buckets(lengths, boundaries=(64,128,256,384,512,768,1024)):
    b = np.searchsorted(np.asarray(boundaries), np.asarray(lengths), side="right")
    return np.asarray(boundaries)[np.minimum(b, len(boundaries)-1)]

def bucket_batches(lengths, batch_tokens=8192, shuffle=True, seed=42):
    """Homogeneous batches padded to bucket; ~constant token budget per batch."""
    lengths = np.asarray(lengths)
    pad = length_buckets(lengths)
    order = np.argsort(pad, kind="stable")
    if shuffle:
        rng = np.random.default_rng(seed)
        # shuffle within bucket to preserve homogeneity but break label ordering
        for v in np.unique(pad):
            idx = order[pad[order] == v]
            rng.shuffle(idx)
            order[pad[order] == v] = idx
    batches, cur, cur_len = [], [], 0
    for i in order:
        L = int(pad[i])
        if cur and (len(cur)+1) * max(cur_len, L) > batch_tokens:
            batches.append(cur); cur, cur_len = [], 0
        cur.append(int(i)); cur_len = max(cur_len, L)
    if cur: batches.append(cur)
    if shuffle:
        np.random.default_rng(seed).shuffle(batches)
    return batches
```

### 20.11 `constraints.py` — spec-faithful constrained decoding

```python
import numpy as np

def priority_adjust(p_class, atoms, atom_names, gates, bonus=1.6, ladder=(1,2,4,3,5,0)):
    """Soft, evidence-gated priority ladder. Never forces a class on weak evidence."""
    a = {n: atoms[:, i] for i, n in enumerate(atom_names)}
    logits = np.log(np.clip(p_class, 1e-6, 1.0))
    evidence = {
        1: np.maximum.reduce([a.get("credential_request", np.zeros(len(atoms))),
                              a.get("mistaken_transfer", np.zeros(len(atoms))),
                              a.get("support_access",     np.zeros(len(atoms)))]),
        2: np.maximum(a.get("reward_bait", np.zeros(len(atoms))),
                      a.get("gift_fee",    np.zeros(len(atoms)))),
        4: a.get("delivery_claim", np.zeros(len(atoms))),
        3: a.get("income_scheme",  np.zeros(len(atoms))),
    }
    for c, e in evidence.items():
        g = gates.get(c, .55)
        logits[:, c] += bonus * np.clip((e - g) / max(1e-6, 1 - g), 0, 1)
    rep = a.get("reported_or_warning", np.zeros(len(atoms)))
    logits[:, 0] += 2.2 * (rep > .70)
    for c in (1,2,3,4): logits[:, c] -= 2.2 * (rep > .85)
    nz = a.get("degenerate", np.zeros(len(atoms))) > .70
    logits[nz] = -1e3; logits[nz, 0] = 0.0
    return logits

def decode(p_class, p_aux_multi, p_aux_cat, atoms, atom_names,
           aux_thr, cat_order, gates, bonus=1.6, null_classes=(0,5)):
    logits = priority_adjust(p_class, atoms, atom_names, gates, bonus)
    y = logits.argmax(1)

    null = np.isin(y, null_classes)
    aux = (p_aux_multi >= np.asarray(aux_thr)).astype(int)
    aux[null] = 0                                   # HARD: null classes ⇒ NONE
    need = (~null) & (aux.sum(1) == 0)              # HARD: non-null ⇒ ≥1 aux code
    if need.any():
        aux[need] = 0
        aux[need, np.argmax(p_aux_multi[need], 1)] = 1

    cat = np.zeros(len(y), dtype=int)               # HARD: null classes ⇒ cat 0
    idx = np.where(~null)[0]
    if len(idx):
        sub = p_aux_cat[idx][:, 1:]
        rank = np.asarray(cat_order, dtype=float)   # consequence ordering mined from seed
        cat[idx] = (sub * rank[None, :]).argmax(1) + 1
    return y, aux, cat

def validate_rows(y, aux, cat, null_classes=(0,5)):
    ok = np.ones(len(y), dtype=bool)
    null = np.isin(y, null_classes)
    ok &= ~(null & ((aux.sum(1) != 0) | (cat != 0)))
    ok &= ~(~null & (aux.sum(1) == 0))
    return ok                                       # assert ok.all() before writing submission
```

### 20.12 `calibrate.py` — OOF confidence

```python
import numpy as np, torch, torch.nn as nn
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression

def softmax(x):
    e = np.exp(x - x.max(1, keepdims=True)); return e / e.sum(1, keepdims=True)

class TempScaler:
    def fit(self, logits, y):
        L = torch.tensor(logits, dtype=torch.float32); Y = torch.tensor(y, dtype=torch.long)
        t = nn.Parameter(torch.ones(1))
        opt = torch.optim.LBFGS([t], lr=.05, max_iter=200)
        def cl():
            opt.zero_grad(); loss = nn.functional.cross_entropy(L/t, Y); loss.backward(); return loss
        opt.step(cl); self.T = float(t.detach().clamp(.05, 20)); return self
    def __call__(self, logits): return logits / self.T

def correctness_features(P, per_model_preds, meta):
    s = np.sort(P, 1)
    ent = -(np.clip(P,1e-9,1)*np.log(np.clip(P,1e-9,1))).sum(1)
    agree = np.stack([(pm == P.argmax(1)).astype(np.float32) for pm in per_model_preds], 1)
    third = s[:,-3] if P.shape[1] > 2 else np.zeros(len(P))
    return np.column_stack([s[:,-1], s[:,-1]-s[:,-2], third, ent,
                            agree.mean(1), agree.std(1), meta]).astype(np.float32)

def fit_confidence(logits_oof, y_oof, per_model_oof, meta_oof):
    ts = TempScaler().fit(logits_oof, y_oof)
    P = softmax(ts(logits_oof))
    X = correctness_features(P, per_model_oof, meta_oof)
    correct = (P.argmax(1) == y_oof).astype(int)
    iso = IsotonicRegression(out_of_bounds="clip").fit(P.max(1), correct)
    lr  = LogisticRegression(C=.5, max_iter=500).fit(X, correct)
    return ts, iso, lr

def predict_confidence(ts, iso, lr, logits, per_model, meta, w=.5):
    P = softmax(ts(logits))
    a = iso.predict(P.max(1))
    b = lr.predict_proba(correctness_features(P, per_model, meta))[:,1]
    return np.clip(w*a + (1-w)*b, 1e-3, 1-1e-3)

def calibration_report(conf, correct, bins=15):
    conf, correct = np.asarray(conf), np.asarray(correct).astype(float)
    brier = float(np.mean((conf-correct)**2))
    eps = 1e-7
    nll = float(-np.mean(correct*np.log(conf+eps) + (1-correct)*np.log(1-conf+eps)))
    edges = np.linspace(0,1,bins+1); ece = 0.0
    for i in range(bins):
        m = (conf>edges[i]) & (conf<=edges[i+1])
        if m.sum(): ece += m.mean()*abs(conf[m].mean()-correct[m].mean())
    return {"brier":brier, "nll":nll, "ece":float(ece), "acc":float(correct.mean())}
```

### 20.13 `router.py` — cascade

```python
import numpy as np

def route(p_cheap, preds_per_model, tau_hi=.92, tau_mid=.75, require_agree=True):
    """Return (emit_mask, escalate_full_mask, escalate_expensive_mask)."""
    s = np.sort(p_cheap, 1)
    margin = s[:,-1] - s[:,-2]
    agree = np.ones(len(p_cheap), dtype=bool)
    if require_agree and len(preds_per_model) > 1:
        base = preds_per_model[0]
        for pm in preds_per_model[1:]:
            agree &= (pm == base)
    emit = (s[:,-1] >= tau_hi) & (margin >= .5) & agree
    rest = ~emit
    full = rest & (s[:,-1] >= tau_mid)
    expensive = rest & ~full
    return emit, full, expensive
# Tune tau_hi / tau_mid on GOLD to hit a target escalation rate; log the rate and cost.
```

### 20.14 `manifest.py` — reproducibility manifest

```python
import hashlib, json, os, platform, subprocess, time

def file_hash(path, n=1<<20):
    h = hashlib.sha256()
    with open(path,"rb") as f:
        for chunk in iter(lambda: f.read(n), b""): h.update(chunk)
    return h.hexdigest()

def build_manifest(out_path, corpora, models, seeds, timings, extra=None):
    m = {
      "ts": time.time(),
      "python": platform.python_version(),
      "packages": subprocess.run(["pip","freeze"], capture_output=True, text=True).stdout.splitlines(),
      "seeds": seeds,
      "corpora": {os.path.basename(p): {"sha256": file_hash(p), "bytes": os.path.getsize(p)}
                  for p in corpora if os.path.exists(p)},
      "models": models,        # [{"name":..., "revision":..., "license":...}, ...]
      "stage_timings_sec": timings,
      "extra": extra or {},
    }
    with open(out_path,"w",encoding="utf-8") as f: json.dump(m,f,indent=2)
    return m
```

### 20.15 `oof.py` — honest downstream fitting harness

```python
import numpy as np
from sklearn.model_selection import StratifiedGroupKFold

def oof_predict(val_pool_y, groups, fit_predict, n_splits=5, seed=42):
    """fit_predict(train_idx, test_idx) -> predictions for test_idx.
    Returns honest OOF predictions for the entire validation pool."""
    sgk = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    oof = None
    dummy = np.zeros(len(val_pool_y))
    for tr, te in sgk.split(dummy, val_pool_y, groups):
        p = fit_predict(tr, te)
        if oof is None:
            oof = np.zeros((len(val_pool_y),) + p.shape[1:], dtype=p.dtype)
        oof[te] = p
    return oof
# Use for: stacker, calibrator, threshold search, decoder gate search.
# Refit on the full pool ONLY for the final test-time object.
```

### 20.16 `thresholds.py` — metric-aware threshold search

```python
import numpy as np
from sklearn.metrics import f1_score

def tune_multilabel_thresholds(P, Y, mask=None, grid=np.arange(.30,.71,.02), min_gain=.003):
    thr = np.full(P.shape[1], .5)
    sel = np.ones(len(P), dtype=bool) if mask is None else mask
    for j in range(P.shape[1]):
        best_t, best_f = .5, -1
        for t in grid:
            f = f1_score(Y[sel,j].astype(int), (P[sel,j]>=t).astype(int), zero_division=0)
            if f > best_f + min_gain: best_f, best_t = f, t
        thr[j] = best_t
    return thr

def tune_macro_thresholds(P, Y, n_classes, grid=np.arange(-.6,.61,.05)):
    """Per-class logit offsets maximizing macro-F1. Fit on GOLD / OOF only."""
    base = np.log(np.clip(P,1e-6,1)); off = np.zeros(n_classes)
    for c in range(n_classes):
        best, bo = -1, 0.0
        for o in grid:
            tmp = off.copy(); tmp[c] = o
            f = f1_score(Y, (base+tmp).argmax(1), average="macro", zero_division=0)
            if f > best: best, bo = f, o
        off[c] = bo
    return off
```

---

# PART IV — CHECKLISTS & CASE STUDY

## 21. Master Checklists

### 21.1 Defect hunt (run against any existing baseline)

- [ ] Shared `MAX_LEN` across models with different capacities?
- [ ] Train transforms ≠ inference transforms?
- [ ] Head-only truncation on inputs whose decisive signal is late?
- [ ] Spec priority ladder approximated by tuned constants instead of enforced?
- [ ] Stacker fit on a subset, evaluated on the whole?
- [ ] Calibrator target derived from an already-tuned decoder?
- [ ] Near-dup pruning against a corpus prefix?
- [ ] Random CV where grouped CV is required?
- [ ] Atoms/aux labels computed from a different text variant than the model input?
- [ ] Same expensive parse called multiple times per row?
- [ ] Single seed, no EMA/SWA?
- [ ] Fixed-length padding?
- [ ] Declared scripts/models not present in the package?
- [ ] Dead config flags and unused imports?
- [ ] Any `.fit()` reachable from eval text?

### 21.2 Pre-submission checklist

- [ ] GOLD composite improved and no slice regressed badly
- [ ] All downstream objects refit correctly after OOF selection
- [ ] Every emitted row passes the constraint validator
- [ ] Confidence produced by a fitted calibrator; Brier/NLL/ECE reported
- [ ] Submission schema validated against the template (ids unchanged, columns exact)
- [ ] Determinism check: same seed → same predictions (or documented tolerance)
- [ ] Clean-environment re-run completed end to end
- [ ] Manifest written; hashes match shipped artifacts
- [ ] Declaration complete; keys in `.env` only; package named exactly as specified
- [ ] Selected submissions confirmed on the platform

### 21.3 First-day punch list (generic)

1. Write down the metric and the spec's hard rules.
2. Cross-tabulate every output field in the labeled seed against every other.
3. Measure where the decisive signal lives; audit the truncation constant.
4. Diff train preprocessing against inference preprocessing.
5. Author a small GOLD set; hold out part of the seed untouched.
6. Run a strong permitted model with the verbatim spec over your existing synthetic data;
   record the disagreement rate.
7. Implement hard constraints + the priority ladder in the decoder.
8. Fix group-disjoint splits and full-corpus near-dup pruning.
9. Make every downstream fitted object out-of-fold.
10. Turn on length bucketing; cache duplicate work; remove redundant parses.

---

## 22. Worked Case Study — ScamShield BD v4 (0.91782 / 0.91712 → target 0.97543)

Kept as a concrete example of applying the playbook. Generalize the *pattern*, not the constants.

### 22.1 Defect register

| ID | Severity | Defect | Playbook ref |
|---|---|---|---|
| D1 | 🔴 | `MAX_SEQ_LEN=192` for both transformers on a ≤12-turn, long-register dataset with a domain-shift slice | §6.1 |
| D2 | 🔴 | Trained on raw text, inferred on canonical text | §7.1 |
| D3 | 🔴 | Priority ladder approximated by `cascade_weight` / `weak_pay_veto_prob` grid search | §10 |
| D4 | 🟠 | Stacker fit on `val_tune`, then applied to all of `val_ood` incl. its training half | §4.4 |
| D5 | 🟠 | Leakage prune used only `train_records_cpu[:14000]` of ~30k | §4.3 |
| D6 | 🟠 | "Grouped CV" printed but `StratifiedKFold` used; background pool unchecked | §4.3 |
| D7 | 🟠 | Every knob tuned on self-generated validation; zero real-distribution signal | §4.1 |
| D8 | 🟡 | Atoms computed from `train_records_raw` while Family A fit on `train_records_cpu` | §7.1 |
| D9 | 🟡 | Confidence `clip(0.90*cp + 0.10*min(0.94,prior), .05, .98)` — arbitrary, synthetic-fit | §11.3 |
| D10 | 🟡 | `extract_dual_view` called 3× per row in meta-feature builder (~1.5M redundant parses) | §13.1 |
| D11 | 🟡 | Single seed, single checkpoint, no EMA/SWA | §8.7 |
| D12 | 🟡 | No transliteration-specialist or byte/char model for Banglish + heavy noise | §6.5, §7.5 |
| D13 | 🟡 | `scripts/` declared in markdown but absent from the 17-entry bundle | §15.2 |
| D14 | 🟢 | Dead flags/imports (`RUN_20K_BENCH`, unused `StratifiedGroupKFold`) | §21.1 |

### 22.2 Structural findings

- Training corpus ≈ **30k rows** (≈6–7k LLM base seeds reused via ×2/×3 multipliers + 6k generator
  + 2,494 near-duplicate seed augmentations + 1.8k chatter). Coverage far below the matrix minimum.
- `scrub_nim2_artifacts()` existed for **validation** — direct proof of generator artifacts in
  **training** that were never removed at the source.
- Public ≈ private (Δ = 0.0007) → systematic gap, not variance.

### 22.3 Upgrade order and expected outcome

| Stage | Work | Expected composite | Confidence |
|---|---|---|---|
| 0 | v4 as-is | 0.917 (measured) | — |
| 1 | Context 192→384/512 + head/tail + view symmetry + exact ladder + GOLD | 0.932 – 0.946 | High |
| 2 | + teacher relabel + artifact audit + noise v5 + char n-grams | 0.948 – 0.962 | High |
| 3 | + 400k data engine + hard negatives + zoo + 3 seeds + EMA/SWA/R-Drop | 0.962 – 0.975 | Med-high |
| 4 | + Turn-MIL + DAPT + prior robustness + OOF calibration | 0.970 – 0.982 | Medium |
| 5 | + optional LLM cascade on 3–8% | 0.975 – 0.986 | Medium |

**Honest expectation:** most likely landing zone after stages 1–4 ≈ **0.968–0.978**.
P(≥ 0.97543) ≈ 55–65% with stages 1–4; ≈ 75–80% with stage 5. P(> 0.980) ≈ 25–30%.
Estimates overlap; they are not additive. Above ~0.97 the remaining errors are genuinely ambiguous
tie-breaks and returns diminish steeply.

**Root-cause summary:** the points were not lost to model size. They were lost to
(a) a 192-token window on a 12-turn dataset, (b) a raw/canonical train–test mismatch,
(c) an approximated labeling spec, and (d) 30k self-generated rows validated against themselves.

---

## 23. Expected-Gain Heuristic (reuse for any task)

| Fix type | Typical gain | Effort |
|---|---|---|
| Restoring destroyed signal (context/resolution) | large | low |
| Train/serve symmetry | large | low |
| Spec-faithful decoding constraints | medium–large | low |
| Validation rebuild | indirect, unlocks everything | medium |
| Teacher relabel + style-matched data at scale | large | medium |
| Corruption robustness | medium | medium |
| Model diversity + seeds + averaging | small–medium | medium |
| Calibration | small–medium | low |
| Prior robustness | small | low |
| Raw capacity increase | small | high |

**Do the low-effort / large-gain quadrant first. It is almost always preprocessing, decoding,
and validation — not architecture.**

---

## 24. One-Page Summary (print this)

```
1. Read the metric. Read the spec. Extract hard rules + ladder + counter-examples.
2. Mine the seed for the conventions the prose leaves ambiguous.
3. Build GOLD + OOD + slice suites. Make every downstream fit out-of-fold.
4. Audit the destroying constant. Restore the signal. Bucket to pay for it.
5. Make train views == inference views. Add consistency + a corruption-invariant path.
6. Put the verbatim spec in a teacher. Relabel. Author. Audit. Distill.
7. Fill the coverage matrix. Author hard-negative pairs. Audit artifacts.
8. Train diverse models, multi-seed, EMA/SWA, aux heads, logit adjustment.
9. Decode with hard constraints + the exact ladder. Tune gates on GOLD.
10. Calibrate out-of-fold. Report Brier/NLL/ECE.
11. Cascade + cache + bucket for throughput. Log latency and cost.
12. Declare everything. Ship everything you declare. Guard every fit().
13. One change at a time. One scalar. ≤12 leaderboard probes.
```

*End of playbook.*