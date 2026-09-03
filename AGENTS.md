# Repository Agent Instructions

## Instruction and Workflow Boundary

This file supplements the personal agent instructions with repository-specific policy. The latest user instruction and authoritative Spec define required behavior. This file defines repository constraints.

Use the global CodeGraph rule for code understanding when `.codegraph/` exists. Do not duplicate the managed CodeGraph instructions in this file.

[`paper_as_docs/scope.md`](paper_as_docs/scope.md) is the repository-wide authority for assumed environment capabilities and excluded failure classes. Within that subject matter, it governs the interpretation of Specs and review prompts. Read and apply it when designing, implementing, or reviewing the project. Do not add probes, fallback paths, or defensive branches solely for conditions that it declares out of scope. When a requirement needs to expand those boundaries, update the scope document explicitly before implementation.

<!-- SDD_ORCHESTRATOR_START -->
## SDD Orchestrator Repository Profile

This block defines repository-local overrides for `sdd-orchestrator`. All unmarked sections of this `AGENTS.md` remain binding.

- **Product authority:** Below higher-priority instructions and repository constraints, the latest user instruction and the current authoritative Spec or prepared document package own required product behavior and acceptance. This block does not add product requirements.
- **Lifecycle authority:** `sdd-orchestrator` and its references define the complete execution, Git, evidence, candidate, experiment, adjustment, and completion lifecycle. Do not require a separate repository workflow document.
- **Applicability:** Use the persistent SDD records for sustained implementation, formal experiments, or report-producing work. Small local changes use them only when the user or authoritative input requires them.
- **Input boundary:** For one Spec, record its exact path. For a prepared package, record the package root, entry document and its inclusion status, exact authoritative members, contract owners, reading and execution order, execution-plan member, and committed or worktree-only state. Do not concatenate the package or infer neighboring files as requirements.
- **Task records:** Use `reports/DOING/<work-id>/execution.md`, `requirements.csv`, `progress.md`, `failures.md`, and, whenever PBS or interactive compute is in scope, `jobs.csv`. The Coordinator is their single writer. Preserve stable requirement and scenario IDs, source locations, evidence class, exact deferred gate, supersession history, timestamps, and the relevant Git commit's first eight characters.
- **SDD artifacts:** Place the Coordinator shadow, implementation design, validation design, and consensus under `reports/DOING/<work-id>/sdd/`.
- **Git and evidence:** Use an independent task branch and never push unless asked. Preserve unrelated work and append-only `P`, `C`, optional formal `R`, and `F` checkpoints. Formal evidence is create-only; invalid, canceled, obsolete, uncertain, and failed attempts remain recorded and cannot satisfy requirements.
- **Validation and Miyabi:** Select checks and experiments by behavioral impact and increasing cost. Before `pytest`, Ruff, or another project-environment check, follow `miyabi-development` and use the required interactive compute node. Reuse one recorded `qsub -I` allocation for a continuous validation window; never run training, GPU, MPI, or distributed work on a login node.
- **Candidate and formal runs:** Run candidate preflight and every formal scenario from a clean checkout pinned to exact `C`. Before the first formal submission, create records-only `R`. Pre-create each `jobs.csv` attempt, submit the approved command once, use bounded monitoring, reconcile live and historical scheduler state, and read published artifacts through the production reader. A readback failure makes the run invalid.
- **Adjustments and reruns:** Use only the three controlled adjustment triggers in the shared skill. Update the contract-owning input and complete adjustment record before affected implementation resumes. Rerun only behaviorally affected checks or scenarios; a source-identity change alone never requires a full rerun.
- **Completion and relocation:** After final requirement and job-ledger audits, move the completed Spec or whole document package to `plans/DONE/<work-id>/` and the complete report package to `reports/checked/<work-id>/`. Preserve package structure, package-relative evidence links, historical execution paths, and a current relocation manifest. Run the post-move gate from the final locations before creating `F`; later work must use a new or explicitly reopened `reports/DOING` package.
- **Runner policy:** Each primary role—Coordinator, Code Agent, and Verification Agent—may create and manage at most three live execution-only child Runners without adding decision roles. Use `gpt-5.6-luna` with `xhigh` reasoning and a non-full-history fork. The parent role owns each child's creation, task envelope, progress and wait handling, interruption, result collection, explicit ownership transfer, cleanup, and termination. Do not silently substitute another model or absorb Runner-designated execution into a higher-cost parent.
- **Concurrency:** Apply the stricter of the per-parent three-Runner limit, current runtime capacity, and this file's `Subagent Usage` limit. Runtime capacity may reduce the number of simultaneously live Runners but never transfers lifecycle responsibility away from their parent implicitly.
- **Repository policies:** The `Skill Usage`, `Test Organization`, `Change-Scoped Validation and Experiment Reruns`, `Current-Design-Only Project Policy`, and final SHA-256 prohibition below remain authoritative within their stated scopes.
<!-- SDD_ORCHESTRATOR_END -->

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

Use subagents only when the task materially benefits from parallel execution. Avoid delegation for routine sequential work, and do not run more than 12 subagents concurrently within the same task.

## Current-Design-Only Project Policy

This repository adopts the global simplicity and current-design-only default. Unless the latest user instruction or the current Spec explicitly requires compatibility or migration, do not retain backward compatibility, historical migration support, old checkpoint formats, old database schemas, old metadata, old configuration files, or old run-directory formats.

When the authoritative contract deliberately changes, remove the superseded production code, interfaces, configuration, tests, fixtures, documentation, examples, and dependencies that exist only for the old design. Keep one canonical representation for each concept; do not add aliases, shims, fallback paths, or parallel old and new forms.

Use repository-wide search to verify that references affected by the changed contract are consistent across code, tests, configuration, scripts, documentation, and examples. This verification does not authorize unrelated cleanup outside the task scope.

DO NOT COMPUTE OR DESIGN TO COMPUTE SHA-256
