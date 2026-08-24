"""Provide create-only durable JSON primitives for Experiment 05 evidence."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import tempfile
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, TypeVar

T = TypeVar("T")
MAX_HARNESS_JSON_BYTES = 1024 * 1024


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Decode one JSON object while rejecting every duplicate key."""

    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"JSON evidence contains duplicate key: {key}")
        result[key] = value
    return result


def canonical_json_sha256(payload: Mapping[str, Any]) -> str:
    """Hash one JSON object with the content digest field excluded."""

    digest_payload = {key: value for key, value in payload.items() if key != "content_sha256"}
    encoded = json.dumps(
        digest_payload,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def publish_immutable_json(path: Path, payload: Mapping[str, Any]) -> dict[str, Any]:
    """Publish one fsync-backed JSON object without replacing an existing path."""

    source = dict(payload)
    if "content_sha256" in source:
        raise ValueError("publish payload must not provide its own content_sha256")
    encoded = json.dumps(
        source,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    )
    result = json.loads(encoded, object_pairs_hook=_unique_json_object)
    if not isinstance(result, dict):
        raise ValueError("publish payload must encode as a JSON object")
    result["content_sha256"] = canonical_json_sha256(result)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(result, handle, allow_nan=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
            os.fchmod(handle.fileno(), 0o444)
        os.link(temporary, path)
        temporary.unlink()
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return result


def read_immutable_json(path: Path) -> dict[str, Any]:
    """Read a stable bounded immutable JSON object and verify its canonical digest."""

    descriptor = os.open(
        path,
        os.O_RDONLY
        | getattr(os, "O_CLOEXEC", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0),
    )
    try:
        before = os.fstat(descriptor)
        if (
            not stat.S_ISREG(before.st_mode)
            or before.st_mode & 0o222
            or not 0 < before.st_size <= MAX_HARNESS_JSON_BYTES
        ):
            raise RuntimeError(f"evidence object is not a bounded immutable file: {path}")
        raw = os.pread(descriptor, before.st_size, 0)
        after = os.fstat(descriptor)
        named = path.lstat()
        if (
            len(raw) != before.st_size
            or (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino)
            or (before.st_dev, before.st_ino) != (named.st_dev, named.st_ino)
            or before.st_mode != after.st_mode
            or before.st_mtime_ns != after.st_mtime_ns
            or before.st_ctime_ns != after.st_ctime_ns
            or named.st_mode != after.st_mode
            or named.st_size != after.st_size
            or named.st_mtime_ns != after.st_mtime_ns
            or named.st_ctime_ns != after.st_ctime_ns
        ):
            raise RuntimeError(f"evidence object changed during guarded read: {path}")
    finally:
        os.close(descriptor)
    value = json.loads(raw, object_pairs_hook=_unique_json_object)
    if not isinstance(value, dict):
        raise RuntimeError(f"evidence object is not a JSON object: {path}")
    if value.get("content_sha256") != canonical_json_sha256(value):
        raise RuntimeError(f"evidence object digest mismatch: {path}")
    return value


def wait_until(
    probe: Callable[[], T | None],
    *,
    deadline: float,
    description: str,
    interval_seconds: float = 0.2,
) -> T:
    """Poll a lightweight filesystem probe until it succeeds or a monotonic deadline passes."""

    while True:
        value = probe()
        if value is not None:
            return value
        if time.monotonic() >= deadline:
            raise TimeoutError(f"timed out waiting for {description}")
        time.sleep(interval_seconds)


def sleep_until_wall_time(target: float) -> None:
    """Sleep until a shared wall-clock target without applying a local time-origin offset."""

    while True:
        remaining = target - time.time()
        if remaining <= 0.0:
            return
        time.sleep(min(remaining, 0.5))
