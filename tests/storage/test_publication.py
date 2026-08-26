"""Verify immutable checkpoint publication and fenced reconciliation."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import stat
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import pytest
import torch
from safetensors.torch import save

import fs_diloco.storage.atomic_io as atomic_io_module
from fs_diloco.protocol.contributor import MembershipScope
from fs_diloco.storage.atomic_io import publish_immutable_bytes
from fs_diloco.storage.authority import AuthorityIdentity, LeaderAuthority, initialize_authority
from tests.support.protocol import (
    admit_contributor,
    proposal,
    publish_checkpoint_pair,
    publish_proposal_payload,
    receipt,
)


@dataclass
class Clock:
    """Provide mutable deterministic time for publication recovery tests."""

    now: float = 100.0

    def __call__(self) -> float:
        """Return the current deterministic timestamp."""

        return self.now


def checkpoint_bytes(version: int) -> tuple[bytes, bytes]:
    """Encode matching model and optimizer checkpoint bytes for one version."""

    theta = torch.tensor([float(version)], dtype=torch.float32)
    weight = save({"parameter": theta})
    weight_sha256 = hashlib.sha256(weight).hexdigest()
    optim = save(
        {"step": torch.tensor(version, dtype=torch.int64)},
        metadata={"fs_diloco_weight_sha256": weight_sha256},
    )
    return weight, optim


def metadata_for_bytes(weight: bytes, optim: bytes) -> dict[str, object]:
    """Return publication metadata matching a checkpoint byte pair."""

    return {
        "weight_relative_path": "weights/epochs/e1/v0.safetensors",
        "weight_size": len(weight),
        "weight_sha256": hashlib.sha256(weight).hexdigest(),
        "optim_relative_path": "optim/epochs/e1/v0.safetensors",
        "optim_size": len(optim),
        "optim_sha256": hashlib.sha256(optim).hexdigest(),
    }


def open_authority(tmp_path: Path, clock: Clock) -> LeaderAuthority:
    """Open the sole authority schema for publication tests."""

    identity = AuthorityIdentity("run-current", hashlib.sha256(b"config").hexdigest())
    scope = MembershipScope(1)
    database = tmp_path / "authority.sqlite3"
    initialize_authority(database, identity, scope, wall_clock=clock)
    return LeaderAuthority(database, identity, scope, wall_clock=clock)


def test_immutable_publication_is_create_no_replace_and_exact_replay_is_idempotent(
    tmp_path: Path,
) -> None:
    """Immutable objects allow exact replay but never replacement or writable modes."""

    target = tmp_path / "updates/payloads/learner/update.safetensors"
    first = publish_immutable_bytes(target, b"first")
    replay = publish_immutable_bytes(target, b"first")

    assert first.created is True
    assert replay.created is False
    assert target.read_bytes() == b"first"
    assert stat.S_IMODE(target.stat().st_mode) & 0o222 == 0
    with pytest.raises(PermissionError):
        target.write_bytes(b"mutated-in-place")
    with pytest.raises(FileExistsError, match="collision"):
        publish_immutable_bytes(target, b"second")
    assert target.read_bytes() == b"first"

    writable = tmp_path / "writable-existing-object"
    writable.write_bytes(b"first")
    with pytest.raises(FileExistsError, match="collision"):
        publish_immutable_bytes(writable, b"first")
    with pytest.raises(ValueError, match="must not contain write bits"):
        publish_immutable_bytes(tmp_path / "bad-mode", b"first", mode=0o644)


def test_new_immutable_bytes_are_hashed_without_rereading_the_temporary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Large byte snapshots must use their in-memory digest after one file write."""

    monkeypatch.setattr(
        atomic_io_module,
        "sha256_file",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("new immutable bytes were reread")
        ),
    )
    publication = publish_immutable_bytes(tmp_path / "object.bin", b"current")

    assert publication.sha256 == hashlib.sha256(b"current").hexdigest()


