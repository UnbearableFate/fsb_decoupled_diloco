"""Torch-free final-root and direct-lease entry point for one Syncer."""

from __future__ import annotations

import argparse
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Sequence

from ..storage.artifact_cleanup import cleanup_fenced_learner_updates, cleanup_global_versions
from ..storage.authority import (
    AnalysisAuthority,
    AuthorityFenceError,
    CapacityAuthority,
    LaunchAuthority,
    LeaderFence,
    SyncerAuthority,
)
from ..storage.run_initializer import RuntimeRun, load_runtime_run
from .pbs_scheduler import PBSScheduler
from .services.terminal import TerminalService


class LeaseRenewer:
    """Renew one leader fence on an independent role connection."""

    def __init__(self, runtime_run: RuntimeRun, fence: LeaderFence) -> None:
        """Bind immutable lease configuration and background lifecycle state."""

        self.runtime_run = runtime_run  # Final-root database and resolved timings.
        self.fence = fence  # Immutable owner/epoch renewed by this process.
        self._stop = threading.Event()  # Interrupts renewal and planned waits.
        self._failure: BaseException | None = None  # First terminal renewal failure.
        self._thread = threading.Thread(  # Sole background authority writer.
            target=self._run,
            name="syncer-lease-renewer",
            daemon=True,
        )

    def start(self) -> None:
        """Start the independent renewal loop exactly once."""

        self._thread.start()

    def stop(self) -> None:
        """Stop and join the renewal loop within one bounded interval."""

        self._stop.set()
        self._thread.join(
            timeout=max(5.0, 2.0 * self.runtime_run.config.leader.renew_interval_seconds)
        )
        if self._thread.is_alive():
            raise RuntimeError("Syncer lease renewer did not stop")

    def wait(self, seconds: float) -> bool:
        """Provide an interruptible wait for the main Syncer state machine."""

        return self._stop.wait(seconds)

    def raise_if_failed(self) -> None:
        """Surface the first renewal failure on the main thread."""

        if self._failure is not None:
            raise RuntimeError("Syncer leader lease renewal failed") from self._failure

    def _run(self) -> None:
        """Renew until stopped or until the immutable fence is lost."""

        config = self.runtime_run.config
        try:
            with SyncerAuthority(
                self.runtime_run.paths.sqlite_db,
                busy_timeout_ms=config.leader.business_busy_timeout_ms,
            ) as authority:
                while not self._stop.wait(config.leader.renew_interval_seconds):
                    authority.renew_leadership(
                        self.fence,
                        lease_duration_seconds=config.leader.lease_duration_seconds,
                        max_clock_skew_seconds=config.leader.max_clock_skew_seconds,
                    )
        except BaseException as exc:
            self._failure = exc
            self._stop.set()


def _parser() -> argparse.ArgumentParser:
    """Build the sole current Syncer command-line contract."""

    parser = argparse.ArgumentParser(description="Run one direct-leased Syncer candidate")
    parser.add_argument("--shared-root", type=Path, required=True)
    return parser


