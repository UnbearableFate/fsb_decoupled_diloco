"""Three-state training runtime backed only by the four-table authority."""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

import torch

from ..modeling.hf_data import Batch, build_indexed_batch_iterator
from ..modeling.hf_model import choose_device, load_causal_lm
from ..modeling.param_index import (
    build_param_index,
    flatten_trainable_params,
    load_flat_into_model,
)
from ..modeling.training import LocalOptimizerSet, build_local_optimizer_set
from ..observability.logging_utils import ActorTelemetryWriter
from ..observability.monitor import Monitor
from ..protocol.data_cursor import IndexedBlockCursor
from ..storage.authority import (
    AuthorityFenceError,
    LearnerAuthority,
    LearnerObservation,
)
from ..storage.artifact_cleanup import cleanup_learner_updates
from ..storage.data_artifact import DataArtifactReader, load_data_artifact
from ..storage.run_initializer import RuntimeRun
from ..storage.tensor_codec import (
    dtype_from_name,
    load_global_weights_flat,
    load_global_weights_into_model,
    load_outer_state,
    publish_local_update,
)
from .adoption import (
    prepare_predicted_successor,
    rebase_post_publish_delta,
    reconcile_predicted_successor,
)
from .learner_control import (
    GlobalAction,
    LearnerState,
    SuccessfulStepPollCounter,
    classify_global,
)

if TYPE_CHECKING:
    from .learner_entrypoint import RegisteredLearner


