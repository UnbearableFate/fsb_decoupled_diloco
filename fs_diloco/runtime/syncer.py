"""Fenced Full Protocol syncer composition and merge loop."""

from __future__ import annotations

import hashlib
import json
import os
import signal
import sqlite3
import time
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from ..core.run_descriptor import LoadedRunDescriptor
from ..observability.logging_utils import ActorTelemetryWriter
from ..protocol.authority import MergeFenceConflict
from ..protocol.contributor import ContributorFence
from ..protocol.cycle_receipt import (
    CycleReceipt,
    canonical_receipt_relative_path,
    contributor_fence_namespace,
)
from ..protocol.data_cursor import ContributorResumeState
from ..protocol.proposal import FullUpdateProposal
from ..storage.admission import (
    AdmissionRequestObservation,
    admission_request_error,
    admission_request_sha256,
    archive_disposed_admission_request,
    dispose_invalid_admission_request,
    iter_admission_requests,
    publish_admission_disposition,
    publish_admission_rejection,
    publish_admission_response,
    repair_rejected_admission_control,
)
from ..storage.allocation_local import (
    iter_allocation_local_termination_receipt_paths,
    read_allocation_local_termination_receipt,
    read_allocation_local_wrapper_manifest,
)
from ..storage.atomic_io import atomic_write_json, publish_immutable_bytes, safe_read_json
from ..storage.authority import (
    AuthoritySchemaError,
    CommandConflictError,
    LeaderAuthority,
    LeaderSession,
    MembershipFenceError,
    is_retryable_sqlite_contention,
)
from ..storage.control import ControlPublisher
from ..storage.leader_lease import StaleLeaderTokenError
from .pbs_scheduler import PBSScheduler

if TYPE_CHECKING:
    import torch


class AdmissionInvariantError(RuntimeError):
    """An internal admission invariant failed and must terminate this candidate."""


ALLOCATION_LOCAL_AUTHORIZATION_TTL_SECONDS = 300.0


def _authorize_allocation_local_replacements(
    loaded: LoadedRunDescriptor,
    authority: LeaderAuthority,
    leader: LeaderSession,
    telemetry: ActorTelemetryWriter,
    receipt_directory: Path,
) -> None:
    """Consume valid immutable SIGKILL receipts through the current fenced leader."""

    manifest = read_allocation_local_wrapper_manifest(
        loaded.paths.allocation_local_wrapper_manifest_json
    )
    if (
        manifest.run_id != loaded.descriptor["run_id"]
        or manifest.descriptor_sha256 != loaded.descriptor["descriptor_sha256"]
        or manifest.pbs_job_id != os.environ.get("PBS_JOBID")
    ):
        raise RuntimeError("allocation-local wrapper manifest identity mismatches")
    consumed_digests = {
        str(row["termination_receipt_sha256"])
        for row in authority.read.launch_requests()
        if row["termination_receipt_sha256"] is not None
    }
    for path in iter_allocation_local_termination_receipt_paths(receipt_directory):
        if path.stem in consumed_digests:
            continue
        try:
            observation = read_allocation_local_termination_receipt(path)
            wrapper = manifest.participants.get(observation.receipt.rank)
            if wrapper is None:
                raise ValueError("termination receipt rank is absent from wrapper manifest")
            launch = leader.authorize_allocation_local_replacement(
                command_id=f"authorize-allocation-local-{observation.receipt.content_sha256}",
                receipt=observation.receipt,
                expected_descriptor_sha256=str(loaded.descriptor["descriptor_sha256"]),
                expected_wrapper_hostname=str(wrapper["hostname"]),
                expected_wrapper_pid=int(wrapper["wrapper_pid"]),
                expected_wrapper_capability_sha256=str(wrapper["wrapper_capability_sha256"]),
                authorization_ttl_seconds=ALLOCATION_LOCAL_AUTHORIZATION_TTL_SECONDS,
            )
        except (OSError, ValueError, CommandConflictError, MembershipFenceError) as exc:
            telemetry.event(
                "allocation_local_replacement_rejected",
                receipt_path=str(path),
                error_type=type(exc).__name__,
                error=str(exc)[:256],
            )
            continue
        authority.committed_leader_lease(leader.token)
        telemetry.event(
            "allocation_local_replacement_authorized",
            receipt_path=str(path),
            request_id=str(launch["request_id"]),
            stream_id=int(launch["stream_id"]),
            replace_instance_id=str(launch["replace_instance_id"]),
        )


def _normal_merge_quorum_max(*, pending_count: int, quorum_min: int, quorum_max: int) -> int:
    """Reserve another complete quorum when the pending backlog can commit twice."""

    return quorum_min if pending_count >= 2 * quorum_min else quorum_max


