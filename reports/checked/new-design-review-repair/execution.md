# New Design Review Repair Execution

- Updated: `2026-08-31T10:45:07+09:00`
- Relevant commit: candidate `b6a4b2f7af409a461296a5b99764fd90bfe59b90`
- Current phase: Gate P5; `stagger_3_3_2` published PASS, production readback next
- Task branch: `work/new-design-review-repair`
- Environment: Miyabi control plane `miyabi-c2`; no PBS job currently active
- Candidate commit `C`: `b6a4b2f7af409a461296a5b99764fd90bfe59b90`
- Record commit `R`: `2e7d0828c47a9165364b23bf5a4fa9de891244c8`
- Finalization commit `F`: pending

## Input boundary

This is a single-Spec task. The authoritative implementation input is
`plans/DOING/spec/new-design-review-repair.md` at commit `af3fa723`. The
workflow is `plans/workflow-v2.md`. The work ID is
`new-design-review-repair`; no neighboring file is an additional
implementation input.

The Spec supplements contracts owned by these committed files, which must
remain jointly satisfiable:

- `plans/DONE/new-design/01-learner.md`
- `plans/DONE/new-design/02-syncer.md`
- `plans/DONE/new-design/03-1-authority-schema.md`
- `plans/DONE/new-design/03-2-authority-migration.md`
- `plans/DONE/new-design/03-3-authority-ddl.md`
- `plans/DONE/new-design/03-4-fault-recovery-scenarios.md`
- `plans/DONE/new-design/04-implementation-plan.md`
- `do_experiments/full_protocol/experiment05/README.md`
- `do_experiments/full_protocol/experiment05/RUNBOOK.md`

The Spec records design baseline `56212d6a`; execution began from clean HEAD
`af3fa723`, whose only task-specific delta from that baseline is the committed
Spec. These initial records are worktree-only evidence associated with that
HEAD until their first task commit. The branch was created before
implementation and will not be pushed.

## Deliverables

- Production repairs for `RPR-LDR-*`, `RPR-PND-*`, `RPR-CAP-001`,
  `RPR-SCH-001`, `RPR-MRG-001`, `RPR-OUT-*`, `RPR-ART-*`, and `RPR-LRN-001`.
- Directly affected existing-owner tests for `RPR-TST-001` and
  `RPR-TST-002`; no new test file.
- Experiment 05 evidence, validator self-check, and documentation for
  `RPR-EXP-*`, `RPR-TST-003`, and `RPR-DOC-001`.
- Interactive compute-node validation evidence, candidate preflight, two
  ordered formal reruns, five explicit prior-evidence reuse or invalidation
  decisions, formal result readback, and the final experiment report.
- Candidate `C`, records-only commit `R`, finalization commit `F`, completed
  requirement and job ledgers, and final Spec/report relocation.

## Exclusions

The task does not change the four-table schema, Experiment 05 scenario set or
product thresholds, checkpoint compatibility, persistent protocol state,
unrelated helpers or dead code, Learner main-loop coverage outside repaired
contracts, `website/`, baselines, Experiment 04, the fixed Miyabi cache path,
or submission-script scenario-order state. No content digest will be computed
or introduced.

## Validation plan

1. Phase 1: run only the existing owners directly covering leader startup and
   close, tensor/outer state, offline artifact retention, analysis, and fenced
   publication cleanup.
2. Phase 2: run only the existing owners directly covering merge retry,
   terminal pending requests, capacity contention, PBS request search, and
   declaration unknown-result recovery.
3. Phase 3: run the Experiment 05 dependency-light self-check and static
   documentation/residual checks.
4. Phase 4: in one persistent interactive PBS allocation, retain Python/Bash
   syntax output, validator output, changed-file Ruff and format output,
   affected pytest output, residual searches, and `git diff --check` under
   this report package. Expand only on an impact-backed failure.
5. Phase 5: from a clean detached checkout of candidate `C`, run the actual
   prepare-only preflight and acceptance boundary checks before formal work.

## Experiment plan

Only `stagger_3_3_2` and then `syncer_failureous` will be rerun formally.
Each must be valid and product-PASS before the next begins, and each explicit
run root and create-only evidence will be read back through the production
reader. The other five scenarios will receive individual reuse/invalidation
decisions based on behavior, configuration, input, environment, acceptance,
and scenario-semantic applicability; candidate identity alone will not cause
reruns.

## Acceptance contract

