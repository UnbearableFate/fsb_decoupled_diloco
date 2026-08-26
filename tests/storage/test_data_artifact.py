"""Verify the sole immutable global preprocessing artifact contract."""

from __future__ import annotations

import copy
import json
import os
import sys
import threading
import time
from collections import UserDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import torch

from fs_diloco.core.config import Config
from fs_diloco.storage.data_artifact import (
    BlockBuildResult,
    DataArtifactCorruptionError,
    DataArtifactReader,
    build_data_recipe,
    dataset_recipe_identity,
    load_data_artifact,
    load_data_artifact_binding,
    prepare_data_artifact,
    publish_data_artifact_binding,
    recipe_sha256,
)
from fs_diloco.storage.paths import RunPaths

HUB_A = "a" * 40
HUB_B = "b" * 40
HUB_C = "c" * 40


def _config(tmp_path: Path) -> Config:
    """Return one resolved-like real-data config with a private cache root."""

    config = Config()
    config.run.run_id = "artifact-test"
    config.run.shared_root = str(tmp_path / "run")
    config.model.name_or_path = "organization/model"
    config.model.revision = HUB_A
    config.model.tokenizer_revision = HUB_B
    config.data.dataset_name = "organization/dataset"
    config.data.dataset_config_name = "main"
    config.data.revision = HUB_C
    config.data.train_split = "train"
    config.data.block_size = 4
    config.data.cache_dir = str(tmp_path / "cache")
    config.validate()
    return config


def _blocks(values: list[list[int]] | None = None) -> BlockBuildResult:
    """Build one deterministic int32 payload for storage tests."""

    rows = values or [[1, 2, 3, 9], [4, 5, 6, 9], [7, 8, 1, 9], [2, 3, 4, 9]]
    return BlockBuildResult(
        input_ids=torch.tensor(rows, dtype=torch.int32),
        tokenizer_eos_token_id=9,
        tokenizer_vocab_size=10,
    )


def _builder(_config_value: Config, _hf_cache: Path) -> BlockBuildResult:
    """Return the fixed payload without touching Hugging Face producers."""

    return _blocks()


def _loaded(config: Config) -> Any:
    """Construct the minimal loaded-descriptor shape consumed by binding helpers."""

    paths = RunPaths(Path(str(config.run.shared_root)))
    paths.control.mkdir(parents=True, exist_ok=True)
    return SimpleNamespace(
        config=config,
        paths=paths,
        descriptor={
            "run_id": config.run.run_id,
            "descriptor_sha256": "d" * 64,
            "dataset_identity": dataset_recipe_identity(config),
        },
    )


def _canonical(value: dict[str, Any]) -> bytes:
    """Serialize test mutations using the production identity encoding."""

    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _rewrite_manifest(path: Path, mutate: Any) -> None:
    """Apply one semantic manifest mutation to an immutable test object."""

    payload = json.loads(path.read_text(encoding="utf-8"))
    mutate(payload)
    path.chmod(0o644)
    path.write_bytes(_canonical(payload) + b"\n")
    path.chmod(0o444)


def test_recipe_key_changes_only_for_block_content_inputs(tmp_path: Path) -> None:
    """Remote-source recipes ignore run settings but bind every content input."""

    base = _config(tmp_path)
    base_digest = recipe_sha256(build_data_recipe(base))
    included = (
        ("data", "dataset_name", "organization/other"),
        ("data", "dataset_config_name", "other"),
        ("data", "revision", "e" * 40),
        ("data", "train_split", "validation"),
        ("data", "block_size", 8),
        ("model", "name_or_path", "organization/other-model"),
        ("model", "tokenizer_revision", "f" * 40),
        ("model", "trust_remote_code", True),
    )
    for section, field_name, value in included:
        changed = copy.deepcopy(base)
        setattr(getattr(changed, section), field_name, value)
        assert recipe_sha256(build_data_recipe(changed)) != base_digest

    excluded = copy.deepcopy(base)
    excluded.run.run_id = "another-run"
    excluded.run.shared_root = str(tmp_path / "another-run")
    excluded.data.cache_dir = str(tmp_path / "other-cache")
    excluded.training.seed = 999
    excluded.training.micro_batch_size = 8
    excluded.training.gradient_accumulation_steps = 4
    excluded.membership.stream_pool_size = 16
    excluded.membership.bootstrap_instances = 16
    excluded.sync.quorum_max = 16
    excluded.inner_optimizer.lr = 0.1
    assert recipe_sha256(build_data_recipe(excluded)) == base_digest


