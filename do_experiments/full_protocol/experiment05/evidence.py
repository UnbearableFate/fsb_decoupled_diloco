"""Classify Experiment 05 validity before evaluating its four product gates."""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from pathlib import Path
from typing import Any

import yaml

from fs_diloco.storage.audit_archive import validate_audit_batch

from harness_io import publish_immutable_json, read_immutable_json
from scenarios import (
    DUAL_SYNCER_OBSERVATION_SECONDS,
    DUAL_SYNCER_START_DELAY_SECONDS,
    GLOBAL_STEPS,
    LEARNER_COUNT,
    LEARNER_FAILURE_DELAY_SECONDS,
    LOSS_THRESHOLD,
    SCENARIOS,
    SYNCER_FAILURE_MINIMUM_SECONDS,
    SYNCER_RANK,
    SYNCER_RESTART_DELAY_SECONDS,
    TRAINING_TIME_THRESHOLD_SECONDS,
    WORLD_SIZE,
)

PRODUCT_GATE_KEYS = (
    "final_authority_syncer_child_exit_zero",
    "global_version_25",
    "finite_final_mean_loss_below_3_3",
    "finite_canonical_training_time_below_1200",
)


def _json_object(path: Path) -> dict[str, Any]:
    """Read one required JSON object from current-run evidence."""

    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise RuntimeError(f"JSON evidence is not an object: {path}")
    return value


def _sha256(path: Path) -> str:
    """Hash one exact baseline or validator evidence file."""

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _authority_rows(
    run_root: Path,
    query: str,
    parameters: tuple[Any, ...] = (),
) -> tuple[dict[str, Any], ...]:
    """Read current authority rows without opening a writable connection."""

    database = (run_root / "control" / "syncer_metadata.sqlite3").resolve()
    connection = sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only=ON")
    try:
        return tuple(dict(row) for row in connection.execute(query, parameters).fetchall())
    finally:
        connection.close()


def _applied_update_counts(
    run_root: Path,
) -> tuple[dict[int, int], tuple[Path, ...]]:
    """Count applied updates across committed audit batches and live authority rows."""

    rows_by_update_id: dict[str, dict[str, Any]] = {}
    archive_paths: list[Path] = []
    archive_rows = _authority_rows(
        run_root,
        """
        SELECT archive_batch_id, cutoff_version, row_count, relative_path, sha256
        FROM archive_batches
        WHERE record_kind='authority_history' AND state='committed'
        ORDER BY cutoff_version, archive_batch_id
        """,
    )
    for metadata in archive_rows:
        relative_path = Path(str(metadata["relative_path"]))
        expected_relative_path = (
            Path("audit/batches/authority_history") / f"{metadata['archive_batch_id']}.json"
        )
        if relative_path != expected_relative_path:
            raise RuntimeError("authority audit batch path is not canonical")
        archive_path = (run_root / relative_path).resolve()
        if _sha256(archive_path) != metadata["sha256"]:
            raise RuntimeError("authority audit batch file checksum mismatch")
        payload = _json_object(archive_path)
        validate_audit_batch(payload)
        if (
            payload["batch_id"] != metadata["archive_batch_id"]
            or payload["record_kind"] != "authority_history"
            or payload["cutoff_version"] != metadata["cutoff_version"]
            or len(payload["records"]) != metadata["row_count"]
        ):
            raise RuntimeError("authority audit batch identity does not match authority")
        archive_paths.append(archive_path)
        for record in payload["records"]:
            if record["table"] != "updates":
                continue
            update_id = str(record["primary_key"])
            row = record["row"]
            prior = rows_by_update_id.setdefault(update_id, row)
            if prior != row:
                raise RuntimeError("authority audit batches disagree about an update")
    for row in _authority_rows(run_root, "SELECT * FROM updates"):
        update_id = str(row["update_id"])
        prior = rows_by_update_id.setdefault(update_id, row)
        if prior != row:
            raise RuntimeError("live and archived authority rows disagree about an update")
    counts: dict[int, int] = {}
    for row in rows_by_update_id.values():
        if row["status"] != "applied":
            continue
        version = int(row["applied_version"])
        counts[version] = counts.get(version, 0) + 1
    return counts, tuple(archive_paths)


def _immutable_files(root: Path, pattern: str) -> tuple[tuple[Path, dict[str, Any]], ...]:
    """Read immutable harness objects in stable path order."""

    return tuple((path, read_immutable_json(path)) for path in sorted(root.glob(pattern)))


