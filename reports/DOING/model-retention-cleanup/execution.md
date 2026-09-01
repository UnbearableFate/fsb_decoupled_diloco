# Model Retention Cleanup Execution

- Updated: `2026-09-01T17:01:13Z`
- Relevant commit: candidate `2dbdb947f5a087965884a70ddf7b65066f1c7863`
- Current phase: formal Experiment 05 submission
- Task branch: `work/model-retention-cleanup`
- Environment: Miyabi control host `miyabi-g1`; validation job
  `3279704.opbs` completed successfully on `mg0005`
- Implementation owner: Codex `/root`
- Candidate commit `C`: `2dbdb947f5a087965884a70ddf7b65066f1c7863`
- Record commit `R`: pending
- Finalization commit `F`: pending

## Input boundary

This is a single-file authoritative-input task. The input is
`plans/DOING/model-retention-cleanup/spec.md`, created from the user's cleanup and
Experiment 05 instruction. The workflow is `plans/workflow-v2.md`; neighboring files
under `plans/DOING/` and historical packages under `plans/DONE/` are excluded.

The Spec supersedes only current artifact-retention behavior. Historical completed
packages remain immutable evidence. No compatibility or migration behavior is
required because this is a current-design-only runtime policy change.

## Deliverables and gates

| Gate | Scope | Status |
| --- | --- | --- |
| G0 | Review current cleanup/runtime call paths and freeze the adjusted contract | PASS |
| G1 | Implement RET-001 through RET-004 and update existing tests/docs | PASS |
| G2 | Pass affected tests, Ruff, static validation, and detached preflight | PASS |
| G3 | Run Experiment 05 `normal`; read back retention and product evidence | PENDING |
| G4 | Audit, relocate packages, and create finalization commit | PENDING |

## Current-code review scope

- `fs_diloco/runtime/syncer.py`: `cleanup_stale_global_epochs`,
  `run_normal_syncer`, and `prepare_fresh_leader`.
- `fs_diloco/runtime/syncer_entrypoint.py`: terminal service and observability order.
- `fs_diloco/runtime/learner.py`: `_observe_classified`, global adoption, final wait,
  startup-at-horizon, and terminal acknowledgement.
- `fs_diloco/storage/artifact_cleanup.py`: fenced-owner namespace traversal.
- Existing owners `tests/runtime/test_syncer_composition.py`,
  `tests/runtime/test_syncer_startup.py`, `tests/runtime/test_learner_control.py`, and
  `tests/storage/test_publication.py`.
- Experiment 05 evidence is built only after all actor ranks exit, so finalized
  artifact inventory can be made a direct validity condition.

## Validation plan

Use one persistent interactive compute allocation for Python compilation, Ruff,
the four affected test owners, Experiment 05 static validation, shell syntax, and
the actual candidate prepare-only preflight. Run the formal Experiment 05 `normal`
scenario only after accepting a clean detached candidate.

The affected low-cost validation passed in interactive job `3279704.opbs`:

- `ruff format --check` for the 11 changed Python files: pass.
- `python -m compileall -q` for the changed production and evidence modules: pass.
- `ruff check` for the changed Python files: pass.
- `pytest -q tests/storage/test_publication.py tests/test_merge.py
  tests/runtime/test_learner_control.py tests/runtime/test_syncer_composition.py
  tests/runtime/test_syncer_startup.py`: `69 passed in 4.68s`.
- Experiment 05 static validator and PBS/submit shell syntax: pass.
- Website ESLint: pass. The full website test is unavailable for the pre-existing
  reference coverage mismatch recorded in `failures.md`.

The immutable candidate is the clean detached worktree
`/work/xg24i002/x10041/fsb_decoupled_diloco-model-retention-candidate` at `C`.
Its prepare-only validator passed all 12 checks; evidence is
`preflight/candidate-validation.json`. The control worktree remains dirty only for
the requester's unrelated pre-existing `AGENTS.md` edit, which is excluded from all
task commits.

## Experiment plan and acceptance contract

Only Experiment 05 `normal` is required. Existing strict product gates remain:
final Syncer exit zero, finalized run, exact configured target global version,
finite persisted metrics, `final_mean_loss < 3.15`, and
`training_time_seconds < 1200.0`. The task adds direct validity conditions that the
global artifact files encode only the final version, the final current weight and
outer sidecar exist, no update artifact file remains, and production authority
metadata remains readable. No earlier scenario may substitute.
