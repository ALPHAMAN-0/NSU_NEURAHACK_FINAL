"""Leakage prevention, full-corpus MinHash deduplication, union-find grouping, and shortcut auditing.

Wave-2 hardened (W2-09, W2-10, W2-17, W2-47, W2-48, W2-54).
"""

from __future__ import annotations

import hashlib
import random
import re
import unicodedata
from collections import defaultdict
from typing import Any, Iterable, Iterator, Sequence

import numpy as np


def _norm_guard(text: str) -> str:
    return unicodedata.normalize("NFKC", "" if text is None else str(text)).strip()


def _variants(text: str) -> Iterator[str]:
    """Generate raw + canonicalized guard variants so normalization never bypasses FitGuard (W2-09)."""
    s = "" if text is None else str(text)
    yield s
    ng = _norm_guard(s)
    yield ng
    yield re.sub(r"\s+", " ", ng).strip().lower()
    try:
        from src.text_views import light_canon  # lazy import avoids circular dependency

        lc_raw = light_canon(s)
        lc_fold = light_canon(s, fold_confusables=True)
        yield lc_raw
        yield lc_fold
        yield re.sub(r"\s+", " ", lc_raw).strip().lower()
        yield re.sub(r"\s+", " ", lc_fold).strip().lower()
    except Exception:
        pass


