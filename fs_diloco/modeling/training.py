"""Shared local optimizer, scheduler, and Muon parameter-group construction."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import torch


@dataclass
class LocalOptimizerSet:
    """Coordinate one AdamW optimizer or the required Muon/AdamW pair."""

    names: tuple[str, ...]  # Stable optimizer names in execution order.
    optimizers: tuple[torch.optim.Optimizer, ...]  # Disjoint local optimizers.
    schedulers: tuple[torch.optim.lr_scheduler.LRScheduler | None, ...]  # Matched schedules.

    def __post_init__(self) -> None:
        """Reject an empty or structurally inconsistent optimizer set."""

        if not self.optimizers or not (
            len(self.names) == len(self.optimizers) == len(self.schedulers)
        ):
            raise ValueError("local optimizer set has inconsistent members")

    def zero_grad(self, *, set_to_none: bool) -> None:
        """Clear every disjoint optimizer group before the common backward pass."""

        for optimizer in self.optimizers:
            optimizer.zero_grad(set_to_none=set_to_none)

    def step(self) -> None:
        """Run every optimizer and propagate the first failure to terminate the step."""

        for optimizer in self.optimizers:
            optimizer.step()

    def step_schedulers(self) -> None:
        """Advance every configured scheduler after all optimizer updates succeed."""

        for scheduler in self.schedulers:
            if scheduler is not None:
                scheduler.step()

    def learning_rates(self) -> dict[str, float]:
        """Return the current runtime learning rate of every local optimizer."""

        return {
            name: float(optimizer.param_groups[0]["lr"])
            for name, optimizer in zip(self.names, self.optimizers, strict=True)
        }


def validate_local_optimizer_config(config: Any, *, root: str) -> None:
    """Validate the shared AdamW, Muon, and scheduler configuration contract."""

    if config.name not in {"adamw", "muon"}:
        raise ValueError(f"unsupported {root}.name: {config.name}")
    if config.scheduler not in {"none", "cosine"}:
        raise ValueError(f"unsupported {root}.scheduler: {config.scheduler}")
    if config.warmup_steps < 0:
        raise ValueError(f"{root}.warmup_steps must be >= 0")
    if not 0.0 < float(config.min_lr_ratio) <= 1.0:
        raise ValueError(f"{root}.min_lr_ratio must be > 0 and <= 1")
    total_steps = config.scheduler_total_steps
    if config.scheduler == "cosine":
        if total_steps is None:
            raise ValueError(f"{root}.scheduler_total_steps is required for cosine")
        if int(total_steps) <= config.warmup_steps:
            raise ValueError(
                f"{root}.scheduler_total_steps must be greater than {root}.warmup_steps for cosine"
            )
    elif total_steps is not None and int(total_steps) <= 0:
        raise ValueError(f"{root}.scheduler_total_steps must be > 0 when set")

    adamw = config.fallback_adamw
    if not math.isfinite(adamw.lr) or not math.isfinite(adamw.eps):
        raise ValueError(f"{root}.fallback_adamw.lr and eps must be finite")
    if adamw.lr <= 0.0 or adamw.eps <= 0.0:
        raise ValueError(f"{root}.fallback_adamw.lr and eps must be > 0")
    if not math.isfinite(adamw.weight_decay) or adamw.weight_decay < 0.0:
        raise ValueError(f"{root}.fallback_adamw.weight_decay must be >= 0")
    if len(adamw.betas) != 2 or not all(
        math.isfinite(beta) and 0.0 <= beta < 1.0 for beta in adamw.betas
    ):
        raise ValueError(f"{root}.fallback_adamw.betas must contain two values in [0, 1)")

    muon = config.muon
    if not math.isfinite(muon.lr) or not math.isfinite(muon.eps):
        raise ValueError(f"{root}.muon.lr and eps must be finite")
    if muon.lr <= 0.0 or muon.eps <= 0.0:
        raise ValueError(f"{root}.muon.lr and eps must be > 0")
    if not math.isfinite(muon.weight_decay) or muon.weight_decay < 0.0:
        raise ValueError(f"{root}.muon.weight_decay must be >= 0")
    if not math.isfinite(muon.momentum) or not 0.0 <= muon.momentum < 1.0:
        raise ValueError(f"{root}.muon.momentum must be in [0, 1)")
    if len(muon.ns_coefficients) != 3 or not all(
        math.isfinite(coefficient) for coefficient in muon.ns_coefficients
    ):
        raise ValueError(f"{root}.muon.ns_coefficients must contain three values")
    if not 1 <= muon.ns_steps < 100:
        raise ValueError(f"{root}.muon.ns_steps must be in [1, 100)")
    if muon.adjust_lr_fn not in {"original", "match_rms_adamw"}:
        raise ValueError(f"unsupported {root}.muon.adjust_lr_fn: {muon.adjust_lr_fn}")


def _canonical_model(model: torch.nn.Module) -> torch.nn.Module:
    """Unwrap DDP and the sole compile wrapper without changing parameter identity."""

    if isinstance(model, torch.nn.parallel.DistributedDataParallel):
        model = model.module
    original = getattr(model, "_orig_mod", None)
    if original is not None:
        if not isinstance(original, torch.nn.Module):
            raise TypeError("compiled model _orig_mod must be a torch module")
        model = original
    if getattr(model, "_orig_mod", None) is not None:
        raise ValueError("model contains more than one compile wrapper")
    return model


def split_muon_parameters(
    model: torch.nn.Module,
) -> tuple[list[tuple[str, torch.nn.Parameter]], list[tuple[str, torch.nn.Parameter]]]:
    """Split canonical hidden-layer matrices from all fallback parameters exactly once."""

    canonical = _canonical_model(model)
    execution_parameters = [
        parameter for parameter in model.parameters() if parameter.requires_grad
    ]
    execution_ids = [id(parameter) for parameter in execution_parameters]
    if len(execution_ids) != len(set(execution_ids)):
        raise ValueError("execution model exposes a duplicate trainable parameter")

    aliases: dict[int, list[str]] = {}
    canonical_parameters: dict[int, torch.nn.Parameter] = {}
    for name, parameter in canonical.named_parameters(remove_duplicate=False):
        if not parameter.requires_grad:
            continue
        aliases.setdefault(id(parameter), []).append(name)
        canonical_parameters[id(parameter)] = parameter
    if set(canonical_parameters) != set(execution_ids):
        raise ValueError("canonical and execution models do not share trainable Parameter objects")

    modules = dict(canonical.named_modules())
    hidden_prefixes = tuple(
        f"{name}." if name else ""
        for name, module in modules.items()
        if isinstance(module, torch.nn.ModuleList)
    )
    excluded_ids = {
        id(parameter)
        for module in modules.values()
        if isinstance(module, torch.nn.Embedding)
        for parameter in module.parameters()
    }
    for accessor_name in ("get_input_embeddings", "get_output_embeddings"):
        accessor = getattr(canonical, accessor_name, None)
        if not callable(accessor):
            continue
        module = accessor()
        if isinstance(module, torch.nn.Module):
            excluded_ids.update(id(parameter) for parameter in module.parameters())

    muon: list[tuple[str, torch.nn.Parameter]] = []
    fallback: list[tuple[str, torch.nn.Parameter]] = []
    for parameter in execution_parameters:
        names = aliases.get(id(parameter))
        if not names:
            raise ValueError("trainable parameter is missing a canonical name")
        name = names[0]
        owner_name, _, leaf_name = name.rpartition(".")
        in_hidden_layer = any(owner_name.startswith(prefix) for prefix in hidden_prefixes)
        target = (
            muon
            if id(parameter) not in excluded_ids
            and leaf_name == "weight"
            and parameter.ndim == 2
            and in_hidden_layer
            else fallback
        )
        target.append((name, parameter))

    grouped_ids = [id(parameter) for _name, parameter in (*muon, *fallback)]
    if len(grouped_ids) != len(set(grouped_ids)) or set(grouped_ids) != set(execution_ids):
        raise ValueError("Muon grouping duplicated or omitted a trainable parameter")
    return muon, fallback


def local_lr_multiplier(config: Any, completed_local_steps: int) -> float:
    """Return the shared multiplier for the next cumulative local optimizer step."""

    completed_local_steps = int(completed_local_steps)
    if completed_local_steps < 0:
        raise ValueError("completed_local_steps must be >= 0")
    if config.scheduler == "none":
        return 1.0
    if config.scheduler != "cosine":
        raise ValueError(f"unsupported local optimizer scheduler: {config.scheduler}")
    warmup_steps = int(config.warmup_steps)
    total_steps = config.scheduler_total_steps
    if total_steps is None or int(total_steps) <= warmup_steps:
        raise ValueError(
            "cosine scheduler requires scheduler_total_steps greater than warmup_steps"
        )
    if warmup_steps > 0 and completed_local_steps < warmup_steps:
        return float(completed_local_steps + 1) / float(warmup_steps)
    progress = min(
        1.0,
        max(
            0.0,
            float(completed_local_steps - warmup_steps) / float(int(total_steps) - warmup_steps),
        ),
    )
    cosine = 0.5 * (1.0 + math.cos(math.pi * progress))
    return max(float(config.min_lr_ratio), cosine)


def _scheduler(
    optimizer: torch.optim.Optimizer,
    config: Any,
    *,
    completed_local_steps: int,
) -> torch.optim.lr_scheduler.LRScheduler | None:
    """Construct one scheduler at the cumulative local-step restart phase."""

    if config.scheduler == "none":
        return None
    for group in optimizer.param_groups:
        group["initial_lr"] = float(group["lr"])
    return torch.optim.lr_scheduler.LambdaLR(
        optimizer,
        lr_lambda=lambda step: local_lr_multiplier(config, step),
        # LambdaLR performs its initial step during construction. Starting from
        # N-1 leaves it at the phase for N completed local optimizer steps.
        last_epoch=completed_local_steps - 1,
    )


def build_local_optimizer_set(
    model: torch.nn.Module,
    config: Any,
    *,
    completed_local_steps: int,
) -> LocalOptimizerSet:
    """Build the sole shared AdamW or official hybrid Muon optimizer set."""

    validate_local_optimizer_config(config, root="local_optimizer")
    completed_local_steps = int(completed_local_steps)
    if completed_local_steps < 0:
        raise ValueError("completed_local_steps must be >= 0")
    fallback_config = config.fallback_adamw
    if config.name == "adamw":
        parameters = [parameter for parameter in model.parameters() if parameter.requires_grad]
        if not parameters:
            raise ValueError("AdamW parameter group must not be empty")
        optimizers: tuple[torch.optim.Optimizer, ...] = (
            torch.optim.AdamW(
                parameters,
                lr=fallback_config.lr,
                betas=tuple(fallback_config.betas),
                eps=fallback_config.eps,
                weight_decay=fallback_config.weight_decay,
            ),
        )
        names = ("adamw",)
    else:
        muon_class = getattr(torch.optim, "Muon", None)
        if muon_class is None:
            raise RuntimeError("installed PyTorch does not provide torch.optim.Muon")
        muon_group, fallback_group = split_muon_parameters(model)
        if not muon_group or not fallback_group:
            raise ValueError("Muon and fallback AdamW parameter groups must both be non-empty")
        muon_config = config.muon
        optimizers = (
            muon_class(
                [parameter for _name, parameter in muon_group],
                lr=muon_config.lr,
                weight_decay=muon_config.weight_decay,
                momentum=muon_config.momentum,
                nesterov=muon_config.nesterov,
                ns_coefficients=tuple(muon_config.ns_coefficients),
                eps=muon_config.eps,
                ns_steps=muon_config.ns_steps,
                adjust_lr_fn=muon_config.adjust_lr_fn,
            ),
            torch.optim.AdamW(
                [parameter for _name, parameter in fallback_group],
                lr=fallback_config.lr,
                betas=tuple(fallback_config.betas),
                eps=fallback_config.eps,
                weight_decay=fallback_config.weight_decay,
            ),
        )
        names = ("muon", "fallback_adamw")
    schedulers = tuple(
        _scheduler(
            optimizer,
            config,
            completed_local_steps=completed_local_steps,
        )
        for optimizer in optimizers
    )
    return LocalOptimizerSet(names, optimizers, schedulers)
