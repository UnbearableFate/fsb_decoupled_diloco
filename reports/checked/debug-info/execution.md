# Debug-info execution

- Work ID: `debug-info`
- Project root: `/work/xg24i002/x10041/fsb_decoupled_diloco`
- Authoritative input boundary: the single Spec `plans/DONE/debug-info/debug-info.md`; neighboring files are evidence, not requirements. Its execution-time locator is preserved in `relocation.csv`.
- Applicable instructions: root `AGENTS.md`, including its SDD Orchestrator repository profile; `sdd-orchestrator`; `miyabi-development`; current user objective.
- Starting Git state: branch `work/model-retention-cleanup`, HEAD `47553553482fce7e7fa17f51dedc8f9edc3d15fa`, no staged paths. The task branch is `work/debug-info` at the same starting HEAD.
- Protected unrelated worktree paths: modified `AGENTS.md`; deleted `plans/DOING/reviews/ponytail-audit.md`. Preserve both exactly. The untracked authoritative Spec is task-owned.
- Final report root: `reports/checked/debug-info/`; preparation artifacts: `reports/checked/debug-info/sdd/`; completed input root: `plans/DONE/debug-info/`. Execution-time locators are preserved in `relocation.csv` and immutable evidence.
- SDD-specific problem report: `reports/checked/debug-info/sdd-orchestrator-issues.md`; it records every observed workflow integration, handoff, command-fidelity, and reader-invocation problem with its correction.
- Primary roles: Coordinator `/root`; Code Agent `/root/code_agent`; Verification Agent `/root/verification_agent`.
- Exclusive writers: Coordinator owns this file, `requirements.csv`, `progress.md`, `failures.md`, `jobs.csv`, consensus, Git, and relocation; Code owns implementation design and, after consensus, assigned production/tests/docs; Verification owns validation design and, after consensus, assigned acceptance intent/checks.
- Runtime context at initialization: `miyabi-g1`, no `PBS_JOBID` or `PBS_NODEFILE`; this is a Miyabi login/control-plane shell. Project-environment checks must run in one recorded interactive compute allocation.
- Observable success: all current Spec requirements have direct or integration evidence; `detail_debug_info=false` skips detail collection/output; enabled Learner and Syncer JSONL/W&B ordering and fields are correct; `learner_contributions` has no `cycle_mean_loss`; `summary.json` is superseded; focused checks pass; Experiment 05 `normal` passes with detail debug, online W&B, and validation.
- Persistence: durable records, append-only `P`, `C`, records-only `R`, and `F` checkpoints are required. Formal evidence is create-only. Candidate/preflight/formal work uses a clean detached checkout pinned to `C`.
- External work: one continuous interactive PBS validation window, candidate preflight, then one formal Experiment 05 `normal` submission. Every allocation/submission attempt is pre-created in `jobs.csv`, reconciled terminally, and read through the production evidence reader.
- Preparation checkpoint `P`: `d181941` on `work/debug-info`.
- Current phase: all implementation, validation, formal, ledger, relocation, and post-move gates pass;
  final checkpoint `F` remains.
- Resolved material contract: loss/report authority fields are removed and Experiment 05 uses the complete target-step Syncer detail row; the adjustment is recorded in `progress.md` and the authoritative Spec.
- Completion gates: consensus accepted by all three roles; `P`; implementation and focused validation; `C`; clean-candidate preflight; `R`; formal normal terminal/read back; requirement/job audits; whole-package relocation; post-move gate; `F`.

- Validated implementation commits before `C`: `49029d8` (runtime, tests, acceptance, and generator
  contract) and `5233698` (strict generator coverage for the existing evaluation module).
- Candidate checkpoint `C`: `d89c2d8`, checked out detached and clean at
  `/work/xg24i002/x10041/fsb_decoupled_diloco-debug-info-candidate`.
- Records-only checkpoint `R`: `e746b12`, created after clean-candidate preflight and before the
  first formal submission; candidate source, harness, tests, and acceptance remain pinned to `C`.

Initialized 2026-09-02 on starting commit `47553553`; evidence before `P` is worktree-only.
