"""Normal Syncer merge computation and file-before-SQL publication."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from typing import Any

import torch

from ...modeling.outer_optim import outer_optimizer_step
from ...protocol.merge import normalized_update_weights, weighted_average_tensors
from ...storage.artifact_cleanup import cleanup_global_versions
from ...storage.atomic_io import ensure_durable_directory_chain, publish_create_only_bytes
from ...storage.authority import (
    AuthorityFenceError,
    GlobalModel,
    LeaderFence,
    SyncerAuthority,
    SyncerContribution,
)
from ...storage.run_initializer import RuntimeRun
from ...storage.paths import UPDATE_NAMESPACE_BATCH_SIZE, ensure_update_namespace_batch
from ...storage.tensor_codec import (
    dtype_from_name,
    encode_global_weights,
    encode_outer_state,
    load_update_vector,
)


class NormalMergeError(RuntimeError):
    """Report a stable input, computation, or artifact-publication failure."""


class RetryableMergeError(RuntimeError):
    """Report one bounded resource failure before global CAS begins."""

    def __init__(self, *, category: str, stage: str, cause: BaseException) -> None:
        """Retain the original resource category and failed pre-CAS stage."""

        self.category = category  # Stable recovery classification.
        self.stage = stage  # Exact pre-CAS operation that failed.
        super().__init__(f"{category} during {stage}: {cause}")


@dataclass(frozen=True)
class MergeResult:
    """Return the committed pointer and deterministic selected identities."""

    global_model: GlobalModel  # Sole committed ``G+1`` pointer.
    selected_learner_ids: tuple[str, ...]  # Freeze-order identities.
    outer_relative_path: str  # Matching committed-version optimizer sidecar path.


class MergeService:
    """Own one leader epoch's current parameters and normal merge operation."""

    def __init__(
        self,
        *,
        runtime_run: RuntimeRun,
        authority: SyncerAuthority,
        fence: LeaderFence,
        monitor: Any,
        theta: torch.Tensor,
        outer_state: dict[str, torch.Tensor],
        param_index: dict[str, Any],
        device: torch.device,
        monotonic: Any = time.monotonic,
        wall_clock: Any = time.time,
        sleep: Any = time.sleep,
    ) -> None:
        """Bind immutable runtime inputs and mutable committed in-memory state."""

        self.runtime_run = runtime_run  # Final-root config, run record, and paths.
        self.authority = authority  # Main-thread Syncer authority connection.
        self.fence = fence  # Current owner/epoch business-write fence.
        self.monitor = monitor  # Optional owner-provided Syncer diagnostics.
        self.theta = theta  # Current committed global in compute dtype.
        self.outer_state = outer_state  # Matching committed outer state.
        self.param_index = param_index  # Deterministic in-memory parameter structure.
        self.device = device  # Reduction and optimizer device.
        self.monotonic = monotonic  # Bounded referenced-artifact retry clock.
        self.wall_clock = wall_clock  # Lease-safety observation clock.
        self.sleep = sleep  # Bounded referenced-artifact retry wait.

    def merge_once(
        self,
        *,
        base_global_version: int,
        candidates: tuple[SyncerContribution, ...],
    ) -> MergeResult:
        """Merge one frozen current-base candidate set and commit exactly ``G+1``."""

        selected = tuple(sorted(candidates, key=lambda item: item.learner_id))
        self._validate_candidates(base_global_version, selected)
        stage = "candidate_reduction"
        try:
            weights = normalized_update_weights(
                (
                    (
                        candidate.learner_id,
                        self._snapshot_steps(candidate),
                        self._snapshot_tokens(candidate),
                    )
                    for candidate in selected
                )
            )
            compute_dtype = dtype_from_name(self.runtime_run.config.syncer.compute_dtype)
            vectors = (
                self._load_candidate(candidate, dtype=compute_dtype) for candidate in selected
            )
            averaged = weighted_average_tensors(
                vectors,
                (weights[candidate.learner_id] for candidate in selected),
            )
            stage = "outer_optimizer"
            next_theta, next_outer = outer_optimizer_step(
                self.theta,
                self.theta - averaged,
                self.outer_state,
                self.runtime_run.config.outer_optimizer,
            )
            stage = "output_encoding"
            publish_dtype = dtype_from_name(self.runtime_run.config.syncer.publish_dtype)
            weight_payload = encode_global_weights(
                next_theta,
                self.param_index,
                dtype=publish_dtype,
            )
            target_version = base_global_version + 1
            outer_payload = encode_outer_state(
                next_outer,
                self.runtime_run.config.outer_optimizer,
                expected_numel=int(self.param_index["total_numel"]),
                expected_version=target_version,
                dtype=publish_dtype,
            )
            stage = "retained_state"
            retained_theta = (
                next_theta.detach()
                .to(dtype=publish_dtype)
                .to(device=self.device, dtype=compute_dtype)
            )
            retained_outer = {
                name: value.detach()
                .to(dtype=publish_dtype if value.is_floating_point() else value.dtype)
                .to(
                    device=self.device,
                    dtype=compute_dtype if value.is_floating_point() else value.dtype,
                )
                for name, value in next_outer.items()
            }
        except torch.OutOfMemoryError as exc:
            raise RetryableMergeError(
                category="torch_out_of_memory",
                stage=stage,
                cause=exc,
            ) from exc
        except (OSError, RuntimeError, ValueError) as exc:
            raise NormalMergeError(str(exc)) from exc

        paths = self.runtime_run.paths
        self._require_current_open(base_global_version)
        attempt_uuid = str(uuid.uuid4())
        weight_path = paths.global_path(
            self.fence.epoch,
            self.fence.owner_id,
            target_version,
            attempt_uuid,
        )
        outer_path = paths.outer_path(weight_path)
        stage = "update_namespace"
        try:
            self._prepare_target_namespace(target_version)
            stage = "global_directory"
            ensure_durable_directory_chain(
                weight_path.parent,
                durable_ancestor=paths.shared_root,
            )
            stage = "weight_publication"
            publish_create_only_bytes(weight_path, weight_payload)
            stage = "outer_publication"
            publish_create_only_bytes(outer_path, outer_payload)
        except FileExistsError as exc:
            _event(
                self.monitor,
                "normal_publication_uuid_collision",
                weight_relative_path=paths.relative(weight_path),
            )
            raise RetryableMergeError(
                category="publication_os_error",
                stage=stage,
                cause=exc,
            ) from exc
        except OSError as exc:
            raise RetryableMergeError(
                category="publication_os_error",
                stage=stage,
                cause=exc,
            ) from exc
        self._require_current_open(base_global_version)
        committed = self.authority.commit_normal_global(
            self.fence,
            base_global_version=base_global_version,
            weight_relative_path=paths.relative(weight_path),
            max_clock_skew_seconds=(self.runtime_run.config.leader.max_clock_skew_seconds),
        )

        self.theta = retained_theta
        self.outer_state = retained_outer
        removed = cleanup_global_versions(
            paths,
            committed,
            self.monitor,
            keep_versions=2,
        )
        if removed:
            _event(
                self.monitor,
                "global_version_cleanup_completed",
                global_version=committed.version,
                keep_versions=2,
                removed_paths=removed,
            )
        identities = tuple(candidate.learner_id for candidate in selected)
        return MergeResult(committed, identities, paths.relative(outer_path))

    def _prepare_target_namespace(self, target_version: int) -> None:
        """Make the target version's update directory durable before global visibility."""

        paths = self.runtime_run.paths
        stop = self.runtime_run.config.sync.stop_after_outer_steps
        if target_version >= stop:
            return
        if target_version % UPDATE_NAMESPACE_BATCH_SIZE == 0:
            ensure_update_namespace_batch(
                paths,
                first_version=target_version,
                stop_after_outer_steps=stop,
            )
            return
        directory = paths.update_directory(target_version)
        if directory.is_symlink() or not directory.is_dir():
            raise RuntimeError(f"update namespace is unavailable for g{target_version}")

    def _validate_candidates(
        self,
        base_global_version: int,
        candidates: tuple[SyncerContribution, ...],
    ) -> None:
        """Reject a non-current, unordered, incomplete, or out-of-quorum freeze."""

        config = self.runtime_run.config.sync
        if not config.quorum_min <= len(candidates) <= config.quorum_max:
            raise NormalMergeError("frozen candidate count is outside the configured quorum")
        identities = tuple(candidate.learner_id for candidate in candidates)
        if identities != tuple(sorted(identities)) or len(set(identities)) != len(identities):
            raise NormalMergeError("frozen candidates must have unique sorted identities")
        for candidate in candidates:
            if candidate.base_global_version != base_global_version:
                raise NormalMergeError("historical-base candidate reached the normal merge")
            if candidate.payload_relative_path is None:
                raise NormalMergeError("declaration-only row reached the normal merge")
            self._snapshot_steps(candidate)
            self._snapshot_tokens(candidate)

    def _load_candidate(
        self,
        candidate: SyncerContribution,
        *,
        dtype: torch.dtype,
    ) -> torch.Tensor:
        """Load one referenced payload with bounded temporary-absence recovery."""

        if candidate.payload_relative_path is None:
            raise NormalMergeError("candidate payload path is missing")
        deadline = self.monotonic() + self.runtime_run.config.leader.learner_recovery_wait_seconds
        while True:
            try:
                return load_update_vector(
                    self.runtime_run.paths.shared_root,
                    candidate.payload_relative_path,
                    self.param_index,
                    device=self.device,
                    dtype=dtype,
                )
            except torch.OutOfMemoryError:
                raise
            except (OSError, RuntimeError, ValueError):
                remaining = deadline - self.monotonic()
                if remaining <= 0.0:
                    raise
                self.sleep(min(self.runtime_run.config.sync.scan_interval_seconds, remaining))

    def _require_current_open(self, base_global_version: int) -> None:
        """Fresh-read the global, phase, owner, epoch, and safe lease boundary."""

        observation = self.authority.observe_control()
        state = observation.run_state
        safe_after = self.wall_clock() + self.runtime_run.config.leader.max_clock_skew_seconds
        if (
            observation.global_model.version != base_global_version
            or state.phase != "open"
            or state.leader_owner_id != self.fence.owner_id
            or state.leader_epoch != self.fence.epoch
            or state.leader_lease_expires_at is None
            or state.leader_lease_expires_at <= safe_after
        ):
            raise AuthorityFenceError("normal merge lost its global, phase, or leader fence")

    @staticmethod
    def _snapshot_steps(candidate: SyncerContribution) -> int:
        """Return the schema-complete positive snapshot step count."""

        value = candidate.steps_since_base_at_snapshot
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise NormalMergeError("candidate snapshot steps are invalid")
        return value

    @staticmethod
    def _snapshot_tokens(candidate: SyncerContribution) -> int:
        """Return the schema-complete positive snapshot token count."""

        value = candidate.token_from_base_at_snapshot
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise NormalMergeError("candidate snapshot tokens are invalid")
        return value


def _event(monitor: Any, event_type: str, **fields: object) -> None:
    """Write a Syncer debug event only when an active monitor or test sink exists."""

    if monitor is not None:
        monitor.event(event_type, **fields)