def _scenario_timing(
    scenario_name: str,
    *,
    origin: float,
    observations: tuple[dict[str, Any], ...],
    starts: tuple[dict[str, Any], ...],
    exits: tuple[dict[str, Any], ...],
    harness_root: Path,
    run_root: Path,
) -> tuple[bool, dict[str, Any]]:
    """Validate applicable stagger and fault timing against the common barrier origin."""

    scenario = SCENARIOS[scenario_name]
    learner_starts = {
        int(item["rank"]): item
        for item in starts
        if item.get("role") == "learner" and item.get("label") == "learner_bootstrap"
    }
    offsets = {rank: float(item["started_at"]) - origin for rank, item in learner_starts.items()}
    delays_match = set(offsets) == set(range(LEARNER_COUNT)) and all(
        scenario.learner_delays[rank] - 1.0 <= offsets[rank] <= scenario.learner_delays[rank] + 10.0
        for rank in range(LEARNER_COUNT)
    )
    groups: dict[float, list[float]] = {}
    for rank, expected in enumerate(scenario.learner_delays):
        if rank in offsets:
            groups.setdefault(expected, []).append(offsets[rank])
    batches_tight = all(values and max(values) - min(values) <= 10.0 for values in groups.values())
    primary_starts = [
        item
        for item in starts
        if item.get("role") == "syncer" and item.get("label") == "syncer_primary"
    ]
    primary_offset = (
        None if len(primary_starts) != 1 else float(primary_starts[0]["started_at"]) - origin
    )
    observation_offsets = {
        int(item["rank"]): float(item["observed_at"]) - origin for item in observations
    }
    observations_timely = set(observation_offsets) == set(range(WORLD_SIZE)) and all(
        -1.0 <= offset <= 10.0 for offset in observation_offsets.values()
    )
    details: dict[str, Any] = {
        "learner_start_offsets": offsets,
        "expected_learner_delays": list(scenario.learner_delays),
        "batch_spread_within_10_seconds": batches_tight,
        "primary_syncer_start_offset": primary_offset,
        "barrier_observation_offsets": observation_offsets,
        "absolute_start_window_seconds": 10.0,
    }
    applicable = (
        delays_match
        and batches_tight
        and observations_timely
        and primary_offset is not None
        and -1.0 <= primary_offset <= 10.0
    )
    if scenario_name == "stagger_3_3_2":
        path = harness_root / "timeline" / "pre_quorum.json"
        observation = read_immutable_json(path) if path.is_file() else {}
        details["pre_quorum"] = observation
        applicable = applicable and observation.get("global_version") == 0
    if scenario.learner_fault_rank is not None:
        receipt_paths = sorted(
            (run_root / "control" / "allocation_local_sigkill_receipts").glob("*.json")
        )
        receipts = [_json_object(path) for path in receipt_paths]
        details["learner_termination_receipts"] = receipts
        applicable = (
            applicable
            and len(receipts) == 1
            and (
                float(receipts[0]["signal_requested_at"])
                >= origin + LEARNER_FAILURE_DELAY_SECONDS - 1.0
            )
        )
    if scenario.syncer_fault == "restart":
        path = harness_root / "timeline" / "syncer_restart.json"
        timeline = read_immutable_json(path) if path.is_file() else {}
        successor = next(
            (item for item in starts if item.get("label") == "syncer_successor"),
            None,
        )
        primary_exits = [
            item
            for item in exits
            if item.get("label") == "syncer_primary" and item.get("termination_signal") == 9
        ]
        details["syncer_restart"] = timeline
        applicable = (
            applicable
            and bool(timeline)
            and successor is not None
            and len(primary_exits) == 1
            and float(primary_exits[0]["observed_at"]) == float(timeline["signal_observed_at"])
            and (primary_exits[0].get("authority_epoch") or {}).get("owner_id")
            == timeline.get("authority_owner_id")
            and float(timeline["signal_requested_at"])
            >= origin + SYNCER_FAILURE_MINIMUM_SECONDS - 1.0
            and float(successor["started_at"])
            >= float(timeline["signal_observed_at"]) + SYNCER_RESTART_DELAY_SECONDS - 1.0
        )
    if scenario.syncer_fault == "dual":
        path = harness_root / "timeline" / "dual_syncer.json"
        timeline = read_immutable_json(path) if path.is_file() else {}
        primary_exits = [
            item
            for item in exits
            if item.get("label") == "syncer_primary" and item.get("termination_signal") == 9
        ]
        details["dual_syncer"] = timeline
        applicable = (
            applicable
            and bool(timeline)
            and len(primary_exits) == 1
            and float(primary_exits[0]["observed_at"])
            == float(timeline["primary_signal_observed_at"])
            and (primary_exits[0].get("authority_epoch") or {}).get("owner_id")
            == timeline.get("primary_owner_id")
            and float(timeline["candidate_started_at"])
            >= origin + DUAL_SYNCER_START_DELAY_SECONDS - 1.0
            and float(timeline["overlap_observed_seconds"]) >= DUAL_SYNCER_OBSERVATION_SECONDS - 1.0
        )
    return applicable, details


