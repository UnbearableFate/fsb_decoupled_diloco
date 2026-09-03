"""Verify all-or-nothing current run initialization and recovery."""

from __future__ import annotations

import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from fs_diloco.core import config as config_module
from fs_diloco.core.config import ResolvedConfig, resolve_config
from fs_diloco.storage.paths import RunPaths
from fs_diloco.storage.run_initializer import load_runtime_run, validate_run_root
from fs_diloco.tools.init_run import initialize_run


class InjectedCrash(RuntimeError):
    """Represent one intentional initialization crash boundary."""


def _resolved(tmp_path: Path, name: str = "run") -> ResolvedConfig:
    """Resolve one tiny synthetic config into a fresh canonical run root."""

    tmp_path.mkdir(parents=True, exist_ok=True)
    config_path = tmp_path / f"{name}.yaml"
    config_path.write_text(
        "model:\n"
        "  name_or_path: synthetic-tiny\n"
        "  synthetic_vocab_size: 16\n"
        "  synthetic_hidden_size: 8\n"
        "data:\n"
        "  dataset_name: synthetic\n"
        "membership:\n"
        "  stream_pool_size: 4\n"
        "  bootstrap_instances: 2\n"
        "sync:\n"
        "  quorum_min: 2\n"
        "  quorum_max: 4\n",
        encoding="utf-8",
    )
    return resolve_config(
        config_path,
        project_root=tmp_path,
        run_id=name,
        shared_root=str(tmp_path / name),
    )


def _initial_rows(paths: RunPaths) -> tuple[tuple[object, ...], tuple[object, ...], int]:
    """Read the global, run, and slot-count facts needed by initializer assertions."""

    connection = sqlite3.connect(paths.sqlite_db)
    try:
        global_row = connection.execute("SELECT * FROM global_model").fetchone()
        run_row = connection.execute(
            "SELECT run_id, phase, created_at, leader_epoch, terminal_generation FROM run_state"
        ).fetchone()
        slot_count = connection.execute("SELECT COUNT(*) FROM learner_slots").fetchone()[0]
    finally:
        connection.close()
    assert global_row is not None
    assert run_row is not None
    return global_row, run_row, int(slot_count)


def test_fresh_run_contains_only_current_initialization_authorities(tmp_path: Path) -> None:
    """A visible root must already contain config, run record, four rows, and genesis."""

    resolved = _resolved(tmp_path, "fresh")
    result = initialize_run(
        resolved,
        command_line_arguments=["--config", "input.yaml", "--run-id", "fresh"],
        wall_time=lambda: 123.5,
    )
    paths = RunPaths(Path(str(resolved.config.run.shared_root)))
    validated = validate_run_root(paths.shared_root, expected=resolved)
    run_record = json.loads(paths.run_json.read_text(encoding="utf-8"))
    global_row, run_row, slot_count = _initial_rows(paths)

    assert result["recovered"] is False
    assert validated.created_at == 123.5
    assert run_record == {
        "run_id": "fresh",
        "authority_relative_path": "control/authority.sqlite3",
        "command_line_arguments": ["--config", "input.yaml", "--run-id", "fresh"],
        "inferred_parameters": resolved.inferred_parameters,
    }
    assert global_row[:2] == (1, 0)
    assert run_row == ("fresh", "open", 123.5, 0, 0)
    assert slot_count == 4
    weight_path = paths.resolve_relative(str(global_row[2]))
    assert weight_path.is_file()
    assert RunPaths.outer_path(weight_path).is_file()
    assert paths.config_yaml.stat().st_mode & 0o222 == 0
    assert paths.run_json.stat().st_mode & 0o222 == 0
    assert {path.name for path in paths.shared_root.iterdir()} == {
        "config.yaml",
        "control",
        "globals",
        "updates",
    }
    assert not paths.diagnostics.exists()
    assert {path.name for path in paths.control.iterdir()} == {
        "authority.sqlite3",
        "run.json",
    }
    assert {path.name for path in paths.updates.iterdir()} == {
        f"g{version}" for version in range(10)
    }


