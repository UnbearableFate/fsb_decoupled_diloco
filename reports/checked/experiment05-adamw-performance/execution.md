# Execution: Experiment 05 AdamW performance optimization

- Updated: `2026-09-03T06:07:38+09:00`
- Starting commit: `5504a77d`
- Branch: `work/experiment05-adamw-performance`
- Current phase: post-move gate passed; create finalization commit `F`
- Workflow: `plans/workflow-v2.md`
- Authoritative input type: one Spec
- Authoritative Spec: `plans/DONE/experiment05-adamw-performance/spec.md`
- Spec state: committed in candidate `34877d4`
- Control worktree: `/work/xg24i002/x10041/fsb_decoupled_diloco`
- Candidate checkout: `/work/xg24i002/x10041/fsb_decoupled_diloco-experiment05-adamw-performance-candidate` (clean and detached)
- Candidate `C`: `34877d4170cd604970a2e12cf6a4b6f179aa9e74`; valid attempt-05
  candidate was `0c3e33d`; valid attempt-04 candidate was `1db8cff`; valid
  attempt-03 candidate was `105dc4b`; valid attempt-02 candidate was `a84fa73`;
  valid attempt-01 candidate was `94128fe`; valid baseline candidate was
  `6fa11710`
- Records commit `R`: `6909c8f` for candidate `34877d4`

## Scope

Review `fs_diloco` performance and execute a baseline followed by a bounded
optimization loop for `submit.sh normal adamw`. Validation and detail debug output
stay enabled, W&B stays disabled, and the valid-baseline AdamW configuration is
locked for every attempt.

## Acceptance contract

- Final validation loss source: the unique complete target Syncer cycle's
  `validation/loss` at global step 25, persisted in formal evidence.
- Training-time source: production `training_time_seconds` from finalized run
  authority, persisted in formal evidence.
- Comparison score: maximum of the attempt/baseline ratio for those two metrics.
- Operator: strict `< 1.0`.
- Finite rule: both source metrics and the score must be finite and nonnegative;
  the baseline denominators must be positive.
- Scope: one valid baseline and each distinct valid `normal`/`adamw` attempt.
- Guardrails: formal validity, Experiment 05 product PASS, target global version
  25, exact locked configuration, validation enabled, detail debug enabled, W&B
  disabled, and no semantic workload reduction.
- Substitution: no other scenario, optimizer profile, prior run, or short gate may
  substitute for the baseline or an attempt.

## Optimization envelope

- Minimum valid attempts: 1.
- Maximum valid attempts: 15.
- Success condition: one valid attempt has comparison score `< 1.0`.
- Stop condition: first success, or 15 valid unsuccessful attempts.
- Best-result fallback: not permitted.
- Invalid/infrastructure runs: retained and classified, but not counted.

## Configuration lock

The lock becomes effective when the valid baseline candidate is established. Its
canonical source is
`do_experiments/full_protocol/experiment05/experiment_adamw.yaml` at the baseline
candidate. Every later candidate must have an empty Git diff for that path against
the baseline candidate, and formal evidence must show the same resolved workload
apart from create-only run identity and path materialization.

## Validation plan

1. Shell syntax and repository static validators for the Experiment 05 harness.
2. Ruff and the smallest affected existing test owners on one persistent
   interactive Miyabi allocation.
3. Acceptance boundary probes for finite values and strict comparisons.
4. Executable `PREPARE_ONLY=1` preflight from each clean detached candidate.
5. One formal `normal adamw` run at a time, followed by production readback.

## Experiment plan

1. Make the measurement contract capable of retaining final validation loss and
   accepting the required W&B-disabled profile.
2. Establish and run the valid baseline with no task optimization applied. Use
   `debug-g` with nine nodes and `00:25:00`; the prior comparable normal run used
   `00:13:40`, so this remains inside the queue's 30-minute limit with teardown
   margin.
3. Review observed cycle metrics and current code hot paths.
4. For each intervention, record a design adjustment before production edits,
   validate only affected behavior, establish a replacement candidate, and run
   the normal AdamW scenario.
