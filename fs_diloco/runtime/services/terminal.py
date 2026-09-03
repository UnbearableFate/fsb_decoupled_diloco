"""Drive the four-table post-horizon closing state machine."""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from typing import Any, Protocol

from ...storage.authority import (
    AuthorityFinalizationError,
    AuthorityFenceError,
    FinalizedMetrics,
    LeaderFence,
    LearnerSlot,
    RunState,
    SyncerAuthority,
)
from ...storage.run_initializer import RuntimeRun
from ..pbs_scheduler import PBSJobObservation


class SchedulerAdapter(Protocol):
    """Expose the sole scheduler read required for hard-crash evidence."""

    def query(self, job_id: str, *, historical: bool = False) -> PBSJobObservation:
        """Read one live or historical scheduler record."""


class PendingLaunchService(Protocol):
    """Reconcile existing launch requests without owning closing state."""

    def tick(self) -> tuple[str, ...]:
        """Advance one bounded pending-launch reconciliation pass."""


class TerminalFinalizationError(RuntimeError):
    """Report a stable finalization-input error after Authority enters error."""


class TerminalService:
    """Advance preclosing, participant resolution, and finalization under one fence."""

    def __init__(
        self,
        *,
        runtime_run: RuntimeRun,
        authority: SyncerAuthority,
        fence: LeaderFence,
        scheduler: SchedulerAdapter,
        monitor: Any,
        pending_launch_service: PendingLaunchService,
        renewer: Any | None = None,
        wall_clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """Bind the current leader, scheduler evidence, and bounded wait hooks."""

        self.runtime_run = runtime_run  # Immutable config, run record, and paths.
        self.authority = authority  # Main-thread closing transaction role.
        self.fence = fence  # Fresh leader owner and epoch for every mutation.
        self.scheduler = scheduler  # Live and historical hard-crash evidence.
        self.monitor = monitor  # Optional owner-provided Syncer diagnostics.
        self.pending_launch_service = pending_launch_service  # Existing-request reconciler.
        self.renewer = renewer  # Independent lease health and interruptible wait source.
        self.wall_clock = wall_clock  # Injectable Unix clock for absolute deadlines.
        self.sleep = sleep  # Fallback bounded wait when no renewer wait is exposed.
        self._last_progress: str | None = None  # Suppresses unchanged terminal polling rows.
        self._unresolved_reported_generation: int | None = None  # One overdue warning per close.

    def run(self, *, reason: str = "target_global_reached") -> FinalizedMetrics:
        """Run until finalized, or raise after a fenced or controlled-error result."""

        if not reason:
            raise ValueError("terminal close reason must be nonempty")
        while True:
            progress = self.tick(reason=reason)
            if isinstance(progress, FinalizedMetrics):
                return progress
            if progress != self._last_progress:
                _event(self.monitor, "terminal_progress", action=progress)
                self._last_progress = progress
            self._wait_one_slice()

    def tick(self, *, reason: str = "target_global_reached") -> str | FinalizedMetrics:
        """Advance at most one durable closing phase or evidence pass."""

        if not reason:
            raise ValueError("terminal close reason must be nonempty")
        control = self.authority.observe_control()
        target = self.runtime_run.config.sync.stop_after_outer_steps
        if control.global_model.version < target:
            raise AuthorityFenceError("terminal close requires the configured global horizon")
        if control.global_model.version > target:
            stable_reason = "authority global version exceeds configured horizon"
            if control.run_state.phase in {"open", "preclosing", "draining"}:
                self.authority.transition_to_error(
                    self.fence,
                    reason=stable_reason,
                    observed_at=float(self.wall_clock()),
                    max_clock_skew_seconds=(self.runtime_run.config.leader.max_clock_skew_seconds),
                )
            raise TerminalFinalizationError(stable_reason)

        state = control.run_state
        if state.phase == "finalized":
            return _metrics_from_finalized_state(state)
        if state.phase == "error":
            raise TerminalFinalizationError(f"run entered error: {state.close_reason}")
        if state.phase == "open":
            now = float(self.wall_clock())
            self.authority.begin_preclosing(
                self.fence,
                target_global_version=target,
                close_reason=reason,
                close_requested_at=now,
                registration_deadline=(
                    now + self.runtime_run.config.terminal.registration_visibility_grace_seconds
                ),
                max_clock_skew_seconds=(self.runtime_run.config.leader.max_clock_skew_seconds),
            )
            return "preclosing"
        if state.phase == "preclosing":
            return self._advance_preclosing(state)
        if state.phase == "draining":
            return self._advance_draining(state)
        raise RuntimeError(f"unsupported terminal phase: {state.phase}")

    def _advance_preclosing(self, state: RunState) -> str:
        """Respect the registration guard band before freezing participants."""

        if state.registration_deadline is None:
            raise RuntimeError("preclosing state has no registration deadline")
        now = float(self.wall_clock())
        skew = float(self.runtime_run.config.leader.max_clock_skew_seconds)
        if now + skew < state.registration_deadline:
            self._reconcile_pending_launches()
            return "registration_open"
        if now - skew < state.registration_deadline:
            return "registration_guard"

        self._reconcile_pending_launches()
        if any(slot.pending_launch_request_id is not None for slot in self.authority.list_slots()):
            return "pending_launches"
        current = self.authority.read_run_state()
        if current.phase != "preclosing" or current.terminal_generation != state.terminal_generation:
            raise AuthorityFenceError("preclosing generation changed during reconciliation")
        now = float(self.wall_clock())
        self.authority.begin_draining(
            self.fence,
            terminal_generation=state.terminal_generation,
            target_global_version=self.runtime_run.config.sync.stop_after_outer_steps,
            observed_at=now,
            drain_deadline=(now + self.runtime_run.config.terminal.drain_ack_timeout_seconds),
            max_clock_skew_seconds=skew,
        )
        return "draining"

    def _advance_draining(self, state: RunState) -> str | FinalizedMetrics:
        """Apply only terminal scheduler evidence, then finalize resolved participants."""

        skew = float(self.runtime_run.config.leader.max_clock_skew_seconds)
        generation = state.terminal_generation
        for slot in self.authority.list_slots():
            if not _awaiting_resolution(slot, generation=generation):
                continue
            if slot.pbs_job_id is None or not self._scheduler_confirms_terminal(slot.pbs_job_id):
                continue
            self.authority.resolve_hard_crash(
                self.fence,
                stream_id=slot.stream_id,
                learner_id=str(slot.current_learner_id),
                terminal_generation=generation,
                scheduler_terminal_confirmed=True,
                max_clock_skew_seconds=skew,
            )
            _event(
                self.monitor,
                "terminal_hard_crash_resolved",
                stream_id=slot.stream_id,
                learner_id=slot.current_learner_id,
                pbs_job_id=slot.pbs_job_id,
            )

        slots = tuple(self.authority.list_slots())
        decision_now = float(self.wall_clock())
        if any(_awaiting_resolution(slot, generation=generation) for slot in slots):
            if (
                state.drain_deadline is not None
                and decision_now - skew >= state.drain_deadline
            ):
                if self._unresolved_reported_generation != generation:
                    _event(
                        self.monitor,
                        "terminal_participants_unresolved",
                        terminal_generation=generation,
                    )
                    self._unresolved_reported_generation = generation
            return "drain_wait"
        try:
            metrics = self.authority.finalize(
                self.fence,
                terminal_generation=generation,
                target_global_version=self.runtime_run.config.sync.stop_after_outer_steps,
                max_clock_skew_seconds=skew,
            )
        except AuthorityFinalizationError as exc:
            stable_reason = f"terminal finalization failed: {exc}"
            self.authority.transition_to_error(
                self.fence,
                reason=stable_reason,
                observed_at=decision_now,
                max_clock_skew_seconds=skew,
            )
            _event(self.monitor, "terminal_finalization_error", error=str(exc))
            raise TerminalFinalizationError(stable_reason) from exc
        return metrics

    def _reconcile_pending_launches(self) -> None:
        """Run one existing-request pass and record only diagnostics."""

        for action in self.pending_launch_service.tick():
            _event(self.monitor, "terminal_pending_launch_action", action=action)

    def _scheduler_confirms_terminal(self, job_id: str) -> bool:
        """Require an explicit terminal class from the live or historical view."""

        live = self.scheduler.query(job_id)
        if live.classification == "finished":
            return True
        if live.classification not in {"no_record", "query_failed"}:
            return False
        return self.scheduler.query(job_id, historical=True).classification == "finished"

    def _wait_one_slice(self) -> None:
        """Wait one bounded control interval while surfacing renewal failure."""

        delay = float(self.runtime_run.config.sync.scan_interval_seconds)
        if self.renewer is None:
            self.sleep(delay)
            return
        self.renewer.raise_if_failed()
        wait = getattr(self.renewer, "wait", None)
        if wait is None:
            self.sleep(delay)
        elif wait(delay):
            self.renewer.raise_if_failed()
            raise AuthorityFenceError("terminal wait was interrupted")
        self.renewer.raise_if_failed()


def _awaiting_resolution(slot: LearnerSlot, *, generation: int) -> bool:
    """Identify one unresolved participant from its current slot fields."""

    return bool(
        slot.owner_state == "draining"
        and slot.terminal_generation == generation
        and slot.terminal_resolution is None
    )


def _metrics_from_finalized_state(state: RunState) -> FinalizedMetrics:
    """Validate and return the complete already-committed metric tuple."""

    values = (state.finalized_at, state.training_time_seconds)
    if (
        any(value is None or not math.isfinite(value) for value in values)
        or state.finalized_at is None
        or state.training_time_seconds != state.finalized_at - state.created_at
    ):
        raise TerminalFinalizationError("finalized run has incomplete or inconsistent metrics")
    return FinalizedMetrics(
        state.finalized_at,
        state.training_time_seconds,
    )


def _event(monitor: Any, event_type: str, **fields: object) -> None:
    """Write a Syncer debug event only when an active monitor or test sink exists."""

    if monitor is not None:
        monitor.event(event_type, **fields)
