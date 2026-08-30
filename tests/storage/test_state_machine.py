"""Verify leader fencing, closing phases, error recovery, and finalization."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest

from fs_diloco.storage.authority import (
    AuthorityFenceError,
    AuthorityFinalizationError,
    LearnerAuthority,
    LeaderFence,
    SyncerAuthority,
)


class Clock:
    """Provide mutable deterministic Unix time to leader transaction tests."""

    def __init__(self, now: float = 20.0) -> None:
        """Start at one finite wall-clock value."""

        self.now = now  # Current wall time returned to production code.

    def __call__(self) -> float:
        """Return the current wall-clock value."""

        return self.now


def _active_slot(database: Path, *, stream_id: int, learner_id: str) -> None:
    """Arrange one active owner without introducing a launch protocol fixture."""

    connection = sqlite3.connect(database)
    try:
        connection.execute(
            """
            UPDATE learner_slots
            SET owner_state='active', current_learner_id=?, placement_id=?,
                pbs_job_id=?, admitted_at=12.0, last_progress_at=12.0
            WHERE stream_id=?
            """,
            (learner_id, f"placement-{stream_id}", f"job-{stream_id}", stream_id),
        )
        connection.commit()
    finally:
        connection.close()


def _leader(database: Path, clock: Clock) -> tuple[SyncerAuthority, LeaderFence]:
    """Acquire and return one safely leased Syncer role."""

    syncer = SyncerAuthority(database, wall_clock=clock)
    lease = syncer.acquire_leadership(
        owner_id="syncer-0",
        lease_duration_seconds=100.0,
        max_clock_skew_seconds=1.0,
        observed_at=clock.now,
    )
    return syncer, lease.fence


def test_acquire_renew_takeover_and_global_cas_are_fenced(
    authority_database: Callable[..., Path],
) -> None:
    """Only the safe current epoch may renew or advance the global pointer."""

    database = authority_database()
    clock = Clock()
    syncer, fence = _leader(database, clock)
    renewed = syncer.renew_leadership(
        fence,
        lease_duration_seconds=120.0,
        max_clock_skew_seconds=1.0,
        observed_at=21.0,
    )
    global_model = syncer.commit_normal_global(
        fence,
        base_global_version=0,
        weight_relative_path="globals/e1/syncer-0/g1/attempt.safetensors",
        max_clock_skew_seconds=1.0,
        observed_at=22.0,
    )

    assert renewed.fence == fence
    assert global_model.version == 1
    with pytest.raises(AuthorityFenceError):
        syncer.commit_normal_global(
            LeaderFence("stale", fence.epoch),
            base_global_version=1,
            weight_relative_path="globals/e1/stale/g2/attempt.safetensors",
            max_clock_skew_seconds=1.0,
            observed_at=22.0,
        )

    clock.now = renewed.lease_expires_at + 2.0
    successor = SyncerAuthority(database, wall_clock=clock)
    takeover = successor.acquire_leadership(
        owner_id="syncer-1",
        lease_duration_seconds=100.0,
        max_clock_skew_seconds=1.0,
        observed_at=clock.now,
    )
    assert takeover.fence.epoch == fence.epoch + 1
    syncer.close()
    successor.close()


def test_normal_scan_materializes_control_and_exact_base_rows_in_identity_order(
    authority_database: Callable[..., Path],
) -> None:
    """Syncer scans must not retain cursors or mix historical-base contributions."""

    database = authority_database()
    connection = sqlite3.connect(database)
    try:
        connection.executemany(
            "INSERT INTO learner_contributions "
            "(base_global_version, learner_id, inner_cycle_declared_at) VALUES (?, ?, 1.0)",
            [(0, "learner-b"), (1, "historical"), (0, "learner-a")],
        )
        connection.commit()
    finally:
        connection.close()

    with SyncerAuthority(database) as syncer:
        control = syncer.observe_control()
        contributions = syncer.list_base_contributions(0)

    assert control.global_model.version == 0
    assert control.run_state.phase == "open"
    assert [row.learner_id for row in contributions] == ["learner-a", "learner-b"]
    assert not hasattr(contributions[0], "cycle_mean_loss")


def test_closing_requires_target_global_and_selects_all_current_participants(
    authority_database: Callable[..., Path],
) -> None:
    """The horizon gate and participant freeze must be one leader-fenced sequence."""

    database = authority_database()
    _active_slot(database, stream_id=0, learner_id="learner-0")
    _active_slot(database, stream_id=1, learner_id="learner-1")
    clock = Clock()
    syncer, fence = _leader(database, clock)

    with pytest.raises(AuthorityFenceError):
        syncer.begin_preclosing(
            fence,
            target_global_version=1,
            close_reason="target reached",
            close_requested_at=21.0,
            registration_deadline=25.0,
            max_clock_skew_seconds=1.0,
        )
    syncer.commit_normal_global(
        fence,
        base_global_version=0,
        weight_relative_path="globals/e1/syncer-0/g1/attempt.safetensors",
        max_clock_skew_seconds=1.0,
        observed_at=21.0,
    )
    preclosing = syncer.begin_preclosing(
        fence,
        target_global_version=1,
        close_reason="target reached",
        close_requested_at=22.0,
        registration_deadline=25.0,
        max_clock_skew_seconds=1.0,
    )
    clock.now = 27.0
    draining, slots = syncer.begin_draining(
        fence,
        terminal_generation=preclosing.terminal_generation,
        target_global_version=1,
        observed_at=27.0,
        drain_deadline=50.0,
        max_clock_skew_seconds=1.0,
    )

    assert draining.phase == "draining"
    assert {slot.current_learner_id for slot in slots} == {"learner-0", "learner-1"}
    assert all(slot.owner_state == "draining" for slot in slots)
    assert all(slot.close_resume_cursor == 0 for slot in slots)
    syncer.close()


def test_finalization_uses_each_terminal_identity_last_published_loss(
    authority_database: Callable[..., Path],
) -> None:
    """Formal metrics must use last base per terminal identity and immutable run time."""

    database = authority_database(created_at=10.0)
    _active_slot(database, stream_id=0, learner_id="learner-0")
    _active_slot(database, stream_id=1, learner_id="learner-1")
    connection = sqlite3.connect(database)
    try:
        connection.executemany(
            "INSERT INTO learner_contributions VALUES (?, ?, ?, 1, 10, ?, 11.0, 12.0)",
            [
                (0, "learner-0", "updates/g0/learner-0/a", 9.0),
                (1, "learner-0", "updates/g1/learner-0/b", 3.0),
                (0, "learner-1", "updates/g0/learner-1/c", 1.0),
            ],
        )
        connection.commit()
    finally:
        connection.close()
    clock = Clock()
    syncer, fence = _leader(database, clock)
    syncer.commit_normal_global(
        fence,
        base_global_version=0,
        weight_relative_path="globals/e1/syncer-0/g1/attempt.safetensors",
        max_clock_skew_seconds=1.0,
        observed_at=21.0,
    )
    preclosing = syncer.begin_preclosing(
        fence,
        target_global_version=1,
        close_reason="target reached",
        close_requested_at=22.0,
        registration_deadline=23.0,
        max_clock_skew_seconds=1.0,
    )
    clock.now = 25.0
    syncer.begin_draining(
        fence,
        terminal_generation=preclosing.terminal_generation,
        target_global_version=1,
        observed_at=25.0,
        drain_deadline=50.0,
        max_clock_skew_seconds=1.0,
    )
    learner = LearnerAuthority(database)
    learner.acknowledge_terminal(
        stream_id=0,
        learner_id="learner-0",
        terminal_generation=1,
        target_global_version=1,
        terminal_ack_cursor=0,
        completed_local_optimizer_steps=0,
    )
    syncer.resolve_hard_crash(
        fence,
        stream_id=1,
        learner_id="learner-1",
        terminal_generation=1,
        scheduler_terminal_confirmed=True,
        observed_at=26.0,
        max_clock_skew_seconds=1.0,
    )
    clock.now = 30.0
    metrics = syncer.finalize(
        fence,
        terminal_generation=1,
        target_global_version=1,
        max_clock_skew_seconds=1.0,
    )

    assert metrics.finalized_at == 30.0
    assert metrics.training_time_seconds == 20.0
    assert metrics.final_mean_loss == 2.0
    assert metrics.final_report_count == 2
    assert syncer.read_run_state().leader_owner_id is None
    learner.close()
    syncer.close()


def test_finalization_without_any_terminal_report_rolls_back(
    authority_database: Callable[..., Path],
) -> None:
    """N=0 must leave draining and every formal result field unchanged."""

    database = authority_database(slots=1)
    _active_slot(database, stream_id=0, learner_id="learner-0")
    clock = Clock()
    syncer, fence = _leader(database, clock)
    syncer.commit_normal_global(
        fence,
        base_global_version=0,
        weight_relative_path="globals/e1/syncer-0/g1/attempt.safetensors",
        max_clock_skew_seconds=1.0,
        observed_at=21.0,
    )
    preclosing = syncer.begin_preclosing(
        fence,
        target_global_version=1,
        close_reason="target reached",
        close_requested_at=22.0,
        registration_deadline=23.0,
        max_clock_skew_seconds=1.0,
    )
    clock.now = 25.0
    syncer.begin_draining(
        fence,
        terminal_generation=preclosing.terminal_generation,
        target_global_version=1,
        observed_at=25.0,
        drain_deadline=50.0,
        max_clock_skew_seconds=1.0,
    )
    learner = LearnerAuthority(database)
    learner.acknowledge_terminal(
        stream_id=0,
        learner_id="learner-0",
        terminal_generation=1,
        target_global_version=1,
        terminal_ack_cursor=0,
        completed_local_optimizer_steps=0,
    )
    clock.now = 30.0

    with pytest.raises(AuthorityFinalizationError, match="no terminal"):
        syncer.finalize(
            fence,
            terminal_generation=1,
            target_global_version=1,
            max_clock_skew_seconds=1.0,
        )

    state = syncer.read_run_state()
    assert state.phase == "draining"
    assert state.finalized_at is None
    assert state.final_mean_loss is None
    learner.close()
    syncer.close()


def test_open_error_preserves_zero_generation_and_empty_closing_times(
    authority_database: Callable[..., Path],
) -> None:
    """Invalid final metrics roll back, and open-to-error must not create closing state."""

    database = authority_database()
    clock = Clock()
    syncer, fence = _leader(database, clock)
    before = syncer.read_run_state()
    with pytest.raises(AuthorityFenceError):
        syncer.transition_to_error(
            LeaderFence("stale-syncer", fence.epoch),
            reason="stale reason",
            observed_at=21.0,
            max_clock_skew_seconds=1.0,
        )
    lost_response = False

    def inject(point: str) -> None:
        """Lose the first committed error response to force authoritative reread."""

        nonlocal lost_response
        if point == "after_autocommit" and not lost_response:
            lost_response = True
            raise sqlite3.OperationalError("simulated response loss")

    syncer.fault_injector = inject
    errored = syncer.transition_to_error(
        fence,
        reason="stable missing artifact",
        observed_at=21.0,
        max_clock_skew_seconds=1.0,
    )

    assert errored.phase == "error"
    assert errored.terminal_generation == 0
    assert errored.close_requested_at is None
    assert errored.registration_deadline is None
    assert errored.drain_deadline is None
    assert errored.created_at == before.created_at
    assert errored.finalized_at is None
    assert errored.leader_owner_id is None
    with SyncerAuthority(database) as concurrent_syncer:
        concurrent = concurrent_syncer.transition_to_error(
            fence,
            reason="concurrent reason must not overwrite",
            observed_at=21.0,
            max_clock_skew_seconds=1.0,
        )
    assert lost_response
    assert concurrent.close_reason == "stable missing artifact"
    syncer.close()


@pytest.mark.parametrize("source_phase", ["preclosing", "draining"])
def test_error_from_closing_preserves_generation_times_slots_and_global(
    authority_database: Callable[..., Path], source_phase: str
) -> None:
    """AUTH-017 must overwrite only the reason, phase, and leader lease."""

    database = authority_database(slots=1)
    _active_slot(database, stream_id=0, learner_id="learner-0")
    clock = Clock()
    syncer, fence = _leader(database, clock)
    syncer.commit_normal_global(
        fence,
        base_global_version=0,
        weight_relative_path="globals/e1/syncer-0/g1/attempt.safetensors",
        max_clock_skew_seconds=1.0,
        observed_at=21.0,
    )
    preclosing = syncer.begin_preclosing(
        fence,
        target_global_version=1,
        close_reason="normal close",
        close_requested_at=22.0,
        registration_deadline=23.0,
        max_clock_skew_seconds=1.0,
    )
    clock.now = 25.0
    if source_phase == "draining":
        syncer.begin_draining(
            fence,
            terminal_generation=preclosing.terminal_generation,
            target_global_version=1,
            observed_at=25.0,
            drain_deadline=50.0,
            max_clock_skew_seconds=1.0,
        )
    before_state = syncer.read_run_state()
    before_slot = syncer.read_slot(0)
    before_global = syncer.read_global_model()
    errored = syncer.transition_to_error(
        fence,
        reason="terminal artifact invalid",
        observed_at=26.0,
        max_clock_skew_seconds=1.0,
    )

    assert errored.close_reason == "terminal artifact invalid"
    assert errored.terminal_generation == before_state.terminal_generation
    assert errored.close_requested_at == before_state.close_requested_at
    assert errored.registration_deadline == before_state.registration_deadline
    assert errored.drain_deadline == before_state.drain_deadline
    assert errored.created_at == before_state.created_at
    assert errored.leader_epoch == before_state.leader_epoch
    assert errored.capacity_low_streak == before_state.capacity_low_streak
    assert errored.next_capacity_observation_at == before_state.next_capacity_observation_at
    assert errored.next_dynamic_launch_at == before_state.next_dynamic_launch_at
    assert errored.dynamic_launches_started == before_state.dynamic_launches_started
    assert syncer.read_slot(0) == before_slot
    assert syncer.read_global_model() == before_global
    syncer.close()
