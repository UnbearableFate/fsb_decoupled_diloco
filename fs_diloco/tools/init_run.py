"""Initialize a four-table run and genesis artifacts on compute hardware."""

from __future__ import annotations

import argparse
import base64
import json
import math
import os
import shutil
import sqlite3
import sys
import time
import uuid
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from safetensors.torch import save

from ..core.config import ResolvedConfig, resolve_config, resolved_config_bytes
from ..modeling.hf_model import load_causal_lm, model_dtype
from ..modeling.outer_optim import init_outer_state, state_to_tensors
from ..modeling.param_index import (
    build_param_index,
    flat_to_named_tensors,
    flatten_trainable_params,
)
from ..storage.atomic_io import (
    atomic_write_bytes,
    atomic_write_json,
    ensure_durable_directory_chain,
    fsync_directory,
    publish_create_only_bytes,
)
from ..storage.data_artifact import (
    load_data_artifact,
    prepare_data_artifact,
    validation_artifact_config,
)
from ..storage.paths import RunPaths, prepare_run_dirs
from ..storage.run_initializer import (
    FaultHook,
    ValidatedRun,
    create_staging_root,
    publish_staged_run,
    validate_run_root,
)


def initialize_run(
    resolved: ResolvedConfig,
    *,
    command_line_arguments: Sequence[str] = (),
    fault_hook: FaultHook | None = None,
    wall_time: Callable[[], float] = time.time,
) -> dict[str, Any]:
    """Create or exactly recover one resolved run without content digests."""

    config = resolved.config
    config.validate()
    if not config.run.run_id or not config.run.shared_root:
        raise ValueError("resolved run.run_id and run.shared_root are required")
    final_root = Path(config.run.shared_root)
    if not final_root.is_absolute() or final_root != final_root.resolve(strict=False):
        raise ValueError("resolved run.shared_root must be absolute and canonical")
    if _entry_exists(final_root):
        validated = _validate_existing(final_root, resolved)
        return _result(validated, final_root=final_root, recovered=True)

    if config.data.dataset_name != "synthetic":
        prepare_data_artifact(config)
    if config.validation.enabled:
        prepare_data_artifact(validation_artifact_config(config))
    _call_fault(fault_hook, "after_data_artifact")
    model = load_causal_lm(config.model)
    parameter_index = build_param_index(
        model,
        model_name_or_path=config.model.name_or_path,
    )
    tensor_dtype = model_dtype(config.io.tensor_dtype)
    theta = flatten_trainable_params(model, parameter_index, dtype=tensor_dtype)
    outer_state = init_outer_state(theta, config.outer_optimizer)
    ensure_durable_directory_chain(
        final_root.parent,
        durable_ancestor=Path(final_root.anchor),
    )
    if _entry_exists(final_root):
        validated = _validate_existing(
            final_root,
            resolved,
            parameter_index=parameter_index,
        )
        return _result(validated, final_root=final_root, recovered=True)
    staging_root = create_staging_root(final_root)
    genesis_relative_path = _populate_staging(
        resolved,
        staging_root=staging_root,
        command_line_arguments=command_line_arguments,
        parameter_index=parameter_index,
        theta=theta,
        outer_state=outer_state,
        wall_time=wall_time,
        fault_hook=fault_hook,
    )
    staged = validate_run_root(
        staging_root,
        expected=resolved,
        parameter_index=parameter_index,
        logical_root=final_root,
    )
    if staged.weight_relative_path != genesis_relative_path:
        raise RuntimeError("staged global_model does not reference the published genesis")
    _fsync_staging_tree(staging_root)
    _call_fault(fault_hook, "after_staging_fsync")
    try:
        publish_staged_run(
            final_root=final_root,
            staging_root=staging_root,
            fault_hook=fault_hook,
        )
    except OSError:
        if not _entry_exists(final_root):
            raise
        validated = validate_run_root(
            final_root,
            expected=resolved,
            parameter_index=parameter_index,
        )
        _remove_owned_staging(staging_root, final_root=final_root)
        return _result(validated, final_root=final_root, recovered=True)
    validated = validate_run_root(
        final_root,
        expected=resolved,
        parameter_index=parameter_index,
    )
    return _result(validated, final_root=final_root, recovered=False)


