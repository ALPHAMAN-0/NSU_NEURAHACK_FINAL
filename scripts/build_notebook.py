"""Generic 10-cell Kaggle/Colab reproducible notebook packer.

Wave-2 hardened (W2-02 fail-closed Cell 9, W2-07 40MB bundle cap, W2-59 atomic temp write + required/optional data,
§E.5 finalize_pair / verify_pair / Cell 1 .env lookup / manifest corpora+models wiring).
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import sys
import tempfile
import zipfile
from typing import Any, Sequence

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from scripts.schema_validate import scan_bundle_members, scan_notebook  # noqa: E402
from src.manifest import file_hash  # noqa: E402

MAX_BUNDLE_B64 = 40 * 1024 * 1024  # 40 MB cap to prevent Kaggle UI/download stalls (W2-07)


def _md(text: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": [ln + "\n" for ln in text.splitlines()]}


def _code(text: str) -> dict:
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": [ln + "\n" for ln in text.splitlines()],
    }


def build_bundle_b64(
    src_files: Sequence[str],
    required_data_files: Sequence[str] = (),
    optional_data_files: Sequence[str] = (),
) -> tuple[str, list[str]]:
    """Scan members BEFORE compression (S2), distinguish required vs optional data (W2-59), and enforce 40MB cap (W2-07)."""
    members: list[tuple[str, str]] = []
    for rel in src_files:
        p = os.path.join(_ROOT, rel)
        assert os.path.exists(p), f"Missing required src file: {p}"
        members.append((p, rel.replace("\\", "/")))
    for rel in required_data_files:
        p = os.path.join(_ROOT, rel)
        assert os.path.exists(p) and os.path.getsize(p) > 0, f"Missing required data file: {p}"
        members.append((p, rel.replace("\\", "/")))
    for rel in optional_data_files:
        p = os.path.join(_ROOT, rel)
        if os.path.exists(p) and os.path.getsize(p) > 0:
            members.append((p, rel.replace("\\", "/")))

    scan_bundle_members(members)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_LZMA) as zf:
        for disk_p, arc_p in members:
            zf.write(disk_p, arc_p)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    assert len(b64) <= MAX_BUNDLE_B64, (
        f"Bundle {len(b64) / 1e6:.1f} MB exceeds 40 MB limit: attach bulk corpora as a Kaggle Dataset instead"
    )
    return b64, [arc for _, arc in members]


def cell0_declaration(task_title: str, model_cards: str, dataset_cards: str) -> str:
    return f"""# {task_title} — Team `RED_APPLE`

## Mandatory Competition Declaration & Compliance
* **Team:** `RED_APPLE` (Kaggle: `tafhimurrahman`)
* **Rule 5 Compliance:** Zero test-set leakage (`FitGuard` armed for all eval splits; no test text in `.fit()`, vocab, scalers, thresholds, or calibration).
* **Pinned Core Libraries:** `transformers==4.46.3`, `tokenizers==0.20.3`, `sentencepiece==0.2.0`, `scikit-learn`, `numpy`, `scipy`, `python-dotenv`, `httpx`, `filelock`.
* **Pretrained Models (OSI-Permissive Only, Pinned Revisions):**
{model_cards}
* **Datasets & Cached Corpora (`REGENERATE=False` authoritative default):**
{dataset_cards}
* **Hosted APIs (declared, `.env` only):** NVIDIA NIM (`https://integrate.api.nvidia.com/v1`)
  * `nvidia/nemotron-3.5-super-vl-120b-a12b` (bulk authoring/relabel, `T=0`, `seed=42`)
  * `nvidia/nemotron-3-ultra-550b-a55b` (audit tier only; `response_format` disabled)
  * `nvidia/nemotron-3.5-embed-8b` (`input_type=query|passage`, float16 `.npz` cache)
  * Rate: `38–40 RPM / 10,000 req/day`, global cross-process singleton token bucket. Expected cost `< $1`. Keys revoked post-event.
* **Seeds & Reproducibility:** `SEED = 42` across `random`, `numpy`, `torch`, CUDA, and `DataLoader`.
"""


def build_notebook(
    out_nb_path: str,
    tag: str,
    include_sample_in_train: bool,
    task_title: str,
    model_cards: str,
    dataset_cards: str,
    src_files: Sequence[str],
    required_data_files: Sequence[str] = (),
    optional_data_files: Sequence[str] = (),
    train_body: str = "raise NotImplementedError('SKELETON ONLY — wire modality trainer at 09:40')",
    oof_body: str = "raise NotImplementedError('SKELETON ONLY — wire OOF blend/calibration at 09:40')",
    infer_body: str = "raise NotImplementedError('SKELETON ONLY — wire inference + schema_validate at 09:40')",
) -> dict[str, Any]:
    """Emit a fail-closed 10-cell notebook via atomic temp write + deep scan + PAIR_<tag>.json."""
    bundle_b64, packed = build_bundle_b64(
        src_files,
        required_data_files=required_data_files,
        optional_data_files=optional_data_files,
    )
    holdout_path = os.path.join(_ROOT, "data", "seed_holdout_ids.json")
    holdout_sha = file_hash(holdout_path) if os.path.exists(holdout_path) else "none"

    c1 = f"""import os
