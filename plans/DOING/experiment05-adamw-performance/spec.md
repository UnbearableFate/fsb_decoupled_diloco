# Experiment 05 AdamW Performance Optimization

## Authority and scope

This Spec records the current contract for the user-requested optimization loop on
`do_experiments/full_protocol/experiment05/submit.sh normal adamw`. The original
user instruction remains authoritative where this document is silent. Execution
follows `plans/workflow-v2.md`.

The task reviews and may change `fs_diloco` production code and the smallest
Experiment 05 harness, validation, documentation, and tests needed to measure the
result. It does not authorize unrelated cleanup, compatibility layers, dependency
upgrades, publication, or pushes.

## OPT-01: Fixed workload and observability

Every baseline and optimization run must use the `normal` scenario and the
`adamw` profile selected by `do_experiments/full_protocol/experiment05/submit.sh`.
The resolved workload must enable validation and detailed debug information and
must disable W&B. The complete `experiment_adamw.yaml` content used by the valid
baseline is immutable for all optimization attempts. Scenario materialization
may add only the existing run identity and path fields; it must not alter a
workload field.

## OPT-02: Baseline and metrics

Run one valid baseline before counting optimization attempts. Formal evidence is
the sole metric source. The quality metric is `validation/loss` from the unique,
complete Syncer cycle at final global step 25. The time metric is the production
`training_time_seconds` read from finalized run authority. Both values must be
finite and nonnegative.

The sole comparison score for attempt `i` is:

```text
max(attempt_final_validation_loss / baseline_final_validation_loss,
    attempt_training_time_seconds / baseline_training_time_seconds)
```

An attempt succeeds only when this score is strictly below `1.0`; equivalently,
both final validation loss and training time are strictly lower than the valid
baseline. Formal validity, normal Experiment 05 product gates, the exact locked
configuration, and completion at global step 25 are non-negotiable guardrails.

## OPT-03: Attempt envelope

The baseline is not an optimization attempt. At least one distinct,
evidence-backed optimization attempt must be executed, and no more than 15 valid
attempts may be counted. Infrastructure failures, invalid harness runs, and runs
that do not exercise the named intervention do not consume an attempt. Stop after
the first valid guardrail-compliant attempt whose comparison score is strictly
below `1.0`, or after 15 valid unsuccessful attempts. There is no best-result
fallback that can convert an unmet target to PASS.

Each attempt must record its hypothesis, reviewed hot path, exact code and test
scope, candidate commit, environment, command, run and job identities, metrics,
validity, comparison score, and adoption decision. Repeated unchanged runs may
measure variability but do not count as distinct attempts.

## OPT-04: Optimization direction and fault boundary

Prioritize:

1. removing defensive work that has no role under the supported fault model;
2. increasing useful overlap among compute, filesystem I/O, communication, and
   tensor movement through ordering changes or asynchronous execution.

The supported runtime fault model is limited to temporary Learner or Syncer
errors and shutdown or delay caused by walltime exhaustion. Preserve the current
recovery and safety behavior required for those cases. The task need not preserve
runtime defenses whose sole purpose is malicious tampering or other attacks, but
must not weaken configuration locking, candidate/evidence validity, filesystem
scope safety, or scheduler ownership checks.

## OPT-05: Validation and completion

Before each formal run, use a clean detached checkout of the exact candidate,
pass the executable Experiment 05 preflight, and pass the smallest affected
static checks and tests on a confirmed Miyabi compute allocation. Submit and
monitor only one task formal run at a time. Read every completed formal artifact
through the production reader before using its metrics.

Completion requires a valid baseline, at least one and at most 15 valid attempts,
a successful attempt under OPT-02, an immutable configuration audit, terminal PBS
accounting, an attempt-by-attempt report, final requirement audit, package
relocation, and the workflow's finalization commit.
