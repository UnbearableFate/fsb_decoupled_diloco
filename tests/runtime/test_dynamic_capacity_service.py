"""Verify current capacity, PBS uncertainty, and replacement composition."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Callable

import pytest

from fs_diloco.core.config import MembershipSection, ScalingSection
from fs_diloco.runtime.pbs_scheduler import PBSJobObservation, SchedulerRequestSearch
from fs_diloco.runtime.services.dynamic_capacity import DynamicCapacityService
from fs_diloco.storage.authority import (
    AuthorityBusyError,
    AuthorityFenceError,
    AuthorityStorageError,
    CapacityAuthority,
    LaunchAuthority,
    SyncerAuthority,
)


ROOT = Path(__file__).resolve().parents[2]


class Clock:
    """Provide deterministic capacity and scheduler time."""

    def __init__(self) -> None:
        """Start after the fixture's initial protocol timestamps."""

        self.now = 100.0  # Current wall-clock value.

    def __call__(self) -> float:
        """Return current deterministic time."""

        return self.now


class FakeScheduler:
    """Retain qsub calls and expose queued scheduler evidence."""

    def __init__(self) -> None:
        """Start with successful qsub and explicit empty request searches."""

        self.submissions: list[dict[str, Any]] = []  # Ordered qsub requests.
        self.submit_result: dict[str, Any] = {
            "returncode": 0,
            "job_id_normalized": "job-new",
        }  # Next qsub result.
        self.search = SchedulerRequestSearch(True, ())  # Request-id evidence.
        self.search_budgets: list[float] = []  # Shared budgets passed by reconciliation.
        self.queries: dict[tuple[str, bool], PBSJobObservation] = {}  # Known-job evidence.
        self.before_submit: Callable[[], None] | None = None  # Fence-order assertion hook.
        self.before_search: Callable[[], None] | None = None  # Search-delay clock hook.
        self.before_query: Callable[[str, bool], None] | None = None  # Query-delay clock hook.

    def submit_learner(self, **kwargs: Any) -> dict[str, Any]:
        """Record one submission after any durable-fence assertion."""

        if self.before_submit is not None:
            self.before_submit()
        self.submissions.append(dict(kwargs))
        return dict(self.submit_result)

    def query(self, job_id: str, *, historical: bool = False) -> PBSJobObservation:
        """Return queued evidence or an explicit live no-record result."""

        if self.before_query is not None:
            self.before_query(job_id, historical)
        return self.queries.get(
            (job_id, historical),
            PBSJobObservation(job_id, "no_record", {}, 0, ""),
        )

    def search_launch_request(
        self,
        _request_id: str,
        *,
        timeout_seconds: float,
    ) -> SchedulerRequestSearch:
        """Return the currently queued combined live/history search."""

        if self.before_search is not None:
            self.before_search()
        self.search_budgets.append(timeout_seconds)
        return self.search


def _database(tmp_path: Path, *, slots: int = 2) -> Path:
    """Create one exact four-table run with vacant streams."""

    database = tmp_path / "authority.sqlite3"
    connection = sqlite3.connect(database)
    try:
        connection.executescript(
            (ROOT / "fs_diloco/storage/schema.sql").read_text(encoding="utf-8")
        )
        connection.execute(
            "INSERT INTO global_model VALUES (1, 0, 'globals/genesis/g0/model.safetensors')"
        )
        connection.execute(
            "INSERT INTO run_state(singleton, run_id, phase, created_at) "
            "VALUES (1, 'run-test', 'open', 10.0)"
        )
        connection.executemany(
            "INSERT INTO learner_slots(stream_id, owner_state) VALUES (?, 'vacant')",
            [(stream_id,) for stream_id in range(slots)],
        )
        connection.commit()
    finally:
        connection.close()
    return database


def _service(
    database: Path,
    clock: Clock,
    scheduler: FakeScheduler,
    *,
    enabled: bool = True,
    max_clock_skew_seconds: float = 0.0,
    cleanup_fenced_learner: Callable[[str], tuple[str, ...]] = lambda _learner_id: (),
) -> tuple[CapacityAuthority, LaunchAuthority, DynamicCapacityService]:
    """Build current role connections and one small capacity policy."""

    capacity = CapacityAuthority(database, wall_clock=clock)
    launches = LaunchAuthority(database, wall_clock=clock)
    scaling = ScalingSection(
        enabled=enabled,
        desired_contributors=2,
        low_contributor_threshold=1,
        consecutive_low_windows=2,
        cooldown_seconds=2.0,
        max_total_launch_requests=4,
        launch_request_ttl_seconds=10.0,
        scheduler_reconcile_interval_seconds=1.0,
        learner_pbs_script="scripts/miyabi/agent/run_learner.pbs",
        learner_walltime="00:10:00",
        learner_queue="debug-g",
    )
    membership = MembershipSection(stream_pool_size=2, heartbeat_dead_after_seconds=5.0)
    service = DynamicCapacityService(
        capacity=capacity,
        launches=launches,
        scheduler=scheduler,
        scaling=scaling,
        membership=membership,
        shared_root=database.parent,
        max_clock_skew_seconds=max_clock_skew_seconds,
        cleanup_fenced_learner=cleanup_fenced_learner,
        wall_clock=clock,
    )
    return capacity, launches, service


