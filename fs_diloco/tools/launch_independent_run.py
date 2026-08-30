"""Submit compute initialization before independent four-table PBS actors."""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from ..core.config import ResolvedConfig, resolve_config
from ..runtime.pbs_scheduler import normalize_job_id
from ..storage.paths import RunPaths
from ..storage.run_initializer import validate_run_root


_WALLTIME_RE = re.compile(r"^[0-9]{2,4}:[0-5][0-9]:[0-5][0-9]$")
_QUEUE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


def _walltime_resource(value: str | None, *, required: bool) -> list[str]:
    """Return one bounded PBS walltime resource or reject unsafe omissions."""

    if value is None:
        if required:
            raise ValueError("submitting jobs requires every role's estimated walltime")
        return []
    if _WALLTIME_RE.fullmatch(value) is None or value == "00:00:00":
        raise ValueError(f"invalid PBS walltime: {value!r}")
    hours, minutes, seconds = (int(item) for item in value.split(":"))
    if hours * 3600 + minutes * 60 + seconds < 600:
        raise ValueError("PBS walltime must be at least 00:10:00")
    return ["-l", f"walltime={value}"]


def _queue_resource(value: str | None, *, required: bool) -> list[str]:
    """Return one shell-safe explicit PBS queue resource."""

    if value is None:
        if required:
            raise ValueError("submitting jobs requires an explicit queue")
        return []
    if _QUEUE_RE.fullmatch(value) is None:
        raise ValueError(f"invalid PBS queue: {value!r}")
    return ["-q", value]


def _qsub(command: list[str]) -> dict[str, Any]:
    """Classify one submission as accepted, rejected, or result-uncertain."""

    try:
        completed = subprocess.run(command, check=False, capture_output=True, text=True)
    except OSError as exc:
        return {
            "status": "uncertain",
            "returncode": None,
            "stdout": "",
            "stderr": repr(exc),
            "command": list(command),
        }
    stdout = completed.stdout.strip()
    submission: dict[str, Any] = {
        "status": "rejected",
        "returncode": int(completed.returncode),
        "stdout": stdout,
        "stderr": completed.stderr.strip(),
        "command": list(command),
    }
    if completed.returncode == 0 and stdout:
        submission["status"] = "submitted"
        submission["job_id"] = normalize_job_id(stdout.splitlines()[-1])
    elif completed.returncode == 0:
        submission["status"] = "uncertain"
        submission["stderr"] = "qsub returned success without an explicit job ID"
    return submission


def _initializer_qsub(
    *,
    resolved: ResolvedConfig,
    config_path: Path,
    project_root: Path,
    queue_resource: list[str],
    walltime_resource: list[str],
    log_root: Path | None,
) -> list[str]:
    """Build the blocking compute initializer submission command."""

    config = resolved.config
    variables = _pbs_variables(
        {
            "FS_DILOCO_CONFIG": str(config_path),
            "FS_DILOCO_RUN_ID": str(config.run.run_id),
            "FS_DILOCO_SHARED_ROOT": str(config.run.shared_root),
            "FS_DILOCO_INFERRED_PARAMETERS_B64": _encode_inferred_parameters(
                resolved.inferred_parameters
            ),
            "PROJECT_ROOT": str(project_root),
        }
    )
    return [
        "qsub",
        "-W",
        "block=true",
        *queue_resource,
        *walltime_resource,
        *([] if log_root is None else ["-o", str(log_root / "initializer.log")]),
        "-v",
        variables,
        str(project_root / "scripts/miyabi/agent/run_initializer.pbs"),
    ]


def _actor_qsubs(
    *,
    resolved: ResolvedConfig,
    project_root: Path,
    queue_resource: list[str],
    syncer_walltime_resource: list[str],
    learner_walltime_resource: list[str],
    log_root: Path | None,
) -> tuple[list[str], list[list[str]]]:
    """Build one Syncer command and one request-free template per bootstrap slot."""

    config = resolved.config
    common = {
        "FS_DILOCO_SHARED_ROOT": str(config.run.shared_root),
        "PROJECT_ROOT": str(project_root),
    }
    syncer = [
        "qsub",
        *queue_resource,
        *syncer_walltime_resource,
        *([] if log_root is None else ["-o", str(log_root / "syncer.log")]),
        "-v",
        _pbs_variables(common),
        str(project_root / "scripts/miyabi/agent/run_syncer.pbs"),
    ]
    learners = [
        [
            "qsub",
            *queue_resource,
            *learner_walltime_resource,
            *([] if log_root is None else ["-o", str(log_root / f"bootstrap_{slot:03d}.log")]),
            "-v",
            _pbs_variables({**common, "FS_DILOCO_STREAM_ID": str(slot)}),
            str(project_root / "scripts/miyabi/agent/run_learner.pbs"),
        ]
        for slot in range(config.membership.bootstrap_instances)
    ]
    return syncer, learners


