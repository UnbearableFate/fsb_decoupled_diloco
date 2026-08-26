"""Verify merge math and recoverable selected-to-prepared composition."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
import torch

from fs_diloco.core.config import Config
from fs_diloco.protocol.authority import SelectionAttempt, SelectionBatch, SelectionCandidate
from fs_diloco.protocol.cycle_receipt import CycleReceipt
from fs_diloco.protocol.merge import normalized_update_weights, weighted_average_tensors
from fs_diloco.protocol.proposal import AcceptedUpdate, FullUpdateProposal
from fs_diloco.runtime.services import merge as merge_module
from fs_diloco.runtime.services.merge import MergeService
from fs_diloco.storage.object_store import ArtifactIdentityError, tensor_schema_sha256
from fs_diloco.storage.paths import RunPaths
from fs_diloco.storage.tensor_codec import publish_safetensors_immutable
from tests.support.protocol import proposal_payload, receipt_payload


def test_token_staleness_weighting_and_average() -> None:
    """Token weighting must prefer fresh work and accept one-pass tensor streams."""

    updates = [
        {"update_id": "a", "base_global_version": 4, "tokens_this_update": 100},
        {"update_id": "b", "base_global_version": 2, "tokens_this_update": 100},
    ]
    weights = normalized_update_weights(updates, current_version=4, staleness_lambda=0.5)
    assert weights["a"] > weights["b"]
    result = weighted_average_tensors(
        (tensor for tensor in (torch.tensor([1.0, 3.0]), torch.tensor([3.0, 5.0]))),
        (weight for weight in (weights["a"], weights["b"])),
    )
    assert result.shape == (2,)
    assert torch.all(result > torch.tensor([1.0, 3.0]))


def _published_proposal(run_root: Path) -> AcceptedUpdate:
    """Publish one exact update used by pre-publication failure tests."""

    payload = proposal_payload()
    publication = publish_safetensors_immutable(
        run_root / str(payload["payload_relative_path"]),
        {"local_params": torch.tensor([1.0], dtype=torch.float32)},
    )
    payload.update(
        {
            "payload_size": publication.size_bytes,
            "payload_sha256": publication.sha256,
            "tensor_schema_sha256": tensor_schema_sha256(
                [{"key": "local_params", "dtype": "float32", "shape": [1]}]
            ),
        }
    )
    proposal = FullUpdateProposal.from_dict(payload)
    receipt_data = receipt_payload()
    receipt_data["planned_payload_sha256"] = proposal.payload_sha256
    return AcceptedUpdate(
        proposal=proposal,
        receipt=CycleReceipt.from_dict(receipt_data),
    )


class _Leader:
    """Record selected-batch cleanup while injecting prepare failures."""

    def __init__(self, batch: SelectionBatch, *, fail_prepare: bool) -> None:
        """Bind the selected batch and selected prepare behavior."""

        self.token = SimpleNamespace(epoch=1, owner_id="owner")  # Current leader identity.
        self.batch = batch  # The single batch returned by selection.
        self.fail_prepare = fail_prepare  # Whether intent creation raises.
        self.abandon_calls: list[dict[str, object]] = []  # Observed cleanup commands.

    def try_select_batch(self, **_kwargs: object) -> SelectionAttempt:
        """Return the fixed selected batch once per service attempt."""

        return SelectionAttempt(batch=self.batch, invalid_update_ids=(), eligible_contributors=1)

    def prepare_publication(self, **_kwargs: object) -> object:
        """Inject the intent-creation boundary or return a placeholder intent."""

        if self.fail_prepare:
            raise RuntimeError("injected prepare failure")
        return SimpleNamespace()

    def abandon_unprepared_batch(self, **kwargs: object) -> tuple[str, ...]:
        """Record the same-epoch cleanup that must precede process failure."""

        self.abandon_calls.append(kwargs)
        return ()


class _SuccessfulLeader(_Leader):
    """Return one successful commit while retaining preparation metadata."""

    def __init__(self, batch: SelectionBatch) -> None:
        """Bind the batch and initialize the prepared publication record."""

        super().__init__(batch, fail_prepare=False)
        self.prepared: dict[str, object] = {}  # Publication identity passed to commit.

    def prepare_publication(self, **kwargs: object) -> object:
        """Retain the exact paths and hashes prepared by the merge service."""

        self.prepared = kwargs
        return SimpleNamespace()

    def commit_merge(self, **_kwargs: object) -> object:
        """Return the committed identity needed by the post-commit fast path."""

        return SimpleNamespace(
            version=1,
            publication_id=self.prepared["publication_id"],
        )


@pytest.mark.parametrize("publish_dtype", ["float32", "bfloat16"])
def test_successful_merge_reuses_the_published_in_memory_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    publish_dtype: str,
) -> None:
    """A committed merge must not reread files even when publication casts tensors."""

    proposal = _published_proposal(tmp_path)
    batch = SelectionBatch(
        batch_id="batch-current",
        command_id="select-current",
        owner_epoch=1,
        target_version=1,
        candidates=(SelectionCandidate(proposal=proposal, selection_credit=0),),
    )
    leader = _SuccessfulLeader(batch)
    config = Config()
    config.syncer.compute_dtype = "float32"
    config.syncer.publish_dtype = publish_dtype
    loaded = SimpleNamespace(config=config, paths=RunPaths(tmp_path))
    authority = SimpleNamespace(
        read=SimpleNamespace(latest_committed_version=lambda: SimpleNamespace(version=0))
    )
    expected_theta = torch.tensor([2.12345])
    expected_outer = {"step": torch.tensor(1), "momentum": torch.tensor([3.12345])}
    published: list[int] = []
    monkeypatch.setattr(
        merge_module,
        "outer_optimizer_step",
        lambda *_args, **_kwargs: (expected_theta, expected_outer),
    )

    def reject_reload(*_args: object, **_kwargs: object) -> None:
        """Fail if the producer success path performs redundant checkpoint I/O."""

        raise AssertionError("committed state was redundantly reloaded")

    monkeypatch.setattr(merge_module, "load_outer_state", reject_reload)
    monkeypatch.setattr(merge_module, "load_global_weights_flat", reject_reload)
    service = MergeService(
        loaded=loaded,
        authority=authority,
        leader=leader,
        control=SimpleNamespace(publish_latest=lambda row: published.append(row.version)),
        telemetry=SimpleNamespace(event=lambda *_args, **_kwargs: None),
        theta=torch.tensor([0.0]),
        outer_state={"step": torch.tensor(0), "momentum": torch.tensor([0.0])},
        param_index={
            "total_numel": 1,
            "params": [{"name": "parameter", "shape": [1], "numel": 1, "offset": 0}],
        },
        device=torch.device("cpu"),
    )

    committed = service.merge_once(quorum_min=1, quorum_max=1, purpose="normal")

    assert committed.version == 1
    expected_dtype = merge_module.dtype_from_name(publish_dtype)
    assert torch.equal(service.theta, expected_theta.to(expected_dtype).to(torch.float32))
    assert torch.equal(service.outer_state["step"], expected_outer["step"])
    assert torch.equal(
        service.outer_state["momentum"],
        expected_outer["momentum"].to(expected_dtype).to(torch.float32),
    )
    if publish_dtype == "float32":
        assert service.theta is expected_theta
        assert service.outer_state is expected_outer
    assert published == [1]


@pytest.mark.parametrize(
    "failure_phase",
    (
        "load",
        "missing_payload",
        "reduction",
        "optimizer",
        "weight_encode",
        "outer_encode",
        "prepare",
    ),
)
def test_every_selected_to_prepared_failure_releases_the_batch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure_phase: str,
) -> None:
    """No same-epoch failure before a durable intent may strand selected updates."""

    proposal = _published_proposal(tmp_path)
    batch = SelectionBatch(
        batch_id="batch-current",
        command_id="select-current",
        owner_epoch=1,
        target_version=1,
        candidates=(SelectionCandidate(proposal=proposal, selection_credit=0),),
    )
    leader = _Leader(batch, fail_prepare=failure_phase == "prepare")
    config = Config()
    loaded = SimpleNamespace(config=config, paths=RunPaths(tmp_path))
    authority = SimpleNamespace(
        read=SimpleNamespace(latest_committed_version=lambda: SimpleNamespace(version=0))
    )
    param_index = {
        "total_numel": 1,
        "params": [{"name": "parameter", "shape": [1], "numel": 1, "offset": 0}],
    }
    service = MergeService(
        loaded=loaded,
        authority=authority,
        leader=leader,
        control=SimpleNamespace(),
        telemetry=SimpleNamespace(event=lambda *_args, **_kwargs: None),
        theta=torch.tensor([0.0]),
        outer_state={"step": torch.tensor(0), "momentum": torch.tensor([0.0])},
        param_index=param_index,
        device=torch.device("cpu"),
    )

    def fail(*_args: object, **_kwargs: object) -> None:
        """Raise at the currently parameterized merge preparation boundary."""

        raise RuntimeError(f"injected {failure_phase} failure")

    if failure_phase == "load":
        monkeypatch.setattr(
            merge_module,
            "load_update_vector",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(
                ArtifactIdentityError("injected identity mismatch")
            ),
        )
    elif failure_phase == "missing_payload":
        monkeypatch.setattr(
            merge_module,
            "load_update_vector",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(
                FileNotFoundError("injected missing payload")
            ),
        )
    elif failure_phase == "reduction":
        monkeypatch.setattr(merge_module, "weighted_average_tensors", fail)
    elif failure_phase == "optimizer":
        monkeypatch.setattr(merge_module, "outer_optimizer_step", fail)
    elif failure_phase == "weight_encode":
        monkeypatch.setattr(merge_module, "encode_global_weights", fail)
    elif failure_phase == "outer_encode":
        monkeypatch.setattr(merge_module, "encode_outer_state", fail)

    with pytest.raises((ArtifactIdentityError, OSError, RuntimeError), match="injected"):
        service.merge_once(quorum_min=1, quorum_max=1, purpose="normal")

    assert len(leader.abandon_calls) == 1
    assert leader.abandon_calls[0]["batch_id"] == batch.batch_id
    assert leader.abandon_calls[0]["invalid_update_ids"] == (
        (proposal.update_id,) if failure_phase in {"load", "missing_payload"} else ()
    )
