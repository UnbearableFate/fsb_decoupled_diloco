"""Verify split actor monitors, validation, and W&B side-effect boundaries."""

from __future__ import annotations

import ast
import logging
import math
from pathlib import Path
from typing import Any

import orjson
import pytest
import torch

from fs_diloco.core.config import Config
from fs_diloco.observability.learner_monitor import LearnerMonitor
from fs_diloco.observability.monitor import ActorMonitor
from fs_diloco.observability.syncer_monitor import SyncerMonitor
from fs_diloco.observability.wandb_reporter import WandbReporter, wandb_identity
from fs_diloco.runtime.validation import ValidationRecord, ValidationResult, ValidationRunner
from fs_diloco.storage.atomic_io import publish_create_only_bytes
from fs_diloco.storage.authority import (
    GlobalModel,
    RunState,
    SyncerContribution,
    SyncerControlObservation,
)
from fs_diloco.storage.paths import RunPaths
from fs_diloco.storage.run_initializer import RuntimeRun


class Clock:
    """Provide independently mutable wall and monotonic time to monitor tests."""

    def __init__(self, value: float = 10.0) -> None:
        """Start at one finite value."""

        self.value = value  # Current deterministic time.

    def __call__(self) -> float:
        """Return current deterministic time."""

        return self.value


class Reader:
    """Expose a fixed validation size and close lifecycle."""

    def __init__(self, block_count: int = 4) -> None:
        """Retain the configured number of available examples."""

        self.block_count = block_count  # Fixed artifact row count.
        self.closed = False  # Reader lifecycle evidence.

    def close(self) -> None:
        """Record the sole close operation."""

        self.closed = True


class FakeRun:
    """Capture W&B history, summary, metric definitions, and finish calls."""

    def __init__(self, root: Path, *, failure: str | None = None) -> None:
        """Place the effective SDK directory beneath the required wandb root."""

        self.dir = str(root / "wandb/offline-run/files")  # Effective SDK directory.
        Path(self.dir).mkdir(parents=True, exist_ok=True)
        self.failure = failure  # Optional failing SDK stage.
        self.logs: list[dict[str, object]] = []  # Exact history payloads.
        self.summary = FakeSummary(failure=failure)  # Exact terminal payload.
        self.metrics: list[tuple[str, dict[str, object]]] = []  # Metric definitions.
        self.finish_calls = 0  # Idempotent close evidence.

    def define_metric(self, name: str, **kwargs: object) -> None:
        """Record one metric definition."""

        self.metrics.append((name, dict(kwargs)))

    def log(self, row: dict[str, object]) -> None:
        """Append an exact history mapping or inject one SDK failure."""

        if self.failure == "history":
            raise RuntimeError("history unavailable")
        self.logs.append(dict(row))

    def finish(self) -> None:
        """Record one finish call or inject one SDK failure."""

        self.finish_calls += 1
        if self.failure == "finish":
            raise RuntimeError("finish unavailable")


class FakeSummary(dict[str, object]):
    """Capture the exact terminal summary update mapping."""

    def __init__(self, *, failure: str | None) -> None:
        """Retain the optional failing summary stage."""

        super().__init__()
        self.failure = failure  # Optional summary failure.

    def update(self, *args: Any, **kwargs: object) -> None:
        """Apply or reject one summary update."""

        if self.failure == "summary":
            raise RuntimeError("summary unavailable")
        super().update(*args, **kwargs)


class BrokenWriter:
    """Fail every append and count attempts without touching a real JSONL."""

    def __init__(self) -> None:
        """Start before any attempted write."""

        self.calls = 0  # Number of append attempts.

    def write(self, _payload: bytes) -> None:
        """Fail the sole allowed append attempt."""

        self.calls += 1
        raise OSError("storage unavailable")

    def flush(self) -> None:
        """Provide the unused file interface."""

    def fileno(self) -> int:
        """Provide the unused file interface."""

        return -1

    def close(self) -> None:
        """Provide best-effort close after the writer becomes unavailable."""


