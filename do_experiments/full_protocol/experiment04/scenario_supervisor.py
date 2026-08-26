#!/usr/bin/env python3
"""Submit, perturb, and verify one plan04 Full Protocol experiment."""

from __future__ import annotations

import argparse
import csv
import fcntl
import hashlib
import importlib.util
import json
import math
import os
import random
import sqlite3
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

from fs_diloco.core.config import Config, load_config
from fs_diloco.protocol.contributor import ContributorFence
from fs_diloco.runtime.pbs_scheduler import PBSScheduler, normalize_job_id
from fs_diloco.storage.paths import RunPaths
from fs_diloco.tools.launch_independent_run import launch

ACTOR_QUEUE = "regular-g"
ACTOR_WALLTIME = "00:25:00"
FAULT_DELAY_SECONDS = 60.0
BATCH_DELAY_SECONDS = 30.0
SYNCER_RESTART_DELAY_SECONDS = 30.0
DUAL_SYNCER_START_DELAY_SECONDS = 30.0
DUAL_SYNCER_OBSERVATION_SECONDS = 30.0
GLOBAL_STEPS = 25
INNER_STEPS = 200
BASELINE_OPTIMIZER_STEPS = INNER_STEPS * GLOBAL_STEPS
COMPARISON_THRESHOLD = 0.30
LOSS_THRESHOLD = 3.3
TRAINING_TIME_THRESHOLD_SECONDS = 1200.0


@dataclass(frozen=True)
class Scenario:
    """Describe one exact learner launch schedule and fault timeline."""

    experiment_id: int  # Number used by plan04 and run identities.
    learner_batches: tuple[int, ...]  # Ordered scalar-job batch sizes.
    learner_fault: bool  # Whether one admitted bootstrap learner is deleted.
    syncer_fault: str  # One of none, restart, or dual.
    expected_inner_steps: int  # Optimizer steps represented by one proposal.
    expected_quorum_min: int  # Minimum proposals committed per global version.
    expected_quorum_max: int  # Maximum proposals committed per global version.


SCENARIOS: dict[str, Scenario] = {
    "normal": Scenario(1, (8,), False, "none", INNER_STEPS, 4, 8),
    "stagger_4_4": Scenario(2, (4, 4), False, "none", INNER_STEPS, 4, 8),
    "stagger_3_3_2": Scenario(3, (3, 3, 2), False, "none", INNER_STEPS, 4, 8),
    "learner_failure_simultaneous": Scenario(4, (8,), True, "none", INNER_STEPS, 4, 4),
    "learner_failure_staggered": Scenario(5, (4, 4), True, "none", INNER_STEPS, 4, 4),
    "syncer_failureous": Scenario(6, (8,), False, "restart", INNER_STEPS, 4, 4),
    "dual_syncer": Scenario(7, (8,), False, "dual", INNER_STEPS, 4, 4),
}


def _atomic_json(path: Path, payload: dict[str, Any], *, create_only: bool = False) -> None:
    """Publish one fsync-backed JSON object, optionally refusing replacement."""

    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        if create_only:
            os.link(temporary, path)
            temporary.unlink()
        else:
            os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if temporary.exists():
            temporary.unlink()


def _run(command: list[str], *, require_output: bool = False) -> subprocess.CompletedProcess[str]:
    """Run one control command and raise with bounded diagnostics on failure."""

    completed = subprocess.run(command, check=False, capture_output=True, text=True)
    if completed.returncode != 0:
        diagnostic = (completed.stdout + completed.stderr)[-8000:]
        raise RuntimeError(f"command failed ({completed.returncode}): {command!r}\n{diagnostic}")
    if require_output and not completed.stdout.strip():
        raise RuntimeError(f"command returned no output: {command!r}")
    return completed


def _source_provenance(project_root: Path) -> dict[str, Any]:
    """Record allocation-start Git provenance without rejecting local changes."""

    head = _run(["git", "-C", str(project_root), "rev-parse", "HEAD"], require_output=True)
    status = _run(["git", "-C", str(project_root), "status", "--porcelain"])
    return {"git_commit": head.stdout.strip(), "git_dirty": bool(status.stdout.strip())}


def _replace_output_path(command: list[str], path: Path) -> list[str]:
    """Copy a qsub command while replacing its single PBS output path."""

    result = list(command)
    try:
        option = result.index("-o")
    except ValueError as exc:
        raise ValueError("actor qsub command has no output path") from exc
    if option + 1 >= len(result):
        raise ValueError("actor qsub output option has no value")
    result[option + 1] = str(path)
    return result


def _qsub(command: list[str], *, role: str, slot: int | None = None) -> dict[str, Any]:
    """Submit one scalar actor and return the complete scheduler receipt."""

    submitted_at = time.time()
    completed = _run(command, require_output=True)
    job_id = completed.stdout.strip().splitlines()[-1]
    return {
        "role": role,
        "slot": slot,
        "submitted_at": submitted_at,
        "command": command,
        "returncode": completed.returncode,
        "stdout": completed.stdout.strip(),
        "stderr": completed.stderr.strip(),
        "job_id": job_id,
        "job_id_normalized": normalize_job_id(job_id),
    }


def _qdel(job_id: str, *, reason: str) -> dict[str, Any]:
    """Delete one exact scheduler job and retain the operator receipt."""

    requested_at = time.time()
    completed = _run(["qdel", job_id])
    return {
        "job_id": job_id,
        "job_id_normalized": normalize_job_id(job_id),
        "reason": reason,
        "requested_at": requested_at,
        "returncode": completed.returncode,
        "stdout": completed.stdout.strip(),
        "stderr": completed.stderr.strip(),
    }


def _sleep_until(origin: float, delay_seconds: float) -> None:
    """Wait for one monotonic timeline boundary without accumulating drift."""

    while True:
        remaining = origin + delay_seconds - time.monotonic()
        if remaining <= 0.0:
            return
        time.sleep(min(remaining, 1.0))


def _read_rows(
    database: Path,
    query: str,
    parameters: tuple[Any, ...] = (),
) -> list[dict[str, Any]]:
    """Execute one bounded read-only authority query during orchestration."""

    connection = sqlite3.connect(f"file:{database.resolve()}?mode=ro", uri=True, timeout=5.0)
    connection.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in connection.execute(query, parameters).fetchall()]
    finally:
        connection.close()


def _wait_admitted_initial_instances(
    database: Path,
    learner_job_ids: list[str],
    *,
    timeout_seconds: float,
) -> list[dict[str, Any]]:
    """Wait for scheduler-delayed bootstrap jobs to reach the registered fault boundary."""

    expected = {normalize_job_id(job_id) for job_id in learner_job_ids}
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if database.is_file():
            rows = _read_rows(
                database,
                "SELECT instance_id, stream_id, stream_epoch, placement_epoch, status, "
                "pbs_job_id, admitted_at FROM learner_instances "
                "WHERE admitted_at IS NOT NULL AND status='admitted'",
            )
            matched = [
                row
                for row in rows
                if isinstance(row.get("pbs_job_id"), str)
                and normalize_job_id(str(row["pbs_job_id"])) in expected
            ]
            if matched:
                return matched
        time.sleep(1.0)
    raise TimeoutError("no submitted bootstrap learner reached admission before the fault deadline")


