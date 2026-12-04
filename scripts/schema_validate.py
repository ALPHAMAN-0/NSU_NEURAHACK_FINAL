"""Submission validator + recursive notebook/bundle secret scanner.

Wave-2 hardened (W2-01, W2-08, W2-45, W2-46, W2-59).
"""

from __future__ import annotations

import csv
import glob
import hashlib
import html
import json
import math
import os
import re
from typing import Any, Callable, Iterable, Sequence

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# W2-01: Contextual 32-hex detector so cache hashes like {"_key": "<32-hex>"} never false-positive
SECRET_PATTERNS = [
    r"nvapi-[A-Za-z0-9_\-]{20,}",
    r"sk-[A-Za-z0-9]{20,}",
    r"AIza[0-9A-Za-z_\-]{35}",
    r"KGAT_[A-Za-z0-9]{10,}",
    r'(?i)"(?:key|api_key|apikey|access_token|secret)"\s*:\s*"[a-f0-9]{32}"',
    r"(?i)kaggle[_-]?(?:api)?[_-]?(?:key|token)\s*[:=]\s*\S{16,}",
    r"(?i)bearer\s+[A-Za-z0-9_\-\.]{20,}",
    r"(?i)api[_-]?key\s*[:=]\s*['\"][^'\"]{12,}",
]

SECRET_BYTES_PATTERNS = [p.encode("ascii") for p in SECRET_PATTERNS]
_SAFE_HEX_CTX_BYTES = re.compile(rb'"_key"\s*:\s*"[a-f0-9]{32}"')

# W2-08: Exact sensitive filenames only (allows src/tokenizer_utils.py, data/tokenizers_pin.txt)
BANNED_MEMBER_RE = re.compile(
    r"(^|[\\/])(\.env(\.[A-Za-z0-9_]+)?|kaggle\.json|id_rsa|.*\.pem|.*\.p12|"
    r"credentials?\.json|secrets?\.(json|ya?ml|txt)|access_token)$",
    re.I,
)

_ID_COL_RE = re.compile(r"^(id|.*_id|Id|ID)$")


def _infer_bounds(tmpl_rows: list[dict[str, str]], id_col: str) -> dict[str, tuple[float | None, float | None, bool]]:
    bounds: dict[str, tuple[float | None, float | None, bool]] = {}
    if not tmpl_rows:
        return bounds
    for col in tmpl_rows[0].keys():
        if col == id_col:
            continue
        vals = [r.get(col, "").strip() for r in tmpl_rows[:500] if r.get(col, "").strip()]
        if not vals:
            continue
        try:
            floats = [float(v) for v in vals]
            if all(float(int(x)) == x for x in floats):
                bounds[col] = (0.0, None, True)
            else:
                bounds[col] = (0.0, 1.0, False)
        except Exception:
            pass
    return bounds


def validate_submission(
    sub_path: str,
    template_path: str,
    invariants: Sequence[Callable[[dict[str, str]], bool]] = (),
    numeric_bounds: dict[str, tuple[float | None, float | None, bool]] | None = None,
    strict: bool = True,
) -> dict[str, Any]:
    """Validate submission CSV against template (regex ID col, inferred bounds, 1000-err cap) (W2-45, W2-59)."""
    with open(sub_path, "r", encoding="utf-8-sig", newline="") as f:
        sub_rows = list(csv.DictReader(f))
        sub_cols = list(sub_rows[0].keys()) if sub_rows else []
    with open(template_path, "r", encoding="utf-8-sig", newline="") as f:
        tmpl_rows = list(csv.DictReader(f))
        tmpl_cols = list(tmpl_rows[0].keys()) if tmpl_rows else []

    errs: list[str] = []
    if not sub_rows:
        errs.append("submission CSV is empty")
    if not tmpl_rows:
        errs.append("template CSV is empty")
    if sub_cols and tmpl_cols and sub_cols != tmpl_cols:
        errs.append(f"columns {sub_cols} != {tmpl_cols}")
    if len(sub_rows) != len(tmpl_rows):
        errs.append(f"rows {len(sub_rows)} != {len(tmpl_rows)}")

    id_col = ""
    if sub_rows and tmpl_rows:
        id_matches = [c for c in tmpl_cols if _ID_COL_RE.match(c)]
        id_col = id_matches[0] if id_matches else tmpl_cols[0]
        ka = [r.get(id_col) for r in sub_rows]
        kb = [r.get(id_col) for r in tmpl_rows]
        if len(set(ka)) != len(ka):
            errs.append(f"duplicate IDs in column '{id_col}'")
        if ka != kb:
            errs.append(f"ID order/set mismatch on '{id_col}'")

    bounds = numeric_bounds if numeric_bounds is not None else _infer_bounds(tmpl_rows, id_col)
    for i, r in enumerate(sub_rows):
        if len(errs) >= 1000:
            break
        for k, v in r.items():
            if v is None or v == "" or v.strip().lower() in ("nan", "null", "none", "inf", "-inf"):
                errs.append(f"row {i} col '{k}' empty/invalid: {v!r}")
                continue
            if k in bounds:
                lo, hi, must_int = bounds[k]
                try:
                    val = float(v)
                    if not math.isfinite(val):
                        errs.append(f"row {i} col '{k}' non-finite: {v!r}")
                    elif must_int and not float(int(val)) == val:
                        errs.append(f"row {i} col '{k}' not integer: {v!r}")
                    elif (lo is not None and val < lo) or (hi is not None and val > hi):
                        errs.append(f"row {i} col '{k}' out of [{lo}, {hi}]: {val}")
                except Exception:
                    errs.append(f"row {i} col '{k}' non-numeric: {v!r}")
        for fn in invariants:
            if not fn(r):
                errs.append(f"row {i} invariant {fn.__name__} failed: {str(r)[:200]}")

    with open(sub_path, "rb") as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    rep = {"ok": not errs, "n": len(sub_rows), "sha256": sha, "errors": errs[:25], "n_errors": len(errs)}
    print(json.dumps(rep, indent=2))
    if strict and errs:
        raise RuntimeError(f"Submission validation failed with {len(errs)} error(s): {errs[:3]}")
    return rep