5. Preserve the first successful candidate; otherwise exhaust the 15-valid-attempt
   limit without counting invalid runs.

## Completion gates

- All `OPT-*` requirements are reconciled in `requirements.csv`.
- `jobs.csv` contains no queued or running task job.
- The report lists baseline and every attempted hypothesis, scope, and result.
- The locked configuration is unchanged across the retained baseline and attempts.
- Final package relocation and post-move checks pass before `F`.

## Validation evidence

- `validation/interactive-01.log`: on `mg0021` in interactive allocation
  `3283609.opbs`, Ruff check passed, both modified Python files were formatted and
  then passed format check, the complete Experiment 05 static validator passed
  all 11 checks, and `git diff --check` passed.
- `preflight/candidate-validation.json`: the clean detached candidate passed all
  13 checks, including real `submit.sh` prepare-only materialization for every
  Experiment 05 profile and the production interpreter/dependency boundary.
- `preflight/candidate-6fa11710-validation.json`: the replacement clean detached
  candidate passed the same 13 checks, now including exact `debug-g`, nine-node,
  and `00:25:00` resource assertions in the production submit path.
- No pytest owner applies to this measurement-only change: the modified Python
  files are the Experiment 05 harness and its self-checking validator, outside the
  repository areas where new or revised pytest coverage is permitted.
- `validation/interactive-03.log`: on `mg0046` in interactive allocation
  `3283678.opbs`, attempt 01's two modified production files passed Ruff format
  and checks; the existing tensor-codec and Learner-control owners passed all 35
  tests; `git diff --check` and the baseline-config lock check passed.
- `preflight/candidate-4af7b08-validation.json`: clean detached attempt-01
  candidate `4af7b08` passed all 13 executable preflight checks; prepare-only
  materialization created no formal run, log, evidence, or PBS submission.
- `formal/readback-attempt01-invalid.log`: immutable-reader verification of the
  attempt-01 failure artifact and expected production-metrics rejection because
  authority remained non-finalized.
- `validation/interactive-04.log`: on `mg0004` in interactive allocation
  `3283741.opbs`, the startup repair and regression test passed Ruff, all 23
  Learner-control tests, `git diff --check`, and the baseline-config lock.
- `preflight/candidate-3bf5614-validation.json`: clean detached repaired candidate
  `3bf5614` passed all 13 executable preflight checks without formal output or PBS
  submission.
- `formal/readback-attempt01-retry-invalid.log`: immutable-reader verification of
  the second attempt-01 failure and expected production-metrics rejection because
  authority did not finalize.
- `validation/interactive-05.log`: on `mg0009` in interactive allocation
  `3283772.opbs`, the direct-loader correction passed Ruff, all 24 Learner-control
  tests, `git diff --check`, and the baseline-config lock.
- `preflight/candidate-808f5c9-validation.json`: clean detached corrected
  candidate `808f5c9` passed all 13 executable preflight checks without formal
  output or PBS submission.
- `formal/readback-attempt01-schedule-invalid.log`: production readers verified
  the finalized product-pass metrics while preserving the formal FAIL caused by
  two false normal-start schedule conditions; those metrics are excluded.
- `formal/readback-attempt01-schedule-invalid-02.log`: production readers verified
  the exact repeated schedule-invalid evidence and finalized run state.
- `validation/interactive-06.log`: on `mg0003` in allocation `3283784.opbs`, the
  pre-barrier prerequisite change passed Ruff, Python compilation, all 11 static
  Experiment 05 checks, `git diff --check`, and the baseline-config lock.
- `preflight/candidate-94128fe-validation.json`: clean detached schedule-corrected
  candidate `94128fe` passed all 13 executable preflight checks without formal
  output or PBS submission.
- `validation/interactive-07.log`: on `mg0003` in allocation `3283798.opbs`, the
  attempt-02 Learner and field-contract changes passed Ruff format/check and all
  27 tests in the existing Learner-control owner; `git diff --check` and the
  exact baseline-config lock also passed.
