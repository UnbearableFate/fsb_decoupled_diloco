# FS-DiLoCo runtime reliability execution record

## Task identity

- Work ID: `fs-diloco-runtime-reliability`
- Workflow: `plans/workflow-v2.md`
- Task branch: `work/fs-diloco-runtime-reliability`
- Starting commit: `94eb7d246cb0b71176c63d184677f73bf9336599` (`94eb7d24`)
- Started: `2026-09-04T01:33:07+09:00`
- Current phase: Phase 6 complete; post-move gate passed and this package is ready for `F`
- Coordinator: root agent; this record package has one writer
- Environment: Miyabi login host `miyabi-g1`; login-node activity is control-plane and static inspection only

## Input boundary

- Execution-time package root: `plans/DOING/spec/new-monitor-and-fix-bug/`
- Current package root: `plans/DONE/fs-diloco-runtime-reliability/`
- Execution-time entry document: `plans/DOING/spec/new-monitor-and-fix-bug/README.md`
- Current entry document: `plans/DONE/fs-diloco-runtime-reliability/README.md`
- Entry status: excluded from the authoritative member list; it owns only the manifest, contract routing, and cross-member composition.
- Current execution-plan member: `plans/DONE/fs-diloco-runtime-reliability/implementation-plan.md`
- Stable work ID: `fs-diloco-runtime-reliability`

The exact authoritative member set, in required reading order, is:

| Order | Member | Contract owner | State at preparation |
| ---: | --- | --- | --- |
| 1 | `durable-artifact-namespace-design.md` | `DAN-*`, artifact paths, directory durability, publisher preconditions, runtime cleanup layout | committed at `94eb7d24` |
| 2 | `bootstrap-launch-ownership-design.md` | `BLO-*`, bootstrap source/state ownership, Launcher ordering, registration authorization | committed at `94eb7d24` |
| 3 | `pending-launch-timing-safety-design.md` | `PLT-*`, shared timing config, fresh wall-clock boundaries, deadline and terminal fence timing | committed at `94eb7d24` |
| 4 | `monitor-switch-design.md` | `MON-*`, observation config, monitor lifecycle/schema, validation, W&B, `clean_run` packaging | committed at `94eb7d24` |
| 5 | `implementation-plan.md` | `PLAN-*`, execution order, ownership, validation, evidence, formal scenario and completion gates | worktree-only controlled adjustment DA-001 over committed blob `eb9ca755` |

After the entry, the documents were read in the required order above and then the execution plan was read. No neighboring plan, historical report, or completed design is an authoritative package member. The entry document is worktree-only because DA-001 updates its stable-ID manifest and required `R` lifecycle; its starting committed blob is `408cdc12`.

## External governing inputs

| Path | Role | State at preparation |
| --- | --- | --- |
| `AGENTS.md` | repository policy | committed blob `ff779672`, present in starting commit `94eb7d24` |
| `paper_as_docs/scope.md` | supported environment and excluded failure classes | committed blob `863ac453`, present in starting commit `94eb7d24` |
| `plans/workflow-v2.md` | execution, evidence, candidate, formal-run and completion lifecycle | committed blob `4ce722cf`, present in starting commit `94eb7d24` |

The preparation checkpoint and every candidate must contain these exact governing versions unless a controlled adjustment records a later version. No unrelated `paper_as_docs/` content is in scope.

## Controlled design adjustments