def _validate_existing(
    final_root: Path,
    resolved: ResolvedConfig,
    *,
    parameter_index: dict[str, Any] | None = None,
) -> ValidatedRun:
    """Validate an existing result without regenerating inferred values or artifacts."""

    static = validate_run_root(final_root, expected=resolved)
    config = static.config
    if config.data.dataset_name != "synthetic":
        load_data_artifact(config)
    if config.validation.enabled:
        load_data_artifact(validation_artifact_config(config))
    if parameter_index is None:
        model = load_causal_lm(config.model)
        parameter_index = build_param_index(
            model,
            model_name_or_path=config.model.name_or_path,
        )
    return validate_run_root(
        final_root,
        expected=resolved,
        parameter_index=parameter_index,
    )


def _populate_staging(
    resolved: ResolvedConfig,
    *,
    staging_root: Path,
    command_line_arguments: Sequence[str],
    parameter_index: dict[str, Any],
    theta: Any,
    outer_state: dict[str, Any],
    wall_time: Callable[[], float],
    fault_hook: FaultHook | None,
) -> str:
    """Populate all initial authority and artifact state beneath a hidden root."""

    config = resolved.config
    paths = RunPaths(staging_root)
    prepare_run_dirs(
        paths,
        stop_after_outer_steps=config.sync.stop_after_outer_steps,
    )
    if config.learner.debug_enabled:
        ensure_durable_directory_chain(
            paths.diagnostics / "learner",
            durable_ancestor=paths.shared_root,
        )
    if config.syncer.debug_enabled:
        ensure_durable_directory_chain(
            paths.diagnostics / "syncer",
            durable_ancestor=paths.shared_root,
        )
    if config.validation.enabled:
        ensure_durable_directory_chain(
            paths.diagnostics / "validation",
            durable_ancestor=paths.shared_root,
        )
    _call_fault(fault_hook, "after_directories")
    atomic_write_bytes(paths.config_yaml, resolved_config_bytes(config), mode=0o444)
    _call_fault(fault_hook, "after_config")
    run_record = {
        "run_id": config.run.run_id,
        "authority_relative_path": paths.relative(paths.sqlite_db),
        "command_line_arguments": list(command_line_arguments),
        "inferred_parameters": resolved.inferred_parameters,
    }
    atomic_write_json(paths.run_json, run_record, mode=0o444)
    _call_fault(fault_hook, "after_run_json")
    attempt_uuid = str(uuid.uuid4())
    genesis_path = paths.genesis_path(attempt_uuid)
    genesis_relative_path = paths.relative(genesis_path)
    ensure_durable_directory_chain(
        genesis_path.parent,
        durable_ancestor=staging_root,
    )
    weight_tensors = {
        name: tensor.detach().cpu().contiguous()
        for name, tensor in flat_to_named_tensors(theta, parameter_index).items()
    }
    publish_create_only_bytes(genesis_path, save(weight_tensors))
    _call_fault(fault_hook, "after_genesis_weights")
    outer_tensors = {
        name: tensor.detach().cpu().contiguous()
        for name, tensor in state_to_tensors(
            outer_state,
            dtype=model_dtype(config.io.tensor_dtype),
        ).items()
    }
    publish_create_only_bytes(RunPaths.outer_path(genesis_path), save(outer_tensors))
    _call_fault(fault_hook, "after_genesis_outer")
    _initialize_database(
        paths,
        run_id=str(config.run.run_id),
        stream_pool_size=config.membership.stream_pool_size,
        genesis_relative_path=genesis_relative_path,
        busy_timeout_ms=config.leader.business_busy_timeout_ms,
        wall_time=wall_time,
        fault_hook=fault_hook,
    )
    return genesis_relative_path


