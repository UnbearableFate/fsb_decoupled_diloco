"""Exercise learner completion decisions without importing the training runtime."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from fs_diloco.runtime.learner_control import (
    completed_local_steps_from_cycle,
    configured_global_work_target_reached,
    should_poll_latest_after_inner_step,
)
from fs_diloco.storage import control as control_module
from fs_diloco.storage.atomic_io import atomic_write_json, read_json
from fs_diloco.storage.paths import RunPaths


def _config(
    *,
    target: int | None = 2,
):
    """Build the control-only subset needed for work-target decisions."""

    return SimpleNamespace(sync=SimpleNamespace(stop_after_outer_steps=target))


@pytest.mark.parametrize(("version", "expected"), [(1, False), (2, True), (3, True)])
def test_configured_work_target_compares_the_committed_version(
    version: int,
    expected: bool,
) -> None:
    """Syncer manual-close waiting starts only at the configured work horizon."""

    assert configured_global_work_target_reached(_config(), version) is expected
    assert configured_global_work_target_reached(_config(target=None), version) is False


def test_replacement_resumes_the_stable_stream_local_step_coordinate() -> None:
    """A replacement must finish the existing stream horizon instead of restarting it."""

    assert completed_local_steps_from_cycle(next_cycle_seq=1, inner_steps=200) == 0
    assert completed_local_steps_from_cycle(next_cycle_seq=4, inner_steps=200) == 600
    assert completed_local_steps_from_cycle(next_cycle_seq=11, inner_steps=200) == 2000


def test_inner_poll_schedule_uses_three_step_intervals_and_one_cycle_end_check() -> None:
    """Latest checks run every third step while the cycle-end path owns the final check."""

    polled_steps = [
        step
        for step in range(1, 11)
        if should_poll_latest_after_inner_step(
            completed_inner_steps=step,
            total_inner_steps=10,
            interval_steps=3,
        )
    ]

    assert polled_steps == [3, 6, 9]
    assert not should_poll_latest_after_inner_step(
        completed_inner_steps=9,
        total_inner_steps=9,
        interval_steps=3,
    )


def test_initial_latest_wait_returns_terminal_as_normal_control_flow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Terminal close during model startup must not escape as an iterator exception."""

    terminal = {"state": "finalized", "final_version": 10}
    monkeypatch.setattr(
        control_module,
        "read_current_control",
        lambda *_args, **_kwargs: SimpleNamespace(terminal=terminal, latest=None),
    )

    result = control_module.wait_for_current_latest(
        SimpleNamespace(),
        run_id="run-current",
        timeout_seconds=1.0,
        poll_seconds=0.01,
        max_clock_skew_seconds=0.0,
    )

    assert result.kind == "terminal"
    assert result.payload == terminal


def test_latest_cache_signature_tracks_atomic_publication(tmp_path) -> None:
    """Inner polling may skip full authority reads only while the cache inode is unchanged."""

    paths = RunPaths(tmp_path)
    assert control_module.latest_cache_signature(paths) is None
    atomic_write_json(paths.latest_json, {"version": 1})
    first = control_module.latest_cache_signature(paths)
    atomic_write_json(paths.latest_json, {"version": 2})
    second = control_module.latest_cache_signature(paths)

    assert first is not None
    assert second is not None
    assert first != second


def test_drain_publication_exposes_a_dedicated_repairable_polling_cache(tmp_path) -> None:
    """A drain cache lets learners avoid repeated fenced directory scans before close."""

    paths = RunPaths(tmp_path)
    atomic_write_json(paths.latest_json, {"kind": "latest", "version": 25})
    publisher = control_module.ControlPublisher(
        paths,
        SimpleNamespace(run_id="run-current", epoch=2, owner_id="syncer-current"),
    )

    publisher.publish_drain(
        {
            "generation": 1,
            "reason": "configured_target",
            "hard_crash_cycle_token_budget": 1,
        }
    )

    assert read_json(paths.drain_json) == {
        "format_version": 3,
        "kind": "drain",
        "run_id": "run-current",
        "epoch": 2,
        "owner_id": "syncer-current",
        "generation": 1,
        "reason": "configured_target",
        "hard_crash_cycle_token_budget": 1,
    }
    assert read_json(paths.latest_json) == {"kind": "latest", "version": 25}
