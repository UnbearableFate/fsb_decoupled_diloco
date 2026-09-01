# Model Retention Cleanup Failures

## 2026-09-01T16:57:00Z — Website reference generation unavailable

`npm test` stopped in the existing `reference:generate` step because the reference
coverage map omits `fs_diloco.runtime.syncer_observability` and
`fs_diloco.tools.evaluation`. The generator stopped before changing generated files.
This mismatch is outside the task scope. The repository policy also forbids the
generator's SHA-256 content-digest path, so it was not bypassed or rerun. The three
manually changed pages passed the repository ESLint command; runtime validation is
unaffected.

## 2026-09-01T17:22:00Z — Readback assertion corrected

The first production-readback command asserted that the total contribution-row
count was 196. The authority contains 198 total rows, 196 of which have published
payload paths; the immutable Experiment evidence had already reported the latter
count correctly. The command failed without changing the run or authority and is
retained in `formal/readback.log`. The corrected create-separate check in
`formal/readback-2.log` asserts both counts and passed. Classification:
validation-command error, not a product, harness, or experiment failure.
