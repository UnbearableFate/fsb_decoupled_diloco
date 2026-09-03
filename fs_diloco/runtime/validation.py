"""Run independently gated Syncer validation and publish one immutable result per version."""

from __future__ import annotations

import logging
import math
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

import orjson
import torch

from ..modeling.param_index import load_flat_into_model
from ..observability.monitor import canonical_relative_path, finite_nonnegative
from ..storage.atomic_io import publish_create_only_bytes
from ..storage.authority import GlobalModel
from ..storage.data_artifact import (
    DataArtifactReader,
    load_data_artifact,
    validation_artifact_config,
)
from ..storage.run_initializer import RuntimeRun


@dataclass(frozen=True)
class ValidationResult:
    """Represent one strictly validated validation workload outcome."""

    status: Literal["succeeded", "failed"]  # Stable workload classification.
    dataset_size: int  # Total fixed-artifact example count.
    configured_max_examples: int  # Configured batch-count cap in examples.
    selected_examples: int  # Prefix examples actually selected.
    batch_count: int  # Completed validation batches.
    target_token_count: int  # Causal target tokens represented by completed batches.
    duration_seconds: float  # Monotonic workload duration.
    loss: float | None = None  # Token-weighted mean loss for success only.
    ppl: float | None = None  # Exponential of loss for success only.
    error_category: str | None = None  # Exception class name for failure only.

    def __post_init__(self) -> None:
        """Reject impossible status/count/metric combinations at construction."""

        positive = (self.dataset_size, self.configured_max_examples)
        counts = (self.selected_examples, self.batch_count, self.target_token_count)
        if any(
            isinstance(value, bool) or not isinstance(value, int) or value <= 0
            for value in positive
        ):
            raise ValueError("validation dataset and configured maximum must be positive integers")
        if any(
            isinstance(value, bool) or not isinstance(value, int) or value < 0
            for value in counts
        ):
            raise ValueError("validation workload counts must be nonnegative integers")
        if self.selected_examples > min(self.dataset_size, self.configured_max_examples):
            raise ValueError("selected validation examples exceed their fixed bounds")
        if not finite_nonnegative(self.duration_seconds):
            raise ValueError("validation duration must be finite and nonnegative")
        if self.status == "succeeded":
            if any(value <= 0 for value in counts):
                raise ValueError("successful validation workload counts must be positive")
            if (
                self.loss is None
                or self.ppl is None
                or not finite_nonnegative(self.loss)
                or not finite_nonnegative(self.ppl)
                or float(self.ppl) <= 0.0
                or not _ppl_matches_loss(self.ppl, self.loss)
                or self.error_category is not None
            ):
                raise ValueError("successful validation metrics are inconsistent")
        elif self.status == "failed":
            if (
                not isinstance(self.error_category, str)
                or not self.error_category
                or self.loss is not None
                or self.ppl is not None
            ):
                raise ValueError("failed validation must contain only an error category")
        else:
            raise ValueError("validation status is unsupported")


@dataclass(frozen=True)
class ValidationRecord:
    """Bind one validation result to its committed global and leader identity."""

    global_version: int  # Exact committed version evaluated.
    weight_relative_path: str  # Exact committed global artifact path.
    result_relative_path: str  # Canonical standalone result path.
    syncer_owner_id: str  # Leader owner that committed and evaluated the version.
    leader_epoch: int  # Matching leader epoch.
    timestamp: float  # Wall time sampled before result publication.
    result: ValidationResult  # Strict immutable workload result.

    def __post_init__(self) -> None:
        """Reject invalid committed-global, result-path, provenance, or time fields."""

        if (
            isinstance(self.global_version, bool)
            or not isinstance(self.global_version, int)
            or self.global_version <= 0
            or not canonical_relative_path(self.weight_relative_path)
            or self.result_relative_path
            != f"diagnostics/validation/g{self.global_version}.json"
            or not isinstance(self.syncer_owner_id, str)
            or not self.syncer_owner_id
            or self.syncer_owner_id in {".", ".."}
            or "/" in self.syncer_owner_id
            or "\\" in self.syncer_owner_id
            or isinstance(self.leader_epoch, bool)
            or not isinstance(self.leader_epoch, int)
            or self.leader_epoch < 0
            or not finite_nonnegative(self.timestamp)
            or not isinstance(self.result, ValidationResult)
        ):
            raise ValueError("validation record identity or timestamp is invalid")


