"""Exercise local-step and Torch-free control boundaries of the Learner protocol."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
import torch

from fs_diloco.modeling.hf_data import Batch
from fs_diloco.runtime import learner as learner_module
from fs_diloco.runtime.learner_control import (
    GlobalAction,
    LearnerState,
    SuccessfulStepPollCounter,
    classify_global,
)


def _optimizer_step_loop(
    losses: tuple[float, ...],
    *,
    device: torch.device | None = None,
) -> tuple[learner_module.LearnerLoop, list[str], list[torch.Tensor]]:
    """Build one minimal Learner step whose observable mutations can be asserted."""

    device = device or torch.device("cpu")

    class ScalarLossModel(torch.nn.Module):
        """Return prescribed scalar losses while retaining one differentiable parameter."""

        def __init__(self, values: tuple[float, ...]) -> None:
            """Bind the ordered micro-batch losses consumed by forward calls."""

            super().__init__()
            self.weight = torch.nn.Parameter(
                torch.ones((), device=device)
            )  # Differentiable test parameter.
            self.values = iter(values)  # Remaining prescribed micro-batch losses.

        def forward(
            self,
            *,
            input_ids: torch.Tensor,
            labels: torch.Tensor,
            use_cache: bool | None = None,
        ) -> SimpleNamespace:
            """Return the next scalar and require cache-free training semantics."""

            del input_ids, labels
            assert use_cache is False
            return SimpleNamespace(loss=self.weight * 0.0 + next(self.values))

    actions: list[str] = []
    loop = object.__new__(learner_module.LearnerLoop)
    loop.config = SimpleNamespace(
        training=SimpleNamespace(
            gradient_accumulation_steps=len(losses),
            grad_clip=None,
            inner_steps=1,
        )
    )
    loop.device = device
    loop.model = ScalarLossModel(losses)
    loop.optimizer_set = SimpleNamespace(  # Shared optimizer-set actions under test.
        zero_grad=lambda *, set_to_none: actions.append(f"zero:{set_to_none}"),
        step=lambda: actions.append("optimizer"),
        step_schedulers=lambda: actions.append("scheduler"),
    )
    loop.batch_iterator = iter(
        Batch(
            input_ids=torch.zeros((1, 1), dtype=torch.long, device=device),
            labels=torch.zeros((1, 1), dtype=torch.long, device=device),
            num_tokens=1,
            num_examples=1,
        )
        for _loss in losses
    )
    recorded_losses: list[torch.Tensor] = []

    def record_snapshot(loss: torch.Tensor) -> None:
        """Retain the exact tensor handed to the Monitor boundary."""

        recorded_losses.append(loss)
        actions.append("monitor")

    loop.monitor = SimpleNamespace(enabled=True, record_snapshot_last_step_loss=record_snapshot)
    loop.completed_local_steps = 0
    loop.steps_since_base = 0
    loop.tokens_since_base = 0
    loop.cursor = 0
    loop.force_poll = False
    loop._maybe_record_liveness = lambda: None
    loop.telemetry = SimpleNamespace(event=lambda *_args, **_kwargs: actions.append("telemetry"))
    return loop, actions, recorded_losses


@pytest.mark.parametrize(
    ("base", "observed", "target", "expected"),
    [
        (2, 2, 5, GlobalAction.CURRENT),
        (2, 3, 5, GlobalAction.DIRECT_SUCCESSOR),
        (2, 4, 5, GlobalAction.JUMP_REPLACE),
        (2, 5, 5, GlobalAction.COMPLETE),
        (2, 6, 5, GlobalAction.HORIZON_ERROR),
        (2, 1, 5, GlobalAction.REGRESSION_ERROR),
    ],
)
def test_fresh_global_classification_has_one_action_for_every_boundary(
    base: int,
    observed: int,
    target: int,
    expected: GlobalAction,
) -> None:
    """Version selection must stay outside parameter adapters and model loading."""

    assert (
        classify_global(
            base_version=base,
            global_version=observed,
            target_version=target,
        )
        is expected
    )


def test_startup_missing_global_rereads_the_current_authority_pointer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A delayed model build must not wait forever on a normally cleaned old global."""

    observed_globals = iter(
        (
            SimpleNamespace(version=0, weight_relative_path="globals/genesis/g0/old.safetensors"),
            SimpleNamespace(version=2, weight_relative_path="globals/e1/owner/g2/new.safetensors"),
        )
    )
    loop = object.__new__(learner_module.LearnerLoop)
    loop.paths = SimpleNamespace(shared_root=tmp_path)
    loop.config = SimpleNamespace(
        leader=SimpleNamespace(learner_recovery_wait_seconds=1.0),
        sync=SimpleNamespace(stop_after_outer_steps=25, scan_interval_seconds=0.0),
    )
    loop.authority = SimpleNamespace(read_global_model=lambda: next(observed_globals))
    loop.model = torch.nn.Linear(1, 1)
    loop.param_index = {"total_numel": 2}
    attempted_paths: list[str] = []

    def load_global(
        run_root: Path,
        relative_path: str,
        model: torch.nn.Module,
        param_index: dict[str, object],
    ) -> None:
        """Model one cleaned observation followed by a loadable current global."""

        assert run_root == tmp_path
        assert model is loop.model
        assert param_index is loop.param_index
        attempted_paths.append(relative_path)
        if len(attempted_paths) == 1:
            raise FileNotFoundError(relative_path)

    monkeypatch.setattr(learner_module, "load_global_weights_into_model", load_global)

    loaded_version = loop._load_latest_startup_global()

    assert loaded_version == 2
    assert attempted_paths == [
        "globals/genesis/g0/old.safetensors",
        "globals/e1/owner/g2/new.safetensors",
    ]


