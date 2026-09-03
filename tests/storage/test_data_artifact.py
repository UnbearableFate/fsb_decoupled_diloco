"""Verify digest-free external data artifact resolution and publication."""

from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import torch
from safetensors.torch import save

from fs_diloco.core.config import Config
from fs_diloco.storage import data_artifact as data_artifact_module
from fs_diloco.storage.atomic_io import ensure_durable_directory_chain
from fs_diloco.storage.data_artifact import (
    BlockBuildResult,
    DataArtifactCorruptionError,
    DataArtifactReader,
    PREPROCESSING_CONTRACT,
    build_data_recipe,
    load_data_artifact,
    prepare_data_artifact,
    validation_artifact_config,
)


def _config(tmp_path: Path, *, dataset_name: str = "organization/dataset") -> Config:
    """Return one resolved real-data config targeting a fixed explicit artifact."""

    config = Config()
    config.run.run_id = "data-run"
    config.run.shared_root = str(tmp_path / "run")
    config.model.name_or_path = "organization/model"
    config.model.revision = "a" * 40
    config.model.tokenizer_revision = "b" * 40
    config.data.dataset_name = dataset_name
    config.data.dataset_config_name = "main"
    config.data.revision = "c" * 40
    config.data.train_split = "train"
    config.data.block_size = 4
    config.data.cache_dir = str(tmp_path / "cache")
    config.data.preprocessed_artifact_path = str(tmp_path / "shared/input_ids.safetensors")
    config.validate()
    return config


def _blocks(values: list[list[int]] | None = None) -> BlockBuildResult:
    """Build one deterministic int32 block tensor for storage tests."""

    rows = values or [[1, 2, 3, 9], [4, 5, 6, 9], [7, 8, 1, 9]]
    return BlockBuildResult(
        input_ids=torch.tensor(rows, dtype=torch.int32),
        tokenizer_eos_token_id=9,
        tokenizer_vocab_size=10,
    )


def _builder(_config_value: Config, _hf_cache: Path) -> BlockBuildResult:
    """Return fixed blocks without accessing external dataset providers."""

    return _blocks()


def _metadata(config: Config, *, token_max: int = 9) -> dict[str, str]:
    """Return the exact unabridged safetensors metadata for a test artifact."""

    return {
        "data_recipe": json.dumps(
            build_data_recipe(config),
            sort_keys=True,
            separators=(",", ":"),
        ),
        "tokenizer_eos_token_id": "9",
        "tokenizer_vocab_size": "10",
        "token_min": "1",
        "token_max": str(token_max),
    }


def _replace_artifact(config: Config, tensor: torch.Tensor, metadata: dict[str, str]) -> None:
    """Replace a test artifact with intentionally malformed safetensors bytes."""

    path = Path(str(config.data.preprocessed_artifact_path))
    path.chmod(0o644)
    path.write_bytes(save({"input_ids": tensor}, metadata=metadata))
    path.chmod(0o444)


def test_recipe_header_contains_every_content_input_without_a_digest(tmp_path: Path) -> None:
    """The header recipe itself, not a hash, must explain exact preprocessing inputs."""

    config = _config(tmp_path)
    artifact = prepare_data_artifact(config, block_builder=_builder)
    from safetensors import safe_open

    with safe_open(str(artifact.payload_path), framework="pt", device="cpu") as handle:
        metadata = handle.metadata() or {}
        recipe = json.loads(metadata["data_recipe"])

    assert recipe == build_data_recipe(config)
    assert recipe["dataset"] == {
        "name": "organization/dataset",
        "config_name": "main",
        "revision": "c" * 40,
        "split": "train",
    }
    assert recipe["tokenizer"]["revision"] == "b" * 40
    assert recipe["preprocessing_contract"] == PREPROCESSING_CONTRACT
    assert not any("sha" in key or "digest" in key for key in metadata)


