# New Design Review Repair Execution

- Updated: `2026-08-31T09:48:01+09:00`
- Relevant commit: `af3fa723`
- Current phase: Gate P0 ready; Phase 1 next
- Task branch: `work/new-design-review-repair`
- Environment: Miyabi control plane `miyabi-c2`; no PBS allocation active
- Candidate commit `C`: pending
- Record commit `R`: pending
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
