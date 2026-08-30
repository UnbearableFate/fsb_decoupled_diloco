# Spec Implementation Workflow v2.1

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
   - `requirements.csv`: requirement identifier, current source location, validation method, evidence location, requirement status, evidence class, deferred gate when applicable, and notes, including superseded or revised requirements;
   - `progress.md`: material milestones, valid experiment results, design-adjustment records, decisions, and changes to remaining work;
   - `failures.md`: failures that affect correctness, validity, evidence, scheduling, or resource use;
   - `jobs.csv` when PBS work is in scope: every validation, formal, invalid, canceled, or cleanup-relevant job and allocation needed to prove resource ownership and terminal state.
4. Record the input boundary in `execution.md`. For a package, include the package root, entry document, the entry document's inclusion or exclusion status, authoritative member files, ownership rules, reading/execution order, and each member's committed or worktree-only state. Keep the package as a set of owned documents; do not concatenate it into a duplicate Spec.
5. Treat the current authoritative input set as the source of required behavior. `requirements.csv` is an execution and evidence index; it must not silently create, weaken, or replace a requirement. Preserve member-local requirement and scenario identifiers, and record their source path and section when the identifier alone is ambiguous. When Section 6 changes a requirement, update the owning input first, then update the corresponding row without erasing its prior status or adjustment reference.
6. Keep requirement satisfaction separate from evidence classification:
   - `status` uses `PENDING`, `PASS`, `FAIL`, `LIMITATION_ACCEPTED`, or `SUPERSEDED`;
   - `evidence_class` uses a task-defined controlled vocabulary such as `DIRECT`, `INTEGRATION`, `MAPPED`, `PARTIAL`, or `BOUNDARY`;
   - `deferred_to` names one exact later gate whenever the current phase does not close the requirement.
   `MAPPED`, `PARTIAL`, or `BOUNDARY` evidence does not by itself mean that a requirement has passed. A verified unsupported boundary may be `PASS` only when the authoritative requirement is to enforce or document that boundary. Missing required behavior may use `LIMITATION_ACCEPTED` only with an explicit acceptance reference.
7. Reconcile the rows owned by a phase before closing that phase. Every owned row must be `PASS`, `FAIL`, `LIMITATION_ACCEPTED`, `SUPERSEDED`, or remain `PENDING` with one exact `deferred_to` gate and current evidence. When the deferred gate later passes, update the affected rows then; do not postpone a large undifferentiated status conversion until final completion.
8. Give every record entry a timestamp and the first eight characters of the relevant Git commit. Before the first task commit, record the starting `HEAD` and label worktree-only evidence explicitly.
9. Reuse prior evidence only after confirming that its source identity, behavior, configuration, inputs, environment, and validity remain applicable. Record the reuse decision and its basis.
10. Use paths that survive report-package relocation:
   - use package-relative locators for evidence inside `reports/DOING/<work-id>/`;
   - pass the active report root from the control worktree instead of hard-coding `reports/DOING` or `reports/checked` in candidate code or experiment harnesses;
   - keep execution-time paths in immutable evidence as historical facts, but use a separate current locator or relocation manifest when the artifact moves.
11. Treat published formal evidence as immutable. Correct or extend it with a create-only superseding artifact that names the earlier artifact; do not rewrite the original validity decision, metrics, command arguments, or execution-time paths.

## 3. Implement and Run Low-Cost Validation

1. Use CodeGraph first when `.codegraph/` exists and code symbols, call paths, or dynamic dispatch must be understood. Then inspect the live source, configuration, tests, and shared-module impact needed for the task.
2. Before editing, identify the directly affected modules, behaviors, public or shared interfaces, test owners, and experiment scenarios.
3. Implement the current design within the authorized scope. If implementation or review reaches one of the Section 6 design-adjustment conditions, stop implementing the affected path and complete that section's code review, evidence record, and authoritative-input update first. When the authoritative contract changes, remove task-obsolete code, interfaces, configuration, tests, and documentation instead of adding compatibility branches.
4. Run applicable checks in increasing order of cost:
   - shell, PBS, and Python syntax checks;
   - configuration, schema, and static validators;
   - Ruff, `git diff --check`, and affected tests;
   - repository-wide searches for obsolete references affected by the changed contract.