def test_nonstartup_global_load_retries_the_freshly_observed_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Direct replacement must retain bounded recovery without changing its observation."""

    loop = object.__new__(learner_module.LearnerLoop)
    loop.paths = SimpleNamespace(shared_root=tmp_path)
    loop.config = SimpleNamespace(
        leader=SimpleNamespace(learner_recovery_wait_seconds=1.0),
        sync=SimpleNamespace(scan_interval_seconds=0.0),
    )
    loop.model = torch.nn.Linear(1, 1)
    loop.param_index = {"total_numel": 2}
    relative_path = "globals/e1/owner/g2/current.safetensors"
    attempted_paths: list[str] = []

    def load_global(
        run_root: Path,
        attempted_path: str,
        model: torch.nn.Module,
        param_index: dict[str, object],
    ) -> None:
        """Model one temporary absence followed by the committed path appearing."""

        assert run_root == tmp_path
        assert model is loop.model
        assert param_index is loop.param_index
        attempted_paths.append(attempted_path)
        if len(attempted_paths) == 1:
            raise FileNotFoundError(attempted_path)

    monkeypatch.setattr(learner_module, "load_global_weights_into_model", load_global)

    loop._load_global_into_model(relative_path)

    assert attempted_paths == [relative_path, relative_path]


@pytest.mark.parametrize(
    ("observed_version", "phase", "expected_action", "minimum_retained"),
    [
        (3, "open", GlobalAction.DIRECT_SUCCESSOR, 2),
        (5, "draining", GlobalAction.COMPLETE, None),
    ],
)
def test_fresh_new_global_read_applies_normal_or_terminal_update_retention(
    observed_version: int,
    phase: str,
    expected_action: GlobalAction,
    minimum_retained: int | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every usable newer-global observation cleans the caller without an Authority write."""

    paths = object()
    runtime_run = SimpleNamespace(
        paths=paths,
        config=SimpleNamespace(sync=SimpleNamespace(stop_after_outer_steps=5)),
    )
    observation = SimpleNamespace(
        global_model=SimpleNamespace(version=observed_version),
        run_state=SimpleNamespace(phase=phase, close_reason=None),
        slot=SimpleNamespace(current_learner_id="learner", owner_state="active"),
    )
    loop = object.__new__(learner_module.LearnerLoop)
    loop.runtime_run = runtime_run
    loop.config = runtime_run.config
    loop.paths = paths
    loop.base_version = 2
    loop.registration = SimpleNamespace(stream_id=1, learner_id="learner")
    loop.authority = SimpleNamespace(observe=lambda **_kwargs: observation)
    loop.telemetry = SimpleNamespace(event=lambda *_args, **_kwargs: None)
    calls: list[int | None] = []

    def cleanup(
        actual_paths: object,
        learner_id: str,
        *,
        minimum_retained_base_version: int | None,
    ) -> tuple[str, ...]:
        """Capture the filesystem-only boundary selected by the observed global."""

        assert actual_paths is paths
        assert learner_id == "learner"
        calls.append(minimum_retained_base_version)
        return ()

    monkeypatch.setattr(learner_module, "cleanup_learner_updates", cleanup)

    actual_observation, action = loop._observe_classified()

    assert actual_observation is observation
    assert action is expected_action
    assert calls == [minimum_retained]


