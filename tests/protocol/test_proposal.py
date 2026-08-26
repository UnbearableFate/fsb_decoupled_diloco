"""Verify strict receipt-bound full-update artifact metadata semantics."""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

from fs_diloco.protocol.proposal import FullUpdateProposal
from tests.support.protocol import proposal_payload


def test_proposal_strict_round_trip() -> None:
    """The current proposal wire shape must survive canonical serialization exactly."""

    proposal = FullUpdateProposal.from_dict(proposal_payload())

    assert FullUpdateProposal.from_json(proposal.canonical_bytes()) == proposal


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("payload_size", 0, "must be >= 1"),
        ("tensor_numel", 0, "must be >= 1"),
        ("created_at", math.nan, "must be finite"),
        ("created_at", math.inf, "must be finite"),
        ("base_global_version", True, "must be an integer"),
    ],
)
def test_proposal_rejects_invalid_scalars(field: str, value: object, message: str) -> None:
    """Proposal scalar invariants are enforced before authority ingestion."""

    payload = proposal_payload()
    payload[field] = value

    with pytest.raises(ValueError, match=message):
        FullUpdateProposal.from_dict(payload)


@pytest.mark.parametrize(
    "path",
    [
        "/tmp/update.safetensors",
        "../update.safetensors",
        "updates/staging/update.safetensors",
    ],
)
def test_proposal_rejects_untrusted_payload_paths(path: str) -> None:
    """Proposal payload paths cannot escape or target staging namespaces."""

    payload = proposal_payload()
    payload["payload_relative_path"] = path

    with pytest.raises(ValueError, match="payload_relative_path|staging"):
        FullUpdateProposal.from_dict(payload)


def test_proposal_rejects_unknown_fields_and_duplicate_json_keys() -> None:
    """Strict proposal decoding rejects ambiguous and extended payloads."""

    unknown = proposal_payload()
    unknown["future"] = 1
    with pytest.raises(ValueError, match="unknown fields"):
        FullUpdateProposal.from_dict(unknown)

    with pytest.raises(ValueError, match="duplicate key"):
        FullUpdateProposal.from_json('{"run_id":"a","run_id":"b"}')


def test_proposal_enforces_json_size_limit() -> None:
    """The parser bounds untrusted proposal JSON before decoding it."""

    with pytest.raises(ValueError, match="exceeds"):
        FullUpdateProposal.from_json("{} " * 100, max_bytes=8)


def test_direct_proposal_construction_cannot_bypass_validation() -> None:
    """Dataclass replacement cannot bypass proposal validation."""

    proposal = FullUpdateProposal.from_dict(proposal_payload())

    with pytest.raises(ValueError, match="payload_relative_path"):
        replace(proposal, payload_relative_path="/tmp/untrusted.safetensors")
    with pytest.raises(ValueError, match="finite"):
        replace(proposal, created_at=math.inf)
