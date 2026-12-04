"""Teammate Data Factory Template — batched NIM generation, blind cross-verification,
GOLD/holdout dedup, class-cell balance report, and linear-probe shortcut audit.

Customize `SPEC_VERBATIM`, `CLASSES`, and `COVERAGE_SPECS` at 09:40 after reading the Finals spec.
NEVER load, read, or pass `test.csv` anywhere in this script.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from collections import Counter
from typing import Any, Sequence

from dotenv import load_dotenv
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from scripts.nim_client import batch_chat_async, extract_indexed_items, load_nim_keys  # noqa: E402
from src.guard import FitGuard, checked_fit, prune_train_against_val, shortcut_audit  # noqa: E402

GEN_MODEL = "nvidia/nemotron-3.5-super-vl-120b-a12b"
VERIFIER_MODEL = "nvidia/nemotron-3-ultra-550b-a55b"


def build_gen_prompts(
    specs: Sequence[dict[str, Any]],
    spec_verbatim: str,
    batch_size: int = 10,
) -> list[tuple[list[dict[str, Any]], list[dict[str, str]]]]:
    """Pack `batch_size` target specs per NIM chat prompt with explicit index `"i"`."""
    sys_msg = (
        "You generate realistic, diverse training records strictly matching the specification.\n"
        "Output ONLY a JSON array. Every item must obey all rules and contain zero generator catchphrases.\n\n"
        f"=== SPECIFICATION (VERBATIM) ===\n{spec_verbatim}\n=== END SPECIFICATION ==="
    )
    batches: list[tuple[list[dict[str, Any]], list[dict[str, str]]]] = []
    for s in range(0, len(specs), batch_size):
        chunk = list(specs[s : s + batch_size])
        numbered = [{"i": i, **row} for i, row in enumerate(chunk)]
        usr_msg = (
            f"Generate exactly {len(chunk)} records matching these SPECS. "
            f'Return JSON array of objects: [{{"i": <int>, "text": <str>, "label": <int>, "subtype": <str>}}]\n'
            f"SPECS:\n{json.dumps(numbered, ensure_ascii=False)}"
        )
        batches.append((chunk, [{"role": "system", "content": sys_msg}, {"role": "user", "content": usr_msg}]))
    return batches


def build_verify_prompts(
    rows: Sequence[dict[str, Any]],
    spec_verbatim: str,
    batch_size: int = 12,
) -> list[tuple[list[dict[str, Any]], list[dict[str, str]]]]:
    """Build blind verification prompts (text only — target label is NOT shown to verifier)."""
    sys_msg = (
        "You are an independent strict label verifier. Read ONLY the text and apply the specification.\n"
        "Output ONLY a JSON array.\n\n"
        f"=== SPECIFICATION (VERBATIM) ===\n{spec_verbatim}\n=== END SPECIFICATION ==="
    )
    batches: list[tuple[list[dict[str, Any]], list[dict[str, str]]]] = []
    for s in range(0, len(rows), batch_size):
        chunk = list(rows[s : s + batch_size])
        payload = [{"i": i, "text": r["text"]} for i, r in enumerate(chunk)]
        usr_msg = (
            f"Label these {len(chunk)} records independently. "
            f'Return JSON array: [{{"i": <int>, "label": <int>, "certainty": "clear"|"borderline"}}]\n'
            f"RECORDS:\n{json.dumps(payload, ensure_ascii=False)}"
        )
        batches.append((chunk, [{"role": "system", "content": sys_msg}, {"role": "user", "content": usr_msg}]))
    return batches


async def generate_and_verify(
    specs: Sequence[dict[str, Any]],
    spec_verbatim: str,
    out_dir: str,
    api_key: str | Sequence[str],
    gen_model: str = GEN_MODEL,
    verifier_model: str = VERIFIER_MODEL,
) -> list[dict[str, Any]]:
    """Run batched generation -> index-keyed salvage -> blind cross-model verification."""
    os.makedirs(out_dir, exist_ok=True)
    gen_batches = build_gen_prompts(specs, spec_verbatim)
    gen_prompts = [msgs for _, msgs in gen_batches]
    gen_map = await batch_chat_async(
        api_key=api_key,
        model=gen_model,
        prompts=gen_prompts,
        out_jsonl=os.path.join(out_dir, "raw_gen.jsonl"),
        max_tokens=2048,
        temperature=0.8,
        response_format={"type": "json_object"},
    )
    from src.genclient import GenClient, _filter_params_for_model

    gen_params = _filter_params_for_model(
        gen_model,
        {"temperature": 0.8, "top_p": 0.95, "max_tokens": 2048, "seed": 42, "stream": False, "chat_template_kwargs": {"enable_thinking": False}, "response_format": {"type": "json_object"}},
    )
    generated: list[dict[str, Any]] = []
    for chunk, msgs in gen_batches:
        k = GenClient.key_of(gen_model, msgs, gen_params)
        rec = gen_map.get(k)
        if not rec:
            continue
        try:
            by_i, _ = extract_indexed_items(rec["content"], len(chunk))
        except Exception:
            continue
        for i, item in by_i.items():
            txt = str(item.get("text", "")).strip()
            if not txt:
                continue
            generated.append({
                "id": chunk[i].get("id", f"syn_{len(generated):05d}"),
                "text": txt,
                "label": item.get("label", chunk[i].get("label")),
                "subtype": str(item.get("subtype", chunk[i].get("subtype", "default"))),
                "source_model": gen_model,
                "is_twin": bool(chunk[i].get("is_twin", False)),
                "pair_id": chunk[i].get("pair_id"),
            })

    if not generated:
        return []

    ver_batches = build_verify_prompts(generated, spec_verbatim)
    ver_prompts = [msgs for _, msgs in ver_batches]
    ver_map = await batch_chat_async(
        api_key=api_key,
        model=verifier_model,
        prompts=ver_prompts,
        out_jsonl=os.path.join(out_dir, "raw_verify.jsonl"),
        max_tokens=2048,
        temperature=0.0,
    )
    ver_params = _filter_params_for_model(
        verifier_model,
        {"temperature": 0.0, "top_p": 1.0, "max_tokens": 2048, "seed": 42, "stream": False, "chat_template_kwargs": {"enable_thinking": False}},
    )
    verified: list[dict[str, Any]] = []
    disagreed: list[dict[str, Any]] = []
    for chunk, msgs in ver_batches:
        k = GenClient.key_of(verifier_model, msgs, ver_params)
        rec = ver_map.get(k)
        if not rec:
            continue
        try:
            by_i, _ = extract_indexed_items(rec["content"], len(chunk))
        except Exception:
            continue
        for i, v_item in by_i.items():
            row = dict(chunk[i])
            row["verifier_model"] = verifier_model
            row["verifier_label"] = v_item.get("label")
            row["certainty"] = v_item.get("certainty", "borderline")
            if row["verifier_label"] == row["label"] and row["certainty"] == "clear":
                verified.append(row)
            else:
                disagreed.append(row)

    with open(os.path.join(out_dir, "disagreed_for_spotcheck.jsonl"), "w", encoding="utf-8") as f:
        for r in disagreed:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return verified


def audit_and_export(
    rows: Sequence[dict[str, Any]],
    protected_eval_texts: Sequence[str],
    class_names: Sequence[str],
    out_jsonl: str,
) -> dict[str, Any]:
    """Prune near-duplicates against GOLD/SEED-HOLDOUT, check balance, and run shortcut_audit."""
    if not rows:
        return {"kept": 0, "dropped_near_dup": 0, "class_counts": {}, "shortcuts": {}}

    texts = [str(r["text"]) for r in rows]
    if protected_eval_texts:
        FitGuard.register("protected_eval", protected_eval_texts)
        keep_mask = prune_train_against_val(texts, list(protected_eval_texts), thr=0.75)
        kept = [r for r, k in zip(rows, keep_mask) if k]
    else:
        kept = list(rows)

    dropped = len(rows) - len(kept)
    class_counts = dict(Counter(r["label"] for r in kept))
    subtype_counts = dict(Counter(r.get("subtype", "default") for r in kept))

    shortcuts: dict[str, Any] = {}
    if len(kept) >= 20 and len(class_counts) >= 2:
        k_texts = [str(r["text"]) for r in kept]
        y = [int(r["label"]) for r in kept]
        vec = checked_fit(TfidfVectorizer(ngram_range=(1, 2), max_features=10000), k_texts)
        X = vec.transform(k_texts)
        clf = LogisticRegression(max_iter=500).fit(X, y)
        shortcuts = shortcut_audit(vec, clf, class_names, k=15, audited_texts=k_texts)

    os.makedirs(os.path.dirname(os.path.abspath(out_jsonl)), exist_ok=True)
    with open(out_jsonl, "w", encoding="utf-8") as f:
        for r in kept:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    return {
        "kept": len(kept),
        "dropped_near_dup": dropped,
        "class_counts": class_counts,
        "n_subtypes": len(subtype_counts),
        "shortcuts": shortcuts,
    }


if __name__ == "__main__":
    load_dotenv()
    print("[DATA_FACTORY] Ready. Import `generate_and_verify` and `audit_and_export` in your 09:40 task script.")
