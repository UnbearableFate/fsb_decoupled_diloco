#!/usr/bin/env python3
"""Run dependency-light static validation for the Experiment 05 definition."""

from __future__ import annotations

import argparse
import ast
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import yaml

sys.dont_write_bytecode = True
SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parents[2]
for import_root in (PROJECT_ROOT, SCRIPT_DIR):
    if str(import_root) not in sys.path:
        sys.path.insert(0, str(import_root))

from evidence import (  # noqa: E402
    PRODUCT_GATE_KEYS,
    evaluate_product_gates,
    expected_learner_attempt_count,
)
from harness_io import publish_immutable_json, read_immutable_json  # noqa: E402
from scenarios import (  # noqa: E402
    BATCH_DELAY_SECONDS,
    LEARNER_COUNT,
    LOSS_THRESHOLD,
    SCENARIOS,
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


def _arguments() -> argparse.Namespace:
    """Reject unknown validator arguments."""

    return argparse.ArgumentParser(description=__doc__).parse_args()


def _check_python_syntax() -> None:
    """Parse each Experiment 05 Python entrypoint without training dependencies."""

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
    """Validate Bash syntax and literal PBS groups before submission."""

    paths = [SCRIPT_DIR / name for name in OWNED_SHELL]
    paths.extend(
        (
            SCRIPT_DIR.parent / "experiment04/submit.sh",
            SCRIPT_DIR.parent / "experiment04/run_experiment.pbs",
        )
    )
    paths.extend(sorted((PROJECT_ROOT / "scripts/miyabi/agent").glob("*.pbs")))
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


def _check_scenarios() -> None:
    """Validate the seven schedules, fixed topology, and product thresholds."""

    if tuple(SCENARIOS) != EXPECTED_SCENARIOS:
        raise RuntimeError("scenario names or submission order changed")
    if (WORLD_SIZE, LEARNER_COUNT, SYNCER_RANK) != (9, 8, 8):
        raise RuntimeError("Experiment 05 topology must remain eight Learners plus rank 8")
    if (LOSS_THRESHOLD, TRAINING_TIME_THRESHOLD_SECONDS) != (3.3, 1200.0):
        raise RuntimeError("Experiment 05 product thresholds changed")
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
    attempt_counts = {
        name: expected_learner_attempt_count(name) for name in EXPECTED_SCENARIOS
    }
    if any(
        count != (9 if name.startswith("learner_failure_") else 8)
        for name, count in attempt_counts.items()
    ):
        raise RuntimeError("cache-reader attempt counts do not match scenario incarnations")


def _check_config() -> None:
    """Validate the sole Experiment 05 workload configuration."""

    current = yaml.safe_load((SCRIPT_DIR / "experiment.yaml").read_text(encoding="utf-8"))
    if not isinstance(current, dict):
        raise RuntimeError("Experiment 05 config must be a YAML mapping")
    if current.get("run") != {"name": "experiment05_full_protocol"}:
        raise RuntimeError("Experiment 05 run identity is invalid")
    if current.get("scaling") != {"enabled": False}:
        raise RuntimeError("Experiment 05 must disable all automatic scaling settings")
    if current.get("sync", {}).get("stop_after_outer_steps", 0) <= 0:
        raise RuntimeError("Experiment 05 global work target must be positive")
    if current.get("training", {}).get("inner_steps", 0) <= 0:
        raise RuntimeError("Experiment 05 inner work target must be positive")
    membership = current.get("membership", {})
    obsolete_membership_key = "initial_membership_" + "deadline_seconds"
    if (
        membership.get("bootstrap_admission_timeout_seconds") != 300.0
        or membership.get("syncer_initial_admission_overlap_seconds") != 2.5
        or obsolete_membership_key in membership
    ):
        raise RuntimeError("Experiment admission timeout and Syncer overlap are invalid")
    cache_dir = current.get("data", {}).get("cache_dir")
    if not isinstance(cache_dir, str) or not cache_dir.startswith("/work/xg24i002/"):
        raise RuntimeError("Experiment global data cache is not on durable shared storage")


def _check_product_formula() -> None:
    """Exercise the exact four-gate product formula and strict boundaries."""

    current = yaml.safe_load((SCRIPT_DIR / "experiment.yaml").read_text(encoding="utf-8"))
    target_version = int(current["sync"]["stop_after_outer_steps"])
    gates = evaluate_product_gates(
        final_syncer_exit_zero=True,
        global_version=target_version,
        expected_global_version=target_version,
        final_mean_loss=LOSS_THRESHOLD - 0.1,
        training_time_seconds=TRAINING_TIME_THRESHOLD_SECONDS - 1.0,
    )
    if tuple(gates) != PRODUCT_GATE_KEYS or not all(gates.values()):
        raise RuntimeError("four-item product gate formula changed")
    loss_boundary = evaluate_product_gates(
        final_syncer_exit_zero=True,
        global_version=target_version,
        expected_global_version=target_version,
        final_mean_loss=LOSS_THRESHOLD,
        training_time_seconds=TRAINING_TIME_THRESHOLD_SECONDS - 1.0,
    )
    time_boundary = evaluate_product_gates(
        final_syncer_exit_zero=True,
        global_version=target_version,
        expected_global_version=target_version,
        final_mean_loss=LOSS_THRESHOLD - 0.1,
        training_time_seconds=TRAINING_TIME_THRESHOLD_SECONDS,
    )
    if loss_boundary["finite_final_mean_loss_below_3_3"]:
        raise RuntimeError("loss threshold is not strict")
    if time_boundary["finite_canonical_training_time_below_1200"]:
        raise RuntimeError("training-time threshold is not strict")


def _check_immutable_publication() -> None:
    """Exercise create-only immutable JSON publication and digest verification."""

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "receipt.json"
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


def run_validation() -> dict[str, Any]:
    """Run each static check and return one bounded result."""

    checks = {
        "python_syntax": _check_python_syntax,
        "shell_syntax": _check_shell_syntax,
        "scenarios_and_topology": _check_scenarios,
        "workload_config": _check_config,
        "product_formula": _check_product_formula,
        "immutable_publication": _check_immutable_publication,
    }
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
        "scope": "definition_only",
        "runtime_claims": [],
    }


def main() -> None:
    """Print the static result and fail the caller on any unmet definition."""

    _arguments()
    result = run_validation()
    print(json.dumps(result, indent=2, sort_keys=True))
    if result["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
