"""Verify SQLite connection, retry, transaction, and unknown-result behavior."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest

from fs_diloco.storage.authority import (
    AnalysisAuthority,
    AuthorityBusyError,
    CapacityAuthority,
    LearnerAuthority,
    AuthorityStorageError,
    open_authority_connection,
)


class OneShotFault:
    """Raise one SQLite response-loss error at a selected boundary."""

    def __init__(self, point: str) -> None:
        """Record the one boundary that should lose its response."""

        self.point = point  # Boundary selected by the current test.
        self.fired = False  # Ensure recovery sees only one lost response.

    def __call__(self, point: str) -> None:
        """Raise once after the target persistence boundary."""

        if point == self.point and not self.fired:
            self.fired = True
            raise sqlite3.OperationalError("simulated connection loss")


def _active_owner(database: Path) -> None:
    """Arrange one active Learner for transactional response-loss tests."""

    connection = sqlite3.connect(database)
    try:
        connection.execute(
            """
            UPDATE learner_slots
            SET owner_state='active', current_learner_id='learner-0',
                placement_id='placement-0', pbs_job_id='job-0',
                admitted_at=10.0, last_progress_at=10.0
            WHERE stream_id=0
            """
        )
        connection.commit()
    finally:
        connection.close()


def test_role_connections_are_independent_and_use_delete_full_busy_policy(
    authority_database: Callable[..., Path],
) -> None:
    """Each role must own a distinct connection with the required SQLite policy."""

    database = authority_database()
    first = open_authority_connection(database, busy_timeout_ms=1234)
    second = open_authority_connection(database, busy_timeout_ms=5678)
    try:
        assert first is not second
        assert first.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
        assert first.execute("PRAGMA synchronous").fetchone()[0] == 2
        assert first.execute("PRAGMA busy_timeout").fetchone()[0] == 1234
        assert second.execute("PRAGMA busy_timeout").fetchone()[0] == 5678
    finally:
        first.close()
        second.close()


def test_analysis_reader_materializes_four_tables_and_rejects_writes(
    authority_database: Callable[..., Path],
) -> None:
    """Production analysis must use a read-only query-only connection."""

    database = authority_database()
    with AnalysisAuthority(database) as analysis:
        snapshot = analysis.snapshot()
        assert snapshot.global_model.version == 0
        assert snapshot.run_state.phase == "open"
        assert len(snapshot.slots) == 2

    connection = open_authority_connection(database, busy_timeout_ms=100, query_only=True)
    try:
        with pytest.raises(sqlite3.OperationalError):
            connection.execute("UPDATE run_state SET capacity_low_streak=1 WHERE singleton=1")
    finally:
        connection.close()


def test_autocommit_response_loss_recovers_without_double_application(
    authority_database: Callable[..., Path],
) -> None:
    """An unknown single-statement result must reread its target before retrying."""

    database = authority_database()
    fault = OneShotFault("after_autocommit")
    with CapacityAuthority(database, fault_injector=fault) as capacity:
        state = capacity.record_capacity_observation(
            observed_low=True, observed_at=20.0, next_observation_at=30.0
        )

    assert fault.fired
    assert state.capacity_low_streak == 1


def test_registration_response_loss_recovers_the_same_fresh_owner(
    authority_database: Callable[..., Path],
) -> None:
    """A lost registration response must reread the installed identity, not register twice."""

    database = authority_database()
    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "UPDATE learner_slots SET pending_launch_request_id='request-0', "
            "pending_launch_source='pbs_scheduler', pending_launch_state='started', "
            "pending_launch_revision=3, pending_pbs_job_id='job-0', "
            "pending_launch_deadline=100.0 WHERE stream_id=0"
        )
        connection.commit()
    finally:
        connection.close()
    fault = OneShotFault("after_autocommit")

    with LearnerAuthority(database, fault_injector=fault, wall_clock=lambda: 20.0) as learner:
        slot = learner.register(
            stream_id=0,
            request_id="request-0",
            learner_id="learner-fresh",
            placement_id="placement-0",
            pbs_job_id="job-0",
            expected_source="pbs_scheduler",
        )

    assert fault.fired
    assert slot.current_learner_id == "learner-fresh"
    assert slot.pending_launch_request_id is None


def test_commit_response_loss_recovers_without_replaying_transaction_body(
    authority_database: Callable[..., Path],
) -> None:
    """An unknown COMMIT result must accept committed declaration and progress once."""

    database = authority_database()
    _active_owner(database)
    fault = OneShotFault("after_commit")
    with LearnerAuthority(database, fault_injector=fault) as learner:
        contribution = learner.declare_inner_cycle(
            stream_id=0,
            learner_id="learner-0",
            base_global_version=0,
            resume_cursor=8,
            completed_local_optimizer_steps=2,
            declared_at=20.0,
        )
        slot = learner.read_slot(0)

    assert fault.fired
    assert contribution.inner_cycle_declared_at == 20.0
    assert slot.resume_cursor == 8


def test_repeated_declaration_returns_the_database_first_timestamp(
    authority_database: Callable[..., Path],
) -> None:
    """A later retry must recover the first durable declaration time unchanged."""

    database = authority_database()
    _active_owner(database)
    with LearnerAuthority(database) as learner:
        first = learner.declare_inner_cycle(
            stream_id=0,
            learner_id="learner-0",
            base_global_version=0,
            resume_cursor=8,
            completed_local_optimizer_steps=2,
            declared_at=20.0,
        )
        recovered = learner.declare_inner_cycle(
            stream_id=0,
            learner_id="learner-0",
            base_global_version=0,
            resume_cursor=7,
            completed_local_optimizer_steps=1,
            declared_at=30.0,
        )

    assert first.inner_cycle_declared_at == 20.0
    assert recovered.inner_cycle_declared_at == 20.0


def test_connection_loss_before_commit_rolls_back_and_retries_transaction(
    authority_database: Callable[..., Path],
) -> None:
    """A lost handle before COMMIT must replay only after rollback and authoritative reread."""

    database = authority_database()
    _active_owner(database)
    fault = OneShotFault("after_contribution_write")
    with LearnerAuthority(database, fault_injector=fault) as learner:
        contribution = learner.declare_inner_cycle(
            stream_id=0,
            learner_id="learner-0",
            base_global_version=0,
            resume_cursor=8,
            completed_local_optimizer_steps=2,
            declared_at=20.0,
        )

    assert fault.fired
    assert contribution.inner_cycle_declared_at == 20.0


def test_busy_commit_retries_only_commit_and_not_transaction_body(
    authority_database: Callable[..., Path],
) -> None:
    """COMMIT contention must retain the transaction and never repeat its statements."""

    database = authority_database()
    _active_owner(database)
    body_writes = 0
    commit_busy = False

    def inject(point: str) -> None:
        """Count business writes and make the first COMMIT attempt busy."""

        nonlocal body_writes, commit_busy
        if point == "after_contribution_write":
            body_writes += 1
        if point == "commit_attempt" and not commit_busy:
            commit_busy = True
            raise sqlite3.OperationalError("database is busy")

    with LearnerAuthority(database, fault_injector=inject) as learner:
        learner.declare_inner_cycle(
            stream_id=0,
            learner_id="learner-0",
            base_global_version=0,
            resume_cursor=8,
            completed_local_optimizer_steps=2,
            declared_at=20.0,
        )

    assert commit_busy
    assert body_writes == 1


def test_begin_immediate_busy_is_bounded_and_never_runs_transaction_body(
    authority_database: Callable[..., Path],
) -> None:
    """A competing writer at BEGIN must lead to bounded contention, not partial work."""

    database = authority_database()
    _active_owner(database)
    blocker = sqlite3.connect(database, isolation_level=None)
    blocker.execute("BEGIN IMMEDIATE")
    learner = LearnerAuthority(database, busy_timeout_ms=1, retry_limit=2)
    try:
        with pytest.raises(AuthorityBusyError):
            learner.declare_inner_cycle(
                stream_id=0,
                learner_id="learner-0",
                base_global_version=0,
                resume_cursor=8,
                completed_local_optimizer_steps=2,
                declared_at=20.0,
            )
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()

    assert learner.read_contribution(0, "learner-0") is None
    learner.close()


def test_autocommit_busy_rereads_then_stops_after_bounded_retries(
    authority_database: Callable[..., Path],
) -> None:
    """Single-statement contention must reread state and remain finitely bounded."""

    database = authority_database()
    blocker = sqlite3.connect(database, isolation_level=None)
    blocker.execute("BEGIN IMMEDIATE")
    capacity = CapacityAuthority(database, busy_timeout_ms=1, retry_limit=2)
    try:
        with pytest.raises(AuthorityBusyError):
            capacity.record_capacity_observation(
                observed_low=True, observed_at=20.0, next_observation_at=30.0
            )
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()

    assert capacity.read_run_state().capacity_low_streak == 0
    capacity.close()


def test_corrupt_database_is_a_controlled_non_retryable_open_failure(tmp_path: Path) -> None:
    """A non-database authority must fail as storage corruption, not normal contention."""

    database = tmp_path / "corrupt.sqlite3"
    database.write_bytes(b"not a sqlite database")

    with pytest.raises(AuthorityStorageError, match="connection setup failed"):
        AnalysisAuthority(database, busy_timeout_ms=1)
