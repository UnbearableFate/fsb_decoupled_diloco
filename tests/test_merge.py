"""Verify current-base merge weights, reduction, and global publication."""

from __future__ import annotations

import math
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch

from fs_diloco.core.config import Config
from fs_diloco.protocol.merge import normalized_update_weights, weighted_average_tensors
from fs_diloco.runtime.services.merge import MergeService, NormalMergeError
from fs_diloco.runtime.services import merge as merge_module
from fs_diloco.storage.authority import (
    AuthorityFenceError,
    GlobalModel,
    LeaderFence,
    SyncerContribution,
)
from fs_diloco.storage.paths import RunPaths
from fs_diloco.storage.tensor_codec import publish_local_update


def _index() -> dict[str, object]:
    """Return one scalar parameter structure for deterministic merge tests."""

    return {
        "total_numel": 1,
        "params": [{"name": "parameter", "shape": [1], "numel": 1, "offset": 0}],
    }


def _candidate(
    root: Path,
    learner_id: str,
    value: float,
    *,
    steps: int,
    tokens: int,
) -> SyncerContribution:
    """Publish and describe one complete current-base Learner snapshot."""

    relative = f"updates/g0/{learner_id}/attempt.safetensors"
    publish_local_update(root / relative, torch.tensor([value]), _index())
    return SyncerContribution(0, learner_id, relative, steps, tokens)


class _Authority:
    """Provide safe control reads and assert file-before-SQL ordering."""

    def __init__(self, root: Path) -> None:
        """Bind the run root and initialize publication observations."""

        self.root = root  # Run root used to verify committed artifact paths.
        self.commit_calls: list[dict[str, object]] = []  # Captured normal CAS inputs.

    def observe_control(self):
        """Return one safe open leader observation for base zero."""

        return SimpleNamespace(
            global_model=GlobalModel(0, "globals/genesis/g0/origin.safetensors"),
            run_state=SimpleNamespace(
                phase="open",
                close_reason=None,
                leader_owner_id="owner",
                leader_epoch=1,
                leader_lease_expires_at=10_000.0,
            ),
        )

    def commit_normal_global(self, _fence: LeaderFence, **kwargs: object) -> GlobalModel:
        """Require both immutable files before returning the committed pointer."""

        relative = str(kwargs["weight_relative_path"])
        assert (self.root / relative).is_file()
        assert Path(f"{self.root / relative}.outer").is_file()
        self.commit_calls.append(kwargs)
        return GlobalModel(1, relative)


def _service(
    root: Path,
    authority: object,
    candidates: tuple[SyncerContribution, ...],
) -> MergeService:
    """Build one CPU merge service and retain its candidate fixture."""

    config = Config()
    config.sync.quorum_min = len(candidates)
    config.sync.quorum_max = len(candidates)
    config.syncer.device = "cpu"
    config.leader.max_clock_skew_seconds = 0.0
    runtime_run = SimpleNamespace(config=config, paths=RunPaths(root))
    service = MergeService(
        runtime_run=runtime_run,
        authority=authority,
        fence=LeaderFence("owner", 1),
        telemetry=SimpleNamespace(event=lambda *_args, **_kwargs: None),
        theta=torch.tensor([0.0]),
        outer_state={"step": torch.tensor(0), "momentum": torch.tensor([0.0])},
        param_index=_index(),
        device=torch.device("cpu"),
        wall_clock=lambda: 0.0,
    )
    return service


def test_weights_use_tokens_squared_over_steps_and_normalize_stably() -> None:
    """Unequal step counts must use exactly the current ``T_i^2/S_i`` rule."""

    weights = normalized_update_weights((("a", 2, 10), ("b", 3, 6)))

    assert weights["a"] == pytest.approx(50.0 / 62.0)
    assert weights["b"] == pytest.approx(12.0 / 62.0)
    assert math.fsum(weights.values()) == pytest.approx(1.0)


@pytest.mark.parametrize("steps,tokens", [(0, 1), (1, 0), (-1, 1), (1, -1), (True, 1)])
def test_weights_reject_invalid_snapshot_coordinates(steps: int, tokens: int) -> None:
    """Schema-invalid or untyped snapshot coordinates must never enter reduction."""

    with pytest.raises(ValueError, match="positive integers"):
        normalized_update_weights((("learner", steps, tokens),))


