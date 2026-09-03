# FS-DiLoCo runtime reliability progress

## 2026-09-04T01:33:07+09:00 — workflow preparation (`94eb7d24`)

- Created independent task branch `work/fs-diloco-runtime-reliability` from clean starting commit `94eb7d24`.
- Read the non-authoritative package entry, all five authoritative members in their prescribed order, `plans/workflow-v2.md`, `AGENTS.md`, and `paper_as_docs/scope.md`.
- Used CodeGraph before live repository search to map artifact publication, Authority pending operations, Launcher/Learner/Syncer coordination, time flow, terminal fences, monitor/validation/W&B composition, cleanup, Experiment 05 and website consumers.
- Established the exact production/test-owner map in `execution.md` and indexed all stable IDs in `requirements.csv`.
- Corrected the entry manifest's five baseline-document links from the non-resolving `../../DONE/` prefix to the current execution-path prefix `../../../DONE/`; this is a locator correction only and does not change package authority or product behavior.

### Initial impact judgment

- Static login-host checks: package and website links, obsolete-name/path searches, shell syntax and PBS literal review, generated-reference diff review, Python syntax compilation without the project environment, and `git diff --check`.
- Interactive compute checks: all pytest, Ruff, project-environment validation, CUDA-bound monitor/validation tests and the detached Experiment 05 preflight. One allocation will be reused per continuous validation window.
- Deterministic unit and integration tests remain the primary evidence for artifact crash prefixes, source/CAS interleavings, fake-clock timing boundaries, monitor switch matrices and injected writer failures.
- A full training run was not required by the original package, but the user's later instruction now requires exactly one final Experiment 05 `normal` AdamW formal run. This is tracked by DA-001 and `PLAN-EXP05-S01`; it does not justify rerunning the other six scenarios.

## DA-001 — required final Experiment 05 normal AdamW run

- Timestamp and starting revision: `2026-09-04T01:33:07+09:00`, `94eb7d24`.
- Trigger category: new user requirement.
- Trigger: “在最后进行一次 `do_experiments/full_protocol/experiment05` 的 normal adamw 实验以确认本次修改正确完成.”
- Current-code review: CodeGraph and live inspection covered `do_experiments/full_protocol/experiment05/scenarios.py`, `submit.sh`, `run_experiment.pbs`, `allocation_runner.py`, `evidence.py`, `validate.py`, `experiment_adamw.yaml`, `README.md`, `RUNBOOK.md`, and the most recent checked AdamW formal evidence at `reports/checked/experiment05-adamw-performance/`. The current submitter already supports the exact `normal`/`adamw` pair, clean detached candidates, prepare-only preflight, explicit active report roots and create-only evidence. The existing AdamW full profile uses eight Learners, target `K=25`, validation enabled, W&B disabled, and strict product thresholds of loss `<3.15` and training time `<1200.0` seconds. Its monitor/validation evidence readers still implement the superseded schema and must be updated under MON before candidacy.
- Observed contract change: the original implementation plan made formal PBS training optional. The new user requirement makes one concrete formal scenario a mandatory final completion gate and therefore makes detached preflight, records-only `R`, scheduler ledger reconciliation and production readback mandatory.
- Alternatives considered: reusing historical AdamW evidence was rejected because it predates the new artifact and monitor contracts; running all seven Experiment 05 scenarios was rejected because the user requested only `normal` AdamW and no evidence shows the other scenarios are behaviorally required; adding a performance comparison was rejected because the request is correctness confirmation, not a new optimization target.
- Old contract: no formal scenario by default; `R` existed only if validation was later expanded.
- New contract: after all affected low-cost validation, establish `C`, run the actual `normal`/`adamw` prepare-only preflight, create `R`, then submit exactly one `normal` AdamW formal job. It must be a valid, product-PASS run for `C`, reach finalized `K=25`, satisfy the existing strict time/loss product gates, publish and validate the target per-version validation JSON, exit and reap all actor groups, be read back through the production reader, and end with terminal scheduler/job-ledger state. It does not require improvement relative to a historical baseline.
- Ownership and authoritative updates: `implementation-plan.md` owns the new `PLAN-P6-W06`, `PLAN-P6-G03` and `PLAN-EXP05-S01` contracts. `README.md` is updated only to route the added stable IDs and record that `R` is now mandatory. Product members DAN/BLO/PLT/MON are unchanged.
- Affected validation and evidence: Experiment 05 current consumer adaptation under `PLAN-P5-G01`; candidate preflight and `R` under `PLAN-P6-W03`; formal job/evidence/readback under `PLAN-P6-W06` and `PLAN-P6-G03`; final requirement and job-ledger audits under `PLAN-P6-W04`.
- Expected effect: one end-to-end integration check of the current artifact namespace, authority, timing, monitor, validation, retention and Experiment 05 consumer. Cost is one nine-node `debug-g` allocation with the harness's evidence-based `00:25:00` walltime.
- Unresolved risk: queue availability and actual run validity cannot be established before candidate submission. Invalid or infrastructure-failed attempts will remain evidence but cannot satisfy the requirement.