def _runtime(
    tmp_path: Path,
    *,
    learner_debug: bool = True,
    syncer_debug: bool = True,
    validation: bool = False,
    wandb: bool = False,
) -> RuntimeRun:
    """Create resolved-like runtime inputs and only the active diagnostic directories."""

    config = Config()
    config.run.run_id = "run-monitor"
    config.run.shared_root = str(tmp_path)
    config.learner.debug_enabled = learner_debug
    config.syncer.debug_enabled = syncer_debug
    config.validation.enabled = validation
    config.validation.interval_global_steps = 5
    config.validation.val_batch_size = 2
    config.validation.max_val_batches = 2
    config.validation.preprocessed_artifact_path = str(
        tmp_path / "validation.safetensors"
    )
    config.wandb.enabled = wandb
    config.sync.stop_after_outer_steps = 5
    paths = RunPaths(tmp_path)
    if learner_debug:
        (paths.diagnostics / "learner").mkdir(parents=True)
    if syncer_debug:
        (paths.diagnostics / "syncer").mkdir(parents=True, exist_ok=True)
    if validation:
        (paths.diagnostics / "validation").mkdir(parents=True, exist_ok=True)
    return RuntimeRun(config=config, run_record={"run_id": "run-monitor"}, paths=paths)


def _candidate(identity: str, *, path: str | None = None) -> SyncerContribution:
    """Build one complete frozen contribution for base four."""

    return SyncerContribution(
        4,
        identity,
        path or f"updates/g4/{identity}--00000000-0000-4000-8000-000000000000.safetensors",
        3,
        30,
    )


def _finalized_control(weight_path: str) -> SyncerControlObservation:
    """Build complete finalized target authority state."""

    state = RunState(
        "run-monitor",
        "finalized",
        10.0,
        2,
        None,
        None,
        "target reached",
        1,
        20.0,
        21.0,
        30.0,
        40.0,
        30.0,
        0,
        0.0,
        0.0,
        0,
    )
    return SyncerControlObservation(GlobalModel(5, weight_path), state)


def _read_rows(path: Path) -> list[dict[str, object]]:
    """Parse every complete JSONL row written by one monitor."""

    return [orjson.loads(line) for line in path.read_bytes().splitlines()]


def test_actor_monitor_claim_identity_and_reserved_fields(tmp_path: Path) -> None:
    """One active identity owns one claim and callers cannot replace common fields."""

    directory = tmp_path / "diagnostics/learner"
    directory.mkdir(parents=True)
    monitor = ActorMonitor(
        diagnostics_root=tmp_path / "diagnostics",
        actor_kind="learner",
        actor_id="learner-a",
        attempt_id="attempt-a",
    )
    row = monitor.event("declared", base_global_version=0)
    assert row is not None
    assert set(row).issuperset(
        {"timestamp", "actor_kind", "actor_id", "attempt_id", "event_type"}
    )
    with pytest.raises(ValueError, match="reserved"):
        monitor.event("invalid", actor_id="replacement")
    with pytest.raises(FileExistsError):
        ActorMonitor(
            diagnostics_root=tmp_path / "diagnostics",
            actor_kind="learner",
            actor_id="learner-a",
            attempt_id="attempt-b",
        )
    monitor.close()
    monitor.close()


def test_actor_serialization_failure_skips_one_row_but_io_failure_is_sticky(
    tmp_path: Path,
) -> None:
    """Pre-write failures remain recoverable while uncertain append failures disable output."""

    directory = tmp_path / "diagnostics/syncer"
    directory.mkdir(parents=True)
    monitor = ActorMonitor(
        diagnostics_root=tmp_path / "diagnostics",
        actor_kind="syncer",
        actor_id="syncer-a",
        attempt_id="attempt-a",
    )
    assert monitor.event("invalid", value=math.nan) is None
    assert monitor.event("healthy", value=1.0) is not None
    original = monitor._handle
    assert original is not None
    original.close()
    broken = BrokenWriter()
    monitor._handle = broken
    assert monitor.event("broken", value=2.0) is None
    assert monitor.event("not_retried", value=3.0) is None
    assert broken.calls == 1
    monitor.close()