from dotenv import load_dotenv
WORK_ROOT = "/kaggle/working/finals_work" if os.path.exists("/kaggle/working") else os.path.abspath("./finals_work")
for p in ["/kaggle/working/.env", os.path.join(os.getcwd(), ".env"), os.path.join(WORK_ROOT, ".env")]:
    if os.path.exists(p):
        load_dotenv(p, override=False)
NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY", "")  # Non-fatal so clean organizer re-runs survive revoked keys
RUN_TAG = {tag!r}
INCLUDE_SAMPLE_IN_TRAIN = {include_sample_in_train!r}
REGENERATE = False
PUKU_STDLIB_ONLY = False
SEED = 42
print(f"[ENV] tag={{RUN_TAG}} include_sample={{INCLUDE_SAMPLE_IN_TRAIN}} has_nim_key={{bool(NVIDIA_API_KEY)}}")
"""

    c2 = f"""import base64, io, os, sys, zipfile
import torch
os.makedirs(WORK_ROOT, exist_ok=True)
BUNDLE_B64 = {bundle_b64!r}
with zipfile.ZipFile(io.BytesIO(base64.b64decode(BUNDLE_B64)), "r") as zf:
    zf.extractall(WORK_ROOT)
if WORK_ROOT not in sys.path:
    sys.path.insert(0, WORK_ROOT)
print(f"[BUNDLE] extracted {len(packed)} items to {{WORK_ROOT}} | cuda={{torch.cuda.is_available()}} n_gpu={{torch.cuda.device_count()}}")
"""

    c3 = """import subprocess, sys
if not PUKU_STDLIB_ONLY:
    PINNED = {"transformers": "4.46.3", "tokenizers": "0.20.3", "sentencepiece": "0.2.0"}
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", *[f"{k}=={v}" for k, v in PINNED.items()]])
import tokenizers, transformers, torch
print(f"[VERSIONS] torch={torch.__version__} transformers={transformers.__version__} tokenizers={tokenizers.__version__}")
"""

    c4 = """import glob, json, os, random
import numpy as np
random.seed(SEED); np.random.seed(SEED); torch.manual_seed(SEED)
if torch.cuda.is_available():
    torch.cuda.manual_seed(SEED)
    if torch.cuda.device_count() > 1:
        with torch.cuda.device(1):
            torch.cuda.manual_seed(SEED + 1)
torch.use_deterministic_algorithms(True, warn_only=True)
from src.guard import FitGuard
from scripts.eda_universal import scan_data_dir
DATA_DIRS = [d for d in glob.glob("/kaggle/input/*") + glob.glob("/kaggle/input/competitions/*") + [os.path.join(WORK_ROOT, "data"), "./data"] if os.path.isdir(d)]
print("[DATA_DIRS]", DATA_DIRS)
"""

    c5 = """ALLOW_API_FAILURE = True
try:
    if NVIDIA_API_KEY:
        from src.genclient import call_nim_chat
        demo = call_nim_chat([{"role": "user", "content": "Reply with OK"}], api_key=NVIDIA_API_KEY, max_tokens=16)
        print("[LIVE-DEMO] ok:", demo[:40])
    else:
        print("[LIVE-DEMO] skipped: no key in environment (cached corpus is authoritative)")
except Exception as exc:
    if not ALLOW_API_FAILURE:
        raise
    print("[LIVE-DEMO] non-fatal:", type(exc).__name__)
"""

    # W2-02 + §E.5: Strictly FAIL-CLOSED packaging gate
    c9 = """from src.manifest import build_manifest, file_hash
