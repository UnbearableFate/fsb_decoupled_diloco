"""Verify final-root Syncer startup and direct candidate lease acquisition."""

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
        ),
        config=SimpleNamespace(
            leader=SimpleNamespace(
                business_busy_timeout_ms=123,
                candidate_wait_seconds=10.0,
                candidate_acquire_poll_seconds=2.0,
                lease_duration_seconds=20.0,
                max_clock_skew_seconds=1.0,
                renew_interval_seconds=5.0,
            )
        ),
    )


def test_main_acquires_fresh_lease_before_importing_tensor_runtime(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Model and merge code must remain unreachable until leader SQL commits."""

    runtime_run = _runtime_run(tmp_path)
    events: list[str] = []
    runtime_module = ModuleType("fs_diloco.runtime.syncer")
    runtime_module.run_normal_syncer = (  # type: ignore[attr-defined]
        lambda *_args: events.append("runtime")
    )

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

    monkeypatch.setitem(sys.modules, "fs_diloco.runtime.syncer", runtime_module)
    monkeypatch.setattr(syncer_entrypoint, "load_runtime_run", lambda _path: runtime_run)
    monkeypatch.setattr(syncer_entrypoint, "SyncerAuthority", FakeAuthority)
    monkeypatch.setattr(syncer_entrypoint, "LeaseRenewer", FakeRenewer)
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

    assert events == ["acquired", "renewing", "runtime", "stopped"]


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


def test_removed_descriptor_cli_is_rejected() -> None:
    """The sole current Syncer command line must not accept an external config path."""

    with pytest.raises(SystemExit):
        syncer_entrypoint._parser().parse_args(
            ["--config", "obsolete.yaml", "--shared-root", "/run"]
        )
