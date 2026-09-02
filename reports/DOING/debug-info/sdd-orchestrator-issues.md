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

## 2026-09-02T17:41:30+09:00 — Validation Runner substituted content assertions

- Affected workflow: generated-reference content gate in interactive attempt
  `debug-info-interactive-01`.
- Expected behavior: run the assigned forbidden-term search and assert generated modules through
  each manifest row's `module` key.
- Observed behavior: after both generation passes and byte comparisons succeeded, the Runner ran
  broad exploratory searches instead of the assigned forbidden-term check, then queried nonexistent
  manifest `name` keys and produced an invalid list of `None` values.
- Impact: generated artifacts and both successful byte comparisons remain valid. The exploratory
  output does not satisfy or invalidate the separate content gate, and no repository or scheduler
  state changed beyond the expected generated files.
- Correction: the Coordinator supplied exact assertions for schema, source revision, current and
  removed module identities, forbidden digest terms, and authority-only removed fields, and barred
  further command substitution before the site build.
- Suggested orchestrator improvement: execution envelopes should carry executable assertion text or
  a checked script path, and Runners should require Coordinator approval before replacing a requested
  assertion with exploratory logic.

Evidence: `validation/interactive-01.log`.

## 2026-09-02T17:43:50+09:00 — Coordinator supplied the wrong generated source-revision invariant

- Affected workflow: corrected generated-reference content gate in interactive attempt
  `debug-info-interactive-01`.
- Expected behavior: compare `sourceRevision` with the generator's documented source-tree identity.
- Observed behavior: the Coordinator required equality with current `HEAD`, but
  `_source_revision()` intentionally records the latest commit that changed `fs_diloco`. The
  manifest correctly contained implementation commit `49029d86fe05172965649254d3d538a8a0f35918`, while
  current `HEAD` also included a documentation-only correction.
- Impact: the assertion failed without changing artifacts or scheduler state. The failure does not
  invalidate the deterministic generation results or other independent assertions.
- Correction: derive the expectation with the generator's exact
  `git log -1 --format=%H -- fs_diloco` command and rerun the scoped content gate.
- Suggested orchestrator improvement: validation envelopes should derive expected generated
  metadata from the implementation that owns its semantics, instead of assuming a generic current-
  checkout identity.

The Runner also annotated an earlier Python assertion traceback as exit 0. That annotation is invalid
evidence; the corrected envelope requires real process exit codes before promotion.

Evidence: `failures.md`, `website/scripts/generate_reference.py`, and
`validation/interactive-01.log`.

## 2026-09-02T17:45:33+09:00 — Coordinator omitted the project Python from the site build

- Affected workflow: generated-reference site-build gate in interactive attempt
  `debug-info-interactive-01`.
- Expected behavior: let the build's generation phase use the validated project Python.
- Observed behavior: the Coordinator requested bare `npm run build`. Its nested generator therefore
  used the host's default `python3`, which does not support `zip(strict=...)`, and failed before the
  frontend build.
- Impact: no generated content or scheduler state was damaged; the prior two generation passes,
  byte comparisons, forbidden-term search, and corrected content assertions remain independently
  valid.
- Correction: rerun only the build with `PYTHON_BIN=../.venv/bin/python` from `website/`.
- Suggested orchestrator improvement: propagate validated interpreter/environment bindings through
  nested package-script gates, not just direct script invocations.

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
