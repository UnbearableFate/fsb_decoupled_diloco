"""Verify digest-free file-before-SQL authority publication boundaries."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest

from fs_diloco.storage.atomic_io import publish_create_only_bytes
from fs_diloco.storage.artifact_cleanup import (
    cleanup_fenced_learner_updates,
    cleanup_global_versions,
    cleanup_learner_updates,
)
from fs_diloco.storage.authority import (
    AnalysisAuthority,
    AuthorityFenceError,
    GlobalModel,
    LearnerAuthority,
    SyncerAuthority,
)
from fs_diloco.storage.paths import RunPaths


def test_create_only_publication_never_replays_or_replaces_a_uuid_attempt(
    tmp_path: Path,
) -> None:
    """A writer attempt name is unique, so any existing target is a collision."""

    target = tmp_path / "globals/e1/owner/g1/attempt.safetensors"
    publication = publish_create_only_bytes(target, b"first")

    assert publication.path.read_bytes() == b"first"
    with pytest.raises(FileExistsError):
        publish_create_only_bytes(target, b"first")
    with pytest.raises(FileExistsError):
        publish_create_only_bytes(target, b"different")
    assert target.read_bytes() == b"first"


def test_global_pointer_is_committed_only_after_attempt_files_exist(
    authority_database: Callable[..., Path], tmp_path: Path
) -> None:
    """Published files precede the sole conditional global pointer update."""

    database = authority_database()
    weight_relative_path = "globals/e1/owner/g1/attempt.safetensors"
    weights = tmp_path / weight_relative_path
    outer = Path(f"{weights}.outer")
    publish_create_only_bytes(weights, b"weights")
    publish_create_only_bytes(outer, b"outer")
    syncer = SyncerAuthority(database)
    lease = syncer.acquire_leadership(
        owner_id="owner",
        lease_duration_seconds=100.0,
        max_clock_skew_seconds=1.0,
        observed_at=20.0,
    )

    pointer = syncer.commit_normal_global(
        lease.fence,
        base_global_version=0,
        weight_relative_path=weight_relative_path,
        max_clock_skew_seconds=1.0,
        observed_at=21.0,
    )

    assert weights.is_file()
    assert outer.is_file()
    assert pointer.weight_relative_path == weight_relative_path
    syncer.close()


def test_local_payload_before_sql_remains_an_unreferenced_orphan(
    authority_database: Callable[..., Path], tmp_path: Path
) -> None:
    """A create-only Learner file is not an update until its contribution path commits."""

    database = authority_database()
    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "UPDATE learner_slots SET owner_state='active', "
            "current_learner_id='learner-0', placement_id='placement-0', "
            "admitted_at=10.0, last_progress_at=10.0 WHERE stream_id=0"
        )
        connection.commit()
    finally:
        connection.close()
    relative = "updates/g0/learner-0/attempt.safetensors"
    with LearnerAuthority(database) as learner:
        learner.declare_inner_cycle(
            stream_id=0,
            learner_id="learner-0",
            base_global_version=0,
            resume_cursor=4,
            completed_local_optimizer_steps=1,
            declared_at=20.0,
        )
        publish_create_only_bytes(tmp_path / relative, b"orphan")
        contribution = learner.read_contribution(0, "learner-0")

    assert (tmp_path / relative).read_bytes() == b"orphan"
    assert contribution is not None
    assert contribution.payload_relative_path is None


def test_failed_global_cas_leaves_unreferenced_attempt_for_fenced_cleanup(
    authority_database: Callable[..., Path], tmp_path: Path
) -> None:
    """A stale writer cannot alter SQL and must not infer deletion from uncertainty."""

    database = authority_database()
    attempt = tmp_path / "globals/e1/stale/g1/attempt.safetensors"
    publish_create_only_bytes(attempt, b"orphan")
    syncer = SyncerAuthority(database)
    lease = syncer.acquire_leadership(
        owner_id="owner",
        lease_duration_seconds=100.0,
        max_clock_skew_seconds=1.0,
        observed_at=20.0,
    )

    with pytest.raises(AuthorityFenceError):
        syncer.commit_normal_global(
            lease.fence,
            base_global_version=1,
            weight_relative_path="globals/e1/stale/g2/attempt.safetensors",
            max_clock_skew_seconds=1.0,
            observed_at=21.0,
        )

    assert attempt.read_bytes() == b"orphan"
    assert syncer.read_global_model().version == 0
    syncer.close()


def test_global_version_cleanup_retains_two_versions_then_only_the_final_version(
    tmp_path: Path,
) -> None:
    """Normal retention keeps G-1 and G; terminal retention keeps only final G."""

    paths = RunPaths(tmp_path)
    versions = {
        0: paths.genesis_path("version-0"),
        1: paths.global_path(1, "owner", 1, "version-1"),
        2: paths.global_path(1, "owner", 2, "version-2"),
        3: paths.global_path(1, "owner", 3, "version-3"),
    }
    for version, path in versions.items():
        publish_create_only_bytes(path, f"weights-{version}".encode())
        publish_create_only_bytes(paths.outer_path(path), f"outer-{version}".encode())
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "must-survive").write_bytes(b"outside")
    unsafe = paths.globals / "e9" / "owner" / "g0"
    unsafe.parent.mkdir(parents=True)
    unsafe.symlink_to(outside, target_is_directory=True)
    telemetry = SimpleNamespace(event=lambda *_args, **_kwargs: None)
    current = GlobalModel(3, paths.relative(versions[3]))

    removed = cleanup_global_versions(paths, current, telemetry, keep_versions=2)

    assert set(removed) == {
        paths.relative(versions[0]),
        paths.relative(paths.outer_path(versions[0])),
        paths.relative(versions[1]),
        paths.relative(paths.outer_path(versions[1])),
    }
    assert all(not versions[version].exists() for version in (0, 1))
    assert all(versions[version].is_file() for version in (2, 3))

    cleanup_global_versions(paths, current, telemetry, keep_versions=1)

    assert not versions[2].exists()
    assert versions[3].is_file()
    assert paths.outer_path(versions[3]).is_file()
    assert unsafe.is_symlink()
    assert (outside / "must-survive").read_bytes() == b"outside"


def test_active_learner_cleanup_retains_one_base_then_removes_every_update(
    authority_database: Callable[..., Path],
    tmp_path: Path,
) -> None:
    """A fresh global read deletes only the caller's files and never changes SQL rows."""

    database = authority_database()
    paths = RunPaths(tmp_path)
    owned = [paths.update_path(base, "learner-0", f"owned-{base}") for base in range(3)]
    unrelated = paths.update_path(0, "learner-1", "unrelated")
    for path in (*owned, unrelated):
        publish_create_only_bytes(path, path.name.encode())
    with sqlite3.connect(database) as connection:
        connection.executemany(
            "INSERT INTO learner_contributions VALUES (?, 'learner-0', ?, 1, 1, 1.0, 1.0, 2.0)",
            [(base, paths.relative(path)) for base, path in enumerate(owned)],
        )
        before = connection.execute(
            "SELECT base_global_version, payload_relative_path FROM learner_contributions "
            "WHERE learner_id='learner-0' ORDER BY base_global_version"
        ).fetchall()

    removed = cleanup_learner_updates(
        paths,
        "learner-0",
        minimum_retained_base_version=2,
    )

    assert removed == tuple(paths.relative(path) for path in owned[:2])
    assert all(not path.exists() for path in owned[:2])
    assert owned[2].is_file()
    assert unrelated.is_file()

    cleanup_learner_updates(paths, "learner-0", minimum_retained_base_version=None)

    with sqlite3.connect(database) as connection:
        after = connection.execute(
            "SELECT base_global_version, payload_relative_path FROM learner_contributions "
            "WHERE learner_id='learner-0' ORDER BY base_global_version"
        ).fetchall()
    assert after == before
    assert not owned[2].exists()
    assert unrelated.is_file()


