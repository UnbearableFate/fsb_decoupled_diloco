# Training Validation Execution

- Updated: `2026-09-01T12:39:36Z`
- Relevant commit: accepted final evaluation candidate
  `37a2b9649a1e9aef4ee935fd507babccd8b5f3e1`
- Current phase: create finalization commit `F`
- Task branch: `work/training-validation`
- Environment: Miyabi control host `miyabi-g1`; replacement-candidate allocation
  `3278945.opbs` on `mg0006` is terminal with exit status `0`
- Implementation owner: Codex `/root`
- Candidate commit `C`: `37a2b9649a1e9aef4ee935fd507babccd8b5f3e1`
- Candidate checkout:
  `/work/xg24i002/x10041/fsb_decoupled_diloco-training-validation-candidate`,
  clean detached `HEAD` pinned to `C`
- Record commit `R`: `df2bf9aad9398c5c38afcd6bac2c33ef205c2250`
- Finalization commit `F`: pending

## Input boundary

This is a single-file authoritative-input task. The implementation input started as
`plans/DOING/training-validation-requirements.md`
at commit `26ed382f`. Its final authoritative locator is
`plans/DONE/training-validation/training-validation-requirements.md`, with both paths
recorded in `relocation.csv`.
The workflow is `plans/workflow-v2.md`. The work ID is `training-validation`;
neighboring files under `plans/DOING/` are excluded.

The user's current instruction starts full workflow execution. Design adjustment
`DA-001` replaces the input's earlier documentation-only round boundary with the
complete implementation and experiment scope already defined by the input. The
adjusted authoritative input has been committed since G0 commit `2c3946a`.

## Deliverables

- Baseline hot-path optimization for `OPT-001`.
- Shared hybrid Muon/fallback AdamW support for `MUON-001` and `MUON-002`.
- Optional FS-DiLoCo W&B and validation support for `OBS-001` through `OBS-004`.
- YAML-driven evaluation, FS-DiLoCo export, explicit-run selection, and long-form
  CSV publication for `EVAL-001`, `EVAL-002`, `SUM-001`, and `SUM-002`.
- Directly affected tests and static, single-node, short distributed, full-training,
  and actual-evaluation evidence for `VAL-001` through `VAL-003`.
- Candidate, record, and finalization commits; terminal job ledger; final report;
  and final package relocation.

## Dependency state

- Python contract: `>=3.13` from `pyproject.toml`.
- Installed PyTorch metadata: `2.13.0+cu132`; the Muon implementation must use
  `torch.optim.Muon` from this installation.
- Installed and exactly declared W&B version: `0.28.0`.
- `lm-evaluation-harness`: `lm-eval[hf]==0.4.12`, installed in the project
  environment and pinned exactly in `pyproject.toml`.
- `transformers`, `datasets`, `safetensors`, and `pyyaml` are declared without
  exact pins. Their compute-node versions will be retained in validation evidence.

## Existing-run input manifest

The absolute runs root is
`/work/xg24i002/x10041/fsb_decoupled_diloco/runs`. The exact initial selection is
`input-runs.json`: the finalized current-format G3 normal FS-DiLoCo run and the two
completed 8-rank AdamW baseline runs. Step 6 must validate every entry through its
production reader before evaluation. No implicit directory discovery is authorized.
`DA-002` replaced the initialized obsolete FS input after the current production
reader rejected its old optimizer schema; no compatibility reader was added.

## Gates and ordering

| Gate | Scope | Initial status |
| --- | --- | --- |
| G0 | Implement and validate `OPT-001` | LOW_COST_PASS; FORMAL_DEFERRED_TO_G3 |
| G1 | Implement and validate `MUON-001` and `MUON-002` | LOW_COST_PASS; FORMAL_DEFERRED_TO_G3 |
| G2 | Implement and validate `OBS-001` through `OBS-004` | LOW_COST_PASS; FORMAL_DEFERRED_TO_G3 |
| G3 | Establish a candidate and pass all `VAL-002` 100×5 short gates | PASS |
| G4 | Submit the three full Muon training jobs from one frozen candidate | PASS |
| G5 | Implement and validate `EVAL-001` and `EVAL-002` after G4 submission | PASS |
| G6 | Evaluate the explicit existing runs and publish the existing-runs CSV | PASS |
| G7 | Evaluate all three new runs, publish the final CSV, audit, and finalize | PASS |

