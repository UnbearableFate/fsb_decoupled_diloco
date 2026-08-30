# Spec: New Design Review 01

Status: DOING

## Objective

Apply the non-website recommendations from `plans/DOING/reviews/ponytail-audit.md`, update the owning tests, validate the affected behavior on a Miyabi compute node, and run the Experiment 05 `normal` scenario once as the formal integration check.

## Scope

The following audit items are authoritative for this Spec:

- Item 3: remove the completed phase-7 validation runner and its PBS wrapper.
- Item 7: remove the listed helpers that have no production caller, together with test-only coverage that exists solely for those helpers.
- Item 8: publish Experiment 05 immutable JSON through the existing create-only byte publisher.
- Item 9: remove duplicate configuration validation traversal and cache-path canonicalization.
- Item 10: keep one SplitMix64 implementation and reuse it from indexed batch generation.

No file under `website/` may be modified. Audit items 1, 2, 4, 5, 6, 11, and 12 are explicitly excluded.

## Requirements

- `SNR01-001`: The completed phase-7 validation runner and PBS wrapper no longer exist, and no active reference requires them.
- `SNR01-002`: `scenario_names`, `write_resolved_config`, `trainable_params_l2_norm`, `validate_matching_index`, `current_inner_learning_rate`, `parse_qstat_jobs`, `fs_diloco.storage.atomic_io.safe_read_json`, and `fs_diloco.storage.atomic_io.file_size` no longer exist. The separately used baseline `safe_read_json` remains unchanged.
- `SNR01-003`: Experiment 05 immutable JSON publication uses `publish_create_only_bytes` while preserving canonical JSON validation, immutable mode, create-only failure behavior, directory durability, and the normalized mapping returned to callers.
- `SNR01-004`: Configuration structural validation has one recursive implementation, and `data.cache_dir` uses the common runtime-path canonicalizer without changing field-specific error paths.
- `SNR01-005`: Cursor permutation and synthetic batch seeding use one SplitMix64 implementation without adding a utility module.
- `SNR01-006`: Existing owning tests are updated for the retained observable contracts; no test file is added.
- `SNR01-007`: The smallest affected Ruff and pytest scopes pass inside a confirmed Miyabi PBS compute allocation.
- `SNR01-008`: Experiment 05 `normal` runs once from the accepted clean candidate checkout, publishes readable evidence, and passes the scenario's current validity and product checks.
- `SNR01-009`: The task introduces no change under `website/` and preserves unrelated worktree changes.
- `SNR01-010`: Experiment 05 submission accepts the active control-worktree report root, keeps preflight output separate from formal evidence, and provides a prepare-only path that exercises the formal wiring without submitting a PBS job. The validator is self-contained and does not depend on a historical checked-report path.

## Completion

Completion requires all requirements to pass, all task-owned PBS jobs or allocations to be terminal and reconciled, the Spec and checked report package to be moved to their final locations, and final commits to contain no unrelated user changes.
