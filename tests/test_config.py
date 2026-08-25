"""Verify the repository's sole strict Full Protocol configuration schema."""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path

import pytest
import yaml

from fs_diloco.core.config import (
    Config,
    LeaderSection,
    config_to_dict,
    load_config,
    resolve_config,
    resolved_config_bytes,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIGS = tuple(sorted((ROOT / "configs").rglob("*.yaml")))
assert CONFIGS, "no repository configs discovered"
HUB_COMMIT = "a" * 40


def synthetic_config() -> Config:
    """Return a config whose model and dataset require no remote revisions."""

    config = Config()
    config.model.name_or_path = "synthetic-tiny"
    config.data.dataset_name = "synthetic"
    return config


@pytest.mark.parametrize("path", CONFIGS, ids=lambda path: path.name)
def test_repository_configs_use_the_one_strict_schema(path: Path) -> None:
    """Every tracked YAML config must use the complete current stream-pool schema."""

    config = load_config(path)
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))

    assert set(payload) <= {field.name for field in dataclasses.fields(Config)}
    assert 1 <= config.sync.quorum_min <= config.membership.stream_pool_size
    assert config.membership.bootstrap_instances <= config.membership.stream_pool_size


def test_merge_collection_grace_defaults_to_two_seconds() -> None:
    """Every current config gets the bounded post-quorum collection window by default."""

    assert Config().sync.quorum_collection_grace_seconds == 2.0


def test_inner_poll_interval_defaults_to_three_optimizer_steps() -> None:
    """Inner latest checks must use a deterministic three-step cadence by default."""

    assert Config().learner.inner_poll_interval_steps == 3


@pytest.mark.parametrize("interval_steps", [0, -1])
def test_inner_poll_interval_must_be_positive(interval_steps: int) -> None:
    """A non-positive interval cannot define an inner-step polling schedule."""

    config = synthetic_config()
    config.learner.inner_poll_interval_steps = interval_steps

    with pytest.raises(ValueError, match="inner_poll_interval_steps must be > 0"):
        config.validate()


@pytest.mark.parametrize("seconds", [0.0, -1.0])
def test_merge_collection_grace_must_be_positive(seconds: float) -> None:
    """A non-positive grace would silently remove the required collection mechanism."""

    config = synthetic_config()
    config.sync.quorum_collection_grace_seconds = seconds

    with pytest.raises(ValueError, match="quorum_collection_grace_seconds must be > 0"):
        config.validate()


@pytest.mark.parametrize("scaling_enabled", [False, True])
def test_fixed_stream_pool_is_shared_by_both_capacity_policies(scaling_enabled: bool) -> None:
    """Scaling changes automation only and never changes membership capacity semantics."""

    config = synthetic_config()
    config.membership.stream_pool_size = 4
    config.membership.bootstrap_instances = 3
    config.sync.quorum_min = 2
    config.sync.quorum_max = 2
    config.scaling.enabled = scaling_enabled
    config.scaling.desired_contributors = 3
    config.scaling.low_contributor_threshold = 2
    if scaling_enabled:
        config.scaling.learner_walltime = "00:10:00"
        config.scaling.learner_queue = "debug-g"

    config.validate()
    assert config.membership.stream_pool_size == 4


def test_capacity_target_cannot_exceed_the_fixed_stream_pool() -> None:
    """Automatic capacity may exceed merge quorum but cannot invent logical streams."""

    config = synthetic_config()
    config.membership.stream_pool_size = 4
    config.membership.bootstrap_instances = 4
    config.sync.quorum_min = config.sync.quorum_max = 2
    config.scaling.enabled = True
    config.scaling.desired_contributors = 5
    config.scaling.low_contributor_threshold = 4

    with pytest.raises(ValueError, match="desired_contributors.*stream_pool_size"):
        config.validate()


