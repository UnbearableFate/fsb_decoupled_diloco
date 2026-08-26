"""Strict wire boundary for one receipt-bound full update artifact."""

from __future__ import annotations

import json
import posixpath
from dataclasses import dataclass
from typing import Any

from ._validation import (
    decode_json_object,
    identity,
    nonempty_string,
    require_exact_fields,
    require_mapping,
    sha256,
    strict_float,
    strict_int,
    uuid4_string,
)
from .cycle_receipt import CycleReceipt


def canonical_update_relative_path(stable_contributor_key: str, update_id: str) -> str:
    """Return the immutable payload path owned by one contributor update."""

    contributor = identity(stable_contributor_key, name="stable_contributor_key")
    update = uuid4_string(update_id, name="update_id")
    return f"updates/payloads/{contributor}/{update}.safetensors"


def _validate_relative_path(value: Any) -> str:
    """Reject paths that escape the run root or name a staging object."""

    path = nonempty_string(value, name="payload_relative_path")
    parts = path.split("/")
    if path.startswith("/") or any(part in {"", ".", ".."} for part in parts):
        raise ValueError("payload_relative_path must be normalized and run-root-relative")
    if posixpath.normpath(path) != path:
        raise ValueError("payload_relative_path must be normalized and run-root-relative")
    if "/staging/" in f"/{path}/" or path.startswith("staging/"):
        raise ValueError("staging paths cannot be authoritative payload paths")
    return path


@dataclass(frozen=True)
class FullUpdateProposal:
    """Name one update artifact and the receipt that supplies all cycle metadata."""

    update_id: str  # Logical identity of this update artifact.
    cycle_receipt_id: str  # Sole reference to the authoritative cycle accounting row.
    base_global_version: int  # Global version from which the learner started this update.
    payload_relative_path: str  # Immutable run-root-relative tensor object path.
    payload_size: int  # Published payload size used at the consumer boundary.
    payload_sha256: str  # Published payload content digest used at the consumer boundary.
    tensor_schema_sha256: str  # Tensor layout identity expected by the merge consumer.
    tensor_dtype: str  # Protocol dtype stored in the tensor object.
    tensor_numel: int  # Flat parameter count stored in the tensor object.
    created_at: float  # Learner publication timestamp used for diagnostics.

    def __post_init__(self) -> None:
        """Reject malformed receipt references and update artifact metadata."""

        uuid4_string(self.update_id, name="update_id")
        identity(self.cycle_receipt_id, name="cycle_receipt_id")
        strict_int(self.base_global_version, name="base_global_version", minimum=0)
        _validate_relative_path(self.payload_relative_path)
        strict_int(self.payload_size, name="payload_size", minimum=1)
        sha256(self.payload_sha256, name="payload_sha256")
        sha256(self.tensor_schema_sha256, name="tensor_schema_sha256")
        tensor_dtype = nonempty_string(self.tensor_dtype, name="tensor_dtype")
        if tensor_dtype not in {"float32", "bfloat16"}:
            raise ValueError(f"unsupported tensor_dtype: {tensor_dtype}")
        strict_int(self.tensor_numel, name="tensor_numel", minimum=1)
        created_at = strict_float(self.created_at, name="created_at")
        if created_at < 0.0:
            raise ValueError("created_at must be >= 0")
        object.__setattr__(self, "created_at", created_at)

    @classmethod
    def from_json(
        cls, raw: bytes | str, *, max_bytes: int = 256 * 1024
    ) -> "FullUpdateProposal":
        """Decode one bounded JSON proposal using the sole current schema."""

        return cls.from_dict(
            decode_json_object(raw, name="FullUpdateProposal", max_bytes=max_bytes)
        )

    @classmethod
    def from_dict(cls, value: Any) -> "FullUpdateProposal":
        """Decode the exact current proposal schema without legacy fields."""

        payload = require_mapping(value, name="FullUpdateProposal")
        fields = {
            "update_id",
            "cycle_receipt_id",
            "base_global_version",
            "payload_relative_path",
            "payload_size",
            "payload_sha256",
            "tensor_schema_sha256",
            "tensor_dtype",
            "tensor_numel",
            "created_at",
        }
        require_exact_fields(payload, required=fields, name="FullUpdateProposal")
        return cls(
            update_id=uuid4_string(payload["update_id"], name="update_id"),
            cycle_receipt_id=identity(payload["cycle_receipt_id"], name="cycle_receipt_id"),
            base_global_version=strict_int(
                payload["base_global_version"], name="base_global_version", minimum=0
            ),
            payload_relative_path=_validate_relative_path(payload["payload_relative_path"]),
            payload_size=strict_int(payload["payload_size"], name="payload_size", minimum=1),
            payload_sha256=sha256(payload["payload_sha256"], name="payload_sha256"),
            tensor_schema_sha256=sha256(
                payload["tensor_schema_sha256"], name="tensor_schema_sha256"
            ),
            tensor_dtype=nonempty_string(payload["tensor_dtype"], name="tensor_dtype"),
            tensor_numel=strict_int(payload["tensor_numel"], name="tensor_numel", minimum=1),
            created_at=strict_float(payload["created_at"], name="created_at"),
        )

    def as_dict(self) -> dict[str, Any]:
        """Return the exact proposal wire object."""

        return {
            "update_id": self.update_id,
            "cycle_receipt_id": self.cycle_receipt_id,
            "base_global_version": self.base_global_version,
            "payload_relative_path": self.payload_relative_path,
            "payload_size": self.payload_size,
            "payload_sha256": self.payload_sha256,
            "tensor_schema_sha256": self.tensor_schema_sha256,
            "tensor_dtype": self.tensor_dtype,
            "tensor_numel": self.tensor_numel,
            "created_at": self.created_at,
        }

    def canonical_bytes(self) -> bytes:
        """Encode deterministic bytes for immutable publication and idempotency."""

        return json.dumps(
            self.as_dict(), sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")


@dataclass(frozen=True)
class AcceptedUpdate:
    """Reference a proposal and its authoritative receipt without copying receipt state."""

    proposal: FullUpdateProposal  # Immutable proposal artifact metadata.
    receipt: CycleReceipt  # Authoritative cycle identity, accounting, cursor, and fence.

    def __post_init__(self) -> None:
        """Require the proposal to match the update promised by its receipt."""

        if not isinstance(self.proposal, FullUpdateProposal):
            raise TypeError("accepted update requires a typed proposal")
        if not isinstance(self.receipt, CycleReceipt):
            raise TypeError("accepted update requires a typed cycle receipt")
        if (
            not self.receipt.proposal_expected
            or self.proposal.cycle_receipt_id != self.receipt.receipt_id
            or self.proposal.update_id != self.receipt.planned_update_id
            or self.proposal.payload_sha256 != self.receipt.planned_payload_sha256
        ):
            raise ValueError("accepted update does not match its cycle receipt plan")

    @property
    def effective_tokens_this_update(self) -> int:
        """Return the receipt-owned direct merge weight."""

        return self.receipt.effective_tokens_this_cycle

    def __getattr__(self, name: str) -> Any:
        """Delegate proposal fields first and remaining receipt fields second."""

        try:
            return getattr(self.proposal, name)
        except AttributeError:
            return getattr(self.receipt, name)
