"""Exercise local-step and Torch-free control boundaries of the Learner protocol."""

from __future__ import annotations

import math
from types import SimpleNamespace

import pytest
import torch

from fs_diloco.modeling.hf_data import Batch
from fs_diloco.runtime import learner as learner_module
from fs_diloco.runtime.learner_control import (
    CycleLoss,
    GlobalAction,
    LearnerState,
    SuccessfulStepPollCounter,
    classify_global,
)


def _optimizer_step_loop(
    losses: tuple[float, ...],
) -> tuple[learner_module.LearnerLoop, list[str]]:
    """Build one minimal Learner step whose observable mutations can be asserted."""

    class ScalarLossModel(torch.nn.Module):
        """Return prescribed scalar losses while retaining one differentiable parameter."""

        def __init__(self, values: tuple[float, ...]) -> None:
            """Bind the ordered micro-batch losses consumed by forward calls."""

            super().__init__()
            self.weight = torch.nn.Parameter(torch.ones(()))  # Differentiable test parameter.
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
        )
    )
    loop.device = torch.device("cpu")
    loop.model = ScalarLossModel(losses)
    loop.optimizer_set = SimpleNamespace(  # Shared optimizer-set actions under test.
        zero_grad=lambda *, set_to_none: actions.append(f"zero:{set_to_none}"),
        step=lambda: actions.append("optimizer"),
        step_schedulers=lambda: actions.append("scheduler"),
    )
    loop.batch_iterator = iter(
        Batch(
            input_ids=torch.zeros((1, 1), dtype=torch.long),
            labels=torch.zeros((1, 1), dtype=torch.long),
            num_tokens=1,
            num_examples=1,
        )
        for _loss in losses
    )
    loop.cycle_loss = CycleLoss()
    loop.completed_local_steps = 0
    loop.steps_since_base = 0
    loop.tokens_since_base = 0
    loop.cursor = 0
    loop.force_poll = False
    loop._maybe_record_liveness = lambda: None
    loop.telemetry = SimpleNamespace(event=lambda *_args, **_kwargs: actions.append("telemetry"))
    return loop, actions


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


def test_cycle_loss_weights_successful_step_means_by_actual_examples() -> None:
    """Different micro-batch counts must contribute by examples, not step count."""

    loss = CycleLoss()
    first = loss.add_successful_step([1.0, 3.0], examples=2)
    second = loss.add_successful_step([4.0, 6.0], examples=6)

    assert first == 2.0
    assert second == 5.0
    assert loss.mean() == pytest.approx((2.0 * 2 + 5.0 * 6) / 8)


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), -0.1])
def test_invalid_microbatch_loss_never_enters_the_publication_mean(invalid: float) -> None:
    """Non-finite or negative work must leave the cycle accumulator unchanged."""

    loss = CycleLoss()
    with pytest.raises(ValueError, match="finite and nonnegative"):
        loss.add_successful_step([1.0, invalid], examples=2)

    assert loss.example_count == 0
    assert math.isclose(loss.weighted_loss_sum, 0.0)


def test_optimizer_step_materializes_all_microbatch_losses_in_one_transfer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One batched host transfer must replace synchronization after every micro-batch."""

    loop, actions = _optimizer_step_loop((1.0, 3.0))
    original_stack = torch.stack
    transfers: list[tuple[object, object]] = []

    class TransferProbe:
        """Count the sole explicit device-to-host materialization after stacking."""

        def __init__(self, tensor: torch.Tensor) -> None:
            """Wrap the real stacked tensor until its host transfer is requested."""

            self.tensor = tensor  # Real loss vector returned after the counted transfer.

        def to(self, *, device: object, dtype: object) -> torch.Tensor:
            """Record the target and delegate conversion to the real tensor."""

            transfers.append((device, dtype))
            return self.tensor.to(device=device, dtype=dtype)

    def stack_once(values: list[torch.Tensor]) -> TransferProbe:
        """Wrap exactly the loss-vector stack used by the production step."""

        return TransferProbe(original_stack(values))

    monkeypatch.setattr(learner_module.torch, "stack", stack_once)

    loop._train_one_step()

    assert transfers == [("cpu", torch.float64)]
    assert actions == ["zero:True", "optimizer", "scheduler"]
    assert loop.cycle_loss.mean() == pytest.approx(2.0)
    assert (loop.completed_local_steps, loop.steps_since_base, loop.tokens_since_base) == (1, 1, 2)
    assert loop.cursor == 2


@pytest.mark.parametrize("invalid", [float("nan"), -0.1])
def test_invalid_batched_step_loss_stops_before_optimizer_and_counters(invalid: float) -> None:
    """A bad accumulated loss may backpropagate but must not mutate successful-step state."""

    loop, actions = _optimizer_step_loop((1.0, invalid))

    with pytest.raises(RuntimeError, match="non-finite or negative"):
        loop._train_one_step()

    assert actions == ["zero:True"]
    assert loop.cycle_loss.example_count == 0
    assert (loop.completed_local_steps, loop.steps_since_base, loop.tokens_since_base) == (0, 0, 0)
    assert loop.cursor == 0


def test_second_optimizer_failure_stops_before_schedulers_and_success_counters() -> None:
    """A partial hybrid update must terminate the Learner without committing the step."""

    loop, actions = _optimizer_step_loop((1.0,))

    def fail_second_optimizer() -> None:
        """Model Muon success followed by fallback AdamW failure."""

        actions.extend(("muon", "fallback_adamw"))
        raise RuntimeError("fallback optimizer failed")

    loop.optimizer_set.step = fail_second_optimizer

    with pytest.raises(RuntimeError, match="fallback optimizer failed"):
        loop._train_one_step()

    assert actions == ["zero:True", "muon", "fallback_adamw"]
    assert loop.cycle_loss.example_count == 0
    assert (loop.completed_local_steps, loop.steps_since_base, loop.tokens_since_base) == (0, 0, 0)
    assert loop.cursor == 0


def test_declaration_preserves_loss_and_publication_reset_starts_next_cycle() -> None:
    """Only a committed publication boundary resets formal loss accounting."""

    loss = CycleLoss()
    loss.add_successful_step([2.0], examples=3)
    declared_mean = loss.mean()
    loss.add_successful_step([4.0], examples=1)

    assert declared_mean == 2.0
    assert loss.mean() == pytest.approx(2.5)
    loss.reset()
    with pytest.raises(ValueError, match="no successful examples"):
        loss.mean()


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
