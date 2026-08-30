# Experiment 05 final audit

## Decision

Candidate `0dbeb734172089a85b7c9ac83b6fcaf11970816c` passes the current Experiment 05 contract. All seven ordered scenarios are valid and independently satisfy the strict persisted product bounds:

- `training_time_seconds < 1200.0`
- `final_mean_loss < 3.15`

All results come from the clean detached worktree `/work/xg24i002/x10041/fsb_decoupled_diloco-exp05-candidate5`. The control revision recorded before submission is `24418c52a7fbad3f2c9b055d3bf93cf1185b41e1`.

## Scenario evidence

| ID | Scenario | Evidence | PBS job | Time (s) | Loss | Formal validity |
| --- | --- | --- | --- | ---: | ---: | --- |
| `EXP05-S01` | `normal` | `formal/20260831_032715_e1_normal.json` | `3269643.opbs` | 601.195314 | 3.045126502 | PASS |
| `EXP05-S02` | `stagger_4_4` | `formal/20260831_033841_e2_stagger_4_4.json` | `3269666.opbs` | 606.504575 | 3.036486922 | PASS |
| `EXP05-S03` | `stagger_3_3_2` | `formal/20260831_035109_e3_stagger_3_3_2.json` | `3269686.opbs` | 646.578360 | 3.045311911 | PASS |
| `EXP05-S04` | `learner_failure_simultaneous` | `formal/20260831_040447_e4_learner_failure_simultaneous.json` | `3269726.opbs` | 593.718101 | 3.042965219 | PASS |
| `EXP05-S05` | `learner_failure_staggered` | `formal/20260831_041609_e5_learner_failure_staggered.json` | `3269783.opbs` | 613.772243 | 3.041640054 | PASS |
| `EXP05-S06` | `syncer_failureous` | `formal/20260831_043659_e6_syncer_failureous.json` | `3269816.opbs` | 623.739214 | 3.072931517 | PASS |
| `EXP05-S07` | `dual_syncer` | `formal/20260831_044853_e7_dual_syncer.json` | `3269828.opbs` | 606.524026 | 3.046813369 | PASS |

Each JSON records `product_pass=true`, `validity.valid=true`, `global_version=25`, `final_report_count=8`, 25 committed-selection events, equal actor start/exit counts, and an empty diagnostic error list. The failure scenarios additionally record their required replacement, restart, quorum, or takeover observation.

## Optimization policy

The required minimum of three distinct, evidence-backed optimization attempts was completed before the final sequence:

1. Batch micro-batch loss materialization and remove non-authoritative per-step shared-filesystem telemetry.
2. Disable the unused generation cache during training forward.
3. Use the existing consistent pre-index compiled-model path.

Fused AdamW was profiled as a fourth attempt and rejected because it gave no material benefit. No semantic workload, model revision, dataset, batch size, gradient accumulation, optimizer, training-step count, target global version, or fault-scenario value was relaxed. All seven losses remain below 3.15, so time optimization did not consume the requested loss margin.

The slowest result is 646.578360 seconds and the highest loss is 3.072931517. The success branch of the requester policy therefore applies: the implementation completed at least three attempts and every formal scenario is below 1200 seconds. The five-attempt limitation branch is not used.

## Validation and cleanup

Before candidate freeze, persistent interactive allocation `3269633.opbs` passed Ruff format and lint for the three threshold files, all eight Experiment 05 validator checks, strict next-representable-value/boundary/NaN checks, and evaluation of the retained candidate-4 metrics. No pytest rerun was required because that correction changed only Experiment 05 acceptance code and documentation.

After the completed plan and report packages moved to their final locations, validation subagent allocation `3269848.opbs` reused one interactive node for the path-owning gate. Ruff format and lint passed, `tests/storage/test_schema.py` passed all five tests, and the Experiment 05 validator passed all eight checks including the strict product formula. PBS history records terminal state `F`, exit status 0, and 55 seconds walltime. Full output is retained in `final-relocation-gate.log`.

All seven formal PBS jobs completed with exit status zero. Candidate-4 job `3269605.opbs` was deliberately canceled after the product contract changed; it ran for 37 seconds, exited 271, and produced no formal evidence JSON. Both final interactive allocations exited zero. The final scheduler query found no unfinished task-scoped job.

## Final gates

- `PLAN-P8-G01`: the authoritative requirement index has traceable evidence and no pending row.
- `PLAN-P8-G02`: production, tests, configuration, Experiment 05, and documentation use only the current contract; Experiment 04 remains unmodified.
- `PLAN-P8-G03`: all task jobs are terminal and the canceled obsolete attempt is retained and classified.
- `PLAN-P8-G04`: candidate identity, validation, seven metrics, compatibility breaks, risks, and remaining actions are recorded for final handoff.

There is no accepted product limitation and no deferred implementation work. Historical run directories and logs are retained as audit evidence; they are not compatibility inputs or current recovery state.