class ValidationRunner:
    """Own the active validation model, reader, cadence, and create-only publications."""

    def __init__(
        self,
        *,
        runtime_run: RuntimeRun,
        model: torch.nn.Module,
        param_index: dict[str, object],
        device: torch.device,
        reader_factory: Callable[[Any], Any] | None = None,
        evaluator: Callable[..., ValidationResult] | None = None,
        parameter_loader: Callable[..., None] = load_flat_into_model,
        publisher: Callable[[Path, bytes], None] = publish_create_only_bytes,
        wall_clock: Callable[[], float] = time.time,
        monotonic: Callable[[], float] = time.monotonic,
        logger: logging.Logger | None = None,
    ) -> None:
        """Validate active CUDA resources and open the fixed validation artifact once."""

        directory = runtime_run.paths.diagnostics / "validation"
        if not runtime_run.config.validation.enabled:
            raise ValueError("ValidationRunner requires validation.enabled=true")
        if directory.is_symlink() or not directory.is_dir():
            raise RuntimeError("validation diagnostics directory is unavailable")
        if device.type != "cuda" or not torch.cuda.is_available():
            raise RuntimeError("validation requires an available Syncer CUDA device")
        if model is None or not param_index:
            raise RuntimeError("validation requires a retained model and parameter index")
        artifact_config = validation_artifact_config(runtime_run.config)
        reader = (
            reader_factory(artifact_config)
            if reader_factory is not None
            else DataArtifactReader(load_data_artifact(artifact_config))
        )
        if int(reader.block_count) <= 0:
            reader.close()
            raise RuntimeError("validation dataset must not be empty")
        self.runtime_run = runtime_run  # Resolved cadence, identity, and paths.
        self.model: torch.nn.Module | None = model  # Retained evaluation model.
        self.param_index: dict[str, object] | None = param_index  # Parameter layout.
        self.device: torch.device | None = device  # CUDA workload device.
        self.reader: Any | None = reader  # Fixed validation block reader.
        self._evaluator = evaluator or _evaluate_validation  # Workload seam.
        self._parameter_loader = parameter_loader  # Committed-parameter loader seam.
        self._publisher = publisher  # Single-attempt create-only publication seam.
        self._wall_clock = wall_clock  # Result timestamp source.
        self._monotonic = monotonic  # Workload duration source.
        self._logger = logger or _validation_logger(runtime_run.config.run.run_id)
        self._closed = False  # Idempotent close guard.
        self._attempted_versions: set[int] = set()  # Prevents selective validation replay.

    def is_due(self, *, global_version: int) -> bool:
        """Return the periodic-or-final cadence decision for one committed version."""

        if isinstance(global_version, bool) or not isinstance(global_version, int) or global_version <= 0:
            raise ValueError("validation global_version must be a positive integer")
        config = self.runtime_run.config
        return bool(
            global_version % config.validation.interval_global_steps == 0
            or global_version == config.sync.stop_after_outer_steps
        )

    def run_and_publish(
        self,
        *,
        global_model: GlobalModel,
        global_parameters: torch.Tensor,
        syncer_owner_id: str,
        leader_epoch: int,
    ) -> ValidationRecord | None:
        """Evaluate one due committed global and publish or recover its sole result record."""

        if self._closed or self.model is None or self.reader is None or self.device is None:
            raise RuntimeError("ValidationRunner is closed")
        if not self.is_due(global_version=global_model.version):
            raise ValueError("validation was requested for a version outside cadence")
        if (
            not isinstance(syncer_owner_id, str)
            or not syncer_owner_id
            or syncer_owner_id in {".", ".."}
            or "/" in syncer_owner_id
            or "\\" in syncer_owner_id
            or isinstance(leader_epoch, bool)
            or not isinstance(leader_epoch, int)
            or leader_epoch < 0
            or not canonical_relative_path(global_model.weight_relative_path)
        ):
            raise ValueError("validation global or leader identity is invalid")
        if global_model.version in self._attempted_versions:
            raise RuntimeError("validation version was already attempted by this Syncer")
        self._attempted_versions.add(global_model.version)
        dataset_size = int(self.reader.block_count)
        batch_size = int(self.runtime_run.config.validation.val_batch_size)
        max_batches = int(self.runtime_run.config.validation.max_val_batches)
        configured_max_examples = batch_size * max_batches
        selected_examples = min(dataset_size, configured_max_examples)
        started = float(self._monotonic())
        try:
            assert self.param_index is not None
            self._parameter_loader(self.model, global_parameters, self.param_index)
            result = self._evaluator(
                self.model,
                self.reader,
                self.runtime_run.config,
                device=self.device,
                monotonic=self._monotonic,
            )
            if not isinstance(result, ValidationResult):
                raise TypeError("validation evaluator must return ValidationResult")
        except Exception as exc:
            duration = max(0.0, float(self._monotonic()) - started)
            result = ValidationResult(
                status="failed",
                dataset_size=dataset_size,
                configured_max_examples=configured_max_examples,
                selected_examples=selected_examples,
                batch_count=0,
                target_token_count=0,
                duration_seconds=duration,
                error_category=type(exc).__name__,
            )
        timestamp = float(self._wall_clock())
        relative = f"diagnostics/validation/g{global_model.version}.json"
        record = ValidationRecord(
            global_version=global_model.version,
            weight_relative_path=global_model.weight_relative_path,
            result_relative_path=relative,
            syncer_owner_id=syncer_owner_id,
            leader_epoch=leader_epoch,
            timestamp=timestamp,
            result=result,
        )
        payload = _record_payload(self.runtime_run, record)
        path = self.runtime_run.paths.resolve_relative(relative)
        try:
            self._publisher(path, orjson.dumps(payload, option=orjson.OPT_SORT_KEYS) + b"\n")
        except Exception as exc:
            recovered = _read_record(path, runtime_run=self.runtime_run, expected=record)
            if recovered is not None:
                return recovered
            self._logger.error(
                "validation publication failed stage=publish error_category=%s",
                type(exc).__name__,
            )
            return None
        return record

    def close(self) -> None:
        """Best-effort close the reader and release retained validation references once."""

        if self._closed:
            return
        self._closed = True
        reader, self.reader = self.reader, None
        try:
            if reader is not None:
                reader.close()
        except Exception as exc:
            self._logger.warning(
                "validation close failed error_category=%s", type(exc).__name__
            )
        self.model = None
        self.param_index = None
        self.device = None


