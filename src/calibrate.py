"""OOF validation harness, metric-aware cross-fitted thresholds, and nested confidence calibration.

Wave-2 hardened (W2-12, W2-13, W2-14, W2-24, W2-25, W2-26, W2-27, W2-28, W2-29, W2-43).
"""

from __future__ import annotations

import math
from typing import Callable

import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.model_selection import GroupKFold, StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def softmax(x: np.ndarray) -> np.ndarray:
    x_arr = np.asarray(x, dtype=np.float64)
    if x_arr.ndim == 1:
        x_arr = np.column_stack([np.zeros_like(x_arr), x_arr])
    e = np.exp(x_arr - x_arr.max(axis=1, keepdims=True))
    return e / e.sum(axis=1, keepdims=True)


class TempScaler:
    """Deterministic 2-stage 1D scalar temperature scaler supporting nll, brier, and brier_correct (W2-13)."""

    def __init__(self, objective: str = "brier_correct") -> None:
        assert objective in ("nll", "brier", "brier_correct"), f"Unsupported objective: {objective}"
        self.objective = objective
        self.T = 1.0

    def _loss(self, logits: np.ndarray, y: np.ndarray, T: float) -> float:
        P = softmax(logits / T)
        idx = np.arange(len(y))
        if self.objective == "nll":
            return float(-np.log(np.clip(P[idx, y], 1e-12, 1.0)).mean())
        if self.objective == "brier_correct":
            conf = P.max(axis=1)
            corr = (P.argmax(axis=1) == y).astype(np.float64)
            return float(np.mean((conf - corr) ** 2))
        one_hot = np.zeros_like(P)
        one_hot[idx, y] = 1.0
        return float(np.mean(np.sum((P - one_hot) ** 2, axis=1)))

    def fit(self, logits: np.ndarray, y: np.ndarray) -> "TempScaler":
        L = np.asarray(logits, dtype=np.float64)
        Y = np.asarray(y, dtype=np.int64)
        grid = np.geomspace(0.05, 20.0, 41)
        losses = [self._loss(L, Y, float(t)) for t in grid]
        best_i = int(np.argmin(losses))
        if best_i in (0, len(grid) - 1):
            print(f"[TempScaler] WARNING: optimal T near clamp boundary ({grid[best_i]:.3f})")
        lo = float(grid[max(0, best_i - 1)])
        hi = float(grid[min(len(grid) - 1, best_i + 1)])

        phi = (math.sqrt(5.0) - 1.0) / 2.0
        c = hi - phi * (hi - lo)
        d = lo + phi * (hi - lo)
        fc, fd = self._loss(L, Y, c), self._loss(L, Y, d)
        for _ in range(28):
            if fc < fd:
                hi, d, fd = d, c, fc
                c = hi - phi * (hi - lo)
                fc = self._loss(L, Y, c)
            else:
                lo, c, fc = c, d, fd
                d = lo + phi * (hi - lo)
                fd = self._loss(L, Y, d)
        self.T = float(0.5 * (lo + hi))
        return self

    def __call__(self, logits: np.ndarray) -> np.ndarray:
        return np.asarray(logits, dtype=np.float64) / self.T


def correctness_features(P: np.ndarray, per_model_preds: list[np.ndarray], meta: np.ndarray | None = None) -> np.ndarray:
    """Build uncertainty & inter-model agreement features with 1D/single-col probability guard (W2-24)."""
    P_arr = np.asarray(P, dtype=np.float64)
    if P_arr.ndim == 1 or P_arr.shape[1] == 1:
        p1 = np.clip(P_arr.ravel(), 0.0, 1.0)
        P_arr = np.column_stack([1.0 - p1, p1])
    s = np.sort(P_arr, axis=1)
    ent = -(np.clip(P_arr, 1e-9, 1.0) * np.log(np.clip(P_arr, 1e-9, 1.0))).sum(axis=1)
    pred = P_arr.argmax(axis=1)
    agree = (
        np.stack([(np.asarray(pm) == pred).astype(np.float32) for pm in per_model_preds], axis=1)
        if per_model_preds
        else np.ones((len(P_arr), 1), dtype=np.float32)
    )
    third = s[:, -3] if P_arr.shape[1] > 2 else np.zeros(len(P_arr), dtype=np.float32)
    cols = [s[:, -1], s[:, -1] - s[:, -2], third, ent, agree.mean(axis=1), agree.std(axis=1)]
    if meta is not None:
        m = np.asarray(meta, dtype=np.float32)
        cols.append(m if m.ndim == 2 else m[:, None])
    return np.column_stack(cols).astype(np.float32)