5. Before running `pytest`, Ruff, or another check that uses the project virtual environment, follow `miyabi-development` and use an interactive compute node as required by the repository instructions. Apply the persistent-allocation procedure below instead of submitting one batch job per check.
6. Before a formal multi-node job, use the smallest practical compute allocation to verify the production interpreter, dependencies, configuration loading, run initialization, and actor entry points. This low-cost environment check complements, but does not replace, the candidate preflight in Section 4.
7. Never run training, GPU, MPI, or distributed workloads on a login node.
8. An unchanged experiment directory proves only that the directory did not change. When shared production code changes, identify and record which existing experiments may be affected.

### Persistent Interactive Validation Allocations

When repository policy requires an interactive compute node:

1. Assign one validation owner for each continuous validation window. When the user delegates validation to a subagent, that subagent owns the interactive allocation and reports results to the coordinator; source corrections remain with the authorized implementation owner unless the user directs otherwise.
2. Acquire one `qsub -I` allocation with an evidence-based walltime; use one hour when that is the user-requested or otherwise sufficient validation window. Record its job ID, queue, host, requested walltime, start time, expected expiry, owner, and session handle in `jobs.csv` before relying on its results.
3. Reuse the same live PTY for formatting checks, lint, affected tests, runtime probes, and correction reruns in that validation window. Keep the allocation live while the implementation owner applies an in-scope correction when practical. Do not submit a separate non-interactive PBS job for each Ruff or pytest invocation.
4. Write every retained command, result, and JUnit or validator artifact to a shared report or control path. Node-local `/tmp` output is transient and cannot serve as final evidence unless it is copied to a verified shared path before the allocation ends.
5. If `qsub -I` is rejected before allocation, classify the queue or interface failure and correct the request. Do not silently replace the workflow with per-check batch submissions unless the user or repository policy explicitly authorizes that mode.
6. Before the requested walltime expires, stop starting checks that cannot finish with teardown margin. Exit the PTY cleanly, confirm the job's historical terminal state, and update the job ledger. Acquire one replacement interactive allocation only when validation work remains; the replacement starts a new continuous validation window.

## 4. Establish the Formal Candidate

1. Before formal experiments, require all applicable low-cost checks and affected tests to pass or have a documented, accepted exception.
2. Commit the complete experiment candidate as candidate commit `C`. At that point, require the implementation worktree to be clean. `C` must contain the authoritative Spec or complete document package and all code, configuration, scripts, tests, and documentation needed to interpret the run. It may contain the execution records accumulated before candidate establishment, but it cannot contain its own commit identity.
3. Create a dedicated candidate checkout pinned to exactly `C`, preferably a detached Git worktree, and verify that checkout is clean. Run every formal command from that checkout or from an immutable remote source bundle proven to contain exactly `C`; do not run a formal scenario from a branch that can advance during evidence collection.
4. Before declaring `C` candidate-ready, record the exact acceptance contract owned by the current authoritative input. For every product metric, record its sole source, unit, comparison operator, finite-value rule, per-scenario or aggregate scope, and whether another scenario or baseline may substitute for it. Record every correctness or quality guardrail that must hold alongside the primary metric.
5. Exercise the acceptance formula in the candidate's validator. For floating-point thresholds, test the exact boundary, the immediately adjacent representable values on both sides when meaningful, `NaN`, and positive and negative infinity. A validator must preserve strict versus inclusive comparisons and must not recompute a persisted formal metric through an alternate oracle.
6. Run an executable formal-candidate preflight from the clean detached checkout of `C`. The preflight must call the same harness functions and entry points used by formal submission in a dry-run or prepare-only mode that cannot launch the formal workload, not a duplicate approximation. It must:
   - import the submit, allocation, evidence, and actor entry paths used by the formal command;
   - invoke the actual scenario-configuration materializer for the normal configuration and every materially different override equivalence class;
   - load each resolved configuration through the production loader and verify its expected override, immutability, and create-only publication behavior;
   - validate candidate provenance, command construction, required environment values, output-path construction, and the intended report-root parameter;
   - exercise production interpreter and dependency boundaries on the smallest practical allocation when they cannot be proven without compute resources.
   Write preflight output only to an isolated namespace labeled as non-formal evidence. The preflight is a low-cost executable wiring check. It does not establish distributed correctness, performance, fault behavior, or a formal product result.
