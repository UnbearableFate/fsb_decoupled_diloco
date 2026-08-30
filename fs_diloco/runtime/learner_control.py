"""Torch-free control primitives for the three-state Learner protocol."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum


class LearnerState(Enum):
    """Name the three stable training states defined by the Learner design."""

    INNER_TRAINING = "inner_training"
    DECLARED_CONTINUING = "declared_continuing"
    PUBLISHED_CONTINUING = "published_continuing"


class GlobalAction(Enum):
    """Classify a fresh global observation relative to the local base."""

    CURRENT = "current"
    DIRECT_SUCCESSOR = "direct_successor"
    JUMP_REPLACE = "jump_replace"
    COMPLETE = "complete"
    HORIZON_ERROR = "horizon_error"
    REGRESSION_ERROR = "regression_error"


def classify_global(*, base_version: int, global_version: int, target_version: int) -> GlobalAction:
    """Return the sole permitted action for one fresh global version."""

    for name, value in (
        ("base_version", base_version),
        ("global_version", global_version),
        ("target_version", target_version),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{name} must be a nonnegative integer")
    if global_version > target_version:
        return GlobalAction.HORIZON_ERROR
    if global_version == target_version:
        return GlobalAction.COMPLETE
    if global_version < base_version:
        return GlobalAction.REGRESSION_ERROR
    if global_version == base_version:
        return GlobalAction.CURRENT
    if global_version == base_version + 1:
        return GlobalAction.DIRECT_SUCCESSOR
    return GlobalAction.JUMP_REPLACE


@dataclass
class SuccessfulStepPollCounter:
    """Count successful optimizer steps since the most recent authority query."""

    interval: int  # State-specific positive optimizer-step query interval.
    steps_since_poll: int = 0  # Process-local counter reset only by a query.

    def __post_init__(self) -> None:
        """Reject invalid interval or counter values."""

        if isinstance(self.interval, bool) or self.interval <= 0:
            raise ValueError("poll interval must be a positive integer")
        if isinstance(self.steps_since_poll, bool) or self.steps_since_poll < 0:
            raise ValueError("steps_since_poll must be a nonnegative integer")

    def record_success(self) -> bool:
        """Advance after one successful optimizer step and report whether polling is due."""

        self.steps_since_poll += 1
        return self.steps_since_poll >= self.interval

    def reset_after_poll(self) -> None:
        """Reset the relative counter after completing an authority query."""

        self.steps_since_poll = 0


@dataclass
class CycleLoss:
    """Accumulate successful-step loss weighted by actual example counts."""

    weighted_loss_sum: float = 0.0  # ``step_mean_loss * step_examples`` terms.
    example_count: int = 0  # Matching positive denominator.

    def add_successful_step(self, unscaled_losses: list[float], *, examples: int) -> float:
        """Add one fully successful optimizer step or reject invalid statistics."""

        if not unscaled_losses:
            raise ValueError("a successful step must contain at least one micro-batch loss")
        if isinstance(examples, bool) or not isinstance(examples, int) or examples <= 0:
            raise ValueError("a successful step must contain a positive example count")
        losses = [float(value) for value in unscaled_losses]
        if any(not math.isfinite(value) or value < 0.0 for value in losses):
            raise ValueError("micro-batch losses must be finite and nonnegative")
        step_mean = math.fsum(losses) / len(losses)
        self.weighted_loss_sum = math.fsum((self.weighted_loss_sum, step_mean * examples))
        self.example_count += examples
        return step_mean

    def mean(self) -> float:
        """Return the finite publication mean for a nonempty cycle."""

        if self.example_count <= 0:
            raise ValueError("cycle loss has no successful examples")
        result = self.weighted_loss_sum / self.example_count
        if not math.isfinite(result) or result < 0.0:
            raise ValueError("cycle mean loss is invalid")
        return result

    def reset(self) -> None:
        """Begin the next publication cycle after a successful update commit."""

        self.weighted_loss_sum = 0.0
        self.example_count = 0