G4 jobs may run concurrently with G5 and G6 after all three job identities have
been recorded. The G3 gate must pass before any G4 submission.

## Gate G0 result

Against `26ed382f+worktree`, allocation `3278147.opbs` on `mg0041` passed
Python compilation, production-config loading, Ruff format and lint checks, and
all 12 tests in the new sole baseline functional owner
`tests/test_torch_ddp_baselines.py`, including its CUDA no-explicit-synchronize
check. The corrected repository search found no obsolete hot-path telemetry
fields or unconditional `torch.cuda.synchronize` call in `torch_ddp_baselines`.
`git diff --check` passed. Exact output is retained in `g0/validation-1.log`;
the corrected residual-search result is retained by this execution record and
the control-plane command transcript.

The allocation is terminal with historical state `F`, exit status `0`, and used
walltime `00:04:36`. G0 low-cost validation is closed. `OPT-001` remains
`PENDING` at Gate G3 only for its required 8-rank AdamW equivalence evidence.

## Gate G1 result

Against `2c3946a+worktree`, allocation `3278289.opbs` on `mg0041` passed Ruff
format and lint checks, Python compilation, the Experiment 05 validator, and all
83 directly affected tests. The validation includes a real CUDA step using the
installed `torch.optim.Muon`, hybrid scheduler and failure boundaries, cumulative
restart phase, exact tied-parameter grouping, nested config resolution, Learner
counter ordering, and both baseline modes. A compiled GPT-2 probe identified 48
Muon and 100 fallback parameters by canonical role with exact execution-model
identity and no duplicate or omitted parameter. `git diff --check` passed. Exact
output is retained in `g1/validation-1.log`.

The allocation is terminal with historical state `F`, exit status `0`, and used
walltime `00:08:33`. G1 low-cost validation is closed. `MUON-001` and `MUON-002`
remain `PENDING` at Gate G3 only for the required three-system 8-node Muon runs.

## Gate G2 result

Against `58a72d4+worktree` through G2 commit `5a68458` plus the final evidence
hardening worktree, allocation `3278421.opbs` on `mg0003` (GH200) passed Ruff
format and lint checks, the Experiment 05 validator, Python compilation, and
158 directly affected tests. The affected evidence includes a real
offline W&B run whose artifacts stayed under the run root, the `global/step`
metric axis, post-commit merge rows, validation co-reporting, atomic summary
updates, replacement-Syncer identity reuse, GPU validation from the committed
flat weights, fixed subset bounds, and non-authority failure boundaries. The
resolved formal-config probe confirmed online W&B, validation interval 5, and
the distinct resolved validation artifact path. `git diff --check` passed.
Exact output is retained in `g2/validation-1.log`.

The allocation ended at `2026-09-01T10:05:39Z` with historical state `F` and
exit status `0`. `OBS-001` through `OBS-004` remain `PENDING` at Gate G3 only
for the required short FS run evidence. G2 low-cost validation is closed.

## Gate G3 candidate preparation

The worktree now defines exact AdamW and Muon 500-step baseline configs and the
FS-DiLoCo Muon 100×5 config with offline W&B and validation at `G=2`, `G=4`, and
`K=5`. The baseline submitter now shares the clean detached candidate/control
worktree boundary used by Experiment 05, emits create-only health evidence, and
records the nominal local/global coordinate. Experiment 05 selects its short or
full candidate-owned config through one submit path and applies a finite-only
quality contract to the short wiring gate while retaining the strict full-run
thresholds.

