# Model Retention Cleanup Experiment Report

## Result

The requested cleanup behavior is implemented and Experiment 05 `normal` confirms
it. Formal job `3279706.opbs` ran once from clean detached candidate
`2dbdb947f5a087965884a70ddf7b65066f1c7863`, exited with scheduler status 0, and
published valid product-PASS evidence.

| Scenario | Evidence | Version | Time (s) | Final mean loss | Retained globals | Retained updates | Result |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `normal` | `formal/20260902_020221_e1_normal.json` | 25 | 776.5298478603363 | 0.28999223836413424 | 2 files, final pair | 0 | valid, PASS |

The time is finite and strictly below `1200.0`; the loss is finite and strictly
below `3.15`. All 9 actors exited, all validity conditions are true, and the error
list is empty. Authority retains 196 published contribution paths after their update
files are removed.

## Implementation and design

- Syncer cleanup runs only after normal global CAS and retains `G-1` plus `G`.
  After finalized terminal control, it retains only the final global weight and
  outer-state pair.
- Learners remove only their own updates with base at most `G-2` after reading `G`;
  at the terminal horizon they remove all of their updates before acknowledgement.
- Cleanup uses canonical version directories, descriptor-relative no-follow
  deletion, regular-file filtering, and no authority handle or SQL mutation.
- Stale-epoch cleanup preserves the same two-version normal window.
- Final run analysis validates the retained current global pair and exposes
  contribution paths as historical authority metadata after update deletion.

No migration, compatibility shim, new configuration, new authority table, or new
dependency was introduced.

## Validation

- Interactive job `3279704.opbs`: changed-file Ruff formatting and lint, Python
  compilation, Experiment 05 static validation, PBS shell syntax, and 69 affected
  tests all passed. Website ESLint also passed.
- Candidate C1 and successor candidate
  `778cf0009abb1c4c1af07bb6e97bb3a3958c24a7` each passed the detached 12-check
  prepare-only preflight.
- Interactive job `3279736.opbs`: Ruff, all 9 analysis tests, whitespace, and
  production-reader readback of the explicit formal run root passed.

The successor candidate only changes the read-only summary needed to represent the
already required file-retention contract. It does not affect runtime cleanup,
configuration, formal inputs, product gates, or evidence construction. Under the
repository's impact-based rerun policy, the valid C1 formal result remains applicable
and the workload was not rerun solely for source identity.

## Failures, risks, and compatibility

There was no invalid, product-failing, canceled, or repeated formal run. The first
readback assertion confused 198 total contribution rows with 196 rows having
published paths; the corrected separate readback passed. Full website build/test is
unavailable because of an unrelated pre-existing reference coverage mismatch and
the repository's prohibition on the generator's digest path; the changed pages pass
ESLint.

Each product metric is one formal observation, so no variance or performance trend
is claimed. Cleanup failures are observable through actor telemetry but remain
best-effort so successfully committed authority is never rolled back by file
deletion. The current design intentionally leaves historical contribution paths in
SQLite after their update files are deleted. There is no accepted product
limitation, deferred implementation, unresolved product failure, or remaining
experiment action; the website build limitation is recorded above.
