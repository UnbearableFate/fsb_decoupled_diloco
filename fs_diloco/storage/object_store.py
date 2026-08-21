"""Identity-bound point-of-use reads for immutable artifacts."""

from __future__ import annotations

import errno
import hashlib
import json
import os
import stat
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import torch
from safetensors import SafetensorError
from safetensors.torch import load

from ..protocol.authority import ReadResult, ReadStatus
from .tensor_identity import tensor_content_sha256


_TRANSIENT_ERRNOS = {
    errno.EAGAIN,
    errno.EBUSY,
    errno.EINTR,
    errno.EIO,
    errno.ESTALE,
    errno.ETIMEDOUT,
}


class ArtifactIdentityError(ValueError):
    """Report that an artifact no longer matches its authority-owned identity."""


@dataclass(frozen=True)
class VerifiedArtifact:
    relative_path: str
    size_bytes: int
    sha256: str
    theta_sha256: str
    device: int
    inode: int


def resolve_run_relative_path(run_root: str | Path, relative_path: str) -> Path:
    """Resolve one canonical artifact path without following parent symlinks."""

    root = Path(run_root).resolve(strict=True)
    pure = PurePosixPath(relative_path)
    if (
        pure.is_absolute()
        or not relative_path
        or str(pure) != relative_path
        or any(part in {"", ".", ".."} for part in pure.parts)
    ):
        raise ValueError("artifact path must be normalized and run-root-relative")
    current = root
    for component in pure.parts[:-1]:
        current = current / component
        metadata = current.lstat()
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode):
            raise ValueError("artifact parent must be a real directory, not a symlink")
    candidate = root.joinpath(*pure.parts)
    if candidate.parent.resolve(strict=True) != current.resolve(strict=True):
        raise ValueError("artifact parent escaped the canonical run root")
    if (
        root != candidate.parent.resolve(strict=True)
        and root not in candidate.parent.resolve(strict=True).parents
    ):
        raise ValueError("artifact path escaped the canonical run root")
    return candidate


def read_verified_artifact_bytes(
    run_root: str | Path,
    relative_path: str,
    *,
    expected_size: int,
    expected_sha256: str,
    chunk_size: int = 1024 * 1024,
) -> bytes:
    """Read exact authority-bound bytes once through a stable file descriptor."""

    if expected_size < 1:
        raise ValueError("expected artifact size must be positive")
    if len(expected_sha256) != 64 or any(
        character not in "0123456789abcdef" for character in expected_sha256
    ):
        raise ValueError("expected artifact SHA-256 must be a lowercase digest")
    path = resolve_run_relative_path(run_root, relative_path)
    before = path.lstat()
    if stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(before.st_mode):
        raise ArtifactIdentityError("artifact must be a regular non-symlink file")
    descriptor = os.open(
        path,
        os.O_RDONLY
        | getattr(os, "O_CLOEXEC", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0),
    )
    try:
        opened = os.fstat(descriptor)
        if not stat.S_ISREG(opened.st_mode) or (before.st_dev, before.st_ino) != (
            opened.st_dev,
            opened.st_ino,
        ):
            raise ArtifactIdentityError("artifact identity changed during open")
        if opened.st_size != expected_size:
            raise ArtifactIdentityError(
                f"artifact size mismatch: expected {expected_size}, got {opened.st_size}"
            )
        digest = hashlib.sha256()
        payload = bytearray(opened.st_size)
        offset = 0
        while offset < opened.st_size:
            chunk = os.pread(
                descriptor,
                min(chunk_size, opened.st_size - offset),
                offset,
            )
            if not chunk:
                raise ArtifactIdentityError("artifact became truncated while it was read")
            payload[offset : offset + len(chunk)] = chunk
            digest.update(chunk)
            offset += len(chunk)
        final = os.fstat(descriptor)
        named = path.lstat()
        identity_before = (
            opened.st_dev,
            opened.st_ino,
            opened.st_size,
            opened.st_mtime_ns,
            opened.st_ctime_ns,
        )
        identity_after = (
            final.st_dev,
            final.st_ino,
            final.st_size,
            final.st_mtime_ns,
            final.st_ctime_ns,
        )
        if identity_before != identity_after or (named.st_dev, named.st_ino) != (
            final.st_dev,
            final.st_ino,
        ):
            raise ArtifactIdentityError("artifact identity changed while it was read")
        if digest.hexdigest() != expected_sha256:
            raise ArtifactIdentityError("artifact SHA-256 mismatch")
        return bytes(payload)
    finally:
        os.close(descriptor)


