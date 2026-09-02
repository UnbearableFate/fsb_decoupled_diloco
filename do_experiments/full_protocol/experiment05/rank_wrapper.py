#!/usr/bin/env python3
"""Keep one MPI rank resident while managing its Experiment 05 actor children."""

from __future__ import annotations

import argparse
import os
import signal
import socket
import subprocess
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, IO

from harness_io import (
    publish_immutable_json,
    read_immutable_json,
    sleep_until_wall_time,
    wait_until,
)
from scenarios import (
    BATCH_DELAY_SECONDS,
    DUAL_SYNCER_OBSERVATION_SECONDS,
    DUAL_SYNCER_START_DELAY_SECONDS,
    LEARNER_COUNT,
    LEARNER_FAILURE_DELAY_SECONDS,
    PRE_QUORUM_MARGIN_SECONDS,
    SCENARIOS,
    SYNCER_FAILURE_MINIMUM_SECONDS,
    SYNCER_RANK,
    SYNCER_RESTART_DELAY_SECONDS,
    WORLD_SIZE,
)

PROJECT_ROOT_HINT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT_HINT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT_HINT))

from fs_diloco.storage.allocation_local import LocalProcessEvidence  # noqa: E402
from fs_diloco.storage.authority import AnalysisAuthority  # noqa: E402

BARRIER_TIMEOUT_SECONDS = 120.0
AUTHORITY_TIMEOUT_SECONDS = 180.0


@dataclass
class ActorChild:
    """Track one actor process group owned solely by the current rank wrapper."""

    label: str  # Unique actor label within this rank.
    role: str  # Learner or Syncer role recorded in lifecycle evidence.
    command: tuple[str, ...]  # Exact direct Python command, never a PBS command.
    process: subprocess.Popen[bytes]  # Private-session actor process.
    pgid: int  # Private process group eligible for targeted cleanup.
    started_at: float  # Wall time recorded immediately after process creation.
    log_handle: IO[bytes]  # Wrapper-owned output stream closed after child wait.
    leader_owner_id: str | None = None  # Syncer owner observed for this process window.
    leader_epoch: int | None = None  # Syncer epoch observed for this process window.
    exit_receipt: dict[str, Any] | None = field(default=None)  # Published wait evidence.


@dataclass(frozen=True)
class RankContext:
    """Bundle immutable allocation, run, rank, and evidence identities."""

    project_root: Path  # Detached candidate source root.
    python_bin: Path  # Exact interpreter used by wrappers and actors.
    run_root: Path  # Logical Full Protocol final root.
    log_root: Path  # Allocation-owned actor and wrapper logs.
    harness_root: Path  # Allocation-owned create-only harness evidence.
    run_id: str  # Logical run identity shared by evidence and authority.
    scenario_name: str  # One exact Experiment 05 scenario.
    pbs_job_id: str  # Normalized parent allocation identity.
    rank: int  # Global MPI rank in the fixed world of nine.
    hostname: str  # Current node identity bound to this rank.
    placement_id: str  # Unique allocation placement for this rank.
    deadline: float  # Monotonic wrapper deadline preserving teardown margin.