def test_weighted_reduction_is_one_pass_ordered_and_shape_checked() -> None:
    """The reduction must consume one ordered stream without retaining all payloads."""

    result = weighted_average_tensors(
        (value for value in (torch.tensor([1.0, 3.0]), torch.tensor([3.0, 5.0]))),
        (value for value in (0.25, 0.75)),
    )

    assert torch.equal(result, torch.tensor([2.5, 4.5]))
    with pytest.raises(ValueError, match="matching shapes"):
        weighted_average_tensors(
            (torch.zeros(1), torch.zeros(2)),
            (0.5, 0.5),
        )


def test_merge_publishes_both_files_before_one_global_cas(tmp_path: Path) -> None:
    """A successful merge commits G+1 only after both UUID artifacts exist."""

    candidates = (
        _candidate(tmp_path, "learner-b", 3.0, steps=1, tokens=1),
        _candidate(tmp_path, "learner-a", 1.0, steps=1, tokens=1),
    )
    authority = _Authority(tmp_path)
    service = _service(tmp_path, authority, candidates)

    result = service.merge_once(base_global_version=0, candidates=candidates)

    assert result.global_model.version == 1
    assert result.selected_learner_ids == ("learner-a", "learner-b")
    assert len(authority.commit_calls) == 1
    assert str(authority.commit_calls[0]["weight_relative_path"]).startswith("globals/e1/owner/g1/")


def test_invalid_referenced_payload_never_publishes_or_commits_global(tmp_path: Path) -> None:
    """A stable candidate structure failure must stop the whole frozen merge."""

    missing = SyncerContribution(
        0,
        "learner-a",
        "updates/g0/learner-a/missing.safetensors",
        1,
        1,
    )
    authority = _Authority(tmp_path)
    service = _service(tmp_path, authority, (missing,))
    service.runtime_run.config.leader.learner_recovery_wait_seconds = 0.0

    with pytest.raises(NormalMergeError):
        service.merge_once(base_global_version=0, candidates=(missing,))

    assert authority.commit_calls == []
    assert list((tmp_path / "globals").rglob("*.safetensors")) == []


def test_leader_change_after_file_publication_leaves_only_orphans(tmp_path: Path) -> None:
    """A post-publication lease race must not let the stale epoch commit SQL."""

    candidate = _candidate(tmp_path, "learner-a", 1.0, steps=1, tokens=1)

    class RacingAuthority(_Authority):
        """Lose the leader owner on the second fresh control check."""

        def __init__(self, root: Path) -> None:
            """Initialize the observation counter used by the race."""

            super().__init__(root)
            self.observations = 0  # First check is safe; second is stale.

        def observe_control(self):
            """Return a new owner after both files have been published."""

            self.observations += 1
            observation = super().observe_control()
            if self.observations == 2:
                observation.run_state.leader_owner_id = "successor"
            return observation

    authority = RacingAuthority(tmp_path)
    service = _service(tmp_path, authority, (candidate,))

    with pytest.raises(AuthorityFenceError):
        service.merge_once(base_global_version=0, candidates=(candidate,))

    assert authority.commit_calls == []
    attempts = list((tmp_path / "globals/e1/owner/g1").glob("*"))
    assert len(attempts) == 2


def test_uuid_collision_retries_with_a_fresh_global_attempt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A create-no-replace collision must select a new UUID without trusting the old object."""

    candidate = _candidate(tmp_path, "learner-a", 1.0, steps=1, tokens=1)
    first_uuid = uuid.UUID(int=1)
    second_uuid = uuid.UUID(int=2)
    collision = RunPaths(tmp_path).global_path(1, "owner", 1, str(first_uuid))
    collision.parent.mkdir(parents=True)
    collision.write_bytes(b"untrusted")
    collision.chmod(0o444)
    identities = iter((first_uuid, second_uuid))
    monkeypatch.setattr(merge_module.uuid, "uuid4", lambda: next(identities))
    authority = _Authority(tmp_path)

    result = _service(tmp_path, authority, (candidate,)).merge_once(
        base_global_version=0,
        candidates=(candidate,),
    )

    assert str(second_uuid) in result.global_model.weight_relative_path
    assert collision.read_bytes() == b"untrusted"
