"""Universal Day-0 quantitative EDA & destroying-constant auditor (zero-pandas stdlib safe).

Wave-2 hardened (W2-59 _ROOT defaults, F14 probe_media for PNG/JPEG/WAV).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import struct
import wave
from collections import Counter
from typing import Any

import numpy as np

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _quantiles(vals: list[int | float]) -> dict[str, float]:
    if not vals:
        return {}
    arr = np.asarray(vals, dtype=np.float64)
    return {
        "min": float(arr.min()),
        "p50": float(np.percentile(arr, 50)),
        "p90": float(np.percentile(arr, 90)),
        "p95": float(np.percentile(arr, 95)),
        "p99": float(np.percentile(arr, 99)),
        "max": float(arr.max()),
        "mean": float(arr.mean()),
    }


def _script_bucket(text: str) -> str:
    has_bn = bool(re.search(r"[\u0980-\u09FF]", text))
    has_lat = bool(re.search(r"[A-Za-z]", text))
    has_other = bool(re.search(r"[^\x00-\x7F\u0980-\u09FF]", text))
    if has_bn and has_lat:
        return "mixed_bn_lat"
    if has_bn:
        return "bangla_only"
    if has_lat and not has_other:
        return "latin_only"
    return "other_or_empty"


def probe_media(path: str) -> dict[str, Any]:
    """Read audio (.wav) duration/SR or image (.png/.jpg/.jpeg) dimensions cleanly (F14)."""
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".wav":
            with wave.open(path, "rb") as w:
                sr = w.getframerate()
                frames = w.getnframes()
                return {"sr": sr, "frames": frames, "sec": round(frames / max(1, sr), 3), "ch": w.getnchannels()}
        if ext == ".png":
            with open(path, "rb") as f:
                sig = f.read(16)
                if len(sig) < 16:
                    return {}
                w, h = struct.unpack(">II", f.read(8))
                return {"w": int(w), "h": int(h)}
        if ext in (".jpg", ".jpeg"):
            with open(path, "rb") as f:
                if f.read(2) != b"\xff\xd8":
                    return {}
                while True:
                    b = f.read(1)
                    while b and b != b"\xff":
                        b = f.read(1)
                    if not b:
                        return {}
                    marker = f.read(1)
                    if not marker:
                        return {}
                    if marker in (b"\xc0", b"\xc1", b"\xc2"):
                        f.read(3)
                        h, w = struct.unpack(">HH", f.read(4))
                        return {"w": int(w), "h": int(h)}
                    if marker == b"\xd9":
                        return {}
                    ln_bytes = f.read(2)
                    if len(ln_bytes) < 2:
                        return {}
                    ln = struct.unpack(">H", ln_bytes)[0]
                    f.read(max(0, ln - 2))
    except Exception:
        return {}
    return {}


def inspect_csv(path: str, max_sample_rows: int = 50000) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        cols = list(reader.fieldnames or [])
        n_rows = 0
        missing: Counter[str] = Counter()
        str_lens: dict[str, list[int]] = {c: [] for c in cols}
        uniq_vals: dict[str, set[str]] = {c: set() for c in cols}
        scripts: Counter[str] = Counter()
        exact_texts: set[str] = set()
        text_col_guess = max(cols, key=lambda c: 1 if "text" in c.lower() or "msg" in c.lower() else 0) if cols else None

        for row in reader:
            n_rows += 1
            for c in cols:
                v = row.get(c, "")
                if v is None or v == "" or v.strip().lower() in ("nan", "null", "none"):
                    missing[c] += 1
                elif n_rows <= max_sample_rows:
                    str_lens[c].append(len(v))
                    if len(uniq_vals[c]) < 5000:
                        uniq_vals[c].add(v)
            if text_col_guess and n_rows <= max_sample_rows:
                txt = row.get(text_col_guess, "") or ""
                scripts[_script_bucket(txt)] += 1
                exact_texts.add(txt)

    col_summary: dict[str, Any] = {}
    for c in cols:
        info: dict[str, Any] = {
            "missing": int(missing[c]),
            "missing_pct": round(100.0 * missing[c] / max(1, n_rows), 2),
            "approx_unique": len(uniq_vals[c]),
        }
        if str_lens[c]:
            info["char_len"] = _quantiles(str_lens[c])
        if 1 < len(uniq_vals[c]) <= 20:
            info["sample_values"] = sorted(uniq_vals[c])[:20]
        col_summary[c] = info

    return {
        "kind": "csv",
        "path": path,
        "bytes": os.path.getsize(path),
        "rows": n_rows,
        "columns": cols,
        "col_summary": col_summary,
        "text_col_guess": text_col_guess,
        "script_mix_sampled": dict(scripts),
        "unique_text_ratio_sampled": round(len(exact_texts) / max(1, min(n_rows, max_sample_rows)), 4),
    }


def inspect_jsonl(path: str, max_rows: int = 50000) -> dict[str, Any]:
    keys: Counter[str] = Counter()
    n = 0
    with open(path, "r", encoding="utf-8") as f:
        for ln in f:
            ln = ln.strip()
            if not ln:
                continue
            n += 1
            if n <= max_rows:
                try:
                    obj = json.loads(ln)
                    if isinstance(obj, dict):
                        keys.update(obj.keys())
                except Exception:
                    pass
    return {"kind": "jsonl", "path": path, "bytes": os.path.getsize(path), "rows": n, "keys": dict(keys)}


def scan_data_dir(data_dir: str, out_dir: str, media_sample: int = 500) -> dict[str, Any]:
    """Scan CSV/JSONL/media inside `data_dir` and emit `eda.json` + `eda.md`."""
    entries: list[dict[str, Any]] = []
    ext_counts: Counter[str] = Counter()
    media_stats: dict[str, list[dict[str, Any]]] = {"image": [], "audio": []}

    for root, _, files in os.walk(data_dir):
        for fn in sorted(files):
            if fn.startswith("."):
                continue
            ext = os.path.splitext(fn)[1].lower()
            ext_counts[ext] += 1
            full = os.path.join(root, fn)
            if ext == ".csv":
                entries.append(inspect_csv(full))
            elif ext == ".jsonl":
                entries.append(inspect_jsonl(full))
            elif ext in (".png", ".jpg", ".jpeg") and len(media_stats["image"]) < media_sample:
                meta = probe_media(full)
                if meta:
                    media_stats["image"].append(meta)
            elif ext == ".wav" and len(media_stats["audio"]) < media_sample:
                meta = probe_media(full)
                if meta:
                    media_stats["audio"].append(meta)

    media_summary: dict[str, Any] = {}
    if media_stats["image"]:
        media_summary["image"] = {
            "sampled": len(media_stats["image"]),
            "w": _quantiles([m["w"] for m in media_stats["image"]]),
            "h": _quantiles([m["h"] for m in media_stats["image"]]),
        }
    if media_stats["audio"]:
        media_summary["audio"] = {
            "sampled": len(media_stats["audio"]),
            "sec": _quantiles([m["sec"] for m in media_stats["audio"]]),
            "sample_rates": sorted({m["sr"] for m in media_stats["audio"]}),
        }

    report = {"data_dir": data_dir, "extension_counts": dict(ext_counts), "files": entries, "media": media_summary}
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "eda.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    md_lines = [f"# Universal Day-0 EDA Report\n", f"- **Data Dir:** `{data_dir}`", f"- **File Extensions:** `{dict(ext_counts)}`\n"]
    if media_summary:
        md_lines.append(f"- **Media Probes:** `{json.dumps(media_summary)}`\n")
    for item in entries:
        md_lines.append(f"## `{os.path.basename(item['path'])}` ({item['kind']}, {item['rows']} rows)")
        if item["kind"] == "csv":
            md_lines.append(f"- Columns: `{item['columns']}`")
            if item.get("script_mix_sampled"):
                md_lines.append(f"- Script mix: `{item['script_mix_sampled']}` | Unique ratio: `{item['unique_text_ratio_sampled']}`")
            for c, cs in item["col_summary"].items():
                clen = cs.get("char_len", {})
                md_lines.append(
                    f"  - `{c}`: missing={cs['missing']} ({cs['missing_pct']}%), uniq≈{cs['approx_unique']}"
                    + (f", len(p50/p95/max)={clen.get('p50')}/{clen.get('p95')}/{clen.get('max')}" if clen else "")
                )
        md_lines.append("")
    with open(os.path.join(out_dir, "eda.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines))
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--data-dir", default=os.path.join(_ROOT, "data"))
    p.add_argument("--out-dir", default=os.path.join(_ROOT, "outputs"))
    args = p.parse_args()
    rep = scan_data_dir(args.data_dir, args.out_dir)
    print(f"[EDA] Scanned {len(rep['files'])} structured file(s); extensions={rep['extension_counts']}")
