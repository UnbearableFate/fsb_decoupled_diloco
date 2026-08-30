# Execution: spec-new-design-review-01

- Updated: 2026-08-31T07:34:00+09:00
- Starting commit: `eed9f0ff`
- Authoritative input: `plans/DONE/spec-new-design-review-01/spec.md`
- Supporting review: `plans/DOING/reviews/ponytail-audit.md` (not authoritative outside the items selected by the Spec)
- Workflow: `plans/workflow-v2.md` v2.1, including the user's staged worktree revision
- Branch: `spec-new-design-review-01`
- Current phase: final evidence-format correction validated; replacement finalization commit ready
- Control environment: `miyabi-c2`, no PBS allocation
- Report root: `reports/checked/spec-new-design-review-01`
- Candidate commit: `9d4397c0799c085539fbc25d97c5e78fdcd83c01`
- Candidate checkout: `/work/xg24i002/x10041/fsb_decoupled_diloco-review01-candidate2` (clean, detached)
- Record commit: `89e59a8933ce50091881d625133f64310985cf2f`
- Finalization commit: pending

## Formal result

- Scenario: `normal`
- Allocation: `3270113.opbs`, terminal state `F`, exit status `0`
- Run: `experiment05_e1_normal_20260831_071255`
- Evidence: `formal/20260831_071255_e1_normal.json`
- Validity: valid
- Product result: `PASS`
- Persisted metrics: training time `616.1573700904846` seconds; final mean loss `3.043891714644089`; final report count `8`; global version `25`
- Production-reader verification: `preflight/formal-readback.log`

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

## Acceptance contract

- Required scenario: exactly one valid `normal` run; no other scenario or baseline may substitute.
- Metric source: finalized `run_state` values read through `fs_diloco.tools.analysis.read_finalized_metrics` and copied into the Experiment 05 evidence object.
- Training time: seconds, finite, and strictly less than `1200.0` per scenario.
- Final mean loss: dimensionless mean loss, finite, and strictly less than `3.15` per scenario.
- Version: finalized global version must equal configured `stop_after_outer_steps`, currently `25`.
- Guardrails: final Syncer exit is zero, the run is finalized, candidate identity is exact, the checkout remains clean and detached, all nine allocated ranks and expected actor attempts are accounted for, harness ownership/exit evidence is complete, MPI exits successfully, and every recorded merge uses an allowed quorum.
- Product result: every current product gate is true. A valid but product-failing run does not satisfy `SNR01-008`.
- Validity precedes product judgment. Invalid evidence is retained and excluded from requirement satisfaction.

## Active design adjustments

- `DA-001`: make Experiment 05 report-root selection and executable preflight conform to workflow v2.1. See `progress.md`.

## Completion gates

- Every current row in `requirements.csv` is `PASS`.
- Focused static and compute-node checks pass.
- The accepted candidate checkout is clean and detached.
- The formal `normal` job is valid, passing, terminal, and reconciled.
- `website/` has no task diff.
- The final package relocation and post-move checks pass.