class LearnerReplacementProcesses:
    """Implement allocation-local process control for one faulted Learner rank."""

    def __init__(
        self,
        context: RankContext,
        old_actor: ActorChild,
        old_learner_id: str,
        actors: list[ActorChild],
    ) -> None:
        """Bind the exact fenced owner and the wrapper-owned replacement registry."""

        self.context = context  # Allocation and command identity.
        self.old_actor = old_actor  # Process that may be killed only after fencing.
        self.old_learner_id = old_learner_id  # Authority owner expected by stop.
        self.actors = actors  # Rank-owned children requiring final reap.
        self.replacement: ActorChild | None = None  # Sole request-tagged successor.
        self.signal_requested_at: float | None = None  # Old-process kill request time.
        self.signal_observed_at: float | None = None  # Confirmed old-process exit time.

    def stop_and_confirm(self, learner_id: str) -> bool:
        """SIGKILL and reap the exact old process after the durable fence exists."""

        if learner_id != self.old_learner_id:
            raise RuntimeError("replacement controller received a different Learner owner")
        if self.old_actor.exit_receipt is None:
            requested_at, receipt = _sigkill_actor(self.context, self.old_actor)
            self.signal_requested_at = requested_at
            self.signal_observed_at = float(receipt["observed_at"])
        return self.old_actor.process.poll() is not None

    def start(self, *, request_id: str, stream_id: int) -> LocalProcessEvidence:
        """Start the sole request-tagged successor on the same allocation placement."""

        if self.replacement is not None:
            raise RuntimeError("allocation-local replacement started twice")
        self.replacement = _start_actor(
            self.context,
            label="learner_replacement",
            role="learner",
            command=_learner_command(
                self.context,
                launch_request_id=request_id,
                stream_id=stream_id,
            ),
        )
        self.actors.append(self.replacement)
        return LocalProcessEvidence("running")

    def find(self, request_id: str) -> LocalProcessEvidence:
        """Resolve the locally recorded successor without starting another process."""

        replacement = self.replacement
        if replacement is None:
            return LocalProcessEvidence("absent")
        command = replacement.command
        if request_id not in command:
            raise RuntimeError("replacement request does not match the recorded command")
        return LocalProcessEvidence("running" if replacement.process.poll() is None else "absent")


def _arguments() -> argparse.Namespace:
    """Parse the exact allocation-owned rank-wrapper command line."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--python-bin", type=Path, required=True)
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--log-root", type=Path, required=True)
    parser.add_argument("--harness-root", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--scenario", choices=tuple(SCENARIOS), required=True)
    parser.add_argument("--timeout-seconds", type=float, required=True)
    return parser.parse_args()


def _context(args: argparse.Namespace) -> RankContext:
    """Validate MPI and PBS identity before publishing rank-owned evidence."""

    rank = int(os.environ.get("OMPI_COMM_WORLD_RANK", "-1"))
    world_size = int(os.environ.get("OMPI_COMM_WORLD_SIZE", "-1"))
    local_size = int(os.environ.get("OMPI_COMM_WORLD_LOCAL_SIZE", "-1"))
    raw_pbs_job_id = os.environ.get("PBS_JOBID", "")
    if world_size != WORLD_SIZE or not 0 <= rank < WORLD_SIZE:
        raise RuntimeError("rank wrapper requires the exact nine-rank MPI world")
    if local_size != 1:
        raise RuntimeError("rank wrapper requires exactly one MPI rank per node")
    if not raw_pbs_job_id:
        raise RuntimeError("rank wrapper requires the allocation PBS_JOBID")
    if args.timeout_seconds <= 0.0:
        raise ValueError("timeout-seconds must be positive")
    project_root = args.project_root.resolve()
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))
    from fs_diloco.runtime.pbs_scheduler import normalize_job_id

    pbs_job_id = normalize_job_id(raw_pbs_job_id)
    return RankContext(
        project_root=project_root,
        python_bin=args.python_bin.absolute(),
        run_root=args.run_root.resolve(),
        log_root=args.log_root.resolve(),
        harness_root=args.harness_root.resolve(),
        run_id=str(args.run_id),
        scenario_name=str(args.scenario),
        pbs_job_id=pbs_job_id,
        rank=rank,
        hostname=socket.gethostname(),
        placement_id=f"{pbs_job_id}:rank:{rank}",
        deadline=time.monotonic() + float(args.timeout_seconds),
    )


def _remaining_deadline(context: RankContext, maximum_seconds: float) -> float:
    """Return a bounded deadline that never exceeds the wrapper lifetime."""

    return min(context.deadline, time.monotonic() + maximum_seconds)


def _analysis(context: RankContext) -> AnalysisAuthority:
    """Open the production query-only authority with the run's configured bound."""

    from fs_diloco.storage.run_initializer import load_runtime_run

    runtime = load_runtime_run(context.run_root)
    return AnalysisAuthority(
        runtime.paths.sqlite_db,
        busy_timeout_ms=runtime.config.leader.business_busy_timeout_ms,
    )


