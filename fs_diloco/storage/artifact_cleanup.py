"""Safely remove actor-owned global and Learner artifacts without changing authority."""

from __future__ import annotations

import errno
import os
import re
import stat
from pathlib import Path
from typing import Any

from .authority import AuthoritySnapshot, GlobalModel
from .paths import RunPaths


_BASE_DIRECTORY = re.compile(r"g(?:0|[1-9][0-9]*)\Z")
_EPOCH_DIRECTORY = re.compile(r"e(?:0|[1-9][0-9]*)\Z")
_CREATE_ONLY_TEMPORARY = re.compile(r"\.[^.]+\.safetensors\.[^.]+\.create-only\Z")
_GLOBAL_ARTIFACT = re.compile(
    r"(?:[^/]+\.safetensors(?:\.outer)?|\.[^.]+\.safetensors(?:\.outer)?\.[^.]+\.create-only)\Z"
)


def cleanup_global_versions(
    paths: RunPaths,
    current_global: GlobalModel,
    telemetry: Any,
    *,
    keep_versions: int,
) -> tuple[str, ...]:
    """Delete artifact files older than the requested current-version window."""

    if isinstance(keep_versions, bool) or not isinstance(keep_versions, int):
        raise TypeError("keep_versions must be an integer")
    if keep_versions <= 0:
        raise ValueError("keep_versions must be positive")
    through_version = current_global.version - keep_versions
    if through_version < 0 or not paths.globals.is_dir() or paths.globals.is_symlink():
        return ()
    paths.resolve_relative(current_global.weight_relative_path)
    paths.resolve_relative(f"{current_global.weight_relative_path}.outer")
    removed: list[str] = []
    try:
        candidates = sorted(paths.globals.rglob("g*"), key=lambda path: path.as_posix())
    except OSError as exc:
        telemetry.event("global_version_cleanup_failed", path=str(paths.globals), error=str(exc))
        return ()
    for directory in candidates:
        relative_parts = directory.relative_to(paths.globals).parts
        canonical = (
            len(relative_parts) == 2
            and relative_parts[0] == "genesis"
            or len(relative_parts) == 3
            and _EPOCH_DIRECTORY.fullmatch(relative_parts[0]) is not None
        )
        match = _BASE_DIRECTORY.fullmatch(directory.name)
        if canonical and match is not None and int(directory.name[1:]) <= through_version:
            _cleanup_global_version_directory(directory, paths, removed, telemetry)
    return tuple(removed)


def _cleanup_global_version_directory(
    directory: Path,
    paths: RunPaths,
    removed: list[str],
    telemetry: Any,
) -> None:
    """Delete only regular global artifacts from one selected version directory."""

    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(directory, flags)
    except OSError as exc:
        telemetry.event("global_version_cleanup_failed", path=str(directory), error=str(exc))
        return
    deleted = False
    try:
        for name in sorted(os.listdir(descriptor)):
            path = directory / name
            try:
                metadata = os.stat(name, dir_fd=descriptor, follow_symlinks=False)
                if not stat.S_ISREG(metadata.st_mode):
                    telemetry.event("global_version_cleanup_skipped", path=str(path))
                    continue
                if _GLOBAL_ARTIFACT.fullmatch(name) is None:
                    continue
                os.unlink(name, dir_fd=descriptor)
                removed.append(paths.relative(path))
                deleted = True
            except OSError as exc:
                telemetry.event("global_version_cleanup_failed", path=str(path), error=str(exc))
        if deleted:
            os.fsync(descriptor)
    finally:
        os.close(descriptor)
    try:
        directory.rmdir()
    except OSError:
        pass


def cleanup_learner_updates(
    paths: RunPaths,
    learner_id: str,
    *,
    minimum_retained_base_version: int | None,
) -> tuple[str, ...]:
    """Delete one active Learner's updates below a base boundary, or all at terminal."""

    paths.update_path(0, learner_id, "identity-check")
    if minimum_retained_base_version is not None:
        if isinstance(minimum_retained_base_version, bool) or not isinstance(
            minimum_retained_base_version, int
        ):
            raise TypeError("minimum_retained_base_version must be an integer or None")
        if minimum_retained_base_version < 0:
            raise ValueError("minimum_retained_base_version must be nonnegative")
    return _cleanup_learner_namespace(
        paths,
        learner_id,
        protected=set(),
        minimum_retained_base_version=minimum_retained_base_version,
    )


def cleanup_fenced_learner_updates(
    paths: RunPaths,
    snapshot: AuthoritySnapshot,
    learner_id: str,
) -> tuple[str, ...]:
    """Delete one fenced identity's unreferenced attempts from a stable snapshot.

    The caller must first prove that the old process has terminated. The fenced
    slot then prevents any later SQL reference from being added for this identity.
    """

    paths.update_path(0, learner_id, "identity-check")
    owners = [
        slot
        for slot in snapshot.slots
        if slot.current_learner_id == learner_id and slot.owner_state == "fenced"
    ]
    if len(owners) != 1:
        raise RuntimeError("online Learner cleanup requires one exact fenced owner")
    protected: set[str] = set()
    for contribution in snapshot.contributions:
        relative_path = contribution.payload_relative_path
        if relative_path is not None:
            paths.resolve_relative(relative_path)
            protected.add(relative_path)

    return _cleanup_learner_namespace(
        paths,
        learner_id,
        protected=protected,
        minimum_retained_base_version=None,
    )


def _cleanup_learner_namespace(
    paths: RunPaths,
    learner_id: str,
    *,
    protected: set[str],
    minimum_retained_base_version: int | None,
) -> tuple[str, ...]:
    """Delete selected artifacts through one no-follow Learner namespace traversal."""

    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        updates_descriptor = os.open(paths.updates, flags)
    except OSError as exc:
        raise RuntimeError("current update root is unavailable for Learner cleanup") from exc
    removed: list[str] = []
    try:
        for base_name in sorted(os.listdir(updates_descriptor)):
            match = _BASE_DIRECTORY.fullmatch(base_name)
            if match is None or (
                minimum_retained_base_version is not None
                and int(base_name[1:]) >= minimum_retained_base_version
            ):
                continue
            try:
                base_descriptor = os.open(base_name, flags, dir_fd=updates_descriptor)
            except OSError as exc:
                raise RuntimeError(
                    f"unsafe update base during Learner cleanup: {base_name}"
                ) from exc
            try:
                try:
                    owner_descriptor = os.open(learner_id, flags, dir_fd=base_descriptor)
                except OSError as exc:
                    if exc.errno == errno.ENOENT:
                        continue
                    raise RuntimeError(
                        f"unsafe Learner update namespace during cleanup: {base_name}"
                    ) from exc
                try:
                    deleted = False
                    for name in sorted(os.listdir(owner_descriptor)):
                        metadata = os.stat(name, dir_fd=owner_descriptor, follow_symlinks=False)
                        if not stat.S_ISREG(metadata.st_mode):
                            raise RuntimeError(
                                "Learner update namespace contains a non-regular object"
                            )
                        if not (
                            name.endswith(".safetensors")
                            or _CREATE_ONLY_TEMPORARY.fullmatch(name) is not None
                        ):
                            continue
                        relative_path = f"updates/{base_name}/{learner_id}/{name}"
                        if relative_path in protected:
                            continue
                        os.unlink(name, dir_fd=owner_descriptor)
                        removed.append(relative_path)
                        deleted = True
                    if deleted:
                        os.fsync(owner_descriptor)
                finally:
                    os.close(owner_descriptor)
            finally:
                os.close(base_descriptor)
    finally:
        os.close(updates_descriptor)
    return tuple(removed)