sub_path = globals().get("SUBMISSION_PATH", os.path.join(WORK_ROOT, "submission.csv"))
assert os.path.exists(sub_path), "REFUSING TO PACKAGE: no submission.csv produced (W2-02)"
assert globals().get("schema_ok") is True, "REFUSING TO PACKAGE: schema_validate never ran (W2-02)"
assert globals().get("secrets_clean") is True, "REFUSING TO PACKAGE: scan_secrets never ran (W2-02)"
assert globals().get("determinism_ok") is True, "REFUSING TO PACKAGE: determinism check never ran (W2-02)"
sub_sha = file_hash(sub_path)
manifest = build_manifest(
    os.path.join(WORK_ROOT, "outputs", f"manifest_{RUN_TAG}.json"),
    corpora=globals().get("CORPORA_PATHS", []),
    models=globals().get("MODEL_CARDS", []),
    seeds={"SEED": SEED},
    timings=globals().get("STAGE_TIMINGS", {}),
    extra={
        "run_tag": RUN_TAG,
        "submission_sha256": sub_sha,
        "tokenizers": tokenizers.__version__,
        "transformers": transformers.__version__,
        "torch": torch.__version__,
        "canon_cfg": globals().get("CANON_CFG", {}),
    },
)
print("[MANIFEST]", json.dumps({"run_tag": RUN_TAG, "sub_sha256": sub_sha, "torch": torch.__version__, "tokenizers": tokenizers.__version__}))
"""

    nb = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "version": "3.10"},
        },
        "cells": [
            _md(cell0_declaration(task_title, model_cards, dataset_cards)),
            _code(c1),
            _code(c2),
            _code(c3),
            _code(c4),
            _code(c5),
            _code(train_body),
            _code(oof_body),
            _code(infer_body),
            _code(c9),
        ],
    }

    out_dir = os.path.dirname(os.path.abspath(out_nb_path))
    os.makedirs(out_dir, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".nb_tmp_", suffix=".ipynb", dir=out_dir)
    os.close(fd)
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(nb, f, indent=1)
        hits = scan_notebook(tmp_path)
        assert not hits, f"Secret detected inside built notebook {out_nb_path}: {hits}"
        os.replace(tmp_path, out_nb_path)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    pair = {
        "tag": tag,
        "notebook_path": out_nb_path,
        "notebook_sha256": file_hash(out_nb_path),
        "submission_sha256": None,
        "include_sample": include_sample_in_train,
        "holdout_ids_sha256": holdout_sha,
    }
    pair_path = os.path.join(_ROOT, "outputs", f"PAIR_{tag}.json")
    os.makedirs(os.path.dirname(pair_path), exist_ok=True)
    with open(pair_path, "w", encoding="utf-8") as f:
        json.dump(pair, f, indent=2)
    return pair


def finalize_pair(
    tag: str,
    submission_path: str,
    notebook_path: str,
    match_rate: float,
    same_platform: bool,
    versions: dict[str, str] | None = None,
    canon_cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Attach final submission SHA-256 and determinism metadata to PAIR_<tag>.json (§E.5)."""
    pp = os.path.join(_ROOT, "outputs", f"PAIR_{tag}.json")
    with open(pp, "r", encoding="utf-8") as f:
        pair = json.load(f)
    pair.update({
        "submission_sha256": file_hash(submission_path),
        "notebook_sha256": file_hash(notebook_path),
        "determinism_match_rate": float(match_rate),
        "determinism_same_platform": bool(same_platform),
        "canon_cfg": canon_cfg or {},
        "versions": versions or {},
    })
    with open(pp, "w", encoding="utf-8") as f:
        json.dump(pair, f, indent=2)
    return pair


def verify_pair(tag: str, notebook_path: str, submission_path: str) -> None:
    """Assert packed notebook and CSV match recorded PAIR_<tag>.json lineage before zipping (§E.5)."""
    pp = os.path.join(_ROOT, "outputs", f"PAIR_{tag}.json")
    with open(pp, "r", encoding="utf-8") as f:
        pair = json.load(f)
    assert pair.get("submission_sha256"), f"PAIR_{tag}.json missing submission_sha256 (run finalize_pair first)"
    assert file_hash(notebook_path) == pair["notebook_sha256"], "Notebook SHA != selected lineage"
    assert file_hash(submission_path) == pair["submission_sha256"], "Submission SHA != selected lineage"


def emit_skeletons(base_name: str, task_title: str = "NeuraHack 2026 Finals") -> tuple[dict[str, Any], dict[str, Any]]:
    """Emit `_eval.ipynb` and `_final.ipynb` skeletons (wire task bodies at 09:40; W2-02)."""
    print("[NOTE] SKELETON ONLY — wire modality bodies at 09:40 before running")
    src_files = [
        "src/__init__.py",
        "src/guard.py",
        "src/longctx.py",
        "src/text_views.py",
        "src/losses.py",
        "src/calibrate.py",
        "src/genclient.py",
        "src/manifest.py",
        "scripts/__init__.py",
        "scripts/governor.py",
        "scripts/schema_validate.py",
        "scripts/eda_universal.py",
        "scripts/metrics_zoo.py",
        "scripts/nim_client.py",
        "scripts/tabular_baseline.py",
        "scripts/make_plots.py",
    ]
    eval_pair = build_notebook(
        os.path.join(_ROOT, "notebooks", f"{base_name}_eval.ipynb"),
        tag="EVAL",
        include_sample_in_train=False,
        task_title=task_title,
        model_cards="  * *(Declare exact OSI models & pinned revisions at 09:40)*",
        dataset_cards="  * *(Declare dataset & cached corpora at 09:40)*",
        src_files=src_files,
    )
    final_pair = build_notebook(
        os.path.join(_ROOT, "notebooks", f"{base_name}_final.ipynb"),
        tag="FINAL",
        include_sample_in_train=True,
        task_title=task_title,
        model_cards="  * *(Declare exact OSI models & pinned revisions at 09:40)*",
        dataset_cards="  * *(Declare dataset & cached corpora at 09:40)*",
        src_files=src_files,
    )
    return eval_pair, final_pair


emit_eval_and_final = emit_skeletons


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="finals_pipeline")
    ap.add_argument("--title", default="NeuraHack 2026 Finals")
    args = ap.parse_args()
    ep, fp = emit_skeletons(args.name, task_title=args.title)
    print(json.dumps({"eval": ep, "final": fp}, indent=2))
