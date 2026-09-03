"""Torch-free direct-registration entry point for one Learner process."""

from __future__ import annotations

import argparse
import os
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from ..storage.authority import LearnerAuthority, LearnerSlot
from ..storage.run_initializer import RuntimeRun, load_runtime_run
from .pbs_scheduler import normalize_job_id


@dataclass(frozen=True)
class RegisteredLearner:
    """Carry the fresh process identity and stable progress returned by registration."""

    learner_id: str  # Fresh UUID generated exactly once by this process.
    stream_id: int  # Stable authority slot and data-shard identity.
    launch_request_id: str  # Pending request consumed by registration.
    placement_id: str  # Unique scheduler or allocation placement.
    pbs_job_id: str | None  # PBS job identity when launched through PBS.
    slot: LearnerSlot  # Registered owner row with durable continuation progress.


def _parser() -> argparse.ArgumentParser:
    """Build the sole current Learner command-line contract."""

    parser = argparse.ArgumentParser(description="Run one directly registered Learner")
    parser.add_argument("--shared-root", type=Path, required=True)
    parser.add_argument("--launch-request-id", required=True)
    parser.add_argument("--stream-id", type=int, required=True)
    parser.add_argument("--placement-id")
    parser.add_argument("--pbs-job-id")
    return parser


def _resolve_placement(args: argparse.Namespace) -> tuple[str, str | None]:
    """Resolve exact process placement without inventing sidecar authorization files."""

    raw_pbs_job_id = args.pbs_job_id or os.environ.get("PBS_JOBID")
    pbs_job_id = normalize_job_id(str(raw_pbs_job_id)) if raw_pbs_job_id else None
    placement_id = args.placement_id or pbs_job_id
    if not placement_id:
        raise ValueError("--placement-id is required outside PBS")
    return str(placement_id), pbs_job_id


def register_learner(
    runtime_run: RuntimeRun,
    authority: LearnerAuthority,
    *,
    stream_id: int,
    launch_request_id: str,
    placement_id: str,
    pbs_job_id: str | None,
    learner_id: str,
    expected_source: str,
) -> RegisteredLearner:
    """Consume one pending request using a caller-owned fresh process identity."""

    config = runtime_run.config
    if not 0 <= stream_id < config.membership.stream_pool_size:
        raise ValueError("stream_id is outside the configured stream pool")
    try:
        parsed_identity = uuid.UUID(learner_id)
    except ValueError as exc:
        raise ValueError("learner_id must be a UUID") from exc
    if str(parsed_identity) != learner_id or parsed_identity.version != 4:
        raise ValueError("learner_id must be a canonical random UUID")
    slot = authority.register(
        stream_id=stream_id,
        request_id=launch_request_id,
        learner_id=learner_id,
        placement_id=placement_id,
        pbs_job_id=pbs_job_id,
        expected_source=expected_source,
        max_clock_skew_seconds=config.leader.max_clock_skew_seconds,
    )
    return RegisteredLearner(
        learner_id=learner_id,
        stream_id=stream_id,
        launch_request_id=launch_request_id,
        placement_id=placement_id,
        pbs_job_id=pbs_job_id,
        slot=slot,
    )


def _await_registration_source(
    authority: LearnerAuthority,
    *,
    stream_id: int,
    launch_request_id: str,
    pbs_job_id: str | None,
    poll_seconds: float,
    wall_clock: Callable[[], float] = time.time,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    """Wait read-only for a bootstrap job ID, or return another current source."""

    while True:
        slot = authority.read_slot(stream_id)
        if slot.pending_launch_request_id != launch_request_id:
            raise RuntimeError("launch request is no longer current for this stream")
        source = slot.pending_launch_source
        if source not in {"bootstrap", "pbs_scheduler", "allocation_local"}:
            raise RuntimeError("launch request has an unsupported source")
        if source != "bootstrap":
            return source
        if pbs_job_id is None:
            raise ValueError("bootstrap Learner requires a normalized PBS job ID")
        if slot.pending_pbs_job_id is not None:
            if slot.pending_pbs_job_id != pbs_job_id:
                raise RuntimeError("bootstrap PBS job ID does not match the pending request")
            if slot.pending_launch_state in {"submitted", "started", "uncertain"}:
                return source
            raise RuntimeError("bootstrap request with a job ID is not registerable")
        if slot.pending_launch_state == "manual_review":
            raise RuntimeError("bootstrap request requires manual review")
        if slot.pending_launch_state not in {"planned", "submitting", "uncertain"}:
            raise RuntimeError("bootstrap request is not waiting for a submission result")
        deadline = slot.pending_launch_deadline
        now = float(wall_clock())
        if deadline is None or now >= deadline:
            raise TimeoutError("bootstrap registration deadline elapsed before job persistence")
        sleep(min(poll_seconds, deadline - now))
def main(argv: Sequence[str] | None = None) -> None:
    """Load the final run root, register directly, then import the Torch runtime."""

    args = _parser().parse_args(argv)
    runtime_run = load_runtime_run(args.shared_root)
    placement_id, pbs_job_id = _resolve_placement(args)
    learner_id = str(uuid.uuid4())
    with LearnerAuthority(
        runtime_run.paths.sqlite_db,
        busy_timeout_ms=runtime_run.config.leader.business_busy_timeout_ms,
    ) as authority:
        expected_source = _await_registration_source(
            authority,
            stream_id=args.stream_id,
            launch_request_id=args.launch_request_id,
            pbs_job_id=pbs_job_id,
            poll_seconds=runtime_run.config.sync.scan_interval_seconds,
        )
        registration = register_learner(
            runtime_run,
            authority,
            stream_id=args.stream_id,
            launch_request_id=args.launch_request_id,
            placement_id=placement_id,
            pbs_job_id=pbs_job_id,
            learner_id=learner_id,
            expected_source=expected_source,
        )
        from .learner import run_registered_learner

        run_registered_learner(runtime_run, authority, registration)
