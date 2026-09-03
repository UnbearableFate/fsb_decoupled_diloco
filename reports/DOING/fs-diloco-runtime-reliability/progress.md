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