- `preflight/candidate-a84fa73-validation.json`: clean detached attempt-02
  candidate `a84fa73` passed all 13 executable preflight checks without formal
  output or PBS submission.
- `formal/readback-attempt02.log`: production immutable-evidence, finalized
  metrics, run-summary, and strict-comparison readback for valid attempt 02.
- `validation/interactive-08.log`: on `mg0003` in allocation `3283841.opbs`, the
  attempt-03 reader, outer-state, Learner rollback, bootstrap-manifest, evidence,
  and validator changes passed Ruff; all 53 affected tests; all 11 static checks;
  `git diff --check`; and the exact baseline-config lock.
- `preflight/candidate-105dc4b-validation.json`: clean detached attempt-03
  candidate `105dc4b` passed all 13 executable preflight checks without formal
  output or PBS submission.

## Baseline candidate

- Candidate: `6fa11710`.
- Source branch: `work/experiment05-adamw-performance`.
- Formal command: detached candidate `submit.sh normal adamw` with this control
  worktree and active report root.
- Required artifact: one create-only format-4 formal JSON containing valid
  `metrics.target_validation_loss` and `metrics.training_time_seconds`.
- Locked config source: candidate
  `do_experiments/full_protocol/experiment05/experiment_adamw.yaml`.
- Expected configuration: `inner_optimizer.name=adamw`, target 25, validation
  enabled, detail debug enabled, W&B disabled.
- Accepted preflight: `preflight/candidate-6fa11710-validation.json`.

## Valid baseline result

- Candidate `6fa11710`, job `3283643.opbs`, and run
  `experiment05_e1_adamw_normal_20260903_013919` completed normally on the exact
  nine-node `debug-g` allocation with PBS exit status 0 and no abnormal nodes.
- Create-only evidence
  `formal/20260903_013919_e1_adamw_normal.json` is valid and product-PASS. The
  baseline final validation loss is `3.0685916471481325`; production training
  time is `623.1617541313171` seconds.
- `formal/readback-baseline.log` records an independent production-reader match
  for finalized metrics, authority phase `finalized`, and global version 25.
- The configuration lock is candidate `6fa11710`'s complete
  `experiment_adamw.yaml`. Candidate `29a80984` and `6fa11710` have an empty diff
  for that path; every optimization candidate must remain identical to
  `6fa11710` there.

## Design-adjustment index

- Attempt 01: `progress.md#2026-09-03t0153180900--attempt-01-design-adjustment`.
- Attempt 01 startup blocker:
  `progress.md#2026-09-03t0229170900--attempt-01-startup-delay-adjustment`.
- Attempt 01 non-startup loader correction:
  `progress.md#2026-09-03t0301090900--attempt-01-non-startup-loader-correction`.
- Normal-start prerequisite correction:
  `progress.md#2026-09-03t0335460900--normal-start-prerequisite-adjustment`.
- Attempt 02 post-publication overlap:
  `progress.md#2026-09-03t0356300900--attempt-02-post-publication-overlap-adjustment`.
- Attempt 03 trusted-reader and bootstrap adjustment:
  `progress.md#2026-09-03t0424420900--attempt-03-trusted-reader-and-bootstrap-adjustment`.

## Attempt 01 candidate

- Candidate: `4af7b08af727c8371cc8aaacdd56e1f08f7a5098`.
- Intervention: one source-snapshot validation on its current device, no producer
  temporary-file self-readback, and direct retention of the immutable fresh
  snapshot as `published_anchor`.
- Validation: 35 affected tests, Ruff, diff check, exact config-lock comparison,
  and 13-check clean detached preflight all pass.
- Formal command: the exact detached candidate's `submit.sh normal adamw`, with
  this control root and active report root; one nine-node `debug-g` job for
  `00:25:00`.
- Prior evidence impact: baseline `6fa11710` remains the comparison source. It
  does not validate attempt-01 behavior; attempt 01 requires a fresh formal run
  and production readback.

