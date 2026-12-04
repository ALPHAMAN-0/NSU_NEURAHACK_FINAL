"""Rule-5-strict tabular baseline: attested train-only leakage scan, diagnostic drift, aligned Pipeline OOF blend.

Wave-2 hardened (W2-15, W2-16, W2-18, W2-39, W2-40, W2-41, W2-42).
"""

from __future__ import annotations

import math
import os
import sys
from typing import Any, Sequence

import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.feature_extraction.text import HashingVectorizer
from sklearn.feature_selection import mutual_info_classif, mutual_info_regression
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import log_loss, mean_squared_error, roc_auc_score
from sklearn.model_selection import GroupKFold, KFold, StratifiedGroupKFold, StratifiedKFold, cross_val_predict
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import OrdinalEncoder, StandardScaler

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from src.guard import FitGuard  # noqa: E402


def _aligned_proba(model: Any, X_te: Any, all_classes: np.ndarray) -> np.ndarray:
    """Map model.classes_ probabilities into global `all_classes` column order (W2-18)."""
    p = model.predict_proba(X_te)
    out = np.zeros((len(X_te), len(all_classes)), dtype=np.float64)
    idx_map = {c: i for i, c in enumerate(all_classes.tolist())}
    for j, c in enumerate(model.classes_):
        if c in idx_map:
            out[:, idx_map[c]] = p[:, j]
    return out


def leakage_scan(
    train_df: Any,
    target: str,
    id_cols: Sequence[str] = (),
    auc_thr: float = 0.95,
    *,
    _attest_train_only: bool = False,
) -> dict[str, Any]:
    """Attested train-only single-column leakage diagnostic (W2-15, W2-40). Report-only."""
    assert _attest_train_only, "Pass _attest_train_only=True to attest train_df contains ZERO test rows"
    assert "split" not in train_df.columns or (train_df["split"] == "train").all(), "Non-train rows in leakage_scan"
    flags: list[tuple[str, str]] = []
    errors: list[tuple[str, str]] = []

    y = train_df[target].to_numpy()
    is_float = np.issubdtype(y.dtype, np.floating)
    valid_y = y[~np.isnan(y)] if is_float else y
    uniq_y = np.unique(valid_y)
    is_clf = len(uniq_y) <= 50 and ((not is_float) or np.allclose(valid_y, np.round(valid_y)))

    for col in train_df.columns:
        if col == target or col in id_cols:
            continue
        s = train_df[col]
        if s.notna().sum() == 0:
            flags.append((col, "all_nan_constant"))
            continue
        if s.nunique(dropna=True) <= 1:
            flags.append((col, "constant"))
            continue
        if s.nunique(dropna=True) == len(train_df):
            flags.append((col, "row_unique_id_like"))
        try:
            if s.dtype.kind in "iufb":
                num = s.astype(float)
                x = num.fillna(float(num.median())).to_numpy()
            else:
                cats = s.astype(str).fillna("NA").to_numpy().reshape(-1, 1)
                x = OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1).fit_transform(cats).ravel()

            if is_clf and len(uniq_y) == 2:
                y_bin = (y == uniq_y[1]).astype(int)
                auc = roc_auc_score(y_bin, x)
                auc = max(auc, 1.0 - auc)
                norm_mi = float(mutual_info_classif(x.reshape(-1, 1), y_bin, random_state=42)[0]) / math.log(2.0)
                if auc >= auc_thr or norm_mi > 0.50:
                    flags.append((col, f"single_col_auc={auc:.4f},norm_mi={norm_mi:.3f}"))
            elif is_clf and len(uniq_y) > 2:
                best_ovr = 0.5
                for cls_val in uniq_y:
                    y_ovr = (y == cls_val).astype(int)
                    auc = roc_auc_score(y_ovr, x)
                    best_ovr = max(best_ovr, auc, 1.0 - auc)
                norm_mi = float(mutual_info_classif(x.reshape(-1, 1), y, random_state=42)[0]) / max(1e-6, math.log(len(uniq_y)))
                if best_ovr >= auc_thr or norm_mi > 0.50:
                    flags.append((col, f"multiclass_ovr_auc={best_ovr:.4f},norm_mi={norm_mi:.3f}"))
            else:
                mi = float(mutual_info_regression(x.reshape(-1, 1), y.astype(float), random_state=42)[0])
                if mi > 0.80:
                    flags.append((col, f"regression_mi={mi:.3f}"))
        except Exception as exc:
            errors.append((col, f"{type(exc).__name__}: {exc}"))
    return {"flags": flags, "errors": errors}


