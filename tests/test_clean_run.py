"""Exercise offline cleanup for one current terminal quiescent run."""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

import pytest
import yaml

from fs_diloco.core.config import Config, config_to_dict
from fs_diloco.runtime.pbs_scheduler import PBSJobObservation, SchedulerRequestSearch
from fs_diloco.storage.paths import RunPaths
from fs_diloco.tools import clean_run
from fs_diloco.tools.clean_run import (
    CleanupRefusedError,
    build_cleanup_plan,
    execute_cleanup,
)


ROOT = Path(__file__).resolve().parents[1]


class Scheduler:
    """Return configurable live and historical actor evidence."""

    def __init__(self, classification: str = "finished") -> None:
        """Use one default classification and start with no recorded query."""

        self.classification = classification  # Default scheduler result.
        self.results: dict[tuple[str, bool], str] = {}  # Per-view overrides.
        self.queries: list[tuple[str, bool]] = []  # Ordered query evidence.
        self.search_complete = True  # Whether pending-request history is exhaustive.
        self.search_matches: tuple[PBSJobObservation, ...] = ()  # Exact pending matches.
        self.searches: list[str] = []  # Ordered pending-request searches.

    def query(self, job_id: str, *, historical: bool = False) -> PBSJobObservation:
        """Return one deterministic scheduler observation."""

        self.queries.append((job_id, historical))
        classification = self.results.get((job_id, historical), self.classification)
        return PBSJobObservation(job_id, classification, {}, 0, "")

    def search_launch_request(self, launch_request_id: str) -> SchedulerRequestSearch:
        """Return configurable exact pending-request matches."""

        self.searches.append(launch_request_id)
        return SchedulerRequestSearch(self.search_complete, self.search_matches)


def _terminal_run(tmp_path: Path, *, phase: str = "finalized") -> Path:
    """Create one current terminal run with global and contribution references."""

    run = tmp_path / f"run-{phase}"
    paths = RunPaths(run)
    for directory in (paths.control, paths.globals, paths.updates, paths.diagnostics):
        directory.mkdir(parents=True, exist_ok=True)
    config = Config()
    config.run.run_id = run.name
    config.run.shared_root = str(run.resolve())
    config.sync.quorum_min = 1
    config.sync.quorum_max = 1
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
                "run_id": run.name,
                "authority_relative_path": "control/authority.sqlite3",
                "command_line_arguments": [],
                "inferred_parameters": {},
            }
        ),
        encoding="utf-8",
    )
    paths.run_json.chmod(0o444)

    current = paths.global_path(2, "syncer-0", 1, "current")
    current.parent.mkdir(parents=True)
    current.write_bytes(b"current")
    paths.outer_path(current).write_bytes(b"outer")
    contribution = paths.update_path(0, "learner-0", "published")
    contribution.parent.mkdir(parents=True)
    contribution.write_bytes(b"published")
    connection = sqlite3.connect(paths.sqlite_db)
    try:
        connection.executescript((ROOT / "fs_diloco/storage/schema.sql").read_text("utf-8"))
        connection.execute(
            "INSERT INTO global_model VALUES (1, 1, ?)",
            (paths.relative(current),),
        )
        if phase == "finalized":
            connection.execute(
                """
                INSERT INTO run_state(
                    singleton, run_id, phase, created_at, leader_epoch, close_reason,
                    terminal_generation, close_requested_at, registration_deadline,
                    drain_deadline, finalized_at, training_time_seconds,
                    final_mean_loss, final_report_count
                ) VALUES (1, ?, 'finalized', 10.0, 2, 'target reached',
                          1, 20.0, 21.0, 30.0, 40.0, 30.0, 2.0, 1)
                """,
                (run.name,),
            )
            owner_state = "draining"
            terminal = (1, 0, "acked", 0)
        elif phase == "error":
            connection.execute(
                "INSERT INTO run_state(singleton, run_id, phase, created_at, leader_epoch, "
                "close_reason) VALUES (1, ?, 'error', 10.0, 2, 'stable failure')",
                (run.name,),
            )
            owner_state = "active"
            terminal = (None, None, None, None)
        else:
            connection.execute(
                "INSERT INTO run_state(singleton, run_id, phase, created_at) "
                "VALUES (1, ?, 'open', 10.0)",
                (run.name,),
            )
            owner_state = "active"
            terminal = (None, None, None, None)
        connection.execute(
            """
            INSERT INTO learner_slots(
                stream_id, owner_state, current_learner_id, placement_id, pbs_job_id,
                admitted_at, last_progress_at, terminal_generation,
                close_resume_cursor, terminal_resolution, terminal_ack_cursor
            ) VALUES (0, ?, 'learner-0', 'placement-0', 'job-0',
                      12.0, 12.0, ?, ?, ?, ?)
            """,
            (owner_state, *terminal),
        )
        connection.execute(
            "INSERT INTO learner_contributions VALUES (0, 'learner-0', ?, 1, 10, 2.0, 13.0, 14.0)",
            (paths.relative(contribution),),
        )
        connection.commit()
    finally:
        connection.close()
    return run