## 2026-09-04T01:39:00+09:00 — preparation checkpoint `P` (`05156ae7`)

- Committed the exact package boundary, governing-input versions, CodeGraph/live-source map, 102 stable requirement rows, validation plan, job ledger, and completed DA-001 contract update.
- The checkpoint contains the entry, all five authoritative members, `AGENTS.md`, and `paper_as_docs/scope.md` in its tree and changes no runtime behavior.
- `PLAN-P0-W01` through `PLAN-P0-W04` and `PLAN-P0-G01` are closed. Phase 1 begins from this checkpoint.

## 2026-09-04T03:16:00+09:00 — implementation and low-cost validation

- Implemented the DAN artifact contract: flat `updates/gN/<learner>--<uuid4>.safetensors` artifacts, durable parent chains, file-before-SQL publication, pre-created batches of ten update namespaces, current-layout analysis and phase-sensitive runtime cleanup. Cleanup skips and records non-regular entries, preserves all open-run namespaces at or beyond the visible global, and never mutates Authority state.
- Implemented BLO launch ownership: all bootstrap requests are reserved before any actor submission; Launcher alone advances `bootstrap` requests and submits Learners serially after the Syncer; pending mutation CAS includes source, request, revision and state; Learner registration consumes only its matching durable bootstrap authorization.
- Implemented PLT time safety: shared pending timing values validate even with dynamic scaling disabled; each scheduler/action boundary takes a fresh wall-clock sample; qsub has two `before` checks; positive post-call evidence is retained; terminal hard-crash resolution checks the leader lease inside the write transaction and before commit.
- Replaced the unified monitor and always-on telemetry surface with active-only `ActorMonitor`, `LearnerMonitor` and `SyncerMonitor`; added independent `ValidationRunner` and Syncer-debug-gated `WandbReporter`; removed runtime `metrics/`, `logs/`, duplicate events and the obsolete switch. Moved `clean_run` to the repository `tools/` directory and removed its dedicated pytest as required.
- Migrated Experiment 05 evidence and all current website/documentation consumers to the canonical actor JSONL and per-version validation JSON schemas. Evidence format is version 5 and reads W&B artifacts only when W&B is active.
- A review after the first integrated pass found and corrected two boundary defects before candidacy: Learner loss capture now uses base-local `inner_cycle_progress`, including carried successor work; fenced cleanup preserves pre-created future update namespaces. A final interface audit also removed the last independent `telemetry` parameter/name from current runtime services.

### Validation evidence

