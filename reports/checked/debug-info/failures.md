# Debug-info failures

No correctness, validity, scheduler, cleanup, or evidence failures recorded as of initialization on 2026-09-02 (`47553553`, worktree-only).

## 2026-09-02T17:15:02+09:00 — Unsupported scheduler query (`d181941`, worktree-only)

- Command: `qstat -u x10041`.
- Result: the Miyabi `qstat` implementation rejected the unsupported `-u` option and printed usage; no scheduler state changed.
- Correction: plain `qstat` immediately confirmed interactive attempt `3282202` was `RUNNING` in `interact-g_n1` from 17:12:17 JST.
- Classification: control-plane command error only; it does not affect allocation validity or candidate evidence.

## 2026-09-02T17:14:59+09:00 — Initial Ruff format gate (`d181941`, worktree-only)

- Environment: interactive job `3282202.opbs` on `mg0046`, Python 3.13.13, Ruff 0.15.21.
- Result: change-scoped `ruff check` passed, but `ruff format --check` reported 10 modified Python paths needing canonical formatting and returned 123. No pytest, validator, or formal workload had run.
- Correction: Coordinator authorized the same execution-only Runner to format exactly those 10 reported paths, then rerun both Ruff gates before continuing the planned checks.
- Classification: pre-candidate formatting failure; it is retained in `validation/interactive-01.log` and cannot satisfy validation by itself.

## 2026-09-02T17:19:05+09:00 — Initial focused pytest gate (`d181941`, worktree-only)

- Environment: interactive job `3282202.opbs` on `mg0046`; the Runner ran the command despite the preceding format-gate stop condition, then repeated it after formatting.
- Result: both invocations reported 2 failures and 183 passes.
- Pre-existing failure: unchanged `tests/test_config.py::test_repository_configs_use_the_current_strict_schema` includes the already-tracked lm-eval configuration `configs/evaluation/gpt2_causal_0shot.yaml` in its runtime-config glob. The unchanged test and input both exist at `P`; this task will not modify production behavior or the unrelated test to mask it.
- Task failure: `tests/runtime/test_terminal_service.py::test_invalid_finalization_enters_error_without_changing_participant` retained the superseded requirement that finalization fail when no Learner loss report exists. The adjusted current contract intentionally removed that dependency; Code Agent is revising the existing test owner to assert successful time-only finalization.
- Correction: after the Code-owned test correction, rerun the two directly affected test files first, then the focused set while excluding only the named pre-existing configuration case. Retain the unfiltered failures as negative evidence.
- Classification: one unrelated pre-existing test failure and one obsolete task-owned test expectation; neither invocation satisfies the pytest gate.

## 2026-09-02T17:30:06+09:00 — Post-correction Ruff path error (`d181941`, worktree-only)

- Environment: interactive job `3282202.opbs` on `mg0046`.
- Result: `ruff check` passed. `ruff format --check` received the nonexistent
  `fs_diloco/run_initializer.py` instead of `fs_diloco/storage/run_initializer.py` and also
  reported the newly edited `tests/runtime/test_monitor.py` as needing formatting; the command
  returned 2 before pytest.
- Correction: format only the reported task-owned test, then derive the exact existing changed
  Python paths from Git and rerun both Ruff gates before tests.
- Classification: execution-command error plus a bounded task formatting failure; retained as
  negative evidence and reported in `sdd-orchestrator-issues.md`.

## 2026-09-02T17:32:47+09:00 — Experiment 05 shell-gate path error (`d181941`, worktree-only)

- Environment: interactive job `3282202.opbs` on `mg0046`.
- Result: the Coordinator-supplied `bash -n` command named nonexistent Experiment 05 `run.sh`, so
  the combined invocation returned 127 before it could satisfy the shell gate.
- Correction: repository file inspection identified `run_experiment.pbs` as the actual wrapper;
  rerun the gate for it and `submit.sh`.
- Classification: Coordinator orchestration command error only; no runtime or scheduler state
  changed, and the issue is also recorded in `sdd-orchestrator-issues.md`.

## 2026-09-02T17:36:17+09:00 — First generated-reference gate (`49029d8`)

