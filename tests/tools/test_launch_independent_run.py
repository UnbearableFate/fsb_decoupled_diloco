"""Verify compute initialization precedes every actor submission."""

from __future__ import annotations

import sqlite3
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from fs_diloco.core.config import resolve_config
from fs_diloco.storage.paths import RunPaths
from fs_diloco.tools import launch_independent_run
from fs_diloco.tools.init_run import initialize_run


def _config_path(tmp_path: Path) -> Path:
    """Write one two-slot synthetic launcher config."""

    path = tmp_path / "config.yaml"
    path.write_text(
        "model:\n"
        "  name_or_path: synthetic-tiny\n"
        "data:\n"
        "  dataset_name: synthetic\n"
        "sync:\n"
        "  quorum_min: 2\n"
        "  quorum_max: 4\n"
        "membership:\n"
        "  stream_pool_size: 4\n"
        "  bootstrap_instances: 2\n",
        encoding="utf-8",
    )
    return path


def _launch_kwargs(tmp_path: Path) -> dict[str, Any]:
    """Return complete explicit launcher inputs for one submission test."""

    return {
        "config_path": _config_path(tmp_path),
        "run_id": "run",
        "shared_root": str(tmp_path / "run"),
        "project_root": tmp_path,
        "submit": True,
        "initializer_walltime": "00:10:00",
        "syncer_walltime": "00:10:00",
        "learner_walltime": "00:10:00",
        "log_root": tmp_path / "logs",
        "actor_queue": "debug-g",
    }


def test_qsub_normalizes_the_scheduler_suffix_for_pending_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Launcher submissions must use the same PBS identity as Learner registration."""

    def run(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        """Return one Miyabi-style full PBS job ID."""

        return subprocess.CompletedProcess(command, 0, stdout="456.opbs\n", stderr="")

    monkeypatch.setattr(subprocess, "run", run)

    submission = launch_independent_run._qsub(["qsub", "learner.pbs"])

    assert submission["status"] == "submitted"
    assert submission["job_id"] == "456"


@pytest.mark.parametrize("value", [None, "00:09:59", "invalid", "00:00:00"])
def test_submission_walltime_is_explicit_and_at_least_ten_minutes(value: str | None) -> None:
    """Every submitted role rejects absent, malformed, or undersized walltime."""

    with pytest.raises(ValueError):
        launch_independent_run._walltime_resource(value, required=True)


def test_dry_run_builds_initializer_before_scalar_actor_commands(tmp_path: Path) -> None:
    """Command construction must expose one blocking initializer and scalar Learners."""

    result = launch_independent_run.launch(
        config_path=_config_path(tmp_path),
        run_id="run",
        shared_root=str(tmp_path / "run"),
        project_root=tmp_path,
        submit=False,
        actor_queue="debug-g",
    )

    assert Path(result["initializer_qsub"][-1]).name == "run_initializer.pbs"
    assert result["initializer_qsub"][1:3] == ["-W", "block=true"]
    assert Path(result["syncer_qsub"][-1]).name == "run_syncer.pbs"
    assert len(result["learner_qsubs"]) == 2
    assert {Path(command[-1]).name for command in result["learner_qsubs"]} == {"run_learner.pbs"}
    assert all("BOOTSTRAP_SLOT" not in " ".join(command) for command in result["learner_qsubs"])


@pytest.mark.parametrize(
    ("initializer_submission", "expected_status"),
    [
        ({"status": "uncertain", "stderr": "missing id"}, "initializer_uncertain"),
        ({"status": "rejected", "stderr": "failed"}, "initializer_failed"),
    ],
)
def test_initializer_without_unambiguous_success_submits_zero_actors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    initializer_submission: dict[str, str],
    expected_status: str,
) -> None:
    """Missing IDs, failures, and uncertainty terminate before any actor qsub."""

    calls: list[str] = []

    def qsub(command: list[str]) -> dict[str, str]:
        """Return one injected initializer outcome and reject a second call."""

        calls.append(Path(command[-1]).name)
        return initializer_submission

    monkeypatch.setattr(launch_independent_run, "_qsub", qsub)

    result = launch_independent_run.launch(**_launch_kwargs(tmp_path))

    assert calls == ["run_initializer.pbs"]
    assert result["submission_status"] == expected_status


def test_invalid_final_root_after_initializer_success_submits_zero_actors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A successful PBS status cannot substitute for a complete final-root reread."""

    calls: list[str] = []

    def qsub(command: list[str]) -> dict[str, str]:
        """Accept only the initializer submission."""

        calls.append(Path(command[-1]).name)
        return {"status": "submitted", "job_id": "init-1"}

    def invalid_root(*_args: object, **_kwargs: object) -> object:
        """Represent a missing or inconsistent final initialization result."""

        raise RuntimeError("incomplete final root")

    monkeypatch.setattr(launch_independent_run, "_qsub", qsub)
    monkeypatch.setattr(launch_independent_run, "validate_run_root", invalid_root)

    result = launch_independent_run.launch(**_launch_kwargs(tmp_path))

    assert calls == ["run_initializer.pbs"]
    assert result["submission_status"] == "invalid_final_root"


