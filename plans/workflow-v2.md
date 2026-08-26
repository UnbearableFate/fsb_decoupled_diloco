# Spec Implementation Workflow v2

This file defines how to execute a long-running Spec in this repository. The latest user instruction and applicable `AGENTS.md` files take precedence. The Spec defines required behavior and success conditions; this workflow defines execution records, phase gates, experiments, and completion.

Follow the global CodeGraph rule when source understanding is required. Follow the repository `AGENTS.md` and the `miyabi-development` skill before running tests or experiments.

## 1. Applicability and Execution Principles

1. Use this workflow when a Spec requires sustained implementation work, persistent evidence, formal experiments, or a report. Small, local changes do not require these artifacts unless the user or Spec explicitly requests them.
2. Before implementation, list every required deliverable: production code, tests, formal experiments, summaries, reports, and repository cleanup tied to the changed contract.
3. Implement the simplest internally consistent form of the current requirements. Apply the global and repository current-design-only rules without expanding the authorized scope.
4. If the user or Spec requires actual experiments, passing code review, static checks, and unit tests does not complete the task.
5. Judge experiment validity before judging product PASS or FAIL. An invalid run cannot satisfy a requirement or enter the formal summary.
6. Start with the lowest-cost check that can reliably expose the relevant failure. Do not perform validation unrelated to the current risk.
7. Select tests and experiments by behavioral impact. A change in commit, branch, version, SHA, or other source identity is not by itself a reason to rerun the full test suite or every experiment.

## 2. Initialize the Task and Evidence Records

1. Implement each Spec on an independent task branch. Never push the branch unless the user explicitly asks.
2. Inspect `HEAD`, `git status --short`, existing staged paths, user changes, immutable or read-only areas, and potentially reusable evidence. Preserve all unrelated work.
3. Create `reports/DOING/<spec-id>/` with these records:
   - `execution.md`: scope, current phase, environment, candidate identities, validation plan, experiment plan, and completion gates;
   - `requirements.csv`: requirement identifier, validation method, evidence location, status, and notes;
   - `progress.md`: material milestones, valid experiment results, decisions, and changes to remaining work;
   - `failures.md`: failures that affect correctness, validity, evidence, scheduling, or resource use.
4. Treat the Spec as the source of required behavior. `requirements.csv` is an execution and evidence index; it must not silently create, weaken, or replace a requirement.
5. Give every record entry a timestamp and the first eight characters of the relevant Git commit. Before the first task commit, record the starting `HEAD` and label worktree-only evidence explicitly.
6. Reuse prior evidence only after confirming that its source identity, behavior, configuration, inputs, environment, and validity remain applicable. Record the reuse decision and its basis.

## 3. Implement and Run Low-Cost Validation

1. Use CodeGraph first when `.codegraph/` exists and code symbols, call paths, or dynamic dispatch must be understood. Then inspect the live source, configuration, tests, and shared-module impact needed for the task.
2. Before editing, identify the directly affected modules, behaviors, public or shared interfaces, test owners, and experiment scenarios.
3. Implement the current design within the authorized scope. When the authoritative contract changes, remove task-obsolete code, interfaces, configuration, tests, and documentation instead of adding compatibility branches.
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
2. Commit the complete experiment candidate and require a clean working tree. The candidate commit must contain all code, configuration, scripts, tests, and documentation needed to interpret the run.
3. Record the full candidate commit, branch, configuration identity, required scenario set, and expected artifacts in `execution.md` and `requirements.csv`.
4. Do not modify the candidate worktree while a formal run is producing evidence for that candidate. If the candidate changes, classify the impact before deciding which evidence remains applicable.

## 5. Run Formal Experiments

1. Submit only experiments required by the user or current Spec.
2. Before submitting a PBS script, apply every PBS job-script review and submission rule in the `miyabi-development` skill, including syntax, `group_list`, node count, queue, and evidence-based walltime checks.
3. Run scenarios in the order and concurrency relationship required by the Spec. When a scenario is a prerequisite, require it to be valid and passing before starting dependent scenarios.
4. After submission, use a background monitor or bounded waits. Do not perform high-frequency scheduler polling.
5. For every scenario, record the scenario identifier, candidate commit, job ID, run ID, artifact location, validity decision, product result, and core metrics.
6. After artifact publication, immediately read it back through the production reader. A readback failure makes the scenario invalid.
7. Preserve the logs and identities of failed or invalid runs, but exclude invalid runs from formal summaries and requirement satisfaction.

## 6. Handle Changes and Select Reruns

1. After code, configuration, thresholds, evidence rules, or experiment procedures change, identify the directly affected modules, behaviors, test owners, interfaces, and experiment scenarios before rerunning anything.
2. Rerun the smallest test set and the highest-impact formal scenario that cover the changed behavior. Start with one path when one path is sufficient.
3. Never rerun the full test suite or every scenario solely because a commit, branch, version, SHA, or source identity changed. Do not rerun everything merely to make all evidence share one source revision.
4. Expand validation only when an affected check fails, new evidence shows wider impact, the change modifies a shared path that actually affects more scenarios, or the user or current Spec explicitly requires broader validation. Record the impact-based reason for every expansion.
5. Documentation-only and presentation-only changes require only directly relevant static checks. Do not run runtime tests or experiments for those changes.
6. When the current design changes, update the authoritative Spec or plan first, then remove superseded names, gates, result references, and task-owned compatibility paths. Keep unrelated areas unchanged.
7. Evidence from an earlier candidate may remain applicable only when the recorded impact analysis shows that the validated behavior, configuration, inputs, and environment were unaffected. Record this decision explicitly.

## 7. Diagnose and Record Failures

1. After a formal experiment fails, identify the earliest failure point and reproduce it in the lowest-cost environment that preserves the failure. Do not resubmit an unchanged approach without new evidence.
2. When practical, add the earliest reliable detector for the failure to the existing validator, test owner, or runbook.
3. Classify each failed run as `expected-red`, `product-failure`, `harness-failure`, `target-invalid`, or `infra-invalid` before deciding the next action.
4. After three consecutive `product-failure` or `harness-failure` results in the same validation domain without a materially different approach, stop repeating the approach and complete a failure review.
5. Record the evidence, diagnosis, affected requirements, next action, and whether prior evidence remains applicable in `failures.md` and the corresponding execution records.

## 8. Summarize and Complete

1. After every required scenario is valid, run `tools/summarize_runs.py` against explicit run directories. Never use `latest` or an ambiguous match.
2. Verify summary input counts, output row counts, critical identities, digests, and `git diff --check`.
3. Write the experiment report with formal results, invalid runs, execution problems, fixes, baseline comparisons, reused evidence, and known risks.
4. Audit every row in `requirements.csv`. No required item may remain incomplete, unsupported, ambiguous, or backed only by invalid evidence.
5. Confirm that final tests pass, the task worktree is clean, and no queued or running job remains for the Spec.
6. Claim completion only when the required code, tests, formal experiments, summaries, reports, and task-scoped cleanup are complete. State any accepted limitation explicitly.
7. Move the completed Spec to `plans/DONE/<spec-id>/` and the checked report package to `reports/checked/<spec-id>/`.
8. In the final handoff, report the result, changed paths, important decisions, candidate and final commit identities, validation and experiment evidence, known limitations, and any remaining user action.