def test_learner_cycle_is_single_flat_post_commit_row(tmp_path: Path) -> None:
    """Learner cycle timing ends before JSON serialization and has no nested event buffer."""

    runtime = _runtime(tmp_path, syncer_debug=False)
    wall = Clock(20.0)
    monotonic = Clock(5.0)
    monitor = LearnerMonitor(
        diagnostics_root=runtime.paths.diagnostics,
        learner_id="learner-a",
        attempt_id="attempt-a",
        device=torch.device("cpu"),
        wall_clock=wall,
        monotonic=monotonic,
    )
    monitor.base_adopted(base_global_version=4)
    monitor.state_changed("inner_training")
    monitor.state_changed("inner_training")
    monitor.record_snapshot_last_step_loss(torch.tensor(2.5))
    monotonic.value = 8.0
    original_serializer = monitor._serializer

    def serialize(row: object) -> bytes:
        """Advance time during serialization to prove it is outside elapsed duration."""

        monotonic.value = 100.0
        return original_serializer(row)

    monitor._serializer = serialize
    row = monitor.local_update_published(
        base_global_version=4,
        update_relative_path="updates/g4/learner-a--00000000-0000-4000-8000-000000000000.safetensors",
        steps_since_base_at_snapshot=3,
        tokens_since_base_at_snapshot=30,
        resume_cursor=7,
        completed_local_optimizer_steps=9,
    )
    assert row is not None
    assert row["learner/cycle_elapsed_seconds"] == 3.0
    assert row["train/snapshot_last_step_loss"] == 2.5
    assert "key_events" not in row
    rows = _read_rows(monitor.path)
    assert [item["event_type"] for item in rows].count("learner_cycle") == 1
    assert [item["event_type"] for item in rows].count("learner_state_changed") == 1
    monitor.close()


def test_syncer_cycle_aggregates_only_exact_frozen_learner_rows(tmp_path: Path) -> None:
    """A same-base row with a different update identity cannot satisfy the frozen candidate."""

    runtime = _runtime(tmp_path)
    learner = LearnerMonitor(
        diagnostics_root=runtime.paths.diagnostics,
        learner_id="learner-a",
        attempt_id="attempt-a",
        device=torch.device("cpu"),
    )
    learner.base_adopted(base_global_version=4)
    learner.record_snapshot_last_step_loss(torch.tensor(2.0))
    candidate = _candidate("learner-a")
    learner.local_update_published(
        base_global_version=4,
        update_relative_path=str(candidate.payload_relative_path),
        steps_since_base_at_snapshot=3,
        tokens_since_base_at_snapshot=30,
        resume_cursor=1,
        completed_local_optimizer_steps=3,
    )
    learner.close()
    syncer = SyncerMonitor(
        runtime_run=runtime,
        owner_id="syncer-a",
        attempt_id="syncer-a",
        device=torch.device("cpu"),
        learner_debug_enabled=True,
    )
    syncer.start_cycle()
    row = syncer.global_model_committed(
        global_model=GlobalModel(5, "globals/e2/syncer-a/g5/model.safetensors"),
        candidates=(candidate,),
        outer_relative_path="globals/e2/syncer-a/g5/model.safetensors.outer",
        merge_duration_seconds=1.0,
        validation_record=None,
    )
    assert row is not None
    assert row["learner_debug/status"] == "complete"
    assert row["train/mean_snapshot_last_step_loss"] == 2.0
    assert "normalized_weights" not in row
    assert not any(key.startswith("learning_rate/") for key in row)
    syncer.close()


