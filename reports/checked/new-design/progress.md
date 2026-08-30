# new-design progress record

## 2026-08-30T19:39:41+09:00 — Input boundary initialized (`b6681c4`)

- Created task branch `work/new-design` from clean starting commit `b6681c4`.
- Recorded the non-authoritative/excluded status of the package `README.md`, the exact seven authoritative members, contract ownership, reading order, execution plan, environment, deliverables, validation plan, experiment plan, and completion gates in `execution.md`.
- No runtime source or Experiment 05 file has been modified.
- Next action: finish the mandatory authority-member reading order and complete `PLAN-P0-W01` by indexing every stable ID from its owning document.

## 2026-08-30T19:48:39+09:00 — Phase 0 complete (`b6681c4`, worktree-only evidence)

- Completed the mandatory reading order for all seven authoritative members without treating the package `README.md` as an authority source.
- Indexed 461 stable requirement, scenario, plan, and Experiment 05 IDs with their owning source line and title.
- Used CodeGraph and live source to refresh the 03-2 migration audit. The current code still matches the documented migration baseline; no design adjustment was required.
- Added the 27-row configuration migration/test matrix, the current-to-target Launcher call graph, and the exact affected-scope index.
- Passed `PLAN-P0-W01`–`PLAN-P0-W05` and `PLAN-P0-G01`–`PLAN-P0-G03` using static evidence. Runtime behavior and Experiment 05 remain unchanged.
- Next action: begin `PLAN-P1-W01` with the configuration surface and digest-free data resolver, then proceed through phase 1 in work-item order.
- Phase 0 implementation/evidence commit: `7404d70` (`7404d7057c1672904ea8318921e9beecf15b91c3`).

## 2026-08-30T20:23:42+09:00 — Phase 1 complete (`92230b41`, worktree-only implementation)

- Replaced the old config surface, digest-addressed data cache/binding, 32-table schema, legacy run paths, descriptor/marker initializer, and login-side initialization flow with the current phase 1 design.
- Added compute-side genesis creation, exact four-table initial state, immutable `created_at`, full final-root reread, concurrent rename recovery, and a blocking initializer PBS entry.
- Moved bootstrap submission facts into `learner_slots`; Launcher keeps only in-process traversal state and intentionally has no restart/resume protocol.
- Passed the phase 1 schema, data, config, initializer, parameter-index, Launcher, Ruff, PBS syntax, obsolete-path/hash search, and static repository checks described in `execution.md`.
- No authoritative-input adjustment was needed. No phase 2 role transaction or Experiment 05 path was started early.
- Next action: implement `PLAN-P2-W01` role-specific SQLite connection and retry foundations, then proceed through the phase 2 transaction gates.

## 2026-08-30T20:26:40+09:00 — Phase 1 evidence committed (`f1644c8`)

- Recorded the phase 1 implementation and evidence in commit `f1644c8`.
- This record update changes no runtime, test, configuration, script, or Experiment 05 behavior.
- Next action: implement `PLAN-P2-W01` role-specific SQLite connection and retry foundations, then proceed through the phase 2 transaction gates.

## 2026-08-30T20:58:52+09:00 — Phase 2 complete (`52a9cbf`, worktree-only implementation)

- Replaced the legacy history/replay/ingestion Authority with role-scoped four-table connections and conditional operations for Learner, Syncer, capacity, launch, operator, allocation-local, and query-only analysis responsibilities.
- Added all-or-none Learner, launch, closing, error, and finalization transactions plus bounded busy, connection-loss, and unknown-result recovery.
- Removed eight obsolete test owners and rewrote the existing Authority owners around the current four-table contracts.
- Passed Ruff and 39 focused tests on a confirmed PBS compute node, plus the phase 2 static residual and transaction-boundary checks recorded in `execution.md`.
- No phase 3 actor call path or Experiment 05 file was modified early.
- Next action: implement `PLAN-P3-W01` by replacing Learner admission/descriptor startup with final-root loading and direct fresh-identity slot registration.

