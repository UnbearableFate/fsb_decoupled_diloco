"""Explicit flat-vector outer optimizers."""

from __future__ import annotations

import torch

from ..core.config import OuterOptimizerSection


def init_outer_state(theta: torch.Tensor, config: OuterOptimizerSection) -> dict[str, torch.Tensor]:
    state: dict[str, torch.Tensor] = {"step": torch.tensor(0, dtype=torch.int64)}
    name = config.name
    if name in {"sgd", "momentum", "nesterov"}:
        state["momentum"] = torch.zeros_like(theta)
    elif name == "adamw":
        state["exp_avg"] = torch.zeros_like(theta)
        state["exp_avg_sq"] = torch.zeros_like(theta)
    else:
        raise ValueError(f"unsupported outer optimizer: {config.name}")
    return state


def outer_optimizer_step(
    theta: torch.Tensor,
    grad: torch.Tensor,
    state: dict[str, torch.Tensor],
    config: OuterOptimizerSection,
) -> tuple[torch.Tensor, dict[str, torch.Tensor]]:
    """Advance one flat optimizer step without mutating caller-owned inputs."""

    name = config.name
    theta = theta.detach().clone()
    grad = grad.detach().to(theta.dtype).clone()
    step = int(state["step"].item()) + 1
    step_tensor = torch.tensor(step, dtype=torch.int64, device=theta.device)

    if name in {"sgd", "momentum", "nesterov"}:
        if config.weight_decay:
            grad.add_(theta, alpha=config.weight_decay)
        momentum_buffer = state["momentum"]
        if name == "sgd" or config.momentum == 0.0:
            update = grad
            momentum_buffer = torch.zeros_like(theta)
        else:
            momentum_buffer = momentum_buffer.mul(config.momentum).add(grad)
            if name == "nesterov":
                update = grad.add_(momentum_buffer, alpha=config.momentum)
            else:
                update = momentum_buffer
        theta.add_(update, alpha=-config.lr)
        new_state = {"step": step_tensor, "momentum": momentum_buffer}
        return theta, new_state

    if name == "adamw":
        beta1, beta2 = config.betas
        exp_avg = state["exp_avg"]
        exp_avg_sq = state["exp_avg_sq"]
        if config.weight_decay:
            theta.mul_(1.0 - config.lr * config.weight_decay)
        exp_avg = exp_avg.mul(beta1).add(grad, alpha=1.0 - beta1)
        exp_avg_sq = exp_avg_sq.mul(beta2).addcmul(grad, grad, value=1.0 - beta2)
        bias_correction1 = 1.0 - beta1**step
        bias_correction2 = 1.0 - beta2**step
        m_hat = exp_avg / bias_correction1
        v_hat = exp_avg_sq / bias_correction2
        theta.addcdiv_(m_hat, v_hat.sqrt().add(config.eps), value=-config.lr)
        new_state = {
            "step": step_tensor,
            "exp_avg": exp_avg,
            "exp_avg_sq": exp_avg_sq,
        }
        return theta, new_state

    raise ValueError(f"unsupported outer optimizer: {config.name}")


def state_to_tensors(
    state: dict[str, torch.Tensor],
    *,
    dtype: torch.dtype | None = None,
) -> dict[str, torch.Tensor]:
    """Prepare only optimizer tensors for immutable checkpoint serialization."""

    if "theta" in state:
        raise ValueError("outer optimizer state must not duplicate theta")

    def prepare(value: torch.Tensor) -> torch.Tensor:
        """Move one optimizer tensor to its canonical publication representation."""

        result = value.detach().cpu()
        if dtype is not None and result.is_floating_point():
            result = result.to(dtype=dtype)
        return result

    return {key: prepare(value) for key, value in state.items()}


def state_from_tensors(
    tensors: dict[str, torch.Tensor],
    config: OuterOptimizerSection,
    *,
    expected_numel: int,
    expected_version: int,
    device: torch.device | str = "cpu",
    dtype: torch.dtype | None = None,
) -> dict[str, torch.Tensor]:
    """Validate trusted artifact structure before copying it to the compute device."""

    _validate_outer_state_structure(
        tensors,
        config,
        expected_numel=expected_numel,
        expected_version=expected_version,
    )
    state: dict[str, torch.Tensor] = {}
    for key, value in tensors.items():
        target = value.detach().to(
            device=device,
            dtype=dtype if dtype is not None and value.is_floating_point() else value.dtype,
        )
        state[key] = target
    return state


def validate_outer_state(
    state: dict[str, torch.Tensor],
    config: OuterOptimizerSection,
    *,
    expected_numel: int,
    expected_version: int,
) -> None:
    """Enforce producer-side optimizer-state structure and finite tensor values."""

    moments = _validate_outer_state_structure(
        state,
        config,
        expected_numel=expected_numel,
        expected_version=expected_version,
    )
    for moment in moments:
        if not bool(torch.isfinite(moment).all().item()):
            raise ValueError("outer optimizer state contains non-finite values")


def _validate_outer_state_structure(
    state: dict[str, torch.Tensor],
    config: OuterOptimizerSection,
    *,
    expected_numel: int,
    expected_version: int,
) -> tuple[torch.Tensor, ...]:
    """Return moments after validating schema without rescanning trusted values."""

    if config.name == "adamw":
        expected_keys = {"step", "exp_avg", "exp_avg_sq"}
    elif config.name in {"sgd", "momentum", "nesterov"}:
        expected_keys = {"step", "momentum"}
    else:
        raise ValueError(f"unsupported outer optimizer: {config.name}")
    if set(state) != expected_keys:
        raise ValueError("outer optimizer state tensor set is invalid")
    step = state["step"]
    if step.shape != torch.Size([]) or step.dtype != torch.int64:
        raise ValueError("outer optimizer step must be a scalar int64 tensor")
    if int(step.item()) < 0 or int(step.item()) != expected_version:
        raise ValueError("outer optimizer step does not match the global version")
    moment_dtype: torch.dtype | None = None
    moments: list[torch.Tensor] = []
    for name in sorted(expected_keys - {"step"}):
        moment = state[name]
        if moment.ndim != 1 or int(moment.numel()) != expected_numel:
            raise ValueError("outer optimizer moment size is invalid")
        if moment.dtype not in {torch.float32, torch.bfloat16}:
            raise ValueError("outer optimizer moment dtype is not supported")
        if moment_dtype is not None and moment.dtype != moment_dtype:
            raise ValueError("outer optimizer state contains mixed moment dtypes")
        moment_dtype = moment.dtype
        moments.append(moment)
    return tuple(moments)