def test_cold_build_and_warm_reuse_share_one_explicit_path(tmp_path: Path) -> None:
    """A valid existing artifact must skip preprocessing and remain unchanged."""

    config = _config(tmp_path)
    calls = 0

    def counting_builder(_config_value: Config, _hf_cache: Path) -> BlockBuildResult:
        """Count the sole allowed cold builder invocation."""

        nonlocal calls
        calls += 1
        return _blocks()

    cold = prepare_data_artifact(config, block_builder=counting_builder)
    before = cold.payload_path.read_bytes()
    warm = prepare_data_artifact(config, block_builder=counting_builder)

    assert calls == 1
    assert cold.cache_status == "built"
    assert warm.cache_status == "hit"
    assert warm.payload_path.read_bytes() == before
    assert warm.payload_path.stat().st_mode & 0o222 == 0


def test_recipe_conflict_at_an_explicit_path_is_rejected_without_overwrite(
    tmp_path: Path,
) -> None:
    """Different training inputs may not silently reuse or replace one explicit path."""

    first = _config(tmp_path, dataset_name="organization/first")
    artifact = prepare_data_artifact(first, block_builder=_builder)
    before = artifact.payload_path.read_bytes()
    conflicting = _config(tmp_path, dataset_name="organization/second")

    with pytest.raises(DataArtifactCorruptionError, match="recipe"):
        prepare_data_artifact(conflicting, block_builder=_builder)

    assert artifact.payload_path.read_bytes() == before


def test_sibling_lock_allows_only_one_concurrent_builder(tmp_path: Path) -> None:
    """Concurrent misses must serialize and force the waiter to validate the winner."""

    config = _config(tmp_path)
    start = threading.Barrier(2)
    builder_entered = threading.Event()
    release_builder = threading.Event()
    calls = 0
    counter_lock = threading.Lock()

    def guarded_builder(_config_value: Config, _hf_cache: Path) -> BlockBuildResult:
        """Hold the winning builder until both callers have entered preparation."""

        nonlocal calls
        with counter_lock:
            calls += 1
        builder_entered.set()
        if not release_builder.wait(timeout=5.0):
            raise TimeoutError("test did not release the winning builder")
        return _blocks()

    def prepare() -> object:
        """Synchronize both callers immediately before the production lock path."""

        start.wait(timeout=5.0)
        return prepare_data_artifact(config, block_builder=guarded_builder)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(prepare) for _index in range(2)]
        assert builder_entered.wait(timeout=5.0)
        release_builder.set()
        results = [future.result(timeout=5.0) for future in futures]

    assert calls == 1
    assert {result.cache_status for result in results} == {"built", "hit"}


@pytest.mark.parametrize(
    "boundary",
    ["after_temporary_fsync", "after_create", "after_directory_fsync"],
)
def test_every_data_publication_crash_prefix_is_recoverable(
    boundary: str,
    tmp_path: Path,
) -> None:
    """A crash leaves either no target or one fully validated create-only artifact."""

    config = _config(tmp_path / boundary)

    def crash(point: str) -> None:
        """Interrupt exactly one durable data-publication boundary."""

        if point == boundary:
            raise RuntimeError(f"crash at {boundary}")

    with pytest.raises(RuntimeError, match="crash at"):
        prepare_data_artifact(config, block_builder=_builder, fault_hook=crash)

    recovered = prepare_data_artifact(config, block_builder=_builder)

    assert recovered.payload_path == Path(str(config.data.preprocessed_artifact_path))
    assert load_data_artifact(config).block_count == 3


