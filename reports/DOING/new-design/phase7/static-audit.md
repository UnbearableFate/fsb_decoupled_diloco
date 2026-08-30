# Phase 7 static audit

Recorded at `2026-08-31T00:41:24+09:00` against implementation commit `288de8d3` (`288de8d3e4f5fb9e4551f230e033972a0d059e39`) and the Phase 7 evidence worktree.

## Current implementation scope

- `fs_diloco.tools.analysis` accepts only a current run root, materializes all four authority tables for diagnostic summaries, validates every SQLite-referenced global/outer/contribution file, and explicitly rejects non-current roots. Its separate formal reader queries only `run_state` and copies the five finalized fields after completeness, finiteness, positivity, and exact-time consistency checks; it has no contribution query or metric recomputation.
- `fs_diloco.tools.clean_run` accepts only `finalized` or `error`, requires an empty leader lease, explicit terminal evidence for every known Learner job, and complete live-plus-historical request searches for unresolved pending launches. It builds the complete four-table retain set, rejects links and special files, freezes device/inode/size/mtime identities, writes only a non-authoritative diagnostics manifest, rebuilds the plan before deletion, and unlinks through non-following directory descriptors.
- Replacement cleanup now closes F17: the PBS path first has terminal scheduler evidence and a durable owner fence; the allocation-local path first has a durable fence and confirmed process exit. Both then use a complete four-table snapshot to retain all published contributions and delete only the exact old identity's unreferenced Safetensors attempts before replacement submission.
- The validation runner covers only the phase 0–7 affected Python and website scopes. It records exact commands, compute identity, package versions, elapsed times, create-only raw logs, and JUnit counts; it does not force unrelated Experiment 05 code into the phase 7 gate.
- The obsolete descriptor, protocol dataclasses, admission/artifact-policy/object-store/leader-lease modules, scheduler uncertainty tool, summary tool, dedicated fixtures, and their test owners are deleted. The four obsolete membership timing fields are absent from both configurations and the strict current config model.
- The generated website reference and handwritten pages describe the same four-table, digest-free, current-base merge, direct closing, online fenced cleanup, and terminal offline cleanup design.
- Experiment 05 has no worktree diff and remains intentionally untouched until `PLAN-P7-G04` is recorded.

## Residual classification

The repository-wide search used explicit legacy names and concepts without an allowlist. Results are classified as follows:

- **Current target interfaces:** `admitted_at` is the 03-1 field for successful current-owner registration. `parameter_index` exists only as a deterministic in-memory model structure and is never persisted. Digest-related production comments and tests assert the required absence of content-digest protocol identity.
- **Non-protocol diagnostics:** the website generator's `sourceSha256` hashes Python source text only to display documentation provenance. It is outside run state, artifact identity, recovery, validation, and formal metrics.
- **Authoritative migration text and historical records:** `plans/DOING/spec/new-design`, `phase0/affected-scope.md`, prior phase audits, completed plans, and checked reports necessarily name the superseded surfaces they specify or record. None is imported by current production code.
- **Frozen Experiment 04 and historical baselines:** Experiment 04 and old baseline scripts retain their historical readers but are explicitly outside this migration's executable scope and are not used as Phase 7 evidence.
- **Deferred Experiment 05 input:** old descriptor/database/summary references remain only under `do_experiments/full_protocol/experiment05/`, exactly as the Phase 7 exception requires. They are the Phase 8 replacement input, not reachable current production code.
- **Current active scope:** exact filename and content searches over `fs_diloco/`, `configs/`, `scripts/`, `tools/`, and `tests/` found no old table, descriptor, admission/proposal/receipt/inbox/control-publication, history, run-local binding, persistent parameter-index, SHA-256, removed membership field, or deleted module reference.

## Static checks

The following current-worktree checks passed on the control host:

- `git diff --check`
- `bash -n scripts/miyabi/agent/*.pbs`
- exact `CFG-001`–`CFG-038` ordering, uniqueness, and CSV parsing
- exact `F01`–`F21` plus `C01`–`C16` ordering, uniqueness, and absence of deferred or partial outcomes
- exact current schema table set: `global_model`, `run_state`, `learner_slots`, and `learner_contributions`
- exact final-root test assertions for root `config.yaml`, `control/`, `globals/`, `updates/`, `logs/`, `metrics/`, and `diagnostics/`, with only `run.json` and `authority.sqlite3` under `control/`
- task-scoped legacy filename, content, removed-config, and deleted-module searches
- `git diff --quiet -- do_experiments/full_protocol/experiment05`

## Runtime validation

The validation subagent used one persistent interactive allocation, `3268435.opbs` on confirmed compute host `mg0005`. No per-check non-interactive PBS job was submitted.

The final correction pass in `p7-validation-4.log` passed Ruff format and lint on the 12 directly changed Python files and passed all 73 tests from the six directly affected owners. Reference generation then found 46 modules and 817 symbols.

The create-only final gate in `phase7/validation-suite-final.json` and `phase7/validation-suite-final.log` passed:

- Ruff format check and lint over `fs_diloco`, `scripts`, `tools`, `tests`, and the website reference generator;
- 221 tests from the 21 phase 0–7 affected owners, with zero failures, errors, or skips;
- website lint;
- website build, generated-reference validation, and all 23 Node tests.

Earlier Phase 7 logs are correction history only: the first pass found five formatting differences; the second passed 139 Python tests but exposed a stale website source revision and one invalid inherited-method anchor; the third passed after those documentation corrections; and the first formal artifact predated the final F17 online-cleanup closure. The `*-final` artifact supersedes them for the gate.
