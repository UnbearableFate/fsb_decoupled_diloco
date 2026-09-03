"""Verify the sole current resolved configuration contract."""

from __future__ import annotations

import dataclasses
import math
from pathlib import Path

import pytest
import yaml

from fs_diloco.core.config import Config, config_to_dict, load_config, resolve_config


ROOT = Path(__file__).resolve().parents[1]
CONFIGS = tuple(
    path
    for path in sorted((ROOT / "configs").rglob("*.yaml"))
    if "evaluation" not in path.parts
)


def synthetic_config() -> Config:
    """Return one local config that needs no remote data or model resolution."""

    config = Config()
    config.model.name_or_path = "synthetic-tiny"
    config.data.dataset_name = "synthetic"
    return config


@pytest.mark.parametrize("path", CONFIGS, ids=lambda path: path.name)
def test_repository_configs_use_the_current_strict_schema(path: Path) -> None:
    """Tracked runtime configs must parse without any removed field."""

    config = load_config(path)
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))

    assert set(payload) <= {field.name for field in dataclasses.fields(Config)}
    assert 1 <= config.sync.quorum_min <= config.membership.stream_pool_size


def test_algorithm_defaults_match_the_current_design() -> None:
    """The version horizon, cycle size, and independent waits must not drift."""

    config = Config()

    assert config.sync.stop_after_outer_steps == 25
    assert config.training.inner_steps == 100
    assert config.learner.inner_cycle_poll_interval_steps == 100
    assert config.learner.local_continue_poll_interval == 3
    assert config.learner.post_publish_latest_wait_seconds == 2.0
    assert config.learner.final_wait_poll_seconds == 2.0
    assert config.wandb.enabled is False
    assert config.learner.debug_enabled is False
    assert config.syncer.debug_enabled is False
    assert config.wandb.mode == "offline"
    assert config.validation.enabled is False


@pytest.mark.parametrize("actor", ["learner", "syncer"])
def test_actor_debug_switches_reject_non_boolean_values(actor: str) -> None:
    """Each actor-owned debug gate must reject truthy scalar aliases."""

    config = synthetic_config()
    setattr(getattr(config, actor), "debug_enabled", 1)

    with pytest.raises(ValueError, match=rf"{actor}\.debug_enabled must be a boolean"):
        config.validate()


def test_structural_validation_reports_the_canonical_field_path() -> None:
    """Structural failures must identify the caller-facing config field without a root prefix."""

    config = synthetic_config()
    config.training.inner_steps = True

    with pytest.raises(ValueError, match=r"^training\.inner_steps must be an integer$"):
        config.validate()


@pytest.mark.parametrize("field_path", ["sync.stop_after_outer_steps", "training.inner_steps"])
@pytest.mark.parametrize("value", [0, -1])
def test_global_and_inner_horizons_must_be_positive_integers(
    field_path: str,
    value: int,
) -> None:
    """Neither protocol horizon may admit a zero-length or negative run."""

    config = synthetic_config()
    section, field_name = field_path.split(".")
    setattr(getattr(config, section), field_name, value)

    with pytest.raises(ValueError, match=field_name):
        config.validate()


@pytest.mark.parametrize("value", [0.0, -1.0, math.inf, math.nan])
def test_final_wait_poll_must_be_finite_and_positive(value: float) -> None:
    """FINAL_WAIT needs a real positive sleep independent of publication waiting."""

    config = synthetic_config()
    config.learner.final_wait_poll_seconds = value

    with pytest.raises(ValueError, match="final_wait_poll_seconds"):
        config.validate()


@pytest.mark.parametrize("value", [-1.0, -math.inf, math.inf, math.nan])
def test_post_publish_wait_must_be_finite_and_nonnegative(value: float) -> None:
    """The one post-publication wait permits zero but rejects invalid durations."""

    config = synthetic_config()
    config.learner.post_publish_latest_wait_seconds = value

    with pytest.raises(ValueError, match="post_publish_latest_wait_seconds"):
        config.validate()


