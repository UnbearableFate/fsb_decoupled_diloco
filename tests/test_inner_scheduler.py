"""Verify shared local optimizer grouping, coordinated steps, and scheduler phase."""

from __future__ import annotations

import math

import pytest
import torch

from fs_diloco.core.config import Config, config_to_dict, resolve_config
from fs_diloco.modeling.training import (
    LocalOptimizerSet,
    build_local_optimizer_set,
    local_lr_multiplier,
    split_muon_parameters,
    validate_local_optimizer_config,
)


class TransformerBlock(torch.nn.Module):
    """Provide one hidden projection plus parameters that must use fallback AdamW."""

    def __init__(self) -> None:
        """Construct one matrix projection and one normalization module."""

        super().__init__()
        self.projection = torch.nn.Linear(4, 4)  # Hidden-layer Muon candidate.
        self.norm = torch.nn.LayerNorm(4)  # Normalization parameters excluded from Muon.


class TinyTransformer(torch.nn.Module):
    """Expose role accessors and a tied output head around one hidden block list."""

    def __init__(self) -> None:
        """Construct one embedding, one block, and one tied output projection."""

        super().__init__()
        self.embed = torch.nn.Embedding(8, 4)  # Input embedding excluded from Muon.
        self.layers = torch.nn.ModuleList([TransformerBlock()])  # Hidden block container.
        self.lm_head = torch.nn.Linear(4, 8, bias=False)  # Tied output role.
        self.lm_head.weight = self.embed.weight

    def get_input_embeddings(self) -> torch.nn.Module:
        """Return the input embedding role used by canonical grouping."""

        return self.embed

    def get_output_embeddings(self) -> torch.nn.Module:
        """Return the tied output role used by canonical grouping."""

        return self.lm_head


def _cosine_config() -> Config:
    """Build the current shared scheduler configuration for local-step tests."""

    config = Config()
    config.inner_optimizer.scheduler = "cosine"
    config.inner_optimizer.fallback_adamw.lr = 1.0
    config.inner_optimizer.warmup_steps = 2
    config.inner_optimizer.scheduler_total_steps = 6
    config.inner_optimizer.min_lr_ratio = 0.1
    return config


@pytest.mark.parametrize(
    ("completed_steps", "expected"),
    [
        (0, 0.5),
        (1, 1.0),
        (2, 1.0),
        (4, 0.5),
        (6, 0.1),
        (7, 0.1),
    ],
)
def test_local_lr_multiplier_matches_golden_curve(
    completed_steps: int,
    expected: float,
) -> None:
    """Warmup, cosine decay, and the post-horizon floor must keep their exact curve."""

    assert local_lr_multiplier(_cosine_config().inner_optimizer, completed_steps) == pytest.approx(
        expected
    )


def _advance_one_step(optimizer_set: LocalOptimizerSet) -> float:
    """Return the AdamW LR used before one complete optimizer and scheduler step."""

    used_lr = optimizer_set.learning_rates()["adamw"]
    optimizer_set.step()
    optimizer_set.step_schedulers()
    return used_lr


def test_rebuilding_inner_state_restores_cumulative_scheduler_phase() -> None:
    """Learner replacement must rebuild the next LR from cumulative successful steps."""

    reference_model = torch.nn.Linear(1, 1)
    rebuilt_model = torch.nn.Linear(1, 1)
    config = _cosine_config()
    reference = build_local_optimizer_set(
        reference_model,
        config.inner_optimizer,
        completed_local_steps=0,
    )
    rebuilt = build_local_optimizer_set(
        rebuilt_model,
        config.inner_optimizer,
        completed_local_steps=0,
    )

    reference_lrs = []
    rebuilt_lrs = []
    for completed_steps in range(8):
        reference_lrs.append(_advance_one_step(reference))
        rebuilt_lrs.append(_advance_one_step(rebuilt))
        if completed_steps + 1 in {1, 2, 5}:
            rebuilt = build_local_optimizer_set(
                rebuilt_model,
                config.inner_optimizer,
                completed_local_steps=completed_steps + 1,
            )

    assert rebuilt_lrs == pytest.approx(reference_lrs)
    assert reference_lrs == pytest.approx(
        [
            0.5,
            1.0,
            1.0,
            0.5 * (1.0 + math.cos(math.pi * 0.25)),
            0.5,
            max(0.1, 0.5 * (1.0 + math.cos(math.pi * 0.75))),
            0.1,
            0.1,
        ]
    )


