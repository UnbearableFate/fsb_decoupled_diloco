"""Deterministic synthetic and read-only indexed batch iterators."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterator

import torch

from ..protocol.data_cursor import IndexedBlockCursor


@dataclass
class Batch:
    """Carry one causal-LM micro-batch and accounting metadata."""

    input_ids: torch.Tensor  # Model input token IDs.
    labels: torch.Tensor  # Independent label tensor for shifted-token loss.
    num_tokens: int  # Number of input token positions.
    num_examples: int  # Number of block rows.

    def to(self, device: torch.device) -> "Batch":
        """Copy tensor members to one model device while preserving accounting."""

        return Batch(
            input_ids=self.input_ids.to(device),
            labels=self.labels.to(device),
            num_tokens=self.num_tokens,
            num_examples=self.num_examples,
        )


def _splitmix64(value: int) -> int:
    """Mix one logical sample identity into a deterministic Torch seed."""

    value = (value + 0x9E3779B97F4A7C15) & 0xFFFFFFFFFFFFFFFF
    value = ((value ^ (value >> 30)) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
    value = ((value ^ (value >> 27)) * 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
    return value ^ (value >> 31)


def build_indexed_batch_iterator(
    config: Any,
    *,
    cursor: IndexedBlockCursor,
    block_reader: Any | None = None,
) -> Iterator[Batch]:
    """Yield resumable micro-batches from synthetic data or one read-only artifact.

    The authority cursor counts optimizer micro-batches. Each batch expands
    into ``micro_batch_size`` adjacent logical block positions before the
    shared keyed permutation is applied, so shards cannot overlap before the
    finite block set wraps.
    """

    micro_batch_size = int(config.training.micro_batch_size)
    block_size = int(config.data.block_size)
    synthetic = config.data.dataset_name == "synthetic"
    if synthetic:
        if block_reader is not None:
            raise ValueError("synthetic data must not open a finite cache artifact")
        dataset_blocks = 2**31 - 1
    else:
        if block_reader is None:
            raise ValueError("real data requires the bound read-only block artifact")
        dataset_blocks = int(block_reader.block_count)
        if dataset_blocks < cursor.shard_count:
            raise ValueError("tokenized dataset has fewer blocks than configured data shards")

    next_cursor = cursor
    while True:
        sample_indices: list[int] = []
        for micro_index in range(micro_batch_size):
            block_cursor = IndexedBlockCursor(
                stable_contributor_key=next_cursor.stable_contributor_key,
                dataset_identity_sha256=next_cursor.dataset_identity_sha256,
                seed=next_cursor.seed,
                block_index=next_cursor.block_index * micro_batch_size + micro_index,
                shard_index=next_cursor.shard_index,
                shard_count=next_cursor.shard_count,
            )
            sample_indices.append(
                block_cursor.deterministic_sample_index(dataset_blocks=dataset_blocks)
            )
        if synthetic:
            rows: list[torch.Tensor] = []
            for sample_index in sample_indices:
                generator = torch.Generator()
                generator.manual_seed(_splitmix64(int(config.training.seed) ^ sample_index))
                rows.append(
                    torch.randint(
                        low=0,
                        high=int(config.model.synthetic_vocab_size),
                        size=(block_size,),
                        generator=generator,
                        dtype=torch.long,
                    )
                )
            input_ids = torch.stack(rows)
        else:
            input_ids = block_reader.read_blocks(sample_indices)
        yield Batch(
            input_ids=input_ids,
            labels=input_ids.clone(),
            num_tokens=int(input_ids.numel()),
            num_examples=micro_batch_size,
        )
        next_cursor = next_cursor.advance()