## 2026-08-30T21:02:17+09:00 — Phase 2 evidence committed (`282f373`)

- Recorded the phase 2 implementation and evidence in commit `282f373`.
- This record update changes no runtime, test, configuration, script, or Experiment 05 behavior.
- Next action: implement `PLAN-P3-W01` by replacing Learner admission/descriptor startup with final-root loading and direct fresh-identity slot registration.

## 2026-08-30T21:38:19+09:00 — Phase 3 complete (`ed66dbf8`, worktree-only implementation)

- Replaced the legacy Learner admission/descriptor/control-file flow with final-root loading, fresh direct slot registration, and one three-state SQLite-authoritative runtime.
- Replaced digest-bound data cursors and tensor codecs with stream-indexed cursors, in-memory parameter structure, canonical path/structure validation, and fresh UUID create-no-replace update publication.
- Implemented relative successful-step polling, actual-example-weighted cycle loss, fixed post-publication wait, independent `FINAL_WAIT`, direct replacement, pure rebase/predict adapters, stable-coordinate-only recovery, low-frequency liveness, and direct SQLite terminal acknowledgement.
- Mapped every Learner requirement and `L01`–`L41` scenario to direct evidence or an exact later integration gate; deferred control-plane and actor-crash assertions remain pending.
- Reused the single persistent interactive allocation `3267352.opbs` exactly as requested. Ruff passed on 20 changed Python files and all 115 tests from the 11 affected owners passed; PBS syntax, residual searches, CSV parsing, and diff checks also passed.
- No authoritative-input adjustment was needed. Phase 4 intentionally owns replacement of the remaining old Syncer consumers.
- Next action: implement `PLAN-P4-W01` by replacing Syncer descriptor/ingestion startup with final-root loading and direct lease acquisition.

## 2026-08-30T21:41:54+09:00 — Phase 3 evidence committed (`175a656`)

- Recorded the phase 3 implementation and evidence in commit `175a656`.
- This record update changes no runtime, test, configuration, script, or Experiment 05 behavior.
- Next action: implement `PLAN-P4-W01` by replacing Syncer descriptor/ingestion startup with final-root loading and direct lease acquisition.

## 2026-08-30T22:07:14+09:00 — Phase 4 complete (`83294582`, worktree-only implementation)

- Replaced the descriptor/ingestion Syncer startup with final-root loading, one fresh directly acquired owner, and an independent lease-renewal connection.
- Replaced persistent selection and short-interval collection with exact-base materialized scans, precise staged Grace, accumulated declaration identities, one triggering-scan freeze, and sorted bounded candidates.
- Replaced token/staleness weighting with exact `T_i^2/S_i`, deterministic streaming reduction, normal outer optimization, fresh UUID file pairs, and one fenced `G -> G+1` CAS.
- Added controlled over-horizon/current-artifact/candidate-artifact error handling, UUID collision retry, and online failed-epoch cleanup before business work and at every later outer-loop boundary.
- Mapped all 51 Syncer requirements and all 77 related Syncer/database/artifact scenarios to direct evidence, explicit trust boundaries, or exact later integration gates.
- Reused only allocation `3267352.opbs` as requested. The final gate passed Ruff on 12 changed Python files and all 89 tests from the nine affected owners; PBS syntax, CSV coverage, residual searches, and diff checks passed.
- No authoritative-input adjustment was needed. Phase 5 owns capacity, scheduler, and allocation-local replacement; phase 6 owns the post-K closing flow.
- Next action: implement `PLAN-P5-W01` by replacing observation-history capacity recovery with the singleton `run_state` counters and throttles.

## 2026-08-30T22:11:30+09:00 — Phase 4 evidence committed (`7bef261`)

- Recorded the phase 4 implementation and evidence in commit `7bef261`.
- This record update changes no runtime, test, configuration, script, or Experiment 05 behavior.
- Next action: implement `PLAN-P5-W01` by replacing observation-history capacity recovery with the singleton `run_state` counters and throttles.

