# new-design execution record

## Record metadata

- Recorded at: `2026-08-30T19:39:41+09:00`
- Starting commit: `b6681c4` (`b6681c4128c63329e668d5cbabdae7b9b91c6ae7`)
- Task branch: `work/new-design`
- Current phase: phase 8 complete; all seven strict-bound Experiment 05 scenarios and final gates passed
- Environment: Miyabi control-plane host `miyabi-c2`; phase 1–2 checks ran through one-node `debug-g` PBS jobs, phases 3–4 reused persistent allocation `3267352.opbs`, phases 5–6 reused persistent allocation `3268016.opbs`, phase 7 reused persistent allocation `3268435.opbs`, and the phase 8 adaptation gate reused persistent allocation `3268787.opbs` (`mg0021`, one `interact-g` node, `01:00:00` walltime)
- Starting worktree: clean; no staged paths and no user changes observed
- Publication policy: do not push without explicit user authorization

## Authoritative input boundary

- Stable work ID: `new-design`
- Package root: `plans/DONE/new-design/`
- Entry document: `plans/DONE/new-design/README.md`
- Entry status: excluded from the authoritative-member list. It is only the package entry and manifest, owns no runtime contract or stable requirement ID, and creates no `requirements.csv` rows from its summaries.
- Workflow: `plans/workflow-v2.md`
- Execution-plan member: `plans/DONE/new-design/04-implementation-plan.md`
- First work item: `PLAN-P0-W01`
- Input revision state: all seven authoritative members below are committed at starting commit `b6681c4`; none is worktree-only.

The exact seven authoritative members are:

1. `plans/DONE/new-design/01-learner.md`
2. `plans/DONE/new-design/02-syncer.md`
3. `plans/DONE/new-design/03-1-authority-schema.md`
4. `plans/DONE/new-design/03-2-authority-migration.md`
5. `plans/DONE/new-design/03-3-authority-ddl.md`
6. `plans/DONE/new-design/03-4-fault-recovery-scenarios.md`
7. `plans/DONE/new-design/04-implementation-plan.md`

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
- Formal Experiment 05 candidate, immutable checkout, control-worktree records, seven valid ordered scenarios, production-reader evidence, and per-scenario persisted thresholds (`training_time_seconds < 1200.0`, `final_mean_loss < 3.15`).
- No content digest as protocol identity, no extra metric summary script, and no `tools/summarize_runs.py` in the formal metric path.
- Final requirement audit, checked report package, completed package move, clean task/control/candidate worktrees, and no task-scoped queued or running PBS jobs.

## Validation plan

Use CodeGraph before source call-path inspection. For each phase, identify affected modules and test owners, perform static checks on this control-plane host, then use one persistent confirmed PBS compute allocation for the smallest affected Ruff/pytest/runtime checks. Expand only for shared behavior or evidence. Before any PBS submission, validate scripts, literal group ownership, resource shape, and evidence-based walltime.

## Experiment plan

Experiment 05 will be adapted only after `PLAN-P7-G04`. The seven scenarios run in the specified `EXP05-S01` through `EXP05-S07` order from one immutable candidate and one resolved `EXP05-CFG01` baseline. Each explicit run directory is read back through the production query-only reader; no ambiguous path, contribution reread, loss/time recomputation, content summary, or extra summary script is permitted.

## Candidate identities and design adjustments

- Final formal candidate: `0dbeb734172089a85b7c9ac83b6fcaf11970816c`.
- Pre-submission control record commit: `24418c52a7fbad3f2c9b055d3bf93cf1185b41e1`.
- Production optimization implementation: `bc6804272a47087a7bb4f775180c858d5e93b4d9`.
- Accepted design adjustments: batched loss materialization without per-step shared telemetry, cache-free training forward, consistent pre-index model compilation, and strict current product gates of `<1200.0` seconds and `<3.15` loss.
- Prior evidence reuse: no candidate 1–4 scenario result satisfies the final same-candidate seven-scenario set; candidate-4 results are diagnostic evidence only.

## Phase 0 gate audit

Recorded at `2026-08-30T19:48:39+09:00` against starting commit `b6681c4` and worktree-only phase 0 evidence.

- `PLAN-P0-W01` passed: the independent branch and four execution records exist; `requirements.csv` contains 461 unique authoritative IDs—64 `LRN-*`, 51 `SYN-*`, 20 `AUTH-*`, 7 `DDL-*`, 9 `MIG-*`, 214 scenario IDs, 85 `PLAN-*`, and 11 `EXP05-*`. No row uses `new-design/README.md` as its source.
- `PLAN-P0-W02` passed: CodeGraph was used before live-source inspection. The refreshed audit is in 03-2 §10.1.1 and the exact affected paths are indexed in `phase0/affected-scope.md`. No contract-changing source drift was found.
- `PLAN-P0-W03` passed: `phase0/config-matrix.csv` contains 27 complete rows. Every row has a current field, one canonical target, an allowed action, runtime consumer, failure semantics, contract owner, test owner, evidence location, and supported-scope boundary. All `data.preprocessed_artifact_path` rows identify 03-1 as owner.
- `PLAN-P0-W04` passed: `phase0/launcher-callgraph.md` records current and target ordering, execution environment, source landing point, persistent facts, failure behavior, recovery tests, contract ownership, pending-launch behavior, and the explicit Launcher crash/restart non-target.
- `PLAN-P0-W05` passed: both phase 0 artifacts state that they are implementation/evidence maps, not contract owners. Live-source inspection exposed no uncovered field, input, error semantic, or recovery boundary that required a controlled design adjustment.
- `PLAN-P0-G01` passed using the two fixed phase 0 artifacts.
- `PLAN-P0-G02` passed using `phase0/affected-scope.md`, which indexes every affected production path, active test owner, configuration/script/tool path, every Experiment 05 input, and the read-only Experiment 04 configuration source identified by the current migration scope.
- `PLAN-P0-G03` passed: changed paths are limited to the owning migration document and `reports/checked/new-design/`; no runtime, config, script, test, or Experiment 05 file changed. Static validation passed: Ruby CSV parsing and completeness checks for both CSV files, required Launcher-callgraph boundary checks, exact requirement counts and uniqueness, `README.md` authority exclusion, affected-path restriction, and `git diff --check`.

No pytest, Ruff, project import, model construction, or runtime experiment was run during phase 0. This is intentional: phase 0 changed only design/evidence records, and the repository requires project-environment checks to run in a confirmed PBS compute allocation.

Phase 0 implementation/evidence commit: `7404d70` (`7404d7057c1672904ea8318921e9beecf15b91c3`). This records-only line intentionally lands one commit later and does not change the phase 0 evidence.

## Phase 1 gate audit

Recorded at `2026-08-30T20:23:42+09:00` against commit `92230b41` and worktree-only phase 1 implementation.