def _safe_splits(y: np.ndarray, groups: np.ndarray, n_splits: int, seed: int, task: str) -> list[tuple[np.ndarray, np.ndarray]]:
    n_groups = len(np.unique(groups))
    if n_groups < 2:
        raise ValueError(f"Need >= 2 distinct groups for CV; got {n_groups} (check pair_id/group_id)")
    k = max(2, min(n_splits, n_groups))
    dummy = np.zeros(len(y))
    if task == "regression":
        return list(GroupKFold(n_splits=k).split(dummy, y, groups))
    y_int = np.asarray(y, dtype=np.int64)
    min_cls_groups = min(len(np.unique(groups[y_int == c])) for c in np.unique(y_int))
    k_strat = min(k, min_cls_groups)
    if k_strat >= 2:
        return list(StratifiedGroupKFold(n_splits=k_strat, shuffle=True, random_state=seed).split(dummy, y_int, groups))
    return list(GroupKFold(n_splits=k).split(dummy, y_int, groups))


def oof_predict(
    P: np.ndarray,
    y: np.ndarray,
    groups: np.ndarray,
    fit_predict: Callable[[np.ndarray, np.ndarray, np.ndarray], np.ndarray],
    n_splits: int = 5,
    seed: int = 42,
    task: str = "classification",
) -> np.ndarray:
    P_arr = np.asarray(P)
    y_arr = np.asarray(y)
    g_arr = np.asarray(groups)
    splits = _safe_splits(y_arr, g_arr, n_splits=n_splits, seed=seed, task=task)
    oof = None
    for tr, te in splits:
        pred_te = np.asarray(fit_predict(P_arr[tr], y_arr[tr], P_arr[te]))
        if oof is None:
            oof = np.zeros((len(y_arr),) + pred_te.shape[1:], dtype=pred_te.dtype)
        oof[te] = pred_te
    assert oof is not None
    return oof


