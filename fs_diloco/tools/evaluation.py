"""Prepare explicit training runs, execute lm-eval, and publish result CSVs."""

from __future__ import annotations

import argparse
import csv
import dataclasses
import importlib.metadata
import io
import json
import math
import os
import shutil
import subprocess
import sys
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, Sequence

import yaml

from torch_ddp_baselines.artifacts import BaselineRunPaths, safe_read_json
from torch_ddp_baselines.health import evaluate_health

from ..modeling.hf_model import load_causal_lm, load_tokenizer
from ..modeling.param_index import build_param_index
from ..storage.authority import AnalysisAuthority
from ..storage.run_initializer import load_runtime_run
from ..storage.tensor_codec import load_global_weights_into_model

HARNESS_VERSION = "0.4.12"
TRAINING_SYSTEMS = {"fs_diloco", "ddp", "periodic_average"}
OPTIMIZERS = {"adamw", "muon"}
EVAL_CONFIG_KEYS = {
    "apply_chat_template",
    "batch_size",
    "cache_requests",
    "device",
    "gen_kwargs",
    "include_path",
    "log_samples",
    "metadata",
    "model",
    "model_args",
    "num_fewshot",
    "output_path",
    "seed",
    "tasks",
    "use_cache",
}
CSV_FIELDS = (
    "model_id",
    "model_revision",
    "tokenizer_revision",
    "dataset_id",
    "dataset_subset",
    "dataset_revision",
    "training_date",
    "training_system",
    "optimizer",
    "run_id",
    "training_seed",
    "training_created_at",
    "checkpoint_path",
    "eval_suite",
    "eval_config_id",
    "task",
    "metric",
    "filter",
    "num_fewshot",
    "value",
    "metric_stderr",
    "sample_count",
    "harness_version",
    "eval_created_at",
    "raw_result_path",
)
ROW_IDENTITY_FIELDS = (
    "model_id",
    "model_revision",
    "dataset_id",
    "dataset_subset",
    "dataset_revision",
    "training_date",
    "training_system",
    "run_id",
    "eval_suite",
    "eval_config_id",
    "task",
    "metric",
    "filter",
    "num_fewshot",
)


@dataclass(frozen=True)
class TrainingRun:
    """Hold validated training identity and the exact checkpoint used by evaluation."""

    training_system: str  # One supported training implementation.
    optimizer: str  # Resolved local optimizer mode.
    run_id: str  # Immutable run identity from production artifacts.
    source_run_path: str  # Canonical source run directory.
    model_id: str  # Hugging Face model repository identifier.
    model_revision: str  # Immutable model revision from training config.
    tokenizer_revision: str  # Immutable tokenizer revision from training config.
    dataset_id: str  # Hugging Face dataset repository identifier.
    dataset_subset: str | None  # Optional named dataset subset.
    dataset_revision: str  # Immutable dataset revision from training config.
    training_seed: int  # Training seed from resolved training config.
    training_created_at: str  # Production-created UTC RFC 3339 timestamp.
    checkpoint_path: str  # Canonical Hugging Face checkpoint directory.
    global_version: int | None = None  # FS-DiLoCo current global version, if applicable.
    global_weights_path: str | None = None  # FS-DiLoCo current run-relative weights path.


def _utc_timestamp(epoch: float | None = None) -> str:
    """Return one UTC RFC 3339 timestamp without local-time truncation."""

    value = time.time() if epoch is None else epoch
    if not math.isfinite(value):
        raise ValueError("timestamp must be finite")
    return datetime.fromtimestamp(value, UTC).isoformat().replace("+00:00", "Z")


