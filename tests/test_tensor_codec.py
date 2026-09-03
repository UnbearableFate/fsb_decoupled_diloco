"""Verify digest-free current-protocol safetensors publication and loading."""

from __future__ import annotations

from pathlib import Path

import pytest
import torch
from safetensors.torch import save

from fs_diloco.core.config import OuterOptimizerSection
from fs_diloco.modeling.hf_model import TinyCausalLM
from fs_diloco.modeling.outer_optim import init_outer_state
from fs_diloco.modeling.param_index import build_param_index, flatten_trainable_params
from fs_diloco.storage.atomic_io import publish_create_only_bytes
from fs_diloco.storage.tensor_codec import (
    encode_global_weights,
    encode_outer_state,
    load_global_weights_flat,
    load_global_weights_into_model,
    load_outer_state,
    load_update_vector,
    publish_local_update,
)


_ATTEMPT = "550e8400-e29b-41d4-a716-446655440000"


def _model_and_index() -> tuple[TinyCausalLM, dict[str, object]]:
    """Build one small model and its deterministic in-memory parameter index."""

    model = TinyCausalLM(vocab_size=16, hidden_size=8)
    return model, build_param_index(model, model_name_or_path="synthetic-tiny")


def test_local_update_is_validated_before_one_create_only_publication(tmp_path: Path) -> None:
    """A fresh UUID path may be created once and must contain one exact finite vector."""

    model, index = _model_and_index()
    theta = flatten_trainable_params(model, index)
    path = tmp_path / f"updates/g0/learner--{_ATTEMPT}.safetensors"
    path.parent.mkdir(parents=True)

    publication = publish_local_update(path, theta, index, dtype=torch.bfloat16)
    loaded = load_update_vector(
        tmp_path,
        f"updates/g0/learner--{_ATTEMPT}.safetensors",
        index,
    )

    assert publication.path == path
    assert publication.size_bytes > 0
    assert torch.equal(loaded, theta.to(dtype=torch.bfloat16).to(dtype=torch.float32))
    with pytest.raises(FileExistsError):
        publish_local_update(path, theta, index)


def test_local_update_publisher_never_creates_its_version_directory(tmp_path: Path) -> None:
    """Learner tensor publication must fail when its Syncer-owned namespace is absent."""

    model, index = _model_and_index()
    theta = flatten_trainable_params(model, index)
    path = tmp_path / f"updates/g0/learner--{_ATTEMPT}.safetensors"

    with pytest.raises(FileNotFoundError):
        publish_local_update(path, theta, index)

    assert not path.parent.exists()


@pytest.mark.parametrize("invalid", [float("nan"), float("inf")])
def test_nonfinite_local_parameters_never_reach_the_shared_namespace(
    invalid: float,
    tmp_path: Path,
) -> None:
    """Invalid payloads must fail before their final UUID pathname exists."""

    _model, index = _model_and_index()
    theta = torch.zeros(int(index["total_numel"]))
    theta[0] = invalid
    path = tmp_path / f"updates/g0/learner--{_ATTEMPT}.safetensors"

    with pytest.raises(ValueError, match="non-finite"):
        publish_local_update(path, theta, index)

    assert not path.exists()


def test_outer_encoder_rejects_nonfinite_moments_before_publication() -> None:
    """The trusted outer-state producer must reject invalid values before serialization."""

    config = OuterOptimizerSection(name="nesterov", momentum=0.9)
    state = {
        "step": torch.tensor(3, dtype=torch.int64),
        "momentum": torch.tensor([float("nan")], dtype=torch.float32),
    }

    with pytest.raises(ValueError, match="non-finite"):
        encode_outer_state(state, config, expected_numel=1, expected_version=3)


def test_structural_readers_do_not_rescan_trusted_producer_values(tmp_path: Path) -> None:
    """Committed artifact readers must avoid duplicate full-value finiteness scans."""

    index = {
        "total_numel": 1,
        "params": [{"name": "parameter", "shape": [1], "numel": 1, "offset": 0}],
    }
    config = OuterOptimizerSection(name="nesterov", momentum=0.9)
    local = f"updates/g0/learner--{_ATTEMPT}.safetensors"
    global_weights = "globals/e1/owner/g3/current.safetensors"
    outer = f"{global_weights}.outer"
    for relative in (local, global_weights, outer):
        (tmp_path / relative).parent.mkdir(parents=True, exist_ok=True)
    publish_create_only_bytes(
        tmp_path / local,
        save({"local_params": torch.tensor([float("nan")])}),
    )
    publish_create_only_bytes(
        tmp_path / global_weights,
        save({"parameter": torch.tensor([float("nan")])}),
    )
    publish_create_only_bytes(
        tmp_path / outer,
        save(
            {
                "step": torch.tensor(3, dtype=torch.int64),
                "momentum": torch.tensor([float("nan")]),
            }
        ),
    )

    assert torch.isnan(load_update_vector(tmp_path, local, index)).all()
    assert torch.isnan(load_global_weights_flat(tmp_path, global_weights, index)).all()
    assert torch.isnan(load_outer_state(tmp_path, outer, config, 1, 3)["momentum"]).all()