def test_wait_fields_parse_independently(tmp_path: Path) -> None:
    """The fixed post-publish wait and FINAL_WAIT cadence must never alias each other."""

    path = tmp_path / "config.yaml"
    path.write_text(
        "learner:\n  post_publish_latest_wait_seconds: 0.0\n  final_wait_poll_seconds: 7.0\n",
        encoding="utf-8",
    )

    config = load_config(path)

    assert config.learner.post_publish_latest_wait_seconds == 0.0
    assert config.learner.final_wait_poll_seconds == 7.0


def test_unknown_config_keys_are_rejected(tmp_path: Path) -> None:
    """The current schema must reject an unsupported option instead of ignoring it."""

    path = tmp_path / "config.yaml"
    path.write_text(
        yaml.safe_dump({"membership": {"unsupported_option": 1}}, sort_keys=False),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="unsupported_option"):
        load_config(path)


def test_synthetic_resolution_keeps_data_artifact_null(tmp_path: Path) -> None:
    """Synthetic training must not invent an unused external data artifact."""

    path = tmp_path / "input.yaml"
    path.write_text("data:\n  dataset_name: synthetic\n", encoding="utf-8")

    resolved = resolve_config(
        path,
        run_id="synthetic-run",
        shared_root=str(tmp_path / "run"),
        project_root=tmp_path,
    )

    assert resolved.config.data.preprocessed_artifact_path is None
    assert "data.preprocessed_artifact_path" not in resolved.inferred_parameters


def test_real_data_default_path_is_by_run_and_records_its_source(tmp_path: Path) -> None:
    """A missing real-data path must resolve by run without digest-based identity."""

    path = tmp_path / "input.yaml"
    path.write_text("data:\n  dataset_name: org/data\n", encoding="utf-8")

    resolved = resolve_config(
        path,
        run_id="real-run",
        shared_root=str(tmp_path / "run"),
        project_root=tmp_path,
    )
    expected = (
        tmp_path / ".cache/fs_diloco/data/preprocessed_blocks/by-run/real-run/input_ids.safetensors"
    )

    assert resolved.config.data.preprocessed_artifact_path == str(expected)
    assert resolved.inferred_parameters["data.preprocessed_artifact_path"] == {
        "value": str(expected),
        "source": (
            "default:data.cache_dir/preprocessed_blocks/by-run/run.run_id/input_ids.safetensors"
        ),
    }


def test_explicit_real_data_path_is_canonicalized_once(tmp_path: Path) -> None:
    """An explicit reusable artifact becomes one absolute canonical config value."""

    path = tmp_path / "input.yaml"
    path.write_text(
        "data:\n"
        "  dataset_name: org/data\n"
        "  preprocessed_artifact_path: shared/input_ids.safetensors\n",
        encoding="utf-8",
    )

    resolved = resolve_config(path, project_root=tmp_path, run_id="explicit")

    assert resolved.config.data.preprocessed_artifact_path == str(
        tmp_path / "shared/input_ids.safetensors"
    )
    assert resolved.inferred_parameters["data.preprocessed_artifact_path"]["source"] == (
        "path-normalization:project_root"
    )


def test_resolution_records_only_derived_runtime_values(tmp_path: Path) -> None:
    """Ordinary schema defaults stay in config.yaml and out of run provenance."""

    path = tmp_path / "input.yaml"
    path.write_text("run:\n  name: provenance\n", encoding="utf-8")

    resolved = resolve_config(path, project_root=tmp_path, run_id="explicit-id")

    assert set(resolved.inferred_parameters) == {"run.shared_root", "data.cache_dir"}
    assert resolved.config.run.shared_root == str(tmp_path / "runs/fs_diloco/explicit-id")
    assert "sync.stop_after_outer_steps" not in resolved.inferred_parameters


def test_resolution_rejects_symlinked_runtime_paths(tmp_path: Path) -> None:
    """Canonical shared input roots cannot be redirected through a symlink component."""

    target = tmp_path / "target"
    target.mkdir()
    (tmp_path / "link").symlink_to(target, target_is_directory=True)
    path = tmp_path / "input.yaml"
    path.write_text("data:\n  cache_dir: link\n", encoding="utf-8")

    with pytest.raises(
        ValueError,
        match="data.cache_dir must not contain symbolic-link path components",
    ):
        resolve_config(path, project_root=tmp_path, run_id="symlink")