def test_low_streak_survives_service_recreation_and_atomically_starts_one_launch(
    tmp_path: Path,
) -> None:
    """Current singleton streak and launch budget must replace observation history."""

    database = _database(tmp_path)
    clock = Clock()
    scheduler = FakeScheduler()
    capacity, launches, service = _service(database, clock, scheduler)
    try:
        assert service.tick() == ()
        assert capacity.read_run_state().capacity_low_streak == 1
        clock.now += 1.0
        recreated = DynamicCapacityService(
            capacity=capacity,
            launches=launches,
            scheduler=scheduler,
            scaling=service.scaling,
            membership=service.membership,
            shared_root=tmp_path,
            max_clock_skew_seconds=service.max_clock_skew_seconds,
            cleanup_fenced_learner=service.cleanup_fenced_learner,
            wall_clock=clock,
        )

        actions = recreated.tick()
        slot = capacity.read_slot(0)
        state = capacity.read_run_state()

        assert actions == ("scale_out_planned", "submitted")
        assert slot.pending_launch_state == "submitted"
        assert state.capacity_low_streak == 2
        assert state.dynamic_launches_started == 1
        assert state.next_dynamic_launch_at == 103.0
        assert scheduler.submissions[0]["stream_id"] == 0
    finally:
        capacity.close()
        launches.close()


def test_capacity_observation_throttle_prevents_scheduler_replay(tmp_path: Path) -> None:
    """A pass before the persisted observation boundary must perform no qsub work."""

    database = _database(tmp_path)
    clock = Clock()
    scheduler = FakeScheduler()
    capacity, launches, service = _service(database, clock, scheduler)
    try:
        service.tick()
        clock.now += 0.5
        assert service.tick() == ()
        assert capacity.read_run_state().capacity_low_streak == 1
        assert scheduler.submissions == []
    finally:
        capacity.close()
        launches.close()


def test_preclosing_reconciles_only_the_existing_launch_request(tmp_path: Path) -> None:
    """Closing must finish durable PBS uncertainty without creating new capacity."""

    database = _database(tmp_path)
    clock = Clock()
    scheduler = FakeScheduler()
    capacity, launches, service = _service(database, clock, scheduler)
    syncer = SyncerAuthority(database, wall_clock=clock)
    try:
        capacity.create_scale_out_launch(
            stream_id=0,
            request_id="existing",
            deadline=120.0,
            observed_at=100.0,
            next_dynamic_launch_at=102.0,
            max_total_launch_requests=4,
        )
        lease = syncer.acquire_leadership(
            owner_id="syncer-0",
            lease_duration_seconds=100.0,
            max_clock_skew_seconds=0.0,
            observed_at=100.0,
        )
        syncer.commit_normal_global(
            lease.fence,
            base_global_version=0,
            weight_relative_path="globals/e1/syncer-0/g1/attempt.safetensors",
            max_clock_skew_seconds=0.0,
            observed_at=100.0,
        )
        syncer.begin_preclosing(
            lease.fence,
            target_global_version=1,
            close_reason="target reached",
            close_requested_at=100.0,
            registration_deadline=110.0,
            max_clock_skew_seconds=0.0,
        )

        assert service.tick() == ("submitted",)
        assert capacity.read_slot(0).pending_launch_state == "submitted"
        assert capacity.read_slot(1).pending_launch_request_id is None
        assert capacity.read_run_state().dynamic_launches_started == 1
        assert len(scheduler.submissions) == 1
    finally:
        syncer.close()
        capacity.close()
        launches.close()


def test_disabled_preclosing_reconciles_every_central_request_state(
    tmp_path: Path,
) -> None:
    """Disabling scale-out must retain existing evidence work without issuing qsub."""

    database = _database(tmp_path, slots=5)
    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "UPDATE learner_slots SET owner_state='active', current_learner_id='local-old', "
            "placement_id='placement', pbs_job_id='allocation', admitted_at=90.0, "
            "last_progress_at=100.0 WHERE stream_id=4"
        )
        connection.commit()
    finally:
        connection.close()
    clock = Clock()
    scheduler = FakeScheduler()
    scheduler.search = SchedulerRequestSearch(False, ())
    scheduler.queries[("job-submitted", False)] = PBSJobObservation(
        "job-submitted", "finished", {}, 0, ""
    )
    capacity, launches, service = _service(
        database,
        clock,
        scheduler,
        enabled=False,
    )
    service.scaling.max_total_launch_requests = 10
    syncer = SyncerAuthority(database, wall_clock=clock)
    try:
        capacity.create_scale_out_launch(
            stream_id=0,
            request_id="planned",
            deadline=110.0,
            observed_at=100.0,
            next_dynamic_launch_at=100.0,
            max_total_launch_requests=10,
        )
        submitted = capacity.create_scale_out_launch(
            stream_id=1,
            request_id="submitted",
            deadline=110.0,
            observed_at=100.0,
            next_dynamic_launch_at=100.0,
            max_total_launch_requests=10,
        )
        submitted = launches.advance_pending_launch(
            stream_id=1,
            expected_source="pbs_scheduler",
            request_id="submitted",
            revision=int(submitted.pending_launch_revision),
            current_state="planned",
            target_state="submitting",
            pbs_job_id=None,
            observed_at=100.0,
        )
        launches.advance_pending_launch(
            stream_id=1,
            expected_source="pbs_scheduler",
            request_id="submitted",
            revision=int(submitted.pending_launch_revision),
            current_state="submitting",
            target_state="submitted",
            pbs_job_id="job-submitted",
            observed_at=100.0,
        )
        uncertain = capacity.create_scale_out_launch(
            stream_id=2,
            request_id="uncertain",
            deadline=110.0,
            observed_at=100.0,
            next_dynamic_launch_at=100.0,
            max_total_launch_requests=10,
        )
        uncertain = launches.advance_pending_launch(
            stream_id=2,
            expected_source="pbs_scheduler",
            request_id="uncertain",
            revision=int(uncertain.pending_launch_revision),
            current_state="planned",
            target_state="submitting",
            pbs_job_id=None,
            observed_at=100.0,
        )
        launches.advance_pending_launch(
            stream_id=2,
            expected_source="pbs_scheduler",
            request_id="uncertain",
            revision=int(uncertain.pending_launch_revision),
            current_state="submitting",
            target_state="uncertain",
            pbs_job_id=None,
            observed_at=100.0,
        )
        review = capacity.create_scale_out_launch(
            stream_id=3,
            request_id="review",
            deadline=110.0,
            observed_at=100.0,
            next_dynamic_launch_at=100.0,
            max_total_launch_requests=10,
        )
        for current_state, target_state in (
            ("planned", "submitting"),
            ("submitting", "uncertain"),
            ("uncertain", "manual_review"),
        ):
            review = launches.advance_pending_launch(
                stream_id=3,
                expected_source="pbs_scheduler",
                request_id="review",
                revision=int(review.pending_launch_revision),
                current_state=current_state,
                target_state=target_state,
                pbs_job_id=None,
                observed_at=100.0,
            )
        capacity.create_allocation_replacement(
            stream_id=4,
            learner_id="local-old",
            request_id="allocation-local",
            pbs_job_id="allocation",
            deadline=110.0,
            observed_at=100.0,
            next_dynamic_launch_at=100.0,
            max_total_launch_requests=10,
        )
        lease = syncer.acquire_leadership(
            owner_id="syncer-0",
            lease_duration_seconds=100.0,
            max_clock_skew_seconds=0.0,
            observed_at=100.0,
        )
        syncer.commit_normal_global(
            lease.fence,
            base_global_version=0,
            weight_relative_path="globals/e1/syncer-0/g1/attempt.safetensors",
            max_clock_skew_seconds=0.0,
            observed_at=100.0,
        )
        syncer.begin_preclosing(
            lease.fence,
            target_global_version=1,
            close_reason="target reached",
            close_requested_at=100.0,
            registration_deadline=110.0,
            max_clock_skew_seconds=0.0,
        )

        assert service.tick() == (
            "planned",
            "terminal_cleared",
            "uncertain",
            "manual_review",
        )
        assert scheduler.submissions == []
        assert capacity.read_slot(4).pending_launch_request_id == "allocation-local"

        clock.now = 111.0
        assert service.tick() == (
            "deadline_cleared",
            "manual_review",
            "manual_review",
        )
        assert capacity.read_slot(0).pending_launch_request_id is None
        assert capacity.read_slot(2).pending_launch_state == "manual_review"
        assert capacity.read_slot(3).pending_launch_state == "manual_review"
        assert capacity.read_slot(4).pending_launch_request_id == "allocation-local"
        assert scheduler.search_budgets == [1.0, 0.0]
        assert scheduler.submissions == []
    finally:
        syncer.close()
        capacity.close()
        launches.close()


