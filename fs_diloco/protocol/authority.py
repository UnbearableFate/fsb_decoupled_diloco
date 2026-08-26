"""Typed application objects exchanged with the authority boundary."""

from __future__ import annotations

import hashlib
import json
import signal
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any, Generic, TypeVar

from ._validation import (
    decode_json_object,
    identity,
    require_exact_fields,
    require_mapping,
    sha256,
    strict_float,
    strict_int,
)
from .contributor import ContributorFence
from .data_cursor import ContributorResumeState
from .proposal import AcceptedUpdate


class ProposalDisposition(str, Enum):
    """Classify one authority observation of a proposal pointer or object."""

    ACCEPTED = "accepted"
    EXACT_REPLAY = "exact_replay"
    IDENTITY_COLLISION = "identity_collision"
    MALFORMED = "malformed"
    MISSING = "missing"
    IDENTITY_MISMATCH = "identity_mismatch"
    MANUAL_REVIEW = "manual_review"
    STALE_FENCE = "stale_fence"
    POST_FENCE = "post_fence"


class ReadStatus(str, Enum):
    OK = "ok"
    NOT_FOUND = "not_found"
    TRANSIENT_IO = "transient_io"
    MALFORMED = "malformed"
    IDENTITY_MISMATCH = "identity_mismatch"


T = TypeVar("T")


@dataclass(frozen=True)
class ReadResult(Generic[T]):
    status: ReadStatus
    value: T | None = None
    diagnostic: str | None = None
    fingerprint: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, ReadStatus):
            raise ValueError("read result status must be a ReadStatus")
        if self.status is ReadStatus.OK and self.value is None:
            raise ValueError("an OK read result requires a value")
        if self.status is not ReadStatus.OK and self.value is not None:
            raise ValueError("a non-OK read result cannot carry a value")


class LaunchState(str, Enum):
    PLANNED = "planned"
    SUBMITTING = "submitting"
    SUBMISSION_UNKNOWN = "submission_unknown"
    SUBMITTED = "submitted"
    STARTED = "started"
    TERMINAL_UNCERTAIN = "terminal_uncertain"
    ADMITTED = "admitted"
    FAILED = "failed"
    EXPIRED = "expired"
    MANUAL_REVIEW = "manual_review"


class TerminalState(str, Enum):
    OPEN = "open"
    PRECLOSING = "preclosing"
    CLOSING = "closing"
    DRAINING = "draining"
    FINALIZED = "finalized"
    ERROR = "error"