def test_compiled_tied_model_groups_hidden_matrices_by_canonical_role() -> None:
    """Compile prefixes and tied aliases must not change exact Muon group ownership."""

    original = TinyTransformer()

    class Compiled(torch.nn.Module):
        """Model the sole compile wrapper while retaining exact Parameters."""

        def __init__(self, model: torch.nn.Module) -> None:
            """Register the canonical model under the real wrapper attribute."""

            super().__init__()
            self._orig_mod = model  # Canonical module with stable role names.

    compiled = Compiled(original)
    muon, fallback = split_muon_parameters(compiled)

    assert [name for name, _parameter in muon] == ["layers.0.projection.weight"]
    assert "embed.weight" in {name for name, _parameter in fallback}
    assert "lm_head.weight" not in {name for name, _parameter in fallback}
    grouped = [parameter for _name, parameter in (*muon, *fallback)]
    assert len(grouped) == len({id(parameter) for parameter in grouped})
    assert {id(parameter) for parameter in grouped} == {
        id(parameter) for parameter in compiled.parameters() if parameter.requires_grad
    }


def test_muon_builder_uses_official_optimizer_and_two_shared_schedulers() -> None:
    """Hybrid mode must build official Muon plus fallback AdamW at one scheduler phase."""

    model = TinyTransformer()
    config = _cosine_config()
    config.inner_optimizer.name = "muon"
    config.inner_optimizer.muon.lr = 2.0
    config.inner_optimizer.fallback_adamw.lr = 0.5

    optimizer_set = build_local_optimizer_set(
        model,
        config.inner_optimizer,
        completed_local_steps=2,
    )

    assert optimizer_set.names == ("muon", "fallback_adamw")
    assert type(optimizer_set.optimizers[0]) is torch.optim.Muon
    assert type(optimizer_set.optimizers[1]) is torch.optim.AdamW
    assert all(scheduler is not None for scheduler in optimizer_set.schedulers)
    assert optimizer_set.learning_rates() == pytest.approx({"muon": 2.0, "fallback_adamw": 0.5})
    optimizer_set.step()
    optimizer_set.step_schedulers()
    multiplier = local_lr_multiplier(config.inner_optimizer, 3)
    assert optimizer_set.learning_rates() == pytest.approx(
        {"muon": 2.0 * multiplier, "fallback_adamw": 0.5 * multiplier}
    )


@pytest.mark.skipif(not torch.cuda.is_available(), reason="requires CUDA")
def test_official_muon_and_fallback_adamw_complete_one_cuda_step() -> None:
    """The installed official Muon and fallback AdamW must update their GPU groups together."""

    model = TinyTransformer().to("cuda")
    config = Config().inner_optimizer
    config.name = "muon"
    optimizer_set = build_local_optimizer_set(model, config, completed_local_steps=0)
    before = [parameter.detach().clone() for parameter in model.parameters()]

    optimizer_set.zero_grad(set_to_none=True)
    loss = sum(parameter.float().square().mean() for parameter in model.parameters())
    loss.backward()
    optimizer_set.step()
    optimizer_set.step_schedulers()

    assert all(torch.isfinite(parameter).all() for parameter in model.parameters())
    assert any(
        not torch.equal(previous, current)
        for previous, current in zip(before, model.parameters(), strict=True)
    )


