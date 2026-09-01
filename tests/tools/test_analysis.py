"""Verify current-run inspection and the persisted formal-metric reader."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
import yaml

from fs_diloco.core.config import Config, config_to_dict
from fs_diloco.storage.authority import AnalysisAuthority
from fs_diloco.storage.paths import RunPaths
from fs_diloco.tools import analysis


ROOT = Path(__file__).resolve().parents[2]


def _finalized_run(tmp_path: Path) -> Path:
    """Create one exact current root whose formal metrics need no contribution rows."""

    run = tmp_path / "run-current"
    paths = RunPaths(run)
    paths.control.mkdir(parents=True)
    current_weight = paths.global_path(1, "syncer-0", 1, "attempt")
    current_weight.parent.mkdir(parents=True)
    current_weight.write_bytes(b"weights")
    paths.outer_path(current_weight).write_bytes(b"outer")
    contribution = paths.update_path(0, "learner-0", "published")
    contribution.parent.mkdir(parents=True)
    contribution.write_bytes(b"update")

    config = Config()
    config.run.run_id = "run-current"
    config.run.shared_root = str(run.resolve())
    config.sync.quorum_min = 1
    config.sync.quorum_max = 1
    config.sync.stop_after_outer_steps = 1
    config.membership.stream_pool_size = 1
    config.membership.bootstrap_instances = 1
    paths.config_yaml.write_text(
        yaml.safe_dump(config_to_dict(config), sort_keys=False),
        encoding="utf-8",
    )
    paths.config_yaml.chmod(0o444)
    paths.run_json.write_text(
        json.dumps(
            {
                "run_id": "run-current",
                "authority_relative_path": "control/authority.sqlite3",
                "command_line_arguments": [],
                "inferred_parameters": {},
            }
        ),
        encoding="utf-8",
    )
    paths.run_json.chmod(0o444)
    connection = sqlite3.connect(paths.sqlite_db)
    try:
        connection.executescript(
            (ROOT / "fs_diloco/storage/schema.sql").read_text(encoding="utf-8")
        )
        connection.execute(
            "INSERT INTO global_model VALUES (1, 1, ?)",
            (paths.relative(current_weight),),
        )
        connection.execute(
            """
            INSERT INTO run_state(
                singleton, run_id, phase, created_at, leader_epoch, close_reason,
                terminal_generation, close_requested_at, registration_deadline,
                drain_deadline, finalized_at, training_time_seconds,
                final_mean_loss, final_report_count
            ) VALUES (1, 'run-current', 'finalized', 10.0, 1, 'target reached',
                      1, 20.0, 21.0, 30.0, 40.0, 30.0, 2.5, 2)
            """
        )
        connection.execute(
            """
            INSERT INTO learner_slots(
                stream_id, owner_state, current_learner_id, placement_id, pbs_job_id,
                admitted_at, last_progress_at, terminal_generation,
                close_resume_cursor, terminal_resolution, terminal_ack_cursor
            ) VALUES (0, 'draining', 'learner-0', 'placement-0', 'job-0',
                      12.0, 12.0, 1, 0, 'acked', 0)
            """
        )
        connection.execute(
            """
            INSERT INTO learner_contributions(
                base_global_version, learner_id, payload_relative_path,
                steps_since_base_at_snapshot, token_from_base_at_snapshot,
                cycle_mean_loss, inner_cycle_declared_at, local_update_published_at
            ) VALUES (0, 'learner-0', ?, 1, 4, 2.5, 15.0, 16.0)
            """,
            (paths.relative(contribution),),
        )
        connection.commit()
    finally:
        connection.close()
    return run


def test_finalized_metrics_are_copied_without_a_contribution_query(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The formal reader must return identity and five values without another oracle."""

    run = _finalized_run(tmp_path)
    with AnalysisAuthority(RunPaths(run).sqlite_db) as authority:
        state = authority.read_run_state()

    class Reader:
        """Expose only run_state so any wider formal query fails immediately."""

        def __init__(self, *_args: object, **_kwargs: object) -> None:
            """Accept the production constructor without opening another database."""

        def __enter__(self) -> "Reader":
            """Return the restricted fake reader."""

            return self

        def __exit__(self, *_args: object) -> None:
            """Close the restricted fake reader without side effects."""

        def read_run_state(self) -> object:
            """Return the already materialized finalized row."""

            return state

        def snapshot(self) -> object:
            """Fail if the formal path tries to read contributions or slots."""

            pytest.fail("formal metrics queried the four-table diagnostic snapshot")

    monkeypatch.setattr(analysis, "AnalysisAuthority", Reader)
    metrics = analysis.read_finalized_metrics(run)

    assert metrics == {
        "run_id": "run-current",
        "created_at": 10.0,
        "finalized_at": 40.0,
        "training_time_seconds": 30.0,
        "final_mean_loss": 2.5,
        "final_report_count": 2,
    }


