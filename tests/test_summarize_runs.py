"""Verify unified baseline and Full Protocol run aggregation."""

from __future__ import annotations

import csv
import importlib.util
import json
import sqlite3
from pathlib import Path
import sys
from types import ModuleType

import pytest
import yaml

from fs_diloco.storage.audit_archive import build_audit_batch, publish_audit_batch
from fs_diloco.storage.paths import RunPaths


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "summarize_runs.py"


def _module() -> ModuleType:
    """Load the standalone tool without requiring tools to be a package."""

    specification = importlib.util.spec_from_file_location("summarize_runs", SCRIPT)
    assert specification is not None and specification.loader is not None
    module = importlib.util.module_from_spec(specification)
    sys.modules[specification.name] = module
    specification.loader.exec_module(module)
    return module


def _shared_config() -> dict[str, object]:
    """Return the pinned model, data, and optimizer identity shared by fixtures."""

    return {
        "model": {
            "name_or_path": "gpt2",
            "revision": "model-revision",
            "tokenizer_revision": "tokenizer-revision",
            "dtype": "bfloat16",
        },
        "data": {
            "dataset_name": "Salesforce/wikitext",
            "dataset_config_name": "wikitext-2-raw-v1",
            "revision": "dataset-revision",
            "train_split": "train",
            "block_size": 1024,
            "shuffle_blocks": True,
        },
    }


