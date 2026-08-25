#!/usr/bin/env python3
"""Initialize one Experiment 05 run, launch nine resident ranks, and publish evidence."""

from __future__ import annotations

import argparse
import hashlib
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT_HINT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT_HINT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT_HINT))

from evidence import build_evidence  # noqa: E402
from harness_io import publish_immutable_json, read_immutable_json  # noqa: E402
from scenarios import SCENARIOS, WORLD_SIZE  # noqa: E402

FIXED_QUORUM_SCENARIOS = {
    "learner_failure_simultaneous",
    "learner_failure_staggered",
    "syncer_failureous",
    "dual_syncer",
}


def _arguments() -> argparse.Namespace:
    """Parse the allocation-owned runner arguments supplied by the PBS entrypoint."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--python-bin", type=Path, required=True)
    parser.add_argument("--base-config", type=Path, required=True)
    parser.add_argument("--scenario", choices=tuple(SCENARIOS), required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--log-root", type=Path, required=True)
    parser.add_argument("--evidence-output", type=Path, required=True)
    parser.add_argument("--static-validation-output", type=Path, required=True)
    parser.add_argument("--static-validation-sha256", required=True)
    parser.add_argument("--timeout-seconds", type=float, required=True)
    return parser.parse_args()


def _verify_source_commit(project_root: Path, expected_commit: str) -> None:
    """Require the queued candidate's tracked source to remain at its recorded commit."""

    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    tracked_status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    if head != expected_commit or tracked_status:
        raise RuntimeError("allocation source no longer matches the submitted clean commit")


def _sha256_file(path: Path) -> str:
    """Hash one exact source or validation artifact without importing project runtime."""

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _verify_static_validation(
    path: Path,
    *,
    expected_sha256: str,
    project_root: Path,
    source_commit: str,
    base_config: Path,
) -> dict[str, Any]:
    """Verify the login-published static artifact instead of rerunning its checks."""

    if not path.is_file() or path.is_symlink() or path.stat().st_mode & 0o222:
        raise RuntimeError("static validation artifact must be immutable regular data")
    if _sha256_file(path) != expected_sha256:
        raise RuntimeError("static validation artifact SHA-256 mismatch")
    payload = read_immutable_json(path)
    if (
        payload.get("kind") != "experiment05_static_validation"
        or payload.get("status") != "PASS"
        or payload.get("source_commit") != source_commit
        or payload.get("base_config_sha256") != _sha256_file(base_config)
    ):
        raise RuntimeError("static validation artifact identity is invalid")
    snapshot = payload.get("source_snapshot")
    files = snapshot.get("files") if isinstance(snapshot, dict) else None
    if not isinstance(files, dict) or not files:
        raise RuntimeError("static validation artifact source snapshot is missing")
    observed: dict[str, str] = {}
    for relative, expected in files.items():
        if not isinstance(relative, str) or not isinstance(expected, str):
            raise RuntimeError("static validation source snapshot entry is invalid")
        source = project_root / relative
        if source.resolve().is_relative_to(project_root) is False:
            raise RuntimeError("static validation source snapshot escapes project root")
        observed[relative] = _sha256_file(source)
        if observed[relative] != expected:
            raise RuntimeError(f"static validation source changed: {relative}")
    aggregate = hashlib.sha256(
        "".join(f"{name}\0{digest}\n" for name, digest in sorted(observed.items())).encode("utf-8")
    ).hexdigest()
    if snapshot.get("aggregate_sha256") != aggregate:
        raise RuntimeError("static validation source aggregate mismatch")
    return payload


