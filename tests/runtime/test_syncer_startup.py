"""Verify current-root Syncer startup and direct candidate lease acquisition."""

from __future__ import annotations

import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from fs_diloco.runtime import syncer_entrypoint
from fs_diloco.storage.authority import AuthorityFenceError, LeaderFence


class _Clock:
    """Provide bounded deterministic candidate-acquisition time."""

    def __init__(self) -> None:
        """Start before any acquisition wait."""

        self.now = 0.0  # Current deterministic monotonic time.

    def monotonic(self) -> float:
        """Return the current candidate time."""

        return self.now

    def sleep(self, seconds: float) -> None:
        """Advance candidate time without blocking."""

        self.now += seconds


def _runtime_run(tmp_path: Path) -> SimpleNamespace:
    """Build the immutable runtime subset used before tensor import."""

    return SimpleNamespace(
        paths=SimpleNamespace(
            sqlite_db=tmp_path / "control/authority.sqlite3",
            metrics=tmp_path / "metrics",
            shared_root=tmp_path,
        ),
        config=SimpleNamespace(
            scaling=SimpleNamespace(enabled=False),
            membership=SimpleNamespace(),
            leader=SimpleNamespace(
                business_busy_timeout_ms=123,
                candidate_wait_seconds=10.0,
                candidate_acquire_poll_seconds=2.0,
                lease_duration_seconds=20.0,
                max_clock_skew_seconds=1.0,
                renew_interval_seconds=5.0,
            ),
        ),
    )


def _fake_observability_module() -> ModuleType:
    """Return a lifecycle no-op for startup tests that replace the tensor runtime."""

    observability_module = ModuleType("fs_diloco.runtime.syncer_observability")

    class FakeObservability:
        """Accept entrypoint lifecycle calls outside observability behavior tests."""

        def __init__(self, *_args: object) -> None:
            """Accept immutable runtime and telemetry inputs."""

        def finalize(self, _control: object) -> None:
            """Accept the terminal production snapshot."""

        def finish(self) -> None:
            """Accept deterministic resource cleanup."""

    observability_module.SyncerObservability = FakeObservability  # type: ignore[attr-defined]
    return observability_module