def _observe_pre_quorum_version(database: Path) -> dict[str, Any]:
    """Prove that three submitted learners cannot commit a four-way merge."""

    if not database.is_file():
        return {"authority_initialized": False, "global_version": None}
    rows = _read_rows(database, "SELECT MAX(version) AS global_version FROM global_versions")
    version = rows[0]["global_version"]
    if version is not None and int(version) != 0:
        raise RuntimeError("three-learner phase advanced despite the four-learner quorum")
    return {
        "authority_initialized": True,
        "global_version": None if version is None else int(version),
    }


def _choose_victim(run_id: str, admissions: list[dict[str, Any]]) -> dict[str, Any]:
    """Choose a reproducible random admitted learner for destructive injection."""

    seed = int(hashlib.sha256(run_id.encode("utf-8")).hexdigest()[:16], 16)
    ordered = sorted(admissions, key=lambda row: int(row["stream_id"]))
    victim = dict(random.Random(seed).choice(ordered))
    victim["selection_seed"] = seed
    return victim


def _require_outstanding(job_id: str) -> dict[str, Any]:
    """Require one owned job to remain cancellable at its registered fault boundary."""

    observation = PBSScheduler().query(job_id)
    if not observation.outstanding:
        raise RuntimeError(
            f"fault target {job_id} is not outstanding: {observation.classification}"
        )
    return {
        "job_id": job_id,
        "classification": observation.classification,
        "fields": observation.fields,
    }


def _wait_scheduler_running(job_id: str, *, timeout_seconds: float) -> dict[str, Any]:
    """Wait until an owned actor is executing so overlap evidence is not queue time."""

    scheduler = PBSScheduler()
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        observation = scheduler.query(job_id)
        if observation.classification == "running":
            return {
                "job_id": job_id,
                "classification": observation.classification,
                "fields": observation.fields,
                "observed_at": time.time(),
            }
        if not observation.outstanding:
            raise RuntimeError(
                f"syncer candidate ended before running: {observation.classification}"
            )
        time.sleep(1.0)
    raise TimeoutError("syncer candidate did not begin running")


def _wait_primary_syncer_authority(
    database: Path,
    *,
    job_id: str,
    timeout_seconds: float,
) -> dict[str, Any]:
    """Wait until the primary Syncer owns a live epoch before injecting its fault."""

    scheduler = PBSScheduler()
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        observation = scheduler.query(job_id)
        if not observation.outstanding:
            raise RuntimeError(
                f"primary syncer ended before acquiring authority: {observation.classification}"
            )
        if observation.classification == "running" and database.is_file():
            try:
                epochs = _read_rows(database, "SELECT * FROM syncer_epochs ORDER BY epoch")
            except sqlite3.Error:
                epochs = []
            matches = [
                row
                for row in epochs
                if isinstance(row.get("pbs_job_id"), str)
                and normalize_job_id(str(row["pbs_job_id"])) == normalize_job_id(job_id)
                and row.get("final_state") is None
            ]
            if len(matches) > 1:
                raise RuntimeError("primary scheduler job owns multiple live syncer epochs")
            if matches:
                return {
                    "observed_at": time.time(),
                    "scheduler": {
                        "job_id": job_id,
                        "classification": observation.classification,
                        "fields": observation.fields,
                    },
                    "authority_epoch": matches[0],
                }
        time.sleep(1.0)
    raise TimeoutError("primary syncer did not acquire authority before the fault deadline")


def _wait_replacement(
    database: Path,
    *,
    victim_instance_id: str,
    timeout_seconds: float,
) -> dict[str, Any]:
    """Wait for production capacity recovery to admit the exact successor instance."""

    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        rows = _read_rows(
            database,
            "SELECT request_id, role, reason, stream_id, replace_instance_id, state, "
            "pbs_job_id, admitted_instance_id, created_at, updated_at FROM launch_requests "
            "WHERE role<>'bootstrap' ORDER BY created_at",
        )
        exact = [row for row in rows if row["replace_instance_id"] == victim_instance_id]
        if len(exact) > 1:
            raise RuntimeError("capacity service created multiple replacements for one victim")
        if (
            exact
            and exact[0]["state"] == "admitted"
            and exact[0]["admitted_instance_id"]
            and exact[0]["pbs_job_id"]
        ):
            return exact[0]
        time.sleep(1.0)
    raise TimeoutError("production capacity service did not admit the replacement learner")


