"""Verify normal publication crash prefixes and stale-leader SQL fencing."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch
from safetensors.torch import save

from fs_diloco.core.config import Config
from fs_diloco.runtime.services.merge import NormalMergeError
from fs_diloco.runtime.syncer import run_normal_syncer
from fs_diloco.storage.atomic_io import publish_create_only_bytes
from fs_diloco.storage.authority import (
    AuthorityFenceError,
    GlobalModel,
    LeaderFence,
    SyncerAuthority,
    SyncerContribution,
)
from fs_diloco.storage.paths import RunPaths


ROOT = Path(__file__).resolve().parents[2]


def _database(tmp_path: Path) -> Path:
    """Create the exact four-table authority with one genesis pointer."""

    database = tmp_path / "control/authority.sqlite3"
    database.parent.mkdir(parents=True)
    connection = sqlite3.connect(database)
    try:
        connection.executescript(
            (ROOT / "fs_diloco/storage/schema.sql").read_text(encoding="utf-8")
        )
        connection.execute(
            "INSERT INTO global_model VALUES (1, 0, 'globals/genesis/g0/origin.safetensors')"
        )
        connection.execute(
            "INSERT INTO run_state(singleton, run_id, phase, created_at) "
            "VALUES (1, 'run', 'open', 1.0)"
        )
        connection.commit()
    finally:
        connection.close()
    return database


def test_old_epoch_files_cannot_commit_after_safe_leader_takeover(tmp_path: Path) -> None:
    """A stale writer may leave files but cannot change the current global pointer."""

    database = _database(tmp_path)
    stale_file = tmp_path / "globals/e1/old/g1/attempt.safetensors"
    publish_create_only_bytes(stale_file, b"orphan")
    old = SyncerAuthority(database)
    successor = SyncerAuthority(database)
    try:
        old_lease = old.acquire_leadership(
            owner_id="old",
            lease_duration_seconds=5.0,
            max_clock_skew_seconds=1.0,
            observed_at=10.0,
        )
        successor.acquire_leadership(
            owner_id="new",
            lease_duration_seconds=20.0,
            max_clock_skew_seconds=1.0,
            observed_at=20.0,
        )

        with pytest.raises(AuthorityFenceError):
            old.commit_normal_global(
                old_lease.fence,
                base_global_version=0,
                weight_relative_path="globals/e1/old/g1/attempt.safetensors",
                max_clock_skew_seconds=1.0,
                observed_at=21.0,
            )

        assert old.read_global_model().version == 0
        assert stale_file.read_bytes() == b"orphan"
    finally:
        old.close()
        successor.close()


def test_global_commit_requires_exact_base_even_with_current_leader(tmp_path: Path) -> None:
    """The one conditional statement must reject a non-current merge base."""

    database = _database(tmp_path)
    with SyncerAuthority(database) as authority:
        lease = authority.acquire_leadership(
            owner_id="owner",
            lease_duration_seconds=100.0,
            max_clock_skew_seconds=1.0,
            observed_at=10.0,
        )

        with pytest.raises(AuthorityFenceError):
            authority.commit_normal_global(
                lease.fence,
                base_global_version=1,
                weight_relative_path="globals/e1/owner/g2/attempt.safetensors",
                max_clock_skew_seconds=1.0,
                observed_at=11.0,
            )

        assert authority.read_global_model().version == 0


def test_stable_referenced_payload_failure_moves_run_to_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Normal Syncer must not skip a bad frozen candidate and select another set."""

    config = Config()
    config.sync.quorum_min = 1
    config.sync.quorum_max = 1
    config.sync.stop_after_outer_steps = 1
    config.syncer.device = "cpu"
    config.leader.max_clock_skew_seconds = 0.0
    runtime_run = SimpleNamespace(config=config, paths=RunPaths(tmp_path))
    control = SimpleNamespace(
        global_model=GlobalModel(0, "globals/genesis/g0/origin.safetensors"),
        run_state=SimpleNamespace(
            phase="open",
            close_reason=None,
            leader_owner_id="owner",
            leader_epoch=1,
            leader_lease_expires_at=10_000_000_000.0,
        ),
    )
    transitions: list[str] = []
    authority = SimpleNamespace(
        observe_control=lambda: control,
        list_base_contributions=lambda _base: (
            SyncerContribution(0, "learner", "updates/g0/learner/bad", 1, 1, 1.0),
        ),
        transition_to_error=lambda _fence, **kwargs: transitions.append(str(kwargs["reason"])),
    )

    class FakeModel:
        """Provide the minimal model surface before the injected merge failure."""

        def to(self, _device: torch.device) -> None:
            """Accept deterministic CPU placement."""

    class FailingMerge:
        """Raise the stable referenced-artifact classification at freeze."""

        def __init__(self, **_kwargs: object) -> None:
            """Accept the normal service composition inputs."""

            self.wall_clock = lambda: 0.0  # Safe deterministic lease observation.
            self.monotonic = lambda: 0.0  # Unused stable-failure recovery clock.
            self.sleep = lambda _seconds: None  # Unused stable-failure wait.

        def merge_once(self, **_kwargs: object) -> None:
            """Represent a payload that remains invalid after bounded reread."""

            raise NormalMergeError("stable invalid payload")

    monkeypatch.setattr("fs_diloco.runtime.syncer.load_causal_lm", lambda _config: FakeModel())
    monkeypatch.setattr("fs_diloco.runtime.syncer.build_param_index", lambda *_a, **_k: {})
    monkeypatch.setattr(
        "fs_diloco.runtime.syncer._load_committed_state",
        lambda *_a, **_k: (torch.zeros(1), {"step": torch.tensor(0)}),
    )
    monkeypatch.setattr("fs_diloco.runtime.syncer.MergeService", FailingMerge)

    with pytest.raises(NormalMergeError, match="stable invalid payload"):
        run_normal_syncer(
            runtime_run,
            authority,
            LeaderFence("owner", 1),
            SimpleNamespace(raise_if_failed=lambda: None),
            SimpleNamespace(event=lambda *_a, **_k: None),
        )

    assert transitions == ["normal merge failed: stable invalid payload"]