def _replacement_validity(
    scenario_name: str,
    *,
    run_root: Path,
    starts: tuple[dict[str, Any], ...],
    exits: tuple[dict[str, Any], ...],
) -> tuple[bool, dict[str, Any]]:
    """Prove a faulted Learner was replaced on its original host and placement."""

    scenario = SCENARIOS[scenario_name]
    if scenario.learner_fault_rank is None:
        return True, {"applicable": False}
    launches = _authority_rows(
        run_root,
        "SELECT * FROM launch_requests WHERE authorization_source='allocation_local_sigkill'",
    )
    if len(launches) != 1:
        return False, {"applicable": True, "launch_count": len(launches)}
    launch = launches[0]
    old_rows = _authority_rows(
        run_root,
        "SELECT * FROM learner_instances WHERE instance_id=?",
        (launch["replace_instance_id"],),
    )
    new_rows = _authority_rows(
        run_root,
        "SELECT * FROM learner_instances WHERE launch_request_id=?",
        (launch["request_id"],),
    )
    replacement_starts = [
        item
        for item in starts
        if item.get("label") == "learner_replacement"
        and int(item.get("rank", -1)) == scenario.learner_fault_rank
    ]
    if len(old_rows) != 1 or len(new_rows) != 1 or len(replacement_starts) != 1:
        return False, {
            "applicable": True,
            "old_count": len(old_rows),
            "new_count": len(new_rows),
            "start_count": len(replacement_starts),
        }
    receipt_paths = sorted(
        (run_root / "control" / "allocation_local_sigkill_receipts").glob("*.json")
    )
    receipts = [read_immutable_json(path) for path in receipt_paths]
    wrapper_manifest = read_immutable_json(
        run_root / "control" / "allocation_local_wrapper_manifest.json"
    )
    wrapper_participants = {
        int(item["rank"]): item for item in wrapper_manifest.get("participants", [])
    }
    wrapper = wrapper_participants.get(scenario.learner_fault_rank, {})
    old, new = old_rows[0], new_rows[0]
    old_exits = [
        item
        for item in exits
        if item.get("role") == "learner"
        and item.get("label") == "learner_bootstrap"
        and int(item.get("rank", -1)) == scenario.learner_fault_rank
        and int(item.get("child_pid", -1)) == int(old["pid"])
    ]
    valid = (
        len(receipts) == 1
        and len(old_exits) == 1
        and receipts[0].get("wrapper_pid") == wrapper.get("wrapper_pid")
        and receipts[0].get("hostname") == wrapper.get("hostname")
        and hashlib.sha256(
            str(receipts[0].get("wrapper_capability", "")).encode("ascii")
        ).hexdigest()
        == wrapper.get("wrapper_capability_sha256")
        and old_exits[0].get("termination_signal") == 9
        and float(receipts[0]["signal_observed_at"]) == float(old_exits[0]["observed_at"])
        and receipts[0]["content_sha256"] == launch["termination_receipt_sha256"]
        and float(launch["created_at"]) >= float(receipts[0]["signal_observed_at"]) - 1.0
        and float(replacement_starts[0]["started_at"]) >= float(launch["created_at"])
        and launch["state"] == "admitted"
        and launch["pbs_job_id"] == old["pbs_job_id"] == new["pbs_job_id"]
        and launch["stream_id"] == old["stream_id"] == new["stream_id"]
        and launch["authorized_placement_id"] == old["placement_id"] == new["placement_id"]
        and launch["replace_instance_id"] == old["instance_id"]
        and old["status"] == "expired"
        and old["status_reason"] == "allocation_local_sigkill"
        and old["hostname"] == new["hostname"] == replacement_starts[0]["hostname"]
        and int(new["placement_epoch"]) == int(old["placement_epoch"]) + 1
        and int(new["stream_epoch"]) == int(old["stream_epoch"]) + 1
    )
    return valid, {
        "applicable": True,
        "launch": launch,
        "old_instance": old,
        "replacement_instance": new,
        "replacement_start": replacement_starts[0],
        "termination_receipts": receipts,
        "wrapper_manifest_participant": wrapper,
        "old_child_exit_receipts": old_exits,
    }


def _workload_validity(
    scenario_name: str,
    *,
    project_root: Path,
    run_root: Path,
) -> tuple[bool, dict[str, Any]]:
    """Validate the immutable workload, quorum, scaling, and applied merge identity."""

    from fs_diloco.core.config import config_to_dict, load_config

    config_path = run_root / "control" / "run_config.resolved.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise RuntimeError("resolved Experiment 05 config is not a mapping")
    expected_quorum_max = (
        4
        if scenario_name
        in {
            "learner_failure_simultaneous",
            "learner_failure_staggered",
            "syncer_failureous",
            "dual_syncer",
        }
        else 8
    )
    expected_config = config_to_dict(
        load_config(project_root / "do_experiments/full_protocol/experiment05/experiment.yaml")
    )
    actual_config = config_to_dict(load_config(config_path))
    expected_config["sync"]["quorum_max"] = expected_quorum_max
    expected_sections = {key: value for key, value in expected_config.items() if key != "run"}
    actual_sections = {key: value for key, value in actual_config.items() if key != "run"}
    counts, authority_archive_paths = _applied_update_counts(run_root)
    launch_sources = [
        str(row["authorization_source"])
        for row in _authority_rows(run_root, "SELECT authorization_source FROM launch_requests")
    ]
    capacity_count = int(
        _authority_rows(run_root, "SELECT COUNT(*) AS count FROM capacity_observations")[0]["count"]
    )
    learner_fault = SCENARIOS[scenario_name].learner_fault_rank is not None
    local_launch_count = launch_sources.count("allocation_local_sigkill")
    valid = (
        actual_sections == expected_sections
        and config.get("model", {}).get("name_or_path") == "gpt2"
        and config.get("model", {}).get("revision") == "607a30d783dfa663caf39e06633721c8d4cfcd7e"
        and config.get("data", {}).get("dataset_name") == "Salesforce/wikitext"
        and config.get("data", {}).get("revision") == "b08601e04326c79dfdd32d625aee71d232d685c3"
        and config.get("training", {}).get("inner_steps") == 200
        and config.get("sync", {}).get("stop_after_outer_steps") == 25
        and config.get("sync", {}).get("quorum_min") == 4
        and config.get("sync", {}).get("quorum_max") == expected_quorum_max
        and config.get("membership", {}).get("stream_pool_size") == 8
        and config.get("membership", {}).get("bootstrap_instances") == 8
        and config.get("scaling", {}).get("enabled") is False
        and capacity_count == 0
        and set(counts) == set(range(1, GLOBAL_STEPS + 1))
        and all(4 <= count <= expected_quorum_max for count in counts.values())
        and set(launch_sources) <= {"bootstrap", "allocation_local_sigkill"}
        and local_launch_count == int(learner_fault)
    )
    return valid, {
        "authority_archive_paths": [str(path) for path in authority_archive_paths],
        "expected_quorum_min": 4,
        "expected_quorum_max": expected_quorum_max,
        "applied_updates_by_version": counts,
        "launch_authorization_sources": launch_sources,
        "capacity_observation_count": capacity_count,
        "resolved_config_path": str(config_path.resolve()),
    }