Allocation `3278511.opbs` passed Ruff, all 14 affected baseline tests,
Experiment 05 static validation including both short configs and acceptance
formulas, shell syntax, and Python compilation. The clean detached checkout of
`C` then passed the actual Experiment 05 and baseline submission entry points in
prepare-only mode for the full and short configuration equivalence classes. The
create-only candidate preflight is `preflight/candidate-73276ac-validation.json`.
That preflight did not execute a compiled model and therefore did not expose the
site module's inherited `CC=nvc` value. Candidate `73276ac` is no longer accepted.
Both DDP formal jobs failed before optimizer step 1 when Triton used that compiler;
both paired periodic-average jobs passed. A one-node reproduction confirmed the
inherited compiler, then passed a forced clean-cache Triton driver build and actual
compiled GPT-2 forward/backward with `CC=/bin/gcc`. The corrected launchers now set
that stable system compiler explicitly for baseline and Experiment 05 actor ranks.
Replacement candidate `e65342e` passed the same actual Experiment 05 and baseline
prepare-only submit entry points from its clean detached checkout; retained evidence
is `preflight/candidate-e65342e-validation.json`.
Formal execution then showed that setting `CC` in the environment passed to a remote
login shell did not control the compiler used by DDP actors. The baseline now exports
`CC=/bin/gcc` inside the actor shell immediately before Python. Allocation
`3278592.opbs` passed a clean-cache Triton driver build from that exact shell shape,
the affected tests, validator, shell syntax, and `git diff --check`.
The clean detached checkout of candidate `9300689` then passed the actual Experiment
05 and baseline submit entries in prepare-only mode; retained evidence is
`preflight/candidate-9300689-validation.json`.

The FS-DiLoCo short job `3278590.opbs` independently completed from `e65342e` with
historical state `F` and exit status `0`. Its formal evidence passed every product
and validity condition: exact nine-node allocation, finalized global version 5,
finite final loss `1.9541350752277664`, offline W&B rows 1 through 5, validation at
2, 4, and 5, and exact W&B/summary parity. A second read through the candidate's
production readers confirmed the config, run identity, finalized authority state,
and metric sources. The pending correction changes only the baseline PBS launcher
and its existing test owner, so this FS evidence remains applicable under workflow
impact-based reuse and does not require rerunning solely for a new source identity.

Corrected candidate `9300689` then passed both AdamW baselines and both Muon
baselines. Every rank completed exactly 500 optimizer steps and 8,192,000 tokens;
DDP recorded the exact ordered synchronization sequence 1 through 500 and periodic
average recorded exactly 100, 200, 300, 400, and 500. All four create-only health
artifacts report PASS with finite losses, complete counters, eight distinct ranks,
and final checkpoints. Together with the reusable valid FS run, Gate G3 and
`VAL-002` are closed.

## Gate G4 submission

All three full Muon jobs were submitted from the same clean detached candidate
`9300689` and recorded before G5 implementation began. DDP job `3278688.opbs`
and periodic-average job `3278689.opbs` use the exact 5,000-step, 200×25 baseline
config; Experiment 05 normal job `3278699.opbs` uses the full 200×25 config with
online W&B and validation interval 5. Their run IDs and create-only evidence paths
are in `jobs.csv` and `g4/`. All three jobs ended with exit status 0. Both baseline
health artifacts passed the exact 5,000-step contract. Experiment 05 passed every
product and validity condition at global version 25; its production/online W&B
readback found exact history steps 1 through 25 and validation at 5, 10, 15, 20,
and 25. Gate G4 is closed.

## Gate G5 implementation

The selected harness release is `lm-eval[hf]==0.4.12`, whose official YAML and CLI
interfaces support `lm-eval run --config`. The implementation separates explicit
run preparation/current-global export, one-run harness execution, and explicit
evaluation-manifest CSV publication. The formal config uses the required five-task
causal suite, 0-shot prompts, no chat template, fixed seeds, no `limit`, retained
samples, and supported `metadata` IDs. `DA-002` changes only the existing FS input
after real preparation proved the initialized obsolete run unreadable by the current
production reader. Corrected compute-node evidence `g5/validation-6.log` passed 33
affected tests, Ruff, real three-input production readback, real current-global
export and checkpoint readback, PBS syntax, and `git diff --check`, including the
zero-exit invalid-output failure record. Official task validation passed in
`g5/validation-2.log`. The actual evaluation entry point also exposes a create-only
prepare-only preflight that stops immediately before the harness subprocess. These
checks established the source that was then frozen as the candidate below.