def test_summary_reads_current_control_with_historical_contributions(
    tmp_path: Path,
) -> None:
    """Final inspection must retain contribution metadata after update cleanup."""

    run = _finalized_run(tmp_path)
    published_update = run / "updates/g0/learner-0/published.safetensors"
    published_update.unlink()

    summary = analysis.summarize_run(run)

    assert summary["run"]["run_id"] == "run-current"
    assert summary["global_model"]["version"] == 1
    assert summary["run_state"]["phase"] == "finalized"
    assert summary["formal_metrics"]["final_mean_loss"] == 2.5
    assert summary["retained_artifacts"] == [
        "globals/e1/syncer-0/g1/attempt.safetensors",
        "globals/e1/syncer-0/g1/attempt.safetensors.outer",
    ]
    assert len(summary["learner_slots"]) == 1
    assert len(summary["learner_contributions"]) == 1
    assert summary["learner_contributions"][0]["payload_relative_path"] == (
        "updates/g0/learner-0/published.safetensors"
    )
    analysis.assert_summary(
        summary,
        expected_learners=1,
        expected_global_steps=1,
        require_terminal=True,
    )


def test_summary_always_validates_the_genesis_outer_sidecar(tmp_path: Path) -> None:
    """Version-zero analysis must report both current files and reject a missing sidecar."""

    run = _finalized_run(tmp_path)
    paths = RunPaths(run)
    current = paths.genesis_path("origin")
    current.parent.mkdir(parents=True)
    current.write_bytes(b"genesis")
    paths.outer_path(current).write_bytes(b"outer")
    with sqlite3.connect(paths.sqlite_db) as connection:
        connection.execute(
            "UPDATE global_model SET version=0, weight_relative_path=?",
            (paths.relative(current),),
        )

    summary = analysis.summarize_run(run)

    assert summary["retained_artifacts"] == [
        paths.relative(current),
        paths.relative(paths.outer_path(current)),
    ]
    paths.outer_path(current).unlink()
    with pytest.raises(RuntimeError, match="referenced artifact is missing"):
        analysis.summarize_run(run)


@pytest.mark.parametrize("corruption", ["phase", "missing", "inconsistent"])
def test_formal_reader_rejects_nonfinal_or_invalid_persisted_fields(
    tmp_path: Path,
    corruption: str,
) -> None:
    """A nonfinal, incomplete, or inconsistent row must never become formal output."""

    run = _finalized_run(tmp_path)
    connection = sqlite3.connect(RunPaths(run).sqlite_db)
    try:
        connection.execute("PRAGMA ignore_check_constraints=ON")
        if corruption == "phase":
            connection.execute(
                "UPDATE run_state SET phase='draining', finalized_at=NULL, "
                "training_time_seconds=NULL, final_mean_loss=NULL, final_report_count=NULL"
            )
        elif corruption == "missing":
            connection.execute("UPDATE run_state SET final_mean_loss=NULL")
        else:
            connection.execute("UPDATE run_state SET training_time_seconds=29.0")
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(RuntimeError, match="finalized|metric|training time"):
        analysis.read_finalized_metrics(run)


def test_non_current_root_is_explicitly_unsupported(tmp_path: Path) -> None:
    """A non-current root must fail without a compatibility fallback."""

    old_root = tmp_path / "old-root"
    old_root.mkdir()

    with pytest.raises(analysis.UnsupportedRunFormatError, match="non-current.*unsupported"):
        analysis.summarize_run(old_root)


def test_missing_retained_global_artifact_fails_closed(tmp_path: Path) -> None:
    """Analysis must reject a missing artifact from the retained current global pair."""

    run = _finalized_run(tmp_path)
    (run / "globals/e1/syncer-0/g1/attempt.safetensors").unlink()

    with pytest.raises(RuntimeError, match="referenced artifact is missing"):
        analysis.summarize_run(run)


def test_analysis_cli_applies_current_assertions_before_json_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The CLI must validate the current summary before printing its JSON."""

    summary = {
        "global_model": {"version": 2},
        "run_state": {"phase": "finalized"},
        "learner_slots": [{"current_learner_id": "learner-0", "terminal_resolution": "acked"}],
    }
    monkeypatch.setattr(analysis, "summarize_run", lambda _root: summary)

    analysis.main(
        [
            str(tmp_path / "run"),
            "--expected-learners",
            "1",
            "--expected-global-steps",
            "2",
            "--require-terminal",
        ]
    )

    assert json.loads(capsys.readouterr().out) == summary