- `PLAN-P1-W01` passed: `Config` now has one current spelling for every phase 0 matrix item, `resolve_config` returns the complete config plus inference provenance, real data resolves to one canonical external safetensors path, and `data_artifact.py` uses an unabridged header recipe, sibling lock, same-directory temporary file, create-no-replace publication, and no run-local binding or digest identity.
- `PLAN-P1-W02` passed: `storage/schema.sql` is byte-for-byte identical to the sole SQL fence in 03-3. Initialization and Launcher connections set `journal_mode=DELETE`, `synchronous=FULL`, and bounded `busy_timeout`.
- `PLAN-P1-W03` passed: `RunPaths` exposes only root `config.yaml`, `control/run.json`, `control/authority.sqlite3`, fixed UUID update/global/genesis layouts, and log/metric/diagnostic roots. No old protocol pathname is exposed.
- `PLAN-P1-W04` passed: the compute initializer resolves or validates real data before staging, constructs the model and in-memory parameter index, samples `run_state.created_at` exactly once inside the initial transaction, inserts all four-table initial rows, publishes genesis weights and `.outer`, validates headers and DDL, persists the tree, and atomically renames the UUID sibling.
- `PLAN-P1-W05` passed: final-root replay rereads the stored config, run record, exact SQLite catalog, existing `created_at`, slots, genesis headers, and real-data header. Concurrent rename has one winner; the loser validates it. Existing incomplete, schema-drifted, symlinked, or explicitly different roots are rejected without overwrite. Shared inferred values, including an automatically generated run ID, defer to the published run.
- `PLAN-P1-W06` passed: production launch builds a blocking compute-initializer PBS job, requires an explicit job ID and success, rereads the final root before any actor, stops on initializer/final-root/Syncer ambiguity, and persists every bootstrap Learner through `planned -> submitting -> submitted|planned|uncertain` in its own slot. No Launcher journal, traversal cursor, submission history, or restart path was added.
- `PLAN-P1-G01` passed: `tests/storage/test_schema.py` executes the authoritative SQL in an empty database, compares the production file to 03-3, verifies exactly four tables and one named partial index, and exercises the principal row checks. The final-root validator also compares the live SQLite catalog SQL against a fresh database built from `schema.sql`.
- `PLAN-P1-G02` passed: `tests/storage/test_run_initializer.py` covers every exposed staging boundary, four failures inside the initial transaction with all-row rollback, result loss after rename, preservation of `created_at`, automatically inferred run-ID replay, concurrent publication, incomplete/different/symlinked/schema-drifted roots, and digest-call rejection.
- `PLAN-P1-G03` passed: `tests/test_config.py`, `tests/storage/test_data_artifact.py`, and `tests/tools/test_launch_independent_run.py` cover the unique snapshot, inference sources, by-run/default and explicit data paths, recipe/structure collision rejection, compute-init ordering, missing initializer ID, uncertain or failed initialization, invalid final root, initial Syncer ambiguity, and real slot persistence.
- `PLAN-P1-G04` passed: an initialized root contains no old protocol metadata, `load_param_index` is removed, the initializer's SHA-256 monkeypatch guard passes, and task-scoped production search finds no hash call or old metadata path in initializer, validator, path, data, or Launcher code.
- `PLAN-P1-G05` passed: config tests assert horizon defaults `25`/`100`, positive-integer validation, independent `2.0` publication/final waits, finite nonnegative versus finite positive constraints, and rejection of the old polling name.

Validation was impact-scoped and ran only on confirmed PBS compute nodes. The combined first pass reached 82 passing tests with one test-expectation failure; after correcting that expectation, the single config test passed. Subsequent changes affected only initializer/final-root and Launcher behavior: 35 focused tests passed, followed by 25 initializer tests after exact live-DDL comparison was added. Ruff lint passed on all phase 1 paths; Ruff formatting was applied and rechecked; `bash -n scripts/miyabi/agent/*.pbs`, exact SQL-fence comparison, repository-scoped obsolete-path/hash searches, and `git diff --check` passed. Raw compute evidence is in `p1-validation-3.log`, `p1-validation-4.log`, `p1-format-apply.log`, `p1-validation-final.log`, and `p1-ddl-validation.log`.

No formal candidate or Experiment 05 run was established. The actor state machines remain intentionally pending for phases 2–6; phase 1 validates only their new initialization and launch boundary.

Phase 1 implementation/evidence commit: `f1644c8` (`f1644c84b3708e03c4260730eea9ab573fc45eb5`). This records-only line intentionally lands one commit later and does not change the phase 1 evidence.

## Phase 2 gate audit

Recorded at `2026-08-30T20:58:52+09:00` against commit `52a9cbf` and worktree-only phase 2 implementation.

- `PLAN-P2-W01` passed: each role object owns one PID-bound independent connection; writable connections require `journal_mode=DELETE`, `synchronous=FULL`, and finite `busy_timeout`, while `AnalysisAuthority` opens SQLite read-only plus `query_only`. Every SELECT helper materializes and closes its cursor before returning. Multi-row operations use the common bounded `BEGIN IMMEDIATE` helper.
- `PLAN-P2-W02` passed: `LearnerAuthority` implements pending-request registration, base-fenced liveness, atomic declaration+first time+progress, atomic publication+loss+first time+progress, and generation/global/current-owner-fenced terminal ack+progress. Declaration and publication response recovery rereads the same contribution and adopts its first committed time.
- `PLAN-P2-W03` passed: `SyncerAuthority` implements acquire/renew/safe takeover, open-phase global CAS, `G=K`-gated preclosing/draining/finalization, participant hard-crash resolution, `AUTH-020` last-report aggregation with `math.fsum`, and the independent unfinished-phase error transition. Closing has no global publication API.
- `PLAN-P2-W04` passed: `CapacityAuthority` stores only the current observation, creates scale-out/PBS-replacement/allocation-local requests with budget and throttle in the same transaction, and fences replacement owners before external process control. `LaunchAuthority` advances or clears only the matching request, revision, state, phase, deadline boundary, and PBS identity; the same conditional interface is the operator path.
- `PLAN-P2-W05` passed: busy before `BEGIN IMMEDIATE`, busy autocommit, busy `COMMIT`, connection loss before commit, commit-response loss, autocommit-response loss, stable constraint conflicts, and corrupt/non-database storage have separate bounded paths. A busy commit retries only `COMMIT`; a delayed leader transaction rechecks its lease guard before commit; no retry loop is unbounded.
- `PLAN-P2-W06` passed: the 4,666-line old Authority was replaced rather than adapted. Schema fingerprint, configuration digest identity, command replay/history, ingestion, selection/publication intent, old membership dataclasses, and legacy initialization APIs are absent from the new access layer. Eight test files owned only by obsolete admission, artifact-policy, command/history, receipt, proposal, and terminal-request objects were removed.
- `PLAN-P2-G01` passed: `phase2/authority-matrix.csv` maps all `AUTH-001`–`AUTH-020` operations, phases, fences, current direct evidence, and the exact later role-integration gate where phase 2 intentionally provides only the access-layer foundation.
- `PLAN-P2-G02` passed: injected faults after either business-row write prove declaration, publication, and launch+budget rollback. Terminal ack is one conditional row update. Closing tests freeze all current participants; finalization atomically persists phase, empty lease, and four fields, while `N=0` rolls back. Error transition uses one conditional statement and result reread.
- `PLAN-P2-G03` passed: old Learner and leader identities cannot perform business writes after their owner/epoch fence changes. A published contribution remains readable after its slot is fenced.
- `PLAN-P2-G04` passed: all five transaction bodies contain only materialized SQL reads, conditional SQL writes, scalar validation, and the `AUTH-020` scalar `math.fsum`/wall-clock calculation. The only explicit sleep is the common no-transaction contention backoff; safetensors I/O, tensor operations, scheduler queries, and process control are absent.
- `PLAN-P2-G05` passed: direct tests cover `open`, `preclosing`, and `draining` error sources; zero versus existing generation and all closing times; immutable `created_at`, leader epoch, capacity fields, global, and slot state; null finalized fields; lease clearing; stale-fence rejection; response-loss reread; and first-writer concurrent error reason.

