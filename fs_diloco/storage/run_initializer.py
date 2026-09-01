"""Atomic publication and complete validation for current run roots."""

from __future__ import annotations

import copy
import json
import math
import os
import re
import sqlite3
import stat
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core.config import Config, ResolvedConfig, config_to_dict, load_config
from .atomic_io import fsync_directory, read_json
from .data_artifact import build_data_recipe, validation_artifact_config
from .paths import RunPaths


FaultHook = Callable[[str], None]
RUN_RECORD_FIELDS = {
    "run_id",
    "authority_relative_path",
    "command_line_arguments",
    "inferred_parameters",
}
_GENESIS_PATTERN = re.compile(
    r"globals/genesis/g0/[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\.safetensors\Z"
)


@dataclass(frozen=True)
class ValidatedRun:
    """Return the immutable identity and initial authority facts of one run."""

    config: Config  # Sole runtime configuration loaded from the final root.
    run_record: dict[str, Any]  # Exact validated ``control/run.json`` object.
    created_at: float  # Existing immutable training-time origin.
    weight_relative_path: str  # Existing version-zero global artifact path.


@dataclass(frozen=True)
class RuntimeRun:
    """Carry immutable runtime inputs without requiring initial database state."""

    config: Config  # Sole resolved configuration loaded from the final root.
    run_record: dict[str, Any]  # Exact immutable initialization provenance.
    paths: RunPaths  # Canonical paths rooted at the published run directory.


def load_runtime_run(final_root: str | Path) -> RuntimeRun:
    """Load immutable actor inputs while allowing the four tables to have advanced."""

    root = Path(final_root)
    if root.is_symlink() or not root.is_dir():
        raise RuntimeError("final run root must be a real directory")
    root = root.resolve()
    paths = RunPaths(root)
    _require_nonwritable_regular(paths.config_yaml, "config.yaml")
    _require_nonwritable_regular(paths.run_json, "control/run.json")
    config = load_config(paths.config_yaml)
    if config.run.shared_root != str(root):
        raise RuntimeError("config.yaml run.shared_root does not match the run root")
    run_record = read_json(paths.run_json)
    _validate_run_record(run_record, config=config, paths=paths)
    if paths.sqlite_db.is_symlink() or not paths.sqlite_db.is_file():
        raise RuntimeError("authority SQLite file is missing or unsafe")
    return RuntimeRun(config=config, run_record=run_record, paths=paths)


def create_staging_root(final_root: Path) -> Path:
    """Create one unpublished UUID sibling for atomic run publication."""

    staging = final_root.parent / f".{final_root.name}.staging.{uuid.uuid4()}"
    staging.mkdir(parents=False, exist_ok=False)
    fsync_directory(final_root.parent)
    return staging


def publish_staged_run(
    *,
    final_root: Path,
    staging_root: Path,
    fault_hook: FaultHook | None = None,
) -> None:
    """Publish a fully persistent sibling directory in one non-overwriting rename."""

    final_root = final_root.absolute()
    staging_root = staging_root.absolute()
    if staging_root.parent != final_root.parent or staging_root.is_symlink():
        raise RuntimeError("staging root must be a non-symlink sibling of the final root")
    if not staging_root.name.startswith(f".{final_root.name}.staging."):
        raise RuntimeError("staging root does not belong to the requested final root")
    if _entry_exists(final_root):
        raise FileExistsError(f"run root already exists: {final_root}")
    _call_fault(fault_hook, "before_publish")
    os.rename(staging_root, final_root)
    fsync_directory(final_root.parent)
    _call_fault(fault_hook, "after_publish")