def test_capacity_busy_is_deferred_in_normal_and_preclosing_ticks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Retryable Authority contention must become one diagnostic action in both phases."""

    database = _database(tmp_path)
    clock = Clock()
    scheduler = FakeScheduler()
    capacity, launches, service = _service(database, clock, scheduler)
    try:
        monkeypatch.setattr(
            capacity,
            "read_run_state",
            lambda: (_ for _ in ()).throw(AuthorityBusyError("busy")),
        )
        assert service.tick() == ("authority_busy",)
        monkeypatch.undo()

        connection = sqlite3.connect(database)
        try:
            connection.execute(
                "UPDATE run_state SET phase='preclosing', terminal_generation=1, "
                "close_reason='test', close_requested_at=100.0, registration_deadline=110.0"
            )
            connection.commit()
        finally:
            connection.close()
        monkeypatch.setattr(
            launches,
            "list_slots",
            lambda: (_ for _ in ()).throw(AuthorityBusyError("busy")),
        )
        assert service.tick() == ("authority_busy",)
    finally:
        capacity.close()
        launches.close()


@pytest.mark.parametrize(
    "failure",
    [
        AuthorityFenceError("fenced"),
        AuthorityStorageError("storage"),
        ValueError("invalid"),
        RuntimeError("programmer"),
    ],
)
def test_capacity_nonbusy_failures_propagate(
    failure: Exception,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fence, storage, input, and programmer failures must not look like contention."""

    database = _database(tmp_path)
    clock = Clock()
    scheduler = FakeScheduler()
    capacity, launches, service = _service(database, clock, scheduler)
    try:
        monkeypatch.setattr(
            capacity,
            "read_run_state",
            lambda: (_ for _ in ()).throw(failure),
        )
        with pytest.raises(type(failure), match=str(failure)):
            service.tick()
    finally:
        capacity.close()
        launches.close()


def test_unknown_qsub_result_never_resubmits_without_complete_absence_evidence(
    tmp_path: Path,
) -> None:
    """Unavailable scheduler search must move one request to uncertainty then manual review."""

    database = _database(tmp_path, slots=1)
    clock = Clock()
    scheduler = FakeScheduler()
    scheduler.submit_result = {"returncode": -1, "stderr": "timeout"}
    scheduler.search = SchedulerRequestSearch(False, ())
    capacity, launches, service = _service(database, clock, scheduler)
    service.scaling.consecutive_low_windows = 1
    service.scaling.desired_contributors = 1
    service.scaling.low_contributor_threshold = 0
    try:
        assert service.tick() == ("scale_out_planned", "uncertain")
        request = capacity.read_slot(0).pending_launch_request_id
        assert request is not None
        assert len(scheduler.submissions) == 1

        clock.now = 111.0
        assert "manual_review" in service.tick()
        slot = capacity.read_slot(0)
        assert slot.pending_launch_request_id == request
        assert slot.pending_launch_state == "manual_review"
        assert len(scheduler.submissions) == 1
    finally:
        capacity.close()
        launches.close()


