"""Verify Learner-owned slot, contribution, and progress transactions."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest

from fs_diloco.storage.authority import (
    AuthorityConflictError,
    AuthorityFenceError,
    LearnerAuthority,
)


def _pending_bootstrap(
    database: Path,
    *,
    stream_id: int = 0,
    request_id: str = "request-0",
    job_id: str = "job-0",
) -> None:
    """Arrange one submitted bootstrap request for direct registration tests."""

    connection = sqlite3.connect(database)
    try:
        connection.execute(
            """
            UPDATE learner_slots
            SET pending_launch_request_id=?, pending_launch_source='bootstrap',
                pending_launch_state='submitted', pending_launch_revision=2,
                pending_pbs_job_id=?, pending_launch_deadline=1000.0
            WHERE stream_id=?
            """,
            (request_id, job_id, stream_id),
        )
        connection.commit()
    finally:
        connection.close()


def _registered(database: Path) -> LearnerAuthority:
    """Return a role with one current active owner installed through production SQL."""

    _pending_bootstrap(database)
    learner = LearnerAuthority(database, wall_clock=lambda: 20.0)
    learner.register(
        stream_id=0,
        request_id="request-0",
        learner_id="learner-0",
        placement_id="placement-0",
        pbs_job_id="job-0",
        expected_source="bootstrap",
    )
    return learner


def test_registration_consumes_pending_and_preserves_stable_progress(
    authority_database: Callable[..., Path],
) -> None:
    """A fresh owner must consume exactly one launch without resetting stream progress."""

    database = authority_database()
    connection = sqlite3.connect(database)
    connection.execute(
        "UPDATE learner_slots SET resume_cursor=11, completed_local_optimizer_steps=7 "
        "WHERE stream_id=0"
    )
    connection.commit()
    connection.close()
    _pending_bootstrap(database)

    with LearnerAuthority(database, wall_clock=lambda: 20.0) as learner:
        slot = learner.register(
            stream_id=0,
            request_id="request-0",
            learner_id="learner-0",
            placement_id="placement-0",
            pbs_job_id="job-0",
            expected_source="bootstrap",
        )

    assert slot.owner_state == "active"
    assert slot.pending_launch_request_id is None
    assert slot.resume_cursor == 11
    assert slot.completed_local_optimizer_steps == 7
    assert slot.admitted_at == slot.last_progress_at == 20.0


def test_registration_rejects_a_placement_already_owned_by_another_stream(
    authority_database: Callable[..., Path],
) -> None:
    """One scheduler placement must never install concurrent owners on two streams."""

    database = authority_database()
    _pending_bootstrap(database, stream_id=0)
    _pending_bootstrap(
        database,
        stream_id=1,
        request_id="request-1",
        job_id="job-1",
    )
    with LearnerAuthority(database, wall_clock=lambda: 20.0) as learner:
        learner.register(
            stream_id=0,
            request_id="request-0",
            learner_id="learner-0",
            placement_id="shared-placement",
            pbs_job_id="job-0",
            expected_source="bootstrap",
        )

        with pytest.raises(AuthorityConflictError, match="constraint rejected"):
            learner.register(
                stream_id=1,
                request_id="request-1",
                learner_id="learner-1",
                placement_id="shared-placement",
                pbs_job_id="job-1",
                expected_source="bootstrap",
            )

        second = learner.read_slot(1)
        assert second.owner_state == "vacant"
        assert second.current_learner_id is None
        assert second.pending_launch_request_id == "request-1"


@pytest.mark.parametrize(
    ("state", "stored_job_id", "expected_source", "process_job_id"),
    [
        ("submitting", "job-0", "bootstrap", "job-0"),
        ("uncertain", None, "bootstrap", "job-0"),
        ("submitted", "job-0", "pbs_scheduler", "job-0"),
        ("submitted", "job-other", "bootstrap", "job-0"),
    ],
)
def test_bootstrap_registration_requires_exact_source_state_and_job_fences(
    state: str,
    stored_job_id: str | None,
    expected_source: str,
    process_job_id: str,
    authority_database: Callable[..., Path],
) -> None:
    """A bootstrap process cannot consume a request before its exact job is durable."""

    database = authority_database()
    connection = sqlite3.connect(database)
    try:
        connection.execute(
            """
            UPDATE learner_slots
            SET pending_launch_request_id='request-0', pending_launch_source='bootstrap',
                pending_launch_state=?, pending_launch_revision=1,
                pending_pbs_job_id=?, pending_launch_deadline=1000.0
            WHERE stream_id=0
            """,
            (state, stored_job_id),
        )
        connection.commit()
    finally:
        connection.close()

    with LearnerAuthority(database, wall_clock=lambda: 20.0) as learner:
        with pytest.raises(AuthorityConflictError):
            learner.register(
                stream_id=0,
                request_id="request-0",
                learner_id="learner-0",
                placement_id="placement-0",
                pbs_job_id=process_job_id,
                expected_source=expected_source,
            )
        assert learner.read_slot(0).pending_launch_request_id == "request-0"


def test_declaration_and_publication_commit_progress_and_metrics_atomically(
    authority_database: Callable[..., Path],
) -> None:
    """The two Learner durable boundaries must never split progress from metadata."""

    database = authority_database()
    with _registered(database) as learner:
        declaration = learner.declare_inner_cycle(
            stream_id=0,
            learner_id="learner-0",
            base_global_version=0,
            resume_cursor=16,
            completed_local_optimizer_steps=4,
            declared_at=21.0,
        )
        publication = learner.publish_local_update(
            stream_id=0,
            learner_id="learner-0",
            base_global_version=0,
            payload_relative_path="updates/g0/learner-0--550e8400-e29b-41d4-a716-446655440000.safetensors",
            steps_since_base_at_snapshot=4,
            token_from_base_at_snapshot=128,
            resume_cursor=32,
            completed_local_optimizer_steps=8,
            published_at=22.0,
        )
        slot = learner.read_slot(0)

    assert declaration.inner_cycle_declared_at == 21.0
    assert publication.inner_cycle_declared_at == 21.0
    assert publication.local_update_published_at == 22.0
    assert slot.resume_cursor == 32
    assert slot.completed_local_optimizer_steps == 8


def test_learner_observation_returns_global_owner_quorum_and_own_row_once(
    authority_database: Callable[..., Path],
) -> None:
    """State 2 must receive every decision input without retaining a read cursor."""

    database = authority_database()
    with _registered(database) as learner:
        learner.declare_inner_cycle(
            stream_id=0,
            learner_id="learner-0",
            base_global_version=0,
            resume_cursor=4,
            completed_local_optimizer_steps=2,
            declared_at=21.0,
        )
        connection = sqlite3.connect(database)
        try:
            connection.execute(
                "INSERT INTO learner_contributions "
                "(base_global_version, learner_id, inner_cycle_declared_at) "
                "VALUES (0, 'learner-1', 21.5)"
            )
            connection.commit()
        finally:
            connection.close()

        observation = learner.observe(
            stream_id=0,
            learner_id="learner-0",
            base_global_version=0,
        )

    assert observation.global_model.version == 0
    assert observation.run_state.phase == "open"
    assert observation.slot.current_learner_id == "learner-0"
    assert observation.declaration_count == 2
    assert observation.contribution is not None
    assert observation.contribution.payload_relative_path is None


def test_liveness_advances_independently_without_persisting_speculative_progress(
    authority_database: Callable[..., Path],
) -> None:
    """Low-frequency owner evidence must not move cursor or scheduler coordinates."""

    database = authority_database()
    with _registered(database) as learner:
        connection = sqlite3.connect(database)
        try:
            connection.execute(
                "UPDATE global_model SET version=1, "
                "weight_relative_path='globals/e1/owner/g1/attempt.safetensors' "
                "WHERE singleton=1"
            )
            connection.commit()
        finally:
            connection.close()

        slot = learner.record_liveness(
            stream_id=0,
            learner_id="learner-0",
            observed_at=25.0,
        )

    assert slot.last_progress_at == 25.0
    assert slot.resume_cursor == 0
    assert slot.completed_local_optimizer_steps == 0


@pytest.mark.parametrize("fault_point", ["after_contribution_write", "after_progress_write"])
def test_declaration_fault_rolls_back_both_business_rows(
    authority_database: Callable[..., Path], fault_point: str
) -> None:
    """A fault at either declaration boundary must expose the pre-transaction state."""

    database = authority_database()
    learner = _registered(database)

    def inject(point: str) -> None:
        """Raise once at the selected in-transaction fault boundary."""

        if point == fault_point:
            raise RuntimeError("injected declaration failure")

    learner.fault_injector = inject
    with pytest.raises(RuntimeError, match="injected"):
        learner.declare_inner_cycle(
            stream_id=0,
            learner_id="learner-0",
            base_global_version=0,
            resume_cursor=10,
            completed_local_optimizer_steps=2,
            declared_at=21.0,
        )

    assert learner.read_contribution(0, "learner-0") is None
    assert learner.read_slot(0).resume_cursor == 0
    learner.close()


@pytest.mark.parametrize("fault_point", ["after_contribution_write", "after_progress_write"])
def test_publication_fault_preserves_declaration_and_prior_progress(
    authority_database: Callable[..., Path], fault_point: str
) -> None:
    """Publication metadata, loss, time, and progress must commit all-or-none."""

    database = authority_database()
    learner = _registered(database)
    learner.declare_inner_cycle(
        stream_id=0,
        learner_id="learner-0",
        base_global_version=0,
        resume_cursor=10,
        completed_local_optimizer_steps=2,
        declared_at=21.0,
    )

    def inject(point: str) -> None:
        """Raise once at the selected publication transaction boundary."""

        if point == fault_point:
            raise RuntimeError("injected publication failure")

    learner.fault_injector = inject
    with pytest.raises(RuntimeError, match="injected"):
        learner.publish_local_update(
            stream_id=0,
            learner_id="learner-0",
            base_global_version=0,
            payload_relative_path="updates/g0/learner-0--550e8400-e29b-41d4-a716-446655440000.safetensors",
            steps_since_base_at_snapshot=3,
            token_from_base_at_snapshot=48,
            resume_cursor=20,
            completed_local_optimizer_steps=5,
            published_at=22.0,
        )

    contribution = learner.read_contribution(0, "learner-0")
    assert contribution is not None
    assert contribution.payload_relative_path is None
    assert learner.read_slot(0).resume_cursor == 10
    learner.close()


def test_old_owner_cannot_write_after_replacement_fence(
    authority_database: Callable[..., Path],
) -> None:
    """Every Learner business write must fail immediately after its slot is fenced."""

    database = authority_database()
    learner = _registered(database)
    connection = sqlite3.connect(database)
    connection.execute("UPDATE learner_slots SET owner_state='fenced' WHERE stream_id=0")
    connection.commit()
    connection.close()

    with pytest.raises(AuthorityFenceError):
        learner.record_liveness(
            stream_id=0,
            learner_id="learner-0",
            observed_at=21.0,
        )
    with pytest.raises(AuthorityFenceError):
        learner.declare_inner_cycle(
            stream_id=0,
            learner_id="learner-0",
            base_global_version=0,
            resume_cursor=1,
            completed_local_optimizer_steps=1,
            declared_at=21.0,
        )
    learner.close()


def test_published_contribution_survives_later_slot_replacement(
    authority_database: Callable[..., Path],
) -> None:
    """Slot fencing must not invalidate an already committed merge input."""

    database = authority_database()
    learner = _registered(database)
    learner.declare_inner_cycle(
        stream_id=0,
        learner_id="learner-0",
        base_global_version=0,
        resume_cursor=4,
        completed_local_optimizer_steps=1,
        declared_at=21.0,
    )
    learner.publish_local_update(
        stream_id=0,
        learner_id="learner-0",
        base_global_version=0,
        payload_relative_path="updates/g0/learner-0--550e8400-e29b-41d4-a716-446655440000.safetensors",
        steps_since_base_at_snapshot=1,
        token_from_base_at_snapshot=16,
        resume_cursor=8,
        completed_local_optimizer_steps=2,
        published_at=22.0,
    )
    connection = sqlite3.connect(database)
    connection.execute("UPDATE learner_slots SET owner_state='fenced' WHERE stream_id=0")
    connection.commit()
    connection.close()

    assert learner.read_contribution(0, "learner-0").payload_relative_path is not None
    learner.close()
