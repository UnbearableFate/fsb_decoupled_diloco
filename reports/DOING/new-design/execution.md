# new-design execution record

## Record metadata

- Recorded at: `2026-08-30T19:39:41+09:00`
- Starting commit: `b6681c4` (`b6681c4128c63329e668d5cbabdae7b9b91c6ae7`)
- Task branch: `work/new-design`
- Current phase: phase 0 complete; next work item `PLAN-P1-W01`
- Environment: Miyabi control-plane host `miyabi-c2`; no PBS allocation (`PBS_JOBID` and `PBS_NODEFILE` unset)
- Starting worktree: clean; no staged paths and no user changes observed
- Publication policy: do not push without explicit user authorization

## Authoritative input boundary

- Stable work ID: `new-design`
- Package root: `plans/DOING/spec/new-design/`
- Entry document: `plans/DOING/spec/new-design/README.md`
- Entry status: excluded from the authoritative-member list. It is only the package entry and manifest, owns no runtime contract or stable requirement ID, and creates no `requirements.csv` rows from its summaries.
- Workflow: `plans/workflow-v2.md`
- Execution-plan member: `plans/DOING/spec/new-design/04-implementation-plan.md`
- First work item: `PLAN-P0-W01`
- Input revision state: all seven authoritative members below are committed at starting commit `b6681c4`; none is worktree-only.

The exact seven authoritative members are:

1. `plans/DOING/spec/new-design/01-learner.md`
2. `plans/DOING/spec/new-design/02-syncer.md`
3. `plans/DOING/spec/new-design/03-1-authority-schema.md`
4. `plans/DOING/spec/new-design/03-2-authority-migration.md`
5. `plans/DOING/spec/new-design/03-3-authority-ddl.md`
6. `plans/DOING/spec/new-design/03-4-fault-recovery-scenarios.md`
7. `plans/DOING/spec/new-design/04-implementation-plan.md`

Neighboring files, including this package's `README.md`, are not implicit requirements.

## Contract ownership

- `01-learner.md` owns Learner three-state training, global adoption, declaration, and local-update behavior; it does not own system schema or migration.
- `02-syncer.md` owns normal Syncer Grace, candidate freeze, `T_i^2/S_i` merge, and global publication; it does not own schema, capacity, terminal state, or migration.
- `03-1-authority-schema.md` owns the persistence boundary, four-table field semantics, run phases, transactions, fences, artifacts, pending launch, and completed-run closure rules; it does not own complete DDL or role algorithms.
- `03-2-authority-migration.md` owns current-code replacement and deletion boundaries, transactional recovery classification, test ownership, and migration completion; it introduces no parallel runtime contract.
- `03-3-authority-ddl.md` is the sole owner of executable `CREATE TABLE`, `CREATE INDEX`, and table-level constraints; it does not own role algorithms or migration steps.
- `03-4-fault-recovery-scenarios.md` is the validation oracle. A scenario-discovered design gap must be repaired first in the 01/02/03 member that owns the contract.
- `04-implementation-plan.md` owns execution order, `PLAN-*`/`EXP05-*` gates, and evidence requirements only. It cannot weaken or replace runtime contracts in 01, 02, or 03.
- Table names, fields, enums, foreign keys, checks, and indexes come only from 03-1/03-3, with executable DDL only from 03-3. Transactions, write permissions, unknown-result recovery, phases, fences, closure, and pending launch come only from 03-1/03-2. SQL in 01/02 expresses actor conditions and cannot omit 03 cross-table conditions.

## Reading and execution order

The package is read in this contract order before implementation: 01 Learner; 02 Syncer; 03-1 Authority model; 03-3 executable DDL; 03-2 migration boundary; 03-4 recovery oracle. After that review, `04-implementation-plan.md` is executed in strict phase and gate order beginning at `PLAN-P0-W01`; a later phase does not begin before the preceding gate is evidenced. Phase 8 and any Experiment 05 changes begin only after `PLAN-P7-G04` is recorded as satisfied.

## Required deliverables and completion gates