def _hash_str(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8", errors="replace")).hexdigest()


def _extract_texts(X: Any) -> list[str]:
    """Extract text representations for checked_fit; returns [] for numeric/sparse so caller must pass texts=."""
    if X is None:
        return []
    if isinstance(X, (list, tuple)):
        return [str(x) for x in X]
    if hasattr(X, "to_dict"):
        try:
            return [" ".join(f"{k}={v}" for k, v in row.items()) for row in X.to_dict("records")]
        except Exception:
            return []
    if isinstance(X, np.ndarray):
        if X.dtype.kind in ("U", "S", "O"):
            return [str(x) for x in X.ravel()]
        return []
    # Sparse matrices / numeric tensors / unknown containers must NOT be stringified via repr
    if hasattr(X, "toarray") or hasattr(X, "tocsr") or hasattr(X, "dtype"):
        return []
    try:
        return [str(x) for x in X]
    except Exception:
        return []


class FitGuard:
    """Guard every .fit() call using non-overwriting, canonicalization-aware named eval hash sets."""

    SETS: dict[str, set[str]] = {}
    RAW_SEEN: dict[str, set[str]] = {}
    RAW_COUNTS: dict[str, int] = {}

    @classmethod
    def register(cls, name: str, texts: Iterable[str]) -> int:
        """Register raw + canonicalized SHA-256 hashes idempotently under a named eval split (W2-09)."""
        raw_list = [str(t) for t in texts]
        hashes = {_hash_str(v) for t in raw_list for v in _variants(t)}
        cls.SETS[name] = cls.SETS.get(name, set()) | hashes
        seen = cls.RAW_SEEN.setdefault(name, set())
        seen.update(raw_list)
        cls.RAW_COUNTS[name] = len(seen)
        return len(cls.SETS[name])

    @classmethod
    def register_frame(cls, name: str, df: Any, text_cols: Sequence[str] = ()) -> int:
        """Register DataFrame rows and explicit text columns for tabular/NLP leakage protection (W2-10)."""
        rows = [" ".join(f"{k}={v}" for k, v in r.items()) for r in df.to_dict("records")]
        cls.register(name, rows)
        for col in text_cols:
            if col in df.columns:
                cls.register(name, df[col].astype(str).tolist())
        return len(cls.SETS.get(name, ()))

    @classmethod
    def register_eval(cls, texts: Iterable[str], name: str = "eval") -> int:
        return cls.register(name, texts)

    @classmethod
    def reset(cls) -> None:
        cls.SETS.clear()
        cls.RAW_SEEN.clear()
        cls.RAW_COUNTS.clear()

    @classmethod
    def check(cls, texts: Iterable[str], require_armed: bool = True) -> None:
        if not cls.SETS:
            if require_armed:
                raise RuntimeError("FitGuard not armed: call FitGuard.register(...) before .fit()")
            return
        for t in texts:
            for v in _variants(t):
                hv = _hash_str(v)
                for name, hash_set in cls.SETS.items():
                    assert hv not in hash_set, f"RULE VIOLATION: '{name}' eval text reached a .fit() call"


def checked_fit(estimator: Any, X: Any, y: Any = None, texts: Iterable[str] | None = None, **kwargs: Any) -> Any:
    """Fail-loud FitGuard wrapper (raises if X is numeric/sparse without explicit texts=) (W2-10)."""
    items = list(texts) if texts is not None else _extract_texts(X)
    if not items and FitGuard.SETS:
        raise RuntimeError(
            "checked_fit: cannot extract text from X; pass texts= explicitly "
            "(numeric/sparse/DataFrame X gives NO leakage protection otherwise)"
        )
    FitGuard.check(items)
    if y is not None:
        return estimator.fit(X, y, **kwargs)
    return estimator.fit(X, **kwargs)


def shingles(text: str, k: int = 5) -> set[str]:
    s = re.sub(r"\s+", " ", ("" if text is None else str(text)).lower()).strip()
    if not s:
        return {""}
    return {s[i : i + k] for i in range(max(1, len(s) - k + 1))}


class MinHasher:
    """Vectorized deterministic MinHash signature generator with uniform stride sampling (W2-47)."""

    def __init__(self, num_perm: int = 64, seed: int = 7, max_shingles: int = 64) -> None:
        rng = random.Random(seed)
        self.P = (1 << 31) - 1
        self.a = np.array([rng.randrange(1, 2**31 - 1) for _ in range(num_perm)], dtype=np.int64)[:, None]
        self.b = np.array([rng.randrange(0, 2**31 - 1) for _ in range(num_perm)], dtype=np.int64)[:, None]
        self.num_perm = num_perm
        self.max_shingles = max_shingles

    def sig(self, sh: set[str]) -> tuple[int, ...]:
        if not sh:
            return (0,) * self.num_perm
        hs = sorted(
            int.from_bytes(hashlib.blake2b(x.encode("utf-8"), digest_size=4).digest(), "little")
            for x in sh
        )
        if len(hs) > self.max_shingles:
            step = max(1, len(hs) // self.max_shingles)
            hs = hs[::step][: self.max_shingles]
        arr = np.asarray(hs, dtype=np.int64)[None, :]
        vals = (self.a * arr + self.b) % self.P
        return tuple(int(v) for v in vals.min(axis=1))


def near_dup_mask(
    ref_texts: Sequence[str],
    cand_texts: Sequence[str],
    thr: float = 0.85,
    num_perm: int = 64,
    bands: int = 16,
    k: int = 5,
    max_bucket: int = 256,
    max_cands: int = 512,
) -> list[bool]:
    """Return boolean mask over `cand_texts` where True means keep (no exact/near-dup in `ref_texts`)."""
    assert num_perm % bands == 0, "num_perm must be divisible by bands"
    ref_norm = [_norm_guard(t).lower() for t in ref_texts]
    cand_norm = [_norm_guard(t).lower() for t in cand_texts]
    ref_exact = {_hash_str(t) for t in ref_norm}

    mh = MinHasher(num_perm=num_perm)
    rows = num_perm // bands
    buckets: dict[tuple[int, tuple[int, ...]], list[int]] = defaultdict(list)
    ref_sh: dict[int, set[str]] = {}

    for i, t in enumerate(ref_norm):
        sig = mh.sig(shingles(t, k=k))
        for b in range(bands):
            key = (b, sig[b * rows : (b + 1) * rows])
            if len(buckets[key]) < max_bucket:
                buckets[key].append(i)

    keep: list[bool] = []
    for t in cand_norm:
        if _hash_str(t) in ref_exact:
            keep.append(False)
            continue
        cs = shingles(t, k=k)
        sig = mh.sig(cs)
        hit: set[int] = set()
        for b in range(bands):
            hit.update(buckets.get((b, sig[b * rows : (b + 1) * rows]), ()))
            if len(hit) >= max_cands:
                break
        if not hit:
            keep.append(True)
            continue
        dup = False
        for i in list(hit)[:max_cands]:
            if i not in ref_sh:
                ref_sh[i] = shingles(ref_norm[i], k=k)
            ts = ref_sh[i]
            if abs(len(cs) - len(ts)) > (1.0 - thr) * max(len(cs), len(ts)):
                continue
            j = len(cs & ts) / max(1, len(cs | ts))
            if j >= thr:
                dup = True
                break
        keep.append(not dup)
    return keep


def prune_train_against_val(train_texts: Sequence[str], val_texts: Sequence[str], thr: float = 0.80) -> list[bool]:
    """Correct pruning direction (W2-17): returns mask over `train_texts` dropping near-dups of `val_texts`."""
    return near_dup_mask(ref_texts=val_texts, cand_texts=train_texts, thr=thr)


def assert_group_disjoint(train_groups: Sequence[Any], val_groups: Sequence[Any]) -> None:
    """Assert zero group overlap between training and validation splits (W2-17)."""
    inter = set(np.asarray(train_groups).tolist()) & set(np.asarray(val_groups).tolist())
    assert not inter, f"RULE VIOLATION: {len(inter)} group(s) shared between train and val"


def groupify(
    texts: Sequence[str],
    source_tags: Sequence[str],
    thr: float = 0.80,
    num_perm: int = 64,
    bands: int = 16,
    k: int = 5,
    max_bucket: int = 256,
    max_cands: int = 512,
) -> list[int]:
    """Derive bounded O(N) union-find group IDs across train-side splits ONLY (W2-54, L4)."""
    allowed = {"train", "seed", "gold", "ood"}
    assert len(texts) == len(source_tags), "texts and source_tags length mismatch"
    assert set(source_tags) <= allowed, f"RULE VIOLATION: disallowed source_tags {set(source_tags) - allowed}"
    assert len(texts) <= 200_000, f"groupify cap exceeded ({len(texts)} > 200000); test must not be groupified"
    assert num_perm % bands == 0, "num_perm must be divisible by bands"

    n = len(texts)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    norm_texts = [_norm_guard(t).lower() for t in texts]
    exact_first: dict[str, int] = {}
    for i, t in enumerate(norm_texts):
        h = _hash_str(t)
        if h in exact_first:
            union(i, exact_first[h])
        else:
            exact_first[h] = i

    mh = MinHasher(num_perm=num_perm)
    rows = num_perm // bands
    buckets: dict[tuple[int, tuple[int, ...]], list[int]] = defaultdict(list)
    sh_cache: dict[int, set[str]] = {}

    for i, t in enumerate(norm_texts):
        sh_i = shingles(t, k=k)
        sh_cache[i] = sh_i
        sig = mh.sig(sh_i)
        cands: set[int] = set()
        for b in range(bands):
            key = (b, sig[b * rows : (b + 1) * rows])
            cands.update(buckets[key])
            if len(buckets[key]) < max_bucket:
                buckets[key].append(i)
        for j in list(cands)[:max_cands]:
            if find(i) == find(j):
                continue
            sh_j = sh_cache[j]
            if abs(len(sh_i) - len(sh_j)) > (1.0 - thr) * max(len(sh_i), len(sh_j)):
                continue
            jac = len(sh_i & sh_j) / max(1, len(sh_i | sh_j))
            if jac >= thr:
                union(i, j)

    return [find(i) for i in range(n)]


def shortcut_audit(
    vectorizer: Any,
    clf_or_coef: Any,
    class_names: Sequence[str],
    k: int = 30,
    audited_texts: Iterable[str] | None = None,
    X_val: Any = None,
    y_val: Any = None,
) -> dict[str, Any]:
    """Return top-k discriminative features per class with shape/length assertions (W2-48, F16)."""
    if audited_texts is not None:
        FitGuard.check(audited_texts)

    vocab = np.asarray(vectorizer.get_feature_names_out())
    if isinstance(clf_or_coef, np.ndarray):
        coefs = clf_or_coef
    elif hasattr(clf_or_coef, "coef_"):
        coefs = np.asarray(clf_or_coef.coef_)
    elif hasattr(clf_or_coef, "feature_importances_"):
        imp = np.asarray(clf_or_coef.feature_importances_)
        assert len(imp) == len(vocab), f"feature_importances_ len {len(imp)} != vocab len {len(vocab)}"
        top = vocab[np.argsort(imp)[-k:][::-1]]
        return {"feature_importances_top": list(top)}
    elif X_val is not None and y_val is not None:
        from sklearn.inspection import permutation_importance

        res = permutation_importance(clf_or_coef, X_val, y_val, n_repeats=3, random_state=42)
        assert len(res.importances_mean) == len(vocab), "permutation_importance len != vocab len"
        top = vocab[np.argsort(res.importances_mean)[-k:][::-1]]
        return {"permutation_importance_top": list(top)}
    else:
        raise ValueError("shortcut_audit requires coef_, feature_importances_, ndarray, or (X_val, y_val)")

    report: dict[str, Any] = {}
    if coefs.ndim == 1 or (coefs.shape[0] == 1 and len(class_names) == 2):
        w = coefs.ravel()
        assert len(w) == len(vocab), f"coef len {len(w)} != vocab len {len(vocab)}"
        order = np.argsort(w)
        report[str(class_names[0])] = list(vocab[order[:k]])
        report[str(class_names[1])] = list(vocab[order[-k:][::-1]])
        return report

    assert coefs.shape[0] == len(class_names), f"coefs rows {coefs.shape[0]} != n_classes {len(class_names)}"
    assert coefs.shape[1] == len(vocab), f"coefs cols {coefs.shape[1]} != vocab len {len(vocab)}"
    for c, name in enumerate(class_names):
        order = np.argsort(coefs[c])
        report[str(name)] = {
            "pos": list(vocab[order[-k:][::-1]]),
            "neg": list(vocab[order[:k]]),
        }
    return report
