# Phase 5 static audit

Recorded at `2026-08-30T23:21:42+09:00` against `c4fa199d` plus the current worktree.

## Current implementation scope

- Capacity recovery uses only `run_state` streak/throttle/budget fields and the one pending-launch field group on each `learner_slots` row.
- PBS reconciliation persists `submitting` before `qsub`, searches exact request IDs across bounded live and historical views, preserves partial-query uncertainty, and never selects among multiple matches.
- Launcher receipts, dynamic scheduler receipts, request-search recovery, allocation-local parent checks, and Learner registration use one server-suffix-free PBS job identity; the PBS wrapper no longer supplies a duplicate placement value.
- Replacement creation fences the old owner, creates the pending request, consumes budget, and advances throttle in one transaction. A committed terminal replacement can create a new budgeted request on the already-fenced owner.
- Allocation-local replacement uses direct Authority calls and process evidence. The affected production module and test owner contain no manifest, inbox, receipt, digest, or protocol-JSON path.
- The elected Syncer owns independent Capacity and Launch Authority connections and invokes one due capacity pass before each initial pre-quorum contribution scan.
- Experiment 05 has no worktree diff; its wrapper remains intentionally untouched until phase 8.

## Static checks

The following current-worktree checks passed on the control host:

- `git diff --check`
- `bash -n scripts/miyabi/agent/*.pbs`
- 100-column scan over all 19 changed Python files
- exact ordered `P01`–`P34` CSV coverage, uniqueness, and referenced test/source-symbol existence
- exact ordered and unique `CFG-001`–`CFG-034` config matrix coverage
- task-scoped search for the removed scheduler API, old capacity history/operator objects, and allocation-local JSON/receipt objects
- `git diff --quiet -- do_experiments/full_protocol/experiment05`

## Runtime validation

`p5-validation-1.log` is partial historical evidence only. It records an earlier source snapshot: the first focused pass had 60 passing tests and three stale PBS-test failures; the corrected PBS owner then passed three tests, and the then-current launch-authorization owner passed ten tests. Phase 5 source and tests expanded after those runs, so that log is not a gate result.

After the requester clarified that a replacement persistent interactive allocation was allowed, the validation subagent acquired `3268016.opbs` on `mg0005` and retained PTY session `11848`. `p5-validation-2.log` records the exact compute environment and both attempts. The first attempt found only two formatting differences while Ruff lint and all 131 focused tests passed. The requested mechanical format was applied in the same allocation; the final attempt passed Ruff format and lint for all 19 changed Python files and passed all 131 tests from the nine affected owners. No non-interactive pytest/Ruff job was submitted.
