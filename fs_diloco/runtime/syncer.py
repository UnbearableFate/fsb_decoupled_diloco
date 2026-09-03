"""Normal Syncer state machine for staged Grace and global publication."""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Protocol

import torch

from ..modeling.hf_model import choose_device, load_causal_lm
from ..modeling.param_index import build_param_index
from ..storage.authority import (
    AuthorityFenceError,
    GlobalModel,
    LeaderFence,
    SyncerAuthority,
    SyncerContribution,
    SyncerControlObservation,
)
from ..storage.run_initializer import RuntimeRun
from ..storage.tensor_codec import (
    dtype_from_name,
    load_global_weights_flat,
    load_outer_state,
)
from .services.merge import MergeResult, MergeService, NormalMergeError, RetryableMergeError


_EPOCH_DIRECTORY = re.compile(r"e([0-9]+)\Z")
_GLOBAL_DIRECTORY = re.compile(r"g([0-9]+)\Z")


@dataclass(frozen=True)
class ContributionScan:
    """Classify one materialized current-base contribution scan."""

    all_ids: frozenset[str]  # Every declaration or publication identity.
    pending_ids: frozenset[str]  # Declaration-only identities.
    published: tuple[SyncerContribution, ...]  # Published rows in identity order.


@dataclass(frozen=True)
class CandidateFreeze:
    """Retain the exact freeze scan's bounded candidate selection."""

    candidates: tuple[SyncerContribution, ...]  # At most quorum_max published rows.
    excluded_learner_ids: tuple[str, ...]  # Sorted published rows beyond quorum_max.


@dataclass(frozen=True)
class PreparedLeaderState:
    """Hold the validated current checkpoint reconstructed for one fresh epoch."""

    control: SyncerControlObservation  # Fresh authority state before preparation.
    theta: torch.Tensor  # Finite current global in compute dtype.
    outer_state: dict[str, torch.Tensor]  # Exact state matching the current version.
    param_index: dict[str, Any]  # Deterministic current model parameter structure.
    device: torch.device  # Device owning the prepared tensors.
    model: torch.nn.Module | None  # Retained only for enabled GPU validation.


class GraceInterrupted(RuntimeError):
    """Report that phase, global, or leader authority changed during Grace."""


class CapacityService(Protocol):
    """Expose the capacity reconciliation boundary used by the normal Syncer."""

    def tick(self) -> tuple[str, ...]:
        """Advance one due capacity and pending-launch pass."""


