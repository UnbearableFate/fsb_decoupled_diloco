"""Inspect one current four-table run without deriving formal metrics."""

from __future__ import annotations

import argparse
import json
import math
import stat
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ..storage.authority import AnalysisAuthority, RunState
from ..storage.run_initializer import RuntimeRun, load_runtime_run


class UnsupportedRunFormatError(RuntimeError):
    """Report a non-current run root for which no compatibility reader exists."""


def _load_current_run(shared_root: str | Path) -> RuntimeRun:
    """Load one current root and reject every other layout explicitly."""

    root = Path(shared_root)
    required = (
        root / "config.yaml",
        root / "control" / "run.json",
        root / "control" / "authority.sqlite3",
    )
    if not root.is_dir() or any(not path.is_file() or path.is_symlink() for path in required):
        raise UnsupportedRunFormatError("non-current run roots are unsupported")
    return load_runtime_run(root)


def _formal_metrics(state: RunState) -> dict[str, float | int | str]:
    """Copy and validate the sole persisted finalized run identity and metric tuple."""

    values = (
        state.created_at,
        state.finalized_at,
        state.training_time_seconds,
        state.final_mean_loss,
    )
    if state.phase != "finalized":
        raise RuntimeError("formal metrics require phase='finalized'")
    if any(value is None or not math.isfinite(value) for value in values):
        raise RuntimeError("finalized metric fields are incomplete or nonfinite")
    if (
        state.finalized_at is None
        or state.training_time_seconds != state.finalized_at - state.created_at
    ):
        raise RuntimeError("finalized training time is inconsistent with run_state")
    if (
        state.training_time_seconds is None
        or state.training_time_seconds < 0.0
        or state.final_mean_loss is None
        or state.final_mean_loss < 0.0
        or state.final_report_count is None
        or state.final_report_count <= 0
    ):
        raise RuntimeError("finalized metric values are invalid")
    return {
        "run_id": state.run_id,
        "created_at": state.created_at,
        "finalized_at": state.finalized_at,
        "training_time_seconds": state.training_time_seconds,
        "final_mean_loss": state.final_mean_loss,
        "final_report_count": state.final_report_count,
    }


def read_finalized_metrics(shared_root: str | Path) -> dict[str, float | int | str]:
    """Read formal run identity and metrics only from finalized ``run_state``."""

    runtime = _load_current_run(shared_root)
    with AnalysisAuthority(
        runtime.paths.sqlite_db,
        busy_timeout_ms=runtime.config.leader.business_busy_timeout_ms,
    ) as authority:
        state = authority.read_run_state()
    return _formal_metrics(state)


def _referenced_artifacts(
    runtime: RuntimeRun,
    global_relative_path: str,
    contribution_relative_paths: tuple[str, ...],
) -> list[str]:
    """Validate every artifact referenced by the four authoritative tables."""

    paths = [runtime.paths.resolve_relative(global_relative_path)]
    if not global_relative_path.startswith("globals/genesis/"):
        paths.append(runtime.paths.outer_path(paths[0]))
    paths.extend(
        runtime.paths.resolve_relative(relative_path)
        for relative_path in contribution_relative_paths
    )
    result: list[str] = []
    for path in paths:
        try:
            metadata = path.lstat()
        except FileNotFoundError as exc:
            raise RuntimeError(f"referenced artifact is missing: {path}") from exc
        if not stat.S_ISREG(metadata.st_mode):
            raise RuntimeError(f"referenced artifact is not a regular file: {path}")
        result.append(runtime.paths.relative(path))
    return result


def summarize_run(shared_root: str | Path) -> dict[str, Any]:
    """Materialize current control state and copy metrics only when finalized."""

    runtime = _load_current_run(shared_root)
    with AnalysisAuthority(
        runtime.paths.sqlite_db,
        busy_timeout_ms=runtime.config.leader.business_busy_timeout_ms,
    ) as authority:
        snapshot = authority.snapshot()
    global_model = snapshot.global_model
    state = snapshot.run_state
    return {
        "run": {
            "shared_root": str(runtime.paths.shared_root),
            "run_id": runtime.run_record["run_id"],
            "authority_relative_path": runtime.run_record["authority_relative_path"],
        },
        "global_model": asdict(global_model),
        "run_state": asdict(state),
        "learner_slots": [asdict(slot) for slot in snapshot.slots],
        "learner_contributions": [asdict(row) for row in snapshot.contributions],
        "referenced_artifacts": _referenced_artifacts(
            runtime,
            global_model.weight_relative_path,
            tuple(
                row.payload_relative_path
                for row in snapshot.contributions
                if row.payload_relative_path is not None
            ),
        ),
        "formal_metrics": _formal_metrics(state) if state.phase == "finalized" else None,
    }


def assert_summary(
    summary: dict[str, Any],
    *,
    expected_learners: int | None,
    expected_global_steps: int | None,
    require_terminal: bool,
) -> None:
    """Apply optional CLI assertions to one already materialized summary."""

    errors: list[str] = []
    global_model = summary["global_model"]
    state = summary["run_state"]
    slots = summary["learner_slots"]
    if expected_global_steps is not None and global_model["version"] != expected_global_steps:
        errors.append(
            f"latest version is {global_model['version']}, expected {expected_global_steps}"
        )
    if expected_learners is not None:
        terminal = [slot for slot in slots if slot["terminal_resolution"] is not None]
        current = [slot for slot in slots if slot["current_learner_id"] is not None]
        observed = terminal if terminal else current
        if len(observed) != expected_learners:
            errors.append(f"learner count is {len(observed)}, expected {expected_learners}")
    if require_terminal and state["phase"] != "finalized":
        errors.append("run is not finalized")
    if errors:
        raise RuntimeError("run assertion failed:\n" + "\n".join(f"- {item}" for item in errors))


def build_parser() -> argparse.ArgumentParser:
    """Build the sole current analysis command-line interface."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shared_root", type=Path)
    parser.add_argument("--expected-learners", type=int)
    parser.add_argument("--expected-global-steps", type=int)
    parser.add_argument("--require-terminal", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> None:
    """Print one current summary after applying requested assertions."""

    args = build_parser().parse_args(argv)
    summary = summarize_run(args.shared_root)
    assert_summary(
        summary,
        expected_learners=args.expected_learners,
        expected_global_steps=args.expected_global_steps,
        require_terminal=args.require_terminal,
    )
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
