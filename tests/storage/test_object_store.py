"""Validate single-pass identity-bound artifact reads."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

from fs_diloco.storage import object_store
from fs_diloco.storage.object_store import ArtifactIdentityError, read_verified_artifact_bytes


def _publish_artifact(tmp_path: Path, content: bytes = b"accepted") -> tuple[str, Path]:
    """Create one regular artifact and return its run-relative identity."""

    relative_path = "objects/artifact.bin"
    path = tmp_path / relative_path
    path.parent.mkdir(parents=True)
    path.write_bytes(content)
    return relative_path, path


def test_verified_reader_hashes_each_extent_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A verified snapshot must require exactly one sequential artifact pass."""

    content = b"accepted"
    relative_path, _path = _publish_artifact(tmp_path, content)
    real_pread = object_store.os.pread
    offsets: list[int] = []

    def record_pread(descriptor: int, size: int, offset: int) -> bytes:
        """Record each extent while preserving the production read."""

        offsets.append(offset)
        return real_pread(descriptor, size, offset)

    monkeypatch.setattr(object_store.os, "pread", record_pread)
    result = read_verified_artifact_bytes(
        tmp_path,
        relative_path,
        expected_size=len(content),
        expected_sha256=hashlib.sha256(content).hexdigest(),
        chunk_size=3,
    )

    assert result == content
    assert offsets == [0, 3, 6]


def test_verified_reader_rejects_symlinks_and_digest_mismatches(tmp_path: Path) -> None:
    """Authority-bound reads must not follow aliases or return unexpected bytes."""

    content = b"accepted"
    relative_path = "objects/artifact.bin"
    path = tmp_path / relative_path
    path.parent.mkdir(parents=True)
    outside = tmp_path / "outside.bin"
    outside.write_bytes(content)
    path.symlink_to(outside)

    with pytest.raises(ArtifactIdentityError, match="non-symlink"):
        read_verified_artifact_bytes(
            tmp_path,
            relative_path,
            expected_size=len(content),
            expected_sha256=hashlib.sha256(content).hexdigest(),
        )

    path.unlink()
    path.write_bytes(b"rejected")
    with pytest.raises(ArtifactIdentityError, match="SHA-256 mismatch"):
        read_verified_artifact_bytes(
            tmp_path,
            relative_path,
            expected_size=len(b"rejected"),
            expected_sha256=hashlib.sha256(content).hexdigest(),
        )


def test_verified_reader_rejects_name_replacement_during_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A verified snapshot must remain bound to its original directory entry."""

    content = b"accepted"
    relative_path, path = _publish_artifact(tmp_path, content)
    replacement = path.with_name("replacement.bin")
    replacement.write_bytes(content)
    real_pread = object_store.os.pread
    replaced = False

    def replace_after_pread(descriptor: int, size: int, offset: int) -> bytes:
        """Swap the artifact name immediately after the first extent read."""

        nonlocal replaced
        chunk = real_pread(descriptor, size, offset)
        if not replaced:
            replacement.replace(path)
            replaced = True
        return chunk

    monkeypatch.setattr(object_store.os, "pread", replace_after_pread)
    with pytest.raises(ArtifactIdentityError, match="identity changed"):
        read_verified_artifact_bytes(
            tmp_path,
            relative_path,
            expected_size=len(content),
            expected_sha256=hashlib.sha256(content).hexdigest(),
        )


def test_verified_reader_rejects_same_inode_mutation_before_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The expected digest must reject changed bytes even when the inode is reused."""

    content = b"accepted"
    relative_path, path = _publish_artifact(tmp_path, content)
    real_pread = object_store.os.pread
    mutated = False

    def mutate_before_pread(descriptor: int, size: int, offset: int) -> bytes:
        """Modify the opened inode before its first extent is captured."""

        nonlocal mutated
        if not mutated:
            path.write_bytes(b"rejected")
            mutated = True
        return real_pread(descriptor, size, offset)

    monkeypatch.setattr(object_store.os, "pread", mutate_before_pread)
    with pytest.raises(ArtifactIdentityError):
        read_verified_artifact_bytes(
            tmp_path,
            relative_path,
            expected_size=len(content),
            expected_sha256=hashlib.sha256(content).hexdigest(),
        )


def test_regular_file_to_fifo_race_is_nonblocking_and_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nonblocking open must reject a regular-name replacement with a FIFO."""

    content = b"accepted"
    relative_path, path = _publish_artifact(tmp_path, content)
    real_open = os.open

    def replace_with_fifo(target: str | os.PathLike[str], flags: int) -> int:
        """Replace the checked file immediately before the production open."""

        path.unlink()
        os.mkfifo(path)
        return real_open(target, flags)

    monkeypatch.setattr(object_store.os, "open", replace_with_fifo)
    with pytest.raises(ArtifactIdentityError, match="identity changed"):
        read_verified_artifact_bytes(
            tmp_path,
            relative_path,
            expected_size=len(content),
            expected_sha256=hashlib.sha256(content).hexdigest(),
        )