def _wait_terminal(summary_path: Path, *, timeout_seconds: float) -> dict[str, Any]:
    """Wait for the create-once terminal summary without imposing a pass criterion."""

    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if summary_path.is_file():
            payload = json.loads(summary_path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise RuntimeError("terminal summary is not a JSON object")
            return payload
        time.sleep(2.0)
    raise TimeoutError("Full Protocol run did not publish terminal summary")


def _scheduler_history(job_id: str, scheduler: PBSScheduler) -> dict[str, Any]:
    """Capture current and historical scheduler observations for one owned actor."""

    current = scheduler.query(job_id)
    historical = scheduler.query(job_id, historical=True)
    return {
        "job_id": job_id,
        "current": {
            "classification": current.classification,
            "fields": current.fields,
            "returncode": current.returncode,
            "stderr": current.stderr,
        },
        "historical": {
            "classification": historical.classification,
            "fields": historical.fields,
            "returncode": historical.returncode,
            "stderr": historical.stderr,
        },
    }


def _wait_owned_jobs_finished(
    job_ids: set[str],
    *,
    timeout_seconds: float,
) -> list[dict[str, Any]]:
    """Wait until every exact actor job has scheduler terminal evidence."""

    scheduler = PBSScheduler()
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        histories = [_scheduler_history(job_id, scheduler) for job_id in sorted(job_ids)]
        unfinished = [
            item
            for item in histories
            if item["current"]["classification"] not in {"finished", "no_record"}
            or item["historical"]["classification"] != "finished"
        ]
        if not unfinished:
            return histories
        time.sleep(2.0)
    raise TimeoutError("owned actor jobs did not all reach scheduler FINISH")


def _final_syncer_job_id(database: Path) -> str:
    """Return the scheduler job ID of the last authority-owning syncer epoch."""

    rows = _read_rows(
        database,
        "SELECT pbs_job_id FROM syncer_epochs ORDER BY epoch DESC LIMIT 1",
    )
    if len(rows) != 1 or not isinstance(rows[0].get("pbs_job_id"), str):
        raise RuntimeError("authority does not identify one final syncer job")
    return str(rows[0]["pbs_job_id"])


def _terminal_acceptance(
    *,
    database: Path,
    scheduler_history: list[dict[str, Any]],
    summary_row: dict[str, str],
) -> tuple[dict[str, Any], list[str]]:
    """Evaluate final Syncer, version, loss, and canonical training-time gates."""

    rows = _read_rows(database, "SELECT final_version FROM terminal_state WHERE singleton=1")
    final_version: int | None = None
    if len(rows) == 1:
        try:
            final_version = int(rows[0]["final_version"])
        except (KeyError, TypeError, ValueError):
            pass

    final_syncer_job_id = normalize_job_id(_final_syncer_job_id(database))
    matching_histories = [
        item
        for item in scheduler_history
        if normalize_job_id(str(item.get("job_id", ""))) == final_syncer_job_id
    ]
    historical = matching_histories[0].get("historical", {}) if len(matching_histories) == 1 else {}
    historical_fields = historical.get("fields") or {}
    exit_status = historical_fields.get("Exit_status")
    syncer_normal_exit = (
        len(matching_histories) == 1
        and historical.get("classification") == "finished"
        and str(exit_status) == "0"
    )

    try:
        final_mean_loss = float(summary_row["final_mean_loss"])
    except (KeyError, TypeError, ValueError):
        final_mean_loss = math.nan
    try:
        training_time_seconds = float(summary_row["training_time_seconds"])
    except (KeyError, TypeError, ValueError):
        training_time_seconds = math.nan
    criteria = {
        "final_syncer_normal_exit": syncer_normal_exit,
        "global_version_25": final_version == GLOBAL_STEPS,
        "final_mean_loss_below_3_3": math.isfinite(final_mean_loss)
        and final_mean_loss < LOSS_THRESHOLD,
        "canonical_training_time_below_1200": math.isfinite(training_time_seconds)
        and training_time_seconds < TRAINING_TIME_THRESHOLD_SECONDS,
    }
    errors = [name for name, passed in criteria.items() if not passed]
    return (
        {
            "criteria": criteria,
            "final_syncer_job_id": final_syncer_job_id,
            "final_syncer_exit_status": exit_status,
            "final_version": final_version,
            "final_mean_loss": final_mean_loss,
            "loss_threshold": LOSS_THRESHOLD,
            "training_time_seconds": training_time_seconds,
            "training_time_threshold_seconds": TRAINING_TIME_THRESHOLD_SECONDS,
        },
        errors,
    )


def _discover_authority_jobs(database: Path) -> set[str]:
    """Return actor scheduler IDs already committed by the run authority."""

    if not database.is_file():
        return set()
    rows = _read_rows(
        database,
        "SELECT pbs_job_id FROM learner_instances WHERE pbs_job_id IS NOT NULL "
        "UNION SELECT pbs_job_id FROM syncer_epochs WHERE pbs_job_id IS NOT NULL "
        "UNION SELECT pbs_job_id FROM launch_requests WHERE pbs_job_id IS NOT NULL",
    )
    return {str(row["pbs_job_id"]) for row in rows}


def _best_effort_cancel(job_ids: set[str]) -> list[dict[str, Any]]:
    """Cancel only exact owned jobs while preserving cleanup diagnostics."""

    results: list[dict[str, Any]] = []
    scheduler = PBSScheduler()
    for job_id in sorted(job_ids):
        observation = scheduler.query(job_id)
        if not observation.outstanding:
            continue
        try:
            results.append(_qdel(job_id, reason="supervisor_failure_cleanup"))
        except Exception as exc:  # Cleanup must not hide the primary failure.
            results.append({"job_id": job_id, "error": repr(exc)})
    return results


def _load_summary_tool(project_root: Path) -> ModuleType:
    """Load the repository's canonical standalone run summarizer."""

    path = project_root / "tools/summarize_runs.py"
    specification = importlib.util.spec_from_file_location("plan04_summarize_runs", path)
    if specification is None or specification.loader is None:
        raise RuntimeError("cannot load tools/summarize_runs.py")
    module = importlib.util.module_from_spec(specification)
    sys.modules[specification.name] = module
    specification.loader.exec_module(module)
    return module


def _read_summary_rows(path: Path) -> list[dict[str, str]]:
    """Read the unified CSV after the canonical tool completes its update."""

    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _append_summary(
    *,
    project_root: Path,
    run_root: Path,
    scenario: Scenario,
    comparison_output: Path,
) -> tuple[dict[str, str], dict[str, Any] | None]:
    """Append one run and compare only when both exact baselines already exist."""

    tool = _load_summary_tool(project_root)
    summary_csv = project_root / "runs/summary.csv"
    lock_path = project_root / "runs/.summary.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        tool.update_summary_csv([run_root], summary_csv)
        rows = _read_summary_rows(summary_csv)
    matches = [row for row in rows if row.get("run_id") == run_root.name]
    if len(matches) != 1:
        raise RuntimeError("canonical summary did not contain the completed run exactly once")
    current = matches[0]
    if scenario.experiment_id != 1:
        return current, None

    candidates = [
        row
        for row in rows
        if row.get("run_kind") == "torch_ddp_baseline"
        and row.get("optimizer_steps_min") == str(BASELINE_OPTIMIZER_STEPS)
        and row.get("optimizer_steps_max") == str(BASELINE_OPTIMIZER_STEPS)
    ]
    by_mode = {
        mode: [row for row in candidates if row.get("mode") == mode]
        for mode in ("ddp", "periodic_average")
    }
    if any(len(mode_rows) != 1 for mode_rows in by_mode.values()):
        return current, None
    baselines = [by_mode["ddp"][0], by_mode["periodic_average"][0]]
    ddp, periodic = baselines
    workload_valid = (
        ddp.get("expected_contributors") == "8"
        and ddp.get("synchronization_interval") == "1"
        and ddp.get("synchronization_count") == str(BASELINE_OPTIMIZER_STEPS)
        and periodic.get("expected_contributors") == "8"
        and periodic.get("synchronization_interval") == str(INNER_STEPS)
        and periodic.get("synchronization_count") == str(GLOBAL_STEPS)
        and current.get("expected_contributors") == "8"
        and int(current.get("merge_contributors_min", "0")) >= scenario.expected_quorum_min
        and int(current.get("merge_contributors_max", "0")) <= scenario.expected_quorum_max
        and current.get("synchronization_interval") == str(INNER_STEPS)
        and current.get("synchronization_count") == str(GLOBAL_STEPS)
    )
    if tool.COMPARISON_THRESHOLD != COMPARISON_THRESHOLD:
        raise RuntimeError("canonical summary tool uses the wrong comparison threshold")
    comparison = tool.build_comparisons([*baselines, current])
    comparison["baseline_run_ids"] = [row["run_id"] for row in baselines]
    comparison["normal_run_id"] = current["run_id"]
    comparison["registered_workload"] = {
        "local_steps": INNER_STEPS,
        "global_steps": GLOBAL_STEPS,
        "baseline_optimizer_steps": BASELINE_OPTIMIZER_STEPS,
        "valid": workload_valid,
    }
    comparison["investigation_required"] = not workload_valid or any(
        bool(row["investigation_required"]) for row in comparison["comparisons"]
    )
    _atomic_json(comparison_output, comparison, create_only=True)
    return current, comparison


def _cold_data_cache_evidence(
    run_root: Path,
    summary_row: dict[str, str],
) -> dict[str, Any]:
    """Verify one cold Syncer build and shared artifact reads across every stream."""

    expected_recipe = summary_row.get("data_recipe_sha256")
    expected_payload = summary_row.get("data_payload_sha256")
    if not expected_recipe or not expected_payload:
        raise RuntimeError("canonical summary lacks global data artifact identity")
    metric_paths = tuple(sorted((run_root / "metrics").glob("**/*.jsonl")))
    learner_streams: set[int] = set()
    learner_attempts = 0
    syncer_rows: list[dict[str, Any]] = []
    for path in metric_paths:
        rows: list[dict[str, Any]] = []
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise RuntimeError(f"invalid telemetry JSON at {path}:{line_number}") from exc
            if not isinstance(row, dict):
                raise RuntimeError(f"telemetry row is not an object at {path}:{line_number}")
            rows.append(row)
        kinds = {row.get("actor_kind") for row in rows}
        if kinds == {"learner"} and any(
            row.get("event_type") == "first_batch_ready" for row in rows
        ):
            artifact_events = [
                row for row in rows if row.get("event_type") == "data_artifact_validated"
            ]
            first_events = [row for row in rows if row.get("event_type") == "first_batch_ready"]
            admission = next(
                (row for row in rows if row.get("event_type") == "admission_granted"),
                None,
            )
            if (
                len(artifact_events) != 1
                or len(first_events) != 1
                or admission is None
                or artifact_events[0].get("recipe_sha256") != expected_recipe
                or artifact_events[0].get("payload_sha256") != expected_payload
                or first_events[0].get("recipe_sha256") != expected_recipe
                or first_events[0].get("payload_sha256") != expected_payload
            ):
                raise RuntimeError("Learner telemetry does not bind the shared data artifact")
            learner_streams.add(int(admission["fence"]["stream_id"]))
            learner_attempts += 1
        elif kinds == {"syncer"}:
            syncer_rows.extend(rows)
    event_types = [row.get("event_type") for row in syncer_rows]
    build_events = [
        row for row in syncer_rows if row.get("event_type") == "data_cache_build_completed"
    ]
    if (
        learner_streams != set(range(8))
        or learner_attempts < 8
        or event_types.count("data_cache_build_started") != 1
        or len(build_events) != 1
        or "data_cache_hit" in event_types
        or build_events[0].get("cache_status") != "built"
        or build_events[0].get("recipe_sha256") != expected_recipe
        or build_events[0].get("payload_sha256") != expected_payload
    ):
        raise RuntimeError("cold cache build or eight-stream shared-reader evidence is invalid")
    return {
        "recipe_sha256": expected_recipe,
        "payload_sha256": expected_payload,
        "payload_size_bytes": summary_row.get("data_payload_size_bytes"),
        "block_count": summary_row.get("data_block_count"),
        "cache_root": summary_row.get("data_cache_root"),
        "build_count": len(build_events),
        "learner_attempt_count": learner_attempts,
        "learner_streams": sorted(learner_streams),
        "metric_paths": [str(path) for path in metric_paths],
    }


def _authority_evidence(
    *,
    run_root: Path,
    config: Config,
    scenario: Scenario,
    initial_learner_job_ids: list[str],
    primary_syncer_job_id: str,
    successor_syncer_job_id: str | None,
    victim: dict[str, Any] | None,
    replacement: dict[str, Any] | None,
) -> dict[str, Any]:
    """Validate terminal workload, membership recovery, topology, and lease history."""

    database = RunPaths(run_root).sqlite_db
    connection = sqlite3.connect(f"file:{database.resolve()}?mode=ro", uri=True, timeout=5.0)
    connection.row_factory = sqlite3.Row
    try:
        integrity = [tuple(row) for row in connection.execute("PRAGMA integrity_check")]
        controller = dict(
            connection.execute("SELECT * FROM controller_state WHERE singleton=1").fetchone()
        )
        terminal = dict(
            connection.execute("SELECT * FROM terminal_state WHERE singleton=1").fetchone()
        )
        epochs = [
            dict(row) for row in connection.execute("SELECT * FROM syncer_epochs ORDER BY epoch")
        ]
        instances = [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM learner_instances ORDER BY registered_at, instance_id"
            )
        ]
        launches = [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM launch_requests ORDER BY created_at, request_id"
            )
        ]
        fences = [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM terminal_contributor_fences WHERE generation=? "
                "ORDER BY stable_contributor_key",
                (int(controller["generation"]),),
            )
        ]
        versions = [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM global_versions ORDER BY version"
            ).fetchall()
        ]
        progress = [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM contributor_progress ORDER BY stable_contributor_key"
            )
        ]
        capacity = [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM capacity_observations ORDER BY observation_seq"
            )
        ]
        updates = tuple(
            dict(row)
            for row in connection.execute(
                """
                SELECT u.*, r.fence_json
                FROM updates AS u
                JOIN cycle_receipts AS r ON r.receipt_id=u.cycle_receipt_id
                ORDER BY u.update_id
                """
            ).fetchall()
        )
    finally:
        connection.close()

    if integrity != [("ok",)]:
        raise RuntimeError(f"authority integrity check failed: {integrity}")
    if controller["state"] != "finalized" or terminal["state"] != "finalized":
        raise RuntimeError("terminal authority is not finalized")
    if int(terminal["final_version"]) != GLOBAL_STEPS:
        raise RuntimeError("terminal authority did not stop at global version 25")
    if [int(row["version"]) for row in versions] != list(range(GLOBAL_STEPS + 1)):
        raise RuntimeError("global versions are not complete and contiguous")

    applied_counts: dict[int, int] = {}
    for update in updates:
        if update["status"] == "applied":
            version = int(update["applied_version"])
            applied_counts[version] = applied_counts.get(version, 0) + 1
    if set(applied_counts) != set(range(1, GLOBAL_STEPS + 1)) or any(
        not scenario.expected_quorum_min <= count <= scenario.expected_quorum_max
        for count in applied_counts.values()
    ):
        raise RuntimeError("applied updates do not form 25 valid merge quorums")
    if config.training.inner_steps != scenario.expected_inner_steps:
        raise RuntimeError("resolved config has the wrong local-step workload")
    if (
        config.sync.stop_after_outer_steps != GLOBAL_STEPS
        or config.sync.quorum_min != scenario.expected_quorum_min
        or config.sync.quorum_max != scenario.expected_quorum_max
        or config.membership.stream_pool_size != 8
        or config.membership.bootstrap_instances != 8
    ):
        raise RuntimeError("resolved config differs from the registered topology or merge workload")

    expected_streams = {str(index) for index in range(8)}
    fence_streams = {str(row["stable_contributor_key"]) for row in fences}
    terminal_states = {str(row["state"]) for row in fences}
    if not fence_streams <= expected_streams or not terminal_states <= {"acked", "hard_crash"}:
        raise RuntimeError("terminal fences contain a foreign or unadjudicated stream")
    for row in fences:
        ContributorFence.from_dict(json.loads(str(row["fence_json"])))
    progress_streams = {str(row["stable_contributor_key"]) for row in progress}
    if not progress_streams <= expected_streams:
        raise RuntimeError("contributor progress contains a stream outside the configured pool")

    initial_jobs = {normalize_job_id(job_id) for job_id in initial_learner_job_ids}
    initial_instances = [
        row
        for row in instances
        if isinstance(row.get("pbs_job_id"), str)
        and normalize_job_id(str(row["pbs_job_id"])) in initial_jobs
    ]
    admitted_initial_jobs = {normalize_job_id(str(row["pbs_job_id"])) for row in initial_instances}
    if not admitted_initial_jobs <= initial_jobs:
        raise RuntimeError("authority binds a learner outside the eight submitted bootstrap jobs")
    bootstrap_launches = [row for row in launches if row["role"] == "bootstrap"]
    launch_jobs = {normalize_job_id(str(row["pbs_job_id"])) for row in bootstrap_launches}
    if (
        len(bootstrap_launches) != len(initial_instances)
        or not {int(row["bootstrap_slot"]) for row in bootstrap_launches} <= set(range(8))
        or {str(row["state"]) for row in bootstrap_launches} != {"admitted"}
        or launch_jobs != admitted_initial_jobs
        or {str(row["admitted_instance_id"]) for row in bootstrap_launches}
        != {str(row["instance_id"]) for row in initial_instances}
    ):
        raise RuntimeError("bootstrap authorizations do not match admitted submitted jobs")

    replacement_evidence: dict[str, Any] | None = None
    nonbootstrap = [row for row in launches if row["role"] != "bootstrap"]
    if scenario.learner_fault:
        if victim is None or replacement is None or len(nonbootstrap) != 1:
            raise RuntimeError("learner fault lacks one exact replacement authorization")
        request = nonbootstrap[0]
        old = [row for row in instances if row["instance_id"] == victim["instance_id"]]
        new = [
            row for row in instances if row["instance_id"] == replacement["admitted_instance_id"]
        ]
        if (
            request["request_id"] != replacement["request_id"]
            or request["replace_instance_id"] != victim["instance_id"]
            or request["admitted_instance_id"] != replacement["admitted_instance_id"]
            or normalize_job_id(str(request["pbs_job_id"]))
            != normalize_job_id(str(replacement["pbs_job_id"]))
            or normalize_job_id(str(request["pbs_job_id"])) in initial_jobs
            or float(request["created_at"]) < float(victim["qdel"]["requested_at"]) - 1.0
            or request["reason"] != "confirmed_scheduler_terminal_after_progress_stall"
            or request["state"] != "admitted"
            or len(old) != 1
            or len(new) != 1
            or old[0]["status"] != "expired"
            or int(new[0]["stream_id"]) != int(old[0]["stream_id"])
            or int(new[0]["stream_epoch"]) <= int(old[0]["stream_epoch"])
            or int(new[0]["placement_epoch"]) <= int(old[0]["placement_epoch"])
        ):
            raise RuntimeError("replacement does not prove exact expired-stream succession")
        admitted_at = float(new[0]["admitted_at"])
        latest_at_admission = max(
            int(row["version"]) for row in versions if float(row["committed_at"]) <= admitted_at
        )
        successor_updates = sorted(
            (
                row
                for row in updates
                if ContributorFence.from_dict(json.loads(str(row["fence_json"]))).instance_id
                == replacement["admitted_instance_id"]
            ),
            key=lambda row: (int(row["applied_version"] or GLOBAL_STEPS + 1), row["update_id"]),
        )
        if (
            not successor_updates
            or int(successor_updates[0]["base_global_version"]) < latest_at_admission
        ):
            raise RuntimeError("replacement did not train from its admission-time latest version")
        replacement_evidence = {
            "request": request,
            "victim": old[0],
            "successor": new[0],
            "latest_version_at_admission": latest_at_admission,
            "first_successor_update": successor_updates[0],
        }
    elif nonbootstrap:
        raise RuntimeError("fault-free scenario created an unexpected capacity launch")

    expected_epoch_states = (
        ("released",) if scenario.syncer_fault == "none" else ("expired", "released")
    )
    if tuple(str(row["final_state"]) for row in epochs) != expected_epoch_states:
        raise RuntimeError("syncer epoch lifecycle differs from the registered fault scenario")
    if normalize_job_id(str(epochs[0]["pbs_job_id"])) != normalize_job_id(primary_syncer_job_id):
        raise RuntimeError("primary syncer epoch does not match its scheduler job")
    if successor_syncer_job_id is not None:
        if (
            len(epochs) != 2
            or normalize_job_id(str(epochs[1]["pbs_job_id"]))
            != normalize_job_id(successor_syncer_job_id)
            or int(epochs[0]["superseded_by_epoch"] or -1) != int(epochs[1]["epoch"])
        ):
            raise RuntimeError("successor syncer epoch is not linked to the expired primary")
        successor_epoch = int(epochs[1]["epoch"])
        successor_versions = [
            int(row["version"])
            for row in versions
            if int(row["committed_by_epoch"]) == successor_epoch
        ]
        if not successor_versions:
            raise RuntimeError("successor syncer committed no global publication")
    elif len(epochs) != 1:
        raise RuntimeError("fault-free scenario has multiple syncer authority epochs")

    final_epoch = int(epochs[-1]["epoch"])
    latest_version = versions[-1]
    if int(latest_version["committed_by_epoch"]) != final_epoch:
        raise RuntimeError("the final live syncer epoch did not publish the latest model weight")
    expected_latest_weight = str(latest_version["weight_relative_path"])
    final_epoch_weight_root = RunPaths(run_root).weight_epochs / f"e{final_epoch:06d}"
    final_epoch_weight_objects = (
        list(final_epoch_weight_root.rglob("*")) if final_epoch_weight_root.is_dir() else []
    )
    if any(path.is_symlink() for path in final_epoch_weight_objects):
        raise RuntimeError("the final syncer weight scope contains a symlink")
    retained_final_epoch_weights = sorted(
        RunPaths(run_root).relative(path)
        for path in final_epoch_weight_objects
        if path.is_file()
    )
    if expected_latest_weight not in retained_final_epoch_weights:
        raise RuntimeError("the final syncer scope does not contain the latest weight")
    if any(
        path.stat().st_mode & 0o222 for path in final_epoch_weight_objects if path.is_file()
    ):
        raise RuntimeError("the final syncer weight scope contains a mutable object")

    return {
        "integrity_check": [row[0] for row in integrity],
        "controller": controller,
        "terminal": terminal,
        "merge_counts": applied_counts,
        "applied_proposal_count": sum(applied_counts.values()),
        "versions": versions,
        "syncer_epochs": epochs,
        "latest_weight_relative_path": expected_latest_weight,
        "retained_final_epoch_weight_paths": retained_final_epoch_weights,
        "terminal_fences": fences,
        "contributor_progress": progress,
        "bootstrap_launches": bootstrap_launches,
        "replacement": replacement_evidence,
        "capacity_observations": capacity,
    }