def _read_json(path: Path) -> Any:
    """Read one regular non-symlink JSON file."""

    if path.is_symlink() or not path.is_file():
        raise ValueError(f"JSON input is missing or unsafe: {path}")
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _publish_text(path: Path, text: str) -> None:
    """Atomically create one file without replacing an existing artifact."""

    path = path.resolve(strict=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.parent / f".{path.name}.{uuid.uuid4().hex}.tmp"
    try:
        with temporary.open("x", encoding="utf-8", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temporary, path)
        descriptor = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    finally:
        temporary.unlink(missing_ok=True)


def _publish_json(path: Path, payload: Any) -> None:
    """Create one stable human-readable JSON artifact."""

    _publish_text(path, json.dumps(payload, indent=2, sort_keys=True) + "\n")


def _canonical_relative(value: str, label: str) -> PurePosixPath:
    """Validate one canonical non-empty POSIX relative path."""

    relative = PurePosixPath(value)
    if (
        not value
        or relative.is_absolute()
        or "\\" in value
        or relative.as_posix() != value
        or any(part in {"", ".", ".."} for part in relative.parts)
    ):
        raise ValueError(f"{label} must be a canonical POSIX relative path")
    return relative


def _resolve_beneath(root: Path, relative_value: str, label: str) -> Path:
    """Resolve an explicit manifest path and reject escape or symlink aliases."""

    relative = _canonical_relative(relative_value, label)
    candidate = root.joinpath(*relative.parts)
    if candidate.is_symlink() or not candidate.is_dir():
        raise ValueError(f"{label} is missing or unsafe: {candidate}")
    resolved = candidate.resolve()
    resolved.relative_to(root)
    if resolved != candidate:
        raise ValueError(f"{label} contains a symlinked path component")
    return resolved


def _training_metadata(
    *,
    training_system: str,
    optimizer: str,
    run_id: str,
    run_root: Path,
    config: dict[str, Any],
    created_at: float,
    checkpoint: Path,
    global_version: int | None = None,
    global_weights_path: str | None = None,
) -> TrainingRun:
    """Normalize shared metadata from one resolved training configuration."""

    model = config.get("model")
    data = config.get("data")
    training = config.get("training")
    if not all(isinstance(section, dict) for section in (model, data, training)):
        raise ValueError("resolved training config lacks model, data, or training mappings")
    assert isinstance(model, dict)
    assert isinstance(data, dict)
    assert isinstance(training, dict)
    required = {
        "model_id": model.get("name_or_path"),
        "model_revision": model.get("revision"),
        "tokenizer_revision": model.get("tokenizer_revision") or model.get("revision"),
        "dataset_id": data.get("dataset_name"),
        "dataset_revision": data.get("revision"),
    }
    if any(not isinstance(value, str) or not value for value in required.values()):
        raise ValueError("resolved training config has incomplete model or dataset identity")
    seed = training.get("seed")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("resolved training config has no integer training seed")
    subset = data.get("dataset_config_name")
    if subset is not None and not isinstance(subset, str):
        raise ValueError("dataset subset must be a string or null")
    if training_system not in TRAINING_SYSTEMS or optimizer not in OPTIMIZERS:
        raise ValueError("training system or optimizer is outside the result vocabulary")
    if checkpoint.is_symlink() or not checkpoint.is_dir() or checkpoint.resolve() != checkpoint:
        raise ValueError(f"checkpoint is missing or unsafe: {checkpoint}")
    return TrainingRun(
        training_system=training_system,
        optimizer=optimizer,
        run_id=run_id,
        source_run_path=str(run_root),
        model_id=str(required["model_id"]),
        model_revision=str(required["model_revision"]),
        tokenizer_revision=str(required["tokenizer_revision"]),
        dataset_id=str(required["dataset_id"]),
        dataset_subset=subset,
        dataset_revision=str(required["dataset_revision"]),
        training_seed=seed,
        training_created_at=_utc_timestamp(created_at),
        checkpoint_path=str(checkpoint),
        global_version=global_version,
        global_weights_path=global_weights_path,
    )


def _read_yaml_mapping(path: Path) -> dict[str, Any]:
    """Read one regular YAML mapping without accepting unsafe aliases."""

    if path.is_symlink() or not path.is_file():
        raise ValueError(f"YAML input is missing or unsafe: {path}")
    with path.open("r", encoding="utf-8") as handle:
        payload = yaml.safe_load(handle)
    if not isinstance(payload, dict):
        raise ValueError(f"YAML input must contain a mapping: {path}")
    return payload


def _baseline_optimizer(config: dict[str, Any]) -> str:
    """Read the current optimizer name or the selected old AdamW-only schema."""

    optimizer = config.get("optimizer")
    if not isinstance(optimizer, dict):
        raise ValueError("baseline resolved config lacks optimizer mapping")
    name = optimizer.get("name")
    if name is None:
        old_fields = {"lr", "betas", "eps", "weight_decay", "warmup_steps", "min_lr_ratio"}
        if set(optimizer) != old_fields:
            raise ValueError("baseline optimizer identity is absent from an unknown schema")
        return "adamw"
    if name not in OPTIMIZERS:
        raise ValueError(f"unsupported baseline optimizer: {name!r}")
    return str(name)


def _resolve_baseline(entry: dict[str, Any], run_root: Path) -> TrainingRun:
    """Validate one completed baseline with its production health reader."""

    training_system = str(entry["training_system"])
    paths = BaselineRunPaths(run_root)
    manifest = safe_read_json(paths.manifest)
    summary = safe_read_json(paths.summary)
    if manifest is None or summary is None:
        raise ValueError("baseline manifest or summary is invalid")
    if (
        manifest.get("run_id") != entry["run_id"]
        or manifest.get("run_root") != str(run_root)
        or manifest.get("mode") != training_system
        or summary.get("run_id") != entry["run_id"]
    ):
        raise ValueError("baseline run identity does not match the input manifest")
    health = evaluate_health(run_root, mode=training_system)
    if not health["passed"]:
        raise ValueError(f"baseline production health failed: {health['failures']}")
    created_at = manifest.get("created_at")
    if isinstance(created_at, bool) or not isinstance(created_at, (int, float)):
        raise ValueError("baseline manifest created_at is invalid")
    config = _read_yaml_mapping(paths.resolved_config)
    return _training_metadata(
        training_system=training_system,
        optimizer=_baseline_optimizer(config),
        run_id=str(entry["run_id"]),
        run_root=run_root,
        config=config,
        created_at=float(created_at),
        checkpoint=paths.final_checkpoint.resolve(),
    )


def _resolve_fs(entry: dict[str, Any], run_root: Path) -> tuple[TrainingRun, Any, Any]:
    """Validate one finalized FS-DiLoCo run and return its current global pointer."""

    runtime = load_runtime_run(run_root)
    with AnalysisAuthority(
        runtime.paths.sqlite_db,
        busy_timeout_ms=runtime.config.leader.business_busy_timeout_ms,
    ) as authority:
        snapshot = authority.snapshot()
    state = snapshot.run_state
    global_model = snapshot.global_model
    if runtime.run_record["run_id"] != entry["run_id"] or state.run_id != entry["run_id"]:
        raise ValueError("FS-DiLoCo run identity does not match the input manifest")
    if (
        state.phase != "finalized"
        or global_model.version != runtime.config.sync.stop_after_outer_steps
    ):
        raise ValueError("FS-DiLoCo run is not finalized at its configured horizon")
    if state.created_at is None or not math.isfinite(state.created_at):
        raise ValueError("FS-DiLoCo production created_at is invalid")
    config = _read_yaml_mapping(runtime.paths.config_yaml)
    metadata = _training_metadata(
        training_system="fs_diloco",
        optimizer=runtime.config.inner_optimizer.name,
        run_id=str(entry["run_id"]),
        run_root=run_root,
        config=config,
        created_at=state.created_at,
        checkpoint=run_root,
        global_version=global_model.version,
        global_weights_path=global_model.weight_relative_path,
    )
    return metadata, runtime, global_model


def export_fs_checkpoint(runtime: Any, global_model: Any, output: Path) -> Path:
    """Export the sole finalized current global to an independent HF checkpoint."""

    source_root = runtime.paths.shared_root.resolve()
    output = output.resolve(strict=False)
    if output == source_root or source_root in output.parents:
        raise ValueError("export checkpoint must be outside the source run")
    if output.exists():
        raise FileExistsError(f"refusing to overwrite checkpoint export: {output}")
    model_config = runtime.config.model
    model = load_causal_lm(model_config)
    param_index = build_param_index(model, model_name_or_path=model_config.name_or_path)
    load_global_weights_into_model(
        source_root,
        global_model.weight_relative_path,
        model,
        param_index,
    )
    tokenizer = load_tokenizer(model_config)
    output.mkdir(parents=True)
    try:
        export_model = getattr(model, "_orig_mod", model)
        export_model.save_pretrained(output, safe_serialization=True)
        tokenizer.save_pretrained(output)
        _publish_json(
            output / "fs_diloco_export.json",
            {
                "created_at": _utc_timestamp(),
                "run_id": runtime.run_record["run_id"],
                "source_run_path": str(source_root),
                "global_version": global_model.version,
                "global_weights_path": global_model.weight_relative_path,
            },
        )
    except BaseException:
        shutil.rmtree(output, ignore_errors=True)
        raise
    return output.resolve()


def prepare_runs(input_manifest: Path, export_root: Path, output: Path) -> dict[str, Any]:
    """Resolve an explicit manifest, export FS inputs, and record every exclusion."""

    payload = _read_json(input_manifest.resolve())
    if not isinstance(payload, dict) or set(payload) != {"schema_version", "runs_root", "runs"}:
        raise ValueError("input manifest fields are invalid")
    if payload["schema_version"] != 1 or not isinstance(payload["runs"], list):
        raise ValueError("input manifest schema is invalid")
    runs_root_value = payload["runs_root"]
    if not isinstance(runs_root_value, str):
        raise ValueError("runs_root must be an absolute path")
    runs_root = Path(runs_root_value)
    if not runs_root.is_absolute() or runs_root.is_symlink() or not runs_root.is_dir():
        raise ValueError("runs_root must be an existing real absolute directory")
    runs_root = runs_root.resolve()
    entries = payload["runs"]
    duplicate_keys: set[tuple[str, str]] = set()
    seen_keys: set[tuple[str, str]] = set()
    duplicate_paths: set[str] = set()
    seen_paths: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        key = (str(entry.get("training_system")), str(entry.get("run_id")))
        path = str(entry.get("run_path"))
        if key in seen_keys:
            duplicate_keys.add(key)
        seen_keys.add(key)
        if path in seen_paths:
            duplicate_paths.add(path)
        seen_paths.add(path)

    accepted: list[dict[str, Any]] = []
    exclusions: list[dict[str, Any]] = []
    for index, entry in enumerate(entries):
        try:
            if not isinstance(entry, dict) or set(entry) != {
                "training_system",
                "run_id",
                "run_path",
            }:
                raise ValueError("run entry fields are invalid")
            training_system = entry["training_system"]
            run_id = entry["run_id"]
            run_path = entry["run_path"]
            if training_system not in TRAINING_SYSTEMS:
                raise ValueError("training_system is unsupported")
            if not isinstance(run_id, str) or not run_id or "/" in run_id or "\\" in run_id:
                raise ValueError("run_id is invalid")
            if not isinstance(run_path, str):
                raise ValueError("run_path is invalid")
            if (training_system, run_id) in duplicate_keys or run_path in duplicate_paths:
                raise ValueError("duplicate run identity or source path")
            run_root = _resolve_beneath(runs_root, run_path, "run_path")
            if training_system == "fs_diloco":
                metadata, runtime, global_model = _resolve_fs(entry, run_root)
                checkpoint = export_fs_checkpoint(
                    runtime,
                    global_model,
                    export_root.resolve(strict=False) / training_system / run_id,
                )
                metadata = dataclasses.replace(metadata, checkpoint_path=str(checkpoint))
            else:
                metadata = _resolve_baseline(entry, run_root)
            accepted.append(asdict(metadata))
        except Exception as exc:
            exclusions.append(
                {
                    "index": index,
                    "entry": entry,
                    "error_category": type(exc).__name__,
                    "error": str(exc),
                }
            )
    result = {
        "schema_version": 1,
        "created_at": _utc_timestamp(),
        "source_manifest": str(input_manifest.resolve()),
        "runs_root": str(runs_root),
        "runs": accepted,
        "exclusions": exclusions,
    }
    _publish_json(output.resolve(strict=False), result)
    return result


def _load_prepared_run(path: Path, training_system: str, run_id: str) -> TrainingRun:
    """Select one exact validated run from a prepared manifest."""

    payload = _read_json(path.resolve())
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("prepared manifest schema is invalid")
    matches = [
        entry
        for entry in payload.get("runs", [])
        if isinstance(entry, dict)
        and entry.get("training_system") == training_system
        and entry.get("run_id") == run_id
    ]
    if len(matches) != 1:
        raise ValueError("prepared manifest must contain exactly one requested run")
    try:
        run = TrainingRun(**matches[0])
    except TypeError as exc:
        raise ValueError("prepared run fields are invalid") from exc
    checkpoint = Path(run.checkpoint_path)
    if checkpoint.is_symlink() or not checkpoint.is_dir() or checkpoint.resolve() != checkpoint:
        raise ValueError("prepared checkpoint is missing or unsafe")
    return run


def _resolve_eval_config(
    config_path: Path,
    checkpoint: Path,
    output_package: Path,
    overrides: Sequence[str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Apply official top-level overrides and inject run-owned paths."""

    config = _read_yaml_mapping(config_path.resolve())
    unknown = sorted(set(config) - EVAL_CONFIG_KEYS)
    if unknown:
        raise ValueError(f"evaluation config has unsupported top-level keys: {unknown}")
    applied: dict[str, Any] = {}
    for override in overrides:
        key, separator, raw_value = override.partition("=")
        if not separator or key not in EVAL_CONFIG_KEYS:
            raise ValueError(f"invalid evaluation override: {override!r}")
        if key in {"model_args", "output_path"}:
            raise ValueError(f"evaluation override is resolver-owned: {key}")
        value = yaml.safe_load(raw_value)
        config[key] = value
        applied[key] = value
    required = EVAL_CONFIG_KEYS
    missing = sorted(required - set(config))
    if missing:
        raise ValueError(f"evaluation config lacks required keys: {missing}")
    if config.get("limit") is not None:
        raise ValueError("formal evaluation must not use limit")
    if config["model"] != "hf" or not isinstance(config["model_args"], dict):
        raise ValueError("current evaluation inputs require the official hf model adapter")
    tasks = config["tasks"]
    if not isinstance(tasks, list) or not tasks or any(not isinstance(task, str) for task in tasks):
        raise ValueError("evaluation tasks must be a non-empty string list")
    fewshot = config["num_fewshot"]
    if isinstance(fewshot, bool) or not isinstance(fewshot, int) or fewshot < 0:
        raise ValueError("num_fewshot must be a nonnegative integer")
    metadata = config["metadata"]
    if not isinstance(metadata, dict) or any(
        not isinstance(metadata.get(key), str) or not metadata[key]
        for key in ("eval_suite", "eval_config_id")
    ):
        raise ValueError("metadata must define eval_suite and eval_config_id")
    config["model_args"] = {**config["model_args"], "pretrained": str(checkpoint)}
    config["output_path"] = str((output_package / "raw").resolve(strict=False))
    include_path = config["include_path"]
    if include_path is not None:
        include = Path(include_path)
        if not include.is_absolute():
            include = config_path.resolve().parent / include
        config["include_path"] = str(include.resolve())
    return config, applied


def _harness_version() -> str:
    """Return and enforce the exact installed lm-eval distribution version."""

    version = importlib.metadata.version("lm_eval")
    if version != HARNESS_VERSION:
        raise RuntimeError(f"lm-eval version {version} does not match required {HARNESS_VERSION}")
    return version


def run_evaluation(
    prepared_manifest: Path,
    training_system: str,
    run_id: str,
    config_path: Path,
    output_package: Path,
    overrides: Sequence[str] = (),
    *,
    prepare_only: bool = False,
) -> dict[str, Any]:
    """Resolve or execute one official YAML evaluation and retain its evidence."""

    run = _load_prepared_run(prepared_manifest, training_system, run_id)
    output_package = output_package.resolve(strict=False)
    output_package.mkdir(parents=True)
    resolved, applied = _resolve_eval_config(
        config_path,
        Path(run.checkpoint_path),
        output_package,
        overrides,
    )
    version = _harness_version()
    resolved_path = output_package / "resolved.yaml"
    _publish_text(resolved_path, yaml.safe_dump(resolved, sort_keys=False))
    from lm_eval.config.evaluate_config import EvaluatorConfig

    official_config = EvaluatorConfig.from_config(resolved_path)
    if not isinstance(official_config.cache_requests, dict):
        raise ValueError("cache_requests must use the official YAML mapping form")
    executable = Path(sys.executable).with_name("lm-eval")
    if not executable.is_file() or not os.access(executable, os.X_OK):
        raise RuntimeError(f"lm-eval executable is unavailable beside Python: {executable}")
    command = [str(executable), "run", "--config", str(resolved_path)]
    cache_path = output_package / "request-cache"
    _publish_json(
        output_package / "resolved-record.json",
        {
            "created_at": _utc_timestamp(),
            "source_config": str(config_path.resolve()),
            "prepared_manifest": str(prepared_manifest.resolve()),
            "training_run": asdict(run),
            "cli_overrides": applied,
            "command": command,
            "environment": {"LM_HARNESS_CACHE_PATH": str(cache_path)},
            "resolved_config": resolved,
        },
    )
    if prepare_only:
        result = {
            "schema_version": 1,
            "status": "PREPARED",
            "created_at": _utc_timestamp(),
            "training_system": training_system,
            "run_id": run_id,
            "checkpoint_path": run.checkpoint_path,
            "harness_version": version,
            "resolved_config_path": resolved_path.relative_to(output_package).as_posix(),
        }
        _publish_json(output_package / "preflight.json", result)
        return result
    environment = os.environ.copy()
    environment["LM_HARNESS_CACHE_PATH"] = str(cache_path)
    with (
        (output_package / "stdout.log").open("x", encoding="utf-8") as stdout,
        (output_package / "stderr.log").open("x", encoding="utf-8") as stderr,
    ):
        completed = subprocess.run(
            command,
            cwd=Path.cwd(),
            env=environment,
            stdout=stdout,
            stderr=stderr,
            text=True,
            check=False,
        )
    if completed.returncode != 0:
        _publish_json(
            output_package / "evaluation-failure.json",
            {
                "created_at": _utc_timestamp(),
                "exit_status": completed.returncode,
                "training_system": training_system,
                "run_id": run_id,
            },
        )
        raise RuntimeError(f"lm-eval failed with exit status {completed.returncode}")
    try:
        result_files = sorted((output_package / "raw").rglob("results*.json"))
        if len(result_files) != 1:
            raise RuntimeError(f"lm-eval produced {len(result_files)} result JSON files")
        raw = _read_json(result_files[0])
        if not isinstance(raw, dict) or not all(
            isinstance(raw.get(key), dict) for key in ("results", "configs", "n-shot", "n-samples")
        ):
            raise RuntimeError("lm-eval result JSON lacks task, metric, or sample evidence")
        sample_logs = sorted(
            path.relative_to(output_package).as_posix()
            for path in (output_package / "raw").rglob("*")
            if path.is_file() and path != result_files[0]
        )
        if resolved["log_samples"] and not sample_logs:
            raise RuntimeError("lm-eval did not retain the configured sample logs")
    except Exception as exc:
        _publish_json(
            output_package / "evaluation-failure.json",
            {
                "created_at": _utc_timestamp(),
                "exit_status": completed.returncode,
                "training_system": training_system,
                "run_id": run_id,
                "error_category": type(exc).__name__,
                "error": str(exc),
            },
        )
        raise
    result = {
        "schema_version": 1,
        "status": "PASS",
        "eval_created_at": _utc_timestamp(),
        "training_system": training_system,
        "run_id": run_id,
        "checkpoint_path": run.checkpoint_path,
        "harness_version": version,
        "resolved_config_path": resolved_path.relative_to(output_package).as_posix(),
        "raw_result_path": result_files[0].relative_to(output_package).as_posix(),
        "sample_log_paths": sample_logs,
    }
    _publish_json(output_package / "evaluation.json", result)
    return result


def _finite_number(value: Any, label: str, *, nonnegative: bool = False) -> float:
    """Validate one finite real result value and its optional lower bound."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be numeric")
    number = float(value)
    if not math.isfinite(number) or (nonnegative and number < 0.0):
        raise ValueError(f"{label} is outside its finite range")
    return number


def _metric_rows(
    run: TrainingRun,
    evaluation: dict[str, Any],
    raw: dict[str, Any],
    raw_result_path: str,
    resolved: dict[str, Any],
) -> list[dict[str, Any]]:
    """Convert one harness result into validated long-form metric rows."""

    metadata = resolved.get("metadata")
    if not isinstance(metadata, dict):
        raise ValueError("resolved evaluation metadata is invalid")
    eval_suite = metadata.get("eval_suite")
    eval_config_id = metadata.get("eval_config_id")
    rows: list[dict[str, Any]] = []
    results = raw.get("results")
    nshots = raw.get("n-shot")
    samples = raw.get("n-samples")
    configs = raw.get("configs")
    if not all(isinstance(value, dict) for value in (results, nshots, samples, configs)):
        raise ValueError("harness result sections are invalid")
    assert isinstance(results, dict)
    assert isinstance(nshots, dict)
    assert isinstance(samples, dict)
    assert isinstance(configs, dict)
    for task, metrics in results.items():
        if not isinstance(task, str) or not isinstance(metrics, dict) or task not in configs:
            raise ValueError("harness task result or task config is invalid")
        fewshot = nshots.get(task)
        if isinstance(fewshot, bool) or not isinstance(fewshot, int) or fewshot < 0:
            raise ValueError(f"harness n-shot is invalid for {task}")
        sample_record = samples.get(task)
        if not isinstance(sample_record, dict):
            raise ValueError(f"harness sample count is invalid for {task}")
        sample_count = sample_record.get("effective")
        if isinstance(sample_count, bool) or not isinstance(sample_count, int) or sample_count <= 0:
            raise ValueError(f"harness effective sample count is invalid for {task}")
        for metric_key, value in metrics.items():
            if not isinstance(metric_key, str) or "," not in metric_key:
                continue
            metric, filter_name = metric_key.rsplit(",", 1)
            if metric.endswith("_stderr"):
                continue
            number = _finite_number(value, f"{task}.{metric_key}")
            stderr_value = metrics.get(f"{metric}_stderr,{filter_name}")
            stderr = (
                ""
                if stderr_value is None or stderr_value == "N/A"
                else _finite_number(
                    stderr_value,
                    f"{task}.{metric}_stderr,{filter_name}",
                    nonnegative=True,
                )
            )
            rows.append(
                {
                    "model_id": run.model_id,
                    "model_revision": run.model_revision,
                    "tokenizer_revision": run.tokenizer_revision,
                    "dataset_id": run.dataset_id,
                    "dataset_subset": run.dataset_subset or "",
                    "dataset_revision": run.dataset_revision,
                    "training_date": run.training_created_at[:10],
                    "training_system": run.training_system,
                    "optimizer": run.optimizer,
                    "run_id": run.run_id,
                    "training_seed": run.training_seed,
                    "training_created_at": run.training_created_at,
                    "checkpoint_path": run.checkpoint_path,
                    "eval_suite": eval_suite,
                    "eval_config_id": eval_config_id,
                    "task": task,
                    "metric": metric,
                    "filter": filter_name,
                    "num_fewshot": fewshot,
                    "value": number,
                    "metric_stderr": stderr,
                    "sample_count": sample_count,
                    "harness_version": evaluation["harness_version"],
                    "eval_created_at": evaluation["eval_created_at"],
                    "raw_result_path": raw_result_path,
                }
            )
    if not rows:
        raise ValueError("harness result contains no publishable task metrics")
    return rows


def _deduplicate_rows(rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate equal row identities and reject conflicting measurements."""

    unique: dict[tuple[Any, ...], dict[str, Any]] = {}
    for row in rows:
        identity = tuple(row[field] for field in ROW_IDENTITY_FIELDS)
        previous = unique.get(identity)
        if previous is None:
            unique[identity] = row
        elif previous != row:
            raise ValueError(f"conflicting duplicate CSV row identity: {identity}")
    return sorted(
        unique.values(),
        key=lambda row: tuple(row[field] for field in ROW_IDENTITY_FIELDS),
    )


def summarize_evaluations(
    prepared_manifest: Path,
    evaluations_manifest: Path,
    package_root: Path,
    output: Path,
) -> dict[str, Any]:
    """Publish one create-only stable CSV from explicit evaluation packages."""

    prepared = _read_json(prepared_manifest.resolve())
    listed = _read_json(evaluations_manifest.resolve())
    if not isinstance(prepared, dict) or prepared.get("schema_version") != 1:
        raise ValueError("prepared manifest schema is invalid")
    if (
        not isinstance(listed, dict)
        or set(listed) != {"schema_version", "evaluations"}
        or listed["schema_version"] != 1
        or not isinstance(listed["evaluations"], list)
    ):
        raise ValueError("evaluations manifest schema is invalid")
    runs: dict[tuple[str, str], TrainingRun] = {}
    for item in prepared.get("runs", []):
        run = TrainingRun(**item)
        key = (run.training_system, run.run_id)
        if key in runs:
            raise ValueError(f"prepared manifest contains duplicate run: {key}")
        runs[key] = run
    package_root = package_root.resolve()
    all_rows: list[dict[str, Any]] = []
    seen_evaluations: set[tuple[str, str]] = set()
    for item in listed["evaluations"]:
        if not isinstance(item, dict) or set(item) != {
            "training_system",
            "run_id",
            "package_path",
        }:
            raise ValueError("evaluation entry fields are invalid")
        key = (item["training_system"], item["run_id"])
        if key in seen_evaluations or key not in runs:
            raise ValueError(f"evaluation identity is duplicate or unprepared: {key}")
        seen_evaluations.add(key)
        evaluation_package = _resolve_beneath(
            package_root,
            item["package_path"],
            "evaluation package",
        )
        evaluation = _read_json(evaluation_package / "evaluation.json")
        if (
            not isinstance(evaluation, dict)
            or evaluation.get("status") != "PASS"
            or (evaluation.get("training_system"), evaluation.get("run_id")) != key
            or evaluation.get("checkpoint_path") != runs[key].checkpoint_path
            or evaluation.get("harness_version") != HARNESS_VERSION
        ):
            raise ValueError(f"evaluation record does not match prepared run: {key}")
        raw_relative = _canonical_relative(evaluation["raw_result_path"], "raw result path")
        raw_path = evaluation_package.joinpath(*raw_relative.parts)
        raw_path = raw_path.resolve()
        raw_path.relative_to(evaluation_package)
        raw = _read_json(raw_path)
        resolved_relative = _canonical_relative(
            evaluation["resolved_config_path"], "resolved config path"
        )
        resolved = _read_yaml_mapping(evaluation_package.joinpath(*resolved_relative.parts))
        package_raw_path = raw_path.relative_to(package_root).as_posix()
        all_rows.extend(_metric_rows(runs[key], evaluation, raw, package_raw_path, resolved))
    rows = _deduplicate_rows(all_rows)
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    _publish_text(output.resolve(strict=False), stream.getvalue())
    return {
        "status": "PASS",
        "created_at": _utc_timestamp(),
        "run_count": len(seen_evaluations),
        "row_count": len(rows),
        "output": str(output.resolve()),
    }


def build_parser() -> argparse.ArgumentParser:
    """Build the three-stage evaluation command-line interface."""

    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    prepare = subparsers.add_parser("prepare")
    prepare.add_argument("--manifest", type=Path, required=True)
    prepare.add_argument("--export-root", type=Path, required=True)
    prepare.add_argument("--output", type=Path, required=True)
    evaluate = subparsers.add_parser("evaluate")
    evaluate.add_argument("--prepared-manifest", type=Path, required=True)
    evaluate.add_argument("--training-system", choices=sorted(TRAINING_SYSTEMS), required=True)
    evaluate.add_argument("--run-id", required=True)
    evaluate.add_argument("--config", type=Path, required=True)
    evaluate.add_argument("--output", type=Path, required=True)
    evaluate.add_argument("--override", action="append", default=[])
    evaluate.add_argument("--prepare-only", action="store_true")
    summarize = subparsers.add_parser("summarize")
    summarize.add_argument("--prepared-manifest", type=Path, required=True)
    summarize.add_argument("--evaluations-manifest", type=Path, required=True)
    summarize.add_argument("--package-root", type=Path, required=True)
    summarize.add_argument("--output", type=Path, required=True)
    return parser


def main() -> None:
    """Execute the selected stage and print its machine-readable result."""

    args = build_parser().parse_args()
    if args.command == "prepare":
        result = prepare_runs(args.manifest, args.export_root, args.output)
    elif args.command == "evaluate":
        result = run_evaluation(
            args.prepared_manifest,
            args.training_system,
            args.run_id,
            args.config,
            args.output,
            args.override,
            prepare_only=args.prepare_only,
        )
    else:
        result = summarize_evaluations(
            args.prepared_manifest,
            args.evaluations_manifest,
            args.package_root,
            args.output,
        )
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