Impact-scoped validation ran on confirmed PBS compute nodes. Ruff format and lint passed for the Authority and its test owners. The final focused run passed 39 tests covering exact DDL, role connections, Learner operations, retry/fault boundaries, launch/capacity, file-before-SQL publication, leadership, closing, error, and finalization. `bash -n scripts/miyabi/agent/*.pbs`, obsolete-Authority searches, transaction-body boundary inspection, requirement/matrix parsing, and `git diff --check` passed on the control plane. Raw attempts and final evidence are in `p2-validation-1.log` through `p2-validation-7.log`, `p2-format.log`, `p2-validation-final.log`, and `p2-gate-final.log`.

The old runtime actors still import the deleted Authority interface and remain intentionally pending for phases 3–6. No full-suite result is claimed, and no formal candidate or Experiment 05 work has begun.

Phase 2 implementation/evidence commit: `282f373` (`282f3736c4efe27c68d3840c3bb1de4cfb486989`). This records-only line intentionally lands one commit later and does not change the phase 2 evidence.

## Phase 3 gate audit

Recorded at `2026-08-30T21:38:19+09:00` against commit `ed66dbf8` and worktree-only phase 3 implementation.

- `PLAN-P3-W01` passed: the Learner entry point loads only the final run root, resolves placement from explicit input or `PBS_JOBID`, generates one canonical UUIDv4, consumes the pending slot through `LearnerAuthority.register`, and imports the Torch runtime only after registration commits. Admission request/response files, descriptor identity, and response polling are absent from the production path.
- `PLAN-P3-W02` passed: a registered process carries only the slot's stable `resume_cursor` and `completed_local_optimizer_steps`. Startup reads current global, recreates model/data/optimizer state, starts `INNER_TRAINING(G)` with zero base-local progress, and never infers state 2, state 3, post-publication wait, or final wait from an old contribution.
- `PLAN-P3-W03` passed: the Learner has exactly three stable states with relative successful-step query counters, forced cycle-end reads, actual-example-weighted cycle loss, fixed query-free post-publication wait, independent wait-before-read `FINAL_WAIT`, direct replacement, pure direct-successor rebase/predict adapters, and explicit current/direct-successor/jump/K/over-horizon/regression actions.
- `PLAN-P3-W04` passed: parameter structure is built in memory, real data opens the resolved external artifact directly, and tensor readers use only canonical run-relative paths plus in-memory structure. The Learner path contains no run-local data binding, parameter-index file load, dynamic latest/control reader, descriptor, content digest, or hash argument.
- `PLAN-P3-W05` passed: each update uses one fresh UUID path, validates the fsynced safetensors temporary before create-no-replace publication, then commits declaration or publication metadata, immutable time, publication loss, and stable stream progress through the phase 2 short transactions. A file without a committed contribution path remains an unreferenced orphan.
- `PLAN-P3-W06` passed: the Learner produces no cycle receipt, proposal, pointer, receipt acknowledgement, or terminal JSON. Terminal completion observes and acknowledges the selected SQLite slot generation directly.
- `PLAN-P3-G01` passed: `phase3/learner-matrix.csv` maps all `LRN-001`–`LRN-064` rows to direct phase 1–3 evidence or an exact phase 4–7 integration gate. Deferred rows remain `PENDING` in the authoritative requirement index and are not presented as verified.
- `PLAN-P3-G02` passed: the entrypoint, control, adoption, scheduler, tensor, data-cursor, runtime-loader, Authority, and publication owners cover the new entry, all three state cuts, relative polling, cycle loss, independent final wait, direct registration, stable recovery coordinates, pure adapters, and digest-free payload boundaries.
- `PLAN-P3-G03` passed: `phase3/learner-scenarios.csv` classifies all `L01`–`L41` cuts. Every phase-3-direct cut passed; old-owner late write is proven by `test_old_owner_cannot_write_after_replacement_fence`, SQL response loss by registration/declaration recovery tests, and orphan payload by `test_local_payload_before_sql_remains_an_unreferenced_orphan`. Syncer, capacity, closing, or full actor crash cuts are assigned to their exact later gates.
- `PLAN-P3-G04` passed: task-scoped current-source search found no production Learner reachability to admission, proposal, cycle receipt, dynamic control JSON, `load_param_index`, descriptor, or SHA-256. A late CodeGraph audit returned stale dependency edges to removed callers while showing current verbatim source; direct live-source and repository search were therefore used as the authoritative negative evidence.

The user requested one persistent interactive compute allocation for pytest and Ruff and prohibited repeated `qsub` validation. The validation agent acquired `3267352.opbs` on `mg0013` with a one-hour walltime and reused that same live shell for every phase 3 check. The final gate checked Ruff format and lint for all 20 changed Python files and passed all 115 tests from the 11 directly affected owners in 5.54 seconds. Earlier focused passes established the control and liveness corrections without broadening to unrelated tests. Static `bash -n scripts/miyabi/agent/*.pbs`, CSV parsing, repository residual searches, and `git diff --check` passed on the control plane. Raw evidence is in `p3-validation-1.log` through `p3-validation-6.log` and `p3-gate-final.log`.

No full-suite result is claimed because phase 4 must still replace the old Syncer consumers of removed tensor/cursor interfaces. No formal candidate or Experiment 05 run has been established.

Phase 3 implementation/evidence commit: `175a656` (`175a656ab76f8986e36985ea6f3d0bb17eec3c9d`). This records-only line intentionally lands one commit later and does not change the phase 3 evidence.

## Phase 4 gate audit

Recorded at `2026-08-30T22:07:14+09:00` against commit `83294582` and worktree-only phase 4 implementation.