class LearnerLoop:
    """Own one registered Learner's process-local training state."""

    def __init__(
        self,
        runtime_run: RuntimeRun,
        authority: LearnerAuthority,
        registration: "RegisteredLearner",
        telemetry: ActorTelemetryWriter,
    ) -> None:
        """Construct model and data state from only current global and stable progress."""

        self.runtime_run = runtime_run  # Immutable config, run record, and paths.
        self.config = runtime_run.config  # Sole resolved runtime configuration.
        self.paths = runtime_run.paths  # Canonical final-root paths.
        self.authority = authority  # Process-owned Learner authority connection.
        self.registration = registration  # Fresh identity and registered slot.
        self.telemetry = telemetry  # Non-authoritative process diagnostics.
        self.device = choose_device()  # Model and adapter compute device.
        self.monitor = Monitor(  # Sole optional detail and loss-snapshot owner.
            runtime_run,
            telemetry,
            actor_kind="learner",
            actor_id=registration.learner_id,
            device=self.device,
        )
        self.model = load_causal_lm(self.config.model)  # Sole trainable model instance.
        self.model.to(self.device)
        self.param_index = build_param_index(  # Deterministic in-memory tensor structure.
            self.model,
            model_name_or_path=self.config.model.name_or_path,
        )
        self.base_version = self._load_latest_startup_global()  # Successfully loaded base.
        self.monitor.record_key_event("global_model_loaded", version=self.base_version)
        self.completed_local_steps = (  # Stable cumulative scheduler coordinate.
            registration.slot.completed_local_optimizer_steps
        )
        self.optimizer_set = build_local_optimizer_set(  # Live disjoint local optimizer groups.
            self.model,
            self.config.inner_optimizer,
            completed_local_steps=self.completed_local_steps,
        )
        self.cursor = registration.slot.resume_cursor  # Next stable data batch coordinate.
        indexed_cursor = IndexedBlockCursor(
            seed=self.config.training.seed,
            block_index=self.cursor,
            stream_id=registration.stream_id,
            stream_count=self.config.membership.stream_pool_size,
        )
        self.data_reader: DataArtifactReader | None = None  # Real-data mapped artifact owner.
        if self.config.data.dataset_name != "synthetic":
            self.data_reader = DataArtifactReader(load_data_artifact(self.config))
        self.batch_iterator: Iterator[Batch] | None = build_indexed_batch_iterator(
            self.config,
            cursor=indexed_cursor,
            block_reader=self.data_reader,
        )
        self.state = LearnerState.INNER_TRAINING  # Current stable training state.
        self.inner_cycle_progress = 0  # Successful steps in the required base cycle.
        self.steps_since_base = 0  # Effective local steps represented by current lineage.
        self.tokens_since_base = 0  # Effective tokens represented by current lineage.
        self.poll_counter = SuccessfulStepPollCounter(
            self.config.learner.inner_cycle_poll_interval_steps
        )
        self.published_anchor: torch.Tensor | None = None  # Exact committed update snapshot.
        self.predicted_anchor: torch.Tensor | None = None  # Exact prediction-start snapshot.
        self.training_released = False  # Guards cleanup before non-training waits.
        self.liveness_interval_seconds = min(  # Low-frequency owner evidence cadence.
            60.0,
            self.config.membership.heartbeat_dead_after_seconds / 3.0,
        )
        self.next_liveness_at = (  # Monotonic boundary; never persisted as protocol state.
            time.monotonic() + self.liveness_interval_seconds
        )
        self.force_poll = False  # Converts a lost liveness fence into a fresh full query.
        self.monitor.record_state_transition(LearnerState.INNER_TRAINING.value)

    def run(self) -> None:
        """Execute stable states until version ``K`` is observed and acknowledged."""

        completed = False
        try:
            observation, action = self._observe_classified()
            if action is not GlobalAction.CURRENT:
                if self._handle_noncurrent(observation, action):
                    completed = True
                    return
            while True:
                if self.state is LearnerState.INNER_TRAINING:
                    completed = self._run_inner_training()
                elif self.state is LearnerState.DECLARED_CONTINUING:
                    completed = self._run_declared_continuing()
                else:
                    completed = self._run_published_continuing()
                if completed:
                    return
        except Exception:
            self.monitor.record_state_transition("error")
            raise
        finally:
            if completed:
                self.monitor.record_state_transition("completed")
            self.release_training()
            self.monitor.finish()

    def _run_inner_training(self) -> bool:
        """Finish one full base cycle, polling only by successful-step count."""

        while self.inner_cycle_progress < self.config.training.inner_steps:
            self._train_one_step()
            self.inner_cycle_progress += 1
            if self.poll_counter.record_success() or self.force_poll:
                self.force_poll = False
                observation, action = self._observe_classified()
                self.poll_counter.reset_after_poll()
                if action is not GlobalAction.CURRENT:
                    return self._handle_noncurrent(observation, action)
        observation, action = self._observe_classified()
        self.poll_counter.reset_after_poll()
        if action is not GlobalAction.CURRENT:
            return self._handle_noncurrent(observation, action)
        try:
            self.authority.declare_inner_cycle(
                stream_id=self.registration.stream_id,
                learner_id=self.registration.learner_id,
                base_global_version=self.base_version,
                resume_cursor=self.cursor,
                completed_local_optimizer_steps=self.completed_local_steps,
            )
        except AuthorityFenceError:
            observation, action = self._observe_classified()
            if action is GlobalAction.CURRENT:
                raise
            return self._handle_noncurrent(observation, action)
        self.monitor.record_key_event(
            "inner_cycle_completed",
            base_global_version=self.base_version,
        )
        self.state = LearnerState.DECLARED_CONTINUING
        self.monitor.record_state_transition(self.state.value)
        self.poll_counter = SuccessfulStepPollCounter(
            self.config.learner.local_continue_poll_interval
        )
        self.telemetry.event(
            "inner_cycle_declared",
            base_global_version=self.base_version,
            resume_cursor=self.cursor,
            completed_local_optimizer_steps=self.completed_local_steps,
        )
        return False

    def _run_declared_continuing(self) -> bool:
        """Train in exact short intervals until declaration quorum permits publication."""

        while True:
            observation, action = self._observe_classified()
            self.poll_counter.reset_after_poll()
            if action is not GlobalAction.CURRENT:
                return self._handle_noncurrent(observation, action)
            contribution = observation.contribution
            if contribution is None or contribution.payload_relative_path is not None:
                raise RuntimeError("declared state lacks its empty contribution")
            if observation.declaration_count >= self.config.sync.quorum_min:
                return self._publish_update()
            for _step in range(self.config.learner.local_continue_poll_interval):
                self._train_one_step()
                self.poll_counter.record_success()
                if self.force_poll:
                    break
            forced = self.force_poll
            self.force_poll = False
            if not forced and self.poll_counter.steps_since_poll != self.poll_counter.interval:
                raise AssertionError("declared-state polling interval did not complete exactly")

    def _publish_update(self) -> bool:
        """Publish one UUID payload before atomically filling contribution metadata."""

        observation, action = self._observe_classified()
        if action is not GlobalAction.CURRENT:
            return self._handle_noncurrent(observation, action)
        if observation.declaration_count < self.config.sync.quorum_min:
            return False
        snapshot = flatten_trainable_params(
            self._model(),
            self.param_index,
            device=self.device,
            dtype=dtype_from_name(self.config.io.tensor_dtype),
        )
        snapshot_steps = self.steps_since_base
        snapshot_tokens = self.tokens_since_base
        attempt_uuid = str(uuid.uuid4())
        payload_path = self.paths.update_path(
            self.base_version,
            self.registration.learner_id,
            attempt_uuid,
        )
        publish_local_update(
            payload_path,
            snapshot,
            self.param_index,
            dtype=dtype_from_name(self.config.io.tensor_dtype),
        )
        relative_path = self.paths.relative(payload_path)
        try:
            self.authority.publish_local_update(
                stream_id=self.registration.stream_id,
                learner_id=self.registration.learner_id,
                base_global_version=self.base_version,
                payload_relative_path=relative_path,
                steps_since_base_at_snapshot=snapshot_steps,
                token_from_base_at_snapshot=snapshot_tokens,
                resume_cursor=self.cursor,
                completed_local_optimizer_steps=self.completed_local_steps,
            )
        except AuthorityFenceError:
            observation, action = self._observe_classified()
            if action is GlobalAction.CURRENT:
                raise
            return self._handle_noncurrent(observation, action)
        self.monitor.record_key_event(
            "update_published",
            base_global_version=self.base_version,
        )
        strategy = self.config.learner.global_adoption_strategy
        final_base = self.base_version == self.config.sync.stop_after_outer_steps - 1
        if final_base or strategy == "replace":
            self.monitor.record_state_transition("post_publish_wait")
        self.monitor.emit_learner_cycle(
            base_global_version=self.base_version,
            update_relative_path=relative_path,
            steps_since_base_at_snapshot=snapshot_steps,
            tokens_since_base_at_snapshot=snapshot_tokens,
            resume_cursor=self.cursor,
            completed_local_optimizer_steps=self.completed_local_steps,
        )
        # The fresh flat snapshot is immutable, and publication never mutates it.
        self.published_anchor = snapshot
        self.predicted_anchor = None
        self.steps_since_base = 0
        self.tokens_since_base = 0
        self.telemetry.event(
            "local_update_published",
            base_global_version=self.base_version,
            payload_relative_path=relative_path,
            steps_since_base_at_snapshot=snapshot_steps,
            token_from_base_at_snapshot=snapshot_tokens,
        )
        observation: LearnerObservation | None = None
        if final_base or strategy == "replace":
            time.sleep(self.config.learner.post_publish_latest_wait_seconds)
            observation, action = self._observe_classified()
            if action is not GlobalAction.CURRENT:
                return self._handle_noncurrent(observation, action)
        elif strategy == "predict_post_publish_global":
            observation, action = self._observe_classified()
            if action is not GlobalAction.CURRENT:
                return self._handle_noncurrent(observation, action)
        if final_base:
            self.monitor.record_state_transition("final_wait")
            self.release_training()
            return self._final_wait()
        self.state = LearnerState.PUBLISHED_CONTINUING
        self.monitor.record_state_transition(self.state.value)
        self.poll_counter = SuccessfulStepPollCounter(
            self.config.learner.local_continue_poll_interval
        )
        if strategy == "predict_post_publish_global":
            if observation is None:
                raise AssertionError("prediction requires its fresh post-publication observation")
            self._prepare_prediction(observation)
        return False

    def _run_published_continuing(self) -> bool:
        """Idle or train speculatively until the state machine sees a newer global."""

        strategy = self.config.learner.global_adoption_strategy
        while True:
            if strategy == "replace":
                time.sleep(float(self.config.learner.local_continue_poll_interval))
            else:
                for _step in range(self.config.learner.local_continue_poll_interval):
                    self._train_one_step()
                    self.poll_counter.record_success()
                    if self.force_poll:
                        break
                forced = self.force_poll
                self.force_poll = False
                if not forced and self.poll_counter.steps_since_poll != self.poll_counter.interval:
                    raise AssertionError(
                        "published-state polling interval did not complete exactly"
                    )
            observation, action = self._observe_classified()
            self.poll_counter.reset_after_poll()
            if action is GlobalAction.CURRENT:
                continue
            if action is GlobalAction.DIRECT_SUCCESSOR and strategy != "replace":
                self._adopt_successor(observation)
                return False
            return self._handle_noncurrent(observation, action)

    def _train_one_step(self) -> None:
        """Run one optimizer step without reading training tensors on the host."""

        model = self._model()
        optimizer_set = self._optimizer_set()
        optimizer_set.zero_grad(set_to_none=True)
        device_losses: list[torch.Tensor] = []
        tokens = 0
        accumulation = self.config.training.gradient_accumulation_steps
        capture_snapshot_loss = (
            self.monitor.enabled and self.steps_since_base + 1 == self.config.training.inner_steps
        )
        model.train()
        for _micro_batch in range(accumulation):
            batch = next(self._batches()).to(self.device)
            output = model(
                input_ids=batch.input_ids,
                labels=batch.labels,
                use_cache=False,
            )
            if output.loss is None:
                raise RuntimeError("model did not return a training loss")
            (output.loss / accumulation).backward()
            if capture_snapshot_loss:
                device_losses.append(output.loss.detach())
            tokens += batch.num_tokens
        snapshot_last_step_loss = (
            torch.stack(device_losses).mean() if capture_snapshot_loss else None
        )
        if self.config.training.grad_clip is not None:
            torch.nn.utils.clip_grad_norm_(
                model.parameters(),
                self.config.training.grad_clip,
            )
        optimizer_set.step()
        optimizer_set.step_schedulers()
        self.completed_local_steps += 1
        self.steps_since_base += 1
        self.tokens_since_base += tokens
        self.cursor += accumulation
        if snapshot_last_step_loss is not None:
            self.monitor.record_snapshot_last_step_loss(snapshot_last_step_loss)
        try:
            self._maybe_record_liveness()
        except AuthorityFenceError:
            self.force_poll = True

    def _observe_classified(self) -> tuple[LearnerObservation, GlobalAction]:
        """Read one complete observation and fresh-reread an apparent regression."""

        observation = self.authority.observe(
            stream_id=self.registration.stream_id,
            learner_id=self.registration.learner_id,
            base_global_version=self.base_version,
        )
        action = classify_global(
            base_version=self.base_version,
            global_version=observation.global_model.version,
            target_version=self.config.sync.stop_after_outer_steps,
        )
        if action is GlobalAction.REGRESSION_ERROR:
            observation = self.authority.observe(
                stream_id=self.registration.stream_id,
                learner_id=self.registration.learner_id,
                base_global_version=self.base_version,
            )
            action = classify_global(
                base_version=self.base_version,
                global_version=observation.global_model.version,
                target_version=self.config.sync.stop_after_outer_steps,
            )
            if action is GlobalAction.REGRESSION_ERROR:
                raise RuntimeError("authority global version regressed below the Learner base")
        self._validate_control_observation(observation, action)
        if action is GlobalAction.CURRENT:
            try:
                self._maybe_record_liveness()
            except AuthorityFenceError:
                observation = self.authority.observe(
                    stream_id=self.registration.stream_id,
                    learner_id=self.registration.learner_id,
                    base_global_version=self.base_version,
                )
                action = classify_global(
                    base_version=self.base_version,
                    global_version=observation.global_model.version,
                    target_version=self.config.sync.stop_after_outer_steps,
                )
                self._validate_control_observation(observation, action)
                if action is GlobalAction.CURRENT:
                    raise
        if action is not GlobalAction.CURRENT:
            _cleanup_observed_learner_updates(
                self.runtime_run,
                self.registration.learner_id,
                self.telemetry,
                global_version=observation.global_model.version,
            )
        return observation, action

    def _validate_control_observation(
        self,
        observation: LearnerObservation,
        action: GlobalAction,
    ) -> None:
        """Enforce phase, horizon, and current-owner invariants at query boundaries."""

        state = observation.run_state
        if state.phase == "error":
            raise RuntimeError(f"run entered error: {state.close_reason}")
        if action is GlobalAction.HORIZON_ERROR:
            raise RuntimeError("authority global version exceeds configured horizon")
        if action is not GlobalAction.COMPLETE:
            if state.phase != "open":
                raise RuntimeError("run left open phase before reaching the global horizon")
            if (
                observation.slot.current_learner_id != self.registration.learner_id
                or observation.slot.owner_state != "active"
            ):
                raise AuthorityFenceError("Learner is no longer the active current owner")

    def _handle_noncurrent(
        self,
        observation: LearnerObservation,
        action: GlobalAction,
    ) -> bool:
        """Apply completion or direct replacement outside adapter version selection."""

        if action is GlobalAction.COMPLETE:
            self.release_training()
            self._wait_for_terminal_ack()
            return True
        if action in {GlobalAction.DIRECT_SUCCESSOR, GlobalAction.JUMP_REPLACE}:
            self._direct_replace(observation)
            return False
        raise RuntimeError(f"unhandled global action: {action.value}")

    def _direct_replace(self, observation: LearnerObservation) -> None:
        """Discard old lineage work and restart a full cycle from fresh global ``G``."""

        new_version = observation.global_model.version
        target = self.config.sync.stop_after_outer_steps
        if not self.base_version < new_version < target:
            raise RuntimeError("direct replace requires X < G < K")
        discarded_steps = self.steps_since_base
        discarded_tokens = self.tokens_since_base
        self._load_global_into_model(observation.global_model.weight_relative_path)
        self.base_version = new_version
        self.monitor.discard_learner_cycle()
        self.monitor.record_key_event("global_model_loaded", version=new_version)
        self.optimizer_set = build_local_optimizer_set(
            self._model(),
            self.config.inner_optimizer,
            completed_local_steps=self.completed_local_steps,
        )
        self.state = LearnerState.INNER_TRAINING
        self.monitor.record_state_transition(self.state.value)
        self.inner_cycle_progress = 0
        self.steps_since_base = 0
        self.tokens_since_base = 0
        self.published_anchor = None
        self.predicted_anchor = None
        self.poll_counter = SuccessfulStepPollCounter(
            self.config.learner.inner_cycle_poll_interval_steps
        )
        self.telemetry.event(
            "global_direct_replace",
            version=new_version,
            discarded_steps=discarded_steps,
            discarded_tokens=discarded_tokens,
        )

    def _prepare_prediction(self, observation: LearnerObservation) -> None:
        """Install a predicted successor and reset optimizer moments at its anchor."""

        if observation.global_model.version != self.base_version:
            raise RuntimeError("prediction preparation requires an unchanged current global")
        dtype = dtype_from_name(self.config.syncer.compute_dtype)
        current_local = flatten_trainable_params(
            self._model(),
            self.param_index,
            device=self.device,
            dtype=dtype,
        )
        current_global = self._load_global_flat(
            observation.global_model.weight_relative_path,
            dtype=dtype,
        )
        outer_state = self._load_outer(
            f"{observation.global_model.weight_relative_path}.outer",
            expected_version=observation.global_model.version,
            dtype=dtype,
        )
        predicted = prepare_predicted_successor(
            current_local,
            current_global,
            outer_state,
            self.config.outer_optimizer,
            quorum_min=self.config.sync.quorum_min,
        )
        load_flat_into_model(self._model(), predicted, self.param_index)
        self.predicted_anchor = predicted.detach().clone()
        self.published_anchor = None
        self.optimizer_set = build_local_optimizer_set(
            self._model(),
            self.config.inner_optimizer,
            completed_local_steps=self.completed_local_steps,
        )
        self.telemetry.event("predicted_successor_prepared", base_global_version=self.base_version)

    def _adopt_successor(self, observation: LearnerObservation) -> None:
        """Carry exactly one adapter anchor's local work to direct successor ``X+1``."""

        new_version = observation.global_model.version
        if new_version != self.base_version + 1:
            raise RuntimeError("parameter adapters require the direct successor")
        dtype = dtype_from_name(self.config.syncer.compute_dtype)
        current_local = flatten_trainable_params(
            self._model(),
            self.param_index,
            device=self.device,
            dtype=dtype,
        )
        successor = self._load_global_flat(
            observation.global_model.weight_relative_path,
            dtype=dtype,
        )
        strategy = self.config.learner.global_adoption_strategy
        if strategy == "rebase_post_publish_delta":
            if self.published_anchor is None:
                raise RuntimeError("rebase requires the exact published anchor")
            outcome = rebase_post_publish_delta(
                current_local,
                self.published_anchor.to(device=self.device, dtype=dtype),
                successor,
            )
        elif strategy == "predict_post_publish_global":
            if self.predicted_anchor is None:
                raise RuntimeError("prediction reconciliation requires its anchor")
            outcome = reconcile_predicted_successor(
                current_local,
                self.predicted_anchor.to(device=self.device, dtype=dtype),
                successor,
            )
        else:
            raise RuntimeError("replace strategy must use direct replacement")
        load_flat_into_model(self._model(), outcome.parameters, self.param_index)
        self.base_version = new_version
        self.monitor.record_key_event("global_model_loaded", version=new_version)
        self.state = LearnerState.INNER_TRAINING
        self.monitor.record_state_transition(self.state.value)
        self.inner_cycle_progress = 0
        self.published_anchor = None
        self.predicted_anchor = None
        self.poll_counter = SuccessfulStepPollCounter(
            self.config.learner.inner_cycle_poll_interval_steps
        )
        self.telemetry.event(
            "global_successor_adopted",
            version=new_version,
            strategy=strategy,
            carried_steps=self.steps_since_base,
            carried_tokens=self.tokens_since_base,
            carried_delta_norm=outcome.carried_delta_norm,
        )

    def _final_wait(self) -> bool:
        """Wait before every final global query without training or SQLite cursors."""

        target = self.config.sync.stop_after_outer_steps
        while True:
            time.sleep(self.config.learner.final_wait_poll_seconds)
            observation, action = self._observe_classified()
            if action is GlobalAction.CURRENT and self.base_version == target - 1:
                continue
            if action is GlobalAction.COMPLETE:
                self._wait_for_terminal_ack()
                return True
            raise RuntimeError("FINAL_WAIT observed an invalid global transition")

    def _wait_for_terminal_ack(self) -> None:
        """Wait for the draining participant row, write its ack, and exit."""

        _wait_for_terminal_ack(
            self.runtime_run,
            self.authority,
            self.registration,
            self.telemetry,
            base_version=self.base_version,
            cursor=self.cursor,
            completed_local_steps=self.completed_local_steps,
        )

    def _load_latest_startup_global(self) -> int:
        """Load a fresh current global, rereading authority after temporary absence."""

        deadline = time.monotonic() + self.config.leader.learner_recovery_wait_seconds
        while True:
            current = self.authority.read_global_model()
            if current.version > self.config.sync.stop_after_outer_steps:
                raise RuntimeError("authority global version exceeds configured horizon")
            try:
                load_global_weights_into_model(
                    self.paths.shared_root,
                    current.weight_relative_path,
                    self._model(),
                    self.param_index,
                )
            except FileNotFoundError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(self.config.sync.scan_interval_seconds)
                continue
            return current.version

    def _load_global_into_model(self, relative_path: str) -> None:
        """Load one freshly observed non-startup global with bounded recovery."""

        self._retry_missing_artifact(
            lambda: load_global_weights_into_model(
                self.paths.shared_root,
                relative_path,
                self._model(),
                self.param_index,
            )
        )

    def _load_global_flat(self, relative_path: str, *, dtype: torch.dtype) -> torch.Tensor:
        """Load one committed global vector with bounded missing-file recovery."""

        return self._retry_missing_artifact(
            lambda: load_global_weights_flat(
                self.paths.shared_root,
                relative_path,
                self.param_index,
                device=self.device,
                dtype=dtype,
            )
        )

    def _load_outer(
        self,
        relative_path: str,
        *,
        expected_version: int,
        dtype: torch.dtype,
    ) -> dict[str, torch.Tensor]:
        """Load one committed outer sidecar with bounded missing-file recovery."""

        return self._retry_missing_artifact(
            lambda: load_outer_state(
                self.paths.shared_root,
                relative_path,
                self.config.outer_optimizer,
                int(self.param_index["total_numel"]),
                expected_version,
                device=self.device,
                dtype=dtype,
            )
        )

    def _retry_missing_artifact(self, operation: Any) -> Any:
        """Retry temporary referenced-file absence within the directed recovery window."""

        deadline = time.monotonic() + self.config.leader.learner_recovery_wait_seconds
        while True:
            try:
                return operation()
            except FileNotFoundError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(self.config.sync.scan_interval_seconds)

    def _maybe_record_liveness(self) -> None:
        """Advance only the owner timestamp when its monotonic cadence is due."""

        now = time.monotonic()
        if now < self.next_liveness_at:
            return
        self.authority.record_liveness(
            stream_id=self.registration.stream_id,
            learner_id=self.registration.learner_id,
        )
        self.next_liveness_at = now + self.liveness_interval_seconds

    def _model(self) -> torch.nn.Module:
        """Return the live model or reject use after training-resource release."""

        if self.model is None:
            raise RuntimeError("training model has already been released")
        return self.model

    def _optimizer_set(self) -> LocalOptimizerSet:
        """Return the live optimizer set or reject use after resource release."""

        if self.optimizer_set is None:
            raise RuntimeError("inner optimizer set has already been released")
        return self.optimizer_set

    def _batches(self) -> Iterator[Batch]:
        """Return the live batch iterator or reject use after resource release."""

        if self.batch_iterator is None:
            raise RuntimeError("training data iterator has already been released")
        return self.batch_iterator

    def release_training(self) -> None:
        """Release mapped data, model, optimizer, and anchors exactly once."""

        if self.training_released:
            return
        if self.data_reader is not None:
            self.data_reader.close()
            self.data_reader = None
        if self.model is not None:
            self.model.to("cpu")
        self.model = None
        self.optimizer_set = None
        self.batch_iterator = None
        self.published_anchor = None
        self.predicted_anchor = None
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        self.training_released = True


