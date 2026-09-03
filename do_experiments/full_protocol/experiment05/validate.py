#!/usr/bin/env python3
"""Run dependency-light static validation for the Experiment 05 definition."""

from __future__ import annotations

import argparse
import ast
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import yaml

sys.dont_write_bytecode = True
SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parents[2]
for import_root in (PROJECT_ROOT, SCRIPT_DIR):
    if str(import_root) not in sys.path:
        sys.path.insert(0, str(import_root))

from allocation_runner import (  # noqa: E402
    _initialize_run,
    _materialize_scenario_config,
    _mpi_command,
    _prepare_harness_directories,
)
from evidence import (  # noqa: E402
    PRODUCT_GATE_KEYS,
    SHORT_PRODUCT_GATE_KEYS,
    _all_json_numbers_finite,
    _bootstrap_manifest_matches_launches,
    _commit_conditions,
    _learner_cycle_is_complete,
    _read_debug_rows,
    _selected_aggregates_match,
    _syncer_cycle_is_complete,
    evaluate_optimization_score,
    evaluate_product_gates,
    evaluate_short_product_gates,
    expected_actor_attempt_count,
    resolved_runtime_facts,
    schedule_conditions,
)
from harness_io import publish_immutable_json, read_immutable_json  # noqa: E402
from rank_wrapper import RankContext, _bootstrap_request_from_manifest  # noqa: E402
from scenarios import (  # noqa: E402
    BATCH_DELAY_SECONDS,
    LEARNER_COUNT,
    LOSS_THRESHOLD,
    PRE_QUORUM_MARGIN_SECONDS,
    SCENARIOS,
    SCHEDULE_LATE_TOLERANCE_SECONDS,
    SYNCER_RANK,
    TRAINING_TIME_THRESHOLD_SECONDS,
    WORLD_SIZE,
)

OWNED_PYTHON = (
    "allocation_runner.py",
    "evidence.py",
    "harness_io.py",
    "rank_wrapper.py",
    "scenarios.py",
    "validate.py",
)
OWNED_SHELL = ("submit.sh", "run_experiment.pbs")
EXPECTED_SCENARIOS = (
    "normal",
    "stagger_4_4",
    "stagger_3_3_2",
    "learner_failure_simultaneous",
    "learner_failure_staggered",
    "syncer_failureous",
    "dual_syncer",
)
RETAINED_SOURCE_FIELDS = {
    "model.name_or_path",
    "model.revision",
    "model.tokenizer_revision",
    "model.dtype",
    "data.dataset_name",
    "data.dataset_config_name",
    "data.revision",
    "data.train_split",
    "data.block_size",
    "sync.quorum_min",
    "sync.quorum_collection_grace_seconds",
    "sync.scan_interval_seconds",
    "sync.stop_after_outer_steps",
    "syncer.compute_dtype",
    "syncer.publish_dtype",
    "membership.stream_pool_size",
    "membership.bootstrap_instances",
    "membership.heartbeat_dead_after_seconds",
    "scaling.desired_contributors",
    "scaling.low_contributor_threshold",
    "scaling.consecutive_low_windows",
    "scaling.cooldown_seconds",
    "scaling.max_total_launch_requests",
    "scaling.launch_request_ttl_seconds",
    "scaling.scheduler_reconcile_interval_seconds",
    "scaling.learner_pbs_script",
    "scaling.learner_walltime",
    "scaling.learner_queue",
    "terminal.drain_ack_timeout_seconds",
    "terminal.registration_visibility_grace_seconds",
    "training.inner_steps",
    "training.micro_batch_size",
    "training.gradient_accumulation_steps",
    "training.seed",
    "training.grad_clip",
    "inner_optimizer.scheduler",
    "inner_optimizer.warmup_steps",
    "inner_optimizer.scheduler_total_steps",
    "inner_optimizer.min_lr_ratio",
    "outer_optimizer.name",
    "outer_optimizer.lr",
    "outer_optimizer.momentum",
    "outer_optimizer.weight_decay",
    "io.tensor_dtype",
    "learner.global_adoption_strategy",
    "learner.post_publish_latest_wait_seconds",
    "leader.lease_duration_seconds",
    "leader.renew_interval_seconds",
    "leader.max_clock_skew_seconds",
    "leader.business_busy_timeout_ms",
    "leader.candidate_acquire_poll_seconds",
    "leader.candidate_wait_seconds",
    "leader.learner_recovery_wait_seconds",
}
MAPPED_SOURCE_FIELDS = {
    "run.name": "run.name",
    "data.cache_dir": "data.cache_dir",
    "scaling.enabled": "scaling.enabled",
    "learner.inner_poll_interval_steps": "learner.inner_cycle_poll_interval_steps",
}
ADAMW_SOURCE_FIELD_MAPPINGS = {
    "inner_optimizer.name": "inner_optimizer.name",
    "inner_optimizer.lr": "inner_optimizer.fallback_adamw.lr",
    "inner_optimizer.betas": "inner_optimizer.fallback_adamw.betas",
    "inner_optimizer.eps": "inner_optimizer.fallback_adamw.eps",
    "inner_optimizer.weight_decay": "inner_optimizer.fallback_adamw.weight_decay",
}
SCENARIO_OVERRIDE_FIELDS = {"sync.quorum_max": "sync.quorum_max"}
DELETED_SOURCE_FIELDS = {
    "sync.staleness_lambda",
    "syncer.quarantine_records_per_contributor",
    "membership.bootstrap_admission_timeout_seconds",
    "membership.syncer_initial_admission_overlap_seconds",
    "membership.registration_scan_interval_seconds",
    "membership.registration_request_ttl_seconds",
    "scaling.productive_window_count",
    "scaling.startup_grace_seconds",
    "scaling.productive_upload_grace_factor",
    "scaling.productive_upload_grace_min_seconds",
    "scaling.productive_upload_grace_max_seconds",
    "scaling.max_pending_launch_requests",
    "scaling.capacity_observation_retention_count",
    "scaling.scheduler_uncertainty_timeout_seconds",
    "scaling.starvation_observation_seconds",
    "terminal.admission_close_policy",
    "terminal.proposal_visibility_grace_seconds",
    "terminal.max_terminal_merges",
    "learner.poll_latest_during_inner_steps",
    "learner.adopt_global_after_upload",
    "learner.post_publish_latest_poll_seconds",
    "syncer.device",
}
COMMON_ADDED_TARGET_FIELDS = {
    "data.preprocessed_artifact_path",
    "learner.debug_enabled",
    "learner.local_continue_poll_interval",
    "learner.final_wait_poll_seconds",
    "model.compile",
    "inner_optimizer.name",
    "inner_optimizer.fallback_adamw.lr",
    "inner_optimizer.fallback_adamw.betas",
    "inner_optimizer.fallback_adamw.eps",
    "inner_optimizer.fallback_adamw.weight_decay",
    "syncer.device",
    "syncer.debug_enabled",
    "wandb.enabled",
    "wandb.mode",
    "wandb.entity",
    "wandb.tags",
    "validation.enabled",
    "validation.interval_global_steps",
    "validation.dataset_name",
    "validation.dataset_config_name",
    "validation.revision",
    "validation.split",
    "validation.preprocessed_artifact_path",
    "validation.val_batch_size",
    "validation.max_val_batches",
}
MUON_TARGET_FIELDS = {
    "inner_optimizer.muon.lr",
    "inner_optimizer.muon.weight_decay",
    "inner_optimizer.muon.momentum",
    "inner_optimizer.muon.nesterov",
    "inner_optimizer.muon.ns_coefficients",
    "inner_optimizer.muon.eps",
    "inner_optimizer.muon.ns_steps",
    "inner_optimizer.muon.adjust_lr_fn",
}


