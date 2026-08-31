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


def expected_actor_attempt_count(scenario_name: str) -> int:
    """Return the exact actor-process count for one fixed scenario."""

    scenario = SCENARIOS[scenario_name]
    return WORLD_SIZE + int(
        scenario.learner_fault_rank is not None or scenario.syncer_fault != "none"
    )


def resolved_runtime_facts(config: Any) -> dict[str, int | float]:
    """Return the sole runtime-owned target, quorum, and schedule-skew facts."""

    return {
        "target_global_version": int(config.sync.stop_after_outer_steps),
        "quorum_min": int(config.sync.quorum_min),
        "quorum_max": int(config.sync.quorum_max),
        "max_clock_skew_seconds": float(config.leader.max_clock_skew_seconds),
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


def _read_syncer_commits(run_root: Path) -> list[dict[str, Any]]:
    """Read diagnostic committed-selection events without deriving formal metrics."""

    commits: list[dict[str, Any]] = []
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
                if row.get("event_type") == "normal_global_committed":
                    commits.append(row)
    return commits


def _runtime_facts(
    run_root: Path,
    scenario_config: Path,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, int | float], bool]:
    """Read formal metrics and current authority facts through production readers."""

    from fs_diloco.core.config import config_to_dict, load_config
    from fs_diloco.storage.authority import AnalysisAuthority
    from fs_diloco.storage.data_artifact import load_data_artifact
    from fs_diloco.storage.run_initializer import load_runtime_run
    from fs_diloco.tools.analysis import read_finalized_metrics

    runtime = load_runtime_run(run_root)
    formal_metrics = read_finalized_metrics(run_root)
    with AnalysisAuthority(
        runtime.paths.sqlite_db,
        busy_timeout_ms=runtime.config.leader.business_busy_timeout_ms,
    ) as authority:
        global_model = authority.read_global_model()
        run_state = authority.read_run_state()
        slots = tuple(
            authority.read_slot(stream_id)
            for stream_id in range(runtime.config.membership.stream_pool_size)
        )
    expected = load_config(scenario_config)
    expected.run.run_id = runtime.config.run.run_id
    expected.run.shared_root = runtime.config.run.shared_root
    config_matches = config_to_dict(expected) == config_to_dict(runtime.config)
    data = load_data_artifact(runtime.config)
    if data.payload_path != Path(str(runtime.config.data.preprocessed_artifact_path)):
        raise RuntimeError("loaded data artifact does not match the explicit config path")
    return (
        formal_metrics,
        {
            "global_model": asdict(global_model),
            "run_state": asdict(run_state),
            "learner_slots": [asdict(slot) for slot in slots],
        },
        runtime.run_record,
        resolved_runtime_facts(runtime.config),
        config_matches,
    )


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
    commits = _read_syncer_commits(run_root)
    slots = snapshot["learner_slots"]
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
    }
    state = snapshot["run_state"]
    global_version = int(snapshot["global_model"]["version"])
    gates = evaluate_product_gates(
        final_syncer_exit_zero=final_syncer_zero,
        run_finalized=state["phase"] == "finalized",
        global_version=global_version,
        expected_global_version=target,
        final_mean_loss=float(formal_metrics["final_mean_loss"]),
        training_time_seconds=float(formal_metrics["training_time_seconds"]),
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
