"""Verify bootstrap and scheduler-bound launch authorization invariants."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from fs_diloco.protocol.authority import AllocationLocalTerminationReceipt
from fs_diloco.protocol.contributor import MembershipScope
from fs_diloco.storage import allocation_local as allocation_local_module
from fs_diloco.storage.allocation_local import read_allocation_local_termination_receipt
from fs_diloco.storage.atomic_io import publish_immutable_bytes
from fs_diloco.storage.authority import (
    AuthorityIdentity,
    LeaderAuthority,
    MembershipFenceError,
    initialize_authority,
)


def _authority(tmp_path: Path) -> LeaderAuthority:
    """Create one initialized single-stream authority for launch tests."""

    identity = AuthorityIdentity("run-current", hashlib.sha256(b"config").hexdigest())
    scope = MembershipScope(1)
    database = tmp_path / "authority.sqlite3"
    initialize_authority(database, identity, scope, wall_clock=lambda: 100.0)
    return LeaderAuthority(database, identity, scope, wall_clock=lambda: 100.0)


def _termination_receipt(
    **changes: object,
) -> AllocationLocalTerminationReceipt:
    """Build one internally consistent allocation-local Learner SIGKILL receipt."""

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
    payload.update(changes)
    payload["content_sha256"] = hashlib.sha256(
        json.dumps(
            payload,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    return AllocationLocalTerminationReceipt.from_dict(payload)


@pytest.mark.parametrize("unsafe_kind", ["writable", "symlink", "wrong_name", "duplicate"])
def test_allocation_local_reader_rejects_unsafe_files(
    tmp_path: Path,
    unsafe_kind: str,
) -> None:
    """Unsafe metadata, names, links, and duplicate JSON keys fail closed."""

    receipt = _termination_receipt()
    canonical = tmp_path / f"{receipt.content_sha256}.json"
    publish_immutable_bytes(canonical, receipt.canonical_bytes())
    candidate = tmp_path / f"candidate-{unsafe_kind}.json"
    if unsafe_kind == "writable":
        candidate.write_bytes(receipt.canonical_bytes())
    elif unsafe_kind == "symlink":
        candidate.symlink_to(canonical)
    elif unsafe_kind == "wrong_name":
        publish_immutable_bytes(candidate, receipt.canonical_bytes())
    else:
        publish_immutable_bytes(candidate, b'{"run_id":"first","run_id":"second"}')

    with pytest.raises((OSError, ValueError)):
        read_allocation_local_termination_receipt(candidate)


def test_allocation_local_reader_rejects_guarded_metadata_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A same-inode metadata mutation cannot pass the guarded receipt read."""

    receipt = _termination_receipt()
    path = tmp_path / f"{receipt.content_sha256}.json"
    publish_immutable_bytes(path, receipt.canonical_bytes())
    real_fstat = os.fstat
    calls = 0

    def changing_fstat(descriptor: int) -> object:
        """Change the second observed mtime while preserving inode and size."""

        nonlocal calls
        calls += 1
        metadata = real_fstat(descriptor)
        if calls != 2:
            return metadata
        return SimpleNamespace(
            st_mode=metadata.st_mode,
            st_size=metadata.st_size,
            st_dev=metadata.st_dev,
            st_ino=metadata.st_ino,
            st_mtime_ns=metadata.st_mtime_ns + 1,
            st_ctime_ns=metadata.st_ctime_ns,
        )

    monkeypatch.setattr(allocation_local_module.os, "fstat", changing_fstat)
    with pytest.raises(ValueError, match="identity changed"):
        read_allocation_local_termination_receipt(path)


def _admit_allocation_learner(leader: object) -> None:
    """Admit the exact old Learner process named by allocation-local test receipts."""

    leader.initialize_membership(command_id="initialize-membership")
    leader.admit_incarnation(
        command_id="bootstrap",
        instance_id="instance-1",
        placement_id="placement-1",
        stream_id=0,
        bootstrap_slot=0,
        admission_token_sha256="a" * 64,
        hostname="host",
        pid=10,
        pbs_job_id="100.opbs",
    )


