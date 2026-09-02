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
