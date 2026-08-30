"""Verify normal publication crash prefixes and stale-leader SQL fencing."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch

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
            SyncerContribution(0, "learner", "updates/g0/learner/bad", 1, 1),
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
    transitions: list[str] = []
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
        transition_to_error=lambda _fence, **kwargs: transitions.append(str(kwargs["reason"])),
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

    assert transitions == ["authority global version exceeds configured horizon"]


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
