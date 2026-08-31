# New Design Review Repair Progress

## 2026-08-31T09:48:01+09:00 — `af3fa723` (worktree-only)

- Created independent branch `work/new-design-review-repair` from the clean
  committed Spec revision.
- Established the single-Spec input boundary, inherited contract owners,
  deliverables, exclusions, validation plan, experiment order, acceptance
  contract, and completion gates.
- Indexed all 22 current `RPR-*` requirements with separate status and
  evidence-class fields. No design adjustment is active.
- Gate P0 is ready: no implementation path has been modified.

## 2026-08-31T10:00:36+09:00 — `f2d2474` (worktree-only)

- Gate P1 passed. Fresh mutable epochs now share one cleanup-and-checkpoint
  preparation path across the Syncer and operator, including `G==K`,
  preclosing, and cleanup-before-error for `G>K`.
- Runtime outer state now has one exact loader contract and publication checks
  reject invalid weights or state before any global attempt. Genesis sidecars
  are always retained and analyzed, and fenced cleanup recognizes only the
  writer's create-only temporary naming.
- Persistent allocation `3270766.opbs` passed 86 directly affected tests and
  final Ruff format/lint checks; it remains live for Phase 2.

## 2026-08-31T10:15:37+09:00 — `f2d2474` (worktree-only)

- Gate P2 passed. The existing-request reconciler is now always composed;
  disabled scaling reconciles durable non-local requests without qsub, and
  only Authority busy contention is deferred.
- PBS request discovery shares one caller-bounded monotonic deadline. Merge
  publication I/O and Torch OOM failures retry only the same freeze before
  CAS, while stable inputs and lost fences fail closed. Declaration recovery
  preserves the database's first timestamp.
- Persistent allocation `3270766.opbs` passed 103 directly affected tests and
  final Ruff format/lint checks; it remains live for Phase 3.

## 2026-08-31T10:23:30+09:00 — `f2d2474` (worktree-only)

- Gate P3 passed. Experiment evidence now uses final resolved runtime facts
  for target, quorum, product gates, and commit audit. Bootstrap schedule
  evidence enforces lower and upper bounds, simultaneous dispersion, batch
  order, batch gaps, and the full pre-quorum observation.
- The dependency-light validator passed valid simultaneous, `4+4`, and
  `3+3+2` receipts and rejected delayed, reversed, insufficient-gap, and
  pre-quorum counterexamples. Existing strict finite product boundaries also
  passed.
- README and RUNBOOK now state the schedule/skew formulas, derived probe time,
  fail-closed telemetry kill window, selective rerun order, and prior-evidence
  decision procedure. `RPR-EXP-005` remains deferred to ordered formal work.

## 2026-08-31T10:25:22+09:00 — `f2d2474` (worktree-only)

- Gate P4 passed in the single persistent interactive allocation. Python and
  Bash syntax, the Experiment validator, all 32 changed-path Ruff checks, 154
  affected tests, residual searches, and `git diff --check` passed.
- Allocation `3270766.opbs` exited normally after `00:26:19`; historical PBS
  state is `F` with exit status `0` and no abnormal nodes. Candidate
  establishment and detached preflight are next.

## 2026-08-31T10:27:55+09:00 — `f2d2474` (worktree-only)

- Pre-candidate review routed UUID-collision `FileExistsError` through the
  same bounded publication recovery path, removing the last unbounded retry
  inside `MergeService`.
- Replacement allocation `3270873.opbs` passed all 18 merge tests, focused
  Ruff format/lint, and `git diff --check`. It remains live for detached
  candidate preflight.

## 2026-08-31T10:29:43+09:00 — candidate `b6a4b2f7`

- Established candidate `C` at `b6a4b2f7af409a461296a5b99764fd90bfe59b90`.
  The dedicated checkout is clean, detached, and pinned to that commit.
- The detached candidate's actual validator and prepare-only submission path
  passed all ten checks on allocation `3270873.opbs`. No formal output or PBS
  job was created. Candidate preflight evidence is
  `preflight/candidate-validation.json`.
- Candidate `C` is ready for the records-only `R` commit and ordered formal
  execution.