def test_muon_builder_rejects_missing_official_optimizer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Muon configuration must fail before training when PyTorch lacks its optimizer."""

    config = Config().inner_optimizer
    config.name = "muon"
    monkeypatch.delattr(torch.optim, "Muon")

    with pytest.raises(RuntimeError, match="does not provide torch.optim.Muon"):
        build_local_optimizer_set(TinyTransformer(), config, completed_local_steps=0)


def test_muon_builder_rejects_empty_hidden_group() -> None:
    """A model without a Transformer hidden-layer matrix cannot start Muon training."""

    config = Config().inner_optimizer
    config.name = "muon"

    with pytest.raises(ValueError, match="both be non-empty"):
        build_local_optimizer_set(torch.nn.Linear(2, 2), config, completed_local_steps=0)


@pytest.mark.parametrize(
    "field_path",
    [
        "fallback_adamw.lr",
        "fallback_adamw.weight_decay",
        "muon.lr",
        "muon.weight_decay",
        "muon.ns_coefficients",
    ],
)
def test_shared_optimizer_validation_rejects_nonfinite_values(field_path: str) -> None:
    """Both config loaders must reject non-finite optimizer values before construction."""

    config = Config().inner_optimizer
    section_name, field_name = field_path.split(".")
    section = getattr(config, section_name)
    value = (math.nan, -4.775, 2.0315) if field_name == "ns_coefficients" else math.nan
    setattr(section, field_name, value)

    with pytest.raises(ValueError, match=section_name):
        validate_local_optimizer_config(config, root="inner_optimizer")


def test_optimizer_failure_prevents_scheduler_actions() -> None:
    """A partial two-optimizer failure must propagate before either scheduler advances."""

    actions: list[str] = []

    class Optimizer:
        """Record an optimizer action and optionally fail it."""

        param_groups = [{"lr": 1.0}]  # Minimal learning-rate surface.

        def __init__(self, name: str, *, fail: bool = False) -> None:
            """Bind one stable action name and failure choice."""

            self.name = name  # Action label retained for assertions.
            self.fail = fail  # Whether step raises after recording the action.

        def zero_grad(self, *, set_to_none: bool) -> None:
            """Record the common gradient reset."""

            actions.append(f"zero:{self.name}:{set_to_none}")

        def step(self) -> None:
            """Record the update and raise for the configured failing group."""

            actions.append(f"step:{self.name}")
            if self.fail:
                raise RuntimeError("optimizer failed")

    class Scheduler:
        """Record a scheduler action that must not run after failure."""

        def step(self) -> None:
            """Record one forbidden post-failure scheduler step."""

            actions.append("scheduler")

    optimizer_set = LocalOptimizerSet(
        ("muon", "fallback_adamw"),
        (Optimizer("muon"), Optimizer("fallback", fail=True)),
        (Scheduler(), Scheduler()),
    )
    optimizer_set.zero_grad(set_to_none=True)

    with pytest.raises(RuntimeError, match="optimizer failed"):
        optimizer_set.step()

    assert actions == [
        "zero:muon:True",
        "zero:fallback:True",
        "step:muon",
        "step:fallback",
    ]


def test_cosine_scheduler_requires_independent_horizon(tmp_path) -> None:
    """Cosine scheduling must reject a config without its local-step horizon."""

    path = tmp_path / "missing_horizon.yaml"
    path.write_text(
        "inner_optimizer:\n  scheduler: cosine\n  warmup_steps: 2\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="scheduler_total_steps"):
        resolve_config(path)


@pytest.mark.parametrize(
    ("scheduler", "warmup", "total", "min_ratio", "message"),
    [
        ("wsd", 0, None, 0.1, "unsupported inner_optimizer.scheduler"),
        ("cosine", -1, 4, 0.1, "warmup_steps"),
        ("cosine", 4, 4, 0.1, "scheduler_total_steps"),
        ("cosine", 1, 4, 0.0, "min_lr_ratio"),
        ("cosine", 1, 4, 1.1, "min_lr_ratio"),
    ],
)
def test_inner_scheduler_config_rejects_invalid_values(
    tmp_path,
    scheduler: str,
    warmup: int,
    total: int | None,
    min_ratio: float,
    message: str,
) -> None:
    """Shared scheduler validation must reject every invalid boundary."""

    total_line = "" if total is None else f"  scheduler_total_steps: {total}\n"
    path = tmp_path / "invalid_scheduler.yaml"
    path.write_text(
        "inner_optimizer:\n"
        f"  scheduler: {scheduler}\n"
        f"  warmup_steps: {warmup}\n"
        f"  min_lr_ratio: {min_ratio}\n"
        f"{total_line}",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match=message):
        resolve_config(path)


def test_resolved_config_uses_only_nested_local_optimizer_fields() -> None:
    """Resolved evidence must expose one canonical nested Muon/AdamW representation."""

    inner = config_to_dict(Config())["inner_optimizer"]

    assert set(inner) == {
        "name",
        "scheduler",
        "warmup_steps",
        "scheduler_total_steps",
        "min_lr_ratio",
        "muon",
        "fallback_adamw",
    }
    assert set(inner["muon"]) == {
        "lr",
        "weight_decay",
        "momentum",
        "nesterov",
        "ns_coefficients",
        "eps",
        "ns_steps",
        "adjust_lr_fn",
    }
    assert set(inner["fallback_adamw"]) == {"lr", "betas", "eps", "weight_decay"}
