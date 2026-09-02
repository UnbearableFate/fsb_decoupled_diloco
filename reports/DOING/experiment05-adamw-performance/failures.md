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
