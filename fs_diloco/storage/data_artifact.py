"""Immutable global preprocessing artifacts and run-local data bindings."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
import stat
import tempfile
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any

from .atomic_io import fsync_directory, publish_immutable_bytes

if TYPE_CHECKING:
    import torch

    from ..core.config import Config
    from ..core.run_descriptor import LoadedRunDescriptor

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
_MANIFEST_FIELDS = {
    "recipe",
    "recipe_sha256",
    "payload_relative_path",
    "payload_size_bytes",
    "payload_sha256",
    "tensor_name",
    "tensor_dtype",
    "tensor_shape",
    "block_count",
    "block_size",
    "tokenizer_eos_token_id",
    "tokenizer_vocab_size",
    "token_min",
    "token_max",
    "preprocessing_contract",
    "manifest_sha256",
}
_BINDING_FIELDS = {
    "run_id",
    "descriptor_sha256",
    "cache_root",
    "recipe_sha256",
    "manifest_relative_path",
    "payload_relative_path",
    "payload_sha256",
    "payload_size_bytes",
    "block_count",
    "block_size",
    "manifest_sha256",
    "binding_sha256",
}


class DataArtifactError(RuntimeError):
    """Base failure for the global preprocessing artifact contract."""


class DataArtifactCorruptionError(DataArtifactError):
    """Report a completed artifact that failed strict validation."""


@dataclass(frozen=True)
class BlockBuildResult:
    """Carry one deterministic preprocessing result into atomic publication."""

    input_ids: "torch.Tensor"  # Contiguous two-dimensional CPU int32 tensor.
    tokenizer_eos_token_id: int  # EOS appended after every retained text row.
    tokenizer_vocab_size: int  # Exclusive upper bound for every token ID.


@dataclass(frozen=True)
class PreparedDataArtifact:
    """Describe one strictly validated completed cache entry."""

    cache_root: Path  # Canonical shared cache root from the resolved config.
    recipe: dict[str, Any]  # Canonical logical preprocessing recipe.
    recipe_sha256: str  # Content address of ``recipe``.
    manifest_path: Path  # Immutable completion marker.
    payload_path: Path  # Immutable safetensors payload.
    manifest_sha256: str  # Self-checksum stored by the manifest.
    payload_sha256: str  # Exact serialized payload identity.
    payload_size_bytes: int  # Exact serialized payload size.
    block_count: int  # Number of random-access token blocks.
    block_size: int  # Tokens in each block.
    cache_status: str  # ``hit``, ``built``, or ``rebuilt`` for telemetry.


@dataclass(frozen=True)
class DataArtifactBinding:
    """Bind one immutable run descriptor to one global cache artifact."""

    payload: dict[str, Any]  # Exact strict binding JSON object.
    artifact: PreparedDataArtifact  # Artifact validated against the binding.


class DataArtifactReader:
    """Keep a read-only safetensors mapping alive for indexed batch reads."""

    def __init__(self, artifact: PreparedDataArtifact) -> None:
        """Open and retain the exact payload already validated by its manifest."""

        from safetensors import safe_open

        self.artifact = artifact
        self._context = safe_open(
            str(artifact.payload_path),
            framework="pt",
            device="cpu",
        )
        self._handle = self._context.__enter__()
        try:
            self._tensor = self._handle.get_tensor("input_ids")
            _validate_open_tensor(self._tensor, _read_manifest(artifact.manifest_path))
        except BaseException:
            self._context.__exit__(None, None, None)
            raise
        self._closed = False

    @property
    def block_count(self) -> int:
        """Return the finite number of indexed blocks."""

        return self.artifact.block_count

    def read_blocks(self, indices: Sequence[int]) -> "torch.Tensor":
        """Copy only the requested block rows into a CPU ``torch.long`` tensor."""

        if self._closed:
            raise RuntimeError("data artifact reader is closed")
        normalized: list[int] = []
        for index in indices:
            if isinstance(index, bool) or not isinstance(index, int):
                raise TypeError("block indices must be integers")
            if not 0 <= index < self.block_count:
                raise IndexError("block index is outside the immutable artifact")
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


def dataset_recipe_identity(config: "Config") -> dict[str, Any]:
    """Return the shared descriptor, recipe, and cursor data identity fields."""

    return {
        "dataset_name": config.data.dataset_name,
        "dataset_config_name": config.data.dataset_config_name,
        "dataset_revision": config.data.revision,
        "split": config.data.train_split,
        "tokenizer_name_or_path": config.model.name_or_path,
        "tokenizer_revision": config.model.tokenizer_revision or config.model.revision,
        "trust_remote_code": config.model.trust_remote_code,
        "block_size": config.data.block_size,
    }


def build_data_recipe(config: "Config") -> dict[str, Any]:
    """Build the sole logical recipe for one real dataset payload."""

    if config.data.dataset_name == "synthetic":
        raise ValueError("synthetic data has no finite preprocessing recipe")
    return {
        **dataset_recipe_identity(config),
        "preprocessing_contract": dict(PREPROCESSING_CONTRACT),
        "payload_contract": dict(PAYLOAD_CONTRACT),
    }


def recipe_sha256(recipe: dict[str, Any]) -> str:
    """Hash canonical JSON bytes for one exact recipe."""

    return hashlib.sha256(_canonical(recipe)).hexdigest()


def prepare_data_artifact(
    config: "Config",
    *,
    block_builder: Callable[["Config", Path], BlockBuildResult] | None = None,
    expected_payload_sha256: str | None = None,
    fault_hook: Callable[[str], None] | None = None,
    progress_hook: Callable[[str], None] | None = None,
) -> PreparedDataArtifact:
    """Return a valid cache hit or build one artifact under a per-recipe flock.

    The caller must be the current leader Syncer. The filesystem lock only
    serializes builders; leader authority still fences run-local publication.
    """

    recipe = build_data_recipe(config)
    digest = recipe_sha256(recipe)
    cache_root = _validated_cache_root(config, writable=True)
    try:
        return _lookup_artifact(cache_root, recipe, cache_status="hit")
    except FileNotFoundError:
        pass
    except DataArtifactCorruptionError:
        pass

    lock_path = cache_root / "preprocessed_blocks" / "locks" / digest[:2] / f"{digest}.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    _reject_symlink_path(lock_path.parent)
    lock_descriptor = os.open(
        lock_path,
        os.O_RDWR | os.O_CREAT | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0),
        0o600,
    )
    try:
        fcntl.flock(lock_descriptor, fcntl.LOCK_EX)
        try:
            return _lookup_artifact(cache_root, recipe, cache_status="hit")
        except FileNotFoundError:
            replacing_corruption = False
        except DataArtifactCorruptionError:
            replacing_corruption = True
            if expected_payload_sha256 is None:
                try:
                    previous = _read_manifest(_recipe_dir(cache_root, digest) / "manifest.json")
                except (OSError, DataArtifactCorruptionError):
                    previous = None
                if previous is not None:
                    expected_payload_sha256 = str(previous["payload_sha256"])
            _quarantine_recipe(cache_root, digest)
        _cleanup_recipe_temporaries(cache_root, digest)
        final_dir = _recipe_dir(cache_root, digest)
        if final_dir.exists() or final_dir.is_symlink():
            replacing_corruption = True
            _quarantine_recipe(cache_root, digest)
        _call_fault(progress_hook, "build_started")
        built = (block_builder or _build_huggingface_blocks)(
            config,
            cache_root / "huggingface",
        )
        artifact = _publish_built_artifact(
            cache_root,
            recipe,
            built,
            expected_payload_sha256=expected_payload_sha256,
            cache_status="rebuilt" if replacing_corruption else "built",
            fault_hook=fault_hook,
        )
        return artifact
    finally:
        os.close(lock_descriptor)


def load_data_artifact(config: "Config") -> PreparedDataArtifact:
    """Read one completed artifact without creating, repairing, or quarantining it."""

    cache_root = _validated_cache_root(config, writable=False)
    recipe = build_data_recipe(config)
    return _lookup_artifact(cache_root, recipe, cache_status="hit")


def publish_data_artifact_binding(
    loaded: "LoadedRunDescriptor",
    artifact: PreparedDataArtifact,
) -> DataArtifactBinding:
    """Create or exactly replay the immutable run-local data binding."""

    expected_recipe = build_data_recipe(loaded.config)
    if artifact.recipe != expected_recipe or artifact.recipe_sha256 != recipe_sha256(
        expected_recipe
    ):
        raise DataArtifactError("artifact recipe does not match the run descriptor")
    cache_root = _validated_cache_root(loaded.config, writable=False)
    if artifact.cache_root != cache_root:
        raise DataArtifactError("artifact cache root does not match resolved config")
    payload: dict[str, Any] = {
        "run_id": str(loaded.descriptor["run_id"]),
        "descriptor_sha256": str(loaded.descriptor["descriptor_sha256"]),
        "cache_root": str(cache_root),
        "recipe_sha256": artifact.recipe_sha256,
        "manifest_relative_path": artifact.manifest_path.relative_to(cache_root).as_posix(),
        "payload_relative_path": artifact.payload_path.relative_to(cache_root).as_posix(),
        "payload_sha256": artifact.payload_sha256,
        "payload_size_bytes": artifact.payload_size_bytes,
        "block_count": artifact.block_count,
        "block_size": artifact.block_size,
        "manifest_sha256": artifact.manifest_sha256,
    }
    payload["binding_sha256"] = hashlib.sha256(_canonical(payload)).hexdigest()
    _validate_binding_payload(payload)
    publication = publish_immutable_bytes(
        loaded.paths.data_artifact_json,
        _canonical(payload) + b"\n",
    )
    if publication.sha256 != hashlib.sha256(_canonical(payload) + b"\n").hexdigest():
        raise DataArtifactError("published data binding bytes changed unexpectedly")
    return load_data_artifact_binding(loaded)


def read_data_artifact_binding_payload(loaded: "LoadedRunDescriptor") -> dict[str, Any]:
    """Validate binding identity without requiring its cache target to be healthy."""

    payload = _read_immutable_json(loaded.paths.data_artifact_json)
    _validate_binding_payload(payload)
    expected = {
        "run_id": str(loaded.descriptor["run_id"]),
        "descriptor_sha256": str(loaded.descriptor["descriptor_sha256"]),
    }
    for name, value in expected.items():
        if payload[name] != value:
            raise DataArtifactError(f"data binding {name} does not match descriptor")
    cache_root = _validated_cache_root(loaded.config, writable=False)
    if payload["cache_root"] != str(cache_root):
        raise DataArtifactError("data binding cache root does not match resolved config")
    recipe = build_data_recipe(loaded.config)
    if payload["recipe_sha256"] != recipe_sha256(recipe):
        raise DataArtifactError("data binding recipe does not match descriptor")
    return payload


def load_data_artifact_binding(loaded: "LoadedRunDescriptor") -> DataArtifactBinding:
    """Strictly validate the run-local binding and its global cache target."""

    payload = read_data_artifact_binding_payload(loaded)
    cache_root = _validated_cache_root(loaded.config, writable=False)
    recipe = build_data_recipe(loaded.config)
    artifact = _lookup_artifact(cache_root, recipe, cache_status="hit")
    checks = {
        "manifest_relative_path": artifact.manifest_path.relative_to(cache_root).as_posix(),
        "payload_relative_path": artifact.payload_path.relative_to(cache_root).as_posix(),
        "payload_sha256": artifact.payload_sha256,
        "payload_size_bytes": artifact.payload_size_bytes,
        "block_count": artifact.block_count,
        "block_size": artifact.block_size,
        "manifest_sha256": artifact.manifest_sha256,
    }
    mismatches = {
        name: (payload[name], value) for name, value in checks.items() if payload[name] != value
    }
    if mismatches:
        raise DataArtifactCorruptionError(f"data binding target mismatch: {mismatches}")
    return DataArtifactBinding(payload=payload, artifact=artifact)


def _validated_cache_root(config: "Config", *, writable: bool) -> Path:
    """Validate the configured canonical shared cache root and fixed subtrees."""

    if config.data.cache_dir is None:
        raise DataArtifactError("resolved data.cache_dir is required")
    root = Path(config.data.cache_dir)
    if not root.is_absolute() or root != root.resolve(strict=False):
        raise DataArtifactError("data.cache_dir must be an absolute canonical path")
    if writable:
        root.mkdir(parents=True, exist_ok=True)
    if not root.is_dir():
        raise DataArtifactError("data.cache_dir is not a directory")
    _reject_symlink_path(root)
    for relative in ("huggingface", "preprocessed_blocks", "preprocessed_blocks/quarantine"):
        directory = root / relative
        if writable:
            directory.mkdir(parents=True, exist_ok=True)
        if not directory.is_dir() or directory.is_symlink():
            raise DataArtifactError(f"cache subtree is invalid: {relative}")
    if writable and not os.access(root, os.W_OK | os.X_OK):
        raise PermissionError("data.cache_dir is not writable by the Syncer")
    return root


def _reject_symlink_path(path: Path) -> None:
    """Reject every existing symlink component in one canonical path."""

    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        if current.exists() and current.is_symlink():
            raise DataArtifactError(f"cache path contains a symlink: {current}")


def _recipe_dir(cache_root: Path, digest: str) -> Path:
    """Return the unique final directory for one recipe digest."""

    return cache_root / "preprocessed_blocks" / digest[:2] / digest


def _lookup_artifact(
    cache_root: Path,
    recipe: dict[str, Any],
    *,
    cache_status: str,
) -> PreparedDataArtifact:
    """Open and validate one completed manifest without mutating cache state."""

    digest = recipe_sha256(recipe)
    directory = _recipe_dir(cache_root, digest)
    manifest_path = directory / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(manifest_path)
    if not directory.is_dir() or directory.is_symlink():
        raise DataArtifactCorruptionError("cache recipe entry is not a plain directory")
    _reject_symlink_path(directory)
    manifest = _read_manifest(manifest_path)
    if manifest["recipe"] != recipe or manifest["recipe_sha256"] != digest:
        raise DataArtifactCorruptionError("cache manifest recipe identity mismatch")
    payload_relative = _safe_relative_path(manifest["payload_relative_path"])
    if payload_relative != PurePosixPath("blocks.safetensors"):
        raise DataArtifactCorruptionError("cache payload path is not the fixed current path")
    payload_path = directory / payload_relative.as_posix()
    _validate_payload(payload_path, manifest)
    return PreparedDataArtifact(
        cache_root=cache_root,
        recipe=recipe,
        recipe_sha256=digest,
        manifest_path=manifest_path,
        payload_path=payload_path,
        manifest_sha256=str(manifest["manifest_sha256"]),
        payload_sha256=str(manifest["payload_sha256"]),
        payload_size_bytes=int(manifest["payload_size_bytes"]),
        block_count=int(manifest["block_count"]),
        block_size=int(manifest["block_size"]),
        cache_status=cache_status,
    )


def _read_manifest(path: Path) -> dict[str, Any]:
    """Read and validate the exact immutable manifest schema and self-hash."""

    try:
        manifest = _read_immutable_json(path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise DataArtifactCorruptionError("cache manifest is unreadable") from exc
    if set(manifest) != _MANIFEST_FIELDS:
        raise DataArtifactCorruptionError("cache manifest fields are invalid")
    _validate_sha(manifest.get("recipe_sha256"), "recipe_sha256")
    _validate_sha(manifest.get("payload_sha256"), "payload_sha256")
    _validate_sha(manifest.get("manifest_sha256"), "manifest_sha256")
    expected = hashlib.sha256(
        _canonical({key: value for key, value in manifest.items() if key != "manifest_sha256"})
    ).hexdigest()
    if manifest["manifest_sha256"] != expected:
        raise DataArtifactCorruptionError("cache manifest self-checksum mismatch")
    if manifest["preprocessing_contract"] != PREPROCESSING_CONTRACT:
        raise DataArtifactCorruptionError("cache preprocessing contract mismatch")
    if manifest["tensor_name"] != "input_ids" or manifest["tensor_dtype"] != "int32":
        raise DataArtifactCorruptionError("cache tensor name or dtype mismatch")
    for name in (
        "payload_size_bytes",
        "block_count",
        "block_size",
        "tokenizer_eos_token_id",
        "tokenizer_vocab_size",
        "token_min",
        "token_max",
    ):
        _strict_int(manifest.get(name), name, minimum=0)
    if manifest["payload_size_bytes"] < 1 or manifest["block_count"] < 1:
        raise DataArtifactCorruptionError("cache payload and block count must be non-empty")
    if manifest["block_size"] < 2:
        raise DataArtifactCorruptionError("cache block size is invalid")
    if manifest["tensor_shape"] != [manifest["block_count"], manifest["block_size"]]:
        raise DataArtifactCorruptionError("cache tensor shape does not match block metadata")
    if manifest["tokenizer_vocab_size"] < 1:
        raise DataArtifactCorruptionError("cache tokenizer vocabulary is invalid")
    if not (0 <= manifest["token_min"] <= manifest["token_max"] < manifest["tokenizer_vocab_size"]):
        raise DataArtifactCorruptionError("cache token range is invalid")
    if not 0 <= manifest["tokenizer_eos_token_id"] < manifest["tokenizer_vocab_size"]:
        raise DataArtifactCorruptionError("cache tokenizer EOS is invalid")
    return manifest


def _read_immutable_json(path: Path) -> dict[str, Any]:
    """Read one bounded, non-writable, no-follow regular JSON file."""

    descriptor = os.open(
        path,
        os.O_RDONLY
        | getattr(os, "O_CLOEXEC", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0),
    )
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o222:
            raise ValueError("immutable JSON must be a non-writable regular file")
        if metadata.st_size > 1024 * 1024:
            raise ValueError("immutable JSON exceeds the bounded manifest size")
        content = bytearray()
        offset = 0
        while offset < metadata.st_size:
            chunk = os.pread(descriptor, metadata.st_size - offset, offset)
            if not chunk:
                raise OSError("immutable JSON ended before its recorded size")
            content.extend(chunk)
            offset += len(chunk)
        named = path.lstat()
        final = os.fstat(descriptor)
        if (named.st_dev, named.st_ino) != (final.st_dev, final.st_ino):
            raise ValueError("immutable JSON path changed during read")
    finally:
        os.close(descriptor)
    parsed = json.loads(content)
    if not isinstance(parsed, dict):
        raise ValueError("immutable JSON must contain an object")
    return parsed


def _validate_payload(path: Path, manifest: dict[str, Any]) -> None:
    """Validate immutable payload bytes, safetensors schema, and token range."""

    descriptor = os.open(
        path,
        os.O_RDONLY
        | getattr(os, "O_CLOEXEC", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0),
    )
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o222:
            raise DataArtifactCorruptionError("cache payload must be a non-writable regular file")
        if metadata.st_size != manifest["payload_size_bytes"]:
            raise DataArtifactCorruptionError("cache payload size mismatch")
        digest = hashlib.sha256()
        offset = 0
        while offset < metadata.st_size:
            chunk = os.pread(descriptor, min(1024 * 1024, metadata.st_size - offset), offset)
            if not chunk:
                raise DataArtifactCorruptionError("cache payload ended before its recorded size")
            digest.update(chunk)
            offset += len(chunk)
        if digest.hexdigest() != manifest["payload_sha256"]:
            raise DataArtifactCorruptionError("cache payload checksum mismatch")
        named = path.lstat()
        final = os.fstat(descriptor)
        if (named.st_dev, named.st_ino) != (final.st_dev, final.st_ino):
            raise DataArtifactCorruptionError("cache payload path changed during validation")
    except OSError as exc:
        raise DataArtifactCorruptionError("cache payload is unreadable") from exc
    finally:
        os.close(descriptor)

    from safetensors import safe_open

    try:
        with safe_open(str(path), framework="pt", device="cpu") as handle:
            if list(handle.keys()) != ["input_ids"]:
                raise DataArtifactCorruptionError("cache payload tensor set is invalid")
            tensor = handle.get_tensor("input_ids")
            _validate_open_tensor(tensor, manifest)
    except DataArtifactCorruptionError:
        raise
    except Exception as exc:
        raise DataArtifactCorruptionError("cache safetensors payload is invalid") from exc


def _validate_open_tensor(tensor: "torch.Tensor", manifest: dict[str, Any]) -> None:
    """Validate the mapped tensor schema and exact declared token extrema."""

    torch = _torch()
    if tensor.dtype != torch.int32 or list(tensor.shape) != manifest["tensor_shape"]:
        raise DataArtifactCorruptionError("cache tensor schema mismatch")
    actual_min = int(tensor.min().item())
    actual_max = int(tensor.max().item())
    if actual_min != manifest["token_min"] or actual_max != manifest["token_max"]:
        raise DataArtifactCorruptionError("cache tensor token range does not match manifest")


def _build_huggingface_blocks(config: "Config", hf_cache_dir: Path) -> BlockBuildResult:
    """Load, tokenize, EOS-concatenate, and chunk one immutable text split."""

    from datasets import load_dataset

    from ..modeling.hf_identity import reject_local_reference
    from ..modeling.hf_model import load_tokenizer

    reject_local_reference(str(config.data.dataset_name), kind="dataset")
    hf_cache_dir.mkdir(parents=True, exist_ok=True)
    tokenizer = load_tokenizer(config.model)
    eos_token_id = getattr(tokenizer, "eos_token_id", None)
    if isinstance(eos_token_id, bool) or not isinstance(eos_token_id, int) or eos_token_id < 0:
        raise DataArtifactError("tokenizer must define a nonnegative integer EOS token ID")
    vocab_size_value = len(tokenizer)
    if isinstance(vocab_size_value, bool) or not isinstance(vocab_size_value, int):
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
            if not 0 <= token < vocab_size_value:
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
        tokenizer_vocab_size=vocab_size_value,
    )


def _publish_built_artifact(
    cache_root: Path,
    recipe: dict[str, Any],
    built: BlockBuildResult,
    *,
    expected_payload_sha256: str | None,
    cache_status: str,
    fault_hook: Callable[[str], None] | None,
) -> PreparedDataArtifact:
    """Publish payload first and immutable manifest last in the final directory."""

    from safetensors.torch import save_file

    tensor = built.input_ids.detach().cpu().contiguous()
    if tensor.dtype != _torch().int32 or tensor.ndim != 2:
        raise DataArtifactError("builder must return a two-dimensional int32 tensor")
    if tensor.shape[0] < 1 or tensor.shape[1] != int(recipe["block_size"]):
        raise DataArtifactError("builder tensor shape does not match recipe")
    token_min = int(tensor.min().item())
    token_max = int(tensor.max().item())
    if not 0 <= token_min <= token_max < built.tokenizer_vocab_size:
        raise DataArtifactError("builder token range is outside the tokenizer vocabulary")
    digest = recipe_sha256(recipe)
    prefix = _recipe_dir(cache_root, digest).parent
    prefix.mkdir(parents=True, exist_ok=True)
    _reject_symlink_path(prefix)
    staging = Path(tempfile.mkdtemp(prefix=f".{digest}.tmp.", dir=prefix))
    payload = staging / "blocks.safetensors"
    save_file({"input_ids": tensor}, str(payload))
    with payload.open("rb") as handle:
        os.fsync(handle.fileno())
    os.chmod(payload, 0o444)
    payload_size = payload.stat().st_size
    payload_sha = _sha256_path(payload)
    if expected_payload_sha256 is not None and payload_sha != expected_payload_sha256:
        raise DataArtifactCorruptionError(
            "deterministic rebuild payload differs from the previously bound identity"
        )
    _call_fault(fault_hook, "after_payload_written")
    final_dir = _recipe_dir(cache_root, digest)
    os.rename(staging, final_dir)
    fsync_directory(prefix)
    _call_fault(fault_hook, "after_payload_published")
    manifest: dict[str, Any] = {
        "recipe": recipe,
        "recipe_sha256": digest,
        "payload_relative_path": "blocks.safetensors",
        "payload_size_bytes": payload_size,
        "payload_sha256": payload_sha,
        "tensor_name": "input_ids",
        "tensor_dtype": "int32",
        "tensor_shape": [int(tensor.shape[0]), int(tensor.shape[1])],
        "block_count": int(tensor.shape[0]),
        "block_size": int(tensor.shape[1]),
        "tokenizer_eos_token_id": built.tokenizer_eos_token_id,
        "tokenizer_vocab_size": built.tokenizer_vocab_size,
        "token_min": token_min,
        "token_max": token_max,
        "preprocessing_contract": dict(PREPROCESSING_CONTRACT),
    }
    manifest["manifest_sha256"] = hashlib.sha256(_canonical(manifest)).hexdigest()
    _call_fault(fault_hook, "before_manifest")
    publish_immutable_bytes(final_dir / "manifest.json", _canonical(manifest) + b"\n")
    fsync_directory(final_dir)
    _call_fault(fault_hook, "after_manifest")
    return _lookup_artifact(cache_root, recipe, cache_status=cache_status)


def _cleanup_recipe_temporaries(cache_root: Path, digest: str) -> None:
    """Remove incomplete same-recipe staging directories while holding its flock."""

    prefix = _recipe_dir(cache_root, digest).parent
    if not prefix.exists():
        return
    for path in prefix.glob(f".{digest}.tmp.*"):
        if path.is_symlink() or path.is_file():
            path.unlink(missing_ok=True)
        elif path.is_dir():
            shutil.rmtree(path)
    fsync_directory(prefix)


def _quarantine_recipe(cache_root: Path, digest: str) -> None:
    """Move one invalid final recipe entry aside without deleting evidence."""

    final = _recipe_dir(cache_root, digest)
    if not final.exists() and not final.is_symlink():
        return
    quarantine = cache_root / "preprocessed_blocks" / "quarantine"
    quarantine.mkdir(parents=True, exist_ok=True)
    target = quarantine / f"{digest}.{uuid.uuid4()}"
    os.replace(final, target)
    fsync_directory(final.parent)
    fsync_directory(quarantine)


def _validate_binding_payload(payload: dict[str, Any]) -> None:
    """Reject every binding outside the sole current immutable schema."""

    if set(payload) != _BINDING_FIELDS:
        raise DataArtifactError("data binding fields are invalid")
    for name in ("recipe_sha256", "payload_sha256", "manifest_sha256", "binding_sha256"):
        _validate_sha(payload.get(name), name)
    expected = hashlib.sha256(
        _canonical({key: value for key, value in payload.items() if key != "binding_sha256"})
    ).hexdigest()
    if payload["binding_sha256"] != expected:
        raise DataArtifactError("data binding self-checksum mismatch")
    for name in ("run_id", "descriptor_sha256", "cache_root"):
        if not isinstance(payload.get(name), str) or not payload[name]:
            raise DataArtifactError(f"data binding {name} is invalid")
    _validate_sha(payload["descriptor_sha256"], "descriptor_sha256")
    cache_root = Path(payload["cache_root"])
    if not cache_root.is_absolute() or cache_root != cache_root.resolve(strict=False):
        raise DataArtifactError("data binding cache root is not canonical")
    for name in ("manifest_relative_path", "payload_relative_path"):
        _safe_relative_path(payload.get(name))
    for name in ("payload_size_bytes", "block_count", "block_size"):
        _strict_int(payload.get(name), name, minimum=1)


def _safe_relative_path(value: Any) -> PurePosixPath:
    """Parse one canonical cache-relative POSIX path without traversal."""

    if not isinstance(value, str) or not value or value.startswith("/") or "\\" in value:
        raise DataArtifactCorruptionError("cache artifact path must be relative POSIX")
    path = PurePosixPath(value)
    if any(part in {"", ".", ".."} for part in path.parts):
        raise DataArtifactCorruptionError("cache artifact path is not canonical")
    return path


def _validate_sha(value: Any, name: str) -> None:
    """Validate one lowercase SHA-256 string."""

    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(character not in "0123456789abcdef" for character in value)
    ):
        raise DataArtifactCorruptionError(f"{name} must be a lowercase SHA-256 digest")


def _strict_int(value: Any, name: str, *, minimum: int) -> int:
    """Validate one non-boolean integer lower bound."""

    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise DataArtifactCorruptionError(f"{name} must be an integer >= {minimum}")
    return value


def _sha256_path(path: Path) -> str:
    """Hash one locally built immutable payload."""

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical(value: Any) -> bytes:
    """Serialize one identity object using the repository canonical JSON form."""

    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _call_fault(fault_hook: Callable[[str], None] | None, boundary: str) -> None:
    """Invoke a deterministic crash-test seam when configured."""

    if fault_hook is not None:
        fault_hook(boundary)


def _torch() -> Any:
    """Import Torch only inside the runtime data-artifact path."""

    import torch

    return torch