- [DA-001](progress.md#da-001-required-final-experiment-05-normal-adamw-run) records the user's 2026-09-04 requirement to run one final Experiment 05 `normal` AdamW formal scenario. It changes only the implementation-plan-owned validation, candidate/record lifecycle and completion gates. The package root, authoritative product members, entry status, contract ownership and execution order are unchanged.

## Current implementation map

CodeGraph was consulted before repository search. The live source then confirmed these unique ownership and nearest-test boundaries.

| Contract | Production paths and call boundary | Nearest existing test or validator owner |
| --- | --- | --- |
| DAN paths and publication | `fs_diloco/storage/paths.py` (`RunPaths`, `prepare_run_dirs`); `atomic_io.py` (`ensure_dir`, `publish_create_only_bytes`); `fs_diloco/tools/init_run.py`; `storage/run_initializer.py`; `storage/data_artifact.py`; `storage/tensor_codec.py` | `tests/storage/test_publication.py`, `test_run_initializer.py`, `test_data_artifact.py`, `tests/test_tensor_codec.py`, `tests/test_atomic_io.py` |
| DAN global/update integration | `fs_diloco/runtime/services/merge.py`; `runtime/learner.py`; `runtime/syncer.py`; `storage/authority.py` publication calls | `tests/test_merge.py`, `tests/runtime/test_syncer_composition.py`, `test_syncer_fault_boundary.py`, `test_learner_control.py` |
| DAN cleanup and analysis | `fs_diloco/storage/artifact_cleanup.py`; `fs_diloco/tools/analysis.py`; current `fs_diloco/tools/clean_run.py` | `tests/storage/test_publication.py`, `tests/tools/test_analysis.py`; root `clean_run` will use the specified static and CLI smoke rather than a dedicated pytest |
| BLO Authority fence | `fs_diloco/storage/authority.py` pending CAS and registration operations | `tests/storage/test_authority_membership.py`, `test_launch_authorization.py` |
| BLO Launcher and Learner | `fs_diloco/tools/launch_independent_run.py`; `fs_diloco/runtime/learner_entrypoint.py` | `tests/tools/test_launch_independent_run.py`, `tests/runtime/test_learner_entrypoint.py` |
| BLO/PLT Syncer pending path | `fs_diloco/runtime/services/dynamic_capacity.py`; scheduler boundary in `runtime/pbs_scheduler.py` remains monotonic-budget owner | `tests/runtime/test_dynamic_capacity_service.py`; `test_pbs_scheduler.py` only if live impact reaches the unchanged scheduler contract |
| PLT config and terminal | `fs_diloco/core/config.py`; `runtime/services/terminal.py`; `storage/authority.py::resolve_hard_crash` | `tests/test_config.py`, `tests/runtime/test_terminal_service.py`, `tests/storage/test_state_machine.py`, Launcher test above |
| MON actor components | current `fs_diloco/observability/monitor.py` and `logging_utils.py`; integrations in `runtime/learner.py`, `learner_entrypoint.py`, `syncer.py`, `syncer_entrypoint.py`, `services/merge.py`, `terminal.py`, `dynamic_capacity.py`, and terminal-close tooling | `tests/runtime/test_monitor.py` is the single monitor/validation/W&B functional owner; adjacent composition/startup/terminal/capacity owners change only when their boundary changes |
| MON run layout and config | `fs_diloco/core/config.py`; `storage/paths.py`; `tools/init_run.py`; `storage/run_initializer.py` | `tests/test_config.py`, `tests/storage/test_run_initializer.py` |
| MON tool and website | move `fs_diloco/tools/clean_run.py` to `tools/clean_run.py`; update `website/scripts/generate_reference.py`, generated reference data, user guide, reference and fault-tolerance pages | delete `tests/test_clean_run.py` as required; website rendered/reference checks and static CLI smoke own the remaining surface |
| MON Experiment 05 consumer | `do_experiments/full_protocol/experiment05/{experiment_adamw.yaml,evidence.py,validate.py,allocation_runner.py,rank_wrapper.py,README.md,RUNBOOK.md,ADR.md,GLOSSARY.md}` | dependency-light `validate.py`, detached prepare-only preflight, then formal `PLAN-EXP05-S01` |

The implementation now has one flat UUID update layout, source-fenced pending launch state, action-local deadline decisions, active-only actor monitors, independent validation, gated W&B, and a root maintenance-only `tools/clean_run.py`. Repository-wide current-surface searches found no superseded runtime path, switch, type, event, or tool entry after the integrated validation pass.

## Validation plan

Login-host static work may include source inspection, CodeGraph, repository residual searches, Markdown/link checks, shell syntax, Python syntax compilation that does not use the project environment, generated-file diff review, and `git diff --check`.

Project Python tests, Ruff, environment-dependent validators and candidate preflight will run in one or more continuous Miyabi interactive compute allocations. Each allocation will be recorded in `jobs.csv` before its results are retained, and the same live PTY will be reused across the corresponding validation window. The initial owner set is the exact test set named by DAN, BLO, PLT and MON plus the existing Experiment 05 dependency-light validator; validation expands only from concrete shared-path failure evidence.

The user-required formal plan is exactly one final Experiment 05 scenario: `submit.sh normal adamw`. It runs only after affected validation passes, candidate `C` is committed, a clean detached checkout is prepared, the actual submitter preflight passes, and records-only commit `R` exists. The formal artifact must pass validity and product checks, production readback, and terminal scheduler reconciliation. No historical run substitutes for this scenario and no relative-baseline improvement is required.

## Checkpoint identities

| Checkpoint | Identity | State |
| --- | --- | --- |
| Starting HEAD | `94eb7d24` | recorded |
| Preparation `P` | `05156ae7` | committed package boundary, DA-001, 102-row requirement index and implementation map; no runtime behavior changed |
| Implementation checkpoint | `5a3cef9` | complete production, test, Experiment 05 consumer and documentation implementation; Python and residual gates passed |
| Rejected candidate attempt | `38e9f0fe` | detached preflight passed, but post-preflight documentation audit found an obsolete baseline-relative/three-to-five-attempt instruction; rejected before `R` or formal submission |
| Rejected formal candidate | `f71c721e` | preflight passed, but formal allocation initialization exposed a missing `expected_source` harness argument before actors launched |
| Rejected candidate attempt | `2919cc48` | expanded preflight passed, but persisted a 475 MiB initialized model tree inside the report package; rejected before `R` or formal submission |
| Rejected formal candidate | `66afded7` | preflight passed, but MPI ranks could not publish terminal records because allocation setup omitted their create-only parent directories |
| Rejected formal candidate | `12f7a803` | reached global 25, but one Learner hit a concurrent flat-cleanup disappearance and prevented finalization |
| Cleanup correction checkpoint | `80a39342` | concurrent other-owner disappearance tolerance, deterministic regression, and invalid-attempt records |
| Candidate `C` | `ddf9cae5` | concurrent other-owner cleanup tolerance and refreshed website source; accepted after clean detached executable preflight |
| Records-only `R` | `81a5a68` | accepted-candidate preflight, exact candidate identity, and terminal scheduler reconciliation recorded before formal submission |
| Finalization `F` | this finalization commit | exact identity is cited externally after commit to avoid a recursive successor |

## Completion gates

Completion requires every current requirements row to be `PASS` or explicitly authorized `LIMITATION_ACCEPTED`, all task-owned PBS rows to be terminal, the formal `normal` AdamW run to be valid and product-PASS with successful production readback, the complete plan/report packages to be relocated together, and the post-move gate to pass before `F`.

## Accepted formal candidate

- Candidate: `ddf9cae5e6078b67cc7d8ee3dfed1aa140aa546a` (`ddf9cae5`).
- Source branch: `work/fs-diloco-runtime-reliability`.
- Detached checkout: `/work/xg24i002/x10041/fsb_decoupled_diloco-candidate-ddf9cae`; clean and detached at the candidate identity.
- Input package at execution: `plans/DOING/spec/new-monitor-and-fix-bug/`; its current locator is `plans/DONE/fs-diloco-runtime-reliability/`, with the exact authoritative member set and ordering recorded above.
- Configuration: candidate-owned `do_experiments/full_protocol/experiment05/experiment_adamw.yaml`; resolved optimizer `adamw`, target `K=25`, eight Learners plus one Syncer in one nine-node allocation.
- Required scenario set: exactly `PLAN-EXP05-S01`, `normal` with the AdamW profile. No historical run, invalid attempt, baseline, or other Experiment 05 scenario may substitute.
- Preflight evidence: `preflight/ddf9cae5/candidate-validation.json`, `preflight/ddf9cae5/submit-normal-adamw.txt`, and bounded allocation-initialization record `preflight/runtime-initialization/ddf9cae5e607.json`; all passed on `3288692.opbs`, and prepare-only reported `allocation_job_id=NOT_SUBMITTED`.
- Expected formal outputs: one explicit candidate-labeled run root under `runs/full_protocol/experiment05/`, one matching log root under `logs/experiment05/`, and one create-only formal JSON under this report package's `formal/` directory.
- Accepted formal result: `formal/20260904_043050_e1_adamw_normal.json`, PBS job `3288696.opbs`, `validity.valid=true`, `product_pass=true`, finalized global 25, training time `608.3972368240356` seconds, target training loss `3.0347583634512767`, and target validation loss `3.0677141404151915`.
- Production readback: `formal/readback-normal-adamw-ddf9cae5.log`, interactive job `3288725.opbs`; immutable evidence, finalized metrics, terminal summary, eight Learner slots, global 25 and retained global pair matched from the explicit paths.

## Formal acceptance contract

| Criterion | Sole source and unit | Required comparison/scope |
| --- | --- | --- |
| Candidate identity | top-level formal `candidate_commit` | exact equality with full `C`; one required scenario only |
| Final global | finalized Authority snapshot and resolved config | `global_model.version == sync.stop_after_outer_steps == 25` |
| Training time | `run_state.training_time_seconds`, read by `fs_diloco.tools.analysis.read_finalized_metrics`; seconds | finite and strictly `< 1200.0` |
| Target training loss | unique complete target `syncer_cycle` field `train/mean_snapshot_last_step_loss` at `global/step=25` | finite and strictly `< 3.15`; no recomputation or baseline substitution |
| Validation | unique `diagnostics/validation/g25.json` | schema/identity valid, `status=succeeded`, and finite nonnegative loss; correctness guardrail, not a baseline-relative product threshold |
| Process completion | allocation/rank/actor harness records | final Syncer exit 0, all nine rank wrappers complete, every recorded actor process group reaped |
| Evidence result | immutable formal JSON | `validity.valid=true`, every validity condition true, `product_pass=true`, every absolute product gate true |
| Readback | production evidence reader using explicit run root and formal path | succeeds after publication; failure makes the run invalid |

Strict boundary behavior, including adjacent representable floats, `NaN` and both infinities, passed the candidate validator. No relative-baseline improvement, aggregate metric, or permitted fallback exists for this correctness-confirmation run.