def test_ambiguous_qsub_result_does_not_trust_immediate_empty_scheduler_views(
    tmp_path: Path,
) -> None:
    """A missing qsub result must survive one empty search before any retry is possible."""

    database = _database(tmp_path, slots=1)
    clock = Clock()
    scheduler = FakeScheduler()
    scheduler.submit_result = {"returncode": 0, "stdout": ""}
    capacity, launches, service = _service(database, clock, scheduler)
    service.scaling.consecutive_low_windows = 1
    service.scaling.desired_contributors = 1
    service.scaling.low_contributor_threshold = 0
    try:
        assert service.tick() == ("scale_out_planned", "uncertain")
        slot = capacity.read_slot(0)
        assert slot.pending_launch_state == "uncertain"
        assert slot.pending_pbs_job_id is None
        assert len(scheduler.submissions) == 1
    finally:
        capacity.close()
        launches.close()


def test_concurrent_reconcile_after_qsub_preserves_one_recoverable_request(
    tmp_path: Path,
) -> None:
    """A revision race after qsub must preserve one request for scheduler recovery."""

    database = _database(tmp_path, slots=1)
    clock = Clock()
    scheduler = FakeScheduler()
    capacity, launches, service = _service(database, clock, scheduler)
    service.scaling.consecutive_low_windows = 1
    service.scaling.desired_contributors = 1
    service.scaling.low_contributor_threshold = 0

    def advance_concurrently() -> None:
        """Move submitting to uncertain before the qsub caller can store its result."""

        slot = launches.read_slot(0)
        launches.advance_pending_launch(
            stream_id=0,
            expected_source="pbs_scheduler",
            request_id=str(slot.pending_launch_request_id),
            revision=int(slot.pending_launch_revision),
            current_state="submitting",
            target_state="uncertain",
            pbs_job_id=None,
            observed_at=clock.now,
        )

    scheduler.before_submit = advance_concurrently
    try:
        assert service.tick() == ("scale_out_planned", "pending_conflict")
        slot = capacity.read_slot(0)
        request_id = str(slot.pending_launch_request_id)
        assert slot.pending_launch_state == "uncertain"
        assert len(scheduler.submissions) == 1

        scheduler.before_submit = None
        scheduler.search = SchedulerRequestSearch(
            True,
            (PBSJobObservation("job-new", "running", {}, 0, ""),),
        )
        clock.now = 101.0
        assert "started" in service.tick()
        slot = capacity.read_slot(0)
        assert slot.pending_launch_request_id == request_id
        assert slot.pending_launch_state == "started"
        assert len(scheduler.submissions) == 1
    finally:
        capacity.close()
        launches.close()


def test_complete_absence_returns_the_same_uncertain_request_to_planned(
    tmp_path: Path,
) -> None:
    """Both empty scheduler views may rearm one request without refunding its budget."""

    database = _database(tmp_path, slots=1)
    clock = Clock()
    scheduler = FakeScheduler()
    capacity, launches, service = _service(database, clock, scheduler)
    try:
        planned = capacity.create_scale_out_launch(
            stream_id=0,
            request_id="request",
            deadline=120.0,
            observed_at=100.0,
            next_dynamic_launch_at=102.0,
            max_total_launch_requests=4,
        )
        uncertain = launches.advance_pending_launch(
            stream_id=0,
            expected_source="pbs_scheduler",
            request_id="request",
            revision=0,
            current_state="planned",
            target_state="submitting",
            pbs_job_id=None,
            observed_at=100.0,
        )
        uncertain = launches.advance_pending_launch(
            stream_id=0,
            expected_source="pbs_scheduler",
            request_id="request",
            revision=int(uncertain.pending_launch_revision),
            current_state="submitting",
            target_state="uncertain",
            pbs_job_id=None,
            observed_at=100.0,
        )
        assert planned.pending_launch_request_id == uncertain.pending_launch_request_id

        assert "planned" in service.tick()
        slot = capacity.read_slot(0)
        assert slot.pending_launch_request_id == "request"
        assert slot.pending_launch_state == "planned"
        assert capacity.read_run_state().dynamic_launches_started == 1
        assert scheduler.submissions == []
    finally:
        capacity.close()
        launches.close()


def test_submitting_request_with_complete_absence_returns_to_planned(
    tmp_path: Path,
) -> None:
    """A committed submitting state with no scheduler job must reuse its request."""

    database = _database(tmp_path, slots=1)
    clock = Clock()
    scheduler = FakeScheduler()
    capacity, launches, service = _service(database, clock, scheduler)
    try:
        capacity.create_scale_out_launch(
            stream_id=0,
            request_id="not-submitted",
            deadline=120.0,
            observed_at=100.0,
            next_dynamic_launch_at=102.0,
            max_total_launch_requests=4,
        )
        launches.advance_pending_launch(
            stream_id=0,
            expected_source="pbs_scheduler",
            request_id="not-submitted",
            revision=0,
            current_state="planned",
            target_state="submitting",
            pbs_job_id=None,
            observed_at=100.0,
        )

        assert "planned" in service.tick()
        slot = capacity.read_slot(0)
        assert slot.pending_launch_request_id == "not-submitted"
        assert slot.pending_launch_state == "planned"
        assert capacity.read_run_state().dynamic_launches_started == 1
        assert scheduler.submissions == []
    finally:
        capacity.close()
        launches.close()


def test_explicit_qsub_rejection_rearms_the_same_request_immediately(tmp_path: Path) -> None:
    """A rejected qsub plus complete absence must not consume a second launch budget."""

    database = _database(tmp_path, slots=1)
    clock = Clock()
    scheduler = FakeScheduler()
    scheduler.submit_result = {"returncode": 2, "stderr": "rejected"}
    capacity, launches, service = _service(database, clock, scheduler)
    service.scaling.consecutive_low_windows = 1
    service.scaling.desired_contributors = 1
    service.scaling.low_contributor_threshold = 0
    try:
        assert service.tick() == ("scale_out_planned", "planned")
        slot = capacity.read_slot(0)
        assert slot.pending_launch_state == "planned"
        assert slot.pending_launch_revision == 2
        assert capacity.read_run_state().dynamic_launches_started == 1
        assert len(scheduler.submissions) == 1
    finally:
        capacity.close()
        launches.close()