Candidate `02e957d2fcbba78548d8f09902e5c9aca3971d08` passed the initial
preflight but was rejected when formal execution exposed its boolean request-cache
configuration. Replacement candidate `6e3e1e8a45b3f7f5634f3938521a359b4488dbe4`
is clean and detached. Its actual `prepare` and all three `evaluate --prepare-only`
paths passed, and every resolved YAML passed the pinned official `EvaluatorConfig`
with the required three-flag request-cache mapping. A real one-sample GPU probe also
passed the same official CLI boundary. Create-only readback evidence is
`preflight/evaluation-candidate-6e3e1e8-validation.json`; Gate G5 is closed.

## Candidate acceptance contract

- AdamW short baselines: each `ddp` and `periodic_average` health artifact is the
  sole acceptance source. Each must report exactly 500 successful optimizer steps,
  a finite nonnegative terminal mean loss, complete buffered step/token/counter
  evidence, one checkpoint, 8 ranks, and the exact mode-owned synchronization
  sequence. Neither baseline may substitute for the other.
- Muon short matrix: the same baseline health artifacts and the Experiment 05
  normal evidence artifact are the sole per-system sources. Both baseline runs
  must satisfy the exact 500-step health contract. FS-DiLoCo must finalize at
  exactly global version 5 with a finite nonnegative final mean train loss and
  finite nonnegative training time. The 100 local-step by 5 global-step coordinate
  is a resolved configuration identity; actual FS process-level optimizer-step
  totals are recorded but are not compared for equality with a baseline.
- W&B short guardrail: the FS evidence readback must prove the configured project,
  run name, run ID, run-root directory, and exactly one complete finite merge row
  for every integer `global/step` from 1 through 5 in one offline run.
- Validation short guardrail: the FS `summary.json` and W&B rows are the sole
  metric sources. Validation must run exactly once at global versions 2, 4, and 5;
  every loss and perplexity must be finite and nonnegative, and W&B must reproduce
  the summary fields exactly. No baseline or other version may substitute.
- Full Experiment 05 quality acceptance remains strict: the persisted final mean
  train loss must be `< 3.15` and persisted training time must be `< 1200` seconds,
  with finite values and every validity guardrail. Exact boundaries fail; adjacent
  representable values on the passing side pass, and `NaN` or either infinity
  fails. These full thresholds do not apply to the 100×5 wiring gate.
- Existing-run evaluation acceptance is per exact entry in `input-runs.json`; no
  system or run may substitute. The sole configuration is
  `configs/evaluation/gpt2_causal_0shot.yaml` with harness `0.4.12`, tasks
  `wikitext`, `lambada_openai`, `hellaswag`, `piqa`, and `arc_easy`, zero shots,
  no chat template, and no `limit`. Each run passes only when the PBS job exits 0,
  its create-only `evaluation.json` reports `PASS`, the raw result and sample logs
  read back, every task has a positive effective sample count, and every published
  metric is finite.
- The existing-runs CSV accepts exactly the three valid evaluation packages. Its
  sole metric sources are their retained raw result JSON files. Publication must
  satisfy the fixed long-form schema, stable identity sort, finite-value and count
  rules, create-no-replace behavior, and row-to-raw-result readback. No partial
  evaluation set may satisfy Gate G6.

Expected Gate G6 artifacts are `g6/prepared-runs.json`, three packages below
`g6/evaluations-v2/`, `g6/evaluations-manifest.json`, `g6/existing-runs.csv`, and
one row-to-result readback artifact. The valid prepared manifest and FS export under
`runs/evaluation_exports/02e957d/g6/` are reused: the replacement changes only
evaluation YAML validation and request-cache representation, not run selection,
production readers, exporter code, checkpoint paths, or exported model inputs. The
failed `g6/evaluations/` packages remain immutable and excluded.

## Gate G6 result

Replacement jobs `3278958.opbs`, `3278959.opbs`, and `3278960.opbs` all ended with
exit status 0. Each exact manifest entry produced a PASS package containing the
five required tasks, positive effective sample counts, raw JSON, resolved YAML, and
five nonempty sample logs. The first summary attempt exposed harness `0.4.12`'s
`"N/A"` representation for unavailable WikiText standard errors and published no
CSV. Candidate `37a2b96` applies the current contract by writing those unavailable
optional values as empty fields while retaining finite validation for actual values.

