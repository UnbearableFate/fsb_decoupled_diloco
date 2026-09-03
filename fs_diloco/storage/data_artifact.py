"""Digest-free external safetensors preprocessing artifacts."""

from __future__ import annotations

import fcntl
import json
import os
import stat
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .atomic_io import ensure_durable_directory_chain, fsync_directory

if TYPE_CHECKING:
    import torch

    from ..core.config import Config


PREPROCESSING_CONTRACT = {
    "empty_text": "ignore",
    "special_tokens": False,
    "row_terminator": "tokenizer_eos",
    "ordering": "dataset_row_order",
    "chunking": "non_overlapping",
    "tail": "drop_incomplete_block",
}
PAYLOAD_CONTRACT = {
    "format": "safetensors",
    "tensor_name": "input_ids",
    "dtype": "int32",
    "rank": 2,
}
_METADATA_FIELDS = {
    "data_recipe",
    "tokenizer_eos_token_id",
    "tokenizer_vocab_size",
    "token_min",
    "token_max",
}


class DataArtifactError(RuntimeError):
    """Report an invalid data recipe, builder result, or external artifact."""


class DataArtifactCorruptionError(DataArtifactError):
    """Report an existing artifact that violates its declared recipe or structure."""


@dataclass(frozen=True)
class BlockBuildResult:
    """Carry one deterministic preprocessing result into create-only publication."""

    input_ids: "torch.Tensor"  # Contiguous two-dimensional CPU int32 tensor.
    tokenizer_eos_token_id: int  # EOS appended after every retained text row.
    tokenizer_vocab_size: int  # Exclusive upper bound for every token ID.


@dataclass(frozen=True)
class PreparedDataArtifact:
    """Describe one external safetensors artifact validated against its full recipe."""

    payload_path: Path  # Canonical external artifact pathname.
    recipe: dict[str, Any]  # Unabridged recipe stored in the safetensors header.
    block_count: int  # Number of random-access token blocks.
    block_size: int  # Tokens in each block.
    tokenizer_eos_token_id: int  # Validated EOS identity recorded by preprocessing.
    tokenizer_vocab_size: int  # Exclusive validated token range upper bound.
    cache_status: str  # ``hit`` or ``built`` for diagnostics only.


class DataArtifactReader:
    """Keep one validated read-only safetensors mapping alive for indexed reads."""

    def __init__(self, artifact: PreparedDataArtifact) -> None:
        """Open the exact external path and recheck its mapped tensor structure."""

        from safetensors import safe_open

        self.artifact = artifact  # Validated path and block metadata used by bounds checks.
        self._context = safe_open(str(artifact.payload_path), framework="pt", device="cpu")
        self._handle = self._context.__enter__()
        try:
            if set(self._handle.keys()) != {"input_ids"}:
                raise DataArtifactCorruptionError("data artifact tensor set is invalid")
            self._tensor = self._handle.get_tensor("input_ids")
            if self._tensor.dtype != _torch().int32 or tuple(self._tensor.shape) != (
                artifact.block_count,
                artifact.block_size,
            ):
                raise DataArtifactCorruptionError("data artifact tensor structure changed")
        except BaseException:
            self._context.__exit__(None, None, None)
            raise
        self._closed = False  # Prevent reads after releasing the mapped file.

    @property
    def block_count(self) -> int:
        """Return the finite number of indexed blocks."""

        return self.artifact.block_count

    def read_blocks(self, indices: Sequence[int]) -> "torch.Tensor":
        """Copy requested rows into a CPU ``torch.long`` tensor."""

        if self._closed:
            raise RuntimeError("data artifact reader is closed")
        normalized: list[int] = []
        for index in indices:
            if isinstance(index, bool) or not isinstance(index, int):
                raise TypeError("block indices must be integers")
            if not 0 <= index < self.block_count:
                raise IndexError("block index is outside the data artifact")
            normalized.append(index)
        if not normalized:
            raise ValueError("at least one block index is required")
        return self._tensor[normalized].to(dtype=_torch().long)

    def close(self) -> None:
        """Release the retained safetensors mapping exactly once."""

        if self._closed:
            return
        self._context.__exit__(None, None, None)
        self._closed = True

    def __enter__(self) -> "DataArtifactReader":
        """Return this retained reader for a managed lifetime."""

        return self

    def __exit__(self, _exc_type: Any, _exc: Any, _traceback: Any) -> None:
        """Release the mapping when leaving a managed lifetime."""

        self.close()


