"""Verify syncer pre-import admission readiness and candidate cleanup."""

from __future__ import annotations

import sqlite3
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from fs_diloco.runtime import syncer_entrypoint
from fs_diloco.runtime.syncer_entrypoint import _admit_before_runtime_import
from fs_diloco.storage.authority import AuthoritySchemaError
from fs_diloco.storage.leader_lease import StaleLeaderTokenError

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class _Clock:
    """Provide deterministic startup polling time."""

    def __init__(self) -> None:
        """Start the monotonic clock at zero."""

        self.now = 0.0

    def monotonic(self) -> float:
        """Return the current monotonic timestamp."""

        return self.now

    def sleep(self, seconds: float) -> None:
        """Advance deterministic time instead of blocking."""

        self.now += seconds


class _Telemetry:
    """Record startup telemetry events in call order."""

    def __init__(self) -> None:
        """Start with no recorded events."""

        self.events: list[tuple[str, dict[str, object]]] = []

    def event(self, name: str, **fields: object) -> None:
        """Append one structured startup event."""

        self.events.append((name, fields))


def _loaded():
    """Build the minimal unique-protocol startup descriptor fixture."""

    return SimpleNamespace(
        config=SimpleNamespace(
            membership=SimpleNamespace(
                syncer_initial_admission_overlap_seconds=1.0,
                registration_scan_interval_seconds=2.0,
            ),
            sync=SimpleNamespace(scan_interval_seconds=0.2),
        ),
        descriptor={
            "stream_pool_size": 2,
            "bootstrap_slots": 2,
        },
    )