## 2026-08-30T23:01:24+09:00 — Phase 5 implementation assembled; gate pending (`c4fa199d`, worktree-only)

- Replaced observation/history/operator-file capacity recovery with singleton streak/throttle/budget state and one pending request per slot.
- Reworked PBS recovery around exact request-ID searches across live and historical views, explicit scan completeness, `submitting` before `qsub`, one normalized job identity shared by Launcher/recovery/allocation/Learner registration, clock-skew deadline guards, conflict-safe reconciliation, and no blind duplicate submission.
- Added atomic stale-plus-terminal replacement, already-fenced retry after an unregistered terminal job, direct allocation-local fence/stop/spawn recovery, and Syncer ownership of the due capacity pass.
- Added ordered `P01`–`P34` evidence mapping and completed the discovered phase 5 config deletions as `CFG-028`–`CFG-034`. Experiment 05 remains untouched.
- Current static checks pass and are recorded in `phase5/static-audit.md`. Earlier partial compute evidence does not cover the latest implementation.
- Allocation `3267352.opbs` ended normally at its one-hour walltime and session `43993` is closed. In accordance with the instruction not to repeat `qsub` for testing, no second allocation or login-host Ruff/pytest run was attempted.
- Next action: run the latest 19-file Ruff scope and affected Phase 5 pytest owners only if a suitable already-running compute session becomes available or the requester changes the allocation constraint; do not start phase 6 or mark Phase 5 requirements `PASS` before that gate.

## 2026-08-30T23:21:42+09:00 — Phase 5 complete (`c4fa199d`, worktree-only implementation)

- The requester clarified that the testing subagent may renew a persistent interactive allocation when its walltime is nearly exhausted, while continuing to prohibit per-check non-interactive PBS submissions.
- Allocation `3268016.opbs` on `mg0005` retained one interactive shell for the complete gate. The first pass found only two Ruff formatting differences; lint and all 131 focused tests already passed.
- After the main-agent-directed mechanical format, the same allocation passed Ruff format and lint for all 19 changed Python files and all 131 tests from the nine affected owners. Static PBS syntax, CSV coverage, residual searches, Experiment 05 isolation, and `git diff --check` also pass.
- `P01`–`P34` now have deterministic implemented, manual, or explicit deployment-boundary outcomes in `phase5/capacity-scenarios.csv`; no scheduler uncertainty is converted into fabricated success.
- No authoritative-input adjustment was needed, and Experiment 05 remains untouched. Next action: commit the coherent Phase 5 implementation and evidence, then begin `PLAN-P6-W01`.

## 2026-08-30T23:25:06+09:00 — Phase 5 evidence committed (`0fc8d33`)

- Recorded the Phase 5 implementation and evidence in commit `0fc8d33`.
- This record update changes no runtime, test, configuration, script, or Experiment 05 behavior.
- Next action: implement `PLAN-P6-W01` through the existing normal Syncer transition, then replace the terminal service and operator interfaces in work-item order.

## 2026-08-30T23:46:18+09:00 — Phase 6 complete (`8f415fcb`, worktree-only implementation)

- Kept every global transition on the ordinary Syncer quorum/Grace/freeze/merge/publication/CAS path and added an automatic same-leader handoff only after `G==K`.
- Replaced terminal closing and the operator tool with the four-table leader/generation-fenced flow: one preclosing generation, guarded registration and pending reconciliation, atomic participant freeze, direct slot ack or scheduler-proven hard crash, and transactional formal metrics.
- Deleted the obsolete control and terminal-request modules plus their request/drain/ack JSON paths. The active closing path has no terminal candidate, quorum, merge, contribution type, global write, payload load, or summary script.
- Added exact `T01`–`T30` evidence mapping and direct coverage for preclosing/ack response loss, draining/finalization rollback, registered pending participants, deadline safety, unweighted last-report aggregation, report exclusion, invalid metrics, takeover, and terminal idempotence.
- Reused interactive allocation `3268016.opbs`. The final gate passed Ruff on 13 changed Python files, 42 directly affected tests, and all 140 tests from the ten affected owners; static checks also passed.
- Experiment 05 remains untouched. Next action: commit the coherent Phase 6 implementation and evidence, then begin `PLAN-P7-W01` with the query-only analysis reader.