The resolved production configuration is the sole source for target version
and quorum. Formal time and loss come only from finalized `run_state` and must
be finite and strictly less than `1200.0` seconds and `3.15`, respectively.
Each new formal scenario must also finalize at the resolved target, have a
zero final Syncer exit code, satisfy every schedule, actor, quorum, pending,
terminal, and fault-specific validity condition, and match production-reader
readback. Exact thresholds, adjacent failing values, `NaN`, and both
infinities are rejected.

## Completion gates

P0 through P6 are the gates defined in the Spec. Completion requires every
current requirement to be `PASS` (or explicitly accepted by the user), all
task-owned PBS work terminal, both ordered reruns valid and product-PASS,
auditable decisions for the remaining scenarios, final-path link and locator
checks, a clean detached candidate checkout, and a clean task worktree at
finalization commit `F`.

## Design adjustments

None active. Any trigger will be recorded in `progress.md` and applied to the
contract-owning Spec before affected implementation.

## Phase 1 gate

At `2026-08-31T10:00:36+09:00` against `f2d2474+worktree`, persistent
interactive allocation `3270766.opbs` on `mg0002` passed all 86 tests from the
nine directly affected owners. Ruff lint passed on all 17 changed Phase 1
Python paths; its first format check named three files, the same allocation
applied only that mechanical formatting, and the final format and lint checks
passed. Exact environment, commands, and results are retained in
`phase1/validation-1.log`. The allocation remains live for Phase 2 validation.

## Phase 2 gate

At `2026-08-31T10:15:37+09:00` against `f2d2474+worktree`, the same
allocation passed all 103 tests from the eight directly affected Phase 2
owners. The final Ruff format and lint checks passed on all 15 changed Phase 2
Python paths. Exact commands, the initial three expected-red test failures,
their focused correction run, and final results are retained in
`phase2/validation-1.log`. The allocation remains live for Phase 3 and
candidate validation.

## Phase 3 gate

At `2026-08-31T10:23:30+09:00` against `f2d2474+worktree`, the Experiment 05
dependency-light validator passed all nine definition, counterexample,
boundary, syntax, and runtime-wiring checks. The final Ruff format and lint
checks passed on all four changed Experiment Python paths. Runtime target,
quorum, and skew now come from the production-loaded final config; schedule
receipts enforce both bounds and batch structure; the pre-quorum probe is
constant-derived. README and RUNBOOK record the validity and telemetry
failure contracts. Evidence is retained in `phase3/validation-1.log`.
`RPR-EXP-005` remains explicitly deferred to Gate P5 because only ordered PBS
execution can close it.

## Phase 4 gate

At `2026-08-31T10:25:22+09:00` against `f2d2474+worktree`, persistent
allocation `3270766.opbs` passed Python compilation, PBS/Bash syntax, the
nine-check Experiment validator, Ruff format and lint on all 32 changed Python
paths, all 154 tests from the 14 authorized affected owners, five scoped
residual searches, and `git diff --check`. Evidence is retained in
`phase4/validation-1.log`.

The allocation exited cleanly at `2026-08-31T10:25:15+09:00`. Historical PBS
readback reports state `F`, exit status `0`, no abnormal nodes, and used
walltime `00:26:19`. Gate P4 is closed; no task-owned validation allocation is
left running from that validation window.

A final pre-candidate review removed the remaining unbounded UUID-collision
loop by routing every publication `OSError` through the same caller-owned
recovery deadline. Replacement allocation `3270873.opbs` passed the 18 merge
tests, Ruff format/lint, and `git diff --check`; evidence is retained in
`phase4/validation-2.log`. That allocation remains live only for detached
candidate preflight.

## Candidate C

Candidate `C` is `b6a4b2f7af409a461296a5b99764fd90bfe59b90`
from branch `work/new-design-review-repair`. Its dedicated checkout is
`/work/xg24i002/x10041/fsb_decoupled_diloco-new-design-review-repair-candidate`.
The checkout is clean, detached, and pinned exactly to `C`.

The actual Experiment 05 validator ran from that checkout on allocation
`3270873.opbs`, invoked the production entry imports, normal and fixed-quorum
configuration materializers, runtime loader, command/path construction,
candidate provenance, immutable publication, strict acceptance boundaries,
and prepare-only submission path. All ten checks passed. Prepare-only created
no run, log, or formal evidence and did not invoke `qsub`. Output is retained
at `preflight/candidate-validation.json`.

