# Failures: spec-new-design-review-01

## 2026-08-31T07:03:00+09:00 — `eed9f0ff` — formatting gate

- Classification: low-cost validation failure.
- Evidence: `preflight/interactive-validation.log`.
- Result: Ruff format identified `fs_diloco/core/config.py`, `do_experiments/full_protocol/experiment05/harness_io.py`, and `do_experiments/full_protocol/experiment05/validate.py`.
- Resolution: formatted only those three changed files in allocation `3270089.opbs`; repeated Ruff format and lint checks passed.
- Impact: no behavioral test expansion or formal run was required.

## 2026-08-31T07:08:55+09:00 — `793c64aa` — candidate preflight host gate

- Classification: harness-failure; rejected candidate, non-formal.
- Evidence: `preflight/candidate-793c64aa-validation.json` and `preflight/interactive-validation.log`.
- Earliest failure: the actual prepare-only `submit.sh` entry rejected `mg0006` with `Run this script on a Miyabi login host.`
- Diagnosis: the new prepare-only mode inherited the formal submission host gate even though workflow v2.1 requires dependency-complete candidate preflight in a PBS compute allocation.
- Correction: split the host contract. Formal mode remains login-only without `PBS_JOBID`; prepare-only mode requires an allocated `mg<number>` host with `PBS_JOBID` and never reaches `qsub`.
- Prior evidence: focused pytest, Ruff, static validator checks, and candidate checks preceding formal submission remain applicable. The failed candidate is not formal-ready.

## 2026-08-31T07:34:00+09:00 — `bad45cf9` — task-range whitespace gate

- Classification: evidence-format validation failure after the first finalization commit.
- Evidence: `git diff --check eed9f0fff86d..bad45cf962bab57fdb8f577cd212f0620a9fa6e4` reported two trailing-space lines copied from module-list output in `preflight/interactive-validation.log`.
- Correction: removed only the two trailing whitespace suffixes from the non-formal log. No code, configuration, harness, test, acceptance, metric, or formal evidence changed.
- Validation: repeated the task-range whitespace gate before creating the replacement finalization commit. Runtime checks and the formal scenario remain applicable.
