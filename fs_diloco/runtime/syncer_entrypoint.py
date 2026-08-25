"""Candidate/lease composition entrypoint for the Full Protocol."""

from __future__ import annotations

import argparse
import os
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable

from ..core.run_descriptor import LoadedRunDescriptor, load_run_descriptor
from ..observability.logging_utils import ActorTelemetryWriter
from ..storage.authority import is_retryable_sqlite_contention


class _LeaseRenewer:
    """Renew one leader lease without failing on a transient SQLite writer collision."""

    def __init__(
        self,
        *,
        authority_factory: Callable[[], Any],
        token: Any,
        control: Any,
        interval_seconds: float,
    ) -> None:
        """Prepare the isolated authority connection and background renewal lifecycle."""

        self._factory = authority_factory  # Opens the renewer-owned SQLite connection.
        self._token = token  # Identifies the immutable leader epoch being renewed.
        self._control = control  # Publishes each committed lease heartbeat.
        self._interval = float(interval_seconds)  # Delay between successful renewals.
        self._stop = threading.Event()  # Coordinates shutdown and interruptible waits.
        self._failed: BaseException | None = None  # Retains the first terminal renewal error.
        self._renewal_lock = threading.Lock()  # Excludes explicit fault-boundary pauses.
        self._thread = threading.Thread(  # Owns the only background renewal loop.
            target=self._run,
            name="lease-renewer",
            daemon=True,
        )

    def start(self) -> None:
        """Start renewing the lease in the background."""

        self._thread.start()

    def stop(self) -> None:
        """Stop the renewal thread and fail if it cannot leave promptly."""

        self._stop.set()
        self._thread.join(timeout=max(5.0, self._interval * 2.0))
        if self._thread.is_alive():
            raise RuntimeError("lease renewer did not stop")

    def raise_if_failed(self) -> None:
        """Surface a terminal background renewal failure on the main thread."""

        if self._failed is not None:
            raise RuntimeError("leader lease renewal failed") from self._failed

    @contextmanager
    def quiesce_for_fault_injection(self) -> Any:
        """Exclude an in-flight renewal transaction around a fault-harness SIGSTOP.

        The runtime loop calls this only when the explicit fault injection
        environment is present. Holding the lock across SIGSTOP
        proves that neither the main authority connection nor the renewer can
        retain a SQLite write transaction while the candidate is paused.
        """

        with self._renewal_lock:
            yield

    def _run(self) -> None:
        """Renew until stopped, retrying only SQLite busy and locked collisions."""

        authority = None
        try:
            authority = self._factory()
            while not self._stop.wait(self._interval):
                while True:
                    try:
                        with self._renewal_lock:
                            lease = authority.renew_leader(self._token)
                    except sqlite3.OperationalError as exc:
                        if not is_retryable_sqlite_contention(exc):
                            raise
                        if self._stop.wait(min(0.1, self._interval)):
                            return
                        continue
                    break
                self._control.publish_heartbeat(lease)
        except BaseException as exc:
            self._failed = exc
            self._stop.set()
        finally:
            if authority is not None:
                authority.close()


def build_parser() -> argparse.ArgumentParser:
    """Build the sole Syncer CLI, including the explicit co-allocation opt-in."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--shared-root", required=True)
    parser.add_argument("--allocation-local-sigkill-receipt-dir")
    return parser


def _allocation_local_sigkill_receipt_dir(
    value: str | None,
    loaded: LoadedRunDescriptor,
) -> Path | None:
    """Validate and resolve the optional same-allocation SIGKILL receipt directory."""

    if value is None:
        return None
    if loaded.config.scaling.enabled:
        raise RuntimeError("allocation-local replacement requires scaling.enabled=false")
    if not os.environ.get("PBS_JOBID"):
        raise RuntimeError("allocation-local replacement requires PBS_JOBID")
    path = Path(value)
    if not path.is_absolute():
        raise RuntimeError("allocation-local SIGKILL receipt directory must be absolute")
    expected_path = loaded.paths.allocation_local_sigkill_receipts
    if path.is_symlink() or expected_path.is_symlink() or not expected_path.is_dir():
        raise RuntimeError("allocation-local SIGKILL receipt directory is invalid")
    expected = expected_path.resolve()
    if path.resolve() != expected:
        raise RuntimeError("allocation-local SIGKILL receipt directory is not canonical")
    return expected


def _scope(loaded: LoadedRunDescriptor) -> Any:
    """Construct the immutable stream-pool authority scope."""

    from ..protocol.contributor import MembershipScope

    return MembershipScope(int(loaded.descriptor["stream_pool_size"]))


def _initial_admission_ready(loaded: LoadedRunDescriptor, authority: Any) -> bool:
    """Report whether the configured bootstrap population has been admitted."""

    fences = authority.read.current_contributor_fences()
    return len(fences) >= int(loaded.descriptor["bootstrap_slots"])


def _admit_before_runtime_import(
    loaded: LoadedRunDescriptor,
    authority: Any,
    leader: Any,
    telemetry: ActorTelemetryWriter,
    *,
    admit: Callable[..., None],
    before_admit: Callable[[], None] | None = None,
    monotonic_clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Briefly admit initial peers before the syncer imports Torch/model code.

    This is only a startup overlap window.  The main loop keeps scanning the
    same durable request directory, so late requests are neither required here
    nor lost when the bounded window expires.
    """

    shared = loaded.config
    poll_seconds = min(
        float(shared.sync.scan_interval_seconds),
        float(shared.membership.registration_scan_interval_seconds),
    )
    window_seconds = float(shared.membership.syncer_initial_admission_overlap_seconds)
    deadline = monotonic_clock() + window_seconds
    while True:
        if before_admit is not None:
            before_admit()
        admit(loaded, authority, leader, telemetry)
        if _initial_admission_ready(loaded, authority):
            telemetry.event(
                "initial_admission_ready_before_runtime_import",
                admitted_count=len(authority.read.current_contributor_fences()),
                waited_seconds=window_seconds - max(0.0, deadline - monotonic_clock()),
            )
            return
        remaining = deadline - monotonic_clock()
        if remaining <= 0.0:
            telemetry.event(
                "initial_admission_window_expired",
                admitted_count=len(authority.read.current_contributor_fences()),
                window_seconds=window_seconds,
            )
            return
        sleep(min(poll_seconds, remaining))