def test_global_and_outer_loaders_use_path_structure_without_identity_metadata(
    tmp_path: Path,
) -> None:
    """Actors reconstruct tensor contracts in memory instead of reading hashes or index files."""

    source, index = _model_and_index()
    theta = flatten_trainable_params(source, index)
    outer = type(
        "Outer",
        (),
        {
            "name": "nesterov",
            "lr": 0.7,
            "momentum": 0.9,
            "weight_decay": 0.0,
            "betas": (0.9, 0.999),
            "eps": 1.0e-8,
        },
    )()
    outer_state = init_outer_state(theta, outer)
    relative = "globals/e1/owner/g1/attempt.safetensors"
    (tmp_path / relative).parent.mkdir(parents=True)
    publish_create_only_bytes(tmp_path / relative, encode_global_weights(theta, index))
    publish_create_only_bytes(
        tmp_path / f"{relative}.outer",
        encode_outer_state(
            outer_state,
            outer,
            expected_numel=int(index["total_numel"]),
            expected_version=0,
        ),
    )
    target, target_index = _model_and_index()
    with torch.no_grad():
        for parameter in target.parameters():
            parameter.zero_()

    load_global_weights_into_model(tmp_path, relative, target, target_index)
    flat = load_global_weights_flat(tmp_path, relative, target_index)
    restored_outer = load_outer_state(
        tmp_path,
        f"{relative}.outer",
        outer,
        int(index["total_numel"]),
        0,
    )

    assert torch.equal(flatten_trainable_params(target, target_index), theta)
    assert torch.equal(flat, theta)
    assert torch.equal(restored_outer["momentum"], outer_state["momentum"])


def test_reader_rejects_path_traversal_and_wrong_tensor_structure(tmp_path: Path) -> None:
    """SQLite paths stay inside the run and tensor contracts fail closed."""

    _model, index = _model_and_index()
    with pytest.raises(ValueError, match="canonical and run-relative"):
        load_update_vector(tmp_path, "../outside.safetensors", index)
    wrong = tmp_path / f"updates/g0/learner--{_ATTEMPT}.safetensors"
    wrong.parent.mkdir(parents=True)
    publish_create_only_bytes(wrong, save({"wrong": torch.zeros(1)}))
    with pytest.raises(ValueError, match="only local_params"):
        load_update_vector(
            tmp_path,
            f"updates/g0/learner--{_ATTEMPT}.safetensors",
            index,
        )


@pytest.mark.parametrize(
    "case",
    ["missing", "extra", "shape", "step", "step_dtype"],
)
def test_outer_loader_rejects_every_malformed_raw_state_before_conversion(
    case: str,
    tmp_path: Path,
) -> None:
    """Committed outer state must match exact keys, version, shape, and dtype."""

    config = OuterOptimizerSection(name="nesterov", momentum=0.9)
    tensors = {
        "step": torch.tensor(3, dtype=torch.int64),
        "momentum": torch.zeros(2, dtype=torch.float32),
    }
    if case == "missing":
        tensors.pop("momentum")
    elif case == "extra":
        tensors["obsolete"] = torch.zeros(2)
    elif case == "shape":
        tensors["momentum"] = torch.zeros(3)
    elif case == "step":
        tensors["step"] = torch.tensor(2, dtype=torch.int64)
    elif case == "step_dtype":
        tensors["step"] = torch.tensor(3.0, dtype=torch.float32)
    relative = "globals/e1/owner/g3/invalid.safetensors.outer"
    (tmp_path / relative).parent.mkdir(parents=True)
    publish_create_only_bytes(tmp_path / relative, save(tensors))

    with pytest.raises(ValueError):
        load_outer_state(tmp_path, relative, config, 2, 3, dtype=torch.bfloat16)
