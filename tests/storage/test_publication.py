"""Verify digest-free file-before-SQL authority publication boundaries."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from fs_diloco.storage.atomic_io import publish_create_only_bytes
from fs_diloco.storage.authority import AuthorityFenceError, SyncerAuthority


def test_create_only_publication_never_replays_or_replaces_a_uuid_attempt(
    tmp_path: Path,
) -> None:
    """A writer attempt name is unique, so any existing target is a collision."""

    target = tmp_path / "globals/e1/owner/g1/attempt.safetensors"
    publication = publish_create_only_bytes(target, b"first")

    assert publication.path.read_bytes() == b"first"
    with pytest.raises(FileExistsError):
        publish_create_only_bytes(target, b"first")
    with pytest.raises(FileExistsError):
        publish_create_only_bytes(target, b"different")
    assert target.read_bytes() == b"first"


def test_global_pointer_is_committed_only_after_attempt_files_exist(
    authority_database: Callable[..., Path], tmp_path: Path
) -> None:
    """Published files precede the sole conditional global pointer update."""

    database = authority_database()
    weight_relative_path = "globals/e1/owner/g1/attempt.safetensors"
    weights = tmp_path / weight_relative_path
    outer = Path(f"{weights}.outer")
    publish_create_only_bytes(weights, b"weights")
    publish_create_only_bytes(outer, b"outer")
    syncer = SyncerAuthority(database)
    lease = syncer.acquire_leadership(
        owner_id="owner",
        lease_duration_seconds=100.0,
        max_clock_skew_seconds=1.0,
        observed_at=20.0,
    )

    pointer = syncer.commit_normal_global(
        lease.fence,
        base_global_version=0,
        weight_relative_path=weight_relative_path,
        max_clock_skew_seconds=1.0,
        observed_at=21.0,
    )

    assert weights.is_file()
    assert outer.is_file()
    assert pointer.weight_relative_path == weight_relative_path
    syncer.close()


def test_failed_global_cas_leaves_unreferenced_attempt_for_fenced_cleanup(
    authority_database: Callable[..., Path], tmp_path: Path
) -> None:
    """A stale writer cannot alter SQL and must not infer deletion from uncertainty."""

    database = authority_database()
    attempt = tmp_path / "globals/e1/stale/g1/attempt.safetensors"
    publish_create_only_bytes(attempt, b"orphan")
    syncer = SyncerAuthority(database)
    lease = syncer.acquire_leadership(
        owner_id="owner",
        lease_duration_seconds=100.0,
        max_clock_skew_seconds=1.0,
        observed_at=20.0,
    )

    with pytest.raises(AuthorityFenceError):
        syncer.commit_normal_global(
            lease.fence,
            base_global_version=1,
            weight_relative_path="globals/e1/stale/g2/attempt.safetensors",
            max_clock_skew_seconds=1.0,
            observed_at=21.0,
        )

    assert attempt.read_bytes() == b"orphan"
    assert syncer.read_global_model().version == 0
    syncer.close()