def validate_run_root(
    final_root: str | Path,
    *,
    expected: ResolvedConfig | None = None,
    parameter_index: dict[str, Any] | None = None,
    logical_root: str | Path | None = None,
) -> ValidatedRun:
    """Reread every authoritative initial object without computing content digests."""

    root = Path(final_root)
    if root.is_symlink() or not root.is_dir():
        raise RuntimeError("final run root must be a real directory")
    root = root.resolve()
    paths = RunPaths(root)
    _require_nonwritable_regular(paths.config_yaml, "config.yaml")
    _require_nonwritable_regular(paths.run_json, "control/run.json")
    config = load_config(paths.config_yaml)
    expected_logical_root = root if logical_root is None else Path(logical_root).resolve()
    if config.run.shared_root != str(expected_logical_root):
        raise RuntimeError("config.yaml run.shared_root does not match the logical run root")
    run_record = read_json(paths.run_json)
    _validate_run_record(run_record, config=config, paths=paths)
    if expected is not None:
        _validate_expected_semantics(config, run_record, expected)
    created_at, weight_relative_path = _validate_initial_database(paths, config)
    _validate_genesis_headers(
        paths,
        config,
        weight_relative_path,
        parameter_index=parameter_index,
    )
    if config.data.dataset_name != "synthetic":
        _validate_data_header(config)
    if config.validation.enabled:
        _validate_data_header(validation_artifact_config(config))
    return ValidatedRun(
        config=config,
        run_record=run_record,
        created_at=created_at,
        weight_relative_path=weight_relative_path,
    )


def _validate_run_record(
    payload: Any,
    *,
    config: Config,
    paths: RunPaths,
) -> None:
    """Reject provenance records outside the exact current immutable schema."""

    if not isinstance(payload, dict) or set(payload) != RUN_RECORD_FIELDS:
        raise RuntimeError("control/run.json fields are invalid")
    if payload["run_id"] != config.run.run_id:
        raise RuntimeError("control/run.json run_id does not match config.yaml")
    authority_path = payload["authority_relative_path"]
    if authority_path != paths.relative(paths.sqlite_db):
        raise RuntimeError("control/run.json authority path is invalid")
    arguments = payload["command_line_arguments"]
    if not isinstance(arguments, list) or any(not isinstance(item, str) for item in arguments):
        raise RuntimeError("control/run.json command_line_arguments must be strings")
    inferred = payload["inferred_parameters"]
    if not isinstance(inferred, dict):
        raise RuntimeError("control/run.json inferred_parameters must be an object")
    config_payload = config_to_dict(config)
    for field_path, entry in inferred.items():
        if not isinstance(field_path, str) or not field_path:
            raise RuntimeError("control/run.json inferred parameter key is invalid")
        if not isinstance(entry, dict) or set(entry) != {"value", "source"}:
            raise RuntimeError("control/run.json inferred parameter entry is invalid")
        if not isinstance(entry["source"], str) or not entry["source"]:
            raise RuntimeError("control/run.json inferred parameter source is invalid")
        if _dotted_get(config_payload, field_path) != entry["value"]:
            raise RuntimeError("control/run.json inferred value does not match config.yaml")


def _validate_expected_semantics(
    stored_config: Config,
    stored_record: dict[str, Any],
    expected: ResolvedConfig,
) -> None:
    """Compare explicit retry inputs while preserving already published inferred values."""

    stored = config_to_dict(stored_config)
    incoming = copy.deepcopy(config_to_dict(expected.config))
    stored_inferred = stored_record["inferred_parameters"]
    for field_path in set(expected.inferred_parameters) & set(stored_inferred):
        _dotted_set(incoming, field_path, _dotted_get(stored, field_path))
    if incoming != stored:
        raise FileExistsError("existing final run root has different explicit config semantics")


