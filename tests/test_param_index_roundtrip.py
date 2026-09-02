"""Verify parameter flattening and model-only synthetic construction."""

import torch

from fs_diloco.core.config import ModelSection
from fs_diloco.modeling.hf_model import TinyCausalLM, load_causal_lm
from fs_diloco.modeling.param_index import (
    build_param_index,
    flatten_trainable_params,
    load_flat_into_model,
)


def test_flatten_load_roundtrip_preserves_values() -> None:
    """Flattening and reloading must preserve every trainable parameter value."""

    model = TinyCausalLM(vocab_size=16, hidden_size=8)
    index = build_param_index(model, model_name_or_path="synthetic-tiny")
    flat = flatten_trainable_params(model, index)
    modified = flat + torch.arange(flat.numel(), dtype=torch.float32) * 1e-4
    load_flat_into_model(model, modified, index)
    roundtrip = flatten_trainable_params(model, index)
    assert torch.allclose(roundtrip, modified)


def test_flatten_preserves_requested_publication_dtype() -> None:
    """Flattening must honor the publication dtype requested by the caller."""

    model = TinyCausalLM(vocab_size=16, hidden_size=8).to(dtype=torch.bfloat16)
    index = build_param_index(model, model_name_or_path="synthetic-tiny")
    flat = flatten_trainable_params(model, index, dtype=torch.bfloat16)

    assert flat.dtype == torch.bfloat16


def test_load_converts_directly_into_parameter_dtype() -> None:
    """Direct flat installation must retain the destination dtype conversion contract."""

    model = TinyCausalLM(vocab_size=16, hidden_size=8).to(dtype=torch.bfloat16)
    index = build_param_index(model, model_name_or_path="synthetic-tiny")
    source = torch.linspace(-1.0, 1.0, int(index["total_numel"]), dtype=torch.float32)

    load_flat_into_model(model, source, index)

    roundtrip = flatten_trainable_params(model, index, dtype=torch.float32)
    expected = source.to(dtype=torch.bfloat16).to(dtype=torch.float32)
    assert torch.equal(roundtrip, expected)


def test_synthetic_model_respects_configured_dtype() -> None:
    """Synthetic model loading must not construct a tokenizer side object."""

    config = ModelSection(name_or_path="synthetic-tiny", dtype="bfloat16")

    model = load_causal_lm(config)

    assert {param.dtype for param in model.parameters()} == {torch.bfloat16}


def test_same_model_config_rebuilds_the_same_in_memory_parameter_index() -> None:
    """Every process must derive one deterministic index without a persisted file."""

    config = ModelSection(
        name_or_path="synthetic-tiny",
        dtype="float32",
        synthetic_vocab_size=16,
        synthetic_hidden_size=8,
    )

    first = build_param_index(
        load_causal_lm(config),
        model_name_or_path=config.name_or_path,
    )
    second = build_param_index(
        load_causal_lm(config),
        model_name_or_path=config.name_or_path,
    )

    assert first == second


def test_compiled_model_rebuilds_one_parameter_schema_and_roundtrips_values() -> None:
    """Every compiled role must derive the same usable in-memory artifact schema."""

    config = ModelSection(
        name_or_path="synthetic-tiny",
        dtype="float32",
        compile=True,
        synthetic_vocab_size=16,
        synthetic_hidden_size=8,
    )
    first_model = load_causal_lm(config)
    second_model = load_causal_lm(config)
    first_index = build_param_index(first_model, model_name_or_path=config.name_or_path)
    second_index = build_param_index(second_model, model_name_or_path=config.name_or_path)
    flat = flatten_trainable_params(first_model, first_index)
    modified = flat + torch.arange(flat.numel(), dtype=torch.float32) * 1e-4

    load_flat_into_model(first_model, modified, first_index)

    assert first_index == second_index
    assert torch.allclose(flatten_trainable_params(first_model, first_index), modified)