- Interactive allocation: `3288448.opbs` on `mg0003`, Python environment `.venv` (`fs-diloco-miyabi`).
- `python -m compileall -q fs_diloco do_experiments/full_protocol/experiment05 tools tests website/scripts`: PASS.
- `pytest -q tests`: PASS, `413 passed`, `14` dependency deprecation warnings, `7.21s`.
- `ruff check fs_diloco do_experiments/full_protocol/experiment05 tools tests website/scripts`: PASS.
- `python do_experiments/full_protocol/experiment05/validate.py`: PASS, all 11 static/runtime-wiring checks true.
- Repository current-design residual searches and `git diff --check`: PASS with no matches or whitespace errors.
- The complete suite was justified because the implementation changes shared configuration, Authority, storage publication, cleanup, Learner and Syncer runtime paths. The final targeted rerun after the monitor-interface cleanup passed `81` runtime/root tests, and the affected storage cleanup owner passed `10` tests before the complete `413`-test confirmation.

The only remaining low-cost gate is the generated website source revision. It deliberately waits for the implementation checkpoint because the generator pins the latest commit that changes `fs_diloco`. After that pin and website validation, candidate `C`, detached preflight and records-only `R` can be established before the one authorized formal scenario.

## 2026-09-04T03:20:00+09:00 — implementation checkpoint and website gate (`5a3cef9`)

- Committed the complete implementation and already-passed low-cost evidence as `5a3cef9`.
- Regenerated the API reference from that commit and pinned `website/app/site.ts` to the exact full revision `5a3cef918ce97c1b20d0176def440fa590ba8ad5`. The candidate's subsequent website/records commit does not modify `fs_diloco`, so this remains the generator's correct source revision.
- `npm run lint`: PASS.
- `npm test`: PASS; the production website built successfully and all `23` rendered/reference tests passed, including the source pin, current module index and code-link checks.
- All applicable low-cost gates now pass. The next commit will be candidate `C`; only detached candidate preflight, records-only `R`, the one formal scenario, final audits and relocation remain.

## 2026-09-04T03:22:00+09:00 — rejected candidate attempt `38e9f0fe`

- Created a clean detached checkout of `38e9f0fe` and ran the candidate validator plus the actual `submit.sh normal adamw` path with `PREPARE_ONLY=1` on interactive job `3288580.opbs`.
- `preflight/candidate-validation.json` passed all 13 detached-candidate checks. `preflight/submit-normal-adamw.txt` confirmed `allocation_job_id=NOT_SUBMITTED`, the exact candidate, `normal`/`adamw`, `debug-g`, `00:25:00`, candidate-owned config and explicit control/report roots. The detached checkout remained clean.
- The scheduler row completed with exit status 0 and historical state `FINISH`; no formal job was submitted.
- A final documentation audit then found that the reusable Experiment 05 README/RUNBOOK still described all seven scenarios as invariably mandatory and imposed a stale baseline-relative three-to-five-attempt optimization loop. That text conflicts with the current authoritative requirement of exactly one correctness-confirmation run and with the current absolute product formula.
- Corrected only the reusable Chinese documentation: the authoritative plan/user chooses the required scenario subset; validation loss remains a success guardrail; optimization attempts exist only when explicitly required. Candidate attempt `38e9f0fe` is therefore retained as rejected non-formal evidence. No runtime, configuration, harness, acceptance formula or generated website source changed, so only static documentation checks are required before the replacement candidate and preflight.

## 2026-09-04T03:24:00+09:00 — accepted candidate `C` (`f71c721e`)

- Committed the documentation-only correction and complete prior records as replacement candidate `f71c721e4e2bd256504f05a98eb840f25c8be05b`.
- Created `/work/xg24i002/x10041/fsb_decoupled_diloco-candidate-f71c721` as a clean detached checkout of exact `C`.
- On interactive job `3288588.opbs`, the detached validator passed all 13 checks and the actual `submit.sh normal adamw` prepare-only path reported the exact candidate-owned AdamW config and `allocation_job_id=NOT_SUBMITTED`. The checkout remained clean and detached.
- Reconciled the allocation as historical `FINISH`, exit status 0, used walltime `00:01:22`. Candidate `C` is accepted. The exact absolute acceptance contract is recorded in `execution.md`; no baseline or other scenario may substitute.

