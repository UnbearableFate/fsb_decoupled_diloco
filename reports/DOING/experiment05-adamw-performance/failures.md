# Failures: Experiment 05 AdamW performance optimization

Recorded execution and evidence failures follow.

## 2026-09-03T01:26:38+09:00 — Candidate-prefix record correction

- Classification: records-only evidence-index error; no PBS submission occurred.
- The first candidate gate entry transcribed the first eight commit characters as
  `29a8098d`; `git rev-parse HEAD` showed the correct value is `29a80984`.
- Corrected `execution.md`, `progress.md`, and `jobs.csv` before creating the
  pre-submission records commit. Candidate content and preflight evidence were
  unaffected.
