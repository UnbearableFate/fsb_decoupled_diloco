# Progress: Experiment 05 AdamW performance optimization

## 2026-09-03T01:14:13+09:00 — Initialization (`5504a77d`)

- Created the independent branch `work/experiment05-adamw-performance` from the
  clean starting commit.
- Recorded one authoritative Spec at
  `plans/DOING/experiment05-adamw-performance/spec.md` and initialized the workflow
  records.
- Classified the prior `20260902_233215` normal run as not reusable for this task's
  baseline: it used candidate `10115837`, the Muon profile, and W&B online, while
  the current contract requires AdamW and W&B disabled. Its formal evidence also
  did not retain final validation loss.
- Established the optimization envelope: baseline excluded, 1–15 valid attempts,
  strict improvement in both final validation loss and training time through the
  composite maximum-ratio score, and no best-result fallback.

## Attempt ledger

| ID | Hypothesis | Candidate | Validity | Final val loss | Training time (s) | Score | Decision |
|---|---|---|---|---:|---:|---:|---|
| baseline | Current AdamW implementation with locked observability config | 6fa11710 | pending | — | — | — | pending |

## 2026-09-03T01:22:51+09:00 — Measurement contract validated (`5504a77d`, worktree-only)

- Updated the AdamW profile to keep validation and detail debug enabled while
  disabling W&B.
- Extended create-only formal evidence format 4 with
  `metrics.target_validation_loss`, sourced from the unique complete target
  Syncer cycle.
- Added an executable strict composite-score oracle and profile-aware W&B
  validity check. The AdamW profile must have W&B disabled; the existing Muon
  profile still requires W&B online.
- Validation allocation `3283609.opbs` on `mg0021` passed Ruff, Experiment 05's
  11-check static validator, and `git diff --check`. Evidence:
  `validation/interactive-01.log`.

## 2026-09-03T01:25:00+09:00 — Baseline candidate accepted (`29a80984`)

- Created a clean detached checkout at
  `/work/xg24i002/x10041/fsb_decoupled_diloco-experiment05-adamw-performance-candidate`.
- Candidate `29a80984` passed the executable detached-candidate preflight, including
  the actual scenario materializer, production loader, `submit.sh` prepare-only
  paths, dependency imports, immutable publication probes, and strict metric
  boundary probes. Evidence: `preflight/candidate-validation.json` and
  `validation/interactive-01.log`.
- Interactive allocation `3283609.opbs` ended normally with exit status 0 after
  `00:03:39`; it is retained as valid validation evidence.

## 2026-09-03T01:28:24+09:00 — Baseline submitted (`29a80984`)

- Records commit `R` is `b79a0d3a`.
- Submitted the clean detached candidate through `submit.sh normal adamw` as PBS
  job `3283634.opbs`, requesting nine nodes and `00:25:00` in `regular-g`.
- PBS assigned destination `small-g`; the job is queued. This is the baseline and
  does not consume one of the 15 optimization attempts.

## 2026-09-03T01:31:12+09:00 — Queued baseline canceled before workload (`29a80984`)

- PBS predicted a `2026-09-03T14:58:10+09:00` start for job `3283634.opbs`
  because `regular-g` had only 6 free nodes for a 9-node request.
- An attempted queued-job move to `debug-g` was rejected with permission denied;
  the job remained queued and unchanged.
- After re-confirming the task-owned job identity and queued state, canceled it.
  `tracejob` records the delete request; no host, run root, allocation log, or
  formal evidence was created, so the run is `infra-invalid` and does not count as
  the baseline or an optimization attempt.
- Current `debug-g` capacity and the valid prior `00:13:40` normal runtime support
  a nine-node `00:25:00` request. Updated the candidate-owned submitter and PBS
  directive to use `debug-g`; this changes only queue placement and requires a
  replacement candidate and preflight, not a training-config change.
- The affected Experiment 05 static validator passed all 11 checks on `mg0003` in
  interactive allocation `3283636.opbs`. Evidence:
  `validation/interactive-02.log`.

## 2026-09-03T01:37:29+09:00 — Replacement baseline candidate accepted (`6fa11710`)

- Candidate `6fa11710` retains the exact AdamW config from `29a80984`; its only
  formal-procedure changes select `debug-g` and expose/assert the exact queue and
  walltime in prepare-only output.
- The clean detached checkout passed all 13 preflight checks. Evidence:
  `preflight/candidate-6fa11710-validation.json` and
  `validation/interactive-02.log`.
- Interactive validation allocation `3283636.opbs` ended with exit status 0 after
  `00:04:03`.
