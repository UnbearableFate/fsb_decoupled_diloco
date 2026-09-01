"""Protect the shared observable contracts of both Torch distributed baselines."""

from __future__ import annotations

import contextlib
import csv
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch

from torch_ddp_baselines import protocol
from torch_ddp_baselines.artifacts import (
    RANK_METRIC_FIELDS,
    SYNC_METRIC_FIELDS,
    BaselineRunPaths,
    JsonlLogger,
    atomic_write_json,
    publish_create_only_json,
    write_csv,
)
from torch_ddp_baselines.config import load_config
from torch_ddp_baselines.data import Batch
from torch_ddp_baselines.health import evaluate_health
from torch_ddp_baselines.train import load_model_and_tokenizer


class LossModel(torch.nn.Module):
    """Return prescribed losses and expose cache and backward behavior to tests."""

    def __init__(self, losses: tuple[torch.Tensor, ...]) -> None:
        """Bind ordered loss tensors to one differentiable parameter."""

        super().__init__()
        self.weight = torch.nn.Parameter(torch.ones(()))  # Sole trainable test parameter.
        self.losses = iter(losses)  # Remaining prescribed micro-batch losses.
        self.cache_arguments: list[bool | None] = []  # Forward cache arguments in order.

    def forward(
        self,
        *,
        input_ids: torch.Tensor,
        labels: torch.Tensor,
        use_cache: bool | None = None,
    ) -> SimpleNamespace:
        """Return the next differentiable prescribed loss."""

        del input_ids, labels
        self.cache_arguments.append(use_cache)
        return SimpleNamespace(loss=self.weight * 0.0 + next(self.losses))


def batches(count: int) -> object:
    """Build the smallest repeated batch iterator used by optimizer-step tests."""

    return iter(
        Batch(
            input_ids=torch.zeros((1, 2), dtype=torch.long),
            labels=torch.zeros((1, 2), dtype=torch.long),
            num_tokens=2,
            num_examples=1,
        )
        for _index in range(count)
    )


def step_actions() -> tuple[SimpleNamespace, list[str]]:
    """Return one observable optimizer-set double for a local step."""

    actions: list[str] = []
    optimizer_set = SimpleNamespace(
        zero_grad=lambda *, set_to_none: actions.append(f"zero:{set_to_none}"),
        step=lambda: actions.append("optimizer"),
        step_schedulers=lambda: actions.append("scheduler"),
    )
    return optimizer_set, actions