## 2026-09-04T03:28:00+09:00 — invalid formal attempt on `f71c721e`

- Submitted the one required `normal` AdamW command from the clean detached candidate after records commit `22ce49ea`. PBS job `3288594.opbs` received the requested nine `debug-g` nodes and entered running state.
- Allocation initialization failed before MPI or any actor launch: `allocation_runner._initialize_run()` called the newly source-fenced `LaunchAuthority.advance_pending_launch()` without `expected_source="bootstrap"`. The create-only formal record `formal/20260904_032528_e1_adamw_normal.json` is `INVALID`, with `validity.valid=false`, `product_pass=false` and the exact TypeError. Historical scheduler state is `FINISH`; used walltime was `00:00:32` and the process exit was nonzero.
- Root cause: the production Launcher, allocation-local service and unit callers were migrated, but the Experiment 05 allocation-owned bootstrap publisher was missed. The previous preflight imported the runner and constructed MPI arguments but did not execute allocation-owned run initialization, so it could not detect the call-contract mismatch.
- Corrective scope is limited to `allocation_runner.py` and the existing `validate.py` owner. Both bootstrap transitions now pass the exact `bootstrap` source. Detached preflight is extended to execute `_initialize_run()` in a candidate-labeled isolated report namespace, then verify eight submitted bootstrap requests against an Authority snapshot without calling MPI or qsub.
- This invalid attempt cannot satisfy `PLAN-EXP05-S01`. Candidate `f71c721e` is rejected; after targeted validation, a replacement candidate, detached preflight and records-only checkpoint will be established before rerunning the same required scenario. No other Experiment 05 scenario is authorized or needed.

## 2026-09-04T03:32:17+09:00 — formal-harness correction validated

- On interactive job `3288595.opbs`, `py_compile` and Ruff passed for the two changed Experiment 05 Python files.
- The dependency-light Experiment 05 validator passed all 11 checks.
- A direct isolated execution of `_initialize_run()` loaded the production AdamW config/model, initialized the final-root layout and verified all eight Authority slots as `bootstrap/submitted` with the normalized parent PBS job ID. This reproduces the exact boundary that failed before MPI and now passes.
- The first diagnostic assertion expected the unnormalized `9000000.opbs`; the observed canonical Authority value was `9000000`, as required by `normalize_job_id`. The preflight assertion was corrected to the canonical value and the initialization check passed. This was a validation-oracle error, not a second product defect.
- Reconciled the validation allocation as historical `FINISH`, exit status 0, used walltime `00:03:08`. No broader tests or scenarios were rerun because only the Experiment 05 harness consumer and its validator changed.

## 2026-09-04T03:39:36+09:00 — bounded preflight evidence correction

- Candidate attempt `2919cc48` passed its expanded detached preflight, including allocation-owned initialization, but the first implementation retained the full initialized model tree under the report package (`475 MiB`). This violated the intended bounded preflight evidence boundary even though functional checks passed.
- Preserved that non-formal tree outside the report package at `runs/full_protocol/experiment05/preflight/2919cc48aa01/`; it is not candidate or formal evidence and does not affect the clean detached checkout.
- Changed the validator to execute the heavy initialization tree inside a temporary compute-node directory and publish only one create-only JSON record with candidate identity, request count, canonical source/state and normalized job ID under `preflight/runtime-initialization/`.
- The first bounded-output check exposed a missing durable result parent. The validator now creates and syncs that parent with the production durable-directory helper before create-only publication.
- On interactive job `3288605.opbs`, `py_compile`, Ruff and the executable bounded-output check passed; the retained report output was one JSON file smaller than 4 KiB and the temporary initialized tree was removed on context exit. Candidate attempt `2919cc48` is rejected before `R` or formal submission because the validator changed; a replacement candidate and preflight remain required.

