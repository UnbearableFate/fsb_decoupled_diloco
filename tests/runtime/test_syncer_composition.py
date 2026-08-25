"""Exercise syncer admission and proposal-ingestion composition boundaries."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from fs_diloco.core.config import Config
from fs_diloco.core.run_descriptor import DescriptorAuthorityIdentity, LoadedRunDescriptor
from fs_diloco.protocol.authority import (
    AllocationLocalTerminationReceipt,
    ProposalDisposition,
)
from fs_diloco.protocol.contributor import ContributorFence, MembershipScope
from fs_diloco.protocol.cycle_receipt import CycleReceipt, canonical_receipt_relative_path
from fs_diloco.protocol.proposal import FullUpdateProposal
from fs_diloco.runtime.syncer import (
    _admit_requests,
    _authorize_allocation_local_replacements,
    _ingest_proposals,
    _normal_merge_quorum_max,
    _prepare_run_data_artifact,
    _wait_for_merge_candidates,
)
from fs_diloco.storage.admission import (
    publish_admission_request_with_sha256,
)
from fs_diloco.storage.atomic_io import (
    atomic_write_json,
    publish_immutable_bytes,
    read_json,
)
from fs_diloco.storage.authority import (
    AuthorityIdentity,
    AuthoritySchemaError,
    CommandConflictError,
    LeaderAuthority,
    initialize_authority,
)
from fs_diloco.storage.leader_lease import StaleLeaderTokenError
from fs_diloco.storage.paths import RunPaths, prepare_authority_dirs
from tests.support.protocol import contributor_fence, proposal, receipt_payload


class _Telemetry:
    """Record syncer composition events without external telemetry I/O."""

    def __init__(self) -> None:
        """Start with an empty ordered event sequence."""

        self.events: list[tuple[str, dict[str, object]]] = []

    def event(self, name: str, **fields: object) -> None:
        """Append one structured syncer event."""

        self.events.append((name, fields))


class _PendingAuthority:
    """Expose a mutable pending-contributor set through the syncer read interface."""

    def __init__(self, pending: set[str]) -> None:
        """Bind the mutable pending set used by deterministic collection tests."""

        self.pending = pending  # Pending contributor identities visible to the helper.
        self.read = self  # Match the production authority read-model boundary.

    def pending_update_contributor_keys(self) -> tuple[str, ...]:
        """Return the currently visible pending contributor identities."""

        return tuple(sorted(self.pending))


@pytest.mark.parametrize(
    ("pending_count", "expected_max"),
    [(7, 8), (8, 4), (12, 4)],
)
def test_normal_merge_reserves_a_second_complete_quorum(
    pending_count: int, expected_max: int
) -> None:
    """A backlog with two quorums advances two versions instead of one wide merge."""

    assert (
        _normal_merge_quorum_max(
            pending_count=pending_count,
            quorum_min=4,
            quorum_max=8,
        )
        == expected_max
    )


def test_data_artifact_is_published_before_genesis_under_current_leader(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cold builder must publish its binding only after both leader health checks."""

    from fs_diloco.storage import data_artifact as data_module

    events = _Telemetry()
    artifact = SimpleNamespace(
        recipe_sha256="a" * 64,
        payload_sha256="b" * 64,
        payload_size_bytes=123,
        block_count=4,
        cache_status="built",
    )
    binding = SimpleNamespace(payload={"binding_sha256": "c" * 64}, artifact=artifact)
    publications: list[object] = []
    monkeypatch.setattr(data_module, "build_data_recipe", lambda _config: {"recipe": True})
    monkeypatch.setattr(data_module, "recipe_sha256", lambda _recipe: "a" * 64)

    def prepare(_config: object, **kwargs: object) -> object:
        """Record the cold-build boundary before returning the global object."""

        kwargs["progress_hook"]("build_started")  # type: ignore[index,operator]
        return artifact

    monkeypatch.setattr(data_module, "prepare_data_artifact", prepare)
    monkeypatch.setattr(
        data_module,
        "publish_data_artifact_binding",
        lambda _loaded, value: publications.append(value) or binding,
    )
    loaded = SimpleNamespace(
        config=SimpleNamespace(data=SimpleNamespace(dataset_name="real")),
        paths=SimpleNamespace(data_artifact_json=tmp_path / "data_artifact.json"),
    )
    renewals: list[str] = []
    committed: list[object] = []
    leader = SimpleNamespace(token=object())

    result = _prepare_run_data_artifact(
        loaded,
        SimpleNamespace(committed_leader_lease=lambda token: committed.append(token)),
        leader,
        SimpleNamespace(raise_if_failed=lambda: renewals.append("healthy")),
        events,
        committed_global_exists=False,
    )

    assert result is binding
    assert publications == [artifact]
    assert renewals == ["healthy", "healthy"]
    assert committed == [leader.token, leader.token]
    assert [name for name, _fields in events.events] == [
        "data_cache_lookup_started",
        "data_cache_build_started",
        "data_cache_build_completed",
        "data_binding_published",
    ]


