"""Context preservation, part-level attention pooling (MIL), and length-bucketed batching.

Wave-2 hardened (W2-20, W2-34, W2-35, W2-58).
"""

from __future__ import annotations

import math
import re
from typing import Sequence

import numpy as np
import torch
import torch.nn as nn

PART_SEP = "|||"
_MARKER_RE = re.compile(
    r"^\s*(?:\[[^\]\n]{1,32}\]|[A-Za-z][A-Za-z ._-]{0,20}\s*:|[ABSR]\s*:)\s*"
)


def split_parts(text: str, sep: str = PART_SEP) -> list[str]:
    parts = [p.strip() for p in text.split(sep)]
    parts = [p for p in parts if p]
    return parts or [text]


def strip_marker(text: str) -> str:
    prev, cur = None, text
    while prev != cur:
        prev, cur = cur, _MARKER_RE.sub("", cur, count=1)
    return cur.strip()


def head_tail_truncate(ids: Sequence[int], max_len: int, head: int = 128, sep_id: int | None = None) -> list[int]:
    ids_list = list(ids)
    budget = max(1, max_len - 2)
    if len(ids_list) <= budget:
        return ids_list
    has_sep = int(sep_id is not None and budget >= 3)
    clamped_head = min(head, max(1, (budget - has_sep) // 2))
    tail = max(0, budget - clamped_head - has_sep)
    mid = [sep_id] if has_sep else []
    out = ids_list[:clamped_head] + mid + (ids_list[-tail:] if tail > 0 else [])
    assert len(out) <= budget, f"head_tail_truncate overflow: {len(out)} > {budget}"
    return out


def select_parts(
    text: str,
    cue_pattern: re.Pattern[str],
    max_parts: int = 12,
    keep_chars: int = 1400,
    sep: str = PART_SEP,
) -> list[str]:
    """Order-preserving salient part selection with length-normalized salience and single-part fallback (W2-34)."""
    parts = split_parts(text, sep=sep)
    if len(parts) == 1:
        p = parts[0]
        if len(p) <= keep_chars:
            return parts
        half = max(1, (keep_chars - 5) // 2)
        return [p[:half] + " ... " + p[-half:]]

    if len(parts) <= max_parts and sum(map(len, parts)) <= keep_chars:
        return parts

    order = sorted(
        range(len(parts)),
        key=lambda i: (-len(cue_pattern.findall(strip_marker(parts[i]))) / math.sqrt(max(1, len(parts[i]))), i),
    )
    keep = {0, len(parts) - 1}
    budget = keep_chars - sum(len(parts[i]) for i in keep)
    for i in order:
        if i in keep:
            continue
        if len(keep) >= max_parts:
            break
        if budget - len(parts[i]) < 0:
            continue
        keep.add(i)
        budget -= len(parts[i])
    return [parts[i] for i in sorted(keep)]


def segment_softmax(scores: torch.Tensor, seg_idx: torch.Tensor, n_seg: int, deterministic: bool = True) -> torch.Tensor:
    """Compute numerically stable FP32 softmax with deterministic segment sum option (W2-58)."""
    scores_f32 = scores.float()
    neg_inf = torch.finfo(scores_f32.dtype).min
    mx = torch.full((n_seg,), neg_inf, device=scores.device, dtype=scores_f32.dtype)
    mx = mx.scatter_reduce(0, seg_idx, scores_f32, reduce="amax", include_self=True)
    mx = torch.where(mx == neg_inf, torch.zeros_like(mx), mx)
    exp_s = torch.exp(scores_f32 - mx[seg_idx])
    if deterministic:
        denom = torch.stack([exp_s[seg_idx == s].sum() for s in range(n_seg)])
    else:
        denom = torch.zeros(n_seg, device=scores.device, dtype=scores_f32.dtype).index_add_(0, seg_idx, exp_s)
    return (exp_s / (denom[seg_idx] + 1e-9)).to(scores.dtype)


class PartMIL(nn.Module):
    """Encode individual parts with cls/mean pool, strict non-empty segment check, and deterministic MIL pooling (W2-20, W2-35, W2-58)."""

    def __init__(
        self,
        encoder: nn.Module,
        hid: int,
        n_main: int = 6,
        aux_dims: dict[str, int] | None = None,
        pool: str = "cls",
        deterministic: bool = True,
    ) -> None:
        super().__init__()
        assert pool in ("cls", "mean"), f"Unsupported pool mode: {pool}"
        self.enc = encoder
        self.pool = pool
        self.deterministic = deterministic
        self.att = nn.Sequential(nn.Linear(hid, 256), nn.Tanh(), nn.Linear(256, 1))
        self.part_ev = nn.Linear(hid, 1)
        self.drop = nn.Dropout(0.15)
        out_dim = hid * 3
        self.main = nn.Linear(out_dim, n_main)
        self.aux_heads = nn.ModuleDict({k: nn.Linear(out_dim, d) for k, d in (aux_dims or {}).items()})

    def forward(
        self,
        ids: torch.Tensor,
        mask: torch.Tensor,
        seg_idx: torch.Tensor,
        n_whole: int,
    ) -> dict[str, torch.Tensor]:
        assert int(seg_idx.min()) >= 0 and int(seg_idx.max()) == n_whole - 1, "empty segment or out-of-range seg_idx"
        assert len(torch.unique(seg_idx)) == n_whole, "empty segment in PartMIL batch"

        seq_h = self.enc(input_ids=ids, attention_mask=mask).last_hidden_state
        if self.pool == "mean":
            m = mask.unsqueeze(-1).to(seq_h.dtype)
            h = (seq_h * m).sum(dim=1) / m.sum(dim=1).clamp_min(1e-6)
        else:
            h = seq_h[:, 0]
        h = self.drop(h)

        a = segment_softmax(self.att(h).squeeze(-1), seg_idx, n_whole, deterministic=self.deterministic).float()
        h_f32 = h.float()
        if self.deterministic:
            ctx = torch.stack([(a[seg_idx == s, None] * h_f32[seg_idx == s]).sum(0) for s in range(n_whole)])
        else:
            ctx = torch.zeros(n_whole, h.size(-1), device=h.device, dtype=torch.float32).index_add_(
                0, seg_idx, a[:, None] * h_f32
            )

        neg_inf = torch.finfo(torch.float32).min
        mx = torch.full((n_whole, h.size(-1)), neg_inf, device=h.device, dtype=torch.float32)
        mx = mx.scatter_reduce(0, seg_idx[:, None].expand_as(h_f32), h_f32, reduce="amax", include_self=True)

        arange = torch.arange(h.size(0), device=h.device, dtype=torch.long)
        last = torch.zeros(n_whole, dtype=torch.long, device=h.device)
        last.scatter_reduce_(0, seg_idx, arange, reduce="amax", include_self=False)
        z = torch.cat([ctx, mx, h_f32[last]], dim=-1).to(h.dtype)

        out: dict[str, torch.Tensor] = {
            "main": self.main(z),
            "part_logit": self.part_ev(h).squeeze(-1),
            "attn": a.to(h.dtype),
        }
        for k, head in self.aux_heads.items():
            out[k] = head(z)
        return out


def length_buckets(
    lengths: Sequence[int] | np.ndarray,
    boundaries: Sequence[int] = (64, 128, 256, 384, 512, 768, 1024, 2048, 4096),
) -> np.ndarray:
    arr = np.asarray(lengths, dtype=np.int64)
    b_arr = np.asarray(boundaries, dtype=np.int64)
    idx = np.searchsorted(b_arr, arr, side="right")
    bucket = b_arr[np.minimum(idx, len(b_arr) - 1)]
    return np.maximum(bucket, arr)


def bucket_batches(
    lengths: Sequence[int] | np.ndarray,
    batch_tokens: int = 8192,
    shuffle: bool = True,
    seed: int = 42,
    boundaries: Sequence[int] = (64, 128, 256, 384, 512, 768, 1024, 2048, 4096),
    max_bs: int = 256,
) -> list[list[int]]:
    lengths_arr = np.asarray(lengths, dtype=np.int64)
    pad = length_buckets(lengths_arr, boundaries=boundaries)
    order = np.argsort(pad, kind="stable")
    if shuffle:
        rng = np.random.default_rng(seed)
        for v in np.unique(pad):
            mask = pad[order] == v
            idx = order[mask].copy()
            rng.shuffle(idx)
            order[mask] = idx
    batches: list[list[int]] = []
    cur: list[int] = []
    cur_len = 0
    for i in order:
        L = int(pad[i])
        if cur and ((len(cur) + 1) * max(cur_len, L) > batch_tokens or len(cur) >= max_bs):
            batches.append(cur)
            cur, cur_len = [], 0
        cur.append(int(i))
        cur_len = max(cur_len, L)
    if cur:
        batches.append(cur)
    if shuffle:
        np.random.default_rng(seed + 1).shuffle(batches)
    return batches