def fit_confidence(
    logits_oof: np.ndarray,
    y_oof: np.ndarray,
    per_model_oof: list[np.ndarray],
    meta_oof: np.ndarray | None = None,
    groups_oof: np.ndarray | None = None,
    objective: str = "brier_correct",
    prior_acc: float | None = None,
):
    """Nested OOF TempScaler + scaled LR/Isotonic correctness calibration (W2-12, W2-13, W2-25, W2-26)."""
    L = np.asarray(logits_oof, dtype=np.float64)
    Y = np.asarray(y_oof, dtype=np.int64)
    n = len(Y)
    g = np.arange(n) if groups_oof is None else np.asarray(groups_oof)

    ts_full = TempScaler(objective=objective).fit(L, Y)
    P_full = softmax(ts_full(L))
    correct = (P_full.argmax(axis=1) == Y).astype(int)

    if len(np.unique(correct)) < 2:
        # W2-25: Do not lock confidence to ~0.999 when GOLD has zero errors
        p_fb = float(np.clip(prior_acc, 1e-3, 1.0 - 1e-3)) if prior_acc is not None else None
        return ts_full, None, None, 0.5, p_fb

    use_iso = n >= 300
    splits = _safe_splits(correct, g, n_splits=5, seed=42, task="classification")
    oof_a = np.full(n, float(correct.mean()), dtype=np.float64)
    oof_b = np.full(n, float(correct.mean()), dtype=np.float64)

    for tr, te in splits:
        if len(np.unique(correct[tr])) < 2:
            c_tr = float(np.clip((correct[tr].sum() + 0.5) / (len(tr) + 1.0), 1e-3, 1.0 - 1e-3))
            oof_a[te] = c_tr
            oof_b[te] = c_tr
            continue
        ts_f = TempScaler(objective=objective).fit(L[tr], Y[tr])
        P_tr, P_te = softmax(ts_f(L[tr])), softmax(ts_f(L[te]))
        pm_tr = [np.asarray(pm)[tr] for pm in per_model_oof]
        pm_te = [np.asarray(pm)[te] for pm in per_model_oof]
        m_tr = None if meta_oof is None else np.asarray(meta_oof)[tr]
        m_te = None if meta_oof is None else np.asarray(meta_oof)[te]
        X_tr = correctness_features(P_tr, pm_tr, m_tr)
        X_te = correctness_features(P_te, pm_te, m_te)
        pmax_tr, pmax_te = P_tr.max(axis=1), P_te.max(axis=1)
        if use_iso:
            oof_a[te] = IsotonicRegression(out_of_bounds="clip").fit(pmax_tr, correct[tr]).predict(pmax_te)
        else:
            oof_a[te] = LogisticRegression(C=1.0, max_iter=500).fit(pmax_tr[:, None], correct[tr]).predict_proba(pmax_te[:, None])[:, 1]
        lr_pipe = make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=500))
        oof_b[te] = lr_pipe.fit(X_tr, correct[tr]).predict_proba(X_te)[:, 1]

    best_w, best_brier = 0.5, 1e9
    for w_cand in np.linspace(0.0, 1.0, 21):
        blend = np.clip(w_cand * oof_a + (1.0 - w_cand) * oof_b, 1e-3, 1.0 - 1e-3)
        brier = float(np.mean((blend - correct) ** 2))
        if brier < best_brier:
            best_brier, best_w = brier, float(w_cand)

    pmax_full = P_full.max(axis=1)
    X_full = correctness_features(P_full, per_model_oof, meta_oof)
    iso_final = (
        IsotonicRegression(out_of_bounds="clip").fit(pmax_full, correct)
        if use_iso
        else LogisticRegression(C=1.0, max_iter=500).fit(pmax_full[:, None], correct)
    )
    lr_final = make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=500)).fit(X_full, correct)
    return ts_full, iso_final, lr_final, best_w, float(correct.mean())


def predict_confidence(
    calibrator_tuple,
    logits: np.ndarray,
    per_model: list[np.ndarray],
    meta: np.ndarray | None = None,
) -> np.ndarray:
    ts, iso_or_platt, lr, w, p_fb = calibrator_tuple
    P = softmax(ts(logits))
    pmax = P.max(axis=1)
    if iso_or_platt is None or lr is None:
        if p_fb is None:
            return np.clip(pmax, 1e-3, 1.0 - 1e-3)
        return np.clip(0.75 * pmax + 0.25 * p_fb, 1e-3, 1.0 - 1e-3)
    if isinstance(iso_or_platt, IsotonicRegression):
        a = iso_or_platt.predict(pmax)
    else:
        a = iso_or_platt.predict_proba(pmax[:, None])[:, 1]
    b = lr.predict_proba(correctness_features(P, per_model, meta))[:, 1]
    return np.clip(w * a + (1.0 - w) * b, 1e-3, 1.0 - 1e-3)


def calibration_report(conf: np.ndarray, correct: np.ndarray, bins: int = 15) -> dict[str, float]:
    """Compute Brier, NLL, ECE (inclusive of 0.0 in bin 0, W2-43), and empirical accuracy."""
    conf_a = np.asarray(conf, dtype=float)
    corr_a = np.asarray(correct, dtype=float)
    brier = float(np.mean((conf_a - corr_a) ** 2))
    eps = 1e-7
    nll = float(-np.mean(corr_a * np.log(conf_a + eps) + (1.0 - corr_a) * np.log(1.0 - conf_a + eps)))
    edges = np.linspace(0.0, 1.0, bins + 1)
    ece = 0.0
    for i in range(bins):
        lo_ok = (conf_a >= edges[i]) if i == 0 else (conf_a > edges[i])
        m = lo_ok & (conf_a <= edges[i + 1])
        if m.sum():
            ece += float(m.mean() * abs(conf_a[m].mean() - corr_a[m].mean()))
    return {"brier": brier, "nll": nll, "ece": float(ece), "acc": float(corr_a.mean())}