def _wait_for_merge_candidates(
    authority: LeaderAuthority,
    renewer: Any,
    telemetry: ActorTelemetryWriter,
    *,
    quorum_min: int,
    quorum_max: int,
    grace_seconds: float,
    poll_seconds: float,
    ingest: Callable[[], None],
    monotonic: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Collect extra pending contributors for one bounded post-quorum grace window."""

    initial_count = len(authority.read.pending_update_contributor_keys())
    if initial_count < quorum_min or initial_count >= quorum_max:
        return initial_count

    started_at = monotonic()
    deadline = started_at + grace_seconds
    current_count = initial_count
    telemetry.event(
        "merge_collection_started",
        initial_contributors=initial_count,
        quorum_min=quorum_min,
        quorum_max=quorum_max,
        grace_seconds=grace_seconds,
    )
    reason = "grace_expired"
    while current_count < quorum_max:
        remaining = deadline - monotonic()
        if remaining <= 0.0:
            break
        renewer.raise_if_failed()
        previous_count = current_count
        ingest()
        current_count = len(authority.read.pending_update_contributor_keys())
        if current_count >= quorum_max:
            reason = "quorum_max_reached"
            break
        if current_count > previous_count:
            continue
        remaining = deadline - monotonic()
        if remaining <= 0.0:
            break
        sleep(min(poll_seconds, remaining))
    telemetry.event(
        "merge_collection_finished",
        initial_contributors=initial_count,
        final_contributors=current_count,
        quorum_min=quorum_min,
        quorum_max=quorum_max,
        grace_seconds=grace_seconds,
        elapsed_seconds=monotonic() - started_at,
        reason=reason,
    )
    return current_count


def _pause_candidate_at_fault_boundary(
    authority: LeaderAuthority,
    leader: LeaderSession,
    renewer: Any,
    *,
    version: int,
) -> None:
    """Expose a deterministic process-fault boundary outside SQLite transactions."""

    raw_target = os.environ.get("FS_DILOCO_FAULT_PAUSE_AFTER_COMMITTED_VERSION")
    if raw_target is None:
        return
    try:
        target = int(raw_target)
    except ValueError as exc:
        raise ValueError(
            "FS_DILOCO_FAULT_PAUSE_AFTER_COMMITTED_VERSION must be a nonnegative integer"
        ) from exc
    if target < 0:
        raise ValueError(
            "FS_DILOCO_FAULT_PAUSE_AFTER_COMMITTED_VERSION must be a nonnegative integer"
        )
    marker_value = os.environ.get("FS_DILOCO_FAULT_PAUSE_MARKER_PATH")
    if not marker_value:
        raise ValueError(
            "FS_DILOCO_FAULT_PAUSE_MARKER_PATH is required with the fault pause boundary"
        )
    marker = Path(marker_value)
    if version < target or marker.exists():
        return
    with renewer.quiesce_for_fault_injection():
        authority.assert_outside_transaction()
        atomic_write_json(
            marker,
            {
                "pid": os.getpid(),
                "epoch": leader.token.epoch,
                "owner_id": leader.token.owner_id,
                "committed_version": int(version),
                "sqlite_transaction_active": False,
                "lease_renewer_quiesced": True,
            },
        )
        os.kill(os.getpid(), signal.SIGSTOP)
    authority.assert_outside_transaction()


def run_fenced_syncer(
    loaded: LoadedRunDescriptor,
    authority: LeaderAuthority,
    leader: LeaderSession,
    control: ControlPublisher,
    *,
    attempt_id: str,
    renewer: Any,
    telemetry: ActorTelemetryWriter,
    allocation_local_sigkill_receipt_dir: Path | None = None,
) -> None:
    """Run admission, merge, capacity, maintenance, and close under one leader token."""

    import torch

    from ..storage.tensor_codec import dtype_from_name, load_global_weights_flat, load_outer_state
    from .learner_control import configured_global_work_target_reached
    from .services import (
        DynamicCapacityService,
        MaintenanceService,
        MergeAttemptStatus,
        MergeService,
        TerminalService,
        terminal_close_reason,
    )

    config = loaded.config
    paths = loaded.paths
    token = leader.token
    device = torch.device(
        "cuda"
        if config.syncer.device == "cuda"
        else ("cuda" if config.syncer.device == "auto" and torch.cuda.is_available() else "cpu")
    )
    telemetry.event("syncer_runtime_ready", epoch=token.epoch, device=str(device))
    renewer.raise_if_failed()
    leader.reconcile_merge_attempts(command_id=f"reconcile-merge-attempts-e{token.epoch}")
    latest = authority.read.latest_committed_version()
    data_binding = _prepare_run_data_artifact(
        loaded,
        authority,
        leader,
        renewer,
        telemetry,
        committed_global_exists=latest is not None,
    )
    if latest is None:
        genesis_started = time.monotonic()
        latest, theta, outer_state, param_index = _initialize_genesis(
            loaded,
            leader,
            device=device,
        )
        telemetry.event(
            "genesis_committed",
            publication_id=latest.publication_id,
            version=latest.version,
            recipe_sha256=(None if data_binding is None else data_binding.artifact.recipe_sha256),
            payload_sha256=(None if data_binding is None else data_binding.artifact.payload_sha256),
            payload_size_bytes=(
                None if data_binding is None else data_binding.artifact.payload_size_bytes
            ),
            block_count=(None if data_binding is None else data_binding.artifact.block_count),
            cache_status=(
                "synthetic" if data_binding is None else data_binding.artifact.cache_status
            ),
            duration_seconds=time.monotonic() - genesis_started,
        )
    else:
        param_index = json.loads(paths.param_index_json.read_text(encoding="utf-8"))
        theta = load_global_weights_flat(
            paths.shared_root,
            latest.weight_relative_path,
            param_index,
            expected_size=latest.weight_size,
            expected_sha256=latest.weight_sha256,
            expected_theta_sha256=latest.theta_sha256,
            device=device,
            dtype=dtype_from_name(config.syncer.compute_dtype),
        )
        outer_state = load_outer_state(
            paths.shared_root,
            latest.optim_relative_path,
            expected_size=latest.optim_size,
            expected_sha256=latest.optim_sha256,
            expected_theta_sha256=latest.theta_sha256,
            device=device,
            dtype=dtype_from_name(config.syncer.compute_dtype),
        )
        telemetry.event("authority_resumed", version=latest.version)
    control.publish_latest(latest)
    _pause_candidate_at_fault_boundary(
        authority,
        leader,
        renewer,
        version=latest.version,
    )
    terminal = authority.read.terminal_record()
    if terminal is not None:
        control.publish_terminal(terminal)
        return
    poll_seconds = float(config.sync.scan_interval_seconds)
    merge_service = MergeService(
        loaded=loaded,
        authority=authority,
        leader=leader,
        control=control,
        telemetry=telemetry,
        theta=theta,
        outer_state=outer_state,
        param_index=param_index,
        device=device,
    )
    capacity_service = (
        DynamicCapacityService(
            authority=authority,
            leader=leader,
            scheduler=PBSScheduler(),
            scaling=config.scaling,
            membership=config.membership,
            shared_root=paths.shared_root,
            descriptor_sha256=str(loaded.descriptor["descriptor_sha256"]),
        )
        if config.scaling.enabled
        else None
    )
    maintenance_service = MaintenanceService(
        authority=authority,
        leader=leader,
        paths=paths,
        config=loaded.config.maintenance,
        telemetry=telemetry,
    )
    while True:
        renewer.raise_if_failed()
        if allocation_local_sigkill_receipt_dir is not None:
            _authorize_allocation_local_replacements(
                loaded,
                authority,
                leader,
                telemetry,
                allocation_local_sigkill_receipt_dir,
            )
        _admit_requests(loaded, authority, leader, telemetry)
        _ingest_proposals(loaded, authority, leader, control, telemetry)
        latest = authority.read.latest_committed_version()
        assert latest is not None
        close_reason = terminal_close_reason(loaded, authority, version=latest.version)
        if close_reason is not None:
            terminal_service = TerminalService(
                loaded=loaded,
                authority=authority,
                leader=leader,
                control=control,
                telemetry=telemetry,
                merge=merge_service,
                ingest=lambda: _ingest_proposals(loaded, authority, leader, control, telemetry),
                admit_preclose=lambda cutoff: _admit_requests(
                    loaded,
                    authority,
                    leader,
                    telemetry,
                    created_at_lte=cutoff,
                ),
            )
            terminal = terminal_service.finalize(reason=close_reason)
            control.publish_terminal(terminal)
            maintenance_service.tick(force=True)
            telemetry.event("terminal_finalized", terminal=terminal)
            return
        manual_horizon_wait = (
            config.terminal.admission_close_policy == "manual"
            and configured_global_work_target_reached(config, latest.version)
        )
        if manual_horizon_wait:
            outcome: Any = MergeAttemptStatus.NO_BATCH
        else:
            pending_count = _wait_for_merge_candidates(
                authority,
                renewer,
                telemetry,
                quorum_min=config.sync.quorum_min,
                quorum_max=config.sync.quorum_max,
                grace_seconds=float(config.sync.quorum_collection_grace_seconds),
                poll_seconds=poll_seconds,
                ingest=lambda: _ingest_proposals(
                    loaded,
                    authority,
                    leader,
                    control,
                    telemetry,
                ),
            )
            outcome = merge_service.merge_once(
                quorum_min=config.sync.quorum_min,
                quorum_max=_normal_merge_quorum_max(
                    pending_count=pending_count,
                    quorum_min=config.sync.quorum_min,
                    quorum_max=config.sync.quorum_max,
                ),
                purpose="normal",
            )
        if capacity_service is not None:
            current = authority.read.latest_committed_version()
            assert current is not None
            actions = capacity_service.tick(
                global_version=current.version,
                eligible_contributors=len(authority.read.current_contributor_fences()),
                selected_contributors=merge_service.last_selected_contributors,
            )
            for action in actions:
                telemetry.event("dynamic_capacity_action", action=action)
        if isinstance(outcome, MergeAttemptStatus):
            if outcome is MergeAttemptStatus.NO_BATCH:
                time.sleep(poll_seconds)
        else:
            maintenance_service.tick()
            _pause_candidate_at_fault_boundary(
                authority,
                leader,
                renewer,
                version=outcome.version,
            )


def _prepare_run_data_artifact(
    loaded: LoadedRunDescriptor,
    authority: LeaderAuthority,
    leader: LeaderSession,
    renewer: Any,
    telemetry: ActorTelemetryWriter,
    *,
    committed_global_exists: bool,
) -> Any | None:
    """Prepare and fence the sole real-data artifact before model construction."""

    if loaded.config.data.dataset_name == "synthetic":
        return None
    from ..storage.data_artifact import (
        build_data_recipe,
        prepare_data_artifact,
        publish_data_artifact_binding,
        read_data_artifact_binding_payload,
        recipe_sha256,
    )

    recipe = build_data_recipe(loaded.config)
    recipe_digest = recipe_sha256(recipe)
    started = time.monotonic()
    telemetry.event(
        "data_cache_lookup_started",
        recipe_sha256=recipe_digest,
        payload_sha256=None,
        payload_size_bytes=None,
        block_count=None,
        cache_status="lookup",
        duration_seconds=0.0,
    )
    binding_payload = None
    binding_path = loaded.paths.data_artifact_json
    if binding_path.exists() or binding_path.is_symlink():
        binding_payload = read_data_artifact_binding_payload(loaded)
    elif committed_global_exists:
        raise RuntimeError("committed global state is missing its immutable data binding")
    build_started: float | None = None

    def record_progress(boundary: str) -> None:
        """Record the exact moment this process becomes the cache builder."""

        nonlocal build_started
        if boundary != "build_started":
            raise RuntimeError(f"unknown data artifact progress boundary: {boundary}")
        build_started = time.monotonic()
        telemetry.event(
            "data_cache_build_started",
            recipe_sha256=recipe_digest,
            payload_sha256=None,
            payload_size_bytes=None,
            block_count=None,
            cache_status="miss",
            duration_seconds=build_started - started,
        )

    artifact = prepare_data_artifact(
        loaded.config,
        expected_payload_sha256=(
            None if binding_payload is None else str(binding_payload["payload_sha256"])
        ),
        progress_hook=record_progress,
    )
    elapsed = time.monotonic() - started
    event = "data_cache_hit" if artifact.cache_status == "hit" else "data_cache_build_completed"
    telemetry.event(
        event,
        recipe_sha256=artifact.recipe_sha256,
        payload_sha256=artifact.payload_sha256,
        payload_size_bytes=artifact.payload_size_bytes,
        block_count=artifact.block_count,
        cache_status=artifact.cache_status,
        duration_seconds=(elapsed if build_started is None else time.monotonic() - build_started),
    )
    renewer.raise_if_failed()
    authority.committed_leader_lease(leader.token)
    binding = publish_data_artifact_binding(loaded, artifact)
    renewer.raise_if_failed()
    authority.committed_leader_lease(leader.token)
    telemetry.event(
        "data_binding_published",
        recipe_sha256=artifact.recipe_sha256,
        payload_sha256=artifact.payload_sha256,
        payload_size_bytes=artifact.payload_size_bytes,
        block_count=artifact.block_count,
        cache_status=artifact.cache_status,
        duration_seconds=time.monotonic() - started,
        binding_sha256=binding.payload["binding_sha256"],
    )
    return binding


def _initialize_genesis(
    loaded: LoadedRunDescriptor,
    leader: LeaderSession,
    *,
    device: torch.device,
) -> tuple[Any, torch.Tensor, dict[str, torch.Tensor], dict[str, Any]]:
    """Publish and commit the initial model and optimizer-only checkpoint pair."""

    from ..modeling.hf_model import load_causal_lm
    from ..modeling.outer_optim import init_outer_state
    from ..modeling.param_index import build_param_index, flatten_trainable_params
    from ..storage.tensor_codec import (
        dtype_from_name,
        encode_global_weights,
        encode_outer_state,
        load_global_weights_flat,
        load_outer_state,
    )

    config = loaded.config
    model = load_causal_lm(config.model)
    model.to(device)
    param_index = build_param_index(model, model_name_or_path=config.model.name_or_path)
    param_index_data = (
        json.dumps(param_index, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode("utf-8")
    publish_immutable_bytes(loaded.paths.param_index_json, param_index_data)
    theta = flatten_trainable_params(
        model,
        param_index,
        dtype=dtype_from_name(config.syncer.compute_dtype),
        device=device,
    )
    outer_state = init_outer_state(theta, config.outer_optimizer)
    publication_id = str(uuid.uuid4())
    weight_path = loaded.paths.epoch_weight_path(
        leader.token.epoch, leader.token.owner_id, 0, publication_id
    )
    optim_path = loaded.paths.epoch_outer_optim_path(
        leader.token.epoch, leader.token.owner_id, 0, publication_id
    )
    compute_dtype = dtype_from_name(config.syncer.compute_dtype)
    publish_dtype = dtype_from_name(config.syncer.publish_dtype)
    weight_payload, weight_theta_sha = encode_global_weights(
        theta,
        param_index,
        dtype=publish_dtype,
    )
    optim_payload = encode_outer_state(
        outer_state,
        theta_sha256=weight_theta_sha,
        dtype=publish_dtype,
    )
    weight_sha256 = hashlib.sha256(weight_payload).hexdigest()
    optim_sha256 = hashlib.sha256(optim_payload).hexdigest()
    leader.prepare_publication(
        command_id=f"initialize-genesis-{publication_id}-prepare",
        publication_id=publication_id,
        target_version=0,
        selection_batch_id=None,
        weight_relative_path=loaded.paths.relative(weight_path),
        weight_size=len(weight_payload),
        weight_sha256=weight_sha256,
        optim_relative_path=loaded.paths.relative(optim_path),
        optim_size=len(optim_payload),
        optim_sha256=optim_sha256,
        theta_sha256=weight_theta_sha,
    )
    publish_immutable_bytes(weight_path, weight_payload, known_sha256=weight_sha256)
    publish_immutable_bytes(optim_path, optim_payload, known_sha256=optim_sha256)
    committed = leader.commit_merge(
        command_id=f"initialize-genesis-{publication_id}-commit",
        publication_id=publication_id,
    )
    if isinstance(committed, MergeFenceConflict):
        raise RuntimeError("genesis unexpectedly encountered a membership fence conflict")
    if compute_dtype == publish_dtype:
        return committed, theta, outer_state, param_index
    committed_theta = load_global_weights_flat(
        loaded.paths.shared_root,
        committed.weight_relative_path,
        param_index,
        expected_size=committed.weight_size,
        expected_sha256=committed.weight_sha256,
        expected_theta_sha256=committed.theta_sha256,
        device=device,
        dtype=compute_dtype,
    )
    committed_outer_state = load_outer_state(
        loaded.paths.shared_root,
        committed.optim_relative_path,
        expected_size=committed.optim_size,
        expected_sha256=committed.optim_sha256,
        expected_theta_sha256=committed.theta_sha256,
        device=device,
        dtype=compute_dtype,
    )
    return committed, committed_theta, committed_outer_state, param_index


def _admit_requests(
    loaded: LoadedRunDescriptor,
    authority: LeaderAuthority,
    leader: LeaderSession,
    telemetry: ActorTelemetryWriter,
    *,
    created_at_lte: float | None = None,
) -> None:
    authority.committed_leader_lease(leader.token)
    _repair_current_admission_controls(loaded, authority, leader)
    if created_at_lte is not None:
        controller = authority.read.controller_status()
        if (
            controller["state"] != "preclosing"
            or controller["requested_at"] is None
            or float(controller["requested_at"]) != created_at_lte
        ):
            raise AdmissionInvariantError("preclose scan cutoff is not the durable close intent")
    for observation in iter_admission_requests(loaded.paths):
        if observation.original is None:
            telemetry.event(
                "admission_request_deferred",
                request_path=str(observation.path),
                error_type=observation.read_error_type,
                error_errno=observation.read_errno,
            )
            continue
        authority.committed_leader_lease(leader.token)
        try:
            _admit_observations_unprotected(loaded, authority, leader, telemetry, (observation,))
        except (AdmissionInvariantError, AuthoritySchemaError, StaleLeaderTokenError):
            raise
        except (OSError, RuntimeError) as exc:
            telemetry.event(
                "admission_request_deferred",
                request_path=str(observation.path),
                error_type=type(exc).__name__,
                error=str(exc)[:256],
            )


def _admit_observations_unprotected(
    loaded: LoadedRunDescriptor,
    authority: LeaderAuthority,
    leader: LeaderSession,
    telemetry: ActorTelemetryWriter,
    observations: tuple[AdmissionRequestObservation, ...],
) -> None:
    """Validate and disposition one batch of stable admission-file observations."""

    descriptor = loaded.descriptor
    for observation in observations:
        path = observation.path
        request = observation.payload
        original = observation.original
        identity = observation.identity
        if original is None or identity is None:
            raise RuntimeError("readable admission observation lost bytes or identity")
        invalid = (
            ("MalformedAdmissionRequest", "request is not a JSON object")
            if request is None
            else admission_request_error(
                request,
                run_id=str(descriptor["run_id"]),
                descriptor_sha256=str(descriptor["descriptor_sha256"]),
            )
        )
        if invalid is not None:
            error_type, message = invalid
            disposition = dispose_invalid_admission_request(
                loaded.paths,
                request_path=path,
                run_id=str(descriptor["run_id"]),
                descriptor_sha256=str(descriptor["descriptor_sha256"]),
                epoch=leader.token.epoch,
                owner_id=leader.token.owner_id,
                error_type=error_type,
                message=message,
                original=original,
                identity=identity,
            )
            telemetry.event(
                "admission_request_discarded",
                request_path=str(path),
                disposition_path=str(disposition),
                error_type=error_type,
            )
            continue
        request_sha = admission_request_sha256(request)
        disposition_path = loaded.paths.registration_disposition_path(request_sha)
        if disposition_path.is_file():
            disposition = safe_read_json(disposition_path)
            repair_rejected_admission_control(
                loaded.paths,
                request=request,
                disposition=disposition,
                epoch=leader.token.epoch,
                owner_id=leader.token.owner_id,
            )
            archive_disposed_admission_request(
                loaded.paths,
                request_path=path,
                request=request,
                original=original,
                identity=identity,
            )
            continue
        command_id = f"admit-{request_sha}"
        try:
            admission = leader.admit_incarnation(
                command_id=command_id,
                instance_id=str(request["instance_id"]),
                placement_id=str(request["placement_id"]),
                stream_id=int(request["stream_id"]),
                admission_token_sha256=str(request["admission_token_sha256"]),
                hostname=str(request["hostname"]),
                pid=int(request["pid"]),
                pbs_job_id=request.get("pbs_job_id"),
                bootstrap_slot=request.get("bootstrap_slot"),
                launch_request_id=request.get("launch_request_id"),
                replace_instance_id=request.get("replace_instance_id"),
                replacement_reason=(
                    "authorized_replacement"
                    if request.get("replace_instance_id") is not None
                    else None
                ),
                registration_created_at=float(request["created_at"]),
            )
            fence = admission.fence
            resume = admission.resume
        except (
            CommandConflictError,
            MembershipFenceError,
            ValueError,
        ) as exc:
            authority.committed_leader_lease(leader.token)
            rejection = publish_admission_rejection(
                loaded.paths,
                epoch=leader.token.epoch,
                owner_id=leader.token.owner_id,
                request=request,
                error_type=type(exc).__name__,
                message=str(exc),
            )
            publish_admission_disposition(
                loaded.paths,
                request=request,
                epoch=leader.token.epoch,
                owner_id=leader.token.owner_id,
                outcome="rejected",
                control_path=rejection,
                error_type=type(exc).__name__,
            )
            archive_disposed_admission_request(
                loaded.paths,
                request_path=path,
                request=request,
                original=original,
                identity=identity,
            )
            telemetry.event(
                "admission_rejected",
                request_path=str(path),
                error_type=type(exc).__name__,
                error=str(exc),
            )
            continue
        if fence not in authority.read.current_contributor_fences():
            raise AdmissionInvariantError(
                "admission command returned a fence that is no longer current"
            )
        authority.committed_leader_lease(leader.token)
        actor_id = fence.instance_id
        attempt_id = fence.instance_id
        persisted_resume = _existing_admission_resume(
            loaded,
            leader,
            fence=fence,
            actor_id=actor_id,
            attempt_id=attempt_id,
        )
        if persisted_resume is not None:
            resume = persisted_resume
        response = publish_admission_response(
            loaded.paths,
            epoch=leader.token.epoch,
            owner_id=leader.token.owner_id,
            request=request,
            fence=fence,
            resume=resume,
        )
        publish_admission_disposition(
            loaded.paths,
            request=request,
            epoch=leader.token.epoch,
            owner_id=leader.token.owner_id,
            outcome="admitted",
            control_path=response,
            fence=fence,
        )
        archive_disposed_admission_request(
            loaded.paths,
            request_path=path,
            request=request,
            original=original,
            identity=identity,
        )
        telemetry.event("learner_admitted", request_path=str(path), response_path=str(response))


def _repair_current_admission_controls(
    loaded: LoadedRunDescriptor,
    authority: LeaderAuthority,
    leader: LeaderSession,
) -> None:
    """Project current authority fences into the successor epoch admission controls."""

    descriptor = loaded.descriptor
    current_fences = authority.read.current_contributor_fences()
    current_keys = {fence.stable_contributor_key for fence in current_fences}
    current_directory = (
        loaded.paths.epoch_membership_dir(leader.token.epoch, leader.token.owner_id)
        / "admissions"
        / "current"
    )
    if current_directory.is_dir():
        for pointer_path in current_directory.glob("*.json"):
            if pointer_path.stem not in current_keys:
                tombstone = {
                    "kind": "superseded",
                    "run_id": descriptor["run_id"],
                    "leader_epoch": leader.token.epoch,
                    "leader_owner_id": leader.token.owner_id,
                    "stable_contributor_key": pointer_path.stem,
                }
                if safe_read_json(pointer_path) != tombstone:
                    atomic_write_json(pointer_path, tombstone)
    for fence in current_fences:
        actor_id = fence.instance_id
        attempt_id = fence.instance_id
        request = {
            "run_id": descriptor["run_id"],
            "descriptor_sha256": descriptor["descriptor_sha256"],
            "instance_id": fence.instance_id,
        }
        resume = _existing_admission_resume(
            loaded,
            leader,
            fence=fence,
            actor_id=actor_id,
            attempt_id=attempt_id,
        )
        if resume is None:
            progress = authority.read.contributor_progress(fence.stable_contributor_key)
            resume = _resume_from_progress(fence, progress)
        publish_admission_response(
            loaded.paths,
            epoch=leader.token.epoch,
            owner_id=leader.token.owner_id,
            request=request,
            fence=fence,
            resume=resume,
        )


def _existing_admission_resume(
    loaded: LoadedRunDescriptor,
    leader: LeaderSession,
    *,
    fence: ContributorFence,
    actor_id: str,
    attempt_id: str,
) -> ContributorResumeState | None:
    """Recover a current epoch response only when its identity and fence are exact."""

    response_path = loaded.paths.epoch_admission_response_path(
        leader.token.epoch,
        leader.token.owner_id,
        actor_id,
        attempt_id,
        contributor_fence_namespace(fence),
    )
    existing = safe_read_json(response_path)
    if existing is None:
        if response_path.exists():
            raise RuntimeError("existing admission response is malformed")
        return None
    expected = {
        "run_id": loaded.descriptor["run_id"],
        "descriptor_sha256": loaded.descriptor["descriptor_sha256"],
        "actor_id": actor_id,
        "attempt_id": attempt_id,
        "leader_epoch": leader.token.epoch,
        "leader_owner_id": leader.token.owner_id,
    }
    if set(existing) != {*expected, "fence", "resume"} or any(
        existing.get(key) != value for key, value in expected.items()
    ):
        raise RuntimeError("existing admission response identity is invalid")
    if ContributorFence.from_dict(existing.get("fence")) != fence:
        raise RuntimeError("existing admission response does not match current fence")
    resume_payload = existing.get("resume")
    if not isinstance(resume_payload, dict) or set(resume_payload) != {
        "cursor",
        "last_receipt_id",
        "last_receipt_sha256",
        "last_update_id",
        "next_cycle_seq",
        "stream_epoch",
    }:
        raise RuntimeError("existing admission response resume state is invalid")
    try:
        return ContributorResumeState(
            cursor=resume_payload["cursor"],
            last_receipt_id=resume_payload["last_receipt_id"],
            last_receipt_sha256=resume_payload["last_receipt_sha256"],
            last_update_id=resume_payload["last_update_id"],
            next_cycle_seq=resume_payload["next_cycle_seq"],
            stream_epoch=resume_payload["stream_epoch"],
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError("existing admission response resume state is invalid") from exc


def _resume_from_progress(fence: ContributorFence, progress: Any) -> ContributorResumeState:
    """Derive the next stream cursor and receipt link from durable contributor progress."""

    return ContributorResumeState(
        cursor=0 if progress is None else progress.data_cursor,
        last_receipt_id=None if progress is None else progress.last_receipt_id,
        last_receipt_sha256=None if progress is None else progress.last_receipt_sha256,
        last_update_id=None if progress is None else progress.last_update_id,
        next_cycle_seq=1 if progress is None else progress.last_cycle_seq + 1,
        stream_epoch=fence.stream_epoch,
    )


def _terminal_snapshot_allows_proposal(
    proposal: FullUpdateProposal,
    *,
    controller: dict[str, Any],
    terminal_fences: tuple[dict[str, Any], ...],
) -> bool:
    """Apply the terminal fence snapshot before proposal metadata ingestion."""

    state = controller.get("state")
    if state in {"open", "preclosing"}:
        return True
    if state not in {"closing", "draining"}:
        return False
    for row in terminal_fences:
        if row.get("stable_contributor_key") != proposal.stable_contributor_key:
            continue
        try:
            fence = ContributorFence.from_dict(json.loads(str(row["fence_json"])))
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise AuthoritySchemaError("terminal contributor fence is malformed") from exc
        if fence != proposal.contributor_fence:
            return False
        terminal_state = row.get("state")
        return terminal_state == "awaiting_ack" or (
            terminal_state == "acked" and row.get("final_update_id") == proposal.update_id
        )
    return False


def _current_proposal_from_pointer(
    loaded: LoadedRunDescriptor,
    fence: ContributorFence,
) -> FullUpdateProposal | None:
    """Read the single current proposal named by a contributor's repairable pointer."""

    pointer = safe_read_json(loaded.paths.update_pointer_path(fence.stable_contributor_key))
    if pointer is None:
        return None
    fields = {
        "run_id",
        "stable_contributor_key",
        "cycle_seq",
        "update_id",
        "proposal_path",
        "proposal_sha256",
        "fence",
    }
    if set(pointer) != fields:
        raise ValueError("proposal pointer fields do not match the current schema")
    pointer_fence = ContributorFence.from_dict(pointer["fence"])
    if pointer_fence != fence:
        return None
    update_id = pointer["update_id"]
    cycle_seq = pointer["cycle_seq"]
    if not isinstance(update_id, str):
        raise ValueError("proposal pointer update_id must be a string")
    if isinstance(cycle_seq, bool) or not isinstance(cycle_seq, int) or cycle_seq < 1:
        raise ValueError("proposal pointer cycle_seq must be a positive integer")
    proposal_sha256 = pointer["proposal_sha256"]
    if (
        not isinstance(proposal_sha256, str)
        or len(proposal_sha256) != 64
        or any(character not in "0123456789abcdef" for character in proposal_sha256)
    ):
        raise ValueError("proposal pointer SHA-256 must be a lowercase digest")
    expected_path = f"updates/proposals/{fence.stable_contributor_key}/{update_id}.json"
    if (
        pointer["run_id"] != loaded.descriptor["run_id"]
        or pointer["stable_contributor_key"] != fence.stable_contributor_key
        or pointer["proposal_path"] != expected_path
    ):
        raise ValueError("proposal pointer identity is invalid")
    raw_proposal = safe_read_json(loaded.paths.shared_root / expected_path)
    if raw_proposal is None:
        raise ValueError("proposal pointer target is missing or malformed")
    proposal = FullUpdateProposal.from_dict(raw_proposal)
    if (
        proposal.run_id != loaded.descriptor["run_id"]
        or proposal.stable_contributor_key != fence.stable_contributor_key
        or proposal.contributor_fence != fence
        or proposal.cycle_seq != cycle_seq
        or proposal.update_id != update_id
        or proposal.immutable_sha256() != proposal_sha256
    ):
        raise ValueError("proposal pointer target identity is invalid")
    return proposal


def _ingest_proposals(
    loaded: LoadedRunDescriptor,
    authority: LeaderAuthority,
    leader: LeaderSession,
    control: ControlPublisher,
    telemetry: ActorTelemetryWriter,
) -> None:
    """Ingest receipts and every current proposal before reconsidering a merge."""

    current_fences = authority.read.current_contributor_fences()
    observed_receipts: dict[str, CycleReceipt] = {}
    for fence in current_fences:
        progress = authority.read.contributor_progress(fence.stable_contributor_key)
        sequences = (
            (1,) if progress is None else (progress.last_cycle_seq, progress.last_cycle_seq + 1)
        )
        for sequence in sequences:
            canonical_path = loaded.paths.shared_root / canonical_receipt_relative_path(
                fence, sequence
            )
            path = canonical_path
            if not path.exists():
                continue
            try:
                receipt = CycleReceipt.from_json(path.read_bytes())
                if receipt.contributor_fence != fence or receipt.cycle_seq != sequence:
                    raise ValueError("receipt object does not match its current fence path")
                leader.ingest_cycle_receipt(
                    command_id=f"receipt-{receipt.immutable_sha256()}", receipt=receipt
                )
                observed_receipts[receipt.receipt_id] = receipt
                if not receipt.proposal_expected:
                    control.publish_receipt_ack(
                        receipt,
                        descriptor_sha256=str(loaded.descriptor["descriptor_sha256"]),
                    )
            except (AuthoritySchemaError, CommandConflictError, StaleLeaderTokenError):
                raise
            except sqlite3.OperationalError as exc:
                if not is_retryable_sqlite_contention(exc):
                    raise
                telemetry.event(
                    "receipt_ingest_rejected",
                    path=str(path),
                    error_type=type(exc).__name__,
                    error=str(exc),
                )
            except (MembershipFenceError, OSError, ValueError) as exc:
                telemetry.event(
                    "receipt_ingest_rejected",
                    path=str(path),
                    error_type=type(exc).__name__,
                    error=str(exc),
                )
    pointer_fences = tuple(
        fence
        for fence in current_fences
        if loaded.paths.update_pointer_path(fence.stable_contributor_key).exists()
    )
    if pointer_fences:
        controller = authority.read.controller_status()
        pending_keys = set(authority.read.pending_update_contributor_keys())
        terminal_fences = (
            authority.read.terminal_contributor_fences()
            if controller.get("state") not in {"open", "preclosing"}
            else ()
        )
        ordered_fences = sorted(
            pointer_fences,
            key=lambda fence: (
                fence.stable_contributor_key in pending_keys,
                fence.stable_contributor_key,
            ),
        )
        for fence in ordered_fences:
            pointer_path = loaded.paths.update_pointer_path(fence.stable_contributor_key)
            try:
                proposal = _current_proposal_from_pointer(loaded, fence)
                if proposal is None:
                    continue
                if not _terminal_snapshot_allows_proposal(
                    proposal,
                    controller=controller,
                    terminal_fences=terminal_fences,
                ):
                    telemetry.event(
                        "proposal_disposition",
                        update_id=proposal.update_id,
                        disposition="stale_fence",
                    )
                    continue
                disposition = leader.ingest_proposal(
                    command_id=f"proposal-{proposal.immutable_sha256()}", proposal=proposal
                )
                if disposition.value in {"accepted", "exact_replay"}:
                    receipt = observed_receipts.get(proposal.cycle_receipt_id)
                    if receipt is not None:
                        if receipt.immutable_sha256() != proposal.cycle_receipt_sha256:
                            raise ValueError("proposal receipt acknowledgement identity mismatched")
                        control.publish_receipt_ack(
                            receipt,
                            descriptor_sha256=str(loaded.descriptor["descriptor_sha256"]),
                        )
                if disposition.value not in {"accepted", "exact_replay"}:
                    telemetry.event(
                        "proposal_disposition",
                        update_id=proposal.update_id,
                        disposition=disposition.value,
                    )
            except (AuthoritySchemaError, CommandConflictError, StaleLeaderTokenError):
                raise
            except sqlite3.OperationalError as exc:
                if not is_retryable_sqlite_contention(exc):
                    raise
                telemetry.event(
                    "proposal_ingest_rejected",
                    path=str(pointer_path),
                    error_type=type(exc).__name__,
                    error=str(exc),
                )
            except (MembershipFenceError, OSError, ValueError) as exc:
                telemetry.event(
                    "proposal_ingest_rejected",
                    path=str(pointer_path),
                    error_type=type(exc).__name__,
                    error=str(exc),
                )
