"""Verify the unified Learner and Syncer detail Monitor contract."""

from __future__ import annotations

import math
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import orjson
import pytest
import torch

from fs_diloco.core.config import Config
from fs_diloco.observability import monitor as monitor_module
from fs_diloco.observability.monitor import Monitor, evaluate_validation, wandb_identity
from fs_diloco.storage.authority import GlobalModel, SyncerContribution
from fs_diloco.storage.paths import RunPaths


class Telemetry:
    """Retain ordered operational events for diagnostic assertions."""

    def __init__(self) -> None:
        """Start with no emitted events."""

        self.events: list[tuple[str, dict[str, Any]]] = []  # Event name and fields.

    def event(self, name: str, **fields: Any) -> None:
        """Append one operational event."""

        self.events.append((name, fields))


class FakeRun:
    """Implement the W&B Run methods used by Monitor."""

    def __init__(
        self,
        root: Path,
        order: list[str] | None = None,
        *,
        failure: str | None = None,
    ) -> None:
        """Create an effective SDK directory beneath the run root."""

        self.dir = str(root / "wandb/offline-run/files")  # Effective SDK directory.
        Path(self.dir).mkdir(parents=True, exist_ok=True)
        self.logs: list[dict[str, Any]] = []  # Exact history payloads.
        self.summary: dict[str, Any] = FakeSummary(  # Exact terminal payload.
            order,
            failure=failure,
        )
        self.defined: list[str] = []  # Defined metric patterns.
        self.finished = False  # SDK lifecycle completion marker.
        self.order = order  # Optional cross-boundary call order.
        self.failure = failure  # Optional failing SDK boundary.

    def define_metric(self, name: str, **_kwargs: Any) -> None:
        """Retain one metric definition."""

        self.defined.append(name)

    def log(self, row: dict[str, Any]) -> None:
        """Retain one exact history row."""

        if self.failure == "history":
            raise RuntimeError("history failed")
        if self.order is not None:
            self.order.append("wandb_history")
        self.logs.append(dict(row))

    def finish(self) -> None:
        """Mark this fake run closed."""

        if self.failure == "finish":
            raise RuntimeError("finish failed")
        self.finished = True


class FakeSummary(dict[str, Any]):
    """Retain W&B summary updates and their observable call order."""

    def __init__(self, order: list[str] | None, *, failure: str | None = None) -> None:
        """Bind the optional cross-boundary order recorder."""

        super().__init__()
        self.order = order  # Optional shared call-order recorder.
        self.failure = failure  # Optional failing SDK boundary.

    def update(self, *args: Any, **kwargs: Any) -> None:
        """Record one terminal update before applying it."""

        if self.failure == "summary":
            raise RuntimeError("summary failed")
        if self.order is not None:
            self.order.append("wandb_summary")
        super().update(*args, **kwargs)


class Reader:
    """Expose fixed sequential validation blocks."""

    def __init__(self, rows: torch.Tensor) -> None:
        """Retain the validation tensor and lifecycle state."""

        self.rows = rows  # Sequential examples.
        self.block_count = int(rows.shape[0])  # Available example count.
        self.closed = False  # Reader lifecycle marker.

    def read_blocks(self, indices: range) -> torch.Tensor:
        """Return exactly the requested sequential examples."""

        return self.rows[list(indices)]

    def close(self) -> None:
        """Mark this reader closed."""

        self.closed = True


class SequencedLossModel(torch.nn.Module):
    """Return fixed validation losses while recording inference behavior."""

    def __init__(self) -> None:
        """Initialize losses for two full batches and one partial batch."""

        super().__init__()
        self.losses = iter((1.0, 2.0, 4.0))  # Per-batch token means.

    def forward(
        self,
        *,
        input_ids: torch.Tensor,
        labels: torch.Tensor,
        use_cache: bool,
    ) -> SimpleNamespace:
        """Return the next scalar loss under inference semantics."""

        assert torch.equal(input_ids, labels)
        assert use_cache is False
        assert not torch.is_grad_enabled()
        return SimpleNamespace(loss=torch.tensor(next(self.losses)))


def _runtime(
    tmp_path: Path,
    *,
    detail: bool,
    wandb: bool = False,
    validation: bool = False,
) -> SimpleNamespace:
    """Build the resolved-like inputs consumed by Monitor."""

    config = Config()
    config.detail_debug_info = detail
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
    config.sync.stop_after_outer_steps = 1
    return SimpleNamespace(config=config, paths=RunPaths(tmp_path))


def _prepared(*, created_at: float = 0.0) -> SimpleNamespace:
    """Build CPU prepared-state fields for non-validation Monitor tests."""

    return SimpleNamespace(
        control=SimpleNamespace(run_state=SimpleNamespace(created_at=created_at)),
        device=torch.device("cpu"),
        model=None,
        param_index={"total_numel": 0, "params": []},
    )


def _candidate(name: str, *, base: int = 0) -> SyncerContribution:
    """Return one complete selected authority contribution."""

    return SyncerContribution(base, name, f"updates/{name}.safetensors", 2, 10)