def build_data_recipe(config: "Config") -> dict[str, Any]:
    """Build the complete canonical recipe stored without a digest in the header."""

    if config.data.dataset_name == "synthetic":
        raise ValueError("synthetic data has no preprocessing artifact recipe")
    return {
        "dataset": {
            "name": config.data.dataset_name,
            "config_name": config.data.dataset_config_name,
            "revision": config.data.revision,
            "split": config.data.train_split,
        },
        "tokenizer": {
            "name_or_path": config.model.name_or_path,
            "revision": config.model.tokenizer_revision or config.model.revision,
            "trust_remote_code": config.model.trust_remote_code,
        },
        "block_size": config.data.block_size,
        "preprocessing_contract": dict(PREPROCESSING_CONTRACT),
        "payload_contract": dict(PAYLOAD_CONTRACT),
    }


def prepare_data_artifact(
    config: "Config",
    *,
    block_builder: Callable[["Config", Path], BlockBuildResult] | None = None,
    fault_hook: Callable[[str], None] | None = None,
) -> PreparedDataArtifact:
    """Reuse or create the resolved external artifact under a sibling file lock."""

    path = _artifact_path(config)
    recipe = build_data_recipe(config)
    try:
        return _validate_artifact(path, recipe, cache_status="hit")
    except FileNotFoundError:
        pass
    ensure_durable_directory_chain(
        path.parent,
        durable_ancestor=Path(path.anchor),
    )
    lock_path = path.with_name(f".{path.name}.lock")
    lock_descriptor = os.open(
        lock_path,
        os.O_RDWR | os.O_CREAT | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0),
        0o600,
    )
    try:
        fcntl.flock(lock_descriptor, fcntl.LOCK_EX)
        try:
            return _validate_artifact(path, recipe, cache_status="hit")
        except FileNotFoundError:
            pass
        built = (block_builder or _build_huggingface_blocks)(
            config,
            Path(str(config.data.cache_dir)) / "huggingface",
        )
        return _publish_artifact(path, recipe, built, fault_hook=fault_hook)
    finally:
        os.close(lock_descriptor)


def load_data_artifact(config: "Config") -> PreparedDataArtifact:
    """Validate the configured external artifact without creating or repairing it."""

    return _validate_artifact(
        _artifact_path(config),
        build_data_recipe(config),
        cache_status="hit",
    )


def validation_artifact_config(config: "Config") -> "Config":
    """Project the resolved validation identity onto the existing artifact pipeline."""

    validation = config.validation
    if not validation.enabled or validation.preprocessed_artifact_path is None:
        raise ValueError("enabled resolved validation configuration is required")
    return replace(
        config,
        data=replace(
            config.data,
            dataset_name=validation.dataset_name,
            dataset_config_name=validation.dataset_config_name,
            revision=validation.revision,
            train_split=validation.split,
            preprocessed_artifact_path=validation.preprocessed_artifact_path,
        ),
    )


def _artifact_path(config: "Config") -> Path:
    """Return the mandatory absolute canonical real-data artifact path."""

    configured = config.data.preprocessed_artifact_path
    if configured is None:
        raise DataArtifactError("resolved data.preprocessed_artifact_path is required")
    path = Path(configured)
    if not path.is_absolute() or path != path.resolve(strict=False):
        raise DataArtifactError("data.preprocessed_artifact_path must be absolute and canonical")
    if path.suffix != ".safetensors":
        raise DataArtifactError("data.preprocessed_artifact_path must name a safetensors file")
    _reject_symlinks(path.parent)
    if path.is_symlink():
        raise DataArtifactCorruptionError("data artifact must not be a symlink")
    return path


