"""Build Experiment 05 evidence from current authority and harness interfaces."""

from __future__ import annotations

import json
import math
import signal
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
    SYNCER_RESTART_DELAY_SECONDS,
    TRAINING_TIME_THRESHOLD_SECONDS,
    WORLD_SIZE,
)

PRODUCT_GATE_KEYS = (
    "final_syncer_exit_zero",
    "run_finalized",
    "global_version_equals_target",
    "finite_training_time_below_1200",
    "finite_final_mean_loss_below_3_15",
)
SHORT_PRODUCT_GATE_KEYS = (
    "final_syncer_exit_zero",
    "run_finalized",
    "global_version_equals_target",
    "finite_training_time",
    "finite_final_mean_loss",
)


def evaluate_product_gates(
    *,
    final_syncer_exit_zero: bool,
    run_finalized: bool,
    global_version: int | None,
    expected_global_version: int | None,
    final_mean_loss: float | None,
    training_time_seconds: float | None,
) -> dict[str, bool]:
    """Evaluate the exact strict Experiment 05 product boundaries."""

    finite_loss = (
        final_mean_loss is not None
        and math.isfinite(final_mean_loss)
        and final_mean_loss < LOSS_THRESHOLD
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
        "finite_final_mean_loss_below_3_15": finite_loss,
    }


def evaluate_short_product_gates(
    *,
    final_syncer_exit_zero: bool,
    run_finalized: bool,
    global_version: int | None,
    expected_global_version: int | None,
    final_mean_loss: float | None,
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
        "finite_final_mean_loss": (
            final_mean_loss is not None
            and math.isfinite(final_mean_loss)
            and final_mean_loss >= 0.0
        ),
    }


def expected_actor_attempt_count(scenario_name: str) -> int:
    """Return the exact actor-process count for one fixed scenario."""

    scenario = SCENARIOS[scenario_name]
    return WORLD_SIZE + int(
        scenario.learner_fault_rank is not None or scenario.syncer_fault != "none"
    )


def resolved_runtime_facts(config: Any, *, created_at: float) -> dict[str, Any]:
    """Return the sole runtime-owned target, quorum, and schedule-skew facts."""

    from fs_diloco.runtime.syncer_observability import wandb_identity

    project, run_name = wandb_identity(config, created_at)
    return {
        "target_global_version": int(config.sync.stop_after_outer_steps),
        "quorum_min": int(config.sync.quorum_min),
        "quorum_max": int(config.sync.quorum_max),
        "max_clock_skew_seconds": float(config.leader.max_clock_skew_seconds),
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


def _read_syncer_events(run_root: Path) -> list[dict[str, Any]]:
    """Read all Syncer diagnostic events without deriving authoritative metrics."""

    events: list[dict[str, Any]] = []
    metrics_root = run_root / "metrics" / "syncer"
    for path in sorted(metrics_root.glob("*.jsonl")):
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                try:
                    row = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise RuntimeError(f"invalid Syncer telemetry {path}:{line_number}") from exc
                if not isinstance(row, dict):
                    raise RuntimeError(f"non-object Syncer telemetry {path}:{line_number}")
                events.append(row)
    return events


def _runtime_facts(
    run_root: Path,
    scenario_config: Path,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, int | float], bool]:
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