def _evaluate_validation(
    model: torch.nn.Module,
    reader: Any,
    config: Any,
    *,
    device: torch.device,
    monotonic: Callable[[], float],
) -> ValidationResult:
    """Compute token-weighted causal loss over the configured fixed prefix."""

    batch_size = int(config.validation.val_batch_size)
    max_batches = int(config.validation.max_val_batches)
    dataset_size = int(reader.block_count)
    configured_max_examples = batch_size * max_batches
    selected_examples = min(dataset_size, configured_max_examples)
    batch_count = 0
    target_token_count = 0
    weighted_losses: list[float] = []
    was_training = model.training
    started = float(monotonic())
    try:
        model.eval()
        torch.cuda.synchronize(device)
        started = float(monotonic())
        with torch.inference_mode():
            for start in range(0, selected_examples, batch_size):
                stop = min(selected_examples, start + batch_size)
                input_ids = reader.read_blocks(range(start, stop)).to(device)
                output = model(input_ids=input_ids, labels=input_ids, use_cache=False)
                loss = getattr(output, "loss", None)
                if loss is None or loss.numel() != 1:
                    raise RuntimeError("validation forward must return one scalar loss")
                value = float(loss.detach().to(device="cpu", dtype=torch.float64).item())
                if not math.isfinite(value) or value < 0.0:
                    raise RuntimeError("validation loss must be finite and nonnegative")
                target_tokens = int(input_ids.shape[0]) * (int(input_ids.shape[1]) - 1)
                if target_tokens <= 0:
                    raise RuntimeError("validation batch has no causal target tokens")
                weighted_losses.append(value * target_tokens)
                batch_count += 1
                target_token_count += target_tokens
        torch.cuda.synchronize(device)
    finally:
        model.train(was_training)
    duration = float(monotonic()) - started
    loss = math.fsum(weighted_losses) / target_token_count
    return ValidationResult(
        status="succeeded",
        dataset_size=dataset_size,
        configured_max_examples=configured_max_examples,
        selected_examples=selected_examples,
        batch_count=batch_count,
        target_token_count=target_token_count,
        duration_seconds=duration,
        loss=loss,
        ppl=math.exp(loss),
    )


