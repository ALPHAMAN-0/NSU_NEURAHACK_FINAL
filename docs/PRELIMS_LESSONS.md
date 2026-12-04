# Prelims Post-Mortem & Reusable Assets (`Team RED_APPLE`)

> **Outcome:** Advanced from Prelims (`ScamShield BD`, 500k test rows, 86 labeled rows in `sample.csv`) to the **NeuraHack 2026 Finals** (**Rank #24** after clean notebook audit; clean verified `v4` package scored `0.91782` Public / `0.91712` Private with zero `test.csv` touching).

---

## 1. Verified Prelims Score Progression
| Version | Ref | Pipeline | Public LB | Private LB | Takeaway |
|---|---|---|---:|---:|---|
| `v1` | `58978433` | Family A CPU (`HashingVectorizer` + LogReg) | `0.75074` | `0.75051` | Fast (`<5 min`) anchor & schema sanity |
| `v2` | `58959424` | Family A + `mDeBERTa-v3-base` multi-task | `0.86671` | `0.86685` | Deep multilingual encoder `+0.116` jump |
| `v4` | `58977266` | Family A + `mDeBERTa-v3-base` + `BGE-M3` + 18 atoms + stacker + calibrator | `0.91782` | `0.91712` | Hit systematic ceiling (`99.78` local OOD vs `0.918` LB) |
| `v5 E1` | `58992917` | Clean `v5_clean` (`light_canon_v5`, direct heads, `v5a` NIM cache) | `0.89712` | `0.89778` | Cleaner architecture exposed true data/template gaps |
| `v4.6` | `59001268` | `deberta-v3-large` + `BGE-M3` + Family A + `v4` base + `v5a` | `0.91817` | `0.91751` | Capacity alone didn't break the data/coverage wall |

---

## 2. Root-Cause Defects Diagnosed in Prelims (Never Repeat in Finals)
All 14 defects documented in [MASTER_UPGRADE_PLAYBOOK.md](MASTER_UPGRADE_PLAYBOOK.md) §22 came directly from our `v4` audit:
1. **Destroyed Context (`MAX_SEQ_LEN=192`):** Multi-turn rows (up to 12 turns) and formal/long registers lost late decisive cues. Always audit evidence position first and use length bucketing (`bucket_batches`) to afford larger context cheaply.
2. **Lossy Canonicalization + Train/Serve View Mismatch:** Aggressive regex lowercasing, leet substitution (`DOMAIN_VOCAB`), emoji/gibberish stripping, and `<URL>` masking (`15–18%`) broke URL/digit/style signals and created train-vs-inference mismatch. **`light_canon_v5` (NFKC, Bangla-safe ZWNJ/ZWJ strip, Cyrillic/Greek confusable fold, `3+ -> 2` letter repeat collapse, `|||` normalization)** is lossless and safe.
3. **Label-Source Confounding & Broken Ratios:** `nim_seeds_v3` had `0%` Class 2, `contrast_seeds_v4` (`×3`) had `1.7%` Class 2 and scored `72.27 F_A` zero-shot on `sample.csv`, while `curated_seeds` put suspicious TLDs inside `label=5`. Stratify cells inside every source, run a blind verifier on every legacy pool, and drop `×3` multipliers.
4. **Script/Register Coverage Mismatch:** `v4` trained ~50% on Unicode Bangla/mixed while `eval` included predominantly Latin/English/Romanized Banglish and formal registers—ensure register and script diversity is covered strictly via clean train-side specification & templates (never derived from `test.csv`).
5. **Double-Noising:** Already-noised rows received `on_the_fly_aug` again, double-corrupting ~40% of training data. Apply noise **once** per training sample, and sample noise **independently of label**.
6. **Overengineered Heuristics & Biased Calibration:** Hand-designed `18 atoms` + `stick-breaking` cascade + `stack_clf` fit on `val_tune` shifted 10k test rows `0->1`; `cal_clf` fit on `840` near-saturated (`99.3%`) synthetic rows locked confidences at `0.980`. Replace with direct spec-aligned heads, deterministic hard constraints, and **strictly OOF scalar temperature / Brier calibration on real/far-OOD data**.
7. **Illusory OOD Benchmark:** Validating on `generator.py` + same-oracle MiniMax rows gave `99.78 F_A` while real LB was `0.9178`. Build **GOLD** (human-authored from verbatim spec) + **SEED-HOLDOUT** + **Far-OOD** (disjoint generator, disjoint schemes, blind verification), and check backtest rank correlation!
8. **Redundant Preprocessing Passes:** Calling `extract_dual_view` 4× across 500k rows burned `~13 min` CPU waste. Cache canonical views once and deduplicate identical canonical inputs before transformer inference.

---

## 3. Battle-Tested Code Ready in `../prelims/`
* `../prelims/src/v5_clean.py`:
  * `light_canon_v5` (already ported to `finals/src/text_views.py`)
  * `BalancedCellSampler` (balances `(class, cell)` uniformly per epoch without double-correcting with class weights)
  * `AutoModel` FP16 autocast with automatic FP32 fallback if `mDeBERTa-v3` produces NaN/Inf logits
  * Deduplicated length-sorted chunked inference (`20k` chunks, `fp16` logit storage, `del` + `gc.collect()`)
* `../prelims/scripts/build_kaggle_v5_clean.py`:
  * Pattern for packing `src/` + frozen cache into a self-contained single `.ipynb` (LZMA+base64) with `REGENERATE=False` default so organizer re-runs finish cleanly while preserving live API regeneration code.
* `../prelims/docs/V4_POSTMORTEM_FOR_SONNET.md` & `../prelims/docs/expert_replies/`: Full technical history if you need deeper details on how `v4`/`v5` were derived.