def test_config_serialization_contains_only_the_current_learner_fields() -> None:
    """Canonical snapshots must expose one current spelling per Learner concept."""

    learner = config_to_dict(Config())["learner"]

    assert set(learner) == {
        "debug_enabled",
        "inner_cycle_poll_interval_steps",
        "local_continue_poll_interval",
        "global_adoption_strategy",
        "post_publish_latest_wait_seconds",
        "final_wait_poll_seconds",
    }


def test_enabled_validation_resolution_fixes_independent_limits_and_path(tmp_path: Path) -> None:
    """Validation defaults must resolve once without aliasing the training artifact."""

    path = tmp_path / "input.yaml"
    path.write_text(
        "data:\n  dataset_name: organization/train\n"
        "syncer:\n  device: cuda\n"
        "training:\n  inner_steps: 7\n  micro_batch_size: 3\n"
        "validation:\n  enabled: true\n",
        encoding="utf-8",
    )

    resolved = resolve_config(path, project_root=tmp_path, run_id="validation-run")
    validation = resolved.config.validation

    assert validation.val_batch_size == 3
    assert validation.max_val_batches == 3
    assert validation.preprocessed_artifact_path == str(
        tmp_path / ".cache/fs_diloco/data/preprocessed_blocks/validation/by-run/validation-run/"
        "input_ids.safetensors"
    )
    assert validation.preprocessed_artifact_path != resolved.config.data.preprocessed_artifact_path
    assert set(resolved.inferred_parameters) >= {
        "validation.val_batch_size",
        "validation.max_val_batches",
        "validation.preprocessed_artifact_path",
    }


@pytest.mark.parametrize("mode", ["disabled", "shared", "dryrun"])
def test_wandb_mode_rejects_every_implicit_or_unsupported_transport(mode: str) -> None:
    """W&B must use only the explicit offline or online contract without fallback modes."""

    config = synthetic_config()
    config.wandb.mode = mode

    with pytest.raises(ValueError, match="wandb.mode"):
        config.validate()


def test_enabled_wandb_rejects_a_reserved_sdk_run_id() -> None:
    """The canonical run identity must remain inside the locked W&B SDK contract."""

    config = synthetic_config()
    config.run.run_id = "invalid:wandb-id"
    config.wandb.enabled = True

    with pytest.raises(ValueError, match="run.run_id"):
        config.validate()


def test_enabled_validation_requires_the_syncer_gpu_before_run_creation() -> None:
    """Validation may not silently fall back to CPU when the Syncer device is not CUDA."""

    config = synthetic_config()
    config.validation.enabled = True

    with pytest.raises(ValueError, match="syncer.device"):
        config.validate()


def test_enabled_validation_rejects_the_training_dataset_split() -> None:
    """Validation must not alias the configured training examples under another artifact path."""

    config = synthetic_config()
    config.data.dataset_name = "organization/dataset"
    config.data.train_split = "train"
    config.syncer.device = "cuda"
    config.validation.enabled = True
    config.validation.dataset_name = "organization/dataset"
    config.validation.dataset_config_name = config.data.dataset_config_name
    config.validation.revision = config.data.revision
    config.validation.split = "train"

    with pytest.raises(ValueError, match="training split"):
        config.validate()


@pytest.mark.parametrize(
    ("ttl", "interval"),
    [(0.0, 30.0), (900.0, 0.0), (59.0, 30.0)],
)
def test_disabled_scaling_still_validates_shared_pending_launch_times(
    ttl: float,
    interval: float,
) -> None:
    """Bootstrap and reconciliation consume their time policy even without scale-out."""

    config = synthetic_config()
    config.scaling.enabled = False
    config.scaling.launch_request_ttl_seconds = ttl
    config.scaling.scheduler_reconcile_interval_seconds = interval

    with pytest.raises(ValueError, match="scaling"):
        config.validate()


def test_pending_launch_time_ratio_accepts_its_exact_shared_boundary() -> None:
    """A TTL equal to two reconciliation intervals is the valid closed boundary."""

    config = synthetic_config()
    config.scaling.enabled = False
    config.scaling.launch_request_ttl_seconds = 60.0
    config.scaling.scheduler_reconcile_interval_seconds = 30.0

    config.validate()
