"""Verify optional Syncer W&B, validation, and derived-summary boundaries."""

from __future__ import annotations

import builtins
import math
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import torch

from fs_diloco.core.config import Config
from fs_diloco.modeling.hf_model import TinyCausalLM
from fs_diloco.modeling.param_index import build_param_index, flatten_trainable_params
from fs_diloco.runtime import syncer_observability as module
from fs_diloco.runtime.syncer_observability import (
    SyncerObservability,
    evaluate_validation,
    wandb_identity,
)
from fs_diloco.storage.atomic_io import read_json
from fs_diloco.storage.authority import GlobalModel, SyncerContribution
from fs_diloco.storage.paths import RunPaths


class Telemetry:
    """Retain local diagnostic events for non-authoritative failure assertions."""

    def __init__(self) -> None:
        """Start with an empty ordered event sink."""

        self.events: list[tuple[str, dict[str, Any]]] = []  # Event name and fields.

    def event(self, name: str, **fields: Any) -> None:
        """Append one best-effort diagnostic event."""

        self.events.append((name, fields))


class FakeRun:
    """Model the W&B Run surface used by the Syncer."""

    def __init__(self, root: Path, *, fail_log: bool = False) -> None:
        """Create one effective directory and configurable history failure."""

        self.dir = str(root / "wandb/offline-run/files")  # Effective SDK files directory.
        Path(self.dir).mkdir(parents=True, exist_ok=True)
        self.fail_log = fail_log  # Whether history publication raises.
        self.defined: list[tuple[tuple[Any, ...], dict[str, Any]]] = []  # Metric definitions.
        self.logs: list[dict[str, Any]] = []  # Successful history rows.
        self.summary: dict[str, Any] = {}  # Terminal W&B summary fields.
        self.finished = False  # Whether the lifecycle was closed.

    def define_metric(self, *args: Any, **kwargs: Any) -> None:
        """Retain one metric-axis definition."""

        self.defined.append((args, kwargs))

    def log(self, row: dict[str, Any]) -> None:
        """Retain one row or inject the requested SDK failure."""

        if self.fail_log:
            raise RuntimeError("history unavailable")
        self.logs.append(dict(row))

    def finish(self) -> None:
        """Mark the fake SDK lifecycle closed."""

        self.finished = True


class Reader:
    """Expose fixed sequential validation blocks."""

    def __init__(self, rows: torch.Tensor) -> None:
        """Retain one finite CPU block tensor."""

        self.rows = rows  # Sequential validation examples.
        self.block_count = int(rows.shape[0])  # Original dataset size.
        self.closed = False  # Whether observability released the reader.

    def read_blocks(self, indices: range) -> torch.Tensor:
        """Return exactly the requested sequential block rows."""

        return self.rows[list(indices)]

    def close(self) -> None:
        """Record lifecycle closure."""

        self.closed = True


class SequencedLossModel(torch.nn.Module):
    """Return fixed batch losses while exposing evaluation-mode invariants."""

    def __init__(self) -> None:
        """Initialize three losses for two full and one partial batch."""

        super().__init__()
        self.losses = iter((1.0, 2.0, 4.0))  # Per-batch token-mean losses.
        self.calls: list[tuple[int, bool, bool]] = []  # Batch size, cache, grad mode.

    def forward(
        self,
        *,
        input_ids: torch.Tensor,
        labels: torch.Tensor,
        use_cache: bool,
    ) -> SimpleNamespace:
        """Return the next scalar loss and retain inference call facts."""

        assert torch.equal(input_ids, labels)
        self.calls.append((int(input_ids.shape[0]), use_cache, torch.is_grad_enabled()))
        return SimpleNamespace(loss=torch.tensor(next(self.losses)))


