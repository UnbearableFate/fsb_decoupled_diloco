# Experiment 05 normal production readback

- Read at: 2026-09-02 after PBS job `3282351.opbs` reached `FINISH`.
- Candidate: `d89c2d84061d5e4033a74bcd7d97770c25b73155` (`C`), detached and clean.
- Evidence: `20260902_180245_e1_normal.json`, mode `0444`, 5965 bytes.
- Reader: candidate `do_experiments.full_protocol.experiment05.harness_io.read_immutable_json`
  invoked by system `python3` with the candidate on `PYTHONPATH`. This is the production bounded,
  no-follow, duplicate-key-rejecting immutable reader; no project virtual environment or compute
  workload ran on the login node.

## Adjudication

- Evidence status: `PASS`.
- Product result: `product_pass=true`; all 5 product gates are true.
- Validity result: `validity.valid=true`; all 43 validity conditions are true.
- Configuration: 8 Learners, target global version 25, `detail_debug_info=true`, validation enabled,
  and W&B enabled in `online` mode.
- Metrics: final global version 25; target mean loss `0.32010723723991563`; training time
  `774.6163620948792` seconds; scenario elapsed time `776.0498368740082` seconds.
- Diagnostics: 9 actor starts and exits; 25 committed selections; 8 Learner debug files containing
  193 complete cycles plus 8 lifecycle rows; 1 Syncer debug file containing 25 cycles plus 1
  finalized row; no parse or reported diagnostic errors.
- Required boundaries all passed: post-SQLite Learner rows, one complete post-commit Syncer row per
  global version, exact selected-Learner aggregates, validation, exact local/W&B debug rows and
  terminal finish, recoverable target row, no `summary.json`, and all three removed authority fields
  absent.
- Scheduler: job `3282351.opbs` finished with `Exit_status=0` and walltime `00:13:32`; the allocation
  log and all nine rank completion artifacts exist, and submit stderr is empty.
- Target aggregate: 5 selected sources; mean peak allocated GPU memory `3397355315.2` bytes; mean
  cycle duration `29.104741753009147` seconds. Target Syncer peak is `4974579712` bytes and duration
  is `29.360818439978175` seconds.
- Validation succeeded at global versions 5, 10, 15, 20, and 25. Target validation loss is
  `6.910648574829102` and perplexity is `1002.8974854670228`; the product quality gate deliberately
  applies to target training loss, while validation requires successful execution.

No rerun, resubmission, or inferred validity was used.

The Verification role first called the guarded reader with a string instead of its required `Path`;
that call failed before artifact access. The corrected call above is the only readback promoted as
evidence.
