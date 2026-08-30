"""Verify capacity, pending-launch, replacement, and operator conditions."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest

from fs_diloco.storage.authority import (
    AuthorityConflictError,
    CapacityAuthority,
    LaunchAuthority,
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
        request_id="request-0",
        revision=0,
        current_state="planned",
        target_state="submitting",
        pbs_job_id=None,
        observed_at=21.0,
    )
    submitted = launch.advance_pending_launch(
        stream_id=0,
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
            request_id="request-0",
            revision=1,
            current_state="submitting",
            target_state="uncertain",
            pbs_job_id=None,
            observed_at=23.0,
        )
    cleared = launch.clear_pending_launch(
        stream_id=0,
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