def test_bootstrap_slot_is_one_use_and_replacement_requires_exact_qsub_job(
    tmp_path: Path,
) -> None:
    """Bootstrap slots are one-use and replacement admission binds the qsub receipt."""

    with _authority(tmp_path) as authority:
        leader = authority.open_leader(
            authority.acquire_leader(owner_id="owner", hostname="host", pid=1)
        )
        leader.initialize_membership(command_id="initialize-membership")
        leader.admit_incarnation(
            command_id="bootstrap",
            instance_id="instance-1",
            placement_id="placement-1",
            stream_id=0,
            bootstrap_slot=0,
            admission_token_sha256="a" * 64,
            hostname="host",
            pid=1,
            pbs_job_id="100.opbs",
        )
        with pytest.raises(MembershipFenceError, match="already consumed"):
            leader.admit_incarnation(
                command_id="duplicate-bootstrap",
                instance_id="instance-unsolicited",
                placement_id="placement-2",
                stream_id=0,
                bootstrap_slot=0,
                admission_token_sha256="b" * 64,
                hostname="host",
                pid=2,
                pbs_job_id="101.opbs",
            )

        leader.record_capacity_observation(
            command_id="observe",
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
        launch = leader.plan_launch_request(
            command_id="plan",
            request_id="launch-replacement",
            observation_key="capacity-replacement",
            stream_id=0,
            replace_instance_id="instance-1",
            reason="scheduler_terminal",
            expires_at=200.0,
            max_pending_requests=1,
            max_total_requests=1,
            expected_scheduler_job_id="100.opbs",
        )
        submitting = leader.transition_launch_request(
            command_id="submitting",
            request_id=launch["request_id"],
            expected_state="planned",
            state="submitting",
            pbs_job_id=None,
            scheduler_state="qsub_started",
            evidence_source="qsub_started",
        )
        with pytest.raises(RuntimeError, match="evidence is pending"):
            leader.admit_incarnation(
                command_id="admission-before-qsub-evidence",
                instance_id="instance-2",
                placement_id="placement-2",
                stream_id=0,
                launch_request_id="launch-replacement",
                replace_instance_id="instance-1",
                replacement_reason="authorized replacement",
                admission_token_sha256="c" * 64,
                hostname="host",
                pid=3,
                pbs_job_id="200.opbs",
            )
        leader.transition_launch_request(
            command_id="submitted",
            request_id=launch["request_id"],
            expected_state=submitting["state"],
            state="submitted",
            pbs_job_id="200",
            scheduler_state="queued",
            evidence_source="qsub_receipt",
        )
        with pytest.raises(MembershipFenceError, match="scheduler job"):
            leader.admit_incarnation(
                command_id="wrong-job",
                instance_id="instance-2",
                placement_id="placement-2",
                stream_id=0,
                launch_request_id="launch-replacement",
                replace_instance_id="instance-1",
                replacement_reason="authorized replacement",
                admission_token_sha256="c" * 64,
                hostname="host",
                pid=3,
                pbs_job_id="999.opbs",
            )

        admitted = leader.admit_incarnation(
            command_id="replacement",
            instance_id="instance-2",
            placement_id="placement-2",
            stream_id=0,
            launch_request_id="launch-replacement",
            replace_instance_id="instance-1",
            replacement_reason="authorized replacement",
            admission_token_sha256="c" * 64,
            hostname="host",
            pid=3,
            pbs_job_id="200.opbs",
        )

        assert admitted.fence.instance_id == "instance-2"
        launch_row = authority.read.launch_requests()[-1]
        assert launch_row["state"] == "admitted"
        assert launch_row["admitted_instance_id"] == "instance-2"
        assert launch_row["reservation_released_at"] == 100.0

        with pytest.raises(MembershipFenceError, match="replayed with different admission"):
            leader.admit_incarnation(
                command_id="replacement-identity-mismatch",
                instance_id="instance-2",
                placement_id="placement-2",
                stream_id=0,
                launch_request_id="launch-replacement",
                replace_instance_id="instance-1",
                replacement_reason="authorized replacement",
                admission_token_sha256="c" * 64,
                hostname="different-host",
                pid=3,
                pbs_job_id="200.opbs",
            )


def _allocation_local_launch(authority: LeaderAuthority) -> dict[str, object]:
    """Return the sole allocation-local launch row independent of display ordering."""

    rows = [
        row
        for row in authority.read.launch_requests()
        if row["authorization_source"] == "allocation_local_sigkill"
    ]
    assert len(rows) == 1
    return rows[0]


def _authorize_local(leader: object, receipt: AllocationLocalTerminationReceipt) -> dict:
    """Invoke allocation-local authorization with the pre-registered test wrapper identity."""

    return leader.authorize_allocation_local_replacement(
        command_id=f"authorize-{receipt.content_sha256}",
        receipt=receipt,
        expected_descriptor_sha256="d" * 64,
        expected_wrapper_hostname="host",
        expected_wrapper_pid=500,
        expected_wrapper_capability_sha256=hashlib.sha256(("f" * 64).encode("utf-8")).hexdigest(),
        authorization_ttl_seconds=30.0,
    )


def test_allocation_local_receipt_atomically_authorizes_same_placement_admission(
    tmp_path: Path,
) -> None:
    """A verified local SIGKILL durably expires only its old owner before replacement."""

    with _authority(tmp_path) as authority:
        leader = authority.open_leader(
            authority.acquire_leader(
                owner_id="owner",
                hostname="syncer-host",
                pid=1,
                pbs_job_id="100.opbs",
            )
        )
        _admit_allocation_learner(leader)
        receipt = _termination_receipt()

        launch = leader.authorize_allocation_local_replacement(
            command_id=f"authorize-{receipt.content_sha256}",
            receipt=receipt,
            expected_descriptor_sha256="d" * 64,
            expected_wrapper_hostname="host",
            expected_wrapper_pid=500,
            expected_wrapper_capability_sha256=hashlib.sha256(
                ("f" * 64).encode("utf-8")
            ).hexdigest(),
            authorization_ttl_seconds=30.0,
        )

        old = authority.read.instances()[0]
        assert old["status"] == "expired"
        assert old["status_reason"] == "allocation_local_sigkill"
        assert launch["authorization_source"] == "allocation_local_sigkill"
        assert launch["termination_receipt_sha256"] == receipt.content_sha256
        assert launch["state"] == "submitted"
        assert launch["pbs_job_id"] == "100.opbs"
        assert launch["authorized_placement_id"] == "placement-1"
        assert launch["replace_instance_id"] == "instance-1"

        admitted = leader.admit_incarnation(
            command_id="local-replacement",
            instance_id="instance-2",
            placement_id="placement-1",
            stream_id=0,
            launch_request_id=str(launch["request_id"]),
            replace_instance_id="instance-1",
            replacement_reason="authorized_replacement",
            admission_token_sha256="b" * 64,
            hostname="host",
            pid=20,
            pbs_job_id="100.opbs",
        )

        assert admitted.fence.instance_id == "instance-2"
        assert admitted.fence.placement_epoch == 2
        assert admitted.fence.stream_epoch == 2
        assert _allocation_local_launch(authority)["state"] == "admitted"


def test_allocation_local_authorization_rolls_back_retirement_on_insert_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A post-retirement storage failure cannot leave the old instance non-current."""

    with _authority(tmp_path) as authority:
        leader = authority.open_leader(
            authority.acquire_leader(
                owner_id="owner",
                hostname="syncer-host",
                pid=1,
                pbs_job_id="100.opbs",
            )
        )
        _admit_allocation_learner(leader)
        retire = leader._retire_in_transaction

        def retire_then_fail(*args: object, **kwargs: object) -> tuple[str, ...]:
            """Apply retirement inside the transaction, then inject insertion failure."""

            retire(*args, **kwargs)
            raise sqlite3.IntegrityError("injected launch insertion failure")

        monkeypatch.setattr(leader, "_retire_in_transaction", retire_then_fail)
        with pytest.raises(sqlite3.IntegrityError, match="injected launch insertion failure"):
            _authorize_local(leader, _termination_receipt())

        assert authority.read.instances()[0]["status"] == "admitted"
        assert authority.read.streams()[0]["current_instance_id"] == "instance-1"
        assert [row["role"] for row in authority.read.launch_requests()] == ["bootstrap"]


def test_changed_placement_epoch_invalidates_allocation_local_authorization(
    tmp_path: Path,
) -> None:
    """A placement epoch change after authorization prevents stale local admission."""

    with _authority(tmp_path) as authority:
        leader = authority.open_leader(
            authority.acquire_leader(
                owner_id="owner",
                hostname="syncer-host",
                pid=1,
                pbs_job_id="100.opbs",
            )
        )
        _admit_allocation_learner(leader)
        launch = _authorize_local(leader, _termination_receipt())
        authority._connection.execute(
            "UPDATE placements SET current_placement_epoch=current_placement_epoch + 1"
        )
        authority._connection.commit()

        with pytest.raises(MembershipFenceError, match="does not match"):
            leader.admit_incarnation(
                command_id="changed-placement-epoch",
                instance_id="instance-2",
                placement_id="placement-1",
                stream_id=0,
                launch_request_id=str(launch["request_id"]),
                replace_instance_id="instance-1",
                replacement_reason="authorized_replacement",
                admission_token_sha256="b" * 64,
                hostname="host",
                pid=20,
                pbs_job_id="100.opbs",
            )

        assert authority.read.instances()[0]["status"] == "expired"
        assert _allocation_local_launch(authority)["state"] == "submitted"


def test_expired_allocation_local_authorization_cannot_admit_replacement(
    tmp_path: Path,
) -> None:
    """A durable local authorization cannot be consumed after its bounded TTL."""

    now = [100.0]
    identity = AuthorityIdentity("run-current", hashlib.sha256(b"config").hexdigest())
    scope = MembershipScope(1)
    database = tmp_path / "authority.sqlite3"
    initialize_authority(database, identity, scope, wall_clock=lambda: now[0])
    with LeaderAuthority(
        database,
        identity,
        scope,
        wall_clock=lambda: now[0],
    ) as authority:
        leader = authority.open_leader(
            authority.acquire_leader(
                owner_id="owner",
                hostname="syncer-host",
                pid=1,
                pbs_job_id="100.opbs",
            )
        )
        _admit_allocation_learner(leader)
        launch = _authorize_local(leader, _termination_receipt())
        now[0] = 131.0

        with pytest.raises(MembershipFenceError, match="does not match"):
            leader.admit_incarnation(
                command_id="expired-local-admission",
                instance_id="instance-2",
                placement_id="placement-1",
                stream_id=0,
                launch_request_id=str(launch["request_id"]),
                replace_instance_id="instance-1",
                replacement_reason="authorized_replacement",
                admission_token_sha256="b" * 64,
                hostname="host",
                pid=20,
                pbs_job_id="100.opbs",
            )

        assert authority.read.instances()[0]["status"] == "expired"
        assert _allocation_local_launch(authority)["state"] == "submitted"


@pytest.mark.parametrize(
    ("receipt_changes", "message"),
    (
        ({"run_id": "other-run"}, "another run"),
        ({"descriptor_sha256": "e" * 64}, "descriptor identity"),
        ({"pbs_job_id": "101.opbs"}, "authority-owning allocation"),
        ({"hostname": "other-host"}, "pre-registered rank wrapper"),
        ({"wrapper_pid": 501}, "pre-registered rank wrapper"),
        ({"wrapper_capability": "e" * 64}, "pre-registered rank wrapper"),
        ({"child_pid": 11}, "admitted Learner"),
        ({"stream_id": 1}, "admitted Learner"),
        ({"instance_id": "instance-other"}, "admitted Learner"),
        ({"signal_observed_at": 60.0, "signal_requested_at": 59.0}, "stale"),
        ({"signal_observed_at": 103.0, "signal_requested_at": 102.0}, "future"),
    ),
)
def test_allocation_local_receipt_identity_mismatches_fail_without_mutation(
    tmp_path: Path,
    receipt_changes: dict[str, object],
    message: str,
) -> None:
    """Forged, stale, or mismatched local evidence cannot expire an admitted owner."""

    with _authority(tmp_path) as authority:
        leader = authority.open_leader(
            authority.acquire_leader(
                owner_id="owner",
                hostname="syncer-host",
                pid=1,
                pbs_job_id="100.opbs",
            )
        )
        _admit_allocation_learner(leader)
        receipt = _termination_receipt(**receipt_changes)

        with pytest.raises(MembershipFenceError, match=message):
            leader.authorize_allocation_local_replacement(
                command_id=f"authorize-{receipt.content_sha256}",
                receipt=receipt,
                expected_descriptor_sha256="d" * 64,
                expected_wrapper_hostname="host",
                expected_wrapper_pid=500,
                expected_wrapper_capability_sha256=hashlib.sha256(
                    ("f" * 64).encode("utf-8")
                ).hexdigest(),
                authorization_ttl_seconds=30.0,
            )

        assert authority.read.instances()[0]["status"] == "admitted"
        assert [row["role"] for row in authority.read.launch_requests()] == ["bootstrap"]


def test_allocation_local_receipt_digest_duplicate_and_pbs_suffix_fail_closed(
    tmp_path: Path,
) -> None:
    """Receipt digests are strict, one-use, and bind the full allocation PBS identity."""

    with pytest.raises(ValueError, match="actor_role must be learner"):
        _termination_receipt(actor_role="syncer")
    with pytest.raises(ValueError, match="requires SIGKILL"):
        _termination_receipt(termination_signal=15)
    payload = _termination_receipt().as_dict()
    payload["content_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="digest mismatch"):
        AllocationLocalTerminationReceipt.from_dict(payload)

    with _authority(tmp_path) as authority:
        leader = authority.open_leader(
            authority.acquire_leader(
                owner_id="owner",
                hostname="syncer-host",
                pid=1,
                pbs_job_id="100.opbs",
            )
        )
        _admit_allocation_learner(leader)
        receipt = _termination_receipt()
        command_id = f"authorize-{receipt.content_sha256}"
        first = leader.authorize_allocation_local_replacement(
            command_id=command_id,
            receipt=receipt,
            expected_descriptor_sha256="d" * 64,
            expected_wrapper_hostname="host",
            expected_wrapper_pid=500,
            expected_wrapper_capability_sha256=hashlib.sha256(
                ("f" * 64).encode("utf-8")
            ).hexdigest(),
            authorization_ttl_seconds=30.0,
        )
        replay = leader.authorize_allocation_local_replacement(
            command_id=command_id,
            receipt=receipt,
            expected_descriptor_sha256="d" * 64,
            expected_wrapper_hostname="host",
            expected_wrapper_pid=500,
            expected_wrapper_capability_sha256=hashlib.sha256(
                ("f" * 64).encode("utf-8")
            ).hexdigest(),
            authorization_ttl_seconds=30.0,
        )
        assert replay == first
        with pytest.raises(RuntimeError, match="PBS scheduler launch"):
            leader.transition_launch_request(
                command_id="scheduler-cannot-own-local-launch",
                request_id=str(first["request_id"]),
                expected_state="submitted",
                state="started",
                pbs_job_id="100.opbs",
                scheduler_state="running",
                evidence_source="qstat",
            )
        with pytest.raises(MembershipFenceError, match="already consumed"):
            leader.authorize_allocation_local_replacement(
                command_id="different-command",
                receipt=receipt,
                expected_descriptor_sha256="d" * 64,
                expected_wrapper_hostname="host",
                expected_wrapper_pid=500,
                expected_wrapper_capability_sha256=hashlib.sha256(
                    ("f" * 64).encode("utf-8")
                ).hexdigest(),
                authorization_ttl_seconds=30.0,
            )
        second_receipt = _termination_receipt(
            signal_requested_at=100.0,
            signal_observed_at=101.0,
        )
        with pytest.raises(MembershipFenceError, match="admitted Learner"):
            leader.authorize_allocation_local_replacement(
                command_id=f"authorize-{second_receipt.content_sha256}",
                receipt=second_receipt,
                expected_descriptor_sha256="d" * 64,
                expected_wrapper_hostname="host",
                expected_wrapper_pid=500,
                expected_wrapper_capability_sha256=hashlib.sha256(
                    ("f" * 64).encode("utf-8")
                ).hexdigest(),
                authorization_ttl_seconds=30.0,
            )
        with pytest.raises(MembershipFenceError, match="does not match"):
            leader.admit_incarnation(
                command_id="wrong-local-host",
                instance_id="instance-host",
                placement_id="placement-1",
                stream_id=0,
                launch_request_id=str(first["request_id"]),
                replace_instance_id="instance-1",
                replacement_reason="authorized_replacement",
                admission_token_sha256="b" * 64,
                hostname="other-host",
                pid=20,
                pbs_job_id="100.opbs",
            )
        with pytest.raises(MembershipFenceError, match="does not match"):
            leader.admit_incarnation(
                command_id="wrong-local-placement",
                instance_id="instance-placement",
                placement_id="placement-2",
                stream_id=0,
                launch_request_id=str(first["request_id"]),
                replace_instance_id="instance-1",
                replacement_reason="authorized_replacement",
                admission_token_sha256="b" * 64,
                hostname="host",
                pid=20,
                pbs_job_id="100.opbs",
            )
        with pytest.raises(MembershipFenceError, match="does not match"):
            leader.admit_incarnation(
                command_id="wrong-pbs-suffix",
                instance_id="instance-2",
                placement_id="placement-1",
                stream_id=0,
                launch_request_id=str(first["request_id"]),
                replace_instance_id="instance-1",
                replacement_reason="authorized_replacement",
                admission_token_sha256="b" * 64,
                hostname="host",
                pid=20,
                pbs_job_id="100.other",
            )


def test_admission_requires_one_explicit_authorization_source(tmp_path: Path) -> None:
    """The final writer rejects implicit or ambiguous admission authorization."""

    with _authority(tmp_path) as authority:
        leader = authority.open_leader(
            authority.acquire_leader(owner_id="owner", hostname="host", pid=1)
        )
        leader.initialize_membership(command_id="initialize-membership")
        common = {
            "instance_id": "instance-1",
            "placement_id": "placement-1",
            "stream_id": 0,
            "admission_token_sha256": "a" * 64,
            "hostname": "host",
            "pid": 1,
        }

        with pytest.raises(ValueError, match="exactly one bootstrap slot or launch request ID"):
            leader.admit_incarnation(command_id="implicit", **common)
        with pytest.raises(ValueError, match="exactly one bootstrap slot or launch request ID"):
            leader.admit_incarnation(
                command_id="ambiguous",
                bootstrap_slot=0,
                launch_request_id="launch-1",
                **common,
            )

        assert authority.read.instances() == ()


def test_stream_cannot_hold_two_unreleased_launch_reservations(tmp_path: Path) -> None:
    """A stream can reserve capacity for only one outstanding authorized launch."""

    with _authority(tmp_path) as authority:
        leader = authority.open_leader(
            authority.acquire_leader(owner_id="owner", hostname="host", pid=1)
        )
        leader.initialize_membership(command_id="initialize-membership")
        for sequence in (1, 2):
            leader.record_capacity_observation(
                command_id=f"observe-{sequence}",
                observation_key=f"capacity-{sequence}",
                global_version=0,
                eligible_contributors=0,
                selected_contributors=0,
                productive_instances=0,
                reserved_launch_capacity=sequence - 1,
                desired_contributors=1,
                action="low",
                retention_count=4,
            )
        leader.plan_launch_request(
            command_id="plan-1",
            request_id="launch-1",
            observation_key="capacity-1",
            stream_id=0,
            replace_instance_id=None,
            reason="low capacity",
            expires_at=200.0,
            max_pending_requests=2,
            max_total_requests=2,
        )

        with pytest.raises(MembershipFenceError, match="already has a launch reservation"):
            leader.plan_launch_request(
                command_id="plan-2",
                request_id="launch-2",
                observation_key="capacity-2",
                stream_id=0,
                replace_instance_id=None,
                reason="same stream is still reserved",
                expires_at=200.0,
                max_pending_requests=2,
                max_total_requests=2,
            )


def test_launch_capacity_observation_survives_hot_history_retention(tmp_path: Path) -> None:
    """A launch keeps its causal capacity observation after later windows are pruned."""

    with _authority(tmp_path) as authority:
        leader = authority.open_leader(
            authority.acquire_leader(owner_id="owner", hostname="host", pid=1)
        )
        leader.initialize_membership(command_id="initialize-membership")
        leader.record_capacity_observation(
            command_id="observe-launch",
            observation_key="capacity-launch",
            global_version=0,
            eligible_contributors=0,
            selected_contributors=0,
            productive_instances=0,
            reserved_launch_capacity=0,
            desired_contributors=1,
            action="low",
            retention_count=1,
        )
        leader.plan_launch_request(
            command_id="plan-launch",
            request_id="launch-1",
            observation_key="capacity-launch",
            stream_id=0,
            replace_instance_id=None,
            reason="low capacity",
            expires_at=200.0,
            max_pending_requests=1,
            max_total_requests=1,
        )
        for sequence in range(2, 5):
            leader.record_capacity_observation(
                command_id=f"observe-{sequence}",
                observation_key=f"capacity-{sequence}",
                global_version=0,
                eligible_contributors=0,
                selected_contributors=0,
                productive_instances=0,
                reserved_launch_capacity=1,
                desired_contributors=1,
                action="sufficient",
                retention_count=1,
            )

        assert {row["observation_key"] for row in authority.read.capacity_observations()} == {
            "capacity-launch",
            "capacity-4",
        }
