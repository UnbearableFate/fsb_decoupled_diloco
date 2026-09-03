"""Provide Torch-free shared mechanics for active actor debug monitors."""

from __future__ import annotations

import logging
import math
import os
import sys
import time
from collections.abc import Callable, Mapping
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any

import orjson

from ..storage.atomic_io import fsync_directory

if TYPE_CHECKING:
    import torch


_RESERVED_FIELDS = {
    "timestamp",
    "actor_kind",
    "actor_id",
    "attempt_id",
    "event_type",
}


class ActorMonitor:
    """Own one active actor's single-writer JSONL and debug measurement primitives."""

    def __init__(
        self,
        *,
        diagnostics_root: Path,
        actor_kind: str,
        actor_id: str,
        attempt_id: str,
        device: "torch.device | None" = None,
        wall_clock: Callable[[], float] = time.time,
        monotonic: Callable[[], float] = time.monotonic,
        logger: logging.Logger | None = None,
        serializer: Callable[[object], bytes] = orjson.dumps,
    ) -> None:
        """Claim a pre-created actor directory and open its sole append-only JSONL."""

        if actor_kind not in {"learner", "syncer"}:
            raise ValueError("actor_kind must be learner or syncer")
        _validate_identity(actor_id, "actor_id")
        _validate_identity(attempt_id, "attempt_id")
        directory = diagnostics_root / actor_kind
        if directory.is_symlink() or not directory.is_dir():
            raise RuntimeError(f"active {actor_kind} diagnostics directory is unavailable")
        self.actor_kind = actor_kind  # Immutable row and path role.
        self.actor_id = actor_id  # Immutable logical actor identity.
        self.attempt_id = attempt_id  # Immutable process-attempt identity.
        self.path = directory / f"{actor_id}.jsonl"  # Sole actor debug stream.
        self.claim_path = self.path.with_suffix(self.path.suffix + ".writer-claim")
        self._device = device  # Optional active CUDA peak source.
        self._wall_clock = wall_clock  # Injectable event timestamp source.
        self._monotonic = monotonic  # Injectable debug-window clock.
        self._serializer = serializer  # Single-call JSON serialization seam.
        self._logger = logger or actor_stdout_logger(actor_kind, actor_id, attempt_id)
        self._handle: Any | None = None  # Binary append handle after successful claim.
        self._unavailable = False  # Sticky boundary after the first I/O failure.
        self._closed = False  # Idempotent close guard.
        self._window_started_at: float | None = None  # Active monotonic window origin.
        self._claim_writer()

    @property
    def logger(self) -> logging.Logger:
        """Return the active monitor's stdout logger for owned component warnings."""

        return self._logger

    def event(self, event_type: str, **fields: object) -> dict[str, object] | None:
        """Attempt one canonical line once and make the writer sticky-unavailable on I/O failure."""

        if not isinstance(event_type, str) or not event_type:
            raise ValueError("event_type must be a nonempty string")
        collisions = sorted(_RESERVED_FIELDS.intersection(fields))
        if collisions:
            raise ValueError(f"monitor fields override reserved keys: {collisions}")
        if self._closed or self._unavailable or self._handle is None:
            return None
        try:
            timestamp = float(self._wall_clock())
            row: dict[str, object] = {
                "timestamp": timestamp,
                "actor_kind": self.actor_kind,
                "actor_id": self.actor_id,
                "attempt_id": self.attempt_id,
                "event_type": event_type,
                **fields,
            }
            _validate_json_numbers(row)
            if timestamp < 0.0:
                raise ValueError("monitor timestamp must be nonnegative")
            payload = self._serializer(row) + b"\n"
        except Exception as exc:
            self._log_event_failure(event_type, exc)
            return None
        try:
            written = self._handle.write(payload)
            if written != len(payload):
                raise OSError("actor monitor append was incomplete")
            self._handle.flush()
            os.fsync(self._handle.fileno())
        except Exception as exc:
            self._unavailable = True
            self._log_event_failure(event_type, exc)
            return None
        return row

    def warning(self, message: str, **context: object) -> None:
        """Emit one active-monitor warning to standard output without touching JSONL."""

        self._logger.warning("%s context=%s", message, dict(context))

    def error(self, message: str, **context: object) -> None:
        """Emit one active-monitor error to standard output without touching JSONL."""

        self._logger.error("%s context=%s", message, dict(context))

    def close(self) -> None:
        """Best-effort close the claimed writer exactly once without reviving failed output."""

        if self._closed:
            return
        self._closed = True
        handle, self._handle = self._handle, None
        if handle is None:
            return
        try:
            if not self._unavailable:
                handle.flush()
            handle.close()
        except Exception as exc:
            self.error("actor monitor close failed", error_category=type(exc).__name__)

    def _start_debug_window(self, device: "torch.device | None" = None) -> None:
        """Start one monotonic/CUDA debug window after all active setup is complete."""

        if device is not None:
            self._device = device
        self._window_started_at = float(self._monotonic())
        if self._device is not None and self._device.type == "cuda":
            import torch

            torch.cuda.reset_peak_memory_stats(self._device)

    def _finish_debug_window(self) -> tuple[float, int]:
        """Finish the current window and return elapsed seconds and CUDA peak bytes."""

        if self._window_started_at is None:
            raise RuntimeError("debug window has not started")
        elapsed = float(self._monotonic()) - self._window_started_at
        if not math.isfinite(elapsed) or elapsed < 0.0:
            raise RuntimeError("debug window duration must be finite and nonnegative")
        peak = 0
        if self._device is not None and self._device.type == "cuda":
            import torch

            peak = int(torch.cuda.max_memory_allocated(self._device))
        if peak < 0:
            raise RuntimeError("CUDA peak memory must be nonnegative")
        self._window_started_at = None
        return elapsed, peak

    def _discard_debug_window(self) -> None:
        """Drop an unfinished window without reading its measurements."""

        self._window_started_at = None

    def _claim_writer(self) -> None:
        """Create the immutable single-writer claim before opening the JSONL stream."""

        descriptor = os.open(self.claim_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
        try:
            claim = orjson.dumps(
                {
                    "actor_kind": self.actor_kind,
                    "actor_id": self.actor_id,
                    "attempt_id": self.attempt_id,
                }
            )
            payload = claim + b"\n"
            if os.write(descriptor, payload) != len(payload):
                raise OSError("actor monitor writer claim was incomplete")
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        fsync_directory(self.claim_path.parent)
        try:
            self._handle = self.path.open("ab", buffering=0)
        except Exception:
            raise

    def _log_event_failure(self, event_type: str, exc: Exception) -> None:
        """Report only non-sensitive event identity and the exception category."""

        self.error(
            "actor monitor event failed",
            actor_kind=self.actor_kind,
            actor_id=self.actor_id,
            attempt_id=self.attempt_id,
            event_type=event_type,
            error_category=type(exc).__name__,
        )


def actor_stdout_logger(actor_kind: str, actor_id: str, attempt_id: str) -> logging.Logger:
    """Create one non-propagating standard logger bound only to current stdout."""

    logger = logging.Logger(f"fs_diloco.monitor.{actor_kind}.{actor_id}.{attempt_id}")
    logger.propagate = False
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
    logger.addHandler(handler)
    return logger


def _validate_identity(value: str, name: str) -> None:
    """Reject empty or path-like actor identity components."""

    if not isinstance(value, str) or not value or value in {".", ".."} or "/" in value or "\\" in value:
        raise ValueError(f"{name} must be a nonempty path-safe string")


def _validate_json_numbers(value: object) -> None:
    """Reject nonfinite numeric values recursively before serialization."""

    if isinstance(value, bool) or value is None or isinstance(value, (str, bytes)):
        return
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            raise ValueError("monitor JSON contains a nonfinite number")
        return
    if isinstance(value, Mapping):
        for item in value.values():
            _validate_json_numbers(item)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            _validate_json_numbers(item)


def finite_nonnegative(value: object) -> bool:
    """Return whether a value is a finite nonnegative non-boolean number."""

    return bool(
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
        and float(value) >= 0.0
    )


def nonnegative_integer(value: object) -> bool:
    """Return whether a value is a nonnegative non-boolean integer."""

    return not isinstance(value, bool) and isinstance(value, int) and value >= 0


def canonical_relative_path(value: object) -> bool:
    """Return whether a string is a nonempty canonical POSIX relative path."""

    if not isinstance(value, str) or not value or "\\" in value:
        return False
    path = PurePosixPath(value)
    return bool(
        not path.is_absolute()
        and value == path.as_posix()
        and path.parts
        and all(part not in {".", ".."} for part in path.parts)
    )