def shift_train_only(X_fit_rows: Sequence[dict[str, Any]], X_hold_rows: Sequence[dict[str, Any]]) -> float:
    """Measure covariate shift strictly between two TRAIN-SIDE splits using shuffled CV (W2-16)."""
    to_s = lambda rows: [" ".join(f"{k}={v}" for k, v in r.items()) for r in rows]
    s_fit = to_s(X_fit_rows)
    s_hold = to_s(X_hold_rows)
    FitGuard.check(s_fit)
    FitGuard.check(s_hold)
    vec = HashingVectorizer(n_features=2**18, alternate_sign=False)
    X = vec.transform(s_fit + s_hold)
    yy = np.r_[np.zeros(len(s_fit)), np.ones(len(s_hold))]
    cv = StratifiedKFold(n_splits=3, shuffle=True, random_state=42)
    p = cross_val_predict(LogisticRegression(max_iter=300, C=1.0), X, yy, cv=cv, method="predict_proba")[:, 1]
    return float(roc_auc_score(yy, p))


def drift_report_train_fitted(train_df: Any, test_df: Any, bins: int = 10) -> dict[str, dict[str, float]]:
    """DIAGNOSTIC-ONLY PSI report using unbounded tails [-inf, ..., inf] on TRAIN quantiles (W2-39)."""
    report: dict[str, dict[str, float]] = {}
    num_cols = [c for c in train_df.select_dtypes(include=[np.number]).columns if c in test_df.columns]
    for c in num_cols:
        tr = train_df[c].dropna().to_numpy(dtype=float)
        te = test_df[c].dropna().to_numpy(dtype=float)
        if len(tr) < bins or len(te) < bins:
            continue
        q = np.unique(np.quantile(tr, np.linspace(0.0, 1.0, bins + 1)))
        if len(q) < 3:
            continue
        edges = np.r_[-np.inf, q[1:-1], np.inf]
        tr_hist, _ = np.histogram(tr, bins=edges)
        te_hist, _ = np.histogram(te, bins=edges)
        tr_p = np.clip(tr_hist / max(1, tr_hist.sum()), 1e-4, 1.0)
        te_p = np.clip(te_hist / max(1, te_hist.sum()), 1e-4, 1.0)
        psi = float(np.sum((te_p - tr_p) * np.log(te_p / tr_p)))
        report[c] = {"psi": round(psi, 4), "train_missing": float(train_df[c].isna().mean()), "test_missing": float(test_df[c].isna().mean())}
    return report