## 2026-08-30T23:49:23+09:00 — Phase 6 evidence committed (`269db67`)

- Recorded the Phase 6 implementation and evidence in commit `269db67`.
- This record update changes no runtime, test, configuration, script, or Experiment 05 behavior.
- Next action: replace the analysis and cleanup readers under `PLAN-P7-W01`–`PLAN-P7-W05` before running the repository-wide phase 7 gate.

## 2026-08-31T00:45:24+09:00 — Phase 7 complete (`288de8d3`)

- Replaced legacy analysis and cleanup with current-root, four-table implementations; the formal reader copies only finalized `run_state` metrics and offline cleanup requires terminal quiescence plus a complete retain set.
- Added fenced-Learner online cleanup to both PBS capacity and allocation-local replacement after explicit process-termination evidence, preserving every published contribution.
- Deleted superseded descriptor, protocol, storage-policy, object-store, uncertainty-resolution, summary-tool, fixture, test, and configuration surfaces without compatibility paths.
- Completed ordered `F01`–`F21` and `C01`–`C16` evidence mapping plus repository-wide residual classification. Experiment 04 and Experiment 05 remained unchanged.
- Reused only persistent interactive allocation `3268435.opbs`. The final gate passed Ruff, all 221 affected Python tests, website lint/build/reference validation, and all 23 Node tests; the post-commit website regeneration and checks also passed in the same allocation.
- `PLAN-P7-G04` is recorded in `execution.md` before any Experiment 05 modification. Next action: begin `PLAN-P8-W01` from committed implementation `288de8d3`.

## 2026-08-31T01:22:00+09:00 — Phase 8 Experiment 05 adaptation gate complete

- Rebuilt Experiment 05 from the exact Experiment 04 workload and recorded a complete source-field classification in `phase8/config-migration.csv`.
- Replaced every active old Experiment 05 control path with current initializer, four-table authority, direct actor, allocation-local replacement, direct leader lease, cleanup, and finalized-reader interfaces.
- Removed the old baseline, summary, parallel authority query, content-digest evidence, run-control JSON, and compatibility paths from Experiment 05.
- Added the public bootstrap request operation to `LaunchAuthority`, migrated the independent Launcher to that interface, and included `run_id` in the production finalized reader.
- Reused only persistent interactive allocation `3268787.opbs` for pytest and Ruff. The accepted gate passed 8 static checks, Ruff format/lint on 12 files, 43 focused tests, and PBS/Bash syntax.
- No formal scenario has run yet. Next action: commit candidate `C`, record control revision `R`, and run `EXP05-S01` through `EXP05-S07` sequentially from one detached checkout.

## 2026-08-31T01:26:51+09:00 — Experiment 05 formal candidate prepared

- Committed candidate `C` as `84ea5617bd42bb5c2f9a5ab71453728bbd58f7b4` and created the clean detached checkout `/work/xg24i002/x10041/fsb_decoupled_diloco-exp05-candidate`.
- Recorded the exact configuration, nine-node `regular-g` environment, external data artifact, output roots, and seven-scenario order in `execution.md` before the first submission.
- `PLAN-P8-W03` is complete. Formal scenario and product-gate rows remain pending; no formal job has been submitted yet.
- The committed control revision before formal submission is `bf8dc551eca5b553da2d74aa5a08c43ceb0b2c14`; candidate `C` remains unchanged.

## 2026-08-31T01:31:36+09:00 — First formal candidate rejected