def test_expired_planned_request_clears_without_submission(tmp_path: Path) -> None:
    """A request already at its evidence deadline must end before any qsub call."""

    database = _database(tmp_path, slots=1)
    clock = Clock()
    scheduler = FakeScheduler()
    capacity, launches, service = _service(database, clock, scheduler)
    try:
        capacity.create_scale_out_launch(
            stream_id=0,
            request_id="expired",
            deadline=100.0,
            observed_at=90.0,
            next_dynamic_launch_at=102.0,
            max_total_launch_requests=4,
        )

        assert service.tick() == ("deadline_cleared",)
        assert capacity.read_slot(0).pending_launch_request_id is None
        assert capacity.read_run_state().dynamic_launches_started == 1
        assert scheduler.submissions == []
    finally:
        capacity.close()
        launches.close()


def test_pending_deadline_clock_skew_guard_permits_no_transition(tmp_path: Path) -> None:
    """The deadline guard band must wait before clearing an unsubmitted request."""

    database = _database(tmp_path, slots=1)
    clock = Clock()
    scheduler = FakeScheduler()
    capacity, launches, service = _service(
        database,
        clock,
        scheduler,
        max_clock_skew_seconds=2.0,
    )
    service.scaling.max_total_launch_requests = 1
    try:
        capacity.create_scale_out_launch(
            stream_id=0,
            request_id="guarded",
            deadline=101.0,
            observed_at=90.0,
            next_dynamic_launch_at=90.0,
            max_total_launch_requests=1,
        )

        assert service.tick() == ("deadline_guard",)
        assert capacity.read_slot(0).pending_launch_state == "planned"
        assert scheduler.submissions == []

        clock.now = 103.0
        assert service.tick() == ("deadline_cleared",)
        assert capacity.read_slot(0).pending_launch_request_id is None
        assert scheduler.submissions == []
    finally:
        capacity.close()
        launches.close()


def test_incomplete_search_cannot_treat_one_match_as_unique(tmp_path: Path) -> None:
    """One partial-view match must remain uncertain because another job may be hidden."""

    database = _database(tmp_path, slots=1)
    clock = Clock()
    scheduler = FakeScheduler()
    scheduler.submit_result = {"returncode": -1, "stderr": "timeout"}
    scheduler.search = SchedulerRequestSearch(
        False,
        (PBSJobObservation("job-partial", "running", {}, 0, ""),),
    )
    capacity, launches, service = _service(database, clock, scheduler)
    service.scaling.consecutive_low_windows = 1
    service.scaling.desired_contributors = 1
    service.scaling.low_contributor_threshold = 0
    try:
        assert service.tick() == ("scale_out_planned", "uncertain")
        slot = capacity.read_slot(0)
        assert slot.pending_launch_state == "uncertain"
        assert slot.pending_pbs_job_id is None
        assert len(scheduler.submissions) == 1
    finally:
        capacity.close()
        launches.close()


def test_known_job_query_failure_retains_identity_then_requires_review(tmp_path: Path) -> None:
    """Unavailable live/history reads must retain a known job and stop at its deadline."""

    database = _database(tmp_path, slots=1)
    clock = Clock()
    scheduler = FakeScheduler()
    failed = PBSJobObservation("job-known", "query_failed", None, 1, "unavailable")
    scheduler.queries[("job-known", False)] = failed
    scheduler.queries[("job-known", True)] = failed
    capacity, launches, service = _service(database, clock, scheduler)
    try:
        capacity.create_scale_out_launch(
            stream_id=0,
            request_id="known",
            deadline=110.0,
            observed_at=100.0,
            next_dynamic_launch_at=102.0,
            max_total_launch_requests=4,
        )
        submitting = launches.advance_pending_launch(
            stream_id=0,
            expected_source="pbs_scheduler",
            request_id="known",
            revision=0,
            current_state="planned",
            target_state="submitting",
            pbs_job_id=None,
            observed_at=100.0,
        )
        launches.advance_pending_launch(
            stream_id=0,
            expected_source="pbs_scheduler",
            request_id="known",
            revision=int(submitting.pending_launch_revision),
            current_state="submitting",
            target_state="submitted",
            pbs_job_id="job-known",
            observed_at=100.0,
        )

        assert "uncertain" in service.tick()
        slot = capacity.read_slot(0)
        assert slot.pending_launch_state == "uncertain"
        assert slot.pending_pbs_job_id == "job-known"

        clock.now = 111.0
        assert "manual_review" in service.tick()
        slot = capacity.read_slot(0)
        assert slot.pending_launch_state == "manual_review"
        assert slot.pending_pbs_job_id == "job-known"
        assert scheduler.submissions == []
    finally:
        capacity.close()
        launches.close()


def test_submitted_job_remains_reserved_past_deadline_and_can_start(tmp_path: Path) -> None:
    """A queued job remains the sole request past deadline and later advances to started."""

    database = _database(tmp_path, slots=1)
    clock = Clock()
    scheduler = FakeScheduler()
    capacity, launches, service = _service(database, clock, scheduler)
    try:
        capacity.create_scale_out_launch(
            stream_id=0,
            request_id="slow",
            deadline=110.0,
            observed_at=100.0,
            next_dynamic_launch_at=102.0,
            max_total_launch_requests=4,
        )
        submitting = launches.advance_pending_launch(
            stream_id=0,
            expected_source="pbs_scheduler",
            request_id="slow",
            revision=0,
            current_state="planned",
            target_state="submitting",
            pbs_job_id=None,
            observed_at=100.0,
        )
        launches.advance_pending_launch(
            stream_id=0,
            expected_source="pbs_scheduler",
            request_id="slow",
            revision=int(submitting.pending_launch_revision),
            current_state="submitting",
            target_state="submitted",
            pbs_job_id="job-slow",
            observed_at=100.0,
        )
        scheduler.queries[("job-slow", False)] = PBSJobObservation("job-slow", "queued", {}, 0, "")
        clock.now = 111.0

        assert "submitted" in service.tick()
        slot = capacity.read_slot(0)
        assert slot.pending_launch_state == "submitted"
        assert slot.pending_launch_revision == 2

        scheduler.queries[("job-slow", False)] = PBSJobObservation("job-slow", "running", {}, 0, "")
        clock.now = 112.0
        assert "started" in service.tick()
        slot = capacity.read_slot(0)
        assert slot.pending_launch_state == "started"
        assert slot.pending_pbs_job_id == "job-slow"
        assert scheduler.submissions == []
    finally:
        capacity.close()
        launches.close()


