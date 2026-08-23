"""Shared test doubles for the fs_diloco test suite."""

from .clock import VirtualClock
from .pbs import FakePBS

__all__ = [
    "FakePBS",
    "VirtualClock",
]