- `normal` attempt `3268824.opbs` was INVALID before initialization because scenario-config materialization imported a removed publication name.
- Retained the immutable failure evidence and allocation log; no other scenario was submitted from candidate `84ea5617bd42`.
- Corrected the call to the current create-only API and extended the validator to execute this boundary. `PLAN-P8-W03` is pending a replacement interactive-node gate and immutable candidate.
- The replacement gate then passed the actual materialization check and Ruff in persistent interactive allocation `3268836.opbs`; candidate commit and detached checkout are the remaining `PLAN-P8-W03` steps.

## 2026-08-31T01:35:00+09:00 — Replacement formal candidate prepared

- Committed corrected candidate `ebfb7e843d7a187ab9a2b6e6f6699262eefef832` and created clean detached checkout `/work/xg24i002/x10041/fsb_decoupled_diloco-exp05-candidate2`.
- `PLAN-P8-W03` is complete again. The seven formal scenarios restart from `normal`; no candidate-1 result is eligible for reuse.
- Replacement control revision before the restart is `cd7ed101e8744b7e2464f7e21190045ae0d3e954`.

## 2026-08-31T01:59:00+09:00 — Normal scenario exposed production performance failure

- Candidate `ebfb7e843d7a` completed a fully valid `normal` run: 25/25 commits, final loss `3.0483722063273335`, 8 reports, and all validity conditions passed.
- Persisted training time was `1064.3412990570068` seconds, above the required `800.0`; the run is retained as FAIL and no later scenario was submitted.
- Updated the Learner owner contract and implementation plan before code changes: aggregate micro-batch loss diagnostics into one device-to-host transfer per optimizer step and remove fsynced per-step shared telemetry. Next action is the focused production correction and interactive-node validation.

## 2026-08-31T02:04:10+09:00 — Learner performance correction gate passed

- Corrected the production optimizer-step hot path without changing the Experiment 05 workload or thresholds: one batched host loss materialization replaces eight transfers, and non-authoritative per-step shared-filesystem telemetry is gone.
- Persistent interactive allocation `3269128.opbs` on `mg0041` passed Ruff format/lint for the two affected Python files and all 20 tests in the existing Learner control owner.
- `LRN-063`, the corresponding Phase 3 affected gate, and `PLAN-P7-G04` are re-satisfied. Next action is to freeze a new immutable candidate and restart formal execution from `normal`.

## 2026-08-31T02:09:53+09:00 — Second replacement candidate prepared

- Committed candidate `fe3ad0d04747b69d151595bec5f0f84b4f1ff3d0` and created clean detached checkout `/work/xg24i002/x10041/fsb_decoupled_diloco-exp05-candidate3`.
- `PLAN-P8-W03` is complete for the corrected production candidate. Formal execution restarts from `normal` with unchanged configuration, workload, thresholds, environment, and seven-scenario order.
- Second replacement control revision before the restart is `ad7e3e455944f1f15867693fe8cf14e7ed9a37bb`.

## 2026-08-31T02:29:20+09:00 — Candidate 3 isolated the remaining compute bottleneck

- Candidate `fe3ad0d04747` completed another fully valid `normal` run, but persisted `training_time_seconds=959.431883096695`; the run is FAIL and no later scenario was submitted.
- Persistent interactive allocation `3269379.opbs` measured forward/backward as approximately 96% of optimizer-step time. Batched loss handling improved formal time by about 9.85%, but the remaining data, transfer, clipping, optimizer, and scheduler costs cannot close the gate.
- Updated the owner contract and plan before the next code change: training forward explicitly disables the unused generation cache, and Experiment 05 selects the existing consistent pre-index compiled model path. The only new target-only execution field is `model.compile=true`; semantic workload and thresholds remain fixed.

## 2026-08-31T02:44:35+09:00 — Compiled Learner correction gate passed