- Environment: interactive job `3282202.opbs` on `mg0046`.
- Result: the generator stopped with a documentation-coverage mismatch because the existing current
  module `fs_diloco.tools.evaluation` had no entry in either generator-owned module documentation
  map. No generated output was published.
- Correction: add the two required documentation entries in the generator, then rerun generation,
  bytewise determinism comparison without hashing, content assertions, and the site build.
- Classification: task integration failure exposed by the required generated-reference gate; no
  runtime or scheduler state changed.

## 2026-09-02T17:41:30+09:00 — Invalid generated-content inspection (`5233698`)

- Environment: interactive job `3282202.opbs` on `mg0046`.
- Result: after two successful deterministic generation passes, the Runner substituted exploratory
  searches for the assigned content gate and queried nonexistent manifest `name` keys, yielding an
  invalid list of `None` values.
- Correction: run exact forbidden-term, schema, revision, module-presence, removed-module, and
  authority-field assertions before the site build.
- Classification: invalid evidence attempt only; the generated artifacts and prior bytewise
  comparisons remain valid, and the orchestration deviation is recorded separately.

## 2026-09-02T17:43:50+09:00 — Wrong source-revision assertion (`5233698`)

- Environment: interactive job `3282202.opbs` on `mg0046`.
- Result: the Coordinator required generated `sourceRevision` to equal current `HEAD`; the generator
  deliberately records the latest commit touching `fs_diloco`, so the otherwise-correct manifest
  held implementation commit `49029d86fe05172965649254d3d538a8a0f35918` and the assertion failed.
- Correction: use `_source_revision()`'s exact source-tree Git query for the expectation, retain all
  other scoped assertions, and then run the site build.
- Classification: Coordinator orchestration assertion error only; generated artifacts and prior
  deterministic byte comparisons remain unchanged.

## 2026-09-02T17:45:33+09:00 — Site build used the wrong Python (`5233698`)

- Environment: interactive job `3282202.opbs` on `mg0046`.
- Result: bare `npm run build` invoked its nested generator with the host default `python3`, which
  lacks support for `zip(strict=...)`; it failed before frontend compilation.
- Correction: rerun the same build with `PYTHON_BIN=../.venv/bin/python` from `website/`.
- Classification: Coordinator environment-binding error only; prior generated-reference gates
  remain valid and the issue is also recorded in `sdd-orchestrator-issues.md`.

## 2026-09-02T17:54:08+09:00 — First two candidate-preflight attempts (`d89c2d8`)

- Environment: interactive job `3282202.opbs` on `mg0046`.
- Result: the Runner invoked the relative validator path from the control worktree twice, so both
  `formal_submission_preflight` and `baseline_submission_preflight` rejected identical candidate and
  control roots. It continued after the first failure and overwrote the first failed stdout artifact
  at `preflight/candidate-validation.json`.
- Correction: retain that file as invalid evidence; run one new attempt through the candidate's
  absolute validator path and a separately absent create-only attempt-03 path.
- Classification: invalid preflight evidence and an unrecoverable first stdout artifact caused by
  Runner path/stop/create-only violations. No allocation beyond the existing interactive job and no
  product run, log root, or formal evidence was created.

## 2026-09-02T17:57:30+09:00 — Unsupported terminal-history queries (`d89c2d8`)

- Scheduler target: completed interactive job `3282202.opbs`.
- Result: this Miyabi `qstat` rejected both `-xf` and `-x -f` historical variants with exit 2. Plain
  `qstat -f 3282202.opbs` then reported no unfinished job, and the interactive shell had exited
  cleanly.
- Correction: record the supported live-state reconciliation, exact shell exit time, and absence of
  an unfinished job; do not claim unavailable historical fields.
- Classification: scheduler-interface limitation during reconciliation; validation and preflight
  evidence are unaffected.

## 2026-09-02T18:27:09+09:00 — First formal production-reader call (`d89c2d8`)

- Verification action: call the production immutable evidence reader after formal job terminal
  reconciliation.
- Result: the Verification role passed a string where `read_immutable_json` requires a `Path`; the
  call raised before opening the evidence artifact.
- Correction: call the same production reader with the required `Path`. The corrected guarded read
  succeeded and independently established all 43 validity conditions and all 5 product gates.
- Classification: caller misuse only; no artifact, product run, or scheduler state changed, and the
  failed call is not promoted as readback evidence.
