# Debug-info final audit

## Pre-move gate

- Requirement ledger: 16 of 17 requirements are `PASS`; only workflow/relocation requirement
  `DBG-016` remains deferred to the post-move gate.
- Job ledger: both attempts are terminal. Interactive validation is `SUCCEEDED` with cleanup
  `COMPLETE`; formal normal is `SUCCEEDED`, production readback is `PASS`, and cleanup is `COMPLETE`.
- Scheduler: `qstat` reports no unfinished job. Formal `tracejob` reports `FINISH`, exit status 0,
  and walltime `00:13:32`.
- Candidate: exact `d89c2d84061d5e4033a74bcd7d97770c25b73155`, detached, clean, and unchanged since formal
  execution.
- Formal evidence: the mode-0444 create-only artifact passes the production immutable reader, all 43
  validity conditions, and all 5 product gates.
- Evidence history: invalid and failed attempts remain recorded and are excluded from requirement
  satisfaction. All observed SDD-orchestrator issues have entries in the required dedicated file.
- Scope: changes since `C` are records only. Requester-owned `AGENTS.md` modification and deleted
  `plans/DOING/reviews/ponytail-audit.md` remain unmodified and unstaged.
- Static integrity: task records and CSV column counts are valid; task changes other than verbatim raw
  logs and immutable JSON pass Git whitespace checks.
- Known separate concern: the frozen Experiment 04 runnable harness remains broadly obsolete; this
  task does not add a compatibility patch or modify its read-only configuration input.

## Post-move gate

- Final Spec and report roots exist; both old active locations are absent.
- All 17 requirements are `PASS`. Every one of the 11 unique package-relative evidence references
  in the requirement and job ledgers resolves from the final report root.
- Both job rows remain terminal with complete cleanup; `qstat` reports no unfinished job.
- The formal candidate remains exact `d89c2d8`, detached, and clean.
- Remaining execution-time active-path strings occur only in `relocation.csv`, the immutable formal
  submit capture, the exact historical jobs command, and the raw validation transcript.
- Current production, tests, Experiment 05, and generated references contain no obsolete
  `SyncerObservability` surface except the validator's explicit absence check. Authority storage and
  analysis contain none of the three removed loss fields.
- Website reference sources and generated artifacts contain no forbidden digest feature or term.
- Final CSV structure and evidence resolution pass. All non-verbatim task records and code changes
  pass Git whitespace checks.
- Relocation was presentation-only, so the change-scoped policy requires no test or experiment rerun.
- Requester-owned `AGENTS.md` modification and deleted
  `plans/DOING/reviews/ponytail-audit.md` remain unmodified and unstaged.
