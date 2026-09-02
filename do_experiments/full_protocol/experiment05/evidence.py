"""Build Experiment 05 evidence from current authority and harness interfaces."""

from __future__ import annotations

import json
import math
import signal
import sqlite3
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any

from harness_io import publish_immutable_json, read_immutable_json
from scenarios import (
    BATCH_DELAY_SECONDS,
    LEARNER_COUNT,
    LOSS_THRESHOLD,
    SCENARIOS,
    SCHEDULE_LATE_TOLERANCE_SECONDS,
    SYNCER_RANK,
    SYNCER_RESTART_DELAY_SECONDS,
    TRAINING_TIME_THRESHOLD_SECONDS,
    WORLD_SIZE,
)

PRODUCT_GATE_KEYS = (
    "final_syncer_exit_zero",
    "run_finalized",
    "global_version_equals_target",
    "finite_training_time_below_1200",
    "finite_target_mean_snapshot_last_step_loss_below_3_15",
)
SHORT_PRODUCT_GATE_KEYS = (
    "final_syncer_exit_zero",
    "run_finalized",
    "global_version_equals_target",
    "finite_training_time",
    "finite_target_mean_snapshot_last_step_loss",
)

_COMMON_DEBUG_FIELDS = {"timestamp", "actor_kind", "actor_id", "event_type"}
_LEARNER_CYCLE_FIELDS = {
    *_COMMON_DEBUG_FIELDS,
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
    "snapshot_last_step_loss",
    "key_events",
}
_SYNCER_CYCLE_FIELDS = {
    *_COMMON_DEBUG_FIELDS,
    "global/step",
    "merge/learner_count",
    "merge/token_count",
    "merge/local_optimizer_steps",
    "merge/duration_seconds",
    "learning_rate/configured_outer",
    "train/mean_snapshot_last_step_loss",
    "learner/mean_cycle_peak_gpu_memory_allocated_bytes",
    "learner/mean_cycle_duration_seconds",
    "learner/source_count",
    "learner/source_ids",
    "syncer/cycle_started_at",
    "syncer/cycle_ended_at",
    "syncer/cycle_duration_seconds",
    "syncer/cycle_peak_gpu_memory_allocated_bytes",
}
_FINAL_COPY_PREFIXES = (
    "train/",
    "learner/",
    "merge/",
    "learning_rate/",
    "validation/",
)


def evaluate_product_gates(
    *,
    final_syncer_exit_zero: bool,
    run_finalized: bool,
    global_version: int | None,
    expected_global_version: int | None,
    target_mean_snapshot_last_step_loss: float | None,
    training_time_seconds: float | None,
) -> dict[str, bool]:
    """Evaluate the exact strict Experiment 05 product boundaries."""

    finite_loss = (
        target_mean_snapshot_last_step_loss is not None
        and math.isfinite(target_mean_snapshot_last_step_loss)
        and target_mean_snapshot_last_step_loss < LOSS_THRESHOLD
    )
    finite_time = (
        training_time_seconds is not None
        and math.isfinite(training_time_seconds)
        and training_time_seconds < TRAINING_TIME_THRESHOLD_SECONDS
    )
    return {
        "final_syncer_exit_zero": final_syncer_exit_zero,
        "run_finalized": run_finalized,
        "global_version_equals_target": (
            global_version is not None
            and expected_global_version is not None
            and global_version == expected_global_version
        ),
        "finite_training_time_below_1200": finite_time,
        "finite_target_mean_snapshot_last_step_loss_below_3_15": finite_loss,
    }


def evaluate_short_product_gates(
    *,
    final_syncer_exit_zero: bool,
    run_finalized: bool,
    global_version: int | None,
    expected_global_version: int | None,
    target_mean_snapshot_last_step_loss: float | None,
    training_time_seconds: float | None,
) -> dict[str, bool]:
    """Evaluate the finite terminal contract of the 100-by-5 wiring gate."""

    return {
        "final_syncer_exit_zero": final_syncer_exit_zero,
        "run_finalized": run_finalized,
        "global_version_equals_target": (
            global_version is not None
            and expected_global_version is not None
            and global_version == expected_global_version
        ),
        "finite_training_time": (
            training_time_seconds is not None
            and math.isfinite(training_time_seconds)
            and training_time_seconds >= 0.0
        ),
        "finite_target_mean_snapshot_last_step_loss": (
            target_mean_snapshot_last_step_loss is not None
            and math.isfinite(target_mean_snapshot_last_step_loss)
            and target_mean_snapshot_last_step_loss >= 0.0
        ),
    }


def evaluate_optimization_score(
    *,
    baseline_validation_loss: float,
    baseline_training_time_seconds: float,
    attempt_validation_loss: float,
    attempt_training_time_seconds: float,
) -> float:
    """Return the strict two-metric optimization score or reject invalid inputs."""

    values = {
        "baseline_validation_loss": baseline_validation_loss,
        "baseline_training_time_seconds": baseline_training_time_seconds,
        "attempt_validation_loss": attempt_validation_loss,
        "attempt_training_time_seconds": attempt_training_time_seconds,
    }
    if any(
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
        or float(value) < 0.0
        for value in values.values()
    ):
        raise ValueError("optimization metrics must be finite and nonnegative")
    if baseline_validation_loss <= 0.0 or baseline_training_time_seconds <= 0.0:
        raise ValueError("baseline optimization metrics must be positive")
    return max(
        attempt_validation_loss / baseline_validation_loss,
        attempt_training_time_seconds / baseline_training_time_seconds,
    )


def expected_actor_attempt_count(scenario_name: str) -> int:
    """Return the exact actor-process count for one fixed scenario."""

    scenario = SCENARIOS[scenario_name]
    return WORLD_SIZE + int(
        scenario.learner_fault_rank is not None or scenario.syncer_fault != "none"
    )


def resolved_runtime_facts(config: Any, *, created_at: float) -> dict[str, Any]:
    """Return the sole runtime-owned target, quorum, and schedule-skew facts."""

    from fs_diloco.observability.monitor import wandb_identity

    project, run_name = wandb_identity(config, created_at)
    return {
        "target_global_version": int(config.sync.stop_after_outer_steps),
        "quorum_min": int(config.sync.quorum_min),
        "quorum_max": int(config.sync.quorum_max),
        "max_clock_skew_seconds": float(config.leader.max_clock_skew_seconds),
        "detail_debug_info": bool(config.detail_debug_info),
        "wandb_enabled": bool(config.wandb.enabled),
        "wandb_mode": config.wandb.mode,
        "wandb_project": project,
        "wandb_run_name": run_name,
        "wandb_run_id": config.run.run_id,
        "validation_enabled": bool(config.validation.enabled),
        "validation_interval_global_steps": int(config.validation.interval_global_steps),
        "optimizer": config.inner_optimizer.name,
    }


