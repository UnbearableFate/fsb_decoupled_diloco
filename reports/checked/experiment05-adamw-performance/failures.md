# Failures: Experiment 05 AdamW performance optimization

Recorded execution and evidence failures follow.

## 2026-09-03T01:26:38+09:00 — Candidate-prefix record correction

- Classification: records-only evidence-index error; no PBS submission occurred.
- The first candidate gate entry transcribed the first eight commit characters as
  `29a8098d`; `git rev-parse HEAD` showed the correct value is `29a80984`.
- Corrected `execution.md`, `progress.md`, and `jobs.csv` before creating the
  pre-submission records commit. Candidate content and preflight evidence were
  unaffected.

## 2026-09-03T01:31:12+09:00 — Baseline job never entered workload

- Classification: `infra-invalid`, canceled before start; does not count as the
  baseline or an optimization attempt.
- Candidate: `29a80984`; job: `3283634.opbs`; requested queue: `regular-g`;
  assigned destination: `small-g`; requested walltime: `00:25:00`.
- PBS predicted start: `2026-09-03T14:58:10+09:00`, with only 6 regular nodes free
  for the 9-node request. `qalter -q debug-g` failed with permission denied and did
  not change the job.
- The task-owned queued job was then canceled. `tracejob` records the delete
  request at `2026-09-03T01:31:02+09:00`; no runtime artifact or evidence exists.
- Next action: select `debug-g` in the candidate-owned submitter, repeat the
  smallest shell/static/preflight checks, establish a replacement candidate, and
  submit exactly once.

## 2026-09-03T01:53:18+09:00 — Interactive ledger row recorded after submission

- Classification: workflow record-order error; runtime and baseline evidence are
  unaffected.
- Interactive allocation `3283678.opbs` was submitted at `01:51:45+09:00` for
  baseline production readback and attempt-01 validation before its `jobs.csv`
  row was pre-created. PBS live state supplied the exact job, queue, host, and
  timestamps, and the row was reconstructed while the allocation remained live.
- The allocation target and command were task-owned and bounded, and the baseline
  production readback passed. Every later PBS submission must again have its row
  pre-created before `qsub`.

## 2026-09-03T01:58:24+09:00 — Unaccepted candidate commit after check failure

- Classification: pre-candidate record-format failure; no formal submission used
  the affected commit.
- `git diff --cached --check` reported two trailing-space lines copied from
  Environment Modules output in generated `validation/interactive-03.log`, but
  the shell was not fail-fast and continued to create commit `a123103`.
- Removed only those two generated trailing-space suffixes. Commit `a123103` is
  retained in history but is not an accepted candidate; the corrected successor
  must pass `git diff --check` before detached preflight.

## 2026-09-03T02:29:17+09:00 — Attempt 01 blocked by stale startup global

- Classification: `product-failure`; immutable formal status `INVALID`; not a
  valid optimization attempt and does not count toward the maximum 15.
- Candidate `4af7b08`; job `3283697.opbs`; run
  `experiment05_e1_adamw_normal_20260903_020121`; evidence
  `formal/20260903_020121_e1_adamw_normal.json`.
- Rank 5 registered normally but held the genesis path while compiled-model
  construction ran. Normal two-version cleanup deleted genesis before its load.
  Startup missing-artifact recovery retried that obsolete path for the full 180
  seconds and exited 1 with `FileNotFoundError`.
- The other seven Learners and Syncer reached global 25, with diagnostic-only
  target validation loss `3.070747580528259`; this is not a formal metric and is
  excluded from scoring. Stream 5 never acknowledged Terminal. Its scheduler ID
  was the shared still-running allocation job, so hard-crash resolution could not
  complete and authority remained `draining` until the wrapper timeout.
- PBS finished after `00:23:38`, exit 1, with no abnormal nodes. The create-only
  failure artifact reports `allocation_runner_completed=false`, no formal
  metrics, invalidity, and product failure.
- Root cause and corrective contract are recorded in the
  `2026-09-03T02:29:17+09:00` progress adjustment. The next action is a fresh
  current-global read after model construction and on each startup missing-path
  retry, followed by the smallest affected validation and a replacement formal
  candidate. Do not resubmit `4af7b08` unchanged.