def test_allocation_local_opt_in_is_explicit_and_fail_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The Syncer accepts only the canonical receipt directory with scaling disabled."""

    receipt_directory = tmp_path / "control" / "allocation_local_sigkill_receipts"
    receipt_directory.mkdir(parents=True)
    paths = SimpleNamespace(allocation_local_sigkill_receipts=receipt_directory)
    disabled = SimpleNamespace(
        config=SimpleNamespace(scaling=SimpleNamespace(enabled=False)),
        paths=paths,
    )
    enabled = SimpleNamespace(
        config=SimpleNamespace(scaling=SimpleNamespace(enabled=True)),
        paths=paths,
    )

    assert syncer_entrypoint._allocation_local_sigkill_receipt_dir(None, enabled) is None
    monkeypatch.setenv("PBS_JOBID", "100.opbs")
    assert (
        syncer_entrypoint._allocation_local_sigkill_receipt_dir(
            str(receipt_directory.resolve()), disabled
        )
        == receipt_directory.resolve()
    )
    with pytest.raises(RuntimeError, match="scaling.enabled=false"):
        syncer_entrypoint._allocation_local_sigkill_receipt_dir(
            str(receipt_directory.resolve()), enabled
        )
    with pytest.raises(RuntimeError, match="absolute"):
        syncer_entrypoint._allocation_local_sigkill_receipt_dir("relative", disabled)
    with pytest.raises(RuntimeError, match="canonical"):
        syncer_entrypoint._allocation_local_sigkill_receipt_dir(
            str((tmp_path / "other").resolve()), disabled
        )
    monkeypatch.delenv("PBS_JOBID")
    with pytest.raises(RuntimeError, match="PBS_JOBID"):
        syncer_entrypoint._allocation_local_sigkill_receipt_dir(
            str(receipt_directory.resolve()), disabled
        )


def test_allocation_local_receipts_are_authorized_before_each_startup_admission() -> None:
    """Every opted-in startup pass consumes termination evidence before admission files."""

    fences: list[SimpleNamespace] = []
    authority = SimpleNamespace(
        read=SimpleNamespace(current_contributor_fences=lambda: tuple(fences))
    )
    events: list[str] = []

    def authorize() -> None:
        """Record the allocation-local authorization phase."""

        events.append("authorize")

    def admit(*_args, **_kwargs) -> None:
        """Record admission and complete bootstrap readiness on the second pass."""

        events.append("admit")
        if events.count("admit") == 2:
            fences.extend((SimpleNamespace(), SimpleNamespace()))

    clock = _Clock()
    _admit_before_runtime_import(
        _loaded(),
        authority,
        object(),
        _Telemetry(),
        admit=admit,
        before_admit=authorize,
        monotonic_clock=clock.monotonic,
        sleep=clock.sleep,
    )

    assert events == ["authorize", "admit", "authorize", "admit"]


def test_initial_requests_are_admitted_before_runtime_import() -> None:
    """Bootstrap readiness is reached before importing the training runtime."""

    fences: list[SimpleNamespace] = []
    authority = SimpleNamespace(
        read=SimpleNamespace(current_contributor_fences=lambda: tuple(fences))
    )
    calls = 0

    def admit(*_args, **_kwargs) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            fences.extend(
                [
                    SimpleNamespace(stable_contributor_key="learner_000"),
                    SimpleNamespace(stable_contributor_key="learner_001"),
                ]
            )

    clock = _Clock()
    telemetry = _Telemetry()
    _admit_before_runtime_import(
        _loaded(),
        authority,
        object(),
        telemetry,
        admit=admit,
        monotonic_clock=clock.monotonic,
        sleep=clock.sleep,
    )

    assert calls == 2
    assert clock.now == 0.2
    assert telemetry.events[-1][0] == "initial_admission_ready_before_runtime_import"


def test_bounded_startup_window_leaves_late_requests_for_main_loop() -> None:
    """A bounded startup window leaves late admission requests to the main loop."""

    authority = SimpleNamespace(read=SimpleNamespace(current_contributor_fences=lambda: ()))
    clock = _Clock()
    telemetry = _Telemetry()
    calls = 0

    def admit(*_args, **_kwargs) -> None:
        nonlocal calls
        calls += 1

    _admit_before_runtime_import(
        _loaded(),
        authority,
        object(),
        telemetry,
        admit=admit,
        monotonic_clock=clock.monotonic,
        sleep=clock.sleep,
    )

    assert calls == 6
    assert clock.now == 1.0
    assert telemetry.events[-1] == (
        "initial_admission_window_expired",
        {"admitted_count": 0, "window_seconds": 1.0},
    )


def test_syncer_admission_modules_load_without_torch() -> None:
    """Authority and admission startup modules remain Torch-free."""

    probe = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; import fs_diloco.storage.authority; "
                "import fs_diloco.runtime.syncer_entrypoint; "
                "import fs_diloco.runtime.syncer; "
                "assert 'torch' not in sys.modules"
            ),
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert probe.returncode == 0, probe.stdout + probe.stderr


def test_lease_renewer_retries_a_transient_sqlite_writer_collision() -> None:
    """A busy authority writer must delay one heartbeat instead of killing the Syncer."""

    attempts = 0
    published: list[object] = []
    waits: list[float] = []
    closed: list[bool] = []
    lease = object()

    def renew_leader(_token: object) -> object:
        """Fail once with SQLite busy before committing the next renewal."""

        nonlocal attempts
        attempts += 1
        if attempts == 1:
            collision = sqlite3.OperationalError("database is locked")
            collision.sqlite_errorcode = sqlite3.SQLITE_BUSY
            raise collision
        return lease

    wait_results = iter((False, False, True))

    def wait(seconds: float) -> bool:
        """Drive one renewal, one retry, and deterministic shutdown."""

        waits.append(seconds)
        return next(wait_results)

    renewer = syncer_entrypoint._LeaseRenewer(
        authority_factory=lambda: SimpleNamespace(
            renew_leader=renew_leader,
            close=lambda: closed.append(True),
        ),
        token=object(),
        control=SimpleNamespace(publish_heartbeat=published.append),
        interval_seconds=2.0,
    )
    renewer._stop = SimpleNamespace(wait=wait, set=lambda: None)

    renewer._run()
    renewer.raise_if_failed()

    assert attempts == 2
    assert published == [lease]
    assert waits == [2.0, 0.1, 2.0]
    assert closed == [True]


@pytest.mark.parametrize("body_failure", [False, True])
def test_candidate_cleanup_preserves_primary_failure_and_surfaces_release_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body_failure: bool
) -> None:
    """Candidate cleanup preserves a primary failure and otherwise surfaces release loss."""

    config_path = tmp_path / "resolved.yaml"
    config_path.write_text("{}\n", encoding="utf-8")
    token = SimpleNamespace(epoch=1, owner_id="owner-1")
    closed: list[bool] = []
    release_calls: list[bool] = []
    failure_calls: list[bool] = []

    class FakeAuthority:
        """Model authority lifecycle and injected cleanup failures."""

        def __init__(self, *_args, **_kwargs) -> None:
            """Accept the production constructor without side effects."""

            pass

        def acquire_leader(self, **_kwargs):
            """Return the stable fake leader token."""

            return token

        def open_leader(self, _token):
            """Return one inert leader session."""

            return SimpleNamespace(initialize_membership=lambda **_kwargs: None)

        def committed_leader_lease(self, _token):
            """Return one inert committed lease."""

            return SimpleNamespace()

        def release_leader(self, _token) -> None:
            """Record release and inject a stale-token failure."""

            release_calls.append(True)
            raise StaleLeaderTokenError("release crossed the safety boundary")

        def fail_leader(self, _token) -> None:
            """Record error fencing and inject its secondary failure."""

            failure_calls.append(True)
            raise RuntimeError("error fencing failed")

        def close(self) -> None:
            """Record authority closure."""

            closed.append(True)

    class FakeControl:
        """Provide inert control publication methods for candidate startup."""

        def __init__(self, *_args, **_kwargs) -> None:
            """Accept the production constructor without side effects."""

            pass

        def publish_heartbeat(self, _lease) -> None:
            """Accept a heartbeat publication."""

            pass

        def publish_error(self, **_kwargs) -> None:
            """Accept an error publication."""

            pass

    class FakeRenewer:
        """Provide an inert lease-renewer lifecycle."""

        def __init__(self, **_kwargs) -> None:
            """Accept the production constructor without side effects."""

            pass

        def start(self) -> None:
            """Accept renewer startup."""

            pass

        def stop(self) -> None:
            """Accept renewer shutdown."""

            pass

    loaded = SimpleNamespace(
        paths=SimpleNamespace(
            resolved_config_yaml=config_path,
            sqlite_db=tmp_path / "authority.sqlite3",
            bootstrap_complete_json=tmp_path / "bootstrap_complete.json",
            shared_root=tmp_path,
            actor_metrics_path=lambda *_args: tmp_path / "syncer.jsonl",
        ),
        config=SimpleNamespace(
            membership=SimpleNamespace(),
            leader=SimpleNamespace(
                lease_duration_seconds=30.0,
                max_clock_skew_seconds=1.0,
                business_busy_timeout_ms=5000,
                candidate_wait_seconds=60.0,
                candidate_acquire_poll_seconds=1.0,
                renew_interval_seconds=5.0,
            ),
            maintenance=SimpleNamespace(
                publication_orphan_grace_seconds=40.0,
                quarantine_records_per_contributor=64,
            ),
        ),
        descriptor={"stream_pool_size": 1, "bootstrap_slots": 1},
        identity=SimpleNamespace(
            as_dict=lambda: {
                "run_id": "run-current",
                "config_sha256": "a" * 64,
            }
        ),
    )
    monkeypatch.setattr(syncer_entrypoint, "load_run_descriptor", lambda *_args, **_kwargs: loaded)
    monkeypatch.setattr(syncer_entrypoint, "_LeaseRenewer", FakeRenewer)
    monkeypatch.setattr(
        syncer_entrypoint, "_admit_before_runtime_import", lambda *_args, **_kwargs: None
    )
    monkeypatch.setattr(
        syncer_entrypoint,
        "ActorTelemetryWriter",
        lambda *_args, **_kwargs: SimpleNamespace(event=lambda *_args, **_kwargs: None),
    )
    monkeypatch.setattr("fs_diloco.storage.authority.LeaderAuthority", FakeAuthority)
    monkeypatch.setattr("fs_diloco.storage.control.ControlPublisher", FakeControl)
    monkeypatch.setattr("fs_diloco.runtime.syncer._admit_requests", lambda *_args, **_kwargs: None)

    def run_candidate(*_args, **_kwargs) -> None:
        """Optionally inject the primary candidate-body failure."""

        if body_failure:
            raise AuthoritySchemaError("primary candidate failure")

    monkeypatch.setattr("fs_diloco.runtime.syncer.run_fenced_syncer", run_candidate)

    expected_type = AuthoritySchemaError if body_failure else StaleLeaderTokenError
    expected_message = "primary candidate failure" if body_failure else "release crossed"
    with pytest.raises(expected_type, match=expected_message):
        syncer_entrypoint.main(["--config", str(config_path), "--shared-root", str(tmp_path)])

    assert closed == [True]
    assert failure_calls == ([True] if body_failure else [])
    assert release_calls == ([] if body_failure else [True])
