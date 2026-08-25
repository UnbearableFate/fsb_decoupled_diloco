"""Initialize an immutable Full Protocol run before submitting PBS actors."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Callable

from ..core.config import (
    Config,
    resolve_config,
    resolved_config_bytes,
    write_resolved_config,
)
from ..core.run_descriptor import descriptor_dataset_identity
from ..protocol.contributor import MembershipScope
from ..storage.artifact_policy import build_artifact_policy
from ..storage.atomic_io import atomic_write_json, sha256_file
from ..storage.authority import AuthorityIdentity, initialize_authority
from ..storage.paths import RunPaths, prepare_authority_dirs
from ..storage.run_initializer import (
    build_complete_manifest,
    claim_identity_reservation,
    create_staging_root,
    find_reserved_staging,
    publish_staged_run,
    remove_completed_staging,
    validate_completed_run,
    validate_identity_file,
    write_complete_source,
    write_run_identity,
)


def _sha256_json(payload: dict[str, Any]) -> str:
    data = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def initialize_run(
    config: Config,
    *,
    fault_hook: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Create or exactly recover one config-bound run with the current protocol."""

    config.validate()
    shared = config
    if not shared.run.run_id or not shared.run.shared_root:
        raise ValueError("resolved run_id and shared_root are required")
    cache_root = Path(str(shared.data.cache_dir))
    if (
        shared.data.cache_dir is None
        or not cache_root.is_absolute()
        or cache_root != cache_root.resolve(strict=False)
        or cache_root.is_symlink()
    ):
        raise ValueError("resolved canonical data.cache_dir is required")
    final_root = Path(shared.run.shared_root).resolve()
    final_paths = RunPaths(final_root)
    expected_config_sha256 = hashlib.sha256(resolved_config_bytes(config)).hexdigest()
    if final_paths.run_complete_file.is_file():
        validate_completed_run(final_root)
        completed_staging = find_reserved_staging(final_root, allow_missing_owner=True)
        if completed_staging is not None:
            remove_completed_staging(final_root=final_root, staging_root=completed_staging)
        descriptor = json.loads(final_paths.run_descriptor_json.read_text(encoding="utf-8"))
        expected_descriptor_identity = {
            "run_id": shared.run.run_id,
            "dataset_identity": descriptor_dataset_identity(shared),
            "shared_root": str(final_root),
            "resolved_config_sha256": expected_config_sha256,
        }
        mismatches = {
            key: (descriptor.get(key), value)
            for key, value in expected_descriptor_identity.items()
            if descriptor.get(key) != value
        }
        if mismatches:
            raise FileExistsError(
                f"completed run root belongs to a different full config identity: {mismatches}"
            )
        bootstrap = json.loads(final_paths.bootstrap_complete_json.read_text(encoding="utf-8"))
        return {"descriptor": descriptor, "bootstrap": bootstrap, "recovered": True}
    final_root.parent.mkdir(parents=True, exist_ok=True)
    staging_root = find_reserved_staging(final_root)
    recovered = staging_root is not None
    if staging_root is None:
        if final_root.exists():
            raise FileExistsError("partial run root has no matching identity reservation")
        staging_root = create_staging_root(final_root)
        _populate_staging(
            config,
            staging_root=staging_root,
            logical_root=final_root,
        )
        claim_identity_reservation(
            final_root=final_root,
            staging_root=staging_root,
            fault_hook=fault_hook,
        )
    else:
        identity = validate_identity_file(staging_root / ".identity")
        expected_identity = {
            "run_id": shared.run.run_id,
            "config_sha256": expected_config_sha256,
            "logical_root": str(final_root),
        }
        mismatches = {
            key: (identity.get(key), value)
            for key, value in expected_identity.items()
            if identity.get(key) != value
        }
        if mismatches:
            raise FileExistsError(
                f"reserved staging root belongs to a different full config identity: {mismatches}"
            )
    publish_staged_run(
        final_root=final_root,
        staging_root=staging_root,
        fault_hook=fault_hook,
    )
    remove_completed_staging(final_root=final_root, staging_root=staging_root)
    descriptor = json.loads(final_paths.run_descriptor_json.read_text(encoding="utf-8"))
    bootstrap = json.loads(final_paths.bootstrap_complete_json.read_text(encoding="utf-8"))
    return {"descriptor": descriptor, "bootstrap": bootstrap, "recovered": recovered}


def _populate_staging(
    config: Config,
    *,
    staging_root: Path,
    logical_root: Path,
) -> None:
    """Populate an unpublished run root with the minimal immutable startup contract."""

    shared = config
    paths = RunPaths(staging_root)
    prepare_authority_dirs(paths)
    write_resolved_config(config, paths.resolved_config_yaml)
    write_resolved_config(config, paths.run_root_config_yaml)
    config_sha256 = sha256_file(paths.resolved_config_yaml)
    descriptor = {
        "run_id": shared.run.run_id,
        "created_at": time.time(),
        "dataset_identity": descriptor_dataset_identity(shared),
        "shared_root": str(logical_root),
        "resolved_config_path": str(logical_root / "control/run_config.resolved.yaml"),
        "resolved_config_sha256": config_sha256,
        "bootstrap_slots": int(shared.membership.bootstrap_instances),
        "stream_pool_size": int(shared.membership.stream_pool_size),
    }
    descriptor["descriptor_sha256"] = _sha256_json(descriptor)
    atomic_write_json(paths.run_descriptor_json, descriptor)
    identity = AuthorityIdentity(
        run_id=shared.run.run_id,
        config_sha256=config_sha256,
    )
    membership_scope = MembershipScope(shared.membership.stream_pool_size)
    initialize_authority(
        paths.sqlite_db,
        identity,
        membership_scope,
        marker_path=paths.bootstrap_complete_json,
        busy_timeout_ms=config.leader.business_busy_timeout_ms,
    )
    artifact_policy = build_artifact_policy()
    atomic_write_json(paths.artifact_policy_json, artifact_policy)
    write_run_identity(
        staging_root,
        run_id=shared.run.run_id,
        config_sha256=config_sha256,
        logical_root=logical_root,
    )
    for path in staging_root.rglob("*"):
        if path.is_file() and path != paths.sqlite_db:
            os.chmod(path, 0o444)
    manifest = build_complete_manifest(staging_root, logical_root=logical_root)
    write_complete_source(staging_root, manifest)


def build_parser() -> argparse.ArgumentParser:
    """Build the one fresh-run initialization command line."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--run-id")
    parser.add_argument("--shared-root")
    return parser


def main(argv: list[str] | None = None) -> None:
    """Resolve the config and initialize its immutable run root."""

    args = build_parser().parse_args(argv)
    config = resolve_config(
        args.config,
        run_id=args.run_id,
        shared_root=args.shared_root,
        project_root=args.project_root,
    )
    result = initialize_run(config)
    json.dump(result, sys.stdout, sort_keys=True, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
