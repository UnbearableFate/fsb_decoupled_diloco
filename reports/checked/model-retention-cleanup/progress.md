# Model Retention Cleanup Progress

## 2026-09-01T16:42:43Z — 1372c208 — Initialization and current-code review

- Created independent branch `work/model-retention-cleanup` while preserving the
  unrelated worktree modification to `AGENTS.md`.
- Established the user instruction as the single authoritative Spec and created the
  required execution, requirements, progress, failure, and PBS job records.
- CodeGraph and live-source review found two existing cleanup paths: Syncer
  stale-epoch orphan cleanup and scheduler-proven fenced-Learner orphan cleanup.
  Neither implements the requested normal or terminal version retention.
- The safe implementation point for normal Syncer retention is after successful
  global CAS in `run_normal_syncer`; terminal Syncer retention belongs after
  `TerminalService.run()` reports finalized. Learner retention belongs at the
  common fresh-global observation boundary, with a separate startup-at-horizon path.
- Experiment 05 builds evidence after all ranks exit, allowing the finalized file
  inventory to prove RET-001 through RET-003 directly.

## 2026-09-01T16:58:55Z — worktree — Implementation and affected validation

- Added one shared no-follow cleanup module path for bounded global artifacts and
  actor-owned Learner updates. The cleanup APIs operate only on files and do not
  accept or open authority storage.
- Normal global cleanup runs only after successful global CAS and retains `G-1` and
  `G`. Terminal cleanup runs after finalized control and retains only `G`.
- Learner cleanup runs after a fresh global observation, retains base `G-1` during
  normal operation, and removes all actor-owned updates at the terminal horizon.
- Updated the existing stale-epoch cleanup to preserve the same two-version window,
  plus existing test owners, Experiment 05 evidence, and current website guidance.
- Interactive Miyabi validation passed Ruff formatting/linting, compilation, 69
  affected tests, Experiment 05 static validation, PBS shell syntax, and website
  ESLint. Detached candidate preflight remains before formal submission.

## 2026-09-01T17:01:13Z — 2dbdb947 — Candidate accepted

- Created clean detached candidate worktree
  `/work/xg24i002/x10041/fsb_decoupled_diloco-model-retention-candidate` at `C`.
- The Experiment 05 prepare-only validator passed all checks from that candidate and
  created no formal run, allocation, or evidence.
- Closed interactive validation job `3279704.opbs` normally with scheduler exit
  status 0 after `00:07:15`.

## 2026-09-01T17:18:00Z — 2dbdb947 — Post-run design consequence

- The valid formal run proved that terminal cleanup leaves 196 contribution paths
  as authority metadata while removing every update file, as required.
- Current `summarize_run` still required every contribution file to exist, so it
  could not inspect a correctly finalized current-design run. RET-003 now states the
  necessary consequence explicitly: summary validation covers the retained current
  global pair, while contribution rows remain readable historical metadata.
- This adjustment does not affect training, cleanup, scenario construction,
  configuration, product gates, or Experiment 05 evidence semantics. The existing
  formal run remains applicable; the analysis owner and detached preflight require
  focused validation under a successor candidate.

## 2026-09-01T17:25:16Z — 778cf000 — Formal acceptance and final candidate

- Formal job `3279706.opbs` completed in `00:13:32` with scheduler exit status 0.
  Its immutable evidence is valid and product-PASS at global version 25, with only
  the final global pair, no update files, and retained authority metadata.
- Focused allocation `3279736.opbs` passed Ruff, all 9 analysis tests, whitespace,
  corrected production readback, and the successor candidate's 12-check preflight.
- The successor candidate changes only read-only analysis presentation. The formal
  C1 result remains applicable because runtime behavior, inputs, configuration,
  acceptance, and evidence production are unchanged; no identity-only rerun was
  performed.