def test_leader_loss_after_global_build_fences_run_local_binding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A lost builder may leave cache bytes but must not bind them to the run."""

    from fs_diloco.storage import data_artifact as data_module

    artifact = SimpleNamespace(
        recipe_sha256="a" * 64,
        payload_sha256="b" * 64,
        payload_size_bytes=123,
        block_count=4,
        cache_status="built",
    )
    monkeypatch.setattr(data_module, "build_data_recipe", lambda _config: {"recipe": True})
    monkeypatch.setattr(data_module, "recipe_sha256", lambda _recipe: "a" * 64)
    monkeypatch.setattr(data_module, "prepare_data_artifact", lambda *_args, **_kwargs: artifact)
    monkeypatch.setattr(
        data_module,
        "publish_data_artifact_binding",
        lambda *_args: pytest.fail("lost leader published a run-local data binding"),
    )
    loaded = SimpleNamespace(
        config=SimpleNamespace(data=SimpleNamespace(dataset_name="real")),
        paths=SimpleNamespace(data_artifact_json=tmp_path / "data_artifact.json"),
    )

    with pytest.raises(StaleLeaderTokenError):
        _prepare_run_data_artifact(
            loaded,
            SimpleNamespace(committed_leader_lease=lambda _token: None),
            SimpleNamespace(token=object()),
            SimpleNamespace(
                raise_if_failed=lambda: (_ for _ in ()).throw(StaleLeaderTokenError("lost"))
            ),
            _Telemetry(),
            committed_global_exists=False,
        )


def test_merge_collection_waits_after_quorum_and_stops_at_quorum_max() -> None:
    """A partial valid quorum gets one bounded opportunity to collect every contributor."""

    authority = _PendingAuthority({"0", "1", "2", "3"})
    telemetry = _Telemetry()
    clock = [10.0]
    sleeps: list[float] = []
    renewals: list[bool] = []

    def sleep(seconds: float) -> None:
        """Advance deterministic time by one configured polling interval."""

        sleeps.append(seconds)
        clock[0] += seconds

    def ingest() -> None:
        """Expose two additional contributors after each filesystem rescan."""

        next_key = len(authority.pending)
        authority.pending.update({str(next_key), str(next_key + 1)})

    final_count = _wait_for_merge_candidates(
        authority,
        SimpleNamespace(raise_if_failed=lambda: renewals.append(True)),
        telemetry,
        quorum_min=4,
        quorum_max=8,
        grace_seconds=2.0,
        poll_seconds=0.5,
        ingest=ingest,
        monotonic=lambda: clock[0],
        sleep=sleep,
    )

    assert final_count == 8
    assert sleeps == []
    assert renewals == [True, True]
    assert [name for name, _fields in telemetry.events] == [
        "merge_collection_started",
        "merge_collection_finished",
    ]
    assert telemetry.events[-1][1]["reason"] == "quorum_max_reached"


def test_merge_collection_expires_without_busy_waiting() -> None:
    """The grace deadline bounds waiting when no additional proposal becomes visible."""

    authority = _PendingAuthority({"0", "1", "2", "3"})
    telemetry = _Telemetry()
    clock = [0.0]
    sleeps: list[float] = []
    ingests: list[bool] = []

    def sleep(seconds: float) -> None:
        """Advance deterministic time while preserving the exact final partial sleep."""

        sleeps.append(seconds)
        clock[0] += seconds

    final_count = _wait_for_merge_candidates(
        authority,
        SimpleNamespace(raise_if_failed=lambda: None),
        telemetry,
        quorum_min=4,
        quorum_max=8,
        grace_seconds=1.1,
        poll_seconds=0.5,
        ingest=lambda: ingests.append(True),
        monotonic=lambda: clock[0],
        sleep=sleep,
    )

    assert final_count == 4
    assert sleeps == pytest.approx([0.5, 0.5, 0.1])
    assert len(ingests) == 3
    assert telemetry.events[-1][1]["reason"] == "grace_expired"
    assert telemetry.events[-1][1]["elapsed_seconds"] == pytest.approx(1.1)


@pytest.mark.parametrize(
    ("pending", "quorum_min", "quorum_max"),
    [({"0", "1", "2"}, 4, 8), ({"0", "1", "2", "3"}, 4, 4)],
)
def test_merge_collection_skips_inapplicable_candidate_sets(
    pending: set[str], quorum_min: int, quorum_max: int
) -> None:
    """Below-minimum and fixed-width quorums proceed without starting a grace window."""

    telemetry = _Telemetry()
    side_effects: list[str] = []

    final_count = _wait_for_merge_candidates(
        _PendingAuthority(pending),
        SimpleNamespace(raise_if_failed=lambda: side_effects.append("renew")),
        telemetry,
        quorum_min=quorum_min,
        quorum_max=quorum_max,
        grace_seconds=2.0,
        poll_seconds=0.5,
        ingest=lambda: side_effects.append("ingest"),
        sleep=lambda _seconds: side_effects.append("sleep"),
    )

    assert final_count == len(pending)
    assert side_effects == []
    assert telemetry.events == []


def _loaded(paths: RunPaths, *, config_sha256: str) -> LoadedRunDescriptor:
    """Build the minimal loaded descriptor required by syncer composition helpers."""

    return LoadedRunDescriptor(
        paths=paths,
        descriptor={"run_id": "run-current", "descriptor_sha256": "d" * 64},
        config=Config(),
        identity=DescriptorAuthorityIdentity(
            run_id="run-current",
            config_sha256=config_sha256,
        ),
    )


def _allocation_local_receipt() -> AllocationLocalTerminationReceipt:
    """Build one valid immutable receipt for Syncer composition tests."""

    payload: dict[str, object] = {
        "run_id": "run-current",
        "descriptor_sha256": "d" * 64,
        "pbs_job_id": "100.opbs",
        "rank": 0,
        "hostname": "host",
        "wrapper_pid": 500,
        "wrapper_capability": "f" * 64,
        "actor_role": "learner",
        "child_pid": 10,
        "instance_id": "instance-1",
        "stream_id": 0,
        "termination_signal": 9,
        "signal_requested_at": 99.0,
        "signal_observed_at": 100.0,
    }
    payload["content_sha256"] = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return AllocationLocalTerminationReceipt.from_dict(payload)


def _publish_proposal_pointer(paths: RunPaths, candidate: FullUpdateProposal) -> None:
    """Publish one immutable proposal and make it current for its contributor."""

    relative_path = (
        f"updates/proposals/{candidate.stable_contributor_key}/{candidate.update_id}.json"
    )
    proposal_path = paths.shared_root / relative_path
    proposal_path.parent.mkdir(parents=True, exist_ok=True)
    proposal_path.write_bytes(candidate.canonical_bytes())
    atomic_write_json(
        paths.update_pointer_path(candidate.stable_contributor_key),
        {
            "run_id": candidate.run_id,
            "stable_contributor_key": candidate.stable_contributor_key,
            "cycle_seq": candidate.cycle_seq,
            "update_id": candidate.update_id,
            "proposal_path": relative_path,
            "proposal_sha256": candidate.immutable_sha256(),
            "fence": candidate.contributor_fence.as_dict(),
        },
    )


def test_syncer_consumes_only_strict_immutable_allocation_local_receipts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Receipt scanning authorizes valid evidence and rejects unsafe filesystem objects."""

    monkeypatch.setenv("PBS_JOBID", "100.opbs")
    valid_directory = tmp_path / "valid"
    valid_directory.mkdir()
    receipt = _allocation_local_receipt()
    paths = RunPaths(tmp_path)
    manifest_participants = [
        {
            "rank": rank,
            "hostname": "host" if rank == 0 else f"host-{rank}",
            "wrapper_pid": 500 + rank,
            "wrapper_capability_sha256": hashlib.sha256(
                (("f" * 64) if rank == 0 else (f"{rank}" * 64)).encode("utf-8")
            ).hexdigest(),
        }
        for rank in range(9)
    ]
    manifest_payload: dict[str, object] = {
        "kind": "allocation_local_wrapper_manifest",
        "run_id": "run-current",
        "descriptor_sha256": "d" * 64,
        "pbs_job_id": "100.opbs",
        "participants": manifest_participants,
        "created_at": 99.0,
    }
    manifest_payload["content_sha256"] = hashlib.sha256(
        json.dumps(
            manifest_payload,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    publish_immutable_bytes(
        paths.allocation_local_wrapper_manifest_json,
        json.dumps(manifest_payload, sort_keys=True).encode("utf-8"),
    )
    valid_path = valid_directory / f"{receipt.content_sha256}.json"
    publish_immutable_bytes(valid_path, receipt.canonical_bytes())
    calls: list[dict[str, object]] = []
    leader = SimpleNamespace(
        token=object(),
        authorize_allocation_local_replacement=lambda **kwargs: (
            calls.append(kwargs)
            or {
                "request_id": "allocation-local-request",
                "stream_id": 0,
                "replace_instance_id": "instance-1",
            }
        ),
    )
    committed: list[object] = []
    launch_rows: list[dict[str, object]] = []
    authority = SimpleNamespace(
        read=SimpleNamespace(launch_requests=lambda: tuple(launch_rows)),
        committed_leader_lease=lambda token: committed.append(token),
    )
    telemetry = _Telemetry()

    _authorize_allocation_local_replacements(
        _loaded(RunPaths(tmp_path), config_sha256="c" * 64),
        authority,
        leader,
        telemetry,
        valid_directory.resolve(),
    )

    assert calls[0]["receipt"] == receipt
    assert committed == [leader.token]
    assert telemetry.events[-1][0] == "allocation_local_replacement_authorized"
    launch_rows.append({"termination_receipt_sha256": receipt.content_sha256})
    _authorize_allocation_local_replacements(
        _loaded(RunPaths(tmp_path), config_sha256="c" * 64),
        authority,
        leader,
        telemetry,
        valid_directory.resolve(),
    )
    assert len(calls) == 1

    invalid_directory = tmp_path / "invalid"
    invalid_directory.mkdir()
    publish_immutable_bytes(
        invalid_directory / f"{'2' * 64}.json",
        b'{"malformed":true}',
    )
    invalid_calls: list[dict[str, object]] = []
    rejecting_leader = SimpleNamespace(
        token=object(),
        authorize_allocation_local_replacement=lambda **kwargs: invalid_calls.append(kwargs),
    )
    invalid_telemetry = _Telemetry()

    _authorize_allocation_local_replacements(
        _loaded(RunPaths(tmp_path), config_sha256="c" * 64),
        SimpleNamespace(
            read=SimpleNamespace(launch_requests=lambda: ()),
            committed_leader_lease=lambda _token: None,
        ),
        rejecting_leader,
        invalid_telemetry,
        invalid_directory.resolve(),
    )

    assert invalid_calls == []
    assert [name for name, _fields in invalid_telemetry.events] == [
        "allocation_local_replacement_rejected"
    ]


def test_duplicate_bootstrap_request_is_rejected_after_first_admission(
    tmp_path: Path,
) -> None:
    """A consumed bootstrap slot cannot admit a second learner instance."""

    paths = RunPaths(tmp_path)
    prepare_authority_dirs(paths)
    config_sha256 = hashlib.sha256(b"config").hexdigest()
    identity = AuthorityIdentity("run-current", config_sha256)
    scope = MembershipScope(1)
    initialize_authority(paths.sqlite_db, identity, scope)
    telemetry = _Telemetry()

    with LeaderAuthority(paths.sqlite_db, identity, scope) as authority:
        leader = authority.open_leader(
            authority.acquire_leader(owner_id="owner-1", hostname="host", pid=1)
        )
        loaded = _loaded(paths, config_sha256=config_sha256)
        leader.initialize_membership(command_id="initialize-membership")
        publish_admission_request_with_sha256(
            paths,
            run_id="run-current",
            descriptor_sha256="d" * 64,
            instance_id="instance-1",
            stream_id=0,
            bootstrap_slot=0,
            admission_token_sha256="a" * 64,
        )
        _admit_requests(loaded, authority, leader, telemetry)

        assert authority.read.instances()[0]["instance_id"] == "instance-1"
        _path, request_sha256 = publish_admission_request_with_sha256(
            paths,
            run_id="run-current",
            descriptor_sha256="d" * 64,
            instance_id="instance-2",
            stream_id=0,
            bootstrap_slot=0,
            admission_token_sha256="b" * 64,
        )
        _admit_requests(loaded, authority, leader, telemetry)

        assert authority.read.streams()[0]["current_instance_id"] == "instance-1"
        disposition = read_json(paths.registration_disposition_path(request_sha256))
        assert disposition["outcome"] == "rejected"
        assert disposition["error_type"] == "MembershipFenceError"
        assert telemetry.events[-1][0] == "admission_rejected"


@pytest.mark.parametrize("matching_authorization", [True, False])
def test_replacement_request_consumes_exact_launch_authorization(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    matching_authorization: bool,
) -> None:
    """Filesystem replacement admission binds the exact launch and qsub receipt."""

    paths = RunPaths(tmp_path)
    prepare_authority_dirs(paths)
    config_sha256 = hashlib.sha256(b"config").hexdigest()
    identity = AuthorityIdentity("run-current", config_sha256)
    scope = MembershipScope(1)
    initialize_authority(paths.sqlite_db, identity, scope, wall_clock=lambda: 100.0)
    telemetry = _Telemetry()

    with LeaderAuthority(paths.sqlite_db, identity, scope, wall_clock=lambda: 100.0) as authority:
        leader = authority.open_leader(
            authority.acquire_leader(owner_id="owner-1", hostname="host", pid=1)
        )
        loaded = _loaded(paths, config_sha256=config_sha256)
        leader.initialize_membership(command_id="initialize-membership")
        monkeypatch.setenv("PBS_JOBID", "100.opbs")
        publish_admission_request_with_sha256(
            paths,
            run_id="run-current",
            descriptor_sha256="d" * 64,
            instance_id="instance-1",
            stream_id=0,
            bootstrap_slot=0,
            admission_token_sha256="a" * 64,
        )
        _admit_requests(loaded, authority, leader, telemetry)
        first = authority.read.current_contributor_fences()[0]
        leader.record_capacity_observation(
            command_id="observe-replacement",
            observation_key="capacity-replacement",
            global_version=0,
            eligible_contributors=0,
            selected_contributors=0,
            productive_instances=0,
            reserved_launch_capacity=0,
            desired_contributors=1,
            action="replace",
            retention_count=4,
        )
        planned = leader.plan_launch_request(
            command_id="plan-replacement",
            request_id="launch-replacement",
            observation_key="capacity-replacement",
            stream_id=0,
            replace_instance_id=first.instance_id,
            reason="scheduler_terminal",
            expires_at=1000.0,
            max_pending_requests=1,
            max_total_requests=1,
            expected_scheduler_job_id="100.opbs",
        )
        submitting = leader.transition_launch_request(
            command_id="submitting",
            request_id=planned["request_id"],
            expected_state="planned",
            state="submitting",
            pbs_job_id=None,
            scheduler_state="qsub_started",
            evidence_source="qsub_started",
        )
        leader.transition_launch_request(
            command_id="submitted",
            request_id=planned["request_id"],
            expected_state=submitting["state"],
            state="submitted",
            pbs_job_id="200.opbs",
            scheduler_state="queued",
            evidence_source="qsub_receipt",
        )
        monkeypatch.setenv("PBS_JOBID", "200.opbs" if matching_authorization else "999.opbs")
        _path, request_sha256 = publish_admission_request_with_sha256(
            paths,
            run_id="run-current",
            descriptor_sha256="d" * 64,
            instance_id="instance-2",
            stream_id=0,
            launch_request_id="launch-replacement",
            replace_instance_id=first.instance_id,
            admission_token_sha256="b" * 64,
        )

        _admit_requests(loaded, authority, leader, telemetry)

        current_fences = authority.read.current_contributor_fences()
        disposition = read_json(paths.registration_disposition_path(request_sha256))
        if matching_authorization:
            current = current_fences[0]
            assert current.instance_id == "instance-2"
            assert current.stream_epoch == first.stream_epoch + 1
            assert disposition["outcome"] == "admitted"
            assert telemetry.events[-1][0] == "learner_admitted"
        else:
            assert current_fences == ()
            assert authority.read.instances()[0]["status"] == "expired"
            assert disposition["outcome"] == "rejected"
            assert disposition["error_type"] == "MembershipFenceError"
            assert telemetry.events[-1][0] == "admission_rejected"


@pytest.mark.parametrize(
    "error_type",
    [AuthoritySchemaError, CommandConflictError, StaleLeaderTokenError],
)
def test_receipt_ingest_propagates_integrity_failures(
    tmp_path: Path, error_type: type[RuntimeError]
) -> None:
    """Receipt ingestion propagates authority integrity failures without downgrade."""

    paths = RunPaths(tmp_path)
    prepare_authority_dirs(paths)
    fence = ContributorFence.from_dict(contributor_fence())
    receipt = CycleReceipt.from_dict(receipt_payload(fence=fence.as_dict()))
    receipt_path = paths.shared_root / canonical_receipt_relative_path(fence, 1)
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_bytes(receipt.canonical_bytes())
    authority = SimpleNamespace(
        read=SimpleNamespace(
            current_contributor_fences=lambda: (fence,),
            contributor_progress=lambda _key: None,
            pending_update_contributor_keys=lambda: (),
        )
    )
    leader = SimpleNamespace(
        ingest_cycle_receipt=lambda **_kwargs: (_ for _ in ()).throw(
            error_type("receipt integrity failure")
        )
    )
    control = SimpleNamespace(publish_receipt_ack=lambda *_args, **_kwargs: None)

    with pytest.raises(error_type, match="receipt integrity failure"):
        _ingest_proposals(
            _loaded(paths, config_sha256=hashlib.sha256(b"config").hexdigest()),
            authority,
            leader,
            control,
            _Telemetry(),
        )


@pytest.mark.parametrize(
    "error_type",
    [AuthoritySchemaError, CommandConflictError, StaleLeaderTokenError],
)
def test_proposal_ingest_propagates_integrity_failures(
    tmp_path: Path, error_type: type[RuntimeError]
) -> None:
    """Proposal ingestion propagates authority integrity failures without downgrade."""

    paths = RunPaths(tmp_path)
    prepare_authority_dirs(paths)
    candidate = proposal()
    _publish_proposal_pointer(paths, candidate)
    authority = SimpleNamespace(
        read=SimpleNamespace(
            current_contributor_fences=lambda: (candidate.contributor_fence,),
            contributor_progress=lambda _key: None,
            controller_status=lambda: {"state": "open"},
            pending_update_contributor_keys=lambda: (),
        )
    )
    leader = SimpleNamespace(
        ingest_proposal=lambda **_kwargs: (_ for _ in ()).throw(
            error_type("proposal integrity failure")
        )
    )

    with pytest.raises(error_type, match="proposal integrity failure"):
        _ingest_proposals(
            _loaded(paths, config_sha256=hashlib.sha256(b"config").hexdigest()),
            authority,
            leader,
            SimpleNamespace(),
            _Telemetry(),
        )


def test_proposal_ingest_accepts_every_current_pointer_before_merge(tmp_path: Path) -> None:
    """Cheap metadata ingestion must release all current learners in one scan."""

    paths = RunPaths(tmp_path)
    prepare_authority_dirs(paths)
    fences = tuple(
        ContributorFence.from_dict(
            contributor_fence(stream_id=stream_id, instance_id=f"instance-{stream_id}")
        )
        for stream_id in range(2)
    )
    candidates = (
        proposal(fence=fences[0].as_dict()),
        proposal(
            fence=fences[1].as_dict(),
            stable_contributor_key="1",
            update_id="10000000-0000-4000-8000-000000000001",
        ),
    )
    for candidate in candidates:
        _publish_proposal_pointer(paths, candidate)
    ingested: list[str] = []

    def ingest_proposal(**kwargs: object) -> ProposalDisposition:
        """Record each proposal reached through a current pointer."""

        candidate = kwargs["proposal"]
        assert hasattr(candidate, "update_id")
        ingested.append(candidate.update_id)
        return ProposalDisposition.ACCEPTED

    authority = SimpleNamespace(
        read=SimpleNamespace(
            current_contributor_fences=lambda: fences,
            contributor_progress=lambda _key: None,
            controller_status=lambda: {"state": "open"},
            pending_update_contributor_keys=lambda: (),
        )
    )
    leader = SimpleNamespace(ingest_proposal=ingest_proposal)

    _ingest_proposals(
        _loaded(paths, config_sha256=hashlib.sha256(b"config").hexdigest()),
        authority,
        leader,
        SimpleNamespace(),
        _Telemetry(),
    )

    assert ingested == [candidates[0].update_id, candidates[1].update_id]


def test_proposal_receipt_ack_waits_for_proposal_ingestion(tmp_path: Path) -> None:
    """Proposal backpressure requires authority ingestion before releasing the learner."""

    paths = RunPaths(tmp_path)
    prepare_authority_dirs(paths)
    fence = ContributorFence.from_dict(contributor_fence())
    receipt = CycleReceipt.from_dict(receipt_payload(fence=fence.as_dict()))
    receipt_path = paths.shared_root / canonical_receipt_relative_path(fence, receipt.cycle_seq)
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_bytes(receipt.canonical_bytes())
    candidate = proposal(
        receipt_sha256=receipt.immutable_sha256(),
        fence=fence.as_dict(),
        update_id=receipt.planned_update_id,
    )
    _publish_proposal_pointer(paths, candidate)
    operations: list[str] = []

    def ingest_receipt(**_kwargs: object) -> None:
        """Record successful durable receipt ingestion."""

        operations.append("receipt")

    def ingest_proposal(**_kwargs: object) -> ProposalDisposition:
        """Record successful durable proposal ingestion."""

        operations.append("proposal")
        return ProposalDisposition.ACCEPTED

    def publish_ack(*_args: object, **_kwargs: object) -> None:
        """Record the learner release point after both durable ingestions."""

        operations.append("ack")

    authority = SimpleNamespace(
        read=SimpleNamespace(
            current_contributor_fences=lambda: (fence,),
            contributor_progress=lambda _key: None,
            controller_status=lambda: {"state": "open"},
            pending_update_contributor_keys=lambda: (),
        )
    )

    _ingest_proposals(
        _loaded(paths, config_sha256=hashlib.sha256(b"config").hexdigest()),
        authority,
        SimpleNamespace(
            ingest_cycle_receipt=ingest_receipt,
            ingest_proposal=ingest_proposal,
        ),
        SimpleNamespace(publish_receipt_ack=publish_ack),
        _Telemetry(),
    )

    assert operations == ["receipt", "proposal", "ack"]


def test_proposal_ingest_follows_pointer_replacement_without_history_scan(tmp_path: Path) -> None:
    """Replacing the current pointer must expose only the new proposal metadata."""

    paths = RunPaths(tmp_path)
    prepare_authority_dirs(paths)
    candidates = [proposal(cycle_seq=sequence) for sequence in (1, 2)]
    inspected: list[str] = []

    def ingest_proposal(**kwargs: object) -> ProposalDisposition:
        """Record proposal metadata reached through the current pointer."""

        candidate = kwargs["proposal"]
        assert hasattr(candidate, "update_id")
        inspected.append(candidate.update_id)
        return ProposalDisposition.ACCEPTED

    authority = SimpleNamespace(
        read=SimpleNamespace(
            current_contributor_fences=lambda: (candidates[0].contributor_fence,),
            contributor_progress=lambda _key: None,
            controller_status=lambda: {"state": "open"},
            pending_update_contributor_keys=lambda: (),
        )
    )
    leader = SimpleNamespace(ingest_proposal=ingest_proposal)
    loaded = _loaded(paths, config_sha256=hashlib.sha256(b"config").hexdigest())

    _publish_proposal_pointer(paths, candidates[0])
    _ingest_proposals(loaded, authority, leader, SimpleNamespace(), _Telemetry())
    _publish_proposal_pointer(paths, candidates[1])
    _ingest_proposals(loaded, authority, leader, SimpleNamespace(), _Telemetry())

    assert inspected == [candidates[0].update_id, candidates[1].update_id]


def test_proposal_ingest_prioritizes_streams_missing_from_pending_quorum(
    tmp_path: Path,
) -> None:
    """A fast stream cannot starve a slower stream from the pending quorum."""

    paths = RunPaths(tmp_path)
    prepare_authority_dirs(paths)
    fences = tuple(
        ContributorFence.from_dict(
            contributor_fence(stream_id=stream_id, instance_id=f"instance-{stream_id}")
        )
        for stream_id in range(2)
    )
    candidates = (
        proposal(fence=fences[0].as_dict()),
        proposal(
            fence=fences[1].as_dict(),
            stable_contributor_key="1",
            update_id="10000000-0000-4000-8000-000000000001",
        ),
    )
    for candidate in candidates:
        _publish_proposal_pointer(paths, candidate)
    ingested: list[str] = []

    def ingest_proposal(**kwargs: object) -> ProposalDisposition:
        """Record the only proposal allowed to reach the authority boundary."""

        candidate = kwargs["proposal"]
        assert hasattr(candidate, "stable_contributor_key")
        ingested.append(candidate.stable_contributor_key)
        return ProposalDisposition.ACCEPTED

    authority = SimpleNamespace(
        read=SimpleNamespace(
            current_contributor_fences=lambda: fences,
            contributor_progress=lambda _key: None,
            controller_status=lambda: {"state": "open"},
            pending_update_contributor_keys=lambda: ("0",),
        )
    )

    _ingest_proposals(
        _loaded(paths, config_sha256=hashlib.sha256(b"config").hexdigest()),
        authority,
        SimpleNamespace(ingest_proposal=ingest_proposal),
        SimpleNamespace(),
        _Telemetry(),
    )

    assert ingested == ["1", "0"]


def test_proposal_ingest_skips_terminal_stale_pointer_before_authority(
    tmp_path: Path,
) -> None:
    """A terminalized proposal must not reach authority metadata ingestion."""

    paths = RunPaths(tmp_path)
    prepare_authority_dirs(paths)
    candidate = proposal()
    _publish_proposal_pointer(paths, candidate)
    telemetry = _Telemetry()
    authority = SimpleNamespace(
        read=SimpleNamespace(
            current_contributor_fences=lambda: (candidate.contributor_fence,),
            contributor_progress=lambda _key: None,
            controller_status=lambda: {"state": "draining"},
            pending_update_contributor_keys=lambda: (),
            terminal_contributor_fences=lambda: (
                {
                    "stable_contributor_key": candidate.stable_contributor_key,
                    "fence_json": json.dumps(candidate.contributor_fence.as_dict()),
                    "state": "acked",
                    "final_update_id": "different-update",
                },
            ),
        )
    )
    leader = SimpleNamespace(
        ingest_proposal=lambda **_kwargs: (_ for _ in ()).throw(
            AssertionError("stale proposal reached authority ingestion")
        )
    )

    _ingest_proposals(
        _loaded(paths, config_sha256=hashlib.sha256(b"config").hexdigest()),
        authority,
        leader,
        SimpleNamespace(),
        telemetry,
    )

    assert telemetry.events == [
        (
            "proposal_disposition",
            {"update_id": candidate.update_id, "disposition": "stale_fence"},
        )
    ]


@pytest.mark.parametrize(
    ("sqlite_code", "propagates"),
    [(sqlite3.SQLITE_BUSY, False), (sqlite3.SQLITE_LOCKED, False), (sqlite3.SQLITE_IOERR, True)],
)
def test_receipt_ingest_retries_only_sqlite_contention(
    tmp_path: Path, sqlite_code: int, propagates: bool
) -> None:
    """Receipt scans retry SQLite contention but propagate storage integrity errors."""

    paths = RunPaths(tmp_path)
    prepare_authority_dirs(paths)
    fence = ContributorFence.from_dict(contributor_fence())
    receipt = CycleReceipt.from_dict(receipt_payload(fence=fence.as_dict()))
    receipt_path = paths.shared_root / canonical_receipt_relative_path(fence, 1)
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_bytes(receipt.canonical_bytes())
    error = sqlite3.OperationalError("sqlite ingest failure")
    error.sqlite_errorcode = sqlite_code
    authority = SimpleNamespace(
        read=SimpleNamespace(
            current_contributor_fences=lambda: (fence,),
            contributor_progress=lambda _key: None,
            pending_update_contributor_keys=lambda: (),
        )
    )
    leader = SimpleNamespace(ingest_cycle_receipt=lambda **_kwargs: (_ for _ in ()).throw(error))
    telemetry = _Telemetry()

    if propagates:
        with pytest.raises(sqlite3.OperationalError, match="sqlite ingest failure"):
            _ingest_proposals(
                _loaded(paths, config_sha256=hashlib.sha256(b"config").hexdigest()),
                authority,
                leader,
                SimpleNamespace(),
                telemetry,
            )
        assert telemetry.events == []
    else:
        _ingest_proposals(
            _loaded(paths, config_sha256=hashlib.sha256(b"config").hexdigest()),
            authority,
            leader,
            SimpleNamespace(publish_receipt_ack=lambda *_args, **_kwargs: None),
            telemetry,
        )
        assert telemetry.events[-1][0] == "receipt_ingest_rejected"