## 2026-09-04T03:46:20+09:00 — accepted replacement candidate `C` (`66afded7`)

- Committed the corrected formal harness and bounded preflight implementation as `66afded76b6a3871afb8a3c856ef0607b97a8eab`, then created `/work/xg24i002/x10041/fsb_decoupled_diloco-candidate-66afded` as an exact clean detached checkout.
- On interactive job `3288611.opbs`, the detached validator passed all 14 checks. Its executable allocation preflight loaded the production AdamW model/config, initialized all eight bootstrap requests as `bootstrap/submitted`, verified normalized parent job ID `9000000`, removed the temporary heavy tree, and retained only the 349-byte create-only result `preflight/runtime-initialization/66afded76b6a.json`.
- The actual `submit.sh normal adamw` prepare-only path reported `allocation_job_id=NOT_SUBMITTED`, exact candidate `66afded76b6a3871afb8a3c856ef0607b97a8eab`, queue `debug-g`, walltime `00:25:00`, candidate-owned config and explicit control/report roots. The detached checkout remained clean.
- Reconciled the allocation as historical `FINISH`, exit status 0, used walltime `00:05:08`. Candidate `C` is accepted; a new records-only checkpoint is required before the corrected formal retry.

## 2026-09-04T03:51:34+09:00 — invalid formal attempt on `66afded7`

- Submitted the required `normal` AdamW retry exactly once from the clean detached candidate after records commit `4b910929`. PBS job `3288620.opbs` received all nine requested `debug-g` nodes and allocation initialization completed.
- MPI rank wrappers then failed before actor launch because create-only publication correctly rejected the absent parent `harness/ranks/`. The allocation runner created only the harness root, while rank publishers also require fixed parents for barrier arrivals/observations, actor start/exit records, scenario timelines, and terminal rank records.
- The create-only formal record `formal/20260904_034803_e1_adamw_normal.json` is `INVALID`, with `validity.valid=false`, `product_pass=false`, and no product metrics. Historical scheduler state is `FINISH`; used walltime was `00:00:37`, exit status 1, and no actor launched.
- Candidate `66afded7` is rejected. The allocation runner now durably pre-creates the complete fixed harness directory topology before MPI; rank wrappers no longer compete to create shared parents. The existing allocation-initialization preflight now verifies those exact parents before a replacement candidate can be accepted.

## 2026-09-04T03:54:51+09:00 — harness-parent correction validated

- On interactive job `3288646.opbs`, `py_compile` and Ruff passed for the three affected Experiment 05 Python files, and the dependency-light validator passed all 11 definition/runtime-wiring checks.
- The executable allocation-initialization preflight loaded the production AdamW config/model, initialized the eight source-fenced bootstrap requests, and verified every fixed barrier, actor, timeline, and rank publication parent before removing its temporary heavy tree. This directly covers the boundary that failed in formal MPI.
- Reconciled the validation allocation as historical `FINISH`, exit status 0, used walltime `00:02:05`. No product module, unit-test owner, website surface, or other Experiment 05 scenario is affected, so validation did not expand.

## 2026-09-04T03:57:50+09:00 — accepted replacement candidate `C` (`12f7a803`)

- Committed allocation-owned harness directory preparation and retained invalid-attempt records as `12f7a8039bb3720c1cc3a929c965d0f7ffcacf7d`, then created `/work/xg24i002/x10041/fsb_decoupled_diloco-candidate-12f7a80` as its exact clean detached checkout.
- On interactive job `3288654.opbs`, the detached validator passed all 14 checks. The executable allocation preflight verified the complete fixed harness parent topology, initialized all eight source-fenced bootstrap requests as `bootstrap/submitted`, removed the temporary heavy tree, and retained one 349-byte create-only result.
- The actual `submit.sh normal adamw` prepare-only path reported `allocation_job_id=NOT_SUBMITTED`, exact candidate `12f7a8039bb3720c1cc3a929c965d0f7ffcacf7d`, queue `debug-g`, walltime `00:25:00`, candidate-owned config and explicit control/report roots. The detached checkout remained clean.
- Reconciled the allocation as historical `FINISH`, exit status 0, used walltime `00:01:51`. Candidate `C` is accepted; a new records-only checkpoint is required before the corrected formal retry.