@pytest.mark.parametrize("revision", [None, "main", "v1.0", "A" * 40, "a" * 39])
def test_hub_inputs_require_immutable_commit_revisions(revision: str | None) -> None:
    """Remote model identities require immutable lowercase commit revisions."""

    config = Config()
    config.model.name_or_path = "organization/model"
    config.model.revision = revision
    config.data.revision = HUB_COMMIT

    with pytest.raises(ValueError, match="model.revision.*40-character.*commit SHA"):
        config.validate()


def test_hub_inputs_at_immutable_commits_are_valid() -> None:
    """Pinned model, tokenizer, and dataset revisions form a valid source identity."""

    config = Config()
    config.model.name_or_path = "organization/model"
    config.model.revision = "a" * 40
    config.model.tokenizer_revision = "b" * 40
    config.data.dataset_name = "organization/dataset"
    config.data.revision = "c" * 40

    config.validate()


@pytest.mark.parametrize(
    ("section", "local_reference"),
    [
        ("model", "/models/model"),
        ("model", "./models/model"),
        ("model", "../models/model"),
        ("model", "file:///models/model"),
        ("data", "/datasets/data"),
        ("data", "./datasets/data"),
        ("data", "../datasets/data"),
        ("data", "file:///datasets/data"),
    ],
)
def test_local_inputs_are_rejected_without_content_identity(
    section: str, local_reference: str
) -> None:
    """Local model and dataset paths are rejected without content-addressed identity."""

    config = Config()
    config.model.revision = HUB_COMMIT
    config.data.revision = HUB_COMMIT
    if section == "model":
        config.model.name_or_path = local_reference
    else:
        config.data.dataset_name = local_reference

    with pytest.raises(ValueError, match=rf"local {section}.*content identity"):
        config.validate()


def test_unknown_top_level_keys_are_rejected(tmp_path: Path) -> None:
    """Unknown top-level config sections fail before defaults can mask them."""

    path = tmp_path / "config.yaml"
    path.write_text("unknown_section: {}\n", encoding="utf-8")

    with pytest.raises(ValueError, match="unknown_section"):
        load_config(path)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("sync:\n  scan_interval_seconds: '0.5'\n", "scan_interval_seconds must be a number"),
        ("run:\n  name: invalid/name\n", "run.name must be a safe"),
    ],
)
def test_config_rejects_invalid_current_types_and_identities(
    tmp_path: Path,
    content: str,
    message: str,
) -> None:
    """Strict config decoding rejects wrong scalar types and unsafe identities."""

    path = tmp_path / "config.yaml"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        load_config(path)


def test_direct_weight_stop_round_trips_through_the_only_config_type(tmp_path: Path) -> None:
    """The direct-token stop target survives canonical resolved-config serialization."""

    path = tmp_path / "config.yaml"
    path.write_text(
        """model:
  name_or_path: synthetic-tiny
data:
  dataset_name: synthetic
sync:
  stop_after_outer_steps: null
  stop_after_direct_weight_tokens_applied: 100
""",
        encoding="utf-8",
    )

    config = load_config(path)
    payload = config_to_dict(config)

    assert config.sync.stop_after_direct_weight_tokens_applied == 100
    assert payload["sync"]["stop_after_direct_weight_tokens_applied"] == 100
    assert yaml.safe_load(resolved_config_bytes(config))["sync"] == payload["sync"]


def test_resolution_owns_run_identity_and_path_substitution(tmp_path: Path) -> None:
    """Runtime resolution expands run and global cache paths exactly once."""

    config = resolve_config(
        ROOT / "configs/full_protocol.yaml",
        run_id="identity-test",
        shared_root=str(tmp_path / "{run_id}"),
        project_root=tmp_path,
    )

    assert config.run.run_id == "identity-test"
    assert config.run.shared_root == str(tmp_path / "identity-test")
    assert config.data.cache_dir == str(tmp_path / ".cache/fs_diloco/data")