def _write(path: Path, content: bytes = b"orphan") -> None:
    """Create one regular artifact fixture and all of its real parents."""

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def test_dry_run_retains_every_sql_reference_and_selects_only_attempts(
    tmp_path: Path,
) -> None:
    """The retain set must protect current global, sidecar, and published updates."""

    run = _terminal_run(tmp_path)
    orphan = run / "updates/g0/learner-old/orphan.safetensors"
    temporary = run / "globals/e1/syncer-old/g1/.tmp-attempt"
    diagnostic = run / "updates/README.txt"
    _write(orphan)
    _write(temporary)
    _write(diagnostic, b"not an artifact attempt")

    plan = build_cleanup_plan(run, scheduler=Scheduler())

    assert set(plan.retained_relative_paths) == {
        "globals/e2/syncer-0/g1/current.safetensors",
        "globals/e2/syncer-0/g1/current.safetensors.outer",
        "updates/g0/learner-0/published.safetensors",
    }
    assert {candidate.path for candidate in plan.candidates} == {orphan, temporary}
    assert diagnostic.exists()


def test_genesis_sidecar_is_always_retained_and_required(tmp_path: Path) -> None:
    """Version-zero cleanup must protect and validate both halves of the checkpoint."""

    run = _terminal_run(tmp_path)
    paths = RunPaths(run)
    current = paths.genesis_path("origin")
    _write(current, b"genesis")
    _write(paths.outer_path(current), b"outer")
    with sqlite3.connect(paths.sqlite_db) as connection:
        connection.execute(
            "UPDATE global_model SET version=0, weight_relative_path=?",
            (paths.relative(current),),
        )

    plan = build_cleanup_plan(run, scheduler=Scheduler())

    assert paths.relative(current) in plan.retained_relative_paths
    assert paths.relative(paths.outer_path(current)) in plan.retained_relative_paths
    paths.outer_path(current).unlink()
    with pytest.raises(CleanupRefusedError, match="referenced artifact"):
        build_cleanup_plan(run, scheduler=Scheduler())


@pytest.mark.parametrize("phase", ["open", "error"])
def test_cleanup_requires_terminal_phase_and_terminal_actor_evidence(
    tmp_path: Path,
    phase: str,
) -> None:
    """Open work and an error run with a live actor must both be refused."""

    run = _terminal_run(tmp_path, phase=phase)
    scheduler = Scheduler("running" if phase == "error" else "finished")

    with pytest.raises(CleanupRefusedError, match="phase finalized or error|not proven terminal"):
        build_cleanup_plan(run, scheduler=scheduler)


def test_historical_finished_evidence_allows_quiescent_error_cleanup(tmp_path: Path) -> None:
    """A missing live record is sufficient only when history explicitly proves exit."""

    run = _terminal_run(tmp_path, phase="error")
    scheduler = Scheduler("query_failed")
    scheduler.results[("job-0", False)] = "no_record"
    scheduler.results[("job-0", True)] = "finished"

    plan = build_cleanup_plan(run, scheduler=scheduler)

    assert plan.phase == "error"
    assert plan.observed_job_ids == ("job-0",)
    assert scheduler.queries == [("job-0", False), ("job-0", True)]


def test_pending_launch_requires_complete_terminal_scheduler_evidence(tmp_path: Path) -> None:
    """An unresolved pending request must not hide a live or unobserved actor."""

    run = _terminal_run(tmp_path, phase="error")
    with sqlite3.connect(RunPaths(run).sqlite_db) as connection:
        connection.execute(
            """
            UPDATE learner_slots
            SET owner_state='vacant', current_learner_id=NULL, placement_id=NULL,
                pbs_job_id=NULL, admitted_at=NULL, last_progress_at=NULL,
                pending_launch_request_id='request-0', pending_launch_source='bootstrap',
                pending_launch_state='uncertain', pending_launch_revision=1,
                pending_launch_deadline=20.0
            """
        )
    scheduler = Scheduler()
    scheduler.search_complete = False
    with pytest.raises(CleanupRefusedError, match="pending launch quiescence"):
        build_cleanup_plan(run, scheduler=scheduler)

    scheduler.search_complete = True
    scheduler.search_matches = (PBSJobObservation("job-pending", "finished", {}, 0, ""),)
    plan = build_cleanup_plan(run, scheduler=scheduler)

    assert plan.observed_job_ids == ("job-pending",)