def _validate_initial_database(paths: RunPaths, config: Config) -> tuple[float, str]:
    """Verify schema inventory, integrity, and the exact four-table initial state."""

    if paths.sqlite_db.is_symlink() or not paths.sqlite_db.is_file():
        raise RuntimeError("authority SQLite file is missing or unsafe")
    connection = sqlite3.connect(f"file:{paths.sqlite_db}?mode=ro", uri=True)
    try:
        if tuple(row[0] for row in connection.execute("PRAGMA integrity_check")) != ("ok",):
            raise RuntimeError("authority SQLite integrity check failed")
        objects = connection.execute(
            "SELECT type, name, sql FROM sqlite_master "
            "WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
        ).fetchall()
        if objects != _expected_schema_objects():
            raise RuntimeError("authority SQLite DDL does not match the four-table schema")
        global_rows = connection.execute(
            "SELECT singleton, version, weight_relative_path FROM global_model"
        ).fetchall()
        if len(global_rows) != 1 or global_rows[0][:2] != (1, 0):
            raise RuntimeError("global_model initial row is invalid")
        weight_relative_path = str(global_rows[0][2])
        if _GENESIS_PATTERN.fullmatch(weight_relative_path) is None:
            raise RuntimeError("global_model genesis path is invalid")
        if connection.execute("SELECT COUNT(*) FROM learner_contributions").fetchone() != (0,):
            raise RuntimeError("learner_contributions must be empty at initialization")
        run_rows = connection.execute("SELECT * FROM run_state").fetchall()
        columns = tuple(row[1] for row in connection.execute("PRAGMA table_info(run_state)"))
        if len(run_rows) != 1:
            raise RuntimeError("run_state must contain one initial row")
        run_state = dict(zip(columns, run_rows[0], strict=True))
        created_at = run_state.pop("created_at")
        expected_state = {
            "singleton": 1,
            "run_id": config.run.run_id,
            "phase": "open",
            "leader_epoch": 0,
            "leader_owner_id": None,
            "leader_lease_expires_at": None,
            "close_reason": None,
            "terminal_generation": 0,
            "close_requested_at": None,
            "registration_deadline": None,
            "drain_deadline": None,
            "finalized_at": None,
            "training_time_seconds": None,
            "final_mean_loss": None,
            "final_report_count": None,
            "capacity_low_streak": 0,
            "next_capacity_observation_at": 0.0,
            "next_dynamic_launch_at": 0.0,
            "dynamic_launches_started": 0,
        }
        if run_state != expected_state:
            raise RuntimeError("run_state initial row is invalid")
        if (
            isinstance(created_at, bool)
            or not isinstance(created_at, (int, float))
            or not math.isfinite(float(created_at))
            or float(created_at) < 0.0
        ):
            raise RuntimeError("run_state.created_at is invalid")
        slots = connection.execute("SELECT * FROM learner_slots ORDER BY stream_id").fetchall()
        slot_columns = tuple(
            row[1] for row in connection.execute("PRAGMA table_info(learner_slots)")
        )
        if len(slots) != config.membership.stream_pool_size:
            raise RuntimeError("learner_slots count does not match config.yaml")
        for stream_id, row in enumerate(slots):
            slot = dict(zip(slot_columns, row, strict=True))
            if slot.pop("stream_id") != stream_id:
                raise RuntimeError("learner_slots stream IDs are not contiguous")
            if slot.pop("owner_state") != "vacant":
                raise RuntimeError("learner_slots must start vacant")
            if slot.pop("resume_cursor") != 0 or slot.pop("completed_local_optimizer_steps") != 0:
                raise RuntimeError("learner_slots initial progress is invalid")
            if any(value is not None for value in slot.values()):
                raise RuntimeError("learner_slots initial optional fields must be null")
    finally:
        connection.close()
    return float(created_at), weight_relative_path


def _validate_genesis_headers(
    paths: RunPaths,
    config: Config,
    weight_relative_path: str,
    *,
    parameter_index: dict[str, Any] | None,
) -> None:
    """Validate version-zero weights and derived outer-state safetensors headers."""

    weight_path = paths.resolve_relative(weight_relative_path)
    outer_path = RunPaths.outer_path(weight_path)
    weight_header, weight_data_size = _read_safetensors_header(weight_path)
    outer_header, outer_data_size = _read_safetensors_header(outer_path)
    expected_float_dtype = {"float32": "F32", "bfloat16": "BF16"}[config.io.tensor_dtype]
    weight_tensors = _tensor_entries(weight_header)
    if not weight_tensors or any(
        entry.get("dtype") != expected_float_dtype for entry in weight_tensors.values()
    ):
        raise RuntimeError("genesis weights dtype or tensor set is invalid")
    if parameter_index is not None:
        expected_shapes = {
            str(entry["name"]): list(entry["shape"]) for entry in parameter_index["params"]
        }
        observed_shapes = {name: entry.get("shape") for name, entry in weight_tensors.items()}
        if observed_shapes != expected_shapes:
            raise RuntimeError("genesis weights do not match the in-memory parameter index")
    total_numel = sum(_shape_numel(entry.get("shape")) for entry in weight_tensors.values())
    expected_outer_names = (
        {"step", "exp_avg", "exp_avg_sq"}
        if config.outer_optimizer.name == "adamw"
        else {"step", "momentum"}
    )
    outer_tensors = _tensor_entries(outer_header)
    if set(outer_tensors) != expected_outer_names:
        raise RuntimeError("genesis outer-state tensor set is invalid")
    step = outer_tensors["step"]
    if step.get("dtype") != "I64" or step.get("shape") != []:
        raise RuntimeError("genesis outer-state step tensor is invalid")
    for name in expected_outer_names - {"step"}:
        entry = outer_tensors[name]
        if entry.get("dtype") != expected_float_dtype or entry.get("shape") != [total_numel]:
            raise RuntimeError("genesis outer-state vector structure is invalid")
    _validate_safetensors_extents(weight_header, weight_data_size)
    _validate_safetensors_extents(outer_header, outer_data_size)