def _validate_submission_timeline(
    *,
    scenario: Scenario,
    origin_wall: float,
    primary_syncer: dict[str, Any],
    learners: list[dict[str, Any]],
    successor_syncer: dict[str, Any] | None,
    syncer_qdel: dict[str, Any] | None,
    conflict_snapshot: dict[str, Any] | None,
    victim: dict[str, Any] | None,
) -> dict[str, Any]:
    """Validate exact batch, learner-fault, and syncer-fault scheduler timing."""

    if len(learners) != 8 or [int(row["slot"]) for row in learners] != list(range(8)):
        raise RuntimeError("submission timeline does not contain eight ordered learner slots")
    boundaries: list[dict[str, Any]] = []
    offset = 0
    for batch_index, batch_size in enumerate(scenario.learner_batches):
        batch = learners[offset : offset + batch_size]
        start = min(float(row["submitted_at"]) for row in batch)
        expected = origin_wall + batch_index * BATCH_DELAY_SECONDS
        if start < expected - 1.0:
            raise RuntimeError("a learner batch was submitted before its registered boundary")
        boundaries.append(
            {
                "batch_index": batch_index,
                "size": batch_size,
                "first_submitted_at": start,
                "offset_seconds": start - origin_wall,
            }
        )
        offset += batch_size
    if len(scenario.learner_batches) == 1:
        simultaneous_span = max(float(row["submitted_at"]) for row in learners) - min(
            float(row["submitted_at"]) for row in learners
        )
        if simultaneous_span > 10.0:
            raise RuntimeError("simultaneous learner submissions span more than ten seconds")
    if abs(float(primary_syncer["submitted_at"]) - origin_wall) > 10.0:
        raise RuntimeError("primary syncer was not submitted at the initial boundary")

    if scenario.learner_fault:
        if victim is None or not isinstance(victim.get("qdel"), dict):
            raise RuntimeError("learner fault lacks qdel timeline evidence")
        qdel = victim["qdel"]
        learner_jobs = {
            normalize_job_id(str(row["job_id"]))
            for row in learners
            if isinstance(row.get("job_id"), str)
        }
        qdel_job = normalize_job_id(str(qdel.get("job_id", "")))
        if (
            qdel_job not in learner_jobs
            or float(qdel["requested_at"]) - origin_wall < FAULT_DELAY_SECONDS - 1.0
        ):
            raise RuntimeError("learner fault did not delete an initial job after 60 seconds")
    elif victim is not None:
        raise RuntimeError("fault-free scenario contains learner qdel evidence")

    if scenario.syncer_fault == "restart":
        if successor_syncer is None or syncer_qdel is None:
            raise RuntimeError("syncer restart lacks successor or qdel evidence")
        qdel_offset = float(syncer_qdel["requested_at"]) - origin_wall
        successor_gap = float(successor_syncer["submitted_at"]) - float(syncer_qdel["requested_at"])
        if qdel_offset < FAULT_DELAY_SECONDS - 1.0 or successor_gap < (
            SYNCER_RESTART_DELAY_SECONDS - 1.0
        ):
            raise RuntimeError("syncer restart did not preserve its 60+30 second boundaries")
    elif scenario.syncer_fault == "dual":
        if successor_syncer is None or syncer_qdel is None or conflict_snapshot is None:
            raise RuntimeError("dual-syncer scenario lacks conflict/takeover evidence")
        candidate_offset = float(successor_syncer["submitted_at"]) - origin_wall
        overlap = float(syncer_qdel["requested_at"]) - float(successor_syncer["submitted_at"])
        if candidate_offset < DUAL_SYNCER_START_DELAY_SECONDS - 1.0 or overlap < (
            DUAL_SYNCER_OBSERVATION_SECONDS - 1.0
        ):
            raise RuntimeError("dual-syncer scenario did not preserve both 30-second boundaries")
        epochs = conflict_snapshot.get("syncer_epochs")
        if (
            not isinstance(epochs, list)
            or len(epochs) != 1
            or epochs[0].get("final_state") is not None
            or conflict_snapshot.get("candidate_scheduler_state") != "running"
            or float(syncer_qdel["requested_at"])
            - float(conflict_snapshot.get("candidate_running_observed_at", 0.0))
            < DUAL_SYNCER_OBSERVATION_SECONDS - 1.0
        ):
            raise RuntimeError("second syncer was not fenced behind the live primary lease")
    return {"batch_boundaries": boundaries}


