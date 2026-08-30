# Phase 6 static audit

Recorded at `2026-08-30T23:46:18+09:00` against `8f415fcb` plus the current worktree.

## Current implementation scope

- Every global transition, including `K-1 -> K`, remains in `run_normal_syncer` and uses the ordinary candidate freeze, `T_i^2/S_i` merge, artifact publication, and fenced CAS. The closing service has no global-write operation.
- A Syncer that observes or commits `G == K` immediately hands the same authority connection, leader fence, scheduler, pending-launch reconciler, and lease renewer to `TerminalService`.
- Automatic and operator closing both call the same `SyncerAuthority.begin_preclosing` transaction. The operator must first win normal candidate acquisition and cannot bypass a live leader or close below `K`.
- Preclosing reconciles only existing launch requests. The clock-skew registration guard permits no freeze; after the late boundary, unresolved pending state blocks one atomic participant freeze.
- Draining resolves only direct Learner acknowledgements or explicit live/historical PBS `finished` evidence. The drain deadline records diagnostics but never fabricates `hard_crash`.
- Finalization is the sole closing contribution read. One transaction rechecks `G=K`, leader/generation fence, no pending launch, and every participant resolution; selects each terminal identity's maximum-base published loss; computes the unweighted mean with `math.fsum`; writes four formal result fields, `finalized`, and an empty lease atomically; and rolls back invalid input before the service enters controlled `error`.
- Obsolete `storage/control.py` and `storage/terminal_request.py` are deleted. Current terminal production and owner tests contain no request, drain, acknowledgement, or summary protocol JSON and no terminal candidate, quorum, merge, or global publication interface.
- Repository-level legacy summary/cleanup policy remains in `storage/artifact_policy.py`, `tools/clean_run.py`, and `tests/test_clean_run.py`; those paths are outside the active closing protocol and are explicitly owned by phase 7 removal. `tests/test_config.py` retains only negative assertions for removed terminal config keys.
- Experiment 05 has no worktree diff and remains intentionally untouched until phase 8.

## Static checks

The following current-worktree checks passed on the control host:

- `git diff --check`
- `bash -n scripts/miyabi/agent/*.pbs`
- exact ordered `T01`–`T30` CSV coverage and uniqueness, with 23 direct `PASS` outcomes and 7 source/cross-phase `MAPPED` outcomes
- task-scoped searches for deleted control/request modules, terminal candidate/quorum/merge/contribution interfaces, closing-path global writes, and protocol JSON
- closing-path contribution-read audit: only `SyncerAuthority.finalize` reads `cycle_mean_loss`; it neither loads payloads nor modifies contribution rows
- `git diff --quiet -- do_experiments/full_protocol/experiment05`

## Runtime validation

The validation subagent reused persistent interactive allocation `3268016.opbs` on confirmed compute host `mg0005` through every Phase 6 attempt. The first attempt found only three formatting differences while Ruff lint and all 133 then-current focused tests passed. The second attempt mechanically formatted those files and passed the same gate. After the final scenario tests were added, the third attempt found all 13 changed Python files already formatted, passed Ruff format and lint, passed all 42 tests from the three directly changed owners, and passed all 140 tests from the ten affected owners in 1.99 seconds.

Exact environment, commands, scopes, intermediate results, and final results are recorded in `p6-validation-1.log`. No non-interactive pytest/Ruff job was submitted, and the interactive session remained allocated for subsequent work.
