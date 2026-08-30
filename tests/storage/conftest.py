"""Shared storage-test configuration and four-table authority fixtures."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Callable
from pathlib import Path

from hypothesis import settings
import pytest


settings.register_profile("development", max_examples=20, deadline=None)
settings.register_profile("thorough", max_examples=75, deadline=None)
settings.load_profile(os.environ.get("FS_DILOCO_HYPOTHESIS_PROFILE", "development"))


@pytest.fixture
def authority_database(tmp_path: Path) -> Callable[..., Path]:
    """Return a factory for independent initialized four-table databases."""

    schema = Path(__file__).resolve().parents[2] / "fs_diloco/storage/schema.sql"
    serial = 0

    def create(*, slots: int = 2, created_at: float = 10.0) -> Path:
        """Create one open run with genesis and vacant stable streams."""

        nonlocal serial
        database = tmp_path / f"authority-{serial}.sqlite3"
        serial += 1
        connection = sqlite3.connect(database)
        try:
            connection.executescript(schema.read_text(encoding="utf-8"))
            connection.execute(
                "INSERT INTO global_model VALUES (1, 0, 'globals/genesis/g0/model.safetensors')"
            )
            connection.execute(
                "INSERT INTO run_state(singleton, run_id, phase, created_at) "
                "VALUES (1, 'run-test', 'open', ?)",
                (created_at,),
            )
            connection.executemany(
                "INSERT INTO learner_slots(stream_id, owner_state) VALUES (?, 'vacant')",
                [(stream_id,) for stream_id in range(slots)],
            )
            connection.commit()
        finally:
            connection.close()
        return database

    return create
