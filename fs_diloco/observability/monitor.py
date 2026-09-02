"""Own optional per-cycle diagnostics, validation, and W&B reporting."""

from __future__ import annotations

import logging
import math
import re
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import orjson
import structlog
import torch

from ..modeling.param_index import load_flat_into_model
from ..storage.atomic_io import ensure_dir
from ..storage.authority import GlobalModel, SyncerContribution, SyncerControlObservation
from ..storage.data_artifact import (
    DataArtifactReader,
    load_data_artifact,
    validation_artifact_config,
)
from ..storage.run_initializer import RuntimeRun


_LEARNER_AGGREGATE_FIELDS = (
    "cycle_mean_loss",
    "cycle_peak_gpu_memory_allocated_bytes",
    "cycle_duration_seconds",
)
_SYNCER_COPIED_PREFIXES = ("train/", "learner/", "merge/", "learning_rate/", "validation/")
_LEARNER_REQUIRED_EVENTS = {
    "global_model_loaded",
    "inner_cycle_completed",
    "update_published",
    "state_transition",
}
_LEARNER_STATES = {
    "inner_training",
    "declared_continuing",
    "post_publish_wait",
    "published_continuing",
    "final_wait",
    "completed",
    "error",
}


def _finite_nonnegative(value: Any) -> bool:
    """Return whether a value is a finite nonnegative non-boolean number."""

    return bool(
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
        and float(value) >= 0.0
    )


def _nonnegative_integer(value: Any) -> bool:
    """Return whether a value is a nonnegative non-boolean integer."""

    return not isinstance(value, bool) and isinstance(value, int) and value >= 0


def _finite_positive(value: Any) -> bool:
    """Return whether a value is a finite positive non-boolean number."""

    return _finite_nonnegative(value) and float(value) > 0.0


def _positive_integer(value: Any) -> bool:
    """Return whether a value is a positive non-boolean integer."""

    return _nonnegative_integer(value) and value > 0


class _RaisingFileHandler(logging.FileHandler):
    """Surface write failures so the protocol can diagnose lost detail evidence."""

    def handleError(self, record: logging.LogRecord) -> None:
        """Reraise the active sink exception instead of printing to stderr."""

        del record
        raise


def _render_json(_logger: Any, _method: str, event: dict[str, Any]) -> str:
    """Render one structlog event with orjson and no synthetic event field."""

    event.pop("event", None)
    return orjson.dumps(event).decode("utf-8")


def _slug(value: str) -> str:
    """Normalize one immutable W&B identity component."""

    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    if not slug:
        raise ValueError("W&B identity component normalizes to an empty slug")
    return slug


def wandb_identity(config: Any, created_at: float) -> tuple[str, str]:
    """Derive the stable W&B project and run name from immutable run inputs."""

    created = datetime.fromtimestamp(created_at, tz=timezone.utc)
    dataset = _slug(config.data.dataset_name)
    if config.data.dataset_config_name is not None:
        dataset = f"{dataset}-{_slug(config.data.dataset_config_name)}"
    project = f"fsd-{_slug(config.model.name_or_path)}-{dataset}-{created:%Y%m}"
    name = "-".join(
        (
            _slug(config.run.name),
            _slug(config.inner_optimizer.name),
            _slug(config.run.run_id),
            created.strftime("%y%m%d%H%M"),
        )
    )
    return project, name


