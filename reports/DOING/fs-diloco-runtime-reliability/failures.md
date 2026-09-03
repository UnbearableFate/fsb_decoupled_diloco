# FS-DiLoCo runtime reliability failures

The following worktree validation failures were retained and resolved before candidacy:

- Initial monitor integration exposed 13 then 1 focused test failures from incomplete runtime wiring; the canonical monitor lifecycle and test doubles were corrected and the affected owners passed.
- The first Experiment 05 static validation exposed a missing bootstrap-reservation barrier parent; Launcher ordering was corrected and all 11 validator checks passed.
- Edit-time Python compilation and Ruff found syntax defects and two unused imports; all were corrected before any candidate checkpoint.
- One generator invocation used an unsupported `--check` option, and one pytest invocation named nonexistent `tests/storage/test_atomic_io.py`; both were command-selection errors and produced no product evidence.
- An explicit mixed root/storage pytest invocation yielded 65 fixture setup errors because it bypassed the storage test owner's conftest discovery. The established `pytest -q tests` workflow passed all 413 tests, classifying the earlier result as an invalid invocation rather than a product failure.
- Seven analysis tests initially retained obsolete nested update fixtures. The fixtures were migrated to the current flat UUID layout and both the affected set and complete suite passed.
- A first website run passed the build and 21 tests but failed two checks: the intentionally deferred source-revision pin was stale and two new class links lacked `kind="class"`. Both were corrected after implementation checkpoint `5a3cef9`; lint and all 23 website tests then passed.
- A focused rerun after eliminating the obsolete service `telemetry` parameter initially had seven incomplete test doubles/positional expectations. Tests were aligned to the single optional monitor interface; the affected 81 tests, 10 storage cleanup tests and subsequent complete 413-test suite passed.
- Detached candidate attempt `38e9f0fe` passed its executable preflight, but a subsequent documentation audit found a stale requirement to run all seven scenarios and perform three to five baseline-relative optimization attempts. The candidate was rejected before records commit `R` or any formal submission; only README/RUNBOOK/ADR wording was corrected for the replacement candidate.

No PBS scheduling, formal-scenario, resource, or immutable-evidence failure has occurred. Formal Experiment 05 evidence has not yet been submitted.