def _initialize_database(
    paths: RunPaths,
    *,
    run_id: str,
    stream_pool_size: int,
    genesis_relative_path: str,
    busy_timeout_ms: int,
    wall_time: Callable[[], float],
    fault_hook: FaultHook | None,
) -> None:
    """Create the exact schema and atomically insert every initial authority row."""

    schema_path = Path(__file__).resolve().parents[1] / "storage" / "schema.sql"
    schema = schema_path.read_text(encoding="utf-8")
    connection = sqlite3.connect(paths.sqlite_db, isolation_level=None)
    try:
        connection.execute(f"PRAGMA busy_timeout={int(busy_timeout_ms)}")
        if connection.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
            raise RuntimeError("authority SQLite must use journal_mode=DELETE")
        connection.execute("PRAGMA synchronous=FULL")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.executescript(schema)
        _call_fault(fault_hook, "after_schema")
        connection.execute("BEGIN IMMEDIATE")
        try:
            created_at = wall_time()
            if (
                isinstance(created_at, bool)
                or not isinstance(created_at, (int, float))
                or not math.isfinite(float(created_at))
                or float(created_at) < 0.0
            ):
                raise ValueError("wall_time must return a finite non-negative Unix time")
            _call_fault(fault_hook, "after_created_at_sample")
            connection.execute(
                "INSERT INTO global_model(singleton, version, weight_relative_path) "
                "VALUES (1, 0, ?)",
                (genesis_relative_path,),
            )
            _call_fault(fault_hook, "after_global_row")
            connection.execute(
                "INSERT INTO run_state(singleton, run_id, phase, created_at) "
                "VALUES (1, ?, 'open', ?)",
                (run_id, float(created_at)),
            )
            _call_fault(fault_hook, "after_run_state_row")
            connection.executemany(
                "INSERT INTO learner_slots(stream_id, owner_state) VALUES (?, 'vacant')",
                ((stream_id,) for stream_id in range(stream_pool_size)),
            )
            _call_fault(fault_hook, "after_learner_slots_rows")
            connection.execute("COMMIT")
        except BaseException:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            raise
        _call_fault(fault_hook, "after_initial_transaction")
        if tuple(row[0] for row in connection.execute("PRAGMA integrity_check")) != ("ok",):
            raise RuntimeError("new authority SQLite integrity check failed")
    finally:
        connection.close()
    with paths.sqlite_db.open("rb") as handle:
        os.fsync(handle.fileno())
    fsync_directory(paths.sqlite_db.parent)


def _fsync_staging_tree(staging_root: Path) -> None:
    """Persist every staging directory entry from leaves through the root."""

    directories = [path for path in staging_root.rglob("*") if path.is_dir()]
    for directory in sorted(directories, key=lambda path: len(path.parts), reverse=True):
        fsync_directory(directory)
    fsync_directory(staging_root)


def _remove_owned_staging(staging_root: Path, *, final_root: Path) -> None:
    """Remove only this initializer's unpublished UUID sibling after winner validation."""

    expected_prefix = f".{final_root.name}.staging."
    if staging_root.parent != final_root.parent or not staging_root.name.startswith(
        expected_prefix
    ):
        raise RuntimeError("refusing to remove an unowned staging path")
    if staging_root.exists() and not staging_root.is_symlink():
        shutil.rmtree(staging_root)
        fsync_directory(staging_root.parent)


def _result(validated: ValidatedRun, *, final_root: Path, recovered: bool) -> dict[str, Any]:
    """Return the concise structured initializer result consumed by launchers."""

    return {
        "run_id": validated.run_record["run_id"],
        "run_root": str(final_root),
        "authority_relative_path": validated.run_record["authority_relative_path"],
        "created_at": validated.created_at,
        "weight_relative_path": validated.weight_relative_path,
        "recovered": recovered,
    }


def _entry_exists(path: Path) -> bool:
    """Return whether a path entry exists without following symlinks."""

    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _call_fault(fault_hook: FaultHook | None, point: str) -> None:
    """Invoke deterministic crash instrumentation at one initialization boundary."""

    if fault_hook is not None:
        fault_hook(point)


def build_parser() -> argparse.ArgumentParser:
    """Build the sole fresh-run compute initializer command line."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--run-id")
    parser.add_argument("--shared-root")
    return parser


def main(argv: list[str] | None = None) -> None:
    """Resolve one config, initialize it, and emit a machine-readable result."""

    raw_arguments = list(sys.argv[1:] if argv is None else argv)
    args = build_parser().parse_args(raw_arguments)
    resolved = resolve_config(
        args.config,
        run_id=args.run_id,
        shared_root=args.shared_root,
        project_root=args.project_root,
    )
    transported_inference = os.environ.get("FS_DILOCO_INFERRED_PARAMETERS_B64")
    if transported_inference is not None:
        try:
            decoded_inference = json.loads(
                base64.urlsafe_b64decode(transported_inference.encode("ascii"))
            )
        except (ValueError, UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError("invalid transported inferred-parameter provenance") from exc
        if not isinstance(decoded_inference, dict):
            raise ValueError("transported inferred-parameter provenance must be an object")
        resolved = ResolvedConfig(
            config=resolved.config,
            inferred_parameters=decoded_inference,
        )
    result = initialize_run(
        resolved,
        command_line_arguments=raw_arguments,
    )
    json.dump(result, sys.stdout, sort_keys=True, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