def test_poll_counter_uses_successes_since_query_instead_of_absolute_step_modulo() -> None:
    """Adoption may change state without corrupting the next relative query interval."""

    counter = SuccessfulStepPollCounter(3)
    assert [counter.record_success() for _step in range(3)] == [False, False, True]
    counter.reset_after_poll()
    assert [counter.record_success() for _step in range(3)] == [False, False, True]
    assert counter.steps_since_poll == 3


def test_optimizer_step_records_device_mean_at_inner_boundary() -> None:
    """The exact inner boundary must retain the detached accumulation mean."""

    loop, actions, recorded_losses = _optimizer_step_loop((1.0, 3.0))

    loop._train_one_step()

    assert actions == ["zero:True", "optimizer", "scheduler", "monitor"]
    assert len(recorded_losses) == 1
    assert recorded_losses[0].device == loop.device
    assert not recorded_losses[0].requires_grad
    assert torch.equal(recorded_losses[0], torch.tensor(2.0))
    assert (loop.completed_local_steps, loop.steps_since_base, loop.tokens_since_base) == (1, 1, 2)
    assert loop.cursor == 2


@pytest.mark.skipif(not torch.cuda.is_available(), reason="CUDA is required for D2H tracing")
def test_optimizer_step_with_accumulation_has_no_device_to_host_copy() -> None:
    """The CUDA hot path must not copy tensor data back to the host."""

    loop, _actions, _recorded_losses = _optimizer_step_loop(
        (1.0, 3.0),
        device=torch.device("cuda"),
    )
    torch.cuda.synchronize()

    with torch.profiler.profile(
        activities=[torch.profiler.ProfilerActivity.CPU, torch.profiler.ProfilerActivity.CUDA]
    ) as profiler:
        loop._train_one_step()

    event_names = {event.key for event in profiler.key_averages()}
    assert not any("Memcpy DtoH" in name for name in event_names)


def test_optimizer_step_skips_loss_inspection_when_detail_is_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Disabled detail must not inspect or materialize even a non-finite loss."""

    loop, actions, recorded_losses = _optimizer_step_loop((float("nan"),))
    loop.monitor = SimpleNamespace(
        enabled=False,
        record_snapshot_last_step_loss=lambda _loss: pytest.fail("loss was recorded"),
    )
    monkeypatch.setattr(
        learner_module.torch,
        "stack",
        lambda *_args, **_kwargs: pytest.fail("loss statistics were materialized"),
    )

    loop._train_one_step()

    assert actions == ["zero:True", "optimizer", "scheduler"]
    assert recorded_losses == []
    assert (loop.completed_local_steps, loop.steps_since_base, loop.tokens_since_base) == (1, 1, 1)


@pytest.mark.parametrize("steps_since_base", [0, 2])
def test_optimizer_step_does_not_capture_before_or_after_inner_boundary(
    steps_since_base: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only the step that reaches inner_steps may materialize a loss snapshot."""

    loop, actions, recorded_losses = _optimizer_step_loop((1.0,))
    loop.config.training.inner_steps = 2
    loop.steps_since_base = steps_since_base
    monkeypatch.setattr(
        learner_module.torch,
        "stack",
        lambda *_args, **_kwargs: pytest.fail("loss snapshot was materialized"),
    )

    loop._train_one_step()

    assert actions == ["zero:True", "optimizer", "scheduler"]
    assert recorded_losses == []