def test_live_leader_or_missing_referenced_artifact_blocks_cleanup(tmp_path: Path) -> None:
    """Mutable leadership and broken authoritative references must fail closed."""

    run = _terminal_run(tmp_path, phase="error")
    database = RunPaths(run).sqlite_db
    with sqlite3.connect(database) as connection:
        connection.execute(
            "UPDATE run_state SET leader_owner_id='syncer-live', leader_lease_expires_at=100.0"
        )
    with pytest.raises(CleanupRefusedError, match="empty leader lease"):
        build_cleanup_plan(run, scheduler=Scheduler())

    with sqlite3.connect(database) as connection:
        connection.execute(
            "UPDATE run_state SET leader_owner_id=NULL, leader_lease_expires_at=NULL"
        )
    (run / "updates/g0/learner-0/published.safetensors").unlink()
    with pytest.raises(CleanupRefusedError, match="referenced artifact"):
        build_cleanup_plan(run, scheduler=Scheduler())


def test_symbolic_link_in_artifact_tree_is_never_followed(tmp_path: Path) -> None:
    """An unexpected link must refuse inventory and preserve its outside target."""

    run = _terminal_run(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    _write(outside / "orphan.safetensors", b"must survive")
    link = run / "updates/g0/unsafe"
    link.symlink_to(outside, target_is_directory=True)

    with pytest.raises(CleanupRefusedError, match="unsafe directory"):
        build_cleanup_plan(run, scheduler=Scheduler())
    assert (outside / "orphan.safetensors").read_bytes() == b"must survive"


def test_special_file_in_artifact_tree_is_refused(tmp_path: Path) -> None:
    """Cleanup must fail closed instead of silently ignoring a special file."""

    run = _terminal_run(tmp_path)
    fifo = run / "updates/g0/learner-old/orphan.safetensors"
    fifo.parent.mkdir(parents=True)
    os.mkfifo(fifo)

    with pytest.raises(CleanupRefusedError, match="unsafe file"):
        build_cleanup_plan(run, scheduler=Scheduler())


def test_execute_rechecks_terminal_state_and_candidate_identity(tmp_path: Path) -> None:
    """Any change between inventory and deletion must produce a failed manifest."""

    run = _terminal_run(tmp_path)
    orphan = run / "updates/g0/learner-old/orphan.safetensors"
    _write(orphan)
    scheduler = Scheduler()
    plan = build_cleanup_plan(run, scheduler=scheduler)
    _write(orphan, b"changed")
    manifest = run / "diagnostics/cleanup.json"

    with pytest.raises(CleanupRefusedError, match="inventory changed"):
        execute_cleanup(plan, manifest, scheduler=scheduler)

    assert orphan.exists()
    assert json.loads(manifest.read_text(encoding="utf-8"))["status"] == "failed"


def test_execute_never_follows_a_parent_replaced_by_a_symbolic_link(tmp_path: Path) -> None:
    """Directory-handle deletion must not escape after a parent-directory swap."""

    run = _terminal_run(tmp_path)
    orphan = run / "updates/g0/learner-old/orphan.safetensors"
    _write(orphan)
    scheduler = Scheduler()
    plan = build_cleanup_plan(run, scheduler=scheduler)
    outside = tmp_path / "outside-swap"
    _write(outside / "orphan.safetensors", b"must survive")
    original = run / "updates/g0/learner-old-original"
    orphan.parent.rename(original)
    orphan.parent.symlink_to(outside, target_is_directory=True)
    manifest = run / "diagnostics/parent-swap.json"

    with pytest.raises(CleanupRefusedError, match="unsafe directory|inventory changed"):
        execute_cleanup(plan, manifest, scheduler=scheduler)
    assert (outside / "orphan.safetensors").read_bytes() == b"must survive"
    assert (original / "orphan.safetensors").exists()


def test_execute_deletes_the_exact_revalidated_inventory(tmp_path: Path) -> None:
    """A stable terminal plan may delete only its captured unreferenced attempts."""

    run = _terminal_run(tmp_path)
    orphan = run / "updates/g0/learner-old/orphan.safetensors"
    _write(orphan)
    scheduler = Scheduler()
    plan = build_cleanup_plan(run, scheduler=scheduler)
    manifest = run / "diagnostics/cleanup.json"

    result = execute_cleanup(plan, manifest, scheduler=scheduler)

    assert result["status"] == "complete"
    assert result["deleted_count"] == 1
    assert not orphan.exists()
    assert (run / "updates/g0/learner-0/published.safetensors").exists()


def test_cli_has_one_dry_run_and_explicit_execute_interface(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The command must use the same current plan for dry-run and execution modes."""

    run = _terminal_run(tmp_path)
    orphan = run / "updates/g0/learner-old/orphan.safetensors"
    _write(orphan)
    monkeypatch.setattr(clean_run, "PBSScheduler", Scheduler)

    assert clean_run.main(["--run-root", str(run)]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "dry_run"

    manifest = run / "diagnostics/cli-cleanup.json"
    assert (
        clean_run.main(
            [
                "--run-root",
                str(run),
                "--execute",
                "--manifest",
                str(manifest),
            ]
        )
        == 0
    )
    assert json.loads(manifest.read_text(encoding="utf-8"))["status"] == "complete"