The first formal execution from this candidate is immutable invalid evidence, not
a counted optimization attempt. Rank 5 held a pre-model-construction genesis
pointer until ordinary two-version cleanup removed it, retried that obsolete path
for the full recovery window, and exited 1. The coallocated Terminal service then
could not classify the shared still-running PBS job as terminal and remained in
`draining` until the rank-wrapper timeout. The replacement candidate must include
the startup-current-pointer contract in OPT-04B, its affected test, clean
preflight, and a new formal execution.

Replacement candidate `3bf561410922fb2b3bb2586a7124cd2de3b1dd92` retains the
attempt-01 optimization and adds only the recorded startup-current-pointer repair
and its regression. Its config is identical to baseline `6fa11710`; affected
tests, Ruff, diff check, failure readback, and clean detached preflight pass. The
invalid run remains inapplicable to the optimization score, so this replacement
requires the first valid attempt-01 formal evidence.

That replacement formal is also immutable invalid evidence. The startup helper
was introduced by replacing, rather than supplementing, the existing
`_load_global_into_model` helper. All eight Learners eventually took a normal
direct-replacement path and failed with `AttributeError`; the Syncer stopped at
G=9 and the wrapper timed out. The next candidate must restore the unchanged
non-startup bounded loader, add its affected regression, and repeat the smallest
validation and formal run. Neither invalid execution counts toward the 15 valid
attempt ceiling.

Corrected replacement candidate `808f5c9b02dc4af194f974dcb10f327f1796c0ce`
restores the bounded non-startup loader while retaining the startup reread. Its
two focused recovery regressions, Ruff checks, config lock, and 13-check clean
detached preflight pass. It is the sole candidate eligible for the next attempt-01
formal execution.

Its first completed execution is immutable but formally invalid because one
actor-child launch exceeded the normal start window. All product gates passed,
and production readback confirmed finalized authority, but the diagnostic metrics
must not be scored. Candidate content and preflight remain unchanged and
applicable; one replacement formal execution is required.

The unchanged replacement reproduced the same invalidity on the same host:
`_bootstrap_request` performs a shared-authority read after the barrier-defined
scenario origin, and that read took about 21 seconds on `mg0037` in both runs.
OPT-05A now requires every Learner rank to complete that immutable request lookup
before entering the barrier. Schedule tolerances and formal validity are not
relaxed. Candidate `808f5c9` must not be rerun again; a replacement containing
the completed harness adjustment, static validation, and clean preflight is
required.

Replacement candidate `94128fe8c6611693641dd62012539045ad14694f` contains that
ordering correction and retains the exact baseline AdamW config. Static
validation and clean detached preflight pass; it is the sole eligible candidate
for the next formal execution.

Candidate `94128fe8c6611693641dd62012539045ad14694f` produced the first valid
attempt-01 execution. Its validation loss was `3.070099153518677` and training
time was `668.901082277298` seconds, yielding ratios `1.0004912697888444` and
`1.0733988051139967`, score `1.0733988051139967`, and an unsuccessful decision.
Attempt 02 keeps every accepted repair and replaces only the adapter strategy's
fixed post-publication idle with immediate existing successor-wait work.

## Attempt 02 candidate

- Candidate: `a84fa737186c9755501675e391909291cfd47c64`.
- Intervention: non-final rebase publication enters its existing useful short
  training intervals without a fixed idle or redundant immediate authority read;
  prediction performs its required fresh observation and setup immediately.
  Replace and final publication retain the configured wait and classified read.
- Validation: all 27 tests in the existing Learner-control owner, Ruff, diff
  check, exact config lock, and the 13-check clean detached preflight pass.
- Formal command: the exact detached candidate's `submit.sh normal adamw`, with
  this control root and active report root; one nine-node `debug-g` job for
  `00:25:00`.
- Evidence impact: baseline and attempt-01 results remain applicable comparison
  sources. The overlap behavior itself requires a fresh normal AdamW formal run
  and production readback.

