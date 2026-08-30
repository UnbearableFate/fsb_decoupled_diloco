# Spec Implementation Workflow v2

This file defines how to execute a long-running implementation input in this repository. The input may be one Spec or a prepared document package. A package must identify its entry document, authoritative member files, contract ownership, and execution order; an implementation-plan member schedules work but does not override the documents that own the contracts. The latest user instruction and applicable `AGENTS.md` files take precedence. The authoritative input is the current design contract for required behavior and success conditions, not an immutable starting snapshot. It may change during execution only through the controlled design-adjustment process in Section 6. After an adjustment, the updated contract-owning documents become the authoritative input; this workflow continues to define execution records, phase gates, experiments, and completion.

Follow the global CodeGraph rule when source understanding is required. Follow the repository `AGENTS.md` and the `miyabi-development` skill before running tests or experiments.

## 1. Applicability and Execution Principles

1. Use this workflow when a Spec or prepared document package requires sustained implementation work, persistent evidence, formal experiments, or a report. Small, local changes do not require these artifacts unless the user or authoritative input explicitly requests them.
2. Establish the input boundary before implementation. For one Spec, record its path. For a package, record the package root, entry document, whether the entry document is included in or excluded from the authoritative member list, the exact authoritative member list, ownership rules, and execution-plan member. Entry status alone does not grant authority, and neighboring files outside the list do not become requirements implicitly.
3. List every required deliverable: production code, tests, formal experiments, summaries, reports, and repository cleanup tied to the changed contract.
4. Implement the simplest internally consistent form of the current requirements. Apply the global and repository current-design-only rules without expanding the authorized scope.
5. If the user or authoritative input requires actual experiments, passing code review, static checks, and unit tests does not complete the task.
6. Judge experiment validity before judging product PASS or FAIL. An invalid run cannot satisfy a requirement or enter the formal summary.
7. Start with the lowest-cost check that can reliably expose the relevant failure. Do not perform validation unrelated to the current risk.
8. Select tests and experiments by behavioral impact. A change in commit, branch, version, SHA, or other source identity is not by itself a reason to rerun the full test suite or every experiment.
9. Do not implement a code-level deviation and leave the authoritative input stale. When Section 6 permits a design adjustment, review the current code, record the evidence and decision, update the contract-owning input, and only then implement against the updated design.
10. Treat design adjustment as a controlled part of execution, not as permission for unrecorded scope expansion. Every adjustment must remain within the task objective and must preserve or explicitly revise affected requirements, success conditions, validation, and experiment expectations.

## 2. Initialize the Task and Evidence Records

1. Implement each authoritative input on an independent task branch. Never push the branch unless the user explicitly asks.
2. Inspect `HEAD`, `git status --short`, existing staged paths, user changes, immutable or read-only areas, and potentially reusable evidence. Preserve all unrelated work.
3. Create `reports/DOING/<work-id>/`, using the explicit task identifier or otherwise the stable Spec/package identifier, with these records:
   - `execution.md`: scope, current authoritative-input revision, current phase, environment, candidate identities, validation plan, experiment plan, active design adjustments, and completion gates;
   - `requirements.csv`: requirement identifier, current source location, validation method, evidence location, status, and notes, including superseded or revised requirements;
   - `progress.md`: material milestones, valid experiment results, design-adjustment records, decisions, and changes to remaining work;
   - `failures.md`: failures that affect correctness, validity, evidence, scheduling, or resource use.
4. Record the input boundary in `execution.md`. For a package, include the package root, entry document, the entry document's inclusion or exclusion status, authoritative member files, ownership rules, reading/execution order, and each member's committed or worktree-only state. Keep the package as a set of owned documents; do not concatenate it into a duplicate Spec.
5. Treat the current authoritative input set as the source of required behavior. `requirements.csv` is an execution and evidence index; it must not silently create, weaken, or replace a requirement. Preserve member-local requirement and scenario identifiers, and record their source path and section when the identifier alone is ambiguous. When Section 6 changes a requirement, update the owning input first, then update the corresponding row without erasing its prior status or adjustment reference.
6. Give every record entry a timestamp and the first eight characters of the relevant Git commit. Before the first task commit, record the starting `HEAD` and label worktree-only evidence explicitly.
7. Reuse prior evidence only after confirming that its source identity, behavior, configuration, inputs, environment, and validity remain applicable. Record the reuse decision and its basis.

## 3. Implement and Run Low-Cost Validation

1. Use CodeGraph first when `.codegraph/` exists and code symbols, call paths, or dynamic dispatch must be understood. Then inspect the live source, configuration, tests, and shared-module impact needed for the task.
2. Before editing, identify the directly affected modules, behaviors, public or shared interfaces, test owners, and experiment scenarios.
3. Implement the current design within the authorized scope. If implementation or review reaches one of the Section 6 design-adjustment conditions, stop implementing the affected path and complete that section's code review, evidence record, and authoritative-input update first. When the authoritative contract changes, remove task-obsolete code, interfaces, configuration, tests, and documentation instead of adding compatibility branches.
4. Run applicable checks in increasing order of cost:
   - shell, PBS, and Python syntax checks;
   - configuration, schema, and static validators;
   - Ruff, `git diff --check`, and affected tests;
   - repository-wide searches for obsolete references affected by the changed contract.