def test_local_inputs_scope_cache_reuse_to_one_run(tmp_path: Path) -> None:
    """Mutable local sources must not reuse a preprocessing payload across runs."""

    local_dataset = tmp_path / "local-dataset"
    local_dataset.mkdir()
    first = _config(tmp_path)
    first.data.dataset_name = str(local_dataset)
    second = copy.deepcopy(first)
    second.run.run_id = "another-run"

    assert recipe_sha256(build_data_recipe(first)) != recipe_sha256(build_data_recipe(second))


def test_cold_build_publishes_manifest_last_and_warm_hit_skips_builder(tmp_path: Path) -> None:
    """A completed entry must be immutable and a warm lookup must not rebuild it."""

    config = _config(tmp_path)
    calls = 0

    def counting_builder(_config_value: Config, _hf_cache: Path) -> BlockBuildResult:
        """Count the sole permitted cold producer invocation."""

        nonlocal calls
        calls += 1
        return _blocks()

    cold = prepare_data_artifact(config, block_builder=counting_builder)

    assert cold.cache_status == "built"
    assert calls == 1
    assert cold.payload_path.stat().st_mode & 0o222 == 0
    assert cold.manifest_path.stat().st_mode & 0o222 == 0
    assert cold.manifest_path.name == "manifest.json"

    def unexpected_builder(_config_value: Config, _hf_cache: Path) -> BlockBuildResult:
        """Fail if a valid cache hit reaches any producer."""

        raise AssertionError("warm cache hit attempted preprocessing")

    warm = prepare_data_artifact(config, block_builder=unexpected_builder)

    assert warm.cache_status == "hit"
    assert warm.payload_sha256 == cold.payload_sha256
    assert warm.recipe_sha256 == cold.recipe_sha256


def test_concurrent_runs_complete_only_one_builder(tmp_path: Path) -> None:
    """The per-recipe flock must serialize misses and force the waiter to recheck."""

    config = _config(tmp_path)
    calls = 0
    counter_lock = threading.Lock()

    def slow_builder(_config_value: Config, _hf_cache: Path) -> BlockBuildResult:
        """Expose enough overlap for the second thread to wait on the recipe lock."""

        nonlocal calls
        with counter_lock:
            calls += 1
        time.sleep(0.1)
        return _blocks()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda _index: prepare_data_artifact(config, block_builder=slow_builder), range(2)
            )
        )

    assert calls == 1
    assert {result.cache_status for result in results} == {"built", "hit"}
    assert len({result.payload_sha256 for result in results}) == 1


@pytest.mark.parametrize(
    "boundary",
    ["after_payload_written", "after_payload_published", "before_manifest", "after_manifest"],
)
def test_every_publication_crash_prefix_recovers(boundary: str, tmp_path: Path) -> None:
    """No builder crash prefix may leave a permanent owner or unusable recipe."""

    config = _config(tmp_path / boundary)

    def crash(observed: str) -> None:
        """Raise at exactly one deterministic publication boundary."""

        if observed == boundary:
            raise RuntimeError(f"crash at {boundary}")

    with pytest.raises(RuntimeError, match="crash at"):
        prepare_data_artifact(config, block_builder=_builder, fault_hook=crash)

    recovered = prepare_data_artifact(config, block_builder=_builder)

    assert recovered.cache_status in {"built", "rebuilt", "hit"}
    assert load_data_artifact(config).payload_sha256 == recovered.payload_sha256


def test_corruption_is_quarantined_and_rebuilt_to_the_exact_payload(tmp_path: Path) -> None:
    """Leader repair must preserve the known payload identity and retain corruption evidence."""

    config = _config(tmp_path)
    original = prepare_data_artifact(config, block_builder=_builder)
    original.payload_path.chmod(0o644)
    original.payload_path.write_bytes(original.payload_path.read_bytes() + b"corrupt")
    original.payload_path.chmod(0o444)

    rebuilt = prepare_data_artifact(config, block_builder=_builder)

    quarantine = Path(config.data.cache_dir) / "preprocessed_blocks/quarantine"
    assert rebuilt.cache_status == "rebuilt"
    assert rebuilt.payload_sha256 == original.payload_sha256
    assert len(list(quarantine.iterdir())) == 1