def _validate_artifact(
    path: Path,
    recipe: dict[str, Any],
    *,
    cache_status: str,
) -> PreparedDataArtifact:
    """Compare header recipe and scan the exact required tensor structure and range."""

    from safetensors import safe_open

    descriptor = os.open(
        path,
        os.O_RDONLY
        | getattr(os, "O_CLOEXEC", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0),
    )
    try:
        opened = os.fstat(descriptor)
        if not stat.S_ISREG(opened.st_mode) or opened.st_mode & 0o222:
            raise DataArtifactCorruptionError("data artifact must be a non-writable regular file")
        named = path.lstat()
        if (named.st_dev, named.st_ino) != (opened.st_dev, opened.st_ino):
            raise DataArtifactCorruptionError("data artifact path changed during open")
    finally:
        os.close(descriptor)
    try:
        with safe_open(str(path), framework="pt", device="cpu") as handle:
            if set(handle.keys()) != {"input_ids"}:
                raise DataArtifactCorruptionError("data artifact tensor set is invalid")
            metadata = handle.metadata() or {}
            if set(metadata) != _METADATA_FIELDS:
                raise DataArtifactCorruptionError("data artifact metadata fields are invalid")
            try:
                stored_recipe = json.loads(metadata["data_recipe"])
            except (TypeError, json.JSONDecodeError) as exc:
                raise DataArtifactCorruptionError("data artifact recipe is malformed") from exc
            if stored_recipe != recipe:
                raise DataArtifactCorruptionError("data artifact recipe does not match config")
            eos_token_id = _metadata_int(metadata, "tokenizer_eos_token_id", minimum=0)
            vocab_size = _metadata_int(metadata, "tokenizer_vocab_size", minimum=1)
            recorded_min = _metadata_int(metadata, "token_min", minimum=0)
            recorded_max = _metadata_int(metadata, "token_max", minimum=0)
            tensor = handle.get_tensor("input_ids")
    except DataArtifactCorruptionError:
        raise
    except Exception as exc:
        raise DataArtifactCorruptionError("data artifact is not readable safetensors") from exc
    if tensor.dtype != _torch().int32 or tensor.ndim != 2:
        raise DataArtifactCorruptionError("data artifact must contain one rank-2 int32 tensor")
    if tensor.shape[0] < 1 or tensor.shape[1] != int(recipe["block_size"]):
        raise DataArtifactCorruptionError("data artifact tensor shape does not match config")
    token_min = int(tensor.min().item())
    token_max = int(tensor.max().item())
    if (token_min, token_max) != (recorded_min, recorded_max):
        raise DataArtifactCorruptionError("data artifact token range metadata is inconsistent")
    if not 0 <= token_min <= token_max < vocab_size or not 0 <= eos_token_id < vocab_size:
        raise DataArtifactCorruptionError("data artifact tokens are outside the vocabulary")
    return PreparedDataArtifact(
        payload_path=path,
        recipe=recipe,
        block_count=int(tensor.shape[0]),
        block_size=int(tensor.shape[1]),
        tokenizer_eos_token_id=eos_token_id,
        tokenizer_vocab_size=vocab_size,
        cache_status=cache_status,
    )


def _publish_artifact(
    path: Path,
    recipe: dict[str, Any],
    built: BlockBuildResult,
    *,
    fault_hook: Callable[[str], None] | None,
) -> PreparedDataArtifact:
    """Write, validate, fsync, and create-no-replace one same-directory artifact."""

    from safetensors.torch import save

    tensor = built.input_ids.detach().cpu().contiguous()
    if tensor.dtype != _torch().int32 or tensor.ndim != 2:
        raise DataArtifactError("builder must return a rank-2 int32 tensor")
    if tensor.shape[0] < 1 or tensor.shape[1] != int(recipe["block_size"]):
        raise DataArtifactError("builder tensor shape does not match the recipe")
    if (
        isinstance(built.tokenizer_eos_token_id, bool)
        or not isinstance(built.tokenizer_eos_token_id, int)
        or isinstance(built.tokenizer_vocab_size, bool)
        or not isinstance(built.tokenizer_vocab_size, int)
        or built.tokenizer_vocab_size < 1
    ):
        raise DataArtifactError("builder tokenizer metadata is invalid")
    token_min = int(tensor.min().item())
    token_max = int(tensor.max().item())
    if not 0 <= token_min <= token_max < built.tokenizer_vocab_size:
        raise DataArtifactError("builder token range is outside the tokenizer vocabulary")
    if not 0 <= built.tokenizer_eos_token_id < built.tokenizer_vocab_size:
        raise DataArtifactError("builder EOS is outside the tokenizer vocabulary")
    metadata = {
        "data_recipe": json.dumps(recipe, sort_keys=True, separators=(",", ":")),
        "tokenizer_eos_token_id": str(built.tokenizer_eos_token_id),
        "tokenizer_vocab_size": str(built.tokenizer_vocab_size),
        "token_min": str(token_min),
        "token_max": str(token_max),
    }
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    temporary = Path(temporary_name)
    try:
        payload = save({"input_ids": tensor}, metadata=metadata)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fchmod(handle.fileno(), 0o444)
            os.fsync(handle.fileno())
        _validate_artifact(temporary, recipe, cache_status="built")
        _call_fault(fault_hook, "after_temporary_fsync")
        try:
            os.link(temporary, path, follow_symlinks=False)
        except FileExistsError:
            return _validate_artifact(path, recipe, cache_status="hit")
        _call_fault(fault_hook, "after_create")
        fsync_directory(path.parent)
        _call_fault(fault_hook, "after_directory_fsync")
        return _validate_artifact(path, recipe, cache_status="built")
    finally:
        temporary.unlink(missing_ok=True)