@pytest.mark.parametrize("mutation", ["dtype", "rank", "shape", "token_range", "writable"])
def test_existing_artifact_structure_and_token_range_fail_closed(
    mutation: str,
    tmp_path: Path,
) -> None:
    """Name, dtype, rank, shape, range, and immutability are checked on every reuse."""

    config = _config(tmp_path / mutation)
    artifact = prepare_data_artifact(config, block_builder=_builder)
    metadata = _metadata(config)
    if mutation == "dtype":
        tensor = torch.tensor([[1, 2, 3, 9]], dtype=torch.int64)
    elif mutation == "rank":
        tensor = torch.tensor([1, 2, 3, 9], dtype=torch.int32)
    elif mutation == "shape":
        tensor = torch.tensor([[1, 2, 3]], dtype=torch.int32)
    elif mutation == "token_range":
        tensor = torch.tensor([[1, 2, 3, 10]], dtype=torch.int32)
        metadata = _metadata(config, token_max=10)
    elif mutation == "writable":
        artifact.payload_path.chmod(0o644)
        with pytest.raises(DataArtifactCorruptionError, match="non-writable"):
            load_data_artifact(config)
        return
    else:
        raise AssertionError(f"unhandled mutation: {mutation}")
    _replace_artifact(config, tensor, metadata)

    with pytest.raises(DataArtifactCorruptionError):
        load_data_artifact(config)


def test_reader_supports_bounded_random_block_reads(tmp_path: Path) -> None:
    """Learners must read requested rows without a run-local binding object."""

    config = _config(tmp_path)
    prepare_data_artifact(config, block_builder=_builder)

    with DataArtifactReader(load_data_artifact(config)) as reader:
        assert reader.read_blocks([2, 0]).tolist() == [[7, 8, 1, 9], [1, 2, 3, 9]]
        with pytest.raises(IndexError):
            reader.read_blocks([reader.block_count])

    run_root = Path(str(config.run.shared_root))
    assert not (run_root / "control/data_artifact.json").exists()


def test_validation_projection_reuses_the_pipeline_with_an_independent_recipe(
    tmp_path: Path,
) -> None:
    """Validation blocks must use their own split, identity, and artifact path."""

    config = _config(tmp_path)
    config.syncer.device = "cuda"
    config.validation.enabled = True
    config.validation.dataset_name = "organization/validation"
    config.validation.dataset_config_name = "held-out"
    config.validation.revision = "d" * 40
    config.validation.split = "validation"
    config.validation.preprocessed_artifact_path = str(
        tmp_path / "validation/input_ids.safetensors"
    )
    config.validation.val_batch_size = 2
    config.validation.max_val_batches = 3
    config.validate()

    projected = validation_artifact_config(config)

    assert projected.data.dataset_name == "organization/validation"
    assert projected.data.dataset_config_name == "held-out"
    assert projected.data.revision == "d" * 40
    assert projected.data.train_split == "validation"
    assert projected.data.preprocessed_artifact_path != config.data.preprocessed_artifact_path
    assert config.data.dataset_name == "organization/dataset"


def test_training_and_validation_artifacts_prepare_their_full_parent_chains(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both external artifact roles must durably prepare parents before publication."""

    config = _config(tmp_path)
    config.syncer.device = "cuda"
    config.validation.enabled = True
    config.validation.dataset_name = "organization/validation"
    config.validation.dataset_config_name = "held-out"
    config.validation.revision = "d" * 40
    config.validation.split = "validation"
    config.validation.preprocessed_artifact_path = str(
        tmp_path / "deep" / "validation" / "input_ids.safetensors"
    )
    config.validation.val_batch_size = 2
    config.validation.max_val_batches = 1
    config.validate()
    calls: list[tuple[Path, Path]] = []

    def record_chain(target: Path, *, durable_ancestor: Path) -> Path:
        """Record and delegate the production durable-chain contract."""

        calls.append((Path(target), Path(durable_ancestor)))
        return ensure_durable_directory_chain(target, durable_ancestor=durable_ancestor)

    monkeypatch.setattr(
        data_artifact_module,
        "ensure_durable_directory_chain",
        record_chain,
    )

    prepare_data_artifact(config, block_builder=_builder)
    prepare_data_artifact(validation_artifact_config(config), block_builder=_builder)

    expected_parents = {
        Path(str(config.data.preprocessed_artifact_path)).parent,
        Path(str(config.validation.preprocessed_artifact_path)).parent,
    }
    assert {target for target, _ancestor in calls} == expected_parents
    assert all(ancestor == Path(target.anchor) for target, ancestor in calls)
