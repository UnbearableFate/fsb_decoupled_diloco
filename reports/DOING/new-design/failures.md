# new-design failure record

## 2026-08-30T19:39:41+09:00 — Initialization (`b6681c4`)

No correctness, validity, scheduling, infrastructure, or resource failure has been observed. No runtime validation has yet been attempted.

## 2026-08-30T20:23:42+09:00 — Phase 1 validation corrections (`92230b41`, worktree-only)

- Interactive `qsub -I` returned exit status 32 before allocation. Classification: infrastructure/interface-invalid for this client path. No test ran and no product conclusion was drawn. Validation switched to bounded one-node direct PBS jobs with explicit queue, group, walltime, and output paths.
- Job `3267149.opbs` exited with status 1 and its `/tmp` output was not available on the login host. Classification: evidence-path invalid. It was not used as validation evidence; subsequent jobs wrote under the tracked report root.
- Job `3267152.opbs` found one Ruff `F841` in the new data-artifact test. Classification: product-source validation failure. The unused test assignment was removed; later Ruff checks passed.
- Job `3267154.opbs` passed Ruff and 82 tests but failed one config test because the test expected `runs/<id>` while the established repository default is `runs/fs_diloco/<id>`. Classification: test/harness failure. The inference source and expectation were corrected, and job `3267157.opbs` passed the affected test.
- Job `3267160.opbs` reported 11 files needing Ruff formatting. Classification: expected-red static validation. Job `3267165.opbs` applied the mechanical format and passed Ruff plus the then-affected 24 tests.

These failures did not invalidate later passing evidence. No check was weakened, no timeout was increased, and no unchanged failing job was resubmitted as evidence.