The formal acceptance contract remains: metrics come only from finalized
`run_state`; time and loss must be finite and strictly below `1200.0` seconds
and `3.15`; global version must equal the final resolved target; the final
Syncer exits zero; and every schedule, actor, quorum, pending, terminal, and
fault-specific validity condition passes. No scenario or baseline may
substitute for another required scenario.

Record commit `R` is `2e7d0828c47a9165364b23bf5a4fa9de891244c8`.
Before the first formal submission, allocation `3270873.opbs` exited normally;
historical state is `F`, exit status is `0`, used walltime is `00:04:14`, and
no abnormal node is reported. The first required command is candidate
`submit.sh stagger_3_3_2` with the control worktree and active report root.
It requests 9 nodes with one MPI rank per node from `regular-g` for
`00:25:00`; the runner timeout is `1380` seconds. The required literal group,
resource directives, candidate identity checks, output namespaces, and Bash
syntax have passed review.

`stagger_3_3_2` ran as job `3271039.opbs` from candidate `C`. The scheduler
routed the request to `small-g`; nine unique hosts ran one MPI rank each. The
job ended in historical state `F` with exit status `0`, used walltime
`00:10:54`, and no abnormal nodes. Create-only evidence
`formal/20260831_103141_e3_stagger_3_3_2.json` reports validity `true`, product
PASS, global version `25`, training time `629.0050053596497` seconds, mean loss
`3.0448991841359416`, and all new schedule/pre-quorum conditions true.
Production-reader readback is the remaining prerequisite before preparing the
second formal submission.

At `2026-08-31T10:50:07+09:00`, production reader
`read_finalized_metrics` reloaded the explicit `stagger_3_3_2` run root and
matched the evidence's complete finalized metric tuple exactly; the production
summary independently confirmed finalized phase and global version `25`.
The first audit command used the evidence metric mapping incorrectly and
raised `KeyError: 'run_id'`; the corrected mapping passed without changing
product state or evidence. The failure and successful retry are both retained
in `formal/readback.log`. The ordered prerequisite is closed, so only
`syncer_failureous` is now eligible for submission.

Candidate `submit.sh syncer_failureous` created job `3271120.opbs` at
`2026-08-31T10:50:39+09:00`. The scheduler routed the 9-node request from
`regular-g` to `small-g`. Its explicit run ID is
`experiment05_e6_syncer_failureous_20260831_105039`; it is queued, and no
other formal submission is authorized.

## Phase 5 gate

`syncer_failureous` completed as job `3271120.opbs` in historical state `F`
with exit status `0`, used walltime `00:10:47`, and no abnormal nodes. Its
create-only evidence `formal/20260831_105039_e6_syncer_failureous.json` is
valid and product-PASS with global version `25`, training time
`621.6360268592834` seconds, final mean loss `3.073330882384383`, eight final
reports, 25 commit events, an observed Syncer restart, and no diagnostics.
Production-reader readback matched the persisted metric tuple exactly.

Allocation `3271092.opbs` also applied the candidate's current schedule
validator to the retained raw receipts of each of the five non-rerun scenarios;
all schedule windows, simultaneous dispersion, batch ordering, and batch-gap
conditions passed. The detailed per-scenario applicability decisions are in
`prior-evidence-decisions.md`. The allocation then confirmed two immutable
passing formal objects, an unchanged four-table schema, clean detached
candidate identity, and `git diff --check`, before exiting in state `F` with
exit status `0`, used walltime `00:19:52`, and no abnormal nodes.

Both required scenarios ran once, in the required order, and no task-owned PBS
job remains live. Gate P5 is closed.

## Phase 6 gate

All 22 current requirement rows are `PASS`; none is pending, failed, or
limitation-accepted. The complete Spec moved to
`plans/DONE/new-design-review-repair/spec.md`, and the complete report package
moved to `reports/checked/new-design-review-repair/`. `relocation.csv` maps
every current external locator while immutable execution-time paths remain
historical facts.

The post-move gate resolved the Spec, report, both read-only formal objects,
explicit run roots, evidence index, and relocation manifest from their final
locations. It found no obsolete active code, test, script, configuration, or
website reference to the former locations. Candidate `C` remains clean,
detached, and exact; no behavior path differs from `C`; the four-table schema
is unchanged; all task jobs are terminal; and `git diff --check` passes. The
retained result is `post-move-audit.log`. Gate P6 is closed and the tree is
ready for finalization commit `F`.
