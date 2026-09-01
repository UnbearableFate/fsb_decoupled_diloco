"""Verify staged Grace, exact candidate freeze, and stale-epoch cleanup."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from fs_diloco.core.config import Config
from fs_diloco.runtime.syncer import (
    CandidateFreeze,
    ControlWaiter,
    ContributionScan,
    GraceInterrupted,
    cleanup_stale_global_epochs,
    collect_staged_grace,
    contribution_scan,
    freeze_candidates,
    run_normal_syncer,
)
from fs_diloco.storage.authority import GlobalModel, LeaderFence, SyncerContribution
from fs_diloco.storage.paths import RunPaths


class _Clock:
    """Advance deterministic Grace time only through planned waits."""

    def __init__(self) -> None:
        """Start at the exact Grace origin."""

        self.now = 0.0  # Current deterministic monotonic time.
        self.deadlines: list[float] = []  # Planned wait targets in call order.

    def monotonic(self) -> float:
        """Return the current planned time."""

        return self.now

    def wait_until(self, deadline: float, *, expected_version: int) -> None:
        """Advance exactly to a deadline while retaining its version fence."""

        assert expected_version == 0
        self.deadlines.append(deadline)
        self.now = deadline

    def sleep(self, seconds: float) -> None:
        """Advance one interruptible control-wait slice."""

        self.now += seconds


class _Telemetry:
    """Retain ordered event names and fields for boundary assertions."""

    def __init__(self) -> None:
        """Start with no diagnostic events."""

        self.events: list[tuple[str, dict[str, object]]] = []  # Ordered event sink.

    def event(self, name: str, **fields: object) -> None:
        """Append one non-authoritative event."""

        self.events.append((name, fields))


def _row(learner_id: str, *, published: bool) -> SyncerContribution:
    """Build one valid current-base declaration or publication row."""

    if not published:
        return SyncerContribution(0, learner_id, None, None, None)
    return SyncerContribution(
        0,
        learner_id,
        f"updates/g0/{learner_id}/attempt.safetensors",
        1,
        1,
        1.0,
    )


def _scan(*rows: SyncerContribution) -> ContributionScan:
    """Classify rows after imposing the authority's identity ordering."""

    return contribution_scan(tuple(sorted(rows, key=lambda row: row.learner_id)))


def _grace(
    initial: ContributionScan,
    later: list[ContributionScan],
    clock: _Clock,
) -> CandidateFreeze:
    """Run one deterministic Grace sequence from queued scan results."""

    scans = iter(later)
    frozen = collect_staged_grace(
        initial,
        quorum_min=4,
        quorum_max=8,
        grace_seconds=10.0,
        expected_version=0,
        scan=lambda: next(scans),
        wait_until=clock.wait_until,
        telemetry=_Telemetry(),
        monotonic=clock.monotonic,
    )
    assert frozen is not None
    return frozen


def test_grace_scans_only_at_point_seven_one_and_extension_boundaries() -> None:
    """A new late declaration must add exactly one planned 0.2T window."""

    published = [_row(f"p{index}", published=True) for index in range(4)]
    clock = _Clock()
    frozen = _grace(
        _scan(*published),
        [
            _scan(*published, _row("old-pending", published=False)),
            _scan(
                *published,
                _row("old-pending", published=False),
                _row("new-pending", published=False),
            ),
            _scan(
                *published,
                _row("old-pending", published=False),
                _row("new-pending", published=True),
            ),
        ],
        clock,
    )

    assert clock.deadlines == [7.0, 10.0, 12.0]
    assert [item.learner_id for item in frozen.candidates] == [
        "new-pending",
        "p0",
        "p1",
        "p2",
        "p3",
    ]


def test_already_observed_pending_identity_does_not_extend_grace() -> None:
    """An old declaration-only row must not block the first quiet freeze."""

    published = [_row(f"p{index}", published=True) for index in range(4)]
    pending = _row("pending", published=False)
    clock = _Clock()

    frozen = _grace(
        _scan(*published),
        [_scan(*published, pending), _scan(*published, pending)],
        clock,
    )

    assert frozen is not None
    assert clock.deadlines == [7.0, 10.0]


def test_new_identity_already_published_does_not_trigger_extension() -> None:
    """Only a newly observed declaration-only identity can extend Grace."""

    published = [_row(f"p{index}", published=True) for index in range(4)]
    clock = _Clock()

    frozen = _grace(
        _scan(*published),
        [_scan(*published), _scan(*published, _row("new", published=True))],
        clock,
    )

    assert frozen is not None
    assert clock.deadlines == [7.0, 10.0]


def test_each_new_pending_identity_can_add_another_extension_window() -> None:
    """Grace must not impose an independent extension-count ceiling."""

    published = [_row(f"p{index}", published=True) for index in range(4)]
    clock = _Clock()
    first = _row("first", published=False)
    second = _row("second", published=False)
    third = _row("third", published=False)

    frozen = _grace(
        _scan(*published),
        [
            _scan(*published, first),
            _scan(*published, first, second),
            _scan(*published, first, second, third),
            _scan(*published, first, second, third),
        ],
        clock,
    )

    assert frozen is not None
    assert clock.deadlines == [7.0, 10.0, 12.0, 14.0]