@pytest.mark.parametrize("pending_state", ["planned", "submitting", "uncertain"])
def test_bootstrap_without_a_job_id_is_read_only_for_syncer_reconciliation(
    pending_state: str,
    tmp_path: Path,
) -> None:
    """Syncer never searches, transitions, or submits a Launcher-owned unknown job."""

    database = _database(tmp_path, slots=1)
    clock = Clock()
    scheduler = FakeScheduler()
    capacity, launches, service = _service(database, clock, scheduler)
    try:
        slot = launches.create_bootstrap_launch(
            stream_id=0,
            request_id="bootstrap-0",
            deadline=110.0,
        )
        if pending_state in {"submitting", "uncertain"}:
            slot = launches.advance_pending_launch(
                stream_id=0,
                expected_source="bootstrap",
                request_id="bootstrap-0",
                revision=int(slot.pending_launch_revision),
                current_state="planned",
                target_state="submitting",
                pbs_job_id=None,
                observed_at=100.0,
            )
        if pending_state == "uncertain":
            slot = launches.advance_pending_launch(
                stream_id=0,
                expected_source="bootstrap",
                request_id="bootstrap-0",
                revision=int(slot.pending_launch_revision),
                current_state="submitting",
                target_state="uncertain",
                pbs_job_id=None,
                observed_at=100.0,
            )
        with sqlite3.connect(database) as connection:
            connection.execute(
                "UPDATE run_state SET phase='preclosing', terminal_generation=1, "
                "close_reason='test', close_requested_at=100.0, "
                "registration_deadline=200.0"
            )

        before = launches.read_slot(0)
        assert service.tick() == ("bootstrap_observed",)
        after = launches.read_slot(0)

        assert after == before
        assert scheduler.submissions == []
        assert scheduler.search_budgets == []
    finally:
        capacity.close()
        launches.close()


def test_known_bootstrap_job_is_observed_without_replacement_submission(tmp_path: Path) -> None:
    """Syncer may advance a known bootstrap job while retaining its exact identity."""

    database = _database(tmp_path, slots=1)
    clock = Clock()
    scheduler = FakeScheduler()
    capacity, launches, service = _service(database, clock, scheduler)
    try:
        slot = launches.create_bootstrap_launch(
            stream_id=0,
            request_id="bootstrap-0",
            deadline=110.0,
        )
        slot = launches.advance_pending_launch(
            stream_id=0,
            expected_source="bootstrap",
            request_id="bootstrap-0",
            revision=int(slot.pending_launch_revision),
            current_state="planned",
            target_state="submitting",
            pbs_job_id=None,
            observed_at=100.0,
        )
        launches.advance_pending_launch(
            stream_id=0,
            expected_source="bootstrap",
            request_id="bootstrap-0",
            revision=int(slot.pending_launch_revision),
            current_state="submitting",
            target_state="submitted",
            pbs_job_id="job-bootstrap",
            observed_at=100.0,
        )
        scheduler.queries[("job-bootstrap", False)] = PBSJobObservation(
            "job-bootstrap", "running", {}, 0, ""
        )
        with sqlite3.connect(database) as connection:
            connection.execute(
                "UPDATE run_state SET phase='preclosing', terminal_generation=1, "
                "close_reason='test', close_requested_at=100.0, "
                "registration_deadline=200.0"
            )

        assert service.tick() == ("started",)
        current = launches.read_slot(0)
        assert current.pending_launch_source == "bootstrap"
        assert current.pending_launch_state == "started"
        assert current.pending_pbs_job_id == "job-bootstrap"
        assert scheduler.submissions == []
    finally:
        capacity.close()
        launches.close()


def test_scheduler_delay_is_not_reused_for_the_next_pending_slot(tmp_path: Path) -> None:
    """Each slot resamples after search so a later expired request cannot submit."""

    database = _database(tmp_path, slots=2)
    clock = Clock()
    scheduler = FakeScheduler()
    capacity, launches, service = _service(database, clock, scheduler)
    try:
        first = capacity.create_scale_out_launch(
            stream_id=0,
            request_id="first",
            deadline=110.0,
            observed_at=100.0,
            next_dynamic_launch_at=100.0,
            max_total_launch_requests=4,
        )
        first = launches.advance_pending_launch(
            stream_id=0,
            expected_source="pbs_scheduler",
            request_id="first",
            revision=int(first.pending_launch_revision),
            current_state="planned",
            target_state="submitting",
            pbs_job_id=None,
            observed_at=100.0,
        )
        launches.advance_pending_launch(
            stream_id=0,
            expected_source="pbs_scheduler",
            request_id="first",
            revision=int(first.pending_launch_revision),
            current_state="submitting",
            target_state="uncertain",
            pbs_job_id=None,
            observed_at=100.0,
        )
        capacity.create_scale_out_launch(
            stream_id=1,
            request_id="second",
            deadline=110.0,
            observed_at=100.0,
            next_dynamic_launch_at=100.0,
            max_total_launch_requests=4,
        )
        with sqlite3.connect(database) as connection:
            connection.execute(
                "UPDATE run_state SET phase='preclosing', terminal_generation=1, "
                "close_reason='test', close_requested_at=100.0, "
                "registration_deadline=200.0"
            )
        scheduler.before_search = lambda: setattr(clock, "now", 120.0)

        assert service.tick() == ("deadline_cleared", "deadline_cleared")
        assert all(slot.pending_launch_request_id is None for slot in launches.list_slots())
        assert scheduler.submissions == []
    finally:
        capacity.close()
        launches.close()