def _observability_conditions(
    run_root: Path,
    snapshot: dict[str, Any],
    runtime_facts: dict[str, Any],
    events: list[dict[str, Any]],
) -> dict[str, bool]:
    """Validate W&B call evidence and the non-authoritative validation snapshot."""

    target = int(runtime_facts["target_global_version"])
    initialization = [row for row in events if row.get("event_type") == "wandb_initialized"]
    history = [row for row in events if row.get("event_type") == "wandb_history_logged"]
    terminal_summaries = [row for row in events if row.get("event_type") == "wandb_summary_updated"]
    failures = [
        row
        for row in events
        if str(row.get("event_type", "")).startswith("wandb_")
        and str(row.get("event_type", "")).endswith("_failed")
    ]
    expected_versions = list(range(1, target + 1))
    required_history_fields = {
        "train/mean_loss",
        "merge/learner_count",
        "merge/token_count",
        "merge/local_optimizer_steps",
        "merge/duration_seconds",
        "learning_rate/configured_outer",
    }
    optimizer_fields = (
        {"learning_rate/configured_adamw"}
        if runtime_facts["optimizer"] == "adamw"
        else {
            "learning_rate/configured_muon",
            "learning_rate/configured_fallback_adamw",
        }
    )
    wandb_enabled = bool(runtime_facts["wandb_enabled"])
    complete_history = (
        len(history) == target
        and sorted(int(row["global/step"]) for row in history) == expected_versions
        and all(required_history_fields | optimizer_fields <= set(row) for row in history)
        and all(
            isinstance(row[field], (int, float))
            and not isinstance(row[field], bool)
            and math.isfinite(float(row[field]))
            and float(row[field]) >= 0.0
            for row in history
            for field in required_history_fields | optimizer_fields
        )
        and all(
            isinstance(row[field], int) and not isinstance(row[field], bool) and row[field] > 0
            for row in history
            for field in (
                "merge/learner_count",
                "merge/token_count",
                "merge/local_optimizer_steps",
            )
        )
    )
    state = snapshot["run_state"]
    terminal_summary_matches = any(
        row.get("final_global_version") == target
        and row.get("training_time_seconds") == state["training_time_seconds"]
        and row.get("final_mean_train_loss") == state["final_mean_loss"]
        and row.get("final_report_count") == state["final_report_count"]
        for row in terminal_summaries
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
        "wandb_one_complete_row_per_global": not wandb_enabled or complete_history,
        "wandb_no_sdk_failure": not wandb_enabled or not failures,
        "wandb_run_root_directory": not wandb_enabled or (run_root / "wandb").is_dir(),
        "wandb_final_summary_and_finish": not wandb_enabled
        or terminal_summary_matches
        and any(row.get("event_type") == "wandb_finished" for row in events),
    }
    if not runtime_facts["validation_enabled"]:
        if wandb_enabled:
            wandb_conditions["wandb_final_summary_and_finish"] = wandb_conditions[
                "wandb_final_summary_and_finish"
            ] and any(row.get("final_validation_status") == "missing" for row in terminal_summaries)
        return {
            **wandb_conditions,
            "validation_summary_complete": True,
            "validation_wandb_rows_match": True,
        }
    try:
        summary = json.loads((run_root / "summary.json").read_text(encoding="utf-8"))
        records = summary["validation_by_global_version"]
    except (OSError, KeyError, TypeError, json.JSONDecodeError):
        summary = {}
        records = {}
    interval = int(runtime_facts["validation_interval_global_steps"])
    due_versions = sorted({*range(interval, target + 1, interval), target})
    record_complete = set(records) == {str(version) for version in due_versions} and all(
        isinstance(record, dict)
        and record.get("status") == "succeeded"
        and record.get("global_version") == version
        and all(
            isinstance(record.get(field), (int, float))
            and not isinstance(record.get(field), bool)
            and math.isfinite(float(record[field]))
            and float(record[field]) >= 0.0
            for field in ("loss", "ppl", "duration_seconds")
        )
        and record["ppl"] > 0.0
        and all(
            isinstance(record.get(field), int)
            and not isinstance(record.get(field), bool)
            and record[field] > 0
            for field in (
                "dataset_size",
                "configured_max_examples",
                "selected_examples",
                "batch_count",
                "target_token_count",
            )
        )
        for version, record in ((version, records.get(str(version))) for version in due_versions)
    )
    final_fields_match = (
        summary.get("schema_version") == 1
        and summary.get("run_id") == snapshot["run_state"]["run_id"]
        and summary.get("training_status") == "finalized"
        and summary.get("latest_global_version") == target
        and summary.get("global_weights_path") == snapshot["global_model"]["weight_relative_path"]
        and summary.get("created_at") == snapshot["run_state"]["created_at"]
        and summary.get("finalized_at") == snapshot["run_state"]["finalized_at"]
        and summary.get("training_time_seconds") == snapshot["run_state"]["training_time_seconds"]
        and summary.get("final_mean_train_loss") == snapshot["run_state"]["final_mean_loss"]
        and summary.get("final_report_count") == snapshot["run_state"]["final_report_count"]
    )
    history_by_version = {int(row["global/step"]): row for row in history}
    wandb_validation_matches = not wandb_enabled or all(
        version in history_by_version
        and history_by_version[version].get("validation/status") == "succeeded"
        and all(
            history_by_version[version].get(f"validation/{field}") == value
            for field, value in records[str(version)].items()
            if field not in {"global_version", "error"}
        )
        for version in due_versions
        if str(version) in records
    )
    if wandb_enabled:
        final_status = records.get(str(target), {}).get("status")
        wandb_conditions["wandb_final_summary_and_finish"] = wandb_conditions[
            "wandb_final_summary_and_finish"
        ] and any(row.get("final_validation_status") == final_status for row in terminal_summaries)
    return {
        **wandb_conditions,
        "validation_summary_complete": record_complete and final_fields_match,
        "validation_wandb_rows_match": wandb_validation_matches and record_complete,
    }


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
    syncer_events = _read_syncer_events(run_root)
    commits = [row for row in syncer_events if row.get("event_type") == "normal_global_committed"]
    slots = snapshot["learner_slots"]
    retention_conditions, artifact_inventory = _artifact_retention(run_root, snapshot)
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
        **_observability_conditions(run_root, snapshot, runtime_facts, syncer_events),
        **retention_conditions,
    }
    state = snapshot["run_state"]
    global_version = int(snapshot["global_model"]["version"])
    gate_inputs = {
        "final_syncer_exit_zero": final_syncer_zero,
        "run_finalized": state["phase"] == "finalized",
        "global_version": global_version,
        "expected_global_version": target,
        "final_mean_loss": float(formal_metrics["final_mean_loss"]),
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
        "format_version": 2,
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
            "final_mean_loss": formal_metrics["final_mean_loss"],
            "final_report_count": formal_metrics["final_report_count"],
            "scenario_elapsed_seconds": scenario_elapsed,
        },
        "configuration": {
            "target_global_version": target,
            "quorum_min": quorum_min,
            "quorum_max": quorum_max,
            "learner_count": LEARNER_COUNT,
        },
        "diagnostics": {
            "actor_start_count": len(starts),
            "actor_exit_count": len(exits),
            "committed_selection_event_count": len(commits),
            "artifact_inventory": artifact_inventory,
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
            str(run_root / "summary.json"),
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
        final_mean_loss=None,
        training_time_seconds=None,
    )
    return publish_immutable_json(
        output,
        {
            "format_version": 2,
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