def _wait_for_terminal_ack(
    runtime_run: RuntimeRun,
    authority: LearnerAuthority,
    registration: "RegisteredLearner",
    telemetry: ActorTelemetryWriter,
    *,
    base_version: int,
    cursor: int,
    completed_local_steps: int,
) -> None:
    """Wait for one draining participant and commit its final stable progress."""

    config = runtime_run.config
    target = config.sync.stop_after_outer_steps
    while True:
        observation = authority.observe(
            stream_id=registration.stream_id,
            learner_id=registration.learner_id,
            base_global_version=min(base_version, target),
        )
        if observation.global_model.version > target:
            raise RuntimeError("authority global version exceeds configured horizon")
        if observation.global_model.version != target:
            raise RuntimeError("terminal phase observed before the global horizon")
        state = observation.run_state
        slot = observation.slot
        if state.phase == "error":
            raise RuntimeError(f"run entered error: {state.close_reason}")
        if state.phase == "finalized":
            return
        if slot.current_learner_id != registration.learner_id:
            raise AuthorityFenceError("Learner lost its slot before terminal acknowledgement")
        if state.phase == "draining" and slot.owner_state == "draining":
            if slot.terminal_resolution == "acked":
                return
            if slot.terminal_generation != state.terminal_generation:
                raise RuntimeError("slot terminal generation does not match run state")
            authority.acknowledge_terminal(
                stream_id=registration.stream_id,
                learner_id=registration.learner_id,
                terminal_generation=state.terminal_generation,
                target_global_version=target,
                terminal_ack_cursor=cursor,
                completed_local_optimizer_steps=completed_local_steps,
            )
            telemetry.event(
                "terminal_acknowledged",
                terminal_generation=state.terminal_generation,
                data_cursor=cursor,
                completed_local_optimizer_steps=completed_local_steps,
            )
            return
        if state.phase not in {"open", "preclosing", "draining"}:
            raise RuntimeError(f"unexpected terminal wait phase: {state.phase}")
        time.sleep(config.sync.scan_interval_seconds)


