#!/usr/bin/env python3
"""Initialize one Experiment 05 run, launch nine resident ranks, and publish evidence."""

from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT_HINT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT_HINT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT_HINT))

from evidence import build_evidence, build_failure_evidence  # noqa: E402
from harness_io import publish_immutable_json  # noqa: E402
from scenarios import LEARNER_COUNT, SCENARIOS, SYNCER_RANK, WORLD_SIZE  # noqa: E402


def _arguments() -> argparse.Namespace:
    """Parse the allocation-owned runner arguments supplied by the PBS entrypoint."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--python-bin", type=Path, required=True)
    parser.add_argument("--base-config", type=Path, required=True)
    parser.add_argument("--scenario", choices=tuple(SCENARIOS), required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--log-root", type=Path, required=True)
    parser.add_argument("--evidence-output", type=Path, required=True)
    parser.add_argument("--candidate-commit", required=True)
    parser.add_argument("--timeout-seconds", type=float, required=True)
    return parser.parse_args()


def _source_provenance(project_root: Path, expected_commit: str) -> dict[str, Any]:
    """Verify and record one clean detached immutable candidate checkout."""

    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    symbolic = subprocess.run(
        ["git", "symbolic-ref", "-q", "HEAD"],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if head != expected_commit:
        raise RuntimeError("allocation candidate commit does not match the submitted commit")
    if status:
        raise RuntimeError("allocation candidate checkout is not clean")
    if symbolic.returncode == 0:
        raise RuntimeError("formal Experiment 05 runs require a detached candidate checkout")
    return {"git_commit": head, "detached": True, "clean": True}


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
    """Create the exact per-scenario config using only the permitted quorum override."""

    payload = yaml.safe_load(base_config.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise RuntimeError("Experiment 05 base config must be a YAML mapping")
    sync = payload.get("sync")
    scaling = payload.get("scaling")
    if not isinstance(sync, dict) or not isinstance(scaling, dict):
        raise RuntimeError("Experiment 05 config is missing sync or scaling")
    if scaling.get("enabled") is not False:
        raise RuntimeError("Experiment 05 disables scheduler-driven scaling")
    if SCENARIOS[scenario_name].requires_fixed_quorum:
        sync["quorum_max"] = sync["quorum_min"]
    content = yaml.safe_dump(payload, sort_keys=False).encode("utf-8")
    from fs_diloco.storage.atomic_io import publish_create_only_bytes

    publish_create_only_bytes(target, content)
    return target


def _initialize_run(
    config_path: Path,
    *,
    project_root: Path,
    run_id: str,
    run_root: Path,
    harness_root: Path,
    pbs_job_id: str,
) -> Path:
    """Initialize a run and publish its exact submitted bootstrap requests."""

    from fs_diloco.core.config import resolve_config
    from fs_diloco.runtime.pbs_scheduler import normalize_job_id
    from fs_diloco.storage.authority import LaunchAuthority
    from fs_diloco.storage.paths import RunPaths
    from fs_diloco.tools.init_run import initialize_run

    resolved = resolve_config(
        config_path,
        run_id=run_id,
        shared_root=str(run_root),
        project_root=project_root,
    )
    initialize_run(resolved)
    config = resolved.config
    parent_job_id = normalize_job_id(pbs_job_id)
    paths = RunPaths(run_root)
    requests: list[dict[str, Any]] = []
    with LaunchAuthority(
        paths.sqlite_db,
        busy_timeout_ms=config.leader.business_busy_timeout_ms,
    ) as launches:
        for stream_id in range(LEARNER_COUNT):
            request_id = str(uuid.uuid4())
            planned = launches.create_bootstrap_launch(
                stream_id=stream_id,
                request_id=request_id,
                deadline=time.time() + config.scaling.launch_request_ttl_seconds,
            )
            submitting = launches.advance_pending_launch(
                stream_id=stream_id,
                expected_source="bootstrap",
                request_id=request_id,
                revision=int(planned.pending_launch_revision),
                current_state="planned",
                target_state="submitting",
                pbs_job_id=None,
                observed_at=time.time(),
            )
            launches.advance_pending_launch(
                stream_id=stream_id,
                expected_source="bootstrap",
                request_id=request_id,
                revision=int(submitting.pending_launch_revision),
                current_state="submitting",
                target_state="submitted",
                pbs_job_id=parent_job_id,
                observed_at=time.time(),
            )
            requests.append({"stream_id": stream_id, "request_id": request_id})
    publish_immutable_json(
        harness_root / "bootstrap_requests.json",
        {
            "kind": "bootstrap_request_manifest",
            "run_id": run_id,
            "pbs_job_id": parent_job_id,
            "publisher": "allocation_runner",
            "publisher_hostname": socket.gethostname(),
            "publisher_pid": os.getpid(),
            "requests": requests,
            "observed_at": time.time(),
        },
    )
    return run_root / "config.yaml"


def _mpi_command(
    args: argparse.Namespace,
    *,
    nodefile: Path,
    harness_root: Path,
) -> list[str]:
    """Construct one rank-per-node MPI launch with explicit environment values."""

    environment = {
        "PROJECT_ROOT": str(args.project_root.resolve()),
        "PYTHON_BIN": str(args.python_bin.absolute()),
        "RUN_ID": str(args.run_id),
        "RUN_ROOT": str(args.run_root.resolve()),
        "LOG_ROOT": str(args.log_root.resolve()),
        "HARNESS_ROOT": str(harness_root.resolve()),
        "SCENARIO": str(args.scenario),
        "PBS_JOBID": os.environ["PBS_JOBID"],
        "CC": "/bin/gcc",
        "TOKENIZERS_PARALLELISM": "false",
        "PYTHONDONTWRITEBYTECODE": "1",
        "HF_HOME": os.environ.get("HF_HOME", ""),
        "HF_DATASETS_CACHE": os.environ.get("HF_DATASETS_CACHE", ""),
        "HF_HUB_CACHE": os.environ.get("HF_HUB_CACHE", ""),
    }
    return [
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
        "--run-root",
        str(args.run_root.resolve()),
        "--log-root",
        str(args.log_root.resolve()),
        "--harness-root",
        str(harness_root.resolve()),
        "--run-id",
        str(args.run_id),
        "--scenario",
        str(args.scenario),
        "--timeout-seconds",
        str(args.timeout_seconds),
    ]


def _prepare_harness_directories(harness_root: Path) -> None:
    """Durably create every parent used by fixed-topology harness publishers."""

    from fs_diloco.storage.atomic_io import ensure_durable_directory_chain

    directories = [
        harness_root / "barrier" / "arrivals",
        harness_root / "barrier" / "observations",
        harness_root / "ranks",
        harness_root / "timeline",
    ]
    directories.extend(
        harness_root / "actors" / f"rank_{rank:03d}" / label
        for rank in range(LEARNER_COUNT)
        for label in ("learner_bootstrap", "learner_replacement")
    )
    directories.extend(
        harness_root / "actors" / f"rank_{SYNCER_RANK:03d}" / label
        for label in ("syncer_primary", "syncer_successor", "syncer_candidate")
    )
    for directory in directories:
        ensure_durable_directory_chain(directory, durable_ancestor=harness_root)


def run_allocation(args: argparse.Namespace) -> dict[str, Any]:
    """Run one scenario inside the allocation and return its structured evidence."""

    pbs_job_id = os.environ.get("PBS_JOBID")
    nodefile_value = os.environ.get("PBS_NODEFILE")
    if not pbs_job_id or not nodefile_value:
        raise RuntimeError("allocation runner requires PBS_JOBID and PBS_NODEFILE")
    if args.timeout_seconds <= 0.0:
        raise ValueError("timeout-seconds must be positive")
    project_root = args.project_root.resolve()
    source = _source_provenance(project_root, str(args.candidate_commit))
    run_root = args.run_root.resolve()
    log_root = args.log_root.resolve()
    evidence_output = args.evidence_output.resolve()
    for path in (run_root, log_root, evidence_output):
        if path.exists():
            raise FileExistsError(f"allocation output is create-only: {path}")
    log_root.mkdir(parents=True)
    harness_root = log_root / "harness"
    from fs_diloco.storage.atomic_io import ensure_durable_directory_chain

    ensure_durable_directory_chain(harness_root, durable_ancestor=log_root)
    _prepare_harness_directories(harness_root)
    hosts = _pbs_hosts(Path(nodefile_value))
    allocation_manifest = harness_root / "allocation.json"
    publish_immutable_json(
        allocation_manifest,
        {
            "kind": "allocation_manifest",
            "experiment": "experiment05",
            "scenario": str(args.scenario),
            "run_id": str(args.run_id),
            "source": source,
            "pbs_job_id": pbs_job_id,
            "parent_hostname": socket.gethostname(),
            "parent_pid": os.getpid(),
            "hosts": list(hosts),
            "world_size": WORLD_SIZE,
            "rank_mapping": {
                "learner_ranks": list(range(LEARNER_COUNT)),
                "syncer_rank": SYNCER_RANK,
            },
            "created_at": time.time(),
        },
    )
    scenario_config = _materialize_scenario_config(
        args.base_config.resolve(),
        log_root / "scenario_config.yaml",
        str(args.scenario),
    )
    _initialize_run(
        scenario_config,
        project_root=project_root,
        run_id=str(args.run_id),
        run_root=run_root,
        harness_root=harness_root,
        pbs_job_id=pbs_job_id,
    )
    command = _mpi_command(
        args,
        nodefile=Path(nodefile_value),
        harness_root=harness_root,
    )
    publish_immutable_json(
        harness_root / "mpi_command.json",
        {
            "kind": "mpi_command",
            "run_id": str(args.run_id),
            "pbs_job_id": pbs_job_id,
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
    if _source_provenance(project_root, str(args.candidate_commit)) != source:
        raise RuntimeError("candidate provenance changed during the formal scenario")
    return build_evidence(
        run_root=run_root,
        harness_root=harness_root,
        scenario_name=str(args.scenario),
        evidence_output=evidence_output,
        allocation_manifest=allocation_manifest,
        scenario_config=scenario_config,
        mpirun_returncode=completed.returncode,
    )


def main() -> None:
    """Execute one allocation and publish a bounded failure record on abort."""

    args = _arguments()
    try:
        run_allocation(args)
    except BaseException as exc:
        output = args.evidence_output.resolve()
        if not output.exists():
            build_failure_evidence(
                output=output,
                scenario_name=str(args.scenario),
                run_id=str(args.run_id),
                error=exc,
            )
        raise


if __name__ == "__main__":
    main()
