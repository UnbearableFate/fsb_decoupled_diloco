"""Validate the integer coordinates shared by data-cursor operations."""

from __future__ import annotations

from typing import Any


def strict_int(value: Any, *, name: str, minimum: int | None = None) -> int:
    """Return one integer after optional inclusive lower-bound validation."""

    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if minimum is not None and value < minimum:
        raise ValueError(f"{name} must be >= {minimum}")
    return value
