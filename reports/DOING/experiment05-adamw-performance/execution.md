# Execution: Experiment 05 AdamW performance optimization

- Updated: `2026-09-03T01:37:29+09:00`
- Starting commit: `5504a77d`
- Branch: `work/experiment05-adamw-performance`
- Current phase: replacement baseline formal submission gate
- Workflow: `plans/workflow-v2.md`
- Authoritative input type: one Spec
- Authoritative Spec: `plans/DOING/experiment05-adamw-performance/spec.md`
- Spec state: committed in candidate `6fa11710`
- Control worktree: `/work/xg24i002/x10041/fsb_decoupled_diloco`
- Candidate checkout: `/work/xg24i002/x10041/fsb_decoupled_diloco-experiment05-adamw-performance-candidate` (clean and detached)
- Candidate `C`: `6fa11710`
- Records commit `R`: pending for current candidate; prior rejected-candidate record was `b79a0d3a`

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