- `PLAN-P4-W01` passed: the Torch-free entry point accepts only the final run root, loads the resolved runtime once, generates one fresh owner UUID, acquires the singleton lease directly, and starts an independent role connection for renewal before importing tensor code. Descriptor, bootstrap-marker, control-heartbeat, and ingestion paths are absent.
- `PLAN-P4-W02` passed: normal collection uses exact-base materialized scans, does not lower pre-quorum, and implements the sole `0.7T`, `T`, then successive `0.2T` plan. The scan at each boundary updates accumulated identities; the max-quorum or first quiet scan is copied directly into one freeze without a second contribution read.
- `PLAN-P4-W03` passed: `SyncerAuthority.list_base_contributions` selects exactly the four normal fields for base `G`, orders by `learner_id`, and never joins slots. Freeze truncates that order at `quorum_max`; there is no persistent selection, eligible set, fairness state, or historical backlog.
- `PLAN-P4-W04` passed: raw weights are exactly `T_i^2/S_i`, normalized by `math.fsum`, and consumed with payloads in deterministic identity order by the streaming reduction. The established outer optimizer receives `theta_G-P_bar`.
- `PLAN-P4-W05` passed: every attempt uses `globals/e{epoch}/{owner}/g{G+1}/{uuid}.safetensors` plus its derived `.outer`, retries a UUID collision without trusting the existing object, publishes both before one phase/leader/base CAS, and checks the fresh fence before publication and before commit. Stable current or candidate artifact failures enter the fenced Authority error operation and never trigger candidate substitution.
- `PLAN-P4-W06` passed: takeover cleanup materializes the current weights and derived sidecar protection set, skips the current and future epochs, traverses only older epoch namespaces without following symlinks, runs before candidate collection and again at each outer boundary, and treats deletion failure as retryable cleanup only.
- `PLAN-P4-G01` passed: `phase4/syncer-matrix.csv` has one unique row for every `SYN-001`–`SYN-051`, with direct evidence or an exact phase 5–8 integration gate. Deferred rows remain `PENDING` in the authoritative requirement index and are not presented as verified.
- `PLAN-P4-G02` passed: the composition, fault-boundary, merge, startup, outer-optimizer, Authority, publication, config, and tensor owners directly cover planned Grace boundaries, control wake-up without extra contribution scans, exact freeze, weighting/order, horizon and sidecar errors, lease races, create-only collisions, and file-before-SQL crash prefixes.
- `PLAN-P4-G03` passed: `phase4/syncer-scenarios.csv` maps all `S01`–`S36`, `D01`–`D20`, and `F01`–`F21`. All phase-4-direct cuts pass; deployment trust boundaries are labeled, and actor-kill, capacity, terminal, offline-cleanup, and formal-experiment cuts point to their exact later gate.
- `PLAN-P4-G04` passed: CodeGraph was consulted before and after the source rewrite. Its dependency index still reported stale callers from the old terminal module, while its verbatim Syncer entry source was current. Direct live-source and task-scoped repository search found no reachable proposal/cycle ingestion, selection batch, publication intent, historical-base staleness, control heartbeat, digest, or parameter-index file path from the normal Syncer.
- `PLAN-P4-G05` and `AUTH-016` passed: direct tests preserve the current weights, derived sidecar, and current epoch; remove only an old-epoch orphan; reclaim a stale writer's late file on a repeated scan; and leave a transient deletion failure for successful retry at the next boundary.

All pytest and Ruff work reused the user-requested persistent allocation `3267352.opbs` on `mg0013`; no second validation job was submitted. The final gate passed Ruff format and lint for all 12 existing changed Python files and all 89 tests from the nine affected owners in 1.82 seconds. Static PBS syntax, CSV uniqueness/coverage, repository residual search, and `git diff --check` passed on the control plane. Raw evidence is in `p4-validation-1.log` through `p4-validation-6.log` and `p4-gate-final.log`.

No full-suite result is claimed because phases 5 and 6 still own replacement of the old capacity and terminal consumers. No formal candidate or Experiment 05 run has been established.

Phase 4 implementation/evidence commit: `7bef261` (`7bef26172443c7acc38175ff797229503187c734`). This records-only line intentionally lands one commit later and does not change the phase 4 evidence.

## Phase 5 gate audit

Recorded at `2026-08-30T23:21:42+09:00` against commit `c4fa199d` and worktree-only phase 5 implementation.

- `PLAN-P5-W01` passed: capacity decisions use only the singleton `run_state` low-capacity streak, observation throttle, desired learner count, cooldown, and cumulative launch budget. No observation-history or operator-file protocol participates in recovery.
- `PLAN-P5-W02` passed: each stream has only the current pending-launch field group on its slot. Capacity and Launch Authority operations enforce request identity, revision, state, source, deadline, phase, budget, and job identity with conditional transactions and business-row recovery.
- `PLAN-P5-W03` passed: scheduler replacement requires both stale owner progress and terminal scheduler evidence. One transaction fences the old owner, creates the request, consumes budget, and advances throttle; committed old contributions remain readable.
- `PLAN-P5-W04` passed: reconciliation persists `submitting` before `qsub`, uses one exact request ID across bounded live and historical scheduler views, preserves incomplete-query uncertainty, normalizes one PBS job identity across Launcher/recovery/Learner registration, and enters `uncertain` or `manual_review` instead of blind resubmission when uniqueness is not proven.
- `PLAN-P5-W05` passed: allocation-local replacement uses direct Authority and process-evidence calls, persists the fence before process control, confirms the old process is absent before one request-tagged spawn, and recovers running/absent/unknown results without any manifest, inbox, receipt, or protocol JSON. Experiment 05 remains unmodified.
- `PLAN-P5-G01` passed: the dynamic-capacity, PBS scheduler, Syncer startup/composition, launch authorization, membership, Learner entry, Launcher, and config owners cover pending states, result loss, budget/cooldown atomicity, dual evidence, fence-first replacement, conflict-safe reconciliation, canonical job identity, and allocation-local recovery.
- `PLAN-P5-G02` passed: `phase5/capacity-scenarios.csv` contains exactly ordered `P01`–`P34` outcomes. Automated cases have direct tests or exact current-source invariants; manual and unsupported cases remain explicit boundaries, and no unavailable or incomplete scheduler view is treated as success or absence.
- `PLAN-P5-G03` passed: the production allocation-local module and owner tests contain no old wrapper protocol JSON, while `git diff --quiet -- do_experiments/full_protocol/experiment05` confirms that the phase 8 harness was not adapted early.

The validation subagent acquired persistent interactive allocation `3268016.opbs` on `mg0005` after the requester clarified that renewal was permitted. The final gate reused the same PTY and passed Ruff format and lint for all 19 changed Python files plus all 131 tests from the nine directly affected owners in 1.97 seconds. Static PBS syntax, ordered CSV and symbol audits, removed-interface searches, Experiment 05 isolation, and `git diff --check` passed on the control plane. Exact environment, commands, the initial formatting-only red result, and the final results are in `p5-validation-2.log`; `p5-validation-1.log` remains partial historical evidence only.

No full-suite result is claimed because phase 6 still owns replacement of the terminal service and operator interfaces. No formal candidate or Experiment 05 work has begun.

Phase 5 implementation/evidence commit: `0fc8d33` (`0fc8d3386774d6bcae6233e8ca4b49125c364dcf`). This records-only line intentionally lands one commit later and does not change the phase 5 evidence.

## Phase 6 gate audit

Recorded at `2026-08-30T23:46:18+09:00` against commit `8f415fcb` and worktree-only phase 6 implementation.