- Implemented `LRN-065`: every training forward disables generation cache, and every model kind reaches the same configured pre-index compile boundary.
- Reused only persistent interactive allocation `3269379.opbs`. The accepted gate passed Ruff, all 30 directly affected tests, all eight Experiment 05 validator checks, and an exact GPT-2 compiled GPU schema/roundtrip/forward-backward/reload boundary.
- `LRN-065`, the directly affected Phase 3 gate, `PLAN-P7-G04`, and `EXP05-CFG01` are re-satisfied. Implementation commit `bc6804272a47087a7bb4f775180c858d5e93b4d9` supplied truthful reference provenance; regeneration, lint, build, and all 23 rendered HTML tests then passed in the same allocation. The formal rerun remains pending the generated-record commit and a clean immutable candidate checkout.

## 2026-08-31T02:49:23+09:00 — Compiled replacement candidate prepared

- Committed complete candidate `09cea6bad20e6b644f20e232ab34f37d49e96285` and created clean detached checkout `/work/xg24i002/x10041/fsb_decoupled_diloco-exp05-candidate4`.
- `PLAN-P8-W03` is complete. Formal execution restarts from `normal` with `model.compile=true`, cache-free training forward, and otherwise unchanged workload, thresholds, environment, and seven-scenario order.

## 2026-08-31T03:19:31+09:00 — Product bounds superseded by requester

- Candidate 4 produced valid passing `normal` and `stagger_4_4` results at 591.189 and 612.439 seconds, with losses 3.04128 and 3.03393. These remain performance evidence only because the current gate contract then changed.
- Replaced the active bounds with strict `training_time_seconds < 1200.0` and `final_mean_loss < 3.15`. The shared training path already has at least three measured optimization attempts; fused AdamW is retained as a measured negative result rather than adopted at the expense of loss or complexity.
- Canceled candidate 4 `stagger_3_3_2` job `3269605.opbs` after 37 seconds when it became obsolete; it published no formal evidence. `PLAN-P8-W03` is pending a focused interactive-node gate and a new immutable candidate, after which formal execution restarts from `normal`.
- Persistent interactive allocation `3269633.opbs` passed Ruff, all eight static validator checks, strict-boundary/NaN proof, and current-gate evaluation of both candidate 4 metric pairs. No pytest was rerun because only Experiment 05 acceptance code and documentation changed. The new immutable candidate is the remaining pre-formal step.

## 2026-08-31T03:26:45+09:00 — Strict-bound replacement candidate prepared

- Committed candidate `0dbeb734172089a85b7c9ac83b6fcaf11970816c` and created clean detached checkout `/work/xg24i002/x10041/fsb_decoupled_diloco-exp05-candidate5`.
- `PLAN-P8-W03` is complete again. Formal execution restarts from `normal` under strict `<1200.0` seconds and `<3.15` loss gates; the workload and shared-path optimizations are unchanged.

## 2026-08-31T05:04:09+09:00 — Experiment 05 and new-design complete

- Candidate `0dbeb734172089a85b7c9ac83b6fcaf11970816c` completed all seven scenarios in the required order from one clean detached checkout.
- Every scenario is formally valid, reaches global version 25 with eight final reports and no diagnostic error, and independently passes strict `<1200.0` seconds and `<3.15` loss gates.
- Training times range from 593.718101 to 646.578360 seconds; final mean losses range from 3.036486922 to 3.072931517. The three-attempt success branch applies, so no five-attempt limitation is needed.
- All seven formal PBS jobs and the threshold-validation interactive allocation are terminal. The only canceled job is the already-recorded obsolete candidate-4 attempt, and no unfinished task job remains.
- Completed the final requirement audit, final Experiment 05 report, current-contract consistency gate, and final handoff record. The plan and report packages can now move to their completed locations.
- Moved the complete packages to `plans/DONE/new-design/` and `reports/checked/new-design/`. One final subagent-owned interactive allocation, `3269848.opbs`, passed Ruff, all five path-owning schema tests, and all eight Experiment 05 validator checks, then exited zero; no task job remains unfinished.