- Current-design-only production implementation using `config.yaml`, `control/run.json`, four SQLite tables, and SQLite-referenced safetensors.
- Updated tests owned by the affected existing test areas, plus required 03-4 fault injection.
- Phase 0 configuration matrix and Launcher call graph.
- Repository-wide removal of old schema, dynamic protocol JSON, SHA-256 identities, summary-mode metrics, compatibility paths, obsolete tests/configuration/fixtures, and old production call paths.
- Formal Experiment 05 candidate, immutable checkout, control-worktree records, seven valid ordered scenarios, production-reader evidence, and per-scenario persisted thresholds (`training_time_seconds <= 800.0`, `final_mean_loss <= 3.3`).
- No content digest as protocol identity, no extra metric summary script, and no `tools/summarize_runs.py` in the formal metric path.
- Final requirement audit, checked report package, completed package move, clean task/control/candidate worktrees, and no task-scoped queued or running PBS jobs.

## Validation plan

Use CodeGraph before source call-path inspection. For each phase, identify affected modules and test owners, perform static checks on this control-plane host, then use one persistent confirmed PBS compute allocation for the smallest affected Ruff/pytest/runtime checks. Expand only for shared behavior or evidence. Before any PBS submission, validate scripts, literal group ownership, resource shape, and evidence-based walltime.

## Experiment plan

Experiment 05 will be adapted only after `PLAN-P7-G04`. The seven scenarios run in the specified `EXP05-S01` through `EXP05-S07` order from one immutable candidate and one resolved `EXP05-CFG01` baseline. Each explicit run directory is read back through the production query-only reader; no ambiguous path, contribution reread, loss/time recomputation, content summary, or extra summary script is permitted.

## Candidate identities and design adjustments

- Formal candidate: not established.
- Control record commit: not established.
- Active design adjustments: none.
- Prior evidence reuse: none accepted; old-protocol evidence cannot satisfy the new design.

## Phase 0 gate audit

Recorded at `2026-08-30T19:48:39+09:00` against starting commit `b6681c4` and worktree-only phase 0 evidence.

- `PLAN-P0-W01` passed: the independent branch and four execution records exist; `requirements.csv` contains 461 unique authoritative IDs—64 `LRN-*`, 51 `SYN-*`, 20 `AUTH-*`, 7 `DDL-*`, 9 `MIG-*`, 214 scenario IDs, 85 `PLAN-*`, and 11 `EXP05-*`. No row uses `new-design/README.md` as its source.
- `PLAN-P0-W02` passed: CodeGraph was used before live-source inspection. The refreshed audit is in 03-2 §10.1.1 and the exact affected paths are indexed in `phase0/affected-scope.md`. No contract-changing source drift was found.
- `PLAN-P0-W03` passed: `phase0/config-matrix.csv` contains 27 complete rows. Every row has a current field, one canonical target, an allowed action, runtime consumer, failure semantics, contract owner, test owner, evidence location, and supported-scope boundary. All `data.preprocessed_artifact_path` rows identify 03-1 as owner.
- `PLAN-P0-W04` passed: `phase0/launcher-callgraph.md` records current and target ordering, execution environment, source landing point, persistent facts, failure behavior, recovery tests, contract ownership, pending-launch behavior, and the explicit Launcher crash/restart non-target.
- `PLAN-P0-W05` passed: both phase 0 artifacts state that they are implementation/evidence maps, not contract owners. Live-source inspection exposed no uncovered field, input, error semantic, or recovery boundary that required a controlled design adjustment.
- `PLAN-P0-G01` passed using the two fixed phase 0 artifacts.
- `PLAN-P0-G02` passed using `phase0/affected-scope.md`, which indexes every affected production path, active test owner, configuration/script/tool path, every Experiment 05 input, and the read-only Experiment 04 configuration source identified by the current migration scope.
- `PLAN-P0-G03` passed: changed paths are limited to the owning migration document and `reports/DOING/new-design/`; no runtime, config, script, test, or Experiment 05 file changed. Static validation passed: Ruby CSV parsing and completeness checks for both CSV files, required Launcher-callgraph boundary checks, exact requirement counts and uniqueness, `README.md` authority exclusion, affected-path restriction, and `git diff --check`.

No pytest, Ruff, project import, model construction, or runtime experiment was run during phase 0. This is intentional: phase 0 changed only design/evidence records, and the repository requires project-environment checks to run in a confirmed PBS compute allocation.

Phase 0 implementation/evidence commit: `7404d70` (`7404d7057c1672904ea8318921e9beecf15b91c3`). This records-only line intentionally lands one commit later and does not change the phase 0 evidence.
