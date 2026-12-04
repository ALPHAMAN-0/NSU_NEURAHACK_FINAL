# NSUCEC NeuraHack 2026 — Final Competition (`Team RED_APPLE`)

Clean, pre-configured workspace for the **NeuraHack 2026 Final Hackathon (4 December 2026)**, built from our verified Rule-5-clean Preliminary Round pipeline (`v4`: `0.91782` Public / `0.91712` Private; Rank #24 overall) and the consolidated [MASTER_UPGRADE_PLAYBOOK.md](docs/MASTER_UPGRADE_PLAYBOOK.md).

## Directory Structure
* [AGENTS.md](AGENTS.md) — Complete agent orientation, hardware/API inventory, methodology, and rule compliance guardrails.
* [FINALS_TODO.md](FINALS_TODO.md) — Step-by-step Day-0 Intake, Validation, Data Engine, Modeling, Ablation, and Packaging checklist.
* [NEW_CHAT_PROMPT.md](NEW_CHAT_PROMPT.md) — Copy-paste bootstrap prompt to initialize a dedicated Finals AI chat session.
* `docs/`
  * [FINALS_UPGRADE_CHECKLIST.md](docs/FINALS_UPGRADE_CHECKLIST.md) — Authoritative 7-hour Finals sprint checklist (`09:30–16:30` BST).
  * [METHODOLOGY_AND_PITCH_GUIDE.md](docs/METHODOLOGY_AND_PITCH_GUIDE.md) — Top-level system methodology, accuracy rationale & `17:30` Judge Q&A guide.
  * [TEAMMATE_DATA_HANDOVER.md](docs/TEAMMATE_DATA_HANDOVER.md) — Teammate data-generation handover, compliance rules, drop schedule & [data_factory_template.py](scripts/data_factory_template.py).
  * [MASTER_UPGRADE_PLAYBOOK.md](docs/MASTER_UPGRADE_PLAYBOOK.md) — Core v2.0 competition playbook & §20 Code Library.
  * [PRELIMS_LESSONS.md](docs/PRELIMS_LESSONS.md) — Verified Rule-5-clean Prelims progression (`v1`→`v5`), root-cause defects, and reusable `../prelims/` modules.
  * [NIM_API_REFERENCE.md](docs/NIM_API_REFERENCE.md) — NVIDIA NIM API helper patterns (`38–40 RPM / 10,000 req/day`).
  * `docs/archive/` — Historical Wave-1/Wave-2 audit notes and Prelims-era Rulebook v1.1 reference.
* `src/` — Tested, domain-agnostic drop-in toolkit (`guard.py`, `longctx.py`, `text_views.py`, `losses.py`, `calibrate.py`, `genclient.py`, `manifest.py`).
* `tests/test_finals_toolkit.py` — Local CPU verification suite for `src/`.
* `data/`, `scripts/`, `notebooks/`, `submissions/`, `outputs/` — Active Finals working folders.

## Quick Verification (Local Python 3.14)
```powershell
C:\Python314\python.exe tests\test_finals_toolkit.py
```

## Day-0 Kaggle CLI Quickstart
```powershell
# 1. Accept competition rules in browser first, then pull data:
python -m kaggle competitions download -c <finals-slug> -p finals\data
Expand-Archive finals\data\<finals-slug>.zip -DestinationPath finals\data -Force

# 2. Submit predictions cleanly:
python -m kaggle competitions submit -c <finals-slug> -f finals\submissions\submission.csv -m "desc"

# 3. Monitor submissions & remaining Kaggle GPU quota:
python -m kaggle competitions submissions -c <finals-slug>
```