def test_unique_and_multiple_request_matches_have_deterministic_results(tmp_path: Path) -> None:
    """One matched job advances while multiple matches require manual review."""

    database = _database(tmp_path)
    clock = Clock()
    scheduler = FakeScheduler()
    capacity, launches, service = _service(database, clock, scheduler)
    try:
        capacity.create_scale_out_launch(
            stream_id=0,
            request_id="unique",
            deadline=120.0,
            observed_at=100.0,
            next_dynamic_launch_at=101.0,
            max_total_launch_requests=4,
        )
        scheduler.submit_result = {"returncode": -1}
        scheduler.search = SchedulerRequestSearch(
            True,
            (PBSJobObservation("job-1", "running", {}, 0, ""),),
        )
        assert "started" in service.tick()
        assert capacity.read_slot(0).pending_launch_state == "started"

        capacity.create_scale_out_launch(
            stream_id=1,
            request_id="multiple",
            deadline=121.0,
            observed_at=101.0,
            next_dynamic_launch_at=102.0,
            max_total_launch_requests=4,
        )
        scheduler.search = SchedulerRequestSearch(
            True,
            (
                PBSJobObservation("job-2", "queued", {}, 0, ""),
                PBSJobObservation("job-3", "queued", {}, 0, ""),
            ),
        )
        clock.now = 101.0
        assert "manual_review" in service.tick()
        assert capacity.read_slot(1).pending_launch_state == "manual_review"
    finally:
        capacity.close()
        launches.close()


def test_unique_unknown_job_is_retained_for_known_job_reconciliation(tmp_path: Path) -> None:
    """A unique exact match with unknown scheduler state is still a submitted job."""

    database = _database(tmp_path, slots=1)
    clock = Clock()
    scheduler = FakeScheduler()
    scheduler.submit_result = {"returncode": -1, "stderr": "timeout"}
    scheduler.search = SchedulerRequestSearch(
        True,
        (PBSJobObservation("job-unknown", "unknown", {}, 0, ""),),
    )
    capacity, launches, service = _service(database, clock, scheduler)
    service.scaling.consecutive_low_windows = 1
    service.scaling.desired_contributors = 1
    service.scaling.low_contributor_threshold = 0
    try:
        assert service.tick() == ("scale_out_planned", "submitted")
        slot = capacity.read_slot(0)
        assert slot.pending_launch_state == "submitted"
        assert slot.pending_pbs_job_id == "job-unknown"
        assert len(scheduler.submissions) == 1
    finally:
        capacity.close()
        launches.close()


def test_scheduler_reconciliation_never_claims_allocation_local_requests(
    tmp_path: Path,
) -> None:
    """Only the allocation process controller may advance an allocation-local request."""

    database = _database(tmp_path, slots=1)
    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "UPDATE learner_slots SET owner_state='active', "
            "current_learner_id='old', placement_id='placement', pbs_job_id='allocation', "
            "admitted_at=90.0, last_progress_at=100.0 WHERE stream_id=0"
        )
        connection.commit()
    finally:
        connection.close()
    clock = Clock()
    scheduler = FakeScheduler()
    capacity, launches, service = _service(database, clock, scheduler)
    try:
        capacity.create_allocation_replacement(
            stream_id=0,
            learner_id="old",
            request_id="allocation-request",
            pbs_job_id="allocation",
            deadline=110.0,
            observed_at=100.0,
            next_dynamic_launch_at=102.0,
            max_total_launch_requests=4,
        )

        assert service.tick() == ()
        slot = capacity.read_slot(0)
        assert slot.pending_launch_state == "planned"
        assert slot.pending_launch_revision == 0
        assert scheduler.submissions == []
    finally:
        capacity.close()
        launches.close()


def test_replacement_requires_stale_progress_and_terminal_scheduler_evidence(
    tmp_path: Path,
) -> None:
    """The old owner must be durably fenced before any replacement qsub."""

    database = _database(tmp_path, slots=1)
    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "UPDATE learner_slots SET owner_state='active', "
            "current_learner_id='old', placement_id='placement', pbs_job_id='job-old', "
            "admitted_at=80.0, last_progress_at=90.0 WHERE stream_id=0"
        )
        connection.commit()
    finally:
        connection.close()
    clock = Clock()
    scheduler = FakeScheduler()
    cleanup_events: list[str] = []

    def cleanup_fenced_learner(learner_id: str) -> tuple[str, ...]:
        """Record that cleanup observes the durable fence before qsub."""

        cleanup_events.append(learner_id)
        return ("updates/g0/old--550e8400-e29b-41d4-a716-446655440000.safetensors",)

    capacity, launches, service = _service(
        database,
        clock,
        scheduler,
        cleanup_fenced_learner=cleanup_fenced_learner,
    )
    service.scaling.desired_contributors = 1
    service.scaling.low_contributor_threshold = 0
    scheduler.queries[("job-old", False)] = PBSJobObservation("job-old", "running", {}, 0, "")
    try:
        service.tick()
        assert capacity.read_slot(0).owner_state == "active"
        assert scheduler.submissions == []

        clock.now += 1.0
        scheduler.queries[("job-old", False)] = PBSJobObservation("job-old", "finished", {}, 0, "")

        def require_fenced() -> None:
            """Assert the SQL fence before the fake qsub receives control."""

            assert capacity.read_slot(0).owner_state == "fenced"
            assert cleanup_events == ["old"]

        scheduler.before_submit = require_fenced
        assert service.tick()[:3] == (
            "replacement_planned",
            "replacement_cleanup_completed",
            "submitted",
        )
        slot = capacity.read_slot(0)
        assert slot.owner_state == "fenced"
        assert slot.pending_replace_learner_id == "old"
        assert slot.current_learner_id == "old"
    finally:
        capacity.close()
        launches.close()


