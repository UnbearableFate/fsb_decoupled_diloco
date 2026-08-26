"""Atomic publication and validation for a freshly initialized run root."""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .artifact_policy import ArtifactPolicy
from .atomic_io import atomic_write_json, fsync_directory, read_json, sha256_file
from .paths import RunPaths


FaultHook = Callable[[str], None]
_COMPLETE_FIELDS = {
    "logical_root",
    "run_id",
    "descriptor_sha256",
}


def create_staging_root(final_root: Path) -> Path:
    """Create one unpublished sibling directory for an atomic run publication."""

    staging = final_root.parent / f".{final_root.name}.staging.{uuid.uuid4()}"
    staging.mkdir(parents=False, exist_ok=False)
    fsync_directory(final_root.parent)
    return staging


def build_complete_manifest(staging_root: Path, *, logical_root: Path) -> dict[str, Any]:
    """Build the sole completion marker binding the descriptor and resolved config."""

    paths = RunPaths(staging_root)
    descriptor = read_json(paths.run_descriptor_json)
    config_sha256 = sha256_file(paths.resolved_config_yaml)
    if descriptor.get("resolved_config_sha256") != config_sha256:
        raise RuntimeError("run descriptor does not bind the staged resolved config")
    manifest = {
        "logical_root": str(logical_root),
        "run_id": descriptor.get("run_id"),
        "descriptor_sha256": sha256_file(paths.run_descriptor_json),
    }
    _validate_complete_manifest(manifest)
    return manifest


def write_complete_source(staging_root: Path, manifest: dict[str, Any]) -> Path:
    """Write the completion marker inside an unpublished staging root."""

    _validate_complete_manifest(manifest)
    target = staging_root / ".complete.source"
    atomic_write_json(target, manifest, mode=0o444)
    return target


def publish_staged_run(
    *,
    final_root: Path,
    staging_root: Path,
    fault_hook: FaultHook | None = None,
) -> dict[str, Any]:
    """Publish a complete staging directory as the run root in one rename."""

    final_root = final_root.absolute()
    staging_root = staging_root.absolute()
    if staging_root.parent != final_root.parent or staging_root.is_symlink():
        raise RuntimeError("staging root must be a non-symlink sibling of the final run root")
    if not staging_root.name.startswith(f".{final_root.name}.staging."):
        raise RuntimeError("staging root does not belong to the requested final run root")
    if _entry_exists(final_root):
        raise FileExistsError(f"run root already exists: {final_root}")
    manifest = read_json(staging_root / ".complete.source")
    _validate_complete_manifest(manifest)
    if manifest["logical_root"] != str(final_root):
        raise RuntimeError("completion marker logical path does not match the final run root")
    _validate_protocol_identity(staging_root, manifest=manifest, validate_authority=True)
    _call_fault(fault_hook, "before_publish")
    complete = staging_root / ".complete"
    os.replace(staging_root / ".complete.source", complete)
    os.chmod(complete, 0o444)
    with complete.open("rb") as handle:
        os.fsync(handle.fileno())
    fsync_directory(staging_root)
    os.rename(staging_root, final_root)
    fsync_directory(final_root.parent)
    _call_fault(fault_hook, "after_publish")
    return validate_completed_run(final_root)


def validate_completed_run(final_root: Path) -> dict[str, Any]:
    """Validate the current completion marker, descriptor, config, and authority."""

    return _validate_completed_run(final_root, validate_authority=True)


def validate_completed_run_for_actor(final_root: Path) -> dict[str, Any]:
    """Validate the minimal immutable startup identity without opening SQLite."""

    return _validate_completed_run(final_root, validate_authority=False)


def _validate_completed_run(
    final_root: Path,
    *,
    validate_authority: bool,
) -> dict[str, Any]:
    """Validate one published root at the requested startup depth."""

    if final_root.is_symlink():
        raise RuntimeError("run root must not be a symlink")
    final_root = final_root.resolve()
    complete = final_root / ".complete"
    if not complete.is_file() or complete.is_symlink():
        raise FileNotFoundError("run is not visible before a regular .complete marker exists")
    if complete.stat().st_mode & 0o222:
        raise RuntimeError("complete marker must be non-writable")
    manifest = read_json(complete)
    _validate_complete_manifest(manifest)
    if manifest["logical_root"] != str(final_root):
        raise RuntimeError("complete marker logical path mismatch")
    _validate_protocol_identity(
        final_root,
        manifest=manifest,
        validate_authority=validate_authority,
    )
    return manifest


def _validate_complete_manifest(manifest: Any) -> None:
    """Reject completion markers outside the sole current identity schema."""

    if not isinstance(manifest, dict) or set(manifest) != _COMPLETE_FIELDS:
        raise RuntimeError("complete marker fields are invalid")
    logical_root = manifest.get("logical_root")
    run_id = manifest.get("run_id")
    if not isinstance(logical_root, str) or not Path(logical_root).is_absolute():
        raise RuntimeError("complete marker logical root is invalid")
    if not isinstance(run_id, str) or not run_id:
        raise RuntimeError("complete marker run ID is invalid")
    for name in ("descriptor_sha256",):
        digest = manifest.get(name)
        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or any(character not in "0123456789abcdef" for character in digest)
        ):
            raise RuntimeError(f"complete marker {name} is invalid")


def _validate_protocol_identity(
    root: Path,
    *,
    manifest: dict[str, Any],
    validate_authority: bool,
) -> None:
    """Cross-check the one completion marker against its startup objects."""

    paths = RunPaths(root)
    descriptor = read_json(paths.run_descriptor_json)
    if sha256_file(paths.run_descriptor_json) != manifest["descriptor_sha256"]:
        raise RuntimeError("run descriptor does not match the complete marker")
    config_sha256 = str(descriptor.get("resolved_config_sha256", ""))
    if sha256_file(paths.resolved_config_yaml) != config_sha256:
        raise RuntimeError("resolved config does not match the run descriptor")
    if (
        descriptor.get("run_id") != manifest["run_id"]
        or descriptor.get("shared_root") != manifest["logical_root"]
    ):
        raise RuntimeError("run descriptor identity does not match the complete marker")
    if Path(str(descriptor.get("resolved_config_path", ""))).resolve() != (
        Path(manifest["logical_root"]) / "control/run_config.resolved.yaml"
    ).resolve():
        raise RuntimeError("run descriptor config path is invalid")
    ArtifactPolicy.from_dict(read_json(paths.artifact_policy_json))
    if not validate_authority:
        return
    from ..protocol.contributor import MembershipScope
    from .authority import AuthorityIdentity, LeaderAuthority

    stream_pool_size = descriptor.get("stream_pool_size")
    if isinstance(stream_pool_size, bool) or not isinstance(stream_pool_size, int):
        raise RuntimeError("run descriptor stream_pool_size is invalid")
    authority = LeaderAuthority(
        paths.sqlite_db,
        AuthorityIdentity(
            run_id=str(descriptor["run_id"]),
            config_sha256=config_sha256,
        ),
        MembershipScope(stream_pool_size),
        marker_path=paths.bootstrap_complete_json,
        run_root=Path(manifest["logical_root"]),
    )
    try:
        integrity = authority.read.integrity_check()
        if integrity != ("ok",):
            raise RuntimeError(f"run authority integrity check failed: {integrity}")
    finally:
        authority.close()


def _entry_exists(path: Path) -> bool:
    """Return whether a directory entry exists without following symlinks."""

    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _call_fault(fault_hook: FaultHook | None, point: str) -> None:
    """Invoke deterministic test instrumentation at a publication boundary."""

    if fault_hook is not None:
        fault_hook(point)
