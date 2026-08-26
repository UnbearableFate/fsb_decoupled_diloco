"""Verify atomic run publication and the single completion-marker identity."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fs_diloco.core.config import resolve_config
from fs_diloco.core.run_descriptor import load_run_descriptor
from fs_diloco.storage.paths import RunPaths
from fs_diloco.storage.run_initializer import validate_completed_run
from fs_diloco.tools.init_run import initialize_run

MODEL_COMMIT = "a" * 40
TOKENIZER_COMMIT = "b" * 40
DATASET_COMMIT = "c" * 40
ROOT = Path(__file__).resolve().parents[2]


class InjectedCrash(RuntimeError):
    """Represent one intentional run-publication crash boundary."""


def _config(tmp_path: Path, name: str = "run"):
    """Resolve one current config into a fresh temporary run root."""

    shared = resolve_config(
        ROOT / "configs/full_protocol.yaml",
        project_root=tmp_path,
        run_id=name,
        shared_root=str(tmp_path / name),
    )
    shared.model.revision = MODEL_COMMIT
    shared.model.tokenizer_revision = TOKENIZER_COMMIT
    shared.data.revision = DATASET_COMMIT
    return shared


def test_fresh_run_uses_one_completion_marker_identity(tmp_path: Path) -> None:
    """A published run binds descriptor and config digests only in ``.complete``."""

    config = _config(tmp_path, "single-identity")
    result = initialize_run(config)
    run_root = Path(config.run.shared_root)
    marker = json.loads((run_root / ".complete").read_text(encoding="utf-8"))
    descriptor = json.loads(
        (run_root / "control/run_descriptor.json").read_text(encoding="utf-8")
    )

    assert result["recovered"] is False
    assert set(marker) == {
        "logical_root",
        "run_id",
        "descriptor_sha256",
    }
    assert set(descriptor) == {
        "bootstrap_slots",
        "created_at",
        "dataset_identity",
        "resolved_config_path",
        "resolved_config_sha256",
        "run_id",
        "shared_root",
        "stream_pool_size",
    }
    assert validate_completed_run(run_root) == marker


def test_completed_replay_binds_the_resolved_config(tmp_path: Path) -> None:
    """Reopening an existing run accepts only the same complete config identity."""

    config = _config(tmp_path, "completed-config")
    initialize_run(config)

    assert initialize_run(config)["recovered"] is True
    config.training.inner_steps += 1
    with pytest.raises(FileExistsError, match="full config identity"):
        initialize_run(config)


def test_prepublish_failure_never_exposes_a_partial_run(tmp_path: Path) -> None:
    """A failure before the directory rename leaves the final run root absent."""

    config = _config(tmp_path, "prepublish")

    def crash(point: str) -> None:
        """Interrupt immediately before the staging directory is published."""

        if point == "before_publish":
            raise InjectedCrash(point)

    with pytest.raises(InjectedCrash, match="before_publish"):
        initialize_run(config, fault_hook=crash)
    assert not Path(config.run.shared_root).exists()

    initialize_run(config)
    assert load_run_descriptor(config.run.shared_root).descriptor["run_id"] == config.run.run_id


def test_postpublish_failure_is_recoverable_as_a_completed_run(tmp_path: Path) -> None:
    """A failure after rename leaves a valid run that a replay can reopen."""

    config = _config(tmp_path, "postpublish")

    def crash(point: str) -> None:
        """Interrupt immediately after the final directory rename is durable."""

        if point == "after_publish":
            raise InjectedCrash(point)

    with pytest.raises(InjectedCrash, match="after_publish"):
        initialize_run(config, fault_hook=crash)
    load_run_descriptor(config.run.shared_root)
    assert initialize_run(config)["recovered"] is True


def test_actor_loader_reads_completion_marker_descriptor_digest(tmp_path: Path) -> None:
    """Actors derive descriptor identity from the run-local completion marker."""

    config = _config(tmp_path, "actor-digest")
    initialize_run(config)
    paths = RunPaths(Path(config.run.shared_root))
    marker = json.loads(paths.run_complete_file.read_text(encoding="utf-8"))

    loaded = load_run_descriptor(paths.shared_root)
    assert loaded.descriptor["descriptor_sha256"] == marker["descriptor_sha256"]


def test_descriptor_tampering_is_rejected_by_the_completion_marker(tmp_path: Path) -> None:
    """Changing the descriptor after publication invalidates the sole marker binding."""

    config = _config(tmp_path, "tampered-descriptor")
    initialize_run(config)
    paths = RunPaths(Path(config.run.shared_root))
    paths.run_descriptor_json.chmod(0o644)
    descriptor = json.loads(paths.run_descriptor_json.read_text(encoding="utf-8"))
    descriptor["run_id"] = "different-run"
    paths.run_descriptor_json.write_text(json.dumps(descriptor), encoding="utf-8")

    with pytest.raises(RuntimeError, match="complete marker"):
        load_run_descriptor(paths.shared_root)