def launch(
    *,
    config_path: str | Path,
    run_id: str | None,
    shared_root: str | None,
    project_root: str | Path,
    submit: bool,
    initializer_walltime: str | None = None,
    syncer_walltime: str | None = None,
    learner_walltime: str | None = None,
    log_root: str | Path | None = None,
    actor_queue: str | None = None,
) -> dict[str, Any]:
    """Initialize on compute, validate the final root, then submit all actors."""

    project_root = Path(project_root).resolve()
    config_path = Path(config_path).resolve()
    initializer_walltime_resource = _walltime_resource(
        initializer_walltime,
        required=submit,
    )
    syncer_walltime_resource = _walltime_resource(syncer_walltime, required=submit)
    learner_walltime_resource = _walltime_resource(learner_walltime, required=submit)
    queue_resource = _queue_resource(actor_queue, required=submit)
    if submit and log_root is None:
        raise ValueError("submitting jobs requires an explicit log root")
    resolved_log_root = None if log_root is None else Path(log_root).resolve()
    if submit and resolved_log_root is not None:
        resolved_log_root.mkdir(parents=True, exist_ok=False)
    resolved = resolve_config(
        config_path,
        run_id=run_id,
        shared_root=shared_root,
        project_root=project_root,
    )
    initializer_command = _initializer_qsub(
        resolved=resolved,
        config_path=config_path,
        project_root=project_root,
        queue_resource=queue_resource,
        walltime_resource=initializer_walltime_resource,
        log_root=resolved_log_root,
    )
    syncer_command, learner_templates = _actor_qsubs(
        resolved=resolved,
        project_root=project_root,
        queue_resource=queue_resource,
        syncer_walltime_resource=syncer_walltime_resource,
        learner_walltime_resource=learner_walltime_resource,
        log_root=resolved_log_root,
    )
    result: dict[str, Any] = {
        "run_id": resolved.config.run.run_id,
        "run_root": resolved.config.run.shared_root,
        "initializer_qsub": initializer_command,
        "syncer_qsub": syncer_command,
        "learner_qsubs": learner_templates,
        "actor_queue": actor_queue,
        "log_root": None if resolved_log_root is None else str(resolved_log_root),
        "submitted": submit,
    }
    if not submit:
        return result

    initializer_submission = _qsub(initializer_command)
    result["initializer_submission"] = initializer_submission
    if initializer_submission["status"] != "submitted":
        result["submission_status"] = (
            "initializer_uncertain"
            if initializer_submission["status"] == "uncertain"
            else "initializer_failed"
        )
        return result
    result["initializer_job_id"] = initializer_submission["job_id"]
    try:
        validate_run_root(
            str(resolved.config.run.shared_root),
            expected=resolved,
        )
    except Exception as exc:
        result["submission_status"] = "invalid_final_root"
        result["final_root_error"] = repr(exc)
        return result
    result["final_root_validated"] = True

    syncer_submission = _qsub(syncer_command)
    result["syncer_submission"] = syncer_submission
    if syncer_submission["status"] != "submitted":
        result["submission_status"] = (
            "syncer_uncertain" if syncer_submission["status"] == "uncertain" else "syncer_failed"
        )
        return result
    result["syncer_job_id"] = syncer_submission["job_id"]

    paths = RunPaths(Path(str(resolved.config.run.shared_root)))
    learner_submissions: list[dict[str, Any]] = []
    result["learner_submissions"] = learner_submissions
    for stream_id, template in enumerate(learner_templates):
        request = _create_bootstrap_pending(
            paths,
            stream_id=stream_id,
            deadline=time.time() + float(resolved.config.scaling.launch_request_ttl_seconds),
            busy_timeout_ms=resolved.config.leader.business_busy_timeout_ms,
        )
        _advance_bootstrap_pending(
            paths,
            stream_id=stream_id,
            request_id=request["request_id"],
            revision=request["revision"],
            expected_state="planned",
            target_state="submitting",
            pbs_job_id=None,
            busy_timeout_ms=resolved.config.leader.business_busy_timeout_ms,
        )
        variables_index = template.index("-v") + 1
        learner_command = list(template)
        learner_command[variables_index] = _append_pbs_variables(
            learner_command[variables_index],
            {"FS_DILOCO_LAUNCH_REQUEST_ID": request["request_id"]},
        )
        submission = _qsub(learner_command)
        submission["stream_id"] = stream_id
        submission["request_id"] = request["request_id"]
        learner_submissions.append(submission)
        if submission["status"] == "submitted":
            target_state = "submitted"
            pbs_job_id = str(submission["job_id"])
        elif submission["status"] == "rejected":
            target_state = "planned"
            pbs_job_id = None
        else:
            target_state = "uncertain"
            pbs_job_id = None
        _advance_bootstrap_pending(
            paths,
            stream_id=stream_id,
            request_id=request["request_id"],
            revision=request["revision"] + 1,
            expected_state="submitting",
            target_state=target_state,
            pbs_job_id=pbs_job_id,
            busy_timeout_ms=resolved.config.leader.business_busy_timeout_ms,
        )
    accepted = [
        str(submission["job_id"])
        for submission in learner_submissions
        if submission["status"] == "submitted"
    ]
    result["accepted_learner_job_ids"] = accepted
    if len(accepted) == len(learner_submissions):
        result["learner_job_ids"] = accepted
        result["submission_status"] = "submitted"
    elif any(submission["status"] == "uncertain" for submission in learner_submissions):
        result["submission_status"] = "learner_uncertain"
    else:
        result["submission_status"] = "partial"
    return result