def _runtime(tmp_path: Path, *, wandb: bool, validation: bool) -> SimpleNamespace:
    """Build one resolved-like runtime with fixed current identities."""

    config = Config()
    config.run.name = "formal_run"
    config.run.run_id = "run_01"
    config.run.shared_root = str(tmp_path)
    config.model.name_or_path = "org/model"
    config.data.dataset_name = "Salesforce/wikitext"
    config.data.dataset_config_name = "wikitext-2-raw-v1"
    config.inner_optimizer.name = "muon"
    config.wandb.enabled = wandb
    config.validation.enabled = validation
    config.validation.val_batch_size = 2
    config.validation.max_val_batches = 3
    config.validation.preprocessed_artifact_path = str(tmp_path / "validation.safetensors")
    config.syncer.device = "cuda" if validation else "cpu"
    config.sync.stop_after_outer_steps = 5
    tmp_path.mkdir(parents=True, exist_ok=True)
    return SimpleNamespace(config=config, paths=RunPaths(tmp_path))


def _prepared(*, created_at: float, validation: bool) -> SimpleNamespace:
    """Build the prepared leader fields consumed by optional output setup."""

    return SimpleNamespace(
        control=SimpleNamespace(run_state=SimpleNamespace(created_at=created_at)),
        device=torch.device("cuda" if validation else "cpu"),
        model=torch.nn.Module() if validation else None,
        param_index={"total_numel": 0, "params": []},
    )


def _candidate(name: str, loss: float) -> SyncerContribution:
    """Return one complete selected contribution for merge reporting."""

    return SyncerContribution(0, name, f"updates/{name}", 2, 10, loss)


