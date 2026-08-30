"""Deterministic current-base merge weighting and streaming reduction."""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any


def normalized_update_weights(
    candidates: Iterable[tuple[str, int, int]],
) -> dict[str, float]:
    """Return normalized ``tokens**2 / steps`` weights by Learner identity."""

    raw: dict[str, float] = {}
    for learner_id, steps, tokens in candidates:
        if not isinstance(learner_id, str) or not learner_id or learner_id in raw:
            raise ValueError("candidate learner IDs must be nonempty and unique")
        if isinstance(steps, bool) or not isinstance(steps, int) or steps <= 0:
            raise ValueError("candidate snapshot steps must be positive integers")
        if isinstance(tokens, bool) or not isinstance(tokens, int) or tokens <= 0:
            raise ValueError("candidate snapshot tokens must be positive integers")
        try:
            weight = float(tokens**2) / float(steps)
        except OverflowError as exc:
            raise ValueError("candidate raw merge weight must be finite and positive") from exc
        if not math.isfinite(weight) or weight <= 0.0:
            raise ValueError("candidate raw merge weight must be finite and positive")
        raw[learner_id] = weight
    if not raw:
        raise ValueError("candidate set must not be empty")
    try:
        total = math.fsum(raw.values())
    except OverflowError as exc:
        raise ValueError("candidate total merge weight must be finite and positive") from exc
    if not math.isfinite(total) or total <= 0.0:
        raise ValueError("candidate total merge weight must be finite and positive")
    return {learner_id: weight / total for learner_id, weight in raw.items()}


def weighted_average_tensors(tensors: Iterable[Any], weights: Iterable[float]) -> Any:
    """Reduce matching tensors and finite positive weights in input order."""

    tensor_iterator = iter(tensors)
    weight_iterator = iter(weights)
    try:
        first_tensor = next(tensor_iterator)
    except StopIteration:
        raise ValueError("cannot average zero tensors")
    try:
        first_weight = _weight(next(weight_iterator))
    except StopIteration as exc:
        raise ValueError("tensor and weight counts differ") from exc
    result = first_tensor.mul(first_weight)
    del first_tensor
    for tensor in tensor_iterator:
        try:
            weight = _weight(next(weight_iterator))
        except StopIteration as exc:
            raise ValueError("tensor and weight counts differ") from exc
        if tensor.shape != result.shape:
            raise ValueError("candidate tensors must have matching shapes")
        result.add_(tensor, alpha=weight)
    try:
        next(weight_iterator)
    except StopIteration:
        return result
    raise ValueError("tensor and weight counts differ")


def _weight(value: float) -> float:
    """Return one finite positive reduction weight."""

    if isinstance(value, bool):
        raise ValueError("reduction weights must be finite and positive")
    numeric = float(value)
    if not math.isfinite(numeric) or numeric <= 0.0:
        raise ValueError("reduction weights must be finite and positive")
    return numeric
