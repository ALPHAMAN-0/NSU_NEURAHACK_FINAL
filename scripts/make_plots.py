"""Auto-dump presentation PNG plots from validation metrics & decision logs (17:30 slide pack).

Wave-2 hardened (W2-43 bin-0 inclusive, F16 plot_robustness).
"""

from __future__ import annotations

import json
import os
from typing import Any, Sequence

import numpy as np


def _plt():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    return plt


def plot_slices(slice_dict: dict[str, dict[str, Any]], out_path: str, title: str = "Per-Slice Score") -> None:
    plt = _plt()
    labels = [k for k, v in slice_dict.items() if v.get("score") is not None]
    vals = [float(slice_dict[k]["score"]) for k in labels]
    if not labels:
        return
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.barh(labels, vals)
    ax.set_xlim(0.0, 1.02)
    ax.set_title(title)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def plot_robustness(levels: Sequence[str], scores: Sequence[float], out_path: str, title: str = "Robustness Curve") -> None:
    """Plot score across corruption/shift severity levels (`robust.png`, F16)."""
    if not levels or not scores:
        return
    plt = _plt()
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.plot(list(range(len(levels))), list(scores), marker="o")
    ax.set_xticks(list(range(len(levels))))
    ax.set_xticklabels([str(x) for x in levels])
    ax.set_ylim(0.0, 1.02)
    ax.set_ylabel("Score")
    ax.set_title(title)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def plot_confusion(y_true: np.ndarray, y_pred: np.ndarray, out_path: str, title: str = "Confusion Matrix") -> None:
    from sklearn.metrics import confusion_matrix

    plt = _plt()
    cm = confusion_matrix(y_true, y_pred)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    fig, ax = plt.subplots(figsize=(5, 4))
    im = ax.imshow(cm, cmap="Blues")
    fig.colorbar(im, ax=ax)
    ax.set_xlabel("Predicted")
    ax.set_ylabel("True")
    ax.set_title(title)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def plot_reliability(conf: np.ndarray, correct: np.ndarray, out_path: str, bins: int = 10) -> None:
    """Plot reliability diagram inclusive of conf==0.0 in bin 0 (W2-43)."""
    plt = _plt()
    conf_a = np.asarray(conf, dtype=float)
    corr_a = np.asarray(correct, dtype=float)
    edges = np.linspace(0.0, 1.0, bins + 1)
    xs, ys = [], []
    for i in range(bins):
        lo_ok = (conf_a >= edges[i]) if i == 0 else (conf_a > edges[i])
        m = lo_ok & (conf_a <= edges[i + 1])
        if m.sum():
            xs.append(float(conf_a[m].mean()))
            ys.append(float(corr_a[m].mean()))
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    fig, ax = plt.subplots(figsize=(5, 4))
    ax.plot([0, 1], [0, 1], "--", color="gray", label="Ideal")
    ax.plot(xs, ys, marker="o", label="Calibrated")
    ax.set_xlabel("Confidence")
    ax.set_ylabel("Empirical Accuracy")
    ax.set_title("Reliability Diagram")
    ax.legend()
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def plot_ablation_log(decision_jsonl: str, out_path: str) -> None:
    if not os.path.exists(decision_jsonl):
        return
    plt = _plt()
    with open(decision_jsonl, "r", encoding="utf-8") as f:
        rows = [json.loads(ln) for ln in f if ln.strip()]
    if not rows:
        return
    names = [str(r.get("change", i))[:28] for i, r in enumerate(rows)]
    scores = [float(r.get("composite", 0.0)) for r in rows]
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot(range(len(scores)), scores, marker="o")
    ax.set_xticks(range(len(names)))
    ax.set_xticklabels(names, rotation=30, ha="right")
    ax.set_title("Ablation Progression")
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