def test_syncer_cycle_partial_and_disabled_aggregation_are_explicit(tmp_path: Path) -> None:
    """Missing active inputs average only valid loss, while disabled reads expose no counts."""

    runtime = _runtime(tmp_path)
    candidate_a = _candidate("learner-a")
    candidate_b = _candidate("learner-b")
    learner = LearnerMonitor(
        diagnostics_root=runtime.paths.diagnostics,
        learner_id="learner-a",
        attempt_id="attempt-a",
        device=torch.device("cpu"),
    )
    learner.base_adopted(base_global_version=4)
    learner.record_snapshot_last_step_loss(torch.tensor(4.0))
    learner.local_update_published(
        base_global_version=4,
        update_relative_path=str(candidate_a.payload_relative_path),
        steps_since_base_at_snapshot=3,
        tokens_since_base_at_snapshot=30,
        resume_cursor=1,
        completed_local_optimizer_steps=3,
    )
    learner.close()
    syncer = SyncerMonitor(
        runtime_run=runtime,
        owner_id="syncer-a",
        attempt_id="syncer-a",
        device=torch.device("cpu"),
        learner_debug_enabled=True,
    )
    syncer.start_cycle()
    partial = syncer.global_model_committed(
        global_model=GlobalModel(5, "globals/e2/syncer-a/g5/model.safetensors"),
        candidates=(candidate_a, candidate_b),
        outer_relative_path="globals/e2/syncer-a/g5/model.safetensors.outer",
        merge_duration_seconds=1.0,
        validation_record=None,
    )
    assert partial is not None
    assert partial["learner_debug/status"] == "partial"
    assert partial["learner_debug/source_ids"] == ["learner-a"]
    assert partial["learner_debug/missing_ids"] == ["learner-b"]
    assert partial["train/mean_snapshot_last_step_loss"] == 4.0
    syncer.close()

    disabled = SyncerMonitor(
        runtime_run=runtime,
        owner_id="syncer-b",
        attempt_id="syncer-b",
        device=torch.device("cpu"),
        learner_debug_enabled=False,
    )
    disabled.start_cycle()
    row = disabled.global_model_committed(
        global_model=GlobalModel(5, "globals/e3/syncer-b/g5/model.safetensors"),
        candidates=(candidate_b,),
        outer_relative_path="globals/e3/syncer-b/g5/model.safetensors.outer",
        merge_duration_seconds=1.0,
        validation_record=None,
    )
    assert row is not None
    assert {key for key in row if key.startswith("learner_debug/")} == {
        "learner_debug/status"
    }
    assert row["learner_debug/status"] == "disabled"
    disabled.close()


def test_syncer_finalized_copies_exact_target_subset_and_wandb_mapping(tmp_path: Path) -> None:
    """Terminal summary receives the exact successful local final row without recomputation."""

    runtime = _runtime(tmp_path, learner_debug=False, wandb=True)
    fake_run = FakeRun(tmp_path)
    logger = logging.Logger("test-wandb")
    reporter = WandbReporter.try_open(
        runtime_run=runtime,
        created_at=10.0,
        logger=logger,
        wandb_init=lambda **_kwargs: fake_run,
    )
    assert reporter is not None
    syncer = SyncerMonitor(
        runtime_run=runtime,
        owner_id="syncer-a",
        attempt_id="syncer-a",
        device=torch.device("cpu"),
        learner_debug_enabled=False,
        reporter=reporter,
        logger=logger,
    )
    weight = "globals/e2/syncer-a/g5/model.safetensors"
    syncer.start_cycle()
    cycle = syncer.global_model_committed(
        global_model=GlobalModel(5, weight),
        candidates=(_candidate("learner-a"),),
        outer_relative_path=f"{weight}.outer",
        merge_duration_seconds=1.0,
        validation_record=None,
    )
    final = syncer.finalized(_finalized_control(weight))
    assert cycle is not None and final is not None
    assert final["target_cycle_status"] == "complete"
    assert final["learner_debug/status"] == "disabled"
    assert "merge/duration_seconds" not in final
    assert fake_run.logs == [cycle]
    assert dict(fake_run.summary) == final
    reporter.close()
    reporter.close()
    assert fake_run.finish_calls == 1
    syncer.close()