def _write_baseline_run(
    runs_root: Path,
    run_id: str,
    *,
    mode: str = "ddp",
    status: str = "completed",
    world_size: int = 2,
) -> Path:
    """Create one small current baseline run with six complete report steps."""

    run = runs_root / "torch_ddp_baselines" / run_id
    (run / "logs").mkdir(parents=True)
    (run / "metrics").mkdir()
    summary = {
        "status": status,
        "exit_status": 0,
        "run_id": run_id,
        "mode": mode,
        "backend": "nccl",
        "world_size": world_size,
        "max_steps": 60,
        "final_step": 60,
        "gradient_sync_count": 2 if mode == "ddp" else 0,
        "parameter_average_count": 0 if mode == "ddp" else 2,
        "completed_at": 130.0,
    }
    manifest = {
        "run_id": run_id,
        "world_size": world_size,
        "created_at": 100.0,
        "pbs_job_id": "123.opbs",
        "source_identity": {
            "git_commit": "1" * 40,
            "git_dirty": False,
            "source_fingerprint": "sha256:" + "2" * 64,
            "source_scopes": ["fs_diloco", "torch_ddp_baselines"],
        },
    }
    config = {
        **_shared_config(),
        "training": {
            "max_steps": 60,
            "micro_batch_size": 2,
            "gradient_accumulation_steps": 8,
            "seed": 1337,
            "grad_clip": 1.0,
            "log_every_steps": 10,
        },
        "optimizer": {
            "lr": 5.0e-5,
            "betas": [0.9, 0.95],
            "eps": 1.0e-8,
            "weight_decay": 0.1,
            "warmup_steps": 100,
            "min_lr_ratio": 0.1,
        },
        "distributed": {"periodic_average_interval": 30},
    }
    (run / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    (run / "training_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (run / "resolved_config.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
    for rank in range(world_size):
        events = [
            {
                "event_type": "optimizer_step",
                "rank": rank,
                "step": step,
                "loss": rank + step / 10,
            }
            for step in range(10, 61, 10)
        ]
        (run / "logs" / f"rank_{rank:03d}.jsonl").write_text(
            "".join(json.dumps(event) + "\n" for event in events),
            encoding="utf-8",
        )
    with (run / "metrics" / "synchronization.csv").open(
        "w", newline="", encoding="utf-8"
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=["timestamp", "duration_seconds"])
        writer.writeheader()
        writer.writerows(
            [
                {"timestamp": 105.0, "duration_seconds": 1.0},
                {"timestamp": 125.0, "duration_seconds": 2.0},
            ]
        )
    return run


def _write_full_protocol_run(
    runs_root: Path,
    run_id: str,
    *,
    archive_through_version: int | None = None,
    hard_crash_stream: int | None = None,
    crash_before_first_receipt: bool = False,
    ack_before_first_cycle_stream: int | None = None,
    terminal_contributors: int = 8,
    merge_counts: tuple[int, ...] | None = None,
) -> Path:
    """Create a finalized Full Protocol authority with optional terminal edge cases."""

    counts = merge_counts or (4,) * 10
    if len(counts) != 10:
        raise ValueError("fixture merge counts must cover ten global versions")
    run = runs_root / "full_protocol" / run_id
    control = run / "control"
    control.mkdir(parents=True)
    summary = {
        "authority": "full_protocol",
        "all_learners_stopped": True,
        "run_id": run_id,
        "final_version": 10,
        "finalized_at": 160.0,
    }
    descriptor = {
        "run_id": run_id,
        "created_at": 100.0,
    }
    source = {
        "git_commit": "1" * 40,
        "source_fingerprint": "sha256:" + "2" * 64,
    }
    config = {
        **_shared_config(),
        "sync": {
            "quorum_min": min(counts),
            "quorum_max": max(counts),
            "stop_after_outer_steps": 10,
        },
        "membership": {"stream_pool_size": 8, "bootstrap_instances": 8},
        "training": {
            "inner_steps": 200,
            "micro_batch_size": 2,
            "gradient_accumulation_steps": 8,
        },
        "inner_optimizer": {
            "lr": 5.0e-5,
            "betas": [0.9, 0.95],
            "eps": 1.0e-8,
            "weight_decay": 0.1,
            "warmup_steps": 100,
            "min_lr_ratio": 0.1,
        },
    }
    (control / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    (control / "run_descriptor.json").write_text(json.dumps(descriptor), encoding="utf-8")
    (control / "run_source_manifest.json").write_text(json.dumps(source), encoding="utf-8")
    (control / "run_config.resolved.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")

    database = control / "syncer_metadata.sqlite3"
    connection = sqlite3.connect(database)
    connection.executescript(
        """
        CREATE TABLE controller_state(singleton INTEGER, generation INTEGER, state TEXT);
        CREATE TABLE terminal_contributor_fences(
            generation INTEGER,
            stable_contributor_key TEXT,
            fence_json TEXT,
            state TEXT,
            final_cycle_seq INTEGER,
            hard_crash_gap_tokens_upper_bound INTEGER
        );
        CREATE TABLE contributor_progress(
            stable_contributor_key TEXT,
            last_cycle_seq INTEGER
        );
        CREATE TABLE updates(
            update_id TEXT,
            fence_json TEXT,
            local_step_end INTEGER,
            inner_steps INTEGER,
            status TEXT,
            applied_version INTEGER
        );
        CREATE TABLE learner_instances(pbs_job_id TEXT);
        CREATE TABLE syncer_epochs(pbs_job_id TEXT);
        INSERT INTO controller_state VALUES(1, 1, 'finalized');
        INSERT INTO syncer_epochs VALUES('syncer.opbs');
        """
    )
    fences: list[str] = []
    for stream in range(terminal_contributors):
        instance_id = f"instance-{stream}"
        fence = json.dumps(
            {
                "instance_id": instance_id,
                "placement_id": f"placement-{stream}",
                "placement_epoch": 1,
                "stream_id": stream,
                "stream_epoch": 1,
                "admission_generation": stream + 1,
                "admission_token_sha256": f"{stream:x}" * 64,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        fences.append(fence)
        crashed = stream == hard_crash_stream
        acknowledged_before_cycle = stream == ack_before_first_cycle_stream
        connection.execute(
            "INSERT INTO terminal_contributor_fences VALUES(1, ?, ?, ?, ?, ?)",
            (
                str(stream),
                fence,
                "hard_crash" if crashed else "acked",
                None if crashed else (0 if acknowledged_before_cycle else 10),
                3_276_800 if crashed else 0,
            ),
        )
        if not acknowledged_before_cycle and not (crashed and crash_before_first_receipt):
            connection.execute(
                "INSERT INTO contributor_progress VALUES(?, ?)",
                (str(stream), 3 if crashed else 10),
            )
        connection.execute("INSERT INTO learner_instances VALUES(?)", (f"{stream}.opbs",))
        if crashed or acknowledged_before_cycle:
            continue
        metrics = run / "metrics" / "learner" / instance_id
        metrics.mkdir(parents=True)
        (metrics / f"attempt-{stream}.jsonl").write_text(
            json.dumps(
                {
                    "event_type": "proposal_published",
                    "timestamp": 120.0 + stream,
                    "mean_loss": 2.0 + stream / 10,
                }
            )
            + "\n",
            encoding="utf-8",
        )
    local_steps = [0] * terminal_contributors
    for version, merge_count in enumerate(counts, start=1):
        for offset in range(merge_count):
            stream = (version * 4 + offset) % terminal_contributors
            if stream == hard_crash_stream and (
                crash_before_first_receipt or local_steps[stream] >= 600
            ):
                stream = (stream + 1) % terminal_contributors
            local_steps[stream] += 200
            connection.execute(
                "INSERT INTO updates VALUES(?, ?, ?, 200, 'applied', ?)",
                (f"update-{version}-{offset}", fences[stream], local_steps[stream], version),
            )
    if archive_through_version is not None:
        connection.row_factory = sqlite3.Row
        rows = [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM updates WHERE applied_version<=? ORDER BY update_id",
                (archive_through_version,),
            )
        ]
        payload = build_audit_batch(
            batch_id=f"through-v{archive_through_version}",
            record_kind="authority_history",
            cutoff_version=archive_through_version,
            records=[
                {"table": "updates", "primary_key": row["update_id"], "row": row} for row in rows
            ],
        )
        publish_audit_batch(RunPaths(run), payload)
        connection.execute(
            "DELETE FROM updates WHERE applied_version<=?",
            (archive_through_version,),
        )
    connection.commit()
    connection.close()
    return run


def _read_rows(path: Path) -> list[dict[str, str]]:
    """Read generated CSV rows without changing their textual values."""

    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def test_parse_baseline_extracts_unified_loss_workload_and_timing(tmp_path: Path) -> None:
    """Baseline rows must preserve their workload and final complete rank reports."""

    module = _module()
    run = _write_baseline_run(tmp_path / "runs", "ddp-run")

    row = module.parse_completed_run(run)

    assert row["run_kind"] == "torch_ddp_baseline"
    assert row["tokens_per_optimizer_step_per_contributor"] == 16384
    assert row["final_report_coordinate"] == "20;30;40;50;60"
    assert row["final_mean_loss"] == pytest.approx(4.5)
    assert row["training_time_seconds"] == pytest.approx(30.0)
    assert row["synchronization_time_seconds"] == pytest.approx(3.0)
    assert row["synchronization_time_fraction"] == pytest.approx(0.1)


def test_parse_full_protocol_uses_terminal_fences_and_bounded_merge_counts(
    tmp_path: Path,
) -> None:
    """Full Protocol rows use final fence telemetry and bounded per-version merges."""

    module = _module()
    run = _write_full_protocol_run(tmp_path / "runs", "full-protocol-run")

    row = module.parse_completed_run(run)

    assert row["run_kind"] == "fs_diloco_full_protocol"
    assert row["terminal_contributors"] == 8
    assert row["global_steps"] == 10
    assert row["merge_contributors_min"] == 4
    assert row["merge_contributors_max"] == 4
    assert row["merge_contributors_mean"] == pytest.approx(4.0)
    assert row["optimizer_steps_min"] == 2000
    assert row["optimizer_steps_max"] == 2000
    assert row["final_report_count"] == 8
    assert row["final_mean_loss"] == pytest.approx(2.35)


def test_parse_full_protocol_reports_variable_merge_counts(tmp_path: Path) -> None:
    """Variable quorum runs retain observed minimum, maximum, and mean merge widths."""

    module = _module()
    run = _write_full_protocol_run(
        tmp_path / "runs",
        "variable-quorum-run",
        merge_counts=(4, 8, 4, 8, 4, 8, 4, 8, 4, 8),
    )

    row = module.parse_completed_run(run)

    assert row["merge_contributors_min"] == 4
    assert row["merge_contributors_max"] == 8
    assert row["merge_contributors_mean"] == pytest.approx(6.0)


def test_parse_full_protocol_accepts_an_admitted_quorum_below_the_stream_pool(
    tmp_path: Path,
) -> None:
    """Submitted topology does not require all eight learners to enter terminal scope."""

    module = _module()
    run = _write_full_protocol_run(
        tmp_path / "runs",
        "four-admitted-run",
        terminal_contributors=4,
    )

    row = module.parse_completed_run(run)

    assert row["expected_contributors"] == 8
    assert row["terminal_contributors"] == 4
    assert row["optimizer_steps_min"] == 2000
    assert row["optimizer_steps_max"] == 2000


def test_parse_full_protocol_accepts_explicitly_unversioned_synthetic_inputs(
    tmp_path: Path,
) -> None:
    """Synthetic experiment summaries retain empty revisions instead of inventing Hub IDs."""

    module = _module()
    run = _write_full_protocol_run(tmp_path / "runs", "synthetic-full-protocol")
    config_path = run / "control/run_config.resolved.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    config["model"]["name_or_path"] = "synthetic-tiny"
    config["model"]["revision"] = None
    config["data"]["dataset_name"] = "synthetic"
    config["data"]["dataset_config_name"] = None
    config["data"]["revision"] = None
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")

    row = module.parse_completed_run(run)

    assert row["model_revision"] == ""
    assert row["dataset_revision"] == ""


def test_parse_full_protocol_includes_maintenance_archives(tmp_path: Path) -> None:
    """Completed summaries must reconstruct early updates removed from the hot database."""

    module = _module()
    run = _write_full_protocol_run(
        tmp_path / "runs",
        "archived-full-protocol-run",
        archive_through_version=9,
    )

    row = module.parse_completed_run(run)

    assert row["global_steps"] == 10
    assert row["optimizer_steps_min"] == 2000
    assert row["optimizer_steps_max"] == 2000


def test_parse_full_protocol_accepts_one_bounded_hard_crash(tmp_path: Path) -> None:
    """A fixed-capacity fault remains summarizable without fabricated crash telemetry."""

    module = _module()
    run = _write_full_protocol_run(
        tmp_path / "runs", "hard-crash-full-protocol-run", hard_crash_stream=7
    )

    row = module.parse_completed_run(run)

    assert row["terminal_contributors"] == 8
    assert row["optimizer_steps_min"] == 600
    assert row["final_report_count"] == 7
    assert "7" not in row["final_report_coordinate"].split(";")


def test_parse_full_protocol_accepts_hard_crash_without_progress(tmp_path: Path) -> None:
    """A pre-receipt hard crash contributes zero durable optimizer steps to the summary."""

    module = _module()
    run = _write_full_protocol_run(
        tmp_path / "runs",
        "pre-receipt-hard-crash-run",
        hard_crash_stream=7,
        crash_before_first_receipt=True,
    )

    row = module.parse_completed_run(run)

    assert row["terminal_contributors"] == 8
    assert row["optimizer_steps_min"] == 0
    assert row["final_report_count"] == 7

    # Hard-crash updates require a progress row even when none was committed before loss.
    database = run / "control" / "syncer_metadata.sqlite3"
    connection = sqlite3.connect(database)
    fence_json = connection.execute(
        "SELECT fence_json FROM terminal_contributor_fences WHERE stable_contributor_key='7'"
    ).fetchone()[0]
    connection.execute(
        "INSERT INTO updates VALUES('crash-update', ?, 200, 200, 'dropped', NULL)",
        (fence_json,),
    )
    connection.commit()
    connection.close()
    with pytest.raises(module.RunParseError, match="updates have no progress row"):
        module.parse_completed_run(run)


def test_parse_full_protocol_accepts_terminal_ack_before_first_cycle(tmp_path: Path) -> None:
    """A late-admitted learner may acknowledge terminal with zero durable cycles."""

    module = _module()
    run = _write_full_protocol_run(
        tmp_path / "runs",
        "pre-cycle-terminal-ack-run",
        ack_before_first_cycle_stream=7,
    )

    row = module.parse_completed_run(run)

    assert row["terminal_contributors"] == 8
    assert row["optimizer_steps_min"] == 0
    assert row["final_report_count"] == 7
    assert "7" not in row["final_report_coordinate"].split(";")


def test_csv_update_discovers_both_layouts_and_deduplicates(tmp_path: Path) -> None:
    """Recursive aggregation keeps one row per identity in deterministic path order."""

    module = _module()
    runs_root = tmp_path / "runs"
    _write_baseline_run(runs_root, "ddp-run")
    _write_full_protocol_run(runs_root, "full-protocol-run")
    _write_baseline_run(runs_root, "running-run", status="running")
    output = tmp_path / "results" / "runs.csv"

    assert module.update_summary_csv([runs_root], output) == (2, 0, 2)
    assert module.update_summary_csv([runs_root], output) == (0, 2, 2)
    assert [row["run_id"] for row in _read_rows(output)] == ["full-protocol-run", "ddp-run"]


def test_comparison_flags_thirty_percent_metric_increase(tmp_path: Path) -> None:
    """Comparison output must flag either metric whose increase exceeds 30%."""

    module = _module()
    runs_root = tmp_path / "runs"
    ddp = _write_baseline_run(runs_root, "ddp-run", mode="ddp", world_size=8)
    periodic = _write_baseline_run(
        runs_root,
        "periodic-run",
        mode="periodic_average",
        world_size=8,
    )
    full_protocol = _write_full_protocol_run(runs_root, "full-protocol-run")
    output = tmp_path / "runs.csv"
    comparison = tmp_path / "comparison.json"
    module.update_summary_csv([ddp, periodic, full_protocol], output)

    module.write_comparisons(output, comparison)

    payload = json.loads(comparison.read_text(encoding="utf-8"))
    assert payload["comparison_count"] == 2
    assert all(item["comparable_identity"] for item in payload["comparisons"])
    assert all(item["investigation_required"] for item in payload["comparisons"])


def test_comparison_accepts_a_metric_decrease_beyond_thirty_percent(tmp_path: Path) -> None:
    """A faster or lower-loss Full Protocol run is not an abnormal regression."""

    module = _module()
    runs_root = tmp_path / "runs"
    ddp = _write_baseline_run(runs_root, "ddp-run", mode="ddp", world_size=8)
    periodic = _write_baseline_run(
        runs_root,
        "periodic-run",
        mode="periodic_average",
        world_size=8,
    )
    full_protocol = _write_full_protocol_run(runs_root, "full-protocol-run")
    output = tmp_path / "runs.csv"
    module.update_summary_csv([ddp, periodic, full_protocol], output)
    rows = _read_rows(output)
    for row in rows:
        if row["run_kind"] == "fs_diloco_full_protocol":
            row["final_mean_loss"] = "1.0"
            row["training_time_seconds"] = "10.0"

    payload = module.build_comparisons(rows)

    assert all(not item["investigation_required"] for item in payload["comparisons"])
    assert all(
        not metric["increase_exceeds_threshold"]
        for item in payload["comparisons"]
        for metric in item["metrics"].values()
    )


def test_comparison_rejects_different_contributor_topologies(tmp_path: Path) -> None:
    """A two-rank diagnostic baseline cannot certify an eight-learner experiment."""

    module = _module()
    runs_root = tmp_path / "runs"
    ddp = _write_baseline_run(runs_root, "ddp-run", mode="ddp")
    periodic = _write_baseline_run(runs_root, "periodic-run", mode="periodic_average")
    full_protocol = _write_full_protocol_run(runs_root, "full-protocol-run")
    output = tmp_path / "runs.csv"
    module.update_summary_csv([ddp, periodic, full_protocol], output)

    rows = _read_rows(output)
    payload = module.build_comparisons(rows)

    assert all(
        item["identity_mismatches"] == ["expected_contributors"] for item in payload["comparisons"]
    )
    assert all(item["investigation_required"] for item in payload["comparisons"])


def test_invalid_completed_run_leaves_existing_csv_unchanged(tmp_path: Path) -> None:
    """A malformed completed artifact must not replace an existing valid table."""

    module = _module()
    runs_root = tmp_path / "runs"
    run = _write_baseline_run(runs_root, "ddp-run")
    output = tmp_path / "runs.csv"
    assert module.update_summary_csv([runs_root], output) == (1, 0, 1)
    original = output.read_bytes()
    manifest_path = run / "training_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["run_id"] = "different-run"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(module.RunParseError, match="IDs differ"):
        module.update_summary_csv([runs_root], output)

    assert output.read_bytes() == original
