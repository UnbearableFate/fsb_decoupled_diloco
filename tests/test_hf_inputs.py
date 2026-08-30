"""Verify configured Hugging Face inputs at their producer boundaries."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from fs_diloco.modeling import hf_model
from fs_diloco.modeling.hf_model import load_causal_lm, load_tokenizer

MODEL_REVISION = "607a30d783dfa663caf39e06633721c8d4cfcd7e"
TOKENIZER_REVISION = "1111111111111111111111111111111111111111"


@pytest.mark.parametrize(
    ("tokenizer_revision", "expected_tokenizer_revision"),
    [(TOKENIZER_REVISION, TOKENIZER_REVISION), (None, MODEL_REVISION)],
)
def test_model_and_tokenizer_loaders_use_their_declared_revisions(
    monkeypatch: pytest.MonkeyPatch,
    tokenizer_revision: str | None,
    expected_tokenizer_revision: str,
) -> None:
    """Separated producers preserve optional independent revision values."""

    calls: list[tuple[str, str, dict[str, object]]] = []

    class Tokenizer:
        """Provide the token attributes normalized by the production loader."""

        pad_token = None
        eos_token = "<eos>"

    class AutoTokenizer:
        """Capture the immutable tokenizer producer call."""

        @staticmethod
        def from_pretrained(name: str, **kwargs: object) -> Tokenizer:
            """Record and return one tokenizer test double."""

            calls.append(("tokenizer", name, kwargs))
            return Tokenizer()

    class AutoModelForCausalLM:
        """Capture the immutable model producer call."""

        @staticmethod
        def from_pretrained(name: str, **kwargs: object) -> object:
            """Record and return one model test double."""

            calls.append(("model", name, kwargs))
            return object()

    monkeypatch.setitem(
        sys.modules,
        "transformers",
        SimpleNamespace(
            AutoModelForCausalLM=AutoModelForCausalLM,
            AutoTokenizer=AutoTokenizer,
        ),
    )
    config = SimpleNamespace(
        name_or_path="gpt2",
        revision=MODEL_REVISION,
        tokenizer_revision=tokenizer_revision,
        trust_remote_code=False,
        dtype="float32",
        compile=False,
    )

    load_tokenizer(config)
    load_causal_lm(config)

    assert calls[0][0:2] == ("tokenizer", "gpt2")
    assert calls[0][2]["revision"] == expected_tokenizer_revision
    assert calls[1][0:2] == ("model", "gpt2")
    assert calls[1][2]["revision"] == MODEL_REVISION


@pytest.mark.parametrize("revision", [None, "main"])
def test_model_loader_forwards_local_references(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    revision: str | None,
) -> None:
    """Local model directories reach the same sole Transformers producer path."""

    local_model = tmp_path / "local-model"
    local_model.mkdir()
    calls: list[tuple[str, dict[str, object]]] = []

    class Model:
        """Capture the local producer call."""

        @staticmethod
        def from_pretrained(name: str, **kwargs: object) -> object:
            """Record the exact local path and optional revision."""

            calls.append((name, kwargs))
            return object()

    monkeypatch.setitem(
        sys.modules,
        "transformers",
        SimpleNamespace(
            AutoModelForCausalLM=Model,
        ),
    )
    config = SimpleNamespace(
        name_or_path=str(local_model),
        revision=revision,
        tokenizer_revision=None,
        trust_remote_code=False,
        dtype="float32",
        compile=False,
    )

    load_causal_lm(config)

    assert calls[0][0] == str(local_model)
    assert calls[0][1]["revision"] == revision


def test_model_loader_compiles_before_returning_the_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Enabled compilation must wrap the sole loader result before any role indexes it."""

    loaded_model = object()
    compiled_model = object()
    compiled_inputs: list[object] = []

    class AutoModelForCausalLM:
        """Return one stable object from the Transformers producer boundary."""

        @staticmethod
        def from_pretrained(_name: str, **_kwargs: object) -> object:
            """Return the object whose compilation order is under test."""

            return loaded_model

    def compile_model(model: object) -> object:
        """Record the loader result and return its compiled representation."""

        compiled_inputs.append(model)
        return compiled_model

    monkeypatch.setitem(
        sys.modules,
        "transformers",
        SimpleNamespace(AutoModelForCausalLM=AutoModelForCausalLM),
    )
    monkeypatch.setattr(hf_model.torch, "compile", compile_model)
    config = SimpleNamespace(
        name_or_path="gpt2",
        revision=MODEL_REVISION,
        tokenizer_revision=TOKENIZER_REVISION,
        trust_remote_code=False,
        dtype="float32",
        compile=True,
    )

    result = load_causal_lm(config)

    assert result is compiled_model
    assert compiled_inputs == [loaded_model]