def test_syncer_uncertainty_stops_before_bootstrap_submission(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The initial Syncer has no launch history, so ambiguous qsub stops Learners."""

    calls: list[str] = []

    def qsub(command: list[str]) -> dict[str, str]:
        """Accept initialization and make the Syncer result ambiguous."""

        script = Path(command[-1]).name
        calls.append(script)
        if script == "run_initializer.pbs":
            return {"status": "submitted", "job_id": "init-1"}
        return {"status": "uncertain", "stderr": "scheduler unavailable"}

    monkeypatch.setattr(launch_independent_run, "_qsub", qsub)
    monkeypatch.setattr(launch_independent_run, "validate_run_root", lambda *_a, **_k: None)

    result = launch_independent_run.launch(**_launch_kwargs(tmp_path))

    assert calls == ["run_initializer.pbs", "run_syncer.pbs"]
    assert result["submission_status"] == "syncer_uncertain"


def test_successful_launch_persists_each_bootstrap_submission_outcome(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each slot enters planned/submitting and records its known qsub outcome."""

    qsub_order: list[str] = []
    transitions: list[tuple[int, str, str, str | None]] = []
    requests: dict[int, str] = {}

    def qsub(command: list[str]) -> dict[str, object]:
        """Accept initializer and Syncer, accept one Learner, reject the other."""

        script = Path(command[-1]).name
        qsub_order.append(script)
        if script == "run_initializer.pbs":
            return {"status": "submitted", "job_id": "init-1"}
        if script == "run_syncer.pbs":
            return {"status": "submitted", "job_id": "syncer-1"}
        learner_index = qsub_order.count("run_learner.pbs")
        if learner_index == 1:
            return {"status": "submitted", "job_id": "learner-1"}
        return {"status": "rejected", "stderr": "fixture rejection"}

    class FakeLaunchAuthority:
        """Record launcher use of the public production launch interface."""

        def __init__(self, _database: Path, *, busy_timeout_ms: int) -> None:
            """Validate that the launcher preserves its configured contention bound."""

            assert busy_timeout_ms > 0

        def __enter__(self) -> "FakeLaunchAuthority":
            """Expose this fake for one launcher submission sequence."""

            return self

        def __exit__(self, *_args: object) -> None:
            """Finish the fake context without external resources."""

        def create_bootstrap_launch(
            self,
            *,
            stream_id: int,
            request_id: str,
            deadline: float,
        ) -> SimpleNamespace:
            """Record one unique request and return its planned revision."""

            assert deadline > 0.0
            requests[stream_id] = request_id
            return SimpleNamespace(pending_launch_revision=0)

        def advance_pending_launch(
            self,
            *,
            stream_id: int,
            request_id: str,
            revision: int,
            current_state: str,
            target_state: str,
            pbs_job_id: str | None,
            observed_at: float,
        ) -> SimpleNamespace:
            """Record one exact request transition and return its next revision."""

            assert requests[stream_id] == request_id
            assert revision in {0, 1}
            assert observed_at > 0.0
            transitions.append((stream_id, current_state, target_state, pbs_job_id))
            return SimpleNamespace(pending_launch_revision=revision + 1)

    monkeypatch.setattr(launch_independent_run, "_qsub", qsub)
    monkeypatch.setattr(launch_independent_run, "validate_run_root", lambda *_a, **_k: None)
    monkeypatch.setattr(launch_independent_run, "LaunchAuthority", FakeLaunchAuthority)

    result = launch_independent_run.launch(**_launch_kwargs(tmp_path))

    assert qsub_order == [
        "run_initializer.pbs",
        "run_syncer.pbs",
        "run_learner.pbs",
        "run_learner.pbs",
    ]
    assert transitions == [
        (0, "planned", "submitting", None),
        (0, "submitting", "submitted", "learner-1"),
        (1, "planned", "submitting", None),
        (1, "submitting", "planned", None),
    ]
    assert result["submission_status"] == "partial"
    assert result["accepted_learner_job_ids"] == ["learner-1"]


def test_successful_launcher_writes_submitted_state_to_each_real_slot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The production Launcher SQL path must persist one request and PBS ID per slot."""

    config_path = _config_path(tmp_path)
    run_root = tmp_path / "run"
    resolved = resolve_config(
        config_path,
        run_id="run",
        shared_root=str(run_root),
        project_root=tmp_path,
    )
    initialize_run(resolved, wall_time=lambda: 1.0)
    submitted = 0

    def qsub(_command: list[str]) -> dict[str, object]:
        """Return a distinct accepted job ID for every production submission step."""

        nonlocal submitted
        submitted += 1
        return {"status": "submitted", "job_id": f"job-{submitted}"}

    monkeypatch.setattr(launch_independent_run, "_qsub", qsub)

    result = launch_independent_run.launch(
        config_path=config_path,
        run_id="run",
        shared_root=str(run_root),
        project_root=tmp_path,
        submit=True,
        initializer_walltime="00:10:00",
        syncer_walltime="00:10:00",
        learner_walltime="00:10:00",
        log_root=tmp_path / "logs-real",
        actor_queue="debug-g",
    )
    connection = sqlite3.connect(RunPaths(run_root).sqlite_db)
    try:
        slots = connection.execute(
            "SELECT stream_id, pending_launch_source, pending_launch_state, "
            "pending_launch_revision, pending_pbs_job_id "
            "FROM learner_slots WHERE pending_launch_request_id IS NOT NULL "
            "ORDER BY stream_id"
        ).fetchall()
    finally:
        connection.close()

    assert result["submission_status"] == "submitted"
    assert slots == [
        (0, "bootstrap", "submitted", 2, "job-3"),
        (1, "bootstrap", "submitted", 2, "job-4"),
    ]
