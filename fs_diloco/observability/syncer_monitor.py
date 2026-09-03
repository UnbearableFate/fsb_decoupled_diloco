"""Implement active Syncer canonical events, Learner aggregation, and terminal recovery."""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any

import orjson

from ..storage.authority import GlobalModel, SyncerContribution, SyncerControlObservation
from ..storage.run_initializer import RuntimeRun
from .monitor import (
    ActorMonitor,
    canonical_relative_path,
    finite_nonnegative,
    nonnegative_integer,
)

if TYPE_CHECKING:
    from ..runtime.validation import ValidationRecord
    from .wandb_reporter import WandbReporter


_TERMINAL_COPY_KEYS = {
    "train/mean_snapshot_last_step_loss",
    "learner_debug/status",
    "learner_debug/expected_count",
    "learner_debug/source_count",
    "learner_debug/source_ids",
    "learner_debug/missing_ids",
    "validation/status",
    "validation/result_relative_path",
    "validation/loss",
    "validation/ppl",
    "validation/error_category",
}


class SyncerMonitor(ActorMonitor):
    """Own one leader owner's debug stream and optional W&B projection."""

    def __init__(
        self,
        *,
        runtime_run: RuntimeRun,
        owner_id: str,
        attempt_id: str,
        device: Any,
        learner_debug_enabled: bool,
        reporter: "WandbReporter | None" = None,
        logger: logging.Logger | None = None,
        wall_clock: Callable[[], float] = time.time,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        """Open the active Syncer writer without starting a normal-cycle window."""

        super().__init__(
            diagnostics_root=runtime_run.paths.diagnostics,
            actor_kind="syncer",
            actor_id=owner_id,
            attempt_id=attempt_id,
            device=device,
            wall_clock=wall_clock,
            monotonic=monotonic,
            logger=logger,
        )
        self.runtime_run = runtime_run  # Resolved event schema and recovery root.
        self.learner_debug_enabled = learner_debug_enabled  # Cross-actor read gate.
        self.reporter = reporter  # Optional externally owned W&B lifecycle.
        self._target_cycle: dict[str, object] | None = None  # Successful local target row.
        self._finalized = False  # Single terminal-event attempt guard.

    def start_cycle(self) -> None:
        """Start one normal-cycle window after optional components finish construction."""

        self._start_debug_window()

    def global_model_committed(
        self,
        *,
        global_model: GlobalModel,
        candidates: tuple[SyncerContribution, ...],
        outer_relative_path: str,
        merge_duration_seconds: float,
        validation_record: "ValidationRecord | None",
    ) -> dict[str, object] | None:
        """Finish the post-commit window and attempt exactly one canonical Syncer cycle."""

        selected = tuple(sorted(candidates, key=lambda candidate: candidate.learner_id))
        identities = [candidate.learner_id for candidate in selected]
        token_count = sum(item.token_from_base_at_snapshot for item in selected)
        local_step_count = sum(item.steps_since_base_at_snapshot for item in selected)
        if (
            not selected
            or len(set(identities)) != len(identities)
            or any(not isinstance(identity, str) or not identity for identity in identities)
            or global_model.version != selected[0].base_global_version + 1
            or any(
                candidate.base_global_version != selected[0].base_global_version
                for candidate in selected
            )
            or not canonical_relative_path(global_model.weight_relative_path)
            or not canonical_relative_path(outer_relative_path)
            or outer_relative_path != f"{global_model.weight_relative_path}.outer"
            or not nonnegative_integer(token_count)
            or token_count <= 0
            or not nonnegative_integer(local_step_count)
            or local_step_count <= 0
            or not math.isfinite(merge_duration_seconds)
            or merge_duration_seconds < 0.0
            or (
                validation_record is not None
                and (
                    validation_record.global_version != global_model.version
                    or validation_record.weight_relative_path
                    != global_model.weight_relative_path
                )
            )
        ):
            raise ValueError("Syncer cycle inputs are inconsistent with one committed merge")
        fields: dict[str, object] = {
            "base_global_version": selected[0].base_global_version,
            "global/step": global_model.version,
            "selected_learner_ids": identities,
            "weight_relative_path": global_model.weight_relative_path,
            "outer_relative_path": outer_relative_path,
            "merge/learner_count": len(selected),
            "merge/token_count": token_count,
            "merge/local_optimizer_steps": local_step_count,
            "merge/duration_seconds": merge_duration_seconds,
        }
        fields.update(self._learner_debug_fields(selected))
        if validation_record is not None:
            fields.update(_validation_fields(validation_record))
        elapsed, peak = self._finish_debug_window()
        fields["syncer/cycle_elapsed_seconds"] = elapsed
        fields["syncer/cycle_peak_gpu_memory_allocated_bytes"] = peak
        emitted = self.event("syncer_cycle", **fields)
        if emitted is not None:
            if global_model.version == self.runtime_run.config.sync.stop_after_outer_steps:
                self._target_cycle = emitted
            if self.reporter is not None:
                self.reporter.log_cycle(emitted)
        if global_model.version < self.runtime_run.config.sync.stop_after_outer_steps:
            self._start_debug_window()
        return emitted

    def finalized(self, control: SyncerControlObservation) -> dict[str, object] | None:
        """Attempt one final row copied only from unique target-cycle debug evidence."""

        if self._finalized:
            raise RuntimeError("Syncer terminal event was already attempted")
        self._finalized = True
        state = control.run_state
        target = self.runtime_run.config.sync.stop_after_outer_steps
        if (
            state.phase != "finalized"
            or control.global_model.version != target
            or state.finalized_at is None
            or state.training_time_seconds is None
        ):
            raise RuntimeError("Syncer finalization requires complete target authority state")
        sources = (
            [self._target_cycle]
            if self._target_cycle is not None
            else self._recover_target(target, control.global_model.weight_relative_path)
        )
        if len(sources) == 1 and sources[0] is not None:
            status = "complete"
            source = sources[0]
        elif not sources:
            status = "missing"
            source = None
            self.warning("target Syncer cycle is missing", target_global_version=target)
        else:
            status = "ambiguous"
            source = None
            self.warning(
                "target Syncer cycle is ambiguous",
                target_global_version=target,
                matching_cycle_count=len(sources),
            )
        fields: dict[str, object] = {
            "global/step": target,
            "weight_relative_path": control.global_model.weight_relative_path,
            "finalized_at": state.finalized_at,
            "training_time_seconds": state.training_time_seconds,
            "target_cycle_status": status,
        }
        if source is not None:
            fields.update({key: source[key] for key in _TERMINAL_COPY_KEYS if key in source})
        emitted = self.event("syncer_finalized", **fields)
        if emitted is not None and self.reporter is not None:
            self.reporter.update_terminal(emitted)
        return emitted

    def _learner_debug_fields(
        self,
        candidates: tuple[SyncerContribution, ...],
    ) -> dict[str, object]:
        """Read each frozen identity once and report complete, partial, or missing inputs."""

        if not self.learner_debug_enabled:
            return {"learner_debug/status": "disabled"}
        source_ids: list[str] = []
        missing_ids: list[str] = []
        losses: list[float] = []
        for candidate in candidates:
            row = self._matching_learner_cycle(candidate)
            if row is None:
                missing_ids.append(candidate.learner_id)
                continue
            source_ids.append(candidate.learner_id)
            losses.append(float(row["train/snapshot_last_step_loss"]))
        if not missing_ids:
            status = "complete"
        elif source_ids:
            status = "partial"
        else:
            status = "missing"
        fields: dict[str, object] = {
            "learner_debug/status": status,
            "learner_debug/expected_count": len(candidates),
            "learner_debug/source_count": len(source_ids),
            "learner_debug/source_ids": source_ids,
            "learner_debug/missing_ids": missing_ids,
        }
        if losses:
            fields["train/mean_snapshot_last_step_loss"] = math.fsum(losses) / len(losses)
        if missing_ids:
            self.warning(
                "selected Learner debug inputs are incomplete",
                learner_debug_status=status,
                missing_learner_ids=missing_ids,
            )
        return fields

    def _matching_learner_cycle(
        self,
        candidate: SyncerContribution,
    ) -> dict[str, object] | None:
        """Return the last complete row matching every frozen contribution field."""

        path = self.runtime_run.paths.diagnostics / "learner" / f"{candidate.learner_id}.jsonl"
        if path.is_symlink() or not path.is_file():
            return None
        newest: dict[str, object] | None = None
        try:
            for line in path.read_bytes().splitlines():
                try:
                    row = orjson.loads(line)
                except orjson.JSONDecodeError:
                    continue
                if _valid_learner_cycle(row, candidate):
                    newest = row
        except OSError:
            return None
        return newest

    def _recover_target(self, target: int, weight_relative_path: str) -> list[dict[str, object]]:
        """Scan parseable non-symlink Syncer rows for exact complete target candidates."""

        directory = self.runtime_run.paths.diagnostics / "syncer"
        matches: list[dict[str, object]] = []
        if directory.is_symlink() or not directory.is_dir():
            return matches
        for path in sorted(directory.glob("*.jsonl")):
            if path.is_symlink() or not path.is_file():
                continue
            try:
                for line in path.read_bytes().splitlines():
                    try:
                        row = orjson.loads(line)
                    except orjson.JSONDecodeError:
                        continue
                    if _valid_target_cycle(
                        row,
                        target=target,
                        weight_relative_path=weight_relative_path,
                        learner_debug_enabled=self.learner_debug_enabled,
                        validation_enabled=self.runtime_run.config.validation.enabled,
                    ):
                        matches.append(row)
            except OSError:
                continue
        return matches


def _valid_learner_cycle(row: object, candidate: SyncerContribution) -> bool:
    """Require a complete canonical Learner cycle matching one frozen contribution."""

    if not isinstance(row, dict):
        return False
    required = {
        "timestamp",
        "actor_kind",
        "actor_id",
        "attempt_id",
        "event_type",
        "base_global_version",
        "update_relative_path",
        "steps_since_base_at_snapshot",
        "tokens_since_base_at_snapshot",
        "resume_cursor",
        "completed_local_optimizer_steps",
        "train/snapshot_last_step_loss",
        "learner/cycle_elapsed_seconds",
        "learner/cycle_peak_gpu_memory_allocated_bytes",
    }
    return bool(
        required.issubset(row)
        and row.get("actor_kind") == "learner"
        and row.get("actor_id") == candidate.learner_id
        and isinstance(row.get("attempt_id"), str)
        and bool(row.get("attempt_id"))
        and row.get("event_type") == "learner_cycle"
        and row.get("base_global_version") == candidate.base_global_version
        and row.get("update_relative_path") == candidate.payload_relative_path
        and canonical_relative_path(row.get("update_relative_path"))
        and row.get("steps_since_base_at_snapshot") == candidate.steps_since_base_at_snapshot
        and row.get("tokens_since_base_at_snapshot") == candidate.token_from_base_at_snapshot
        and nonnegative_integer(row.get("resume_cursor"))
        and nonnegative_integer(row.get("completed_local_optimizer_steps"))
        and finite_nonnegative(row.get("timestamp"))
        and finite_nonnegative(row.get("train/snapshot_last_step_loss"))
        and finite_nonnegative(row.get("learner/cycle_elapsed_seconds"))
        and nonnegative_integer(row.get("learner/cycle_peak_gpu_memory_allocated_bytes"))
    )


def _validation_fields(record: "ValidationRecord") -> dict[str, object]:
    """Project one validated standalone record without envelope/config-only fields."""

    result = record.result
    fields: dict[str, object] = {
        "validation/result_relative_path": record.result_relative_path,
        "validation/status": result.status,
        "validation/dataset_size": result.dataset_size,
        "validation/selected_examples": result.selected_examples,
        "validation/batch_count": result.batch_count,
        "validation/target_token_count": result.target_token_count,
        "validation/duration_seconds": result.duration_seconds,
    }
    if result.status == "succeeded":
        fields.update({"validation/loss": result.loss, "validation/ppl": result.ppl})
    else:
        fields["validation/error_category"] = result.error_category
    return fields


def _valid_target_cycle(
    row: object,
    *,
    target: int,
    weight_relative_path: str,
    learner_debug_enabled: bool,
    validation_enabled: bool,
) -> bool:
    """Recognize one complete canonical target cycle while ignoring damaged rows."""

    if not isinstance(row, dict):
        return False
    required = {
        "timestamp",
        "actor_kind",
        "actor_id",
        "attempt_id",
        "event_type",
        "base_global_version",
        "global/step",
        "selected_learner_ids",
        "weight_relative_path",
        "outer_relative_path",
        "merge/learner_count",
        "merge/token_count",
        "merge/local_optimizer_steps",
        "merge/duration_seconds",
        "syncer/cycle_elapsed_seconds",
        "syncer/cycle_peak_gpu_memory_allocated_bytes",
        "learner_debug/status",
    }
    identities = row.get("selected_learner_ids")
    if not (
        required.issubset(row)
        and row.get("actor_kind") == "syncer"
        and isinstance(row.get("actor_id"), str)
        and bool(row.get("actor_id"))
        and isinstance(row.get("attempt_id"), str)
        and bool(row.get("attempt_id"))
        and row.get("event_type") == "syncer_cycle"
        and row.get("base_global_version") == target - 1
        and row.get("global/step") == target
        and row.get("weight_relative_path") == weight_relative_path
        and canonical_relative_path(row.get("weight_relative_path"))
        and canonical_relative_path(row.get("outer_relative_path"))
        and isinstance(identities, list)
        and bool(identities)
        and identities == sorted(identities)
        and len(set(identities)) == len(identities)
        and row.get("merge/learner_count") == len(identities)
        and nonnegative_integer(row.get("merge/token_count"))
        and int(row.get("merge/token_count", 0)) > 0
        and nonnegative_integer(row.get("merge/local_optimizer_steps"))
        and int(row.get("merge/local_optimizer_steps", 0)) > 0
        and finite_nonnegative(row.get("timestamp"))
        and finite_nonnegative(row.get("merge/duration_seconds"))
        and finite_nonnegative(row.get("syncer/cycle_elapsed_seconds"))
        and nonnegative_integer(row.get("syncer/cycle_peak_gpu_memory_allocated_bytes"))
    ):
        return False
    if not _valid_validation_projection(row, enabled=validation_enabled):
        return False
    status = row.get("learner_debug/status")
    if learner_debug_enabled != (status != "disabled"):
        return False
    if status == "disabled":
        return bool(
            "train/mean_snapshot_last_step_loss" not in row
            and not any(
                key.startswith("learner_debug/") and key != "learner_debug/status"
                for key in row
            )
        )
    if status not in {"complete", "partial", "missing"}:
        return False
    source_ids = row.get("learner_debug/source_ids")
    missing_ids = row.get("learner_debug/missing_ids")
    if not (
        row.get("learner_debug/expected_count") == len(identities)
        and isinstance(source_ids, list)
        and isinstance(missing_ids, list)
        and row.get("learner_debug/source_count") == len(source_ids)
        and sorted(source_ids + missing_ids) == identities
        and not set(source_ids).intersection(missing_ids)
    ):
        return False
    learner_keys = {
        key
        for key in row
        if key.startswith("learner_debug/")
        or key == "train/mean_snapshot_last_step_loss"
    }
    common_learner_keys = {
        "learner_debug/status",
        "learner_debug/expected_count",
        "learner_debug/source_count",
        "learner_debug/source_ids",
        "learner_debug/missing_ids",
    }
    if status == "complete":
        return bool(
            not missing_ids
            and learner_keys
            == common_learner_keys | {"train/mean_snapshot_last_step_loss"}
            and finite_nonnegative(row.get("train/mean_snapshot_last_step_loss"))
        )
    if status == "partial":
        return bool(
            source_ids
            and missing_ids
            and learner_keys
            == common_learner_keys | {"train/mean_snapshot_last_step_loss"}
            and finite_nonnegative(row.get("train/mean_snapshot_last_step_loss"))
        )
    return bool(
        not source_ids
        and missing_ids
        and learner_keys == common_learner_keys
    )


def _valid_validation_projection(row: Mapping[str, object], *, enabled: bool) -> bool:
    """Validate an optional target-cycle projection against the active gate."""

    keys = {key for key in row if key.startswith("validation/")}
    if not keys:
        return True
    if not enabled:
        return False
    required = {
        "validation/result_relative_path",
        "validation/status",
        "validation/dataset_size",
        "validation/selected_examples",
        "validation/batch_count",
        "validation/target_token_count",
        "validation/duration_seconds",
    }
    if not required.issubset(row):
        return False
    if not canonical_relative_path(row.get("validation/result_relative_path")):
        return False
    if not all(
        nonnegative_integer(row.get(key))
        for key in (
            "validation/dataset_size",
            "validation/selected_examples",
            "validation/batch_count",
            "validation/target_token_count",
        )
    ):
        return False
    if int(row["validation/dataset_size"]) <= 0 or not finite_nonnegative(
        row.get("validation/duration_seconds")
    ):
        return False
    status = row.get("validation/status")
    if status == "succeeded":
        return bool(
            keys == required | {"validation/loss", "validation/ppl"}
            and row["validation/result_relative_path"]
            == f"diagnostics/validation/g{row['global/step']}.json"
            and int(row["validation/selected_examples"]) > 0
            and int(row["validation/batch_count"]) > 0
            and int(row["validation/target_token_count"]) > 0
            and finite_nonnegative(row.get("validation/loss"))
            and finite_nonnegative(row.get("validation/ppl"))
            and float(row["validation/ppl"]) > 0.0
            and _ppl_matches_loss(
                float(row["validation/ppl"]),
                float(row["validation/loss"]),
            )
            and "validation/error_category" not in row
        )
    if status == "failed":
        return bool(
            keys == required | {"validation/error_category"}
            and row["validation/result_relative_path"]
            == f"diagnostics/validation/g{row['global/step']}.json"
            and isinstance(row.get("validation/error_category"), str)
            and row.get("validation/error_category")
            and "validation/loss" not in row
            and "validation/ppl" not in row
        )
    return False


def _ppl_matches_loss(ppl: float, loss: float) -> bool:
    """Check the validation projection's exponential metric without overflow."""

    try:
        return math.isclose(ppl, math.exp(loss), rel_tol=1.0e-12)
    except OverflowError:
        return False