def tune_multilabel_thresholds(
    P: np.ndarray,
    Y: np.ndarray,
    mask: np.ndarray | None = None,
    grid: np.ndarray | None = None,
    min_gain: float = 0.003,
) -> np.ndarray:
    """Tune per-label binary F1 thresholds safely handling empty masks and all-negative labels (W2-27)."""
    grid_vals = np.arange(0.30, 0.71, 0.02) if grid is None else grid
    thr = np.full(P.shape[1], 0.5)
    sel = np.ones(len(P), dtype=bool) if mask is None else np.asarray(mask, dtype=bool)
    if int(sel.sum()) == 0:
        return thr
    for j in range(P.shape[1]):
        y_col = Y[sel, j].astype(int)
        if int(y_col.sum()) == 0:
            thr[j] = 1.01
            continue
        best_t = 0.5
        best_f = f1_score(y_col, (P[sel, j] >= 0.5).astype(int), zero_division=0)
        for t in grid_vals:
            f = f1_score(y_col, (P[sel, j] >= t).astype(int), zero_division=0)
            if f > best_f + min_gain:
                best_f, best_t = f, float(t)
        thr[j] = best_t
    return thr


def tune_macro_thresholds(
    P: np.ndarray,
    Y: np.ndarray,
    n_classes: int | None = None,
    grid: np.ndarray | None = None,
    min_gain: float = 0.003,
    shrink: float = 0.5,
) -> np.ndarray:
    """Tune per-class additive log-prob offsets only over classes present in Y with shrinkage (W2-28)."""
    nc = n_classes if n_classes is not None else P.shape[1]
    grid_vals = np.arange(-0.6, 0.61, 0.05) if grid is None else grid
    base = np.log(np.clip(P, 1e-6, 1.0))
    present = np.unique(Y)
    off = np.zeros(nc)
    best = f1_score(Y, base.argmax(axis=1), labels=present, average="macro", zero_division=0)
    for c in present:
        c_int = int(c)
        bo = 0.0
        for o in grid_vals:
            tmp = off.copy()
            tmp[c_int] = float(o)
            f = f1_score(Y, (base + tmp).argmax(axis=1), labels=present, average="macro", zero_division=0)
            if f > best + min_gain:
                best, bo = f, float(o)
        off[c_int] = bo
    return off * shrink


def oof_thresholds(
    P: np.ndarray,
    Y: np.ndarray,
    groups: np.ndarray,
    tuner: Callable | None = None,
    n_splits: int = 5,
    seed: int = 42,
    multilabel: bool = False,
    mask: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Cross-fit threshold/offset tuning supporting `mask` for conditional heads (W2-14, L8)."""
    P_arr = np.asarray(P, dtype=np.float64)
    Y_arr = np.asarray(Y)
    g_arr = np.asarray(groups)
    mk = np.ones(len(P_arr), dtype=bool) if mask is None else np.asarray(mask, dtype=bool)

    if multilabel:
        fn = tuner or (lambda p, y, m: tune_multilabel_thresholds(p, y, mask=m))
        strat_y = Y_arr[:, 0].astype(int) if Y_arr.ndim == 2 else Y_arr.astype(int)
        splits = _safe_splits(strat_y, g_arr, n_splits=n_splits, seed=seed, task="classification")
        oof_pred = np.zeros_like(Y_arr, dtype=int)
        for tr, te in splits:
            thr = fn(P_arr[tr], Y_arr[tr], mk[tr])
            oof_pred[te] = (P_arr[te] >= thr).astype(int)
        return oof_pred, fn(P_arr, Y_arr, mk)

    fn = tuner or (lambda p, y: tune_macro_thresholds(p, y, n_classes=P_arr.shape[1]))
    splits = _safe_splits(Y_arr, g_arr, n_splits=n_splits, seed=seed, task="classification")
    oof_probs = np.zeros_like(P_arr)
    for tr, te in splits:
        off = fn(P_arr[tr], Y_arr[tr])
        oof_probs[te] = softmax(np.log(np.clip(P_arr[te], 1e-6, 1.0)) + off)
    return oof_probs, fn(P_arr, Y_arr)