def test_corruption_rebuild_publishes_the_current_builder_result(tmp_path: Path) -> None:
    """Repair replaces an invalid cache entry without preserving obsolete bytes."""

    config = _config(tmp_path)
    original = prepare_data_artifact(config, block_builder=_builder)
    original.payload_path.chmod(0o644)
    original.payload_path.write_bytes(original.payload_path.read_bytes() + b"corrupt")
    original.payload_path.chmod(0o444)

    def changed_builder(_config_value: Config, _hf_cache: Path) -> BlockBuildResult:
        """Simulate a hidden input that changes bytes without changing the recipe."""

        return _blocks([[9, 9, 9, 9]])

    rebuilt = prepare_data_artifact(config, block_builder=changed_builder)

    assert rebuilt.cache_status == "rebuilt"
    assert rebuilt.payload_sha256 != original.payload_sha256
    with DataArtifactReader(rebuilt) as reader:
        assert reader.read_blocks([0]).tolist() == [[9, 9, 9, 9]]


def test_binding_is_create_only_and_strictly_replayed(tmp_path: Path) -> None:
    """Takeover must reuse the exact run-local binding and reject descriptor drift."""

    config = _config(tmp_path)
    artifact = prepare_data_artifact(config, block_builder=_builder)
    loaded = _loaded(config)

    first = publish_data_artifact_binding(loaded, artifact)
    second = publish_data_artifact_binding(loaded, artifact)

    assert first.payload == second.payload
    assert load_data_artifact_binding(loaded).artifact.payload_sha256 == artifact.payload_sha256
    loaded.descriptor["descriptor_sha256"] = "e" * 64
    with pytest.raises(FileExistsError, match="target collision"):
        publish_data_artifact_binding(loaded, artifact)


@pytest.mark.parametrize(
    "mutation",
    [
        "manifest_writable",
        "manifest_unknown_field",
        "manifest_missing_field",
        "payload_writable",
        "payload_symlink",
        "path_absolute",
        "path_traversal",
        "payload_size",
        "payload_sha",
        "tensor_shape",
        "token_range",
    ],
)
def test_reader_fails_closed_for_unsafe_or_inconsistent_artifacts(
    mutation: str,
    tmp_path: Path,
) -> None:
    """Learner reads must reject every unsafe path, mode, digest, and schema mutation."""

    config = _config(tmp_path / mutation)
    artifact = prepare_data_artifact(config, block_builder=_builder)
    loaded = _loaded(config)
    publish_data_artifact_binding(loaded, artifact)

    if mutation == "manifest_writable":
        artifact.manifest_path.chmod(0o644)
    elif mutation == "manifest_unknown_field":
        _rewrite_manifest(artifact.manifest_path, lambda value: value.__setitem__("unknown", 1))
    elif mutation == "manifest_missing_field":
        _rewrite_manifest(artifact.manifest_path, lambda value: value.pop("token_min"))
    elif mutation == "payload_writable":
        artifact.payload_path.chmod(0o644)
    elif mutation == "payload_symlink":
        replacement = tmp_path / mutation / "replacement"
        replacement.write_bytes(artifact.payload_path.read_bytes())
        replacement.chmod(0o444)
        artifact.payload_path.unlink()
        artifact.payload_path.symlink_to(replacement)
    elif mutation == "path_absolute":
        _rewrite_manifest(
            artifact.manifest_path,
            lambda value: value.__setitem__("payload_relative_path", "/blocks.safetensors"),
        )
    elif mutation == "path_traversal":
        _rewrite_manifest(
            artifact.manifest_path,
            lambda value: value.__setitem__("payload_relative_path", "../blocks.safetensors"),
        )
    elif mutation == "payload_size":
        _rewrite_manifest(
            artifact.manifest_path,
            lambda value: value.__setitem__("payload_size_bytes", value["payload_size_bytes"] + 1),
        )
    elif mutation == "payload_sha":
        _rewrite_manifest(
            artifact.manifest_path,
            lambda value: value.__setitem__("payload_sha256", "0" * 64),
        )
    elif mutation == "tensor_shape":
        _rewrite_manifest(
            artifact.manifest_path,
            lambda value: value.__setitem__("tensor_shape", [1, 4]),
        )
    elif mutation == "token_range":
        _rewrite_manifest(
            artifact.manifest_path,
            lambda value: value.__setitem__("token_max", value["tokenizer_vocab_size"]),
        )
    else:
        raise AssertionError(f"unhandled mutation: {mutation}")

    with pytest.raises((DataArtifactCorruptionError, ValueError, OSError)):
        load_data_artifact_binding(loaded)


