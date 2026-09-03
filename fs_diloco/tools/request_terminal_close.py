"""Acquire normal Syncer leadership and request post-horizon preclosing."""

from __future__ import annotations

import argparse
import json
import time
import uuid
from pathlib import Path

from ..runtime.syncer_entrypoint import LeaseRenewer, acquire_candidate
from ..storage.authority import LeaderFence, RunState, SyncerAuthority
from ..storage.run_initializer import RuntimeRun, load_runtime_run


def request_close(
    runtime_run: RuntimeRun,
    authority: SyncerAuthority,
    fence: LeaderFence,
    *,
    reason: str,
    requested_at: float | None = None,
) -> RunState:
    """Apply the same horizon-gated preclosing transaction as the active Syncer."""

    if not reason:
        raise ValueError("close reason must be nonempty")
    target = runtime_run.config.sync.stop_after_outer_steps
    global_model = authority.read_global_model()
    state = authority.read_run_state()
    if global_model.version != target:
        raise RuntimeError("manual terminal close requires global_model.version=K")
    if state.phase in {"preclosing", "draining", "finalized"}:
        return state
    if state.phase == "error":
        raise RuntimeError(f"run entered error: {state.close_reason}")
    if state.phase != "open":
        raise RuntimeError(f"unsupported close-request phase: {state.phase}")
    now = float(time.time() if requested_at is None else requested_at)
    return authority.begin_preclosing(
        fence,
        target_global_version=target,
        close_reason=reason,
        close_requested_at=now,
        registration_deadline=(
            now + runtime_run.config.terminal.registration_visibility_grace_seconds
        ),
        max_clock_skew_seconds=runtime_run.config.leader.max_clock_skew_seconds,
    )


def _parser() -> argparse.ArgumentParser:
    """Build the sole current operator command-line contract."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shared-root", type=Path, required=True)
    parser.add_argument("--reason", required=True)
    return parser


def main(argv: list[str] | None = None) -> None:
    """Take over only an idle run, otherwise print the healthy leader's state."""

    args = _parser().parse_args(argv)
    runtime_run = load_runtime_run(args.shared_root)
    config = runtime_run.config
    owner_id = str(uuid.uuid4())
    with SyncerAuthority(
        runtime_run.paths.sqlite_db,
        busy_timeout_ms=config.leader.business_busy_timeout_ms,
    ) as authority:
        try:
            fence = acquire_candidate(runtime_run, authority, owner_id=owner_id)
        except TimeoutError:
            state = authority.read_run_state()
        else:
            if fence is None:
                state = authority.read_run_state()
            else:
                from ..runtime.syncer import prepare_fresh_leader

                renewer = LeaseRenewer(runtime_run, fence)
                renewer.start()
                monitor = None
                try:
                    prepared = prepare_fresh_leader(
                        runtime_run,
                        authority,
                        fence,
                        renewer,
                        None,
                    )
                    if config.syncer.debug_enabled:
                        from ..observability.syncer_monitor import SyncerMonitor

                        monitor = SyncerMonitor(
                            runtime_run=runtime_run,
                            owner_id=owner_id,
                            attempt_id=owner_id,
                            device=prepared.device,
                            learner_debug_enabled=config.learner.debug_enabled,
                        )
                        monitor.event("leadership_acquired", epoch=fence.epoch)
                    state = request_close(
                        runtime_run,
                        authority,
                        fence,
                        reason=args.reason,
                    )
                    if monitor is not None:
                        monitor.event(
                            "terminal_close_requested",
                            terminal_generation=state.terminal_generation,
                            phase=state.phase,
                        )
                finally:
                    if monitor is not None:
                        monitor.close()
                    renewer.stop()
    print(
        json.dumps(
            {
                "run_id": state.run_id,
                "phase": state.phase,
                "terminal_generation": state.terminal_generation,
                "close_reason": state.close_reason,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