## 2026-09-03T03:01:09+09:00 — Attempt 01 replacement omitted direct loader

- Classification: `product-failure`; immutable formal status `INVALID`; not a
  valid optimization attempt and does not count toward the maximum 15.
- Candidate `3bf5614`; job `3283753.opbs`; run
  `experiment05_e1_adamw_normal_20260903_023558`; evidence
  `formal/20260903_023558_e1_adamw_normal.json`.
- The startup repair replaced the existing `_load_global_into_model` method. All
  eight Learners started, then eventually failed with `AttributeError` when a
  normal direct replacement called that now-missing method. The Syncer reached
  G=9 before losing the last quorum.
- PBS finished after `00:23:37`, exit 1, with no abnormal nodes. Authority could
  not finalize, so the create-only artifact has null metrics and
  `allocation_runner_completed=false`.
- Root cause, clarified contract, affected test, and selective rerun are recorded
  in the `2026-09-03T03:01:09+09:00` progress entry. Do not resubmit candidate
  `3bf5614` unchanged.

## 2026-09-03T03:03:02+09:00 — Interactive resource request rejected

- Classification: submission-only infrastructure error; no PBS job was created
  and no runtime validation started.
- The pre-created `validation-05` request placed `ngpus=1` inside the
  `interact-g` select specification. PBS rejected that queue-specific resource
  form with exit 4.
- The replacement `validation-06` row was pre-created before retrying with the
  established `interact-g` one-chunk request, where the queue supplies the GPU.
- That corrected resource request was also rejected before job creation because
  it omitted Miyabi's required `-W group_list=xg24i002`; `validation-06` records
  exit 32. The `validation-07` replacement adds the explicit task group.

## 2026-09-03T03:21:33+09:00 — Attempt 01 excluded by normal-start window

- Classification: formal-validity failure with product pass; invalid and not
  counted as an optimization attempt.
- Candidate `808f5c9`; job `3283775.opbs`; run
  `experiment05_e1_adamw_normal_20260903_030944`; immutable evidence
  `formal/20260903_030944_e1_adamw_normal.json`.
- Rank 3's actor child started `25.430` seconds after the scenario barrier origin,
  beyond the normal schedule's seven-second late boundary. Consequently
  `learner_start_schedule_observed=false` and
  `simultaneous_start_dispersion_bounded=false`; all other validity conditions and
  all product gates passed.
- The finalized loss `3.068465378284454` and training time
  `613.5129899978638` are diagnostic only and excluded from scoring. Preserve the
  artifact, verify it through production readers, and rerun unchanged candidate
  `808f5c9`; no code or configuration adjustment is supported by this evidence.

## 2026-09-03T03:35:46+09:00 — Repeated normal-start schedule invalidity

- Classification: repeated formal-validity failure with product pass; invalid and
  not counted as an optimization attempt.
- Candidate `808f5c9`; job `3283777.opbs`; run
  `experiment05_e1_adamw_normal_20260903_032430`; immutable evidence
  `formal/20260903_032430_e1_adamw_normal.json`.
- `mg0037` again completed the MPI barrier normally but launched its Learner child
  only after the post-origin bootstrap-request read delayed it to `25.077` seconds
  after origin. The same two schedule conditions are false; all other validity
  conditions, actor exits, authority finalization, and product gates passed.
- PBS finished after `00:10:55`, exit 0, with no abnormal nodes. Diagnostic loss
  `3.0683497381210327` and time `616.970231294632` are excluded from scoring.
- The exact recurrence disproves another unchanged rerun. The controlled
  `2026-09-03T03:35:46+09:00` adjustment moves immutable request lookup before the
  barrier without relaxing any schedule or product gate.

## 2026-09-03T05:11:27+09:00 — Repeated interactive resource request error

- Classification: submission-only infrastructure error; no PBS job was created
  and no runtime validation started.
- The pre-created `validation-13` request incorrectly specified the read-only
  `ngpus` resource separately for `interact-g`. PBS rejected it with exit 155.
- The error repeated the already recorded queue constraint from `validation-05`.
  Replacement `validation-14` is pre-created and uses only the established
  one-chunk `interact-g` request plus the required task group. No formal run or
  optimization-attempt count is affected.
