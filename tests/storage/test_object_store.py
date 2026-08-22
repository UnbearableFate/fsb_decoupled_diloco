"""Validate single-pass identity-bound artifact reads."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest
import torch
from safetensors.torch import save

from fs_diloco.storage import object_store
from fs_diloco.storage.object_store import (
    ArtifactIdentityError,
    read_verified_artifact_bytes,
    verify_publication_artifact,
)
from fs_diloco.storage.tensor_identity import tensor_content_sha256


def _publish_artifact(tmp_path: Path, content: bytes = b"accepted") -> tuple[str, Path]:
    """Create one regular artifact and return its run-relative identity."""

    relative_path = "objects/artifact.bin"
    path = tmp_path / relative_path
    path.parent.mkdir(parents=True)
    path.write_bytes(content)
    return relative_path, path


def test_tensor_content_digest_binds_dtype_shape_and_values() -> None:
    """Tensor identity must distinguish every serialized semantic component."""

    reference = torch.tensor([[1.0, 2.0]], dtype=torch.float32)
    variants = (
        reference,
        reference.to(torch.float64),
        reference.reshape(2, 1),
        torch.tensor([[1.0, 3.0]], dtype=torch.float32),
    )

    assert len({tensor_content_sha256(value) for value in variants}) == len(variants)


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


def test_publication_verifier_decodes_after_one_checkpoint_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Commit verification must decode its exact snapshot without rereading the file."""

    theta = torch.tensor([1.0, 2.0], dtype=torch.float32)
    theta_sha256 = tensor_content_sha256(theta)
    payload = save(
        {"parameter": theta},
        metadata={
            "fs_diloco_theta_sha256": theta_sha256,
            "fs_diloco_theta_order": '["parameter"]',
        },
    )
    relative_path, _path = _publish_artifact(tmp_path, payload)
    real_pread = object_store.os.pread
    bytes_read = 0

    def record_pread(descriptor: int, size: int, offset: int) -> bytes:
        """Measure bytes returned by the single stable-descriptor pass."""

        nonlocal bytes_read
        chunk = real_pread(descriptor, size, offset)
        bytes_read += len(chunk)
        return chunk

    monkeypatch.setattr(object_store.os, "pread", record_pread)
    result = verify_publication_artifact(
        tmp_path,
        relative_path,
        expected_size=len(payload),
        expected_sha256=hashlib.sha256(payload).hexdigest(),
        expected_theta_sha256=theta_sha256,
        verify_theta_contents=True,
    )

    assert result.value is not None
    assert bytes_read == len(payload)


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