def _record_payload(runtime_run: RuntimeRun, record: ValidationRecord) -> dict[str, object]:
    """Build the fixed standalone JSON envelope for one immutable result."""

    payload: dict[str, object] = {
        "schema_version": 1,
        "run_id": runtime_run.config.run.run_id,
        "global_version": record.global_version,
        "weight_relative_path": record.weight_relative_path,
        "syncer_owner_id": record.syncer_owner_id,
        "leader_epoch": record.leader_epoch,
        "timestamp": record.timestamp,
        **asdict(record.result),
    }
    return {key: value for key, value in payload.items() if value is not None}


def _read_record(
    path: Path,
    *,
    runtime_run: RuntimeRun,
    expected: ValidationRecord,
) -> ValidationRecord | None:
    """Recover only one complete existing record with exact run and global identity."""

    if path.is_symlink() or not path.is_file():
        return None
    try:
        payload = orjson.loads(path.read_bytes())
        if not isinstance(payload, dict) or payload.get("schema_version") != 1:
            return None
        if (
            payload.get("run_id") != runtime_run.config.run.run_id
            or payload.get("global_version") != expected.global_version
            or payload.get("weight_relative_path") != expected.weight_relative_path
            or payload.get("syncer_owner_id") != expected.syncer_owner_id
            or payload.get("leader_epoch") != expected.leader_epoch
        ):
            return None
        result = ValidationResult(
            status=payload["status"],
            dataset_size=payload["dataset_size"],
            configured_max_examples=payload["configured_max_examples"],
            selected_examples=payload["selected_examples"],
            batch_count=payload["batch_count"],
            target_token_count=payload["target_token_count"],
            duration_seconds=payload["duration_seconds"],
            loss=payload.get("loss"),
            ppl=payload.get("ppl"),
            error_category=payload.get("error_category"),
        )
        record = ValidationRecord(
            global_version=payload["global_version"],
            weight_relative_path=payload["weight_relative_path"],
            result_relative_path=expected.result_relative_path,
            syncer_owner_id=payload["syncer_owner_id"],
            leader_epoch=payload["leader_epoch"],
            timestamp=payload["timestamp"],
            result=result,
        )
        if _record_payload(runtime_run, record) != payload:
            return None
        return record
    except (KeyError, OSError, TypeError, ValueError, orjson.JSONDecodeError):
        return None


def _validation_logger(run_id: str | None) -> logging.Logger:
    """Create one non-propagating validation logger bound to standard output."""

    logger = logging.Logger(f"fs_diloco.validation.{run_id or 'unresolved'}")
    logger.propagate = False
    logger.addHandler(logging.StreamHandler(sys.stdout))
    return logger


def _ppl_matches_loss(ppl: float, loss: float) -> bool:
    """Compare PPL with exp(loss) without leaking overflow from validation."""

    try:
        return math.isclose(ppl, math.exp(loss), rel_tol=1.0e-12)
    except (OverflowError, TypeError):
        return False