def main(argv: list[str] | None = None) -> None:
    """Validate identity, acquire a fenced leader session, and run one syncer candidate."""

    args = build_parser().parse_args(argv)
    loaded = load_run_descriptor(
        args.shared_root,
        expected_descriptor_sha256=os.environ.get("FS_DILOCO_EXPECTED_DESCRIPTOR_SHA256"),
    )
    if Path(args.config).resolve() != loaded.paths.resolved_config_yaml.resolve():
        raise RuntimeError("syncer candidate must use the immutable descriptor config")
    allocation_local_sigkill_receipt_dir = _allocation_local_sigkill_receipt_dir(
        args.allocation_local_sigkill_receipt_dir,
        loaded,
    )
    # Opening the strict authority is deliberately after the immutable
    # descriptor/bootstrap gate. It is the only writable runtime adapter.
    from ..storage.authority import AuthorityIdentity, LeaderAuthority
    from ..storage.control import ControlPublisher
    from ..storage.leader_lease import LeaseUnavailableError

    config = loaded.config
    scope = _scope(loaded)
    identity = AuthorityIdentity(**loaded.identity.as_dict())

    def authority_factory() -> LeaderAuthority:
        return LeaderAuthority(
            loaded.paths.sqlite_db,
            identity,
            scope,
            marker_path=loaded.paths.bootstrap_complete_json,
            lease_duration_seconds=config.leader.lease_duration_seconds,
            max_clock_skew_seconds=config.leader.max_clock_skew_seconds,
            busy_timeout_ms=config.leader.business_busy_timeout_ms,
            run_root=loaded.paths.shared_root,
            orphan_grace_seconds=config.maintenance.publication_orphan_grace_seconds,
            max_quarantine_records_per_contributor=(
                config.maintenance.quarantine_records_per_contributor
            ),
        )

    authority = authority_factory()
    token = None
    renewer = None
    candidate_failed = False
    owner_id = f"syncer-{uuid.uuid4()}"
    deadline = time.monotonic() + config.leader.candidate_wait_seconds
    try:
        while token is None:
            try:
                token = authority.acquire_leader(
                    owner_id=owner_id,
                    pbs_job_id=os.environ.get("PBS_JOBID"),
                )
            except LeaseUnavailableError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("syncer candidate timed out waiting for leader lease")
                time.sleep(config.leader.candidate_acquire_poll_seconds)
        leader = authority.open_leader(token)
        control = ControlPublisher(loaded.paths, token)
        control.publish_heartbeat(authority.committed_leader_lease(token))
        renewer = _LeaseRenewer(
            authority_factory=authority_factory,
            token=token,
            control=control,
            interval_seconds=config.leader.renew_interval_seconds,
        )
        renewer.start()
        attempt_id = f"attempt-{uuid.uuid4()}"
        telemetry = ActorTelemetryWriter(
            loaded.paths.actor_metrics_path("syncer", token.owner_id, attempt_id),
            actor_kind="syncer",
            actor_id=token.owner_id,
            attempt_id=attempt_id,
        )
        telemetry.event("leadership_acquired", epoch=token.epoch)
        from .syncer import (
            _admit_requests,
            _authorize_allocation_local_replacements,
            run_fenced_syncer,
        )

        try:
            leader.initialize_membership(command_id=f"initialize-membership-e{token.epoch}")
            _admit_before_runtime_import(
                loaded,
                authority,
                leader,
                telemetry,
                admit=_admit_requests,
                before_admit=(
                    None
                    if allocation_local_sigkill_receipt_dir is None
                    else lambda: _authorize_allocation_local_replacements(
                        loaded,
                        authority,
                        leader,
                        telemetry,
                        allocation_local_sigkill_receipt_dir,
                    )
                ),
            )
            run_fenced_syncer(
                loaded,
                authority,
                leader,
                control,
                attempt_id=attempt_id,
                renewer=renewer,
                telemetry=telemetry,
                allocation_local_sigkill_receipt_dir=(allocation_local_sigkill_receipt_dir),
            )
        except BaseException as exc:
            candidate_failed = True
            try:
                control.publish_error(
                    attempt_id=attempt_id,
                    error_type=type(exc).__name__,
                    message=str(exc),
                )
            except Exception as publication_error:
                exc.add_note(
                    f"candidate error-control publication also failed: {publication_error!r}"
                )
            try:
                authority.fail_leader(token)
            except Exception as failure_error:
                exc.add_note(f"candidate error fencing also failed: {failure_error!r}")
            raise
    finally:
        try:
            if renewer is not None:
                renewer.stop()
            if token is not None and not candidate_failed:
                authority.release_leader(token)
        finally:
            authority.close()
