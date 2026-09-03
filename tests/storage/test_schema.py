"""Verify the exact authoritative four-table SQLite schema."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "fs_diloco/storage/schema.sql"


def _schema_connection() -> sqlite3.Connection:
    """Create one in-memory database from the production schema."""

    connection = sqlite3.connect(":memory:")
    connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    return connection


def test_schema_contains_only_four_tables_and_one_named_index() -> None:
    """No hidden protocol table, trigger, view, or extra index may reappear."""

    connection = _schema_connection()
    try:
        objects = connection.execute(
            "SELECT type, name FROM sqlite_master "
            "WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
        ).fetchall()
        contribution_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(learner_contributions)")
        }
        state_columns = {row[1] for row in connection.execute("PRAGMA table_info(run_state)")}
    finally:
        connection.close()

    assert objects == [
        ("index", "idx_learner_slots_pending_launch"),
        ("table", "global_model"),
        ("table", "learner_contributions"),
        ("table", "learner_slots"),
        ("table", "run_state"),
    ]
    assert "cycle_mean_loss" not in contribution_columns
    assert {"final_mean_loss", "final_report_count"}.isdisjoint(state_columns)


def test_global_model_allows_only_the_single_current_pointer() -> None:
    """The current global pointer must be nonempty, nonnegative, and singleton-bound."""

    connection = _schema_connection()
    try:
        connection.execute("INSERT INTO global_model VALUES (1, 0, 'globals/genesis/g0/x')")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO global_model VALUES (2, 0, 'other')")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE global_model SET version=-1 WHERE singleton=1")
    finally:
        connection.close()


def test_contribution_rows_allow_only_declaration_or_complete_publication() -> None:
    """Partial payload metadata must never represent a committed Learner publication."""

    connection = _schema_connection()
    try:
        connection.execute(
            "INSERT INTO learner_contributions "
            "(base_global_version, learner_id, inner_cycle_declared_at) VALUES (0, 'l0', 1.0)"
        )
        connection.execute(
            "INSERT INTO learner_contributions VALUES "
            "(0, 'l1', 'updates/g0/l1--550e8400-e29b-41d4-a716-446655440000.safetensors', 1, 2, 1.0, 2.0)"
        )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO learner_contributions "
                "(base_global_version, learner_id, payload_relative_path, "
                "inner_cycle_declared_at) VALUES (0, 'partial', 'payload', 1.0)"
            )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO learner_contributions VALUES (0, 'late', 'payload', 1, 2, 2.0, 1.0)"
            )
    finally:
        connection.close()


def test_initial_open_state_and_vacant_slots_satisfy_all_checks() -> None:
    """Initializer defaults must form one valid all-or-nothing initial authority state."""

    connection = _schema_connection()
    try:
        connection.execute(
            "INSERT INTO run_state(singleton, run_id, phase, created_at) VALUES (1, 'r', 'open', 1.0)"
        )
        connection.execute("INSERT INTO learner_slots(stream_id, owner_state) VALUES (0, 'vacant')")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "UPDATE learner_slots SET pending_launch_state='submitted' WHERE stream_id=0"
            )
    finally:
        connection.close()
