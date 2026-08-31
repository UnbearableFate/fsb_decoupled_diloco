"""Exercise safe PBS command construction and scheduler observation parsing."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from fs_diloco.runtime.pbs_scheduler import PBSScheduler


def test_historical_request_scan_uses_qstat_history_and_matches_exact_variable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Request recovery must combine live/history views and match the exact ID."""

    commands: list[list[str]] = []

    def run(command, **_kwargs):
        """Return a complete live view and two historical request candidates."""

        commands.append(command)
        if command == ["qstat-safe"]:
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        if command == ["qstat-safe", "-H"]:
            return subprocess.CompletedProcess(
                command,
                0,
                stdout=("JOB_ID JOB_NAME STATUS\n122 other FINISH\n123 target FINISH\n"),
                stderr="",
            )
        job_id = command[-1]
        assert command == ["qstat-safe", "-H", "-f", job_id]
        request_id = "launch-exact" if job_id == "123" else "launch-exact-suffix"
        return subprocess.CompletedProcess(
            command,
            0,
            stdout=(
                f"Job Id: {job_id}.opbs\n"
                "    job_state = F\n"
                f"    Variable_List = FS_DILOCO_LAUNCH_REQUEST_ID={request_id},OTHER=value\n"
            ),
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", run)
    search = PBSScheduler(qstat_binary="qstat-safe").search_launch_request("launch-exact")

    assert commands == [
        ["qstat-safe"],
        ["qstat-safe", "-H"],
        ["qstat-safe", "-H", "-f", "123"],
        ["qstat-safe", "-H", "-f", "122"],
    ]
    assert search.complete
    assert len(search.matches) == 1
    observation = search.matches[0]
    assert observation.job_id == "123"
    assert observation.classification == "finished"


def test_request_scan_fails_closed_when_job_listing_is_not_supported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unavailable scheduler view must produce explicit incomplete evidence."""

    def run(command, **_kwargs):
        """Reject every scheduler listing to model unavailable evidence."""

        return subprocess.CompletedProcess(command, 2, stdout="", stderr="job listing failed")

    monkeypatch.setattr(subprocess, "run", run)
    search = PBSScheduler().search_launch_request("launch-exact")

    assert not search.complete
    assert not search.matches


def test_request_scan_limit_marks_uninspected_jobs_as_incomplete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A bounded scan must not claim absence or uniqueness when jobs were omitted."""

    def run(command, **_kwargs):
        """Return two live jobs, one inspected detail, and an empty history view."""

        if command == ["qstat-safe"]:
            return subprocess.CompletedProcess(command, 0, stdout="1 job Q\n2 job Q\n", stderr="")
        if command == ["qstat-safe", "-f", "2"]:
            return subprocess.CompletedProcess(
                command,
                0,
                stdout=(
                    "Job Id: 2.opbs\n"
                    "    job_state = Q\n"
                    "    Variable_List = FS_DILOCO_LAUNCH_REQUEST_ID=launch-exact\n"
                ),
                stderr="",
            )
        assert command == ["qstat-safe", "-H"]
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    search = PBSScheduler(
        qstat_binary="qstat-safe",
        request_scan_limit=1,
    ).search_launch_request("launch-exact")

    assert not search.complete
    assert tuple(match.job_id for match in search.matches) == ("2",)


def test_request_search_uses_one_deadline_and_fails_closed_when_it_expires(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Listings and details must consume one shrinking budget without absence evidence."""

    now = 0.0
    timeouts: list[float] = []

    def monotonic() -> float:
        """Return time advanced only by completed fake subprocess calls."""

        return now

    def run(command, **kwargs):
        """Consume the budget in a listing and first detail read."""

        nonlocal now
        timeouts.append(float(kwargs["timeout"]))
        if command == ["qstat-safe"]:
            now += 1.0
            return subprocess.CompletedProcess(command, 0, stdout="1 job Q\n2 job Q\n", stderr="")
        assert command == ["qstat-safe", "-f", "2"]
        now += 2.0
        return subprocess.CompletedProcess(
            command,
            0,
            stdout=(
                "Job Id: 2.opbs\n"
                "    job_state = Q\n"
                "    Variable_List = FS_DILOCO_LAUNCH_REQUEST_ID=launch-exact\n"
            ),
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", run)
    search = PBSScheduler(
        qstat_binary="qstat-safe",
        timeout_seconds=10.0,
        monotonic=monotonic,
    ).search_launch_request("launch-exact", timeout_seconds=3.0)

    assert timeouts == [3.0, 2.0]
    assert not search.complete
    assert tuple(match.job_id for match in search.matches) == ("2",)


def test_exhausted_request_search_budget_starts_no_subprocess(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A zero caller budget must be incomplete without invoking PBS."""

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_args, **_kwargs: pytest.fail("subprocess started with no search budget"),
    )

    search = PBSScheduler().search_launch_request("launch-exact", timeout_seconds=0.0)

    assert not search.complete
    assert search.matches == ()


def test_submit_passes_exact_environment_as_one_argument_and_rejects_unsafe_values(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Learner submission must preserve exact variables and reject unsafe values."""

    commands: list[list[str]] = []

    def run(command, **_kwargs):
        """Capture one successful qsub invocation."""

        commands.append(command)
        return subprocess.CompletedProcess(command, 0, stdout="456.opbs\n", stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    scheduler = PBSScheduler(qsub_binary="qsub-safe")
    result = scheduler.submit_learner(
        script="scripts/miyabi/agent/run_learner.pbs",
        launch_request_id="launch-exact",
        stream_id=3,
        shared_root=tmp_path,
        walltime="00:10:00",
        queue="debug-g",
    )

    command = commands[0]
    variables = command[command.index("-v") + 1]
    assert command[0] == "qsub-safe"
    assert variables.split(",") == [
        f"FS_DILOCO_SHARED_ROOT={tmp_path.resolve()}",
        "FS_DILOCO_LAUNCH_REQUEST_ID=launch-exact",
        "FS_DILOCO_STREAM_ID=3",
    ]
    assert result["job_id_normalized"] == "456"

    with pytest.raises(ValueError, match="unsafe PBS variable"):
        scheduler.submit_learner(
            script="scripts/miyabi/agent/run_learner.pbs",
            launch_request_id="launch,unsafe",
            stream_id=3,
            shared_root=tmp_path,
            walltime="00:10:00",
        )
