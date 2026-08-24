#!/usr/bin/env python3
"""Keep one MPI rank resident while managing its Experiment 05 actor children."""

from __future__ import annotations

import argparse
import hashlib
import os
import secrets
import signal
import socket
import sqlite3
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, IO

from harness_io import (
    canonical_json_sha256,
    publish_immutable_json,
    read_immutable_json,
    sleep_until_wall_time,
    wait_until,
)
from scenarios import (
    DUAL_SYNCER_OBSERVATION_SECONDS,
    DUAL_SYNCER_START_DELAY_SECONDS,
    LEARNER_COUNT,
    LEARNER_FAILURE_DELAY_SECONDS,
    SCENARIOS,
    SYNCER_FAILURE_MINIMUM_SECONDS,
    SYNCER_RANK,
    SYNCER_RESTART_DELAY_SECONDS,
    WORLD_SIZE,
)

BARRIER_TIMEOUT_SECONDS = 120.0
AUTHORITY_TIMEOUT_SECONDS = 120.0


@dataclass
class ActorChild:
    """Track one actor process group owned solely by the current rank wrapper."""

    label: str  # Unique actor label within this rank.
    role: str  # Learner or Syncer role recorded in lifecycle evidence.
    command: tuple[str, ...]  # Exact direct Python actor command, never qsub.
    process: subprocess.Popen[bytes]  # Child process started as a private session leader.
    pgid: int  # Private actor process group eligible for targeted cleanup.
    started_at: float  # Wall time recorded immediately after process creation.
    log_handle: IO[bytes]  # Wrapper-owned output stream closed after child wait.
    exit_receipt: dict[str, Any] | None = field(default=None)  # Published wait evidence.


@dataclass(frozen=True)
class RankContext:
    """Bundle immutable allocation, run, rank, and evidence identities."""

    project_root: Path  # Candidate source root used by every direct actor command.
    python_bin: Path  # Exact interpreter used by wrappers and actor children.
    config: Path  # Immutable resolved run configuration.
    run_root: Path  # Logical Full Protocol run root.
    log_root: Path  # Allocation-owned actor and wrapper logs.
    harness_root: Path  # Allocation-owned immutable harness evidence tree.
    descriptor_sha256: str  # Run descriptor identity inherited by all actors.
    run_id: str  # Logical run identity shared by receipts and authority.
    scenario_name: str  # One of the seven exact Experiment 05 scenarios.
    pbs_job_id: str  # Actual shared PBS allocation identity.
    rank: int  # Global MPI rank in the fixed world of nine.
    hostname: str  # Current node identity bound to the rank arrival receipt.
    wrapper_capability: str  # One-time secret committed before any actor starts.
    deadline: float  # Monotonic wrapper deadline preserving cleanup margin.

    @property
    def receipt_directory(self) -> Path:
        """Return the production directory consumed by an opted-in Syncer."""

        return self.run_root / "control" / "allocation_local_sigkill_receipts"

    @property
    def wrapper_manifest_path(self) -> Path:
        """Return the immutable pre-actor wrapper capability manifest path."""

        return self.run_root / "control" / "allocation_local_wrapper_manifest.json"


