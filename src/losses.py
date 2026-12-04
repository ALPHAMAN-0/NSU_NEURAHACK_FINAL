"""Training losses, prior robustness, AWP, EMA, and SWA helpers.

Wave-2 hardened (W2-21, W2-22, W2-23, W2-57, F8).
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import torch
import torch.nn as nn
import torch.nn.functional as F


def view_kl(logits_a: torch.Tensor, logits_b: torch.Tensor, T: float = 1.0) -> torch.Tensor:
    return F.kl_div(F.log_softmax(logits_a / T, dim=-1), F.softmax(logits_b / T, dim=-1), reduction="batchmean") * (T * T)


def rdrop_kl(logits_1: torch.Tensor, logits_2: torch.Tensor) -> torch.Tensor:
    return 0.5 * (view_kl(logits_1, logits_2) + view_kl(logits_2, logits_1))


def focal_bce(logits: torch.Tensor, targets: torch.Tensor, gamma: float = 1.5, pos_weight: torch.Tensor | None = None) -> torch.Tensor:
    p = torch.sigmoid(logits)
    ce = F.binary_cross_entropy_with_logits(logits, targets, reduction="none", pos_weight=pos_weight)
    pt = p * targets + (1.0 - p) * (1.0 - targets)
    return (((1.0 - pt) ** gamma) * ce).mean()


def logit_adjust(
    logits: torch.Tensor,
    prior,
    tau: float = 1.0,
    train: bool = True,
    using_balanced_sampler: bool = False,
) -> torch.Tensor:
    """Compute log-prior in fp32 before casting to logits.dtype so fp16 never underflows to -inf (W2-21)."""
    if not train or tau == 0.0:
        return logits
    if using_balanced_sampler:
        raise ValueError("Do not apply logit_adjust together with balanced sampling (B18 double-correction)")
    lp = torch.log(torch.as_tensor(prior, dtype=torch.float32, device=logits.device).clamp_min(1e-8)).to(logits.dtype)
    return logits + tau * lp


def distill_loss(student_logits: torch.Tensor, teacher_logits: torch.Tensor, hard_y: torch.Tensor, alpha: float = 0.7, T: float = 2.0) -> torch.Tensor:
    soft = F.kl_div(F.log_softmax(student_logits / T, dim=-1), F.softmax(teacher_logits / T, dim=-1), reduction="batchmean") * (T * T)
    hard = F.cross_entropy(student_logits, hard_y)
    return alpha * soft + (1.0 - alpha) * hard


class AWP:
    """Vectorized GPU-norm AWP defaulting to head params to save T4 VRAM and avoid GPU->CPU syncs (W2-57)."""

    def __init__(self, model: nn.Module, eps: float = 1e-3, start_epoch: int = 1, params_filter: str | None = "head") -> None:
        self.model = model
        self.eps = eps
        self.start = start_epoch
        self.params_filter = params_filter
        self.backup: dict[str, torch.Tensor] = {}

    def _target_params(self):
        for name, param in self.model.named_parameters():
            if not param.requires_grad or param.grad is None:
                continue
            if "bias" in name or "norm" in name.lower():
                continue
            if self.params_filter and self.params_filter not in name:
                continue
            yield name, param

    def attack(self, epoch: int) -> None:
        if epoch < self.start:
            return
        targets = list(self._target_params())
        if not targets:
            return
        sq_terms = [p.grad.detach().float().pow(2).sum() for _, p in targets]
        global_norm = torch.sqrt(torch.stack(sq_terms).sum()) + 1e-8
        for name, param in targets:
            self.backup[name] = param.data.clone()
            param.data.add_(self.eps * param.grad / global_norm.to(param.grad.dtype))

    def restore(self) -> None:
        for name, param in self.model.named_parameters():
            if name in self.backup:
                param.data = self.backup[name]
        self.backup = {}

    @contextmanager
    def perturb(self, epoch: int) -> Iterator[None]:
        self.attack(epoch)
        try:
            yield
        finally:
            self.restore()


def _strip_prefix(k: str) -> str:
    for pfx in ("_orig_mod.", "module."):
        if k.startswith(pfx):
            return k[len(pfx) :]
    return k


class EMA:
    """Device-safe EMA asserting zero missing model keys on copy_to (W2-22, W2-23)."""

    def __init__(self, model: nn.Module, decay: float = 0.999) -> None:
        self.decay = decay
        self.updates = 0
        self.shadow = {_strip_prefix(k): v.detach().clone() for k, v in model.state_dict().items()}
        self._live_backup: dict[str, torch.Tensor] = {}

    @torch.no_grad()
    def update(self, model: nn.Module) -> None:
        self.updates += 1
        d = min(self.decay, (1.0 + self.updates) / (10.0 + self.updates))
        for raw_k, v in model.state_dict().items():
            k = _strip_prefix(raw_k)
            if k not in self.shadow:
                self.shadow[k] = v.detach().clone()
                continue
            val = v.detach().to(self.shadow[k].device)
            if val.dtype.is_floating_point:
                self.shadow[k].mul_(d).add_(val, alpha=1.0 - d)
            else:
                self.shadow[k] = val.clone()

    def store(self, model: nn.Module) -> None:
        self._live_backup = {k: v.detach().clone() for k, v in model.state_dict().items()}

    def restore(self, model: nn.Module) -> None:
        if self._live_backup:
            model.load_state_dict(self._live_backup, strict=False)
            self._live_backup = {}

    def copy_to(self, model: nn.Module) -> None:
        state_keys = list(model.state_dict().keys())
        missing = [k for k in state_keys if _strip_prefix(k) not in self.shadow]
        assert not missing, f"EMA copy_to missing model keys: {missing[:5]}"
        remapped = {raw_k: self.shadow[_strip_prefix(raw_k)] for raw_k in state_keys}
        model.load_state_dict(remapped, strict=False)


class SWA:
    """Simple Stochastic Weight Averaging over the last `(1 - start_frac)` fraction of steps (F8)."""

    def __init__(self, model: nn.Module, start_frac: float = 0.7, total_steps: int = 1000) -> None:
        self.avg = torch.optim.swa_utils.AveragedModel(
            model, avg_fn=lambda a, c, n: (a * n + c) / (n + 1)
        )
        self.start = int(start_frac * total_steps)
        self.n = 0

    def step(self, model: nn.Module, step: int) -> None:
        if step >= self.start:
            self.avg.update_parameters(model)
            self.n += 1

    def finalize(self, loader=None) -> nn.Module:
        if loader is not None and self.n:
            torch.optim.swa_utils.update_bn(loader, self.avg.module)
        return self.avg.module