def _pbs_hosts(nodefile: Path) -> tuple[str, ...]:
    """Read and validate the exact nine unique hosts granted by PBS."""

    if not nodefile.is_file() or nodefile.is_symlink():
        raise RuntimeError("PBS_NODEFILE must be a regular file")
    hosts = tuple(
        dict.fromkeys(
            line.strip()
            for line in nodefile.read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    )
    if len(hosts) != WORLD_SIZE:
        raise RuntimeError(f"Experiment 05 requires exactly {WORLD_SIZE} unique PBS nodes")
    return hosts


def _materialize_scenario_config(
    base_config: Path,
    target: Path,
    scenario_name: str,
) -> Path:
    """Freeze the Experiment 04 quorum width appropriate for one exact scenario."""

    payload = yaml.safe_load(base_config.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise RuntimeError("Experiment 05 base config must be a YAML mapping")
    sync = payload.get("sync")
    scaling = payload.get("scaling")
    if not isinstance(sync, dict) or not isinstance(scaling, dict):
        raise RuntimeError("Experiment 05 config is missing sync or scaling")
    if scaling != {"enabled": False}:
        raise RuntimeError("Experiment 05 must disable scaling without scheduler settings")
    sync["quorum_max"] = 4 if scenario_name in FIXED_QUORUM_SCENARIOS else 8
    content = yaml.safe_dump(payload, sort_keys=False).encode("utf-8")
    from fs_diloco.storage.atomic_io import publish_immutable_bytes

    publish_immutable_bytes(target, content)
    return target


def _initialize_run(
    config_path: Path,
    *,
    project_root: Path,
    run_id: str,
    run_root: Path,
) -> dict[str, Any]:
    """Resolve and initialize the immutable current Full Protocol run contract."""

    from fs_diloco.core.config import resolve_config
    from fs_diloco.tools.init_run import initialize_run

    config = resolve_config(
        config_path,
        run_id=run_id,
        shared_root=str(run_root),
        project_root=project_root,
    )
    result = initialize_run(config)
    descriptor = result.get("descriptor")
    if not isinstance(descriptor, dict):
        raise RuntimeError("run initialization did not return a descriptor")
    return descriptor


def _mpi_command(
    args: argparse.Namespace,
    *,
    nodefile: Path,
    resolved_config: Path,
    descriptor_sha256: str,
    harness_root: Path,
) -> list[str]:
    """Construct one rank-per-node MPI launch without mixed Open MPI export mechanisms."""

    environment = {
        "PROJECT_ROOT": str(args.project_root.resolve()),
        "PYTHON_BIN": str(args.python_bin.absolute()),
        "RUN_ID": str(args.run_id),
        "RUN_ROOT": str(args.run_root.resolve()),
        "LOG_ROOT": str(args.log_root.resolve()),
        "HARNESS_ROOT": str(harness_root.resolve()),
        "RESOLVED_CONFIG": str(resolved_config.resolve()),
        "FS_DILOCO_EXPECTED_DESCRIPTOR_SHA256": descriptor_sha256,
        "SCENARIO": str(args.scenario),
        "PBS_JOBID": os.environ["PBS_JOBID"],
        "TOKENIZERS_PARALLELISM": "false",
        "HF_HOME": os.environ.get("HF_HOME", ""),
        "HF_DATASETS_CACHE": os.environ.get("HF_DATASETS_CACHE", ""),
        "HF_HUB_CACHE": os.environ.get("HF_HUB_CACHE", ""),
        "HF_DATASETS_OFFLINE": os.environ.get("HF_DATASETS_OFFLINE", "0"),
        "HF_HUB_OFFLINE": os.environ.get("HF_HUB_OFFLINE", "0"),
    }
    command = [
        "mpirun",
        "--mca",
        "mpi_abort_print_stack",
        "1",
        "--report-bindings",
        "--hostfile",
        str(nodefile.resolve()),
        "--map-by",
        "ppr:1:node",
        "--bind-to",
        "none",
        "-np",
        str(WORLD_SIZE),
        "/usr/bin/env",
        *(f"{name}={value}" for name, value in environment.items()),
        str(args.python_bin.absolute()),
        str(
            args.project_root.resolve()
            / "do_experiments/full_protocol/experiment05/rank_wrapper.py"
        ),
        "--project-root",
        str(args.project_root.resolve()),
        "--python-bin",
        str(args.python_bin.absolute()),
        "--config",
        str(resolved_config.resolve()),
        "--run-root",
        str(args.run_root.resolve()),
        "--log-root",
        str(args.log_root.resolve()),
        "--harness-root",
        str(harness_root.resolve()),
        "--descriptor-sha256",
        descriptor_sha256,
        "--run-id",
        str(args.run_id),
        "--scenario",
        str(args.scenario),
        "--timeout-seconds",
        str(args.timeout_seconds),
    ]
    if "-x" in command or "mca_base_env_list" in command:
        raise AssertionError("MPI command mixes forbidden environment propagation mechanisms")
    return command


def run_allocation(args: argparse.Namespace) -> dict[str, Any]:
    """Run one scenario inside the current allocation and return its structured evidence."""

    pbs_job_id = os.environ.get("PBS_JOBID")
    nodefile_value = os.environ.get("PBS_NODEFILE")
    if not pbs_job_id or not nodefile_value:
        raise RuntimeError("allocation runner requires PBS_JOBID and PBS_NODEFILE")
    if args.timeout_seconds <= 0.0:
        raise ValueError("timeout-seconds must be positive")
    project_root = args.project_root.resolve()
    _verify_source_commit(project_root, str(args.source_commit))
    run_root = args.run_root.resolve()
    log_root = args.log_root.resolve()
    evidence_output = args.evidence_output.resolve()
    static_validation_output = args.static_validation_output.resolve()
    _verify_static_validation(
        static_validation_output,
        expected_sha256=str(args.static_validation_sha256),
        project_root=project_root,
        source_commit=str(args.source_commit),
        base_config=args.base_config.resolve(),
    )
    for path in (run_root, log_root, evidence_output):
        if path.exists():
            raise FileExistsError(f"allocation output is create-only: {path}")
    log_root.mkdir(parents=True)
    harness_root = log_root / "harness"
    harness_root.mkdir()
    hosts = _pbs_hosts(Path(nodefile_value))
    allocation_manifest = harness_root / "allocation.json"
    publish_immutable_json(
        allocation_manifest,
        {
            "kind": "allocation_manifest",
            "experiment": "experiment05",
            "scenario": str(args.scenario),
            "run_id": str(args.run_id),
            "source_commit": str(args.source_commit),
            "pbs_job_id": pbs_job_id,
            "parent_hostname": socket.gethostname(),
            "parent_pid": os.getpid(),
            "hosts": list(hosts),
            "world_size": WORLD_SIZE,
            "rank_mapping": {
                "learner_ranks": list(range(8)),
                "syncer_rank": 8,
                "dual_syncer_candidate_rank": 8,
            },
            "created_at": time.time(),
        },
    )
    scenario_config = _materialize_scenario_config(
        args.base_config.resolve(),
        log_root / "scenario_config.yaml",
        str(args.scenario),
    )
    descriptor = _initialize_run(
        scenario_config,
        project_root=project_root,
        run_id=str(args.run_id),
        run_root=run_root,
    )
    descriptor_sha256 = str(descriptor["descriptor_sha256"])
    resolved_config = Path(str(descriptor["resolved_config_path"]))
    command = _mpi_command(
        args,
        nodefile=Path(nodefile_value),
        resolved_config=resolved_config,
        descriptor_sha256=descriptor_sha256,
        harness_root=harness_root,
    )
    publish_immutable_json(
        harness_root / "mpi_command.json",
        {
            "kind": "mpi_command",
            "run_id": str(args.run_id),
            "pbs_job_id": pbs_job_id,
            "descriptor_sha256": descriptor_sha256,
            "command": command,
            "created_at": time.time(),
        },
    )
    with (log_root / "mpirun.log").open("xb") as output:
        completed = subprocess.run(
            command,
            cwd=project_root,
            env=os.environ.copy(),
            stdout=output,
            stderr=subprocess.STDOUT,
            check=False,
        )
    return build_evidence(
        project_root=project_root,
        run_root=run_root,
        harness_root=harness_root,
        scenario_name=str(args.scenario),
        evidence_output=evidence_output,
        allocation_manifest=allocation_manifest,
        static_validation_output=static_validation_output,
        mpirun_returncode=completed.returncode,
    )


def main() -> None:
    """Execute one allocation and publish a harness failure if orchestration aborts early."""

    args = _arguments()
    try:
        run_allocation(args)
    except BaseException as exc:
        output = args.evidence_output.resolve()
        if not output.exists():
            from evidence import evaluate_product_gates

            publish_immutable_json(
                output,
                {
                    "format_version": 1,
                    "experiment": "experiment05",
                    "scenario": str(args.scenario),
                    "run_id": str(args.run_id),
                    "source_commit": str(args.source_commit),
                    "pbs_job_id": os.environ.get("PBS_JOBID"),
                    "status": "INVALID",
                    "classification": "harness-failure",
                    "validity": {
                        "valid": False,
                        "conditions": {"allocation_runner_completed": False},
                    },
                    "product_gates": evaluate_product_gates(
                        final_syncer_exit_zero=False,
                        global_version=None,
                        final_mean_loss=None,
                        training_time_seconds=None,
                    ),
                    "product_pass": None,
                    "metrics": {
                        "global_version": None,
                        "final_mean_loss": None,
                        "training_time_seconds": None,
                        "scenario_elapsed_seconds": None,
                    },
                    "baseline_comparison": {
                        "status": "not_evaluated",
                        "reason": "allocation runner aborted",
                    },
                    "diagnostics": {
                        "errors": [f"{type(exc).__name__}: {exc}"],
                        "allocation_pbs_exit_status": None,
                    },
                    "raw_evidence_paths": [],
                },
            )
        raise


if __name__ == "__main__":
    main()
