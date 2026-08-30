# Execution: spec-new-design-review-01

- Updated: 2026-08-31T07:01:18+09:00
- Starting commit: `eed9f0ff`
- Authoritative input: `plans/DOING/spec-new-design-review-01/spec.md` (worktree-only until the first task commit)
- Supporting review: `plans/DOING/reviews/ponytail-audit.md` (not authoritative outside the items selected by the Spec)
- Workflow: `plans/workflow-v2.md` v2.1, including the user's staged worktree revision
- Branch: `spec-new-design-review-01`
- Current phase: implementation and low-cost validation
- Control environment: `miyabi-c2`, no PBS allocation
- Report root: `reports/DOING/spec-new-design-review-01`
- Candidate commit: pending
- Candidate checkout: pending
- Record commit: pending
- Finalization commit: pending

## Input boundary

This task has one authoritative Spec. The neighboring audit is supporting evidence only; its website recommendations are explicitly excluded. No other plan or historical report adds requirements implicitly.

## Preserved unrelated state

`plans/workflow-v2.md` was already staged before the task branch was created. It is user-owned and must not be included in task commits. The audit file also predated implementation; it may be retained as supporting input but must not be edited.

## Deliverables

- Targeted production and experiment-harness simplification outside `website/`.
- Updates to existing owning tests.
- Focused compute-node validation evidence.
- One valid formal Experiment 05 `normal` result.
- Requirements, progress, failure, job, and final experiment records.

## Validation plan

Directly affected behavior and owners:

- configuration traversal and cache-path errors: `tests/test_config.py`;
- parameter helper removal: `tests/test_param_index_roundtrip.py`;
- shared SplitMix64 behavior: `tests/test_data_shuffle.py`;
- create-only publication reused by Experiment 05: `tests/storage/test_publication.py` plus the Experiment 05 validator;
- Experiment 05 submission, JSON evidence, acceptance boundaries, and runtime wiring: `do_experiments/full_protocol/experiment05/validate.py` and Bash syntax checks.

Run Ruff only over changed Python paths and run these four pytest owners in one persistent interactive compute allocation. The historical validation runner, unused scheduler/training helpers, and scenario-name helper have no active caller and require exact-symbol absence checks rather than replacement tests. Expand only if a changed shared path or a failure provides evidence that a wider scope is required.

## Experiment plan

Establish a clean candidate commit and detached checkout after affected tests pass. Run the Experiment 05 executable preflight for the `normal` configuration, then submit exactly one formal `normal` scenario. Read the published result back through the experiment's current reader and validator.

## Active design adjustments

- `DA-001`: make Experiment 05 report-root selection and executable preflight conform to workflow v2.1. See `progress.md`.

## Completion gates

- Every current row in `requirements.csv` is `PASS`.
- Focused static and compute-node checks pass.
- The accepted candidate checkout is clean and detached.
- The formal `normal` job is valid, passing, terminal, and reconciled.
- `website/` has no task diff.
- The final package relocation and post-move checks pass.
