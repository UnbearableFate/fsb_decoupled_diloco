"""Small auditable PBS query and submission adapter for learner capacity."""

from __future__ import annotations

import math
import re
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any


TERMINAL_STATES = {"F", "X"}


def _pbs_variable_value(value: str | Path, *, name: str) -> str:
    result = str(value)
    if not result or any(character in result for character in ",=\n\r"):
        raise ValueError(f"{name} contains an unsafe PBS variable character")
    return result


def normalize_job_id(value: str) -> str:
    """Return the scheduler-stable job identity without a server suffix."""

    stripped = value.strip()
    if not stripped:
        raise ValueError("empty PBS job ID")
    normalized = stripped.split(".", 1)[0]
    if not normalized:
        raise ValueError("PBS job ID has an empty scheduler identity")
    return normalized


def parse_qstat_full(output: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    current_key: str | None = None
    for raw_line in output.splitlines():
        if raw_line.startswith(("\t", " ")) and current_key is not None and " = " not in raw_line:
            fields[current_key] += raw_line.strip()
            continue
        match = re.match(r"^\s*([^=]+?)\s*=\s*(.*)$", raw_line)
        if match:
            current_key = match.group(1).strip()
            fields[current_key] = match.group(2).strip()
    return fields


def parse_qstat_job_ids(output: str) -> tuple[str, ...]:
    """Extract PBS job IDs from the supported summary form of ``qstat``."""

    identifiers: list[str] = []
    for line in output.splitlines():
        first = line.split(maxsplit=1)[0] if line.split() else ""
        if re.fullmatch(r"[0-9]+(?:\[[0-9]+\])?(?:\.[A-Za-z0-9_.-]+)?", first):
            identifiers.append(first)
    return tuple(identifiers)


def classify_scheduler_state(fields: dict[str, str] | None) -> str:
    if fields is None:
        return "query_failed"
    if not fields:
        return "no_record"
    state = fields.get("job_state", "").upper()
    try:
        substate = int(fields.get("substate", ""))
    except ValueError:
        substate = None
    if state in TERMINAL_STATES:
        return "finished"
    if state in {"Q", "H", "W"}:
        return "queued"
    if state == "S":
        return "suspended"
    if state == "R" and substate is not None and substate < 42:
        return "prologue"
    if state in {"R", "E", "B"}:
        return "running"
    return "unknown"


@dataclass(frozen=True)
class PBSJobObservation:
    """Describe one bounded PBS observation without interpreting protocol state."""

    job_id: str
    classification: str
    fields: dict[str, str] | None
    returncode: int
    stderr: str


@dataclass(frozen=True)
class SchedulerRequestSearch:
    """Return complete live/history request matches or explicit query uncertainty."""

    complete: bool  # Both listings were fully scanned and every job read succeeded.
    matches: tuple[PBSJobObservation, ...]  # Unique normalized jobs across both views.


class PBSScheduler:
    """Submit and inspect learner jobs through bounded PBS subprocess calls."""

    def __init__(
        self,
        *,
        qsub_binary: str = "qsub",
        qstat_binary: str = "qstat",
        timeout_seconds: float = 30.0,
        request_scan_limit: int = 256,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        """Configure PBS binaries, command timeout, and bounded history scan size."""

        self.qsub_binary = qsub_binary
        self.qstat_binary = qstat_binary
        self.timeout_seconds = float(timeout_seconds)
        if not math.isfinite(self.timeout_seconds) or self.timeout_seconds <= 0.0:
            raise ValueError("timeout_seconds must be finite and positive")
        if (
            isinstance(request_scan_limit, bool)
            or not isinstance(request_scan_limit, int)
            or request_scan_limit < 1
        ):
            raise ValueError("request_scan_limit must be a positive integer")
        self.request_scan_limit = request_scan_limit
        self.monotonic = monotonic

    def query(self, job_id: str, *, historical: bool = False) -> PBSJobObservation:
        """Read one job with the scheduler's ordinary per-command timeout."""

        return self._query(job_id, historical=historical)

    def _query(
        self,
        job_id: str,
        *,
        historical: bool,
        deadline: float | None = None,
    ) -> PBSJobObservation:
        """Read one job while optionally sharing an absolute search deadline."""

        command = [self.qstat_binary]
        if historical:
            command.append("-H")
        command.extend(("-f", job_id))
        timeout = self.timeout_seconds
        if deadline is not None:
            timeout = min(timeout, max(0.0, deadline - self.monotonic()))
            if timeout <= 0.0:
                return PBSJobObservation(
                    job_id=normalize_job_id(job_id),
                    classification="query_failed",
                    fields=None,
                    returncode=-1,
                    stderr="request search budget exhausted",
                )
        try:
            completed = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return PBSJobObservation(
                job_id=normalize_job_id(job_id),
                classification="query_failed",
                fields=None,
                returncode=-1,
                stderr=repr(exc),
            )
        fields = parse_qstat_full(completed.stdout) if completed.returncode == 0 else None
        return PBSJobObservation(
            job_id=normalize_job_id(job_id),
            classification=classify_scheduler_state(fields),
            fields=fields,
            returncode=completed.returncode,
            stderr=completed.stderr.strip(),
        )

    def submit_learner(
        self,
        *,
        script: str | Path,
        launch_request_id: str,
        stream_id: int,
        shared_root: str | Path,
        walltime: str,
        queue: str | None = None,
    ) -> dict[str, Any]:
        """Submit one learner job with the minimal launch authorization variables."""

        launch_request_id = _pbs_variable_value(launch_request_id, name="launch_request_id")
        if isinstance(stream_id, bool) or not isinstance(stream_id, int) or stream_id < 0:
            raise ValueError("stream_id must be a non-negative integer")
        resolved_root = _pbs_variable_value(Path(shared_root).resolve(), name="shared_root")
        variable_items = [
            f"FS_DILOCO_SHARED_ROOT={resolved_root}",
            f"FS_DILOCO_LAUNCH_REQUEST_ID={launch_request_id}",
            f"FS_DILOCO_STREAM_ID={stream_id}",
        ]
        variables = ",".join(variable_items)
        name = f"diloco_l_{launch_request_id[-10:]}"
        if queue is not None and (
            not queue or any(not (character.isalnum() or character in "_.-") for character in queue)
        ):
            raise ValueError("learner queue contains unsafe PBS characters")
        command = [
            self.qsub_binary,
            "-N",
            name,
        ]
        if queue is not None:
            command.extend(("-q", queue))
        command.extend(
            (
                "-l",
                f"walltime={walltime}",
                "-v",
                variables,
                str(Path(script)),
            )
        )
        try:
            completed = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {
                "returncode": -1,
                "stdout": "",
                "stderr": repr(exc),
                "job_name": name,
                "launch_request_id": launch_request_id,
            }
        stdout = completed.stdout.strip()
        result: dict[str, Any] = {
            "returncode": completed.returncode,
            "stdout": stdout,
            "stderr": completed.stderr.strip(),
            "job_name": name,
            "launch_request_id": launch_request_id,
        }
        if completed.returncode == 0 and stdout:
            raw = stdout.splitlines()[-1]
            result["job_id_raw"] = raw
            result["job_id_normalized"] = normalize_job_id(raw)
        return result

    def search_launch_request(
        self,
        launch_request_id: str,
        *,
        timeout_seconds: float | None = None,
    ) -> SchedulerRequestSearch:
        """Search both PBS views and retain every exact request-id match."""

        launch_request_id = _pbs_variable_value(
            launch_request_id,
            name="launch_request_id",
        )
        budget = self.timeout_seconds if timeout_seconds is None else float(timeout_seconds)
        if not math.isfinite(budget) or budget < 0.0:
            raise ValueError("request search timeout must be finite and nonnegative")
        deadline = self.monotonic() + budget
        complete = True
        matches: dict[str, PBSJobObservation] = {}
        for historical in (False, True):
            available, observations = self._request_matches(
                launch_request_id,
                historical=historical,
                deadline=deadline,
            )
            complete = complete and available
            for observation in observations:
                existing = matches.get(observation.job_id)
                if existing is None or historical is False:
                    matches[observation.job_id] = observation
        return SchedulerRequestSearch(
            complete,
            tuple(matches[job_id] for job_id in sorted(matches)),
        )

    def _request_matches(
        self,
        launch_request_id: str,
        *,
        historical: bool,
        deadline: float,
    ) -> tuple[bool, tuple[PBSJobObservation, ...]]:
        """Return one scheduler view's exact matches and whether the scan was complete."""

        listing_command = [self.qstat_binary]
        if historical:
            listing_command.append("-H")
        timeout = min(self.timeout_seconds, max(0.0, deadline - self.monotonic()))
        if timeout <= 0.0:
            return False, ()
        try:
            completed = subprocess.run(
                listing_command,
                check=False,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False, ()
        if completed.returncode != 0:
            return False, ()
        job_ids = parse_qstat_job_ids(completed.stdout)
        complete = len(job_ids) <= self.request_scan_limit
        matches: list[PBSJobObservation] = []
        for job_id in reversed(job_ids[-self.request_scan_limit :]):
            observation = self._query(job_id, historical=historical, deadline=deadline)
            fields = observation.fields
            if fields is None:
                return False, tuple(matches)
            variables = {
                key: value
                for item in fields.get("Variable_List", "").split(",")
                for key, separator, value in (item.partition("="),)
                if separator
            }
            if variables.get("FS_DILOCO_LAUNCH_REQUEST_ID") != launch_request_id:
                continue
            matches.append(observation)
        return complete, tuple(matches)
