# Model Retention Cleanup Failures

## 2026-09-01T16:57:00Z — Website reference generation unavailable

`npm test` stopped in the existing `reference:generate` step because the reference
coverage map omits `fs_diloco.runtime.syncer_observability` and
`fs_diloco.tools.evaluation`. The generator stopped before changing generated files.
This mismatch is outside the task scope. The repository policy also forbids the
generator's SHA-256 content-digest path, so it was not bypassed or rerun. The three
manually changed pages passed the repository ESLint command; runtime validation is
unaffected.
