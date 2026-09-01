# Model Retention Cleanup Execution

- Updated: `2026-09-01T17:26:30Z`
- Relevant commit: final candidate `778cf0009abb1c4c1af07bb6e97bb3a3958c24a7`
- Current phase: complete; finalization commit cited externally
- Task branch: `work/model-retention-cleanup`
- Environment: Miyabi control host `miyabi-g1`; validation job
  `3279704.opbs` completed successfully on `mg0005`
- Implementation owner: Codex `/root`
- Formal candidate `C1`: `2dbdb947f5a087965884a70ddf7b65066f1c7863`
- Final successor candidate `C`: `778cf0009abb1c4c1af07bb6e97bb3a3958c24a7`
- Record commit `R`: `bc0b6cff3ccb9418e299075a389d37f1832c261f`
- Finalization commit `F`: cited externally after creation

## Input boundary

This is a single-file authoritative-input task. The input is
`plans/DONE/model-retention-cleanup/spec.md`, created from the user's cleanup and
Experiment 05 instruction and relocated only after requirement closure. The workflow
is `plans/workflow-v2.md`; neighboring plan files and historical packages under
`plans/DONE/` are excluded.

The Spec supersedes only current artifact-retention behavior. Historical completed
packages remain immutable evidence. No compatibility or migration behavior is
required because this is a current-design-only runtime policy change.

## Deliverables and gates

| Gate | Scope | Status |
| --- | --- | --- |
| G0 | Review current cleanup/runtime call paths and freeze the adjusted contract | PASS |
| G1 | Implement RET-001 through RET-004 and update existing tests/docs | PASS |
| G2 | Pass affected tests, Ruff, static validation, and detached preflight | PASS |
| G3 | Run Experiment 05 `normal`; read back retention and product evidence | PASS |
| G4 | Audit, relocate packages, and create finalization commit | PASS |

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

The formal candidate is the clean detached worktree
`/work/xg24i002/x10041/fsb_decoupled_diloco-model-retention-candidate` at `C1`.
Its prepare-only validator passed all 12 checks in
`preflight/candidate-validation.json`. The final successor is the clean detached
worktree
`/work/xg24i002/x10041/fsb_decoupled_diloco-model-retention-candidate-v2` at `C`;
its 12-check preflight passed in `preflight/candidate-v2-validation.json`. The
control worktree remains dirty only for the requester's unrelated pre-existing
`AGENTS.md` edit, which is excluded from all task commits.

## Formal normal result

Job `3279706.opbs` ran `normal` from clean detached `C1` and exited with PBS
status 0. Immutable evidence `formal/20260902_020221_e1_normal.json` is valid and
product-PASS: version `25`, training time `776.5298478603363` seconds, final mean
loss `0.28999223836413424`, only the final global weight/outer pair retained, no
Learner update file retained, and 196 published contribution paths retained in
authority metadata.

The post-run analysis adjustment changes only read-only presentation of that same
retention contract. It does not affect runtime cleanup, formal scenario inputs,
configuration, product gates, or evidence construction, so the C1 formal evidence
remains directly applicable. `formal/readback-2.log` proves the explicit run root is
readable through the adjusted production summary and metric readers. A successor
candidate and detached preflight close G2 without rerunning the unaffected workload.

## Experiment plan and acceptance contract

Only Experiment 05 `normal` is required. Existing strict product gates remain:
final Syncer exit zero, finalized run, exact configured target global version,
finite persisted metrics, `final_mean_loss < 3.15`, and
`training_time_seconds < 1200.0`. The task adds direct validity conditions that the
global artifact files encode only the final version, the final current weight and
outer sidecar exist, no update artifact file remains, and production authority
metadata remains readable. No earlier scenario may substitute.

## Post-move audit

- The authoritative Spec and complete report package exist at their final locators;
  every package-relative evidence path in `evidence-index.md` resolves.
- The only remaining old active-package locators are immutable execution-time paths
  inside formal evidence and the explicit mappings in `relocation.csv`.
- Both candidate worktrees are clean and detached. The final candidate is exactly
  `778cf0009abb1c4c1af07bb6e97bb3a3958c24a7`.
- All three task jobs have historical PBS state `F`, exit status 0, terminal
  walltime, and a completed evidence classification. No task job is live.
- Relocation changed no code, test, validator, harness, configuration, or evidence
  semantics. Final whitespace and active-reference checks pass, so no runtime rerun
  is warranted.
- The task-scoped tree is clean after finalization. The requester-owned pre-existing
  `AGENTS.md` change remains intentionally uncommitted and untouched.
