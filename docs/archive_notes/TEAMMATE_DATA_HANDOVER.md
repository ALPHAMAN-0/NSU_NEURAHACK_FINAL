# Team `RED_APPLE` — Training Data & Spec Team Handover Guide

> **For:** Teammate 2 & Teammate 3 (+ your AI coding agents)  
> **Track Split:** Our **Modeling & Notebook track** handles the final Kaggle/Colab notebook, model training, OOF calibration, and Kaggle submissions. **Our Data & Spec track** handles Training Data Generation, Blind Verification, Quality Audits, `GOLD`/`GOLD-2`, and `17:30` Presentation Prep.

---

## 1. Non-Negotiable Ground Rules (Read First!)
1. **ZERO `test.csv` ACCESS:** You should **NOT** open, inspect, prompt with, or store `test.csv` anywhere in your workspace. Only the inference notebook touches `test.csv`.
2. **Keep Your Own `.env` Key Private:** Use `finals/.env.example` to create your own local `.env` with your **own** free NVIDIA NIM / Gemini API key (do NOT ask for or share `.env` files).
3. **Never Overwrite `finals/src/`:** Reuse `finals/src/` and `finals/scripts/` as-is. Put your task scripts inside `finals/scripts/team_data/` and outputs inside `finals/data/drops/`.
4. **Stratify Every Batch:** Never deliver a file missing a class (in Prelims, one generator file had `0%` of Class 2, teaching the model a fake prior).
5. **Ship What You Declare:** Every dataset drop you hand over MUST include:
   * The `.jsonl` (or `.csv`) data file, AND
   * The exact `.py` generation/audit script + model IDs + temperature/prompts so Track B can declare and pack them into Cell 0 cleanly.

---

## 2. Files to Copy Into Your Workspace Tonight
Copy `finals/` **WITHOUT `.env`** (so `src/`, `scripts/`, `docs/`, `tests/`, `.env.example` are all ready). Tell your AI agent to read:
1. This file (`docs/TEAMMATE_DATA_HANDOVER.md`)
2. `docs/METHODOLOGY_AND_PITCH_GUIDE.md`
3. `docs/NIM_API_REFERENCE.md`
4. `scripts/data_factory_template.py` + `scripts/nim_client.py` + `src/guard.py` + `src/text_views.py`

---

## 3. Two Scenarios at `09:30 AM` (What You Do First)

