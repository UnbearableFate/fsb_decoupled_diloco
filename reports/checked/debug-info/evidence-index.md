# Debug-info evidence index

## Authority and revisions

- Authoritative Spec: `plans/DONE/debug-info/debug-info.md`.
- Preparation checkpoint `P`: `d181941`.
- Implementation commits: `49029d8` and `5233698`.
- Candidate checkpoint `C`: `d89c2d8`.
- Records-only checkpoint `R`: `e746b12`.
- Finalization checkpoint `F`: cited externally after creation to avoid a recursive successor commit.

## Design and workflow

- `execution.md`: scope, roles, decision authority, checkpoints, and lifecycle gates.
- `sdd/`: Coordinator shadow, implementation design, validation design, and three-role consensus.
- `sdd-orchestrator-issues.md`: every observed orchestration integration or command-fidelity problem,
  its impact, correction, and suggested workflow improvement.
- `failures.md`: all invalid attempts, environmental limitations, corrections, and evidence status.
- `requirements.csv`: stable requirement-to-evidence ledger.
- `jobs.csv`: both PBS attempts, commands, scheduler identities, evidence, and cleanup state.

## Validation and formal evidence

- `validation/interactive-01.log`: raw compute-node dependency, Ruff, focused pytest, validator,
  generated-reference, site-build, preflight, and reconciliation transcript.
- `preflight/candidate-validation.json`: retained invalid control-as-candidate attempt; it satisfies no
  requirement.
- `preflight/candidate-validation-attempt-03.json`: clean detached candidate preflight; all 13 checks
  pass.
- `formal/debug-info-formal-normal-01-submit.stdout` and `.stderr`: single formal submission capture.
- `formal/20260902_180245_e1_normal.json`: immutable mode-0444 Experiment 05 normal evidence at `C`.
- `formal/production-readback.md`: guarded production-reader adjudication, exact metrics, diagnostics,
  W&B conditions, and scheduler result.
- `experiment-report.md`: requested implementation and experiment outcome.
- `relocation.csv`: execution-time and final artifact locators.

## External immutable locators

- Candidate: `/work/xg24i002/x10041/fsb_decoupled_diloco-debug-info-candidate`.
- Formal run: `/work/xg24i002/x10041/fsb_decoupled_diloco/runs/full_protocol/experiment05/d89c2d84061d/experiment05_e1_normal_20260902_180245`.
- Formal logs: `/work/xg24i002/x10041/fsb_decoupled_diloco/logs/experiment05/d89c2d84061d/experiment05_e1_normal_20260902_180245`.
- Allocation log: `/work/xg24i002/x10041/fsb_decoupled_diloco/logs/experiment05/d89c2d84061d/experiment05_e1_normal_20260902_180245_allocation.log`.