def _expected_schema_objects() -> list[tuple[str, str, str]]:
    """Build SQLite's canonical catalog projection from the sole schema file."""

    schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    reference = sqlite3.connect(":memory:")
    try:
        reference.executescript(schema)
        rows = reference.execute(
            "SELECT type, name, sql FROM sqlite_master "
            "WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
        ).fetchall()
    finally:
        reference.close()
    return [(str(object_type), str(name), str(sql)) for object_type, name, sql in rows]


def _validate_data_header(config: Config) -> None:
    """Reread the external safetensors recipe and tensor header without scanning bytes."""

    configured = config.data.preprocessed_artifact_path
    if configured is None:
        raise RuntimeError("real-data config lacks data.preprocessed_artifact_path")
    header, data_size = _read_safetensors_header(Path(configured))
    tensors = _tensor_entries(header)
    if set(tensors) != {"input_ids"}:
        raise RuntimeError("data artifact tensor set is invalid")
    input_ids = tensors["input_ids"]
    shape = input_ids.get("shape")
    if (
        input_ids.get("dtype") != "I32"
        or not isinstance(shape, list)
        or len(shape) != 2
        or shape[0] < 1
        or shape[1] != config.data.block_size
    ):
        raise RuntimeError("data artifact tensor header is invalid")
    metadata = header.get("__metadata__")
    expected_metadata = {
        "data_recipe",
        "tokenizer_eos_token_id",
        "tokenizer_vocab_size",
        "token_min",
        "token_max",
    }
    if not isinstance(metadata, dict) or set(metadata) != expected_metadata:
        raise RuntimeError("data artifact metadata fields are invalid")
    try:
        recipe = json.loads(metadata["data_recipe"])
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError("data artifact recipe metadata is invalid") from exc
    if recipe != build_data_recipe(config):
        raise RuntimeError("data artifact recipe does not match config.yaml")
    decoded: dict[str, int] = {}
    for name in expected_metadata - {"data_recipe"}:
        value = metadata[name]
        if not isinstance(value, str) or not value.isdigit() or str(int(value)) != value:
            raise RuntimeError(f"data artifact metadata {name} is invalid")
        decoded[name] = int(value)
    if not (
        decoded["tokenizer_vocab_size"] >= 1
        and 0 <= decoded["tokenizer_eos_token_id"] < decoded["tokenizer_vocab_size"]
        and 0 <= decoded["token_min"] <= decoded["token_max"] < decoded["tokenizer_vocab_size"]
    ):
        raise RuntimeError("data artifact recorded token range is invalid")
    _validate_safetensors_extents(header, data_size)


def _read_safetensors_header(path: Path) -> tuple[dict[str, Any], int]:
    """Read a bounded no-follow safetensors header through standard-library I/O."""

    descriptor = os.open(
        path,
        os.O_RDONLY
        | getattr(os, "O_CLOEXEC", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0),
    )
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o222:
            raise RuntimeError("safetensors artifact must be a non-writable regular file")
        header_size_bytes = os.pread(descriptor, 8, 0)
        if len(header_size_bytes) != 8:
            raise RuntimeError("safetensors artifact lacks a complete header size")
        header_size = int.from_bytes(header_size_bytes, "little", signed=False)
        if header_size < 2 or header_size > min(metadata.st_size - 8, 16 * 1024 * 1024):
            raise RuntimeError("safetensors header size is invalid")
        header_bytes = os.pread(descriptor, header_size, 8)
        if len(header_bytes) != header_size:
            raise RuntimeError("safetensors header is truncated")
        try:
            header = json.loads(header_bytes)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError("safetensors header JSON is invalid") from exc
        if not isinstance(header, dict):
            raise RuntimeError("safetensors header must be an object")
        named = path.lstat()
        final = os.fstat(descriptor)
        if (named.st_dev, named.st_ino) != (final.st_dev, final.st_ino):
            raise RuntimeError("safetensors path changed during validation")
        return header, metadata.st_size - 8 - header_size
    finally:
        os.close(descriptor)