class ControlWaiter:
    """Wait in bounded slices while checking only control state and renewal health."""

    def __init__(
        self,
        runtime_run: RuntimeRun,
        authority: SyncerAuthority,
        fence: LeaderFence,
        renewer: Any,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """Bind the expected leader fence and clocks used by planned waits."""

        self.runtime_run = runtime_run  # Sole resolved timing and horizon config.
        self.authority = authority  # Main-thread control observation connection.
        self.fence = fence  # Owner/epoch expected throughout the wait.
        self.renewer = renewer  # Independent lease-renewal health source.
        self.monotonic = monotonic  # Grace planning clock.
        self.wall_clock = wall_clock  # Lease-safety check clock.
        self.sleep = sleep  # Deterministic test or real process wait.

    def until(self, deadline: float, *, expected_version: int) -> None:
        """Wait to one planned deadline without scanning contributions."""

        slice_seconds = min(
            self.runtime_run.config.sync.scan_interval_seconds,
            self.runtime_run.config.leader.renew_interval_seconds,
        )
        while True:
            remaining = deadline - self.monotonic()
            if remaining <= 0.0:
                return
            self.renewer.raise_if_failed()
            delay = min(float(slice_seconds), remaining)
            wait = getattr(self.renewer, "wait", None)
            if wait is None:
                self.sleep(delay)
            elif wait(delay):
                self.renewer.raise_if_failed()
                raise GraceInterrupted("Syncer wait was interrupted")
            self.renewer.raise_if_failed()
            observation = self.authority.observe_control()
            try:
                require_open_leader(
                    observation,
                    self.fence,
                    expected_version=expected_version,
                    max_clock_skew_seconds=(self.runtime_run.config.leader.max_clock_skew_seconds),
                    observed_at=self.wall_clock(),
                )
            except AuthorityFenceError as exc:
                raise GraceInterrupted(str(exc)) from exc


def contribution_scan(rows: tuple[SyncerContribution, ...]) -> ContributionScan:
    """Split one ordered base scan into declaration and publication sets."""

    identities = tuple(row.learner_id for row in rows)
    if identities != tuple(sorted(identities)) or len(set(identities)) != len(identities):
        raise ValueError("contribution scan must have unique sorted Learner identities")
    return ContributionScan(
        all_ids=frozenset(identities),
        pending_ids=frozenset(row.learner_id for row in rows if row.payload_relative_path is None),
        published=tuple(row for row in rows if row.payload_relative_path is not None),
    )


def collect_staged_grace(
    initial_scan: ContributionScan,
    *,
    quorum_min: int,
    quorum_max: int,
    grace_seconds: float,
    expected_version: int,
    scan: Callable[[], ContributionScan],
    wait_until: Callable[..., None],
    monitor: Any,
    monotonic: Callable[[], float] = time.monotonic,
) -> CandidateFreeze | None:
    """Run ``0.7T + 0.3T + n*0.2T`` and freeze one scan exactly once."""

    if len(initial_scan.published) < quorum_min:
        raise ValueError("staged Grace requires an initial published quorum")
    if len(initial_scan.published) >= quorum_max:
        return freeze_candidates(initial_scan, quorum_min=quorum_min, quorum_max=quorum_max)

    started_at = monotonic()
    _event(
        monitor,
        "grace_started",
        base_global_version=expected_version,
        grace_seconds=grace_seconds,
        initial_published_count=len(initial_scan.published),
    )
    wait_until(started_at + 0.7 * grace_seconds, expected_version=expected_version)
    current = scan()
    if len(current.published) >= quorum_max:
        return freeze_candidates(current, quorum_min=quorum_min, quorum_max=quorum_max)
    observed_ids = set(current.all_ids)

    planned_scan_at = started_at + grace_seconds
    wait_until(planned_scan_at, expected_version=expected_version)
    current = scan()
    new_pending = current.pending_ids.difference(observed_ids)
    observed_ids.update(current.all_ids)
    if len(current.published) >= quorum_max or not new_pending:
        return freeze_candidates(current, quorum_min=quorum_min, quorum_max=quorum_max)

    while True:
        planned_scan_at += 0.2 * grace_seconds
        wait_until(planned_scan_at, expected_version=expected_version)
        current = scan()
        new_pending = current.pending_ids.difference(observed_ids)
        observed_ids.update(current.all_ids)
        reached_max = len(current.published) >= quorum_max
        quiet = not new_pending
        if reached_max or quiet:
            return freeze_candidates(current, quorum_min=quorum_min, quorum_max=quorum_max)


def freeze_candidates(
    scan: ContributionScan,
    *,
    quorum_min: int,
    quorum_max: int,
) -> CandidateFreeze | None:
    """Freeze the triggering scan and select its first sorted quorum_max rows."""

    published = tuple(sorted(scan.published, key=lambda item: item.learner_id))
    if len(published) < quorum_min:
        return None
    return CandidateFreeze(
        candidates=published[:quorum_max],
        excluded_learner_ids=tuple(item.learner_id for item in published[quorum_max:]),
    )


def require_open_leader(
    observation: SyncerControlObservation,
    fence: LeaderFence,
    *,
    expected_version: int,
    max_clock_skew_seconds: float,
    observed_at: float,
) -> None:
    """Reject any control observation outside the expected safe normal authority."""

    state = observation.run_state
    if state.phase == "error":
        raise AuthorityFenceError(f"run entered error: {state.close_reason}")
    if (
        observation.global_model.version != expected_version
        or state.phase != "open"
        or state.leader_owner_id != fence.owner_id
        or state.leader_epoch != fence.epoch
        or state.leader_lease_expires_at is None
        or state.leader_lease_expires_at <= observed_at + max_clock_skew_seconds
    ):
        raise AuthorityFenceError("normal Syncer lost its global, phase, or leader fence")


def cleanup_stale_global_epochs(
    paths: Any,
    fence: LeaderFence,
    current_global: GlobalModel,
    monitor: Any,
) -> tuple[str, ...]:
    """Delete unreferenced files from older epochs without following symlinks."""

    protected = {
        paths.resolve_relative(current_global.weight_relative_path),
        paths.resolve_relative(f"{current_global.weight_relative_path}.outer"),
    }
    retained_versions = {
        version for version in (current_global.version - 1, current_global.version) if version >= 0
    }
    removed: list[str] = []
    if not paths.globals.is_dir() or paths.globals.is_symlink():
        return ()
    for epoch_root in sorted(paths.globals.iterdir(), key=lambda path: path.name):
        match = _EPOCH_DIRECTORY.fullmatch(epoch_root.name)
        if match is None or int(match.group(1)) >= fence.epoch:
            continue
        if epoch_root.is_symlink() or not epoch_root.is_dir():
            _event(monitor, "stale_epoch_cleanup_skipped", path=str(epoch_root))
            continue
        _cleanup_directory(
            epoch_root,
            protected,
            paths.shared_root,
            removed,
            monitor,
            retained_versions=retained_versions,
            depth=0,
        )
    return tuple(removed)


def _cleanup_directory(
    directory: Path,
    protected: set[Path],
    run_root: Path,
    removed: list[str],
    monitor: Any,
    *,
    retained_versions: set[int],
    depth: int,
) -> None:
    """Remove stale-epoch entries while preserving the two-version retention window."""

    try:
        entries = list(os.scandir(directory))
    except OSError as exc:
        _event(monitor, "stale_epoch_cleanup_failed", path=str(directory), error=str(exc))
        return
    for entry in entries:
        path = Path(entry.path)
        try:
            if entry.is_dir(follow_symlinks=False) and not entry.is_symlink():
                match = _GLOBAL_DIRECTORY.fullmatch(entry.name) if depth == 1 else None
                if match is not None and int(match.group(1)) in retained_versions:
                    continue
                _cleanup_directory(
                    path,
                    protected,
                    run_root,
                    removed,
                    monitor,
                    retained_versions=retained_versions,
                    depth=depth + 1,
                )
            elif path not in protected:
                path.unlink()
                removed.append(path.relative_to(run_root).as_posix())
        except OSError as exc:
            _event(monitor, "stale_epoch_cleanup_failed", path=str(path), error=str(exc))
    try:
        directory.rmdir()
    except OSError:
        pass


def run_normal_syncer(
    runtime_run: RuntimeRun,
    authority: SyncerAuthority,
    fence: LeaderFence,
    renewer: Any,
    capacity_service: CapacityService | None = None,
    monitor: Any | None = None,
    validation_runner: Any | None = None,
    prepared: PreparedLeaderState | None = None,
) -> bool:
    """Run normal merges and report whether this leader observed committed ``K``."""

    config = runtime_run.config
    target = config.sync.stop_after_outer_steps
    if prepared is None:
        prepared = prepare_fresh_leader(runtime_run, authority, fence, renewer, monitor)
    control = prepared.control
    if control.global_model.version == target:
        _event(monitor, "normal_horizon_already_committed", version=target)
        return True
    control = authority.observe_control()
    require_open_leader(
        control,
        fence,
        expected_version=prepared.control.global_model.version,
        max_clock_skew_seconds=config.leader.max_clock_skew_seconds,
        observed_at=time.time(),
    )
    merge_service = MergeService(
        runtime_run=runtime_run,
        authority=authority,
        fence=fence,
        monitor=monitor,
        theta=prepared.theta,
        outer_state=prepared.outer_state,
        param_index=prepared.param_index,
        device=prepared.device,
    )
    waiter = ControlWaiter(runtime_run, authority, fence, renewer)
    if monitor is not None:
        monitor.start_cycle()

    base_version = control.global_model.version
    last_pre_quorum: tuple[int, int, int] | None = None
    while base_version < target:
        renewer.raise_if_failed()
        control = authority.observe_control()
        try:
            require_open_leader(
                control,
                fence,
                expected_version=base_version,
                max_clock_skew_seconds=config.leader.max_clock_skew_seconds,
                observed_at=time.time(),
            )
        except AuthorityFenceError:
            return False
        removed = cleanup_stale_global_epochs(
            runtime_run.paths,
            fence,
            control.global_model,
            monitor,
        )
        if removed:
            _event(monitor, "stale_epoch_cleanup_completed", removed_paths=removed)
        if capacity_service is not None:
            for action in capacity_service.tick():
                _event(monitor, "dynamic_capacity_action", action=action)
        scan = _scan_authority(authority, base_version)
        pre_quorum = (base_version, len(scan.all_ids), len(scan.published))
        if pre_quorum != last_pre_quorum:
            _event(
                monitor,
                "pre_quorum_scan",
                base_global_version=base_version,
                declaration_count=len(scan.all_ids),
                published_count=len(scan.published),
                quorum_min=config.sync.quorum_min,
                quorum_max=config.sync.quorum_max,
            )
            last_pre_quorum = pre_quorum
        if len(scan.published) < config.sync.quorum_min:
            try:
                waiter.until(
                    waiter.monotonic() + config.sync.scan_interval_seconds,
                    expected_version=base_version,
                )
            except GraceInterrupted:
                return False
            continue
        control = authority.observe_control()
        try:
            require_open_leader(
                control,
                fence,
                expected_version=base_version,
                max_clock_skew_seconds=config.leader.max_clock_skew_seconds,
                observed_at=time.time(),
            )
        except AuthorityFenceError:
            return False
        try:
            frozen = collect_staged_grace(
                scan,
                quorum_min=config.sync.quorum_min,
                quorum_max=config.sync.quorum_max,
                grace_seconds=config.sync.quorum_collection_grace_seconds,
                expected_version=base_version,
                scan=lambda: _scan_authority(authority, base_version),
                wait_until=waiter.until,
                monitor=monitor,
                monotonic=waiter.monotonic,
            )
        except GraceInterrupted:
            return False
        control = authority.observe_control()
        try:
            require_open_leader(
                control,
                fence,
                expected_version=base_version,
                max_clock_skew_seconds=config.leader.max_clock_skew_seconds,
                observed_at=time.time(),
            )
        except AuthorityFenceError:
            return False
        if frozen is None:
            continue
        _event(
            monitor,
            "candidates_frozen",
            base_global_version=base_version,
            candidate_ids=[item.learner_id for item in frozen.candidates],
            excluded_learner_ids=frozen.excluded_learner_ids,
        )
        try:
            merge_started_at = merge_service.monotonic()
            result = merge_frozen_with_recovery(
                runtime_run,
                authority,
                fence,
                renewer,
                monitor,
                merge_service,
                base_global_version=base_version,
                candidates=frozen.candidates,
            )
        except AuthorityFenceError:
            return False
        except NormalMergeError as exc:
            authority.transition_to_error(
                fence,
                reason=f"normal merge failed: {exc}",
                observed_at=time.time(),
                max_clock_skew_seconds=config.leader.max_clock_skew_seconds,
            )
            _event(monitor, "normal_merge_error", error=str(exc))
            raise
        merge_duration = merge_service.monotonic() - merge_started_at
        base_version = result.global_model.version
        if base_version > target:
            raise RuntimeError("normal merge committed beyond the configured horizon")
        validation_record = None
        if validation_runner is not None and validation_runner.is_due(global_version=base_version):
            validation_record = validation_runner.run_and_publish(
                global_model=result.global_model,
                global_parameters=merge_service.theta,
                syncer_owner_id=fence.owner_id,
                leader_epoch=fence.epoch,
            )
        if monitor is not None:
            try:
                monitor.global_model_committed(
                    global_model=result.global_model,
                    candidates=frozen.candidates,
                    outer_relative_path=result.outer_relative_path,
                    merge_duration_seconds=merge_duration,
                    validation_record=validation_record,
                )
            except Exception as exc:
                monitor.error(
                    "Syncer monitor cycle failed",
                    global_version=base_version,
                    error_category=type(exc).__name__,
                )
    return True


def merge_frozen_with_recovery(
    runtime_run: RuntimeRun,
    authority: SyncerAuthority,
    fence: LeaderFence,
    renewer: Any,
    monitor: Any,
    merge_service: MergeService,
    *,
    base_global_version: int,
    candidates: tuple[SyncerContribution, ...],
) -> MergeResult:
    """Retry only resource failures against one immutable candidate freeze."""

    deadline: float | None = None
    while True:
        renewer.raise_if_failed()
        require_open_leader(
            authority.observe_control(),
            fence,
            expected_version=base_global_version,
            max_clock_skew_seconds=runtime_run.config.leader.max_clock_skew_seconds,
            observed_at=merge_service.wall_clock(),
        )
        try:
            return merge_service.merge_once(
                base_global_version=base_global_version,
                candidates=candidates,
            )
        except RetryableMergeError as exc:
            if deadline is None:
                deadline = (
                    merge_service.monotonic()
                    + runtime_run.config.leader.learner_recovery_wait_seconds
                )
            remaining = deadline - merge_service.monotonic()
            _event(
                monitor,
                "normal_merge_resource_retry",
                category=exc.category,
                stage=exc.stage,
                remaining_seconds=max(0.0, remaining),
            )
            if remaining <= 0.0:
                raise NormalMergeError(
                    "resource recovery exhausted: "
                    f"category={exc.category}, stage={exc.stage}, error={exc}"
                ) from exc
            if exc.category == "torch_out_of_memory" and torch.cuda.is_available():
                torch.cuda.empty_cache()
            delay = min(runtime_run.config.sync.scan_interval_seconds, remaining)
            wait = getattr(renewer, "wait", None)
            if wait is None:
                merge_service.sleep(delay)
            elif wait(delay):
                renewer.raise_if_failed()
                raise AuthorityFenceError("normal merge recovery was interrupted") from exc


def prepare_fresh_leader(
    runtime_run: RuntimeRun,
    authority: SyncerAuthority,
    fence: LeaderFence,
    renewer: Any,
    monitor: Any,
) -> PreparedLeaderState:
    """Clean stale epochs and validate the current pair before fenced business work."""

    config = runtime_run.config
    renewer.raise_if_failed()
    control = authority.observe_control()
    state = control.run_state
    if (
        state.phase not in {"open", "preclosing", "draining"}
        or state.leader_owner_id != fence.owner_id
        or state.leader_epoch != fence.epoch
        or state.leader_lease_expires_at is None
        or state.leader_lease_expires_at <= time.time() + config.leader.max_clock_skew_seconds
    ):
        raise AuthorityFenceError("fresh leader preparation lost its mutable leader fence")
    removed = cleanup_stale_global_epochs(
        runtime_run.paths,
        fence,
        control.global_model,
        monitor,
    )
    if removed:
        _event(monitor, "stale_epoch_cleanup_completed", removed_paths=removed)
    target = config.sync.stop_after_outer_steps
    if control.global_model.version > target:
        reason = "authority global version exceeds configured horizon"
        authority.transition_to_error(
            fence,
            reason=reason,
            observed_at=time.time(),
            max_clock_skew_seconds=config.leader.max_clock_skew_seconds,
        )
        _event(
            monitor,
            "normal_horizon_error",
            current_global_version=control.global_model.version,
            target_global_version=target,
        )
        raise RuntimeError(reason)

    renewer.raise_if_failed()
    device = _syncer_device(config)
    model = load_causal_lm(config.model)
    model.to(device)
    param_index = build_param_index(model, model_name_or_path=config.model.name_or_path)
    retained_model = model if config.validation.enabled else None
    if retained_model is None:
        del model
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    try:
        theta, outer_state = _load_committed_state(
            runtime_run,
            control.global_model,
            param_index,
            device,
        )
    except (OSError, RuntimeError, ValueError) as exc:
        authority.transition_to_error(
            fence,
            reason=f"committed global load failed: {exc}",
            observed_at=time.time(),
            max_clock_skew_seconds=config.leader.max_clock_skew_seconds,
        )
        raise
    renewer.raise_if_failed()
    return PreparedLeaderState(control, theta, outer_state, param_index, device, retained_model)


def _scan_authority(authority: SyncerAuthority, base_version: int) -> ContributionScan:
    """Materialize and classify one exact-base contribution query."""

    return contribution_scan(authority.list_base_contributions(base_version))


def _load_committed_state(
    runtime_run: RuntimeRun,
    global_model: GlobalModel,
    param_index: dict[str, Any],
    device: torch.device,
) -> tuple[torch.Tensor, dict[str, torch.Tensor]]:
    """Load a referenced file pair with bounded temporary-absence recovery."""

    dtype = dtype_from_name(runtime_run.config.syncer.compute_dtype)
    deadline = time.monotonic() + runtime_run.config.leader.learner_recovery_wait_seconds
    while True:
        try:
            theta = load_global_weights_flat(
                runtime_run.paths.shared_root,
                global_model.weight_relative_path,
                param_index,
                device=device,
                dtype=dtype,
            )
            outer_state = load_outer_state(
                runtime_run.paths.shared_root,
                f"{global_model.weight_relative_path}.outer",
                runtime_run.config.outer_optimizer,
                int(param_index["total_numel"]),
                global_model.version,
                device=device,
                dtype=dtype,
            )
            return theta, outer_state
        except (OSError, RuntimeError, ValueError):
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                raise
            time.sleep(min(runtime_run.config.sync.scan_interval_seconds, remaining))


def _syncer_device(config: Any) -> torch.device:
    """Resolve the configured Syncer device without changing model policy."""

    if config.syncer.device == "cpu":
        return torch.device("cpu")
    if config.syncer.device == "cuda":
        return torch.device("cuda")
    return choose_device()


def _event(monitor: Any, event_type: str, **fields: object) -> None:
    """Write one active Syncer debug event or feed an explicit test sink."""

    if monitor is not None:
        monitor.event(event_type, **fields)