def _final_syncer_exit(
    run_root: Path,
    exits: tuple[dict[str, Any], ...],
) -> tuple[bool, bool, dict[str, Any]]:
    """Match the final authority epoch and separately report its child exit-zero gate."""

    epochs = _authority_rows(run_root, "SELECT * FROM syncer_epochs ORDER BY epoch")
    if not epochs:
        return False, False, {"error": "syncer_epochs is empty"}
    final = epochs[-1]
    matches = [
        item
        for item in exits
        if item.get("role") == "syncer"
        and int(item.get("rank", -1)) == SYNCER_RANK
        and item.get("authority_epoch") is not None
        and item["authority_epoch"].get("owner_id") == final["owner_id"]
        and item["authority_epoch"].get("hostname") == final["hostname"]
        and int(item["authority_epoch"].get("pid", -1)) == int(final["pid"])
        and int(item["child_pid"]) == int(final["pid"])
        and item.get("hostname") == final["hostname"]
    ]
    identity_matches = len(matches) == 1
    exit_zero = identity_matches and (
        matches[0].get("exit_code") == 0
        and matches[0].get("wait_returncode") == 0
        and final["final_state"] == "released"
    )
    return (
        identity_matches,
        exit_zero,
        {
            "final_epoch": final,
            "matching_child_exit_receipts": matches,
        },
    )


def evaluate_product_gates(
    *,
    final_syncer_exit_zero: bool,
    global_version: int | None,
    final_mean_loss: float | None,
    training_time_seconds: float | None,
) -> dict[str, bool]:
    """Evaluate exactly four product gates without admitting diagnostic fields."""

    gates = {
        "final_authority_syncer_child_exit_zero": final_syncer_exit_zero is True,
        "global_version_25": global_version == GLOBAL_STEPS,
        "finite_final_mean_loss_below_3_3": (
            final_mean_loss is not None
            and math.isfinite(final_mean_loss)
            and final_mean_loss < LOSS_THRESHOLD
        ),
        "finite_canonical_training_time_below_1200": (
            training_time_seconds is not None
            and math.isfinite(training_time_seconds)
            and training_time_seconds < TRAINING_TIME_THRESHOLD_SECONDS
        ),
    }
    if tuple(gates) != PRODUCT_GATE_KEYS:
        raise AssertionError("product gate schema changed")
    return gates


def _baseline_comparison(
    project_root: Path,
    reference_path: Path,
    row: dict[str, Any],
) -> dict[str, Any]:
    """Compare against the two fixed exact baseline summaries without runtime selection."""

    from tools.summarize_runs import parse_completed_run

    reference = _json_object(reference_path)
    baselines = reference.get("baselines")
    workload = reference.get("workload_identity", {})
    shared_source = reference.get("shared_source_identity", {})
    if not isinstance(baselines, list) or len(baselines) != 2:
        raise RuntimeError("baseline reference must name exactly two runs")
    results: list[dict[str, Any]] = []
    for item in baselines:
        if not isinstance(item, dict):
            raise RuntimeError("baseline reference entry is invalid")
        summary_path = project_root / str(item["summary_path"])
        source_path = project_root / str(item["source_identity_path"])
        config_path = summary_path.parent / "resolved_config.yaml"
        if _sha256(summary_path) != item["summary_sha256"]:
            raise RuntimeError("fixed baseline summary digest mismatch")
        if _sha256(config_path) != workload.get("resolved_config_sha256"):
            raise RuntimeError("fixed baseline config digest mismatch")
        if _sha256(source_path) != shared_source.get("source_identity_sha256"):
            raise RuntimeError("fixed baseline source digest mismatch")
        source = _json_object(source_path)
        if any(
            source.get(key) != shared_source.get(key)
            for key in ("git_commit", "git_dirty", "source_fingerprint")
        ):
            raise RuntimeError("fixed baseline source identity mismatch")
        baseline = parse_completed_run(summary_path.parent)
        if baseline["run_id"] != item["run_id"] or baseline["mode"] != item["mode"]:
            raise RuntimeError("fixed baseline identity mismatch")
        results.append(
            {
                "mode": baseline["mode"],
                "run_id": baseline["run_id"],
                "summary_path": str(summary_path.resolve()),
                "source_identity_path": str(source_path.resolve()),
                "resolved_config_path": str(config_path.resolve()),
                "final_mean_loss": baseline["final_mean_loss"],
                "training_time_seconds": baseline["training_time_seconds"],
                "loss_difference": row["final_mean_loss"] - baseline["final_mean_loss"],
                "training_time_difference_seconds": row["training_time_seconds"]
                - baseline["training_time_seconds"],
            }
        )
    return {"status": "complete", "references": results}


