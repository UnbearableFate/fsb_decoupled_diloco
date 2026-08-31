# New design review repair report

## Result

The objective is achieved at candidate
`b6a4b2f7af409a461296a5b99764fd90bfe59b90`. Both required Experiment 05
scenarios ran once in the mandated order, are valid, and independently pass
every product gate.

| Scenario | PBS job | Evidence | Time (s) | Final mean loss | Reports | Version | Result |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| `stagger_3_3_2` | `3271039.opbs` | `formal/20260831_103141_e3_stagger_3_3_2.json` | 629.0050053596497 | 3.0448991841359416 | 8 | 25 | valid, PASS |
| `syncer_failureous` | `3271120.opbs` | `formal/20260831_105039_e6_syncer_failureous.json` | 621.6360268592834 | 3.073330882384383 | 8 | 25 | valid, PASS |

Both times are finite and strictly below `1200.0`; both losses are finite and
strictly below `3.15`. Each evidence object records 25 committed-selection
events, complete rank and actor cleanup, permitted quorum selection, final
Syncer exit zero, and an empty diagnostic error list. The staggered run also
records ordered `3+3+2` batches and the complete pre-quorum observation; the
failure run records the required Syncer restart.

## Implementation scope

- Fresh leader epochs now share one preparation path, clean every mutable
  phase before branch-specific work, and validate the current checkpoint pair
  before terminal mutation.
- Outer optimizer state and post-merge outputs use exact current-format
  validation. Genesis artifacts are unconditional references, and fenced
  cleanup recognizes only exact create-only temporary names.
- Pending launch reconciliation is always composed, disabled-scaling
  preclosing has an explicit owner, only authority contention is deferred,
  scheduler discovery shares one caller budget, merge resource recovery is
  bounded to the same freeze, and declaration retry returns the persisted
  first timestamp.
- Experiment 05 derives target, quorum, skew, and pre-quorum time from current
  runtime facts and checks full schedule windows and batch structure. Telemetry
  integrity remains fail-closed.

No fifth authority table, migration, compatibility reader, new configuration
state, or design adjustment was introduced. The four-table DDL and indexes are
unchanged from baseline `56212d6a`.

## Validation

- Allocation `3270766.opbs` passed Python and Bash syntax, the nine-check
  Experiment validator, Ruff format/lint on all 32 changed Python paths, all
  154 tests in the 14 directly affected existing owners, residual searches,
  and `git diff --check`. Focused phase runs passed 86 and 103 tests before the
  combined gate.
- Allocation `3270873.opbs` passed the focused 18 merge tests, Ruff checks,
  and the detached candidate's ten-check executable preflight. The checkout
  remained clean, detached, and exact.
- Allocation `3271092.opbs` read both explicit candidate-C run roots through
  `read_finalized_metrics` and `summarize_run`; every persisted metric matched
  its immutable evidence exactly, and both summaries confirmed finalized
  phase and global version `25`. See `formal/readback.log`.
- The same allocation revalidated all five retained schedule receipt sets with
  the current schedule implementation and passed the candidate identity,
  schema-diff, immutable-evidence, and whitespace audit. See
  `formal/prior-evidence-validation.log` and
  `formal/final-audit-pre-move.log`.

## Prior evidence

The five non-rerun scenarios each have a six-dimension applicability decision
in `prior-evidence-decisions.md`.

| Scenario | Prior candidate | PBS job | Time (s) | Loss | Decision |
| --- | --- | --- | ---: | ---: | --- |
| `normal` | `9d4397c0799c085539fbc25d97c5e78fdcd83c01` | `3270113.opbs` | 616.1573700904846 | 3.043891714644089 | REUSE |
| `stagger_4_4` | `0dbeb734172089a85b7c9ac83b6fcaf11970816c` | `3269666.opbs` | 606.5045745372772 | 3.0364869216496677 | REUSE |
| `learner_failure_simultaneous` | `0dbeb734172089a85b7c9ac83b6fcaf11970816c` | `3269726.opbs` | 593.7181005477905 | 3.042965219333521 | REUSE |
| `learner_failure_staggered` | `0dbeb734172089a85b7c9ac83b6fcaf11970816c` | `3269783.opbs` | 613.7722432613373 | 3.041640053830835 | REUSE |
| `dual_syncer` | `0dbeb734172089a85b7c9ac83b6fcaf11970816c` | `3269828.opbs` | 606.5240259170532 | 3.046813368666308 | REUSE |

Candidate identity was not treated as a rerun reason. Reuse is scoped to
unchanged scenario-specific behavior and is combined with the two current
candidate results and affected tests for repaired shared paths.

## Descriptive comparison

The previous checked `stagger_3_3_2` result was `646.578360080719` seconds at
loss `3.045311910583197`; the current result is `629.0050053596497` seconds at
loss `3.0448991841359416`. The previous checked `syncer_failureous` result was
`623.7392144203186` seconds at loss `3.072931516771634`; the current result is
`621.6360268592834` seconds at loss `3.073330882384383`. These single-run
observations are integrity comparisons, not performance or variability claims.

## Invalid runs and execution problems

There were no invalid, product-failing, canceled, or repeated formal runs for
candidate `C`. Expected-red fixture and formatting checks were corrected before
candidate freeze. During readback, one audit expression used the wrong JSON
level for `run_id`; its corrected rerun passed and both commands remain in
`formal/readback.log`. An unsupported final `qstat -u` inventory command was
replaced by the platform's plain `qstat`; it created no scheduler state. Full
classifications are in `failures.md`.

## Jobs, risks, and compatibility

All five task jobs are terminal with PBS state `F`, exit status `0`, and no
abnormal nodes. No task job remains queued or running.

Each required scenario has one observation, so this report makes no variance
claim. The older phase-8 authority roots are no longer retained; their checked
immutable evidence, checked final audit, and raw schedule receipts support the
explicitly scoped reuse decisions. No current requirement depends on reading
those roots again.

The implementation intentionally supports only the current artifact, outer
state, configuration, and run-directory contracts. No compatibility shim or
migration was added. There is no accepted limitation, unresolved product or
harness failure, deferred implementation work, or remaining experiment action.