7. Treat the candidate as ready only when all of these conditions hold: the candidate checkout is clean and detached; applicable static checks and affected tests pass; the acceptance-contract boundary checks pass; and the executable formal preflight passes.
8. If the preflight exposes a source, configuration, harness, entry-point, or authoritative-input defect, do not submit a formal scenario from that candidate. Correct the owning path, run the smallest affected validation, create a new commit `C`, and repeat the detached-checkout preflight. Retain the rejected candidate and preflight result as non-formal evidence.
9. In a separate control worktree, record the accepted `C`, its source branch, input root and authoritative file set, configuration identity, acceptance contract, required scenario set, preflight evidence, and expected artifacts in `execution.md` and `requirements.csv`. Commit this records-only update as record commit `R` before submitting the first formal scenario. `R` is not the experiment candidate and must not change the candidate's code, configuration, harness, tests, or authoritative input.
10. Do not require `R` to contain its own commit identity. Later record entries may cite `R`; this deliberate one-commit lag prevents a tracked record from recursively trying to include the hash of the commit that contains it.
11. Keep the dedicated candidate checkout unchanged while formal runs produce evidence for `C`. Execution records and evidence indexes may advance in the control worktree, but every scenario record must continue to identify `C` as the source candidate.
12. If candidate code, configuration, harness, tests, acceptance rules, or authoritative input changes, create a new candidate commit and candidate checkout. Classify the impact before deciding which earlier evidence remains applicable; a records-only commit does not by itself create a new candidate.
13. Do not establish a formal candidate while a required design adjustment is only recorded as a proposal. The candidate must contain the updated authoritative input, its implementation, affected tests, and the completed adjustment record.

## 5. Run Formal Experiments

1. Submit only experiments required by the user or current authoritative input.
2. Before submitting a PBS script, apply every PBS job-script review and submission rule in the `miyabi-development` skill, including syntax, `group_list`, node count, queue, and evidence-based walltime checks.
3. Before each submission, resolve the exact purpose, candidate, scenario, command, requested resources, and intended evidence location. Create the job-ledger entry before submission and fill in the scheduler-assigned job ID immediately afterward. Use one `jobs.csv` row per PBS job or interactive allocation, with at least: purpose, candidate, scenario, interactive or batch mode, job ID, queue, host, requested and used walltime, submit/start/end times, live and historical scheduler state, exit status, evidence location, validity or cleanup classification, and notes.
4. Run scenarios in the order and concurrency relationship required by the authoritative input. When a scenario is a prerequisite, require it to be valid and passing before starting dependent scenarios.
5. After submission, use a background monitor or bounded waits. Do not perform high-frequency scheduler polling.
6. For every scenario, record the scenario identifier, candidate commit, job ID, run ID, artifact location, validity decision, product result, acceptance-formula result, guardrail results, and core metrics.
7. After artifact publication, immediately read it back through the production reader. A readback failure makes the scenario invalid.
8. When a job ends or disappears from the live queue, reconcile its ledger row with both live and historical scheduler information. Absence from the live queue alone is not evidence of successful completion.
9. Publish formal scenario evidence with create-only semantics. If a validity decision, metric interpretation, or other published record needs correction, add a superseding artifact that names the original; do not edit the original artifact in place.
10. Preserve the logs and identities of failed, canceled, obsolete, or invalid runs and classify them in the job ledger. Exclude invalid runs from formal summaries and requirement satisfaction.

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

### Performance Optimization Attempts

When performance is an acceptance condition or a design adjustment is being evaluated:

1. Before the first attempt, record the optimization envelope in `progress.md` or a linked create-only artifact. The envelope must be owned by the user instruction or authoritative input and must define: the sole primary metric source, unit, formula, and comparison operator; correctness and quality guardrails; immutable workload fields; minimum and maximum attempt counts; success condition; stop condition; and any permitted best-result fallback.
2. Count an optimization attempt only when it is a distinct, evidence-backed intervention with a named hypothesis. Repeating an unchanged run to collect variability may support an attempt, but does not count as another optimization attempt.
3. Continue until the valid-attempt count reaches the recorded minimum, even if an earlier attempt already met the target. At the minimum, stop if at least one retained attempt satisfies the success condition; otherwise continue with materially different hypotheses until either the target is met or the maximum valid attempt count is reached. Preserve the best valid guardrail-compliant result throughout the loop.
4. For each attempt, record its identifier, hypothesis, exact change, candidate or source revision, environment, inputs, warm-up and measurement window, primary and guardrail metrics, observed variability, validity decision, and adoption decision.
5. Count an unsuccessful attempt toward the maximum only when a valid execution tested the named hypothesis. An infrastructure failure, invalid harness, or run that never exercised the intervention does not count as an optimization attempt.
6. Do not improve the primary metric by weakening the semantic workload, correctness, fault recovery, required output, or quality guardrail. Change one of those contracts only through an explicit authoritative-input adjustment before measuring the revised design.
7. At the maximum valid attempt count, use the preserved best result only when the user or authoritative input explicitly permits a best-result fallback. The selected result must still satisfy every non-negotiable guardrail, and the unmet primary target must be recorded as `LIMITATION_ACCEPTED` with the exact acceptance reference rather than as `PASS`; then close the loop and follow the defined scenario order. Without an authorized fallback, record the requirement as `FAIL` and follow the authoritative failure policy instead of advancing implicitly.
8. After adopting an optimization, apply the design-adjustment rules when the authoritative contract changed, and always apply the impact analysis, validation, candidate replacement, and selective-rerun rules in this section and Section 4.

After any code, design, configuration, threshold, evidence-rule, or experiment-procedure change:

1. Identify the directly affected modules, behaviors, test owners, interfaces, and experiment scenarios before rerunning anything.
2. Rerun the smallest test set that covers the changed behavior. When existing formal evidence is affected, establish the required replacement candidate under Section 4 and then rerun the highest-impact affected formal scenario. Start with one path when one path is sufficient.
3. Never rerun the full test suite or every scenario solely because a commit, branch, version, SHA, or source identity changed. Do not rerun everything merely to make all evidence share one source revision.
4. Expand validation only when an affected check fails, new evidence shows wider impact, the change modifies a shared path that actually affects more scenarios, or the user or current authoritative input explicitly requires broader validation. Record the impact-based reason for every expansion.
5. Documentation-only and presentation-only changes that do not alter an authoritative contract require only directly relevant static checks. Do not run runtime tests or experiments for those changes.
6. Evidence from an earlier candidate may remain applicable only when the design-adjustment record and impact analysis show that the validated contract, behavior, configuration, inputs, and environment were unaffected. Record this decision explicitly.
7. If an authoritative-input adjustment occurs while a formal run is active, do not mutate that candidate. Preserve and label its evidence against the earlier input revision, then establish a new candidate after the updated design, implementation, and affected checks are complete.

## 7. Diagnose and Record Failures

1. After a formal experiment fails, identify the earliest failure point and reproduce it in the lowest-cost environment that preserves the failure. Do not resubmit an unchanged approach without new evidence.
2. When practical, add the earliest reliable detector for the failure to the existing validator, test owner, or runbook.
3. Classify each unsuccessful or canceled run as `expected-red`, `product-failure`, `harness-failure`, `target-invalid`, `infra-invalid`, or `obsolete-contract-canceled` before deciding the next action.
4. After three consecutive `product-failure` or `harness-failure` results in the same validation domain without a materially different approach, stop repeating the approach and complete a failure review.
5. A canceled job never satisfies its scenario. Record why it was canceled, whether any partial artifact is retained, and whether cleanup is complete.
6. Record the evidence, diagnosis, affected requirements, next action, whether prior evidence remains applicable, and the terminal job-ledger classification in `failures.md` and the corresponding execution records.