def _create_bootstrap_pending(
    paths: RunPaths,
    *,
    stream_id: int,
    deadline: float,
    busy_timeout_ms: int,
) -> dict[str, Any]:
    """Create one bootstrap planned request on an empty vacant slot."""

    request_id = str(uuid.uuid4())
    connection = _connect(paths.sqlite_db, busy_timeout_ms=busy_timeout_ms)
    try:
        cursor = connection.execute(
            "UPDATE learner_slots SET "
            "pending_launch_request_id=?, pending_launch_source='bootstrap', "
            "pending_launch_state='planned', pending_launch_revision=0, "
            "pending_launch_deadline=? "
            "WHERE stream_id=? AND owner_state='vacant' "
            "AND pending_launch_request_id IS NULL "
            "AND EXISTS (SELECT 1 FROM run_state WHERE singleton=1 AND phase='open')",
            (request_id, deadline, stream_id),
        )
        if cursor.rowcount != 1:
            raise RuntimeError(f"bootstrap slot {stream_id} cannot accept a new pending launch")
    finally:
        connection.close()
    return {"request_id": request_id, "revision": 0}


def _advance_bootstrap_pending(
    paths: RunPaths,
    *,
    stream_id: int,
    request_id: str,
    revision: int,
    expected_state: str,
    target_state: str,
    pbs_job_id: str | None,
    busy_timeout_ms: int,
) -> None:
    """Advance one exact bootstrap request and increment its revision."""

    connection = _connect(paths.sqlite_db, busy_timeout_ms=busy_timeout_ms)
    try:
        cursor = connection.execute(
            "UPDATE learner_slots SET pending_launch_state=?, "
            "pending_launch_revision=pending_launch_revision+1, pending_pbs_job_id=? "
            "WHERE stream_id=? AND pending_launch_request_id=? "
            "AND pending_launch_source='bootstrap' AND pending_launch_state=? "
            "AND pending_launch_revision=?",
            (
                target_state,
                pbs_job_id,
                stream_id,
                request_id,
                expected_state,
                revision,
            ),
        )
        if cursor.rowcount != 1:
            raise RuntimeError(f"bootstrap pending launch changed for stream {stream_id}")
    finally:
        connection.close()


def _connect(path: Path, *, busy_timeout_ms: int) -> sqlite3.Connection:
    """Open one bounded autocommit control-plane SQLite connection."""

    connection = sqlite3.connect(path, isolation_level=None)
    connection.execute(f"PRAGMA busy_timeout={int(busy_timeout_ms)}")
    connection.execute("PRAGMA journal_mode=DELETE")
    connection.execute("PRAGMA synchronous=FULL")
    return connection


def _pbs_variables(values: dict[str, str]) -> str:
    """Encode a PBS variable list after rejecting delimiter injection."""

    encoded: list[str] = []
    for name, value in values.items():
        if not name or any(
            character not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_" for character in name
        ):
            raise ValueError(f"unsafe PBS variable name: {name!r}")
        if not value or any(character in value for character in ",\r\n"):
            raise ValueError(f"unsafe PBS variable value for {name}")
        encoded.append(f"{name}={value}")
    return ",".join(encoded)


def _append_pbs_variables(existing: str, values: dict[str, str]) -> str:
    """Append validated variables to one already validated PBS list."""

    additional = _pbs_variables(values)
    return f"{existing},{additional}" if existing else additional


def _encode_inferred_parameters(payload: dict[str, dict[str, Any]]) -> str:
    """Encode launcher-time inference provenance for delimiter-safe PBS transport."""

    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(serialized).decode("ascii")


def main(argv: list[str] | None = None) -> None:
    """Resolve launcher inputs, execute the bounded workflow, and print its result."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--run-id")
    parser.add_argument("--shared-root")
    parser.add_argument("--project-root", default=os.getcwd())
    parser.add_argument("--submit", action="store_true")
    parser.add_argument("--log-root", help="absolute actor log directory; required with --submit")
    parser.add_argument("--actor-queue", help="PBS queue for all submitted jobs")
    parser.add_argument("--initializer-walltime", help="compute initializer walltime (HH:MM:SS)")
    parser.add_argument("--syncer-walltime", help="Syncer walltime (HH:MM:SS)")
    parser.add_argument("--learner-walltime", help="Learner walltime (HH:MM:SS)")
    args = parser.parse_args(argv)
    result = launch(
        config_path=args.config,
        run_id=args.run_id,
        shared_root=args.shared_root,
        project_root=args.project_root,
        submit=args.submit,
        initializer_walltime=args.initializer_walltime,
        syncer_walltime=args.syncer_walltime,
        learner_walltime=args.learner_walltime,
        log_root=args.log_root,
        actor_queue=args.actor_queue,
    )
    json.dump(result, sys.stdout, sort_keys=True, indent=2)
    sys.stdout.write("\n")
    if args.submit and result.get("submission_status") != "submitted":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
