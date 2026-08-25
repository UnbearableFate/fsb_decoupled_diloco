"""Verify immutable Hugging Face identities at their sole producer boundaries."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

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
    """Separated producers must preserve independent pinned model/tokenizer revisions."""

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


@pytest.mark.parametrize("use_symlink", [False, True])
def test_model_loader_rejects_an_ambiguous_existing_local_reference(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    use_symlink: bool,
) -> None:
    """The model producer must not accept mutable local content by name."""

    local_model = tmp_path / "local-model"
    local_model.mkdir()
    reference = local_model
    if use_symlink:
        reference = tmp_path / "organization" / "model"
        reference.parent.mkdir()
        reference.symlink_to(local_model, target_is_directory=True)
    monkeypatch.chdir(tmp_path)

    class UnexpectedProducer:
        """Fail if an ambiguous local reference reaches Transformers."""

        @staticmethod
        def from_pretrained(*_args: object, **_kwargs: object) -> object:
            """Reject any producer call because validation must run first."""

            raise AssertionError("local model reference reached the Hugging Face producer")

    monkeypatch.setitem(
        sys.modules,
        "transformers",
        SimpleNamespace(
            AutoModelForCausalLM=UnexpectedProducer,
            AutoTokenizer=UnexpectedProducer,
        ),
    )
    config = SimpleNamespace(
        name_or_path=reference.relative_to(tmp_path).as_posix(),
        revision=MODEL_REVISION,
        tokenizer_revision=MODEL_REVISION,
        trust_remote_code=False,
        dtype="float32",
        compile=False,
    )

    with pytest.raises(ValueError, match="local model reference.*content identity"):
        load_causal_lm(config)