## 2026-09-04T04:18:53+09:00 — concurrent flat-cleanup defect reproduced and corrected

- The running formal scenario reached global 25 with target mean snapshot loss `3.0699987752096995` and successful `g25` validation loss `3.0686937308311464`, but one Learner exited at global 13. Its traceback proved a shared flat-directory race: it listed another Learner's update immediately before that owner deleted the same pathname, then treated the expected `os.stat` `FileNotFoundError` as fatal.
- Cleanup now treats only disappearance between shared listing and metadata lookup as a benign concurrent-owner action. Existing non-regular-entry diagnostics and errors after an owned-file metadata read remain unchanged.
- Added a deterministic regression in the existing storage publication/cleanup owner. On interactive job `3288674.opbs`, pycompile and Ruff passed, and `tests/storage/test_publication.py` plus `tests/runtime/test_learner_control.py` passed all 36 tests. Scheduler history is `FINISH`, exit status 0, used walltime `00:02:06`.

## 2026-09-04T04:23:35+09:00 — invalid formal attempt on `12f7a803`

- PBS job `3288655.opbs` completed with historical `FINISH`, exit status 1, used walltime `00:23:37`. All nine rank wrappers published terminal records and every actor process group was reaped.
- Before the cleanup race, training reached global 25 in about 10 minutes. The canonical target `syncer_cycle` reported mean snapshot last-step loss `3.0699987752096995`, and `diagnostics/validation/g25.json` succeeded with loss `3.0686937308311464`.
- Rank 5 exited at global 13 on the reproduced concurrent cleanup `FileNotFoundError`. Because allocation-local actors share the still-running parent PBS identity, terminal hard-crash evidence could not resolve that participant while the Syncer was live; the Syncer then reached its bounded wrapper deadline. Authority therefore remained in `draining`, so the create-only formal record `formal/20260904_035914_e1_adamw_normal.json` is `INVALID`, with no accepted formal metrics and `product_pass=false`.
- Candidate `12f7a803` is rejected. The targeted cleanup correction and its passing deterministic owner tests are ready for replacement candidacy; this invalid run cannot satisfy the user-required scenario.

## 2026-09-04T04:25:35+09:00 — cleanup correction checkpoint and website gate (`80a39342`)

- Committed the concurrent flat-cleanup correction, deterministic regression, completed invalid formal evidence and terminal scheduler records as `80a39342a3803065913d36ee85700bae3283c855`.
- Regenerated the API reference and pinned both generated manifest and `website/app/site.ts` to exact latest `fs_diloco` revision `80a39342a3803065913d36ee85700bae3283c855`.
- `npm run lint` passed. `npm test` built the production site and passed all 23 rendered/reference tests, including exact source revision and generated line links. The next commit can serve as replacement candidate because it changes only website and records after the pinned production checkpoint.

## 2026-09-04T04:28:31+09:00 — accepted replacement candidate `C` (`ddf9cae5`)

- Committed the refreshed website source pin and cleanup-correction records as `ddf9cae5e6078b67cc7d8ee3dfed1aa140aa546a`, then created `/work/xg24i002/x10041/fsb_decoupled_diloco-candidate-ddf9cae` as its exact clean detached checkout.
- On interactive job `3288692.opbs`, the detached validator passed all 14 checks. The executable allocation preflight verified the complete fixed harness parent topology, initialized all eight source-fenced bootstrap requests, removed the temporary heavy tree, and retained one 349-byte create-only result.
- The actual `submit.sh normal adamw` prepare-only path reported `allocation_job_id=NOT_SUBMITTED`, exact candidate `ddf9cae5e6078b67cc7d8ee3dfed1aa140aa546a`, queue `debug-g`, walltime `00:25:00`, candidate-owned config and explicit control/report roots. The checkout remained clean.
- Reconciled the allocation as historical `FINISH`, exit status 0, used walltime `00:01:55`. Candidate `C` is accepted; a new records-only checkpoint is required before the corrected formal retry.

