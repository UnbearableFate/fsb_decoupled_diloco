"""Verify pure parameter transforms used after published Learner updates."""

from __future__ import annotations

import pytest
import torch

from fs_diloco.core.config import OuterOptimizerSection
from fs_diloco.runtime.adoption import (
    prepare_predicted_successor,
    rebase_post_publish_delta,
    reconcile_predicted_successor,
)


def test_rebase_carries_only_work_after_the_published_anchor() -> None:
    """Work already represented by a committed update must not be applied twice."""

    published = torch.tensor([10.0, 20.0])
    current = torch.tensor([11.5, 19.0])
    successor = torch.tensor([100.0, 200.0])

    result = rebase_post_publish_delta(current, published, successor)

    assert torch.equal(result.parameters, torch.tensor([101.5, 199.0]))
    assert result.carried_delta_norm == pytest.approx((1.5**2 + 1.0**2) ** 0.5)


def test_prediction_combines_outer_momentum_and_one_quorum_share_of_local_delta() -> None:
    """Prediction uses the configured quorum estimate without removed token summaries."""

    outer = OuterOptimizerSection(name="nesterov", lr=0.7, momentum=0.9, weight_decay=0.0)
    current_global = torch.tensor([5.0, 7.0])
    current_local = torch.tensor([9.0, 3.0])
    outer_state = {
        "step": torch.tensor(2, dtype=torch.int64),
        "momentum": torch.tensor([2.0, -1.0]),
    }

    predicted = prepare_predicted_successor(
        current_local,
        current_global,
        outer_state,
        outer,
        quorum_min=4,
    )

    local_delta = current_local - current_global
    historical_delta = outer_state["momentum"] * -(1.0 - outer.momentum)
    predicted_delta = historical_delta * 0.75 + local_delta * 0.25
    momentum = outer_state["momentum"] * outer.momentum - predicted_delta
    expected = current_global - outer.lr * (-predicted_delta + outer.momentum * momentum)
    assert torch.allclose(predicted, expected)


def test_prediction_reconciliation_carries_only_post_prediction_work() -> None:
    """The real successor replaces the prediction while retaining later local steps."""

    predicted_anchor = torch.tensor([20.0, 30.0])
    current = torch.tensor([21.0, 32.5])
    real_successor = torch.tensor([18.0, 35.0])

    result = reconcile_predicted_successor(current, predicted_anchor, real_successor)

    assert torch.equal(result.parameters, torch.tensor([19.0, 37.5]))
    assert result.carried_delta_norm == pytest.approx((1.0**2 + 2.5**2) ** 0.5)


@pytest.mark.parametrize(
    "config",
    [
        OuterOptimizerSection(name="momentum", weight_decay=0.0),
        OuterOptimizerSection(name="nesterov", weight_decay=0.1),
    ],
)
def test_prediction_rejects_outer_algorithms_outside_its_current_contract(
    config: OuterOptimizerSection,
) -> None:
    """Prediction cannot silently reinterpret an unsupported outer update rule."""

    vector = torch.zeros(2)
    state = {"step": torch.tensor(0), "momentum": vector.clone()}
    with pytest.raises(ValueError, match="zero-decay outer Nesterov"):
        prepare_predicted_successor(vector, vector, state, config, quorum_min=2)


def test_adapters_reject_nonfinite_or_differently_shaped_parameters() -> None:
    """Malformed committed or local tensors must stop before model mutation."""

    with pytest.raises(ValueError, match="matching shapes"):
        rebase_post_publish_delta(torch.zeros(2), torch.zeros(3), torch.zeros(2))
    with pytest.raises(ValueError, match="finite"):
        reconcile_predicted_successor(
            torch.tensor([float("nan")]),
            torch.zeros(1),
            torch.zeros(1),
        )
