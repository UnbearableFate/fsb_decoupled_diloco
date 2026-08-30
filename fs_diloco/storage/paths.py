"""Canonical paths for the four-table run protocol."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .atomic_io import ensure_dir


@dataclass(frozen=True)
class RunPaths:
    """Construct only current protocol, artifact, and diagnostic paths."""

    shared_root: Path  # Absolute logical run root, including while staged.

    @property
    def config_yaml(self) -> Path:
        """Return the sole resolved runtime configuration snapshot."""

        return self.shared_root / "config.yaml"

    @property
    def control(self) -> Path:
        """Return the fixed directory for immutable run identity and SQLite."""

        return self.shared_root / "control"

    @property
    def run_json(self) -> Path:
        """Return the immutable initialization-provenance record."""

        return self.control / "run.json"

    @property
    def sqlite_db(self) -> Path:
        """Return the sole four-table authority database."""

        return self.control / "authority.sqlite3"

    @property
    def updates(self) -> Path:
        """Return the root of Learner update attempts."""

        return self.shared_root / "updates"

    @property
    def globals(self) -> Path:
        """Return the root of genesis and leader-epoch global attempts."""

        return self.shared_root / "globals"

    @property
    def logs(self) -> Path:
        """Return the non-authoritative actor log root."""

        return self.shared_root / "logs"

    @property
    def metrics(self) -> Path:
        """Return the non-authoritative metrics root."""

        return self.shared_root / "metrics"

    @property
    def diagnostics(self) -> Path:
        """Return the non-authoritative diagnostic root."""

        return self.shared_root / "diagnostics"

    def update_path(self, base_version: int, learner_id: str, attempt_uuid: str) -> Path:
        """Return one UUID-namespaced local update path."""

        _validate_nonnegative(base_version, "base_version")
        _validate_component(learner_id, "learner_id")
        _validate_component(attempt_uuid, "attempt_uuid")
        return self.updates / f"g{base_version}" / learner_id / f"{attempt_uuid}.safetensors"

    def global_path(
        self,
        leader_epoch: int,
        leader_owner_id: str,
        target_version: int,
        attempt_uuid: str,
    ) -> Path:
        """Return one leader-epoch UUID-namespaced global weights path."""

        _validate_nonnegative(leader_epoch, "leader_epoch")
        _validate_nonnegative(target_version, "target_version")
        _validate_component(leader_owner_id, "leader_owner_id")
        _validate_component(attempt_uuid, "attempt_uuid")
        return (
            self.globals
            / f"e{leader_epoch}"
            / leader_owner_id
            / f"g{target_version}"
            / f"{attempt_uuid}.safetensors"
        )

    def genesis_path(self, attempt_uuid: str) -> Path:
        """Return one UUID-namespaced version-zero global weights path."""

        _validate_component(attempt_uuid, "attempt_uuid")
        return self.globals / "genesis" / "g0" / f"{attempt_uuid}.safetensors"

    @staticmethod
    def outer_path(weight_path: str | Path) -> Path:
        """Derive the optimizer sidecar path from its weights pathname."""

        return Path(f"{weight_path}.outer")

    def relative(self, path: str | Path) -> str:
        """Return a canonical run-relative POSIX path without traversal."""

        root = self.shared_root.resolve(strict=False)
        candidate = Path(path).resolve(strict=False)
        relative = candidate.relative_to(root).as_posix()
        _validate_relative(relative)
        return relative

    def resolve_relative(self, relative_path: str) -> Path:
        """Resolve a validated canonical relative path beneath this run root."""

        _validate_relative(relative_path)
        return self.shared_root.joinpath(*PurePosixPath(relative_path).parts)


def prepare_run_dirs(paths: RunPaths) -> None:
    """Create only fixed current run directories inside unpublished staging."""

    for directory in (
        paths.control,
        paths.updates,
        paths.globals,
        paths.logs,
        paths.metrics,
        paths.diagnostics,
    ):
        ensure_dir(directory)


def _validate_component(value: str, name: str) -> None:
    """Reject empty or path-like namespace components."""

    if not value or value in {".", ".."} or "/" in value or "\\" in value:
        raise ValueError(f"{name} must be one non-empty path component")


def _validate_nonnegative(value: int, name: str) -> None:
    """Reject non-integer and negative version components."""

    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")


def _validate_relative(value: str) -> None:
    """Reject absolute, platform-specific, or traversing protocol paths."""

    pure = PurePosixPath(value)
    if (
        not value
        or pure.is_absolute()
        or str(pure) != value
        or "\\" in value
        or any(part in {"", ".", ".."} for part in pure.parts)
    ):
        raise ValueError("protocol path must be canonical and run-relative")
