"""Verify the sole filesystem admission request and response wire protocol."""

from __future__ import annotations

from pathlib import Path

import pytest

import fs_diloco.storage.admission as admission_module
from fs_diloco.protocol.contributor import ContributorFence
from fs_diloco.protocol.data_cursor import ContributorResumeState
from fs_diloco.storage.admission import (
    ADMISSION_RESPONSE_FORMAT_VERSION,
    admission_request_error,
    admission_request_sha256,
    publish_admission_request_with_sha256,
    publish_admission_disposition,
    publish_admission_response,
)
from fs_diloco.storage.atomic_io import read_json
from fs_diloco.storage.paths import RunPaths


def test_request_carries_exact_bootstrap_authorization(tmp_path: Path) -> None:
    """A bootstrap request carries exactly one admission authorization source."""

    path, _digest = publish_admission_request_with_sha256(
        RunPaths(tmp_path),
        run_id="run-current",
        descriptor_sha256="d" * 64,
        instance_id="instance-1",
        stream_id=0,
        bootstrap_slot=0,
        admission_token_sha256="a" * 64,
    )
    request = read_json(path)

    assert request["bootstrap_slot"] == 0
    assert request["launch_request_id"] is None
    assert "mode" not in request
    assert (
        admission_request_error(
            request,
            run_id="run-current",
            descriptor_sha256="d" * 64,
        )
        is None
    )

    request["bootstrap_slot"] = None
    assert admission_request_error(request, run_id="run-current", descriptor_sha256="d" * 64) == (
        "MalformedAdmissionRequest",
        "request requires exactly one bootstrap or launch authorization",
    )


def test_request_rejects_legacy_mode_and_static_identity_fields(tmp_path: Path) -> None:
    """Removed mode and static identity fields are rejected as unknown wire data."""

    path, _digest = publish_admission_request_with_sha256(
        RunPaths(tmp_path),
        run_id="run-current",
        descriptor_sha256="d" * 64,
        instance_id="instance-1",
        stream_id=0,
        bootstrap_slot=0,
        admission_token_sha256="a" * 64,
    )
    for field, value in (("mode", "dynamic"), ("learner_id", "learner-0")):
        request = read_json(path)
        request[field] = value
        error = admission_request_error(
            request,
            run_id="run-current",
            descriptor_sha256="d" * 64,
        )
        assert error is not None
        assert error[0] == "MalformedAdmissionRequest"


def test_admission_response_carries_last_planned_update_identity(tmp_path: Path) -> None:
    """Admission recovery preserves the final planned update and current fence exactly."""

    fence = ContributorFence(
        instance_id="instance-1",
        placement_id="placement-1",
        placement_epoch=1,
        stream_id=0,
        stream_epoch=2,
        admission_generation=2,
        admission_token_sha256="a" * 64,
    )
    last_update_id = "00000000-0000-4000-8000-000000000001"
    path = publish_admission_response(
        RunPaths(tmp_path),
        epoch=1,
        owner_id="owner-1",
        request={
            "run_id": "run-current",
            "descriptor_sha256": "d" * 64,
            "instance_id": "instance-1",
            "stream_id": 0,
        },
        fence=fence,
        resume=ContributorResumeState(
            cursor=8,
            last_receipt_id="receipt-0-1",
            last_receipt_sha256="a" * 64,
            last_update_id=last_update_id,
            next_cycle_seq=2,
        ),
    )

    response = read_json(path)
    assert response["format_version"] == ADMISSION_RESPONSE_FORMAT_VERSION == 3
    assert response["fence"] == fence.as_dict()
    assert response["resume"]["last_update_id"] == last_update_id


def test_durable_disposition_retries_transient_cross_node_visibility(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An observed immutable disposition may become readable after a visibility delay."""

    paths = RunPaths(tmp_path)
    request = {
        "run_id": "run-current",
        "descriptor_sha256": "d" * 64,
        "instance_id": "instance-1",
        "stream_id": 0,
    }
    disposition_path = publish_admission_disposition(
        paths,
        request=request,
        epoch=1,
        owner_id="owner-1",
        outcome="admitted",
        control_path=tmp_path / "control" / "response.json",
    )
    original_safe_read_json = admission_module.safe_read_json
    read_attempts = 0

    def transient_safe_read_json(path: str | Path) -> dict[str, object] | None:
        """Hide the first disposition read to model cross-node visibility lag."""

        nonlocal read_attempts
        if Path(path) == disposition_path:
            read_attempts += 1
            if read_attempts == 1:
                return None
        return original_safe_read_json(path)

    monkeypatch.setattr(admission_module, "safe_read_json", transient_safe_read_json)

    admission_module._raise_durable_admission_rejection(
        paths,
        run_id="run-current",
        descriptor_sha256="d" * 64,
        actor_id="instance-1",
        attempt_id="instance-1",
        request_sha256=admission_request_sha256(request),
    )

    assert read_attempts == 2
