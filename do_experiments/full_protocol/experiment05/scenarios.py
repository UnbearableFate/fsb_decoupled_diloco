"""Define the exact Experiment 05 topology and fault schedules."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

LEARNER_COUNT = 8
SYNCER_RANK = 8
WORLD_SIZE = 9
BATCH_DELAY_SECONDS = 30.0
LEARNER_FAILURE_DELAY_SECONDS = 60.0
SYNCER_FAILURE_MINIMUM_SECONDS = 60.0
SYNCER_RESTART_DELAY_SECONDS = 30.0
DUAL_SYNCER_START_DELAY_SECONDS = 30.0
DUAL_SYNCER_OBSERVATION_SECONDS = 30.0
LOSS_THRESHOLD = 3.15
TRAINING_TIME_THRESHOLD_SECONDS = 1200.0


@dataclass(frozen=True)
class Scenario:
    """Describe one immutable learner schedule and fault timeline."""

    learner_delays: tuple[float, ...]  # Delay per Learner rank from the barrier release.
    learner_fault_rank: int | None  # Rank whose admitted actor is killed and replaced.
    syncer_fault: Literal["none", "restart", "dual"]  # Syncer lifecycle for the scenario.

    def __post_init__(self) -> None:
        """Reject schedules that cannot represent the fixed nine-rank topology."""

        if len(self.learner_delays) != LEARNER_COUNT:
            raise ValueError("every scenario must schedule exactly eight Learners")
        if any(delay < 0.0 for delay in self.learner_delays):
            raise ValueError("learner delays must be non-negative")
        if self.learner_fault_rank is not None and not (
            0 <= self.learner_fault_rank < LEARNER_COUNT
        ):
            raise ValueError("learner fault rank must identify one Learner")

    @property
    def requires_fixed_quorum(self) -> bool:
        """Return whether this fault scenario must use quorum four-of-four."""

        return self.learner_fault_rank is not None or self.syncer_fault != "none"


SCENARIOS: dict[str, Scenario] = {
    "normal": Scenario((0.0,) * 8, None, "none"),
    "stagger_4_4": Scenario((0.0,) * 4 + (BATCH_DELAY_SECONDS,) * 4, None, "none"),
    "stagger_3_3_2": Scenario(
        (0.0,) * 3 + (BATCH_DELAY_SECONDS,) * 3 + (2.0 * BATCH_DELAY_SECONDS,) * 2,
        None,
        "none",
    ),
    "learner_failure_simultaneous": Scenario(
        (0.0,) * 8,
        0,
        "none",
    ),
    "learner_failure_staggered": Scenario(
        (0.0,) * 4 + (BATCH_DELAY_SECONDS,) * 4,
        0,
        "none",
    ),
    "syncer_failureous": Scenario((0.0,) * 8, None, "restart"),
    "dual_syncer": Scenario((0.0,) * 8, None, "dual"),
}


def scenario_names() -> tuple[str, ...]:
    """Return the sole accepted scenario names in stable submission order."""

    return tuple(SCENARIOS)