def _arguments() -> argparse.Namespace:
    """Parse the exact allocation-owned rank wrapper command line."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--python-bin", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--log-root", type=Path, required=True)
    parser.add_argument("--harness-root", type=Path, required=True)
    parser.add_argument("--descriptor-sha256", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--scenario", choices=tuple(SCENARIOS), required=True)
    parser.add_argument("--timeout-seconds", type=float, required=True)
    return parser.parse_args()


def _context(args: argparse.Namespace) -> RankContext:
    """Validate MPI and PBS identity before publishing rank-owned evidence."""

    rank = int(os.environ.get("OMPI_COMM_WORLD_RANK", "-1"))
    world_size = int(os.environ.get("OMPI_COMM_WORLD_SIZE", "-1"))
    local_size = int(os.environ.get("OMPI_COMM_WORLD_LOCAL_SIZE", "-1"))
    pbs_job_id = os.environ.get("PBS_JOBID", "")
    if world_size != WORLD_SIZE or not 0 <= rank < WORLD_SIZE:
        raise RuntimeError("rank wrapper requires the exact nine-rank MPI world")
    if local_size != 1:
        raise RuntimeError("rank wrapper requires exactly one MPI rank per node")
    if not pbs_job_id:
        raise RuntimeError("rank wrapper requires the allocation PBS_JOBID")
    if args.timeout_seconds <= 0.0:
        raise ValueError("timeout-seconds must be positive")
    return RankContext(
        project_root=args.project_root.resolve(),
        python_bin=args.python_bin.absolute(),
        config=args.config.resolve(),
        run_root=args.run_root.resolve(),
        log_root=args.log_root.resolve(),
        harness_root=args.harness_root.resolve(),
        descriptor_sha256=str(args.descriptor_sha256),
        run_id=str(args.run_id),
        scenario_name=str(args.scenario),
        pbs_job_id=pbs_job_id,
        rank=rank,
        hostname=socket.gethostname(),
        wrapper_capability=secrets.token_hex(32),
        deadline=time.monotonic() + float(args.timeout_seconds),
    )


def _remaining_deadline(context: RankContext, maximum_seconds: float) -> float:
    """Return a bounded monotonic deadline that never exceeds the wrapper lifetime."""

    return min(context.deadline, time.monotonic() + maximum_seconds)


def _authority_rows(
    context: RankContext,
    query: str,
    parameters: tuple[Any, ...] = (),
) -> tuple[dict[str, Any], ...]:
    """Read authority rows through a query-only SQLite connection."""

    database = context.run_root / "control" / "syncer_metadata.sqlite3"
    connection = sqlite3.connect(
        f"{database.resolve().as_uri()}?mode=ro",
        uri=True,
        timeout=5.0,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only=ON")
    try:
        return tuple(dict(row) for row in connection.execute(query, parameters).fetchall())
    finally:
        connection.close()


def _wait_for_admitted_instance(context: RankContext, actor: ActorChild) -> dict[str, Any]:
    """Wait until authority admits the exact running Learner PID on this rank and allocation."""

    def probe() -> dict[str, Any] | None:
        """Return the sole matching admitted row once it becomes durable."""

        if actor.process.poll() is not None:
            raise RuntimeError("Learner exited before its admitted instance became observable")
        rows = _authority_rows(
            context,
            """
            SELECT * FROM learner_instances
            WHERE pid=? AND hostname=? AND pbs_job_id=? AND status='admitted'
            """,
            (actor.process.pid, context.hostname, context.pbs_job_id),
        )
        if len(rows) > 1:
            raise RuntimeError("Learner PID maps to multiple admitted instances")
        return None if not rows else rows[0]

    return wait_until(
        probe,
        deadline=_remaining_deadline(context, AUTHORITY_TIMEOUT_SECONDS),
        description=f"admitted instance for {actor.label}",
    )


def _syncer_epoch(context: RankContext, actor: ActorChild) -> dict[str, Any] | None:
    """Return the Syncer epoch whose authority PID exactly matches one child."""

    rows = _authority_rows(
        context,
        """
        SELECT * FROM syncer_epochs
        WHERE pid=? AND hostname=? AND pbs_job_id=? ORDER BY epoch DESC
        """,
        (actor.process.pid, context.hostname, context.pbs_job_id),
    )
    if len(rows) > 1:
        raise RuntimeError("one Syncer child unexpectedly owns multiple authority epochs")
    return None if not rows else rows[0]


def _wait_for_current_syncer(context: RankContext, actor: ActorChild) -> dict[str, Any]:
    """Wait until the exact child PID owns the active leader row in this allocation."""

    def probe() -> dict[str, Any] | None:
        """Return the current leader row only when this Syncer child owns it."""

        if actor.process.poll() is not None:
            raise RuntimeError("Syncer exited before acquiring authority")
        rows = _authority_rows(
            context,
            """
            SELECT * FROM syncer_leader
            WHERE singleton=1 AND state='active' AND pid=? AND hostname=? AND pbs_job_id=?
            """,
            (actor.process.pid, context.hostname, context.pbs_job_id),
        )
        return None if not rows else rows[0]

    return wait_until(
        probe,
        deadline=_remaining_deadline(context, AUTHORITY_TIMEOUT_SECONDS),
        description=f"authority ownership for {actor.label}",
    )


def _latest_global_version(context: RankContext) -> int | None:
    """Return the latest committed global version without mutating authority."""

    rows = _authority_rows(context, "SELECT MAX(version) AS version FROM global_versions")
    value = rows[0]["version"]
    return None if value is None else int(value)


def _barrier(context: RankContext) -> dict[str, Any]:
    """Publish one arrival and wait for rank 8 to release all nine unique hosts."""

    arrivals = context.harness_root / "barrier" / "arrivals"
    arrival_path = arrivals / f"rank_{context.rank:03d}.json"
    publish_immutable_json(
        arrival_path,
        {
            "kind": "rank_arrival",
            "run_id": context.run_id,
            "descriptor_sha256": context.descriptor_sha256,
            "pbs_job_id": context.pbs_job_id,
            "rank": context.rank,
            "hostname": context.hostname,
            "wrapper_pid": os.getpid(),
            "wrapper_capability_sha256": hashlib.sha256(
                context.wrapper_capability.encode("ascii")
            ).hexdigest(),
            "arrived_at": time.time(),
        },
    )
    release_path = context.harness_root / "barrier" / "release.json"
    if context.rank == SYNCER_RANK:

        def collect() -> list[dict[str, Any]] | None:
            """Read all nine immutable arrivals once every canonical path exists."""

            paths = [arrivals / f"rank_{rank:03d}.json" for rank in range(WORLD_SIZE)]
            if not all(path.is_file() for path in paths):
                return None
            return [read_immutable_json(path) for path in paths]

        observed = wait_until(
            collect,
            deadline=_remaining_deadline(context, BARRIER_TIMEOUT_SECONDS),
            description="all nine rank arrivals",
        )
        ranks = {int(item["rank"]) for item in observed}
        hosts = {str(item["hostname"]) for item in observed}
        jobs = {str(item["pbs_job_id"]) for item in observed}
        descriptors = {str(item["descriptor_sha256"]) for item in observed}
        runs = {str(item["run_id"]) for item in observed}
        if (
            ranks != set(range(WORLD_SIZE))
            or len(hosts) != WORLD_SIZE
            or jobs != {context.pbs_job_id}
            or descriptors != {context.descriptor_sha256}
            or runs != {context.run_id}
        ):
            raise RuntimeError("rank arrivals do not prove the exact nine-node allocation")
        released_at = time.time()
        publish_immutable_json(
            context.wrapper_manifest_path,
            {
                "kind": "allocation_local_wrapper_manifest",
                "run_id": context.run_id,
                "descriptor_sha256": context.descriptor_sha256,
                "pbs_job_id": context.pbs_job_id,
                "participants": [
                    {
                        "rank": int(item["rank"]),
                        "hostname": str(item["hostname"]),
                        "wrapper_pid": int(item["wrapper_pid"]),
                        "wrapper_capability_sha256": str(item["wrapper_capability_sha256"]),
                    }
                    for item in sorted(observed, key=lambda value: int(value["rank"]))
                ],
                "created_at": released_at,
            },
        )
        publish_immutable_json(
            release_path,
            {
                "kind": "rank_barrier_release",
                "run_id": context.run_id,
                "descriptor_sha256": context.descriptor_sha256,
                "pbs_job_id": context.pbs_job_id,
                "participants": [
                    {
                        "rank": int(item["rank"]),
                        "hostname": str(item["hostname"]),
                        "arrived_at": float(item["arrived_at"]),
                    }
                    for item in sorted(observed, key=lambda value: int(value["rank"]))
                ],
                "released_at": released_at,
                "scenario_time_origin": released_at,
            },
        )
    release = wait_until(
        lambda: read_immutable_json(release_path) if release_path.is_file() else None,
        deadline=_remaining_deadline(context, BARRIER_TIMEOUT_SECONDS),
        description="nine-rank barrier release",
    )
    if (
        release.get("run_id") != context.run_id
        or release.get("pbs_job_id") != context.pbs_job_id
        or release.get("descriptor_sha256") != context.descriptor_sha256
        or {int(item["rank"]) for item in release.get("participants", [])} != set(range(WORLD_SIZE))
    ):
        raise RuntimeError("barrier release identity is invalid")
    publish_immutable_json(
        context.harness_root / "barrier" / "observations" / f"rank_{context.rank:03d}.json",
        {
            "kind": "rank_barrier_observation",
            "run_id": context.run_id,
            "descriptor_sha256": context.descriptor_sha256,
            "pbs_job_id": context.pbs_job_id,
            "rank": context.rank,
            "hostname": context.hostname,
            "wrapper_pid": os.getpid(),
            "released_at": float(release["released_at"]),
            "observed_at": time.time(),
        },
    )
    return release


def _actor_environment(context: RankContext) -> dict[str, str]:
    """Build the exact inherited environment for direct actor children."""

    environment = os.environ.copy()
    environment.update(
        {
            "CUDA_VISIBLE_DEVICES": "0",
            "OMP_NUM_THREADS": environment.get("OMP_NUM_THREADS", "8"),
            "FS_DILOCO_EXPECTED_DESCRIPTOR_SHA256": context.descriptor_sha256,
            "TOKENIZERS_PARALLELISM": "false",
        }
    )
    return environment


def _start_actor(
    context: RankContext,
    *,
    label: str,
    role: str,
    command: list[str],
) -> ActorChild:
    """Start one direct actor as a private session and publish its process-group identity."""

    if any(token in {"qsub", "qdel"} for token in command):
        raise RuntimeError("actor commands cannot invoke PBS control operations")
    log_path = context.log_root / f"rank_{context.rank:03d}_{label}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_handle = log_path.open("xb")
    try:
        process = subprocess.Popen(
            command,
            cwd=context.project_root,
            env=_actor_environment(context),
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    except BaseException:
        log_handle.close()
        raise
    pgid = os.getpgid(process.pid)
    if pgid != process.pid:
        process.kill()
        process.wait()
        log_handle.close()
        raise RuntimeError("actor child did not become its private process-group leader")
    started_at = time.time()
    actor = ActorChild(
        label=label,
        role=role,
        command=tuple(command),
        process=process,
        pgid=pgid,
        started_at=started_at,
        log_handle=log_handle,
    )
    publish_immutable_json(
        context.harness_root / "actors" / f"rank_{context.rank:03d}" / label / "start.json",
        {
            "kind": "actor_start",
            "run_id": context.run_id,
            "descriptor_sha256": context.descriptor_sha256,
            "pbs_job_id": context.pbs_job_id,
            "rank": context.rank,
            "hostname": context.hostname,
            "role": role,
            "label": label,
            "wrapper_pid": os.getpid(),
            "child_pid": process.pid,
            "child_pgid": pgid,
            "started_at": started_at,
            "command": command,
        },
    )
    return actor


def _ensure_process_group_gone(pgid: int) -> tuple[bool, bool]:
    """Kill surviving descendants in one recorded actor group and prove the group disappeared."""

    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return True, False
    os.killpg(pgid, signal.SIGKILL)
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        try:
            os.killpg(pgid, 0)
        except ProcessLookupError:
            return True, True
        time.sleep(0.05)
    return False, True


def _wait_actor(context: RankContext, actor: ActorChild) -> dict[str, Any]:
    """Wait and publish one immutable child-exit receipt, preserving signal status."""

    if actor.exit_receipt is not None:
        return actor.exit_receipt
    remaining = max(0.0, context.deadline - time.monotonic())
    try:
        returncode = actor.process.wait(timeout=remaining)
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError(f"actor did not exit before wrapper deadline: {actor.label}") from exc
    finally:
        if actor.process.poll() is not None and not actor.log_handle.closed:
            actor.log_handle.close()
    process_group_gone, post_wait_group_cleanup = _ensure_process_group_gone(actor.pgid)
    authority_epoch = _syncer_epoch(context, actor) if actor.role == "syncer" else None
    payload = {
        "kind": "actor_child_exit",
        "run_id": context.run_id,
        "descriptor_sha256": context.descriptor_sha256,
        "pbs_job_id": context.pbs_job_id,
        "rank": context.rank,
        "hostname": context.hostname,
        "role": actor.role,
        "label": actor.label,
        "wrapper_pid": os.getpid(),
        "child_pid": actor.process.pid,
        "child_pgid": actor.pgid,
        "started_at": actor.started_at,
        "observed_at": time.time(),
        "wait_returncode": returncode,
        "exit_code": returncode if returncode >= 0 else None,
        "termination_signal": -returncode if returncode < 0 else None,
        "process_group_gone": process_group_gone,
        "post_wait_group_cleanup": post_wait_group_cleanup,
        "authority_epoch": (
            None
            if authority_epoch is None
            else {
                "epoch": int(authority_epoch["epoch"]),
                "owner_id": str(authority_epoch["owner_id"]),
                "hostname": str(authority_epoch["hostname"]),
                "pid": int(authority_epoch["pid"]),
            }
        ),
    }
    actor.exit_receipt = publish_immutable_json(
        context.harness_root / "actors" / f"rank_{context.rank:03d}" / actor.label / "exit.json",
        payload,
    )
    if not process_group_gone:
        raise RuntimeError(f"actor process group survived child wait: {actor.label}")
    return actor.exit_receipt


def _sigkill_actor(context: RankContext, actor: ActorChild) -> tuple[float, dict[str, Any]]:
    """SIGKILL only a recorded actor process group and return its observed wait receipt."""

    if actor.process.poll() is not None:
        raise RuntimeError(f"actor exited before expected fault injection: {actor.label}")
    requested_at = time.time()
    os.killpg(actor.pgid, signal.SIGKILL)
    exit_receipt = _wait_actor(context, actor)
    if exit_receipt["termination_signal"] != int(signal.SIGKILL):
        raise RuntimeError("actor did not terminate from the requested SIGKILL")
    return requested_at, exit_receipt


def _learner_command(
    context: RankContext,
    *,
    bootstrap_slot: int | None = None,
    launch_request_id: str | None = None,
    stream_id: int | None = None,
    replace_instance_id: str | None = None,
) -> list[str]:
    """Construct one direct Learner command using exactly one admission source."""

    command = [
        str(context.python_bin),
        "-m",
        "fs_diloco.learner",
        "--config",
        str(context.config),
        "--shared-root",
        str(context.run_root),
    ]
    if bootstrap_slot is not None:
        command.extend(("--bootstrap-slot", str(bootstrap_slot)))
    else:
        if launch_request_id is None or stream_id is None or replace_instance_id is None:
            raise ValueError("replacement command requires all launch authorization fields")
        command.extend(
            (
                "--launch-request-id",
                launch_request_id,
                "--stream-id",
                str(stream_id),
                "--replace-instance-id",
                replace_instance_id,
            )
        )
    return command


def _syncer_command(context: RankContext) -> list[str]:
    """Construct one opted-in direct Syncer command with no scheduler adapter."""

    return [
        str(context.python_bin),
        "-m",
        "fs_diloco.syncer",
        "--config",
        str(context.config),
        "--shared-root",
        str(context.run_root),
        "--allocation-local-sigkill-receipt-dir",
        str(context.receipt_directory),
    ]


def _authorize_killed_learner(
    context: RankContext,
    actor: ActorChild,
    instance: dict[str, Any],
) -> dict[str, Any]:
    """Publish the confirmed SIGKILL receipt and await its fenced durable launch row."""

    requested_at, child_exit = _sigkill_actor(context, actor)
    payload = {
        "run_id": context.run_id,
        "descriptor_sha256": context.descriptor_sha256,
        "pbs_job_id": context.pbs_job_id,
        "rank": context.rank,
        "hostname": context.hostname,
        "wrapper_pid": os.getpid(),
        "wrapper_capability": context.wrapper_capability,
        "actor_role": "learner",
        "child_pid": actor.process.pid,
        "instance_id": str(instance["instance_id"]),
        "stream_id": int(instance["stream_id"]),
        "termination_signal": int(signal.SIGKILL),
        "signal_requested_at": requested_at,
        "signal_observed_at": float(child_exit["observed_at"]),
    }
    digest = canonical_json_sha256(payload)
    receipt_path = context.receipt_directory / f"{digest}.json"
    receipt = publish_immutable_json(receipt_path, payload)
    if receipt["content_sha256"] != digest:
        raise RuntimeError("published termination receipt digest changed")
    request_id = f"allocation-local-{digest}"

    def probe() -> dict[str, Any] | None:
        """Return the exact durable launch only after the old owner is non-current."""

        launches = _authority_rows(
            context,
            "SELECT * FROM launch_requests WHERE request_id=?",
            (request_id,),
        )
        old_rows = _authority_rows(
            context,
            "SELECT * FROM learner_instances WHERE instance_id=?",
            (instance["instance_id"],),
        )
        if not launches:
            return None
        if len(launches) != 1 or len(old_rows) != 1:
            raise RuntimeError("replacement authorization identity is ambiguous")
        launch = launches[0]
        old = old_rows[0]
        if (
            old["status"] != "expired"
            or old["status_reason"] != "allocation_local_sigkill"
            or launch["authorization_source"] != "allocation_local_sigkill"
            or launch["termination_receipt_sha256"] != digest
            or launch["state"] != "submitted"
            or launch["pbs_job_id"] != context.pbs_job_id
            or int(launch["stream_id"]) != int(instance["stream_id"])
            or launch["replace_instance_id"] != instance["instance_id"]
            or launch["authorized_placement_id"] != instance["placement_id"]
        ):
            raise RuntimeError("replacement authorization durable fields do not match")
        return launch

    return wait_until(
        probe,
        deadline=_remaining_deadline(context, AUTHORITY_TIMEOUT_SECONDS),
        description="allocation-local replacement authorization",
    )


def _run_learner_rank(context: RankContext, origin: float, actors: list[ActorChild]) -> None:
    """Run one scheduled Learner and, for fault ranks, its authorized replacement."""

    scenario = SCENARIOS[context.scenario_name]
    sleep_until_wall_time(origin + scenario.learner_delays[context.rank])
    actor = _start_actor(
        context,
        label="learner_bootstrap",
        role="learner",
        command=_learner_command(context, bootstrap_slot=context.rank),
    )
    actors.append(actor)
    if scenario.learner_fault_rank == context.rank:
        sleep_until_wall_time(origin + LEARNER_FAILURE_DELAY_SECONDS)
        instance = _wait_for_admitted_instance(context, actor)
        launch = _authorize_killed_learner(context, actor, instance)
        replacement = _start_actor(
            context,
            label="learner_replacement",
            role="learner",
            command=_learner_command(
                context,
                launch_request_id=str(launch["request_id"]),
                stream_id=int(launch["stream_id"]),
                replace_instance_id=str(launch["replace_instance_id"]),
            ),
        )
        actors.append(replacement)
        replacement_instance = _wait_for_admitted_instance(context, replacement)
        if (
            replacement_instance["placement_id"] != instance["placement_id"]
            or replacement_instance["hostname"] != instance["hostname"]
            or replacement_instance["pbs_job_id"] != context.pbs_job_id
            or replacement_instance["launch_request_id"] != launch["request_id"]
        ):
            raise RuntimeError("replacement did not preserve allocation-local placement")
        exit_receipt = _wait_actor(context, replacement)
    else:
        exit_receipt = _wait_actor(context, actor)
    if exit_receipt["exit_code"] != 0:
        raise RuntimeError("final Learner incarnation did not drain with exit code zero")


def _run_syncer_rank(context: RankContext, origin: float, actors: list[ActorChild]) -> None:
    """Run the primary and any successor or candidate Syncer on fixed rank 8."""

    scenario = SCENARIOS[context.scenario_name]
    primary = _start_actor(
        context,
        label="syncer_primary",
        role="syncer",
        command=_syncer_command(context),
    )
    actors.append(primary)
    if context.scenario_name == "stagger_3_3_2":
        sleep_until_wall_time(origin + 29.0)
        publish_immutable_json(
            context.harness_root / "timeline" / "pre_quorum.json",
            {
                "kind": "pre_quorum_observation",
                "run_id": context.run_id,
                "pbs_job_id": context.pbs_job_id,
                "observed_at": time.time(),
                "global_version": _latest_global_version(context),
            },
        )
    final_syncer = primary
    if scenario.syncer_fault == "restart":
        sleep_until_wall_time(origin + SYNCER_FAILURE_MINIMUM_SECONDS)
        owner = _wait_for_current_syncer(context, primary)
        requested_at, primary_exit = _sigkill_actor(context, primary)
        observed_at = float(primary_exit["observed_at"])
        publish_immutable_json(
            context.harness_root / "timeline" / "syncer_restart.json",
            {
                "kind": "syncer_restart_timeline",
                "run_id": context.run_id,
                "pbs_job_id": context.pbs_job_id,
                "scenario_time_origin": origin,
                "authority_owner_id": str(owner["owner_id"]),
                "primary_pid": primary.process.pid,
                "signal_requested_at": requested_at,
                "signal_observed_at": observed_at,
                "successor_not_before": observed_at + SYNCER_RESTART_DELAY_SECONDS,
            },
        )
        sleep_until_wall_time(observed_at + SYNCER_RESTART_DELAY_SECONDS)
        final_syncer = _start_actor(
            context,
            label="syncer_successor",
            role="syncer",
            command=_syncer_command(context),
        )
        actors.append(final_syncer)
    elif scenario.syncer_fault == "dual":
        sleep_until_wall_time(origin + DUAL_SYNCER_START_DELAY_SECONDS)
        candidate = _start_actor(
            context,
            label="syncer_candidate",
            role="syncer",
            command=_syncer_command(context),
        )
        actors.append(candidate)
        if candidate.process.poll() is not None:
            raise RuntimeError("candidate Syncer was not running at overlap start")
        overlap_started_at = time.time()
        sleep_until_wall_time(overlap_started_at + DUAL_SYNCER_OBSERVATION_SECONDS)
        if candidate.process.poll() is not None:
            raise RuntimeError("candidate Syncer exited during overlap observation")
        owner = _wait_for_current_syncer(context, primary)
        requested_at, primary_exit = _sigkill_actor(context, primary)
        publish_immutable_json(
            context.harness_root / "timeline" / "dual_syncer.json",
            {
                "kind": "dual_syncer_timeline",
                "run_id": context.run_id,
                "pbs_job_id": context.pbs_job_id,
                "scenario_time_origin": origin,
                "candidate_pid": candidate.process.pid,
                "candidate_started_at": candidate.started_at,
                "candidate_running_confirmed_at": overlap_started_at,
                "overlap_observed_seconds": float(primary_exit["observed_at"]) - overlap_started_at,
                "primary_owner_id": str(owner["owner_id"]),
                "primary_pid": primary.process.pid,
                "primary_signal_requested_at": requested_at,
                "primary_signal_observed_at": float(primary_exit["observed_at"]),
            },
        )
        final_syncer = candidate
    _wait_actor(context, final_syncer)


def _cleanup_owned_actors(context: RankContext, actors: list[ActorChild]) -> None:
    """Reap only child process groups recorded by this rank in the current allocation."""

    for actor in reversed(actors):
        if actor.process.poll() is None:
            try:
                os.killpg(actor.pgid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                actor.process.wait(timeout=10.0)
            except subprocess.TimeoutExpired:
                pass
        try:
            _wait_actor(context, actor)
        except (OSError, RuntimeError, TimeoutError):
            if not actor.log_handle.closed:
                actor.log_handle.close()


def _publish_rank_done(
    context: RankContext,
    *,
    status: str,
    error: BaseException | None,
    actors: list[ActorChild],
) -> None:
    """Publish the wrapper's terminal status after every owned actor has been reaped."""

    live = [actor.label for actor in actors if actor.process.poll() is None]
    publish_immutable_json(
        context.harness_root / "ranks" / f"rank_{context.rank:03d}_done.json",
        {
            "kind": "rank_done",
            "run_id": context.run_id,
            "descriptor_sha256": context.descriptor_sha256,
            "pbs_job_id": context.pbs_job_id,
            "rank": context.rank,
            "hostname": context.hostname,
            "wrapper_pid": os.getpid(),
            "status": status,
            "error_type": None if error is None else type(error).__name__,
            "error": None if error is None else str(error)[:512],
            "actor_labels": [actor.label for actor in actors],
            "live_actor_labels": live,
            "finished_at": time.time(),
        },
    )


def main() -> None:
    """Participate in the barrier, manage one rank's actors, and remain alive through cleanup."""

    args = _arguments()
    context = _context(args)
    context.harness_root.mkdir(parents=True, exist_ok=True)
    context.log_root.mkdir(parents=True, exist_ok=True)
    actors: list[ActorChild] = []
    error: BaseException | None = None
    try:
        release = _barrier(context)
        origin = float(release["scenario_time_origin"])
        if context.rank < LEARNER_COUNT:
            _run_learner_rank(context, origin, actors)
        elif context.rank == SYNCER_RANK:
            _run_syncer_rank(context, origin, actors)
        else:
            raise RuntimeError("rank is outside the fixed Experiment 05 topology")
    except BaseException as exc:
        error = exc
    finally:
        _cleanup_owned_actors(context, actors)
        _publish_rank_done(
            context,
            status="ok" if error is None else "error",
            error=error,
            actors=actors,
        )
    # Rank wrappers deliberately return zero after durable error publication so
    # MPI can retain every rank until allocation-wide evidence is assembled.


if __name__ == "__main__":
    main()
