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

For task-owned local-update publication, the Learner must validate the exact
element count and finiteness of the fresh source snapshot once before
serialization. Serialization, a durable temporary write, and the immutable
create-only target then constitute one publication attempt. The producer must not
reopen and fully materialize its own just-written temporary file before linking
it: deterministic serialization cannot add a tensor-value error, and an
interrupted or failed publication remains absent from SQLite authority. Readers
continue to enforce the complete path, tensor structure, dtype, and size contract
before consuming a committed update. They must not repeat a full-value finiteness
scan over an immutable artifact produced and checked by a current trusted
producer. The same producer-only value check applies to global weights and
outer-optimizer state: their readers retain path, schema, dtype, shape, and
version checks but do not rescan every committed value. Missing files and
structural mismatches retain their existing bounded failure behavior. Arbitrary
post-publication mutation and malicious payload construction are outside the
supported runtime fault model.

The freshly flattened snapshot is immutable after publication begins and is the
exact post-publication rebase anchor. The Learner must retain that tensor directly
instead of allocating an identical device clone. A producer validation, write,
link, or authority failure still raises at the existing boundary; no publication
failure may reset counters or expose contribution metadata.

A newly registered Learner may use an early authority observation to reject an
already invalid startup, but that observation does not pin a global artifact
across model construction. After its model and parameter index are ready, the
Learner must read the current global pointer and load that version as its initial
base. If the referenced file is temporarily absent, every bounded retry must
fresh-read the pointer so normal retention cannot turn the retry into a permanent
wait on an obsolete path. The successfully loaded version becomes the sole
process-local base. A version above the configured horizon remains an error, and
phase and owner fences are rechecked before any training or contribution write.
This startup rule changes neither the retention window nor the recovery deadline.
Every later direct replacement retains its existing bounded missing-file recovery
against the freshly observed committed path; the startup-only pointer reread must
not remove or replace that non-startup loader.

After every successful local publication, each adoption strategy performs the
configured fixed wait followed by one classified current-global observation.
This keeps the accepted publication-to-successor schedule and prevents extra
post-publication optimizer steps from changing the merge trajectory. Non-final
adapters then enter their existing short training intervals; final publication
enters terminal waiting. Published-anchor identity, adapter mathematics, polling
intervals, direct/jump/terminal classification, failure boundaries, and the
locked configuration remain unchanged.

Parameter adapters validate vector dimensionality and equal shapes, but do not
repeat full-value finiteness scans over process-local model snapshots, exact
published or predicted anchors, or structurally validated committed globals.
Adapter results remain private to one Learner until the existing local-update
producer performs its required size and finiteness validation before publication.
Thus a nonfinite process-local training result still fails before authority
exposure and is recovered through the same Learner replacement boundary. Adapter
mathematics, diagnostic norm reporting, and shared failure behavior are unchanged.

When installing one validated flat vector into a model, each indexed source slice
must be copied directly into its destination parameter so that `copy_` performs
any required device or dtype conversion. The loader must not first allocate and
convert a full temporary slice and then perform a second same-dtype copy. Parameter
name and shape validation, index ordering, blocking completion, and resulting
parameter values remain unchanged.

## OPT-05: Validation and completion

Before each formal run, use a clean detached checkout of the exact candidate,
pass the executable Experiment 05 preflight, and pass the smallest affected
static checks and tests on a confirmed Miyabi compute allocation. Submit and
monitor only one task formal run at a time. Read every completed formal artifact
through the production reader before using its metrics.

The allocation runner must publish one create-only bootstrap manifest immediately
after it creates and advances all eight exact requests to `submitted` in the run
authority and before it starts MPI. The manifest is built from the request IDs
owned by that initialization operation; rank wrappers must not reopen runtime
configuration or query SQLite to reconstruct the same data. Each Learner rank
must read the manifest, validate its allocation owner, run, PBS, stream, and
request identity, and only then enter the nine-rank barrier that establishes the
shared scenario origin. This preserves per-rank launch authorization while
removing all bootstrap authority setup from the timed MPI startup path. After the
origin, each Learner rank may perform only its configured scenario delay and
direct child launch before publishing its start receipt. All prerequisite latency
remains inside formal training time. A missing, malformed, stale, or inconsistent
manifest fails within the existing wrapper deadline and cannot launch a Learner.
The existing five-second late tolerance, clock-skew allowance, schedule validity
checks, request identities, and create-only evidence contract remain unchanged.

Completion requires a valid baseline, at least one and at most 15 valid attempts,
a successful attempt under OPT-02, an immutable configuration audit, terminal PBS
accounting, an attempt-by-attempt report, final requirement audit, package
relocation, and the workflow's finalization commit.
