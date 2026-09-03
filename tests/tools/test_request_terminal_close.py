"""Verify the leader-fenced terminal-close operator command."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from fs_diloco.storage.authority import LeaderFence
from fs_diloco.tools import request_terminal_close


def _runtime(tmp_path: Path) -> SimpleNamespace:
    """Build the immutable runtime fields used by the operator path."""

    return SimpleNamespace(
        paths=SimpleNamespace(
            sqlite_db=tmp_path / "control/authority.sqlite3",
            diagnostics=tmp_path / "diagnostics",
        ),
        config=SimpleNamespace(
            sync=SimpleNamespace(stop_after_outer_steps=3),
            syncer=SimpleNamespace(debug_enabled=False),
            learner=SimpleNamespace(debug_enabled=False),
            terminal=SimpleNamespace(registration_visibility_grace_seconds=4.0),
            leader=SimpleNamespace(
                business_busy_timeout_ms=123,
                max_clock_skew_seconds=1.5,
                renew_interval_seconds=5.0,
            ),
        ),
    )


def test_request_close_uses_the_same_horizon_gated_preclosing_transaction(
    tmp_path: Path,
) -> None:
    """The operator must supply its acquired fence to the ordinary Authority API."""

    runtime = _runtime(tmp_path)
    expected = SimpleNamespace(
        run_id="run-1",
        phase="preclosing",
        terminal_generation=1,
        close_reason="operator stop",
    )
    calls: list[dict[str, object]] = []

    class Authority:
        """Expose a horizon-ready open state and capture the conditional write."""

        def read_global_model(self) -> SimpleNamespace:
            """Return the exact configured horizon."""

            return SimpleNamespace(version=3)

        def read_run_state(self) -> SimpleNamespace:
            """Return one open run before the request."""

            return SimpleNamespace(phase="open", close_reason=None)

        def begin_preclosing(self, fence: LeaderFence, **kwargs: object) -> object:
            """Capture the ordinary leader-fenced transaction arguments."""

            assert fence == LeaderFence("operator", 4)
            calls.append(kwargs)
            return expected

    state = request_terminal_close.request_close(
        runtime,
        Authority(),
        LeaderFence("operator", 4),
        reason="operator stop",
        requested_at=20.0,
    )

    assert state is expected
    assert calls == [
        {
            "target_global_version": 3,
            "close_reason": "operator stop",
            "close_requested_at": 20.0,
            "registration_deadline": 24.0,
            "max_clock_skew_seconds": 1.5,
        }
    ]


def test_request_close_rejects_below_horizon_without_mutation(tmp_path: Path) -> None:
    """A manual reason must never lower quorum or establish a closing generation."""

    runtime = _runtime(tmp_path)
    authority = SimpleNamespace(
        read_global_model=lambda: SimpleNamespace(version=2),
        read_run_state=lambda: SimpleNamespace(phase="open", close_reason=None),
        begin_preclosing=lambda *_args, **_kwargs: pytest.fail("preclosing attempted below K"),
    )

    with pytest.raises(RuntimeError, match="version=K"):
        request_terminal_close.request_close(
            runtime,
            authority,
            LeaderFence("operator", 1),
            reason="too early",
            requested_at=20.0,
        )


def test_main_acquires_fresh_candidate_before_request_and_prints_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The command must not mutate Authority until normal candidate acquisition wins."""

    runtime = _runtime(tmp_path)
    events: list[str] = []
    state = SimpleNamespace(
        run_id="run-1",
        phase="preclosing",
        terminal_generation=1,
        close_reason="operator stop",
    )
    runtime_module = ModuleType("fs_diloco.runtime.syncer")

    class Authority:
        """Provide one context-managed operator connection."""

        def __init__(self, database: Path, *, busy_timeout_ms: int) -> None:
            """Require the runtime database and configured timeout."""

            assert database == runtime.paths.sqlite_db
            assert busy_timeout_ms == 123

        def __enter__(self) -> "Authority":
            """Open the fake role context."""

            return self

        def __exit__(self, *_args: object) -> None:
            """Close the fake role context."""

    def acquire(*_args: object, **_kwargs: object) -> LeaderFence:
        """Record candidate acquisition before the request helper."""

        events.append("acquired")
        return LeaderFence("operator", 4)

    def prepare(*_args: object, **_kwargs: object) -> None:
        """Require renewal before shared leader preparation."""

        assert events == ["acquired", "renewing"]
        events.append("prepared")

    runtime_module.prepare_fresh_leader = prepare  # type: ignore[attr-defined]

    class Renewer:
        """Record the bounded operator takeover lease lifecycle."""

        def __init__(self, *_args: object) -> None:
            """Accept the acquired runtime and fence."""

        def start(self) -> None:
            """Start renewal before checkpoint validation."""

            events.append("renewing")

        def stop(self) -> None:
            """Stop renewal after the close transaction."""

            events.append("stopped")

    def close(*_args: object, **_kwargs: object) -> object:
        """Require the acquired fence at the mutation boundary."""

        assert events == ["acquired", "renewing", "prepared"]
        assert _args[2] == LeaderFence("operator", 4)
        events.append("requested")
        return state

    monkeypatch.setattr(request_terminal_close, "load_runtime_run", lambda _path: runtime)
    monkeypatch.setattr(request_terminal_close, "SyncerAuthority", Authority)
    monkeypatch.setattr(request_terminal_close, "acquire_candidate", acquire)
    monkeypatch.setattr(request_terminal_close, "LeaseRenewer", Renewer)
    monkeypatch.setattr(request_terminal_close, "request_close", close)
    monkeypatch.setitem(sys.modules, "fs_diloco.runtime.syncer", runtime_module)

    request_terminal_close.main(["--shared-root", str(tmp_path), "--reason", "operator stop"])

    assert events == ["acquired", "renewing", "prepared", "requested", "stopped"]
    assert json.loads(capsys.readouterr().out) == {
        "close_reason": "operator stop",
        "phase": "preclosing",
        "run_id": "run-1",
        "terminal_generation": 1,
    }


def test_main_does_not_bypass_an_existing_live_leader(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Candidate timeout must print current state without mutation or traceback."""

    runtime = _runtime(tmp_path)
    state = SimpleNamespace(
        run_id="run-1",
        phase="open",
        terminal_generation=0,
        close_reason=None,
    )

    class Authority:
        """Provide only the context lifecycle because acquisition never succeeds."""

        def __init__(self, _database: Path, *, busy_timeout_ms: int) -> None:
            """Accept the configured role construction."""

            assert busy_timeout_ms == 123

        def __enter__(self) -> "Authority":
            """Open the fake role context."""

            return self

        def __exit__(self, *_args: object) -> None:
            """Close the fake role context."""

        def read_run_state(self) -> object:
            """Return the state owned by the still-healthy leader."""

            return state

    monkeypatch.setattr(request_terminal_close, "load_runtime_run", lambda _path: runtime)
    monkeypatch.setattr(request_terminal_close, "SyncerAuthority", Authority)
    monkeypatch.setattr(
        request_terminal_close,
        "acquire_candidate",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(TimeoutError("live leader")),
    )
    monkeypatch.setattr(
        request_terminal_close,
        "request_close",
        lambda *_args, **_kwargs: pytest.fail("request bypassed live leader"),
    )

    request_terminal_close.main(["--shared-root", str(tmp_path), "--reason", "operator stop"])

    assert json.loads(capsys.readouterr().out) == {
        "close_reason": None,
        "phase": "open",
        "run_id": "run-1",
        "terminal_generation": 0,
    }