def test_global_beyond_horizon_moves_run_to_error_before_tensor_setup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An impossible current version must become a controlled authority error."""

    config = Config()
    config.sync.stop_after_outer_steps = 1
    config.leader.max_clock_skew_seconds = 0.0
    runtime_run = SimpleNamespace(config=config, paths=RunPaths(tmp_path))
    events: list[str] = []
    authority = SimpleNamespace(
        observe_control=lambda: SimpleNamespace(
            global_model=GlobalModel(2, "globals/e1/owner/g2/attempt.safetensors"),
            run_state=SimpleNamespace(
                phase="open",
                close_reason=None,
                leader_owner_id="owner",
                leader_epoch=1,
                leader_lease_expires_at=10_000_000_000.0,
            ),
        ),
        transition_to_error=lambda _fence, **kwargs: events.append(f"error:{kwargs['reason']}"),
    )
    monkeypatch.setattr(
        "fs_diloco.runtime.syncer.cleanup_stale_global_epochs",
        lambda *_args, **_kwargs: events.append("cleanup") or (),
    )
    monkeypatch.setattr(
        "fs_diloco.runtime.syncer.load_causal_lm",
        lambda _config: pytest.fail("model loaded beyond the horizon"),
    )

    with pytest.raises(RuntimeError, match="exceeds configured horizon"):
        run_normal_syncer(
            runtime_run,
            authority,
            LeaderFence("owner", 1),
            SimpleNamespace(raise_if_failed=lambda: None),
            SimpleNamespace(event=lambda *_a, **_k: None),
        )

    assert events == ["cleanup", "error:authority global version exceeds configured horizon"]


def test_stable_current_sidecar_failure_moves_run_to_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A committed checkpoint pair must fail closed instead of loading an older global."""

    config = Config()
    config.sync.stop_after_outer_steps = 1
    config.syncer.device = "cpu"
    config.leader.max_clock_skew_seconds = 0.0
    runtime_run = SimpleNamespace(config=config, paths=RunPaths(tmp_path))
    control = SimpleNamespace(
        global_model=GlobalModel(0, "globals/genesis/g0/origin.safetensors"),
        run_state=SimpleNamespace(
            phase="open",
            close_reason=None,
            leader_owner_id="owner",
            leader_epoch=1,
            leader_lease_expires_at=10_000_000_000.0,
        ),
    )
    transitions: list[str] = []
    authority = SimpleNamespace(
        observe_control=lambda: control,
        transition_to_error=lambda _fence, **kwargs: transitions.append(str(kwargs["reason"])),
    )

    class FakeModel:
        """Provide the minimum parameter-index setup surface."""

        def to(self, _device: torch.device) -> None:
            """Accept deterministic CPU placement."""

    monkeypatch.setattr("fs_diloco.runtime.syncer.load_causal_lm", lambda _config: FakeModel())
    monkeypatch.setattr("fs_diloco.runtime.syncer.build_param_index", lambda *_a, **_k: {})
    monkeypatch.setattr(
        "fs_diloco.runtime.syncer._load_committed_state",
        lambda *_a, **_k: (_ for _ in ()).throw(FileNotFoundError("missing outer sidecar")),
    )

    with pytest.raises(FileNotFoundError, match="missing outer sidecar"):
        run_normal_syncer(
            runtime_run,
            authority,
            LeaderFence("owner", 1),
            SimpleNamespace(raise_if_failed=lambda: None),
            SimpleNamespace(event=lambda *_a, **_k: None),
        )

    assert transitions == ["committed global load failed: missing outer sidecar"]