def test_replacement_cleanup_failure_blocks_submission(tmp_path: Path) -> None:
    """A failed old-identity cleanup must leave the fenced request planned for retry."""

    database = _database(tmp_path, slots=1)
    with sqlite3.connect(database) as connection:
        connection.execute(
            "UPDATE learner_slots SET owner_state='active', "
            "current_learner_id='old', placement_id='placement', pbs_job_id='job-old', "
            "admitted_at=80.0, last_progress_at=90.0 WHERE stream_id=0"
        )
    clock = Clock()
    scheduler = FakeScheduler()
    scheduler.queries[("job-old", False)] = PBSJobObservation("job-old", "finished", {}, 0, "")

    def fail_cleanup(_learner_id: str) -> tuple[str, ...]:
        """Inject one retryable filesystem cleanup failure."""

        raise RuntimeError("storage unavailable")

    capacity, launches, service = _service(
        database,
        clock,
        scheduler,
        cleanup_fenced_learner=fail_cleanup,
    )
    service.scaling.desired_contributors = 1
    service.scaling.low_contributor_threshold = 0
    try:
        assert service.tick()[:2] == ("replacement_planned", "replacement_cleanup_failed")
        assert capacity.read_slot(0).pending_launch_state == "planned"
        assert scheduler.submissions == []
    finally:
        capacity.close()
        launches.close()


def test_terminal_scheduler_evidence_does_not_fence_fresh_progress(tmp_path: Path) -> None:
    """Terminal PBS state alone must not replace an owner with fresh durable progress."""

    database = _database(tmp_path, slots=1)
    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "UPDATE learner_slots SET owner_state='active', "
            "current_learner_id='fresh', placement_id='placement', pbs_job_id='job-fresh', "
            "admitted_at=90.0, last_progress_at=100.0 WHERE stream_id=0"
        )
        connection.commit()
    finally:
        connection.close()
    clock = Clock()
    scheduler = FakeScheduler()
    scheduler.queries[("job-fresh", False)] = PBSJobObservation("job-fresh", "finished", {}, 0, "")
    capacity, launches, service = _service(database, clock, scheduler)
    service.scaling.desired_contributors = 1
    service.scaling.low_contributor_threshold = 0
    try:
        assert service.tick() == ()
        slot = capacity.read_slot(0)
        assert slot.owner_state == "active"
        assert slot.pending_launch_request_id is None
        assert capacity.read_run_state().dynamic_launches_started == 0
        assert scheduler.submissions == []
    finally:
        capacity.close()
        launches.close()


def test_exhausted_launch_budget_leaves_the_open_run_for_manual_recovery(
    tmp_path: Path,
) -> None:
    """A lost owner with exhausted budget must not create a pending request or close the run."""

    database = _database(tmp_path, slots=1)
    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "UPDATE learner_slots SET owner_state='active', "
            "current_learner_id='lost', placement_id='placement', pbs_job_id='job-lost', "
            "admitted_at=80.0, last_progress_at=90.0 WHERE stream_id=0"
        )
        connection.execute("UPDATE run_state SET dynamic_launches_started=4")
        connection.commit()
    finally:
        connection.close()
    clock = Clock()
    scheduler = FakeScheduler()
    scheduler.queries[("job-lost", False)] = PBSJobObservation("job-lost", "finished", {}, 0, "")
    capacity, launches, service = _service(database, clock, scheduler)
    service.scaling.desired_contributors = 1
    service.scaling.low_contributor_threshold = 0
    try:
        assert service.tick() == ()
        slot = capacity.read_slot(0)
        state = capacity.read_run_state()
        assert slot.owner_state == "active"
        assert slot.pending_launch_request_id is None
        assert state.phase == "open"
        assert state.dynamic_launches_started == 4
        assert scheduler.submissions == []
    finally:
        capacity.close()
        launches.close()


def test_terminal_replacement_job_creates_a_new_budgeted_fenced_request(
    tmp_path: Path,
) -> None:
    """A terminal unregistered replacement must not strand its durably fenced stream."""

    database = _database(tmp_path, slots=1)
    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "UPDATE learner_slots SET owner_state='active', "
            "current_learner_id='old', placement_id='placement', pbs_job_id='job-old', "
            "admitted_at=80.0, last_progress_at=90.0 WHERE stream_id=0"
        )
        connection.commit()
    finally:
        connection.close()
    clock = Clock()
    scheduler = FakeScheduler()
    scheduler.queries[("job-old", False)] = PBSJobObservation("job-old", "finished", {}, 0, "")
    capacity, launches, service = _service(database, clock, scheduler)
    service.scaling.desired_contributors = 1
    service.scaling.low_contributor_threshold = 0
    try:
        assert service.tick()[:2] == ("replacement_planned", "submitted")
        first_request = capacity.read_slot(0).pending_launch_request_id
        assert capacity.read_run_state().dynamic_launches_started == 1

        scheduler.queries[("job-new", False)] = PBSJobObservation("job-new", "finished", {}, 0, "")
        clock.now = 102.0
        assert service.tick()[:3] == (
            "terminal_cleared",
            "replacement_planned",
            "submitted",
        )
        slot = capacity.read_slot(0)
        assert slot.owner_state == "fenced"
        assert slot.pending_launch_request_id != first_request
        assert slot.pending_launch_state == "submitted"
        assert capacity.read_run_state().dynamic_launches_started == 2
        assert len(scheduler.submissions) == 2
    finally:
        capacity.close()
        launches.close()