@pytest.mark.parametrize(
    ("learner_debug", "syncer_debug", "validation", "expected"),
    [
        (False, False, False, set()),
        (True, False, False, {"learner"}),
        (False, True, False, {"syncer"}),
        (True, True, False, {"learner", "syncer"}),
    ],
)
def test_initializer_creates_only_active_diagnostic_namespaces(
    learner_debug: bool,
    syncer_debug: bool,
    validation: bool,
    expected: set[str],
    tmp_path: Path,
) -> None:
    """Each feature gate exclusively owns creation of its diagnostics subdirectory."""

    resolved = _resolved(tmp_path, "diagnostics")
    resolved.config.learner.debug_enabled = learner_debug
    resolved.config.syncer.debug_enabled = syncer_debug
    resolved.config.validation.enabled = validation
    initialize_run(resolved, wall_time=lambda: 1.0)

    paths = RunPaths(Path(str(resolved.config.run.shared_root)))
    if expected:
        assert {path.name for path in paths.diagnostics.iterdir()} == expected
    else:
        assert not paths.diagnostics.exists()


@pytest.mark.parametrize("stop_after_outer_steps", [1, 7])
def test_initializer_clips_the_first_update_batch_before_the_terminal_version(
    stop_after_outer_steps: int,
    tmp_path: Path,
) -> None:
    """A fresh run exposes every usable first-batch namespace and never gK."""

    resolved = _resolved(tmp_path, f"batch-{stop_after_outer_steps}")
    resolved.config.sync.stop_after_outer_steps = stop_after_outer_steps

    initialize_run(resolved, wall_time=lambda: 1.0)

    paths = RunPaths(Path(str(resolved.config.run.shared_root)))
    assert {entry.name for entry in paths.updates.iterdir()} == {
        f"g{version}" for version in range(stop_after_outer_steps)
    }


def test_runtime_loader_accepts_advanced_tables_without_requiring_initial_rows(
    tmp_path: Path,
) -> None:
    """Actors validate immutable root identity while allowing authority state to advance."""

    resolved = _resolved(tmp_path, "advanced")
    initialize_run(resolved, wall_time=lambda: 12.0)
    paths = RunPaths(Path(str(resolved.config.run.shared_root)))
    connection = sqlite3.connect(paths.sqlite_db)
    try:
        connection.execute(
            "UPDATE run_state SET leader_epoch=3, leader_owner_id='leader', "
            "leader_lease_expires_at=50.0 WHERE singleton=1"
        )
        connection.commit()
    finally:
        connection.close()

    loaded = load_runtime_run(paths.shared_root)

    assert loaded.config.run.run_id == "advanced"
    assert loaded.run_record["run_id"] == "advanced"
    assert loaded.paths == paths


@pytest.mark.parametrize(
    "boundary",
    [
        "after_directories",
        "after_config",
        "after_run_json",
        "after_schema",
        "after_created_at_sample",
        "after_global_row",
        "after_run_state_row",
        "after_learner_slots_rows",
        "after_initial_transaction",
        "after_genesis_weights",
        "after_genesis_outer",
        "after_staging_fsync",
        "before_publish",
    ],
)
def test_every_prepublish_crash_keeps_partial_state_hidden(
    boundary: str,
    tmp_path: Path,
) -> None:
    """Every staged crash prefix must leave the final root entirely absent."""

    resolved = _resolved(tmp_path / boundary, "crash")

    def crash(point: str) -> None:
        """Interrupt exactly one requested initialization boundary."""

        if point == boundary:
            raise InjectedCrash(point)

    with pytest.raises(InjectedCrash, match=boundary):
        initialize_run(resolved, fault_hook=crash, wall_time=lambda: 10.0)

    assert not Path(str(resolved.config.run.shared_root)).exists()


@pytest.mark.parametrize(
    "boundary",
    [
        "after_created_at_sample",
        "after_global_row",
        "after_run_state_row",
        "after_learner_slots_rows",
    ],
)
def test_initial_row_transaction_faults_roll_back_every_table(
    boundary: str,
    tmp_path: Path,
) -> None:
    """No sampled created_at or partial initial row may survive a failed transaction."""

    resolved = _resolved(tmp_path / boundary, "atomic")

    def crash(point: str) -> None:
        """Interrupt one prefix inside the initial BEGIN IMMEDIATE transaction."""

        if point == boundary:
            raise InjectedCrash(point)

    with pytest.raises(InjectedCrash, match=boundary):
        initialize_run(resolved, fault_hook=crash, wall_time=lambda: 10.0)

    final_root = Path(str(resolved.config.run.shared_root))
    staging_roots = tuple(final_root.parent.glob(f".{final_root.name}.staging.*"))
    assert len(staging_roots) == 1
    connection = sqlite3.connect(RunPaths(staging_roots[0]).sqlite_db)
    try:
        counts = tuple(
            connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("global_model", "run_state", "learner_slots")
        )
    finally:
        connection.close()

    assert counts == (0, 0, 0)