Candidate `a84fa737186c9755501675e391909291cfd47c64` produced a valid
product-PASS run with loss `3.080410051345825`, training time
`655.9083378314972` seconds, ratios `1.0038514098833178` and
`1.0525490909592623`, and score `1.0525490909592623`. It is the second valid
unsuccessful attempt. Attempt 03 supersedes its immediate adapter overlap,
restores the accepted fixed wait, removes redundant consumer value scans under
the supported fault model, and centralizes pre-barrier bootstrap authority reads.

## Attempt 03 candidate

- Candidate: `105dc4bcc07500bf49edc909aa4ea6016160e476`.
- Intervention: restore the accepted fixed publication wait, keep all trusted
  producer value checks while removing duplicate consumer finiteness scans, and
  replace eight concurrent bootstrap authority setups with one rank-eight
  manifest plus per-Learner validation.
- Validation: all 53 affected tests, Ruff, all 11 static checks, diff check,
  exact config lock, and the 13-check clean detached preflight pass.
- Formal command: the exact detached candidate's `submit.sh normal adamw`, with
  this control root and active report root; one nine-node `debug-g` job for
  `00:25:00`.
- Evidence impact: baseline and prior valid attempts remain comparison sources;
  reader and bootstrap behavior require a fresh normal AdamW formal run and
  production readback.

Candidate `105dc4bcc07500bf49edc909aa4ea6016160e476` produced a valid
product-PASS run with loss `3.069300036430359`, training time
`625.6419010162354` seconds, ratios `1.0002308515969809` and
`1.003979940791417`, and score `1.003979940791417`. It is the third valid
unsuccessful attempt. Attempt 04 retains its reader optimization and accepted
optimizer schedule but moves bootstrap-manifest publication from rank eight to
the allocation operation that owns the exact request submissions.

## Attempt 04 design

- Intervention: retain the eight request UUIDs while initialization advances
  them to `submitted`, then publish the allocation-owned immutable manifest before
  MPI; rank wrappers only validate and consume it before their origin barrier.
- Measured basis: attempt 03 spent `10.368` seconds reconstructing this manifest
  after authority creation, while its first-actor-to-finalization interval was
  already `6.615` seconds faster than baseline.
- Validation scope: Experiment 05 allocation, wrapper, evidence, and static-
  validator owners; exact config lock and clean detached preflight. No production
  module or established pytest behavior owner changes.
- Formal evidence impact: baseline and prior attempts remain comparison sources;
  allocation-owned manifest identity, pre-barrier consumption, schedule, and
  performance require one fresh normal AdamW run and production readback.

Candidate `1db8cff7298f90d97f543cff9d98ba74bd670eea` produced a valid
product-PASS run with loss `3.070951371192932`, training time
`615.5385682582855` seconds, loss ratio and score `1.0007689925269114`, and time
ratio `0.9877669227572249`. It is the fourth valid unsuccessful attempt: the
manifest optimization remains accepted because time improved, but loss did not.

## Attempt 05 rejected transfer design

- Intervention: pack all structurally validated CPU tensors from one committed
  global into the canonical flat CPU vector and perform one requested device and
  dtype transfer, replacing 148 synchronous slice transfers per global load.
- Measured basis: attempt 04 recorded 195 global loads, representing 28,860
  synchronous host-to-device copies, and selected 131 contributions versus the
  baseline's 155.
- Validation scope: `fs_diloco/storage/tensor_codec.py`, its existing test owner,
  exact config lock, static validator, and clean detached preflight.
- Formal evidence impact: prior metric evidence remains applicable; packed-loader
  performance and the strict two-metric outcome require a fresh normal AdamW run
  and production readback.

The retained-artifact benchmark rejected this intervention before candidacy:
packing increased median load latency by `34.59%`. The implementation and current
Spec contract are removed, so it does not consume attempt 05.

## Attempt 05 current design

- Intervention: retain dimensional and equal-shape adapter validation but remove
  duplicate full-value scans over process-private, producer-validated inputs;
  retain the sole finiteness gate at local-update publication.
- Measured basis: one exact-size CUDA float32 scan costs `0.0008079` seconds at
  median, and the rebase path performs three per direct adoption.
