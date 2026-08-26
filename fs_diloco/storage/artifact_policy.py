"""Run-artifact classification and generic-cleanup safety policy."""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass
from enum import Enum
from pathlib import PurePosixPath
from typing import Any, Mapping


class ArtifactClass(str, Enum):
    """Classify files by their role in the current run layout."""

    AUTHORITY = "authority"
    TELEMETRY = "telemetry"
    CACHE = "cache"
    PAYLOAD = "payload"
    TEMPORARY = "temporary"
    UNKNOWN = "unknown"


GENERIC_CLEANUP_CLASSES = frozenset(
    {ArtifactClass.TELEMETRY, ArtifactClass.CACHE, ArtifactClass.PAYLOAD, ArtifactClass.TEMPORARY}
)


@dataclass(frozen=True)
class ArtifactPolicy:
    """Classify run-relative paths and protect authoritative files from cleanup."""

    classes: Mapping[ArtifactClass, tuple[str, ...]]
    generic_cleanup_forbidden: tuple[str, ...]

    @classmethod
    def from_dict(cls, value: Any) -> "ArtifactPolicy":
        """Decode the exact current classification and cleanup policy schema."""

        if not isinstance(value, dict) or set(value) != {
            "classes",
            "generic_cleanup_forbidden",
        }:
            raise ValueError("artifact policy fields are invalid")
        if not isinstance(value["classes"], dict):
            raise ValueError("artifact policy classes must be a mapping")
        expected_classes = {
            item.value for item in ArtifactClass if item is not ArtifactClass.UNKNOWN
        }
        if set(value["classes"]) != expected_classes:
            raise ValueError("artifact policy must define every concrete artifact class")
        classes: dict[ArtifactClass, tuple[str, ...]] = {}
        for name, patterns in value["classes"].items():
            if not isinstance(patterns, list) or not patterns:
                raise ValueError("artifact policy class patterns must be non-empty lists")
            normalized = tuple(_validate_pattern(pattern) for pattern in patterns)
            if len(set(normalized)) != len(normalized):
                raise ValueError("artifact policy class patterns must be unique")
            classes[ArtifactClass(name)] = normalized
        forbidden = value["generic_cleanup_forbidden"]
        if not isinstance(forbidden, list) or not forbidden:
            raise ValueError("artifact policy cleanup-forbidden paths must be a non-empty list")
        normalized_forbidden = tuple(_validate_pattern(pattern) for pattern in forbidden)
        return cls(
            classes=classes,
            generic_cleanup_forbidden=normalized_forbidden,
        )

    def classify(self, relative_path: str) -> ArtifactClass:
        """Return the unique current artifact class for one canonical relative path."""

        path = _validate_relative_path(relative_path)
        matches = [
            kind
            for kind, patterns in self.classes.items()
            if any(_matches(path, pattern) for pattern in patterns)
        ]
        protected = [kind for kind in matches if kind is ArtifactClass.AUTHORITY]
        if protected:
            if len(protected) > 1:
                raise ValueError(
                    f"artifact path matches multiple protected policy classes: {relative_path}"
                )
            return protected[0]
        if ArtifactClass.TEMPORARY in matches:
            return ArtifactClass.TEMPORARY
        if len(matches) > 1:
            raise ValueError(f"artifact path matches multiple policy classes: {relative_path}")
        return matches[0] if matches else ArtifactClass.UNKNOWN

    def allows_generic_cleanup(self, relative_path: str) -> bool:
        path = _validate_relative_path(relative_path)
        if any(_matches(path, pattern) for pattern in self.generic_cleanup_forbidden):
            return False
        return self.classify(path) in GENERIC_CLEANUP_CLASSES


def build_artifact_policy() -> dict[str, Any]:
    """Build the sole current retention policy for authority and generated artifacts."""

    policy: dict[str, Any] = {
        "classes": {
            "authority": [
                ".complete",
                "control/bootstrap_complete.json",
                "control/run_descriptor.json",
                "control/run_config.resolved.yaml",
                "control/artifact_policy.json",
                "control/data_artifact.json",
                "control/syncer_metadata.sqlite3",
                "control/param_index.json",
                "control/terminal_close_request.json",
                "control/scheduler_operator_requests/**",
                "control/registration_requests/**",
                "control/registration_history/**",
                "control/registration_dispositions/**",
                "control/syncer_epochs/**",
                "updates/receipts/**",
                "updates/proposals/**",
            ],
            "telemetry": ["metrics", "metrics/**", "logs", "logs/**"],
            "cache": [
                "heartbeats",
                "heartbeats/**",
                "updates/latest",
                "updates/latest/**",
                "control/latest.json",
                "control/stop.json",
                "control/summary.json",
            ],
            "payload": [
                "weights/**",
                "optim/**",
                "updates/payloads/**",
            ],
            "temporary": ["**/*.tmp", "**/*.part", "**/*.staging", "**/.tmp-*"],
        },
        "generic_cleanup_forbidden": [
            ".complete",
            "control/data_artifact.json",
            "control/syncer_metadata.sqlite3",
            "control/syncer_metadata.sqlite3-*",
        ],
    }
    ArtifactPolicy.from_dict(policy)
    return policy


def _validate_pattern(value: Any) -> str:
    if not isinstance(value, str) or not value or value.startswith("/") or "\\" in value:
        raise ValueError("artifact policy patterns must be relative POSIX paths")
    if any(part == ".." for part in PurePosixPath(value).parts):
        raise ValueError("artifact policy patterns cannot traverse parents")
    return value


def _validate_relative_path(value: Any) -> str:
    if not isinstance(value, str) or not value or value.startswith("/") or "\\" in value:
        raise ValueError("artifact path must be a relative POSIX path")
    path = PurePosixPath(value)
    if any(part in {"", ".", ".."} for part in path.parts):
        raise ValueError("artifact path must be canonical")
    return path.as_posix()


def _matches(path: str, pattern: str) -> bool:
    """Return whether one canonical path matches an exact or glob policy pattern."""

    if any(character in pattern for character in "*?["):
        return fnmatch.fnmatchcase(path, pattern)
    return path == pattern or path.startswith(pattern.rstrip("/") + "/")