def test_disabled_observability_imports_no_wandb_and_creates_no_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both default-disabled features must have no import or filesystem side effect."""

    runtime = _runtime(tmp_path, wandb=False, validation=False)
    original_import = builtins.__import__

    def guarded_import(name: str, *args: Any, **kwargs: Any) -> Any:
        """Reject any deferred W&B import while delegating every other module."""

        if name == "wandb":
            raise AssertionError("disabled W&B was imported")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    observer = SyncerObservability(runtime, Telemetry())
    observer.start(_prepared(created_at=0.0, validation=False))
    observer.finish()

    assert not (tmp_path / "wandb").exists()
    assert not (tmp_path / "summary.json").exists()


def test_wandb_identity_and_explicit_online_initialization_are_stable(tmp_path: Path) -> None:
    """A replacement Syncer must reuse exact names, ID, mode, and run-root directory."""

    created_at = datetime(2026, 9, 1, 9, 17, tzinfo=timezone.utc).timestamp()
    runtime = _runtime(tmp_path, wandb=True, validation=False)
    runtime.config.wandb.mode = "online"
    runtime.config.wandb.entity = "research-team"
    runtime.config.wandb.tags = ["formal", "muon"]
    captured: list[dict[str, Any]] = []
    run = FakeRun(tmp_path)

    def init(**kwargs: Any) -> FakeRun:
        """Capture the exact SDK initialization contract."""

        captured.append(kwargs)
        return run

    observer = SyncerObservability(runtime, Telemetry(), wandb_init=init)
    observer.start(_prepared(created_at=created_at, validation=False))

    assert wandb_identity(runtime.config, created_at) == (
        "fsd-org-model-salesforce-wikitext-wikitext-2-raw-v1-202609",
        "formal-run-muon-run-01-2609010917",
    )
    assert captured == [
        {
            "mode": "online",
            "dir": str(tmp_path),
            "project": "fsd-org-model-salesforce-wikitext-wikitext-2-raw-v1-202609",
            "name": "formal-run-muon-run-01-2609010917",
            "id": "run_01",
            "resume": "allow",
            "entity": "research-team",
            "tags": ["formal", "muon"],
        }
    ]
    assert run.defined[0] == (("global/step",), {})
    observer.finish()
    assert run.finished is True

    resumed_run = FakeRun(tmp_path)
    resumed = SyncerObservability(
        runtime,
        Telemetry(),
        wandb_init=lambda **kwargs: captured.append(kwargs) or resumed_run,
    )
    resumed.start(_prepared(created_at=created_at, validation=False))

    assert captured[1] == captured[0]
    assert resumed_run.logs == []
    resumed.finish()


def test_wandb_initialization_failure_is_only_a_local_diagnostic(tmp_path: Path) -> None:
    """An online SDK failure must not silently switch modes or abort observer setup."""

    runtime = _runtime(tmp_path, wandb=True, validation=False)
    runtime.config.wandb.mode = "online"
    telemetry = Telemetry()

    def fail_init(**_kwargs: Any) -> None:
        """Represent missing online credentials or network service."""

        raise RuntimeError("online unavailable")

    observer = SyncerObservability(runtime, telemetry, wandb_init=fail_init)
    observer.start(_prepared(created_at=0.0, validation=False))

    assert observer.wandb_failed is True
    assert telemetry.events[0][0] == "wandb_initialization_failed"


def test_failed_sdk_and_diagnostic_sinks_cannot_stop_protocol_setup(tmp_path: Path) -> None:
    """Even a secondary telemetry failure must not promote W&B into authority."""

    runtime = _runtime(tmp_path, wandb=True, validation=False)

    class BrokenTelemetry:
        """Reject every non-authoritative diagnostic write."""

        def event(self, _name: str, **_fields: Any) -> None:
            """Represent an unavailable diagnostic filesystem."""

            raise OSError("diagnostics unavailable")

    observer = SyncerObservability(
        runtime,
        BrokenTelemetry(),
        wandb_init=lambda **_kwargs: (_ for _ in ()).throw(RuntimeError("SDK unavailable")),
    )

    observer.start(_prepared(created_at=0.0, validation=False))
    observer.finish()

    assert observer.wandb_failed is True


def test_validation_weights_partial_batches_by_causal_target_tokens() -> None:
    """A short final batch must contribute all targets without padding or duplication."""

    config = Config()
    config.validation.val_batch_size = 2
    config.validation.max_val_batches = 3
    reader = Reader(torch.arange(20, dtype=torch.long).reshape(5, 4))
    model = SequencedLossModel()
    model.train()

    record = evaluate_validation(
        model,
        reader,
        config,
        global_version=2,
        device=torch.device("cpu"),
    )

    assert record["status"] == "succeeded"
    assert record["selected_examples"] == 5
    assert record["batch_count"] == 3
    assert record["target_token_count"] == 15
    assert record["loss"] == pytest.approx(2.0)
    assert record["ppl"] == pytest.approx(math.exp(2.0))
    assert model.calls == [(2, False, False), (2, False, False), (1, False, False)]
    assert model.training is True


def test_validation_subset_stops_at_the_configured_example_limit() -> None:
    """A larger dataset must not extend evaluation beyond the fixed sequential prefix."""

    config = Config()
    config.validation.val_batch_size = 2
    config.validation.max_val_batches = 3
    reader = Reader(torch.arange(28, dtype=torch.long).reshape(7, 4))
    model = SequencedLossModel()

    record = evaluate_validation(
        model,
        reader,
        config,
        global_version=2,
        device=torch.device("cpu"),
    )

    assert record["dataset_size"] == 7
    assert record["configured_max_examples"] == 6
    assert record["selected_examples"] == 6
    assert record["batch_count"] == 3
    assert record["loss"] == pytest.approx(7.0 / 3.0)
    assert model.calls == [(2, False, False)] * 3


def test_empty_validation_artifact_fails_before_observability_starts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An empty fixed dataset must stop the Syncer before any committed merge loop."""

    runtime = _runtime(tmp_path, wandb=False, validation=True)
    reader = Reader(torch.empty((0, 4), dtype=torch.long))
    monkeypatch.setattr(module.torch.cuda, "is_available", lambda: True)
    observer = SyncerObservability(
        runtime,
        Telemetry(),
        validation_reader_factory=lambda _config: reader,
    )

    with pytest.raises(RuntimeError, match="must not be empty"):
        observer.start(_prepared(created_at=0.0, validation=True))
    observer.finish()

    assert reader.closed is True