def decode_safetensors_bytes(payload: bytes) -> tuple[dict[str, torch.Tensor], dict[str, str]]:
    """Decode tensors and string metadata from one verified in-memory snapshot."""

    def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
        """Reject duplicate safetensors header keys during JSON decoding."""

        result: dict[str, object] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"safetensors header contains duplicate key: {key}")
            result[key] = value
        return result

    try:
        tensors = load(payload)
        header_size = int.from_bytes(payload[:8], byteorder="little", signed=False)
        header = json.loads(
            payload[8 : 8 + header_size],
            object_pairs_hook=unique_object,
        )
    except (SafetensorError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError("safetensors payload is malformed") from exc
    if not tensors or not isinstance(header, dict):
        raise ValueError("safetensors payload must contain tensors and an object header")
    raw_metadata = header.get("__metadata__", {})
    if not isinstance(raw_metadata, dict) or any(
        not isinstance(key, str) or not isinstance(value, str)
        for key, value in raw_metadata.items()
    ):
        raise ValueError("safetensors metadata is malformed")
    return tensors, dict(raw_metadata)


def verify_publication_artifact(
    run_root: str | Path,
    relative_path: str,
    *,
    expected_size: int,
    expected_sha256: str,
    expected_theta_sha256: str,
    theta_tensor_key: str | None,
    chunk_size: int = 1024 * 1024,
) -> ReadResult[VerifiedArtifact]:
    """Verify a checkpoint and its theta from one exact in-memory snapshot."""

    try:
        payload = read_verified_artifact_bytes(
            run_root,
            relative_path,
            expected_size=expected_size,
            expected_sha256=expected_sha256,
            chunk_size=chunk_size,
        )
        tensors, metadata = decode_safetensors_bytes(payload)
        theta_sha256 = metadata.get("fs_diloco_theta_sha256")
        keys = tuple(tensors)
        if theta_tensor_key is None:
            try:
                tensor_order = json.loads(metadata["fs_diloco_theta_order"])
            except (KeyError, TypeError, json.JSONDecodeError) as exc:
                raise ValueError("weight artifact lacks valid theta order metadata") from exc
            if (
                not isinstance(tensor_order, list)
                or not tensor_order
                or any(not isinstance(item, str) for item in tensor_order)
                or len(set(tensor_order)) != len(tensor_order)
                or set(tensor_order) != set(keys)
            ):
                raise ValueError("weight artifact theta order does not match tensor keys")
            actual_theta = torch.cat([tensors[item].reshape(-1) for item in tensor_order])
        else:
            if theta_tensor_key not in tensors:
                return ReadResult(
                    ReadStatus.MALFORMED,
                    diagnostic=f"publication artifact lacks {theta_tensor_key!r}",
                )
            actual_theta = tensors[theta_tensor_key]
        actual_theta_sha256 = tensor_content_sha256(actual_theta)
        if theta_sha256 != expected_theta_sha256:
            return ReadResult(
                ReadStatus.IDENTITY_MISMATCH,
                diagnostic="publication artifact theta identity mismatch",
                fingerprint=theta_sha256,
            )
        if actual_theta_sha256 != expected_theta_sha256:
            return ReadResult(
                ReadStatus.IDENTITY_MISMATCH,
                diagnostic="publication artifact theta tensor digest mismatch",
                fingerprint=actual_theta_sha256,
            )
        path = resolve_run_relative_path(run_root, relative_path)
        final = path.lstat()
        if stat.S_ISLNK(final.st_mode) or not stat.S_ISREG(final.st_mode):
            raise ArtifactIdentityError("publication artifact identity changed after reading")
    except FileNotFoundError as exc:
        return ReadResult(ReadStatus.NOT_FOUND, diagnostic=str(exc))
    except ArtifactIdentityError as exc:
        return ReadResult(ReadStatus.IDENTITY_MISMATCH, diagnostic=str(exc))
    except OSError as exc:
        if exc.errno in _TRANSIENT_ERRNOS:
            return ReadResult(ReadStatus.TRANSIENT_IO, diagnostic=str(exc))
        return ReadResult(ReadStatus.MALFORMED, diagnostic=str(exc))
    except ValueError as exc:
        return ReadResult(ReadStatus.MALFORMED, diagnostic=str(exc))
    return ReadResult(
        ReadStatus.OK,
        value=VerifiedArtifact(
            relative_path=relative_path,
            size_bytes=expected_size,
            sha256=expected_sha256,
            theta_sha256=expected_theta_sha256,
            device=int(final.st_dev),
            inode=int(final.st_ino),
        ),
        fingerprint=expected_sha256,
    )


def tensor_schema_sha256(schema: list[dict[str, object]]) -> str:
    """Return the canonical digest for one safetensors tensor schema."""

    encoded = json.dumps(schema, sort_keys=True, separators=(",", ":"), allow_nan=False).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()