### Scenario A — Tiny Seed (`< 500` rows) or Shifted/Noisy Text/RAG Task *(Like Prelims)*
* **Teammate 2 (+ Agent) — Coverage Author & Hard-Negative Twin Builder:**
  1. Extract the **verbatim labeling specification** (never paraphrase!) + hard constraints + tie-break rules into `spec_verbatim.txt`.
  2. Enumerate a **coverage matrix** (`class × subtype × register/style × language × difficulty/noise`) with equal targets per cell.
  3. Sample entities, links, numbers, and noise **independently of the label** (so URLs/obfuscation don't become fake shortcuts).
  4. Generate rows + **minimal contrast twins** (positive vs. 1-clause boundary flip + "about vs. doing" reported speech) using [data_factory_template.py](../scripts/data_factory_template.py).
* **Teammate 3 (+ Agent) — Blind Cross-Verifier, Dedup/Shortcut Auditor & Slide Lead:**
  1. Run blind cross-model verification (`VERIFIER_MODEL` at `T=0`, **without** seeing Teammate 2's target label).
  2. Keep agreed `"clear"` rows automatically; quickly review `disagreed_for_spotcheck.jsonl` (~10–20 subtle rows) against the spec.
  3. Run `audit_and_export(...)` to prune near-duplicates against `GOLD`/`SEED-HOLDOUT` (`prune_train_against_val`), check class/cell balance, and inspect `shortcut_audit()` — **fix any generator catchphrase at the prompt source!**
  4. Build **`GOLD`** (`100–150` rows via different model family + spot-check) / sealed **`GOLD-2`** (`50` rows) and assemble the `17:30` presentation deck continuously.

### Scenario B — Large Labeled `train.csv` Already Provided *(Tabular / Vision / Audio)*
If bulk LLM text generation is **not** needed:
* **Teammate 2 (+ Agent):** Search for **permissively licensed public external datasets** (verify license + Finals Rules tab first!), design domain feature ideas / data-cleaning fixes (unit mismatches, missing-value semantics, entity normalization), and run targeted augmentations only on minority/hard slices.
* **Teammate 3 (+ Agent):** Run **error analysis** on Track B's exported OOF mistakes (`oof_errors.csv`), verify label consistency/outliers, and own the **`17:30` presentation + Puku/demo checks**.

---

## 4. Exact Handoff Contract & Drop Schedule

### Required JSONL Schema (Scenario A — Customize Extra Fields at `09:45`)
Every line in your handoff `.jsonl` must contain:
```json
{
  "id": "t2_00001",
  "text": "...",
  "label": 1,
  "subtype": "fake_support_otp",
  "source_model": "nvidia/nemotron-3.5-super-vl-120b-a12b",
  "verifier_model": "nvidia/nemotron-3-ultra-550b-a55b",
  "certainty": "clear",
  "is_twin": false,
  "pair_id": null
}
```
* **Boundary Twins:** Set `"is_twin": true` and assign a shared `"pair_id": "pair_0042"` to both members of the pair so CV never splits a twin across train/val.
* **Size Cap:** Keep total handoff data well organized (aim **`1,000–3,000` high-purity cross-verified rows** in 7 hours — quality & cell balance beat `20k` unverified rows).

### Delivery Schedule (`4 Dec 2026`, BST)
| Time | Deliverable to Track B |
|---|---|
| **`10:15`** | `spec_verbatim.txt` + `invariants.py` (hard rule checks) + `GOLD` (`100–150` rows) |
| **`11:45`** | **Drop 1** (`~1,000–1,500` cross-verified, balanced, shortcut-audited rows + generation script) |
| **`12:50`** | **Drop 2** (targeted rows filling top-3 error holes from Track B's OOF misses + sealed `GOLD-2`) |
| **`14:30`** | Slide deck skeleton + architecture/error notes ready for Track B's final PNGs & numbers |

---

## 5. Minimal Code Pattern (`09:40` Quickstart)
Customize `SPEC_VERBATIM` and `SPECS` after reading the problem statement, then run:

```python
import asyncio
import json
import os
from dotenv import load_dotenv
from scripts.data_factory_template import audit_and_export, generate_and_verify

load_dotenv()
API_KEY = os.environ["NVIDIA_API_KEY"]

SPEC_VERBATIM = open("docs/label_spec.md", encoding="utf-8").read()
PROTECTED_EVAL = [json.loads(ln)["text"] for ln in open("data/gold.jsonl", encoding="utf-8")]

# Build uniform specs across (label x subtype x style/register)
SPECS = [
    {"id": f"gen_{i:04d}", "label": i % 6, "subtype": "formal_notice", "style": "banglish", "is_twin": False}
    for i in range(600)
]

async def main():
    verified = await generate_and_verify(SPECS, SPEC_VERBATIM, out_dir="data/drops/run1", api_key=API_KEY)
    report = audit_and_export(
        verified,
        protected_eval_texts=PROTECTED_EVAL,
        class_names=[f"c{i}" for i in range(6)],
        out_jsonl="data/drops/drop1_verified.jsonl",
    )
    print(json.dumps(report, indent=2))

asyncio.run(main())
```
> **Important:** Inspect `report["shortcuts"]` and `report["class_counts"]` before handing `drop1_verified.jsonl` to Track B! If any unintended catchphrase or brand dominates a class, randomize it in your prompt and regenerate that cell.