def _evidence_paths(
    *,
    project_root: Path,
    run_root: Path,
    log_root: Path,
    comparison_output: Path,
) -> list[str]:
    """Collect regular files supporting one gate without including the gate itself."""

    candidates = [
        project_root / "runs/summary.csv",
        run_root / "control/run_descriptor.json",
        run_root / "control/run_config.resolved.yaml",
        run_root / "control/data_artifact.json",
        run_root / "control/syncer_metadata.sqlite3",
        run_root / "control/summary.json",
        run_root / "control/stop.json",
        log_root / "submission_receipt.json",
        log_root / "scenario_state.json",
        comparison_output,
    ]
    if log_root.is_dir():
        candidates.extend(path for path in log_root.rglob("*") if path.is_file())
    metrics_root = run_root / "metrics"
    if metrics_root.is_dir():
        candidates.extend(path for path in metrics_root.rglob("*") if path.is_file())
    return sorted(
        {str(path.resolve()) for path in candidates if path.is_file() and not path.is_symlink()}
    )


def _scenario_requirement(scenario: Scenario) -> str:
    """Map one plan experiment to its primary requirement owner."""

    return {
        1: "NORMAL-01",
        2: "STAGGER-01",
        3: "STAGGER-01",
        4: "LEARNER-FAULT-01",
        5: "LEARNER-FAULT-01",
        6: "SYNCER-FAULT-01",
        7: "DUAL-SYNCER-01",
    }[scenario.experiment_id]


