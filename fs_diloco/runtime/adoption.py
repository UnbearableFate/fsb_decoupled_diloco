"""Pure parameter adapters for direct-successor Learner adoption."""

from __future__ import annotations

from dataclasses import dataclass

import torch

from ..core.config import OuterOptimizerSection
from ..modeling.outer_optim import outer_optimizer_step


@dataclass(frozen=True)
class ParameterAdoption:
    """Return adopted parameters and the norm of exactly carried local work."""

    parameters: torch.Tensor  # Complete parameters to install in the model.
    carried_delta_norm: float  # Diagnostic norm of the applied local delta.


def rebase_post_publish_delta(
    current_local: torch.Tensor,
    published_anchor: torch.Tensor,
    successor_global: torch.Tensor,
) -> ParameterAdoption:
    """Apply only post-publication local work to a direct successor global."""

    _require_matching_vectors(current_local, published_anchor, successor_global)
    delta = current_local.detach().sub(published_anchor)
    adopted = successor_global.detach().add(delta)
    return ParameterAdoption(adopted.contiguous(), _norm(delta))


def prepare_predicted_successor(
    current_local: torch.Tensor,
    current_global: torch.Tensor,
    outer_state: dict[str, torch.Tensor],
    outer_config: OuterOptimizerSection,
    *,
    quorum_min: int,
) -> torch.Tensor:
    """Construct one predicted successor without querying or selecting a version."""

    _require_matching_vectors(current_local, current_global)
    if outer_config.name != "nesterov" or outer_config.weight_decay != 0.0:
        raise ValueError("prediction requires zero-decay outer Nesterov")
    if isinstance(quorum_min, bool) or quorum_min <= 0:
        raise ValueError("quorum_min must be a positive integer")
    momentum = outer_state.get("momentum")
    if momentum is None:
        raise ValueError("prediction requires outer momentum")
    _require_matching_vectors(current_global, momentum)
    local_weight = 1.0 / float(quorum_min)
    local_delta = current_local.detach().sub(current_global)
    historical_delta = momentum.detach().mul(-(1.0 - outer_config.momentum))
    predicted_delta = historical_delta.mul(1.0 - local_weight).add(
        local_delta,
        alpha=local_weight,
    )
    predicted, _unused_state = outer_optimizer_step(
        current_global,
        predicted_delta.neg(),
        outer_state,
        outer_config,
    )
    return predicted.detach().contiguous()


def reconcile_predicted_successor(
    current_local: torch.Tensor,
    predicted_anchor: torch.Tensor,
    successor_global: torch.Tensor,
) -> ParameterAdoption:
    """Apply only post-prediction local work to the real direct successor."""

    _require_matching_vectors(current_local, predicted_anchor, successor_global)
    delta = current_local.detach().sub(predicted_anchor)
    adopted = successor_global.detach().add(delta)
    return ParameterAdoption(adopted.contiguous(), _norm(delta))


def _require_matching_vectors(*values: torch.Tensor) -> None:
    """Reject non-vector, differently shaped, or non-finite adapter inputs."""

    if not values:
        raise ValueError("at least one parameter vector is required")
    shape = values[0].shape
    if values[0].ndim != 1:
        raise ValueError("parameter adapters require flat vectors")
    for value in values:
        if value.shape != shape:
            raise ValueError("parameter adapter inputs must have matching shapes")
        if not bool(torch.isfinite(value).all().item()):
            raise ValueError("parameter adapter inputs must be finite")


def _norm(value: torch.Tensor) -> float:
    """Return a stable float32 L2 norm for telemetry."""

    return float(torch.linalg.vector_norm(value, dtype=torch.float32).item())