- Validation scope: `fs_diloco/runtime/adoption.py`, its existing test owner,
  local-publication behavior owner, exact config lock, static validator, and clean
  detached preflight.
- Formal evidence impact: prior metric evidence remains applicable; the fault
  boundary and strict two-metric outcome require a fresh normal AdamW run and
  production readback.

Candidate `0c3e33d1b6dcfc963a21124049ea602e453c1854` produced a valid
product-PASS run with loss `3.0696551251411437`, training time
`621.6372404098511` seconds, loss ratio and score `1.0003465687570385`, and time
ratio `0.9975535826591424`. It is the fifth valid unsuccessful attempt.

## Attempt 06 design

- Intervention: copy each validated flat source slice directly into its indexed
  model parameter, allowing one `copy_` to perform dtype conversion instead of
  allocating a converted temporary followed by another copy.
- Measured basis: the actual 148-shape CUDA float32-to-bfloat16 benchmark reduced
  median installation latency from `0.0028370` to `0.0015162` seconds.
- Validation scope: `fs_diloco/modeling/param_index.py`, its existing test owner,
  exact config lock, static validator, and clean detached preflight.
- Formal evidence impact: prior metrics remain applicable; direct-copy runtime
  performance and the strict two-metric outcome require a fresh normal AdamW run
  and production readback.

The representative benchmark, focused dtype-conversion regression, all 6 tests
in the parameter-index owner, Ruff check and format check, all 11 Experiment 05
static checks, exact baseline-config lock, and `git diff --check` passed on
`mg0002`.

Candidate `34877d4170cd604970a2e12cf6a4b6f179aa9e74` is clean and detached,
has an empty AdamW-config diff from baseline `6fa11710`, and passed all 13 clean
preflight checks. Evidence: `preflight/candidate-34877d4-validation.json`.
Interactive allocation `3283924.opbs` finished in `00:08:29`, exit 0, with no
abnormal node. Prior formal evidence remains applicable under the recorded impact
analysis; attempt 06 requires one fresh normal AdamW formal run and readback.

Attempt 06 is PBS job `3283928.opbs`, run
`experiment05_e1_adamw_normal_20260903_054745`, submitted once at
`05:47:45+09:00` and started at `05:47:48+09:00` on nine distinct nodes. Its
intended create-only artifact is
`formal/20260903_054745_e1_adamw_normal.json`.

The create-only artifact and production readback are valid and product-PASS.
Loss `3.0684180855751038` and training time `596.082142829895` seconds yield
ratios `0.9999434393386327` and `0.9565448118054503`; the maximum score is
`0.9999434393386327 < 1.0`. This is the first strict success, at valid attempt 06,
so the optimization loop is closed without another submission. Evidence:
`formal/20260903_054745_e1_adamw_normal.json` and
`formal/readback-attempt06.log`.

The pre-move audit found 28 terminal job rows, six valid attempts, 11 formal
artifacts, 11 production readbacks, no active task job, no missing explicit run
input, no current requirement pending except the post-move `OPT-05` gate, and no
`git diff --check` error. `relocation.csv` inventories every current external and
immutable execution locator needed for final package relocation.

## Final package

- Authoritative Spec: `plans/DONE/experiment05-adamw-performance/spec.md`.
- Checked report package: `reports/checked/experiment05-adamw-performance/`.
- All 15 requirement rows resolve from the final locations and are PASS or
  SUPERSEDED; no current requirement is pending or failed.
- All 28 task job rows are terminal. The candidate checkout is clean, detached,
  pinned to `34877d4170cd604970a2e12cf6a4b6f179aa9e74`, and retains an empty
  AdamW-config diff from baseline `6fa11710`.
- Package paths, internal evidence locators, relocation targets, formal/readback
  counts, obsolete active paths, and `git diff --check` passed the post-move gate.
  Evidence: `validation/post-move-gate.log`.
- Finalization commit `F` deliberately is not recorded inside itself; the final
  handoff owns its identity.
