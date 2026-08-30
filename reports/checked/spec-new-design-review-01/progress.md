# Progress: spec-new-design-review-01

## 2026-08-31T06:51:27+09:00 — `eed9f0ff` — initialization

- Classified the host as Miyabi control plane (`miyabi-c2`, no PBS allocation).
- Created branch `spec-new-design-review-01` while preserving the pre-existing staged workflow change and untracked audit.
- Materialized the user instruction as the sole authoritative Spec.
- Selected audit items 3 and 7–10; excluded every `website/` item.
- Next gate: current-code and test-owner impact analysis.

## 2026-08-31T06:55:36+09:00 — `eed9f0ff` — DA-001 report-root and preflight contract

- Trigger: implementation evidence while applying the user-required workflow v2.1.
- Review scope: `do_experiments/full_protocol/experiment05/{submit.sh,run_experiment.pbs,validate.py,allocation_runner.py,harness_io.py,README.md,RUNBOOK.md}` and workflow Sections 2.10 and 4.4–4.7.
- Evidence: `submit.sh` hard-codes formal evidence under `reports/checked/new-design/phase8/formal`; `validate.py` reads `reports/checked/new-design/phase8/config-migration.csv`; the submit entry has no prepare-only path.
- Cost: the current harness cannot direct new evidence to this task's active report package or prove the exact formal submission wiring before `qsub`.
- Old contract: two submit arguments, historical checked-report output, and a definition-only validator that approximates part of formal wiring.
- New contract: require an explicit active report root; select isolated `preflight/` or immutable `formal/` namespaces; let the same submit entry construct and validate a prepare-only request without calling `qsub`; make the validator load materialized configs through production code, exercise acceptance boundaries, imports, command paths, candidate provenance, and report-root resolution without depending on historical checked records.
- Alternatives rejected: bypassing `submit.sh` for this run would violate the same-entry preflight requirement; retaining the checked-report dependency would leave candidate behavior coupled to a completed report package.
- Affected requirement: `SNR01-010`. Affected checks: Experiment 05 validator, PBS Bash syntax, detached-candidate preflight, and `normal` formal submission. Thresholds and product semantics do not change.
- Expected effect: one canonical submission path and relocatable task evidence. Remaining risk: shell path validation must prevent evidence from escaping the supplied control worktree.

## 2026-08-31T07:01:18+09:00 — `eed9f0ff` — impact analysis and implementation

- CodeGraph was queried first. Its dependency index reported callers for several obsolete helpers that are absent from the current source; exact live-source searches are authoritative for this worktree and found no active callers.
- Removed audit item 3 and all item 7 definitions. Historical plans and checked evidence remain unchanged; the separately used baseline JSON reader remains.
- Replaced Experiment 05's duplicate JSON publisher with `publish_create_only_bytes` while retaining encoded-key normalization, read-only mode, create-only failure, and guarded readback.
- Reused the existing cursor SplitMix64 implementation from `hf_data`; no utility module or public compatibility alias was added.
- Reused `ConfigSection.validate` and `_canonical_runtime_path`, with a regression assertion for caller-facing field paths.
- Added DA-001's explicit report-root and prepare-only submission path. The validator now exercises production config loading, strict floating-point boundaries, runtime imports, MPI command construction, detached candidate identity, and the formal submit entry without reading a historical checked report.
- Static evidence: modified Python files compile; all in-scope PBS and shell files pass `bash -n`; `git diff --check` passes after removing one trailing blank line.
- Selected compute-node tests: `tests/test_config.py`, `tests/test_param_index_roundtrip.py`, `tests/test_data_shuffle.py`, and `tests/storage/test_publication.py`. Selected static/runtime check: Experiment 05 validator plus Ruff on changed Python paths.

## 2026-08-31T07:06:12+09:00 — `eed9f0ff` — focused compute validation

- Allocation `3270089.opbs`: one `interact-g` node (`mg0006`), requested walltime `01:00:00`, default modules `nvidia/25.9` and `nv-hpcx/25.9`.
- Ruff lint passed for all changed Python paths.
- Ruff format initially reported three files. The same allocation formatted those files; the repeated format and lint checks passed.
- Focused pytest result: 36 passed. The 14 emitted warnings are third-party Torch JIT deprecations and do not affect the selected contracts.
- Experiment 05 worktree validator result: `PASS`, including configuration migration, immutable publication, product boundaries, runtime entry paths, shell gates, and obsolete-protocol checks.
- Evidence: `preflight/interactive-validation.log`, `preflight/experiment05-validator-worktree.json`, and `preflight/active-symbol-check.txt`.
- Next gate: create candidate commit `C`, detached checkout, and run the same validator with prepare-only submission arguments.

## 2026-08-31T07:07:39+09:00 — `793c64aa` — candidate established

- Candidate `C`: `793c64aa553e4112e4faa730ee3bd142444fd782`.
- Candidate checkout: `/work/xg24i002/x10041/fsb_decoupled_diloco-review01-candidate`.
- Checkout verification: clean, detached, and pinned exactly to `C`.
- The candidate commit excludes the pre-existing staged `plans/workflow-v2.md` change.
- Acceptance contract is recorded in `execution.md`; the validator exercises both immediately adjacent floating-point values and all non-finite values required by workflow v2.1.
- Next gate: candidate validator with `--preflight-control-root` and `--preflight-report-root` from allocation `3270089.opbs`.