def _wait_for_active_slot(
    context: RankContext, actor: ActorChild, stream_id: int
) -> dict[str, Any]:
    """Wait until the exact rank placement owns one active durable slot."""

    with _analysis(context) as authority:

        def probe() -> dict[str, Any] | None:
            """Return the slot once registration consumes its pending request."""

            if actor.process.poll() is not None:
                raise RuntimeError("Learner exited before its active slot became observable")
            slot = authority.read_slot(stream_id)
            if (
                slot.owner_state == "active"
                and slot.current_learner_id is not None
                and slot.placement_id == context.placement_id
                and slot.pbs_job_id == context.pbs_job_id
                and slot.pending_launch_request_id is None
            ):
                return asdict(slot)
            return None

        return wait_until(
            probe,
            deadline=_remaining_deadline(context, AUTHORITY_TIMEOUT_SECONDS),
            description=f"active Learner slot {stream_id}",
        )


def _wait_for_new_leader(
    context: RankContext,
    actor: ActorChild,
    *,
    after_epoch: int,
) -> dict[str, Any]:
    """Wait for a running Syncer window to expose a fresh leader fence."""

    with _analysis(context) as authority:

        def probe() -> dict[str, Any] | None:
            """Return a new leased owner while the intended child remains running."""

            if actor.process.poll() is not None:
                raise RuntimeError("Syncer exited before acquiring a new leader fence")
            state = authority.read_run_state()
            if (
                state.leader_epoch > after_epoch
                and state.leader_owner_id is not None
                and state.leader_lease_expires_at is not None
                and state.leader_lease_expires_at > time.time()
            ):
                actor.leader_owner_id = state.leader_owner_id
                actor.leader_epoch = state.leader_epoch
                return {
                    "owner_id": state.leader_owner_id,
                    "epoch": state.leader_epoch,
                    "lease_expires_at": state.leader_lease_expires_at,
                    "observed_at": time.time(),
                }
            return None

        return wait_until(
            probe,
            deadline=_remaining_deadline(context, AUTHORITY_TIMEOUT_SECONDS),
            description=f"new leader fence for {actor.label}",
        )


def _global_version(context: RankContext) -> int:
    """Read the sole committed global version through the production reader."""

    with _analysis(context) as authority:
        return authority.read_global_model().version


