"""Verify four-table closing orchestration and scheduler evidence boundaries."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest

from fs_diloco.core.config import Config
from fs_diloco.runtime.pbs_scheduler import PBSJobObservation
from fs_diloco.runtime.services.terminal import TerminalService
from fs_diloco.storage.authority import (
    AuthorityFenceError,
    FinalizedMetrics,
    LeaderFence,
    LaunchAuthority,
    LearnerAuthority,
    SyncerAuthority,
)
from fs_diloco.storage.paths import RunPaths
from fs_diloco.storage.run_initializer import RuntimeRun


class Clock:
    """Provide mutable deterministic Unix time to closing tests."""

    def __init__(self, now: float = 20.0) -> None:
        """Start at one finite wall-clock value."""

        self.now = now  # Current time returned to service and Authority.

    def __call__(self) -> float:
        """Return the current time."""

        return self.now


class Monitor:
    """Retain non-authoritative events for ordering and boundary assertions."""

    def __init__(self) -> None:
        """Start with an empty event list."""

        self.events: list[tuple[str, dict[str, object]]] = []  # Ordered diagnostics.

    def event(self, name: str, **fields: object) -> None:
        """Append one diagnostic event."""

        self.events.append((name, fields))


class Scheduler:
    """Return configurable live and historical PBS classifications."""

    def __init__(
        self,
        classification: str = "running",
        *,
        before_query: Callable[[], None] | None = None,
    ) -> None:
        """Use one classification for both views until a test changes it."""

        self.classification = classification  # Current fake scheduler result.
        self.queries: list[tuple[str, bool]] = []  # Exact queried job/view pairs.
        self.before_query = before_query  # Optional deterministic scheduler delay hook.

    def query(self, job_id: str, *, historical: bool = False) -> PBSJobObservation:
        """Return one deterministic observation and record the requested view."""

        if self.before_query is not None:
            self.before_query()
        self.queries.append((job_id, historical))
        return PBSJobObservation(job_id, self.classification, {}, 0, "")


class PendingService:
    """Record existing-launch reconciliation without changing Authority."""

    def __init__(self, *, on_tick: Callable[[], None] | None = None) -> None:
        """Start before any reconciliation pass."""

        self.calls = 0  # Number of terminal-owned pending passes.
        self.on_tick = on_tick  # Optional deterministic reconciliation delay hook.

    def tick(self) -> tuple[str, ...]:
        """Record one pass and return its diagnostic action."""

        self.calls += 1
        if self.on_tick is not None:
            self.on_tick()
        return ("reconciled",)


def _runtime(tmp_path: Path, *, slots: int = 2, created_at: float = 10.0) -> RuntimeRun:
    """Create one minimal current-schema runtime rooted at the test directory."""

    paths = RunPaths(tmp_path)
    paths.control.mkdir(parents=True)
    schema = Path(__file__).resolve().parents[2] / "fs_diloco/storage/schema.sql"
    connection = sqlite3.connect(paths.sqlite_db)
    try:
        connection.executescript(schema.read_text(encoding="utf-8"))
        connection.execute(
            "INSERT INTO global_model VALUES (1, 0, 'globals/genesis/g0/model.safetensors')"
        )
        connection.execute(
            "INSERT INTO run_state(singleton, run_id, phase, created_at) "
            "VALUES (1, 'run-terminal', 'open', ?)",
            (created_at,),
        )
        connection.executemany(
            "INSERT INTO learner_slots(stream_id, owner_state) VALUES (?, 'vacant')",
            [(stream_id,) for stream_id in range(slots)],
        )
        connection.commit()
    finally:
        connection.close()
    config = Config()
    config.sync.stop_after_outer_steps = 1
    config.sync.scan_interval_seconds = 0.1
    config.terminal.registration_visibility_grace_seconds = 4.0
    config.terminal.drain_ack_timeout_seconds = 5.0
    config.leader.max_clock_skew_seconds = 1.0
    return RuntimeRun(config=config, run_record={"run_id": "run-terminal"}, paths=paths)


def _activate(runtime: RuntimeRun, *, stream_id: int, learner_id: str) -> None:
    """Install one current owner with a scheduler identity."""

    connection = sqlite3.connect(runtime.paths.sqlite_db)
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


def _leader(runtime: RuntimeRun, clock: Clock) -> tuple[SyncerAuthority, LeaderFence]:
    """Acquire one safely leased leader and return its Authority and fence."""

    authority = SyncerAuthority(runtime.paths.sqlite_db, wall_clock=clock)
    lease = authority.acquire_leadership(
        owner_id="syncer-0",
        lease_duration_seconds=100.0,
        max_clock_skew_seconds=1.0,
        observed_at=clock.now,
    )
    return authority, lease.fence


def _commit_horizon(
    authority: SyncerAuthority,
    fence: LeaderFence,
    clock: Clock,
) -> None:
    """Commit the sole normal ``0 -> K`` transition for terminal tests."""

    authority.commit_normal_global(
        fence,
        base_global_version=0,
        weight_relative_path="globals/e1/syncer-0/g1/attempt.safetensors",
        max_clock_skew_seconds=1.0,
        observed_at=clock.now,
    )


def _service(
    runtime: RuntimeRun,
    authority: SyncerAuthority,
    fence: LeaderFence,
    clock: Clock,
    *,
    scheduler: Scheduler | None = None,
    pending: PendingService | None = None,
) -> TerminalService:
    """Construct one service around deterministic clocks and fakes."""

    return TerminalService(
        runtime_run=runtime,
        authority=authority,
        fence=fence,
        scheduler=scheduler or Scheduler(),
        monitor=Monitor(),
        pending_launch_service=pending or PendingService(),
        wall_clock=clock,
        sleep=lambda _seconds: None,
    )


def test_close_requires_horizon_and_repeated_target_keeps_one_generation(
    tmp_path: Path,
) -> None:
    """A close below K must fail, while repeated K observation reuses generation one."""

    runtime = _runtime(tmp_path)
    clock = Clock()
    authority, fence = _leader(runtime, clock)
    service = _service(runtime, authority, fence, clock)

    with pytest.raises(AuthorityFenceError, match="horizon"):
        service.tick()
    assert authority.read_run_state().terminal_generation == 0

    _commit_horizon(authority, fence, clock)
    assert service.tick() == "preclosing"
    assert service.tick() == "registration_open"
    state = authority.read_run_state()
    assert state.phase == "preclosing"
    assert state.terminal_generation == 1
    authority.close()


def test_registration_guard_freezes_no_participant_and_pending_blocks_draining(
    tmp_path: Path,
) -> None:
    """Clock-skew guard and unfinished launch state must permit reads but no freeze."""

    runtime = _runtime(tmp_path, slots=2)
    _activate(runtime, stream_id=0, learner_id="learner-0")
    clock = Clock()
    authority, fence = _leader(runtime, clock)
    _commit_horizon(authority, fence, clock)
    pending = PendingService()
    service = _service(runtime, authority, fence, clock, pending=pending)
    assert service.tick() == "preclosing"

    connection = sqlite3.connect(runtime.paths.sqlite_db)
    try:
        connection.execute(
            """
            UPDATE learner_slots
            SET pending_launch_request_id='request-1', pending_launch_source='pbs_scheduler',
                pending_launch_state='manual_review', pending_launch_revision=0,
                pending_launch_deadline=30.0
            WHERE stream_id=1
            """
        )
        connection.commit()
    finally:
        connection.close()

    clock.now = 23.5
    assert service.tick() == "registration_guard"
    assert pending.calls == 0
    assert authority.read_slot(0).owner_state == "active"

    clock.now = 25.0
    assert service.tick() == "pending_launches"
    assert pending.calls == 1
    with LaunchAuthority(runtime.paths.sqlite_db) as launches:
        launches.clear_pending_launch(
            stream_id=1,
            expected_source="pbs_scheduler",
            request_id="request-1",
            revision=0,
            expected_states=("manual_review",),
        )
    assert service.tick() == "draining"
    assert authority.read_slot(0).owner_state == "draining"
    assert authority.read_slot(1).owner_state == "vacant"
    authority.close()


def test_pending_owner_registered_before_deadline_joins_the_frozen_set(
    tmp_path: Path,
) -> None:
    """A visible pending process may register before the guard and must then drain."""

    runtime = _runtime(tmp_path, slots=1)
    clock = Clock()
    authority, fence = _leader(runtime, clock)
    _commit_horizon(authority, fence, clock)
    service = _service(runtime, authority, fence, clock)
    assert service.tick() == "preclosing"

    connection = sqlite3.connect(runtime.paths.sqlite_db)
    try:
        connection.execute(
            """
            UPDATE learner_slots
            SET pending_launch_request_id='request-0', pending_launch_source='bootstrap',
                pending_launch_state='started', pending_launch_revision=1,
                pending_pbs_job_id='job-0', pending_launch_deadline=30.0
            WHERE stream_id=0
            """
        )
        connection.commit()
    finally:
        connection.close()
    learner = LearnerAuthority(runtime.paths.sqlite_db)
    registered = learner.register(
        stream_id=0,
        request_id="request-0",
        learner_id="learner-0",
        placement_id="placement-0",
        pbs_job_id="job-0",
        expected_source="bootstrap",
        admitted_at=22.0,
        max_clock_skew_seconds=1.0,
    )
    assert registered.owner_state == "active"

    clock.now = 25.0
    assert service.tick() == "draining"
    participant = authority.read_slot(0)
    assert participant.current_learner_id == "learner-0"
    assert participant.owner_state == "draining"
    assert participant.terminal_generation == 1
    learner.close()
    authority.close()


def test_preclosing_resamples_after_pending_reconciliation(tmp_path: Path) -> None:
    """The drain deadline must derive from time after a blocking pending pass."""

    runtime = _runtime(tmp_path, slots=0)
    clock = Clock()
    authority, fence = _leader(runtime, clock)
    _commit_horizon(authority, fence, clock)
    pending = PendingService(on_tick=lambda: setattr(clock, "now", 31.0))
    service = _service(runtime, authority, fence, clock, pending=pending)
    assert service.tick() == "preclosing"

    clock.now = 25.0
    assert service.tick() == "draining"
    state = authority.read_run_state()
    assert state.drain_deadline == 36.0
    authority.close()


def test_scheduler_delay_cannot_cross_terminal_leader_fence(tmp_path: Path) -> None:
    """Authority must reject hard-crash mutation when query time exhausts the lease."""

    runtime = _runtime(tmp_path, slots=1)
    _activate(runtime, stream_id=0, learner_id="learner-0")
    clock = Clock()
    authority, fence = _leader(runtime, clock)
    _commit_horizon(authority, fence, clock)
    scheduler = Scheduler(
        "finished",
        before_query=lambda: setattr(clock, "now", 119.0),
    )
    service = _service(runtime, authority, fence, clock, scheduler=scheduler)
    assert service.tick() == "preclosing"
    clock.now = 25.0
    assert service.tick() == "draining"

    with pytest.raises(AuthorityFenceError, match="lost its leader fence"):
        service.tick()

    assert authority.read_slot(0).terminal_resolution is None
    authority.close()


def test_deadline_never_replaces_terminal_evidence_before_hard_crash(
    tmp_path: Path,
) -> None:
    """An overdue live participant must stay unresolved until PBS proves termination."""

    runtime = _runtime(tmp_path, slots=1, created_at=10.0)
    _activate(runtime, stream_id=0, learner_id="learner-0")
    connection = sqlite3.connect(runtime.paths.sqlite_db)
    try:
        connection.execute(
            "INSERT INTO learner_contributions VALUES "
            "(0, 'learner-0', 'updates/g0/learner-0--550e8400-e29b-41d4-a716-446655440000.safetensors', 1, 10, 11.0, 12.0)"
        )
        connection.commit()
    finally:
        connection.close()
    clock = Clock()
    authority, fence = _leader(runtime, clock)
    _commit_horizon(authority, fence, clock)
    scheduler = Scheduler("running")
    service = _service(runtime, authority, fence, clock, scheduler=scheduler)
    assert service.tick() == "preclosing"
    clock.now = 25.0
    assert service.tick() == "draining"

    clock.now = 40.0
    assert service.tick() == "drain_wait"
    assert authority.read_slot(0).terminal_resolution is None
    scheduler.classification = "finished"
    result = service.tick()

    assert isinstance(result, FinalizedMetrics)
    assert result.training_time_seconds == 30.0
    assert authority.read_slot(0).terminal_resolution == "hard_crash"
    assert service.tick() == result
    authority.close()


def test_acknowledged_participant_finalizes_without_contribution_loss(
    tmp_path: Path,
) -> None:
    """An acknowledged slot may finalize without any contribution loss metric."""

    runtime = _runtime(tmp_path, slots=1)
    _activate(runtime, stream_id=0, learner_id="learner-0")
    clock = Clock()
    authority, fence = _leader(runtime, clock)
    _commit_horizon(authority, fence, clock)
    service = _service(runtime, authority, fence, clock)
    assert service.tick() == "preclosing"
    clock.now = 25.0
    assert service.tick() == "draining"
    learner = LearnerAuthority(runtime.paths.sqlite_db)
    learner.acknowledge_terminal(
        stream_id=0,
        learner_id="learner-0",
        terminal_generation=1,
        target_global_version=1,
        terminal_ack_cursor=0,
        completed_local_optimizer_steps=0,
    )
    acknowledged = authority.read_slot(0)

    result = service.tick()

    state = authority.read_run_state()
    assert result == FinalizedMetrics(finalized_at=25.0, training_time_seconds=15.0)
    assert state.phase == "finalized"
    assert state.terminal_generation == 1
    assert state.finalized_at == 25.0
    assert state.training_time_seconds == 15.0
    assert authority.read_slot(0) == acknowledged
    assert service.tick() == result
    learner.close()
    authority.close()


def test_successor_resumes_preclosing_without_incrementing_generation(
    tmp_path: Path,
) -> None:
    """A safe takeover must continue the existing deadline and generation."""

    runtime = _runtime(tmp_path, slots=0)
    clock = Clock()
    first, first_fence = _leader(runtime, clock)
    _commit_horizon(first, first_fence, clock)
    assert _service(runtime, first, first_fence, clock).tick() == "preclosing"
    first.close()

    clock.now = 200.0
    successor = SyncerAuthority(runtime.paths.sqlite_db, wall_clock=clock)
    lease = successor.acquire_leadership(
        owner_id="syncer-1",
        lease_duration_seconds=100.0,
        max_clock_skew_seconds=1.0,
        observed_at=clock.now,
    )
    service = _service(runtime, successor, lease.fence, clock)

    assert service.tick(reason="different retry reason") == "draining"
    assert successor.read_run_state().terminal_generation == 1
    successor.close()
