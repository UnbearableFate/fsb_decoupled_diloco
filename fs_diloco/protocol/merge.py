"""Merge selection and token/staleness weighting."""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any


def staleness(current_version: int, base_global_version: int) -> int:
    return max(0, current_version - base_global_version)


def raw_update_weight(tokens: int, staleness_versions: int, staleness_lambda: float) -> float:
    return float(tokens) / (1.0 + float(staleness_lambda) * float(staleness_versions))


def normalized_update_weights(
    updates: list[dict[str, Any]],
    *,
    current_version: int,
    staleness_lambda: float,
) -> dict[str, float]:
    if isinstance(current_version, bool) or not isinstance(current_version, int):
        raise ValueError("current_version must be a non-negative integer")
    if current_version < 0:
        raise ValueError("current_version must be a non-negative integer")
    if isinstance(staleness_lambda, bool):
        raise ValueError("staleness_lambda must be finite and non-negative")
    numeric_lambda = float(staleness_lambda)
    if not math.isfinite(numeric_lambda) or numeric_lambda < 0.0:
        raise ValueError("staleness_lambda must be finite and non-negative")
    if not updates:
        raise ValueError("selected updates must not be empty")
    raw: dict[str, float] = {}
    for update in updates:
        update_id = update.get("update_id")
        if not isinstance(update_id, str) or not update_id or update_id in raw:
            raise ValueError("selected update IDs must be non-empty and unique")
        tokens = update.get("tokens_this_update")
        if isinstance(tokens, bool) or not isinstance(tokens, int) or tokens <= 0:
            raise ValueError("each selected update must have positive integer direct tokens")
        base = update.get("base_global_version")
        if isinstance(base, bool) or not isinstance(base, int) or not 0 <= base <= current_version:
            raise ValueError("selected update base version must be current or historical")
        try:
            weight = raw_update_weight(tokens, staleness(current_version, base), numeric_lambda)
        except OverflowError as exc:
            raise ValueError("each raw merge weight must be positive and finite") from exc
        if not math.isfinite(weight) or weight <= 0.0:
            raise ValueError("each raw merge weight must be positive and finite")
        raw[update_id] = weight
    try:
        total = math.fsum(raw.values())
    except OverflowError as exc:
        raise ValueError(
            "selected updates have non-positive or non-finite total merge weight"
        ) from exc
    if not math.isfinite(total) or total <= 0.0:
        raise ValueError("selected updates have non-positive or non-finite total merge weight")
    return {update_id: weight / total for update_id, weight in raw.items()}


def weighted_average_tensors(tensors: Iterable[Any], weights: Iterable[float]) -> Any:
    """Reduce weighted tensors in input order without retaining the full collection."""

    tensor_iterator = iter(tensors)
    weight_iterator = iter(weights)
    try:
        first_tensor = next(tensor_iterator)
    except StopIteration:
        raise ValueError("cannot average zero tensors")
    try:
        first_weight = next(weight_iterator)
    except StopIteration as exc:
        raise ValueError("tensor and weight counts differ") from exc
    result = first_tensor.mul(float(first_weight))
    del first_tensor
    for tensor in tensor_iterator:
        try:
            weight = next(weight_iterator)
        except StopIteration as exc:
            raise ValueError("tensor and weight counts differ") from exc
        result.add_(tensor, alpha=float(weight))
    try:
        next(weight_iterator)
    except StopIteration:
        return result
    else:
        raise ValueError("tensor and weight counts differ")
