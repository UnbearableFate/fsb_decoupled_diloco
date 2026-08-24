"""Load the minimal immutable contract required for safe actor startup."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..storage.atomic_io import read_json, sha256_file
from ..storage.paths import RunPaths
from ..storage.run_initializer import validate_completed_run_for_actor
from .config import Config, load_config


def _sha256_json_without(payload: dict[str, Any], field: str) -> str:
    """Hash one canonical JSON object while excluding its checksum field."""

    content = {key: value for key, value in payload.items() if key != field}
    data = json.dumps(content, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def descriptor_dataset_identity(config: Config) -> dict[str, Any]:
    """Return the immutable tokenized-dataset identity that fences data cursors."""

    return {
        "dataset_name": config.data.dataset_name,
        "dataset_config_name": config.data.dataset_config_name,
        "revision": config.data.revision,
        "train_split": config.data.train_split,
        "block_size": config.data.block_size,
        "tokenizer_name_or_path": config.model.name_or_path,
        "tokenizer_revision": config.model.tokenizer_revision or config.model.revision,
    }


def _validate_descriptor_shape(descriptor: dict[str, Any]) -> None:
    """Reject descriptors outside the minimal current startup contract."""

    required = {
        "run_id",
        "created_at",
        "dataset_identity",
        "shared_root",
        "resolved_config_path",
        "resolved_config_sha256",
        "bootstrap_slots",
        "stream_pool_size",
        "descriptor_sha256",
    }
    if set(descriptor) != required:
        missing = sorted(required - set(descriptor))
        unknown = sorted(set(descriptor) - required)
        raise RuntimeError(
            f"run descriptor fields are invalid: missing={missing}, unknown={unknown}"
        )
    created_at = descriptor["created_at"]
    if (
        isinstance(created_at, bool)
        or not isinstance(created_at, (int, float))
        or not math.isfinite(float(created_at))
        or float(created_at) < 0.0
    ):
        raise RuntimeError("run descriptor created_at is invalid")
    pool_size = descriptor["stream_pool_size"]
    bootstrap_slots = descriptor["bootstrap_slots"]
    if isinstance(pool_size, bool) or not isinstance(pool_size, int) or pool_size < 1:
        raise RuntimeError("run descriptor stream_pool_size is invalid")
    if (
        isinstance(bootstrap_slots, bool)
        or not isinstance(bootstrap_slots, int)
        or not 0 <= bootstrap_slots <= pool_size
    ):
        raise RuntimeError("run descriptor bootstrap_slots is invalid")


@dataclass(frozen=True)
class LoadedRunDescriptor:
    """Bundle the validated startup objects consumed by one actor."""

    paths: RunPaths  # Canonical paths under the validated run root.
    descriptor: dict[str, Any]  # Exact minimal descriptor payload.
    config: Config  # Immutable resolved configuration bound by checksum.
    identity: "DescriptorAuthorityIdentity"  # Identity accepted by SQLite authority.


@dataclass(frozen=True)
class DescriptorAuthorityIdentity:
    """Carry the minimal identity shared by descriptor and authority."""

    run_id: str  # Logical run identifier.
    config_sha256: str  # Digest of the canonical resolved configuration.

    def as_dict(self) -> dict[str, str]:
        """Return keyword arguments accepted by ``AuthorityIdentity``."""

        return {
            "run_id": self.run_id,
            "config_sha256": self.config_sha256,
        }


def load_run_descriptor(
    shared_root: str | Path,
    *,
    expected_run_id: str | None = None,
    expected_descriptor_sha256: str | None = None,
) -> LoadedRunDescriptor:
    """Load and cross-check the immutable config and run identity."""

    paths = RunPaths(Path(shared_root).resolve())
    descriptor = read_json(paths.run_descriptor_json)
    _validate_descriptor_shape(descriptor)
    recorded_descriptor_sha = str(descriptor.get("descriptor_sha256", ""))
    actual_descriptor_sha = _sha256_json_without(descriptor, "descriptor_sha256")
    if not recorded_descriptor_sha or recorded_descriptor_sha != actual_descriptor_sha:
        raise RuntimeError("run descriptor self-checksum mismatch")
    if (
        expected_descriptor_sha256 is not None
        and actual_descriptor_sha != expected_descriptor_sha256
    ):
        raise RuntimeError("run descriptor does not match the submitted job identity")
    checks = {"shared_root": str(paths.shared_root)}
    if expected_run_id is not None:
        checks["run_id"] = expected_run_id
    mismatches = {
        key: (descriptor.get(key), expected)
        for key, expected in checks.items()
        if descriptor.get(key) != expected
    }
    if mismatches:
        raise RuntimeError(f"run descriptor identity mismatch: {mismatches}")
    config_path = Path(str(descriptor["resolved_config_path"])).resolve()
    if config_path != paths.resolved_config_yaml.resolve():
        raise RuntimeError("run descriptor config path escaped the canonical run path")
    if sha256_file(config_path) != descriptor.get("resolved_config_sha256"):
        raise RuntimeError("resolved config checksum mismatch")
    config = load_config(config_path)
    if descriptor_dataset_identity(config) != descriptor["dataset_identity"]:
        raise RuntimeError("resolved config dataset identity does not match descriptor")
    if config.membership.stream_pool_size != descriptor["stream_pool_size"]:
        raise RuntimeError("resolved config stream pool size does not match descriptor")
    if config.membership.bootstrap_instances != descriptor["bootstrap_slots"]:
        raise RuntimeError("resolved config bootstrap count does not match descriptor")
    if config.run.run_id != descriptor.get("run_id"):
        raise RuntimeError("resolved config run_id mismatch")
    if Path(str(config.run.shared_root)).resolve() != paths.shared_root:
        raise RuntimeError("resolved config shared_root mismatch")
    identity = DescriptorAuthorityIdentity(
        run_id=str(descriptor["run_id"]),
        config_sha256=str(descriptor["resolved_config_sha256"]),
    )
    validate_completed_run_for_actor(paths.shared_root)
    return LoadedRunDescriptor(paths, descriptor, config, identity)
