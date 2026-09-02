"""Torch-free control primitives for the three-state Learner protocol."""

from __future__ import annotations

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