def _cleanup_observed_learner_updates(
    runtime_run: RuntimeRun,
    learner_id: str,
    telemetry: ActorTelemetryWriter,
    *,
    global_version: int,
) -> None:
    """Apply normal or terminal update retention after one fresh global read."""

    target = runtime_run.config.sync.stop_after_outer_steps
    minimum_retained = None if global_version == target else global_version - 1
    removed = cleanup_learner_updates(
        runtime_run.paths,
        learner_id,
        minimum_retained_base_version=minimum_retained,
    )
    if removed:
        telemetry.event(
            "learner_update_cleanup_completed",
            global_version=global_version,
            terminal=minimum_retained is None,
            removed_paths=removed,
        )


def run_registered_learner(
    runtime_run: RuntimeRun,
    authority: LearnerAuthority,
    registration: "RegisteredLearner",
) -> None:
    """Run one fresh registered identity from current global or terminal wait."""

    config = runtime_run.config
    telemetry_path = runtime_run.paths.metrics / "learner" / f"{registration.learner_id}.jsonl"
    telemetry = ActorTelemetryWriter(
        telemetry_path,
        actor_kind="learner",
        actor_id=registration.learner_id,
        attempt_id=registration.learner_id,
    )
    current = authority.read_global_model()
    target = config.sync.stop_after_outer_steps
    if current.version > target:
        telemetry.event(
            "authority_horizon_error",
            global_version=current.version,
            target_version=target,
        )
        raise RuntimeError("authority global version exceeds configured horizon")
    observation = authority.observe(
        stream_id=registration.stream_id,
        learner_id=registration.learner_id,
        base_global_version=current.version,
    )
    if observation.run_state.phase == "error":
        raise RuntimeError(f"run entered error: {observation.run_state.close_reason}")
    if observation.global_model.version >= target:
        if observation.global_model.version > target:
            raise RuntimeError("authority global version exceeds configured horizon")
        _cleanup_observed_learner_updates(
            runtime_run,
            registration.learner_id,
            telemetry,
            global_version=observation.global_model.version,
        )
        _wait_for_terminal_ack(
            runtime_run,
            authority,
            registration,
            telemetry,
            base_version=target,
            cursor=registration.slot.resume_cursor,
            completed_local_steps=registration.slot.completed_local_optimizer_steps,
        )
        return
    if (
        observation.run_state.phase != "open"
        or observation.slot.current_learner_id != registration.learner_id
        or observation.slot.owner_state != "active"
    ):
        raise AuthorityFenceError("Learner startup is no longer active and open")
    loop = LearnerLoop(runtime_run, authority, registration, telemetry)
    loop.run()
