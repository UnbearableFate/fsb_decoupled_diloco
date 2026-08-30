# Failures: spec-new-design-review-01

## 2026-08-31T07:03:00+09:00 — `eed9f0ff` — formatting gate

- Classification: low-cost validation failure.
- Evidence: `preflight/interactive-validation.log`.
- Result: Ruff format identified `fs_diloco/core/config.py`, `do_experiments/full_protocol/experiment05/harness_io.py`, and `do_experiments/full_protocol/experiment05/validate.py`.
- Resolution: formatted only those three changed files in allocation `3270089.opbs`; repeated Ruff format and lint checks passed.
- Impact: no behavioral test expansion or formal run was required.