- `PLAN-P6-W01` passed: `run_normal_syncer` remains the sole global-transition path and returns terminal ownership only after observing or committing `K`; `G<K` continues normal quorum/Grace/freeze/merge/publication/CAS work, and both automatic and operator closing reject a lower global.
- `PLAN-P6-W02` passed: the current leader automatically hands `G=K` to `TerminalService`, which creates one generation through `SyncerAuthority.begin_preclosing`. Repetition and unknown results reread that generation. The operator uses normal candidate acquisition with a fresh owner/epoch and cannot bypass a live lease.
- `PLAN-P6-W03` passed: preclosing admits registration only before the early skew boundary, waits throughout the guard, reconciles only existing pending launches, and blocks on durable uncertainty. `begin_draining` rechecks the deadline, horizon, pending set, generation, and leader fence before atomically freezing the exact active/fenced identities and their cursors.
- `PLAN-P6-W04` passed: Learner acknowledgement writes resolution and final cursor directly in one slot statement. Terminal orchestration writes `hard_crash` only after explicit live or historical PBS `finished` evidence; an overdue live or unknown participant stays unresolved. Closing exposes no training, declaration, publication, candidate, merge, or global commit operation.
- `PLAN-P6-W05` passed: finalization performs the sole closing contribution read inside one `BEGIN IMMEDIATE` transaction, selects each terminal identity's maximum-base published loss, excludes identities without a report, computes the unweighted finite mean with `math.fsum`, and atomically writes the four formal metrics, finalized phase, and empty lease. `N=0`, nonfinite report input, and invalid time roll back; the service then enters controlled `error` without changing participants. Obsolete control/request modules are deleted.
- `PLAN-P6-G01` passed: the terminal service, operator, state-machine, startup, Learner, dynamic-capacity, Syncer, config, and merge owners cover the current closing surface, transaction cuts, fences, recovery, and removal boundaries.
- `PLAN-P6-G02` passed: `phase6/terminal-scenarios.csv` contains exact ordered `T01`–`T30` outcomes. Twenty-three have direct runtime evidence and seven are mapped to exact current-source or already-passed ordinary Syncer/publication evidence; no deadline or scheduler ambiguity is presented as a terminal result.
- `PLAN-P6-G03` passed: task-scoped source search finds no terminal candidate, terminal quorum, terminal merge, terminal contribution, closing-path global publication, or terminal protocol JSON in the active closing implementation. The only closing loss read is the bounded `AUTH-020` metadata aggregation and it neither loads payloads nor changes contributions.

The validation subagent reused persistent interactive allocation `3268016.opbs` on `mg0005` for all Phase 6 checks. The final gate passed Ruff format and lint for all 13 changed Python files, all 42 tests from the three final directly changed owners, and all 140 tests from the ten affected owners. Static PBS syntax, ordered scenario parsing, current closing residual searches, Experiment 05 isolation, and `git diff --check` passed on the control plane. Exact commands, environment, intermediate formatting-only results, and final results are in `p6-validation-1.log`.

No full-suite result is claimed because phase 7 still owns analysis, cleanup, validation-suite, and repository-wide legacy removal. Experiment 05 remains unchanged and no formal candidate exists.

Phase 6 implementation/evidence commit: `269db67` (`269db671a3edfd6cba8dbb15fd2e626c94c6f67f`). This records-only line intentionally lands one commit later and does not change the phase 6 evidence.

## Phase 7 gate audit

Recorded at `2026-08-31T00:45:24+09:00` against implementation commit `288de8d3` (`288de8d3e4f5fb9e4551f230e033972a0d059e39`) and the Phase 7 evidence worktree.

- `PLAN-P7-W01` passed: the analysis command accepts only a current run root, projects config/run identity plus all four authority tables, validates every referenced global/outer/contribution artifact, and explicitly rejects old layouts. The formal reader opens only `AnalysisAuthority.read_run_state()`, validates the five finalized fields, and returns them unchanged.
- `PLAN-P7-W02` passed: offline cleanup requires `finalized` or `error`, an empty leader lease, terminal live-or-history evidence for every known Learner job, and complete request-ID searches for unresolved pending launches. It retains the complete SQLite artifact reference set, rejects links and special files, revalidates the frozen plan and file identity, and deletes through non-following directory descriptors. Online failed-leader cleanup remains in the Phase 4 Syncer path; PBS and allocation-local replacement now clean an exact fenced Learner identity only after scheduler or process termination evidence.
- `PLAN-P7-W03` passed: formal metrics are copied only from finalized `run_state`; no contribution query, terminal-identity selection, loss/time recomputation, or summary-tool oracle is reachable. The Phase 7 validation suite owns only affected checks. Experiment 04 and Experiment 05 remained unchanged throughout this phase.
- `PLAN-P7-W04` passed: old descriptor and protocol dataclasses, admission/object-store/artifact-policy/leader-lease modules, scheduler-uncertainty and summary tools, obsolete config fields, dedicated fixtures, tests, and imports were removed rather than wrapped.
- `PLAN-P7-W05` passed: the repository-wide residual audit classifies every match as a current target, non-protocol diagnostic, authoritative or historical record, frozen Experiment 04 baseline, or deferred Experiment 05 input. Exact searches found no reachable old production or active-test path.
- `PLAN-P7-W06` passed: static, unit, integration, website, and mapped `F01`–`F21`/`C01`–`C16` checks were selected by affected behavior. No full suite or unadapted Experiment 05 scenario is claimed as Phase 7 evidence.
- `PLAN-P7-G01` passed: the final create-only gate passed Ruff format and lint, all 221 tests from 21 phase 0–7 affected owners, website lint, website build/reference validation, and all 23 Node tests. There were zero pytest failures, errors, or skips.
- `PLAN-P7-G02` passed: current production, config, script, tool, and active-test searches have no old table, descriptor, protocol JSON, history, run-local binding, persistent parameter index, SHA-256 protocol identity, removed config, or deleted-module reference. Experiment 05 remains the explicit Phase 8 replacement input.
- `PLAN-P7-G03` passed: the exact current root contains `config.yaml`, `control/`, `globals/`, `updates/`, `logs/`, `metrics/`, and `diagnostics/`, with only `run.json` and `authority.sqlite3` under `control/`; diagnostics do not participate in recovery.
- `PLAN-P7-G04` passed and is recorded here before any Experiment 05 change: all Phase 0–7 PLAN work items and gates are closed, the current new-design production contract and required affected tests are complete, and no runtime contract is deferred for Experiment 05 to define retroactively. Phase 8 may now adapt `do_experiments/full_protocol/experiment05/` from this fixed implementation boundary.

The validation subagent reused one persistent interactive allocation, `3268435.opbs` on confirmed compute host `mg0005`, for every Phase 7 pytest, Ruff, reference-generation, and website check. No per-check non-interactive PBS job was submitted. The final gate record is `phase7/validation-suite-final.json`; its raw log and JUnit file sit beside it. After implementation commit `288de8d3`, the same allocation regenerated reference provenance and again passed website lint plus all 23 tests; that post-commit evidence is `p7-post-commit-website.log`.