def test_fixed_text_fixture_preserves_token_eos_chunk_semantics_and_warm_hit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cold preprocessing must keep row order and drop only the incomplete tail."""

    config = _config(tmp_path)
    producer_calls: list[str] = []

    class Encoding(UserDict[str, list[int]]):
        """Match the mapping interface returned by Hugging Face BatchEncoding."""

    class Tokenizer:
        """Tokenize the fixed rows and expose one valid EOS/vocabulary identity."""

        eos_token_id = 9

        def __len__(self) -> int:
            """Return the exclusive token ID upper bound."""

            return 10

        def __call__(self, text: str, *, add_special_tokens: bool) -> Encoding:
            """Return BatchEncoding-like tokens and assert the no-special-token contract."""

            assert add_special_tokens is False
            return Encoding({"input_ids": {"alpha": [1, 2], "beta": [3]}[text]})

    def tokenizer_loader(_model_config: Any) -> Tokenizer:
        """Record the sole permitted tokenizer load on a cold miss."""

        producer_calls.append("tokenizer")
        return Tokenizer()

    def dataset_loader(*_args: Any, **kwargs: Any) -> list[dict[str, str]]:
        """Record immutable dataset arguments and return fixed source rows."""

        producer_calls.append("dataset")
        assert kwargs["revision"] == HUB_C
        assert kwargs["split"] == "train"
        return [{"text": "alpha"}, {"text": ""}, {"text": "beta"}]

    monkeypatch.setattr("fs_diloco.modeling.hf_model.load_tokenizer", tokenizer_loader)
    monkeypatch.setitem(sys.modules, "datasets", SimpleNamespace(load_dataset=dataset_loader))

    cold = prepare_data_artifact(config)
    with DataArtifactReader(cold) as reader:
        assert reader.read_blocks([0]).tolist() == [[1, 2, 9, 3]]
    assert producer_calls == ["tokenizer", "dataset"]

    def unexpected(*_args: Any, **_kwargs: Any) -> Any:
        """Fail if a warm hit reaches tokenizer or dataset producers."""

        raise AssertionError("warm cache hit reached a Hugging Face producer")

    monkeypatch.setattr("fs_diloco.modeling.hf_model.load_tokenizer", unexpected)
    monkeypatch.setitem(sys.modules, "datasets", SimpleNamespace(load_dataset=unexpected))

    warm = prepare_data_artifact(config)
    assert warm.cache_status == "hit"
    assert warm.payload_sha256 == cold.payload_sha256


def test_eight_readers_share_one_payload_without_rebuilding(tmp_path: Path) -> None:
    """All Learners must retain read-only mappings of one exact payload identity."""

    config = _config(tmp_path)
    artifact = prepare_data_artifact(config, block_builder=_builder)
    readers = [DataArtifactReader(load_data_artifact(config)) for _index in range(8)]
    try:
        rows = [reader.read_blocks([0]).tolist() for reader in readers]
        assert rows == [[[1, 2, 3, 9]]] * 8
        assert {reader.artifact.payload_path.stat().st_ino for reader in readers} == {
            artifact.payload_path.stat().st_ino
        }
    finally:
        for reader in readers:
            reader.close()


def test_warm_lookup_reads_only_the_safetensors_header(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Actor startup must not stream the complete shared payload for validation."""

    config = _config(tmp_path)
    artifact = prepare_data_artifact(config, block_builder=_builder)
    payload_inode = artifact.payload_path.stat().st_ino
    original_pread = os.pread
    observed_reads: list[tuple[int, int]] = []

    def bounded_pread(descriptor: int, size: int, offset: int) -> bytes:
        """Record reads against the payload while preserving ordinary JSON reads."""

        if os.fstat(descriptor).st_ino == payload_inode:
            observed_reads.append((size, offset))
        return original_pread(descriptor, size, offset)

    monkeypatch.setattr(os, "pread", bounded_pread)
    warm = load_data_artifact(config)

    assert warm.payload_sha256 == artifact.payload_sha256
    assert observed_reads[0] == (8, 0)
    assert len(observed_reads) == 2
    assert sum(size for size, _offset in observed_reads) < artifact.payload_size_bytes


def test_synthetic_data_has_no_global_artifact_recipe(tmp_path: Path) -> None:
    """Deterministic synthetic streams must not create a finite cache object."""

    config = Config()
    config.data.cache_dir = str(tmp_path / "cache")

    with pytest.raises(ValueError, match="synthetic data has no"):
        build_data_recipe(config)
    assert not Path(config.data.cache_dir).exists()