def test_second_optimizer_failure_stops_before_schedulers_and_success_counters() -> None:
    """A partial hybrid update must terminate the Learner without committing the step."""

    loop, actions, recorded_losses = _optimizer_step_loop((1.0,))

    def fail_second_optimizer() -> None:
        """Model Muon success followed by fallback AdamW failure."""

        actions.extend(("muon", "fallback_adamw"))
        raise RuntimeError("fallback optimizer failed")

    loop.optimizer_set.step = fail_second_optimizer

    with pytest.raises(RuntimeError, match="fallback optimizer failed"):
        loop._train_one_step()

    assert actions == ["zero:True", "muon", "fallback_adamw"]
    assert recorded_losses == []
    assert (loop.completed_local_steps, loop.steps_since_base, loop.tokens_since_base) == (0, 0, 0)
    assert loop.cursor == 0


@pytest.mark.parametrize(
    (
        "strategy",
        "base_version",
        "expected_complete",
        "expected_post_publish_wait",
        "expected_order",
    ),
    [
        (
            "replace",
            0,
            False,
            True,
            ["read", "payload", "sql_commit", "detail", "sleep", "read"],
        ),
        (
            "rebase_post_publish_delta",
            0,
            False,
            False,
            ["read", "payload", "sql_commit", "detail"],
        ),
        (
            "predict_post_publish_global",
            0,
            False,
            False,
            ["read", "payload", "sql_commit", "detail", "read", "prepare"],
        ),
        (
            "rebase_post_publish_delta",
            1,
            True,
            True,
            [
                "read",
                "payload",
                "sql_commit",
                "detail",
                "sleep",
                "read",
                "release",
                "final_wait",
            ],
        ),
    ],
)
def test_publication_enters_strategy_specific_overlap_after_committed_detail(
    strategy: str,
    base_version: int,
    expected_complete: bool,
    expected_post_publish_wait: bool,
    expected_order: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Adapters overlap useful work while replace and the final base retain their wait."""

    order: list[str] = []
    state_transitions: list[str] = []
    observation = SimpleNamespace(declaration_count=1)
    loop = object.__new__(learner_module.LearnerLoop)
    loop.config = SimpleNamespace(
        sync=SimpleNamespace(quorum_min=1, stop_after_outer_steps=2),
        io=SimpleNamespace(tensor_dtype="float32"),
        learner=SimpleNamespace(
            post_publish_latest_wait_seconds=0.5,
            local_continue_poll_interval=1,
            global_adoption_strategy=strategy,
        ),
    )
    loop.device = torch.device("cpu")
    loop.param_index = {"total_numel": 1, "params": []}
    loop.base_version = base_version
    loop.steps_since_base = 2
    loop.tokens_since_base = 8
    loop.cursor = 2
    loop.completed_local_steps = 2
    loop.registration = SimpleNamespace(stream_id=0, learner_id="learner")
    loop.paths = SimpleNamespace(
        update_path=lambda *_args: tmp_path / "update.safetensors",
        relative=lambda _path: "updates/update.safetensors",
    )
    loop.authority = SimpleNamespace(
        publish_local_update=lambda **_kwargs: order.append("sql_commit")
    )
    loop.monitor = SimpleNamespace(
        record_key_event=lambda *_args, **_kwargs: None,
        record_state_transition=lambda state, **_kwargs: state_transitions.append(state),
        emit_learner_cycle=lambda **_kwargs: order.append("detail"),
    )
    loop.telemetry = SimpleNamespace(event=lambda *_args, **_kwargs: None)
    loop._model = lambda: torch.nn.Linear(1, 1)
    loop._observe_classified = lambda: (order.append("read") or observation, GlobalAction.CURRENT)
    loop.release_training = lambda: order.append("release")
    loop._final_wait = lambda: order.append("final_wait") or True
    loop._prepare_prediction = lambda _observation: order.append("prepare")
    monkeypatch.setattr(
        learner_module,
        "flatten_trainable_params",
        lambda *_args, **_kwargs: torch.ones(1),
    )
    monkeypatch.setattr(
        learner_module,
        "publish_local_update",
        lambda *_args, **_kwargs: order.append("payload"),
    )
    monkeypatch.setattr(learner_module.time, "sleep", lambda _seconds: order.append("sleep"))

    assert loop._publish_update() is expected_complete
    assert order == expected_order
    assert ("post_publish_wait" in state_transitions) is expected_post_publish_wait


def test_failed_sqlite_publication_emits_nothing_and_keeps_monitor_cycle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed contribution commit must stop before detail emission or reset."""

    order: list[str] = []
    loop = object.__new__(learner_module.LearnerLoop)
    loop.config = SimpleNamespace(
        sync=SimpleNamespace(quorum_min=1),
        io=SimpleNamespace(tensor_dtype="float32"),
    )
    loop.device = torch.device("cpu")
    loop.param_index = {"total_numel": 1, "params": []}
    loop.base_version = 0
    loop.steps_since_base = 2
    loop.tokens_since_base = 8
    loop.cursor = 2
    loop.completed_local_steps = 2
    loop.registration = SimpleNamespace(stream_id=0, learner_id="learner")
    loop.paths = SimpleNamespace(
        update_path=lambda *_args: tmp_path / "update.safetensors",
        relative=lambda _path: "updates/update.safetensors",
    )

    def fail_commit(**_kwargs: object) -> None:
        """Model a failed authoritative contribution publication."""

        order.append("sql_commit")
        raise RuntimeError("commit failed")

    loop.authority = SimpleNamespace(publish_local_update=fail_commit)
    loop.monitor = SimpleNamespace(
        record_key_event=lambda *_args, **_kwargs: pytest.fail("event was recorded"),
        record_state_transition=lambda *_args, **_kwargs: pytest.fail("transition was recorded"),
        emit_learner_cycle=lambda **_kwargs: pytest.fail("detail row was emitted"),
    )
    loop._model = lambda: torch.nn.Linear(1, 1)
    loop._observe_classified = lambda: (
        SimpleNamespace(declaration_count=1),
        GlobalAction.CURRENT,
    )
    monkeypatch.setattr(
        learner_module,
        "flatten_trainable_params",
        lambda *_args, **_kwargs: torch.ones(1),
    )
    monkeypatch.setattr(
        learner_module,
        "publish_local_update",
        lambda *_args, **_kwargs: order.append("payload"),
    )

    with pytest.raises(RuntimeError, match="commit failed"):
        loop._publish_update()

    assert order == ["payload", "sql_commit"]


def test_final_wait_sleeps_its_positive_interval_before_every_query(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A zero post-publish wait must not turn final completion into a busy loop."""

    from fs_diloco.runtime import learner as learner_module

    events: list[str] = []
    actions = iter((GlobalAction.CURRENT, GlobalAction.COMPLETE))
    loop = object.__new__(learner_module.LearnerLoop)
    loop.config = SimpleNamespace(
        sync=SimpleNamespace(stop_after_outer_steps=5),
        learner=SimpleNamespace(final_wait_poll_seconds=7.0),
    )
    loop.base_version = 4
    loop._observe_classified = lambda: (None, next(actions))
    loop._wait_for_terminal_ack = lambda: events.append("ack")
    monkeypatch.setattr(
        learner_module.time,
        "sleep",
        lambda seconds: events.append(f"sleep:{seconds}"),
    )

    assert loop._final_wait()
    assert events == ["sleep:7.0", "sleep:7.0", "ack"]


def test_inner_state_polls_by_relative_success_count_and_forces_cycle_end_query() -> None:
    """A full inner cycle declares only after interval polls and one final fresh read."""

    from fs_diloco.runtime import learner as learner_module

    events: list[str] = []
    loop = object.__new__(learner_module.LearnerLoop)
    loop.config = SimpleNamespace(
        training=SimpleNamespace(inner_steps=5),
        learner=SimpleNamespace(
            inner_cycle_poll_interval_steps=2,
            local_continue_poll_interval=3,
        ),
    )
    loop.inner_cycle_progress = 0
    loop.poll_counter = SuccessfulStepPollCounter(2)
    loop.force_poll = False
    loop.cursor = 0
    loop.completed_local_steps = 0
    loop.base_version = 4
    loop.registration = SimpleNamespace(stream_id=1, learner_id="learner")
    loop.state = LearnerState.INNER_TRAINING
    loop.monitor = SimpleNamespace(
        record_key_event=lambda *_args, **_kwargs: None,
        record_state_transition=lambda *_args, **_kwargs: None,
    )
    loop.telemetry = SimpleNamespace(event=lambda *_args, **_kwargs: None)
    loop.authority = SimpleNamespace(
        declare_inner_cycle=lambda **kwargs: events.append(f"declare:{kwargs['resume_cursor']}")
    )

    def train() -> None:
        """Advance the two durable coordinates as one successful optimizer step."""

        loop.cursor += 1
        loop.completed_local_steps += 1
        events.append("train")

    def observe() -> tuple[None, GlobalAction]:
        """Record each current-global query without introducing a transaction."""

        events.append("query")
        return None, GlobalAction.CURRENT

    loop._train_one_step = train
    loop._observe_classified = observe

    assert not loop._run_inner_training()
    assert events == [
        "train",
        "train",
        "query",
        "train",
        "train",
        "query",
        "train",
        "query",
        "declare:5",
    ]
    assert loop.state is LearnerState.DECLARED_CONTINUING


def test_published_replace_path_idles_without_advancing_training(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Replace strategy must use wall-clock polling and perform zero stale optimizer steps."""

    from fs_diloco.runtime import learner as learner_module

    events: list[str] = []
    loop = object.__new__(learner_module.LearnerLoop)
    loop.config = SimpleNamespace(
        learner=SimpleNamespace(
            global_adoption_strategy="replace",
            local_continue_poll_interval=3,
        )
    )
    loop.poll_counter = SuccessfulStepPollCounter(3)
    loop.force_poll = False
    loop._train_one_step = lambda: pytest.fail("replace path performed an optimizer step")
    loop._observe_classified = lambda: (None, GlobalAction.COMPLETE)
    loop._handle_noncurrent = lambda _observation, action: action is GlobalAction.COMPLETE
    monkeypatch.setattr(
        learner_module.time,
        "sleep",
        lambda seconds: events.append(f"sleep:{seconds}"),
    )

    assert loop._run_published_continuing()
    assert events == ["sleep:3.0"]
    assert loop.poll_counter.steps_since_poll == 0


def test_published_rebase_path_trains_exact_interval_before_successor_adoption() -> None:
    """A direct successor may reach an adapter only after the configured successful steps."""

    from fs_diloco.runtime import learner as learner_module

    events: list[str] = []
    observation = SimpleNamespace(global_model=SimpleNamespace(version=3))
    loop = object.__new__(learner_module.LearnerLoop)
    loop.config = SimpleNamespace(
        learner=SimpleNamespace(
            global_adoption_strategy="rebase_post_publish_delta",
            local_continue_poll_interval=3,
        )
    )
    loop.poll_counter = SuccessfulStepPollCounter(3)
    loop.force_poll = False
    loop._train_one_step = lambda: events.append("train")
    loop._observe_classified = lambda: (observation, GlobalAction.DIRECT_SUCCESSOR)
    loop._adopt_successor = lambda value: events.append(f"adopt:{value.global_model.version}")

    assert not loop._run_published_continuing()
    assert events == ["train", "train", "train", "adopt:3"]
    assert loop.poll_counter.steps_since_poll == 0


def test_draining_participant_ack_commits_terminal_cursor_without_json() -> None:
    """Version K completion must write the selected slot generation and stable progress."""

    from fs_diloco.runtime import learner as learner_module

    calls: list[dict[str, object]] = []
    observation = SimpleNamespace(
        global_model=SimpleNamespace(version=5),
        run_state=SimpleNamespace(phase="draining", close_reason=None, terminal_generation=2),
        slot=SimpleNamespace(
            current_learner_id="learner",
            owner_state="draining",
            terminal_resolution=None,
            terminal_generation=2,
        ),
    )
    authority = SimpleNamespace(
        observe=lambda **_kwargs: observation,
        acknowledge_terminal=lambda **kwargs: calls.append(kwargs),
    )
    runtime_run = SimpleNamespace(
        config=SimpleNamespace(
            sync=SimpleNamespace(stop_after_outer_steps=5, scan_interval_seconds=1.0)
        )
    )
    registration = SimpleNamespace(stream_id=1, learner_id="learner")
    telemetry = SimpleNamespace(event=lambda *_args, **_kwargs: None)

    learner_module._wait_for_terminal_ack(
        runtime_run,
        authority,
        registration,
        telemetry,
        base_version=4,
        cursor=19,
        completed_local_steps=7,
    )

    assert calls == [
        {
            "stream_id": 1,
            "learner_id": "learner",
            "terminal_generation": 2,
            "target_global_version": 5,
            "terminal_ack_cursor": 19,
            "completed_local_optimizer_steps": 7,
        }
    ]