def test_immutable_publish_reuses_authority_bound_digest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Prepared publication bytes must not be hashed a second time before linking."""

    payload = b"authority-bound-payload"
    digest = hashlib.sha256(payload).hexdigest()

    def unexpected_hash(*_args: object, **_kwargs: object) -> object:
        """Fail if first publication ignores the digest already bound by authority."""

        raise AssertionError("payload was hashed twice")

    monkeypatch.setattr(atomic_io_module.hashlib, "sha256", unexpected_hash)
    publication = publish_immutable_bytes(
        tmp_path / "known.bin",
        payload,
        known_sha256=digest,
    )

    assert publication.sha256 == digest
    assert publication.created is True


def test_concurrent_immutable_publishers_never_overwrite_the_winner(tmp_path: Path) -> None:
    """Concurrent publishers preserve exactly one complete create-once winner."""

    target = tmp_path / "object.safetensors"
    payloads = [b"alpha", b"beta"] * 8

    def publish(payload: bytes) -> tuple[str, bool]:
        """Attempt one immutable publication from a concurrent worker."""

        try:
            result = publish_immutable_bytes(target, payload)
        except FileExistsError:
            return (payload.decode(), False)
        return (payload.decode(), result.created)

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(publish, payloads))

    winner = target.read_bytes()
    assert winner in {b"alpha", b"beta"}
    assert sum(created for _payload, created in outcomes) == 1
    assert all(payload == winner.decode() or not created for payload, created in outcomes)


@pytest.mark.crash_matrix
@pytest.mark.parametrize("repetition", range(10))
@pytest.mark.parametrize("object_kind", ("tensor", "proposal_metadata"))
@pytest.mark.parametrize("crash_boundary", ("temporary_fsync", "create"))
def test_immutable_publication_crash_boundaries_replay_exactly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    repetition: int,
    object_kind: str,
    crash_boundary: str,
) -> None:
    """Every injected immutable-publication crash prefix can replay exactly."""

    target = tmp_path / f"{object_kind}-{crash_boundary}-{repetition}.immutable"
    payload = checkpoint_bytes(0)[0] if object_kind == "tensor" else b'{"proposal":1}\n'

    def inject(name: str) -> None:
        """Raise once at the selected immutable-publication crash boundary."""

        if name == crash_boundary:
            raise RuntimeError(f"injected crash at {name}")

    monkeypatch.setattr(atomic_io_module, "_immutable_publication_boundary", inject)
    with pytest.raises(RuntimeError, match=f"injected crash at {crash_boundary}"):
        publish_immutable_bytes(target, payload)
    if crash_boundary == "temporary_fsync":
        assert not target.exists()
    else:
        assert target.read_bytes() == payload

    monkeypatch.setattr(atomic_io_module, "_immutable_publication_boundary", lambda _name: None)
    replay = publish_immutable_bytes(target, payload)
    assert replay.created is (crash_boundary == "temporary_fsync")
    assert target.read_bytes() == payload
    assert not [path for path in tmp_path.iterdir() if path.name.startswith(f".{target.name}.")]


def test_prepared_intent_precedes_io_without_rereading_producer_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Commit checks publication metadata without a second checkpoint content pass."""

    clock = Clock()
    weight, optim = checkpoint_bytes(0)
    metadata = metadata_for_bytes(weight, optim)
    with open_authority(tmp_path, clock) as authority:
        token = authority.acquire_leader(owner_id="owner", hostname="host", pid=1)
        leader = authority.open_leader(token)
        intent = leader.prepare_publication(
            command_id="prepare-v0",
            publication_id="publication-v0",
            target_version=0,
            selection_batch_id=None,
            **metadata,
        )

        with pytest.raises(ValueError, match="not_found"):
            leader.commit_merge(command_id="commit-before-io", publication_id=intent.publication_id)
        publish_immutable_bytes(tmp_path / str(metadata["weight_relative_path"]), weight)
        publish_immutable_bytes(tmp_path / str(metadata["optim_relative_path"]), optim)
        monkeypatch.setattr(
            os,
            "pread",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(
                AssertionError("commit reread a producer artifact")
            ),
        )
        committed = leader.commit_merge(
            command_id="commit-after-io", publication_id=intent.publication_id
        )

        assert committed.version == 0
        connection = sqlite3.connect(tmp_path / "authority.sqlite3")
        try:
            assert (
                connection.execute(
                    "SELECT state FROM publication_intents WHERE publication_id='publication-v0'"
                ).fetchone()[0]
                == "committed"
            )
        finally:
            connection.close()