## 2026-09-04T04:45:49+09:00 — required formal scenario accepted

- Created records-only checkpoint `R=81a5a68`, pre-created the formal job-ledger row, and submitted the exact `submit.sh normal adamw` command once from the clean detached candidate `ddf9cae5`.
- PBS job `3288696.opbs` ran on nine `debug-g` nodes and completed with historical state `FINISH`, exit status 0 and used walltime `00:10:44`. All nine rank wrappers completed, all actor process groups were reaped, and no actor log contained the prior cleanup failure.
- The create-only artifact `formal/20260904_043050_e1_adamw_normal.json` is `PASS`: all 46 validity conditions and all five product gates are true. The run finalized at global 25 in `608.3972368240356` seconds; target training loss is `3.0347583634512767` and target validation succeeded with loss `3.0677141404151915`.
- On interactive job `3288725.opbs` at `mg0001`, the immutable evidence reader and the production finalized-metrics and run-summary readers reloaded the explicit formal path and run root. Candidate identity, run identity, finalized metric tuple, eight Learner slots, global 25 and the retained global pair matched. The candidate remained clean and detached; scheduler history is `FINISH`, exit status 0.
- `PLAN-P6-W06`, `PLAN-P6-G03` and `PLAN-EXP05-S01` pass. The remaining work is the 102-row requirement audit, final report, whole-package relocation and post-move gate.

## 2026-09-04T04:48:14+09:00 — final pre-relocation audits complete

- Audited all 102 unique requirement rows against their contract-owning design or plan location and exact retained evidence. Every product requirement and all gates except the relocation-owned `PLAN-P6-W05` and `PLAN-P6-G02` are `PASS`; no row is `FAIL`, `PENDING` outside those two final lifecycle items, or dependent on a broad phase label alone.
- Audited all 16 task-owned PBS rows. Every batch or interactive allocation has a terminal `FINISH` state, exit status, evidence or failure classification and cleanup account; no queued or running row remains.
- Re-read the accepted and three invalid formal JSON objects. The accepted artifact has the exact candidate and all strict gates true; each invalid artifact remains immutable, invalid and ineligible to satisfy the scenario.
- Replaced the report placeholder with the implementation, validation, formal-result, failure, compatibility and limitation record. The only remaining action is whole-package relocation and the final-location post-move gate.

## 2026-09-04T04:50:35+09:00 — relocation and post-move gate complete

- Moved the complete entry plus five-member authoritative document package to `plans/DONE/fs-diloco-runtime-reliability/` and the complete report package to `reports/checked/fs-diloco-runtime-reliability/`. No member or evidence file was moved independently.
- Added `relocation.csv` with current locators for both packages, accepted and invalid formal artifacts, the clean detached candidate, and the accepted run/log roots. Immutable submission and readback records retain their execution-time paths as historical facts.
- From the final locations, verified all six document-package members, all local Markdown links, all 102 requirement evidence locators, all 16 terminal job evidence locators, all nine relocation targets, accepted and invalid formal classifications, and active submitter/validator/test-owner paths. The old active directories are absent; remaining old-path strings are classified execution-time or relocation records.
- `git diff --check` passed, the candidate checkout remains clean and detached at exact `ddf9cae5e6078b67cc7d8ee3dfed1aa140aa546a`, and `qstat` reports no unfinished job. No runtime test or formal rerun was needed because relocation changed only document and evidence locators.
- All 102 requirements are now `PASS`; all 16 PBS rows are terminal. The package is ready for finalization commit `F`, whose identity is reported externally rather than recursively written into itself.