The ordered scenario map is `phase7/fault-scenarios.csv`; `F13` remains the explicit digest-free trust boundary and every other entry has direct or exact mapped current evidence. The residual classes and static commands are recorded in `phase7/static-audit.md`. Earlier `p7-validation-1.log` through `p7-validation-3.log` and the non-final validation-suite artifact are correction history only; `p7-validation-4.log` and the `*-final` gate supersede them.

Phase 7 implementation commit: `288de8d3` (`288de8d3e4f5fb9e4551f230e033972a0d059e39`). The next action is `PLAN-P8-W01`; no Experiment 05 file has yet changed.

## Phase 8 Experiment 05 adaptation gate

Evidence: `reports/checked/new-design/phase8/config-migration.csv`, `reports/checked/new-design/phase8/static-audit.md`, `reports/checked/new-design/experiment05-gate-final-current.log`, and the focused production-interface tests.

- `EXP05-CFG01` adaptation passed: `experiment.yaml` was rebuilt only from the exact current Experiment 04 YAML. All source leaf fields are individually classified in the Phase 8 CSV as `原值保留`, `映射到新字段`, `按 new-design 删除`, or `场景覆盖`; the only target-only inputs are the explicit external data artifact and the two current Learner polling fields. The validator checks both the source/target field sets and the execution CSV.
- `PLAN-P8-W01` adaptation passed: allocation initialization, bootstrap release, direct Learner registration, allocation-local replacement, direct Syncer takeover/competition, finalization, production formal-reader use, and fenced cleanup now call current production interfaces.
- `PLAN-P8-W02` passed for the active Experiment 05 path: the old run identity, dynamic control JSON, old authority queries, old admission/proposal/receipt/terminal protocols, content-digest evidence, baseline comparison, and summary output were removed. Harness files remain create-only diagnostics under `LOG_ROOT/harness/` and are not recovery inputs.
- `PLAN-P8-W03` pre-candidate checks passed in persistent interactive allocation `3268787.opbs`: the 8-check static validator passed; Ruff format and lint passed for the 12 changed Python files; 43/43 tests passed across the three directly affected owners; and all relevant PBS/Bash syntax checks passed. Earlier expected-red logs are retained; `experiment05-gate-final-current.log` is the accepted evidence.
- `PLAN-P8-W04` static inspection found and corrected two directly affected interface gaps: bootstrap creation moved from private Launcher SQL to `LaunchAuthority.create_bootstrap_launch`, and the finalized production reader now returns `run_id` with the five persisted formal fields. Rank polling now reuses one query-only connection per wait to avoid repeated final-root and SQLite open work. No reproducible Learner, Syncer, merge, terminal, or data-artifact algorithm defect was found before formal execution.
- Experiment 04 remains byte-for-byte unmodified in this worktree. Formal claims remain pending: no `EXP05-S01`–`EXP05-S07` result or `EXP05-A01`–`EXP05-A03` product result is claimed by this gate.

Next action: commit the complete formal candidate `C`, create a clean detached candidate worktree, record control revision `R`, and execute the seven formal scenarios sequentially.

## Phase 8 formal candidate record

Recorded at `2026-08-31T01:26:51+09:00` before the first formal submission.

- Candidate `C`: `84ea5617bd42bb5c2f9a5ab71453728bbd58f7b4` (`Adapt Experiment 05 to current four-table protocol`).
- Immutable checkout: `/work/xg24i002/x10041/fsb_decoupled_diloco-exp05-candidate`; its HEAD equals `C`, the worktree is clean, and HEAD is detached.
- Independent control worktree: `/work/xg24i002/x10041/fsb_decoupled_diloco`; its committed revision after this record is the formal control revision `R`. Run roots, logs, caches, and evidence remain outside the candidate checkout.
- Resolved configuration source: the candidate's `do_experiments/full_protocol/experiment05/experiment.yaml`. The fixed workload is GPT-2/WikiText-2, 8 Learners, 200 inner steps, target global version 25, and normal quorum 4–8. Only the four fault scenarios resolve `sync.quorum_max` to 4.
- Compute environment: Miyabi `regular-g`, one nine-node allocation per scenario, `select=9:mpiprocs=1`, one MPI rank per node, walltime `00:25:00`, actor timeout 1380 seconds, and the control worktree's `.venv/bin/python`.
- External data artifact: `/work/xg24i002/x10041/fsb_decoupled_diloco/.cache/fs_diloco/data/new-design/experiment05/input_ids.safetensors`. The initializer creates or validates it on compute before publishing a run root.
- Expected create-only outputs: `runs/full_protocol/experiment05/<C-short>/<run-id>/`, `logs/experiment05/<C-short>/<run-id>/`, one allocation log, and `reports/checked/new-design/phase8/formal/<timestamp>_e<ID>_<scenario>.json` in the control worktree.
- Submission order is fixed as `normal`, `stagger_4_4`, `stagger_3_3_2`, `learner_failure_simultaneous`, `learner_failure_staggered`, `syncer_failureous`, and `dual_syncer`. The next scenario is submitted only after the preceding task job has ended and its evidence is valid.

`PLAN-P8-W03` is complete at the candidate-preparation boundary. `PLAN-P8-W04`, all seven scenario rows, and the formal product gates remain pending runtime evidence.

Formal control revision `R`: `bf8dc551eca5b553da2d74aa5a08c43ceb0b2c14` (`Record Experiment 05 formal candidate`). This post-commit line is intentionally retained as control-worktree execution evidence and does not alter candidate `C`.

### Invalid attempt on candidate `84ea5617bd42`

Job `3268824.opbs` started `normal` on nine distinct `regular-g` nodes and exited before initialization. `_materialize_scenario_config` imported a superseded create-only publication symbol; `phase8/formal/20260831_012848_e1_normal.json` therefore records `INVALID` and cannot satisfy `EXP05-S01`. No run root, MPI world, or actor process was created. The failed artifact and allocation log are retained, and no later scenario was submitted from this candidate.

The affected boundary is now part of `_check_immutable_publication`, which directly materializes normal and fixed-quorum YAML through the actual allocation-runner function. A new interactive-node gate, replacement candidate `C`, and replacement control revision `R` are required before restarting the seven-scenario sequence from `normal`.

The corrective gate reused one new persistent interactive allocation, `3268836.opbs` on `mg0007`. The actual validator materialization passed all 8 checks, and Ruff format/lint passed for `allocation_runner.py` and `validate.py`; exact commands and output are in `experiment05-candidate2-gate.log`. No pytest was rerun because no production or tested Python behavior changed. The allocation remains reserved only until the replacement candidate is frozen.

### Replacement formal candidate

Replacement candidate `C`: `ebfb7e843d7a187ab9a2b6e6f6699262eefef832` (`Fix Experiment 05 scenario config publication`). Its dedicated checkout `/work/xg24i002/x10041/fsb_decoupled_diloco-exp05-candidate2` is clean, detached, and resolves to that full commit. The exact resolved configuration, compute environment, external data artifact, create-only output layout, and ordered seven-scenario contract recorded above are unchanged. Formal execution restarts from `normal`; no result from candidate `84ea5617bd42` is reusable.

