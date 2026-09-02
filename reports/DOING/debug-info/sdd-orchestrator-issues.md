# SDD orchestrator issues — debug-info

## 2026-09-02T17:15:02+09:00 — Validation Runner handoff and order deviation

- Affected workflow: Coordinator-owned interactive validation Runner for
  `debug-info-interactive-01`.
- Expected behavior: report the allocated PBS job ID and host immediately, then run the focused
  pytest command before Ruff and preserve the allocation at the first failure.
- Observed behavior: the Runner started `3282202.opbs` on `mg0046` but did not send the immediate
  handoff. It then ran Ruff before pytest. `ruff check` passed and `ruff format --check` found 10
  unformatted task paths. Despite the stop-on-first-failure instruction, it continued to the full
  focused pytest command before receiving the Coordinator's correction.
- Impact: no scheduler or formal-evidence state was lost. The jobs row was pre-created, the
  Coordinator recovered the live identity with plain `qstat`, and the allocation remained live.
  The changed check order and continued test run do not promote either failed gate to valid
  evidence.
- Correction: the Coordinator recorded the allocation identity and failure, then issued a bounded
  follow-up to format only the 10 reported paths, rerun both Ruff gates, and resume the originally
  scoped checks in the same allocation.
- Suggested orchestrator improvement: require the Runner to acknowledge allocation identity,
  command order, and stop conditions as separate handoff events before executing validation, so
  the Coordinator can detect a missing handoff, reordered gate, or continued execution
  immediately.

Evidence: `jobs.csv`, `failures.md`, and `validation/interactive-01.log`.

## 2026-09-02T17:30:06+09:00 — Validation Runner path-fidelity deviation

- Affected workflow: post-correction Ruff gates in interactive attempt
  `debug-info-interactive-01`.
- Expected behavior: derive the 28 changed Python paths from Git and check those existing paths.
- Observed behavior: the Runner passed the nonexistent `fs_diloco/run_initializer.py` instead of
  `fs_diloco/storage/run_initializer.py` to `ruff format --check`. The same gate correctly found
  that the newly edited `tests/runtime/test_monitor.py` needed formatting, so the combined command
  failed before pytest.
- Impact: no runtime or scheduler state changed, and the failed invocation is retained as negative
  evidence. It cannot satisfy the format gate.
- Correction: the Coordinator authorized formatting only `tests/runtime/test_monitor.py`, required
  both Ruff commands to derive existing changed Python paths directly from Git, and preserved the
  stop-on-first-failure condition.
- Suggested orchestrator improvement: require execution Runners to echo and validate every resolved
  path list before a gate, particularly when a Coordinator delegates a dynamically derived list.

Evidence: `failures.md` and `validation/interactive-01.log`.

## 2026-09-02T17:32:47+09:00 — Coordinator supplied a nonexistent validation path

- Affected workflow: final shell-syntax gate in interactive attempt
  `debug-info-interactive-01`.
- Expected behavior: syntax-check the actual Experiment 05 launcher files.
- Observed behavior: the Coordinator's command named
  `do_experiments/full_protocol/experiment05/run.sh`, which does not exist. The real PBS wrapper is
  `run_experiment.pbs`; `bash -n` returned 127 after trying the missing path.
- Impact: no repository, scheduler, or formal-evidence state changed. Earlier passing gates remain
  independently valid, while this failed combined invocation cannot satisfy the Experiment 05
  shell-syntax gate.
- Correction: the Coordinator inspected the experiment file list and issued a corrected gate for
  `submit.sh` and `run_experiment.pbs` only.
- Suggested orchestrator improvement: resolve and validate delegated command paths against the
  candidate tree before transmitting an execution envelope to a Runner.

Evidence: `failures.md` and `validation/interactive-01.log`.