def _read_actor_records(harness_root: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Read every actor start and exit object from canonical harness paths."""

    starts = [
        read_immutable_json(path) for path in sorted(harness_root.glob("actors/*/*/start.json"))
    ]
    exits = [
        read_immutable_json(path) for path in sorted(harness_root.glob("actors/*/*/exit.json"))
    ]
    return starts, exits


def _record_index(records: list[dict[str, Any]]) -> dict[tuple[int, str], dict[str, Any]]:
    """Index actor records and reject duplicate rank-label identities."""

    result: dict[tuple[int, str], dict[str, Any]] = {}
    for record in records:
        key = (int(record["rank"]), str(record["label"]))
        if key in result:
            raise RuntimeError(f"duplicate actor evidence for rank-label {key}")
        result[key] = record
    return result


def _read_rank_records(harness_root: Path) -> list[dict[str, Any]]:
    """Read the nine terminal rank records in stable rank order."""

    return [
        read_immutable_json(harness_root / "ranks" / f"rank_{rank:03d}_done.json")
        for rank in range(WORLD_SIZE)
    ]


def _read_operational_events(run_root: Path) -> list[dict[str, Any]]:
    """Read Learner and Syncer operational events without deriving metrics."""

    events: list[dict[str, Any]] = []
    for actor_kind in ("learner", "syncer"):
        metrics_root = run_root / "metrics" / actor_kind
        for path in sorted(metrics_root.glob("*.jsonl")):
            with path.open("r", encoding="utf-8") as handle:
                for line_number, line in enumerate(handle, start=1):
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError as exc:
                        raise RuntimeError(
                            f"invalid operational telemetry {path}:{line_number}"
                        ) from exc
                    if not isinstance(row, dict):
                        raise RuntimeError(f"non-object operational telemetry {path}:{line_number}")
                    events.append(row)
    return events


def _runtime_facts(
    run_root: Path,
    scenario_config: Path,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], bool]:
    """Read formal metrics and current authority facts through production readers."""

    from fs_diloco.core.config import config_to_dict, resolve_config
    from fs_diloco.storage.authority import AnalysisAuthority
    from fs_diloco.storage.data_artifact import load_data_artifact, validation_artifact_config
    from fs_diloco.storage.run_initializer import load_runtime_run
    from fs_diloco.tools.analysis import read_finalized_metrics

    runtime = load_runtime_run(run_root)
    formal_metrics = read_finalized_metrics(run_root)
    with AnalysisAuthority(
        runtime.paths.sqlite_db,
        busy_timeout_ms=runtime.config.leader.business_busy_timeout_ms,
    ) as authority:
        authority_snapshot = authority.snapshot()
    expected = resolve_config(
        scenario_config,
        run_id=runtime.config.run.run_id,
        shared_root=runtime.config.run.shared_root,
        project_root=run_root,
    ).config
    config_matches = config_to_dict(expected) == config_to_dict(runtime.config)
    data = load_data_artifact(runtime.config)
    if data.payload_path != Path(str(runtime.config.data.preprocessed_artifact_path)):
        raise RuntimeError("loaded data artifact does not match the explicit config path")
    if runtime.config.validation.enabled:
        validation_data = load_data_artifact(validation_artifact_config(runtime.config))
        if validation_data.payload_path != Path(
            str(runtime.config.validation.preprocessed_artifact_path)
        ):
            raise RuntimeError("loaded validation artifact does not match the resolved path")
    return (
        formal_metrics,
        {
            "global_model": asdict(authority_snapshot.global_model),
            "run_state": asdict(authority_snapshot.run_state),
            "learner_slots": [asdict(slot) for slot in authority_snapshot.slots],
            "learner_contributions": [
                asdict(contribution) for contribution in authority_snapshot.contributions
            ],
        },
        runtime.run_record,
        resolved_runtime_facts(runtime.config, created_at=float(formal_metrics["created_at"])),
        config_matches,
    )


def _artifact_retention(
    run_root: Path,
    snapshot: dict[str, Any],
) -> tuple[dict[str, bool], dict[str, Any]]:
    """Inventory finalized protocol artifacts and evaluate the retention contract."""

    def files_below(root: Path) -> list[str]:
        """Return every non-directory entry without following directory symlinks."""

        if not root.exists():
            return []
        return sorted(
            path.relative_to(run_root).as_posix()
            for path in root.rglob("*")
            if path.is_file() or path.is_symlink()
        )

    current_weight = str(snapshot["global_model"]["weight_relative_path"])
    expected_globals = {current_weight, f"{current_weight}.outer"}
    global_files = files_below(run_root / "globals")
    update_files = files_below(run_root / "updates")
    published_paths = [
        str(contribution["payload_relative_path"])
        for contribution in snapshot["learner_contributions"]
        if contribution["payload_relative_path"] is not None
    ]
    return (
        {
            "final_global_pair_retained": expected_globals <= set(global_files),
            "only_final_global_version_retained": set(global_files) == expected_globals,
            "no_learner_update_artifact_retained": not update_files,
            "published_authority_metadata_retained": bool(published_paths),
        },
        {
            "global_files": global_files,
            "update_files": update_files,
            "published_authority_path_count": len(published_paths),
        },
    )


def _is_number(value: Any, *, minimum: float = 0.0) -> bool:
    """Return whether a value is a finite non-boolean number above a boundary."""

    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
        and float(value) >= minimum
    )


def _is_positive_int(value: Any) -> bool:
    """Return whether a value is a strictly positive non-boolean integer."""

    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _all_json_numbers_finite(value: Any) -> bool:
    """Reject non-finite numbers anywhere in a parsed diagnostic row."""

    if isinstance(value, bool) or value is None or isinstance(value, str):
        return True
    if isinstance(value, (int, float)):
        return math.isfinite(float(value))
    if isinstance(value, list):
        return all(_all_json_numbers_finite(item) for item in value)
    if isinstance(value, dict):
        return all(
            isinstance(key, str) and _all_json_numbers_finite(item) for key, item in value.items()
        )
    return False


def _read_debug_rows(
    run_root: Path,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    """Parse actor-owned debug JSONL files without accepting partial final lines."""

    rows = {"learner": [], "syncer": []}
    files: dict[str, list[str]] = {"learner": [], "syncer": []}
    errors: list[str] = []
    suffix = ".debug.jsonl"
    for actor_kind in rows:
        root = run_root / "diagnostics" / actor_kind
        if not root.is_dir():
            errors.append(f"missing directory: {root.relative_to(run_root)}")
            continue
        for path in sorted(root.iterdir()):
            relative = path.relative_to(run_root).as_posix()
            if path.is_symlink() or not path.is_file() or not path.name.endswith(suffix):
                errors.append(f"unexpected diagnostic entry: {relative}")
                continue
            actor_id = path.name[: -len(suffix)]
            files[actor_kind].append(relative)
            try:
                content = path.read_bytes()
            except OSError as exc:
                errors.append(f"unreadable diagnostic file {relative}: {type(exc).__name__}")
                continue
            if not content or not content.endswith(b"\n"):
                errors.append(f"empty or truncated diagnostic file: {relative}")
                continue
            for line_number, line in enumerate(content.splitlines(), start=1):
                try:
                    row = json.loads(line)
                except (UnicodeDecodeError, json.JSONDecodeError):
                    errors.append(f"invalid JSON: {relative}:{line_number}")
                    continue
                if not isinstance(row, dict) or not _all_json_numbers_finite(row):
                    errors.append(f"invalid JSON object or number: {relative}:{line_number}")
                    continue
                if (
                    not _COMMON_DEBUG_FIELDS <= set(row)
                    or row.get("actor_kind") != actor_kind
                    or row.get("actor_id") != actor_id
                    or not _is_number(row.get("timestamp"))
                ):
                    errors.append(f"invalid row identity: {relative}:{line_number}")
                    continue
                rows[actor_kind].append(row)
    return rows, {
        "files": files,
        "row_counts": {kind: len(kind_rows) for kind, kind_rows in rows.items()},
        "parse_errors": errors,
    }


def _duration_is_consistent(row: dict[str, Any], *, prefix: str) -> bool:
    """Validate wall-clock endpoints and a separately monotonic duration."""

    started = row.get(f"{prefix}cycle_started_at")
    ended = row.get(f"{prefix}cycle_ended_at")
    duration = row.get(f"{prefix}cycle_duration_seconds")
    return (
        _is_number(started)
        and _is_number(ended)
        and _is_number(duration)
        and float(ended) >= float(started)
    )


def _learner_cycle_is_complete(row: dict[str, Any]) -> bool:
    """Validate the exact observable contract of one successful Learner publication."""

    events = row.get("key_events")
    if not isinstance(events, list) or not events:
        return False
    required_names = {
        "global_model_loaded",
        "inner_cycle_completed",
        "update_published",
        "state_transition",
    }
    event_names = [event.get("name") for event in events if isinstance(event, dict)]
    event_times = [event.get("timestamp") for event in events if isinstance(event, dict)]
    transition_states = [
        event.get("state")
        for event in events
        if isinstance(event, dict) and event.get("name") == "state_transition"
    ]
    allowed_states = {
        "inner_training",
        "declared_continuing",
        "post_publish_wait",
        "published_continuing",
        "final_wait",
        "completed",
        "error",
    }
    return (
        _LEARNER_CYCLE_FIELDS <= set(row)
        and row.get("event_type") == "learner_cycle"
        and isinstance(row.get("update_relative_path"), str)
        and bool(row["update_relative_path"])
        and isinstance(row.get("base_global_version"), int)
        and not isinstance(row["base_global_version"], bool)
        and row["base_global_version"] >= 0
        and all(
            _is_positive_int(row.get(field))
            for field in (
                "steps_since_base_at_snapshot",
                "tokens_since_base_at_snapshot",
            )
        )
        and all(
            isinstance(row.get(field), int) and not isinstance(row[field], bool) and row[field] >= 0
            for field in ("resume_cursor", "completed_local_optimizer_steps")
        )
        and _duration_is_consistent(row, prefix="")
        and isinstance(row.get("cycle_peak_gpu_memory_allocated_bytes"), int)
        and not isinstance(row["cycle_peak_gpu_memory_allocated_bytes"], bool)
        and row["cycle_peak_gpu_memory_allocated_bytes"] >= 0
        and _is_number(row.get("snapshot_last_step_loss"))
        and len(event_names) == len(events)
        and required_names <= set(event_names)
        and bool(transition_states)
        and all(state in allowed_states for state in transition_states)
        and all(_is_number(value) for value in event_times)
        and event_times == sorted(event_times)
        and float(row["cycle_started_at"]) <= float(event_times[0])
        and float(event_times[-1]) <= float(row["cycle_ended_at"])
    )


def _syncer_cycle_is_complete(
    row: dict[str, Any],
    *,
    runtime_facts: dict[str, Any],
) -> bool:
    """Validate one canonical Syncer cycle, including due validation metrics."""

    optimizer_fields = (
        {"learning_rate/configured_adamw"}
        if runtime_facts["optimizer"] == "adamw"
        else {
            "learning_rate/configured_muon",
            "learning_rate/configured_fallback_adamw",
        }
    )
    version = row.get("global/step")
    if not _is_positive_int(version):
        return False
    target = int(runtime_facts["target_global_version"])
    interval = int(runtime_facts["validation_interval_global_steps"])
    validation_due = bool(runtime_facts["validation_enabled"]) and (
        version % interval == 0 or version == target
    )
    validation_fields = {key for key in row if key.startswith("validation/")}
    validation_complete = not validation_due and not validation_fields
    if validation_due:
        validation_complete = (
            row.get("validation/status") == "succeeded"
            and all(
                _is_number(row.get(field))
                for field in (
                    "validation/loss",
                    "validation/ppl",
                    "validation/duration_seconds",
                )
            )
            and float(row["validation/ppl"]) > 0.0
            and all(
                _is_positive_int(row.get(field))
                for field in (
                    "validation/dataset_size",
                    "validation/configured_max_examples",
                    "validation/selected_examples",
                    "validation/batch_count",
                    "validation/target_token_count",
                )
            )
        )
    source_ids = row.get("learner/source_ids")
    return (
        _SYNCER_CYCLE_FIELDS | optimizer_fields <= set(row)
        and row.get("event_type") == "syncer_cycle"
        and all(
            _is_number(row.get(field))
            for field in {
                "merge/duration_seconds",
                "learning_rate/configured_outer",
                "train/mean_snapshot_last_step_loss",
                "learner/mean_cycle_peak_gpu_memory_allocated_bytes",
                "learner/mean_cycle_duration_seconds",
                "syncer/cycle_started_at",
                "syncer/cycle_ended_at",
                "syncer/cycle_duration_seconds",
            }
            | optimizer_fields
        )
        and all(
            _is_positive_int(row.get(field))
            for field in (
                "merge/learner_count",
                "merge/token_count",
                "merge/local_optimizer_steps",
                "learner/source_count",
            )
        )
        and isinstance(row.get("syncer/cycle_peak_gpu_memory_allocated_bytes"), int)
        and not isinstance(row["syncer/cycle_peak_gpu_memory_allocated_bytes"], bool)
        and row["syncer/cycle_peak_gpu_memory_allocated_bytes"] >= 0
        and isinstance(source_ids, list)
        and len(source_ids) == len(set(source_ids))
        and all(isinstance(actor_id, str) and actor_id for actor_id in source_ids)
        and _duration_is_consistent(row, prefix="syncer/")
        and validation_complete
    )


def _authority_schema_conditions(run_root: Path) -> dict[str, bool]:
    """Verify removed debug-derived columns are absent from the SQLite authority."""

    database = run_root / "control" / "authority.sqlite3"
    with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as connection:
        connection.execute("PRAGMA query_only=ON")
        contribution_columns = {
            str(row[1]) for row in connection.execute("PRAGMA table_info(learner_contributions)")
        }
        run_state_columns = {
            str(row[1]) for row in connection.execute("PRAGMA table_info(run_state)")
        }
    return {
        "authority_learner_loss_field_absent": "cycle_mean_loss" not in contribution_columns,
        "authority_final_loss_field_absent": "final_mean_loss" not in run_state_columns,
        "authority_final_report_count_field_absent": "final_report_count" not in run_state_columns,
    }


def _selected_aggregates_match(
    cycle: dict[str, Any],
    selected_ids: list[str],
    selected_rows: list[dict[str, Any]],
) -> bool:
    """Recompute selected-Learner means independently from complete source rows."""

    count = len(selected_ids)
    if count == 0 or len(selected_rows) != count:
        return False
    return (
        cycle.get("learner/source_ids") == selected_ids
        and cycle.get("learner/source_count") == count
        and cycle.get("merge/learner_count") == count
        and cycle.get("train/mean_snapshot_last_step_loss")
        == math.fsum(float(row["snapshot_last_step_loss"]) for row in selected_rows) / count
        and cycle.get("learner/mean_cycle_peak_gpu_memory_allocated_bytes")
        == math.fsum(float(row["cycle_peak_gpu_memory_allocated_bytes"]) for row in selected_rows)
        / count
        and cycle.get("learner/mean_cycle_duration_seconds")
        == math.fsum(float(row["cycle_duration_seconds"]) for row in selected_rows) / count
    )


def _observability_conditions(
    run_root: Path,
    snapshot: dict[str, Any],
    runtime_facts: dict[str, Any],
    events: list[dict[str, Any]],
    commits: list[dict[str, Any]],
) -> tuple[dict[str, bool], float | None, float | None, dict[str, Any]]:
    """Validate local debug rows, independent aggregates, order, and W&B mirroring."""

    target = int(runtime_facts["target_global_version"])
    rows, inventory = _read_debug_rows(run_root)
    learner_cycles = [row for row in rows["learner"] if row.get("event_type") == "learner_cycle"]
    syncer_cycles = [row for row in rows["syncer"] if row.get("event_type") == "syncer_cycle"]
    finalized_rows = [row for row in rows["syncer"] if row.get("event_type") == "syncer_finalized"]
    history = [row for row in events if row.get("event_type") == "wandb_history_logged"]
    summaries = [row for row in events if row.get("event_type") == "wandb_summary_updated"]
    failures = [
        row
        for row in events
        if str(row.get("event_type", "")).startswith("wandb_")
        and str(row.get("event_type", "")).endswith("_failed")
    ]
    detail_failures = [
        row
        for row in events
        if row.get("event_type")
        in {
            "detail_debug_initialization_failed",
            "detail_debug_write_failed",
            "detail_debug_close_failed",
            "detail_debug_sources_incomplete",
            "detail_debug_target_recovery_failed",
            "syncer_monitor_failed",
        }
    ]
    detail_enabled = bool(runtime_facts["detail_debug_info"])
    wandb_enabled = detail_enabled and bool(runtime_facts["wandb_enabled"])
    common_conditions = {
        "summary_file_absent": not (run_root / "summary.json").exists(),
        **_authority_schema_conditions(run_root),
    }
    if not detail_enabled:
        no_debug_entries = not any(inventory["files"].values())
        return (
            {
                **common_conditions,
                "detail_disabled_no_debug_files": no_debug_entries,
                "detail_disabled_no_wandb_rows": not history and not summaries,
            },
            None,
            None,
            inventory,
        )

    learner_complete = {id(row): _learner_cycle_is_complete(row) for row in learner_cycles}
    syncer_complete = {
        id(row): _syncer_cycle_is_complete(row, runtime_facts=runtime_facts)
        for row in syncer_cycles
    }
    learner_by_key: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for row in learner_cycles:
        if learner_complete[id(row)]:
            learner_by_key.setdefault(
                (str(row["actor_id"]), int(row["base_global_version"])), []
            ).append(row)
    published = [
        contribution
        for contribution in snapshot["learner_contributions"]
        if contribution["payload_relative_path"] is not None
    ]
    published_by_key = {
        (str(contribution["learner_id"]), int(contribution["base_global_version"])): contribution
        for contribution in published
    }
    publication_matches: list[bool] = []
    for contribution in published:
        key = (str(contribution["learner_id"]), int(contribution["base_global_version"]))
        matching = learner_by_key.get(key, [])
        row = matching[0] if len(matching) == 1 else {}
        update_events = [
            event
            for event in row.get("key_events", [])
            if isinstance(event, dict) and event.get("name") == "update_published"
        ]
        publication_matches.append(
            len(matching) == 1
            and row.get("update_relative_path") == contribution["payload_relative_path"]
            and row.get("steps_since_base_at_snapshot")
            == contribution["steps_since_base_at_snapshot"]
            and row.get("tokens_since_base_at_snapshot")
            == contribution["token_from_base_at_snapshot"]
            and contribution["local_update_published_at"] is not None
            and float(row["timestamp"]) >= float(contribution["local_update_published_at"])
            and len(update_events) == 1
            and float(update_events[0]["timestamp"])
            >= float(contribution["local_update_published_at"])
        )

    commits_by_target: dict[int, list[dict[str, Any]]] = {}
    for commit in commits:
        commits_by_target.setdefault(int(commit["target_global_version"]), []).append(commit)
    complete_cycles_by_target: dict[int, list[dict[str, Any]]] = {}
    for row in syncer_cycles:
        if syncer_complete[id(row)]:
            complete_cycles_by_target.setdefault(int(row["global/step"]), []).append(row)
    aggregate_matches: list[bool] = []
    order_matches: list[bool] = []
    for version in range(1, target + 1):
        version_commits = commits_by_target.get(version, [])
        version_cycles = complete_cycles_by_target.get(version, [])
        if len(version_commits) != 1 or len(version_cycles) != 1:
            aggregate_matches.append(False)
            order_matches.append(False)
            continue
        commit = version_commits[0]
        cycle = version_cycles[0]
        selected_ids = list(commit.get("selected_learner_ids", []))
        selected_rows: list[dict[str, Any]] = []
        selected_contributions: list[dict[str, Any]] = []
        for learner_id in selected_ids:
            key = (str(learner_id), int(commit["base_global_version"]))
            candidates = learner_by_key.get(key, [])
            if candidates:
                selected_rows.append(candidates[-1])
            if key in published_by_key:
                selected_contributions.append(published_by_key[key])
        aggregate_matches.append(
            _selected_aggregates_match(cycle, selected_ids, selected_rows)
            and len(selected_contributions) == len(selected_ids)
            and cycle.get("merge/token_count")
            == sum(int(row["token_from_base_at_snapshot"]) for row in selected_contributions)
            and cycle.get("merge/local_optimizer_steps")
            == sum(int(row["steps_since_base_at_snapshot"]) for row in selected_contributions)
        )
        order_matches.append(
            _is_number(commit.get("timestamp"))
            and float(cycle["timestamp"]) >= float(commit["timestamp"])
        )

    target_cycles = complete_cycles_by_target.get(target, [])
    target_cycle = target_cycles[0] if len(target_cycles) == 1 else None
    state = snapshot["run_state"]
    final_row = finalized_rows[0] if len(finalized_rows) == 1 else None
    copied_fields = (
        {key: value for key, value in target_cycle.items() if key.startswith(_FINAL_COPY_PREFIXES)}
        if target_cycle is not None
        else {}
    )
    final_prefixed_fields = (
        {key: value for key, value in final_row.items() if key.startswith(_FINAL_COPY_PREFIXES)}
        if final_row is not None
        else {}
    )
    expected_validation_status = (
        target_cycle.get("validation/status", "missing") if target_cycle is not None else None
    )
    final_matches = (
        final_row is not None
        and _COMMON_DEBUG_FIELDS <= set(final_row)
        and final_row.get("actor_kind") == "syncer"
        and final_row.get("global/step") == target
        and final_row.get("global_weights_path") == snapshot["global_model"]["weight_relative_path"]
        and final_row.get("finalized_at") == state["finalized_at"]
        and final_row.get("training_time_seconds") == state["training_time_seconds"]
        and final_row.get("final_validation_status") == expected_validation_status
        and _is_number(final_row.get("finalized_at"))
        and _is_number(final_row.get("training_time_seconds"))
        and _is_number(final_row.get("timestamp"))
        and target_cycle is not None
        and float(final_row["timestamp"]) >= float(target_cycle["timestamp"])
        and final_prefixed_fields == copied_fields
    )

    initialization = [row for row in events if row.get("event_type") == "wandb_initialized"]
    history_matches = len(history) == target and all(
        len(complete_cycles_by_target.get(version, [])) == 1
        and len(
            [event for event in history if event.get("debug_row", {}).get("global/step") == version]
        )
        == 1
        and next(
            event for event in history if event.get("debug_row", {}).get("global/step") == version
        )["debug_row"]
        == complete_cycles_by_target[version][0]
        and float(
            next(
                event
                for event in history
                if event.get("debug_row", {}).get("global/step") == version
            )["timestamp"]
        )
        >= float(complete_cycles_by_target[version][0]["timestamp"])
        for version in range(1, target + 1)
    )
    final_wandb_matches = (
        final_row is not None
        and len(summaries) == 1
        and summaries[0].get("debug_row") == final_row
        and float(summaries[0]["timestamp"]) >= float(final_row["timestamp"])
        and any(
            row.get("event_type") == "wandb_finished"
            and _is_number(row.get("timestamp"))
            and float(row["timestamp"]) >= float(summaries[0]["timestamp"])
            for row in events
        )
    )
    wandb_conditions = {
        "wandb_initialization_identity": not wandb_enabled
        or bool(initialization)
        and all(
            row.get("mode") == runtime_facts["wandb_mode"]
            and row.get("project") == runtime_facts["wandb_project"]
            and row.get("run_name") == runtime_facts["wandb_run_name"]
            and row.get("run_id") == runtime_facts["wandb_run_id"]
            and Path(str(row.get("effective_directory")))
            .resolve()
            .is_relative_to((run_root / "wandb").resolve())
            for row in initialization
        ),
        "wandb_exact_debug_rows": not wandb_enabled or history_matches,
        "wandb_exact_terminal_row_and_finish": not wandb_enabled or final_wandb_matches,
        "wandb_no_sdk_failure": not wandb_enabled or not failures,
        "wandb_run_root_directory": not wandb_enabled or (run_root / "wandb").is_dir(),
    }
    conditions = {
        **common_conditions,
        "detail_debug_info_enabled": detail_enabled,
        "wandb_profile_matches": (
            not runtime_facts["wandb_enabled"]
            if runtime_facts["optimizer"] == "adamw"
            else bool(runtime_facts["wandb_enabled"]) and runtime_facts["wandb_mode"] == "online"
        ),
        "validation_enabled": bool(runtime_facts["validation_enabled"]),
        "debug_jsonl_files_parse_completely": not inventory["parse_errors"],
        "detail_debug_no_reported_failure": not detail_failures,
        "learner_debug_file_per_actor": (
            len(inventory["files"]["learner"]) == len({row["actor_id"] for row in rows["learner"]})
            and len(inventory["files"]["learner"]) >= LEARNER_COUNT
        ),
        "syncer_debug_files_present": bool(inventory["files"]["syncer"]),
        "all_learner_cycles_complete": bool(learner_cycles) and all(learner_complete.values()),
        "learner_rows_cover_committed_publications_after_sqlite": bool(published)
        and all(publication_matches),
        "one_complete_syncer_cycle_per_global": (
            len(syncer_cycles) == target
            and all(
                len(complete_cycles_by_target.get(version, [])) == 1
                for version in range(1, target + 1)
            )
        ),
        "selected_learner_aggregates_match": bool(aggregate_matches) and all(aggregate_matches),
        "syncer_rows_follow_global_commits": bool(order_matches) and all(order_matches),
        "unique_complete_target_cycle_recoverable": len(target_cycles) == 1,
        "syncer_finalized_copies_target_without_recompute": final_matches,
        **wandb_conditions,
    }
    target_mean_snapshot_last_step_loss = (
        float(target_cycle["train/mean_snapshot_last_step_loss"])
        if target_cycle is not None
        else None
    )
    target_validation_loss = (
        float(target_cycle["validation/loss"])
        if target_cycle is not None and _is_number(target_cycle.get("validation/loss"))
        else None
    )
    return conditions, target_mean_snapshot_last_step_loss, target_validation_loss, inventory


def _actor_conditions(
    scenario_name: str,
    starts: list[dict[str, Any]],
    exits: list[dict[str, Any]],
    rank_records: list[dict[str, Any]],
) -> tuple[dict[str, bool], bool]:
    """Validate complete actor ownership, exit, and final-Syncer evidence."""

    expected_count = expected_actor_attempt_count(scenario_name)
    start_index = _record_index(starts)
    exit_index = _record_index(exits)
    scenario = SCENARIOS[scenario_name]
    expected_labels = {(rank, "learner_bootstrap") for rank in range(LEARNER_COUNT)}
    expected_labels.add((8, "syncer_primary"))
    if scenario.learner_fault_rank is not None:
        expected_labels.add((scenario.learner_fault_rank, "learner_replacement"))
    if scenario.syncer_fault == "restart":
        expected_labels.add((8, "syncer_successor"))
    elif scenario.syncer_fault == "dual":
        expected_labels.add((8, "syncer_candidate"))
    final_syncer_label = {
        "none": "syncer_primary",
        "restart": "syncer_successor",
        "dual": "syncer_candidate",
    }[scenario.syncer_fault]
    final_syncer = exit_index.get((8, final_syncer_label))
    final_syncer_zero = final_syncer is not None and final_syncer.get("exit_code") == 0
    final_learners_zero = True
    for rank in range(LEARNER_COUNT):
        label = (
            "learner_replacement" if scenario.learner_fault_rank == rank else "learner_bootstrap"
        )
        record = exit_index.get((rank, label))
        final_learners_zero = (
            final_learners_zero and record is not None and record.get("exit_code") == 0
        )
    commands_current = all(
        "qsub" not in record.get("command", [])
        and "qdel" not in record.get("command", [])
        and "--config" not in record.get("command", [])
        and "--bootstrap-slot" not in record.get("command", [])
        for record in starts
    )
    return (
        {
            "exact_actor_attempts": (
                len(starts) == len(exits) == expected_count
                and set(start_index) == set(exit_index) == expected_labels
            ),
            "all_actor_process_groups_reaped": all(
                record.get("process_group_gone") is True for record in exits
            ),
            "all_rank_wrappers_completed": (
                len(rank_records) == WORLD_SIZE
                and {int(item["rank"]) for item in rank_records} == set(range(WORLD_SIZE))
                and all(
                    item.get("status") == "ok" and item.get("live_actor_labels") == []
                    for item in rank_records
                )
            ),
            "current_direct_actor_commands": commands_current,
            "final_learners_exit_zero": final_learners_zero,
        },
        final_syncer_zero,
    )


def _bootstrap_manifest_matches_launches(
    harness_root: Path,
    allocation: dict[str, Any],
    starts: list[dict[str, Any]],
) -> bool:
    """Verify one pre-barrier request manifest against every bootstrap command."""

    manifest = read_immutable_json(harness_root / "bootstrap_requests.json")
    requests = manifest.get("requests")
    if not isinstance(requests, list) or len(requests) != LEARNER_COUNT:
        return False
    request_index: dict[int, str] = {}
    for entry in requests:
        if not isinstance(entry, dict) or set(entry) != {"stream_id", "request_id"}:
            return False
        stream_id = entry["stream_id"]
        request_id = entry["request_id"]
        if (
            isinstance(stream_id, bool)
            or not isinstance(stream_id, int)
            or not isinstance(request_id, str)
            or not request_id
            or stream_id in request_index
        ):
            return False
        try:
            parsed_request = uuid.UUID(request_id, version=4)
        except ValueError:
            return False
        if str(parsed_request) != request_id:
            return False
        request_index[stream_id] = request_id
    starts_index = _record_index(starts)
    arrivals = [
        read_immutable_json(harness_root / "barrier" / "arrivals" / f"rank_{rank:03d}.json")
        for rank in range(WORLD_SIZE)
    ]
    commands_match = True
    for rank in range(LEARNER_COUNT):
        command = starts_index.get((rank, "learner_bootstrap"), {}).get("command", [])
        expected = request_index.get(rank)
        commands_match = (
            commands_match
            and isinstance(command, list)
            and "--launch-request-id" in command
            and command.index("--launch-request-id") + 1 < len(command)
            and command[command.index("--launch-request-id") + 1] == expected
            and "--stream-id" in command
            and command.index("--stream-id") + 1 < len(command)
            and command[command.index("--stream-id") + 1] == str(rank)
            and "--pbs-job-id" in command
            and command.index("--pbs-job-id") + 1 < len(command)
            and command[command.index("--pbs-job-id") + 1]
            == str(allocation.get("pbs_job_id", "")).split(".", 1)[0]
        )
    hosts = allocation.get("hosts", [])
    observed_at = manifest.get("observed_at")
    return bool(
        manifest.get("kind") == "bootstrap_request_manifest"
        and manifest.get("run_id") == allocation.get("run_id")
        and manifest.get("pbs_job_id") == str(allocation.get("pbs_job_id", "")).split(".", 1)[0]
        and manifest.get("publisher_rank") == SYNCER_RANK
        and isinstance(hosts, list)
        and len(hosts) == WORLD_SIZE
        and manifest.get("publisher_hostname") == hosts[SYNCER_RANK]
        and set(request_index) == set(range(LEARNER_COUNT))
        and len(set(request_index.values())) == LEARNER_COUNT
        and _is_number(observed_at)
        and all(
            float(item.get("arrived_at", float("-inf"))) >= float(observed_at) for item in arrivals
        )
        and commands_match
    )


def schedule_conditions(
    scenario_name: str,
    starts: list[dict[str, Any]],
    *,
    origin: float,
    max_clock_skew_seconds: float,
    pre_quorum: dict[str, Any] | None = None,
) -> dict[str, bool]:
    """Validate configured bootstrap windows, batch separation, and pre-quorum timing."""

    scenario = SCENARIOS[scenario_name]
    start_index = _record_index(starts)
    skew = float(max_clock_skew_seconds)
    if not math.isfinite(skew) or skew < 0.0:
        raise ValueError("schedule clock skew must be finite and nonnegative")
    started = {
        rank: float(start_index[(rank, "learner_bootstrap")]["started_at"])
        for rank in range(LEARNER_COUNT)
    }
    tolerance = SCHEDULE_LATE_TOLERANCE_SECONDS
    conditions = {
        "learner_start_schedule_observed": all(
            origin + scenario.learner_delays[rank] - skew
            <= started[rank]
            <= origin + scenario.learner_delays[rank] + tolerance + skew
            for rank in range(LEARNER_COUNT)
        )
    }
    batches = [
        [started[rank] for rank, delay in enumerate(scenario.learner_delays) if delay == batch]
        for batch in sorted(set(scenario.learner_delays))
    ]
    if len(batches) == 1:
        conditions["simultaneous_start_dispersion_bounded"] = max(batches[0]) - min(
            batches[0]
        ) <= 2.0 * (tolerance + skew)
    else:
        adjacent = tuple(zip(batches, batches[1:], strict=False))
        conditions["staggered_batches_ordered"] = all(
            max(previous) < min(following) for previous, following in adjacent
        )
        conditions["staggered_batch_gaps_observed"] = all(
            min(following) - max(previous) >= BATCH_DELAY_SECONDS - 2.0 * (tolerance + skew)
            for previous, following in adjacent
        )
    if scenario_name == "stagger_3_3_2":
        if pre_quorum is None:
            raise RuntimeError("stagger_3_3_2 requires pre-quorum evidence")
        observed_at = float(pre_quorum["observed_at"])
        conditions["first_three_learners_do_not_form_quorum"] = (
            pre_quorum.get("global_version") == 0
            and all(started[rank] <= observed_at for rank in range(3))
            and all(started[rank] > observed_at for rank in range(3, LEARNER_COUNT))
        )
    return conditions


def _scenario_conditions(
    scenario_name: str,
    harness_root: Path,
    starts: list[dict[str, Any]],
    exits: list[dict[str, Any]],
    snapshot: dict[str, Any],
    *,
    max_clock_skew_seconds: float,
) -> dict[str, bool]:
    """Validate the schedule or fault invariant unique to one scenario."""

    scenario = SCENARIOS[scenario_name]
    start_index = _record_index(starts)
    exit_index = _record_index(exits)
    release = read_immutable_json(harness_root / "barrier" / "release.json")
    origin = float(release["scenario_time_origin"])
    pre_quorum = (
        read_immutable_json(harness_root / "timeline" / "pre_quorum.json")
        if scenario_name == "stagger_3_3_2"
        else None
    )
    conditions = schedule_conditions(
        scenario_name,
        starts,
        origin=origin,
        max_clock_skew_seconds=max_clock_skew_seconds,
        pre_quorum=pre_quorum,
    )
    dynamic_launches = int(snapshot["run_state"]["dynamic_launches_started"])
    if scenario.learner_fault_rank is not None:
        timeline = read_immutable_json(harness_root / "timeline" / "learner_replacement.json")
        rank = scenario.learner_fault_rank
        killed = exit_index[(rank, "learner_bootstrap")]
        replacement = start_index[(rank, "learner_replacement")]
        conditions["allocation_local_replacement_observed"] = (
            killed.get("termination_signal") == int(signal.SIGKILL)
            and timeline.get("placement_id") == replacement.get("placement_id")
            and float(timeline["signal_observed_at"]) <= float(timeline["replacement_started_at"])
            and dynamic_launches == 1
        )
    else:
        conditions["no_unrequested_dynamic_launch"] = dynamic_launches == 0
    if scenario.syncer_fault == "restart":
        timeline = read_immutable_json(harness_root / "timeline" / "syncer_restart.json")
        primary = exit_index[(8, "syncer_primary")]
        conditions["syncer_restart_observed"] = (
            primary.get("termination_signal") == int(signal.SIGKILL)
            and int(timeline["successor"]["epoch"]) > int(timeline["primary"]["epoch"])
            and timeline["successor"]["owner_id"] != timeline["primary"]["owner_id"]
            and float(timeline["successor"]["observed_at"])
            >= float(timeline["signal_observed_at"]) + SYNCER_RESTART_DELAY_SECONDS
        )
    elif scenario.syncer_fault == "dual":
        timeline = read_immutable_json(harness_root / "timeline" / "dual_syncer.json")
        primary = exit_index[(8, "syncer_primary")]
        conditions["dual_syncer_takeover_observed"] = (
            primary.get("termination_signal") == int(signal.SIGKILL)
            and float(timeline["overlap_observed_seconds"]) >= 30.0
            and int(timeline["candidate"]["epoch"]) > int(timeline["primary"]["epoch"])
            and timeline["candidate"]["owner_id"] != timeline["primary"]["owner_id"]
        )
    return conditions


def _commit_conditions(
    commits: list[dict[str, Any]],
    *,
    target: int,
    quorum_min: int,
    quorum_max: int,
) -> dict[str, bool]:
    """Validate diagnostic committed selections for all authoritative versions."""

    versions = [int(row["target_global_version"]) for row in commits]
    return {
        "one_commit_event_per_global_version": (
            len(commits) == target and sorted(versions) == list(range(1, target + 1))
        ),
        "committed_selections_within_configured_quorum": all(
            int(row["base_global_version"]) + 1 == int(row["target_global_version"])
            and quorum_min <= len(row.get("selected_learner_ids", [])) <= quorum_max
            for row in commits
        ),
    }


def build_evidence(
    *,
    run_root: Path,
    harness_root: Path,
    scenario_name: str,
    evidence_output: Path,
    allocation_manifest: Path,
    scenario_config: Path,
    mpirun_returncode: int,
) -> dict[str, Any]:
    """Build and publish one complete current-design scenario result."""

    allocation = read_immutable_json(allocation_manifest)
    starts, exits = _read_actor_records(harness_root)
    rank_records = _read_rank_records(harness_root)
    formal_metrics, snapshot, run_record, runtime_facts, config_matches = _runtime_facts(
        run_root,
        scenario_config,
    )
    starts_index = _record_index(starts)
    target = int(runtime_facts["target_global_version"])
    quorum_min = int(runtime_facts["quorum_min"])
    quorum_max = int(runtime_facts["quorum_max"])
    actor_conditions, final_syncer_zero = _actor_conditions(
        scenario_name,
        starts,
        exits,
        rank_records,
    )
    operational_events = _read_operational_events(run_root)
    commits = [
        row for row in operational_events if row.get("event_type") == "normal_global_committed"
    ]
    slots = snapshot["learner_slots"]
    retention_conditions, artifact_inventory = _artifact_retention(run_root, snapshot)
    (
        observability_conditions,
        target_mean_snapshot_last_step_loss,
        target_validation_loss,
        debug_inventory,
    ) = _observability_conditions(
        run_root,
        snapshot,
        runtime_facts,
        operational_events,
        commits,
    )
    validity_conditions = {
        "mpirun_exit_zero": mpirun_returncode == 0,
        "clean_detached_candidate": allocation.get("source", {}).get("clean") is True
        and allocation.get("source", {}).get("detached") is True,
        "exact_nine_node_allocation": (
            allocation.get("world_size") == WORLD_SIZE
            and len(set(allocation.get("hosts", []))) == WORLD_SIZE
        ),
        "run_identity_consistent": (
            run_record.get("run_id")
            == allocation.get("run_id")
            == snapshot["run_state"]["run_id"]
            == formal_metrics["run_id"]
        ),
        "bootstrap_manifest_matches_authorized_launches": (
            _bootstrap_manifest_matches_launches(harness_root, allocation, starts)
        ),
        "scenario_config_matches_final_root": config_matches,
        "eight_terminal_slots_without_pending_launches": (
            len(slots) == LEARNER_COUNT
            and {int(slot["stream_id"]) for slot in slots} == set(range(LEARNER_COUNT))
            and all(
                slot["terminal_resolution"] is not None
                and slot["pending_launch_request_id"] is None
                for slot in slots
            )
        ),
        **actor_conditions,
        **_scenario_conditions(
            scenario_name,
            harness_root,
            starts,
            exits,
            snapshot,
            max_clock_skew_seconds=float(runtime_facts["max_clock_skew_seconds"]),
        ),
        **_commit_conditions(
            commits,
            target=target,
            quorum_min=quorum_min,
            quorum_max=quorum_max,
        ),
        **observability_conditions,
        **retention_conditions,
    }
    state = snapshot["run_state"]
    global_version = int(snapshot["global_model"]["version"])
    gate_inputs = {
        "final_syncer_exit_zero": final_syncer_zero,
        "run_finalized": state["phase"] == "finalized",
        "global_version": global_version,
        "expected_global_version": target,
        "target_mean_snapshot_last_step_loss": target_mean_snapshot_last_step_loss,
        "training_time_seconds": float(formal_metrics["training_time_seconds"]),
    }
    acceptance_profile = "short_100x5" if target == 5 else "full_experiment05"
    gates = (
        evaluate_short_product_gates(**gate_inputs)
        if acceptance_profile == "short_100x5"
        else evaluate_product_gates(**gate_inputs)
    )
    validity_pass = all(validity_conditions.values())
    product_pass = all(gates.values())
    release = read_immutable_json(harness_root / "barrier" / "release.json")
    scenario_elapsed = max(float(item["finished_at"]) for item in rank_records) - float(
        release["scenario_time_origin"]
    )
    result = {
        "format_version": 4,
        "experiment": "experiment05",
        "scenario": scenario_name,
        "run_id": snapshot["run_state"]["run_id"],
        "candidate_commit": allocation["source"]["git_commit"],
        "pbs_job_id": allocation["pbs_job_id"],
        "status": "PASS" if validity_pass and product_pass else "FAIL",
        "validity": {"valid": validity_pass, "conditions": validity_conditions},
        "product_gates": gates,
        "acceptance_profile": acceptance_profile,
        "product_pass": product_pass,
        "metrics": {
            "global_version": global_version,
            "created_at": formal_metrics["created_at"],
            "finalized_at": formal_metrics["finalized_at"],
            "training_time_seconds": formal_metrics["training_time_seconds"],
            "target_mean_snapshot_last_step_loss": target_mean_snapshot_last_step_loss,
            "target_validation_loss": target_validation_loss,
            "scenario_elapsed_seconds": scenario_elapsed,
        },
        "configuration": {
            "target_global_version": target,
            "quorum_min": quorum_min,
            "quorum_max": quorum_max,
            "learner_count": LEARNER_COUNT,
            "detail_debug_info": runtime_facts["detail_debug_info"],
            "wandb_enabled": runtime_facts["wandb_enabled"],
            "wandb_mode": runtime_facts["wandb_mode"],
            "validation_enabled": runtime_facts["validation_enabled"],
        },
        "diagnostics": {
            "actor_start_count": len(starts),
            "actor_exit_count": len(exits),
            "committed_selection_event_count": len(commits),
            "artifact_inventory": artifact_inventory,
            "debug_inventory": debug_inventory,
            "errors": [
                f"{name}=false" for name, passed in validity_conditions.items() if not passed
            ],
        },
        "raw_evidence_paths": [
            str(allocation_manifest),
            str(scenario_config),
            str(run_root / "config.yaml"),
            str(run_root / "control" / "run.json"),
            str(run_root / "control" / "authority.sqlite3"),
            str(run_root / "diagnostics"),
            str(run_root / "wandb"),
            str(run_root / "metrics"),
            str(harness_root),
        ],
        "first_actor_started_at": min(float(item["started_at"]) for item in starts_index.values()),
    }
    return publish_immutable_json(evidence_output, result)


def build_failure_evidence(
    *,
    output: Path,
    scenario_name: str,
    run_id: str,
    error: BaseException,
) -> dict[str, Any]:
    """Publish one bounded invalid result when allocation orchestration aborts."""

    gates = evaluate_product_gates(
        final_syncer_exit_zero=False,
        run_finalized=False,
        global_version=None,
        expected_global_version=None,
        target_mean_snapshot_last_step_loss=None,
        training_time_seconds=None,
    )
    return publish_immutable_json(
        output,
        {
            "format_version": 4,
            "experiment": "experiment05",
            "scenario": scenario_name,
            "run_id": run_id,
            "status": "INVALID",
            "validity": {
                "valid": False,
                "conditions": {"allocation_runner_completed": False},
            },
            "product_gates": gates,
            "product_pass": False,
            "metrics": None,
            "diagnostics": {"errors": [f"{type(error).__name__}: {error}"[:1024]]},
            "raw_evidence_paths": [],
        },
    )
