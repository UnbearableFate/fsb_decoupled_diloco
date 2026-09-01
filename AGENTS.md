# Repository Agent Instructions

## Instruction and Workflow Boundary

This file supplements the personal agent instructions with repository-specific policy. The latest user instruction and authoritative Spec define required behavior. This file defines repository constraints. For long-running Spec implementation, follow `plans/workflow-v2.md`, which defines execution records, phase transitions, experiments, and completion.

Use the global CodeGraph rule for code understanding when `.codegraph/` exists. Do not duplicate the managed CodeGraph instructions in this file.

## Skill Usage

Follow the standard skill-loading rules. Invoke the `miyabi-development` skill only when the user request or an applicable scoped instruction explicitly requires testing or experimentation. Do not invoke it for work limited to static source inspection, documentation analysis, or file-only editing.

## Project Context

This repository implements a filesystem-based Decoupled DiLoCo prototype.

Key repository areas:

- `fs_diloco/` is the primary production Python package. It contains configuration, modeling, protocol, runtime, storage, telemetry, and command-support modules.
- `configs/` contains the canonical runtime configurations used by production entry points and experiments.
- `do_experiments/` contains experiment-specific scenarios, launchers, supervisors, validators, and evidence-collection code.
- `scripts/miyabi/agent/` contains reusable PBS scripts and validation entry points for running the system on Miyabi.
- `tools/` contains standalone utilities for experiment analysis, reporting, and other repository maintenance tasks.
- `tests/` contains automated validation organized by production module or coherent functional area.
- `plans/` contains Specs and execution workflows; `reports/` contains active evidence records and checked result packages.
- `torch_ddp_baselines/` contains comparison baselines, while `website/` contains the project documentation site.

## Test Organization

- Before running `pytest`, Ruff, or any other test or check that uses the local virtual environment, follow the `miyabi-development` skill and run it from an interactive compute node.
- Follow the existing `tests/` organization: group test files by production module or coherent functional area.
- Create a new test file only for changes within `fs_diloco` and `torch_ddp_baselines`, and only when adding a new production module or a genuinely new functional area that has no existing test owner. Do not add tests for code outside `fs_diloco` and `torch_ddp_baselines`.
- When changing an existing module or existing behavior, extend or revise its corresponding existing test file. Do not create a new test file merely to isolate a bug fix, refactor, regression, edge case, or implementation phase.
- Keep each production module or functional area with one clear test-file owner. If ownership is unclear, identify the closest existing owner before editing; consolidate overlapping test files instead of adding another one.
- Near every added or changed test, include a concise English comment explaining the behavioral or regression reason for the test. The test function's docstring may serve as this comment. Describe the enduring reason the assertion exists, not edit history or an issue narrative, and do not repeat what the assertion already says.

## Change-Scoped Validation and Experiment Reruns

- Before rerunning tests or experiments after a change, identify the directly affected modules, behaviors, test owners, and experiment scenarios.
- Rerun only the smallest relevant test set and the experiment scenario or scenarios most directly affected by the change. Start with the single highest-impact affected path when one path is sufficient.
- Never rerun the full test suite or all experiment scenarios solely because a commit, branch, version, SHA, or other source identifier changed. Do not rerun everything merely to make evidence share one source revision.
- Expand validation only when an affected check fails, new evidence shows a wider impact, the change modifies a shared path that actually affects the wider set, or the user or current Spec explicitly requires the wider run.
- Documentation-only and presentation-only changes do not require runtime test or experiment reruns. Use only the relevant static checks.
- Record the impact-based reason whenever validation expands beyond the initially selected tests or experiments.

## Python Documentation

- All new or modified handwritten Python code, including production modules, tests, and repository scripts, must use English documentation comments.
- Every new or modified Python file must have a module docstring. Every new or modified class, method, and function, including private helpers and test functions, must have an English docstring that states its responsibility and any non-obvious invariant, side effect, or failure behavior.
- Class and instance data members must have a concise English declaration or inline comment when introduced. For dataclass fields and annotated attributes, place the comment next to the field; for attributes initialized inside methods, document them at the initialization site.
- Comments and docstrings must explain intent, contracts, or rationale rather than restating the code. Keep them synchronized with behavior, and delete stale comments when the associated design is removed.

## Subagent Usage

Use subagents only when the task materially benefits from parallel execution. Avoid delegation for routine sequential work, and do not run more than five subagents concurrently within the same task.

## Current-Design-Only Project Policy

This repository adopts the global simplicity and current-design-only default. Unless the latest user instruction or the current Spec explicitly requires compatibility or migration, do not retain backward compatibility, historical migration support, old checkpoint formats, old database schemas, old metadata, old configuration files, or old run-directory formats.

When the authoritative contract deliberately changes, remove the superseded production code, interfaces, configuration, tests, fixtures, documentation, examples, and dependencies that exist only for the old design. Keep one canonical representation for each concept; do not add aliases, shims, fallback paths, or parallel old and new forms.

Use repository-wide search to verify that references affected by the changed contract are consistent across code, tests, configuration, scripts, documentation, and examples. This verification does not authorize unrelated cleanup outside the task scope.

DO NOT COMPUTE OR DESIGN TO COMPUTE SHA-256
