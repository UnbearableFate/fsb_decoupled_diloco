#!/usr/bin/env python3
"""Run dependency-light static validation for the Experiment 05 implementation."""

from __future__ import annotations

import argparse
import ast
import hashlib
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

from evidence import PRODUCT_GATE_KEYS, evaluate_product_gates  # noqa: E402
from harness_io import publish_immutable_json, read_immutable_json  # noqa: E402
from scenarios import (  # noqa: E402
    BATCH_DELAY_SECONDS,
    GLOBAL_STEPS,
    INNER_STEPS,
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
PRODUCTION_AND_TEST_SOURCES = (
    "do_experiments/full_protocol/experiment04/experiment.yaml",
    "do_experiments/full_protocol/experiment04/README.md",
    "do_experiments/full_protocol/experiment04/run_experiment.pbs",
    "do_experiments/full_protocol/experiment04/scenario_supervisor.py",
    "do_experiments/full_protocol/experiment04/submit.sh",
    "fs_diloco/core/config.py",
    "fs_diloco/core/run_descriptor.py",
    "fs_diloco/modeling/hf_data.py",
    "fs_diloco/modeling/hf_model.py",
    "fs_diloco/protocol/authority.py",
    "fs_diloco/runtime/learner.py",
    "fs_diloco/runtime/learner_entrypoint.py",
    "fs_diloco/runtime/services/dynamic_capacity.py",
    "fs_diloco/runtime/syncer.py",
    "fs_diloco/runtime/syncer_entrypoint.py",
    "fs_diloco/storage/allocation_local.py",
    "fs_diloco/storage/authority.py",
    "fs_diloco/storage/data_artifact.py",
    "fs_diloco/storage/paths.py",
    "fs_diloco/storage/run_initializer.py",
    "fs_diloco/storage/schema.sql",
    "fs_diloco/tools/init_run.py",
    "tools/summarize_runs.py",
    "tests/runtime/test_learner_entrypoint.py",
    "tests/runtime/test_syncer_composition.py",
    "tests/runtime/test_syncer_startup_admission.py",
    "tests/storage/test_data_artifact.py",
    "tests/storage/test_launch_authorization.py",
    "tests/storage/test_leader_authority_commands.py",
    "tests/storage/test_run_initializer.py",
    "tests/storage/test_schema.py",
    "tests/test_config.py",
    "tests/test_data_shuffle.py",
    "tests/test_hf_revision_pinning.py",
)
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
    """Parse the optional create-only validator artifact path."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def _sha256(path: Path) -> str:
    """Hash one exact current artifact for fixed-reference validation."""

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _source_commit() -> str:
    """Return the clean candidate commit bound to this static validation run."""

    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    if not head or status:
        raise RuntimeError("static validation requires one clean source commit")
    return head


def _source_snapshot() -> dict[str, Any]:
    """Hash every implementation-owned source so one static result is independently auditable."""

    experiment_names = (
        *OWNED_PYTHON,
        *OWNED_SHELL,
        "experiment.yaml",
        "baseline_reference.json",
        "README.md",
        "ADR.md",
        "GLOSSARY.md",
        "RUNBOOK.md",
    )
    files = {
        **{
            str((SCRIPT_DIR / name).relative_to(PROJECT_ROOT)): _sha256(SCRIPT_DIR / name)
            for name in experiment_names
        },
        **{name: _sha256(PROJECT_ROOT / name) for name in PRODUCTION_AND_TEST_SOURCES},
    }
    aggregate = hashlib.sha256(
        "".join(f"{name}\0{digest}\n" for name, digest in sorted(files.items())).encode("utf-8")
    ).hexdigest()
    return {"aggregate_sha256": aggregate, "files": files}


def _check_python_syntax() -> None:
    """Parse all bound Python sources without importing training dependencies."""

    paths = [SCRIPT_DIR / name for name in OWNED_PYTHON]
    paths.extend(
        PROJECT_ROOT / name for name in PRODUCTION_AND_TEST_SOURCES if name.endswith(".py")
    )
    for path in paths:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        if not ast.get_docstring(tree):
            raise RuntimeError(f"Python module docstring is missing: {path}")
        if path.parent != SCRIPT_DIR:
            continue
        undocumented = [
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and not ast.get_docstring(node)
        ]
        if undocumented:
            raise RuntimeError(f"Python responsibilities lack docstrings in {path}: {undocumented}")


def _check_shell_syntax() -> None:
    """Run Bash syntax validation for owned and current agent PBS scripts."""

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
    """Validate the sole seven schedules, fixed topology, and acceptance constants."""

    if tuple(SCENARIOS) != EXPECTED_SCENARIOS:
        raise RuntimeError("scenario names or submission order changed")
    if (WORLD_SIZE, LEARNER_COUNT, SYNCER_RANK) != (9, 8, 8):
        raise RuntimeError("Experiment 05 topology must remain eight Learners plus rank 8")
    if (INNER_STEPS, GLOBAL_STEPS) != (200, 25):
        raise RuntimeError("Experiment 05 work targets changed")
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


def _check_config() -> None:
    """Compare Experiment 05 workload identity with Experiment 04 except explicit changes."""

    current = yaml.safe_load((SCRIPT_DIR / "experiment.yaml").read_text(encoding="utf-8"))
    reference = yaml.safe_load(
        (SCRIPT_DIR.parent / "experiment04" / "experiment.yaml").read_text(encoding="utf-8")
    )
    if not isinstance(current, dict) or not isinstance(reference, dict):
        raise RuntimeError("experiment configs must be YAML mappings")
    if current.get("run") != {"name": "experiment05_full_protocol"}:
        raise RuntimeError("Experiment 05 run identity is invalid")
    if current.get("scaling") != {"enabled": False}:
        raise RuntimeError("Experiment 05 must disable all automatic scaling settings")
    for key in sorted(set(reference) - {"run", "scaling"}):
        if current.get(key) != reference[key]:
            raise RuntimeError(f"Experiment 05 diverged from Experiment 04 section: {key}")
    sync = current["sync"]
    if sync["stop_after_outer_steps"] != 25 or current["training"]["inner_steps"] != 200:
        raise RuntimeError("Experiment 05 workload target is invalid")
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
    descriptor_source = (PROJECT_ROOT / "fs_diloco/core/run_descriptor.py").read_text(
        encoding="utf-8"
    )
    initializer_source = (PROJECT_ROOT / "fs_diloco/tools/init_run.py").read_text(encoding="utf-8")
    if "descriptor_dataset_identity" not in descriptor_source or (
        '"dataset_identity": descriptor_dataset_identity(shared)' not in initializer_source
    ):
        raise RuntimeError("run descriptor does not bind the current dataset identity")


def _call_name(node: ast.Call) -> str:
    """Return a dotted direct call name for static subprocess auditing."""

    parts: list[str] = []
    current: ast.expr = node.func
    while isinstance(current, ast.Attribute):
        parts.append(current.attr)
        current = current.value
    if isinstance(current, ast.Name):
        parts.append(current.id)
    return ".".join(reversed(parts))


def _audit_actor_process_calls() -> None:
    """Allow only the exact Git, MPI, and direct actor subprocess boundaries."""

    allowed = {
        "allocation_runner.py": {
            ("_verify_source_commit", "subprocess.run"),
            ("run_allocation", "subprocess.run"),
        },
        "rank_wrapper.py": {("_start_actor", "subprocess.Popen")},
    }
    forbidden_calls = {
        "os.system",
        "os.popen",
        "subprocess.call",
        "subprocess.check_call",
        "subprocess.check_output",
        "subprocess.getoutput",
        "subprocess.getstatusoutput",
    }
    for name, permitted in allowed.items():
        tree = ast.parse((SCRIPT_DIR / name).read_text(encoding="utf-8"))
        for imported in (
            node for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))
        ):
            modules = (
                [alias.name for alias in imported.names]
                if isinstance(imported, ast.Import)
                else [imported.module or ""]
            )
            if any("pbs_scheduler" in module for module in modules):
                raise RuntimeError(f"actor module imports scheduler control: {name}")
        for function in (
            node
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        ):
            for call in (node for node in ast.walk(function) if isinstance(node, ast.Call)):
                call_name = _call_name(call)
                if call_name in forbidden_calls:
                    raise RuntimeError(f"forbidden process call {call_name} in {name}")
                if (
                    call_name in {"subprocess.run", "subprocess.Popen"}
                    and (
                        function.name,
                        call_name,
                    )
                    not in permitted
                ):
                    raise RuntimeError(
                        f"unregistered subprocess boundary {function.name}:{call_name} in {name}"
                    )


def _check_pbs_and_control_scope() -> None:
    """Enforce one login-host qsub and no allocation-local PBS control command."""

    pbs = (SCRIPT_DIR / "run_experiment.pbs").read_text(encoding="utf-8")
    directives = {line.strip() for line in pbs.splitlines() if line.startswith("#PBS ")}
    required = {
        "#PBS -q regular-g",
        "#PBS -W group_list=xg24i002",
        "#PBS -l select=9:mpiprocs=1",
        "#PBS -l walltime=00:25:00",
    }
    if not required <= directives:
        raise RuntimeError("Experiment 05 PBS topology, queue, group, or walltime is invalid")
    shell_sources = {name: (SCRIPT_DIR / name).read_text(encoding="utf-8") for name in OWNED_SHELL}
    executable_qsub_lines = [
        line
        for line in shell_sources["submit.sh"].splitlines()
        if "qsub" in line and not line.lstrip().startswith("#")
    ]
    if len(executable_qsub_lines) != 1 or "qsub" in shell_sources["run_experiment.pbs"]:
        raise RuntimeError("qsub must occur exactly once in the login submission entry")
    if any("qdel" in source for source in shell_sources.values()):
        raise RuntimeError("Experiment 05 shell entrypoints must not contain qdel")
    submit_source = shell_sources["submit.sh"]
    compute_source = shell_sources["run_experiment.pbs"]
    if (
        '"$PYTHON_BIN" "$SCRIPT_DIR/validate.py" --output "$STATIC_VALIDATION_OUTPUT"'
        not in submit_source
        or "validate.py" in compute_source
        or "STATIC_VALIDATION_SHA256" not in submit_source
        or "STATIC_VALIDATION_SHA256" not in compute_source
    ):
        raise RuntimeError(
            "static validation must run once on login and use SHA-bound compute checks"
        )
    if "bash -n" in submit_source or "group_directive" in submit_source:
        raise RuntimeError("submit.sh duplicates checks owned by the static validator")
    if (
        "status --porcelain" not in shell_sources["submit.sh"]
        or "SOURCE_COMMIT" not in shell_sources["submit.sh"]
        or "--source-commit" not in compute_source
    ):
        raise RuntimeError("Miyabi submission is not bound to a clean candidate commit")
    actor_sources = "\n".join(
        (SCRIPT_DIR / name).read_text(encoding="utf-8")
        for name in ("allocation_runner.py", "rank_wrapper.py")
    )
    forbidden_runtime = (
        "PBSScheduler(",
        "submit_learner(",
        'subprocess.run(["qsub"',
        'subprocess.Popen(["qsub"',
        'subprocess.run(["qdel"',
        'subprocess.Popen(["qdel"',
    )
    if any(fragment in actor_sources for fragment in forbidden_runtime):
        raise RuntimeError("allocation actor path contains executable PBS control")
    _audit_actor_process_calls()


def _check_rank_wrapper_contract() -> None:
    """Check MPI, barrier, process-group, replacement, colocation, and cleanup ordering."""

    source = (SCRIPT_DIR / "rank_wrapper.py").read_text(encoding="utf-8")
    allocation = (SCRIPT_DIR / "allocation_runner.py").read_text(encoding="utf-8")
    required = (
        "start_new_session=True",
        "os.killpg(actor.pgid, signal.SIGKILL)",
        "actor.process.wait",
        "rank_arrival",
        "rank_barrier_release",
        "rank_barrier_observation",
        "wrapper_capability_sha256",
        "process_group_gone",
        "set(range(WORLD_SIZE))",
        "len(hosts) != WORLD_SIZE",
        "--launch-request-id",
        "--stream-id",
        "--replace-instance-id",
        "allocation_local_sigkill",
        "_cleanup_owned_actors",
        "syncer_candidate",
    )
    missing = [fragment for fragment in required if fragment not in source]
    if missing:
        raise RuntimeError(f"rank wrapper contract fragments are missing: {missing}")
    authorize_index = source.index("launch = _authorize_killed_learner")
    replacement_index = source.index('label="learner_replacement"')
    if authorize_index >= replacement_index:
        raise RuntimeError("replacement starts before durable authorization")
    if "exec(" in source:
        raise RuntimeError("rank wrapper must stay resident instead of exec-replacing itself")
    actor_environment = source[
        source.index("def _actor_environment") : source.index("def _start_actor")
    ]
    if "wrapper_capability" in actor_environment:
        raise RuntimeError("wrapper capability must not enter an actor child environment")
    mpi_fragments = (
        '"--map-by",\n        "ppr:1:node"',
        '"-np",\n        str(WORLD_SIZE)',
        '"/usr/bin/env"',
        'sync["quorum_max"] = 4 if scenario_name in FIXED_QUORUM_SCENARIOS else 8',
    )
    if any(fragment not in allocation for fragment in mpi_fragments):
        raise RuntimeError("MPI mapping or per-scenario quorum construction changed")
    if "args.python_bin.resolve()" in allocation or "args.python_bin.resolve()" in source:
        raise RuntimeError("actor launch must preserve the project virtualenv symlink")
    if "args.python_bin.absolute()" not in allocation or "args.python_bin.absolute()" not in source:
        raise RuntimeError("actor launch does not preserve an absolute virtualenv path")
    if '"-x" in command' not in allocation or '"mca_base_env_list" in command' not in allocation:
        raise RuntimeError("MPI environment mixing guard is missing")
    syncer_function = source[source.index("def _run_syncer_rank") : source.index("def _cleanup")]
    if "context.rank" not in source or "SYNCER_RANK" not in source:
        raise RuntimeError("rank mapping is not explicit")
    if "syncer_candidate" not in syncer_function or "syncer_successor" not in syncer_function:
        raise RuntimeError("rank 8 does not own both candidate and successor Syncers")


def _check_authority_contract() -> None:
    """Check the production opt-in, fencing, admission, and receipt boundaries are present."""

    protocol = (PROJECT_ROOT / "fs_diloco/protocol/authority.py").read_text(encoding="utf-8")
    storage = (PROJECT_ROOT / "fs_diloco/storage/authority.py").read_text(encoding="utf-8")
    runtime = (PROJECT_ROOT / "fs_diloco/runtime/syncer.py").read_text(encoding="utf-8")
    entrypoint = (PROJECT_ROOT / "fs_diloco/runtime/syncer_entrypoint.py").read_text(
        encoding="utf-8"
    )
    schema = (PROJECT_ROOT / "fs_diloco/storage/schema.sql").read_text(encoding="utf-8")
    runtime_loop = runtime[runtime.index("    while True:", runtime.index("capacity_service")) :]
    requirements = {
        "strict receipt": "class AllocationLocalTerminationReceipt" in protocol
        and "wrapper_capability" in protocol,
        "fenced command": "def authorize_allocation_local_replacement" in storage
        and "self._command(" in storage,
        "exact old retirement": 'reason="allocation_local_sigkill"' in storage
        and 'final_status="expired"' in storage,
        "durable source": "termination_receipt_sha256" in schema
        and "allocation_local_sigkill" in schema,
        "same placement admission": "authorized_placement_id" in storage
        and "authorized_placement_epoch" in storage,
        "runtime before admission": runtime_loop.index("_authorize_allocation_local_replacements(")
        < runtime_loop.index("_admit_requests(loaded, authority, leader, telemetry)"),
        "startup before admission": "before_admit=(" in entrypoint
        and "_authorize_allocation_local_replacements(" in entrypoint,
        "explicit opt in": "--allocation-local-sigkill-receipt-dir" in entrypoint
        and "scaling.enabled=false" in entrypoint,
        "pre-actor wrapper provenance": "read_allocation_local_wrapper_manifest" in runtime
        and "expected_wrapper_capability_sha256" in storage,
    }
    failed = [name for name, passed in requirements.items() if not passed]
    if failed:
        raise RuntimeError(f"allocation-local authority contract is incomplete: {failed}")


def _check_data_cache_contract() -> None:
    """Check recipe, single-builder, binding, reader, telemetry, and admission source contracts."""

    artifact = (PROJECT_ROOT / "fs_diloco/storage/data_artifact.py").read_text(encoding="utf-8")
    syncer = (PROJECT_ROOT / "fs_diloco/runtime/syncer.py").read_text(encoding="utf-8")
    learner = (PROJECT_ROOT / "fs_diloco/runtime/learner.py").read_text(encoding="utf-8")
    learner_entry = (PROJECT_ROOT / "fs_diloco/runtime/learner_entrypoint.py").read_text(
        encoding="utf-8"
    )
    model = (PROJECT_ROOT / "fs_diloco/modeling/hf_model.py").read_text(encoding="utf-8")
    data = (PROJECT_ROOT / "fs_diloco/modeling/hf_data.py").read_text(encoding="utf-8")
    config = (PROJECT_ROOT / "fs_diloco/core/config.py").read_text(encoding="utf-8")
    paths = (PROJECT_ROOT / "fs_diloco/storage/paths.py").read_text(encoding="utf-8")
    policy = (PROJECT_ROOT / "fs_diloco/storage/artifact_policy.py").read_text(encoding="utf-8")
    required_artifact = (
        "dataset_recipe_identity",
        "PREPROCESSING_CONTRACT",
        "PAYLOAD_CONTRACT",
        "fcntl.flock",
        "LOCK_EX",
        "blocks.safetensors",
        "manifest.json",
        "publish_data_artifact_binding",
        "DataArtifactReader",
        "preprocessed_blocks/quarantine",
        "expected_payload_sha256",
    )
    missing = [fragment for fragment in required_artifact if fragment not in artifact]
    if missing:
        raise RuntimeError(f"global data artifact contract is incomplete: {missing}")
    if artifact.index("os.rename(staging, final_dir)") >= artifact.index(
        'publish_immutable_bytes(final_dir / "manifest.json"'
    ):
        raise RuntimeError("cache manifest is not published after the payload directory")
    startup = syncer[
        syncer.index("latest = authority.read.latest_committed_version()") : syncer.index(
            "control.publish_latest(latest)"
        )
    ]
    if startup.index("_prepare_run_data_artifact(") >= startup.index("_initialize_genesis("):
        raise RuntimeError("data binding is not prepared before genesis")
    if any(
        obsolete in learner + data + model
        for obsolete in (
            "load_causal_lm_" + "and_tokenizer",
            "load_text_" + "split",
            "text_rows_" + "to_blocks",
        )
    ):
        raise RuntimeError("obsolete Learner tokenization or combined loader remains")
    if "load_dataset" in learner or "load_tokenizer" in learner or "load_dataset" in data:
        raise RuntimeError("Learner data path can still reach a Hugging Face producer")
    if "def load_causal_lm(" not in model or "def load_tokenizer(" not in model:
        raise RuntimeError("model and tokenizer producers are not separated")
    learner_events = (
        "descriptor_validated",
        "admission_granted",
        "model_loaded",
        "latest_loaded",
        "data_artifact_validated",
        "first_batch_ready",
    )
    syncer_events = (
        "data_cache_lookup_started",
        "data_cache_hit",
        "data_cache_build_started",
        "data_cache_build_completed",
        "data_binding_published",
        "genesis_committed",
    )
    if any(event not in learner + learner_entry for event in learner_events) or any(
        event not in syncer for event in syncer_events
    ):
        raise RuntimeError("startup telemetry event contract is incomplete")
    if (
        "bootstrap_admission_timeout_seconds" not in config
        or "syncer_initial_admission_overlap_seconds" not in config
        or ("initial_membership_" + "deadline_seconds") in config
        or "bootstrap_admission_timeout_seconds" not in learner_entry
    ):
        raise RuntimeError("current admission fields are incomplete or ambiguous")
    if "data_artifact_json" not in paths or "control/data_artifact.json" not in policy:
        raise RuntimeError("run-local data binding is outside protected artifact policy")


def _check_evidence_formula() -> None:
    """Prove diagnostics and Baseline fields cannot enter the exact four-gate conjunction."""

    gates = evaluate_product_gates(
        final_syncer_exit_zero=True,
        global_version=25,
        final_mean_loss=3.1,
        training_time_seconds=1199.0,
    )
    if tuple(gates) != PRODUCT_GATE_KEYS or not all(gates.values()):
        raise RuntimeError("four-item product gate formula changed")
    boundary = evaluate_product_gates(
        final_syncer_exit_zero=True,
        global_version=25,
        final_mean_loss=3.3,
        training_time_seconds=1199.0,
    )
    if boundary["finite_final_mean_loss_below_3_3"]:
        raise RuntimeError("loss threshold is not the strict current-design boundary")
    failures = (
        {**gates, "final_authority_syncer_child_exit_zero": False},
        {**gates, "global_version_25": False},
        {**gates, "finite_final_mean_loss_below_3_3": False},
        {**gates, "finite_canonical_training_time_below_1200": False},
    )
    if any(all(item.values()) for item in failures):
        raise RuntimeError("one failed product gate did not fail the conjunction")
    source = (SCRIPT_DIR / "evidence.py").read_text(encoding="utf-8")
    if "product_pass = all(product_gates.values()) if valid else None" not in source:
        raise RuntimeError("validity no longer gates the exact product conjunction")
    if "FROM archive_batches" not in source or "validate_audit_batch(payload)" not in source:
        raise RuntimeError("workload validity ignores compacted authority history")
    if "global_data_cache_warm_hit_and_shared_readers" not in source:
        raise RuntimeError("Experiment 05 validity ignores warm cache and shared-reader evidence")
    evidence_tree = ast.parse(source)
    canonical_expression = ast.parse(
        'float(summary["finalized_at"]) - float(descriptor["created_at"])',
        mode="eval",
    ).body
    if not any(
        isinstance(node, ast.BinOp)
        and ast.dump(node, include_attributes=False)
        == ast.dump(canonical_expression, include_attributes=False)
        for node in ast.walk(evidence_tree)
    ):
        raise RuntimeError("canonical training-time definition changed")


def _check_baseline_reference() -> None:
    """Validate both fixed baseline identities, hashes, and matching workload source."""

    reference = json.loads((SCRIPT_DIR / "baseline_reference.json").read_text(encoding="utf-8"))
    baselines = reference.get("baselines")
    if not isinstance(baselines, list) or [item.get("mode") for item in baselines] != [
        "ddp",
        "periodic_average",
    ]:
        raise RuntimeError("baseline reference must contain one ordered exact pair")
    source_digests: set[str] = set()
    workload = reference["workload_identity"]
    shared_source = reference["shared_source_identity"]
    for item in baselines:
        summary_path = PROJECT_ROOT / item["summary_path"]
        source_path = PROJECT_ROOT / item["source_identity_path"]
        config_path = summary_path.parent / "resolved_config.yaml"
        if _sha256(summary_path) != item["summary_sha256"]:
            raise RuntimeError("baseline summary hash changed")
        if _sha256(config_path) != workload["resolved_config_sha256"]:
            raise RuntimeError("baseline resolved config hash changed")
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        if (
            summary.get("run_id") != item["run_id"]
            or summary.get("mode") != item["mode"]
            or summary.get("status") != "completed"
            or summary.get("exit_status") != 0
            or summary.get("final_step") != 5000
            or summary.get("world_size") != 8
        ):
            raise RuntimeError("baseline summary identity is incomplete or mismatched")
        config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
        actual_workload = {
            "model_name_or_path": config["model"]["name_or_path"],
            "model_revision": config["model"]["revision"],
            "tokenizer_revision": config["model"]["tokenizer_revision"],
            "model_dtype": config["model"]["dtype"],
            "dataset_name": config["data"]["dataset_name"],
            "dataset_config_name": config["data"]["dataset_config_name"],
            "dataset_revision": config["data"]["revision"],
            "train_split": config["data"]["train_split"],
            "block_size": config["data"]["block_size"],
            "world_size": config["distributed"]["world_size"],
            "optimizer_steps": config["training"]["max_steps"],
            "micro_batch_size": config["training"]["micro_batch_size"],
            "gradient_accumulation_steps": config["training"]["gradient_accumulation_steps"],
            "seed": config["training"]["seed"],
            "grad_clip": config["training"]["grad_clip"],
            "learning_rate": config["optimizer"]["lr"],
            "optimizer_betas": config["optimizer"]["betas"],
            "optimizer_epsilon": config["optimizer"]["eps"],
            "weight_decay": config["optimizer"]["weight_decay"],
            "warmup_steps": config["optimizer"]["warmup_steps"],
            "min_lr_ratio": config["optimizer"]["min_lr_ratio"],
            "periodic_average_interval": config["distributed"]["periodic_average_interval"],
            "resolved_config_sha256": _sha256(config_path),
        }
        if actual_workload != workload:
            raise RuntimeError("baseline model, data, optimizer, or workload identity mismatches")
        source = json.loads(source_path.read_text(encoding="utf-8"))
        if any(
            source.get(key) != shared_source[key]
            for key in ("git_commit", "git_dirty", "source_fingerprint")
        ):
            raise RuntimeError("baseline source identity payload mismatches its reference")
        source_digests.add(_sha256(source_path))
    expected_source = shared_source["source_identity_sha256"]
    if source_digests != {expected_source}:
        raise RuntimeError("baseline pair does not share its fixed source identity")
    raw_reference = (SCRIPT_DIR / "baseline_reference.json").read_text(encoding="utf-8")
    if "latest" in raw_reference.lower():
        raise RuntimeError("baseline reference cannot request runtime latest selection")


def _check_immutable_publication() -> None:
    """Exercise create-only, fsynced, immutable JSON publication and digest verification."""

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
    """Run every static invariant and return a bounded structured result."""

    checks = {
        "python_syntax": _check_python_syntax,
        "shell_syntax": _check_shell_syntax,
        "scenarios_and_topology": _check_scenarios,
        "config_inheritance": _check_config,
        "pbs_control_scope": _check_pbs_and_control_scope,
        "barrier_actor_and_cleanup": _check_rank_wrapper_contract,
        "allocation_local_authority": _check_authority_contract,
        "global_data_cache": _check_data_cache_contract,
        "product_formula": _check_evidence_formula,
        "fixed_baseline_reference": _check_baseline_reference,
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
    base_config = SCRIPT_DIR / "experiment.yaml"
    base_payload = yaml.safe_load(base_config.read_text(encoding="utf-8"))
    return {
        "kind": "experiment05_static_validation",
        "status": "PASS" if all(results.values()) else "FAIL",
        "checks": results,
        "errors": errors,
        "scope": "static_only",
        "runtime_claims": [],
        "source_commit": _source_commit(),
        "base_config_sha256": _sha256(base_config),
        "base_config_canonical_sha256": hashlib.sha256(
            json.dumps(
                base_payload,
                allow_nan=False,
                separators=(",", ":"),
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest(),
        "source_snapshot": _source_snapshot(),
    }


def main() -> None:
    """Print or publish the static result and fail the caller on any unmet invariant."""

    args = _arguments()
    result = run_validation()
    if args.output is None:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        publish_immutable_json(args.output.resolve(), result)
    if result["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