def test_result_loss_after_rename_recovers_existing_created_at(tmp_path: Path) -> None:
    """A retry after rename must reread the existing time and never sample a new one."""

    resolved = _resolved(tmp_path, "result-loss")
    calls = 0

    def first_clock() -> float:
        """Count the sole permitted created_at sample."""

        nonlocal calls
        calls += 1
        return 77.0

    def crash(point: str) -> None:
        """Simulate loss of the successful rename result."""

        if point == "after_publish":
            raise InjectedCrash(point)

    with pytest.raises(InjectedCrash, match="after_publish"):
        initialize_run(resolved, fault_hook=crash, wall_time=first_clock)

    def forbidden_clock() -> float:
        """Fail if recovery attempts to resample the immutable origin."""

        raise AssertionError("recovery resampled created_at")

    recovered = initialize_run(resolved, wall_time=forbidden_clock)

    assert calls == 1
    assert recovered["recovered"] is True
    assert recovered["created_at"] == 77.0


def test_retry_preserves_an_existing_automatically_generated_run_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A new inferred ID on retry must yield to the published run.json identity."""

    config_path = tmp_path / "automatic.yaml"
    final_root = tmp_path / "fixed-root"
    config_path.write_text(
        "run:\n"
        f"  shared_root: {final_root}\n"
        "model:\n"
        "  name_or_path: synthetic-tiny\n"
        "data:\n"
        "  dataset_name: synthetic\n",
        encoding="utf-8",
    )
    generated = iter(("first-generated", "second-generated"))
    monkeypatch.setattr(config_module, "_default_run_id", lambda _name: next(generated))
    first = resolve_config(config_path, project_root=tmp_path)
    initialize_run(first, wall_time=lambda: 2.0)
    second = resolve_config(config_path, project_root=tmp_path)

    recovered = initialize_run(second)

    assert recovered["recovered"] is True
    assert recovered["run_id"] == "first-generated"
    assert second.config.run.run_id == "second-generated"


def test_concurrent_initializers_publish_one_root_and_validate_the_winner(
    tmp_path: Path,
) -> None:
    """Only one sibling rename wins while the loser accepts the complete winner."""

    resolved = _resolved(tmp_path, "concurrent")
    both_ready = threading.Barrier(2)

    def synchronize(point: str) -> None:
        """Hold both complete staging roots immediately before rename."""

        if point == "before_publish":
            both_ready.wait(timeout=10.0)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(
                initialize_run,
                resolved,
                fault_hook=synchronize,
                wall_time=lambda: 42.0,
            )
            for _index in range(2)
        ]
        results = [future.result(timeout=30.0) for future in futures]

    assert sorted(result["recovered"] for result in results) == [False, True]
    assert {result["created_at"] for result in results} == {42.0}
    validate_run_root(str(resolved.config.run.shared_root), expected=resolved)


def test_existing_incomplete_or_semantically_different_root_is_never_overwritten(
    tmp_path: Path,
) -> None:
    """Existing names fail closed unless every current initialization fact agrees."""

    incomplete = _resolved(tmp_path / "incomplete", "run")
    incomplete_root = Path(str(incomplete.config.run.shared_root))
    incomplete_root.mkdir(parents=True)
    with pytest.raises((FileNotFoundError, RuntimeError)):
        initialize_run(incomplete)

    complete = _resolved(tmp_path / "different", "run")
    initialize_run(complete, wall_time=lambda: 1.0)
    complete.config.training.inner_steps += 1
    with pytest.raises(FileExistsError, match="different explicit config semantics"):
        initialize_run(complete)


def test_existing_final_root_symlink_is_rejected(tmp_path: Path) -> None:
    """Initialization must never follow a substituted final-root directory entry."""

    resolved = _resolved(tmp_path, "symlink-root")
    target = tmp_path / "unexpected-target"
    target.mkdir()
    Path(str(resolved.config.run.shared_root)).symlink_to(target, target_is_directory=True)

    with pytest.raises((ValueError, RuntimeError)):
        initialize_run(resolved)


def test_existing_root_with_extra_authority_object_is_rejected(tmp_path: Path) -> None:
    """A fifth table cannot be accepted merely because the four initial rows remain readable."""

    resolved = _resolved(tmp_path, "schema-drift")
    initialize_run(resolved, wall_time=lambda: 3.0)
    paths = RunPaths(Path(str(resolved.config.run.shared_root)))
    connection = sqlite3.connect(paths.sqlite_db)
    try:
        connection.execute("CREATE TABLE forbidden_extra(value INTEGER)")
    finally:
        connection.close()

    with pytest.raises(RuntimeError, match="DDL does not match"):
        initialize_run(resolved)
