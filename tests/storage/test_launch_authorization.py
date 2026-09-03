"""Verify capacity, pending-launch, replacement, and operator conditions."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest

from fs_diloco.storage.allocation_local import (
    AllocationLocalReplacement,
    LocalProcessEvidence,
)
from fs_diloco.storage.authority import (
    AuthorityConflictError,
    CapacityAuthority,
    LaunchAuthority,
)


class _AllocationProcesses:
    """Record allocation process ordering with configurable bounded evidence."""

    def __init__(
        self,
        capacity: CapacityAuthority,
        *,
        stop_confirmed: bool,
        start_status: str = "running",
        find_status: str = "running",
    ) -> None:
        """Configure termination confirmation and start/recovery observations."""

        self.capacity = capacity  # Provides the durable slot observed at process boundaries.
        self.stop_confirmed = stop_confirmed  # Whether the old process has exited.
        self.start_status = start_status  # Evidence returned by a fresh process start.
        self.find_status = find_status  # Evidence returned during crash recovery.
        self.actions: list[str] = []  # Ordered process calls and their durable preconditions.

    def stop_and_confirm(self, learner_id: str) -> bool:
        """Record the persisted owner state before confirming old-process exit."""

        slot = self.capacity.read_slot(0)
        self.actions.append(f"stop:{learner_id}:{slot.owner_state}")
        return self.stop_confirmed

    def start(self, *, request_id: str, stream_id: int) -> LocalProcessEvidence:
        """Record one request-tagged spawn and return its configured evidence."""

        self.actions.append(f"start:{request_id}:{stream_id}")
        return LocalProcessEvidence(self.start_status)

    def find(self, request_id: str) -> LocalProcessEvidence:
        """Record request-id recovery without starting a second process."""

        self.actions.append(f"find:{request_id}")
        return LocalProcessEvidence(self.find_status)


def _allocation_replacement(
    capacity: CapacityAuthority,
    launches: LaunchAuthority,
    processes: _AllocationProcesses,
    *,
    cleanup_fenced_learner: Callable[[str], tuple[str, ...]] = lambda _learner_id: (),
) -> AllocationLocalReplacement:
    """Build a deterministic allocation-local replacement driver for tests."""

    return AllocationLocalReplacement(
        capacity=capacity,
        launches=launches,
        processes=processes,
        launch_request_ttl_seconds=60.0,
        cooldown_seconds=10.0,
        max_total_launch_requests=4,
        cleanup_fenced_learner=cleanup_fenced_learner,
        wall_clock=lambda: 20.0,
    )


def _active_owner(database: Path) -> None:
    """Arrange one active PBS owner for replacement operations."""

    connection = sqlite3.connect(database)
    try:
        connection.execute(
            """
            UPDATE learner_slots
            SET owner_state='active', current_learner_id='learner-0',
                placement_id='placement-0', pbs_job_id='job-0',
                admitted_at=10.0, last_progress_at=12.0,
                resume_cursor=9, completed_local_optimizer_steps=5
            WHERE stream_id=0
            """
        )
        connection.commit()
    finally:
        connection.close()


def test_capacity_observation_retains_only_current_streak(
    authority_database: Callable[..., Path],
) -> None:
    """Capacity writes must update the singleton state without an observation history."""

    database = authority_database()
    with CapacityAuthority(database) as capacity:
        first = capacity.record_capacity_observation(
            observed_low=True, observed_at=20.0, next_observation_at=30.0
        )
        with pytest.raises(AuthorityConflictError):
            capacity.record_capacity_observation(
                observed_low=True, observed_at=25.0, next_observation_at=35.0
            )
        second = capacity.record_capacity_observation(
            observed_low=False, observed_at=30.0, next_observation_at=40.0
        )

    assert first.capacity_low_streak == 1
    assert second.capacity_low_streak == 0


def test_scale_out_creation_atomically_consumes_budget_and_throttle(
    authority_database: Callable[..., Path],
) -> None:
    """A non-bootstrap request must commit its slot, budget, and throttle together."""

    database = authority_database()
    capacity = CapacityAuthority(database)
    slot = capacity.create_scale_out_launch(
        stream_id=0,
        request_id="request-0",
        deadline=100.0,
        observed_at=20.0,
        next_dynamic_launch_at=40.0,
        max_total_launch_requests=2,
    )
    state = capacity.read_run_state()

    assert slot.pending_launch_state == "planned"
    assert slot.pending_launch_revision == 0
    assert state.dynamic_launches_started == 1
    assert state.next_dynamic_launch_at == 40.0
    with pytest.raises(AuthorityConflictError):
        capacity.create_scale_out_launch(
            stream_id=0,
            request_id="request-1",
            deadline=101.0,
            observed_at=40.0,
            next_dynamic_launch_at=50.0,
            max_total_launch_requests=2,
        )
    capacity.close()


def test_bootstrap_creation_uses_launch_authority_without_consuming_dynamic_budget(
    authority_database: Callable[..., Path],
) -> None:
    """Initial capacity must get one durable request without spending scale-out budget."""

    database = authority_database()
    with LaunchAuthority(database) as launches:
        slot = launches.create_bootstrap_launch(
            stream_id=0,
            request_id="bootstrap-0",
            deadline=100.0,
        )

        assert slot.owner_state == "vacant"
        assert slot.pending_launch_request_id == "bootstrap-0"
        assert slot.pending_launch_source == "bootstrap"
        assert slot.pending_launch_state == "planned"
        assert slot.pending_launch_revision == 0
        assert launches.read_run_state().dynamic_launches_started == 0
        with pytest.raises(AuthorityConflictError, match="another launch request"):
            launches.create_bootstrap_launch(
                stream_id=0,
                request_id="bootstrap-other",
                deadline=100.0,
            )


def test_bootstrap_creation_recovers_the_same_request_after_response_loss(
    authority_database: Callable[..., Path],
) -> None:
    """A lost commit response must recover one bootstrap request without duplication."""

    database = authority_database()
    response_lost = False

    def inject(point: str) -> None:
        """Lose only the first response after the bootstrap request commits."""

        nonlocal response_lost
        if point == "after_autocommit" and not response_lost:
            response_lost = True
            raise sqlite3.OperationalError("simulated connection loss")

    with LaunchAuthority(database, fault_injector=inject) as launches:
        slot = launches.create_bootstrap_launch(
            stream_id=0,
            request_id="bootstrap-response-loss",
            deadline=100.0,
        )

        assert response_lost
        assert slot.pending_launch_request_id == "bootstrap-response-loss"
        assert slot.pending_launch_revision == 0
        assert launches.read_run_state().dynamic_launches_started == 0


@pytest.mark.parametrize("fault_point", ["after_launch_write", "after_capacity_write"])
def test_launch_creation_fault_is_all_or_none(
    authority_database: Callable[..., Path], fault_point: str
) -> None:
    """A cross-row launch fault must leave both slot and budget unchanged."""

    database = authority_database()

    def inject(point: str) -> None:
        """Raise at one selected launch transaction boundary."""

        if point == fault_point:
            raise RuntimeError("injected launch failure")

    capacity = CapacityAuthority(database, fault_injector=inject)
    with pytest.raises(RuntimeError, match="injected"):
        capacity.create_scale_out_launch(
            stream_id=0,
            request_id="request-0",
            deadline=100.0,
            observed_at=20.0,
            next_dynamic_launch_at=40.0,
            max_total_launch_requests=2,
        )

    assert capacity.read_slot(0).pending_launch_request_id is None
    assert capacity.read_run_state().dynamic_launches_started == 0
    capacity.close()


@pytest.mark.parametrize("fault_point", ["after_launch_write", "after_capacity_write"])
def test_replacement_creation_fault_rolls_back_owner_fence(
    authority_database: Callable[..., Path], fault_point: str
) -> None:
    """A replacement transaction fault must preserve the active owner and launch budget."""

    database = authority_database()
    _active_owner(database)

    def inject(point: str) -> None:
        """Raise at one selected replacement transaction boundary."""

        if point == fault_point:
            raise RuntimeError("injected replacement failure")

    with CapacityAuthority(database, fault_injector=inject) as capacity:
        with pytest.raises(RuntimeError, match="injected replacement failure"):
            capacity.fence_and_create_replacement(
                stream_id=0,
                learner_id="learner-0",
                request_id="replacement-0",
                deadline=100.0,
                observed_at=20.0,
                stale_progress_before=15.0,
                scheduler_terminal_confirmed=True,
                next_dynamic_launch_at=30.0,
                max_total_launch_requests=2,
            )

        slot = capacity.read_slot(0)
        assert slot.owner_state == "active"
        assert slot.pending_launch_request_id is None
        assert capacity.read_run_state().dynamic_launches_started == 0


def test_replacement_commit_response_loss_recovers_the_same_request(
    authority_database: Callable[..., Path],
) -> None:
    """A lost commit response must recover one fenced request and one budget charge."""

    database = authority_database()
    _active_owner(database)
    response_lost = False

    def inject(point: str) -> None:
        """Lose exactly the first response after the replacement transaction commits."""

        nonlocal response_lost
        if point == "after_commit" and not response_lost:
            response_lost = True
            raise sqlite3.OperationalError("simulated connection loss")

    with CapacityAuthority(database, fault_injector=inject) as capacity:
        slot = capacity.fence_and_create_replacement(
            stream_id=0,
            learner_id="learner-0",
            request_id="replacement-response-loss",
            deadline=100.0,
            observed_at=20.0,
            stale_progress_before=15.0,
            scheduler_terminal_confirmed=True,
            next_dynamic_launch_at=30.0,
            max_total_launch_requests=2,
        )

        assert response_lost
        assert slot.owner_state == "fenced"
        assert slot.pending_launch_request_id == "replacement-response-loss"
        assert slot.pending_launch_revision == 0
        assert capacity.read_run_state().dynamic_launches_started == 1


def test_replacement_requires_stale_progress_and_terminal_scheduler_evidence(
    authority_database: Callable[..., Path],
) -> None:
    """Persistent staleness and terminal scheduler proof jointly fence an owner."""

    database = authority_database()
    _active_owner(database)
    capacity = CapacityAuthority(database)
    with pytest.raises(ValueError, match="scheduler evidence"):
        capacity.fence_and_create_replacement(
            stream_id=0,
            learner_id="learner-0",
            request_id="replacement-0",
            deadline=100.0,
            observed_at=20.0,
            stale_progress_before=15.0,
            scheduler_terminal_confirmed=False,
            next_dynamic_launch_at=30.0,
            max_total_launch_requests=2,
        )
    slot = capacity.fence_and_create_replacement(
        stream_id=0,
        learner_id="learner-0",
        request_id="replacement-0",
        deadline=100.0,
        observed_at=20.0,
        stale_progress_before=15.0,
        scheduler_terminal_confirmed=True,
        next_dynamic_launch_at=30.0,
        max_total_launch_requests=2,
    )

    assert slot.owner_state == "fenced"
    assert slot.current_learner_id == "learner-0"
    assert slot.pending_replace_learner_id == "learner-0"
    assert slot.resume_cursor == 9
    capacity.close()


def test_two_capacity_roles_cannot_replace_the_same_stream(
    authority_database: Callable[..., Path],
) -> None:
    """The slot predicate must let only one concurrent replacement intent commit."""

    database = authority_database()
    _active_owner(database)
    with CapacityAuthority(database) as first, CapacityAuthority(database) as second:
        committed = first.fence_and_create_replacement(
            stream_id=0,
            learner_id="learner-0",
            request_id="replacement-first",
            deadline=100.0,
            observed_at=20.0,
            stale_progress_before=15.0,
            scheduler_terminal_confirmed=True,
            next_dynamic_launch_at=30.0,
            max_total_launch_requests=2,
        )

        with pytest.raises(AuthorityConflictError, match="launch stream"):
            second.fence_and_create_replacement(
                stream_id=0,
                learner_id="learner-0",
                request_id="replacement-second",
                deadline=100.0,
                observed_at=30.0,
                stale_progress_before=15.0,
                scheduler_terminal_confirmed=True,
                next_dynamic_launch_at=40.0,
                max_total_launch_requests=2,
            )

        assert committed.pending_launch_request_id == "replacement-first"
        assert first.read_run_state().dynamic_launches_started == 1


def test_allocation_request_durably_fences_before_process_control(
    authority_database: Callable[..., Path],
) -> None:
    """Allocation-local replacement must record the old job and fence first."""

    database = authority_database()
    _active_owner(database)
    with CapacityAuthority(database) as capacity:
        slot = capacity.create_allocation_replacement(
            stream_id=0,
            learner_id="learner-0",
            request_id="allocation-0",
            pbs_job_id="job-0",
            deadline=100.0,
            observed_at=20.0,
            next_dynamic_launch_at=30.0,
            max_total_launch_requests=2,
        )

    assert slot.owner_state == "fenced"
    assert slot.pending_launch_source == "allocation_local"
    assert slot.pending_pbs_job_id == "job-0"


def test_launch_budget_remains_consumed_after_request_clear(
    authority_database: Callable[..., Path],
) -> None:
    """Clearing a failed request must not permit another launch beyond the total budget."""

    database = authority_database()
    with CapacityAuthority(database) as capacity, LaunchAuthority(database) as launches:
        planned = capacity.create_scale_out_launch(
            stream_id=0,
            request_id="request-0",
            deadline=100.0,
            observed_at=20.0,
            next_dynamic_launch_at=30.0,
            max_total_launch_requests=1,
        )
        launches.clear_pending_launch(
            stream_id=0,
            expected_source="pbs_scheduler",
            request_id="request-0",
            revision=int(planned.pending_launch_revision),
            expected_states=("planned",),
        )

        with pytest.raises(AuthorityConflictError, match="budget or throttle"):
            capacity.create_scale_out_launch(
                stream_id=0,
                request_id="request-1",
                deadline=110.0,
                observed_at=30.0,
                next_dynamic_launch_at=40.0,
                max_total_launch_requests=1,
            )

        assert capacity.read_slot(0).pending_launch_request_id is None
        assert capacity.read_run_state().dynamic_launches_started == 1


def test_allocation_local_waits_for_confirmed_exit_after_durable_fence(
    authority_database: Callable[..., Path],
) -> None:
    """A slow or failed kill must retain planned state and never start a replacement."""

    database = authority_database()
    _active_owner(database)
    with CapacityAuthority(database) as capacity, LaunchAuthority(database) as launches:
        processes = _AllocationProcesses(capacity, stop_confirmed=False)
        replacement = _allocation_replacement(capacity, launches, processes)

        first = replacement.run_once(
            stream_id=0,
            learner_id="learner-0",
            pbs_job_id="job-0",
            request_id="allocation-0",
        )
        second = replacement.run_once(
            stream_id=0,
            learner_id="learner-0",
            pbs_job_id="job-0",
            request_id="allocation-0",
        )

        assert first.owner_state == "fenced"
        assert first.pending_launch_state == "planned"
        assert second.pending_launch_revision == 0
        assert capacity.read_run_state().dynamic_launches_started == 1
        assert processes.actions == [
            "stop:learner-0:fenced",
            "stop:learner-0:fenced",
        ]


def test_allocation_local_starts_only_after_exit_and_records_started(
    authority_database: Callable[..., Path],
) -> None:
    """A successor must normalize the parent job and continue after old-process exit."""

    database = authority_database()
    _active_owner(database)
    with CapacityAuthority(database) as capacity, LaunchAuthority(database) as launches:
        capacity.create_allocation_replacement(
            stream_id=0,
            learner_id="learner-0",
            request_id="allocation-0",
            pbs_job_id="job-0",
            deadline=80.0,
            observed_at=20.0,
            next_dynamic_launch_at=30.0,
            max_total_launch_requests=4,
        )
        processes = _AllocationProcesses(capacity, stop_confirmed=True)

        def cleanup_fenced_learner(learner_id: str) -> tuple[str, ...]:
            """Record cleanup between confirmed exit and replacement start."""

            processes.actions.append(f"cleanup:{learner_id}")
            return ()

        replacement = _allocation_replacement(
            capacity,
            launches,
            processes,
            cleanup_fenced_learner=cleanup_fenced_learner,
        )

        slot = replacement.run_once(
            stream_id=0,
            learner_id="learner-0",
            pbs_job_id="job-0.server",
            request_id="allocation-0",
        )

        assert slot.pending_launch_state == "started"
        assert slot.pending_launch_revision == 2
        assert processes.actions == [
            "stop:learner-0:fenced",
            "cleanup:learner-0",
            "start:allocation-0:0",
        ]


def test_allocation_local_absent_spawn_rearms_with_allocation_job_identity(
    authority_database: Callable[..., Path],
) -> None:
    """A definitely absent local spawn must retain the parent allocation identity."""

    database = authority_database()
    _active_owner(database)
    with CapacityAuthority(database) as capacity, LaunchAuthority(database) as launches:
        processes = _AllocationProcesses(
            capacity,
            stop_confirmed=True,
            start_status="absent",
        )
        replacement = _allocation_replacement(capacity, launches, processes)

        slot = replacement.run_once(
            stream_id=0,
            learner_id="learner-0",
            pbs_job_id="job-0",
            request_id="allocation-0",
        )

        assert slot.pending_launch_state == "planned"
        assert slot.pending_pbs_job_id == "job-0"
        assert slot.pending_launch_revision == 2
        assert processes.actions == [
            "stop:learner-0:fenced",
            "start:allocation-0:0",
        ]


def test_allocation_local_recovers_uncertain_spawn_without_resubmission(
    authority_database: Callable[..., Path],
) -> None:
    """A crash-window lookup must resolve the same request without another spawn."""

    database = authority_database()
    _active_owner(database)
    with CapacityAuthority(database) as capacity, LaunchAuthority(database) as launches:
        capacity.create_allocation_replacement(
            stream_id=0,
            learner_id="learner-0",
            request_id="allocation-0",
            pbs_job_id="job-0",
            deadline=80.0,
            observed_at=20.0,
            next_dynamic_launch_at=30.0,
            max_total_launch_requests=4,
        )
        submitting = launches.advance_pending_launch(
            stream_id=0,
            expected_source="allocation_local",
            request_id="allocation-0",
            revision=0,
            current_state="planned",
            target_state="submitting",
            pbs_job_id="job-0",
            observed_at=20.0,
        )
        assert submitting.pending_launch_state == "submitting"
        processes = _AllocationProcesses(
            capacity,
            stop_confirmed=True,
            find_status="running",
        )
        replacement = _allocation_replacement(capacity, launches, processes)

        slot = replacement.run_once(
            stream_id=0,
            learner_id="learner-0",
            pbs_job_id="job-0",
            request_id="allocation-0",
        )

        assert slot.pending_launch_state == "started"
        assert capacity.read_run_state().dynamic_launches_started == 1
        assert processes.actions == [
            "stop:learner-0:fenced",
            "find:allocation-0",
        ]


def test_allocation_local_rearms_when_a_started_process_disappears(
    authority_database: Callable[..., Path],
) -> None:
    """A started request with no local process must return to planned without spawning twice."""

    database = authority_database()
    _active_owner(database)
    with CapacityAuthority(database) as capacity, LaunchAuthority(database) as launches:
        capacity.create_allocation_replacement(
            stream_id=0,
            learner_id="learner-0",
            request_id="allocation-0",
            pbs_job_id="job-0",
            deadline=80.0,
            observed_at=20.0,
            next_dynamic_launch_at=30.0,
            max_total_launch_requests=4,
        )
        submitting = launches.advance_pending_launch(
            stream_id=0,
            expected_source="allocation_local",
            request_id="allocation-0",
            revision=0,
            current_state="planned",
            target_state="submitting",
            pbs_job_id="job-0",
            observed_at=20.0,
        )
        launches.advance_pending_launch(
            stream_id=0,
            expected_source="allocation_local",
            request_id="allocation-0",
            revision=int(submitting.pending_launch_revision),
            current_state="submitting",
            target_state="started",
            pbs_job_id="job-0",
            observed_at=20.0,
        )
        processes = _AllocationProcesses(
            capacity,
            stop_confirmed=True,
            find_status="absent",
        )
        replacement = _allocation_replacement(capacity, launches, processes)

        slot = replacement.run_once(
            stream_id=0,
            learner_id="learner-0",
            pbs_job_id="job-0",
            request_id="allocation-0",
        )

        assert slot.pending_launch_state == "planned"
        assert slot.pending_launch_revision == 4
        assert slot.pending_pbs_job_id == "job-0"
        assert processes.actions == [
            "stop:learner-0:fenced",
            "find:allocation-0",
        ]


def test_allocation_local_rejects_a_different_parent_job(
    authority_database: Callable[..., Path],
) -> None:
    """A wrapper from another allocation must not control the current pending request."""

    database = authority_database()
    _active_owner(database)
    with CapacityAuthority(database) as capacity, LaunchAuthority(database) as launches:
        capacity.create_allocation_replacement(
            stream_id=0,
            learner_id="learner-0",
            request_id="allocation-0",
            pbs_job_id="job-0",
            deadline=80.0,
            observed_at=20.0,
            next_dynamic_launch_at=30.0,
            max_total_launch_requests=4,
        )
        processes = _AllocationProcesses(capacity, stop_confirmed=True)
        replacement = _allocation_replacement(capacity, launches, processes)

        with pytest.raises(RuntimeError, match="another allocation-local replacement"):
            replacement.run_once(
                stream_id=0,
                learner_id="learner-0",
                pbs_job_id="different-job",
                request_id="allocation-0",
            )

        assert processes.actions == []


def test_allocation_local_unknown_spawn_requires_review_at_deadline(
    authority_database: Callable[..., Path],
) -> None:
    """Unknown local process evidence must stop at manual review after its deadline."""

    database = authority_database()
    _active_owner(database)
    with CapacityAuthority(database) as capacity, LaunchAuthority(database) as launches:
        capacity.create_allocation_replacement(
            stream_id=0,
            learner_id="learner-0",
            request_id="allocation-0",
            pbs_job_id="job-0",
            deadline=80.0,
            observed_at=20.0,
            next_dynamic_launch_at=30.0,
            max_total_launch_requests=4,
        )
        launches.advance_pending_launch(
            stream_id=0,
            expected_source="allocation_local",
            request_id="allocation-0",
            revision=0,
            current_state="planned",
            target_state="submitting",
            pbs_job_id="job-0",
            observed_at=20.0,
        )
        processes = _AllocationProcesses(
            capacity,
            stop_confirmed=True,
            find_status="unknown",
        )
        replacement = AllocationLocalReplacement(
            capacity=capacity,
            launches=launches,
            processes=processes,
            launch_request_ttl_seconds=60.0,
            cooldown_seconds=10.0,
            max_total_launch_requests=4,
            cleanup_fenced_learner=lambda _learner_id: (),
            wall_clock=lambda: 80.0,
        )

        slot = replacement.run_once(
            stream_id=0,
            learner_id="learner-0",
            pbs_job_id="job-0",
            request_id="allocation-0",
        )

        assert slot.pending_launch_state == "manual_review"
        assert slot.pending_launch_revision == 3
        assert processes.actions == [
            "stop:learner-0:fenced",
            "find:allocation-0",
        ]


def test_manual_review_applies_only_explicit_absence_or_unique_job_evidence(
    authority_database: Callable[..., Path],
) -> None:
    """Operator resolution must reuse the request and choose one legal evidence outcome."""

    database = authority_database()
    with CapacityAuthority(database) as capacity, LaunchAuthority(database) as launches:
        for stream_id, request_id in ((0, "absent"), (1, "unique")):
            capacity.create_scale_out_launch(
                stream_id=stream_id,
                request_id=request_id,
                deadline=100.0,
                observed_at=20.0 + stream_id * 10.0,
                next_dynamic_launch_at=30.0 + stream_id * 10.0,
                max_total_launch_requests=2,
            )
            submitting = launches.advance_pending_launch(
                stream_id=stream_id,
                expected_source="pbs_scheduler",
                request_id=request_id,
                revision=0,
                current_state="planned",
                target_state="submitting",
                pbs_job_id=None,
                observed_at=21.0 + stream_id * 10.0,
            )
            uncertain = launches.advance_pending_launch(
                stream_id=stream_id,
                expected_source="pbs_scheduler",
                request_id=request_id,
                revision=int(submitting.pending_launch_revision),
                current_state="submitting",
                target_state="uncertain",
                pbs_job_id=None,
                observed_at=22.0 + stream_id * 10.0,
            )
            launches.advance_pending_launch(
                stream_id=stream_id,
                expected_source="pbs_scheduler",
                request_id=request_id,
                revision=int(uncertain.pending_launch_revision),
                current_state="uncertain",
                target_state="manual_review",
                pbs_job_id=None,
                observed_at=23.0 + stream_id * 10.0,
            )

        absent = launches.advance_pending_launch(
            stream_id=0,
            expected_source="pbs_scheduler",
            request_id="absent",
            revision=3,
            current_state="manual_review",
            target_state="planned",
            pbs_job_id=None,
            observed_at=40.0,
        )
        unique = launches.advance_pending_launch(
            stream_id=1,
            expected_source="pbs_scheduler",
            request_id="unique",
            revision=3,
            current_state="manual_review",
            target_state="submitted",
            pbs_job_id="job-unique",
            observed_at=40.0,
        )

        assert absent.pending_launch_request_id == "absent"
        assert absent.pending_launch_state == "planned"
        assert absent.pending_pbs_job_id is None
        assert unique.pending_launch_request_id == "unique"
        assert unique.pending_launch_state == "submitted"
        assert unique.pending_pbs_job_id == "job-unique"
        assert capacity.read_run_state().dynamic_launches_started == 2


def test_pending_launch_revision_and_state_machine_reject_stale_updates(
    authority_database: Callable[..., Path],
) -> None:
    """Every scheduler or operator update must match request, revision, and state."""

    database = authority_database()
    capacity = CapacityAuthority(database)
    capacity.create_scale_out_launch(
        stream_id=0,
        request_id="request-0",
        deadline=100.0,
        observed_at=20.0,
        next_dynamic_launch_at=30.0,
        max_total_launch_requests=2,
    )
    launch = LaunchAuthority(database)
    submitting = launch.advance_pending_launch(
        stream_id=0,
        expected_source="pbs_scheduler",
        request_id="request-0",
        revision=0,
        current_state="planned",
        target_state="submitting",
        pbs_job_id=None,
        observed_at=21.0,
    )
    submitted = launch.advance_pending_launch(
        stream_id=0,
        expected_source="pbs_scheduler",
        request_id="request-0",
        revision=1,
        current_state="submitting",
        target_state="submitted",
        pbs_job_id="job-1",
        observed_at=22.0,
    )
    with pytest.raises(AuthorityConflictError):
        launch.advance_pending_launch(
            stream_id=0,
            expected_source="pbs_scheduler",
            request_id="request-0",
            revision=1,
            current_state="submitting",
            target_state="uncertain",
            pbs_job_id=None,
            observed_at=23.0,
        )
    cleared = launch.clear_pending_launch(
        stream_id=0,
        expected_source="pbs_scheduler",
        request_id="request-0",
        revision=2,
        expected_states=("submitted",),
    )

    assert submitting.pending_launch_revision == 1
    assert submitted.pending_pbs_job_id == "job-1"
    assert cleared.pending_launch_request_id is None
    assert capacity.read_run_state().dynamic_launches_started == 1
    capacity.close()
    launch.close()


def test_pending_mutations_reject_a_caller_with_the_wrong_source(
    authority_database: Callable[..., Path],
) -> None:
    """Source is part of every pending-request CAS, not advisory caller metadata."""

    database = authority_database()
    with CapacityAuthority(database) as capacity, LaunchAuthority(database) as launches:
        planned = capacity.create_scale_out_launch(
            stream_id=0,
            request_id="request-0",
            deadline=100.0,
            observed_at=20.0,
            next_dynamic_launch_at=30.0,
            max_total_launch_requests=2,
        )
        with pytest.raises(AuthorityConflictError):
            launches.advance_pending_launch(
                stream_id=0,
                expected_source="bootstrap",
                request_id="request-0",
                revision=int(planned.pending_launch_revision),
                current_state="planned",
                target_state="submitting",
                pbs_job_id=None,
                observed_at=21.0,
            )
        with pytest.raises(AuthorityConflictError):
            launches.clear_pending_launch(
                stream_id=0,
                expected_source="bootstrap",
                request_id="request-0",
                revision=int(planned.pending_launch_revision),
                expected_states=("planned",),
            )
        current = launches.read_slot(0)
        assert current.pending_launch_source == "pbs_scheduler"
        assert current.pending_launch_state == "planned"
        assert current.pending_launch_revision == 0
