"""Torch-free validation shared by config loading and runtime adoption strategies."""

from __future__ import annotations

from typing import Any


def validate_global_adoption_config(config: Any) -> None:
    """Validate the sole current adoption-strategy configuration contract."""

    strategy = config.learner.global_adoption_strategy
    if strategy == "replace":
        return
    if strategy not in {"rebase_post_publish_delta", "predict_post_publish_global"}:
        raise ValueError(f"unsupported learner.global_adoption_strategy: {strategy}")
    if strategy == "predict_post_publish_global":
        if config.outer_optimizer.name != "nesterov":
            raise ValueError("predict_post_publish_global requires outer nesterov")
        if config.outer_optimizer.weight_decay != 0.0:
            raise ValueError("predict_post_publish_global requires outer weight_decay=0")