## 8. Summarize and Complete

1. When formal scenarios are required, after every required scenario is valid, execute the current authoritative input's formal result-reading procedure against explicit run directories. Never use `latest` or an ambiguous match, and do not require `tools/summarize_runs.py` when the owning design persists and reads formal metrics through another production interface.
2. Verify result input counts, output or evidence counts, critical identities, integrity facts required by the authoritative input, and `git diff --check`.
3. Write the experiment report with formal results, invalid runs, execution problems, fixes, baseline comparisons, reused evidence, and known risks.
4. Audit every row in `requirements.csv` against the latest authoritative input set and reconcile all earlier phase deferrals. Every current requirement must be `PASS` or explicitly `LIMITATION_ACCEPTED`; obsolete requirements must be `SUPERSEDED`; no current row may remain `PENDING` or `FAIL`. Confirm that status is supported by the required evidence class and exact valid artifact, rather than inferred from a broad phase label or from `MAPPED`, `PARTIAL`, or `BOUNDARY` alone. For a package, also confirm that every authoritative member and stable identifier is covered and every design-adjustment entry is reflected in the owning documents and evidence index.
5. Reconcile `jobs.csv` with live and historical scheduler state. Every task-owned job or interactive allocation must have a terminal state, evidence or failure classification, and completed cleanup. Confirm that no queued or running task job remains.
6. Before moving the completion package, inventory every path that refers to it and classify each reference as one of: a package-relative locator, an active code/test/script dependency, a current external locator, or an immutable historical execution-time path. Resolve active lifecycle dependencies before the move. Do not rewrite immutable formal evidence merely to replace a historical `reports/DOING` path.
7. Move the completed Spec or entire document package to `plans/DONE/<work-id>/` and the complete report package to `reports/checked/<work-id>/`. Preserve internal package structure, keep internal evidence links package-relative, and add or update a relocation manifest for current external locators. Do not move authoritative member files independently. Once moved, treat the checked report package as final evidence; later work must use a new or explicitly reopened `reports/DOING` package and must not append to `reports/checked` implicitly.
8. Perform the post-move gate from the actual final locations. Verify package-internal links and evidence locators, relocation-manifest targets, absence of obsolete active references to the old paths, active script/validator/test path resolution, and `git diff --check`. If relocation required a code, test, validator, or harness change, run the smallest validation selected by behavioral impact. If the change affects formal behavior, configuration, scenario construction, acceptance, or evidence production, return to Section 4 and establish a new candidate instead of finalizing the old one.
9. Create finalization commit `F` in the task/control worktree after the post-move gate. `F` contains the final evidence index, audited requirements, report, package relocation, manifest, and required active-path updates. It must not change the formal behavior, configuration, scenario, acceptance contract, or evidence semantics of candidate `C`; any such change requires a new candidate and applicable formal reruns. `F` does not contain its own commit identity; the final handoff or external task record cites it without creating a recursive successor commit.
10. Audit the final repository state at `F`: the dedicated candidate checkout remains clean, detached, and pinned to the reported `C`; the task/control worktree is clean at `F`; the applicable final validations pass; every required formal scenario has valid evidence; and the job ledger is fully terminal.
11. Mark an external task or goal complete only after the final audit succeeds. If no external tracker exists, record that fact rather than inventing one.
12. Claim completion only when the required code, tests, formal experiments, summaries, reports, finalization commit, and task-scoped cleanup are complete. State every accepted limitation explicitly.
13. In the final handoff, report the result, changed paths, authoritative-input adjustments and their evidence, important decisions, candidate `C`, record commit `R`, finalization commit `F`, validation and experiment evidence, known limitations and compatibility implications, incomplete or deferred work, unresolved failures, and any remaining user action.
