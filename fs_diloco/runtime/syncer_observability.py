"""Provide non-authoritative Syncer validation, summary, and W&B outputs."""

from __future__ import annotations

import math
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import torch

from ..modeling.param_index import load_flat_into_model
from ..storage.atomic_io import atomic_write_json, read_json
from ..storage.authority import GlobalModel, SyncerContribution, SyncerControlObservation
from ..storage.data_artifact import (
    DataArtifactReader,
    load_data_artifact,
    validation_artifact_config,
)
from ..storage.run_initializer import RuntimeRun


def _slug(value: str) -> str:
    """Normalize one immutable identity without deriving a content digest."""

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


class SyncerObservability:
    """Own one leader process's optional W&B and validation lifecycles."""

    def __init__(
        self,
        runtime_run: RuntimeRun,
        telemetry: Any,
        *,
        wandb_init: Callable[..., Any] | None = None,
        validation_reader_factory: Callable[[Any], Any] | None = None,
        validation_evaluator: Callable[..., dict[str, Any]] = evaluate_validation,
    ) -> None:
        """Bind immutable inputs and injectable non-authoritative output boundaries."""

        self.runtime_run = runtime_run  # Resolved run identity and output paths.
        self.telemetry = telemetry  # Best-effort local failure diagnostics.
        self._wandb_init = wandb_init  # Test seam or lazily imported SDK entry point.
        self._reader_factory = validation_reader_factory  # Optional artifact-reader seam.
        self._evaluator = validation_evaluator  # Fixed-subset validation implementation.
        self._wandb_run: Any | None = None  # Active SDK run after successful initialization.
        self._validation_reader: Any | None = None  # Read-only fixed validation blocks.
        self._validation_model: torch.nn.Module | None = None  # Current-weight GPU model.
        self._param_index: dict[str, Any] | None = None  # Flat-to-model parameter map.
        self._device: torch.device | None = None  # GPU owning model and current weights.
        self._started = False  # Whether the current leader completed setup.
        self._finalized = False  # Prevent any output mutation after terminal publication.
        self.wandb_failed = False  # Formal evidence flag for any SDK operation failure.
        self.summary_failed = False  # Formal evidence flag for any summary write failure.

    def start(self, prepared: Any) -> None:
        """Initialize enabled outputs only after fresh leader preparation succeeds."""

        if self._started:
            raise RuntimeError("Syncer observability was already started")
        config = self.runtime_run.config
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
            self._device = prepared.device
        if config.wandb.enabled:
            try:
                self._start_wandb(prepared.control.run_state.created_at)
            except Exception as exc:
                self.wandb_failed = True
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
    ) -> None:
        """Publish derived outputs after one global pointer has committed."""

        if not self._started or self._finalized:
            raise RuntimeError("Syncer observability is not open for committed output")
        row = self._merge_row(
            global_model,
            candidates,
            merge_duration_seconds=merge_duration_seconds,
        )
        config = self.runtime_run.config
        version = global_model.version
        if config.validation.enabled and (
            version % config.validation.interval_global_steps == 0
            or version == config.sync.stop_after_outer_steps
        ):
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
            self._try_write_validation_summary(version, record)
            row.update(self._validation_row(record))
        self._try_log_wandb(row)

    def finalize(self, control: SyncerControlObservation) -> None:
        """Copy finalized production state to derived outputs exactly once."""

        if not self._started or self._finalized:
            raise RuntimeError("Syncer observability cannot be finalized in its current state")
        state = control.run_state
        if (
            state.phase != "finalized"
            or control.global_model.version != self.runtime_run.config.sync.stop_after_outer_steps
        ):
            raise RuntimeError("derived finalization requires the finalized configured horizon")
        required = (
            state.finalized_at,
            state.training_time_seconds,
            state.final_mean_loss,
            state.final_report_count,
        )
        if any(value is None for value in required):
            raise RuntimeError("finalized production metrics are incomplete")
        if self.runtime_run.config.validation.enabled:
            self._try_write_final_summary(control)
        if self._wandb_run is not None:
            try:
                validation_status = self._final_validation_status(control.global_model.version)
                summary = {
                    "training_time_seconds": state.training_time_seconds,
                    "final_mean_train_loss": state.final_mean_loss,
                    "final_report_count": state.final_report_count,
                    "final_validation_status": validation_status,
                }
                self._wandb_run.summary.update(summary)
                self._event(
                    "wandb_summary_updated",
                    final_global_version=control.global_model.version,
                    **summary,
                )
            except Exception as exc:
                self._wandb_failure("wandb_summary_failed", exc)
        self._finalized = True

    def finish(self) -> None:
        """Best-effort close enabled non-authoritative resources."""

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
            for namespace in ("train", "merge", "learning_rate", "validation"):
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

    def _merge_row(
        self,
        global_model: GlobalModel,
        candidates: tuple[SyncerContribution, ...],
        *,
        merge_duration_seconds: float,
    ) -> dict[str, Any]:
        """Build one complete post-commit W&B row from the exact selected freeze."""

        if (
            not candidates
            or not math.isfinite(merge_duration_seconds)
            or merge_duration_seconds < 0
        ):
            raise ValueError("merge reporting inputs are invalid")
        losses = [candidate.cycle_mean_loss for candidate in candidates]
        if any(loss is None or not math.isfinite(loss) or loss < 0.0 for loss in losses):
            raise ValueError("selected candidate loss is invalid")
        row: dict[str, Any] = {
            "global/step": global_model.version,
            "train/mean_loss": math.fsum(loss for loss in losses if loss is not None) / len(losses),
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

    @staticmethod
    def _validation_row(record: dict[str, Any]) -> dict[str, Any]:
        """Map one local validation record to its same-source W&B fields."""

        return {
            f"validation/{key}": value
            for key, value in record.items()
            if key not in {"global_version", "error"}
        }

    def _try_log_wandb(self, row: dict[str, Any]) -> None:
        """Attempt one history write without changing committed protocol state."""

        if self._wandb_run is None:
            return
        try:
            self._wandb_run.log(row)
            self._event("wandb_history_logged", **row)
        except Exception as exc:
            self._wandb_failure(
                "wandb_history_failed",
                exc,
                global_version=row["global/step"],
            )

    def _try_write_validation_summary(self, version: int, record: dict[str, Any]) -> None:
        """Attempt one atomic periodic summary update before W&B reporting."""

        try:
            payload = self._load_summary()
            records = payload["validation_by_global_version"]
            key = str(version)
            if key in records:
                raise RuntimeError("summary already contains this global validation version")
            records[key] = record
            payload["training_status"] = "running"
            payload["latest_global_version"] = version
            atomic_write_json(self._summary_path, payload)
        except Exception as exc:
            self.summary_failed = True
            self._event(
                "validation_summary_failed",
                global_version=version,
                error_category=type(exc).__name__,
                error=str(exc),
            )

    def _try_write_final_summary(self, control: SyncerControlObservation) -> None:
        """Attempt one terminal summary snapshot copied from production state."""

        try:
            payload = self._load_summary()
            if payload["training_status"] == "finalized":
                raise RuntimeError("summary is already finalized")
            state = control.run_state
            payload.update(
                training_status="finalized",
                latest_global_version=control.global_model.version,
                global_weights_path=control.global_model.weight_relative_path,
                created_at=state.created_at,
                finalized_at=state.finalized_at,
                training_time_seconds=state.training_time_seconds,
                final_mean_train_loss=state.final_mean_loss,
                final_report_count=state.final_report_count,
            )
            atomic_write_json(self._summary_path, payload)
        except Exception as exc:
            self.summary_failed = True
            self._event(
                "final_summary_failed",
                error_category=type(exc).__name__,
                error=str(exc),
            )

    def _load_summary(self) -> dict[str, Any]:
        """Load the existing derived snapshot or create its canonical base object."""

        path = self._summary_path
        if path.is_symlink():
            raise RuntimeError("summary.json must not be a symbolic link")
        if not path.exists():
            return {
                "schema_version": 1,
                "run_id": self.runtime_run.config.run.run_id,
                "training_status": "running",
                "latest_global_version": 0,
                "validation_by_global_version": {},
            }
        payload = read_json(path)
        if (
            payload.get("schema_version") != 1
            or payload.get("run_id") != self.runtime_run.config.run.run_id
            or payload.get("training_status") not in {"running", "finalized"}
            or not isinstance(payload.get("latest_global_version"), int)
            or not isinstance(payload.get("validation_by_global_version"), dict)
        ):
            raise RuntimeError("summary.json violates the current derived schema")
        return payload

    def _final_validation_status(self, version: int) -> str:
        """Return the persisted final validation status without inventing a result."""

        try:
            record = self._load_summary()["validation_by_global_version"].get(str(version))
        except Exception:
            return "missing"
        return str(record.get("status", "missing")) if isinstance(record, dict) else "missing"

    def _wandb_failure(self, event: str, exc: Exception, **fields: Any) -> None:
        """Record one SDK failure while leaving authoritative state untouched."""

        self.wandb_failed = True
        self._event(
            event,
            error_category=type(exc).__name__,
            error=str(exc),
            **fields,
        )

    def _event(self, event: str, **fields: Any) -> None:
        """Write local diagnostics without letting that output affect protocol progress."""

        try:
            self.telemetry.event(event, **fields)
        except Exception:
            pass

    @property
    def _summary_path(self) -> Path:
        """Return the fixed run-root derived summary path."""

        return self.runtime_run.paths.shared_root / "summary.json"