@pytest.mark.parametrize("duplicate", [False, True])
def test_syncer_finalized_recovery_reports_missing_or_ambiguous(
    tmp_path: Path,
    duplicate: bool,
) -> None:
    """Recovery never fabricates target debug fields from zero or multiple complete cycles."""

    runtime = _runtime(tmp_path, learner_debug=False)
    weight = "globals/e2/syncer-a/g5/model.safetensors"
    if duplicate:
        for actor in ("prior-a", "prior-b"):
            monitor = SyncerMonitor(
                runtime_run=runtime,
                owner_id=actor,
                attempt_id=actor,
                device=torch.device("cpu"),
                learner_debug_enabled=False,
            )
            monitor.start_cycle()
            monitor.global_model_committed(
                global_model=GlobalModel(5, weight),
                candidates=(_candidate("learner-a"),),
                outer_relative_path=f"{weight}.outer",
                merge_duration_seconds=1.0,
                validation_record=None,
            )
            monitor.close()
    recovery = SyncerMonitor(
        runtime_run=runtime,
        owner_id="recovery",
        attempt_id="recovery",
        device=torch.device("cpu"),
        learner_debug_enabled=False,
    )
    final = recovery.finalized(_finalized_control(weight))
    assert final is not None
    assert final["target_cycle_status"] == ("ambiguous" if duplicate else "missing")
    assert "learner_debug/status" not in final
    recovery.close()


def test_validation_result_enforces_status_specific_schema() -> None:
    """Success and failure cannot carry each other's metric fields."""

    success = ValidationResult(
        "succeeded", 4, 4, 4, 2, 12, 1.0, loss=2.0, ppl=math.exp(2.0)
    )
    failure = ValidationResult("failed", 4, 4, 0, 0, 0, 1.0, error_category="OSError")
    assert success.loss == 2.0
    assert failure.loss is None
    with pytest.raises(ValueError, match="successful"):
        ValidationResult("succeeded", 4, 4, 4, 2, 12, 1.0, loss=2.0, ppl=1.0)
    with pytest.raises(ValueError, match="failed"):
        ValidationResult("failed", 4, 4, 0, 0, 0, 1.0, loss=1.0, error_category="X")


