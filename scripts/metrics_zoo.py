"""Unified competition metric dispatcher, composite scorer, and per-slice diagnostics.

Wave-2 hardened (W2-06 multilabel safety, W2-38 active composite weights, W2-43 ECE bin 0, F13 qwk/rmsle/recall@k).
"""

from __future__ import annotations

from typing import Any, Sequence

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    brier_score_loss,
    cohen_kappa_score,
    f1_score,
    log_loss,
    mean_absolute_error,
    mean_squared_error,
    r2_score,
    roc_auc_score,
)


def compute_ece(conf: np.ndarray, correct: np.ndarray, bins: int = 15) -> float:
    """Compute ECE inclusive of conf==0.0 in bin 0 (W2-43)."""
    conf_a = np.asarray(conf, dtype=np.float64)
    corr_a = np.asarray(correct, dtype=np.float64)
    edges = np.linspace(0.0, 1.0, bins + 1)
    ece = 0.0
    for i in range(bins):
        lo_ok = (conf_a >= edges[i]) if i == 0 else (conf_a > edges[i])
        m = lo_ok & (conf_a <= edges[i + 1])
        if m.sum():
            ece += float(m.mean() * abs(conf_a[m].mean() - corr_a[m].mean()))
    return float(ece)


def recall_at_k(y_true_indices: Sequence[Any], ranked_lists: Sequence[Sequence[Any]], k: int = 5) -> float:
    """Retrieval Recall@k over ranked candidate lists (F13)."""
    hits = 0
    for gt, cands in zip(y_true_indices, ranked_lists):
        gt_set = set(gt) if isinstance(gt, (list, tuple, set)) else {gt}
        if gt_set & set(list(cands)[:k]):
            hits += 1
    return float(hits / max(1, len(y_true_indices)))


def score_metric(
    metric: str,
    y_true: np.ndarray,
    y_pred_or_prob: np.ndarray,
    task: str = "multiclass",
    threshold: float = 0.5,
    k: int = 5,
) -> float:
    """Evaluate a named metric cleanly without argmaxing multilabel matrices (W2-06, F13)."""
    m = metric.lower()
    if m == "recall_at_k":
        return recall_at_k(y_true, y_pred_or_prob, k=k)

    y = np.asarray(y_true)
    p = np.asarray(y_pred_or_prob)

    if m in ("multilabel_f1_macro", "multilabel_f1_micro", "multilabel_f1_samples"):
        hard = (p >= threshold).astype(int) if p.dtype.kind == "f" else p.astype(int)
        avg = m.split("_")[-1]
        return float(f1_score(y, hard, average=avg, zero_division=0))
    if task == "multilabel":
        raise ValueError("Use 'multilabel_f1_macro|micro|samples' for multi-label targets (W2-06)")

    if task == "binary" and p.ndim == 1 and p.dtype.kind == "f" and m in ("macro_f1", "micro_f1", "weighted_f1", "accuracy"):
        p = (p >= threshold).astype(int)

    if m == "macro_f1":
        pred = p.argmax(axis=1) if p.ndim == 2 else p
        return float(f1_score(y, pred, average="macro", zero_division=0))
    if m == "micro_f1":
        pred = p.argmax(axis=1) if p.ndim == 2 else p
        return float(f1_score(y, pred, average="micro", zero_division=0))
    if m == "weighted_f1":
        pred = p.argmax(axis=1) if p.ndim == 2 else p
        return float(f1_score(y, pred, average="weighted", zero_division=0))
    if m == "accuracy":
        pred = p.argmax(axis=1) if p.ndim == 2 else p
        return float(accuracy_score(y, pred))
    if m == "qwk":
        pred = p.argmax(axis=1) if p.ndim == 2 else p
        return float(cohen_kappa_score(y, pred, weights="quadratic"))
    if m == "roc_auc":
        if p.ndim == 2 and p.shape[1] == 2:
            return float(roc_auc_score(y, p[:, 1]))
        if p.ndim == 2:
            return float(roc_auc_score(y, p, multi_class="ovr", average="macro"))
        return float(roc_auc_score(y, p))
    if m == "log_loss":
        return float(log_loss(y, np.clip(p, 1e-7, 1.0 - 1e-7)))
    if m == "brier":
        return float(brier_score_loss(y, np.clip(p, 1e-7, 1.0 - 1e-7)))
    if m == "rmse":
        return float(np.sqrt(mean_squared_error(y, p)))
    if m == "rmsle":
        return float(np.sqrt(mean_squared_error(np.log1p(np.clip(y, 0.0, None)), np.log1p(np.clip(p, 0.0, None)))))
    if m == "mae":
        return float(mean_absolute_error(y, p))
    if m == "r2":
        return float(r2_score(y, p))
    raise ValueError(f"Unknown metric: {metric}")


def compute_composite(metrics: dict[str, float], weights: dict[str, float], required: Sequence[str] = ()) -> float:
    """Compute scalar composite over active weights, asserting required keys (W2-38)."""
    for req in required:
        assert req in metrics, f"Missing required composite metric: {req}"
    active = [k for k in weights if k in metrics]
    assert active, "No weighted metrics present in composite inputs"
    total_w = sum(abs(weights[k]) for k in active) or 1.0
    return float(sum(weights[k] * metrics[k] for k in active) / total_w)


def per_slice_metrics(
    metric: str,
    y_true: np.ndarray,
    y_pred_or_prob: np.ndarray,
    slices: Sequence[str],
    min_count: int = 5,
    task: str = "multiclass",
) -> dict[str, dict[str, Any]]:
    y = np.asarray(y_true)
    p = np.asarray(y_pred_or_prob)
    s_arr = np.asarray(slices)
    out: dict[str, dict[str, Any]] = {}
    for val in sorted(set(s_arr.tolist()), key=str):
        mask = s_arr == val
        n = int(mask.sum())
        if n < min_count:
            out[str(val)] = {"n": n, "score": None}
            continue
        try:
            sc = score_metric(metric, y[mask], p[mask], task=task)
        except Exception:
            sc = None
        out[str(val)] = {"n": n, "score": None if sc is None else round(sc, 5)}
    return out