def test_accumulated_losses_materialize_once_after_cache_free_backward(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One host transfer must cover all scalar losses after cache-free backward."""

    model = LossModel((torch.tensor(1.0), torch.tensor(3.0)))
    optimizer_set, actions = step_actions()
    original_stack = torch.stack
    transfers: list[tuple[object, object]] = []

    class TransferProbe:
        """Count the only explicit device-to-host loss transfer."""

        def __init__(self, tensor: torch.Tensor) -> None:
            """Retain the real stacked loss vector for delegated conversion."""

            self.tensor = tensor  # Stacked loss vector converted by the production call.

        def to(self, *, device: object, dtype: object) -> torch.Tensor:
            """Record and perform the materialization."""

            transfers.append((device, dtype))
            return self.tensor.to(device=device, dtype=dtype)

    def stack_once(values: list[torch.Tensor]) -> TransferProbe:
        """Wrap the production loss stack without changing its values."""

        return TransferProbe(original_stack(values))

    monkeypatch.setattr(protocol.torch, "stack", stack_once)

    result = protocol.train_optimizer_step(
        model,
        batches(2),
        optimizer_set,
        device=torch.device("cpu"),
        accumulation_steps=2,
        grad_clip=None,
        ddp_gradient_sync=False,
    )

    assert transfers == [("cpu", torch.float64)]
    assert model.cache_arguments == [False, False]
    assert result.loss == pytest.approx(2.0)
    assert (result.tokens, result.examples) == (4, 2)
    assert actions == ["zero:True", "optimizer", "scheduler"]


def test_non_scalar_loss_stops_before_backward_and_step() -> None:
    """A non-scalar model result must fail before gradients or optimizer state change."""

    model = LossModel((torch.tensor([1.0, 2.0]),))
    optimizer_set, actions = step_actions()

    with pytest.raises(RuntimeError, match="loss must be scalar"):
        protocol.train_optimizer_step(
            model,
            batches(1),
            optimizer_set,
            device=torch.device("cpu"),
            accumulation_steps=1,
            grad_clip=None,
            ddp_gradient_sync=False,
        )

    assert model.weight.grad is None
    assert actions == ["zero:True"]


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), -0.1])
def test_invalid_batched_loss_stops_before_clip_optimizer_and_scheduler(
    invalid: float,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Invalid accumulated work must not enter clipping or successful-step actions."""

    model = LossModel((torch.tensor(1.0), torch.tensor(invalid)))
    optimizer_set, actions = step_actions()
    monkeypatch.setattr(
        protocol.torch.nn.utils,
        "clip_grad_norm_",
        lambda *_args, **_kwargs: actions.append("clip"),
    )

    with pytest.raises(FloatingPointError, match="non-finite or negative"):
        protocol.train_optimizer_step(
            model,
            batches(2),
            optimizer_set,
            device=torch.device("cpu"),
            accumulation_steps=2,
            grad_clip=1.0,
            ddp_gradient_sync=False,
        )

    assert actions == ["zero:True"]


def test_clipping_result_stays_on_training_device(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Gradient clipping may execute but its diagnostic tensor must remain unused."""

    model = LossModel((torch.tensor(1.0),))
    optimizer_set, actions = step_actions()

    class DeviceOnlyResult:
        """Reject any attempt to inspect or transfer the clipping result."""

        def __getattribute__(self, name: str) -> object:
            """Fail for every access because production must ignore this value."""

            raise AssertionError(f"clip result was accessed through {name}")

    def clip(*_args: object, **kwargs: object) -> DeviceOnlyResult:
        """Record the finite-gradient guard and return an unusable device result."""

        assert kwargs == {"error_if_nonfinite": True}
        actions.append("clip")
        return DeviceOnlyResult()

    monkeypatch.setattr(protocol.torch.nn.utils, "clip_grad_norm_", clip)

    protocol.train_optimizer_step(
        model,
        batches(1),
        optimizer_set,
        device=torch.device("cpu"),
        accumulation_steps=1,
        grad_clip=1.0,
        ddp_gradient_sync=False,
    )

    assert actions == ["zero:True", "clip", "optimizer", "scheduler"]


@pytest.mark.skipif(not torch.cuda.is_available(), reason="requires CUDA")
def test_cuda_step_never_uses_explicit_timing_synchronization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Formal CUDA steps must rely on end-to-end timing instead of forced synchronization."""

    device = torch.device("cuda")
    model = LossModel(
        (
            torch.tensor(1.0, device=device),
            torch.tensor(2.0, device=device),
        )
    ).to(device)
    optimizer_set, _actions = step_actions()

    def reject_synchronize(*_args: object, **_kwargs: object) -> None:
        """Fail if the hot path requests an explicit CUDA timing boundary."""

        raise AssertionError("unexpected torch.cuda.synchronize")

    monkeypatch.setattr(torch.cuda, "synchronize", reject_synchronize)

    result = protocol.train_optimizer_step(
        model,
        batches(2),
        optimizer_set,
        device=device,
        accumulation_steps=2,
        grad_clip=1.0,
        ddp_gradient_sync=False,
    )

    assert result.loss == pytest.approx(1.5)


def test_ddp_suppresses_only_nonfinal_microbatch_reducer_windows() -> None:
    """Accumulation must leave exactly the final backward under DDP synchronization."""

    class DdpLossModel(LossModel):
        """Count local no-sync windows around prescribed backward calls."""

        def __init__(self) -> None:
            """Provide three scalar losses and an empty no-sync counter."""

            super().__init__((torch.tensor(1.0),) * 3)
            self.no_sync_count = 0  # Reducer-suppressed backward windows.

        @contextlib.contextmanager
        def no_sync(self) -> object:
            """Record one reducer-suppressed accumulated micro-batch."""

            self.no_sync_count += 1
            yield

    model = DdpLossModel()
    optimizer_set, _actions = step_actions()

    protocol.train_optimizer_step(
        model,
        batches(3),
        optimizer_set,
        device=torch.device("cpu"),
        accumulation_steps=3,
        grad_clip=None,
        ddp_gradient_sync=True,
    )

    assert model.no_sync_count == 2


def test_periodic_average_flattens_once_and_preserves_parameter_identity() -> None:
    """One interval average must update existing parameters without replacing them."""

    model = torch.nn.Linear(2, 1, bias=True)
    with torch.no_grad():
        model.weight.copy_(torch.tensor([[1.0, 3.0]]))
        model.bias.copy_(torch.tensor([5.0]))
    parameters = tuple(model.parameters())

    def add_remote_rank(tensor: torch.Tensor) -> None:
        """Model the summed parameter vector from one second rank."""

        tensor.add_(torch.tensor([3.0, 5.0, 7.0], dtype=torch.bfloat16))

    flattened_numel = protocol.average_trainable_parameters(
        model,
        world_size=2,
        all_reduce_fn=add_remote_rank,
    )

    assert flattened_numel == 3
    assert all(current is original for current, original in zip(model.parameters(), parameters))
    assert torch.equal(model.weight, torch.tensor([[2.0, 4.0]]))
    assert torch.equal(model.bias, torch.tensor([6.0]))


def test_model_compiles_once_before_device_setup_with_shared_parameters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both modes must receive one compiled wrapper over the sole raw model identity."""

    events: list[str] = []
    raw_model = torch.nn.Linear(2, 2)

    class Tokenizer:
        """Provide the two token attributes used by baseline setup."""

        pad_token = None  # Missing padding token must adopt the EOS token.
        eos_token = "eos"  # Stable padding fallback for the test tokenizer.

    class AutoModelForCausalLM:
        """Return the sole raw model while recording producer order."""

        @staticmethod
        def from_pretrained(_name: str, **_kwargs: object) -> torch.nn.Module:
            """Record raw construction before compilation."""

            events.append("load")
            return raw_model

    class AutoTokenizer:
        """Return the minimal tokenizer used by the setup boundary."""

        @staticmethod
        def from_pretrained(_name: str, **_kwargs: object) -> Tokenizer:
            """Construct one tokenizer without affecting model order."""

            return Tokenizer()

    class Compiled(torch.nn.Module):
        """Expose the original module and its exact Parameter objects."""

        def __init__(self, original: torch.nn.Module) -> None:
            """Retain the canonical model without copying parameters."""

            super().__init__()
            self._orig_mod = original  # Canonical model used for parameter identity.

    def compile_model(model: torch.nn.Module) -> Compiled:
        """Record compilation and return one wrapper around the loader result."""

        assert model is raw_model
        events.append("compile")
        return Compiled(model)

    monkeypatch.setitem(
        sys.modules,
        "transformers",
        SimpleNamespace(
            AutoModelForCausalLM=AutoModelForCausalLM,
            AutoTokenizer=AutoTokenizer,
        ),
    )
    monkeypatch.setattr(torch, "compile", compile_model)
    config = SimpleNamespace(
        model=SimpleNamespace(
            name_or_path="gpt2",
            revision="a" * 40,
            tokenizer_revision="b" * 40,
            trust_remote_code=False,
            dtype="float32",
            compile=True,
        )
    )

    compiled, _tokenizer = load_model_and_tokenizer(config)
    events.append("device")
    compiled.to("cpu")

    assert events == ["load", "compile", "device"]
    assert list(compiled.parameters()) == list(raw_model.parameters())


def test_jsonl_events_remain_in_memory_until_terminal_flush(tmp_path: Path) -> None:
    """Step diagnostics must not touch the shared filesystem before publication."""

    path = tmp_path / "rank.jsonl"
    logger = JsonlLogger(path, rank=3)
    logger.event("optimizer_step", step=1, loss=2.0)

    assert not path.exists()
    logger.flush()

    assert json.loads(path.read_text(encoding="utf-8"))["step"] == 1


def test_rank_metrics_publish_as_one_complete_csv(tmp_path: Path) -> None:
    """Buffered health evidence must become readable through one terminal write."""

    path = tmp_path / "rank.csv"
    rows = [{"step": 1, "loss": 2.0}, {"step": 2, "loss": 1.5}]

    assert not path.exists()
    write_csv(path, rows, ("step", "loss"))

    with path.open(newline="", encoding="utf-8") as handle:
        assert list(csv.DictReader(handle)) == [
            {"step": "1", "loss": "2.0"},
            {"step": "2", "loss": "1.5"},
        ]


def test_full_baseline_config_resolves_the_reference_muon_contract() -> None:
    """Both baseline modes must load the exact nested full-training Muon values."""

    config = load_config(Path("torch_ddp_baselines/configs/gpt2_wikitext2_8n_5000steps.yaml"))

    assert config.optimizer.name == "muon"
    assert config.optimizer.scheduler_total_steps == 5000
    assert config.optimizer.muon.lr == 0.02
    assert config.optimizer.muon.ns_coefficients == pytest.approx((3.4445, -4.775, 2.0315))
    assert config.optimizer.fallback_adamw.lr == pytest.approx(3.0e-4)
    assert config.optimizer.fallback_adamw.weight_decay == pytest.approx(0.01)


def test_short_configs_and_health_preserve_the_exact_100_by_5_contract(
    tmp_path: Path,
) -> None:
    """Short-gate configs and evidence must retain exact steps, tokens, and sync rows."""

    config_root = Path("torch_ddp_baselines/configs")
    adamw = load_config(config_root / "gpt2_wikitext2_8n_500steps_adamw.yaml")
    muon = load_config(config_root / "gpt2_wikitext2_8n_500steps_muon.yaml")
    assert adamw.training.max_steps == muon.training.max_steps == 500
    assert adamw.distributed.periodic_average_interval == 100
    assert adamw.optimizer.name == "adamw"
    assert adamw.optimizer.fallback_adamw.lr == pytest.approx(5.0e-5)
    assert muon.optimizer.name == "muon"
    assert muon.optimizer.scheduler_total_steps == 500
    pbs_script = Path(
        "torch_ddp_baselines/scripts/miyabi/run_gpt2_wikitext2_5000steps.pbs"
    ).read_text(encoding="utf-8")
    assert "export CC=/bin/gcc" in pbs_script

    paths = BaselineRunPaths(tmp_path / "run")
    paths.metrics_dir.mkdir(parents=True)
    paths.final_checkpoint.mkdir(parents=True)
    (paths.final_checkpoint / "model.safetensors").touch()
    atomic_write_json(
        paths.manifest,
        {
            "mode": "periodic_average",
            "backend": "gloo",
            "world_size": 1,
            "expected_world_size": 1,
            "require_distinct_hosts": False,
            "max_steps": 100,
            "periodic_average_interval": 50,
            "runtimes": [{"rank": 0, "hostname": "host", "device_type": "cpu"}],
        },
    )
    atomic_write_json(
        paths.summary,
        {
            "status": "completed",
            "exit_status": 0,
            "final_step": 100,
            "gradient_sync_count": 0,
            "parameter_average_count": 2,
        },
    )
    rank_rows = [
        {
            "step": step,
            "loss": 5.0 - step / 100.0,
            "tokens": 16,
            "cumulative_tokens": 16 * step,
            "gradient_sync_count": 0,
            "parameter_average_count": step // 50,
            "last_model_average_step": (step // 50) * 50,
        }
        for step in range(1, 101)
    ]
    sync_rows = [{"step": step, "sync_kind": "parameter_average"} for step in (50, 100)]
    write_csv(paths.rank_metrics(0), rank_rows, RANK_METRIC_FIELDS)
    write_csv(paths.sync_metrics, sync_rows, SYNC_METRIC_FIELDS)

    result = evaluate_health(paths.root, mode="periodic_average")
    assert result["passed"] is True
    assert result["checks"]["rank_final_tokens"] == {0: 1600}

    write_csv(paths.sync_metrics, [sync_rows[0], *sync_rows], SYNC_METRIC_FIELDS)
    failed = evaluate_health(paths.root, mode="periodic_average")
    assert "synchronization rows do not match" in " ".join(failed["failures"])

    output = tmp_path / "health.json"
    publish_create_only_json(output, result)
    with pytest.raises(FileExistsError):
        publish_create_only_json(output, result)