5. Before running `pytest`, Ruff, or another check that uses the project virtual environment, follow `miyabi-development` and use an interactive compute node as required by the repository instructions.
6. Before a formal multi-node job, use the smallest practical compute allocation to verify the production interpreter, dependencies, configuration loading, run initialization, and actor entry points.
7. Never run training, GPU, MPI, or distributed workloads on a login node.
8. An unchanged experiment directory proves only that the directory did not change. When shared production code changes, identify and record which existing experiments may be affected.

## 4. Establish the Formal Candidate

1. Before formal experiments, require all applicable low-cost checks and affected tests to pass or have a documented, accepted exception.
2. Commit the complete experiment candidate as candidate commit `C`. At that point, require the implementation worktree to be clean. `C` must contain the authoritative Spec or complete document package and all code, configuration, scripts, tests, and documentation needed to interpret the run. It may contain the execution records accumulated before candidate establishment, but it cannot contain its own commit identity.
3. Create a dedicated candidate checkout pinned to exactly `C`, preferably a detached Git worktree, and verify that checkout is clean. Run every formal command from that checkout or from an immutable remote source bundle proven to contain exactly `C`; do not run a formal scenario from a branch that can advance during evidence collection.
4. In a separate control worktree, record `C`, its source branch, input root and authoritative file set, configuration identity, required scenario set, and expected artifacts in `execution.md` and `requirements.csv`. Commit this records-only update as record commit `R` before submitting the first formal scenario. `R` is not the experiment candidate and must not change the candidate's code, configuration, harness, tests, or authoritative input.
5. Do not require `R` to contain its own commit identity. Later record entries may cite `R`; this deliberate one-commit lag prevents a tracked record from recursively trying to include the hash of the commit that contains it.
6. Keep the dedicated candidate checkout unchanged while formal runs produce evidence for `C`. Execution records and evidence indexes may advance in the control worktree, but every scenario record must continue to identify `C` as the source candidate.
7. If candidate code, configuration, harness, tests, or authoritative input changes, create a new candidate commit and candidate checkout. Classify the impact before deciding which earlier evidence remains applicable; a records-only commit does not by itself create a new candidate.
8. Do not establish a formal candidate while a required design adjustment is only recorded as a proposal. The candidate must contain the updated authoritative input, its implementation, affected tests, and the completed adjustment record.

## 5. Run Formal Experiments

1. Submit only experiments required by the user or current authoritative input.
2. Before submitting a PBS script, apply every PBS job-script review and submission rule in the `miyabi-development` skill, including syntax, `group_list`, node count, queue, and evidence-based walltime checks.
3. Run scenarios in the order and concurrency relationship required by the authoritative input. When a scenario is a prerequisite, require it to be valid and passing before starting dependent scenarios.
4. After submission, use a background monitor or bounded waits. Do not perform high-frequency scheduler polling.
5. For every scenario, record the scenario identifier, candidate commit, job ID, run ID, artifact location, validity decision, product result, and core metrics.
6. After artifact publication, immediately read it back through the production reader. A readback failure makes the scenario invalid.
7. Preserve the logs and identities of failed or invalid runs, but exclude invalid runs from formal summaries and requirement satisfaction.

## 6. Adjust the Authoritative Input and Select Reruns

The authoritative input may be adjusted during execution in exactly these three cases:

1. **New user requirement.** The user adds, removes, corrects, or reprioritizes a requirement during execution. The latest user instruction is the adjustment trigger, but the executor must still review the current code before changing the design or implementation.
2. **Implementation evidence.** Review of the current code, tests, configuration, runtime behavior, or external interface produces clear evidence that the current design cannot be implemented as written, or that implementing it as written would require materially more complex code than an adjusted design. Relevant complexity evidence includes additional persistent states, compatibility paths, coordination services, recovery branches, cross-component coupling, or duplicated authority that the adjusted design can avoid. Preference, unfamiliarity, or a smaller diff is not sufficient evidence.
3. **Performance improvement found during review or optimization.** During a review, profiling, benchmarking, or optimization pass, the executor may independently identify and adopt a design adjustment that can improve performance. The evidence must identify the affected hot path, cost, or resource bottleneck and explain why the design change addresses it. The adjustment must not silently weaken correctness, fault recovery, user-visible success conditions, or experiment validity. When executable measurement is available, validate the performance claim with a representative before/after comparison; otherwise label the improvement as analytically supported but not yet measured.

For every adjustment in these three cases, perform the following steps before continuing implementation of the affected path:

1. Review the current code and record the inspected modules, symbols, call paths, configuration, tests, and relevant runtime or experiment evidence. Use CodeGraph first when `.codegraph/` exists and code relationships are involved.
2. Identify the exact authoritative document, contract owner, requirement identifiers, phase gates, tests, and experiment scenarios affected by the proposed adjustment.
3. Record a design-adjustment entry in `progress.md` and link it from `execution.md`. The entry must include:
   - trigger category and, for a user-triggered change, the user instruction;
   - current-code review scope and precise evidence locations;
   - the observed implementation impossibility, complexity cost, or performance opportunity;
   - adjustment rationale and alternatives considered;
   - the old design contract and the complete new design contract, including states, interfaces, ownership, failure behavior, configuration, and lifecycle changes that are affected;
   - affected requirement IDs, code paths, tests, validation, formal scenarios, thresholds, and prior evidence;
   - expected simplification or performance effect, validation method, and unresolved risk.
4. Update the contract-owning Spec or package member so that it contains the complete current design. Do not leave the new contract only in `progress.md`, a code comment, a commit message, or an implementation diff. If ownership, package scope, entry information, execution order, phase gates, or completion changes, update the package entry document and implementation plan in the same change.
5. Update `requirements.csv` without reusing a retired stable ID. Preserve the prior row or status as superseded when needed, link it to the design-adjustment entry, and add or revise the rows that represent the new current contract.
6. Re-evaluate the implementation plan before editing code. Remove superseded names, states, compatibility paths, tests, gates, experiment rules, and documentation within the affected scope. Keep unrelated areas unchanged.
7. Implement the updated design and run the smallest affected checks that can validate both the new contract and the evidence that motivated the adjustment.

After any code, design, configuration, threshold, evidence-rule, or experiment-procedure change:

1. Identify the directly affected modules, behaviors, test owners, interfaces, and experiment scenarios before rerunning anything.
2. Rerun the smallest test set and the highest-impact formal scenario that cover the changed behavior. Start with one path when one path is sufficient.
3. Never rerun the full test suite or every scenario solely because a commit, branch, version, SHA, or source identity changed. Do not rerun everything merely to make all evidence share one source revision.
4. Expand validation only when an affected check fails, new evidence shows wider impact, the change modifies a shared path that actually affects more scenarios, or the user or current authoritative input explicitly requires broader validation. Record the impact-based reason for every expansion.
5. Documentation-only and presentation-only changes require only directly relevant static checks. Do not run runtime tests or experiments for those changes.
6. Evidence from an earlier candidate may remain applicable only when the design-adjustment record and impact analysis show that the validated contract, behavior, configuration, inputs, and environment were unaffected. Record this decision explicitly.
7. If an authoritative-input adjustment occurs while a formal run is active, do not mutate that candidate. Preserve and label its evidence against the earlier input revision, then establish a new candidate after the updated design, implementation, and affected checks are complete.

## 7. Diagnose and Record Failures

1. After a formal experiment fails, identify the earliest failure point and reproduce it in the lowest-cost environment that preserves the failure. Do not resubmit an unchanged approach without new evidence.
2. When practical, add the earliest reliable detector for the failure to the existing validator, test owner, or runbook.
3. Classify each failed run as `expected-red`, `product-failure`, `harness-failure`, `target-invalid`, or `infra-invalid` before deciding the next action.
4. After three consecutive `product-failure` or `harness-failure` results in the same validation domain without a materially different approach, stop repeating the approach and complete a failure review.
5. Record the evidence, diagnosis, affected requirements, next action, and whether prior evidence remains applicable in `failures.md` and the corresponding execution records.

## 8. Summarize and Complete

1. After every required scenario is valid, execute the current authoritative input's formal result-reading procedure against explicit run directories. Never use `latest` or an ambiguous match, and do not require `tools/summarize_runs.py` when the owning design persists and reads formal metrics through another production interface.
2. Verify result input counts, output or evidence counts, critical identities, integrity facts required by the authoritative input, and `git diff --check`.
3. Write the experiment report with formal results, invalid runs, execution problems, fixes, baseline comparisons, reused evidence, and known risks.
4. Audit every row in `requirements.csv` against the latest authoritative input set. For a package, confirm that every authoritative member is covered, every design-adjustment entry is reflected in the owning documents and evidence index, and no current requirement remains incomplete, unsupported, ambiguous, or backed only by invalid evidence.
5. Confirm that final tests pass, the candidate checkout and task/control worktree are clean, and no queued or running job remains for the implementation input.
6. Claim completion only when the required code, tests, formal experiments, summaries, reports, and task-scoped cleanup are complete. State any accepted limitation explicitly.
7. Move the completed Spec or the entire document package to `plans/DONE/<work-id>/` and the checked report package to `reports/checked/<work-id>/`. Preserve the package structure, update links whose targets are outside the package, and do not move authoritative member files independently.
8. In the final handoff, report the result, changed paths, authoritative-input adjustments and their evidence, important decisions, candidate and final commit identities, validation and experiment evidence, known limitations, and any remaining user action.
