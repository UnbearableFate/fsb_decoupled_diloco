# Evidence index

## Authority and revisions

- Final authoritative Spec: `plans/DONE/new-design-review-repair/spec.md`
- Starting Spec revision: `af3fa723`
- Candidate `C`: `b6a4b2f7af409a461296a5b99764fd90bfe59b90`
- Record commit `R`: `2e7d0828c47a9165364b23bf5a4fa9de891244c8`
- Finalization commit `F`: cited externally after creation to avoid a recursive
  successor commit

## Requirement and execution records

- `requirements.csv`: all 22 current requirements and their exact evidence
- `execution.md`: input boundary, validation plan, phase gates, candidate,
  ordered formal execution, and final audit
- `progress.md`: chronological decisions and gate transitions
- `failures.md`: expected-red and command-interface failures with disposition
- `jobs.csv`: all five task allocations with live and historical reconciliation

## Validation

- `phase1/validation-1.log`: leader, checkpoint, outer-state, genesis, and
  artifact boundary checks; 86 tests
- `phase2/validation-1.log`: control-plane, scheduler, merge recovery, and
  declaration checks; final 103-test pass
- `phase3/validation-1.log`: nine-check Experiment validator and documentation
  checks
- `phase4/validation-1.log`: syntax, Ruff, residual searches, all 154 affected
  tests, and whitespace gate
- `phase4/validation-2.log`: focused 18 merge tests and candidate correction
- `preflight/candidate-validation.json`: detached candidate ten-check preflight

## Formal evidence and readback

- `formal/20260831_103141_e3_stagger_3_3_2.json`: candidate-C valid product-PASS
  evidence for the first required scenario
- `formal/20260831_105039_e6_syncer_failureous.json`: candidate-C valid
  product-PASS evidence for the second required scenario
- `formal/readback.log`: production-reader verification of both explicit run
  roots and complete persisted metric tuples
- `formal/prior-evidence-validation.log`: current schedule validator applied to
  all five retained receipt sets
- `formal/final-audit-pre-move.log`: candidate, schema, formal object, and
  whitespace assertions
- `post-move-audit.log`: final locator, active-reference, candidate, schema,
  scheduler, formal-mode, and post-candidate behavior assertions

## Decisions and final report

- `prior-evidence-decisions.md`: individual six-dimension decisions for the
  five non-rerun scenarios
- `experiment-report.md`: implementation, validation, formal results, prior
  evidence, comparisons, failures, risks, and compatibility
- `relocation.csv`: execution-time to final locator mapping

## External prior evidence

- `reports/checked/spec-new-design-review-01/formal/20260831_071255_e1_normal.json`
- `reports/checked/new-design/phase8/formal/20260831_033841_e2_stagger_4_4.json`
- `reports/checked/new-design/phase8/formal/20260831_040447_e4_learner_failure_simultaneous.json`
- `reports/checked/new-design/phase8/formal/20260831_041609_e5_learner_failure_staggered.json`
- `reports/checked/new-design/phase8/formal/20260831_044853_e7_dual_syncer.json`