def _append(path: Path, row: dict[str, Any]) -> None:
    """Append one orjson row as an external actor would."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as handle:
        handle.write(orjson.dumps(row) + b"\n")


def _learner_row(
    learner_id: str,
    *,
    base: int,
    loss: float,
    peak: int,
    duration: float,
) -> dict[str, Any]:
    """Build one complete Learner aggregation source row."""

    return {
        "timestamp": 8.0,
        "actor_kind": "learner",
        "actor_id": learner_id,
        "event_type": "learner_cycle",
        "base_global_version": base,
        "update_relative_path": f"updates/{learner_id}.safetensors",
        "steps_since_base_at_snapshot": 2,
        "tokens_since_base_at_snapshot": 10,
        "resume_cursor": 2,
        "completed_local_optimizer_steps": 2,
        "cycle_started_at": 1.0,
        "cycle_ended_at": 7.0,
        "cycle_mean_loss": loss,
        "cycle_peak_gpu_memory_allocated_bytes": peak,
        "cycle_duration_seconds": duration,
        "key_events": [
            {"name": "global_model_loaded", "timestamp": 2.0, "version": base},
            {"name": "state_transition", "timestamp": 3.0, "state": "inner_training"},
            {
                "name": "inner_cycle_completed",
                "timestamp": 4.0,
                "base_global_version": base,
            },
            {
                "name": "update_published",
                "timestamp": 5.0,
                "base_global_version": base,
            },
        ],
    }


def _syncer_row(actor_id: str, *, target: int = 1) -> dict[str, Any]:
    """Build one complete target Syncer row suitable for recovery."""

    return {
        "timestamp": 8.0,
        "actor_kind": "syncer",
        "actor_id": actor_id,
        "event_type": "syncer_cycle",
        "global/step": target,
        "train/mean_loss": 2.0,
        "learner/mean_cycle_peak_gpu_memory_allocated_bytes": 10.0,
        "learner/mean_cycle_duration_seconds": 3.0,
        "learner/source_count": 1,
        "learner/source_ids": ["gone"],
        "merge/learner_count": 1,
        "merge/token_count": 10,
        "merge/local_optimizer_steps": 2,
        "merge/duration_seconds": 1.0,
        "learning_rate/configured_outer": 0.1,
        "learning_rate/configured_muon": 0.01,
        "learning_rate/configured_fallback_adamw": 0.001,
        "syncer/cycle_started_at": 1.0,
        "syncer/cycle_ended_at": 7.0,
        "syncer/cycle_duration_seconds": 4.0,
        "syncer/cycle_peak_gpu_memory_allocated_bytes": 20,
        "validation/status": "succeeded",
    }


def _read_rows(path: Path) -> list[dict[str, Any]]:
    """Parse every complete local detail row with the production serializer."""

    return [orjson.loads(line) for line in path.read_bytes().splitlines()]


def test_disabled_detail_is_a_real_noop_for_files_loss_cuda_and_wandb(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Default-disabled detail must avoid every collection and output boundary."""

    runtime = _runtime(tmp_path, detail=False, wandb=True)
    monkeypatch.setattr(
        torch.cuda,
        "reset_peak_memory_stats",
        lambda _device: (_ for _ in ()).throw(AssertionError()),
    )
    monitor = Monitor(
        runtime,
        Telemetry(),
        actor_kind="learner",
        actor_id="learner-a",
        device=torch.device("cpu"),
        wandb_init=lambda **_kwargs: (_ for _ in ()).throw(AssertionError()),
    )

    monkeypatch.setattr(
        monitor_module.torch,
        "stack",
        lambda _values: (_ for _ in ()).throw(AssertionError()),
    )
    prepared = monitor.prepare_step_loss((), examples=0)
    monitor.record_successful_step(prepared)
    monitor.record_key_event("global_model_loaded", version=0)
    monitor.finish()

    assert not runtime.paths.diagnostics.exists()
    assert not (tmp_path / "wandb").exists()
    assert prepared is None