@dataclass(frozen=True)
class AllocationLocalTerminationReceipt:
    """Bind an observed allocation-local Learner SIGKILL to one admitted process."""

    run_id: str  # Logical run whose authority may consume the receipt.
    descriptor_sha256: str  # Exact immutable run descriptor identity.
    pbs_job_id: str  # Shared allocation identity inherited by every actor child.
    rank: int  # MPI rank whose wrapper owned the terminated Learner child.
    hostname: str  # Node on which the admitted child and its wrapper ran.
    wrapper_pid: int  # Pre-registered resident wrapper process identity.
    wrapper_capability: str  # One-time secret bound by the pre-actor wrapper manifest.
    actor_role: str  # Fixed to learner so Syncer deaths cannot authorize Learners.
    child_pid: int  # Python Learner PID recorded by admission and wrapper wait.
    instance_id: str  # Exact old admitted Learner incarnation.
    stream_id: int  # Logical stream owned by the old incarnation.
    termination_signal: int  # Fixed to SIGKILL because weaker evidence is insufficient.
    signal_requested_at: float  # Wall time immediately before process-group SIGKILL.
    signal_observed_at: float  # Wall time after wait confirmed signal termination.
    content_sha256: str  # Canonical digest over every preceding field.

    def __post_init__(self) -> None:
        """Reject malformed identities, timelines, signals, and self-digests."""

        identity(self.run_id, name="run_id")
        sha256(self.descriptor_sha256, name="descriptor_sha256")
        identity(self.pbs_job_id, name="pbs_job_id")
        strict_int(self.rank, name="rank", minimum=0)
        identity(self.hostname, name="hostname")
        strict_int(self.wrapper_pid, name="wrapper_pid", minimum=1)
        sha256(self.wrapper_capability, name="wrapper_capability")
        if self.actor_role != "learner":
            raise ValueError("allocation-local termination receipt actor_role must be learner")
        strict_int(self.child_pid, name="child_pid", minimum=1)
        identity(self.instance_id, name="instance_id")
        strict_int(self.stream_id, name="stream_id", minimum=0)
        if self.termination_signal != int(signal.SIGKILL):
            raise ValueError("allocation-local termination receipt requires SIGKILL")
        requested_at = strict_float(self.signal_requested_at, name="signal_requested_at")
        observed_at = strict_float(self.signal_observed_at, name="signal_observed_at")
        if requested_at < 0.0 or observed_at < requested_at:
            raise ValueError("termination receipt timestamps are not ordered")
        object.__setattr__(self, "signal_requested_at", requested_at)
        object.__setattr__(self, "signal_observed_at", observed_at)
        sha256(self.content_sha256, name="content_sha256")
        if self.content_sha256 != self.expected_content_sha256():
            raise ValueError("allocation-local termination receipt digest mismatch")

    @classmethod
    def from_json(
        cls,
        raw: bytes | str,
        *,
        max_bytes: int = 64 * 1024,
    ) -> "AllocationLocalTerminationReceipt":
        """Decode one bounded JSON receipt while rejecting duplicate object keys."""

        return cls.from_dict(
            decode_json_object(
                raw,
                name="AllocationLocalTerminationReceipt",
                max_bytes=max_bytes,
            )
        )

    @classmethod
    def from_dict(cls, value: Any) -> "AllocationLocalTerminationReceipt":
        """Decode the exact allocation-local receipt schema without aliases."""

        payload = require_mapping(value, name="AllocationLocalTerminationReceipt")
        fields = {
            "run_id",
            "descriptor_sha256",
            "pbs_job_id",
            "rank",
            "hostname",
            "wrapper_pid",
            "wrapper_capability",
            "actor_role",
            "child_pid",
            "instance_id",
            "stream_id",
            "termination_signal",
            "signal_requested_at",
            "signal_observed_at",
            "content_sha256",
        }
        require_exact_fields(
            payload,
            required=fields,
            name="AllocationLocalTerminationReceipt",
        )
        return cls(
            run_id=identity(payload["run_id"], name="run_id"),
            descriptor_sha256=sha256(payload["descriptor_sha256"], name="descriptor_sha256"),
            pbs_job_id=identity(payload["pbs_job_id"], name="pbs_job_id"),
            rank=strict_int(payload["rank"], name="rank", minimum=0),
            hostname=identity(payload["hostname"], name="hostname"),
            wrapper_pid=strict_int(payload["wrapper_pid"], name="wrapper_pid", minimum=1),
            wrapper_capability=sha256(payload["wrapper_capability"], name="wrapper_capability"),
            actor_role=payload["actor_role"],
            child_pid=strict_int(payload["child_pid"], name="child_pid", minimum=1),
            instance_id=identity(payload["instance_id"], name="instance_id"),
            stream_id=strict_int(payload["stream_id"], name="stream_id", minimum=0),
            termination_signal=strict_int(
                payload["termination_signal"], name="termination_signal", minimum=1
            ),
            signal_requested_at=strict_float(
                payload["signal_requested_at"], name="signal_requested_at"
            ),
            signal_observed_at=strict_float(
                payload["signal_observed_at"], name="signal_observed_at"
            ),
            content_sha256=sha256(payload["content_sha256"], name="content_sha256"),
        )

    def as_dict(self) -> dict[str, Any]:
        """Return the exact JSON object represented by this receipt."""

        return asdict(self)

    def canonical_payload_bytes(self) -> bytes:
        """Encode the digest input, excluding the self-referential digest field."""

        payload = self.as_dict()
        del payload["content_sha256"]
        return json.dumps(
            payload,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")

    def expected_content_sha256(self) -> str:
        """Return the digest required for this receipt's immutable content."""

        return hashlib.sha256(self.canonical_payload_bytes()).hexdigest()

    def canonical_bytes(self) -> bytes:
        """Encode the complete receipt for immutable filesystem publication."""

        return json.dumps(
            self.as_dict(),
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")


@dataclass(frozen=True)
class SelectionCandidate:
    """Pair one receipt-bound update with its durable fairness credit."""

    proposal: AcceptedUpdate
    selection_credit: int

    def __post_init__(self) -> None:
        """Require a nonnegative selection credit."""

        strict_int(self.selection_credit, name="selection_credit", minimum=0)

    @property
    def stable_key(self) -> str:
        """Return the receipt-owned stable contributor key."""

        return self.proposal.stable_contributor_key


@dataclass(frozen=True)
class SelectionBatch:
    batch_id: str
    command_id: str
    owner_epoch: int
    target_version: int
    candidates: tuple[SelectionCandidate, ...]
    state: str = "selected"

    def __post_init__(self) -> None:
        identity(self.batch_id, name="batch_id")
        identity(self.command_id, name="command_id")
        strict_int(self.owner_epoch, name="owner_epoch", minimum=1)
        strict_int(self.target_version, name="target_version", minimum=0)
        if self.state not in {"selected", "prepared", "committed", "abandoned"}:
            raise ValueError(f"invalid selection batch state: {self.state}")
        keys = [candidate.stable_key for candidate in self.candidates]
        if len(set(keys)) != len(keys):
            raise ValueError("a selection batch cannot contain duplicate contributors")


@dataclass(frozen=True)
class SelectionAttempt:
    """One atomic selection attempt, including rows adjudicated as stale."""

    batch: SelectionBatch | None
    invalid_update_ids: tuple[str, ...]
    eligible_contributors: int

    def __post_init__(self) -> None:
        for update_id in self.invalid_update_ids:
            identity(update_id, name="invalid_update_id")
        if len(set(self.invalid_update_ids)) != len(self.invalid_update_ids):
            raise ValueError("invalid_update_ids must be unique")
        strict_int(self.eligible_contributors, name="eligible_contributors", minimum=0)


@dataclass(frozen=True)
class MergeFenceConflict:
    """Durable per-row disposition returned instead of a whole-batch exception."""

    publication_id: str
    invalid_update_ids: tuple[str, ...]
    reset_pending_update_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        identity(self.publication_id, name="publication_id")
        for name, values in (
            ("invalid_update_ids", self.invalid_update_ids),
            ("reset_pending_update_ids", self.reset_pending_update_ids),
        ):
            for update_id in values:
                identity(update_id, name=name)
            if len(set(values)) != len(values):
                raise ValueError(f"{name} must be unique")
        if set(self.invalid_update_ids) & set(self.reset_pending_update_ids):
            raise ValueError("invalid and reset-pending update IDs must be disjoint")


@dataclass(frozen=True)
class PublicationIntent:
    """Describe one prepared immutable checkpoint publication."""

    publication_id: str
    command_id: str
    owner_epoch: int
    target_version: int
    predecessor_version: int | None
    selection_batch_id: str | None
    weight_relative_path: str
    weight_size: int
    weight_sha256: str
    optim_relative_path: str
    optim_size: int
    optim_sha256: str
    state: str = "prepared"

    def __post_init__(self) -> None:
        """Validate version continuity, paths, sizes, digests, and state."""

        identity(self.publication_id, name="publication_id")
        identity(self.command_id, name="command_id")
        strict_int(self.owner_epoch, name="owner_epoch", minimum=1)
        strict_int(self.target_version, name="target_version", minimum=0)
        if self.target_version == 0:
            if self.predecessor_version is not None:
                raise ValueError("genesis publication cannot have a predecessor")
        elif self.predecessor_version != self.target_version - 1:
            raise ValueError("publication predecessor must be target_version - 1")
        if self.selection_batch_id is not None:
            identity(self.selection_batch_id, name="selection_batch_id")
        for name, path in (
            ("weight_relative_path", self.weight_relative_path),
            ("optim_relative_path", self.optim_relative_path),
        ):
            if not path or path.startswith("/") or ".." in path.split("/"):
                raise ValueError(f"{name} must be normalized and run-root-relative")
        strict_int(self.weight_size, name="weight_size", minimum=1)
        strict_int(self.optim_size, name="optim_size", minimum=1)
        sha256(self.weight_sha256, name="weight_sha256")
        sha256(self.optim_sha256, name="optim_sha256")
        if self.state not in {"prepared", "committed", "abandoned"}:
            raise ValueError(f"invalid publication intent state: {self.state}")


@dataclass(frozen=True)
class ContributorProgress:
    """Record the latest contiguous receipt and cursor for one stream."""

    stable_contributor_key: str
    last_cycle_seq: int
    last_receipt_id: str | None
    last_update_id: str | None
    data_cursor: int
    updated_at: float

    def __post_init__(self) -> None:
        """Validate empty and nonempty progress identities consistently."""

        identity(self.stable_contributor_key, name="stable_contributor_key")
        strict_int(self.last_cycle_seq, name="last_cycle_seq", minimum=0)
        strict_int(self.data_cursor, name="data_cursor", minimum=0)
        strict_float(self.updated_at, name="updated_at")
        if self.last_cycle_seq == 0:
            if (
                self.last_receipt_id is not None
                or self.last_update_id is not None
            ):
                raise ValueError("empty progress cannot name a last receipt or update")
        else:
            identity(self.last_receipt_id, name="last_receipt_id")
            if self.last_update_id is not None:
                identity(self.last_update_id, name="last_update_id")


@dataclass(frozen=True)
class TokenLedgerSummary:
    adjudicated_processed: int
    local_discarded: int
    direct_applied: int
    direct_dropped: int
    direct_quarantined_or_conflicted: int
    direct_reported_unpublished: int
    direct_outstanding: int
    carried_ancestry: int
    hard_crash_gap_tokens_upper_bound: int = 0

    def __post_init__(self) -> None:
        for name, value in vars(self).items():
            strict_int(value, name=name, minimum=0)
        if self.balance != 0:
            raise ValueError(f"token ledger does not balance: {self.balance}")

    @property
    def adjudicated_direct(self) -> int:
        return self.adjudicated_processed - self.local_discarded

    @property
    def terminal_direct(self) -> int:
        return (
            self.direct_applied
            + self.direct_dropped
            + self.direct_quarantined_or_conflicted
            + self.direct_reported_unpublished
            + self.direct_outstanding
        )

    @property
    def balance(self) -> int:
        return self.adjudicated_processed - self.local_discarded - self.terminal_direct


@dataclass(frozen=True)
class Admission:
    """Return the current stream fence and its durable resume state."""

    fence: ContributorFence  # Current ownership credential for the admitted instance.
    resume: ContributorResumeState  # Stream progress restored at admission time.

    def __post_init__(self) -> None:
        """Require the resume state to belong to the granted stream incarnation."""

        if not isinstance(self.fence, ContributorFence):
            raise ValueError("admission requires a contributor fence")
        if not isinstance(self.resume, ContributorResumeState):
            raise ValueError("admission requires typed contributor resume state")
        if self.resume.stream_epoch != self.fence.stream_epoch:
            raise ValueError("resume state stream epoch does not match the admission fence")


@dataclass(frozen=True)
class RetireIncarnation:
    instance_id: str
    reason: str
    fence: ContributorFence