def _build_huggingface_blocks(config: "Config", hf_cache_dir: Path) -> BlockBuildResult:
    """Load, tokenize, EOS-concatenate, and chunk one configured text split."""

    from datasets import load_dataset

    from ..modeling.hf_model import load_tokenizer

    hf_cache_dir.mkdir(parents=True, exist_ok=True)
    tokenizer = load_tokenizer(config.model)
    eos_token_id = getattr(tokenizer, "eos_token_id", None)
    if isinstance(eos_token_id, bool) or not isinstance(eos_token_id, int) or eos_token_id < 0:
        raise DataArtifactError("tokenizer must define a nonnegative integer EOS token ID")
    vocab_size = len(tokenizer)
    if isinstance(vocab_size, bool) or not isinstance(vocab_size, int) or vocab_size < 1:
        raise DataArtifactError("tokenizer vocabulary size is invalid")
    dataset = load_dataset(
        config.data.dataset_name,
        config.data.dataset_config_name,
        revision=config.data.revision,
        split=config.data.train_split,
        cache_dir=str(hf_cache_dir),
        trust_remote_code=config.model.trust_remote_code,
    )
    tokens: list[int] = []
    for row in dataset:
        text = row.get("text") if isinstance(row, dict) else None
        if not text:
            continue
        encoded = tokenizer(text, add_special_tokens=False)
        row_tokens = encoded.get("input_ids") if isinstance(encoded, Mapping) else None
        if not isinstance(row_tokens, Sequence) or isinstance(row_tokens, (str, bytes)):
            raise DataArtifactError("tokenizer returned invalid input_ids")
        for token in row_tokens:
            if isinstance(token, bool) or not isinstance(token, int):
                raise DataArtifactError("tokenizer returned a non-integer token ID")
            if not 0 <= token < vocab_size:
                raise DataArtifactError("tokenizer returned a token outside its vocabulary")
            tokens.append(token)
        tokens.append(eos_token_id)
    block_size = int(config.data.block_size)
    usable = len(tokens) // block_size * block_size
    if usable == 0:
        raise DataArtifactError("preprocessing produced no complete token blocks")
    tensor = _torch().tensor(tokens[:usable], dtype=_torch().int32).reshape(-1, block_size)
    return BlockBuildResult(
        input_ids=tensor,
        tokenizer_eos_token_id=eos_token_id,
        tokenizer_vocab_size=vocab_size,
    )


def _reject_symlinks(path: Path) -> None:
    """Reject every existing symlink component beneath an absolute path."""

    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        if current.is_symlink():
            raise DataArtifactError(f"data artifact path contains a symlink: {current}")


def _metadata_int(metadata: dict[str, str], name: str, *, minimum: int) -> int:
    """Decode one canonical decimal metadata integer with a lower bound."""

    value = metadata.get(name)
    if not isinstance(value, str) or not value.isdigit() or str(int(value)) != value:
        raise DataArtifactCorruptionError(f"data artifact metadata {name} is invalid")
    parsed = int(value)
    if parsed < minimum:
        raise DataArtifactCorruptionError(f"data artifact metadata {name} is invalid")
    return parsed


def _call_fault(fault_hook: Callable[[str], None] | None, boundary: str) -> None:
    """Invoke deterministic crash instrumentation at one publication boundary."""

    if fault_hook is not None:
        fault_hook(boundary)


def _torch() -> Any:
    """Import Torch only inside the compute-side data path."""

    import torch

    return torch