@pytest.mark.skipif(not torch.cuda.is_available(), reason="requires CUDA")
def test_committed_flat_weights_drive_real_gpu_validation(tmp_path: Path) -> None:
    """Validation must load the just-committed GPU vector into the retained model directly."""

    runtime = _runtime(tmp_path, wandb=False, validation=True)
    runtime.config.sync.stop_after_outer_steps = 1
    runtime.config.validation.interval_global_steps = 1
    model = TinyCausalLM(vocab_size=16, hidden_size=4).to("cuda")
    index = build_param_index(model, model_name_or_path="synthetic-tiny")
    theta = flatten_trainable_params(model, index, device="cuda")
    reader = Reader(torch.arange(20, dtype=torch.long).reshape(5, 4) % 16)
    prepared = SimpleNamespace(
        control=SimpleNamespace(run_state=SimpleNamespace(created_at=0.0)),
        device=torch.device("cuda"),
        model=model,
        param_index=index,
    )
    observer = SyncerObservability(
        runtime,
        Telemetry(),
        validation_reader_factory=lambda _config: reader,
    )

    observer.start(prepared)
    observer.after_commit(
        GlobalModel(1, "globals/g1.safetensors"),
        (_candidate("a", 1.0),),
        theta,
        merge_duration_seconds=0.1,
    )
    record = read_json(tmp_path / "summary.json")["validation_by_global_version"]["1"]

    assert record["status"] == "succeeded"
    assert record["selected_examples"] == 5
    assert record["batch_count"] == 3
    assert record["target_token_count"] == 15
    assert math.isfinite(record["loss"])
    assert math.isfinite(record["ppl"])
    observer.finish()