def test_quorum_max_freezes_the_triggering_scan_without_wait_or_rescan() -> None:
    """An initial max quorum must become the exact candidate cutoff immediately."""

    rows = [_row(f"p{index}", published=True) for index in range(10)]
    clock = _Clock()

    frozen = _grace(_scan(*rows), [], clock)

    assert clock.deadlines == []
    assert [item.learner_id for item in frozen.candidates] == [f"p{index}" for index in range(8)]
    assert frozen.excluded_learner_ids == ("p8", "p9")


def test_freeze_rejects_a_scan_that_no_longer_has_normal_quorum() -> None:
    """The triggering scan itself must still contain at least quorum_min publications."""

    assert (
        freeze_candidates(
            _scan(*[_row(f"p{index}", published=True) for index in range(3)]),
            quorum_min=4,
            quorum_max=8,
        )
        is None
    )


def test_cleanup_reclaims_only_unreferenced_older_epoch_files(tmp_path: Path) -> None:
    """Takeover cleanup must preserve current artifacts and never scan its own epoch."""

    paths = RunPaths(tmp_path)
    referenced = paths.global_path(1, "old", 2, "current")
    referenced.parent.mkdir(parents=True)
    referenced.write_bytes(b"weights")
    paths.outer_path(referenced).write_bytes(b"outer")
    orphan = paths.global_path(1, "old", 3, "orphan")
    orphan.parent.mkdir(parents=True)
    orphan.write_bytes(b"orphan")
    previous = paths.global_path(1, "old", 1, "previous")
    previous.parent.mkdir(parents=True)
    previous.write_bytes(b"previous")
    current_epoch = paths.global_path(2, "current", 3, "keep")
    current_epoch.parent.mkdir(parents=True)
    current_epoch.write_bytes(b"keep")

    removed = cleanup_stale_global_epochs(
        paths,
        LeaderFence("current", 2),
        GlobalModel(2, paths.relative(referenced)),
        _Telemetry(),
    )

    assert removed == (paths.relative(orphan),)
    assert referenced.read_bytes() == b"weights"
    assert paths.outer_path(referenced).read_bytes() == b"outer"
    assert previous.read_bytes() == b"previous"
    assert current_epoch.read_bytes() == b"keep"


def test_cleanup_repeated_scan_reclaims_a_stale_writer_late_orphan(tmp_path: Path) -> None:
    """A later outer-loop boundary must catch an old writer's post-scan orphan."""

    paths = RunPaths(tmp_path)
    current = paths.genesis_path("current")
    current.parent.mkdir(parents=True)
    current.write_bytes(b"weights")
    paths.outer_path(current).write_bytes(b"outer")
    telemetry = _Telemetry()
    fence = LeaderFence("current", 3)
    model = GlobalModel(0, paths.relative(current))
    assert cleanup_stale_global_epochs(paths, fence, model, telemetry) == ()
    late = paths.global_path(2, "stale", 1, "late")
    late.parent.mkdir(parents=True)
    late.write_bytes(b"late")

    assert cleanup_stale_global_epochs(paths, fence, model, telemetry) == (paths.relative(late),)
    assert not late.exists()


def test_cleanup_retries_a_failed_deletion_at_the_next_boundary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A transient deletion error must delay cleanup without changing protocol state."""

    paths = RunPaths(tmp_path)
    current = paths.genesis_path("current")
    current.parent.mkdir(parents=True)
    current.write_bytes(b"weights")
    paths.outer_path(current).write_bytes(b"outer")
    orphan = paths.global_path(1, "stale", 1, "orphan")
    orphan.parent.mkdir(parents=True)
    orphan.write_bytes(b"orphan")
    original_unlink = Path.unlink
    failures = 0

    def fail_once(path: Path, *args: object, **kwargs: object) -> None:
        """Inject one transient failure only for the stale orphan."""

        nonlocal failures
        if path == orphan and failures == 0:
            failures += 1
            raise OSError("transient cleanup failure")
        original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fail_once)
    fence = LeaderFence("current", 2)
    model = GlobalModel(0, paths.relative(current))

    assert cleanup_stale_global_epochs(paths, fence, model, _Telemetry()) == ()
    assert orphan.is_file()
    assert cleanup_stale_global_epochs(paths, fence, model, _Telemetry()) == (
        paths.relative(orphan),
    )
    assert not orphan.exists()


def test_version_k_returns_only_after_shared_fresh_leader_preparation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The normal horizon bypasses Grace only after checkpoint preparation succeeds."""

    config = Config()
    config.sync.stop_after_outer_steps = 1
    config.leader.max_clock_skew_seconds = 0.0
    runtime_run = SimpleNamespace(config=config, paths=RunPaths(tmp_path))
    observation = SimpleNamespace(
        global_model=GlobalModel(1, "globals/e1/owner/g1/attempt.safetensors"),
        run_state=SimpleNamespace(
            phase="open",
            close_reason=None,
            leader_owner_id="owner",
            leader_epoch=1,
            leader_lease_expires_at=10_000_000_000.0,
        ),
    )
    authority = SimpleNamespace(
        observe_control=lambda: observation,
        list_base_contributions=lambda _base: pytest.fail("contributions scanned at K"),
    )
    preparations: list[object] = []

    def prepare(*_args: object) -> SimpleNamespace:
        """Record the mandatory preparation boundary and return the current control."""

        preparations.append(object())
        return SimpleNamespace(control=observation)

    monkeypatch.setattr("fs_diloco.runtime.syncer.prepare_fresh_leader", prepare)

    assert run_normal_syncer(
        runtime_run,
        authority,
        LeaderFence("owner", 1),
        SimpleNamespace(raise_if_failed=lambda: None),
        _Telemetry(),
    )
    assert len(preparations) == 1


