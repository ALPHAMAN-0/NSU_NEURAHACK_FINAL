# Bootstrap Prompt for Teammates' AI Agents (NeuraHack 2026 Finals)

Paste this when starting your AI agent session inside your copy of the `finals/` folder on **4 Dec 2026**:

```text
We are Team RED_APPLE competing in the NSUCEC NeuraHack 2026 Final Round (4 Dec 2026, 09:30–16:30 BST). Our Modeling & Notebook track handles the final Kaggle/Colab notebook, model training, OOF calibration, and Kaggle submissions.

Our job is strictly: Training Data Generation / Curation, Blind Cross-Verification, Leakage & Shortcut Auditing, GOLD/GOLD-2 authoring (if needed), and 17:30 Presentation Prep.

First, read these files in `finals/` in parallel:
1. `docs/TEAMMATE_DATA_HANDOVER.md` (our exact roles, Scenario A vs Scenario B, JSONL handoff schema, `10:15`/`11:45`/`12:50`/`14:30` drop schedule, and rules)
2. `docs/METHODOLOGY_AND_PITCH_GUIDE.md` (end-to-end system methodology & 17:30 Judge Q&A guide)
3. `docs/NIM_API_REFERENCE.md` (NVIDIA NIM chat/embed parameters)
4. `scripts/data_factory_template.py`, `scripts/nim_client.py`, `src/guard.py`, and `src/text_views.py` (our tested generation, cross-verification, `prune_train_against_val`, `shortcut_audit`, and lossless view/noise tools)

Strict Non-Negotiable Rules:
- NEVER open, read, inspect, prompt with, or store `test.csv`.
- NEVER modify `finals/src/` or core `finals/scripts/`. Put all of our new task scripts in `scripts/team_data/` and output files in `data/drops/`.
- Every batch we hand over must be balanced across all classes/cells, deduplicated against GOLD/SEED-HOLDOUT, audited with `shortcut_audit()`, and delivered together with the exact `.py` generation script + model IDs used.
- Use our own API keys in a local `.env` (copied from `.env.example`). Never print, log, or share `.env` keys.

Summarize readiness concisely and wait for me to share today's 09:30 problem statement, rules, and labeling specification.
```