def test_membership_defaults_name_the_two_distinct_startup_windows() -> None:
    """Admission timeout and Syncer overlap must never share one ambiguous field."""

    membership = Config().membership

    assert membership.bootstrap_admission_timeout_seconds == 3600.0
    assert membership.syncer_initial_admission_overlap_seconds == 5.0
    assert "initial_membership_deadline_seconds" not in config_to_dict(Config())["membership"]


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("bootstrap_admission_timeout_seconds", 0.0),
        ("bootstrap_admission_timeout_seconds", -1.0),
        ("syncer_initial_admission_overlap_seconds", 0.0),
        ("syncer_initial_admission_overlap_seconds", -1.0),
    ],
)
def test_membership_startup_windows_must_be_positive(field_name: str, value: float) -> None:
    """A non-positive startup window cannot provide bounded admission semantics."""

    config = synthetic_config()
    setattr(config.membership, field_name, value)

    with pytest.raises(ValueError, match=field_name):
        config.validate()


def test_syncer_overlap_cannot_exceed_bootstrap_admission_timeout() -> None:
    """The startup overlap must remain a bounded prefix of bootstrap admission."""

    config = synthetic_config()
    config.membership.bootstrap_admission_timeout_seconds = 2.0
    config.membership.syncer_initial_admission_overlap_seconds = 2.1

    with pytest.raises(ValueError, match="overlap must not exceed bootstrap timeout"):
        config.validate()


def test_old_membership_deadline_key_is_rejected(tmp_path: Path) -> None:
    """Strict parsing must reject the removed ambiguous admission interface."""

    path = tmp_path / "config.yaml"
    path.write_text(
        "membership:\n  initial_membership_deadline_seconds: 300.0\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="initial_membership_deadline_seconds"):
        load_config(path)


def test_resolution_canonicalizes_an_explicit_relative_cache_root(tmp_path: Path) -> None:
    """Resolved config identity must bind one absolute cache root across actors."""

    path = tmp_path / "config.yaml"
    path.write_text("data:\n  cache_dir: shared-data\n", encoding="utf-8")

    config = resolve_config(path, project_root=tmp_path, run_id="cache-root")

    assert config.data.cache_dir == str(tmp_path / "shared-data")
    assert config_to_dict(config)["data"]["cache_dir"] == str(tmp_path / "shared-data")


def test_resolution_rejects_a_symlinked_cache_root(tmp_path: Path) -> None:
    """Actors must not bind a cache location whose canonical target can be substituted."""

    target = tmp_path / "target"
    target.mkdir()
    (tmp_path / "link").symlink_to(target, target_is_directory=True)
    path = tmp_path / "config.yaml"
    path.write_text("data:\n  cache_dir: link\n", encoding="utf-8")

    with pytest.raises(ValueError, match="symbolic-link"):
        resolve_config(path, project_root=tmp_path, run_id="cache-symlink")


@pytest.mark.parametrize(
    "leader",
    [
        LeaderSection(lease_duration_seconds=0.0),
        LeaderSection(renew_interval_seconds=0.0),
        LeaderSection(lease_duration_seconds=40.0, renew_interval_seconds=10.0),
        LeaderSection(candidate_acquire_poll_seconds=11.0),
    ],
)
def test_leader_timing_constraints_fail_closed(leader: LeaderSection) -> None:
    """Unsafe lease and polling intervals are rejected before leader startup."""

    config = synthetic_config()
    config.leader = leader

    with pytest.raises(ValueError):
        config.validate()


def test_repository_hub_revisions_are_pinned_when_not_synthetic() -> None:
    """All repository workloads that use Hub inputs pin immutable revisions."""

    for path in CONFIGS:
        config = load_config(path)
        if config.model.name_or_path != "synthetic-tiny":
            assert re.fullmatch(r"[0-9a-f]{40}", config.model.revision or "")
        if config.data.dataset_name != "synthetic":
            assert re.fullmatch(r"[0-9a-f]{40}", config.data.revision or "")
