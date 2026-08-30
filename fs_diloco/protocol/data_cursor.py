"""Digest-free deterministic cursor for indexed training data."""

from __future__ import annotations

import math
from dataclasses import dataclass

from ._validation import strict_int


def _splitmix64(value: int) -> int:
    """Mix one integer into a deterministic unsigned 64-bit value."""

    value = (value + 0x9E3779B97F4A7C15) & 0xFFFFFFFFFFFFFFFF
    value = ((value ^ (value >> 30)) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
    value = ((value ^ (value >> 27)) * 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
    return value ^ (value >> 31)


@dataclass(frozen=True, order=True)
class IndexedBlockCursor:
    """Identify the next batch for one authority-owned stable stream."""

    seed: int  # Run-level deterministic data seed.
    block_index: int  # Stable stream batch cursor persisted in SQLite.
    stream_id: int = 0  # Stable shard identity from ``learner_slots``.
    stream_count: int = 1  # Fixed logical stream-pool size.

    def __post_init__(self) -> None:
        """Reject invalid cursor or stream coordinates."""

        strict_int(self.seed, name="seed", minimum=0)
        strict_int(self.block_index, name="block_index", minimum=0)
        stream_id = strict_int(self.stream_id, name="stream_id", minimum=0)
        stream_count = strict_int(self.stream_count, name="stream_count", minimum=1)
        if stream_id >= stream_count:
            raise ValueError("stream_id must be smaller than stream_count")

    def advance(self, blocks: int = 1) -> "IndexedBlockCursor":
        """Return the cursor after consuming a positive number of batches."""

        count = strict_int(blocks, name="blocks", minimum=1)
        return IndexedBlockCursor(
            seed=self.seed,
            block_index=self.block_index + count,
            stream_id=self.stream_id,
            stream_count=self.stream_count,
        )

    def deterministic_sample_index(self, *, dataset_blocks: int) -> int:
        """Map this stream position through one shared finite-set bijection."""

        size = strict_int(dataset_blocks, name="dataset_blocks", minimum=1)
        if size < self.stream_count:
            raise ValueError("dataset_blocks must be at least stream_count")
        mixed = _splitmix64(self.seed ^ (self.stream_count << 32))
        multiplier = mixed % size
        while math.gcd(multiplier, size) != 1:
            multiplier = (multiplier + 1) % size
        offset = _splitmix64(mixed) % size
        logical_position = self.block_index * self.stream_count + self.stream_id
        return (multiplier * (logical_position % size) + offset) % size