def _validate_safetensors_extents(header: dict[str, Any], data_size: int) -> None:
    """Require canonical contiguous tensor byte ranges covering the payload."""

    offsets: list[tuple[int, int]] = []
    for entry in _tensor_entries(header).values():
        data_offsets = entry.get("data_offsets")
        if (
            not isinstance(data_offsets, list)
            or len(data_offsets) != 2
            or any(isinstance(value, bool) or not isinstance(value, int) for value in data_offsets)
            or data_offsets[0] < 0
            or data_offsets[1] < data_offsets[0]
        ):
            raise RuntimeError("safetensors tensor offsets are invalid")
        bytes_per_element = {
            "BOOL": 1,
            "U8": 1,
            "I8": 1,
            "U16": 2,
            "I16": 2,
            "F16": 2,
            "BF16": 2,
            "U32": 4,
            "I32": 4,
            "F32": 4,
            "U64": 8,
            "I64": 8,
            "F64": 8,
        }.get(entry.get("dtype"))
        if bytes_per_element is None:
            raise RuntimeError("safetensors tensor dtype is unsupported")
        if (
            data_offsets[1] - data_offsets[0]
            != _shape_numel(entry.get("shape")) * bytes_per_element
        ):
            raise RuntimeError("safetensors tensor byte extent does not match its shape")
        offsets.append((data_offsets[0], data_offsets[1]))
    offsets.sort()
    cursor = 0
    for start, end in offsets:
        if start != cursor:
            raise RuntimeError("safetensors tensor ranges are not contiguous")
        cursor = end
    if cursor <= 0 or cursor != data_size:
        raise RuntimeError("safetensors data extent is invalid")


def _tensor_entries(header: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Return tensor descriptor entries while rejecting malformed header values."""

    entries = {name: value for name, value in header.items() if name != "__metadata__"}
    if not entries or any(
        not isinstance(name, str) or not isinstance(value, dict) for name, value in entries.items()
    ):
        raise RuntimeError("safetensors tensor descriptors are invalid")
    return entries


def _shape_numel(shape: Any) -> int:
    """Return a strictly validated tensor element count from one header shape."""

    if not isinstance(shape, list) or any(
        isinstance(dimension, bool) or not isinstance(dimension, int) or dimension < 0
        for dimension in shape
    ):
        raise RuntimeError("safetensors tensor shape is invalid")
    result = 1
    for dimension in shape:
        result *= dimension
    return result


def _require_nonwritable_regular(path: Path, name: str) -> None:
    """Require one immutable regular initialization file without following symlinks."""

    metadata = path.lstat()
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
        raise RuntimeError(f"{name} must be a regular file")
    if metadata.st_mode & 0o222:
        raise RuntimeError(f"{name} must be non-writable")


def _dotted_get(payload: dict[str, Any], field_path: str) -> Any:
    """Read one validated dotted config field path."""

    current: Any = payload
    for component in field_path.split("."):
        if not isinstance(current, dict) or component not in current:
            raise RuntimeError(f"unknown inferred config field: {field_path}")
        current = current[component]
    return current


def _dotted_set(payload: dict[str, Any], field_path: str, value: Any) -> None:
    """Replace one existing dotted config field while comparing retry semantics."""

    components = field_path.split(".")
    current: Any = payload
    for component in components[:-1]:
        if not isinstance(current, dict) or component not in current:
            raise RuntimeError(f"unknown inferred config field: {field_path}")
        current = current[component]
    if not isinstance(current, dict) or components[-1] not in current:
        raise RuntimeError(f"unknown inferred config field: {field_path}")
    current[components[-1]] = value


def _entry_exists(path: Path) -> bool:
    """Return whether a directory entry exists without following symlinks."""

    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _call_fault(fault_hook: FaultHook | None, point: str) -> None:
    """Invoke deterministic test instrumentation at a publication boundary."""

    if fault_hook is not None:
        fault_hook(point)