def _warm_data_cache_validity(
    run_root: Path,
    summary_row: dict[str, Any],
) -> tuple[bool, dict[str, Any], tuple[Path, ...]]:
    """Verify warm-hit telemetry and one shared artifact across all eight Learners."""

    expected_recipe = summary_row.get("data_recipe_sha256")
    expected_payload = summary_row.get("data_payload_sha256")
    if not isinstance(expected_recipe, str) or not isinstance(expected_payload, str):
        raise RuntimeError("summary lacks global data artifact identity")
    metric_paths = tuple(sorted((run_root / "metrics").glob("**/*.jsonl")))
    learner_attempts: list[dict[str, Any]] = []
    syncer_attempts: list[dict[str, Any]] = []
    for path in metric_paths:
        rows: list[dict[str, Any]] = []
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise RuntimeError(f"invalid telemetry JSON at {path}:{line_number}") from exc
            if not isinstance(row, dict):
                raise RuntimeError(f"telemetry row is not an object at {path}:{line_number}")
            rows.append(row)
        if not rows:
            continue
        kinds = {row.get("actor_kind") for row in rows}
        if kinds == {"learner"}:
            event_types = {row.get("event_type") for row in rows}
            if "first_batch_ready" not in event_types:
                continue
            artifact_events = [
                row for row in rows if row.get("event_type") == "data_artifact_validated"
            ]
            first_events = [row for row in rows if row.get("event_type") == "first_batch_ready"]
            admission = next(
                (row for row in rows if row.get("event_type") == "admission_granted"),
                None,
            )
            learner_attempts.append(
                {
                    "path": str(path),
                    "stream_id": (
                        None if admission is None else admission.get("fence", {}).get("stream_id")
                    ),
                    "artifact_events": artifact_events,
                    "first_events": first_events,
                    "event_types": event_types,
                }
            )
        elif kinds == {"syncer"} and any(
            row.get("event_type") == "data_cache_lookup_started" for row in rows
        ):
            syncer_attempts.append(
                {
                    "path": str(path),
                    "rows": rows,
                    "event_types": {row.get("event_type") for row in rows},
                }
            )
    learner_valid = (
        len(learner_attempts) == LEARNER_COUNT
        and {attempt["stream_id"] for attempt in learner_attempts} == set(range(LEARNER_COUNT))
        and all(
            len(attempt["artifact_events"]) == 1
            and len(attempt["first_events"]) == 1
            and attempt["artifact_events"][0].get("recipe_sha256") == expected_recipe
            and attempt["artifact_events"][0].get("payload_sha256") == expected_payload
            and attempt["first_events"][0].get("recipe_sha256") == expected_recipe
            and attempt["first_events"][0].get("payload_sha256") == expected_payload
            for attempt in learner_attempts
        )
    )
    syncer_valid = bool(syncer_attempts) and all(
        "data_cache_hit" in attempt["event_types"]
        and "data_cache_build_started" not in attempt["event_types"]
        and "data_cache_build_completed" not in attempt["event_types"]
        and all(
            row.get("recipe_sha256") == expected_recipe
            and row.get("payload_sha256") == expected_payload
            for row in attempt["rows"]
            if row.get("event_type") in {"data_cache_hit", "data_binding_published"}
        )
        for attempt in syncer_attempts
    )
    details = {
        "recipe_sha256": expected_recipe,
        "payload_sha256": expected_payload,
        "payload_size_bytes": summary_row.get("data_payload_size_bytes"),
        "block_count": summary_row.get("data_block_count"),
        "cache_root": summary_row.get("data_cache_root"),
        "learner_attempt_count": len(learner_attempts),
        "learner_streams": sorted(
            attempt["stream_id"]
            for attempt in learner_attempts
            if isinstance(attempt["stream_id"], int)
        ),
        "syncer_attempt_count": len(syncer_attempts),
        "warm_hit_without_build": syncer_valid,
    }
    return learner_valid and syncer_valid, details, metric_paths


