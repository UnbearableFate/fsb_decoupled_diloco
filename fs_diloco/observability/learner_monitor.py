"""Implement active Learner-only canonical debug events and cycle measurements."""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .monitor import ActorMonitor, canonical_relative_path, nonnegative_integer


class LearnerMonitor(ActorMonitor):
    """Own one Learner identity's debug state without affecting protocol progress."""

    def __init__(
        self,
        *,
        diagnostics_root: Path,
        learner_id: str,
        attempt_id: str,
        device: Any,
        wall_clock: Callable[[], float] = time.time,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        """Open the active Learner writer without starting a pre-adoption window."""

        super().__init__(
            diagnostics_root=diagnostics_root,
            actor_kind="learner",
            actor_id=learner_id,
            attempt_id=attempt_id,
            device=device,
            wall_clock=wall_clock,
            monotonic=monotonic,
        )
        self._snapshot_last_step_loss: Any | None = None  # Detached device loss snapshot.
        self._last_state: str | None = None  # Suppresses unchanged state polling events.

    def base_adopted(self, *, base_global_version: int) -> None:
        """Start a fresh cycle window after successfully adopting one global base."""

        if not nonnegative_integer(base_global_version):
            raise ValueError("base_global_version must be a nonnegative integer")
        self._snapshot_last_step_loss = None
        self._start_debug_window()
        self.event("global_model_adopted", base_global_version=base_global_version)

    def state_changed(self, state: str) -> None:
        """Write one event only when the Learner lifecycle state actually changes."""

        if not isinstance(state, str) or not state:
            raise ValueError("Learner state must be a nonempty string")
        if state == self._last_state:
            return
        self._last_state = state
        self.event("learner_state_changed", state=state)

    def record_snapshot_last_step_loss(self, loss: Any) -> None:
        """Retain one detached device scalar until its committed publication boundary."""

        self._snapshot_last_step_loss = loss.detach()

    def cycle_discarded(self) -> None:
        """Drop an unpublished loss and debug window without emitting a synthetic cycle."""

        self._snapshot_last_step_loss = None
        self._discard_debug_window()

    def local_update_published(
        self,
        *,
        base_global_version: int,
        update_relative_path: str,
        steps_since_base_at_snapshot: int,
        tokens_since_base_at_snapshot: int,
        resume_cursor: int,
        completed_local_optimizer_steps: int,
    ) -> dict[str, object] | None:
        """Finish measurements after contribution commit and attempt one canonical row."""

        elapsed, peak = self._finish_debug_window()
        snapshot = self._snapshot_last_step_loss
        self._snapshot_last_step_loss = None
        if snapshot is None:
            self.error("learner cycle has no loss snapshot", error_category="ValueError")
            return None
        try:
            loss = float(snapshot)
        except Exception as exc:
            self.error("learner loss conversion failed", error_category=type(exc).__name__)
            return None
        if not math.isfinite(loss) or loss < 0.0:
            self.error("learner loss is invalid", error_category="ValueError")
            return None
        fields = {
            "base_global_version": base_global_version,
            "update_relative_path": update_relative_path,
            "steps_since_base_at_snapshot": steps_since_base_at_snapshot,
            "tokens_since_base_at_snapshot": tokens_since_base_at_snapshot,
            "resume_cursor": resume_cursor,
            "completed_local_optimizer_steps": completed_local_optimizer_steps,
            "train/snapshot_last_step_loss": loss,
            "learner/cycle_elapsed_seconds": elapsed,
            "learner/cycle_peak_gpu_memory_allocated_bytes": peak,
        }
        if (
            not nonnegative_integer(base_global_version)
            or not canonical_relative_path(update_relative_path)
            or any(
                isinstance(value, bool) or not isinstance(value, int) or value <= 0
                for value in (steps_since_base_at_snapshot, tokens_since_base_at_snapshot)
            )
            or any(
                isinstance(value, bool) or not isinstance(value, int) or value < 0
                for value in (resume_cursor, completed_local_optimizer_steps)
            )
        ):
            self.error("learner cycle fields are invalid", error_category="ValueError")
            return None
        return self.event("learner_cycle", **fields)
