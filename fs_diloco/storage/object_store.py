"""Identity-bound point-of-use reads for immutable artifacts."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path, PurePosixPath


class ArtifactIdentityError(ValueError):
    """Report that an artifact no longer matches its authority-owned identity."""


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


def verify_artifact_path(
    run_root: str | Path,
    relative_path: str,
    *,
    expected_size: int,
    expected_sha256: str,
    chunk_size: int = 1024 * 1024,
) -> Path:
    """Verify one immutable artifact without retaining a second in-memory byte copy."""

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
        offset = 0
        while offset < opened.st_size:
            chunk = os.pread(descriptor, min(chunk_size, opened.st_size - offset), offset)
            if not chunk:
                raise ArtifactIdentityError("artifact became truncated while it was read")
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
    finally:
        os.close(descriptor)
    return path


def tensor_schema_sha256(schema: list[dict[str, object]]) -> str:
    """Return the canonical digest for one safetensors tensor schema."""

    encoded = json.dumps(schema, sort_keys=True, separators=(",", ":"), allow_nan=False).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()