## 2026-08-31T07:08:55+09:00 — `793c64aa` — candidate rejected by preflight

- The detached preflight exercised the actual `submit.sh` entry from compute node `mg0006`.
- All definition, config, publication, boundary, import, and MPI-command checks passed. The submission preflight failed before path validation because `submit.sh` permitted only login hosts.
- Classification: harness preflight failure. No formal job was submitted and no run, log, or formal evidence was created.
- Correction: formal submission remains login-only and outside PBS; `PREPARE_ONLY=1` now requires a confirmed `mg<number>` PBS allocation. This keeps `qsub` off compute nodes while allowing workflow-required executable preflight beside dependency checks.
- Rejected evidence is retained at `preflight/candidate-793c64aa-validation.json`. Candidate `793c64aa` will not be used for a formal run.
- Next gate: Bash syntax, replacement candidate commit and checkout, then repeat only the detached preflight in the still-live allocation.

## 2026-08-31T07:10:42+09:00 — `9d4397c0` — replacement candidate accepted

- Replacement candidate `C`: `9d4397c0799c085539fbc25d97c5e78fdcd83c01`.
- Candidate checkout: `/work/xg24i002/x10041/fsb_decoupled_diloco-review01-candidate2`, clean and detached after preflight.
- Detached validator result: `PASS`; every check passed, including the actual prepare-only submit entry and active report-root containment.
- Evidence: `preflight/candidate-9d4397c0-validation.json` and `preflight/interactive-validation.log`.
- Interactive allocation `3270089.opbs` ended normally with historical state `F`, exit status `0`, and used walltime `00:08:09`.
- Formal plan: one `regular-g` job, nine nodes with one process per node, requested walltime `00:25:00`, scenario `normal`, evidence under this report package's `formal/` namespace.
- Next gate: create records-only commit `R`, then submit the planned formal job from the accepted candidate checkout.

## 2026-08-31T07:13:08+09:00 — `89e59a89` — formal normal submitted

- Records-only revision `R`: `89e59a8933ce50091881d625133f64310985cf2f`.
- Current project limits before submission: Miyabi-G accepted `0/128`, running `0/16`, nodes `0/256`, MIG `0/24`.
- Submitted exactly one formal scenario: `normal`, allocation `3270113.opbs`, requested through `regular-g` and routed by PBS to `small-g`.
- Run: `experiment05_e1_normal_20260831_071255`; output: `formal/20260831_071255_e1_normal.json`.
- Initial scheduler state: queued. Candidate and submission variables in `qstat -f` match the accepted detached checkout and planned nine-node topology.
- Next gate: monitor the allocation to terminal state, then read the immutable result through production readers on a compute node.

## 2026-08-31T07:28:00+09:00 — `9d4397c0` — formal normal accepted

- Allocation `3270113.opbs` reached historical state `F` with exit status `0`; used walltime was `00:10:42` on the planned nine nodes.
- Formal object `formal/20260831_071255_e1_normal.json` is create-only mode `0444`, reports valid `normal` evidence, and passes every product gate.
- Persisted metrics: training time `616.1573700904846` seconds, final mean loss `3.043891714644089`, final report count `8`, and global version `25`.
- Allocation `3270186.opbs` read the object through `read_immutable_json` and the explicit run root through `read_finalized_metrics` and `summarize_run`; the metric tuple matched exactly and all summary assertions passed.
- Both jobs are terminal and reconciled. There were no invalid formal runs and no scenario rerun.
- Next gate: audit requirements and locators, relocate the completed packages, and run the post-move finalization gate.

## 2026-08-31T07:31:00+09:00 — `89e59a89` — completion packages relocated

- Moved the complete Spec package to `plans/DONE/spec-new-design-review-01/` and the complete report package to `reports/checked/spec-new-design-review-01/`.
- `relocation.csv` maps the former active locations to current external locators. Internal evidence locations remain package-relative; the immutable readback log retains its execution-time path as historical fact.
- The post-move gate resolved all internal evidence, manifest, script, validator, test, and formal-artifact paths; the sole formal JSON remains mode `0444`.
- All three task jobs are terminal with historical state `F` and exit status `0`; no task job remains live.
- The accepted candidate remains clean, detached, and pinned to `9d4397c0799c085539fbc25d97c5e78fdcd83c01`. `website/` has no diff, the user-staged workflow revision remains preserved, and `git diff --check` passes.
- All ten current requirements are `PASS`. Next gate: create finalization commit `F` without the unrelated staged workflow change, then audit a clean task/control checkout at `F`.

## 2026-08-31T07:34:00+09:00 — `bad45cf9` — final evidence-format correction

- The first finalization audit expanded the whitespace check to the complete task range and found two trailing spaces copied from `module list` into the retained interactive-validation log.
- Removed only those whitespace suffixes. Candidate `C`, formal evidence, acceptance, and all runtime results are unaffected, so no test or experiment rerun is warranted.
- The complete task-range whitespace check now gates the replacement finalization commit.