def test_disabled_syncer_skips_clocks_cuda_files_and_wandb(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A disabled Syncer must cross its lifecycle without detail-side effects."""

    runtime = _runtime(tmp_path, detail=False, wandb=True)

    def forbidden(*_args: Any, **_kwargs: Any) -> None:
        """Fail if a disabled detail boundary is touched."""

        raise AssertionError("disabled detail boundary was touched")

    monkeypatch.setattr(torch.cuda, "reset_peak_memory_stats", forbidden)
    monkeypatch.setattr(torch.cuda, "max_memory_allocated", forbidden)
    monitor = Monitor(
        runtime,
        Telemetry(),
        actor_kind="syncer",
        actor_id="leader",
        wall_clock=forbidden,
        monotonic=forbidden,
        wandb_init=forbidden,
    )
    prepared = _prepared()
    prepared.device = torch.device("cuda")

    monitor.start(prepared)
    assert (
        monitor.after_commit(
            GlobalModel(1, "globals/g1.safetensors"),
            (_candidate("a"),),
            torch.empty(0),
            merge_duration_seconds=0.25,
        )
        is None
    )
    assert (
        monitor.finalize(
            SimpleNamespace(
                global_model=GlobalModel(1, "globals/g1.safetensors"),
                run_state=SimpleNamespace(
                    phase="finalized",
                    finalized_at=9.0,
                    training_time_seconds=8.0,
                ),
            )
        )
        is None
    )
    monitor.finish()

    assert not runtime.paths.diagnostics.exists()
    assert not (tmp_path / "wandb").exists()


def test_learner_row_uses_weighted_loss_ordered_events_and_exact_path(tmp_path: Path) -> None:
    """A committed publication must emit one complete canonical Learner row."""

    runtime = _runtime(tmp_path, detail=True)
    monitor = Monitor(
        runtime,
        Telemetry(),
        actor_kind="learner",
        actor_id="learner-a",
        device=torch.device("cpu"),
    )
    monitor.record_key_event("global_model_loaded", version=0)
    monitor.record_state_transition("inner_training")
    monitor.record_successful_step(
        monitor.prepare_step_loss((torch.tensor(1.0), torch.tensor(3.0)), examples=2)
    )
    monitor.record_successful_step(monitor.prepare_step_loss((torch.tensor(4.0),), examples=6))
    monitor.record_key_event("inner_cycle_completed", base_global_version=0)
    monitor.record_key_event("update_published", base_global_version=0)

    emitted = monitor.emit_learner_cycle(
        base_global_version=0,
        update_relative_path="updates/a.safetensors",
        steps_since_base_at_snapshot=2,
        tokens_since_base_at_snapshot=8,
        resume_cursor=3,
        completed_local_optimizer_steps=2,
    )
    monitor.finish()

    path = tmp_path / "diagnostics/learner/learner-a.debug.jsonl"
    assert _read_rows(path)[0] == emitted
    assert emitted is not None
    assert emitted["cycle_mean_loss"] == pytest.approx((2.0 * 2 + 4.0 * 6) / 8)
    assert [event["name"] for event in emitted["key_events"]] == [
        "global_model_loaded",
        "state_transition",
        "inner_cycle_completed",
        "update_published",
    ]


def test_step_loss_uses_one_host_transfer_and_rejects_nonfinite_values(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One stacked transfer must validate loss before successful-step accounting."""

    monitor = Monitor(
        _runtime(tmp_path, detail=True),
        Telemetry(),
        actor_kind="learner",
        actor_id="learner-a",
        device=torch.device("cpu"),
    )
    original_stack = torch.stack
    transfers: list[tuple[object, object]] = []

    class TransferProbe:
        """Wrap the stacked tensor until its sole host transfer."""

        def __init__(self, tensor: torch.Tensor) -> None:
            """Retain the real stacked values."""

            self.tensor = tensor  # Values returned after the transfer.

        def to(self, *, device: object, dtype: object) -> torch.Tensor:
            """Record and delegate the host conversion."""

            transfers.append((device, dtype))
            return self.tensor.to(device=device, dtype=dtype)

    def stack_once(values: tuple[torch.Tensor, ...]) -> TransferProbe:
        """Wrap the production stack operation."""

        return TransferProbe(original_stack(values))

    monkeypatch.setattr(monitor_module.torch, "stack", stack_once)

    prepared = monitor.prepare_step_loss((torch.tensor(1.0), torch.tensor(3.0)), examples=2)
    assert prepared == (2.0, 2)
    assert transfers == [("cpu", torch.float64)]
    with pytest.raises(RuntimeError, match="non-finite or negative"):
        monitor.prepare_step_loss((torch.tensor(float("nan")),), examples=1)
    monitor.finish()


def test_sink_failures_are_diagnosed_without_shortening_the_open_cycle(
    tmp_path: Path,
) -> None:
    """A failed publication row drops loss only and reports a later close failure."""

    telemetry = Telemetry()
    wall_times = iter((10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0, 17.0, 18.0, 19.0))
    monotonic_times = iter((100.0, 105.0, 106.0, 107.0))
    monitor = Monitor(
        _runtime(tmp_path, detail=True),
        telemetry,
        actor_kind="learner",
        actor_id="learner-a",
        device=torch.device("cpu"),
        wall_clock=lambda: next(wall_times),
        monotonic=lambda: next(monotonic_times),
    )
    monitor.record_key_event("global_model_loaded", version=0)
    monitor.record_successful_step(monitor.prepare_step_loss((torch.tensor(2.0),), examples=1))
    working_logger = monitor._logger

    class FailingLogger:
        """Raise whenever Monitor attempts a local row write."""

        def info(self, *_args: Any, **_kwargs: Any) -> None:
            """Model one non-authoritative sink failure."""

            raise OSError("write failed")

    monitor._logger = FailingLogger()
    failed = monitor.emit_learner_cycle(
        base_global_version=0,
        update_relative_path="updates/failed.safetensors",
        steps_since_base_at_snapshot=1,
        tokens_since_base_at_snapshot=1,
        resume_cursor=1,
        completed_local_optimizer_steps=1,
    )
    assert failed is None
    assert monitor._weighted_loss_sum == 0.0
    assert monitor._example_count == 0
    assert monitor._cycle_started_at == 10.0

    monitor._logger = working_logger
    monitor.record_key_event("inner_cycle_completed", base_global_version=0)
    monitor.record_key_event("update_published", base_global_version=0)
    monitor.record_state_transition("post_publish_wait")
    monitor.record_successful_step(monitor.prepare_step_loss((torch.tensor(4.0),), examples=1))
    emitted = monitor.emit_learner_cycle(
        base_global_version=0,
        update_relative_path="updates/succeeded.safetensors",
        steps_since_base_at_snapshot=1,
        tokens_since_base_at_snapshot=1,
        resume_cursor=2,
        completed_local_optimizer_steps=2,
    )

    assert emitted is not None
    assert emitted["cycle_started_at"] == 10.0
    assert emitted["cycle_mean_loss"] == 4.0
    assert any(name == "detail_debug_write_failed" for name, _ in telemetry.events)
    monitor.finish()


def test_sink_initialization_and_close_failures_are_operational_events(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Non-authoritative sink setup and close failures must remain diagnosed."""

    def fail_open(_monitor: Monitor) -> None:
        """Model an unavailable local diagnostics sink."""

        raise OSError("open failed")

    telemetry = Telemetry()
    monkeypatch.setattr(Monitor, "_open_detail_sink", fail_open)
    unavailable = Monitor(
        _runtime(tmp_path / "open", detail=True),
        telemetry,
        actor_kind="syncer",
        actor_id="leader",
    )
    unavailable.finish()
    assert any(name == "detail_debug_initialization_failed" for name, _ in telemetry.events)

    monkeypatch.undo()
    close_telemetry = Telemetry()
    closing = Monitor(
        _runtime(tmp_path / "close", detail=True),
        close_telemetry,
        actor_kind="syncer",
        actor_id="leader",
    )
    assert closing._handler is not None
    closing._handler.close()

    class FailingClose:
        """Raise while flushing a closing diagnostics sink."""

        def flush(self) -> None:
            """Model a close-boundary flush failure."""

            raise OSError("close failed")

        def close(self) -> None:
            """Provide the remaining handler interface."""

    closing._handler = FailingClose()  # type: ignore[assignment]
    closing.finish()
    assert any(name == "detail_debug_close_failed" for name, _ in close_telemetry.events)


def test_direct_replace_discards_only_unpublished_loss_statistics(tmp_path: Path) -> None:
    """A replaced lineage must preserve its open timing, peak, and ordered event window."""

    wall_times = iter((10.0, 11.0, 12.0, 13.0, 14.0, 15.0))
    monotonic_times = iter((100.0, 105.0, 106.0))
    monitor = Monitor(
        _runtime(tmp_path, detail=True),
        Telemetry(),
        actor_kind="learner",
        actor_id="learner-a",
        device=torch.device("cpu"),
        wall_clock=lambda: next(wall_times),
        monotonic=lambda: next(monotonic_times),
    )
    monitor.record_key_event("state_transition", state="inner_training")
    monitor.record_successful_step(monitor.prepare_step_loss((torch.tensor(2.0),), examples=1))
    monitor.discard_learner_cycle()
    monitor.record_key_event("global_model_loaded", version=1)
    monitor.record_successful_step(monitor.prepare_step_loss((torch.tensor(4.0),), examples=1))

    emitted = monitor.emit_learner_cycle(
        base_global_version=1,
        update_relative_path="updates/a.safetensors",
        steps_since_base_at_snapshot=1,
        tokens_since_base_at_snapshot=1,
        resume_cursor=1,
        completed_local_optimizer_steps=1,
    )
    monitor.finish()

    assert emitted is not None
    assert emitted["cycle_started_at"] == 10.0
    assert emitted["cycle_duration_seconds"] == 5.0
    assert emitted["cycle_mean_loss"] == 4.0
    assert [event["name"] for event in emitted["key_events"]] == [
        "state_transition",
        "global_model_loaded",
    ]


def test_selected_rows_use_newest_exact_base_and_independent_fsum_means(
    tmp_path: Path,
) -> None:
    """Only the frozen selected identities and their newest exact-base rows may aggregate."""

    runtime = _runtime(tmp_path, detail=True)
    malformed = _learner_row("b", base=0, loss=100.0, peak=100, duration=100.0)
    malformed["key_events"][1]["unexpected"] = True
    for row in (
        _learner_row("a", base=0, loss=1.0, peak=10, duration=2.0),
        _learner_row("a", base=0, loss=3.0, peak=30, duration=4.0),
        _learner_row("b", base=1, loss=100.0, peak=100, duration=100.0),
        _learner_row("b", base=0, loss=5.0, peak=50, duration=6.0),
        malformed,
        _learner_row("unselected", base=0, loss=100.0, peak=100, duration=100.0),
    ):
        _append(
            tmp_path / f"diagnostics/learner/{row['actor_id']}.debug.jsonl",
            row,
        )
    with (tmp_path / "diagnostics/learner/b.debug.jsonl").open("ab") as handle:
        handle.write(b'{"cycle_mean_loss": NaN}\n')
        handle.write(b'{"actor_kind": "learner"')
    nonfinite = _learner_row("b", base=0, loss=float("nan"), peak=50, duration=6.0)
    invalid_state = _learner_row("b", base=0, loss=5.0, peak=50, duration=6.0)
    invalid_state["key_events"][1]["state"] = "unknown"
    assert not Monitor._valid_learner_cycle(nonfinite, "b", 0)
    assert not Monitor._valid_learner_cycle(invalid_state, "b", 0)
    monitor = Monitor(runtime, Telemetry(), actor_kind="syncer", actor_id="leader")
    monitor.start(_prepared())

    emitted = monitor.after_commit(
        GlobalModel(1, "globals/g1.safetensors"),
        (_candidate("a"), _candidate("b")),
        torch.empty(0),
        merge_duration_seconds=0.25,
    )
    monitor.finish()

    assert emitted is not None
    assert emitted["train/mean_loss"] == math.fsum((3.0, 5.0)) / 2
    assert emitted["learner/mean_cycle_peak_gpu_memory_allocated_bytes"] == 40.0
    assert emitted["learner/mean_cycle_duration_seconds"] == 5.0
    assert emitted["learner/source_ids"] == ["a", "b"]


def test_syncer_preparation_peak_survives_start_until_first_successful_row(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Attaching the prepared CUDA device must not reset first-cycle allocations."""

    runtime = _runtime(tmp_path, detail=True)
    _append(
        tmp_path / "diagnostics/learner/a.debug.jsonl",
        _learner_row("a", base=0, loss=1.0, peak=10, duration=2.0),
    )
    resets: list[torch.device] = []
    monkeypatch.setattr(torch.cuda, "reset_peak_memory_stats", resets.append)
    monkeypatch.setattr(torch.cuda, "max_memory_allocated", lambda _device: 321)
    monitor = Monitor(runtime, Telemetry(), actor_kind="syncer", actor_id="leader")
    prepared = _prepared()
    prepared.device = torch.device("cuda")

    monitor.start(prepared)
    assert resets == []
    emitted = monitor.after_commit(
        GlobalModel(1, "globals/g1.safetensors"),
        (_candidate("a"),),
        torch.empty(0),
        merge_duration_seconds=0.25,
    )
    monitor.finish()

    assert emitted is not None
    assert emitted["syncer/cycle_peak_gpu_memory_allocated_bytes"] == 321
    assert resets == [torch.device("cuda")]


def test_missing_selected_detail_retries_once_and_emits_no_partial_mean(tmp_path: Path) -> None:
    """A missing selected row must produce diagnosed incomplete detail, not a partial mean."""

    runtime = _runtime(tmp_path, detail=True)
    _append(
        tmp_path / "diagnostics/learner/a.debug.jsonl",
        _learner_row("a", base=0, loss=1.0, peak=10, duration=2.0),
    )
    waits: list[float] = []
    telemetry = Telemetry()
    monitor = Monitor(
        runtime,
        telemetry,
        actor_kind="syncer",
        actor_id="leader",
        sleep=waits.append,
    )
    monitor.start(_prepared())
    validation = {
        "status": "succeeded",
        "duration_seconds": 1.5,
        "loss": 2.25,
        "ppl": math.exp(2.25),
        "global_version": 1,
    }

    def due_validation(_version: int, _theta: torch.Tensor) -> dict[str, Any]:
        """Return a due result that must survive the incomplete-source path."""

        return validation

    monitor._evaluate_due_validation = due_validation

    assert (
        monitor.after_commit(
            GlobalModel(1, "globals/g1.safetensors"),
            (_candidate("a"), _candidate("missing")),
            torch.empty(0),
            merge_duration_seconds=0.25,
        )
        is None
    )
    monitor.finish()

    rows = _read_rows(tmp_path / "diagnostics/syncer/leader.debug.jsonl")
    assert waits == [runtime.config.sync.scan_interval_seconds]
    assert rows[0]["event_type"] == "syncer_cycle_incomplete"
    assert "train/mean_loss" not in rows[0]
    assert rows[0]["validation/status"] == "succeeded"
    assert rows[0]["validation/loss"] == 2.25
    assert any(name == "detail_debug_sources_incomplete" for name, _fields in telemetry.events)


def test_syncer_runs_validation_only_at_its_configured_cadence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Detail rows must include validation only on independently due global steps."""

    runtime = _runtime(tmp_path, detail=True, validation=True)
    runtime.config.sync.stop_after_outer_steps = 2
    runtime.config.validation.interval_global_steps = 2
    for base in (0, 1):
        _append(
            tmp_path / "diagnostics/learner/a.debug.jsonl",
            _learner_row("a", base=base, loss=2.0, peak=10, duration=3.0),
        )
    reader = Reader(torch.ones((1, 2), dtype=torch.long))
    evaluated: list[int] = []

    def evaluator(
        _model: torch.nn.Module,
        _reader: Reader,
        _config: Config,
        *,
        global_version: int,
        device: torch.device,
    ) -> dict[str, Any]:
        """Return one complete result while retaining each due version."""

        assert device.type == "cuda"
        evaluated.append(global_version)
        return {
            "status": "succeeded",
            "dataset_size": 1,
            "configured_max_examples": 1,
            "selected_examples": 1,
            "batch_count": 1,
            "target_token_count": 1,
            "duration_seconds": 0.5,
            "loss": 2.0,
            "ppl": math.exp(2.0),
            "global_version": global_version,
        }

    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(torch.cuda, "reset_peak_memory_stats", lambda _device: None)
    monkeypatch.setattr(torch.cuda, "max_memory_allocated", lambda _device: 0)
    monitor = Monitor(
        runtime,
        Telemetry(),
        actor_kind="syncer",
        actor_id="leader",
        validation_reader_factory=lambda _config: reader,
        validation_evaluator=evaluator,
    )
    prepared = _prepared()
    prepared.device = torch.device("cuda")
    prepared.model = torch.nn.Module()
    monitor.start(prepared)

    non_due = monitor.after_commit(
        GlobalModel(1, "globals/g1.safetensors"),
        (_candidate("a", base=0),),
        torch.empty(0),
        merge_duration_seconds=0.25,
    )
    due = monitor.after_commit(
        GlobalModel(2, "globals/g2.safetensors"),
        (_candidate("a", base=1),),
        torch.empty(0),
        merge_duration_seconds=0.25,
    )
    monitor.finish()

    assert non_due is not None and "validation/status" not in non_due
    assert due is not None and due["validation/status"] == "succeeded"
    assert evaluated == [2]
    assert reader.closed is True


def test_due_validation_executes_when_detail_is_disabled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The validation gate must remain independent of disabled detail collection."""

    runtime = _runtime(tmp_path, detail=False, validation=True)
    reader = Reader(torch.ones((1, 2), dtype=torch.long))
    evaluated: list[int] = []

    def evaluator(
        _model: torch.nn.Module,
        _reader: Reader,
        _config: Config,
        *,
        global_version: int,
        device: torch.device,
    ) -> dict[str, Any]:
        """Record the independently due validation call."""

        assert device.type == "cuda"
        evaluated.append(global_version)
        return {"status": "succeeded", "global_version": global_version}

    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monitor = Monitor(
        runtime,
        Telemetry(),
        actor_kind="syncer",
        actor_id="leader",
        validation_reader_factory=lambda _config: reader,
        validation_evaluator=evaluator,
    )
    prepared = _prepared()
    prepared.device = torch.device("cuda")
    prepared.model = torch.nn.Module()
    monitor.start(prepared)

    assert (
        monitor.after_commit(
            GlobalModel(1, "globals/g1.safetensors"),
            (_candidate("a"),),
            torch.empty(0),
            merge_duration_seconds=0.25,
        )
        is None
    )
    monitor.finish()

    assert evaluated == [1]
    assert reader.closed is True
    assert not runtime.paths.diagnostics.exists()


def test_validation_evaluator_exception_becomes_failed_cycle_fields(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An evaluation exception must remain an explicit failed-validation result."""

    runtime = _runtime(tmp_path, detail=True, validation=True)
    _append(
        tmp_path / "diagnostics/learner/a.debug.jsonl",
        _learner_row("a", base=0, loss=2.0, peak=10, duration=3.0),
    )
    reader = Reader(torch.ones((2, 2), dtype=torch.long))

    def evaluator(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        """Model a validation computation failure at the evaluator boundary."""

        raise ValueError("evaluation failed")

    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(torch.cuda, "reset_peak_memory_stats", lambda _device: None)
    monkeypatch.setattr(torch.cuda, "max_memory_allocated", lambda _device: 0)
    monitor = Monitor(
        runtime,
        Telemetry(),
        actor_kind="syncer",
        actor_id="leader",
        validation_reader_factory=lambda _config: reader,
        validation_evaluator=evaluator,
    )
    prepared = _prepared()
    prepared.device = torch.device("cuda")
    prepared.model = torch.nn.Module()
    monitor.start(prepared)

    row = monitor.after_commit(
        GlobalModel(1, "globals/g1.safetensors"),
        (_candidate("a"),),
        torch.empty(0),
        merge_duration_seconds=0.25,
    )
    monitor.finish()

    assert row is not None
    assert row["validation/status"] == "failed"
    assert row["validation/error_category"] == "ValueError"
    assert row["validation/dataset_size"] == 2
    assert row["validation/selected_examples"] == 2
    assert row["validation/batch_count"] == 0
    assert row["validation/target_token_count"] == 0
    assert "validation/error" not in row


def test_wandb_receives_exact_local_cycle_then_exact_finalized_summary(tmp_path: Path) -> None:
    """W&B calls must reuse canonical local rows and occur after their local emission."""

    runtime = _runtime(tmp_path, detail=True, wandb=True)
    _append(
        tmp_path / "diagnostics/learner/a.debug.jsonl",
        _learner_row("a", base=0, loss=2.0, peak=10, duration=3.0),
    )
    telemetry = Telemetry()
    order: list[str] = []
    wandb_run = FakeRun(tmp_path, order)
    captured: list[dict[str, Any]] = []
    monitor = Monitor(
        runtime,
        telemetry,
        actor_kind="syncer",
        actor_id="leader",
        wandb_init=lambda **kwargs: captured.append(kwargs) or wandb_run,
    )
    monitor.start(_prepared(created_at=1.0))
    emit = monitor._try_emit

    def ordered_emit(
        event_type: str,
        fields: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Record successful local emission after its flushed write returns."""

        row = emit(event_type, fields)
        if row is not None:
            order.append(f"local_{event_type}")
        return row

    monitor._try_emit = ordered_emit  # type: ignore[method-assign]
    cycle = monitor.after_commit(
        GlobalModel(1, "globals/g1.safetensors"),
        (_candidate("a"),),
        torch.empty(0),
        merge_duration_seconds=0.25,
    )
    control = SimpleNamespace(
        global_model=GlobalModel(1, "globals/g1.safetensors"),
        run_state=SimpleNamespace(
            phase="finalized",
            finalized_at=9.0,
            training_time_seconds=8.0,
        ),
    )
    finalized = monitor.finalize(control)
    monitor.finish()

    assert wandb_identity(runtime.config, 1.0)[0].startswith("fsd-")
    assert captured[0]["mode"] == runtime.config.wandb.mode
    assert wandb_run.logs == [cycle]
    assert wandb_run.summary == finalized
    assert wandb_run.finished is True
    assert order == [
        "local_syncer_cycle",
        "wandb_history",
        "local_syncer_finalized",
        "wandb_summary",
    ]
    history_event = next(
        fields for name, fields in telemetry.events if name == "wandb_history_logged"
    )
    summary_event = next(
        fields for name, fields in telemetry.events if name == "wandb_summary_updated"
    )
    assert history_event["debug_row"] == cycle
    assert summary_event["debug_row"] == finalized


@pytest.mark.parametrize(
    ("failure", "event_name"),
    [
        ("initialization", "wandb_initialization_failed"),
        ("history", "wandb_history_failed"),
        ("summary", "wandb_summary_failed"),
        ("finish", "wandb_finish_failed"),
    ],
)
def test_wandb_failures_are_diagnosed_without_changing_local_results(
    tmp_path: Path,
    failure: str,
    event_name: str,
) -> None:
    """Every SDK failure boundary must preserve local rows and authority inputs."""

    runtime = _runtime(tmp_path, detail=True, wandb=True)
    _append(
        tmp_path / "diagnostics/learner/a.debug.jsonl",
        _learner_row("a", base=0, loss=2.0, peak=10, duration=3.0),
    )
    telemetry = Telemetry()
    wandb_run = FakeRun(tmp_path, failure=failure)

    def initialize(**_kwargs: Any) -> FakeRun:
        """Fail only the selected SDK initialization boundary."""

        if failure == "initialization":
            raise RuntimeError("initialization failed")
        return wandb_run

    monitor = Monitor(
        runtime,
        telemetry,
        actor_kind="syncer",
        actor_id="leader",
        wandb_init=initialize,
    )
    monitor.start(_prepared(created_at=1.0))
    cycle = monitor.after_commit(
        GlobalModel(1, "globals/g1.safetensors"),
        (_candidate("a"),),
        torch.empty(0),
        merge_duration_seconds=0.25,
    )
    control = SimpleNamespace(
        global_model=GlobalModel(1, "globals/g1.safetensors"),
        run_state=SimpleNamespace(
            phase="finalized",
            finalized_at=9.0,
            training_time_seconds=8.0,
        ),
    )
    authority_input = (
        control.global_model,
        vars(control.run_state).copy(),
    )
    finalized = monitor.finalize(control)
    monitor.finish()

    assert cycle is not None
    assert finalized is not None
    assert (control.global_model, vars(control.run_state)) == authority_input
    failure_fields = next(fields for name, fields in telemetry.events if name == event_name)
    expected: dict[str, Any] = {
        "error_category": "RuntimeError",
        "error": f"{failure} failed",
    }
    if failure == "history":
        expected["debug_row"] = cycle
    elif failure == "summary":
        expected["debug_row"] = finalized
    assert failure_fields == expected


def test_failed_local_syncer_row_suppresses_wandb_history(tmp_path: Path) -> None:
    """W&B must never receive a Syncer row whose local JSONL emission failed."""

    runtime = _runtime(tmp_path, detail=True, wandb=True)
    _append(
        tmp_path / "diagnostics/learner/a.debug.jsonl",
        _learner_row("a", base=0, loss=2.0, peak=10, duration=3.0),
    )
    telemetry = Telemetry()
    wandb_run = FakeRun(tmp_path)
    monitor = Monitor(
        runtime,
        telemetry,
        actor_kind="syncer",
        actor_id="leader",
        wandb_init=lambda **_kwargs: wandb_run,
    )
    monitor.start(_prepared(created_at=1.0))
    working_logger = monitor._logger

    class FailingLogger:
        """Reject the selected local Syncer JSONL write."""

        def info(self, *_args: Any, **_kwargs: Any) -> None:
            """Model one local row failure before the W&B boundary."""

            raise RuntimeError("local write failed")

    monitor._logger = FailingLogger()
    committed = GlobalModel(1, "globals/g1.safetensors")
    emitted = monitor.after_commit(
        committed,
        (_candidate("a"),),
        torch.empty(0),
        merge_duration_seconds=0.25,
    )
    monitor._logger = working_logger
    monitor.finish()

    assert emitted is None
    assert committed == GlobalModel(1, "globals/g1.safetensors")
    assert wandb_run.logs == []
    assert not any(
        name in {"wandb_history_logged", "wandb_history_failed"}
        for name, _fields in telemetry.events
    )
    failure_fields = next(
        fields for name, fields in telemetry.events if name == "detail_debug_write_failed"
    )
    assert failure_fields == {
        "detail_event_type": "syncer_cycle",
        "error_category": "RuntimeError",
        "error": "local write failed",
    }


def test_fresh_leader_recovers_unique_target_cycle_without_learner_readback(tmp_path: Path) -> None:
    """Already-committed horizon finalization must copy one prior complete Syncer row."""

    runtime = _runtime(tmp_path, detail=True)
    source = _syncer_row("prior")
    malformed = {**source, "actor_id": "malformed", "learner/source_count": 2}
    _append(tmp_path / "diagnostics/syncer/malformed.debug.jsonl", malformed)
    _append(tmp_path / "diagnostics/syncer/prior.debug.jsonl", source)
    monitor = Monitor(runtime, Telemetry(), actor_kind="syncer", actor_id="replacement")
    monitor.start(_prepared())
    control = SimpleNamespace(
        global_model=GlobalModel(1, "globals/g1.safetensors"),
        run_state=SimpleNamespace(
            phase="finalized",
            finalized_at=9.0,
            training_time_seconds=8.0,
        ),
    )

    finalized = monitor.finalize(control)
    monitor.finish()

    assert finalized is not None
    copied = {
        key: value
        for key, value in source.items()
        if key.startswith(("train/", "learner/", "merge/", "learning_rate/", "validation/"))
    }
    assert {key: finalized[key] for key in copied} == copied
    assert finalized["final_validation_status"] == "succeeded"
    assert "syncer/cycle_duration_seconds" not in finalized


@pytest.mark.parametrize("matching_rows", [0, 2])
def test_fresh_leader_rejects_missing_or_ambiguous_target_cycles(
    tmp_path: Path,
    matching_rows: int,
) -> None:
    """Recovery must diagnose any target-step cardinality other than exactly one."""

    runtime = _runtime(tmp_path, detail=True)
    for index in range(matching_rows):
        actor_id = f"prior-{index}"
        _append(
            tmp_path / f"diagnostics/syncer/{actor_id}.debug.jsonl",
            _syncer_row(actor_id),
        )
    telemetry = Telemetry()
    monitor = Monitor(runtime, telemetry, actor_kind="syncer", actor_id="replacement")
    monitor.start(_prepared())
    control = SimpleNamespace(
        global_model=GlobalModel(1, "globals/g1.safetensors"),
        run_state=SimpleNamespace(
            phase="finalized",
            finalized_at=9.0,
            training_time_seconds=8.0,
        ),
    )

    assert monitor.finalize(control) is None
    monitor.finish()
    event = next(
        fields for name, fields in telemetry.events if name == "detail_debug_target_recovery_failed"
    )
    assert event["matching_cycle_count"] == matching_rows


def test_validation_weights_partial_batch_by_causal_target_tokens() -> None:
    """A partial final batch must contribute every target without padding."""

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
    assert record["target_token_count"] == 15
    assert record["loss"] == pytest.approx(2.0)
    assert record["ppl"] == pytest.approx(math.exp(2.0))
    assert model.training is True


def test_validation_setup_remains_independent_when_detail_is_disabled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Validation enablement must still enforce its fatal CUDA setup boundary."""

    runtime = _runtime(tmp_path, detail=False, validation=True)
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    monitor = Monitor(runtime, Telemetry(), actor_kind="syncer", actor_id="leader")
    prepared = SimpleNamespace(
        control=SimpleNamespace(run_state=SimpleNamespace(created_at=0.0)),
        device=torch.device("cuda"),
        model=torch.nn.Module(),
        param_index={},
    )

    with pytest.raises(RuntimeError, match="validation requires"):
        monitor.start(prepared)
    monitor.finish()

    assert not runtime.paths.diagnostics.exists()
    assert not (tmp_path / "summary.json").exists()