`PLAN-P8-W03` is complete for the replacement candidate. The control commit produced by this record is the replacement formal revision `R`; its full identity is added immediately after the commit without changing candidate `C`.

Replacement formal control revision `R`: `cd7ed101e8744b7e2464f7e21190045ae0d3e954` (`Record replacement Experiment 05 candidate`).

### Valid run with failed product time gate

Candidate `ebfb7e843d7a`, `normal` job `3268860.opbs`, completed as a valid nine-node run with all 25 commits, all 9 actors exiting zero, finalized loss `3.0483722063273335`, report count 8, and no validity error. Its finalized `training_time_seconds=1064.3412990570068` exceeds the inclusive `800.0` limit, so the evidence status is `FAIL` and is not reusable in a final same-candidate seven-scenario set.

The direct hot path executed 8 separate device-to-host loss conversions per optimizer step and wrote/fsynced one non-authoritative shared JSONL record per optimizer step. Those operations are neither formal metrics nor recovery inputs. The owner contract in `01-learner.md` and Phase 8 plan now require one batched device-to-host loss materialization and state-boundary telemetry only. Formal submission stops here until the production Learner, its existing test owner, affected validation, `PLAN-P7-G04`, and a new immutable candidate are complete.

### Learner performance correction gate

`LearnerLoop._train_one_step` now collects the complete gradient-accumulation loss vector on the training device, performs one batched host materialization, and rejects any non-scalar, non-finite, or negative loss before gradient clipping, optimizer/scheduler mutation, counters, liveness persistence, or loss accounting. The non-authoritative per-optimizer-step shared-filesystem telemetry event and its gradient-norm host conversion were removed; state and business-boundary telemetry remain unchanged.

The existing Learner test owner directly covers the one-transfer success boundary and the non-finite/negative rejection boundary. Persistent interactive allocation `3269128.opbs` on `mg0041` passed Ruff format/lint for both changed Python files and all 20 tests in `tests/runtime/test_learner_control.py`; exact commands and results are in `experiment05-performance-fix-gate-1.log`. This is the smallest affected set because only the Learner local optimizer-step boundary changed. `PLAN-P3-G02` and `PLAN-P7-G04` are re-satisfied for the corrected current contract. Experiment 04 and all formal workload, configuration, scenario-order, and product-gate values remain unchanged. A new immutable candidate is required before formal execution restarts from `normal`.

### Second replacement formal candidate

Replacement candidate `C`: `fe3ad0d04747b69d151595bec5f0f84b4f1ff3d0` (`Optimize Learner training hot path`). Its dedicated checkout `/work/xg24i002/x10041/fsb_decoupled_diloco-exp05-candidate3` is clean, detached, and resolves to that full commit. The exact `EXP05-CFG01` resolved configuration, nine-node `regular-g` environment, external data artifact, create-only output layout, formal thresholds, and ordered seven-scenario contract recorded above are unchanged. Formal execution restarts from `normal`; no result from candidates `84ea5617bd42` or `ebfb7e843d7a` is reusable.

`PLAN-P8-W03` is complete for this replacement candidate. The control commit produced by this record is the new formal revision `R`; its full identity is added immediately after the commit without changing candidate `C`.

Second replacement formal control revision `R`: `ad7e3e455944f1f15867693fe8cf14e7ed9a37bb` (`Record optimized Experiment 05 candidate`).

### Second valid run with failed product time gate

Candidate `fe3ad0d04747`, `normal` job `3269289.opbs`, again completed a valid nine-node run with all 25 commits, all 9 actors exiting zero, finalized loss `3.0477758527079164`, report count 8, and no validity error. Its finalized `training_time_seconds=959.431883096695` improves by `104.9094159603118` seconds over candidate `ebfb7e843d7a` but still exceeds the inclusive `800.0` limit. No later scenario was submitted.

Persistent interactive allocation `3269379.opbs` on `mg0033` measured the exact GPT-2/WikiText-2 step after warmup. Forward/backward consumed `173.880` of `180.365` ms in the synchronized component breakdown; data read, H2D, batched loss validation, clipping, AdamW, scheduler, and zeroing together were not the remaining bottleneck. `use_cache=False` reduced eager median step time from `176.712` to `164.779` ms, while `use_cache=False` plus the existing compiled model path reduced it to `91.695`–`92.957` ms. Fused AdamW added no material benefit. Exact commands, environment, and A/B/A results are in `experiment05-performance-diagnostic-candidate3.log`.

The owner contract and plan now define `LRN-065`: training forward disables the unused generation cache, and `model.compile=true` uses the same pre-index model-loader path across initializer, Learner, and Syncer. Experiment 05 records this as one target-only execution field; all Experiment 04 source workload values, fault scenarios, thresholds, and semantic training values remain unchanged. Formal execution remains stopped until implementation, focused compiled-wrapper/parameter-schema tests, `PLAN-P7-G04`, and a new immutable candidate are complete.

### Compiled Learner correction gate

`LearnerLoop._train_one_step` now passes `use_cache=False` on every training forward. `load_causal_lm` constructs either supported model kind first and then applies the single configured compile decision before returning, so initializer, Learner, and Syncer derive their parameter index from the same wrapper boundary. No training or artifact operation has a second post-index compile path.

Persistent interactive allocation `3269379.opbs` on `mg0033` passed Ruff format/lint for the six affected Python files, all 30 tests in the three existing owners, and all eight Experiment 05 static-validator checks. The exact GPT-2 GPU boundary built the compiled wrapper before its 148-entry `_orig_mod.*` parameter index, performed an exact flatten/load/flatten roundtrip, completed cache-free forward/backward with finite loss, released the model, and reproduced the identical schema from a second loader. `experiment05-compiled-correction-gate-2.log` is the accepted gate; gate 1 is retained because it led to correcting the synthetic loader branch so its compiled-schema test exercised the wrapper it named.

`LRN-065`, `PLAN-P3-G02`, `PLAN-P7-G04`, and `EXP05-CFG01` are re-satisfied. The implementation revision is `bc6804272a47087a7bb4f775180c858d5e93b4d9`; generated reference provenance and `site.ts` now name that real source revision. The final reference generation, website lint, build, and all 23 rendered HTML tests passed in the same allocation; exact evidence is `experiment05-compiled-reference-gate-final.log`. No formal scenario has been submitted from the correction. The remaining `PLAN-P8-W03` step is to commit these generated records and create the clean detached candidate checkout.

### Compiled replacement formal candidate

Replacement candidate `C`: `09cea6bad20e6b644f20e232ab34f37d49e96285` (`Record compiled model reference provenance`). Its dedicated checkout `/work/xg24i002/x10041/fsb_decoupled_diloco-exp05-candidate4` is clean, detached, and resolves to that full commit. Its implementation provenance is `bc6804272a47087a7bb4f775180c858d5e93b4d9`.

The previously recorded nine-node `regular-g` environment, external data artifact, create-only output layout, inclusive loss/time thresholds, and ordered seven-scenario contract remain unchanged. The resolved configuration differs from candidate 3 only by `model.compile=true`; `use_cache=False` is the corrected training execution contract, not a workload field. Formal execution restarts from `normal`; no result from candidates 1–3 is reusable.

