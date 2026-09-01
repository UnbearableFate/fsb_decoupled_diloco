# Training validation evidence index

## Authority and revisions

- Final authoritative input: `plans/DONE/training-validation/training-validation-requirements.md`
- Workflow: `plans/workflow-v2.md`
- Candidate `C`: `37a2b9649a1e9aef4ee935fd507babccd8b5f3e1`
- Record commit `R`: `df2bf9aad9398c5c38afcd6bac2c33ef205c2250`
- Finalization commit `F`: cited externally after creation to avoid a recursive
  successor commit

## Requirement and execution records

- `requirements.csv`: every current requirement and its direct evidence
- `execution.md`: input boundary, gates, candidates, formal runs, and completion state
- `progress.md`: chronological implementation, decisions, corrections, and gate closes
- `failures.md`: invalid runs and command failures with classifications/dispositions
- `jobs.csv`: complete PBS identity and terminal reconciliation ledger

## Static, single-node, and preflight validation

- `g0/validation-1.log`: baseline hot-path validation
- `g1/validation-1.log`: shared official-Muon validation
- `g2/validation-1.log`: W&B and periodic/final validation boundaries
- `g3/baseline-compiler-export-validation.log`: actual remote compiler correction
- `g5/validation-6.log`: evaluation/export/CSV affected validation
- `g6/cache-config-validation-2.log`: official cache mapping and real GPU probe
- `g6/summary-correction-validation.log`: unavailable-stderr test and actual summary
- `preflight/evaluation-candidate-37a2b96/validation.json`: clean detached candidate
- `g7/evaluation-preflight-validation.json`: exact three new prepare-only packages

## Distributed training evidence

- `formal/20260901_195011_e1_normal.json`: valid FS 100×5 short run
- `formal/baselines/20260901_200121_torch_ddp_adamw_gpt2_wikitext2_8n_500.json`
- `formal/baselines/20260901_200121_torch_periodic_average_adamw_gpt2_wikitext2_8n_500.json`
- `formal/baselines/20260901_200450_torch_ddp_muon_gpt2_wikitext2_8n_500.json`
- `formal/baselines/20260901_200450_torch_periodic_average_muon_gpt2_wikitext2_8n_500.json`
- `formal/20260901_201340_e1_normal.json`: valid full FS normal run
- `formal/baselines/20260901_201212_torch_ddp_muon_gpt2_wikitext2_8n_5000.json`
- `formal/baselines/20260901_201212_torch_periodic_average_muon_gpt2_wikitext2_8n_5000.json`
- `g4/full-experiment05-readback.json`: production and online W&B readback

## Actual evaluation and CSV evidence

- `g6/prepared-runs.json`, `g6/evaluations-manifest.json`: exact existing inputs
- `g6/evaluations-v2/`: three valid tracked evaluation packages; large sample logs
  and request caches remain beside them on shared storage
- `g6/existing-runs.csv`, `g6/existing-runs-readback.json`: 33-row package and readback
- `g7/prepared-runs.json`, `g7/preparation-readback.json`: exact G4 input/readback
- `g7/evaluations/`: three valid tracked new-result packages; large sample logs and
  request caches remain beside them on shared storage
- `g7/final-prepared-runs.json`, `g7/final-evaluations-manifest.json`: exact six inputs
- `g7/final-runs.csv`, `g7/final-runs-readback.json`: 66-row final package/readback
- `g7/metric-summary.json`: compact descriptive projection used by the final report

## Decisions and final audit

- `progress.md`: `DA-001` full execution authorization and `DA-002` current FS input
- `experiment-report.md`: scope, evidence classes, formal results, failures, and risks
- `relocation.csv`: execution-time to final locator mapping
- `post-move-audit.log`: final paths, references, candidate, jobs, requirements, and
  whitespace gate