def _barrier(context: RankContext) -> dict[str, Any]:
    """Publish one arrival and let rank eight release all nine unique hosts."""

    arrivals = context.harness_root / "barrier" / "arrivals"
    arrival_path = arrivals / f"rank_{context.rank:03d}.json"
    publish_immutable_json(
        arrival_path,
        {
            "kind": "rank_arrival",
            "run_id": context.run_id,
            "pbs_job_id": context.pbs_job_id,
            "rank": context.rank,
            "hostname": context.hostname,
            "wrapper_pid": os.getpid(),
            "arrived_at": time.time(),
        },
    )
    release_path = context.harness_root / "barrier" / "release.json"
    if context.rank == SYNCER_RANK:

        def collect() -> list[dict[str, Any]] | None:
            """Read every arrival once all canonical paths exist."""

            paths = [arrivals / f"rank_{rank:03d}.json" for rank in range(WORLD_SIZE)]
            if not all(path.is_file() for path in paths):
                return None
            return [read_immutable_json(path) for path in paths]

        observed = wait_until(
            collect,
            deadline=_remaining_deadline(context, BARRIER_TIMEOUT_SECONDS),
            description="all nine rank arrivals",
        )
        if (
            {int(item["rank"]) for item in observed} != set(range(WORLD_SIZE))
            or len({str(item["hostname"]) for item in observed}) != WORLD_SIZE
            or {str(item["pbs_job_id"]) for item in observed} != {context.pbs_job_id}
            or {str(item["run_id"]) for item in observed} != {context.run_id}
        ):
            raise RuntimeError("rank arrivals do not prove the exact nine-node allocation")
        released_at = time.time()
        publish_immutable_json(
            release_path,
            {
                "kind": "rank_barrier_release",
                "run_id": context.run_id,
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
        or {int(item["rank"]) for item in release.get("participants", [])} != set(range(WORLD_SIZE))
    ):
        raise RuntimeError("barrier release identity is invalid")
    publish_immutable_json(
        context.harness_root / "barrier" / "observations" / f"rank_{context.rank:03d}.json",
        {
            "kind": "rank_barrier_observation",
            "run_id": context.run_id,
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
            "TOKENIZERS_PARALLELISM": "false",
            "PYTHONDONTWRITEBYTECODE": "1",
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
    """Start one direct actor as a private session and publish its identity."""

    if any(token in {"qsub", "qdel"} for token in command):
        raise RuntimeError("actor commands cannot invoke PBS control operations")
    log_path = context.log_root / f"rank_{context.rank:03d}_{label}.log"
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
    actor = ActorChild(
        label=label,
        role=role,
        command=tuple(command),
        process=process,
        pgid=pgid,
        started_at=time.time(),
        log_handle=log_handle,
    )
    publish_immutable_json(
        context.harness_root / "actors" / f"rank_{context.rank:03d}" / label / "start.json",
        {
            "kind": "actor_start",
            "run_id": context.run_id,
            "pbs_job_id": context.pbs_job_id,
            "rank": context.rank,
            "hostname": context.hostname,
            "role": role,
            "label": label,
            "wrapper_pid": os.getpid(),
            "child_pid": process.pid,
            "child_pgid": pgid,
            "placement_id": context.placement_id if role == "learner" else None,
            "started_at": actor.started_at,
            "command": command,
        },
    )
    return actor


def _ensure_process_group_gone(pgid: int) -> tuple[bool, bool]:
    """Kill surviving descendants and prove the recorded actor group disappeared."""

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
    """Wait and publish one child-exit record while preserving signal status."""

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
    actor.exit_receipt = publish_immutable_json(
        context.harness_root / "actors" / f"rank_{context.rank:03d}" / actor.label / "exit.json",
        {
            "kind": "actor_child_exit",
            "run_id": context.run_id,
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
            "leader_owner_id": actor.leader_owner_id,
            "leader_epoch": actor.leader_epoch,
        },
    )
    if not process_group_gone:
        raise RuntimeError(f"actor process group survived child wait: {actor.label}")
    return actor.exit_receipt


def _sigkill_actor(context: RankContext, actor: ActorChild) -> tuple[float, dict[str, Any]]:
    """SIGKILL only a recorded actor group and return its observed exit record."""

    if actor.process.poll() is not None:
        raise RuntimeError(f"actor exited before expected fault injection: {actor.label}")
    requested_at = time.time()
    os.killpg(actor.pgid, signal.SIGKILL)
    exit_receipt = _wait_actor(context, actor)
    if exit_receipt["termination_signal"] != int(signal.SIGKILL):
        raise RuntimeError("actor did not terminate from the requested SIGKILL")
    return requested_at, exit_receipt


def _bootstrap_requests(context: RankContext) -> tuple[dict[str, Any], ...]:
    """Read and validate all submitted bootstrap requests through one authority query."""

    with _analysis(context) as authority:
        slots = authority.list_slots()
    if len(slots) != LEARNER_COUNT:
        raise RuntimeError("authority lacks the exact bootstrap stream set")
    requests: list[dict[str, Any]] = []
    for stream_id, slot in enumerate(slots):
        request_id = slot.pending_launch_request_id
        try:
            parsed_request = uuid.UUID(str(request_id), version=4)
        except (AttributeError, ValueError) as exc:
            raise RuntimeError(f"stream {stream_id} has an invalid bootstrap request") from exc
        if (
            slot.stream_id != stream_id
            or slot.owner_state != "vacant"
            or slot.pending_launch_source != "bootstrap"
            or slot.pending_launch_state != "submitted"
            or request_id is None
            or str(parsed_request) != request_id
            or slot.pending_pbs_job_id != context.pbs_job_id
        ):
            raise RuntimeError(f"stream {stream_id} lacks its submitted bootstrap request")
        requests.append({"stream_id": stream_id, "request_id": request_id})
    return tuple(requests)


def _bootstrap_request_from_manifest(context: RankContext) -> str | None:
    """Publish or consume the one allocation-scoped bootstrap request manifest."""

    path = context.harness_root / "bootstrap_requests.json"
    if context.rank == SYNCER_RANK:
        publish_immutable_json(
            path,
            {
                "kind": "bootstrap_request_manifest",
                "run_id": context.run_id,
                "pbs_job_id": context.pbs_job_id,
                "publisher_rank": context.rank,
                "publisher_hostname": context.hostname,
                "requests": list(_bootstrap_requests(context)),
                "observed_at": time.time(),
            },
        )
    manifest = wait_until(
        lambda: read_immutable_json(path) if path.is_file() else None,
        deadline=_remaining_deadline(context, AUTHORITY_TIMEOUT_SECONDS),
        description="bootstrap request manifest",
    )
    requests = manifest.get("requests")
    if (
        manifest.get("kind") != "bootstrap_request_manifest"
        or manifest.get("run_id") != context.run_id
        or manifest.get("pbs_job_id") != context.pbs_job_id
        or manifest.get("publisher_rank") != SYNCER_RANK
        or not isinstance(manifest.get("publisher_hostname"), str)
        or not isinstance(requests, list)
        or len(requests) != LEARNER_COUNT
    ):
        raise RuntimeError("bootstrap request manifest identity is invalid")
    request_index: dict[int, str] = {}
    for entry in requests:
        if not isinstance(entry, dict) or set(entry) != {"stream_id", "request_id"}:
            raise RuntimeError("bootstrap request manifest entry is invalid")
        stream_id = entry["stream_id"]
        request_id = entry["request_id"]
        if (
            isinstance(stream_id, bool)
            or not isinstance(stream_id, int)
            or not isinstance(request_id, str)
            or stream_id in request_index
        ):
            raise RuntimeError("bootstrap request manifest stream entry is invalid")
        try:
            parsed_request = uuid.UUID(request_id, version=4)
        except ValueError as exc:
            raise RuntimeError("bootstrap request manifest contains an invalid request") from exc
        if str(parsed_request) != request_id:
            raise RuntimeError("bootstrap request manifest request identity is noncanonical")
        request_index[stream_id] = request_id
    if set(request_index) != set(range(LEARNER_COUNT)) or len(set(request_index.values())) != len(
        request_index
    ):
        raise RuntimeError("bootstrap request manifest stream set is invalid")
    return request_index[context.rank] if context.rank < LEARNER_COUNT else None


def _learner_command(
    context: RankContext,
    *,
    launch_request_id: str,
    stream_id: int,
) -> list[str]:
    """Construct one direct Learner command using the current registration interface."""

    return [
        str(context.python_bin),
        "-m",
        "fs_diloco.learner",
        "--shared-root",
        str(context.run_root),
        "--launch-request-id",
        launch_request_id,
        "--stream-id",
        str(stream_id),
        "--placement-id",
        context.placement_id,
        "--pbs-job-id",
        context.pbs_job_id,
    ]


def _syncer_command(context: RankContext) -> list[str]:
    """Construct one direct Syncer command using the current leader interface."""

    return [
        str(context.python_bin),
        "-m",
        "fs_diloco.syncer",
        "--shared-root",
        str(context.run_root),
    ]


def _replace_learner(
    context: RankContext,
    actor: ActorChild,
    slot: dict[str, Any],
    actors: list[ActorChild],
) -> ActorChild:
    """Run the production fence-stop-cleanup-start sequence and record its facts."""

    from fs_diloco.storage.allocation_local import AllocationLocalReplacement
    from fs_diloco.storage.artifact_cleanup import cleanup_fenced_learner_updates
    from fs_diloco.storage.authority import CapacityAuthority, LaunchAuthority
    from fs_diloco.storage.run_initializer import load_runtime_run

    runtime = load_runtime_run(context.run_root)
    learner_id = str(slot["current_learner_id"])
    processes = LearnerReplacementProcesses(context, actor, learner_id, actors)
    removed: tuple[str, ...] = ()

    def cleanup(owner_id: str) -> tuple[str, ...]:
        """Reclaim only unreferenced updates after confirmed process exit."""

        nonlocal removed
        with AnalysisAuthority(
            runtime.paths.sqlite_db,
            busy_timeout_ms=runtime.config.leader.business_busy_timeout_ms,
        ) as analysis:
            snapshot = analysis.snapshot()
        removed = cleanup_fenced_learner_updates(runtime.paths, snapshot, owner_id)
        return removed

    with (
        CapacityAuthority(
            runtime.paths.sqlite_db,
            busy_timeout_ms=runtime.config.leader.business_busy_timeout_ms,
        ) as capacity,
        LaunchAuthority(
            runtime.paths.sqlite_db,
            busy_timeout_ms=runtime.config.leader.business_busy_timeout_ms,
        ) as launches,
    ):
        result = AllocationLocalReplacement(
            capacity=capacity,
            launches=launches,
            processes=processes,
            launch_request_ttl_seconds=runtime.config.scaling.launch_request_ttl_seconds,
            cooldown_seconds=runtime.config.scaling.cooldown_seconds,
            max_total_launch_requests=runtime.config.scaling.max_total_launch_requests,
            cleanup_fenced_learner=cleanup,
        ).run_once(
            stream_id=context.rank,
            learner_id=learner_id,
            pbs_job_id=context.pbs_job_id,
        )
    replacement = processes.replacement
    if result.pending_launch_state != "started" or replacement is None:
        raise RuntimeError("allocation-local replacement did not reach started")
    replacement_slot = _wait_for_active_slot(context, replacement, context.rank)
    if replacement_slot["current_learner_id"] == learner_id:
        raise RuntimeError("replacement reused the fenced Learner identity")
    publish_immutable_json(
        context.harness_root / "timeline" / "learner_replacement.json",
        {
            "kind": "learner_replacement_timeline",
            "run_id": context.run_id,
            "pbs_job_id": context.pbs_job_id,
            "stream_id": context.rank,
            "placement_id": context.placement_id,
            "old_learner_id": learner_id,
            "new_learner_id": replacement_slot["current_learner_id"],
            "request_id": result.pending_launch_request_id,
            "signal_requested_at": processes.signal_requested_at,
            "signal_observed_at": processes.signal_observed_at,
            "cleanup_removed_paths": list(removed),
            "replacement_started_at": replacement.started_at,
            "replacement_registered_at": replacement_slot["admitted_at"],
        },
    )
    return replacement


def _run_learner_rank(
    context: RankContext,
    origin: float,
    actors: list[ActorChild],
    bootstrap_request_id: str,
) -> None:
    """Run one launch-ready Learner and, for fault ranks, its fenced successor."""

    scenario = SCENARIOS[context.scenario_name]
    sleep_until_wall_time(origin + scenario.learner_delays[context.rank])
    actor = _start_actor(
        context,
        label="learner_bootstrap",
        role="learner",
        command=_learner_command(
            context,
            launch_request_id=bootstrap_request_id,
            stream_id=context.rank,
        ),
    )
    actors.append(actor)
    slot = _wait_for_active_slot(context, actor, context.rank)
    final_actor = actor
    if scenario.learner_fault_rank == context.rank:
        sleep_until_wall_time(origin + LEARNER_FAILURE_DELAY_SECONDS)
        final_actor = _replace_learner(context, actor, slot, actors)
    exit_receipt = _wait_actor(context, final_actor)
    if exit_receipt["exit_code"] != 0:
        raise RuntimeError("final Learner incarnation did not drain with exit code zero")


def _run_syncer_rank(context: RankContext, origin: float, actors: list[ActorChild]) -> None:
    """Run the primary and any successor or candidate Syncer on rank eight."""

    scenario = SCENARIOS[context.scenario_name]
    primary = _start_actor(
        context,
        label="syncer_primary",
        role="syncer",
        command=_syncer_command(context),
    )
    actors.append(primary)
    primary_leader = _wait_for_new_leader(context, primary, after_epoch=0)
    if context.scenario_name == "stagger_3_3_2":
        sleep_until_wall_time(origin + BATCH_DELAY_SECONDS - PRE_QUORUM_MARGIN_SECONDS)
        publish_immutable_json(
            context.harness_root / "timeline" / "pre_quorum.json",
            {
                "kind": "pre_quorum_observation",
                "run_id": context.run_id,
                "pbs_job_id": context.pbs_job_id,
                "observed_at": time.time(),
                "global_version": _global_version(context),
            },
        )
    final_syncer = primary
    if scenario.syncer_fault == "restart":
        sleep_until_wall_time(origin + SYNCER_FAILURE_MINIMUM_SECONDS)
        requested_at, primary_exit = _sigkill_actor(context, primary)
        sleep_until_wall_time(float(primary_exit["observed_at"]) + SYNCER_RESTART_DELAY_SECONDS)
        final_syncer = _start_actor(
            context,
            label="syncer_successor",
            role="syncer",
            command=_syncer_command(context),
        )
        actors.append(final_syncer)
        successor = _wait_for_new_leader(
            context,
            final_syncer,
            after_epoch=int(primary_leader["epoch"]),
        )
        publish_immutable_json(
            context.harness_root / "timeline" / "syncer_restart.json",
            {
                "kind": "syncer_restart_timeline",
                "run_id": context.run_id,
                "pbs_job_id": context.pbs_job_id,
                "primary": primary_leader,
                "signal_requested_at": requested_at,
                "signal_observed_at": primary_exit["observed_at"],
                "successor": successor,
            },
        )
    elif scenario.syncer_fault == "dual":
        sleep_until_wall_time(origin + DUAL_SYNCER_START_DELAY_SECONDS)
        candidate = _start_actor(
            context,
            label="syncer_candidate",
            role="syncer",
            command=_syncer_command(context),
        )
        actors.append(candidate)
        overlap_started_at = time.time()
        sleep_until_wall_time(overlap_started_at + DUAL_SYNCER_OBSERVATION_SECONDS)
        if candidate.process.poll() is not None or primary.process.poll() is not None:
            raise RuntimeError("both Syncer processes must remain alive during overlap")
        requested_at, primary_exit = _sigkill_actor(context, primary)
        candidate_leader = _wait_for_new_leader(
            context,
            candidate,
            after_epoch=int(primary_leader["epoch"]),
        )
        publish_immutable_json(
            context.harness_root / "timeline" / "dual_syncer.json",
            {
                "kind": "dual_syncer_timeline",
                "run_id": context.run_id,
                "pbs_job_id": context.pbs_job_id,
                "primary": primary_leader,
                "candidate": candidate_leader,
                "candidate_started_at": candidate.started_at,
                "overlap_started_at": overlap_started_at,
                "overlap_observed_seconds": float(primary_exit["observed_at"]) - overlap_started_at,
                "signal_requested_at": requested_at,
                "signal_observed_at": primary_exit["observed_at"],
            },
        )
        final_syncer = candidate
    exit_receipt = _wait_actor(context, final_syncer)
    if exit_receipt["exit_code"] != 0:
        raise RuntimeError("final Syncer did not finalize with exit code zero")


def _cleanup_owned_actors(context: RankContext, actors: list[ActorChild]) -> None:
    """Reap only child groups recorded by this rank in the current allocation."""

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
    """Publish terminal rank status after every owned actor has been reaped."""

    live = [actor.label for actor in actors if actor.process.poll() is None]
    publish_immutable_json(
        context.harness_root / "ranks" / f"rank_{context.rank:03d}_done.json",
        {
            "kind": "rank_done",
            "run_id": context.run_id,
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
    """Resolve launch prerequisites, synchronize ranks, and publish cleanup."""

    args = _arguments()
    context = _context(args)
    context.harness_root.mkdir(parents=True, exist_ok=True)
    context.log_root.mkdir(parents=True, exist_ok=True)
    actors: list[ActorChild] = []
    error: BaseException | None = None
    try:
        bootstrap_request_id = _bootstrap_request_from_manifest(context)
        release = _barrier(context)
        origin = float(release["scenario_time_origin"])
        if context.rank < LEARNER_COUNT:
            if bootstrap_request_id is None:
                raise AssertionError("Learner rank lacks its pre-barrier bootstrap request")
            _run_learner_rank(context, origin, actors, bootstrap_request_id)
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


if __name__ == "__main__":
    main()