def _arguments() -> argparse.Namespace:
    """Parse optional detached-candidate preflight paths."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight-control-root", type=Path)
    parser.add_argument("--preflight-report-root", type=Path)
    arguments = parser.parse_args()
    if bool(arguments.preflight_control_root) != bool(arguments.preflight_report_root):
        parser.error("both preflight paths are required together")
    return arguments


def _flatten(payload: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    """Flatten one nested YAML mapping into its explicit leaf fields."""

    result: dict[str, Any] = {}
    for key, value in payload.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, dict):
            result.update(_flatten(value, path))
        else:
            result[path] = value
    return result


def _check_python_syntax() -> None:
    """Parse every Experiment 05 Python entrypoint and require responsibilities."""

    for name in OWNED_PYTHON:
        path = SCRIPT_DIR / name
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        if not ast.get_docstring(tree):
            raise RuntimeError(f"Python module docstring is missing: {path}")
        undocumented = [
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and not ast.get_docstring(node)
        ]
        if undocumented:
            raise RuntimeError(f"Python responsibilities lack docstrings in {path}: {undocumented}")


def _check_shell_syntax() -> None:
    """Validate Bash syntax and every literal Miyabi PBS group directive."""

    experiment_paths = [SCRIPT_DIR / name for name in OWNED_SHELL]
    agent_paths = sorted((PROJECT_ROOT / "scripts/miyabi/agent").glob("*.pbs"))
    paths = experiment_paths + agent_paths
    completed = subprocess.run(
        ["bash", "-n", *(str(path) for path in paths)],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"bash syntax validation failed: {completed.stderr.strip()}")
    for path in (item for item in paths if item.suffix == ".pbs"):
        directives = [
            line
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.startswith("#PBS -W group_list=")
        ]
        if directives != ["#PBS -W group_list=xg24i002"]:
            raise RuntimeError(f"PBS group must be one valid literal in {path}")
    allocation = (SCRIPT_DIR / "run_experiment.pbs").read_text(encoding="utf-8").splitlines()
    required_resources = {
        "#PBS -q debug-g",
        "#PBS -l select=9:mpiprocs=1",
        "#PBS -l walltime=00:25:00",
    }
    if not required_resources <= set(allocation):
        raise RuntimeError("Experiment 05 PBS queue, topology, or walltime changed")


def _check_scenarios() -> None:
    """Validate the seven schedules, fixed topology, and strict thresholds."""

    if tuple(SCENARIOS) != EXPECTED_SCENARIOS:
        raise RuntimeError("scenario names or formal order changed")
    if (WORLD_SIZE, LEARNER_COUNT, SYNCER_RANK) != (9, 8, 8):
        raise RuntimeError("Experiment 05 topology must remain eight Learners plus rank eight")
    if (LOSS_THRESHOLD, TRAINING_TIME_THRESHOLD_SECONDS) != (3.15, 1200.0):
        raise RuntimeError("Experiment 05 product thresholds changed")
    if SCHEDULE_LATE_TOLERANCE_SECONDS != 5.0:
        raise RuntimeError("schedule late tolerance changed")
    if not 0.0 < PRE_QUORUM_MARGIN_SECONDS < BATCH_DELAY_SECONDS:
        raise RuntimeError("pre-quorum margin must be positive and below the batch delay")
    schedules = {name: scenario.learner_delays for name, scenario in SCENARIOS.items()}
    if schedules["normal"] != (0.0,) * 8:
        raise RuntimeError("normal schedule changed")
    if schedules["stagger_4_4"] != (0.0,) * 4 + (BATCH_DELAY_SECONDS,) * 4:
        raise RuntimeError("stagger_4_4 schedule changed")
    if schedules["stagger_3_3_2"] != (
        (0.0,) * 3 + (BATCH_DELAY_SECONDS,) * 3 + (2 * BATCH_DELAY_SECONDS,) * 2
    ):
        raise RuntimeError("stagger_3_3_2 schedule changed")
    if SCENARIOS["learner_failure_simultaneous"].learner_fault_rank != 0:
        raise RuntimeError("simultaneous Learner fault rank changed")
    if SCENARIOS["learner_failure_staggered"].learner_fault_rank != 0:
        raise RuntimeError("staggered Learner fault rank changed")
    if SCENARIOS["syncer_failureous"].syncer_fault != "restart":
        raise RuntimeError("syncer_failureous lifecycle changed")
    if SCENARIOS["dual_syncer"].syncer_fault != "dual":
        raise RuntimeError("dual_syncer lifecycle changed")
    if any(
        expected_actor_attempt_count(name)
        != (
            10
            if name.startswith("learner_failure_") or name in {"syncer_failureous", "dual_syncer"}
            else 9
        )
        for name in EXPECTED_SCENARIOS
    ):
        raise RuntimeError("actor attempt counts do not match the scenario lifecycle")


def _check_evidence_helpers() -> None:
    """Exercise schedule counterexamples and runtime-owned acceptance facts in memory."""

    origin = 100.0
    skew = 1.0
    pre_quorum_at = origin + BATCH_DELAY_SECONDS - PRE_QUORUM_MARGIN_SECONDS

    def starts(values: tuple[float, ...]) -> list[dict[str, Any]]:
        """Build eight bootstrap receipts at offsets from the shared origin."""

        return [
            {
                "rank": rank,
                "label": "learner_bootstrap",
                "started_at": origin + offset,
            }
            for rank, offset in enumerate(values)
        ]

    valid_receipts = (
        ("normal", (0.0,) * 8, None),
        ("stagger_4_4", (0.0,) * 4 + (30.0,) * 4, None),
        (
            "stagger_3_3_2",
            (0.0,) * 3 + (30.0,) * 3 + (60.0,) * 2,
            {"observed_at": pre_quorum_at, "global_version": 0},
        ),
    )
    for scenario_name, offsets, pre_quorum in valid_receipts:
        if not all(
            schedule_conditions(
                scenario_name,
                starts(offsets),
                origin=origin,
                max_clock_skew_seconds=skew,
                pre_quorum=pre_quorum,
            ).values()
        ):
            raise RuntimeError(f"valid schedule receipt failed: {scenario_name}")

    delayed_first = schedule_conditions(
        "stagger_3_3_2",
        starts((60.0,) * 3 + (30.0,) * 3 + (60.0,) * 2),
        origin=origin,
        max_clock_skew_seconds=skew,
        pre_quorum={"observed_at": pre_quorum_at, "global_version": 0},
    )
    if delayed_first["learner_start_schedule_observed"]:
        raise RuntimeError("late first batch passed schedule bounds")
    reversed_batches = schedule_conditions(
        "stagger_4_4",
        starts((30.0,) * 4 + (0.0,) * 4),
        origin=origin,
        max_clock_skew_seconds=skew,
    )
    if reversed_batches["staggered_batches_ordered"]:
        raise RuntimeError("reversed batches passed ordering")
    insufficient_gap = schedule_conditions(
        "stagger_4_4",
        starts((10.0,) * 4 + (20.0,) * 4),
        origin=origin,
        max_clock_skew_seconds=skew,
    )
    if insufficient_gap["staggered_batch_gaps_observed"]:
        raise RuntimeError("insufficient batch gap passed")
    first_three_missing = schedule_conditions(
        "stagger_3_3_2",
        starts((0.0, 0.0, 30.0) + (30.0,) * 3 + (60.0,) * 2),
        origin=origin,
        max_clock_skew_seconds=skew,
        pre_quorum={"observed_at": pre_quorum_at, "global_version": 0},
    )
    if first_three_missing["first_three_learners_do_not_form_quorum"]:
        raise RuntimeError("pre-quorum receipt passed before the first three started")
    later_started = schedule_conditions(
        "stagger_3_3_2",
        starts((0.0,) * 3 + (28.0,) + (30.0,) * 2 + (60.0,) * 2),
        origin=origin,
        max_clock_skew_seconds=skew,
        pre_quorum={"observed_at": pre_quorum_at, "global_version": 0},
    )
    if later_started["first_three_learners_do_not_form_quorum"]:
        raise RuntimeError("pre-quorum receipt passed after a later batch started")

    with tempfile.TemporaryDirectory() as directory:
        harness = Path(directory)
        allocation = {
            "run_id": "manifest-run",
            "pbs_job_id": "1234",
            "parent_hostname": "mg0000",
            "parent_pid": 100,
            "hosts": [f"mg{rank:04d}" for rank in range(WORLD_SIZE)],
        }
        requests = [
            {
                "stream_id": rank,
                "request_id": f"00000000-0000-4000-8000-{rank + 1:012d}",
            }
            for rank in range(LEARNER_COUNT)
        ]
        publish_immutable_json(harness / "allocation.json", allocation)
        publish_immutable_json(
            harness / "bootstrap_requests.json",
            {
                "kind": "bootstrap_request_manifest",
                "run_id": allocation["run_id"],
                "pbs_job_id": allocation["pbs_job_id"],
                "publisher": "allocation_runner",
                "publisher_hostname": allocation["parent_hostname"],
                "publisher_pid": allocation["parent_pid"],
                "requests": requests,
                "observed_at": 1.0,
            },
        )
        (harness / "barrier" / "arrivals").mkdir(parents=True)
        for rank in range(WORLD_SIZE):
            publish_immutable_json(
                harness / "barrier" / "arrivals" / f"rank_{rank:03d}.json",
                {"arrived_at": 2.0},
            )
        manifest_starts = [
            {
                "rank": rank,
                "label": "learner_bootstrap",
                "command": [
                    "learner",
                    "--launch-request-id",
                    requests[rank]["request_id"],
                    "--stream-id",
                    str(rank),
                    "--pbs-job-id",
                    allocation["pbs_job_id"],
                ],
            }
            for rank in range(LEARNER_COUNT)
        ]
        if not _bootstrap_manifest_matches_launches(harness, allocation, manifest_starts):
            raise RuntimeError("valid allocation-owned bootstrap manifest failed its oracle")
        context = RankContext(
            project_root=PROJECT_ROOT,
            python_bin=Path(sys.executable),
            run_root=harness / "run",
            log_root=harness / "logs",
            harness_root=harness,
            run_id=allocation["run_id"],
            scenario_name="normal",
            pbs_job_id=allocation["pbs_job_id"],
            rank=0,
            hostname=allocation["hosts"][0],
            placement_id="1234:rank:0",
            deadline=math.inf,
        )
        if _bootstrap_request_from_manifest(context) != requests[0]["request_id"]:
            raise RuntimeError("rank wrapper did not consume its allocated request")
        manifest_starts[0]["command"][2] = requests[1]["request_id"]
        if _bootstrap_manifest_matches_launches(harness, allocation, manifest_starts):
            raise RuntimeError("mismatched bootstrap launch passed its manifest oracle")

    facts = resolved_runtime_facts(
        SimpleNamespace(
            sync=SimpleNamespace(
                stop_after_outer_steps=7,
                quorum_min=2,
                quorum_max=3,
            ),
            leader=SimpleNamespace(max_clock_skew_seconds=0.5),
            model=SimpleNamespace(name_or_path="org/model"),
            data=SimpleNamespace(dataset_name="org/data", dataset_config_name="subset"),
            run=SimpleNamespace(name="run", run_id="run-id"),
            learner=SimpleNamespace(debug_enabled=True),
            syncer=SimpleNamespace(debug_enabled=True),
            inner_optimizer=SimpleNamespace(name="muon"),
            wandb=SimpleNamespace(enabled=True, mode="offline"),
            validation=SimpleNamespace(enabled=True, interval_global_steps=2),
        ),
        created_at=0.0,
    )
    if facts != {
        "target_global_version": 7,
        "quorum_min": 2,
        "quorum_max": 3,
        "max_clock_skew_seconds": 0.5,
        "learner_debug_enabled": True,
        "syncer_debug_enabled": True,
        "wandb_enabled": True,
        "wandb_active": True,
        "wandb_mode": "offline",
        "wandb_project": "fsd-org-model-org-data-subset-197001",
        "wandb_run_name": "run-muon-run-id-7001010000",
        "wandb_run_id": "run-id",
        "run_id": "run-id",
        "validation_enabled": True,
        "validation_interval_global_steps": 2,
        "optimizer": "muon",
    }:
        raise RuntimeError("evidence runtime facts used fixed acceptance literals")
    commits = [
        {
            "base_global_version": version - 1,
            "global/step": version,
            "selected_learner_ids": ["a", "b"],
        }
        for version in range(1, int(facts["target_global_version"]) + 1)
    ]
    if not all(
        _commit_conditions(
            commits,
            target=int(facts["target_global_version"]),
            quorum_min=int(facts["quorum_min"]),
            quorum_max=int(facts["quorum_max"]),
        ).values()
    ):
        raise RuntimeError("commit audit ignored changed runtime target or quorum")


def _check_debug_oracles() -> None:
    """Exercise diagnostic parsing, row completeness, and independent selected means."""

    def learner_row(actor_id: str, loss: float, peak: int, duration: float) -> dict[str, Any]:
        """Build one complete synthetic Learner publication row."""

        return {
            "timestamp": 14.0,
            "actor_kind": "learner",
            "actor_id": actor_id,
            "attempt_id": f"attempt-{actor_id}",
            "event_type": "learner_cycle",
            "base_global_version": 0,
            "update_relative_path": (
                f"updates/g0/{actor_id}--00000000-0000-4000-8000-000000000000.safetensors"
            ),
            "steps_since_base_at_snapshot": 2,
            "tokens_since_base_at_snapshot": 16,
            "resume_cursor": 2,
            "completed_local_optimizer_steps": 2,
            "train/snapshot_last_step_loss": loss,
            "learner/cycle_elapsed_seconds": duration,
            "learner/cycle_peak_gpu_memory_allocated_bytes": peak,
        }

    learners = [learner_row("learner-a", 1.0, 10, 2.0), learner_row("learner-b", 3.0, 20, 4.0)]
    if not all(_learner_cycle_is_complete(row) for row in learners):
        raise RuntimeError("complete Learner debug rows failed the independent oracle")
    runtime_facts = {
        "target_global_version": 1,
        "learner_debug_enabled": True,
        "validation_enabled": True,
        "validation_interval_global_steps": 1,
    }
    cycle = {
        "timestamp": 20.0,
        "actor_kind": "syncer",
        "actor_id": "syncer-a",
        "attempt_id": "attempt-syncer-a",
        "event_type": "syncer_cycle",
        "base_global_version": 0,
        "global/step": 1,
        "selected_learner_ids": ["learner-a", "learner-b"],
        "weight_relative_path": "globals/e1/syncer-a/g1/model.safetensors",
        "outer_relative_path": "globals/e1/syncer-a/g1/model.safetensors.outer",
        "merge/learner_count": 2,
        "merge/token_count": 32,
        "merge/local_optimizer_steps": 4,
        "merge/duration_seconds": 1.0,
        "train/mean_snapshot_last_step_loss": 2.0,
        "learner_debug/status": "complete",
        "learner_debug/expected_count": 2,
        "learner_debug/source_count": 2,
        "learner_debug/source_ids": ["learner-a", "learner-b"],
        "learner_debug/missing_ids": [],
        "syncer/cycle_elapsed_seconds": 5.0,
        "syncer/cycle_peak_gpu_memory_allocated_bytes": 30,
        "validation/result_relative_path": "diagnostics/validation/g1.json",
        "validation/status": "succeeded",
        "validation/dataset_size": 4,
        "validation/selected_examples": 4,
        "validation/batch_count": 2,
        "validation/target_token_count": 28,
        "validation/duration_seconds": 0.5,
        "validation/loss": 1.5,
        "validation/ppl": math.exp(1.5),
    }
    if not _syncer_cycle_is_complete(cycle, runtime_facts=runtime_facts):
        raise RuntimeError("complete Syncer debug row failed the independent oracle")
    if not _selected_aggregates_match(
        cycle,
        ["learner-a", "learner-b"],
        learners,
    ):
        raise RuntimeError("selected-Learner fsum oracle rejected exact means")
    wrong_selection = dict(
        cycle,
        **{"selected_learner_ids": ["learner-a", "learner-c"]},
    )
    if _selected_aggregates_match(
        wrong_selection,
        ["learner-a", "learner-b"],
        learners,
    ):
        raise RuntimeError("selected-Learner oracle accepted an unselected identity")
    if _all_json_numbers_finite({"loss": math.nan}):
        raise RuntimeError("diagnostic oracle accepted a non-finite nested number")

    with tempfile.TemporaryDirectory() as directory:
        run_root = Path(directory)
        learner_root = run_root / "diagnostics" / "learner"
        syncer_root = run_root / "diagnostics" / "syncer"
        learner_root.mkdir(parents=True)
        syncer_root.mkdir(parents=True)

        def write_actor(path: Path, row: dict[str, Any]) -> None:
            """Write one JSONL and its exact immutable writer-claim fixture."""

            path.write_text(json.dumps(row) + "\n", encoding="utf-8")
            path.with_suffix(path.suffix + ".writer-claim").write_text(
                json.dumps(
                    {
                        "actor_kind": row["actor_kind"],
                        "actor_id": row["actor_id"],
                        "attempt_id": row["attempt_id"],
                    }
                )
                + "\n",
                encoding="utf-8",
            )

        for row in learners:
            write_actor(learner_root / f"{row['actor_id']}.jsonl", row)
        write_actor(syncer_root / "syncer-a.jsonl", cycle)
        parsed, inventory = _read_debug_rows(run_root)
        if inventory["parse_errors"] or len(parsed["learner"]) != 2 or len(parsed["syncer"]) != 1:
            raise RuntimeError("valid per-actor debug JSONL did not parse completely")
        truncated = dict(cycle, actor_id="truncated", attempt_id="attempt-truncated")
        write_actor(syncer_root / "truncated.jsonl", truncated)
        (syncer_root / "truncated.jsonl").write_text("{}", encoding="utf-8")
        _, malformed_inventory = _read_debug_rows(run_root)
        if not malformed_inventory["parse_errors"]:
            raise RuntimeError("truncated debug JSONL passed the production evidence reader")


def _check_config_migration() -> None:
    """Validate the shared workload and each full optimizer profile."""

    source_payload = yaml.safe_load(
        (SCRIPT_DIR.parent / "experiment04/experiment.yaml").read_text(encoding="utf-8")
    )
    target_payloads = {
        optimizer: yaml.safe_load(
            (SCRIPT_DIR / f"experiment_{optimizer}.yaml").read_text(encoding="utf-8")
        )
        for optimizer in ("adamw", "muon")
    }
    if not isinstance(source_payload, dict) or any(
        not isinstance(payload, dict) for payload in target_payloads.values()
    ):
        raise RuntimeError("Experiment configuration must be a YAML mapping")
    source = _flatten(source_payload)
    classified = (
        RETAINED_SOURCE_FIELDS
        | set(MAPPED_SOURCE_FIELDS)
        | set(ADAMW_SOURCE_FIELD_MAPPINGS)
        | set(SCENARIO_OVERRIDE_FIELDS)
        | DELETED_SOURCE_FIELDS
    )
    if set(source) != classified:
        raise RuntimeError(
            f"Experiment 04 source classification mismatch: missing={sorted(set(source) - classified)}, "
            f"extra={sorted(classified - set(source))}"
        )
    common_target_fields = (
        RETAINED_SOURCE_FIELDS
        | set(MAPPED_SOURCE_FIELDS.values())
        | set(SCENARIO_OVERRIDE_FIELDS.values())
        | COMMON_ADDED_TARGET_FIELDS
    )
    expected_cache = (
        "/work/xg24i002/x10041/fsb_decoupled_diloco/.cache/fs_diloco/data/new-design/experiment05"
    )
    expected_inner_optimizers = {
        "adamw": {
            "inner_optimizer.name": "adamw",
            "inner_optimizer.fallback_adamw.lr": 5.0e-5,
            "inner_optimizer.fallback_adamw.betas": [0.9, 0.95],
            "inner_optimizer.fallback_adamw.eps": 1.0e-8,
            "inner_optimizer.fallback_adamw.weight_decay": 0.1,
        },
        "muon": {
            "inner_optimizer.name": "muon",
            "inner_optimizer.muon.lr": 0.02,
            "inner_optimizer.muon.weight_decay": 0.1,
            "inner_optimizer.muon.momentum": 0.95,
            "inner_optimizer.muon.nesterov": True,
            "inner_optimizer.muon.ns_coefficients": [3.4445, -4.775, 2.0315],
            "inner_optimizer.muon.eps": 1.0e-7,
            "inner_optimizer.muon.ns_steps": 5,
            "inner_optimizer.muon.adjust_lr_fn": "original",
            "inner_optimizer.fallback_adamw.lr": 3.0e-4,
            "inner_optimizer.fallback_adamw.betas": [0.9, 0.95],
            "inner_optimizer.fallback_adamw.eps": 1.0e-8,
            "inner_optimizer.fallback_adamw.weight_decay": 0.01,
        },
    }
    from fs_diloco.core.config import load_config

    for optimizer, payload in target_payloads.items():
        target = _flatten(payload)
        expected_target_fields = common_target_fields | (
            MUON_TARGET_FIELDS if optimizer == "muon" else set()
        )
        if set(target) != expected_target_fields:
            raise RuntimeError(
                f"Experiment 05 {optimizer} target contains an unclassified explicit field"
            )
        for path in RETAINED_SOURCE_FIELDS:
            if target[path] != source[path]:
                raise RuntimeError(f"retained {optimizer} Experiment 04 field changed: {path}")
        if (
            target["learner.inner_cycle_poll_interval_steps"]
            != source["learner.inner_poll_interval_steps"]
        ):
            raise RuntimeError(f"{optimizer} Learner inner-cycle poll mapping changed")
        if optimizer == "adamw" and any(
            target[target_path] != source[source_path]
            for source_path, target_path in ADAMW_SOURCE_FIELD_MAPPINGS.items()
        ):
            raise RuntimeError("AdamW source parameter mapping changed")
        if target["run.name"] != f"experiment05_full_protocol_{optimizer}":
            raise RuntimeError(f"Experiment 05 {optimizer} run identity changed")
        if target["scaling.enabled"] is not False:
            raise RuntimeError(f"Experiment 05 {optimizer} must disable scheduler-driven scaling")
        if target["model.compile"] is not True:
            raise RuntimeError(
                f"Experiment 05 {optimizer} must use the profiled compiled model path"
            )
        expected_observability = {
            "learner.debug_enabled": True,
            "syncer.device": "cuda",
            "syncer.debug_enabled": True,
            "wandb.enabled": optimizer != "adamw",
            "wandb.mode": "offline" if optimizer == "adamw" else "online",
            "wandb.entity": None,
            "wandb.tags": ["training-validation", "experiment05", optimizer],
            "validation.enabled": True,
            "validation.interval_global_steps": 5,
            "validation.dataset_name": "Salesforce/wikitext",
            "validation.dataset_config_name": "wikitext-2-raw-v1",
            "validation.revision": "b08601e04326c79dfdd32d625aee71d232d685c3",
            "validation.split": "validation",
            "validation.preprocessed_artifact_path": None,
            "validation.val_batch_size": 2,
            "validation.max_val_batches": 100,
        }
        if any(target[path] != value for path, value in expected_observability.items()):
            raise RuntimeError(f"Experiment 05 {optimizer} observability configuration changed")
        if any(
            target[path] != value for path, value in expected_inner_optimizers[optimizer].items()
        ):
            raise RuntimeError(f"Experiment 05 {optimizer} optimizer configuration changed")
        if target["data.cache_dir"] != expected_cache:
            raise RuntimeError(f"Experiment 05 {optimizer} cache root changed")
        if target["data.preprocessed_artifact_path"] != f"{expected_cache}/input_ids.safetensors":
            raise RuntimeError(
                f"Experiment 05 {optimizer} data artifact path must be explicit and shared"
            )
        config = load_config(SCRIPT_DIR / f"experiment_{optimizer}.yaml")
        if config.inner_optimizer.name != optimizer:
            raise RuntimeError(f"Experiment 05 {optimizer} profile selected another optimizer")


def _check_product_formula() -> None:
    """Exercise every gate at finite and non-finite threshold boundaries."""

    passing = {
        "final_syncer_exit_zero": True,
        "run_finalized": True,
        "global_version": 25,
        "expected_global_version": 25,
        "target_mean_snapshot_last_step_loss": math.nextafter(LOSS_THRESHOLD, -math.inf),
        "training_time_seconds": math.nextafter(
            TRAINING_TIME_THRESHOLD_SECONDS,
            -math.inf,
        ),
    }
    gates = evaluate_product_gates(**passing)
    if tuple(gates) != PRODUCT_GATE_KEYS or not all(gates.values()):
        raise RuntimeError("strict product gate formula changed")
    boundaries = (
        (
            "target_mean_snapshot_last_step_loss",
            LOSS_THRESHOLD,
            "finite_target_mean_snapshot_last_step_loss_below_3_15",
        ),
        (
            "training_time_seconds",
            TRAINING_TIME_THRESHOLD_SECONDS,
            "finite_training_time_below_1200",
        ),
    )
    for field, threshold, gate in boundaries:
        for value in (
            threshold,
            math.nextafter(threshold, math.inf),
            math.nan,
            math.inf,
            -math.inf,
        ):
            values = dict(passing)
            values[field] = value
            if evaluate_product_gates(**values)[gate]:
                raise RuntimeError(f"{gate} accepted excluded boundary {value!r}")
    short = evaluate_short_product_gates(**passing)
    if tuple(short) != SHORT_PRODUCT_GATE_KEYS or not all(short.values()):
        raise RuntimeError("short product gate formula changed")
    for field, gate in (
        (
            "target_mean_snapshot_last_step_loss",
            "finite_target_mean_snapshot_last_step_loss",
        ),
        ("training_time_seconds", "finite_training_time"),
    ):
        for value in (math.nan, math.inf, -math.inf, -math.ulp(0.0)):
            values = dict(passing)
            values[field] = value
            if evaluate_short_product_gates(**values)[gate]:
                raise RuntimeError(f"{gate} accepted excluded short value {value!r}")

    score = evaluate_optimization_score(
        baseline_validation_loss=2.0,
        baseline_training_time_seconds=10.0,
        attempt_validation_loss=math.nextafter(2.0, -math.inf),
        attempt_training_time_seconds=math.nextafter(10.0, -math.inf),
    )
    if not score < 1.0:
        raise RuntimeError("optimization score rejected strict two-metric improvement")
    for field in ("attempt_validation_loss", "attempt_training_time_seconds"):
        values = {
            "baseline_validation_loss": 2.0,
            "baseline_training_time_seconds": 10.0,
            "attempt_validation_loss": math.nextafter(2.0, -math.inf),
            "attempt_training_time_seconds": math.nextafter(10.0, -math.inf),
        }
        values[field] = 2.0 if field == "attempt_validation_loss" else 10.0
        if evaluate_optimization_score(**values) < 1.0:
            raise RuntimeError("optimization score accepted a non-improving component")
    for value in (math.nan, math.inf, -math.inf, -math.ulp(0.0)):
        try:
            evaluate_optimization_score(
                baseline_validation_loss=2.0,
                baseline_training_time_seconds=10.0,
                attempt_validation_loss=value,
                attempt_training_time_seconds=9.0,
            )
        except ValueError:
            pass
        else:
            raise RuntimeError("optimization score accepted an invalid metric")


def _check_short_gate_config() -> None:
    """Validate the exact cross-system 100-by-5 Muon and observability contract."""

    from fs_diloco.core.config import resolve_config
    from torch_ddp_baselines.config import load_config as load_baseline_config

    fs_config = resolve_config(
        SCRIPT_DIR / "experiment_muon_short.yaml",
        run_id="short-gate-preflight",
        project_root=PROJECT_ROOT,
    ).config
    baseline = load_baseline_config(
        PROJECT_ROOT / "torch_ddp_baselines/configs/gpt2_wikitext2_8n_500steps_muon.yaml"
    )
    matching = (
        fs_config.model.name_or_path == baseline.model.name_or_path
        and fs_config.model.revision == baseline.model.revision
        and fs_config.model.tokenizer_revision == baseline.model.tokenizer_revision
        and fs_config.data.dataset_name == baseline.data.dataset_name
        and fs_config.data.dataset_config_name == baseline.data.dataset_config_name
        and fs_config.data.revision == baseline.data.revision
        and fs_config.data.block_size == baseline.data.block_size
        and fs_config.training.micro_batch_size == baseline.training.micro_batch_size
        and fs_config.training.gradient_accumulation_steps
        == baseline.training.gradient_accumulation_steps
        and fs_config.training.seed == baseline.training.seed
    )
    if not matching:
        raise RuntimeError("short FS and baseline workloads do not share immutable inputs")
    if not (
        fs_config.training.inner_steps == 100
        and fs_config.sync.stop_after_outer_steps == 5
        and fs_config.inner_optimizer.name == baseline.optimizer.name == "muon"
        and fs_config.inner_optimizer.scheduler_total_steps
        == baseline.optimizer.scheduler_total_steps
        == 500
        and baseline.training.max_steps == 500
        and baseline.distributed.periodic_average_interval == 100
    ):
        raise RuntimeError("short Muon workload is not the exact nominal 100-by-5 gate")
    if not (
        fs_config.learner.debug_enabled
        and fs_config.syncer.debug_enabled
        and fs_config.wandb.enabled
        and fs_config.wandb.mode == "offline"
        and fs_config.validation.enabled
        and fs_config.validation.interval_global_steps == 2
        and fs_config.validation.val_batch_size == 2
        and fs_config.validation.max_val_batches == 50
        and fs_config.validation.preprocessed_artifact_path
        != fs_config.data.preprocessed_artifact_path
    ):
        raise RuntimeError("short W&B or validation gate configuration changed")


def _check_immutable_publication() -> None:
    """Exercise create-only JSON and resolved-config publication without digests."""

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "record.json"
        published = publish_immutable_json(
            path,
            {"kind": "self_check", "nested_integer_keys": {10: "ten", 2: "two"}},
        )
        if published["nested_integer_keys"] != {"10": "ten", "2": "two"}:
            raise RuntimeError("immutable JSON publication did not normalize encoded keys")
        if read_immutable_json(path) != published or path.stat().st_mode & 0o222:
            raise RuntimeError("immutable JSON self-check failed")
        try:
            publish_immutable_json(path, {"kind": "self_check", "value": 2})
        except FileExistsError:
            pass
        else:
            raise RuntimeError("immutable JSON publication replaced an existing identity")

        normal = Path(directory) / "normal.yaml"
        adamw = Path(directory) / "adamw.yaml"
        fixed = Path(directory) / "fixed.yaml"
        short = Path(directory) / "short.yaml"
        _materialize_scenario_config(SCRIPT_DIR / "experiment_muon.yaml", normal, "normal")
        _materialize_scenario_config(SCRIPT_DIR / "experiment_adamw.yaml", adamw, "normal")
        _materialize_scenario_config(
            SCRIPT_DIR / "experiment_muon.yaml",
            fixed,
            "learner_failure_simultaneous",
        )
        _materialize_scenario_config(
            SCRIPT_DIR / "experiment_muon_short.yaml",
            short,
            "normal",
        )
        from fs_diloco.core.config import load_config

        normal_config = load_config(normal)
        adamw_config = load_config(adamw)
        fixed_config = load_config(fixed)
        short_config = load_config(short)
        if normal_config.sync.quorum_max != 8:
            raise RuntimeError("normal scenario changed the configured quorum maximum")
        if adamw_config.inner_optimizer.name != "adamw":
            raise RuntimeError("AdamW scenario materialization changed its optimizer")
        if fixed_config.sync.quorum_max != 4:
            raise RuntimeError("fault scenario did not resolve fixed quorum")
        if short_config.sync.stop_after_outer_steps != 5:
            raise RuntimeError("short scenario materialization changed its horizon")
        if any(path.stat().st_mode & 0o222 for path in (normal, adamw, fixed, short)):
            raise RuntimeError("resolved scenario config is not immutable")


def _check_runtime_entry_paths() -> None:
    """Import formal runtime dependencies and build the actual MPI command."""

    import datasets
    import fs_diloco.learner as learner_entry
    import fs_diloco.syncer as syncer_entry
    import orjson
    import rank_wrapper
    import safetensors
    import structlog
    import torch
    import transformers
    from fs_diloco.observability.learner_monitor import LearnerMonitor
    from fs_diloco.observability.monitor import ActorMonitor
    from fs_diloco.observability.syncer_monitor import SyncerMonitor
    from fs_diloco.runtime.validation import ValidationRunner

    if not all(
        (
            datasets,
            orjson,
            safetensors,
            structlog,
            torch,
            transformers,
            rank_wrapper,
            learner_entry.main,
            syncer_entry.main,
            ActorMonitor,
            LearnerMonitor,
            SyncerMonitor,
            ValidationRunner,
        )
    ):
        raise RuntimeError("formal runtime dependency import failed")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        nodefile = root / "nodes"
        nodefile.write_text(
            "\n".join(f"mg{index}" for index in range(WORLD_SIZE)),
            encoding="utf-8",
        )
        arguments = argparse.Namespace(
            project_root=PROJECT_ROOT,
            python_bin=Path(sys.executable),
            run_id="preflight",
            run_root=root / "run",
            log_root=root / "logs",
            scenario="normal",
            timeout_seconds=1.0,
        )
        previous = os.environ.get("PBS_JOBID")
        os.environ["PBS_JOBID"] = "preflight.invalid"
        try:
            command = _mpi_command(arguments, nodefile=nodefile, harness_root=root / "harness")
        finally:
            if previous is None:
                del os.environ["PBS_JOBID"]
            else:
                os.environ["PBS_JOBID"] = previous
    expected_wrapper = str(
        PROJECT_ROOT / "do_experiments/full_protocol/experiment05/rank_wrapper.py"
    )
    if (
        command[0] != "mpirun"
        or expected_wrapper not in command
        or "-np" not in command
        or "CC=/bin/gcc" not in command
    ):
        raise RuntimeError("formal MPI command construction changed")


def _check_submission_preflight(control_root: Path, report_root: Path) -> None:
    """Verify every Experiment 05 submit profile in prepare-only mode."""

    candidate = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    profiles = (
        ("adamw", "experiment_adamw.yaml", "adamw"),
        ("muon", "experiment_muon.yaml", "muon"),
        ("muon-short", "experiment_muon_short.yaml", "muon"),
    )
    for profile, config_name, optimizer in profiles:
        environment = os.environ.copy()
        environment["PREPARE_ONLY"] = "1"
        completed = subprocess.run(
            [
                str(SCRIPT_DIR / "submit.sh"),
                "normal",
                profile,
                str(control_root),
                str(report_root),
            ],
            cwd=PROJECT_ROOT,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            raise RuntimeError(f"prepare-only submission failed: {completed.stderr.strip()}")
        values = dict(line.split("=", 1) for line in completed.stdout.splitlines() if "=" in line)
        if (
            values.get("mode") != "prepare-only"
            or values.get("allocation_job_id") != "NOT_SUBMITTED"
        ):
            raise RuntimeError("prepare-only submission attempted a formal allocation")
        evidence = Path(values["evidence_output"])
        if evidence.parent != report_root.resolve() / "preflight":
            raise RuntimeError("prepare-only evidence escaped the active report root")
        if any(Path(values[name]).exists() for name in ("run_root", "log_root", "evidence_output")):
            raise RuntimeError("prepare-only submission created formal outputs")
        if (
            values.get("candidate_commit") != candidate
            or values.get("scenario") != "normal"
            or values.get("config_profile") != profile
            or values.get("optimizer") != optimizer
            or values.get("queue") != "debug-g"
            or values.get("walltime") != "00:25:00"
            or Path(values.get("config", "")) != (SCRIPT_DIR / config_name)
        ):
            raise RuntimeError(
                "prepare-only candidate, scenario, profile, or config identity changed"
            )


def _check_allocation_initialization_preflight(report_root: Path) -> None:
    """Execute allocation-owned run and bootstrap initialization without launching MPI."""

    from fs_diloco.storage.atomic_io import ensure_durable_directory_chain
    from fs_diloco.storage.authority import AnalysisAuthority
    from fs_diloco.storage.paths import RunPaths

    candidate = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    result_path = (
        report_root.resolve()
        / "preflight"
        / "runtime-initialization"
        / f"{candidate[:12]}.json"
    )
    if result_path.exists():
        raise RuntimeError("candidate allocation-initialization preflight already exists")
    run_id = f"preflight-allocation-{candidate[:12]}"
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        harness_root = root / "harness"
        harness_root.mkdir()
        _prepare_harness_directories(harness_root)
        required_harness_parents = (
            harness_root / "barrier" / "arrivals",
            harness_root / "barrier" / "observations",
            harness_root / "ranks",
            harness_root / "timeline",
            *(
                harness_root / "actors" / f"rank_{rank:03d}" / label
                for rank in range(LEARNER_COUNT)
                for label in ("learner_bootstrap", "learner_replacement")
            ),
            *(
                harness_root / "actors" / f"rank_{SYNCER_RANK:03d}" / label
                for label in ("syncer_primary", "syncer_successor", "syncer_candidate")
            ),
        )
        if any(not path.is_dir() or path.is_symlink() for path in required_harness_parents):
            raise RuntimeError("allocation preflight omitted a harness publication parent")
        run_root = root / "run"
        resolved_config = _initialize_run(
            SCRIPT_DIR / "experiment_adamw.yaml",
            project_root=PROJECT_ROOT,
            run_id=run_id,
            run_root=run_root,
            harness_root=harness_root,
            pbs_job_id="9000000.opbs",
        )
        if resolved_config != run_root / "config.yaml" or not resolved_config.is_file():
            raise RuntimeError("allocation initialization did not publish its resolved config")
        manifest = read_immutable_json(harness_root / "bootstrap_requests.json")
        requests = manifest.get("requests")
        if not isinstance(requests, list) or len(requests) != LEARNER_COUNT:
            raise RuntimeError("allocation initialization did not publish eight bootstrap requests")
        if any(
            not isinstance(item, dict)
            or not isinstance(item.get("stream_id"), int)
            or not isinstance(item.get("request_id"), str)
            for item in requests
        ):
            raise RuntimeError("allocation initialization published malformed bootstrap requests")
        expected_requests = {
            int(item["stream_id"]): str(item["request_id"])
            for item in requests
            if isinstance(item, dict)
        }
        paths = RunPaths(run_root)
        with AnalysisAuthority(paths.sqlite_db) as analysis:
            snapshot = analysis.snapshot()
        if len(expected_requests) != LEARNER_COUNT or len(snapshot.slots) != LEARNER_COUNT or any(
            slot.pending_launch_source != "bootstrap"
            or slot.pending_launch_state != "submitted"
            or slot.pending_pbs_job_id != "9000000"
            or slot.pending_launch_request_id != expected_requests.get(slot.stream_id)
            for slot in snapshot.slots
        ):
            raise RuntimeError(
                "allocation initialization published inconsistent bootstrap authority"
            )
    ensure_durable_directory_chain(
        result_path.parent,
        durable_ancestor=report_root.resolve(),
    )
    publish_immutable_json(
        result_path,
        {
            "kind": "experiment05_allocation_initialization_preflight",
            "status": "PASS",
            "candidate_commit": candidate,
            "run_id": run_id,
            "bootstrap_request_count": LEARNER_COUNT,
            "pending_launch_source": "bootstrap",
            "pending_launch_state": "submitted",
            "normalized_pbs_job_id": "9000000",
        },
    )


def _check_baseline_submission_preflight(control_root: Path, report_root: Path) -> None:
    """Exercise the actual two-mode baseline submitter for every formal config class."""

    submit = PROJECT_ROOT / "torch_ddp_baselines/scripts/miyabi/submit_5000steps.sh"
    configs = (
        ("gpt2_wikitext2_8n_500steps_adamw.yaml", "adamw", "500", "100", "5"),
        ("gpt2_wikitext2_8n_500steps_muon.yaml", "muon", "500", "100", "5"),
        ("gpt2_wikitext2_8n_5000steps.yaml", "muon", "5000", "200", "25"),
    )
    candidate = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    for name, optimizer, steps, local_steps, global_steps in configs:
        config = PROJECT_ROOT / "torch_ddp_baselines/configs" / name
        environment = os.environ.copy()
        environment["PREPARE_ONLY"] = "1"
        completed = subprocess.run(
            [str(submit), str(control_root), str(report_root), str(config)],
            cwd=PROJECT_ROOT,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            raise RuntimeError(f"baseline prepare-only submission failed: {completed.stderr}")
        values = dict(line.split("=", 1) for line in completed.stdout.splitlines() if "=" in line)
        expected = {
            "mode": "prepare-only",
            "candidate_commit": candidate,
            "config": str(config),
            "optimizer": optimizer,
            "max_steps": steps,
            "nominal_local_steps": local_steps,
            "nominal_global_steps": global_steps,
            "ddp_job_id": "NOT_SUBMITTED",
            "periodic_job_id": "NOT_SUBMITTED",
        }
        if any(values.get(field) != value for field, value in expected.items()):
            raise RuntimeError("baseline prepare-only identity or nominal coordinate changed")
        output_fields = (
            "ddp_run_root",
            "ddp_log_root",
            "ddp_evidence_output",
            "periodic_run_root",
            "periodic_log_root",
            "periodic_evidence_output",
        )
        if any(Path(values[field]).exists() for field in output_fields):
            raise RuntimeError("baseline prepare-only submission created formal outputs")


def _check_obsolete_protocol_absent() -> None:
    """Reject old descriptor, digest, table, summary, and run-control protocols."""

    runtime_files = (
        "allocation_runner.py",
        "evidence.py",
        "harness_io.py",
        "rank_wrapper.py",
        "submit.sh",
        "run_experiment.pbs",
        "README.md",
        "RUNBOOK.md",
        "ADR.md",
        "GLOSSARY.md",
    )
    forbidden = (
        "descriptor_sha256",
        "content_sha256",
        "syncer_metadata.sqlite3",
        "learner_instances",
        "syncer_epochs",
        "syncer_leader",
        "global_versions",
        "FROM launch_requests",
        "allocation_local_sigkill",
        "control/data_artifact.json",
        "experiment05_summary.csv",
        "baseline_reference",
    )
    for name in runtime_files:
        text = (SCRIPT_DIR / name).read_text(encoding="utf-8")
        found = [token for token in forbidden if token in text]
        if found:
            raise RuntimeError(f"obsolete Experiment 05 protocol remains in {name}: {found}")
    if (SCRIPT_DIR / "baseline_reference.json").exists():
        raise RuntimeError("obsolete baseline reference file still exists")
    obsolete_monitor = PROJECT_ROOT / "fs_diloco/runtime/syncer_observability.py"
    if obsolete_monitor.exists():
        raise RuntimeError("superseded SyncerObservability module still exists")
    authority_text = (PROJECT_ROOT / "fs_diloco/storage/authority.py").read_text(encoding="utf-8")
    analysis_text = (PROJECT_ROOT / "fs_diloco/tools/analysis.py").read_text(encoding="utf-8")
    removed_authority_fields = ("cycle_mean_loss", "final_mean_loss", "final_report_count")
    found_fields = [
        field
        for field in removed_authority_fields
        if field in authority_text or field in analysis_text
    ]
    if found_fields:
        raise RuntimeError(f"removed authority loss fields remain: {found_fields}")


def run_validation(arguments: argparse.Namespace) -> dict[str, Any]:
    """Run every static check and return one bounded result."""

    checks = {
        "python_syntax_and_docs": _check_python_syntax,
        "shell_syntax_and_groups": _check_shell_syntax,
        "scenarios_and_topology": _check_scenarios,
        "evidence_helper_counterexamples": _check_evidence_helpers,
        "debug_evidence_counterexamples": _check_debug_oracles,
        "experiment04_config_migration": _check_config_migration,
        "short_gate_config": _check_short_gate_config,
        "strict_product_formula": _check_product_formula,
        "immutable_publication": _check_immutable_publication,
        "runtime_entry_paths": _check_runtime_entry_paths,
        "obsolete_protocol_absent": _check_obsolete_protocol_absent,
    }
    if arguments.preflight_control_root is not None:
        checks["formal_submission_preflight"] = lambda: _check_submission_preflight(
            arguments.preflight_control_root,
            arguments.preflight_report_root,
        )
        checks["baseline_submission_preflight"] = lambda: _check_baseline_submission_preflight(
            arguments.preflight_control_root,
            arguments.preflight_report_root,
        )
        checks["allocation_initialization_preflight"] = lambda: (
            _check_allocation_initialization_preflight(arguments.preflight_report_root)
        )
    results: dict[str, bool] = {}
    errors: list[str] = []
    for name, check in checks.items():
        try:
            check()
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            results[name] = False
            errors.append(f"{name}: {exc}")
        else:
            results[name] = True
    return {
        "kind": "experiment05_static_validation",
        "status": "PASS" if all(results.values()) else "FAIL",
        "checks": results,
        "errors": errors,
        "scope": (
            "detached_candidate_preflight"
            if arguments.preflight_control_root is not None
            else "definition_and_runtime_wiring"
        ),
        "runtime_claims": [],
    }


def main() -> None:
    """Print the static result and fail the caller on any unmet definition."""

    arguments = _arguments()
    result = run_validation(arguments)
    print(json.dumps(result, indent=2, sort_keys=True))
    if result["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
