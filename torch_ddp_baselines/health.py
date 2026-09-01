"""Read-only completion checks for standalone distributed baseline runs."""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
from pathlib import Path
from typing import Any

from .artifacts import BaselineRunPaths, publish_create_only_json, safe_read_json

FATAL_LOG_PATTERN = re.compile(
    r"Traceback \(most recent call last\)|non-finite (?:loss|gradient|parameter)",
    re.IGNORECASE,
)


def _read_csv(path: Path) -> list[dict[str, str]]:
    """Read a complete CSV or return no rows for absent or malformed content."""

    try:
        with path.open("r", newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))
    except (FileNotFoundError, OSError, csv.Error):
        return []


def _fatal_log_evidence(paths: BaselineRunPaths) -> list[str]:
    """Locate structured or textual fatal evidence in rank logs."""

    evidence: list[str] = []
    for log_path in sorted(paths.logs_dir.glob("rank_*.jsonl")):
        try:
            lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line_number, line in enumerate(lines, start=1):
            fatal = bool(FATAL_LOG_PATTERN.search(line))
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                payload = None
            if isinstance(payload, dict) and payload.get("event_type") == "baseline_failed":
                fatal = True
            if fatal:
                evidence.append(f"{log_path}:{line_number}")
    return evidence


def evaluate_health(run_root: str | Path, *, mode: str) -> dict[str, Any]:
    """Evaluate terminal artifacts against the run's own immutable manifest."""

    paths = BaselineRunPaths(Path(run_root).resolve())
    result: dict[str, Any] = {
        "status": "FAIL",
        "passed": False,
        "run_root": str(paths.root),
        "mode": mode,
        "checks": {},
        "failures": [],
    }
    checks: dict[str, Any] = result["checks"]
    failures: list[str] = result["failures"]
    manifest = safe_read_json(paths.manifest)
    if manifest is None:
        failures.append("training manifest is missing or invalid")
        return result
    checks["manifest"] = True
    result.update(
        run_id=manifest.get("run_id"),
        candidate_commit=manifest.get("candidate_commit"),
        pbs_job_id=manifest.get("pbs_job_id"),
    )
    if manifest.get("mode") != mode:
        failures.append(f"manifest mode is {manifest.get('mode')!r}, expected {mode!r}")
    expected_world_size = int(manifest.get("expected_world_size", 0))
    max_steps = int(manifest.get("max_steps", 0))
    interval = int(manifest.get("periodic_average_interval", 0))
    result["configuration"] = {
        "optimizer": manifest.get("optimizer"),
        "max_steps": max_steps,
        "nominal_local_steps": interval,
        "nominal_global_steps": max_steps // interval if interval > 0 else None,
    }
    if expected_world_size <= 0 or max_steps <= 0 or interval <= 0 or max_steps % interval != 0:
        failures.append("manifest workload dimensions are invalid")
        return result
    if int(manifest.get("world_size", -1)) != expected_world_size:
        failures.append("manifest world size does not match its declared topology")
    runtimes = manifest.get("runtimes") or []
    runtime_ranks = sorted(int(item.get("rank", -1)) for item in runtimes)
    runtime_hosts = {str(item.get("hostname")) for item in runtimes}
    checks["runtime_ranks"] = runtime_ranks
    checks["runtime_hosts"] = sorted(runtime_hosts)
    if runtime_ranks != list(range(expected_world_size)):
        failures.append(f"runtime rank set is incomplete: {runtime_ranks}")
    if manifest.get("require_distinct_hosts") and len(runtime_hosts) != expected_world_size:
        failures.append(
            f"runtime host set has {len(runtime_hosts)} hosts, expected {expected_world_size}"
        )
    if manifest.get("backend") == "nccl" and any(
        item.get("device_type") != "cuda" for item in runtimes
    ):
        failures.append("not every NCCL runtime used CUDA")
    summary = safe_read_json(paths.summary)
    if summary is None:
        failures.append("terminal summary is missing or invalid")
    elif not (
        summary.get("status") == "completed"
        and int(summary.get("exit_status", -1)) == 0
        and int(summary.get("final_step", -1)) == max_steps
        and int(summary.get("gradient_sync_count", -1)) == (max_steps if mode == "ddp" else 0)
        and int(summary.get("parameter_average_count", -1))
        == (max_steps // interval if mode == "periodic_average" else 0)
    ):
        failures.append(f"training summary is not a successful {max_steps}-step run")
    checkpoint_files = sorted(
        path.name for path in paths.final_checkpoint.glob("*") if path.is_file()
    )
    checks["checkpoint_files"] = checkpoint_files
    if not checkpoint_files or not any(name.endswith(".safetensors") for name in checkpoint_files):
        failures.append("final safetensors checkpoint is missing")

    fatal_logs = _fatal_log_evidence(paths)
    checks["fatal_log_evidence"] = fatal_logs
    if fatal_logs:
        failures.append(f"fatal worker log evidence found in {len(fatal_logs)} locations")

    losses_by_step: dict[int, list[float]] = {step: [] for step in range(1, max_steps + 1)}
    rank_max_steps: dict[int, int] = {}
    rank_final_tokens: dict[int, int] = {}
    for rank in range(expected_world_size):
        rows = _read_csv(paths.rank_metrics(rank))
        if len(rows) != max_steps:
            failures.append(f"rank {rank} metrics contain {len(rows)} rows, expected {max_steps}")
        parsed: dict[int, dict[str, str]] = {}
        for row in rows:
            try:
                parsed[int(row["step"])] = row
            except (KeyError, TypeError, ValueError):
                continue
        rank_max_steps[rank] = max(parsed, default=0)
        missing_steps = [step for step in range(1, max_steps + 1) if step not in parsed]
        if missing_steps:
            failures.append(f"rank {rank} metrics are missing steps: {missing_steps[:8]}")
            continue
        cumulative_tokens = 0
        for step in range(1, max_steps + 1):
            try:
                loss = float(parsed[step]["loss"])
                tokens = int(parsed[step]["tokens"])
                reported_cumulative = int(parsed[step]["cumulative_tokens"])
                gradient_sync_count = int(parsed[step]["gradient_sync_count"])
                parameter_average_count = int(parsed[step]["parameter_average_count"])
                last_model_average_step = int(parsed[step]["last_model_average_step"])
            except (KeyError, TypeError, ValueError):
                failures.append(f"rank {rank} step {step} has invalid buffered metrics")
                continue
            cumulative_tokens += tokens
            expected_average_count = step // interval if mode == "periodic_average" else 0
            expected_last_average = expected_average_count * interval
            if (
                tokens <= 0
                or reported_cumulative != cumulative_tokens
                or gradient_sync_count != (step if mode == "ddp" else 0)
                or parameter_average_count != expected_average_count
                or last_model_average_step != expected_last_average
            ):
                failures.append(f"rank {rank} step {step} has inconsistent buffered metrics")
            if not math.isfinite(loss):
                failures.append(f"rank {rank} step {step} loss is non-finite")
            else:
                losses_by_step[step].append(loss)
        rank_final_tokens[rank] = cumulative_tokens
    checks["rank_max_steps"] = rank_max_steps
    checks["rank_final_tokens"] = rank_final_tokens
    if not failures:
        incomplete = [
            step for step, losses in losses_by_step.items() if len(losses) != expected_world_size
        ]
        if incomplete:
            failures.append(f"loss matrix is incomplete at steps: {incomplete[:8]}")
        else:
            means = {
                step: sum(losses) / expected_world_size for step, losses in losses_by_step.items()
            }
            window = min(50, max_steps)
            first_mean = sum(means[step] for step in range(1, window + 1)) / window
            tail_mean = (
                sum(means[step] for step in range(max_steps - window + 1, max_steps + 1)) / window
            )
            checks["loss_first_window_mean"] = first_mean
            checks["loss_tail_window_mean"] = tail_mean
            if tail_mean >= first_mean:
                failures.append(
                    f"loss did not decline: tail mean {tail_mean} is not below {first_mean}"
                )

    sync_rows = _read_csv(paths.sync_metrics)
    observed_sync_steps = [
        int(row["step"])
        for row in sync_rows
        if row.get("sync_kind") == ("gradient_all_reduce" if mode == "ddp" else "parameter_average")
        and row.get("step", "").isdigit()
    ]
    expected_sync_steps = (
        list(range(1, max_steps + 1))
        if mode == "ddp"
        else list(range(interval, max_steps + 1, interval))
    )
    checks["observed_sync_steps"] = observed_sync_steps
    if len(sync_rows) != len(expected_sync_steps) or observed_sync_steps != expected_sync_steps:
        failures.append("synchronization rows do not match the exact required step sequence")

    if not failures:
        result["status"] = "PASS"
        result["passed"] = True
    return result


def build_parser() -> argparse.ArgumentParser:
    """Construct the terminal health-check command-line interface."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--mode", choices=("ddp", "periodic_average"), required=True)
    parser.add_argument("--output", type=Path)
    return parser


def main() -> None:
    """Print machine-readable health evidence and return a gate-compatible status."""

    args = build_parser().parse_args()
    result = evaluate_health(args.run_root, mode=args.mode)
    if args.output is not None:
        publish_create_only_json(args.output.resolve(), result)
    print(json.dumps(result, sort_keys=True))
    raise SystemExit(0 if result["passed"] else 1)


if __name__ == "__main__":
    main()