def acquire_candidate(
    runtime_run: RuntimeRun,
    authority: SyncerAuthority,
    *,
    owner_id: str,
    monotonic: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> LeaderFence | None:
    """Acquire one fresh owner before the bounded candidate deadline."""

    config = runtime_run.config
    deadline = monotonic() + config.leader.candidate_wait_seconds
    while True:
        state = authority.read_run_state()
        if state.phase == "finalized":
            return None
        if state.phase == "error":
            raise RuntimeError(f"run entered error: {state.close_reason}")
        try:
            lease = authority.acquire_leadership(
                owner_id=owner_id,
                lease_duration_seconds=config.leader.lease_duration_seconds,
                max_clock_skew_seconds=config.leader.max_clock_skew_seconds,
            )
            return lease.fence
        except AuthorityFenceError:
            if monotonic() >= deadline:
                raise TimeoutError("Syncer candidate timed out waiting for leader lease")
            sleep(config.leader.candidate_acquire_poll_seconds)


def main(argv: Sequence[str] | None = None) -> None:
    """Load the final root, acquire a fresh fence, then import the tensor runtime."""

    args = _parser().parse_args(argv)
    runtime_run = load_runtime_run(args.shared_root)
    owner_id = str(uuid.uuid4())
    config = runtime_run.config
    with SyncerAuthority(
        runtime_run.paths.sqlite_db,
        busy_timeout_ms=config.leader.business_busy_timeout_ms,
    ) as authority:
        fence = acquire_candidate(runtime_run, authority, owner_id=owner_id)
        if fence is None:
            return
        renewer = LeaseRenewer(runtime_run, fence)
        renewer.start()
        capacity_roles: list[CapacityAuthority | LaunchAuthority] = []
        monitor = None
        validation_runner = None
        reporter = None
        try:
            from ..observability.monitor import actor_stdout_logger
            from ..observability.syncer_monitor import SyncerMonitor
            from .syncer import prepare_fresh_leader, run_normal_syncer

            scheduler = PBSScheduler()
            from .services.dynamic_capacity import DynamicCapacityService

            prepared = prepare_fresh_leader(
                runtime_run,
                authority,
                fence,
                renewer,
                None,
            )
            logger = (
                actor_stdout_logger("syncer", owner_id, owner_id)
                if config.syncer.debug_enabled
                else None
            )
            if config.syncer.debug_enabled and config.wandb.enabled:
                from ..observability.wandb_reporter import WandbReporter

                assert logger is not None
                reporter = WandbReporter.try_open(
                    runtime_run=runtime_run,
                    created_at=prepared.control.run_state.created_at,
                    logger=logger,
                )
            if config.syncer.debug_enabled:
                monitor = SyncerMonitor(
                    runtime_run=runtime_run,
                    owner_id=owner_id,
                    attempt_id=owner_id,
                    device=prepared.device,
                    learner_debug_enabled=config.learner.debug_enabled,
                    reporter=reporter,
                    logger=logger,
                )
                monitor.event("leadership_acquired", epoch=fence.epoch)
            if config.validation.enabled:
                from .validation import ValidationRunner

                if prepared.model is None:
                    raise RuntimeError("validation requires the retained Syncer model")
                validation_runner = ValidationRunner(
                    runtime_run=runtime_run,
                    model=prepared.model,
                    param_index=prepared.param_index,
                    device=prepared.device,
                )

            capacity = CapacityAuthority(
                runtime_run.paths.sqlite_db,
                busy_timeout_ms=config.leader.business_busy_timeout_ms,
            )
            capacity_roles.append(capacity)
            launches = LaunchAuthority(
                runtime_run.paths.sqlite_db,
                busy_timeout_ms=config.leader.business_busy_timeout_ms,
            )
            capacity_roles.append(launches)

            def cleanup_fenced_learner(learner_id: str) -> tuple[str, ...]:
                """Reclaim one scheduler-proven dead owner's unreferenced updates."""

                with AnalysisAuthority(
                    runtime_run.paths.sqlite_db,
                    busy_timeout_ms=config.leader.business_busy_timeout_ms,
                ) as analysis:
                    snapshot = analysis.snapshot()
                return cleanup_fenced_learner_updates(
                    runtime_run.paths,
                    snapshot,
                    learner_id,
                    monitor=monitor,
                )

            capacity_service = DynamicCapacityService(
                capacity=capacity,
                launches=launches,
                scheduler=scheduler,
                scaling=config.scaling,
                membership=config.membership,
                shared_root=runtime_run.paths.shared_root,
                max_clock_skew_seconds=config.leader.max_clock_skew_seconds,
                cleanup_fenced_learner=cleanup_fenced_learner,
            )
            reached_horizon = run_normal_syncer(
                runtime_run,
                authority,
                fence,
                renewer,
                capacity_service,
                monitor,
                validation_runner,
                prepared,
            )
            if reached_horizon:
                TerminalService(
                    runtime_run=runtime_run,
                    authority=authority,
                    fence=fence,
                    scheduler=scheduler,
                    monitor=monitor,
                    pending_launch_service=capacity_service,
                    renewer=renewer,
                ).run()
                control = authority.observe_control()
                removed = cleanup_global_versions(
                    runtime_run.paths,
                    control.global_model,
                    monitor,
                    keep_versions=1,
                )
                if removed and monitor is not None:
                    monitor.event(
                        "global_version_cleanup_completed",
                        global_version=control.global_model.version,
                        keep_versions=1,
                        removed_paths=removed,
                    )
                if monitor is not None:
                    monitor.finalized(control)
            else:
                renewer.raise_if_failed()
        finally:
            if reporter is not None:
                reporter.close()
            if validation_runner is not None:
                validation_runner.close()
            if monitor is not None:
                monitor.close()
            for role in reversed(capacity_roles):
                role.close()
            renewer.stop()