def test_capacity_tick_precedes_each_prequorum_contribution_scan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Capacity recovery must run before a below-quorum Syncer scan and wait."""

    config = Config()
    config.sync.stop_after_outer_steps = 1
    config.leader.max_clock_skew_seconds = 0.0
    runtime_run = SimpleNamespace(config=config, paths=RunPaths(tmp_path))
    order: list[str] = []
    observation = SimpleNamespace(
        global_model=GlobalModel(0, "globals/genesis/g0/current.safetensors"),
        run_state=SimpleNamespace(
            phase="open",
            close_reason=None,
            leader_owner_id="owner",
            leader_epoch=1,
            leader_lease_expires_at=10_000_000_000.0,
        ),
    )

    class Authority:
        """Expose one stable open control state and an empty contribution scan."""

        def observe_control(self) -> SimpleNamespace:
            """Return the unchanged current leader and global version."""

            return observation

        def list_base_contributions(
            self,
            base_version: int,
        ) -> tuple[SyncerContribution, ...]:
            """Record the first exact-base scan after the capacity pass."""

            assert base_version == 0
            order.append("scan")
            return ()

    class Renewer:
        """Interrupt the first prequorum wait after ordering is observable."""

        def raise_if_failed(self) -> None:
            """Report a healthy lease."""

        def wait(self, _seconds: float) -> bool:
            """Interrupt the bounded wait without another outer-loop pass."""

            return True

    class Capacity:
        """Record one capacity pass and expose its diagnostic action."""

        def tick(self) -> tuple[str, ...]:
            """Record the capacity boundary before contribution collection."""

            order.append("capacity")
            return ("observed",)

    class Model:
        """Provide the unused model placement boundary before prequorum work."""

        def to(self, _device: object) -> "Model":
            """Accept deterministic device placement."""

            return self

    monkeypatch.setattr("fs_diloco.runtime.syncer._syncer_device", lambda _config: object())
    monkeypatch.setattr("fs_diloco.runtime.syncer.load_causal_lm", lambda _config: Model())
    monkeypatch.setattr(
        "fs_diloco.runtime.syncer.build_param_index",
        lambda _model, **_kwargs: {},
    )
    monkeypatch.setattr(
        "fs_diloco.runtime.syncer._load_committed_state",
        lambda *_args, **_kwargs: (object(), {}),
    )
    monkeypatch.setattr(
        "fs_diloco.runtime.syncer.MergeService",
        lambda **_kwargs: object(),
    )
    monkeypatch.setattr("fs_diloco.runtime.syncer.torch.cuda.is_available", lambda: False)

    assert not run_normal_syncer(
        runtime_run,
        Authority(),
        LeaderFence("owner", 1),
        Renewer(),
        _Telemetry(),
        Capacity(),
    )

    assert order == ["capacity", "scan"]


def test_planned_wait_wakes_on_control_change_without_scanning_contributions() -> None:
    """Grace slices must notice a lost phase before the next planned contribution scan."""

    config = Config()
    config.sync.scan_interval_seconds = 2.0
    config.leader.renew_interval_seconds = 1.0
    config.leader.max_clock_skew_seconds = 0.0
    clock = _Clock()
    authority = SimpleNamespace(
        observe_control=lambda: SimpleNamespace(
            global_model=GlobalModel(0, "globals/genesis/g0/origin.safetensors"),
            run_state=SimpleNamespace(
                phase="error",
                close_reason="stopped",
                leader_owner_id=None,
                leader_epoch=1,
                leader_lease_expires_at=None,
            ),
        )
    )
    waiter = ControlWaiter(
        SimpleNamespace(config=config),
        authority,
        LeaderFence("owner", 1),
        SimpleNamespace(raise_if_failed=lambda: None),
        monotonic=clock.monotonic,
        wall_clock=lambda: 0.0,
        sleep=clock.sleep,
    )

    with pytest.raises(GraceInterrupted):
        waiter.until(10.0, expected_version=0)

    assert clock.now == 1.0
