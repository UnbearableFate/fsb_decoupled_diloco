"""Verify the sole authority DDL, identity marker, and open-time checks."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from fs_diloco.protocol.contributor import MembershipScope
from fs_diloco.storage import authority as authority_module
from fs_diloco.storage.authority import (
    AuthorityIdentity,
    AuthorityReader,
    AuthoritySchemaError,
    LeaderAuthority,
    initialize_authority,
)


def identity() -> AuthorityIdentity:
    """Return one stable authority identity shared by schema tests."""

    return AuthorityIdentity(
        "run-current",
        hashlib.sha256(b"config").hexdigest(),
    )


def test_fresh_schema_initializes_reopens_and_is_integral(tmp_path: Path) -> None:
    """A fresh authority publishes the one complete schema and immutable marker."""

    database = tmp_path / "authority.sqlite3"
    scope = MembershipScope(2)
    metadata = initialize_authority(database, identity(), scope)

    with LeaderAuthority(database, identity(), scope, wall_clock=lambda: 100.0) as authority:
        tables = set(authority.read.table_names())
        assert authority.read.integrity_check() == ("ok",)
        assert len(metadata.schema_fingerprint) == 64
        assert tables == {
            "admission_history",
            "capacity_observations",
            "command_records",
            "contributor_progress",
            "control_publications",
            "controller_state",
            "cycle_receipts",
            "global_versions",
            "launch_requests",
            "learner_instances",
            "placements",
            "proposal_conflicts",
            "proposal_frontiers",
            "proposal_observations",
            "proposal_quarantine",
            "publication_intents",
            "registration_requests",
            "run_identity",
            "scheduler_operator_file_dispositions",
            "scheduler_operator_requests",
            "schema_meta",
            "selection_batch_updates",
            "selection_batches",
            "selection_state",
            "sqlite_sequence",
            "streams",
            "syncer_epochs",
            "syncer_leader",
            "terminal_contributor_fences",
            "terminal_state",
            "token_fates",
            "token_rollups",
            "updates",
        }
        with sqlite3.connect(database) as connection:
            launch_columns = {
                str(row[1])
                for row in connection.execute("PRAGMA table_info(launch_requests)").fetchall()
            }
            progress_columns = {
                str(row[1])
                for row in connection.execute("PRAGMA table_info(contributor_progress)").fetchall()
            }
            epoch_sql = connection.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='syncer_epochs'"
            ).fetchone()[0]
            launch_sql = connection.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='launch_requests'"
            ).fetchone()[0]
        assert {
            "reservation_released_at",
            "stream_id",
            "replace_instance_id",
            "authorization_source",
            "termination_receipt_sha256",
            "authorized_placement_id",
            "authorized_placement_epoch",
        } <= launch_columns
        assert all(
            fragment in launch_sql
            for fragment in (
                "allocation_local_sigkill",
                "replace_instance_id IS NOT NULL",
                "state IN ('submitted', 'admitted')",
                "expires_at > created_at",
                "authorized_placement_epoch >= 1",
            )
        )
        assert "last_update_id" in progress_columns
        assert "'terminal'" not in epoch_sql
        assert all(value in epoch_sql for value in ("'released'", "'expired'", "'error'"))

    marker = database.with_name("bootstrap_complete.json")
    marker_payload = json.loads(marker.read_text(encoding="utf-8"))
    assert set(marker_payload) == {
        "created_at",
        "database_name",
        "identity",
        "schema_fingerprint",
        "stream_pool_size",
    }
    assert marker_payload["stream_pool_size"] == 2
    assert marker.stat().st_mode & 0o222 == 0

    with AuthorityReader(database, identity(), scope) as reader:
        assert reader.read.integrity_check() == ("ok",)
        with pytest.raises(sqlite3.OperationalError, match="readonly|query only"):
            reader._connection.execute("DELETE FROM run_identity")


@pytest.mark.parametrize("collision_kind", ["database", "marker"])
def test_fresh_schema_rejects_broken_symlink_collisions_without_partial_publish(
    tmp_path: Path, collision_kind: str
) -> None:
    """Initialization fails closed when either create-once identity path is a symlink."""

    database = tmp_path / "authority.sqlite3"
    marker = database.with_name("bootstrap_complete.json")
    collision = database if collision_kind == "database" else marker
    collision.symlink_to(tmp_path / f"missing-{collision_kind}")

    with pytest.raises(FileExistsError, match="already exists"):
        initialize_authority(database, identity(), MembershipScope(1))

    assert collision.is_symlink()
    if collision_kind == "marker":
        assert not database.exists()


def test_open_rejects_membership_and_run_identity_mismatch(tmp_path: Path) -> None:
    """Reopening binds both the immutable stream-pool size and run identity."""

    database = tmp_path / "authority.sqlite3"
    scope = MembershipScope(1)
    initialize_authority(database, identity(), scope)

    with pytest.raises(AuthoritySchemaError, match="membership scope"):
        LeaderAuthority(database, identity(), MembershipScope(2))
    with pytest.raises(AuthoritySchemaError, match="membership scope"):
        AuthorityReader(database, identity(), MembershipScope(2))

    other = AuthorityIdentity("other-run", identity().config_sha256)
    with pytest.raises(AuthoritySchemaError, match="identity"):
        LeaderAuthority(database, other, scope)


def test_query_reader_rejects_symlinked_authority_identity_files(tmp_path: Path) -> None:
    """Read-only opens require regular database and marker files at their exact paths."""

    database = tmp_path / "authority.sqlite3"
    marker = tmp_path / "bootstrap_complete.json"
    scope = MembershipScope(1)
    initialize_authority(database, identity(), scope)
    real_database = tmp_path / "authority-real.sqlite3"
    database.rename(real_database)
    database.symlink_to(real_database)
    with pytest.raises(AuthoritySchemaError, match="regular file"):
        AuthorityReader(database, identity(), scope)

    database.unlink()
    real_database.rename(database)
    real_marker = tmp_path / "bootstrap-real.json"
    marker.rename(real_marker)
    marker.symlink_to(real_marker)
    with pytest.raises(AuthoritySchemaError, match="immutable regular file"):
        AuthorityReader(database, identity(), scope)


def test_open_detects_out_of_band_ddl_from_the_live_schema(
    tmp_path: Path,
) -> None:
    """The live schema fingerprint detects unauthorized tables after initialization."""

    database = tmp_path / "authority.sqlite3"
    scope = MembershipScope(1)
    initialize_authority(database, identity(), scope)
    connection = sqlite3.connect(database)
    connection.execute("CREATE TABLE unauthorized_table(value TEXT)")
    connection.commit()
    connection.close()

    with pytest.raises(AuthoritySchemaError, match="schema_fingerprint"):
        LeaderAuthority(database, identity(), scope)


def test_stream_pool_is_initialized_by_explicit_fenced_command(tmp_path: Path) -> None:
    """Membership initialization is idempotent under one durable command identity."""

    database = tmp_path / "authority.sqlite3"
    scope = MembershipScope(2)
    initialize_authority(database, identity(), scope, wall_clock=lambda: 100.0)
    with LeaderAuthority(database, identity(), scope, wall_clock=lambda: 100.0) as authority:
        token = authority.acquire_leader(owner_id="owner-1", hostname="host", pid=1)
        leader = authority.open_leader(token)

        assert leader.initialize_membership(command_id="initialize-membership") == (0, 1)
        assert leader.initialize_membership(command_id="initialize-membership") == (0, 1)


def test_open_verifies_configured_busy_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The authority detects a connection whose applied busy timeout differs from policy."""

    database = tmp_path / "authority.sqlite3"
    scope = MembershipScope(1)
    initialize_authority(database, identity(), scope)
    configure = authority_module._configure_connection

    def configure_wrong_timeout(connection: sqlite3.Connection, *, busy_timeout_ms: int) -> None:
        """Apply a deliberately wrong timeout to exercise the open-time assertion."""

        configure(connection, busy_timeout_ms=busy_timeout_ms + 1)

    monkeypatch.setattr(authority_module, "_configure_connection", configure_wrong_timeout)

    with pytest.raises(AuthoritySchemaError, match="busy_timeout"):
        LeaderAuthority(database, identity(), scope, busy_timeout_ms=5000)
