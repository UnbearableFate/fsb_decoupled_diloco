# Training Validation Progress

## 2026-09-01T08:47:59Z — `26ed382f` — Workflow initialization

- Created independent branch `work/training-validation` from clean starting HEAD
  `26ed382f`.
- Recorded the single-file input boundary, deliverables, dependency state, G0–G7
  ordering, validation and experiment plans, and the explicit three-run manifest.
- No PBS job or interactive allocation is owned by this task at initialization.

## DA-001 — Full workflow execution authorization

- Trigger: new user instruction to complete all work and goals in
  `plans/DOING/training-validation-requirements.md` under `plans/workflow-v2.md`.
- Current-code review scope: no product-code path is affected by this adjustment.
  The inspected evidence is the input status and round boundary in the document's
  opening section, plus the full Step 0–Step 6 and completion contracts in sections
  4–6.
- Observed conflict: the document declares the required full implementation and formal
  experiments but retains an earlier documentation-only round boundary. Keeping that
  boundary would prohibit the work now explicitly requested by the user.
- Old contract: the current round delivers only the requirement document and performs
  no production, test, configuration, or PBS changes.
- New contract: the workflow executes all already-defined production, test,
  configuration, PBS, formal-training, actual-evaluation, and summary work.
- Affected identifiers and gates: all `OPT-*`, `MUON-*`, `OBS-*`, `EVAL-*`, `SUM-*`,
  and `VAL-*` rows become executable under G0–G7. Their behavior, thresholds, order,
  and validation requirements are unchanged.
- Alternatives: treating the user instruction as an out-of-document exception was
  rejected because it would leave the authoritative input internally stale.
- Validation: inspect the updated status and scope statement, then use the normal G0–G7
  gates. No runtime rerun is justified by this documentation-only adjustment.
- Risk: none beyond the implementation and experiment risks already defined by the
  authoritative input.

## 2026-09-01T09:02:10Z — `26ed382f+worktree` — G0 low-cost gate passed

- Replaced per-microbatch loss transfers with one stacked CPU `float64`
  materialization after all backward calls; scalar shape is checked before backward,
  and invalid loss stops before clipping, optimizer, scheduler, counts, or artifacts.
- Added cache-free forwards and one compile-before-device baseline setup path while
  retaining the exact underlying `Parameter` objects for both distributed modes.
- Removed per-step gradient-norm host diagnostics and explicit CUDA timing
  synchronization. Rank, synchronization, and JSONL evidence now publishes in one
  terminal batch; running heartbeat writes use an independent 60-second cadence.
- Allocation `3278147.opbs` passed Ruff, production config loading, Python compilation,
  all 12 directly affected baseline tests including the CUDA path, and
  `git diff --check`. `OPT-001` formal 8-rank equivalence remains deferred to G3.