def evaluate_validation(
    model: torch.nn.Module,
    reader: Any,
    config: Any,
    *,
    global_version: int,
    device: torch.device,
    monotonic: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    """Evaluate one fixed sequential subset and return success or failure evidence."""

    batch_size = int(config.validation.val_batch_size)
    max_batches = int(config.validation.max_val_batches)
    dataset_size = int(reader.block_count)
    configured_max_examples = batch_size * max_batches
    selected_examples = min(dataset_size, configured_max_examples)
    record: dict[str, Any] = {
        "status": "failed",
        "dataset_size": dataset_size,
        "configured_max_examples": configured_max_examples,
        "selected_examples": selected_examples,
        "batch_count": 0,
        "target_token_count": 0,
    }
    started_at = monotonic()
    was_training = model.training
    try:
        model.eval()
        if device.type == "cuda":
            torch.cuda.synchronize(device)
            started_at = monotonic()
        weighted_losses: list[float] = []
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
                record["batch_count"] += 1
                record["target_token_count"] += target_tokens
        if device.type == "cuda":
            torch.cuda.synchronize(device)
        mean_loss = math.fsum(weighted_losses) / int(record["target_token_count"])
        perplexity = math.exp(mean_loss)
        if not math.isfinite(mean_loss) or not math.isfinite(perplexity):
            raise RuntimeError("validation aggregate metrics must be finite")
        record.update(status="succeeded", loss=mean_loss, ppl=perplexity)
    except Exception as exc:
        record.update(error_category=type(exc).__name__, error=str(exc))
    finally:
        model.train(was_training)
        record["duration_seconds"] = monotonic() - started_at
    duration = record["duration_seconds"]
    if not math.isfinite(duration) or duration < 0.0:
        raise RuntimeError("validation duration must be finite and nonnegative")
    record["global_version"] = global_version
    return record


class Monitor:
    """Own one actor's optional detail and Syncer reporting lifecycle."""

    def __init__(
        self,
        runtime_run: RuntimeRun,
        telemetry: Any,
        *,
        actor_kind: str,
        actor_id: str,
        device: torch.device | None = None,
        wall_clock: Callable[[], float] = time.time,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        wandb_init: Callable[..., Any] | None = None,
        validation_reader_factory: Callable[[Any], Any] | None = None,
        validation_evaluator: Callable[..., dict[str, Any]] = evaluate_validation,
    ) -> None:
        """Bind one immutable actor and initialize enabled cycle tracking."""

        if (
            actor_kind not in {"learner", "syncer"}
            or not actor_id
            or actor_id in {".", ".."}
            or "/" in actor_id
            or "\\" in actor_id
        ):
            raise ValueError("Monitor requires a Learner or Syncer actor identity")
        self.runtime_run = runtime_run  # Resolved configuration and canonical paths.
        self.telemetry = telemetry  # Best-effort always-on operational diagnostics.
        self.actor_kind = actor_kind  # Fixed row identity and diagnostics namespace.
        self.actor_id = actor_id  # Fixed actor-specific filename and row identity.
        self.enabled = bool(runtime_run.config.detail_debug_info)  # Detail collection gate.
        self._wall_clock = wall_clock  # Injectable Unix timestamp source.
        self._monotonic = monotonic  # Injectable duration source.
        self._sleep = sleep  # Bounded Learner-detail readback wait seam.
        self._device = device  # Process-local CUDA peak source when available.
        self._wandb_init = wandb_init  # Test seam or lazily imported SDK entry point.
        self._reader_factory = validation_reader_factory  # Validation artifact seam.
        self._evaluator = validation_evaluator  # Fixed validation computation.
        self._handler: _RaisingFileHandler | None = None  # Sole local detail sink.
        self._logger: Any | None = None  # Per-instance structlog wrapper.
        self._wandb_run: Any | None = None  # Active SDK run after successful setup.
        self._validation_reader: Any | None = None  # Fixed validation block reader.
        self._validation_model: torch.nn.Module | None = None  # Retained validation model.
        self._param_index: dict[str, Any] | None = None  # Validation parameter layout.
        self._started = False  # Syncer setup completed exactly once.
        self._finalized = False  # Terminal output was already attempted.
        self._key_events: list[dict[str, Any]] = []  # Ordered current-cycle markers.
        self._weighted_loss_sum = 0.0  # Successful-step example-weighted numerator.
        self._example_count = 0  # Successful examples in the publication cycle.
        self._target_cycle: dict[str, Any] | None = None  # Complete target Syncer row.
        self._cycle_started_at = self._wall_clock() if self.enabled else 0.0
        self._cycle_started_monotonic = self._monotonic() if self.enabled else 0.0
        if self.enabled:
            try:
                self._open_detail_sink()
            except Exception as exc:
                self._event(
                    "detail_debug_initialization_failed",
                    error_category=type(exc).__name__,
                    error=str(exc),
                )
            self._reset_cuda_peak()

    def record_key_event(self, name: str, **fields: Any) -> None:
        """Append one ordered Learner marker only while detail is enabled."""

        if not self.enabled:
            return
        event = {"name": name, "timestamp": self._wall_clock(), **fields}
        self._validate_finite(event)
        self._key_events.append(event)

    def record_state_transition(self, state: str) -> None:
        """Record one visited Learner lifecycle state."""

        self.record_key_event("state_transition", state=state)

    def prepare_step_loss(
        self,
        device_losses: Sequence[torch.Tensor],
        *,
        examples: int,
    ) -> tuple[float, int] | None:
        """Prepare enabled detail statistics with one stacked host transfer."""

        if not self.enabled:
            return None
        if not device_losses:
            raise ValueError("a successful step must contain at least one micro-batch loss")
        if isinstance(examples, bool) or not isinstance(examples, int) or examples <= 0:
            raise ValueError("a successful step must contain a positive example count")
        stacked = torch.stack(tuple(device_losses))
        materialized = stacked.to(device="cpu", dtype=torch.float64)
        if not bool(torch.isfinite(materialized).all()) or bool((materialized < 0.0).any()):
            raise RuntimeError("model returned a non-finite or negative training loss")
        losses = [float(value) for value in materialized.tolist()]
        step_mean = math.fsum(losses) / len(losses)
        return step_mean, examples

    def record_successful_step(self, prepared: tuple[float, int] | None) -> None:
        """Accumulate prepared loss only after optimizer and scheduler success."""

        if not self.enabled:
            return
        if prepared is None:
            raise ValueError("enabled detail requires prepared step loss")
        step_mean, examples = prepared
        self._weighted_loss_sum = math.fsum((self._weighted_loss_sum, step_mean * examples))
        self._example_count += examples

    def discard_learner_cycle(self) -> None:
        """Drop unpublishable lineage detail when a newer global replaces its base."""

        if not self.enabled:
            return
        self._weighted_loss_sum = 0.0
        self._example_count = 0

    def emit_learner_cycle(
        self,
        *,
        base_global_version: int,
        update_relative_path: str,
        steps_since_base_at_snapshot: int,
        tokens_since_base_at_snapshot: int,
        resume_cursor: int,
        completed_local_optimizer_steps: int,
    ) -> dict[str, Any] | None:
        """Attempt the post-commit Learner row and reset only its loss accumulator."""

        if not self.enabled:
            return None
        try:
            if self._example_count <= 0:
                raise ValueError("cycle loss has no successful examples")
            mean_loss = self._weighted_loss_sum / self._example_count
            if not math.isfinite(mean_loss) or mean_loss < 0.0:
                raise ValueError("cycle mean loss is invalid")
            ended_at = self._wall_clock()
            row = {
                "base_global_version": base_global_version,
                "update_relative_path": update_relative_path,
                "steps_since_base_at_snapshot": steps_since_base_at_snapshot,
                "tokens_since_base_at_snapshot": tokens_since_base_at_snapshot,
                "resume_cursor": resume_cursor,
                "completed_local_optimizer_steps": completed_local_optimizer_steps,
                "cycle_started_at": self._cycle_started_at,
                "cycle_ended_at": ended_at,
                "cycle_duration_seconds": self._duration(),
                "cycle_peak_gpu_memory_allocated_bytes": self._peak_bytes(),
                "cycle_mean_loss": mean_loss,
                "key_events": list(self._key_events),
            }
            emitted = self._try_emit("learner_cycle", row)
            if emitted is not None:
                self._key_events.clear()
                self._restart_cycle()
            return emitted
        except Exception as exc:
            self._event(
                "detail_debug_write_failed",
                detail_event_type="learner_cycle",
                error_category=type(exc).__name__,
                error=str(exc),
            )
            return None
        finally:
            self._weighted_loss_sum = 0.0
            self._example_count = 0

    def start(self, prepared: Any) -> None:
        """Initialize enabled Syncer validation and reporting resources."""

        if self.actor_kind != "syncer" or self._started:
            raise RuntimeError("Syncer Monitor was already started or has the wrong role")
        config = self.runtime_run.config
        self._device = prepared.device
        if config.validation.enabled:
            if prepared.device.type != "cuda" or not torch.cuda.is_available():
                raise RuntimeError("validation requires an available Syncer CUDA device")
            if prepared.model is None:
                raise RuntimeError("validation requires the retained Syncer model")
            artifact_config = validation_artifact_config(config)
            self._validation_reader = (
                self._reader_factory(artifact_config)
                if self._reader_factory is not None
                else DataArtifactReader(load_data_artifact(artifact_config))
            )
            if int(self._validation_reader.block_count) <= 0:
                raise RuntimeError("validation dataset must not be empty")
            self._validation_model = prepared.model
            self._param_index = prepared.param_index
        if self.enabled and config.wandb.enabled:
            try:
                self._start_wandb(prepared.control.run_state.created_at)
            except Exception as exc:
                self._event(
                    "wandb_initialization_failed",
                    error_category=type(exc).__name__,
                    error=str(exc),
                )
        self._started = True

    def after_commit(
        self,
        global_model: GlobalModel,
        candidates: tuple[SyncerContribution, ...],
        theta: torch.Tensor,
        *,
        merge_duration_seconds: float,
    ) -> dict[str, Any] | None:
        """Evaluate due validation, then emit one post-commit Syncer detail row."""

        if not self._started or self._finalized:
            raise RuntimeError("Syncer Monitor is not open for committed output")
        version = global_model.version
        validation = self._evaluate_due_validation(version, theta)
        if not self.enabled:
            return None
        learner_rows = self._read_selected_learner_rows(candidates)
        if learner_rows is None:
            self._emit_incomplete_cycle(
                global_model,
                candidates,
                validation,
                merge_duration_seconds,
            )
            return None
        row = self._complete_syncer_row(
            global_model,
            candidates,
            learner_rows,
            validation,
            merge_duration_seconds=merge_duration_seconds,
        )
        emitted = self._try_emit("syncer_cycle", row)
        if emitted is None:
            return None
        if version == self.runtime_run.config.sync.stop_after_outer_steps:
            self._target_cycle = emitted
        self._restart_cycle()
        self._try_log_wandb(emitted)
        return emitted

    def finalize(self, control: SyncerControlObservation) -> dict[str, Any] | None:
        """Emit terminal detail copied from the unique complete target-cycle row."""

        if not self._started or self._finalized:
            raise RuntimeError("Syncer Monitor cannot be finalized in its current state")
        state = control.run_state
        target = self.runtime_run.config.sync.stop_after_outer_steps
        if state.phase != "finalized" or control.global_model.version != target:
            raise RuntimeError("Monitor finalization requires the finalized configured horizon")
        if state.finalized_at is None or state.training_time_seconds is None:
            raise RuntimeError("finalized authority time metrics are incomplete")
        self._finalized = True
        if not self.enabled:
            return None
        source = self._target_cycle or self._recover_target_cycle(target)
        if source is None:
            return None
        copied = {
            key: value for key, value in source.items() if key.startswith(_SYNCER_COPIED_PREFIXES)
        }
        row = {
            "global/step": target,
            "global_weights_path": control.global_model.weight_relative_path,
            "finalized_at": state.finalized_at,
            "training_time_seconds": state.training_time_seconds,
            "final_validation_status": source.get("validation/status", "missing"),
            **copied,
        }
        emitted = self._try_emit("syncer_finalized", row)
        if emitted is not None and self._wandb_run is not None:
            try:
                self._wandb_run.summary.update(emitted)
                self._event("wandb_summary_updated", debug_row=emitted)
            except Exception as exc:
                self._wandb_failure("wandb_summary_failed", exc, debug_row=emitted)
        return emitted

    def finish(self) -> None:
        """Best-effort close detail, validation, and W&B resources."""

        if self.actor_kind == "learner" and self.enabled and self._key_events:
            try:
                row = {
                    "cycle_started_at": self._cycle_started_at,
                    "cycle_ended_at": self._wall_clock(),
                    "cycle_duration_seconds": self._duration(),
                    "cycle_peak_gpu_memory_allocated_bytes": self._peak_bytes(),
                    "key_events": list(self._key_events),
                }
                self._try_emit("learner_lifecycle", row)
            except Exception as exc:
                self._event(
                    "detail_debug_write_failed",
                    detail_event_type="learner_lifecycle",
                    error_category=type(exc).__name__,
                    error=str(exc),
                )
            self._key_events.clear()
        if self._validation_reader is not None:
            try:
                self._validation_reader.close()
            except Exception as exc:
                self._event(
                    "validation_reader_close_failed",
                    error_category=type(exc).__name__,
                    error=str(exc),
                )
            self._validation_reader = None
        if self._wandb_run is not None:
            try:
                self._wandb_run.finish()
                self._event("wandb_finished")
            except Exception as exc:
                self._wandb_failure("wandb_finish_failed", exc)
            self._wandb_run = None
        if self._handler is not None:
            try:
                self._handler.flush()
                self._handler.close()
            except Exception as exc:
                self._event(
                    "detail_debug_close_failed",
                    error_category=type(exc).__name__,
                    error=str(exc),
                )
            self._handler = None

    def _open_detail_sink(self) -> None:
        """Create this actor's private non-propagating JSONL logger."""

        path = self.runtime_run.paths.diagnostics / self.actor_kind / f"{self.actor_id}.debug.jsonl"
        ensure_dir(path.parent)
        if path.is_symlink():
            raise RuntimeError("detail JSONL path must not be a symbolic link")
        handler = _RaisingFileHandler(path, mode="a", encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger = logging.Logger(f"fs_diloco.detail.{self.actor_kind}.{self.actor_id}")
        logger.propagate = False
        logger.addHandler(handler)
        self._handler = handler
        self._logger = structlog.wrap_logger(logger, processors=[_render_json])

    def _try_emit(self, event_type: str, fields: Mapping[str, Any]) -> dict[str, Any] | None:
        """Emit one finite canonical row or diagnose the lost non-authoritative output."""

        row = {
            "timestamp": self._wall_clock(),
            "actor_kind": self.actor_kind,
            "actor_id": self.actor_id,
            "event_type": event_type,
            **dict(fields),
        }
        try:
            self._validate_finite(row)
            if self._logger is None or self._handler is None:
                raise RuntimeError("detail logger is unavailable")
            self._logger.info("", **row)
            self._handler.flush()
            return row
        except Exception as exc:
            self._event(
                "detail_debug_write_failed",
                detail_event_type=event_type,
                error_category=type(exc).__name__,
                error=str(exc),
            )
            return None

    def _evaluate_due_validation(
        self,
        version: int,
        theta: torch.Tensor,
    ) -> dict[str, Any] | None:
        """Run configured target/cadence validation independently of detail output."""

        config = self.runtime_run.config
        if not config.validation.enabled or not (
            version % config.validation.interval_global_steps == 0
            or version == config.sync.stop_after_outer_steps
        ):
            return None
        assert self._validation_model is not None
        assert self._validation_reader is not None
        assert self._param_index is not None
        assert self._device is not None
        try:
            load_flat_into_model(self._validation_model, theta, self._param_index)
            record = self._evaluator(
                self._validation_model,
                self._validation_reader,
                config,
                global_version=version,
                device=self._device,
            )
        except Exception as exc:
            batch_size = int(config.validation.val_batch_size)
            max_batches = int(config.validation.max_val_batches)
            dataset_size = int(self._validation_reader.block_count)
            record = {
                "status": "failed",
                "dataset_size": dataset_size,
                "configured_max_examples": batch_size * max_batches,
                "selected_examples": min(dataset_size, batch_size * max_batches),
                "batch_count": 0,
                "target_token_count": 0,
                "duration_seconds": 0.0,
                "global_version": version,
                "error_category": type(exc).__name__,
                "error": str(exc),
            }
        return record

    def _read_selected_learner_rows(
        self,
        candidates: tuple[SyncerContribution, ...],
    ) -> list[dict[str, Any]] | None:
        """Read exact selected-base Learner rows with one bounded retry."""

        rows, missing = self._scan_selected_learner_rows(candidates)
        if missing:
            self._sleep(float(self.runtime_run.config.sync.scan_interval_seconds))
            rows, missing = self._scan_selected_learner_rows(candidates)
        if missing:
            self._event(
                "detail_debug_sources_incomplete",
                base_global_version=candidates[0].base_global_version if candidates else None,
                selected_learner_ids=[candidate.learner_id for candidate in candidates],
                missing_learner_ids=missing,
            )
            return None
        return rows

    def _scan_selected_learner_rows(
        self,
        candidates: tuple[SyncerContribution, ...],
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """Return newest complete exact-base rows and unresolved selected identities."""

        rows: list[dict[str, Any]] = []
        missing: list[str] = []
        for candidate in candidates:
            path = (
                self.runtime_run.paths.diagnostics
                / "learner"
                / f"{candidate.learner_id}.debug.jsonl"
            )
            newest = self._newest_learner_cycle(
                path,
                learner_id=candidate.learner_id,
                base_global_version=candidate.base_global_version,
            )
            if newest is None:
                missing.append(candidate.learner_id)
            else:
                rows.append(newest)
        return rows, missing

    def _newest_learner_cycle(
        self,
        path: Path,
        *,
        learner_id: str,
        base_global_version: int,
    ) -> dict[str, Any] | None:
        """Return the last complete matching Learner row, ignoring damaged records."""

        if not path.is_file() or path.is_symlink():
            return None
        newest: dict[str, Any] | None = None
        try:
            with path.open("rb") as handle:
                for line in handle:
                    try:
                        row = orjson.loads(line)
                    except orjson.JSONDecodeError:
                        continue
                    if self._valid_learner_cycle(row, learner_id, base_global_version):
                        newest = row
        except OSError:
            return None
        return newest

    @staticmethod
    def _valid_learner_cycle(row: Any, learner_id: str, base: int) -> bool:
        """Classify one parseable row as a complete aggregation source."""

        required = {
            "timestamp",
            "actor_kind",
            "actor_id",
            "event_type",
            "base_global_version",
            "update_relative_path",
            "steps_since_base_at_snapshot",
            "tokens_since_base_at_snapshot",
            "resume_cursor",
            "completed_local_optimizer_steps",
            "cycle_started_at",
            "cycle_ended_at",
            "cycle_duration_seconds",
            "cycle_peak_gpu_memory_allocated_bytes",
            "cycle_mean_loss",
            "key_events",
        }
        if not isinstance(row, dict) or not required.issubset(row):
            return False
        if (
            row.get("actor_kind") != "learner"
            or row.get("actor_id") != learner_id
            or row.get("event_type") != "learner_cycle"
            or row.get("base_global_version") != base
            or not _finite_nonnegative(row["timestamp"])
            or not isinstance(row["update_relative_path"], str)
            or not row["update_relative_path"]
            or not _positive_integer(row["steps_since_base_at_snapshot"])
            or not _positive_integer(row["tokens_since_base_at_snapshot"])
            or not _nonnegative_integer(row["resume_cursor"])
            or not _nonnegative_integer(row["completed_local_optimizer_steps"])
            or not _finite_nonnegative(row["cycle_started_at"])
            or not _finite_nonnegative(row["cycle_ended_at"])
            or row["cycle_ended_at"] < row["cycle_started_at"]
            or row["timestamp"] < row["cycle_ended_at"]
            or not _finite_nonnegative(row["cycle_mean_loss"])
            or not _finite_nonnegative(row["cycle_duration_seconds"])
            or not _nonnegative_integer(row["cycle_peak_gpu_memory_allocated_bytes"])
            or not isinstance(row["key_events"], list)
            or not row["key_events"]
        ):
            return False
        names: set[str] = set()
        matching_bases: set[str] = set()
        previous_timestamp = float(row["cycle_started_at"])
        for event in row["key_events"]:
            if not isinstance(event, dict):
                return False
            name = event.get("name")
            timestamp = event.get("timestamp")
            if not isinstance(name, str):
                return False
            expected_fields = {
                "global_model_loaded": {"name", "timestamp", "version"},
                "inner_cycle_completed": {
                    "name",
                    "timestamp",
                    "base_global_version",
                },
                "update_published": {"name", "timestamp", "base_global_version"},
                "state_transition": {"name", "timestamp", "state"},
            }.get(name)
            if (
                expected_fields is None
                or set(event) != expected_fields
                or not _finite_nonnegative(timestamp)
                or float(timestamp) < previous_timestamp
                or float(timestamp) > float(row["cycle_ended_at"])
            ):
                return False
            for key, value in event.items():
                if key.endswith("version") and not _nonnegative_integer(value):
                    return False
                if key == "state" and value not in _LEARNER_STATES:
                    return False
            if name == "global_model_loaded" and event["version"] == base:
                matching_bases.add(name)
            if name in {"inner_cycle_completed", "update_published"} and (
                event["base_global_version"] == base
            ):
                matching_bases.add(name)
            names.add(name)
            previous_timestamp = float(timestamp)
        return _LEARNER_REQUIRED_EVENTS.issubset(names) and {
            "global_model_loaded",
            "inner_cycle_completed",
            "update_published",
        }.issubset(matching_bases)

    def _complete_syncer_row(
        self,
        global_model: GlobalModel,
        candidates: tuple[SyncerContribution, ...],
        learner_rows: list[dict[str, Any]],
        validation: dict[str, Any] | None,
        *,
        merge_duration_seconds: float,
    ) -> dict[str, Any]:
        """Build metrics from the exact selected population and current Syncer cycle."""

        count = len(candidates)
        if count == 0 or len(learner_rows) != count:
            raise ValueError("complete Syncer reporting requires every selected Learner")
        values = {
            field: [float(row[field]) for row in learner_rows]
            for field in _LEARNER_AGGREGATE_FIELDS
        }
        row = self._merge_fields(global_model, candidates, merge_duration_seconds)
        row.update(
            {
                "train/mean_loss": math.fsum(values["cycle_mean_loss"]) / count,
                "learner/mean_cycle_peak_gpu_memory_allocated_bytes": (
                    math.fsum(values["cycle_peak_gpu_memory_allocated_bytes"]) / count
                ),
                "learner/mean_cycle_duration_seconds": (
                    math.fsum(values["cycle_duration_seconds"]) / count
                ),
                "learner/source_count": count,
                "learner/source_ids": [candidate.learner_id for candidate in candidates],
                "syncer/cycle_started_at": self._cycle_started_at,
                "syncer/cycle_ended_at": self._wall_clock(),
                "syncer/cycle_duration_seconds": self._duration(),
                "syncer/cycle_peak_gpu_memory_allocated_bytes": self._peak_bytes(),
            }
        )
        if validation is not None:
            row.update(self._validation_fields(validation))
        return row

    def _merge_fields(
        self,
        global_model: GlobalModel,
        candidates: tuple[SyncerContribution, ...],
        merge_duration_seconds: float,
    ) -> dict[str, Any]:
        """Build the existing merge and configured learning-rate fields."""

        if (
            not candidates
            or not math.isfinite(merge_duration_seconds)
            or merge_duration_seconds < 0
        ):
            raise ValueError("merge reporting inputs are invalid")
        row: dict[str, Any] = {
            "global/step": global_model.version,
            "merge/learner_count": len(candidates),
            "merge/token_count": sum(
                int(candidate.token_from_base_at_snapshot) for candidate in candidates
            ),
            "merge/local_optimizer_steps": sum(
                int(candidate.steps_since_base_at_snapshot) for candidate in candidates
            ),
            "merge/duration_seconds": merge_duration_seconds,
            "learning_rate/configured_outer": self.runtime_run.config.outer_optimizer.lr,
        }
        inner = self.runtime_run.config.inner_optimizer
        if inner.name == "adamw":
            row["learning_rate/configured_adamw"] = inner.fallback_adamw.lr
        else:
            row["learning_rate/configured_muon"] = inner.muon.lr
            row["learning_rate/configured_fallback_adamw"] = inner.fallback_adamw.lr
        return row

    def _emit_incomplete_cycle(
        self,
        global_model: GlobalModel,
        candidates: tuple[SyncerContribution, ...],
        validation: dict[str, Any] | None,
        merge_duration_seconds: float,
    ) -> None:
        """Write a diagnosed non-aggregate row for a committed cycle with missing detail."""

        fields = self._merge_fields(global_model, candidates, merge_duration_seconds)
        fields.update(
            {
                "base_global_version": candidates[0].base_global_version if candidates else None,
                "learner/source_ids": [candidate.learner_id for candidate in candidates],
                "detail_status": "incomplete",
                "syncer/cycle_started_at": self._cycle_started_at,
                "syncer/cycle_ended_at": self._wall_clock(),
                "syncer/cycle_duration_seconds": self._duration(),
                "syncer/cycle_peak_gpu_memory_allocated_bytes": self._peak_bytes(),
            }
        )
        if validation is not None:
            fields.update(self._validation_fields(validation))
        if self._try_emit("syncer_cycle_incomplete", fields) is not None:
            self._restart_cycle()

    @staticmethod
    def _validation_fields(record: Mapping[str, Any]) -> dict[str, Any]:
        """Map one validation result into the canonical metric namespace."""

        return {
            f"validation/{key}": value
            for key, value in record.items()
            if key not in {"global_version", "error"}
        }

    def _recover_target_cycle(self, target: int) -> dict[str, Any] | None:
        """Recover exactly one complete prior target row without Learner recomputation."""

        directory = self.runtime_run.paths.diagnostics / "syncer"
        matches: list[dict[str, Any]] = []
        if directory.is_dir() and not directory.is_symlink():
            for path in sorted(directory.glob("*.debug.jsonl")):
                if path.is_symlink() or not path.is_file():
                    continue
                try:
                    with path.open("rb") as handle:
                        for line in handle:
                            try:
                                row = orjson.loads(line)
                            except orjson.JSONDecodeError:
                                continue
                            if self._complete_target_cycle(row, target):
                                matches.append(row)
                except OSError:
                    continue
        if len(matches) != 1:
            self._event(
                "detail_debug_target_recovery_failed",
                target_global_version=target,
                matching_cycle_count=len(matches),
            )
            return None
        self._target_cycle = matches[0]
        return matches[0]

    def _complete_target_cycle(self, row: Any, target: int) -> bool:
        """Require the canonical successful Syncer aggregate fields for recovery."""

        required = {
            "timestamp",
            "actor_kind",
            "actor_id",
            "event_type",
            "global/step",
            "train/mean_loss",
            "merge/learner_count",
            "merge/token_count",
            "merge/local_optimizer_steps",
            "merge/duration_seconds",
            "learning_rate/configured_outer",
            "learner/mean_cycle_peak_gpu_memory_allocated_bytes",
            "learner/mean_cycle_duration_seconds",
            "learner/source_count",
            "learner/source_ids",
            "syncer/cycle_started_at",
            "syncer/cycle_ended_at",
            "syncer/cycle_duration_seconds",
            "syncer/cycle_peak_gpu_memory_allocated_bytes",
        }
        if not isinstance(row, dict) or not required.issubset(row):
            return False
        source_ids = row["learner/source_ids"]
        if (
            row.get("actor_kind") != "syncer"
            or not isinstance(row.get("actor_id"), str)
            or not row["actor_id"]
            or row.get("event_type") != "syncer_cycle"
            or not _positive_integer(row.get("global/step"))
            or row.get("global/step") != target
            or not _finite_nonnegative(row["timestamp"])
            or not _finite_nonnegative(row["train/mean_loss"])
            or not _positive_integer(row["merge/learner_count"])
            or not _positive_integer(row["merge/token_count"])
            or not _positive_integer(row["merge/local_optimizer_steps"])
            or not _finite_nonnegative(row["merge/duration_seconds"])
            or not _finite_nonnegative(row["learning_rate/configured_outer"])
            or not _finite_nonnegative(row["learner/mean_cycle_peak_gpu_memory_allocated_bytes"])
            or not _finite_nonnegative(row["learner/mean_cycle_duration_seconds"])
            or not _positive_integer(row["learner/source_count"])
            or not isinstance(source_ids, list)
            or len(source_ids) != row["learner/source_count"]
            or any(not isinstance(identity, str) or not identity for identity in source_ids)
            or len(set(source_ids)) != len(source_ids)
            or source_ids != sorted(source_ids)
            or row["merge/learner_count"] != row["learner/source_count"]
            or not _finite_nonnegative(row["syncer/cycle_started_at"])
            or not _finite_nonnegative(row["syncer/cycle_ended_at"])
            or row["syncer/cycle_ended_at"] < row["syncer/cycle_started_at"]
            or row["timestamp"] < row["syncer/cycle_ended_at"]
            or not _finite_nonnegative(row["syncer/cycle_duration_seconds"])
            or not _nonnegative_integer(row["syncer/cycle_peak_gpu_memory_allocated_bytes"])
        ):
            return False
        inner = self.runtime_run.config.inner_optimizer
        learning_rate_fields = (
            ("learning_rate/configured_adamw",)
            if inner.name == "adamw"
            else (
                "learning_rate/configured_muon",
                "learning_rate/configured_fallback_adamw",
            )
        )
        if any(key not in row or not _finite_nonnegative(row[key]) for key in learning_rate_fields):
            return False
        if self.runtime_run.config.validation.enabled:
            validation_counts = (
                "validation/dataset_size",
                "validation/configured_max_examples",
                "validation/selected_examples",
                "validation/batch_count",
                "validation/target_token_count",
            )
            if (
                row.get("validation/status") not in {"succeeded", "failed"}
                or not _finite_nonnegative(row.get("validation/duration_seconds"))
                or any(
                    key not in row or not _nonnegative_integer(row[key])
                    for key in validation_counts
                )
            ):
                return False
            if row["validation/status"] == "succeeded" and (
                not _finite_nonnegative(row.get("validation/loss"))
                or not _finite_positive(row.get("validation/ppl"))
                or any(not _positive_integer(row[key]) for key in validation_counts)
            ):
                return False
            if row["validation/status"] == "failed":
                category = row.get("validation/error_category")
                if not isinstance(category, str) or not category:
                    return False
        return True

    def _start_wandb(self, created_at: float) -> None:
        """Initialize one SDK run and verify its effective directory boundary."""

        if self._wandb_init is None:
            import wandb

            init = wandb.init
        else:
            init = self._wandb_init
        config = self.runtime_run.config
        project, name = wandb_identity(config, created_at)
        run = init(
            mode=config.wandb.mode,
            dir=str(self.runtime_run.paths.shared_root),
            project=project,
            name=name,
            id=config.run.run_id,
            resume="allow",
            entity=config.wandb.entity,
            tags=config.wandb.tags,
        )
        try:
            effective = Path(run.dir).resolve()
            wandb_root = (self.runtime_run.paths.shared_root / "wandb").resolve()
            if not effective.is_relative_to(wandb_root):
                raise RuntimeError("W&B effective directory escaped the run-root wandb directory")
            run.define_metric("global/step")
            for namespace in (
                "train",
                "learner",
                "syncer",
                "merge",
                "learning_rate",
                "validation",
            ):
                run.define_metric(f"{namespace}/*", step_metric="global/step")
        except Exception:
            try:
                run.finish()
            except Exception:
                pass
            raise
        self._wandb_run = run
        self._event(
            "wandb_initialized",
            mode=config.wandb.mode,
            project=project,
            run_name=name,
            run_id=config.run.run_id,
            effective_directory=str(effective),
        )

    def _try_log_wandb(self, row: dict[str, Any]) -> None:
        """Log the exact locally emitted canonical row after its JSONL write."""

        if self._wandb_run is None:
            return
        try:
            self._wandb_run.log(row)
            self._event("wandb_history_logged", debug_row=row)
        except Exception as exc:
            self._wandb_failure("wandb_history_failed", exc, debug_row=row)

    def _wandb_failure(self, event: str, exc: Exception, **fields: Any) -> None:
        """Record one SDK failure while leaving authoritative state untouched."""

        self._event(event, error_category=type(exc).__name__, error=str(exc), **fields)

    def _restart_cycle(self) -> None:
        """Begin the next duration and CUDA peak window after a completed boundary."""

        self._cycle_started_at = self._wall_clock()
        self._cycle_started_monotonic = self._monotonic()
        self._reset_cuda_peak()

    def _duration(self) -> float:
        """Return the current finite nonnegative monotonic duration."""

        value = self._monotonic() - self._cycle_started_monotonic
        if not math.isfinite(value) or value < 0.0:
            raise RuntimeError("cycle duration must be finite and nonnegative")
        return value

    def _reset_cuda_peak(self) -> None:
        """Reset this process's peak allocated-byte counter only for enabled detail."""

        if self.enabled and self._device is not None and self._device.type == "cuda":
            torch.cuda.reset_peak_memory_stats(self._device)

    def _peak_bytes(self) -> int:
        """Return process-local peak allocated bytes for this detail cycle."""

        if self._device is None or self._device.type != "cuda":
            return 0
        return int(torch.cuda.max_memory_allocated(self._device))

    @classmethod
    def _validate_finite(cls, value: Any) -> None:
        """Reject nonfinite numeric values anywhere in one JSON-compatible value."""

        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("detail JSON contains a nonfinite number")
        if isinstance(value, Mapping):
            for item in value.values():
                cls._validate_finite(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                cls._validate_finite(item)

    def _event(self, event: str, **fields: Any) -> None:
        """Write operational diagnostics without affecting protocol progress."""

        try:
            self.telemetry.event(event, **fields)
        except Exception:
            pass
