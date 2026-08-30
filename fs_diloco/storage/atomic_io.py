"""Atomic filesystem helpers.

All publications use write-to-temp-then-rename in the target directory. This is
the only operation learners and the syncer rely on for shared-state visibility.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ImmutablePublication:
    path: Path
    size_bytes: int
    sha256: str
    created: bool


@dataclass(frozen=True)
class CreateOnlyPublication:
    """Describe a digest-free create-no-replace publication."""

    path: Path  # Published pathname.
    size_bytes: int  # Exact serialized byte count.


def _immutable_publication_boundary(_name: str) -> None:
    """No-op seam used for deterministic crash-prefix tests."""


def _fsync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def fsync_directory(path: str | Path) -> None:
    """Persist directory-entry changes for a previously created directory."""

    _fsync_directory(Path(path))


def ensure_dir(path: str | Path) -> Path:
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def atomic_write_bytes(path: str | Path, data: bytes, mode: int = 0o644) -> Path:
    path = Path(path)
    ensure_dir(path.parent)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, path)
        _fsync_directory(path.parent)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        finally:
            raise
    return path


def atomic_write_text(path: str | Path, text: str, mode: int = 0o644) -> Path:
    return atomic_write_bytes(path, text.encode("utf-8"), mode=mode)


def atomic_write_json(path: str | Path, payload: dict[str, Any], mode: int = 0o644) -> Path:
    text = json.dumps(payload, sort_keys=True, indent=2) + "\n"
    return atomic_write_text(path, text, mode=mode)


def publish_create_only_bytes(
    path: str | Path,
    data: bytes,
    *,
    mode: int = 0o444,
    validate_temporary: Callable[[Path], None] | None = None,
) -> CreateOnlyPublication:
    """Validate and publish bytes at a unique pathname without content digests."""

    if mode & 0o222:
        raise ValueError("create-only publication mode must not contain write bits")
    target = Path(path)
    ensure_dir(target.parent)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".create-only", dir=target.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fchmod(handle.fileno(), mode)
            os.fsync(handle.fileno())
        if validate_temporary is not None:
            validate_temporary(temporary)
        os.link(temporary, target, follow_symlinks=False)
        _fsync_directory(target.parent)
        return CreateOnlyPublication(target, len(data))
    finally:
        temporary.unlink(missing_ok=True)


def publish_immutable_bytes(
    path: str | Path,
    data: bytes,
    *,
    mode: int = 0o444,
    chunk_size: int = 1024 * 1024,
    known_sha256: str | None = None,
) -> ImmutablePublication:
    """Publish a same-directory immutable object without ever replacing its name.

    An exact existing object is an idempotent replay.  Any different object at
    the destination is an identity collision and fails closed. The immutable
    input is hashed in memory while the temporary file is written only once.
    Authority workflows may reuse a digest already computed from the same
    immutable ``bytes`` object before preparing its publication intent.
    """

    if mode & 0o222:
        raise ValueError("immutable publication mode must not contain write bits")
    size = len(data)
    if known_sha256 is not None and (
        len(known_sha256) != 64
        or any(character not in "0123456789abcdef" for character in known_sha256)
    ):
        raise ValueError("known_sha256 must be a lowercase SHA-256 digest")
    digest = known_sha256 or hashlib.sha256(data).hexdigest()
    target = Path(path)
    ensure_dir(target.parent)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".immutable", dir=target.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, mode)
        _immutable_publication_boundary("temporary_fsync")
        try:
            os.link(temporary, target, follow_symlinks=False)
        except FileExistsError:
            existing_fd = os.open(
                target,
                os.O_RDONLY
                | getattr(os, "O_CLOEXEC", 0)
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_NONBLOCK", 0),
            )
            try:
                metadata = os.fstat(existing_fd)
                if (
                    not stat.S_ISREG(metadata.st_mode)
                    or metadata.st_size != size
                    or metadata.st_mode & 0o222
                ):
                    raise FileExistsError(f"immutable target collision: {target}")
                existing_digest = hashlib.sha256()
                offset = 0
                while offset < size:
                    chunk = os.pread(existing_fd, min(chunk_size, size - offset), offset)
                    if not chunk:
                        raise FileExistsError(f"immutable target collision: {target}")
                    existing_digest.update(chunk)
                    offset += len(chunk)
                named = target.lstat()
                final = os.fstat(existing_fd)
                if existing_digest.hexdigest() != digest or (named.st_dev, named.st_ino) != (
                    final.st_dev,
                    final.st_ino,
                ):
                    raise FileExistsError(f"immutable target collision: {target}")
            finally:
                os.close(existing_fd)
            return ImmutablePublication(target, size, digest, False)
        _immutable_publication_boundary("create")
        _fsync_directory(target.parent)
        return ImmutablePublication(target, size, digest, True)
    finally:
        temporary.unlink(missing_ok=True)


def read_json(path: str | Path) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def safe_read_json(path: str | Path) -> dict[str, Any] | None:
    try:
        return read_json(path)
    except (OSError, json.JSONDecodeError):
        return None


def sha256_file(path: str | Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def file_size(path: str | Path) -> int:
    return Path(path).stat().st_size