def test_main_acquires_fresh_lease_before_importing_tensor_runtime(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Model and merge code must remain unreachable until leader SQL commits."""

    runtime_run = _runtime_run(tmp_path)
    events: list[str] = []
    scheduler = object()
    capacity_service = object()
    runtime_module = ModuleType("fs_diloco.runtime.syncer")

    def run_normal_syncer(*args: object) -> bool:
        """Report the committed horizon after the tensor runtime boundary."""

        assert args[5] is capacity_service
        events.append("runtime")
        return True

    runtime_module.run_normal_syncer = run_normal_syncer  # type: ignore[attr-defined]

    class FakeAuthority:
        """Commit one direct lease and retain the main connection lifecycle."""

        def __init__(self, database: Path, *, busy_timeout_ms: int) -> None:
            """Require the final-root SQLite path and resolved busy timeout."""

            assert database == runtime_run.paths.sqlite_db
            assert busy_timeout_ms == 123

        def __enter__(self) -> "FakeAuthority":
            """Return the fake main-thread authority role."""

            return self

        def __exit__(self, *_args: object) -> None:
            """Accept deterministic connection cleanup."""

        def read_run_state(self) -> SimpleNamespace:
            """Report an open run before candidate acquisition."""

            return SimpleNamespace(phase="open", close_reason=None)

        def acquire_leadership(self, **kwargs: object) -> SimpleNamespace:
            """Commit a fresh owner and record the Torch-free boundary."""

            assert kwargs["owner_id"] == "12345678-1234-4234-9234-123456789abc"
            events.append("acquired")
            return SimpleNamespace(fence=LeaderFence(str(kwargs["owner_id"]), 1))

        def observe_control(self) -> SimpleNamespace:
            """Return the terminal snapshot consumed only by the fake observer."""

            return SimpleNamespace(global_model=SimpleNamespace(version=5))

    class FakeRenewer:
        """Record renewal lifecycle without starting a real thread."""

        def __init__(self, *_args: object) -> None:
            """Accept runtime and fence construction inputs."""

        def start(self) -> None:
            """Require acquisition to precede renewal."""

            assert events == ["acquired"]
            events.append("renewing")

        def stop(self) -> None:
            """Record deterministic renewal shutdown."""

            events.append("stopped")

        def raise_if_failed(self) -> None:
            """Report healthy renewal."""

    class FakeTerminal:
        """Require automatic closing after the normal horizon is committed."""

        def __init__(self, **kwargs: object) -> None:
            """Check the shared scheduler and current leader inputs."""

            assert kwargs["runtime_run"] is runtime_run
            assert kwargs["scheduler"] is scheduler
            assert kwargs["pending_launch_service"] is capacity_service
            events.append("terminal_ready")

        def run(self) -> None:
            """Record the terminal handoff before renewer cleanup."""

            events.append("terminal")

    monkeypatch.setitem(sys.modules, "fs_diloco.runtime.syncer", runtime_module)
    monkeypatch.setitem(
        sys.modules,
        "fs_diloco.runtime.syncer_observability",
        _fake_observability_module(),
    )
    monkeypatch.setattr(syncer_entrypoint, "load_runtime_run", lambda _path: runtime_run)
    monkeypatch.setattr(syncer_entrypoint, "SyncerAuthority", FakeAuthority)
    monkeypatch.setattr(
        syncer_entrypoint,
        "CapacityAuthority",
        lambda *_args, **_kwargs: SimpleNamespace(close=lambda: None),
    )
    monkeypatch.setattr(
        syncer_entrypoint,
        "LaunchAuthority",
        lambda *_args, **_kwargs: SimpleNamespace(close=lambda: None),
    )
    monkeypatch.setattr(syncer_entrypoint, "LeaseRenewer", FakeRenewer)
    monkeypatch.setattr(syncer_entrypoint, "PBSScheduler", lambda: scheduler)
    monkeypatch.setattr(syncer_entrypoint, "TerminalService", FakeTerminal)

    def cleanup_final_globals(
        paths: object,
        current: object,
        _telemetry: object,
        *,
        keep_versions: int,
    ) -> tuple[str, ...]:
        """Require terminal retention after finalization and before process teardown."""

        assert events[-1] == "terminal"
        assert paths is runtime_run.paths
        assert getattr(current, "version") == 5
        assert keep_versions == 1
        events.append("retention")
        return ()

    monkeypatch.setattr(syncer_entrypoint, "cleanup_global_versions", cleanup_final_globals)
    monkeypatch.setattr(
        "fs_diloco.runtime.services.dynamic_capacity.DynamicCapacityService",
        lambda **_kwargs: capacity_service,
    )
    monkeypatch.setattr(
        syncer_entrypoint,
        "ActorTelemetryWriter",
        lambda *_args, **_kwargs: SimpleNamespace(event=lambda *_a, **_k: None),
    )
    monkeypatch.setattr(
        syncer_entrypoint.uuid,
        "uuid4",
        lambda: syncer_entrypoint.uuid.UUID("12345678-1234-4234-9234-123456789abc"),
    )

    syncer_entrypoint.main(["--shared-root", str(tmp_path)])

    assert events == [
        "acquired",
        "renewing",
        "runtime",
        "terminal_ready",
        "terminal",
        "retention",
        "stopped",
    ]


def test_main_wires_and_closes_capacity_roles_when_scaling_is_enabled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The elected Syncer must own the live capacity service and its role connections."""

    runtime_run = _runtime_run(tmp_path)
    runtime_run.config.scaling.enabled = True
    runtime_run.config.membership = SimpleNamespace()
    events: list[str] = []
    scheduler = object()
    service = object()
    runtime_module = ModuleType("fs_diloco.runtime.syncer")

    def run_normal_syncer(*args: object) -> bool:
        """Require the constructed capacity service at the runtime boundary."""

        assert args[5] is service
        events.append("runtime")
        return False

    runtime_module.run_normal_syncer = run_normal_syncer  # type: ignore[attr-defined]

    class FakeAuthority:
        """Provide the main leadership connection for service wiring."""

        def __init__(self, _database: Path, *, busy_timeout_ms: int) -> None:
            """Require the resolved Authority timeout."""

            assert busy_timeout_ms == 123

        def __enter__(self) -> "FakeAuthority":
            """Open the main role context."""

            return self

        def __exit__(self, *_args: object) -> None:
            """Close the main role context."""

        def read_run_state(self) -> SimpleNamespace:
            """Report one open run."""

            return SimpleNamespace(phase="open", close_reason=None)

        def acquire_leadership(self, **kwargs: object) -> SimpleNamespace:
            """Return one deterministic fresh fence."""

            events.append("acquired")
            return SimpleNamespace(fence=LeaderFence(str(kwargs["owner_id"]), 1))

        def observe_control(self) -> SimpleNamespace:
            """Return the terminal snapshot consumed only by the fake observer."""

            return SimpleNamespace()

    class FakeRenewer:
        """Record the bounded renewal lifecycle."""

        def __init__(self, *_args: object) -> None:
            """Accept runtime and fence inputs."""

        def start(self) -> None:
            """Record renewal startup."""

            events.append("renewing")

        def stop(self) -> None:
            """Record renewal shutdown after role cleanup."""

            events.append("stopped")

        def raise_if_failed(self) -> None:
            """Report a healthy background role."""

    class FakeRole:
        """Record one capacity-side Authority connection."""

        def __init__(self, name: str) -> None:
            """Retain the role name used for reverse-order cleanup."""

            self.name = name  # Identifies deterministic close ordering.
            events.append(f"{name}_open")

        def close(self) -> None:
            """Record explicit role cleanup."""

            events.append(f"{self.name}_closed")

    def capacity_role(_database: Path, *, busy_timeout_ms: int) -> FakeRole:
        """Construct the capacity-write role with the configured timeout."""

        assert busy_timeout_ms == 123
        return FakeRole("capacity")

    def launch_role(_database: Path, *, busy_timeout_ms: int) -> FakeRole:
        """Construct the pending-launch role with the configured timeout."""

        assert busy_timeout_ms == 123
        return FakeRole("launches")

    def capacity_service(**kwargs: object) -> object:
        """Return the sentinel service after checking every role boundary."""

        assert isinstance(kwargs["capacity"], FakeRole)
        assert isinstance(kwargs["launches"], FakeRole)
        assert kwargs["scheduler"] is scheduler
        assert kwargs["scaling"] is runtime_run.config.scaling
        assert kwargs["membership"] is runtime_run.config.membership
        assert kwargs["shared_root"] == tmp_path
        assert kwargs["max_clock_skew_seconds"] == 1.0
        events.append("service")
        return service

    monkeypatch.setitem(sys.modules, "fs_diloco.runtime.syncer", runtime_module)
    monkeypatch.setitem(
        sys.modules,
        "fs_diloco.runtime.syncer_observability",
        _fake_observability_module(),
    )
    monkeypatch.setattr(syncer_entrypoint, "load_runtime_run", lambda _path: runtime_run)
    monkeypatch.setattr(syncer_entrypoint, "SyncerAuthority", FakeAuthority)
    monkeypatch.setattr(syncer_entrypoint, "CapacityAuthority", capacity_role)
    monkeypatch.setattr(syncer_entrypoint, "LaunchAuthority", launch_role)
    monkeypatch.setattr(syncer_entrypoint, "LeaseRenewer", FakeRenewer)
    monkeypatch.setattr(
        syncer_entrypoint,
        "ActorTelemetryWriter",
        lambda *_args, **_kwargs: SimpleNamespace(event=lambda *_a, **_k: None),
    )
    monkeypatch.setattr(syncer_entrypoint, "PBSScheduler", lambda: scheduler)
    monkeypatch.setattr(
        "fs_diloco.runtime.services.dynamic_capacity.DynamicCapacityService",
        capacity_service,
    )

    syncer_entrypoint.main(["--shared-root", str(tmp_path)])

    assert events == [
        "acquired",
        "renewing",
        "capacity_open",
        "launches_open",
        "service",
        "runtime",
        "launches_closed",
        "capacity_closed",
        "stopped",
    ]


def test_candidate_retry_reuses_one_owner_until_the_bounded_deadline(
    tmp_path: Path,
) -> None:
    """Lease contention must not manufacture a new candidate identity per retry."""

    runtime_run = _runtime_run(tmp_path)
    owners: list[str] = []

    class Authority:
        """Reject the first lease attempt and accept the second."""

        def read_run_state(self) -> SimpleNamespace:
            """Keep the run open throughout acquisition."""

            return SimpleNamespace(phase="open", close_reason=None)

        def acquire_leadership(self, **kwargs: object) -> SimpleNamespace:
            """Capture the fixed owner and inject one collision."""

            owners.append(str(kwargs["owner_id"]))
            if len(owners) == 1:
                raise AuthorityFenceError("current lease")
            return SimpleNamespace(fence=LeaderFence(owners[-1], 3))

    clock = _Clock()
    fence = syncer_entrypoint.acquire_candidate(
        runtime_run,
        Authority(),
        owner_id="fresh-owner",
        monotonic=clock.monotonic,
        sleep=clock.sleep,
    )

    assert fence == LeaderFence("fresh-owner", 3)
    assert owners == ["fresh-owner", "fresh-owner"]
    assert clock.now == 2.0


def test_finalized_run_exits_without_attempting_a_new_lease(tmp_path: Path) -> None:
    """A completed run must not create a successor leader epoch."""

    runtime_run = _runtime_run(tmp_path)
    authority = SimpleNamespace(
        read_run_state=lambda: SimpleNamespace(phase="finalized", close_reason=None),
        acquire_leadership=lambda **_kwargs: pytest.fail("lease attempted after finalization"),
    )

    assert (
        syncer_entrypoint.acquire_candidate(
            runtime_run,
            authority,
            owner_id="fresh-owner",
        )
        is None
    )


def test_parser_accepts_the_sole_current_run_root(tmp_path: Path) -> None:
    """The Syncer command line must resolve exactly one current run-root argument."""

    args = syncer_entrypoint._parser().parse_args(["--shared-root", str(tmp_path)])

    assert args.shared_root == tmp_path