def supervise(
    *,
    project_root: Path,
    config_path: Path,
    scenario_name: str,
    run_id: str,
    run_root: Path,
    log_root: Path,
    evidence_output: Path,
    timeout_seconds: float,
) -> dict[str, Any]:
    """Own one scenario from immutable initialization through terminal evidence."""

    scenario = SCENARIOS[scenario_name]
    source_provenance = _source_provenance(project_root)
    config = load_config(config_path)
    if config.terminal.admission_close_policy != "global_target":
        raise RuntimeError("scenario config uses the wrong terminal ownership policy")
    owned_jobs: set[str] = set()
    timeline: dict[str, Any] = {
        "scenario": scenario_name,
        "run_id": run_id,
        "events": [],
    }
    database = run_root / "control/syncer_metadata.sqlite3"
    comparison_output = evidence_output.with_name(f"{evidence_output.stem}_comparison.json")
    log_root.mkdir(parents=True, exist_ok=False)
    try:
        prepared = launch(
            config_path=config_path,
            run_id=run_id,
            shared_root=str(run_root),
            project_root=project_root,
            submit=False,
            syncer_walltime=ACTOR_WALLTIME,
            learner_walltime=ACTOR_WALLTIME,
            log_root=log_root,
            actor_queue=ACTOR_QUEUE,
        )
        origin_monotonic = time.monotonic()
        origin_wall = time.time()
        primary_syncer = _qsub(prepared["syncer_qsub"], role="syncer_primary")
        owned_jobs.add(str(primary_syncer["job_id"]))
        timeline["events"].append(primary_syncer)

        learner_receipts: list[dict[str, Any]] = []
        offset = 0
        for batch_index, batch_size in enumerate(scenario.learner_batches):
            _sleep_until(origin_monotonic, batch_index * BATCH_DELAY_SECONDS)
            if scenario_name == "stagger_3_3_2" and batch_index == 1:
                observation = _observe_pre_quorum_version(database)
                first_batch_scheduler = [
                    _require_outstanding(str(receipt["job_id"])) for receipt in learner_receipts
                ]
                timeline["events"].append(
                    {
                        "role": "pre_quorum_observation",
                        "submitted_learners": offset,
                        "observed_at": time.time(),
                        "scheduler": first_batch_scheduler,
                        **observation,
                    }
                )
            for command in prepared["learner_qsubs"][offset : offset + batch_size]:
                receipt = _qsub(command, role="learner", slot=offset)
                owned_jobs.add(str(receipt["job_id"]))
                learner_receipts.append(receipt)
                timeline["events"].append(receipt)
                offset += 1
            _atomic_json(log_root / "scenario_state.json", timeline)
        if offset != 8:
            raise RuntimeError("registered learner batches do not submit exactly eight jobs")

        submission_receipt = {
            "submission_status": "submitted",
            "scenario": scenario_name,
            "actor_queue": ACTOR_QUEUE,
            "actor_walltime": ACTOR_WALLTIME,
            "syncer_job_id": primary_syncer["job_id"],
            "learner_job_ids": [row["job_id"] for row in learner_receipts],
            "syncer_submission": primary_syncer,
            "learner_submissions": learner_receipts,
        }
        _atomic_json(log_root / "submission_receipt.json", submission_receipt, create_only=True)
        victim: dict[str, Any] | None = None
        replacement: dict[str, Any] | None = None
        successor_syncer: dict[str, Any] | None = None
        syncer_qdel: dict[str, Any] | None = None
        conflict_snapshot: dict[str, Any] | None = None
        if scenario.learner_fault:
            _sleep_until(origin_monotonic, FAULT_DELAY_SECONDS)
            admissions = _wait_admitted_initial_instances(
                database,
                [str(row["job_id"]) for row in learner_receipts],
                timeout_seconds=min(300.0, timeout_seconds),
            )
            victim = _choose_victim(run_id, admissions)
            target_job = str(victim["pbs_job_id"])
            victim["pre_qdel_scheduler"] = _require_outstanding(target_job)
            victim["qdel"] = _qdel(target_job, reason="plan04_learner_fault")
            timeline["events"].append({"role": "learner_fault", **victim})
            _atomic_json(log_root / "scenario_state.json", timeline)
            try:
                replacement = _wait_replacement(
                    database,
                    victim_instance_id=str(victim["instance_id"]),
                    timeout_seconds=min(300.0, timeout_seconds),
                )
            except TimeoutError as exc:
                timeline["events"].append(
                    {
                        "role": "learner_replacement_observation",
                        "error": str(exc),
                        "observed_at": time.time(),
                    }
                )
            else:
                replacement_job_id = str(replacement["pbs_job_id"])
                owned_jobs.add(replacement_job_id)
                timeline["events"].append({"role": "learner_replacement", **replacement})
            _atomic_json(log_root / "scenario_state.json", timeline)
        elif scenario.syncer_fault == "restart":
            _sleep_until(origin_monotonic, FAULT_DELAY_SECONDS)
            fault_boundary = _wait_primary_syncer_authority(
                database,
                job_id=str(primary_syncer["job_id"]),
                timeout_seconds=min(300.0, timeout_seconds),
            )
            timeline["events"].append({"role": "primary_syncer_fault_boundary", **fault_boundary})
            syncer_qdel = _qdel(str(primary_syncer["job_id"]), reason="plan04_syncer_restart_fault")
            restart_origin = time.monotonic()
            timeline["events"].append({"role": "syncer_fault", **syncer_qdel})
            _atomic_json(log_root / "scenario_state.json", timeline)
            _sleep_until(restart_origin, SYNCER_RESTART_DELAY_SECONDS)
            successor_command = _replace_output_path(
                prepared["syncer_qsub"], log_root / "syncer_successor.log"
            )
            successor_syncer = _qsub(successor_command, role="syncer_successor")
            owned_jobs.add(str(successor_syncer["job_id"]))
            timeline["events"].append(successor_syncer)
            _atomic_json(log_root / "scenario_state.json", timeline)
        elif scenario.syncer_fault == "dual":
            _sleep_until(origin_monotonic, DUAL_SYNCER_START_DELAY_SECONDS)
            successor_command = _replace_output_path(
                prepared["syncer_qsub"], log_root / "syncer_candidate.log"
            )
            successor_syncer = _qsub(successor_command, role="syncer_candidate")
            owned_jobs.add(str(successor_syncer["job_id"]))
            timeline["events"].append(successor_syncer)
            _atomic_json(log_root / "scenario_state.json", timeline)
            candidate_running = _wait_scheduler_running(
                str(successor_syncer["job_id"]),
                timeout_seconds=min(180.0, timeout_seconds),
            )
            running_origin = time.monotonic()
            _sleep_until(running_origin, DUAL_SYNCER_OBSERVATION_SECONDS)
            candidate = _require_outstanding(str(successor_syncer["job_id"]))
            conflict_snapshot = {
                "observed_at": time.time(),
                "candidate_scheduler_state": candidate["classification"],
                "candidate_running_observed_at": candidate_running["observed_at"],
                "candidate_running_observation": candidate_running,
                "syncer_epochs": _read_rows(database, "SELECT * FROM syncer_epochs ORDER BY epoch"),
            }
            _require_outstanding(str(primary_syncer["job_id"]))
            syncer_qdel = _qdel(
                str(primary_syncer["job_id"]), reason="plan04_dual_syncer_primary_fault"
            )
            timeline["events"].append(
                {
                    "role": "dual_syncer_observation",
                    "conflict_snapshot": conflict_snapshot,
                    "primary_qdel": syncer_qdel,
                }
            )
            _atomic_json(log_root / "scenario_state.json", timeline)

        terminal_summary = _wait_terminal(
            run_root / "control/summary.json",
            timeout_seconds=timeout_seconds,
        )
        owned_jobs.update(_discover_authority_jobs(database))
        final_syncer_job_id = _final_syncer_job_id(database)
        _wait_owned_jobs_finished(
            {final_syncer_job_id},
            timeout_seconds=min(180.0, timeout_seconds),
        )
        scheduler = PBSScheduler()
        scheduler_history = [_scheduler_history(job_id, scheduler) for job_id in sorted(owned_jobs)]
        summary_row, comparison = _append_summary(
            project_root=project_root,
            run_root=run_root,
            scenario=scenario,
            comparison_output=comparison_output,
        )
        acceptance, errors = _terminal_acceptance(
            database=database,
            scheduler_history=scheduler_history,
            summary_row=summary_row,
        )
        diagnostics: list[str] = []
        try:
            data_cache = _cold_data_cache_evidence(run_root, summary_row)
        except Exception as exc:
            diagnostics.append(f"data_cache: {type(exc).__name__}: {exc}")
            errors.append("global data cache cold-build evidence is invalid")
            data_cache = {"error": str(exc)}
        try:
            timeline_evidence = _validate_submission_timeline(
                scenario=scenario,
                origin_wall=origin_wall,
                primary_syncer=primary_syncer,
                learners=learner_receipts,
                successor_syncer=successor_syncer,
                syncer_qdel=syncer_qdel,
                conflict_snapshot=conflict_snapshot,
                victim=victim,
            )
        except Exception as exc:
            diagnostics.append(f"timeline: {type(exc).__name__}: {exc}")
            timeline_evidence = {"error": str(exc)}
        try:
            authority = _authority_evidence(
                run_root=run_root,
                config=config,
                scenario=scenario,
                initial_learner_job_ids=[str(row["job_id"]) for row in learner_receipts],
                primary_syncer_job_id=str(primary_syncer["job_id"]),
                successor_syncer_job_id=(
                    None if successor_syncer is None else str(successor_syncer["job_id"])
                ),
                victim=victim,
                replacement=replacement,
            )
        except Exception as exc:
            diagnostics.append(f"authority: {type(exc).__name__}: {exc}")
            authority = {"error": str(exc)}
        requirements_covered = [
            "PKG-01",
            "TOPO-01",
            "WORK-01",
            _scenario_requirement(scenario),
        ]
        if comparison is not None:
            requirements_covered.append("METRICS-01")
        timeline["terminal_summary"] = terminal_summary
        timeline["scheduler_history"] = scheduler_history
        _atomic_json(log_root / "scenario_state.json", timeline)
        evidence_paths = _evidence_paths(
            project_root=project_root,
            run_root=run_root,
            log_root=log_root,
            comparison_output=comparison_output,
        )
        return {
            "status": "PASS" if not errors else "FAIL",
            "gate": f"plan04_experiment_{scenario.experiment_id}",
            "experiment_id": str(scenario.experiment_id),
            "scenario": scenario_name,
            "requirements_covered": sorted(set(requirements_covered)),
            "environment": {
                "python": sys.version,
                "pbs_job_id": os.environ.get("PBS_JOBID"),
                "source": source_provenance,
                "hostname": os.uname().nodename,
                "modules": os.environ.get("LOADEDMODULES", "").split(":")
                if os.environ.get("LOADEDMODULES")
                else [],
                "actor_queue": ACTOR_QUEUE,
                "actor_walltime": ACTOR_WALLTIME,
            },
            "config": {
                "path": str(config_path),
                "inner_steps": config.training.inner_steps,
                "global_steps": config.sync.stop_after_outer_steps,
                "merge_quorum_min": config.sync.quorum_min,
                "merge_quorum_max": config.sync.quorum_max,
                "quorum_collection_grace_seconds": (config.sync.quorum_collection_grace_seconds),
                "stream_pool_size": config.membership.stream_pool_size,
                "data_cache_dir": config.data.cache_dir,
                "bootstrap_admission_timeout_seconds": (
                    config.membership.bootstrap_admission_timeout_seconds
                ),
                "syncer_initial_admission_overlap_seconds": (
                    config.membership.syncer_initial_admission_overlap_seconds
                ),
            },
            "workload": {
                "initial_learner_jobs": 8,
                "initial_syncer_jobs": 1,
                "successor_syncer_jobs": 0 if successor_syncer is None else 1,
                "replacement_learner_jobs": 0 if replacement is None else 1,
                "applied_local_steps": scenario.expected_inner_steps
                * int(authority.get("applied_proposal_count", 0)),
            },
            "timeline": {**timeline_evidence, "events": timeline["events"]},
            "authority": authority,
            "scheduler_history": scheduler_history,
            "acceptance": acceptance,
            "diagnostics": diagnostics,
            "metrics": {
                "summary_row": summary_row,
                "comparison": comparison,
                "data_cache": data_cache,
            },
            "errors": errors,
            "evidence_paths": evidence_paths,
            "cleanup": {
                "owner": f"plan04:{run_id}",
                "eligible": not errors,
                "active_or_queued_jobs": [],
                "owned_job_ids": sorted(owned_jobs),
            },
        }
    except Exception as exc:
        owned_jobs.update(_discover_authority_jobs(database))
        cleanup = _best_effort_cancel(owned_jobs)
        timeline["failure"] = {"type": type(exc).__name__, "message": str(exc)}
        timeline["cleanup"] = cleanup
        _atomic_json(log_root / "scenario_state.json", timeline)
        return {
            "status": "FAIL",
            "gate": f"plan04_experiment_{scenario.experiment_id}",
            "experiment_id": str(scenario.experiment_id),
            "scenario": scenario_name,
            "requirements_covered": [_scenario_requirement(scenario)],
            "environment": {
                "python": sys.version,
                "pbs_job_id": os.environ.get("PBS_JOBID"),
                "source": source_provenance,
                "hostname": os.uname().nodename,
            },
            "config": {"path": str(config_path)},
            "workload": None,
            "metrics": {},
            "errors": [f"{type(exc).__name__}: {exc}"],
            "evidence_paths": _evidence_paths(
                project_root=project_root,
                run_root=run_root,
                log_root=log_root,
                comparison_output=comparison_output,
            ),
            "cleanup": {
                "owner": f"plan04:{run_id}",
                "eligible": False,
                "owned_job_ids": sorted(owned_jobs),
                "actions": cleanup,
            },
        }


def build_parser() -> argparse.ArgumentParser:
    """Build the exact scenario supervisor command-line interface."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--scenario", choices=tuple(SCENARIOS), required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--log-root", type=Path, required=True)
    parser.add_argument("--evidence-output", type=Path, required=True)
    parser.add_argument("--timeout-seconds", type=float, default=1380.0)
    return parser


def main(argv: list[str] | None = None) -> None:
    """Run one scenario and publish a create-only final artifact."""

    args = build_parser().parse_args(argv)
    if args.timeout_seconds <= 0.0:
        raise SystemExit("--timeout-seconds must be positive")
    payload = supervise(
        project_root=args.project_root.resolve(),
        config_path=args.config.resolve(),
        scenario_name=args.scenario,
        run_id=args.run_id,
        run_root=args.run_root.resolve(),
        log_root=args.log_root.resolve(),
        evidence_output=args.evidence_output.resolve(),
        timeout_seconds=args.timeout_seconds,
    )
    _atomic_json(args.evidence_output.resolve(), payload, create_only=True)
    print(payload["status"])
    if payload["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