def test_fenced_learner_cleanup_preserves_every_published_update(
    authority_database: Callable[..., Path],
    tmp_path: Path,
) -> None:
    """Post-exit cleanup may delete only unreferenced files for the exact fenced owner."""

    database = authority_database()
    paths = RunPaths(tmp_path)
    protected = paths.update_path(0, "learner-0", "published")
    orphan = paths.update_path(1, "learner-0", "orphan")
    other_owner = paths.update_path(1, "learner-1", "unrelated")
    temporary = orphan.with_name(f".{orphan.name}.temporary.create-only")
    unknown = orphan.with_name(f".{orphan.name}.temporary.unknown")
    for path in (protected, orphan, other_owner):
        publish_create_only_bytes(path, path.name.encode())
    temporary.write_bytes(b"unpublished")
    unknown.write_bytes(b"unknown")
    with sqlite3.connect(database) as connection:
        connection.execute(
            """
            UPDATE learner_slots
            SET owner_state='fenced', current_learner_id='learner-0',
                placement_id='placement-0', pbs_job_id='job-0',
                admitted_at=10.0, last_progress_at=12.0
            WHERE stream_id=0
            """
        )
        connection.execute(
            """
            INSERT INTO learner_contributions VALUES (
                0, 'learner-0', ?, 1, 4, 2.0, 13.0, 14.0
            )
            """,
            (paths.relative(protected),),
        )
    with AnalysisAuthority(database) as analysis:
        snapshot = analysis.snapshot()

    removed = cleanup_fenced_learner_updates(paths, snapshot, "learner-0")

    assert removed == (paths.relative(temporary), paths.relative(orphan))
    assert protected.is_file()
    assert not orphan.exists()
    assert not temporary.exists()
    assert unknown.is_file()
    assert other_owner.is_file()

    outside = tmp_path / "outside"
    outside.write_bytes(b"must survive")
    link = orphan.with_name("linked")
    link.symlink_to(outside)
    with pytest.raises(RuntimeError, match="non-regular"):
        cleanup_fenced_learner_updates(paths, snapshot, "learner-0")
    with pytest.raises(RuntimeError, match="exact fenced owner"):
        cleanup_fenced_learner_updates(paths, snapshot, "learner-1")
    assert link.is_symlink()
    assert outside.read_bytes() == b"must survive"
    assert other_owner.is_file()
