"""Read strict immutable wrapper and termination evidence from an opted-in allocation."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..protocol._validation import (
    decode_json_object,
    identity,
    require_exact_fields,
    sha256,
    strict_float,
    strict_int,
)
from ..protocol.authority import AllocationLocalTerminationReceipt

MAX_TERMINATION_RECEIPT_BYTES = 64 * 1024
MAX_WRAPPER_MANIFEST_BYTES = 64 * 1024


@dataclass(frozen=True)
class TerminationReceiptObservation:
    """Pair one stable filesystem identity with its decoded termination receipt."""

    path: Path  # Canonical receipt file name observed by the authority-owning Syncer.
    device: int  # Device identity verified before and after the guarded read.
    inode: int  # Inode identity verified before and after the guarded read.
    receipt: AllocationLocalTerminationReceipt  # Strict typed immutable payload.


@dataclass(frozen=True)
class WrapperManifestObservation:
    """Expose the pre-actor wrapper commitments trusted by allocation-local authorization."""

    path: Path  # Canonical immutable manifest path beneath the run control directory.
    run_id: str  # Logical run identity frozen before actor children start.
    descriptor_sha256: str  # Exact run descriptor identity.
    pbs_job_id: str  # Shared allocation identity.
    participants: dict[int, dict[str, Any]]  # Exact rank-to-wrapper commitment mapping.


def _stable_immutable_bytes(
    path: Path,
    *,
    maximum_bytes: int,
    label: str,
) -> tuple[bytes, os.stat_result]:
    """Read bounded bytes while proving immutable name, inode, metadata, and size stability."""

    descriptor = os.open(
        path,
        os.O_RDONLY
        | getattr(os, "O_CLOEXEC", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0),
    )
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode) or before.st_mode & 0o222:
            raise ValueError(f"{label} must be an immutable regular file")
        if before.st_size < 1 or before.st_size > maximum_bytes:
            raise ValueError(f"{label} size is outside the bounded limit")
        raw = bytearray()
        offset = 0
        while offset < before.st_size:
            chunk = os.pread(
                descriptor,
                min(maximum_bytes - len(raw), before.st_size - offset),
                offset,
            )
            if not chunk:
                raise ValueError(f"{label} changed during the guarded read")
            raw.extend(chunk)
            offset += len(chunk)
        after = os.fstat(descriptor)
        named = path.lstat()
        identity_pair = (before.st_dev, before.st_ino)
        if (
            identity_pair != (after.st_dev, after.st_ino)
            or identity_pair != (named.st_dev, named.st_ino)
            or after.st_size != before.st_size
            or after.st_mode != before.st_mode
            or after.st_mtime_ns != before.st_mtime_ns
            or after.st_ctime_ns != before.st_ctime_ns
            or named.st_mode != after.st_mode
            or named.st_size != after.st_size
            or named.st_mtime_ns != after.st_mtime_ns
            or named.st_ctime_ns != after.st_ctime_ns
            or after.st_mode & 0o222
        ):
            raise ValueError(f"{label} identity changed during the guarded read")
    finally:
        os.close(descriptor)
    return bytes(raw), before


def read_allocation_local_termination_receipt(
    path: str | Path,
) -> TerminationReceiptObservation:
    """Read one non-symlinked immutable termination receipt and verify its digest name."""

    receipt_path = Path(path)
    raw, metadata = _stable_immutable_bytes(
        receipt_path,
        maximum_bytes=MAX_TERMINATION_RECEIPT_BYTES,
        label="termination receipt",
    )
    receipt = AllocationLocalTerminationReceipt.from_json(raw)
    if receipt_path.name != f"{receipt.content_sha256}.json":
        raise ValueError("termination receipt file name does not match its content digest")
    return TerminationReceiptObservation(
        path=receipt_path,
        device=int(metadata.st_dev),
        inode=int(metadata.st_ino),
        receipt=receipt,
    )


def read_allocation_local_wrapper_manifest(path: str | Path) -> WrapperManifestObservation:
    """Read the exact nine-rank wrapper capability commitments published before actors."""

    manifest_path = Path(path)
    raw, _metadata = _stable_immutable_bytes(
        manifest_path,
        maximum_bytes=MAX_WRAPPER_MANIFEST_BYTES,
        label="wrapper manifest",
    )
    payload = decode_json_object(raw, name="AllocationLocalWrapperManifest")
    fields = {
        "kind",
        "run_id",
        "descriptor_sha256",
        "pbs_job_id",
        "participants",
        "created_at",
        "content_sha256",
    }
    require_exact_fields(payload, required=fields, name="AllocationLocalWrapperManifest")
    if payload["kind"] != "allocation_local_wrapper_manifest":
        raise ValueError("wrapper manifest kind is invalid")
    content_sha256 = sha256(payload["content_sha256"], name="content_sha256")
    digest_payload = dict(payload)
    del digest_payload["content_sha256"]
    encoded = json.dumps(
        digest_payload,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    if hashlib.sha256(encoded).hexdigest() != content_sha256:
        raise ValueError("wrapper manifest content digest mismatch")
    participants_value = payload["participants"]
    if not isinstance(participants_value, list) or len(participants_value) != 9:
        raise ValueError("wrapper manifest must contain exactly nine participants")
    participants: dict[int, dict[str, Any]] = {}
    participant_fields = {
        "rank",
        "hostname",
        "wrapper_pid",
        "wrapper_capability_sha256",
    }
    for value in participants_value:
        if not isinstance(value, dict):
            raise ValueError("wrapper manifest participant is not an object")
        require_exact_fields(
            value,
            required=participant_fields,
            name="AllocationLocalWrapperParticipant",
        )
        rank = strict_int(value["rank"], name="rank", minimum=0)
        if rank > 8 or rank in participants:
            raise ValueError("wrapper manifest ranks must be unique values from 0 through 8")
        participants[rank] = {
            "rank": rank,
            "hostname": identity(value["hostname"], name="hostname"),
            "wrapper_pid": strict_int(value["wrapper_pid"], name="wrapper_pid", minimum=1),
            "wrapper_capability_sha256": sha256(
                value["wrapper_capability_sha256"],
                name="wrapper_capability_sha256",
            ),
        }
    if set(participants) != set(range(9)):
        raise ValueError("wrapper manifest rank set is incomplete")
    created_at = strict_float(payload["created_at"], name="created_at")
    if created_at < 0.0:
        raise ValueError("wrapper manifest created_at must be non-negative")
    return WrapperManifestObservation(
        path=manifest_path,
        run_id=identity(payload["run_id"], name="run_id"),
        descriptor_sha256=sha256(payload["descriptor_sha256"], name="descriptor_sha256"),
        pbs_job_id=identity(payload["pbs_job_id"], name="pbs_job_id"),
        participants=participants,
    )


def iter_allocation_local_termination_receipt_paths(directory: str | Path) -> tuple[Path, ...]:
    """Return stable candidate file names without following nested paths or symlinks."""

    root = Path(directory)
    if not root.is_absolute():
        raise ValueError("allocation-local termination receipt directory must be absolute")
    if not root.is_dir() or root.is_symlink():
        raise ValueError("allocation-local termination receipt directory is invalid")
    return tuple(sorted(root.glob("*.json"), key=lambda item: item.name))