Compute allocation `3278984.opbs` passed Ruff and all five evaluation tests, then
published `g6/existing-runs.csv` with exactly 33 unique, stably sorted rows across
the three runs. `g6/existing-runs-readback.json` re-read every row to its unique raw
metric, stderr source, effective sample count, and package-relative path. The clean
detached candidate reproduced the CSV byte-for-byte in its isolated preflight
package. G6 and `EVAL-*`/`SUM-*` are closed; no raw evaluation rerun was selected
because the correction changes only CSV normalization after retained raw results.

## Gate G7 result

Candidate `37a2b96` production-read the exact three valid G4 runs with no exclusions.
The independent current-global export loaded as GPT-2 at global version 25, and full
source size/mtime inventories were unchanged. Jobs `3279007.opbs`, `3279008.opbs`,
and `3279009.opbs` then completed the same pinned five-task YAML with exit status 0
and PASS evidence.

The create-only final manifest combines exactly the three G6 and three G7 packages.
`g7/final-runs.csv` contains 66 unique, stably sorted rows. The independent readback
verified all six raw JSON paths, every metric value and optional standard error,
every positive effective sample count, all 30 nonempty sample logs, the exact YAML
contract, and preservation of all 33 G6 rows. Gate G7 experiment and CSV work is
PASS; only the workflow final audit, relocation, and finalization commit remain.

## Final audit

The authoritative input and complete report package are at their required final
locations. Allocation `3279043.opbs` verified all 14 requirement rows are PASS and
all evidence locators resolve, the clean detached checkout remains pinned to `C`,
all six raw results and 30 sample logs resolve after relocation, both CSV readbacks
remain PASS, current relocation targets exist, no post-candidate formal behavior
changed, and `git diff --check` passes. The allocation then ended in state `F` with
exit status 0; final control-plane reconciliation found no unfinished task job.

All completion gates are satisfied. Finalization commit `F` remains the sole action
because it cannot contain its own identity.

## Validation plan

1. Use CodeGraph before source tracing, then identify the affected modules, existing
   test owners, and formal scenarios for each gate.
2. Run syntax and dependency-free validators first.
3. Use one persistent interactive Miyabi allocation for Ruff, affected pytest,
   single-node GPU probes, and correction reruns in each continuous validation window.
4. Establish a clean detached candidate only after all affected low-cost checks pass.
5. Run only the short and full scenarios required by `VAL-002` and `VAL-003`; rerun
   Experiment 05 fault scenarios only if impact analysis proves their paths changed.

## Experiment plan

- G3: two 8-rank AdamW 500-step baselines, three Muon 100×5 systems, and one
  FS-DiLoCo Muon run combining offline W&B and validation evidence where valid.
- G4: submit full Muon DDP, full Muon periodic average, and Experiment 05 `normal`
  concurrently from one accepted candidate. FS-DiLoCo uses W&B online and validation
  interval 5.
- G6: evaluate only the three entries in `input-runs.json` with one resolved formal
  YAML configuration, retain raw evidence, and publish a create-only existing-runs CSV.
- G7: production-read all three new runs, evaluate them with the same YAML contract,
  and publish a separate create-only final CSV covering existing and new runs.

## Completion gates

Completion requires every current row in `requirements.csv` to be `PASS` or explicitly
accepted, every task-owned job to be terminal, all required short and full runs to be
valid, every required evaluation to have reproducible raw evidence, both CSV packages
to pass row-to-result readback, final-path checks to pass, and the task worktree to be
clean at finalization commit `F`.

## Design adjustments

- `DA-001` is recorded in `progress.md` and applied to the authoritative input.
  It changes only execution authorization and status; product contracts, thresholds,
  ordering, failure behavior, and completion requirements are unchanged.
- `DA-002` is recorded in `progress.md` and the complete current selection is owned
  by the authoritative input and `input-runs.json`. It replaces only the obsolete
  FS entry that the current production reader cannot load with the already-validated
  current-format G3 FS run; no compatibility path or other evaluation input changed.
