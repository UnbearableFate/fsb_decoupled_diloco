"""Remove unreferenced updates only after one Learner identity is fenced."""

from __future__ import annotations

import errno
import os
import re
import stat

from .authority import AuthoritySnapshot
from .paths import RunPaths


_BASE_DIRECTORY = re.compile(r"g(?:0|[1-9][0-9]*)\Z")
_CREATE_ONLY_TEMPORARY = re.compile(r"\.[^.]+\.safetensors\.[^.]+\.create-only\Z")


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

    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        updates_descriptor = os.open(paths.updates, flags)
    except OSError as exc:
        raise RuntimeError("current update root is unavailable for fenced cleanup") from exc
    removed: list[str] = []
    try:
        for base_name in sorted(os.listdir(updates_descriptor)):
            if _BASE_DIRECTORY.fullmatch(base_name) is None:
                continue
            try:
                base_descriptor = os.open(base_name, flags, dir_fd=updates_descriptor)
            except OSError as exc:
                raise RuntimeError(
                    f"unsafe update base during fenced cleanup: {base_name}"
                ) from exc
            try:
                try:
                    owner_descriptor = os.open(learner_id, flags, dir_fd=base_descriptor)
                except OSError as exc:
                    if exc.errno == errno.ENOENT:
                        continue
                    raise RuntimeError(
                        f"unsafe Learner update namespace during fenced cleanup: {base_name}"
                    ) from exc
                try:
                    for name in sorted(os.listdir(owner_descriptor)):
                        metadata = os.stat(name, dir_fd=owner_descriptor, follow_symlinks=False)
                        if not stat.S_ISREG(metadata.st_mode):
                            raise RuntimeError(
                                "fenced Learner update namespace contains a non-regular object"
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
                    if removed:
                        os.fsync(owner_descriptor)
                finally:
                    os.close(owner_descriptor)
            finally:
                os.close(base_descriptor)
    finally:
        os.close(updates_descriptor)
    return tuple(removed)
