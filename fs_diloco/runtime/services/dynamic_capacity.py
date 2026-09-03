"""Current four-table capacity and pending-launch reconciliation service."""

from __future__ import annotations

import math
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from ...core.config import MembershipSection, ScalingSection
from ...storage.authority import (
    AuthorityBusyError,
    AuthorityConflictError,
    CapacityAuthority,
    LaunchAuthority,
    LearnerSlot,
)
from ..pbs_scheduler import PBSJobObservation, SchedulerRequestSearch


class SchedulerAdapter(Protocol):
    """Describe the scheduler operations required by capacity reconciliation."""

    def submit_learner(
        self,
        *,
        script: str | Path,
        launch_request_id: str,
        stream_id: int,
        shared_root: str | Path,
        walltime: str,
        queue: str | None = None,
    ) -> dict[str, Any]:
        """Submit one request-tagged Learner job."""

    def query(self, job_id: str, *, historical: bool = False) -> PBSJobObservation:
        """Read one known scheduler job."""

    def search_launch_request(
        self,
        launch_request_id: str,
        *,
        timeout_seconds: float,
    ) -> SchedulerRequestSearch:
        """Search live and historical scheduler views for one request."""


class DynamicCapacityService:
    """Reconcile one-slot pending requests and current singleton capacity state."""

    def __init__(
        self,
        *,
        capacity: CapacityAuthority,
        launches: LaunchAuthority,
        scheduler: SchedulerAdapter,
        scaling: ScalingSection,
        membership: MembershipSection,
        shared_root: str | Path,
        max_clock_skew_seconds: float,
        cleanup_fenced_learner: Callable[[str], tuple[str, ...]],
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        """Bind role-scoped authorities, scheduler input, and resolved policy."""

        skew = float(max_clock_skew_seconds)
        if not math.isfinite(skew) or skew < 0.0:
            raise ValueError("max_clock_skew_seconds must be finite and nonnegative")
        self.capacity = capacity  # Capacity observations and atomic request creation.
        self.launches = launches  # Sole pending-request transition authority.
        self.scheduler = scheduler  # Live, historical, and qsub adapter.
        self.scaling = scaling  # Resolved capacity thresholds and deadlines.
        self.membership = membership  # Stable stream pool and liveness threshold.
        self.shared_root = shared_root  # Final root forwarded to new Learner jobs.
        self.max_clock_skew_seconds = skew  # Absolute-deadline protection width.
        self.cleanup_fenced_learner = cleanup_fenced_learner  # Fenced update reclamation.
        self.wall_clock = wall_clock  # Deterministic observation clock.

    def tick(self) -> tuple[str, ...]:
        """Defer one retryable Authority contention without hiding other failures."""

        try:
            return self._tick()
        except AuthorityBusyError:
            return ("authority_busy",)

    def _tick(self) -> tuple[str, ...]:
        """Run one due observation, reconciliation, replacement, and scale-out pass."""

        entry_now = float(self.wall_clock())
        state = self.capacity.read_run_state()
        if state.phase == "preclosing":
            return self._reconcile_pending()
        if state.phase != "open":
            return ("capacity_closed",)
        if state.next_capacity_observation_at > entry_now:
            return ()

        actions = list(self._reconcile_pending())
        if not self.scaling.enabled:
            return tuple(actions)
        slots = tuple(self.capacity.list_slots())
        replacement = self._confirmed_lost_slot(slots)
        decision_now = float(self.wall_clock())
        state = self.capacity.read_run_state()
        already_fenced = False
        if replacement is None:
            replacement = next(
                (
                    slot
                    for slot in slots
                    if slot.owner_state == "fenced"
                    and slot.current_learner_id is not None
                    and slot.pending_launch_request_id is None
                ),
                None,
            )
            already_fenced = replacement is not None
        if (
            replacement is not None
            and self.scaling.max_total_launch_requests > 0
            and state.dynamic_launches_started < self.scaling.max_total_launch_requests
            and state.next_dynamic_launch_at <= decision_now
        ):
            try:
                request_id = str(uuid.uuid4())
                if already_fenced:
                    planned = self.capacity.create_fenced_replacement(
                        stream_id=replacement.stream_id,
                        learner_id=str(replacement.current_learner_id),
                        request_id=request_id,
                        deadline=decision_now + self.scaling.launch_request_ttl_seconds,
                        observed_at=decision_now,
                        next_dynamic_launch_at=(decision_now + self.scaling.cooldown_seconds),
                        max_total_launch_requests=self.scaling.max_total_launch_requests,
                    )
                else:
                    planned = self.capacity.fence_and_create_replacement(
                        stream_id=replacement.stream_id,
                        learner_id=str(replacement.current_learner_id),
                        request_id=request_id,
                        deadline=decision_now + self.scaling.launch_request_ttl_seconds,
                        observed_at=decision_now,
                        stale_progress_before=(
                            decision_now - self.membership.heartbeat_dead_after_seconds
                        ),
                        scheduler_terminal_confirmed=True,
                        next_dynamic_launch_at=(decision_now + self.scaling.cooldown_seconds),
                        max_total_launch_requests=self.scaling.max_total_launch_requests,
                    )
            except AuthorityConflictError:
                actions.append("replacement_conflict")
            else:
                actions.append("replacement_planned")
                actions.extend(self._safe_reconcile_slot(planned))

        slots = tuple(self.capacity.list_slots())
        observation_now = float(self.wall_clock())
        productive = sum(self._productive(slot, now=observation_now) for slot in slots)
        reserved = sum(slot.pending_launch_request_id is not None for slot in slots)
        observed_low = productive + reserved <= self.scaling.low_contributor_threshold
        try:
            state = self.capacity.record_capacity_observation(
                observed_low=observed_low,
                observed_at=observation_now,
                next_observation_at=(
                    observation_now + self.scaling.scheduler_reconcile_interval_seconds
                ),
            )
        except AuthorityConflictError:
            return (*actions, "observation_conflict")

        total_capacity = productive + reserved
        scale_now = float(self.wall_clock())
        if (
            state.capacity_low_streak >= self.scaling.consecutive_low_windows
            and total_capacity < self.scaling.desired_contributors
            and state.next_dynamic_launch_at <= scale_now
            and self.scaling.max_total_launch_requests > 0
            and state.dynamic_launches_started < self.scaling.max_total_launch_requests
        ):
            vacant = next(
                (
                    slot
                    for slot in slots
                    if slot.owner_state == "vacant"
                    and slot.current_learner_id is None
                    and slot.pending_launch_request_id is None
                ),
                None,
            )
            if vacant is not None:
                try:
                    planned = self.capacity.create_scale_out_launch(
                        stream_id=vacant.stream_id,
                        request_id=str(uuid.uuid4()),
                        deadline=scale_now + self.scaling.launch_request_ttl_seconds,
                        observed_at=scale_now,
                        next_dynamic_launch_at=scale_now + self.scaling.cooldown_seconds,
                        max_total_launch_requests=self.scaling.max_total_launch_requests,
                    )
                except AuthorityConflictError:
                    actions.append("scale_out_conflict")
                else:
                    actions.append("scale_out_planned")
                    actions.extend(self._safe_reconcile_slot(planned))
        return tuple(actions)

    def _productive(self, slot: LearnerSlot, *, now: float) -> bool:
        """Count an active owner only while its persistent progress is fresh."""

        return bool(
            slot.owner_state == "active"
            and slot.current_learner_id is not None
            and slot.last_progress_at is not None
            and slot.last_progress_at > now - self.membership.heartbeat_dead_after_seconds
        )

    def _confirmed_lost_slot(
        self,
        slots: tuple[LearnerSlot, ...],
    ) -> LearnerSlot | None:
        """Return one stale active owner only with terminal scheduler evidence."""

        for slot in slots:
            stale_before = (
                float(self.wall_clock()) - self.membership.heartbeat_dead_after_seconds
            )
            if (
                slot.owner_state != "active"
                or slot.current_learner_id is None
                or slot.pbs_job_id is None
                or slot.last_progress_at is None
                or slot.last_progress_at > stale_before
            ):
                continue
            live = self.scheduler.query(slot.pbs_job_id)
            historical = self.scheduler.query(slot.pbs_job_id, historical=True)
            if live.classification == "finished" or (
                live.classification in {"no_record", "query_failed"}
                and historical.classification == "finished"
            ):
                return slot
        return None

    def _reconcile_pending(self) -> tuple[str, ...]:
        """Reconcile every materialized pending request once."""

        actions: list[str] = []
        for slot in tuple(self.launches.list_slots()):
            if (
                slot.pending_launch_request_id is not None
                and slot.pending_launch_source != "allocation_local"
            ):
                actions.extend(self._safe_reconcile_slot(slot))
        return tuple(actions)

    def _safe_reconcile_slot(self, slot: LearnerSlot) -> tuple[str, ...]:
        """Treat a concurrent exact-request transition as recoverable reconciliation."""

        cleanup_actions: tuple[str, ...] = ()
        if slot.pending_replace_learner_id is not None:
            try:
                removed = self.cleanup_fenced_learner(slot.pending_replace_learner_id)
            except (OSError, RuntimeError):
                return ("replacement_cleanup_failed",)
            if removed:
                cleanup_actions = ("replacement_cleanup_completed",)
        try:
            return (*cleanup_actions, *self._reconcile_slot(slot))
        except AuthorityConflictError:
            return (*cleanup_actions, "pending_conflict")

    def _reconcile_slot(self, slot: LearnerSlot) -> tuple[str, ...]:
        """Advance one exact request from its current revision and scheduler evidence."""

        if slot.pending_launch_source == "allocation_local":
            raise RuntimeError("allocation-local requests require local process evidence")
        request_id = str(slot.pending_launch_request_id)
        state = str(slot.pending_launch_state)
        if state == "manual_review":
            return ("manual_review",)
        if slot.pending_launch_source == "bootstrap":
            if slot.pending_pbs_job_id is None:
                return ("bootstrap_observed",)
            return self._reconcile_known_job(slot)
        if slot.pending_launch_source != "pbs_scheduler":
            raise RuntimeError("pending launch request has an unsupported source")
        decision_now = float(self.wall_clock())
        if self._deadline_guarded(slot, now=decision_now):
            return ("deadline_guard",)
        if state == "planned":
            if self._deadline_elapsed(slot, now=decision_now):
                self._clear_pending(slot)
                return ("deadline_cleared",)
            if not self.scaling.enabled:
                return ("planned",)
            slot = self._advance(slot, "submitting", pbs_job_id=None, now=decision_now)
            submission_now = float(self.wall_clock())
            if not self._deadline_before(slot, now=submission_now):
                planned = self._advance(
                    slot,
                    "planned",
                    pbs_job_id=None,
                    now=submission_now,
                )
                if self._deadline_elapsed(planned, now=submission_now):
                    self._clear_pending(planned)
                    return ("deadline_cleared",)
                return ("deadline_guard",)
            result = self.scheduler.submit_learner(
                script=self.scaling.learner_pbs_script,
                launch_request_id=request_id,
                stream_id=slot.stream_id,
                shared_root=self.shared_root,
                walltime=str(self.scaling.learner_walltime),
                queue=self.scaling.learner_queue,
            )
            returncode = result.get("returncode")
            job_id = result.get("job_id_normalized")
            resolved_at = float(self.wall_clock())
            if returncode == 0 and isinstance(job_id, str):
                self._advance(slot, "submitted", pbs_job_id=job_id, now=resolved_at)
                return ("submitted",)
            search, search_resolved_at = self._search_pending_request(slot)
            return self._resolve_request_search(
                slot,
                search,
                now=search_resolved_at,
                allow_absence=type(returncode) is int and returncode > 0,
            )
        if state in {"submitting", "uncertain"} and slot.pending_pbs_job_id is None:
            search, resolved_at = self._search_pending_request(slot)
            return self._resolve_request_search(
                slot,
                search,
                now=resolved_at,
            )
        if state in {"submitted", "started", "uncertain"}:
            return self._reconcile_known_job(slot)
        raise RuntimeError(f"unsupported pending launch state: {state}")

    def _search_pending_request(
        self,
        slot: LearnerSlot,
    ) -> tuple[SchedulerRequestSearch, float]:
        """Bound both scheduler views by the interval and request's remaining lifetime."""

        if slot.pending_launch_deadline is None:
            raise RuntimeError("pending launch request has no evidence deadline")
        started_at = float(self.wall_clock())
        budget = min(
            self.scaling.scheduler_reconcile_interval_seconds,
            max(0.0, slot.pending_launch_deadline - started_at),
        )
        search = self.scheduler.search_launch_request(
            str(slot.pending_launch_request_id),
            timeout_seconds=budget,
        )
        return search, float(self.wall_clock())

    def _resolve_request_search(
        self,
        slot: LearnerSlot,
        search: SchedulerRequestSearch,
        *,
        now: float,
        allow_absence: bool = True,
    ) -> tuple[str, ...]:
        """Resolve one request search without trusting immediate ambiguous absence."""

        if len(search.matches) > 1:
            uncertain = self._ensure_uncertain(slot, now=now)
            self._advance(uncertain, "manual_review", pbs_job_id=None, now=now)
            return ("manual_review",)
        if search.complete and len(search.matches) == 1:
            return self._apply_observation(slot, search.matches[0], now=now)
        if search.complete and allow_absence:
            if self._deadline_elapsed(slot, now=now):
                self._clear_pending(slot)
                return ("deadline_cleared",)
            self._advance(slot, "planned", pbs_job_id=None, now=now)
            return ("planned",)
        uncertain = self._ensure_uncertain(slot, now=now)
        if self._deadline_elapsed(uncertain, now=now):
            self._advance(uncertain, "manual_review", pbs_job_id=None, now=now)
            return ("manual_review",)
        return ("uncertain",)

    def _reconcile_known_job(self, slot: LearnerSlot) -> tuple[str, ...]:
        """Advance a request with a known PBS job from live and historical evidence."""

        job_id = str(slot.pending_pbs_job_id)
        live = self.scheduler.query(job_id)
        observation = live
        if live.classification in {"no_record", "query_failed"}:
            observation = self.scheduler.query(job_id, historical=True)
        resolved_at = float(self.wall_clock())
        if observation.classification == "finished":
            self._clear_pending(slot)
            return ("terminal_cleared",)
        if observation.classification == "running":
            if slot.pending_launch_state == "started":
                return ("started",)
            self._advance(slot, "started", pbs_job_id=job_id, now=resolved_at)
            return ("started",)
        if observation.classification in {"queued", "prologue", "suspended"}:
            if slot.pending_launch_state in {"submitted", "started"}:
                return (str(slot.pending_launch_state),)
            self._advance(slot, "submitted", pbs_job_id=job_id, now=resolved_at)
            return ("submitted",)
        uncertain = self._ensure_uncertain(slot, now=resolved_at)
        if self._deadline_elapsed(uncertain, now=resolved_at):
            self._advance(
                uncertain,
                "manual_review",
                pbs_job_id=job_id,
                now=resolved_at,
            )
            return ("manual_review",)
        return ("uncertain",)

    def _apply_observation(
        self,
        slot: LearnerSlot,
        observation: PBSJobObservation,
        *,
        now: float,
    ) -> tuple[str, ...]:
        """Apply one unique request match without inventing scheduler state."""

        if observation.classification == "finished":
            self._clear_pending(slot)
            return ("terminal_cleared",)
        if observation.classification == "running":
            self._advance(slot, "started", pbs_job_id=observation.job_id, now=now)
            return ("started",)
        self._advance(slot, "submitted", pbs_job_id=observation.job_id, now=now)
        return ("submitted",)

    def _ensure_uncertain(
        self,
        slot: LearnerSlot,
        *,
        now: float,
    ) -> LearnerSlot:
        """Enter the sole automatic uncertainty state at most once."""

        if slot.pending_launch_state == "uncertain":
            return slot
        return self._advance(
            slot,
            "uncertain",
            pbs_job_id=slot.pending_pbs_job_id,
            now=now,
        )

    def _advance(
        self,
        slot: LearnerSlot,
        target_state: str,
        *,
        pbs_job_id: str | None,
        now: float,
    ) -> LearnerSlot:
        """Apply one exact request/revision transition."""

        return self.launches.advance_pending_launch(
            stream_id=slot.stream_id,
            expected_source=str(slot.pending_launch_source),
            request_id=str(slot.pending_launch_request_id),
            revision=int(slot.pending_launch_revision),
            current_state=str(slot.pending_launch_state),
            target_state=target_state,
            pbs_job_id=pbs_job_id,
            observed_at=now,
            max_clock_skew_seconds=self.max_clock_skew_seconds,
        )

    def _clear_pending(self, slot: LearnerSlot) -> LearnerSlot:
        """Clear one exact terminal or expired request without refunding budget."""

        return self.launches.clear_pending_launch(
            stream_id=slot.stream_id,
            expected_source=str(slot.pending_launch_source),
            request_id=str(slot.pending_launch_request_id),
            revision=int(slot.pending_launch_revision),
            expected_states=(str(slot.pending_launch_state),),
        )

    def _deadline_elapsed(self, slot: LearnerSlot, *, now: float) -> bool:
        """Return whether the request evidence deadline has passed."""

        return bool(
            slot.pending_launch_deadline is not None
            and now - self.max_clock_skew_seconds >= slot.pending_launch_deadline
        )

    def _deadline_guarded(self, slot: LearnerSlot, *, now: float) -> bool:
        """Return whether clock-skew protection permits reads but no transition."""

        return bool(
            slot.pending_launch_deadline is not None
            and now + self.max_clock_skew_seconds >= slot.pending_launch_deadline
            and now - self.max_clock_skew_seconds < slot.pending_launch_deadline
        )

    def _deadline_before(self, slot: LearnerSlot, *, now: float) -> bool:
        """Return whether a fresh sample permits starting an external submission."""

        return bool(
            slot.pending_launch_deadline is not None
            and now + self.max_clock_skew_seconds < slot.pending_launch_deadline
        )
