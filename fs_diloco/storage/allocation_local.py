"""Direct SQL and process-control boundary for allocation-local replacement."""

from __future__ import annotations

import math
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from ..runtime.pbs_scheduler import normalize_job_id
from .authority import CapacityAuthority, LaunchAuthority, LearnerSlot


@dataclass(frozen=True)
class LocalProcessEvidence:
    """Describe the request-tagged replacement process after a start or lookup."""

    status: str  # Exactly running, absent, or unknown.

    def __post_init__(self) -> None:
        """Reject process evidence that cannot drive the current state machine."""

        if self.status not in {"running", "absent", "unknown"}:
            raise ValueError("local process status must be running, absent, or unknown")


class AllocationProcessController(Protocol):
    """Provide allocation-specific process actions outside SQLite transactions."""

    def stop_and_confirm(self, learner_id: str) -> bool:
        """Terminate the old process and return only after confirmed exit."""

    def start(self, *, request_id: str, stream_id: int) -> LocalProcessEvidence:
        """Start one request-tagged replacement process."""

    def find(self, request_id: str) -> LocalProcessEvidence:
        """Resolve an uncertain start from allocation-local process evidence."""


class AllocationLocalReplacement:
    """Fence, stop, and replace one Learner without protocol JSON files."""

    def __init__(
        self,
        *,
        capacity: CapacityAuthority,
        launches: LaunchAuthority,
        processes: AllocationProcessController,
        launch_request_ttl_seconds: float,
        cooldown_seconds: float,
        max_total_launch_requests: int,
        cleanup_fenced_learner: Callable[[str], tuple[str, ...]],
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        """Bind role authorities and reject non-positive request policy values."""

        ttl = float(launch_request_ttl_seconds)
        cooldown = float(cooldown_seconds)
        if not math.isfinite(ttl) or ttl <= 0.0:
            raise ValueError("launch_request_ttl_seconds must be finite and positive")
        if not math.isfinite(cooldown) or cooldown <= 0.0:
            raise ValueError("cooldown_seconds must be finite and positive")
        if (
            isinstance(max_total_launch_requests, bool)
            or not isinstance(max_total_launch_requests, int)
            or max_total_launch_requests <= 0
        ):
            raise ValueError("max_total_launch_requests must be a positive integer")
        self.capacity = capacity  # Durable fence and budget transaction.
        self.launches = launches  # Exact pending state transitions.
        self.processes = processes  # Kill, spawn, and local request lookup.
        self.launch_request_ttl_seconds = ttl  # Fresh request evidence deadline.
        self.cooldown_seconds = cooldown  # Global launch throttle interval.
        self.max_total_launch_requests = max_total_launch_requests  # Shared request budget.
        self.cleanup_fenced_learner = cleanup_fenced_learner  # Post-exit update reclamation.
        self.wall_clock = wall_clock  # Deterministic wall clock callable.

    def run_once(
        self,
        *,
        stream_id: int,
        learner_id: str,
        pbs_job_id: str,
        request_id: str | None = None,
    ) -> LearnerSlot:
        """Advance one replacement while keeping the durable fence before process control."""

        now = float(self.wall_clock())
        canonical_pbs_job_id = normalize_job_id(pbs_job_id)
        slot = self.capacity.read_slot(stream_id)
        if slot.pending_launch_request_id is None:
            request = request_id or str(uuid.uuid4())
            slot = self.capacity.create_allocation_replacement(
                stream_id=stream_id,
                learner_id=learner_id,
                request_id=request,
                pbs_job_id=canonical_pbs_job_id,
                deadline=now + self.launch_request_ttl_seconds,
                observed_at=now,
                next_dynamic_launch_at=now + self.cooldown_seconds,
                max_total_launch_requests=self.max_total_launch_requests,
            )
        self._require_request(
            slot,
            learner_id=learner_id,
            pbs_job_id=canonical_pbs_job_id,
            request_id=request_id,
        )
        state = str(slot.pending_launch_state)
        if state == "manual_review":
            return slot
        if not self.processes.stop_and_confirm(learner_id):
            return slot
        self.cleanup_fenced_learner(learner_id)
        if state == "planned":
            slot = self._advance(slot, "submitting", now=now)
            evidence = self.processes.start(
                request_id=str(slot.pending_launch_request_id),
                stream_id=stream_id,
            )
        elif state in {"submitting", "uncertain", "started"}:
            evidence = self.processes.find(str(slot.pending_launch_request_id))
        else:
            raise RuntimeError(f"unsupported allocation-local launch state: {state}")

        if evidence.status == "running":
            return (
                slot
                if slot.pending_launch_state == "started"
                else self._advance(slot, "started", now=now)
            )
        if evidence.status == "absent":
            if slot.pending_launch_state == "started":
                slot = self._advance(slot, "uncertain", now=now)
            return self._advance(slot, "planned", now=now)
        uncertain = (
            slot
            if slot.pending_launch_state == "uncertain"
            else self._advance(slot, "uncertain", now=now)
        )
        if (
            uncertain.pending_launch_deadline is not None
            and now >= uncertain.pending_launch_deadline
        ):
            return self._advance(uncertain, "manual_review", now=now)
        return uncertain

    @staticmethod
    def _require_request(
        slot: LearnerSlot,
        *,
        learner_id: str,
        pbs_job_id: str,
        request_id: str | None,
    ) -> None:
        """Reject takeover of another source, owner, or explicit request."""

        if (
            slot.pending_launch_source != "allocation_local"
            or slot.pending_replace_learner_id != learner_id
            or slot.pending_pbs_job_id != pbs_job_id
            or (request_id is not None and slot.pending_launch_request_id != request_id)
        ):
            raise RuntimeError("another allocation-local replacement owns this stream")

    def _advance(self, slot: LearnerSlot, target_state: str, *, now: float) -> LearnerSlot:
        """Apply one allocation request transition with its exact revision."""

        return self.launches.advance_pending_launch(
            stream_id=slot.stream_id,
            expected_source="allocation_local",
            request_id=str(slot.pending_launch_request_id),
            revision=int(slot.pending_launch_revision),
            current_state=str(slot.pending_launch_state),
            target_state=target_state,
            pbs_job_id=slot.pending_pbs_job_id,
            observed_at=now,
        )