def _walk_json(obj: Any) -> Iterable[str]:
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, list):
        strs = [x for x in obj if isinstance(x, str)]
        if strs:
            yield "".join(strs)
        for x in obj:
            yield from _walk_json(x)
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _walk_json(v)


def scan_notebook(path: str) -> list[dict[str, Any]]:
    """Deep-scan .ipynb JSON (cells, outputs, text/html HTML-unescaped, metadata) for secrets (W2-46, S1)."""
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        nb = json.load(f)
    hits: list[dict[str, Any]] = []
    n_images = 0
    for cell in nb.get("cells", []):
        for out in cell.get("outputs", []):
            data = out.get("data", {})
            if isinstance(data, dict):
                n_images += sum(1 for k in data if str(k).startswith("image/"))

    for s in _walk_json(nb):
        variants = [s]
        if "\\u" in s or "\\x" in s:
            try:
                variants.append(s.encode("utf-8").decode("unicode_escape", errors="ignore"))
            except Exception:
                pass
        if "<" in s or "&" in s:
            variants.append(html.unescape(re.sub(r"<[^>]+>", " ", s)))
        for v in variants:
            for pat in SECRET_PATTERNS:
                for m in re.finditer(pat, v):
                    hits.append({"file": path, "kind": pat[:28], "preview": m.group(0)[:8] + "..."})
    if n_images:
        print(f"[SECRETS] Note: {os.path.basename(path)} contains {n_images} image/* output(s) (not text-scanned)")
    return hits


def scan_bundle_members(members: Sequence[tuple[str, str]]) -> None:
    """Verify `(disk_path, archive_name)` pairs before LZMA/ZIP encoding (W2-01, W2-08, S2)."""
    for disk_path, arc_name in members:
        if BANNED_MEMBER_RE.search(arc_name):
            raise RuntimeError(f"Banned bundle member name: {arc_name}")
        with open(disk_path, "rb") as f:
            blob = _SAFE_HEX_CTX_BYTES.sub(b'"_key":"<SAFE>"', f.read())
        for pat in SECRET_BYTES_PATTERNS:
            if re.search(pat, blob):
                raise RuntimeError(f"Secret pattern detected inside bundle member: {arc_name}")


def scan_secrets(paths: Sequence[str], strict: bool = True) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for p in paths:
        if not os.path.exists(p) or os.path.isdir(p):
            continue
        if p.lower().endswith(".ipynb"):
            hits.extend(scan_notebook(p))
            continue
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            txt = f.read()
        for pat in SECRET_PATTERNS:
            for m in re.finditer(pat, txt):
                hits.append({"file": p, "at": m.start(), "kind": pat[:28]})
    status = "CLEAN" if not hits else f"LEAK ({len(hits)} hits)"
    print(f"[SECRETS] {status}")
    if strict and hits:
        raise RuntimeError(f"Secret scan failed: {hits[:5]}")
    return hits


if __name__ == "__main__":
    targets = sorted(
        set(
            glob.glob(os.path.join(_ROOT, "notebooks", "*.ipynb"))
            + glob.glob(os.path.join(_ROOT, "scripts", "*.py"))
            + glob.glob(os.path.join(_ROOT, "src", "*.py"))
            + glob.glob(os.path.join(_ROOT, "tests", "*.py"))
            + glob.glob(os.path.join(_ROOT, "docs", "*.md"))
            + glob.glob(os.path.join(_ROOT, "*.md"))
        )
    )
    scan_secrets(targets, strict=True)