def build_evidence(
    *,
    project_root: Path,
    run_root: Path,
    harness_root: Path,
    scenario_name: str,
    evidence_output: Path,
    allocation_manifest: Path,
    static_validation_output: Path,
    mpirun_returncode: int,
) -> dict[str, Any]:
    """Publish one create-only result after validity and four-gate evaluation."""

    errors: list[str] = []
    raw_paths: set[Path] = {allocation_manifest, static_validation_output}
    arrivals: tuple[dict[str, Any], ...] = ()
    barrier_observations: tuple[dict[str, Any], ...] = ()
    starts: tuple[dict[str, Any], ...] = ()
    exits: tuple[dict[str, Any], ...] = ()
    done: tuple[dict[str, Any], ...] = ()
    release: dict[str, Any] = {}
    wrapper_manifest: dict[str, Any] = {}
    timing_details: dict[str, Any] = {}
    replacement_details: dict[str, Any] = {}
    workload_details: dict[str, Any] = {}
    final_syncer_details: dict[str, Any] = {}
    data_cache_details: dict[str, Any] = {}
    summary_row: dict[str, Any] | None = None
    descriptor: dict[str, Any] = {}
    summary: dict[str, Any] = {}
    try:
        arrival_files = _immutable_files(harness_root, "barrier/arrivals/*.json")
        observation_files = _immutable_files(harness_root, "barrier/observations/*.json")
        start_files = _immutable_files(harness_root, "actors/rank_*/*/start.json")
        exit_files = _immutable_files(harness_root, "actors/rank_*/*/exit.json")
        done_files = _immutable_files(harness_root, "ranks/rank_*_done.json")
        arrivals = tuple(item for _path, item in arrival_files)
        barrier_observations = tuple(item for _path, item in observation_files)
        starts = tuple(item for _path, item in start_files)
        exits = tuple(item for _path, item in exit_files)
        done = tuple(item for _path, item in done_files)
        raw_paths.update(
            path
            for path, _item in (
                *arrival_files,
                *observation_files,
                *start_files,
                *exit_files,
                *done_files,
            )
        )
        release_path = harness_root / "barrier" / "release.json"
        wrapper_manifest_path = run_root / "control" / "allocation_local_wrapper_manifest.json"
        release = read_immutable_json(release_path)
        wrapper_manifest = read_immutable_json(wrapper_manifest_path)
        raw_paths.update((release_path, wrapper_manifest_path))
    except (OSError, ValueError, RuntimeError) as exc:
        errors.append(f"harness evidence read failed: {exc}")
    manifest = read_immutable_json(allocation_manifest)
    static_validation = read_immutable_json(static_validation_output)
    expected_ranks = set(range(WORLD_SIZE))
    allocation_hosts = manifest.get("hosts", [])
    arrival_by_rank = {int(item.get("rank", -1)): item for item in arrivals}
    observation_by_rank = {int(item.get("rank", -1)): item for item in barrier_observations}
    release_participants = {
        int(item.get("rank", -1)): item for item in release.get("participants", [])
    }
    pbs_job_id = manifest.get("pbs_job_id")
    wrapper_manifest_by_rank = {
        int(item.get("rank", -1)): item for item in wrapper_manifest.get("participants", [])
    }
    conditions: dict[str, bool] = {
        "nine_node_allocation": len(allocation_hosts) == WORLD_SIZE
        and len(set(allocation_hosts)) == WORLD_SIZE,
        "unique_rank_host_mapping": len(arrivals) == WORLD_SIZE
        and set(arrival_by_rank) == expected_ranks
        and len({item.get("hostname") for item in arrivals}) == WORLD_SIZE
        and {item.get("hostname") for item in arrivals} == set(allocation_hosts),
        "common_allocation_identity": all(
            item.get("pbs_job_id") == pbs_job_id
            for item in (*arrivals, *barrier_observations, *starts, *exits, *done)
        ),
        "wrapper_capabilities_preregistered": set(wrapper_manifest_by_rank) == expected_ranks
        and wrapper_manifest.get("run_id") == manifest.get("run_id")
        and wrapper_manifest.get("descriptor_sha256") == release.get("descriptor_sha256")
        and wrapper_manifest.get("pbs_job_id") == pbs_job_id
        and all(
            wrapper_manifest_by_rank[rank].get("hostname")
            == arrival_by_rank.get(rank, {}).get("hostname")
            and wrapper_manifest_by_rank[rank].get("wrapper_pid")
            == arrival_by_rank.get(rank, {}).get("wrapper_pid")
            and wrapper_manifest_by_rank[rank].get("wrapper_capability_sha256")
            == arrival_by_rank.get(rank, {}).get("wrapper_capability_sha256")
            for rank in expected_ranks
        )
        and all(
            float(item.get("started_at", -1.0))
            >= float(wrapper_manifest.get("created_at", math.inf)) - 1.0
            for item in starts
        ),
        "unified_barrier_before_actor_start": bool(release)
        and set(release_participants) == expected_ranks
        and set(observation_by_rank) == expected_ranks
        and all(
            release_participants[rank].get("hostname")
            == arrival_by_rank.get(rank, {}).get("hostname")
            and float(release_participants[rank].get("arrived_at", math.inf))
            == float(arrival_by_rank.get(rank, {}).get("arrived_at", -1.0))
            and float(release.get("released_at", -1.0))
            >= float(arrival_by_rank.get(rank, {}).get("arrived_at", math.inf)) - 1.0
            for rank in expected_ranks
        )
        and all(
            observation_by_rank[rank].get("wrapper_pid")
            == arrival_by_rank.get(rank, {}).get("wrapper_pid")
            and observation_by_rank[rank].get("hostname")
            == arrival_by_rank.get(rank, {}).get("hostname")
            and -1.0
            <= float(observation_by_rank[rank].get("observed_at", math.inf))
            - float(release.get("released_at", -math.inf))
            <= 10.0
            for rank in expected_ranks
        )
        and len(starts) >= WORLD_SIZE
        and all(
            float(item.get("started_at", -1.0)) >= float(release.get("released_at", math.inf)) - 1.0
            and float(item.get("started_at", -1.0))
            >= float(
                observation_by_rank.get(int(item.get("rank", -1)), {}).get("observed_at", math.inf)
            )
            - 1.0
            for item in starts
        ),
        "one_rank_per_node": set(arrival_by_rank) == expected_ranks
        and len({item.get("hostname") for item in arrivals}) == WORLD_SIZE,
        "no_actor_qsub_or_qdel": static_validation.get("status") == "PASS"
        and static_validation.get("checks", {}).get("pbs_control_scope") is True
        and all(
            not any(token in {"qsub", "qdel"} for token in item.get("command", []))
            for item in starts
        ),
        "rank_wrappers_resident_through_cleanup": len(done) == WORLD_SIZE
        and {int(item.get("rank", -1)) for item in done} == expected_ranks
        and all(
            item.get("wrapper_pid")
            == arrival_by_rank.get(int(item.get("rank", -1)), {}).get("wrapper_pid")
            for item in (*starts, *exits, *done)
        ),
        "all_actor_children_reaped": len(done) == WORLD_SIZE
        and len(exits) == len(starts)
        and all(item.get("process_group_gone") is True for item in exits)
        and all(not item.get("live_actor_labels") for item in done)
        and {
            (int(item.get("rank", -1)), item.get("label"), int(item.get("child_pid", -1)))
            for item in exits
        }
        == {
            (int(item.get("rank", -1)), item.get("label"), int(item.get("child_pid", -1)))
            for item in starts
        },
        "allocation_parent_collected_all_ranks": mpirun_returncode == 0,
    }
    try:
        timing_valid, timing_details = _scenario_timing(
            scenario_name,
            origin=float(release["scenario_time_origin"]),
            observations=barrier_observations,
            starts=starts,
            exits=exits,
            harness_root=harness_root,
            run_root=run_root,
        )
    except (KeyError, OSError, RuntimeError, TypeError, ValueError) as exc:
        timing_valid = False
        errors.append(f"scenario timing validation failed: {exc}")
    conditions["applicable_scenario_timing"] = timing_valid
    try:
        replacement_valid, replacement_details = _replacement_validity(
            scenario_name,
            run_root=run_root,
            starts=starts,
            exits=exits,
        )
    except (OSError, RuntimeError, sqlite3.Error) as exc:
        replacement_valid = False
        errors.append(f"replacement validation failed: {exc}")
    conditions["applicable_same_node_replacement"] = replacement_valid
    try:
        workload_valid, workload_details = _workload_validity(
            scenario_name,
            project_root=project_root,
            run_root=run_root,
        )
    except (KeyError, OSError, RuntimeError, TypeError, ValueError, sqlite3.Error) as exc:
        workload_valid = False
        errors.append(f"workload identity validation failed: {exc}")
    conditions["expected_workload_and_quorum"] = workload_valid
    raw_paths.update(Path(path) for path in workload_details.get("authority_archive_paths", []))
    syncer_starts = [item for item in starts if item.get("role") == "syncer"]
    conditions["syncers_colocated_on_rank_8"] = bool(syncer_starts) and all(
        int(item.get("rank", -1)) == SYNCER_RANK
        and item.get("hostname") == arrival_by_rank.get(SYNCER_RANK, {}).get("hostname")
        for item in syncer_starts
    )
    try:
        final_syncer_matches, final_syncer_exit_zero, final_syncer_details = _final_syncer_exit(
            run_root, exits
        )
    except (OSError, RuntimeError, sqlite3.Error) as exc:
        final_syncer_matches = False
        final_syncer_exit_zero = False
        errors.append(f"final Syncer validation failed: {exc}")
    conditions["final_syncer_child_exit_matches_authority"] = final_syncer_matches

    descriptor_path = run_root / "control" / "run_descriptor.json"
    summary_path = run_root / "control" / "summary.json"
    authority_path = run_root / "control" / "syncer_metadata.sqlite3"
    raw_paths.update(
        (
            descriptor_path,
            summary_path,
            authority_path,
            run_root / "control" / "run_config.resolved.yaml",
            run_root / "control" / "allocation_local_wrapper_manifest.json",
            run_root / "control" / "data_artifact.json",
            run_root / "control" / "stop.json",
        )
    )
    global_version: int | None = None
    final_mean_loss: float | None = None
    training_time_seconds: float | None = None
    scenario_elapsed_seconds: float | None = None
    try:
        from tools.summarize_runs import parse_completed_run

        descriptor = _json_object(descriptor_path)
        summary = _json_object(summary_path)
        summary_row = parse_completed_run(run_root)
        global_version = int(summary["final_version"])
        final_mean_loss = float(summary_row["final_mean_loss"])
        training_time_seconds = float(summary["finalized_at"]) - float(descriptor["created_at"])
        scenario_elapsed_seconds = float(summary["finalized_at"]) - float(
            release["scenario_time_origin"]
        )
        if training_time_seconds != float(summary_row["training_time_seconds"]):
            raise RuntimeError("canonical training time diverges from summarize_runs")
    except (KeyError, OSError, RuntimeError, TypeError, ValueError) as exc:
        errors.append(f"terminal summary validation failed: {exc}")
    conditions["terminal_summary_and_canonical_time_available"] = summary_row is not None
    try:
        if summary_row is None:
            raise RuntimeError("terminal summary is unavailable")
        data_cache_valid, data_cache_details, data_metric_paths = _warm_data_cache_validity(
            run_root,
            summary_row,
        )
        raw_paths.update(data_metric_paths)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        data_cache_valid = False
        errors.append(f"warm data cache validation failed: {exc}")
    conditions["global_data_cache_warm_hit_and_shared_readers"] = data_cache_valid
    conditions["all_rank_wrappers_report_success"] = len(done) == WORLD_SIZE and all(
        item.get("status") == "ok" for item in done
    )

    valid = all(conditions.values())
    product_gates = evaluate_product_gates(
        final_syncer_exit_zero=final_syncer_exit_zero,
        global_version=global_version,
        final_mean_loss=final_mean_loss,
        training_time_seconds=training_time_seconds,
    )
    product_pass = all(product_gates.values()) if valid else None
    if valid:
        classification = "PASS" if product_pass else "product-failure"
        status = "PASS" if product_pass else "FAIL"
    elif not conditions["nine_node_allocation"] or not conditions["unique_rank_host_mapping"]:
        classification = "infra-invalid"
        status = "INVALID"
    elif (
        not conditions["applicable_same_node_replacement"]
        or not conditions["expected_workload_and_quorum"]
        or not conditions["terminal_summary_and_canonical_time_available"]
        or not conditions["global_data_cache_warm_hit_and_shared_readers"]
    ):
        classification = "target-invalid"
        status = "INVALID"
    else:
        classification = "harness-failure"
        status = "INVALID"
    raw_paths.update(
        path
        for path in (
            harness_root / "mpi_command.json",
            harness_root.parent / "mpirun.log",
            harness_root.parent / "scenario_config.yaml",
        )
        if path.is_file()
    )
    raw_paths.update((harness_root / "timeline").glob("*.json"))
    raw_paths.update((run_root / "control" / "allocation_local_sigkill_receipts").glob("*.json"))
    raw_paths.update(harness_root.parent.glob("*.log"))
    baseline_reference = (
        project_root / "do_experiments/full_protocol/experiment05/baseline_reference.json"
    )
    raw_paths.add(baseline_reference)
    try:
        reference_payload = _json_object(baseline_reference)
    except (OSError, RuntimeError, ValueError) as exc:
        reference_payload = {}
        errors.append(f"baseline reference read failed: {exc}")
    for item in reference_payload.get("baselines", []):
        if isinstance(item, dict):
            summary_candidate = project_root / str(item.get("summary_path", ""))
            source_candidate = project_root / str(item.get("source_identity_path", ""))
            raw_paths.update(
                (
                    summary_candidate,
                    source_candidate,
                    summary_candidate.parent / "resolved_config.yaml",
                )
            )
    try:
        baseline = (
            _baseline_comparison(project_root, baseline_reference, summary_row)
            if summary_row is not None
            else {"status": "not_evaluated", "reason": "scenario summary unavailable"}
        )
    except (OSError, RuntimeError, ValueError) as exc:
        baseline = {"status": "incomplete", "reason": str(exc)}
    evidence = {
        "format_version": 1,
        "experiment": "experiment05",
        "scenario": scenario_name,
        "run_id": manifest.get("run_id"),
        "source_commit": manifest.get("source_commit"),
        "pbs_job_id": manifest.get("pbs_job_id"),
        "status": status,
        "classification": classification,
        "validity": {
            "valid": valid,
            "conditions": conditions,
        },
        "product_gates": product_gates,
        "product_pass": product_pass,
        "metrics": {
            "global_version": global_version,
            "final_mean_loss": final_mean_loss,
            "training_time_seconds": training_time_seconds,
            "scenario_elapsed_seconds": scenario_elapsed_seconds,
        },
        "baseline_comparison": baseline,
        "diagnostics": {
            "errors": errors,
            "mpirun_returncode": mpirun_returncode,
            "scenario_timing": timing_details,
            "replacement": replacement_details,
            "workload": workload_details,
            "final_syncer": final_syncer_details,
            "data_cache": data_cache_details,
            "allocation_pbs_exit_status": None,
        },
        "raw_evidence_paths": sorted(
            str(path.resolve()) for path in raw_paths if path.is_file() and not path.is_symlink()
        ),
    }
    publish_immutable_json(evidence_output, evidence)
    return evidence