def test_validation_runner_is_independent_and_create_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Validation publishes its own target JSON even when both actor debug gates are off."""

    runtime = _runtime(
        tmp_path,
        learner_debug=False,
        syncer_debug=False,
        validation=True,
    )
    reader = Reader()
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    result = ValidationResult(
        "succeeded", 4, 4, 4, 2, 12, 1.0, loss=1.5, ppl=math.exp(1.5)
    )
    def publish_then_lose_response(path: Path, payload: bytes) -> None:
        """Publish durably once and simulate loss of the successful response."""

        publish_create_only_bytes(path, payload)
        raise OSError("publication response lost")

    runner = ValidationRunner(
        runtime_run=runtime,
        model=torch.nn.Linear(1, 1),
        param_index={"parameter": "layout"},
        device=torch.device("cuda"),
        reader_factory=lambda _config: reader,
        evaluator=lambda *_args, **_kwargs: result,
        parameter_loader=lambda *_args, **_kwargs: None,
        publisher=publish_then_lose_response,
        wall_clock=lambda: 20.0,
    )
    global_model = GlobalModel(5, "globals/e1/syncer/g5/model.safetensors")
    record = runner.run_and_publish(
        global_model=global_model,
        global_parameters=torch.tensor([1.0]),
        syncer_owner_id="syncer",
        leader_epoch=1,
    )
    assert record is not None
    path = tmp_path / "diagnostics/validation/g5.json"
    payload = orjson.loads(path.read_bytes())
    assert payload["status"] == "succeeded"
    assert payload["weight_relative_path"] == global_model.weight_relative_path
    assert not (tmp_path / "diagnostics/learner").exists()
    assert not (tmp_path / "diagnostics/syncer").exists()
    with pytest.raises(RuntimeError, match="already attempted"):
        runner.run_and_publish(
            global_model=global_model,
            global_parameters=torch.tensor([1.0]),
            syncer_owner_id="syncer",
            leader_epoch=1,
        )
    runner.close()
    runner.close()
    assert reader.closed


def test_validation_projection_preserves_success_fields(tmp_path: Path) -> None:
    """Syncer JSONL copies a validated result but not its config-only maximum or provenance."""

    runtime = _runtime(tmp_path, learner_debug=False, validation=True)
    result = ValidationResult(
        "succeeded", 4, 4, 4, 2, 12, 1.0, loss=1.5, ppl=math.exp(1.5)
    )
    record = ValidationRecord(
        5,
        "globals/e1/syncer/g5/model.safetensors",
        "diagnostics/validation/g5.json",
        "syncer",
        1,
        20.0,
        result,
    )
    monitor = SyncerMonitor(
        runtime_run=runtime,
        owner_id="syncer",
        attempt_id="syncer",
        device=torch.device("cpu"),
        learner_debug_enabled=False,
    )
    monitor.start_cycle()
    row = monitor.global_model_committed(
        global_model=GlobalModel(5, record.weight_relative_path),
        candidates=(_candidate("learner-a"),),
        outer_relative_path=f"{record.weight_relative_path}.outer",
        merge_duration_seconds=1.0,
        validation_record=record,
    )
    assert row is not None
    assert row["validation/loss"] == 1.5
    assert row["validation/result_relative_path"] == record.result_relative_path
    assert "validation/configured_max_examples" not in row
    assert "validation/syncer_owner_id" not in row
    monitor.close()


def test_wandb_gate_parameters_and_directory_escape_are_conservative(tmp_path: Path) -> None:
    """Reporter uses fixed identity/resume parameters and rejects SDK directory escape."""

    runtime = _runtime(tmp_path, learner_debug=False, wandb=True)
    captured: dict[str, object] = {}
    fake = FakeRun(tmp_path)

    def initialize(**kwargs: object) -> FakeRun:
        """Capture the complete init contract before returning a valid run."""

        captured.update(kwargs)
        return fake

    reporter = WandbReporter.try_open(
        runtime_run=runtime,
        created_at=10.0,
        logger=logging.Logger("wandb-valid"),
        wandb_init=initialize,
    )
    assert reporter is not None
    assert captured["resume"] == "allow"
    assert captured["id"] == "run-monitor"
    assert captured["mode"] == "offline"
    assert "config" in captured
    escaped = FakeRun(tmp_path)
    escaped.dir = str(tmp_path.parent / "escaped")
    assert (
        WandbReporter.try_open(
            runtime_run=runtime,
            created_at=10.0,
            logger=logging.Logger("wandb-escape"),
            wandb_init=lambda **_kwargs: escaped,
        )
        is None
    )
    assert escaped.finish_calls == 1
    reporter.close()


def test_wandb_identity_is_stable_and_slugged(tmp_path: Path) -> None:
    """Immutable model, dataset, optimizer, run, and UTC time determine W&B names."""

    runtime = _runtime(tmp_path)
    runtime.config.model.name_or_path = "Org/Model X"
    runtime.config.data.dataset_name = "Data Set"
    runtime.config.data.dataset_config_name = "Subset/A"
    project, name = wandb_identity(runtime.config, 0.0)
    assert project == "fsd-org-model-x-data-set-subset-a-197001"
    assert name == "full-protocol-adamw-run-monitor-7001010000"


def test_actor_monitor_module_has_no_runtime_tensor_or_wandb_import() -> None:
    """The shared control-path module must remain loadable without optional heavy SDKs."""

    source = Path(ActorMonitor.__module__.replace(".", "/") + ".py")
    repository_source = Path(__file__).resolve().parents[2] / source
    text = repository_source.read_text(encoding="utf-8")
    assert "import wandb" not in text
    tree = ast.parse(text)
    runtime_imports = [
        alias.name
        for node in tree.body
        if isinstance(node, ast.Import)
        for alias in node.names
    ]
    assert "torch" not in runtime_imports