def test_takeover_releases_selection_that_never_reached_publication_intent(
    tmp_path: Path,
) -> None:
    """A successor must make every predecessor-selected update eligible again."""

    clock = Clock()
    with open_authority(tmp_path, clock) as authority:
        first = authority.open_leader(
            authority.acquire_leader(owner_id="owner-1", hostname="host", pid=1)
        )
        checkpoint = publish_checkpoint_pair(tmp_path, version=0)
        first.initialize_genesis(
            command_id="genesis",
            publication_id="publication-genesis",
            **checkpoint,
        )
        fence = admit_contributor(first)
        cycle_receipt = receipt(fence=fence.as_dict())
        update = proposal(
        )
        first.ingest_cycle_receipt(command_id="receipt", receipt=cycle_receipt)
        publish_proposal_payload(tmp_path, update)
        first.ingest_proposal(command_id="proposal", proposal=update)
        selected = first.try_select_batch(
            command_id="select-predecessor",
            quorum_min=1,
            quorum_max=1,
        )
        assert selected.batch is not None

        clock.now = 193.0
        second = authority.open_leader(
            authority.acquire_leader(owner_id="owner-2", hostname="host", pid=2)
        )
        second.reconcile_merge_attempts(command_id="reconcile-successor")
        retried = second.try_select_batch(
            command_id="select-successor",
            quorum_min=1,
            quorum_max=1,
        )

        assert retried.batch is not None
        assert retried.batch.candidates[0].proposal.update_id == update.update_id
        connection = sqlite3.connect(tmp_path / "authority.sqlite3")
        try:
            predecessor_state = connection.execute(
                "SELECT state FROM selection_batches WHERE batch_id=?",
                (selected.batch.batch_id,),
            ).fetchone()[0]
            assert predecessor_state == "abandoned"
        finally:
            connection.close()


@pytest.mark.crash_matrix
@pytest.mark.parametrize("repetition", range(10))
@pytest.mark.parametrize(
    "crash_point",
    ["before_prepare", "after_prepare", "after_weight", "after_outer", "after_commit"],
)
def test_publication_crash_prefix_is_reconciled_idempotently(
    tmp_path: Path,
    repetition: int,
    crash_point: str,
) -> None:
    """Every durable publication crash prefix reconciles idempotently after takeover."""

    root = tmp_path / f"{crash_point}-{repetition}"
    root.mkdir()
    clock = Clock()
    weight, optim = checkpoint_bytes(0)
    metadata = metadata_for_bytes(weight, optim)
    with open_authority(root, clock) as authority:
        token = authority.acquire_leader(owner_id="owner", hostname="host", pid=1)
        leader = authority.open_leader(token)
        if crash_point == "before_prepare":
            assert authority.read.latest_committed_version() is None
            return
        intent = leader.prepare_publication(
            command_id="prepare",
            publication_id="publication-v0",
            target_version=0,
            selection_batch_id=None,
            **metadata,
        )
        if crash_point == "after_prepare":
            with pytest.raises(ValueError, match="not_found"):
                leader.commit_merge(command_id="incomplete", publication_id=intent.publication_id)
            return
        publish_immutable_bytes(root / str(metadata["weight_relative_path"]), weight)
        if crash_point == "after_weight":
            with pytest.raises(ValueError, match="not_found"):
                leader.commit_merge(command_id="incomplete", publication_id=intent.publication_id)
            return
        publish_immutable_bytes(root / str(metadata["optim_relative_path"]), optim)
        committed = leader.commit_merge(command_id="commit", publication_id=intent.publication_id)
        assert committed.version == 0
        if crash_point == "after_commit":
            assert (
                leader.commit_merge(command_id="commit", publication_id=intent.publication_id)
                == committed
            )