def test_preclosing_horizon_takeover_cleans_and_loads_before_terminal_handoff(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A fresh G==K leader must prepare the checkpoint before any terminal mutation."""

    config = Config()
    config.sync.stop_after_outer_steps = 1
    config.syncer.device = "cpu"
    config.leader.max_clock_skew_seconds = 0.0
    runtime_run = SimpleNamespace(config=config, paths=RunPaths(tmp_path))
    control = SimpleNamespace(
        global_model=GlobalModel(1, "globals/e1/old/g1/current.safetensors"),
        run_state=SimpleNamespace(
            phase="preclosing",
            close_reason="target reached",
            leader_owner_id="owner",
            leader_epoch=2,
            leader_lease_expires_at=10_000_000_000.0,
        ),
    )
    events: list[str] = []
    authority = SimpleNamespace(observe_control=lambda: control)

    class FakeModel:
        """Provide the parameter-index setup boundary without loading a real model."""

        def to(self, _device: torch.device) -> None:
            """Accept deterministic CPU placement."""

    monkeypatch.setattr("fs_diloco.runtime.syncer.load_causal_lm", lambda _config: FakeModel())
    monkeypatch.setattr("fs_diloco.runtime.syncer.build_param_index", lambda *_a, **_k: {})
    monkeypatch.setattr(
        "fs_diloco.runtime.syncer.cleanup_stale_global_epochs",
        lambda *_args, **_kwargs: events.append("cleanup") or (),
    )
    monkeypatch.setattr(
        "fs_diloco.runtime.syncer._load_committed_state",
        lambda *_args, **_kwargs: (
            events.append("load") or (torch.zeros(1), {"step": torch.tensor(1)})
        ),
    )

    reached = run_normal_syncer(
        runtime_run,
        authority,
        LeaderFence("owner", 2),
        SimpleNamespace(raise_if_failed=lambda: None),
        SimpleNamespace(event=lambda *_a, **_k: None),
    )

    assert reached is True
    assert events == ["cleanup", "load"]


@pytest.mark.parametrize(
    "corruption",
    [
        "missing_weights",
        "missing_outer",
        "outer_keys",
        "outer_shape",
        "outer_step",
        "outer_nan",
        "outer_positive_inf",
        "outer_negative_inf",
        "weights_nan",
        "weights_positive_inf",
        "weights_negative_inf",
    ],
)
def test_corrupt_horizon_checkpoint_enters_error_before_terminal_mutation(
    corruption: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every stable current-pair corruption must fail closed at fresh-epoch preparation."""

    config = Config()
    config.sync.stop_after_outer_steps = 1
    config.syncer.device = "cpu"
    config.leader.max_clock_skew_seconds = 0.0
    config.leader.learner_recovery_wait_seconds = 0.0
    paths = RunPaths(tmp_path)
    weight_path = paths.global_path(1, "old", 1, "current")
    index = {
        "total_numel": 1,
        "params": [{"name": "parameter", "shape": [1], "numel": 1, "offset": 0}],
    }
    if corruption != "missing_weights":
        value = {
            "weights_nan": float("nan"),
            "weights_positive_inf": float("inf"),
            "weights_negative_inf": float("-inf"),
        }.get(corruption, 0.0)
        publish_create_only_bytes(weight_path, save({"parameter": torch.tensor([value])}))
    outer_state = {
        "step": torch.tensor(1, dtype=torch.int64),
        "momentum": torch.zeros(1),
    }
    if corruption == "outer_keys":
        outer_state["obsolete"] = torch.zeros(1)
    elif corruption == "outer_shape":
        outer_state["momentum"] = torch.zeros(2)
    elif corruption == "outer_step":
        outer_state["step"] = torch.tensor(0, dtype=torch.int64)
    elif corruption.startswith("outer_") and corruption != "missing_outer":
        outer_state["momentum"][0] = {
            "outer_nan": float("nan"),
            "outer_positive_inf": float("inf"),
            "outer_negative_inf": float("-inf"),
        }[corruption]
    if corruption not in {"missing_weights", "missing_outer"}:
        publish_create_only_bytes(paths.outer_path(weight_path), save(outer_state))
    elif corruption == "missing_weights":
        publish_create_only_bytes(paths.outer_path(weight_path), save(outer_state))

    runtime_run = SimpleNamespace(config=config, paths=paths)
    control = SimpleNamespace(
        global_model=GlobalModel(1, paths.relative(weight_path)),
        run_state=SimpleNamespace(
            phase="preclosing",
            close_reason="target reached",
            leader_owner_id="owner",
            leader_epoch=2,
            leader_lease_expires_at=10_000_000_000.0,
        ),
    )
    transitions: list[str] = []
    authority = SimpleNamespace(
        observe_control=lambda: control,
        transition_to_error=lambda _fence, **kwargs: transitions.append(str(kwargs["reason"])),
    )

    class FakeModel:
        """Provide the exact one-vector parameter index used by the malformed fixtures."""

        def to(self, _device: torch.device) -> None:
            """Accept deterministic CPU placement."""

    monkeypatch.setattr("fs_diloco.runtime.syncer.load_causal_lm", lambda _config: FakeModel())
    monkeypatch.setattr("fs_diloco.runtime.syncer.build_param_index", lambda *_a, **_k: index)

    with pytest.raises((FileNotFoundError, ValueError)):
        run_normal_syncer(
            runtime_run,
            authority,
            LeaderFence("owner", 2),
            SimpleNamespace(raise_if_failed=lambda: None),
            SimpleNamespace(event=lambda *_a, **_k: None),
        )

    assert len(transitions) == 1
    assert transitions[0].startswith("committed global load failed:")