def test_cadence_summary_wandb_rows_and_final_fields_share_one_source(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """G=2, G=4, and K=5 must each validate once and finalize from production state."""

    runtime = _runtime(tmp_path, wandb=True, validation=True)
    runtime.config.validation.interval_global_steps = 2
    reader = Reader(torch.ones((5, 4), dtype=torch.long))
    run = FakeRun(tmp_path)
    calls: list[int] = []

    def evaluator(
        _model: torch.nn.Module,
        _reader: Reader,
        _config: Config,
        *,
        global_version: int,
        device: torch.device,
    ) -> dict[str, Any]:
        """Return deterministic complete metrics for each due version."""

        assert device.type == "cuda"
        calls.append(global_version)
        return {
            "status": "succeeded",
            "loss": float(global_version),
            "ppl": math.exp(float(global_version)),
            "dataset_size": 5,
            "configured_max_examples": 6,
            "selected_examples": 5,
            "batch_count": 3,
            "target_token_count": 15,
            "duration_seconds": 0.25,
            "global_version": global_version,
        }

    monkeypatch.setattr(module.torch.cuda, "is_available", lambda: True)
    telemetry = Telemetry()
    observer = SyncerObservability(
        runtime,
        telemetry,
        wandb_init=lambda **_kwargs: run,
        validation_reader_factory=lambda _config: reader,
        validation_evaluator=evaluator,
    )
    observer.start(_prepared(created_at=1_800_000_000.0, validation=True))
    candidates = (_candidate("a", 1.0), _candidate("b", 3.0))

    for version in range(1, 6):
        observer.after_commit(
            GlobalModel(version, f"globals/g{version}.safetensors"),
            candidates,
            torch.empty(0),
            merge_duration_seconds=0.5,
        )

    assert calls == [2, 4, 5]
    assert [row["global/step"] for row in run.logs] == [1, 2, 3, 4, 5]
    assert run.logs[0]["train/mean_loss"] == 2.0
    assert run.logs[0]["merge/learner_count"] == 2
    assert run.logs[0]["merge/token_count"] == 20
    assert run.logs[0]["merge/local_optimizer_steps"] == 4
    assert run.logs[0]["learning_rate/configured_muon"] == 0.02
    assert "validation/loss" not in run.logs[0]
    assert run.logs[1]["validation/loss"] == 2.0
    periodic = read_json(tmp_path / "summary.json")
    assert set(periodic["validation_by_global_version"]) == {"2", "4", "5"}

    state = SimpleNamespace(
        phase="finalized",
        created_at=100.0,
        finalized_at=160.0,
        training_time_seconds=60.0,
        final_mean_loss=1.25,
        final_report_count=8,
    )
    control = SimpleNamespace(
        global_model=GlobalModel(5, "globals/g5.safetensors"),
        run_state=state,
    )
    observer.finalize(control)
    finalized = read_json(tmp_path / "summary.json")
    before = (tmp_path / "summary.json").read_bytes()

    assert finalized["training_status"] == "finalized"
    assert finalized["global_weights_path"] == "globals/g5.safetensors"
    assert finalized["training_time_seconds"] == 60.0
    assert finalized["final_mean_train_loss"] == 1.25
    assert finalized["final_report_count"] == 8
    assert run.summary["final_validation_status"] == "succeeded"
    assert run.summary["training_time_seconds"] == 60.0
    assert run.summary["final_mean_train_loss"] == 1.25
    assert run.summary["final_report_count"] == 8
    summary_event = next(
        fields for name, fields in telemetry.events if name == "wandb_summary_updated"
    )
    assert summary_event == {
        "final_global_version": 5,
        "training_time_seconds": 60.0,
        "final_mean_train_loss": 1.25,
        "final_report_count": 8,
        "final_validation_status": "succeeded",
    }
    with pytest.raises(RuntimeError, match="not open"):
        observer.after_commit(
            GlobalModel(5, "globals/g5.safetensors"),
            candidates,
            torch.empty(0),
            merge_duration_seconds=0.5,
        )
    assert (tmp_path / "summary.json").read_bytes() == before
    observer.finish()
    assert reader.closed is True
    assert run.finished is True


@pytest.mark.parametrize("failing_output", ["summary", "wandb"])
def test_validation_outputs_fail_independently_after_commit(
    failing_output: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed local summary or W&B write must not suppress the other output."""

    runtime = _runtime(tmp_path, wandb=True, validation=True)
    runtime.config.validation.interval_global_steps = 1
    reader = Reader(torch.ones((1, 4), dtype=torch.long))
    run = FakeRun(tmp_path, fail_log=failing_output == "wandb")
    monkeypatch.setattr(module.torch.cuda, "is_available", lambda: True)
    if failing_output == "summary":
        monkeypatch.setattr(
            module,
            "atomic_write_json",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("summary unavailable")),
        )
    observer = SyncerObservability(
        runtime,
        Telemetry(),
        wandb_init=lambda **_kwargs: run,
        validation_reader_factory=lambda _config: reader,
        validation_evaluator=lambda *_args, **_kwargs: {
            "status": "failed",
            "dataset_size": 1,
            "configured_max_examples": 6,
            "selected_examples": 1,
            "batch_count": 0,
            "target_token_count": 0,
            "duration_seconds": 0.1,
            "global_version": 1,
            "error_category": "RuntimeError",
        },
    )
    observer.start(_prepared(created_at=0.0, validation=True))
    observer.after_commit(
        GlobalModel(1, "globals/g1.safetensors"),
        (_candidate("a", 1.0),),
        torch.empty(0),
        merge_duration_seconds=0.1,
    )

    if failing_output == "summary":
        assert observer.summary_failed is True
        assert run.logs[0]["validation/status"] == "failed"
    else:
        assert observer.wandb_failed is True
        assert (
            read_json(tmp_path / "summary.json")["validation_by_global_version"]["1"]["status"]
            == "failed"
        )


@pytest.mark.integration
def test_real_wandb_offline_run_stays_under_the_run_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The locked SDK must create offline history only inside the run-root W&B tree."""

    monkeypatch.setenv("WANDB_SILENT", "true")
    runtime = _runtime(tmp_path, wandb=True, validation=False)
    observer = SyncerObservability(runtime, Telemetry())

    observer.start(_prepared(created_at=0.0, validation=False))
    observer.finish()

    assert (tmp_path / "wandb").is_dir()
    assert list((tmp_path / "wandb").glob("offline-run-*"))
