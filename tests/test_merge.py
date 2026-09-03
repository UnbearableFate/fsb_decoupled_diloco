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
from fs_diloco.runtime.services.merge import (
    MergeService,
    NormalMergeError,
    RetryableMergeError,
)
from fs_diloco.runtime.services import merge as merge_module
from fs_diloco.runtime.syncer import merge_frozen_with_recovery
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
    base_version: int = 0,
    steps: int,
    tokens: int,
) -> SyncerContribution:
    """Publish and describe one complete current-base Learner snapshot."""

    attempt = str(uuid.uuid5(uuid.NAMESPACE_DNS, learner_id)).replace("-5", "-4", 1)
    path = RunPaths(root).update_path(base_version, learner_id, attempt)
    path.parent.mkdir(parents=True, exist_ok=True)
    relative = RunPaths(root).relative(path)
    publish_local_update(path, torch.tensor([value]), _index())
    return SyncerContribution(base_version, learner_id, relative, steps, tokens)


class _Authority:
    """Provide safe control reads and assert file-before-SQL ordering."""

    def __init__(self, root: Path, *, current_version: int = 0) -> None:
        """Bind the run root and initialize publication observations."""

        self.root = root  # Run root used to verify committed artifact paths.
        self.current_version = current_version  # Global version exposed by control reads.
        self.commit_calls: list[dict[str, object]] = []  # Captured normal CAS inputs.

    def observe_control(self):
        """Return one safe open leader observation for base zero."""

        return SimpleNamespace(
            global_model=GlobalModel(
                self.current_version,
                "globals/genesis/g0/origin.safetensors",
            ),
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
        target_version = int(kwargs["base_global_version"]) + 1
        if target_version < 25:
            assert RunPaths(self.root).update_directory(target_version).is_dir()
        self.commit_calls.append(kwargs)
        return GlobalModel(target_version, relative)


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
    paths = RunPaths(root)
    if paths.updates.is_dir():
        for version in range(min(10, config.sync.stop_after_outer_steps)):
            paths.update_directory(version).mkdir(exist_ok=True)
    runtime_run = SimpleNamespace(config=config, paths=paths)
    base_version = candidates[0].base_global_version if candidates else 0
    service = MergeService(
        runtime_run=runtime_run,
        authority=authority,
        fence=LeaderFence("owner", 1),
        monitor=SimpleNamespace(event=lambda *_args, **_kwargs: None),
        theta=torch.tensor([0.0]),
        outer_state={
            "step": torch.tensor(base_version),
            "momentum": torch.tensor([0.0]),
        },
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


def test_merge_publishes_both_files_before_one_global_cas(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A successful merge commits G+1 only after both UUID artifacts exist."""

    candidates = (
        _candidate(tmp_path, "learner-b", 3.0, steps=1, tokens=1),
        _candidate(tmp_path, "learner-a", 1.0, steps=1, tokens=1),
    )
    authority = _Authority(tmp_path)
    service = _service(tmp_path, authority, candidates)
    cleanup_calls: list[tuple[int, int]] = []

    def cleanup_after_commit(
        _paths: RunPaths,
        current: GlobalModel,
        _monitor: object,
        *,
        keep_versions: int,
    ) -> tuple[str, ...]:
        """Require retention to run only after the global CAS returns."""

        assert len(authority.commit_calls) == 1
        cleanup_calls.append((current.version, keep_versions))
        return ()

    monkeypatch.setattr(merge_module, "cleanup_global_versions", cleanup_after_commit)

    result = service.merge_once(base_global_version=0, candidates=candidates)

    assert result.global_model.version == 1
    assert result.selected_learner_ids == ("learner-a", "learner-b")
    assert len(authority.commit_calls) == 1
    assert cleanup_calls == [(1, 2)]
    assert str(authority.commit_calls[0]["weight_relative_path"]).startswith("globals/e1/owner/g1/")


def test_merge_prepares_a_new_update_batch_before_committing_its_boundary_global(
    tmp_path: Path,
) -> None:
    """Publishing G10 must durably create g10 through g19 before its SQL pointer."""

    candidate = _candidate(
        tmp_path,
        "learner-a",
        1.0,
        base_version=9,
        steps=1,
        tokens=1,
    )
    authority = _Authority(tmp_path, current_version=9)

    result = _service(tmp_path, authority, (candidate,)).merge_once(
        base_global_version=9,
        candidates=(candidate,),
    )

    assert result.global_model.version == 10
    assert {entry.name for entry in RunPaths(tmp_path).updates.iterdir()} == {
        f"g{version}" for version in range(20)
    }


def test_update_batch_failure_prevents_global_files_and_sql_commit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed namespace barrier must stop before global artifact or authority visibility."""

    candidate = _candidate(
        tmp_path,
        "learner-a",
        1.0,
        base_version=9,
        steps=1,
        tokens=1,
    )
    authority = _Authority(tmp_path, current_version=9)

    def fail_batch(*_args: object, **_kwargs: object) -> None:
        """Inject a storage failure at the namespace publication barrier."""

        raise OSError("injected update namespace failure")

    monkeypatch.setattr(merge_module, "ensure_update_namespace_batch", fail_batch)

    with pytest.raises(RetryableMergeError, match="update_namespace"):
        _service(tmp_path, authority, (candidate,)).merge_once(
            base_global_version=9,
            candidates=(candidate,),
        )

    assert authority.commit_calls == []
    assert not RunPaths(tmp_path).globals.exists()


def test_invalid_referenced_payload_never_publishes_or_commits_global(tmp_path: Path) -> None:
    """A stable candidate structure failure must stop the whole frozen merge."""

    missing = SyncerContribution(
        0,
        "learner-a",
        "updates/g0/learner-a--550e8400-e29b-41d4-a716-446655440000.safetensors",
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


@pytest.mark.parametrize("invalid_output", ["weights", "outer"])
def test_invalid_merge_output_is_rejected_before_any_global_attempt(
    invalid_output: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Non-finite weights or malformed outer state must precede file creation and CAS."""

    candidate = _candidate(tmp_path, "learner-a", 1.0, steps=1, tokens=1)
    authority = _Authority(tmp_path)

    def invalid_step(*_args: object) -> tuple[torch.Tensor, dict[str, torch.Tensor]]:
        """Return one deliberately invalid post-merge checkpoint pair."""

        if invalid_output == "weights":
            return torch.tensor([float("nan")]), {
                "step": torch.tensor(1),
                "momentum": torch.zeros(1),
            }
        return torch.zeros(1), {"step": torch.tensor(1)}

    monkeypatch.setattr(merge_module, "outer_optimizer_step", invalid_step)

    with pytest.raises(NormalMergeError):
        _service(tmp_path, authority, (candidate,)).merge_once(
            base_global_version=0,
            candidates=(candidate,),
        )

    assert authority.commit_calls == []
    assert not (tmp_path / "globals").exists()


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
    service = _service(tmp_path, authority, (candidate,))
    service.runtime_run.config.leader.learner_recovery_wait_seconds = 1.0
    service.monotonic = lambda: 0.0

    result = merge_frozen_with_recovery(
        service.runtime_run,
        authority,
        service.fence,
        SimpleNamespace(
            raise_if_failed=lambda: None,
            wait=lambda _seconds: False,
        ),
        service.monitor,
        service,
        base_global_version=0,
        candidates=(candidate,),
    )

    assert str(second_uuid) in result.global_model.weight_relative_path
    assert collision.read_bytes() == b"untrusted"


def test_publication_os_error_retries_same_freeze_with_a_fresh_attempt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unreferenced output failure may retry one freeze with a new UUID."""

    candidate = _candidate(tmp_path, "learner-a", 1.0, steps=1, tokens=1)
    authority = _Authority(tmp_path)
    service = _service(tmp_path, authority, (candidate,))
    service.runtime_run.config.leader.learner_recovery_wait_seconds = 1.0
    service.runtime_run.config.sync.scan_interval_seconds = 0.1
    service.monotonic = lambda: 0.0
    first_uuid = uuid.UUID(int=1)
    second_uuid = uuid.UUID(int=2)
    identities = iter((first_uuid, second_uuid))
    monkeypatch.setattr(merge_module.uuid, "uuid4", lambda: next(identities))
    publish = merge_module.publish_create_only_bytes
    failures = 0

    def fail_once(path: Path, payload: bytes) -> None:
        """Fail the first weight publication before delegating all later writes."""

        nonlocal failures
        if failures == 0:
            failures += 1
            raise OSError("transient publication failure")
        publish(path, payload)

    monkeypatch.setattr(merge_module, "publish_create_only_bytes", fail_once)
    renewer = SimpleNamespace(
        raise_if_failed=lambda: None,
        wait=lambda _seconds: False,
    )

    result = merge_frozen_with_recovery(
        service.runtime_run,
        authority,
        service.fence,
        renewer,
        service.monitor,
        service,
        base_global_version=0,
        candidates=(candidate,),
    )

    assert failures == 1
    assert str(second_uuid) in result.global_model.weight_relative_path
    assert str(first_uuid) not in result.global_model.weight_relative_path
    assert len(authority.commit_calls) == 1


def test_torch_oom_retries_the_same_frozen_candidate_set(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pre-CAS Torch OOM may recompute only the already frozen candidates."""

    candidate = _candidate(tmp_path, "learner-a", 1.0, steps=1, tokens=1)
    authority = _Authority(tmp_path)
    service = _service(tmp_path, authority, (candidate,))
    service.runtime_run.config.leader.learner_recovery_wait_seconds = 1.0
    service.monotonic = lambda: 0.0
    step = merge_module.outer_optimizer_step
    calls = 0

    def oom_once(
        *args: object,
        **kwargs: object,
    ) -> tuple[torch.Tensor, dict[str, torch.Tensor]]:
        """Raise one resource OOM, then execute the unchanged optimizer step."""

        nonlocal calls
        calls += 1
        if calls == 1:
            raise torch.OutOfMemoryError("transient oom")
        return step(*args, **kwargs)

    monkeypatch.setattr(merge_module, "outer_optimizer_step", oom_once)
    renewer = SimpleNamespace(
        raise_if_failed=lambda: None,
        wait=lambda _seconds: False,
    )

    result = merge_frozen_with_recovery(
        service.runtime_run,
        authority,
        service.fence,
        renewer,
        service.monitor,
        service,
        base_global_version=0,
        candidates=(candidate,),
    )

    assert calls == 2
    assert result.selected_learner_ids == ("learner-a",)


def test_stable_payload_error_is_not_classified_as_resource_retry(tmp_path: Path) -> None:
    """Referenced payload exhaustion must remain a stable frozen-input failure."""

    missing = SyncerContribution(
        0,
        "learner-a",
        "updates/g0/learner-a--550e8400-e29b-41d4-a716-446655440000.safetensors",
        1,
        1,
    )
    authority = _Authority(tmp_path)
    service = _service(tmp_path, authority, (missing,))
    service.runtime_run.config.leader.learner_recovery_wait_seconds = 0.0

    with pytest.raises(NormalMergeError) as caught:
        service.merge_once(base_global_version=0, candidates=(missing,))

    assert not isinstance(caught.value, RetryableMergeError)


def test_resource_retry_deadline_preserves_original_category_and_stage(tmp_path: Path) -> None:
    """Recovery exhaustion must become one stable reason with its original classification."""

    candidate = _candidate(tmp_path, "learner-a", 1.0, steps=1, tokens=1)
    authority = _Authority(tmp_path)
    service = _service(tmp_path, authority, (candidate,))
    service.runtime_run.config.leader.learner_recovery_wait_seconds = 0.0
    service.monotonic = lambda: 5.0

    def fail_resource(**_kwargs: object):
        """Represent one publication failure that persists through the zero window."""

        raise RetryableMergeError(
            category="publication_os_error",
            stage="outer_publication",
            cause=OSError("disk unavailable"),
        )

    service.merge_once = fail_resource  # type: ignore[method-assign]

    with pytest.raises(
        NormalMergeError,
        match="category=publication_os_error, stage=outer_publication",
    ):
        merge_frozen_with_recovery(
            service.runtime_run,
            authority,
            service.fence,
            SimpleNamespace(raise_if_failed=lambda: None),
            service.monitor,
            service,
            base_global_version=0,
            candidates=(candidate,),
        )


def test_fence_loss_stops_resource_retry_before_a_second_merge(tmp_path: Path) -> None:
    """Every resource retry must revalidate control before recomputing the freeze."""

    candidate = _candidate(tmp_path, "learner-a", 1.0, steps=1, tokens=1)

    class LosingAuthority(_Authority):
        """Lose the leader fence on the second recovery control observation."""

        def __init__(self, root: Path) -> None:
            """Start before the initial safe observation."""

            super().__init__(root)
            self.observations = 0  # Number of recovery control reads.

        def observe_control(self):
            """Return a successor owner beginning with the second observation."""

            self.observations += 1
            observation = super().observe_control()
            if self.observations > 1:
                observation.run_state.leader_owner_id = "successor"
            return observation

    authority = LosingAuthority(tmp_path)
    service = _service(tmp_path, authority, (candidate,))
    service.runtime_run.config.leader.learner_recovery_wait_seconds = 1.0
    service.monotonic = lambda: 0.0
    calls = 0

    def fail_resource(**_kwargs: object):
        """Raise one retryable failure while retaining the merge call count."""

        nonlocal calls
        calls += 1
        raise RetryableMergeError(
            category="publication_os_error",
            stage="weight_publication",
            cause=OSError("transient"),
        )

    service.merge_once = fail_resource  # type: ignore[method-assign]

    with pytest.raises(AuthorityFenceError):
        merge_frozen_with_recovery(
            service.runtime_run,
            authority,
            service.fence,
            SimpleNamespace(
                raise_if_failed=lambda: None,
                wait=lambda _seconds: False,
            ),
            service.monitor,
            service,
            base_global_version=0,
            candidates=(candidate,),
        )

    assert calls == 1
