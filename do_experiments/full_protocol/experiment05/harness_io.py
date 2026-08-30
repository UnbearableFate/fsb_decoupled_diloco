"""Provide create-only durable JSON primitives for Experiment 05 evidence."""

from __future__ import annotations

import json
import os
import stat
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, TypeVar

from fs_diloco.storage.atomic_io import publish_create_only_bytes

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


def publish_immutable_json(path: Path, payload: Mapping[str, Any]) -> dict[str, Any]:
    """Publish one fsync-backed JSON object without replacing an existing path."""

    encoded = (json.dumps(dict(payload), allow_nan=False, indent=2, sort_keys=True) + "\n").encode(
        "utf-8"
    )
    result = json.loads(encoded, object_pairs_hook=_unique_json_object)
    if not isinstance(result, dict):
        raise ValueError("publish payload must encode as a JSON object")
    publish_create_only_bytes(path, encoded)
    return result


def read_immutable_json(path: Path) -> dict[str, Any]:
    """Read one bounded immutable JSON object through a stable file identity."""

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
        stable = (
            len(raw) == before.st_size
            and (before.st_dev, before.st_ino) == (after.st_dev, after.st_ino)
            and (before.st_dev, before.st_ino) == (named.st_dev, named.st_ino)
            and before.st_mode == after.st_mode == named.st_mode
            and before.st_size == after.st_size == named.st_size
            and before.st_mtime_ns == after.st_mtime_ns == named.st_mtime_ns
            and before.st_ctime_ns == after.st_ctime_ns == named.st_ctime_ns
        )
        if not stable:
            raise RuntimeError(f"evidence object changed during guarded read: {path}")
    finally:
        os.close(descriptor)
    value = json.loads(raw, object_pairs_hook=_unique_json_object)
    if not isinstance(value, dict):
        raise RuntimeError(f"evidence object is not a JSON object: {path}")
    return value


def wait_until(
    probe: Callable[[], T | None],
    *,
    deadline: float,
    description: str,
    interval_seconds: float = 0.2,
) -> T:
    """Poll one lightweight probe until it succeeds or its deadline passes."""

    while True:
        value = probe()
        if value is not None:
            return value
        if time.monotonic() >= deadline:
            raise TimeoutError(f"timed out waiting for {description}")
        time.sleep(interval_seconds)


def sleep_until_wall_time(target: float) -> None:
    """Sleep until a shared wall-clock target without changing the common origin."""

    while True:
        remaining = target - time.time()
        if remaining <= 0.0:
            return
        time.sleep(min(remaining, 0.5))