`PLAN-P8-W03` is complete for this replacement candidate. The control commit produced by this record is the compiled replacement formal revision `R`; its full identity is added immediately after the commit without changing candidate `C`.

Compiled replacement formal control revision `R`: `000ce47da8ae0a3327db500ccd0ac24ea39beb8e` (`Record compiled Experiment 05 candidate`).

### User-adjusted product bounds and optimization-attempt policy

At `2026-08-31T03:19:31+09:00`, the requester superseded the current Experiment 05 product bounds with strict `training_time_seconds < 1200.0` and `final_mean_loss < 3.15`. The same shared training path already has at least three distinct measured optimization attempts: batched host loss plus removal of per-step shared I/O, cache-free forward, and pre-index compilation; fused AdamW was also measured and rejected because it had no material benefit. Candidate 4 `normal` job `3269503.opbs` and `stagger_4_4` job `3269544.opbs` were valid and passed even the former stricter gates, with `(591.1885907649994 s, 3.04127809037939)` and `(612.4394912719727 s, 3.033933151011764)` respectively. They are retained as performance evidence but cannot form a current same-candidate seven-scenario set because the canonical gate names and strict bounds changed afterward.

Candidate 4 `stagger_3_3_2` job `3269605.opbs` had just entered execution when the product contract changed. It was canceled before run initialization completed; PBS history reports `Exit_status=271` and `resources_used.walltime=00:00:37`, and no formal evidence JSON was published. Its partial run/log roots are retained as canceled-attempt evidence. No later scenario was submitted.

The current operational rule counts distinct evidence-backed interventions on the shared training path, not unchanged random reruns. After at least three such attempts, a loss-qualified result below 1200 seconds permits the seven-scenario sequence to proceed. If a later scenario remains at or above 1200 seconds, optimization may continue to five attempts; after five unsuccessful attempts, the shortest valid result with loss below 3.15 is retained as a requester-accepted time limitation and execution proceeds. Speed work may not change the semantic workload or accept loss at or above 3.15.

Persistent interactive allocation `3269633.opbs` on `mg0018` passed Ruff format/lint for `scenarios.py`, `evidence.py`, and `validate.py`; all eight validator checks including `strict_product_formula`; direct next-representable-value, exact-boundary, and NaN rejection proofs; and current-gate evaluation of both completed candidate 4 metric pairs. Exact evidence is `experiment05-threshold-gate.log`; no pytest was rerun because no production or existing test-owner behavior changed. `PLAN-P8-W03` remains pending only until these changes are committed and a new clean immutable candidate is frozen. Formal execution then restarts from `normal`; candidate 4 results are not reused as final current-contract scenario evidence.

### Strict-bound replacement formal candidate

Replacement candidate `C`: `0dbeb734172089a85b7c9ac83b6fcaf11970816c` (`Adopt strict Experiment 05 product bounds`). Its dedicated checkout `/work/xg24i002/x10041/fsb_decoupled_diloco-exp05-candidate5` is clean, detached, and resolves to that full commit. Its production implementation and website source provenance remain `bc6804272a47087a7bb4f775180c858d5e93b4d9`; this replacement changes only Experiment 05 acceptance code, current documentation, and retained execution evidence.

The nine-node `regular-g` environment, `00:25:00` allocation walltime, external data artifact, create-only output layout, workload, seven scenario definitions/order, and model execution path are unchanged. The current evidence keys are uniquely `finite_training_time_below_1200` and `finite_final_mean_loss_below_3_15`. Formal execution restarts from `normal`; no candidate 1–4 result is reused for the final seven-scenario set.

`PLAN-P8-W03` is complete for candidate 5. The control commit produced by this record is the strict-bound formal revision `R`; its full identity is added immediately after the commit without changing candidate `C`.

Strict-bound formal control revision `R`: `24418c52a7fbad3f2c9b055d3bf93cf1185b41e1` (`Record strict-bound Experiment 05 candidate`).

## Phase 8 strict-bound formal result

Recorded at `2026-08-31T05:04:09+09:00` for candidate `0dbeb734172089a85b7c9ac83b6fcaf11970816c`. All seven ordered scenarios used the same detached clean candidate checkout, the same resolved `EXP05-CFG01` workload, and the production query-only finalized-run reader. Every evidence document reports `validity.valid=true`, `product_pass=true`, global version 25, 25 committed selections, eight final reports, no diagnostic error, and strict `training_time_seconds < 1200.0` plus `final_mean_loss < 3.15` gates.

| ID | Scenario | PBS job | Training time (s) | Final mean loss | Actors started/exited | Result |
| --- | --- | --- | ---: | ---: | ---: | --- |
| `EXP05-S01` | `normal` | `3269643.opbs` | 601.195314 | 3.045126502 | 9/9 | PASS |
| `EXP05-S02` | `stagger_4_4` | `3269666.opbs` | 606.504575 | 3.036486922 | 9/9 | PASS |
| `EXP05-S03` | `stagger_3_3_2` | `3269686.opbs` | 646.578360 | 3.045311911 | 9/9 | PASS |
| `EXP05-S04` | `learner_failure_simultaneous` | `3269726.opbs` | 593.718101 | 3.042965219 | 10/10 | PASS |
| `EXP05-S05` | `learner_failure_staggered` | `3269783.opbs` | 613.772243 | 3.041640054 | 10/10 | PASS |
| `EXP05-S06` | `syncer_failureous` | `3269816.opbs` | 623.739214 | 3.072931517 | 10/10 | PASS |
| `EXP05-S07` | `dual_syncer` | `3269828.opbs` | 606.524026 | 3.046813369 | 10/10 | PASS |

The slowest accepted scenario is `stagger_3_3_2` at 646.578360 seconds, leaving 553.421640 seconds of strict time-gate margin. The highest accepted loss is `syncer_failureous` at 3.072931517, leaving 0.077068483 of strict loss-gate margin. No five-attempt time limitation was needed. The shared path had already completed three distinct optimization attempts before this sequence: batched loss materialization with removal of per-step shared-filesystem telemetry, cache-free training forward, and pre-index model compilation. Fused AdamW was measured as a fourth negative experiment and was not adopted.

The seven formal PBS jobs reached terminal state with zero exit status. The threshold-validation interactive allocation `3269633.opbs` also exited zero. Obsolete candidate-4 job `3269605.opbs` remains recorded as a canceled 37-second attempt with exit status 271 and no formal JSON. A final scheduler query reported no unfinished task job. Exact scenario evidence and the final audit are under `phase8/formal/` and `phase8/experiment05-final.md`.

After the package moved to `plans/DONE/new-design/` and `reports/checked/new-design/`, validation subagent allocation `3269848.opbs` on `mg0022` reused one interactive node for the complete relocation gate. Ruff format and lint passed for the two path-owning Python files, all five schema tests passed, and the Experiment 05 validator passed 8/8 checks including `strict_product_formula`. The subagent exited the allocation immediately afterward; PBS history reports terminal `F`, exit status 0, and 55 seconds walltime. Exact output is `phase8/final-relocation-gate.log`.