def make_splits(
    y: np.ndarray,
    groups: np.ndarray | None = None,
    task: str = "binary",
    n_splits: int = 5,
    seed: int = 42,
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Create leak-free CV folds safely handling string/non-contiguous labels (W2-41)."""
    y_arr = np.asarray(y)
    dummy = np.zeros(len(y_arr))
    if groups is not None:
        g_arr = np.asarray(groups)
        k = max(2, min(n_splits, len(np.unique(g_arr))))
        if task in ("binary", "multiclass"):
            min_cg = min(len(np.unique(g_arr[y_arr == c])) for c in np.unique(y_arr))
            if min_cg >= 2:
                return list(StratifiedGroupKFold(n_splits=min(k, min_cg), shuffle=True, random_state=seed).split(dummy, y_arr, g_arr))
        return list(GroupKFold(n_splits=k).split(dummy, y_arr, g_arr))
    if task in ("binary", "multiclass"):
        _, cnt = np.unique(y_arr, return_counts=True)
        min_c = int(cnt.min())
        return list(StratifiedKFold(n_splits=max(2, min(n_splits, min_c)), shuffle=True, random_state=seed).split(dummy, y_arr))
    return list(KFold(n_splits=n_splits, shuffle=True, random_state=seed).split(dummy))


def run_tabular_oof_blend(
    train_df: Any,
    test_df: Any | None,
    feature_cols: Sequence[str],
    target_col: str,
    groups: np.ndarray | None = None,
    drop_cols: Sequence[str] = (),
    task: str = "binary",
    n_splits: int = 5,
    seed: int = 42,
) -> dict[str, Any]:
    """Fit HGB + Linear Pipeline inside CV folds with _aligned_proba and OOF-fitted blend weight (W2-18, W2-42)."""
    use_cols = [c for c in feature_cols if c not in set(drop_cols) and c != target_col]
    for c in use_cols:
        assert train_df[c].nunique(dropna=True) < len(train_df), f"Row-unique ID column '{c}' in feature_cols"

    X = train_df[use_cols]
    y = train_df[target_col].to_numpy()
    row_strs = [" ".join(f"{c}={v}" for c, v in row.items()) for row in X.to_dict("records")]
    FitGuard.check(row_strs)

    num_cols = [c for c in use_cols if X[c].dtype.kind in "iufb"]
    cat_cols = [c for c in use_cols if c not in num_cols]

    def _preproc() -> ColumnTransformer:
        return ColumnTransformer(
            transformers=[
                ("num", make_pipeline(SimpleImputer(strategy="median"), StandardScaler()), num_cols),
                (
                    "cat",
                    make_pipeline(
                        SimpleImputer(strategy="constant", fill_value="NA"),
                        OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1),
                    ),
                    cat_cols,
                ),
            ],
            remainder="drop",
        )

    splits = make_splits(y, groups=groups, task=task, n_splits=n_splits, seed=seed)
    all_classes = np.unique(y) if task in ("binary", "multiclass") else np.array([0])
    n_cls = len(all_classes) if task in ("binary", "multiclass") else 1
    oof_hgb = np.zeros((len(X), n_cls) if n_cls > 1 else len(X), dtype=np.float64)
    oof_lin = np.zeros_like(oof_hgb)
    test_hgb = np.zeros((len(test_df), n_cls) if n_cls > 1 else len(test_df), dtype=np.float64) if test_df is not None else None
    test_lin = np.zeros_like(test_hgb) if test_df is not None else None

    for tr, te in splits:
        if task in ("binary", "multiclass"):
            m_hgb = Pipeline([("prep", _preproc()), ("clf", HistGradientBoostingClassifier(random_state=seed))])
            m_lin = Pipeline([("prep", _preproc()), ("clf", LogisticRegression(max_iter=1000, C=1.0))])
            m_hgb.fit(X.iloc[tr], y[tr])
            m_lin.fit(X.iloc[tr], y[tr])
            oof_hgb[te] = _aligned_proba(m_hgb, X.iloc[te], all_classes)
            oof_lin[te] = _aligned_proba(m_lin, X.iloc[te], all_classes)
            if test_df is not None:
                test_hgb += _aligned_proba(m_hgb, test_df[use_cols], all_classes) / len(splits)
                test_lin += _aligned_proba(m_lin, test_df[use_cols], all_classes) / len(splits)
        else:
            m_hgb = Pipeline([("prep", _preproc()), ("reg", HistGradientBoostingRegressor(random_state=seed))])
            m_lin = Pipeline([("prep", _preproc()), ("reg", Ridge(alpha=1.0))])
            m_hgb.fit(X.iloc[tr], y[tr])
            m_lin.fit(X.iloc[tr], y[tr])
            oof_hgb[te] = m_hgb.predict(X.iloc[te])
            oof_lin[te] = m_lin.predict(X.iloc[te])
            if test_df is not None:
                test_hgb += m_hgb.predict(test_df[use_cols]) / len(splits)
                test_lin += m_lin.predict(test_df[use_cols]) / len(splits)

    # W2-42: OOF grid search blend weight instead of hardcoded 0.7/0.3
    best_w, best_loss = 0.5, 1e18
    for w in (0.0, 0.25, 0.5, 0.75, 1.0):
        pred = w * oof_hgb + (1.0 - w) * oof_lin
        loss = (
            float(log_loss(y, np.clip(pred, 1e-7, 1.0 - 1e-7), labels=all_classes))
            if task in ("binary", "multiclass")
            else float(mean_squared_error(y, pred))
        )
        if loss < best_loss:
            best_loss, best_w = loss, w

    return {
        "classes": all_classes,
        "blend_weight_hgb": best_w,
        "oof_hgb": oof_hgb,
        "oof_lin": oof_lin,
        "oof_blend": best_w * oof_hgb + (1.0 - best_w) * oof_lin,
        "test_hgb": test_hgb,
        "test_lin": test_lin,
        "test_blend": (best_w * test_hgb + (1.0 - best_w) * test_lin) if test_hgb is not None else None,
    }
