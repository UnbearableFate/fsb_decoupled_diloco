"""Verify Torch-free direct Learner registration and its sole command line."""

from __future__ import annotations

import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from fs_diloco.runtime import learner_entrypoint


def _runtime_run(tmp_path: Path) -> SimpleNamespace:
    """Build the final-root and config subset consumed before the Torch import."""

    return SimpleNamespace(
        paths=SimpleNamespace(sqlite_db=tmp_path / "control/authority.sqlite3"),
        config=SimpleNamespace(
            membership=SimpleNamespace(stream_pool_size=2),
            sync=SimpleNamespace(scan_interval_seconds=0.5),
            leader=SimpleNamespace(
                business_busy_timeout_ms=1234,
                max_clock_skew_seconds=1.0,
            ),
        ),
    )


def test_main_registers_fresh_identity_before_importing_training_runtime(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Model code must remain unreachable until the pending slot update commits."""

    runtime_run = _runtime_run(tmp_path)
    events: list[str] = []
    registered_kwargs: list[dict[str, object]] = []
    fake_runtime = ModuleType("fs_diloco.runtime.learner")

    class FakeAuthority:
        """Record one direct registration and provide a context-managed role."""

        def __init__(self, database: Path, *, busy_timeout_ms: int) -> None:
            """Verify the final-root database and resolved timeout are used."""

            assert database == runtime_run.paths.sqlite_db
            assert busy_timeout_ms == 1234

        def __enter__(self) -> "FakeAuthority":
            """Return the sole fake process connection."""

            return self

        def __exit__(self, *_args: object) -> None:
            """Accept deterministic connection cleanup."""

        def register(self, **kwargs: object) -> SimpleNamespace:
            """Commit the fake current owner before runtime import."""

            events.append("registered")
            registered_kwargs.append(kwargs)
            return SimpleNamespace(resume_cursor=7, completed_local_optimizer_steps=11)

        def read_slot(self, stream_id: int) -> SimpleNamespace:
            """Expose the already persisted bootstrap job identity."""

            assert stream_id == 1
            return SimpleNamespace(
                pending_launch_request_id="request-0",
                pending_launch_source="bootstrap",
                pending_launch_state="submitted",
                pending_pbs_job_id="job-0",
                pending_launch_deadline=1000.0,
            )

    def run_registered(*args: object) -> None:
        """Record that the Torch-dependent boundary follows registration."""

        assert events == ["registered"]
        assert args[0] is runtime_run
        events.append("runtime")

    fake_runtime.run_registered_learner = run_registered  # type: ignore[attr-defined]
    monkeypatch.delitem(sys.modules, "torch", raising=False)
    monkeypatch.setitem(sys.modules, "fs_diloco.runtime.learner", fake_runtime)
    monkeypatch.setattr(learner_entrypoint, "load_runtime_run", lambda root: runtime_run)
    monkeypatch.setattr(learner_entrypoint, "LearnerAuthority", FakeAuthority)
    monkeypatch.setattr(
        learner_entrypoint.uuid,
        "uuid4",
        lambda: learner_entrypoint.uuid.UUID("12345678-1234-4234-9234-123456789abc"),
    )

    learner_entrypoint.main(
        [
            "--shared-root",
            str(tmp_path),
            "--launch-request-id",
            "request-0",
            "--stream-id",
            "1",
            "--placement-id",
            "placement-0",
            "--pbs-job-id",
            "job-0",
        ]
    )

    assert events == ["registered", "runtime"]
    assert registered_kwargs == [
        {
            "stream_id": 1,
            "request_id": "request-0",
            "learner_id": "12345678-1234-4234-9234-123456789abc",
            "placement_id": "placement-0",
            "pbs_job_id": "job-0",
            "expected_source": "bootstrap",
            "max_clock_skew_seconds": 1.0,
        }
    ]


def test_pbs_job_identity_is_the_default_unique_placement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PBS launches need no second source of placement identity."""

    runtime_run = _runtime_run(tmp_path)
    captured: list[tuple[str, str | None]] = []
    fake_runtime = ModuleType("fs_diloco.runtime.learner")
    fake_runtime.run_registered_learner = lambda *_args: None  # type: ignore[attr-defined]

    class FakeAuthority:
        """Capture the placement values supplied to direct registration."""

        def __init__(self, *_args: object, **_kwargs: object) -> None:
            """Accept the configured authority constructor."""

        def __enter__(self) -> "FakeAuthority":
            """Return the fake role."""

            return self

        def __exit__(self, *_args: object) -> None:
            """Accept deterministic cleanup."""

        def register(self, **kwargs: object) -> SimpleNamespace:
            """Capture placement and return stable progress."""

            captured.append((str(kwargs["placement_id"]), kwargs["pbs_job_id"]))
            return SimpleNamespace(resume_cursor=0, completed_local_optimizer_steps=0)

        def read_slot(self, stream_id: int) -> SimpleNamespace:
            """Expose one submitted request matching the normalized environment ID."""

            assert stream_id == 0
            return SimpleNamespace(
                pending_launch_request_id="request-0",
                pending_launch_source="bootstrap",
                pending_launch_state="submitted",
                pending_pbs_job_id="987",
                pending_launch_deadline=1000.0,
            )

    monkeypatch.setenv("PBS_JOBID", "987.server")
    monkeypatch.setitem(sys.modules, "fs_diloco.runtime.learner", fake_runtime)
    monkeypatch.setattr(learner_entrypoint, "load_runtime_run", lambda root: runtime_run)
    monkeypatch.setattr(learner_entrypoint, "LearnerAuthority", FakeAuthority)

    learner_entrypoint.main(
        [
            "--shared-root",
            str(tmp_path),
            "--launch-request-id",
            "request-0",
            "--stream-id",
            "0",
        ]
    )

    assert captured == [("987", "987")]


def test_direct_registration_rejects_nonrandom_or_out_of_pool_identity(
    tmp_path: Path,
) -> None:
    """Fresh UUIDv4 and stable stream bounds are process-start invariants."""

    runtime_run = _runtime_run(tmp_path)
    authority = SimpleNamespace(register=lambda **_kwargs: None)
    with pytest.raises(ValueError, match="stream_id"):
        learner_entrypoint.register_learner(
            runtime_run,
            authority,
            stream_id=2,
            launch_request_id="request-0",
            placement_id="placement-0",
            pbs_job_id=None,
            learner_id="12345678-1234-4234-9234-123456789abc",
            expected_source="bootstrap",
        )
    with pytest.raises(ValueError, match="random UUID"):
        learner_entrypoint.register_learner(
            runtime_run,
            authority,
            stream_id=0,
            launch_request_id="request-0",
            placement_id="placement-0",
            pbs_job_id=None,
            learner_id="12345678-1234-1234-9234-123456789abc",
            expected_source="bootstrap",
        )


def test_bootstrap_registration_waits_read_only_until_its_job_id_is_persisted() -> None:
    """An early Learner must leave submitting untouched and retry only authority reads."""

    states = iter(
        [
            SimpleNamespace(
                pending_launch_request_id="request-0",
                pending_launch_source="bootstrap",
                pending_launch_state="submitting",
                pending_pbs_job_id=None,
                pending_launch_deadline=20.0,
            ),
            SimpleNamespace(
                pending_launch_request_id="request-0",
                pending_launch_source="bootstrap",
                pending_launch_state="submitted",
                pending_pbs_job_id="job-0",
                pending_launch_deadline=20.0,
            ),
        ]
    )
    sleeps: list[float] = []
    authority = SimpleNamespace(read_slot=lambda _stream_id: next(states))

    source = learner_entrypoint._await_registration_source(
        authority,
        stream_id=0,
        launch_request_id="request-0",
        pbs_job_id="job-0",
        poll_seconds=0.5,
        wall_clock=lambda: 10.0,
        sleep=sleeps.append,
    )

    assert source == "bootstrap"
    assert sleeps == [0.5]


def test_bootstrap_registration_identity_mismatch_fails_without_polling() -> None:
    """A request or PBS identity mismatch cannot be repaired by waiting or mutation."""

    authority = SimpleNamespace(
        read_slot=lambda _stream_id: SimpleNamespace(
            pending_launch_request_id="request-0",
            pending_launch_source="bootstrap",
            pending_launch_state="submitted",
            pending_pbs_job_id="job-other",
            pending_launch_deadline=20.0,
        )
    )
    sleeps: list[float] = []

    with pytest.raises(RuntimeError, match="job ID"):
        learner_entrypoint._await_registration_source(
            authority,
            stream_id=0,
            launch_request_id="request-0",
            pbs_job_id="job-0",
            poll_seconds=0.5,
            wall_clock=lambda: 10.0,
            sleep=sleeps.append,
        )

    assert sleeps == []
