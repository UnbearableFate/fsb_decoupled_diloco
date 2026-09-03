"""Delete unreferenced attempts only from one terminal quiescent run."""

from __future__ import annotations

import argparse
import json
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from fs_diloco.runtime.pbs_scheduler import (
    PBSJobObservation,
    PBSScheduler,
    SchedulerRequestSearch,
)
from fs_diloco.storage.authority import AnalysisAuthority, AuthoritySnapshot
from fs_diloco.storage.run_initializer import RuntimeRun, load_runtime_run


class CleanupRefusedError(RuntimeError):
    """Report that offline deletion safety could not be established."""


class SchedulerAdapter(Protocol):
    """Expose the live and historical scheduler reads used for quiescence."""

    def query(self, job_id: str, *, historical: bool = False) -> PBSJobObservation:
        """Return one bounded scheduler observation."""

    def search_launch_request(self, launch_request_id: str) -> SchedulerRequestSearch:
        """Return complete live and historical matches for one pending request."""


@dataclass(frozen=True)
class CleanupCandidate:
    """Capture one unreferenced regular file for race-safe deletion."""

    path: Path  # Resolved object path captured during inventory.
    relative_path: str  # Canonical run-relative deletion path.
    size_bytes: int  # Captured size used for identity revalidation.
    mtime_ns: int  # Captured nanosecond mtime used for race detection.
    device: int  # Captured device number used for identity revalidation.
    inode: int  # Captured inode number used for identity revalidation.
    reason: str  # Current protocol reason this file is redundant.

    def as_dict(self) -> dict[str, Any]:
        """Return the diagnostic projection without its absolute path."""

        return {
            "relative_path": self.relative_path,
            "size_bytes": self.size_bytes,
            "mtime_ns": self.mtime_ns,
            "device": self.device,
            "inode": self.inode,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class CleanupPlan:
    """Freeze one terminal run's retain set and deletable file identities."""

    run_root: Path  # Exact current run root.
    run_id: str  # Immutable run identity from run.json and run_state.
    phase: str  # Terminal phase observed during inventory.
    retained_relative_paths: tuple[str, ...]  # Complete SQLite artifact retain set.
    observed_job_ids: tuple[str, ...]  # Scheduler identities proven terminal.
    candidates: tuple[CleanupCandidate, ...]  # Immutable deletion inventory.

    @property
    def total_bytes(self) -> int:
        """Return the total byte count in the frozen inventory."""

        return sum(candidate.size_bytes for candidate in self.candidates)


def _scheduler_finished(scheduler: SchedulerAdapter, job_id: str) -> bool:
    """Require explicit finished evidence from a live or historical view."""

    live = scheduler.query(job_id)
    if live.classification == "finished":
        return True
    if live.classification not in {"no_record", "query_failed"}:
        return False
    return scheduler.query(job_id, historical=True).classification == "finished"


def _assert_quiescent(snapshot: AuthoritySnapshot, scheduler: SchedulerAdapter) -> tuple[str, ...]:
    """Require a terminal empty lease and terminal evidence for every actor job."""

    state = snapshot.run_state
    if state.phase not in {"finalized", "error"}:
        raise CleanupRefusedError("cleanup requires phase finalized or error")
    if state.leader_owner_id is not None or state.leader_lease_expires_at is not None:
        raise CleanupRefusedError("cleanup requires an empty leader lease")
    job_ids: set[str] = set()
    for slot in snapshot.slots:
        if slot.current_learner_id is not None:
            if slot.pbs_job_id is None:
                raise CleanupRefusedError(
                    f"cannot prove local learner quiescence for stream {slot.stream_id}"
                )
            job_ids.add(slot.pbs_job_id)
        if slot.pending_pbs_job_id is not None:
            job_ids.add(slot.pending_pbs_job_id)
        if slot.pending_launch_request_id is not None:
            search = scheduler.search_launch_request(slot.pending_launch_request_id)
            if not search.complete:
                raise CleanupRefusedError(
                    "cannot prove pending launch quiescence for "
                    f"stream {slot.stream_id}: {slot.pending_launch_request_id}"
                )
            for observation in search.matches:
                if observation.classification != "finished":
                    raise CleanupRefusedError(
                        f"pending actor job is not terminal: {observation.job_id}"
                    )
                job_ids.add(observation.job_id)
    for job_id in sorted(job_ids):
        if not _scheduler_finished(scheduler, job_id):
            raise CleanupRefusedError(f"actor job is not proven terminal: {job_id}")
    return tuple(sorted(job_ids))


def _retained_paths(runtime: RuntimeRun, snapshot: AuthoritySnapshot) -> tuple[str, ...]:
    """Materialize and validate the complete four-table artifact reference set."""

    retained = {
        snapshot.global_model.weight_relative_path,
        f"{snapshot.global_model.weight_relative_path}.outer",
    }
    retained.update(
        contribution.payload_relative_path
        for contribution in snapshot.contributions
        if contribution.payload_relative_path is not None
    )
    result = tuple(sorted(retained))
    for relative_path in result:
        try:
            path = runtime.paths.resolve_relative(relative_path)
            metadata = path.lstat()
        except (FileNotFoundError, ValueError) as exc:
            raise CleanupRefusedError(
                f"referenced artifact is missing or invalid: {relative_path}"
            ) from exc
        if not stat.S_ISREG(metadata.st_mode):
            raise CleanupRefusedError(f"referenced artifact is not a regular file: {relative_path}")
    return result


def _artifact_files(directory: Path, *, run_root: Path) -> tuple[Path, ...]:
    """List owned regular files without following or accepting symbolic links."""

    try:
        root_metadata = directory.lstat()
    except FileNotFoundError:
        return ()
    if not stat.S_ISDIR(root_metadata.st_mode):
        raise CleanupRefusedError(f"artifact root is not an owned directory: {directory}")
    files: list[Path] = []
    for current, directory_names, file_names in os.walk(directory, followlinks=False):
        current_path = Path(current)
        for name in tuple(directory_names):
            child = current_path / name
            try:
                metadata = child.lstat()
            except FileNotFoundError:
                directory_names.remove(name)
                continue
            if not stat.S_ISDIR(metadata.st_mode):
                raise CleanupRefusedError(f"artifact tree contains an unsafe directory: {child}")
        for name in file_names:
            child = current_path / name
            try:
                metadata = child.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISLNK(metadata.st_mode):
                raise CleanupRefusedError(f"artifact tree contains a symbolic link: {child}")
            if not stat.S_ISREG(metadata.st_mode):
                raise CleanupRefusedError(f"artifact tree contains an unsafe file: {child}")
            try:
                child.relative_to(run_root)
            except ValueError as exc:
                raise CleanupRefusedError(f"artifact scan escaped the run root: {child}") from exc
            files.append(child)
    return tuple(files)


def _is_attempt_or_staging(path: Path) -> bool:
    """Recognize only current attempt artifacts and unpublished temporary files."""

    return bool(
        path.name.endswith((".safetensors", ".safetensors.outer", ".tmp", ".part", ".staging"))
        or path.name.startswith(".tmp-")
    )


def _candidate(path: Path, *, runtime: RuntimeRun) -> CleanupCandidate:
    """Capture one owned regular-file identity for later deletion."""

    relative = runtime.paths.relative(path)
    try:
        metadata = path.lstat()
    except FileNotFoundError as exc:
        raise CleanupRefusedError(f"cleanup candidate disappeared: {relative}") from exc
    if not stat.S_ISREG(metadata.st_mode):
        raise CleanupRefusedError(f"cleanup candidate is not a regular file: {relative}")
    return CleanupCandidate(
        path=path,
        relative_path=relative,
        size_bytes=int(metadata.st_size),
        mtime_ns=int(metadata.st_mtime_ns),
        device=int(metadata.st_dev),
        inode=int(metadata.st_ino),
        reason="unreferenced artifact attempt",
    )


def build_cleanup_plan(
    run_root: str | Path,
    *,
    scheduler: SchedulerAdapter,
) -> CleanupPlan:
    """Inventory safe offline deletions without changing the terminal run."""

    runtime = load_runtime_run(run_root)
    with AnalysisAuthority(
        runtime.paths.sqlite_db,
        busy_timeout_ms=runtime.config.leader.business_busy_timeout_ms,
    ) as authority:
        snapshot = authority.snapshot()
    if snapshot.run_state.run_id != runtime.run_record["run_id"]:
        raise CleanupRefusedError("run.json and run_state identities do not match")
    observed_job_ids = _assert_quiescent(snapshot, scheduler)
    retained = _retained_paths(runtime, snapshot)
    retained_set = set(retained)
    files = (
        *_artifact_files(runtime.paths.globals, run_root=runtime.paths.shared_root),
        *_artifact_files(runtime.paths.updates, run_root=runtime.paths.shared_root),
    )
    candidates = tuple(
        _candidate(path, runtime=runtime)
        for path in sorted(files, key=runtime.paths.relative)
        if runtime.paths.relative(path) not in retained_set and _is_attempt_or_staging(path)
    )
    return CleanupPlan(
        run_root=runtime.paths.shared_root,
        run_id=snapshot.run_state.run_id,
        phase=snapshot.run_state.phase,
        retained_relative_paths=retained,
        observed_job_ids=observed_job_ids,
        candidates=candidates,
    )


def _manifest(plan: CleanupPlan, *, status: str) -> dict[str, Any]:
    """Build the non-authoritative diagnostic cleanup record."""

    return {
        "tool": "tools.clean_run",
        "status": status,
        "run_id": plan.run_id,
        "run_root": str(plan.run_root),
        "phase": plan.phase,
        "retained_relative_paths": list(plan.retained_relative_paths),
        "observed_job_ids": list(plan.observed_job_ids),
        "candidate_count": len(plan.candidates),
        "candidate_bytes": plan.total_bytes,
        "candidates": [candidate.as_dict() for candidate in plan.candidates],
    }


def _write_json_atomic(path: Path, payload: dict[str, Any], *, require_new: bool) -> None:
    """Publish or replace one fsynced diagnostic JSON without following links."""

    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    try:
        with temporary.open("x", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        if require_new:
            try:
                os.link(temporary, path, follow_symlinks=False)
            except FileExistsError as exc:
                raise CleanupRefusedError(f"cleanup manifest already exists: {path}") from exc
            temporary.unlink()
        else:
            if path.is_symlink() or not path.is_file():
                raise CleanupRefusedError("cleanup manifest ownership changed")
            os.replace(temporary, path)
        descriptor = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    finally:
        temporary.unlink(missing_ok=True)


def _unlink_owned_candidate(run_root: Path, candidate: CleanupCandidate) -> None:
    """Revalidate and unlink one candidate through directory descriptors."""

    relative = Path(candidate.relative_path)
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(run_root, flags)
    try:
        for component in relative.parts[:-1]:
            next_descriptor = os.open(component, flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = next_descriptor
        metadata = os.stat(relative.name, dir_fd=descriptor, follow_symlinks=False)
        if (
            not stat.S_ISREG(metadata.st_mode)
            or int(metadata.st_size) != candidate.size_bytes
            or int(metadata.st_mtime_ns) != candidate.mtime_ns
            or int(metadata.st_dev) != candidate.device
            or int(metadata.st_ino) != candidate.inode
        ):
            raise CleanupRefusedError(
                f"cleanup candidate changed after inventory: {candidate.relative_path}"
            )
        os.unlink(relative.name, dir_fd=descriptor)
        os.fsync(descriptor)
    except OSError as exc:
        raise CleanupRefusedError(
            f"cleanup candidate parent or object changed: {candidate.relative_path}"
        ) from exc
    finally:
        os.close(descriptor)


def execute_cleanup(
    plan: CleanupPlan,
    manifest_path: str | Path,
    *,
    scheduler: SchedulerAdapter,
) -> dict[str, Any]:
    """Recheck mutable safety conditions and execute one frozen inventory."""

    run_root = plan.run_root.resolve(strict=True)
    manifest_input = Path(manifest_path)
    manifest = manifest_input.parent.resolve(strict=True) / manifest_input.name
    if (
        manifest_input.is_symlink()
        or manifest.exists()
        or manifest == run_root
        or manifest.is_relative_to(run_root)
    ):
        raise CleanupRefusedError("cleanup manifest must be a new file outside the run root")
    planned = _manifest(plan, status="planned")
    _write_json_atomic(manifest, planned, require_new=True)
    deleted_count = 0
    deleted_bytes = 0
    try:
        if build_cleanup_plan(plan.run_root, scheduler=scheduler) != plan:
            raise CleanupRefusedError("terminal state or cleanup inventory changed")
        for candidate in plan.candidates:
            _unlink_owned_candidate(plan.run_root, candidate)
            deleted_count += 1
            deleted_bytes += candidate.size_bytes
    except Exception as exc:
        failed = {
            **planned,
            "status": "failed",
            "deleted_count": deleted_count,
            "deleted_bytes": deleted_bytes,
            "error": str(exc),
        }
        _write_json_atomic(manifest, failed, require_new=False)
        raise
    completed = {
        **planned,
        "status": "complete",
        "deleted_count": deleted_count,
        "deleted_bytes": deleted_bytes,
    }
    _write_json_atomic(manifest, completed, require_new=False)
    return completed


def build_parser() -> argparse.ArgumentParser:
    """Build the sole dry-run and explicit-execute interface."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--manifest", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run offline cleanup inventory or execution and report safe refusal."""

    args = build_parser().parse_args(argv)
    scheduler = PBSScheduler()
    try:
        plan = build_cleanup_plan(args.run_root, scheduler=scheduler)
        if args.execute:
            if args.manifest is None:
                raise CleanupRefusedError("--manifest is required with --execute")
            result = execute_cleanup(plan, args.manifest, scheduler=scheduler)
        else:
            if args.manifest is not None:
                raise CleanupRefusedError("--manifest is only accepted with --execute")
            result = _manifest(plan, status="dry_run")
    except (CleanupRefusedError, RuntimeError) as exc:
        print(f"REFUSED: {exc}", file=os.sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
