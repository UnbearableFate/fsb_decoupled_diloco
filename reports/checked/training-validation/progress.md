# Training Validation Progress

## 2026-09-01T08:47:59Z — `26ed382f` — Workflow initialization

- Created independent branch `work/training-validation` from clean starting HEAD
  `26ed382f`.
- Recorded the single-file input boundary, deliverables, dependency state, G0–G7
  ordering, validation and experiment plans, and the explicit three-run manifest.
- No PBS job or interactive allocation is owned by this task at initialization.

## DA-001 — Full workflow execution authorization

- Trigger: new user instruction to complete all work and goals in
  `plans/DOING/training-validation-requirements.md` under `plans/workflow-v2.md`.
- Current-code review scope: no product-code path is affected by this adjustment.
  The inspected evidence is the input status and round boundary in the document's
  opening section, plus the full Step 0–Step 6 and completion contracts in sections
  4–6.
- Observed conflict: the document declares the required full implementation and formal
  experiments but retains an earlier documentation-only round boundary. Keeping that
  boundary would prohibit the work now explicitly requested by the user.
- Old contract: the current round delivers only the requirement document and performs
  no production, test, configuration, or PBS changes.
- New contract: the workflow executes all already-defined production, test,
  configuration, PBS, formal-training, actual-evaluation, and summary work.
- Affected identifiers and gates: all `OPT-*`, `MUON-*`, `OBS-*`, `EVAL-*`, `SUM-*`,
  and `VAL-*` rows become executable under G0–G7. Their behavior, thresholds, order,
  and validation requirements are unchanged.
- Alternatives: treating the user instruction as an out-of-document exception was
  rejected because it would leave the authoritative input internally stale.
- Validation: inspect the updated status and scope statement, then use the normal G0–G7
  gates. No runtime rerun is justified by this documentation-only adjustment.
- Risk: none beyond the implementation and experiment risks already defined by the
  authoritative input.

## 2026-09-01T09:02:10Z — `26ed382f+worktree` — G0 low-cost gate passed

- Replaced per-microbatch loss transfers with one stacked CPU `float64`
  materialization after all backward calls; scalar shape is checked before backward,
  and invalid loss stops before clipping, optimizer, scheduler, counts, or artifacts.
- Added cache-free forwards and one compile-before-device baseline setup path while
  retaining the exact underlying `Parameter` objects for both distributed modes.
- Removed per-step gradient-norm host diagnostics and explicit CUDA timing
  synchronization. Rank, synchronization, and JSONL evidence now publishes in one
  terminal batch; running heartbeat writes use an independent 60-second cadence.
- Allocation `3278147.opbs` passed Ruff, production config loading, Python compilation,
  all 12 directly affected baseline tests including the CUDA path, and
  `git diff --check`. `OPT-001` formal 8-rank equivalence remains deferred to G3.

## 2026-09-01T09:25:55Z — `2c3946a+worktree` — G1 low-cost gate passed

- Added one shared current-design optimizer contract for FS-DiLoCo and both
  baselines: sole AdamW or official PyTorch Muon over hidden-layer matrices plus
  fallback AdamW over every remaining trainable parameter.
- Canonical grouping unwraps DDP and the sole compile wrapper, excludes embedding
  and output roles, preserves tied parameters exactly once, and rejects missing,
  empty, duplicate, or omitted groups before training.
- Both hybrid optimizers use separate schedulers over one cumulative local-step
  coordinate. Counters advance only after both optimizer and scheduler steps
  succeed; Learner rebuilds use the existing cumulative successful-step counter.
- Replaced the superseded flat optimizer fields in current configs and validation
  with one nested Muon/fallback representation. The formal Experiment 05 and
  baseline configs use the required reference settings and 5,000-step horizon.
- Allocation `3278289.opbs` passed Ruff, Python compilation, the Experiment 05
  validator, 83 affected tests, a real official-Muon CUDA update, compiled GPT-2
  exact-grouping probe, and `git diff --check`. Formal three-system Muon evidence
  remains deferred to G3.

## 2026-09-01T10:01:24Z — `58a72d4+worktree` — G2 low-cost gate passed

- Added one optional, config-gated Syncer observability owner implementing
  OBS-001 through OBS-004: W&B initialization, per-global-step merge reporting,
  fixed-subset GPU validation, and the derived atomic `summary.json` snapshot.
- W&B initialization passes the resolved mode, `dir=<run_root>`, project and run
  name derived from immutable config plus `run_state.created_at`,
  `id=<run.run_id>`, `resume="allow"`, entity, and tags, then asserts the SDK
  effective directory stays under `<run_root>/wandb/`; disabled configurations
  never import W&B or create W&B files, and `online` never falls back silently.
- Merge rows publish only after the global pointer commit on the `global/step`
  axis, merge validation results into the same row when the version triggers
  validation, and final summary fields copy the production reader exactly; every
  W&B failure only marks evidence failed and never touches protocol state.
- Validation retains the Syncer model and current weights on GPU, enforces the
  `G % N` cadence plus one unconditional `K` validation without repeats, selects
  the fixed sequential subset, reports token-weighted finite loss and ppl, and
  persists each attempt atomically by global version; validation or summary
  failures never roll back a committed global model.
- Allocation `3278421.opbs` on `mg0003` passed Ruff, the Experiment 05 validator,
  152 affected tests including a real offline W&B run and CUDA validation paths,
  the resolved formal-config probe, and failure-boundary reruns; control-plane
  `git diff --check` passed. The live allocation remains open under its owner
  session and is reconciled when terminal. Short-run W&B and validation evidence
  remains deferred to G3.

## 2026-09-01T10:06:24Z — `5a68458+worktree` — G2 evidence hardening complete

- Strengthened Experiment 05 evidence readback to require finite complete W&B
  rows, exact terminal summary fields, and field-for-field validation parity
  with `summary.json`.
- Added replacement-Syncer identity reuse, validation subset-cap, empty-dataset,
  training-split isolation, and locked W&B run-ID boundary checks.
- Allocation `3278421.opbs` passed the final Ruff checks, Experiment 05 validator,
  Python compilation, formal-config resolver probe, `git diff --check`, and all
  158 affected tests. The only final warnings are six W&B 0.28.0 internal
  deprecation warnings from its real offline-run test.
- The allocation is terminal with historical state `F`, exit status `0`, and
  used walltime `00:18:53`; no G2 job or process remains.

## 2026-09-01T10:27:37Z — `69b3a5d+worktree` — G3 harness preparation passed

- Added exact 500-step AdamW and Muon baseline configurations and the FS-DiLoCo
  Muon 100×5 configuration. Static validation proves identical model, tokenizer,
  dataset, block, batch, accumulation, and seed identities across the Muon gate.
- The baseline terminal reader now rejects incomplete buffered step/token/counter
  evidence and any duplicate, missing, reordered, or extra synchronization row,
  then publishes its result create-only. Its submitter now uses the same detached
  candidate and separate control-worktree boundary as Experiment 05.
- Experiment 05 uses one candidate-owned config selector for short and full runs.
  Short evidence requires exact terminal `K=5` plus finite nonnegative loss and
  time; full evidence retains the existing strict loss and time thresholds.
- Allocation `3278511.opbs` passed Ruff, 14 affected tests, the Experiment 05
  static validator, shell syntax, and Python compilation. Detached candidate
  preflight is the remaining candidate-readiness check.

## 2026-09-01T10:31:04Z — `73276ac` — Formal candidate accepted

- Established candidate `C=73276ac5941f09ee3c2b12626512b355c46541a7` in the
  clean detached checkout
  `/work/xg24i002/x10041/fsb_decoupled_diloco-training-validation-candidate`.
- From allocation `3278511.opbs`, the candidate's validator called the actual
  Experiment 05 submitter for full and short configs and the actual baseline
  submitter for short AdamW, short Muon, and full Muon in prepare-only mode.
  All twelve static and executable wiring checks passed; retained evidence is
  `preflight/candidate-73276ac-validation.json`.
- The allocation ended cleanly with historical state `F`, exit status `0`, and
  used walltime `00:09:26`. Candidate code, configuration, harnesses, tests, and
  acceptance rules are now frozen while G3 formal evidence is collected.

## 2026-09-01T10:44:35Z — `73276ac+worktree` — Candidate rejected and corrected

- AdamW DDP job `3278543.opbs` and Muon DDP job `3278546.opbs` both stopped
  before optimizer step 1 because the site module exported `CC=nvc` and Triton's
  generated driver-extension compile returned nonzero on all ranks. The two
  paired periodic-average jobs completed 500 steps and passed their create-only
  health artifacts; they remain retained against rejected candidate `73276ac`
  but cannot satisfy the replacement candidate's matrix.
- Allocation `3278565.opbs` reproduced the inherited compiler boundary. With a
  clean local cache, `CC=/bin/gcc` passed both Triton driver initialization and an
  actual compiled GPT-2 2×1024 forward/backward on GH200. Ruff, the 14 affected
  baseline tests, Experiment 05 validation, shell syntax, Python compilation,
  and `git diff --check` then passed.
- The baseline MPI environment and Experiment 05 rank environment now select
  `/bin/gcc` explicitly. Queued FS job `3278548.opbs` from the rejected candidate
  was canceled before start; no run directory or formal evidence was created.
  A replacement candidate, detached preflight, and records-only commit remain.

## 2026-09-01T10:47:51Z — `e65342e` — Replacement candidate accepted

- Established replacement candidate
  `C=e65342e07635c454f53969a6ba68db165be3ca38` in the clean detached dedicated
  checkout after the compiler correction and affected validation passed.
- The candidate's actual Experiment 05 and baseline submit entry points passed
  prepare-only validation for short and full configuration equivalence classes;
  retained evidence is `preflight/candidate-e65342e-validation.json`.
- Diagnostic allocation `3278565.opbs` ended cleanly with historical state `F`,
  exit status `0`, and used walltime `00:09:01`. A new records-only commit is
  required before submitting the replacement five-job G3 matrix.

## 2026-09-01T10:53:30Z — `e65342e+worktree` — Baseline actor compiler corrected

- Muon DDP job `3278588.opbs` showed that the outer MPI environment assignment
  did not control the compiler inside the actual remote login-shell actor: all
  ranks still invoked `nvc` and failed before step 1. AdamW DDP job
  `3278585.opbs` independently failed earlier at the rendezvous store before run
  initialization and is `infra-invalid`.
- Both paired periodic-average jobs passed 500 steps, confirming that the model,
  data, optimizer, and health paths remain sound, but their candidate is rejected.
- The baseline launcher now exports `/bin/gcc` inside the login shell immediately
  before Python. Allocation `3278592.opbs` passed a forced clean-cache Triton
  initialization from that exact shell shape, 14 affected tests, Experiment 05
  validation, shell syntax, and `git diff --check`.
- FS job `3278590.opbs` uses the already-correct direct Experiment MPI environment
  rather than the baseline login-shell path. It remains active against `e65342e`;
  its evidence may be reused only if it passes and impact review confirms the next
  candidate changes no FS code, config, environment, acceptance, or harness path.

## 2026-09-01T10:57:21Z — `e65342e` — FS-DiLoCo 100×5 gate passed

- Job `3278590.opbs` completed in `00:02:31` with exit status `0`. Formal artifact
  `formal/20260901_195011_e1_normal.json` reports valid product PASS at global
  version 5, final mean train loss `1.9541350752277664`, and eight terminal reports.
- Every observability guardrail passed: one offline W&B run under the run root,
  exact rows for global steps 1 through 5, final summary/finish, validation exactly
  at versions 2, 4, and 5, and field-for-field W&B/summary parity.
- `g3/fs-short-e65342e-readback.json` independently reloaded the resolved config,
  data and validation artifacts, run identity, SQLite authority, and final metrics
  through the candidate production readers. The next change is baseline-only, so
  this direct FS evidence is retained by impact-based reuse.

## 2026-09-01T10:59:28Z — `9300689` — Corrected candidate accepted

- Established candidate `C=9300689d27337ba84b90e84e9915098976a75e23` in the
  clean detached dedicated checkout. The only runtime change from `e65342e` is
  the location of the baseline-only compiler export inside its remote actor shell.
- The actual MPI/login-shell shape passed a clean-cache Triton driver build with
  `CC=/bin/gcc`; affected tests and static checks passed; the candidate's actual
  Experiment 05 and baseline submission entries then passed detached prepare-only
  preflight at `preflight/candidate-9300689-validation.json`.
- Allocation `3278592.opbs` ended with historical state `F`, exit status `0`, and
  used walltime `00:07:06`. Valid FS evidence from `e65342e` remains applicable;
  only the four baseline jobs require replacement after a new records-only commit.

## 2026-09-01T11:07:44Z — `9300689` — Gate G3 passed

- AdamW jobs `3278626.opbs` and `3278627.opbs` and Muon jobs `3278647.opbs`
  and `3278648.opbs` all ended with historical state `F`, exit status `0`, and
  create-only health PASS artifacts.
- Each rank completed exactly 500 optimizer steps and 8,192,000 tokens. DDP
  artifacts contain exactly 500 ordered gradient-sync rows; periodic-average
  artifacts contain exactly five rows at steps 100, 200, 300, 400, and 500.
  All finite loss, checkpoint, host, rank, buffer, and terminal-count checks passed.
- The two Muon baselines plus the valid eight-learner FS Muon run cover all three
  systems at the identical 100×5 model/data/batch/accumulation/seed coordinate.
  The FS artifact separately proves the W&B and validation matrix. `OPT-001`,
  `MUON-001`, `MUON-002`, and `VAL-002` are PASS; Gate G4 is unblocked.

## 2026-09-01T11:27:23Z — `75a183f+worktree` — DA-002: replace the unreadable existing FS input

- Trigger category: implementation evidence. The G5 real-input preparation in
  `g5/validation-1.log` called `load_runtime_run` for the initialized FS input
  `experiment05_e1_normal_20260831_071255`. The current config reader rejected its
  obsolete flat AdamW keys at `inner_optimizer.betas`, `eps`, `lr`, and
  `weight_decay`; the two explicitly selected baseline runs passed their production
  health readers in the same attempt.
- Review scope: `fs_diloco.core.config.load_config`,
  `fs_diloco.storage.run_initializer.load_runtime_run`,
  `fs_diloco.storage.authority.AnalysisAuthority`, the selected run's immutable
  `config.yaml`, `control/run.json`, and authority database, `input-runs.json`,
  `SUM-001`, `EVAL-002`, `VAL-003`, and the valid G3 readback
  `g3/fs-short-e65342e-readback.json`.
- Old contract: G6 selected the obsolete full FS run plus the two AdamW baselines.
  Only entries accepted by current production readers could be evaluated, so the
  old selection could not produce the required three-run actual-evaluation matrix.
- Alternatives rejected: teaching the current runtime or evaluator to translate an
  obsolete optimizer schema would add a compatibility path whose sole consumer is
  this historical input; bypassing `load_runtime_run` would weaken the explicit
  production-reader boundary. Excluding the run would leave the required existing
  matrix incomplete.
- New contract: the FS entry is the finalized current-format G3 normal run
  `experiment05_e1_normal_20260901_195011` under
  `full_protocol/experiment05/e65342e07635/`. Its production readback and formal
  short-run evidence already pass. The two baseline entries, manifest schema,
  explicit-selection rule, source-read-only rule, evaluation suite, metrics,
  thresholds, CSV contract, failure behavior, and final G7 training matrix are
  unchanged. This replacement remains in force for this work package only; no old
  FS configuration lifecycle or migration support is introduced.
- Affected scope: `plans/DOING/training-validation-requirements.md` (`SUM-001`),
  `reports/DOING/training-validation/input-runs.json`, `EVAL-002`, `SUM-001`,
  `VAL-003`, G5 real-input preparation, G6 actual evaluation, and the final CSV.
  Prior G0-G4 evidence is unaffected because no training code, training config,
  acceptance formula, or submitted job changed.
- Expected effect and validation: one canonical current reader remains the source of
  truth, removing the need for legacy branches. G5 must rerun real-input preparation
  and prove three accepted entries, no exclusions, current-global export, affected
  pytest/Ruff, official task validation, shell syntax, and `git diff --check`.
  The remaining risk is the actual full-suite harness runtime, which G6 evaluates on
  the three explicit real checkpoints.

## 2026-09-01T11:30:53Z — `75a183f+worktree` — Gate G5 low-cost validation passed

- All three G4 jobs were submitted and recorded before implementation began:
  DDP `3278688.opbs`, periodic average `3278689.opbs`, and Experiment 05 normal
  `3278699.opbs`. Periodic average has already ended with exit status `0` and an
  exact 5,000-step health PASS artifact; the other jobs remain concurrent.
- The evaluation path pins `lm-eval[hf]==0.4.12`, uses only official YAML keys and
  supported metadata, records CLI overrides, runs the official `lm-eval run
  --config` command, and retains resolved YAML, command/environment, stdout,
  stderr, raw task/metric JSON, sample logs, and sample counts.
- Explicit input preparation uses the FS production reader and baseline health
  reader. It exports only the finalized current FS global to an independent
  Hugging Face checkpoint and leaves baseline `save_pretrained` checkpoints in
  place. CSV publication is explicit-manifest, long-form, stably sorted,
  conflict-detecting, package-relative, and atomic create-no-replace.
- Validation attempt 1 established `DA-002`. Attempt 2 exposed an exporter bug:
  disabling the training-time compiled wrapper changed parameter names and made the
  current global schema mismatch. The exporter now loads the exact configured
  wrapper, applies the committed flat weights through that canonical index, and
  unwraps only for `save_pretrained`; the regression test covers this boundary.
- Corrected evidence `g5/validation-3.log` passed Ruff, formatting, 32 affected
  tests, PBS shell syntax, real production-reader validation of all three selected
  runs with no exclusions, real current-global export, output checkpoint readback,
  and `git diff --check`. Official five-task validation passed in the preceding
  attempt and is retained in `g5/validation-2.log`; it is unaffected by the exporter
  correction. Gate G5 is ready for a clean detached candidate and actual G6 runs.

## 2026-09-01T11:35:59Z — `9300689` — Gate G4 full training passed

- DDP job `3278688.opbs`, periodic-average job `3278689.opbs`, and Experiment 05
  normal job `3278699.opbs` all ended with scheduler state `F` and exit status `0`.
  Both baseline health artifacts passed the exact 5,000-step, 200×25 Muon contract
  with eight ranks, finite losses, complete counters, final checkpoints, and the
  mode-owned synchronization sequence.
- Experiment 05 finalized at global version 25 with final mean loss
  `0.4016781498247354`, training time `769.7066898345947` seconds, eight terminal
  reports, and every product and validity condition true. This is below both strict
  full-run thresholds.
- `g4/full-experiment05-readback.json` reloaded the run through production readers
  and the online W&B API. It found the exact history sequence 1 through 25,
  validation and `summary.json` records at 5, 10, 15, 20, and 25, the finished W&B
  state, and matching final summary fields. `OBS-002` and `OBS-004` are PASS.
- Interactive allocation `3278681.opbs` was released cleanly after `00:25:16`; all
  G4 and G5 jobs are reconciled. G7 no longer waits for training and depends only on
  the G5 candidate and G6 actual evaluations/CSV.

## 2026-09-01T11:44:45Z — `75a183f+worktree` — Gate G5 final correction validated

- The runner now records a structured evaluation failure when the harness exits
  successfully but its raw result or configured sample evidence is invalid. The
  added regression test proves this zero-exit failure boundary.
- Allocations `3278830.opbs` and `3278836.opbs` stopped at low-cost formatting and
  test-path prechecks; neither ran a product or formal workload. Their corrected
  commands and terminal states are retained in `failures.md` and `jobs.csv`.
- Allocation `3278845.opbs` passed formatting, Ruff, PBS syntax, `git diff --check`,
  all 33 affected tests, exact three-input production preparation with no exclusions,
  and independent Hugging Face readback of the exported current global. A clean
  detached candidate and its actual entry-point preflight remain before G6.
- Candidate-readiness review found that commit `4ac4338` could prepare model inputs
  but could not call the actual `evaluate` entry point without launching the formal
  workload. No candidate was accepted and no formal evaluation ran. The entry point
  now has a create-only `--prepare-only` mode that resolves the same command,
  environment, checkpoint, and output paths and exits before the harness subprocess;
  its five directly affected tests and static checks passed in the same allocation.

## 2026-09-01T11:51:16Z — `02e957d` — Evaluation candidate accepted

- Established `C=02e957d2fcbba78548d8f09902e5c9aca3971d08` in the clean
  detached dedicated checkout. Its only change after the complete G5 validation is
  the tested prepare-only branch; prior G3 and G4 training evidence remains valid
  because no training code, configuration, harness, or acceptance rule changed.
- The actual candidate entry points production-read all three exact existing inputs,
  exported and reloaded the current FS global, resolved all three formal evaluation
  commands and output packages, and stopped before the harness subprocess. Official
  harness validation found all five tasks; every create-only preflight record passed
  readback at `preflight/evaluation-candidate-02e957d-validation.json`.
- The first preflight command used unsupported `validate --config` syntax and stopped
  before preparation. The corrected official `validate --tasks` invocation passed;
  both logs are retained. Allocation `3278845.opbs` ended with scheduler state `F`,
  exit status `0`, and used walltime `00:07:51`. Gate G5 is PASS.

## 2026-09-01T11:55:46Z — `e765ded` — Gate G6 formal inputs prepared

- Allocation `3278911.opbs` called the frozen candidate's actual `prepare` entry
  point and published `g6/prepared-runs.json` create-only with the exact three
  accepted inputs and no exclusions. Source file sizes and modification times were
  identical before and after preparation.
- The independent G6 FS export records current global version 5 and passed two
  Hugging Face model/tokenizer readbacks. `g6/preparation-readback.json` is PASS.
- The first log pipeline opened its target before the subshell created `g6/`, so no
  `preparation.log` was published. The formal artifacts were unaffected and a
  create-only readback log was retained after the directory existed. The allocation
  ended with scheduler state `F`, exit status `0`, and used walltime `00:02:04`.

## 2026-09-01T12:00:32Z — `02e957d` — Evaluation candidate rejected

- Jobs `3278929.opbs`, `3278930.opbs`, and `3278931.opbs` all reached the exact
  official CLI and selected the five formal tasks, then stopped before model loading.
  Harness `0.4.12` parsed the YAML boolean `cache_requests: true` into a boolean,
  while its execution path requires the official three-flag mapping and called
  `.get()` on that value. Each runner published `evaluation-failure.json`; all three
  jobs ended with exit status `1` after `00:00:37` and are invalid.
- Installed version-matched primary source
  `lm_eval.config.evaluate_config.EvaluatorConfig` defines `cache_requests` as a
  mapping, and `_cli.run` reads `cache_requests`, `rewrite_requests_cache`, and
  `delete_requests_cache` from it. The formal YAML now uses that mapping, and the
  shared candidate preflight parses the resolved YAML through this official config
  class and rejects a non-mapping before declaring `PREPARED`.
- Candidate `02e957d` cannot satisfy G6. The valid prepared-run manifest and FS
  export are unaffected because the correction changes only evaluation config
  resolution; reuse requires a replacement candidate and explicit impact record.

## 2026-09-01T12:03:55Z — `e765ded+worktree` — Cache correction validated

- Allocation `3278945.opbs` passed Ruff and all five evaluation tests. The actual
  `evaluate --prepare-only` entry point produced a resolved YAML whose cache mapping
  passed the pinned official `EvaluatorConfig` and whose output path was injected.
- A non-formal one-sample PIQA GPU probe then ran the real `lm-eval run --config`
  command through model loading, request-cache construction, inference, raw result
  and sample publication, proving the corrected failure boundary. Its explicit
  `limit=1` is diagnostic only and cannot satisfy a formal evaluation requirement.
- Replacement candidate commit, clean detached preflight, and records-only commit
  remain before any G6 replacement submission.

## 2026-09-01T12:06:10Z — `6e3e1e8` — Replacement evaluation candidate accepted

- Established `C=6e3e1e8a45b3f7f5634f3938521a359b4488dbe4` in the clean
  detached checkout. Its actual preparation again accepted all three inputs with no
  exclusions, and all three actual prepare-only evaluation paths passed official
  resolved-config validation with the corrected request-cache mapping.
- Official validation found all five tasks; the exact mapping and output paths read
  back from each create-only package. Evidence is
  `preflight/evaluation-candidate-6e3e1e8-validation.json`.
- The prior formal `g6/prepared-runs.json` and independent FS export remain valid for
  replacement evaluation: the candidate changes only evaluation config validation
  and request-cache representation. Run selection, production readers, export code,
  source global, model/tokenizer identity, and checkpoint paths are unchanged. The
  new preflight independently repeated those preparation boundaries.
- Allocation `3278945.opbs` ended with scheduler state `F`, exit status `0`, and used
  walltime `00:04:41`. Replacement formal jobs must use new create-only package paths.

## 2026-09-01T12:16:41Z — `e6269d2+worktree` — G6 evaluations passed; summarizer correction required

- Replacement jobs `3278958.opbs`, `3278959.opbs`, and `3278960.opbs` all exited 0.
  Each retained package reports `PASS`, contains the exact five tasks, has positive
  effective sample counts, and preserves the raw result and one sample log per task.
- The first actual CSV publication exposed the pinned harness's `"N/A"` representation
  for unavailable WikiText standard errors. The candidate rejected it before output
  publication even though the contract requires unavailable optional values to become
  empty fields. No partial CSV exists.
- The targeted correction is confined to the existing summary parser and test owner.
  The three raw evaluations remain valid because their configuration, model inputs,
  harness execution, raw results, and evidence packages are unaffected. G6 resumes
  with affected validation, a replacement candidate, and actual retained-result
  summarization; no evaluation rerun is selected by impact.

## 2026-09-01T12:20:40Z — `37a2b96` — Gate G6 passed and final evaluation candidate accepted

- Allocation `3278984.opbs` passed Ruff and all five tests in the existing evaluation
  owner, then the corrected actual summary entry point published a 33-row CSV from
  the retained three-result manifest. Every row was independently read back to its
  unique raw metric, optional standard-error source, positive sample count, and
  package-relative path in `g6/existing-runs-readback.json`.
- The clean detached checkout at `37a2b9649a1e9aef4ee935fd507babccd8b5f3e1`
  reproduced that CSV byte-for-byte in its isolated preflight package. Prior model
  input, official YAML, and evaluation preflight evidence remains applicable because
  the new commit changes only post-evaluation normalization of an unavailable
  optional standard error.
- Gate G6 and `EVAL-001`, `EVAL-002`, `SUM-001`, and `SUM-002` are PASS. Gate G7 may
  now prepare and evaluate the exact three already-valid G4 runs with this candidate;
  the final CSV must cover all six existing and new result packages.

## 2026-09-01T12:25:04Z — `df2bf9a` — Gate G7 formal inputs prepared

- The clean detached candidate's actual prepare entry point accepted the exact three
  G4 runs with no exclusions. Full source file size and modification-time inventories
  were identical before and after preparation, and the independent FS export loaded
  as GPT-2 with tokenizer size 50,257 at current global version 25.
- The first isolated evaluation-preflight loop omitted `--prepare-only` and was
  interrupted before it could publish a result. Its incomplete non-formal package is
  retained and classified in `failures.md`. A corrected loop using new paths produced
  three `PREPARED` records through the actual runner and official resolved-config
  parser without starting formal workloads.
- Formal G7 evaluations may now be submitted independently from candidate `37a2b96`
  using `g7/prepared-runs.json` and the same canonical five-task YAML as G6.

## 2026-09-01T12:33:03Z — `37a2b96` — Gate G7 evaluations and final CSV passed

- Formal jobs `3279007.opbs`, `3279008.opbs`, and `3279009.opbs` each ended in PBS
  state `F` with exit status 0. Every package reports PASS for the exact five tasks,
  positive effective sample counts, raw JSON, resolved YAML, and five sample logs.
- The final explicit manifests cover exactly six unique runs: the three retained G6
  inputs and the three new G4 results. The create-only `g7/final-runs.csv` contains
  66 unique, stably sorted long-form rows and does not replace the 33-row G6 CSV.
- `g7/final-runs-readback.json` revalidated all metrics, optional standard errors,
  sample counts, raw paths, YAML identities, and all 30 sample logs, and proved that
  the original 33 G6 rows are preserved in the final package. `VAL-003` is PASS.
- The measured full-Muon task scores are materially below the older AdamW inputs,
  especially WikiText perplexity. The input defines no evaluation-quality threshold
  and explicitly does not claim the reference Muon configuration is optimal, so this
  is retained as an observed quality risk rather than converted into an unstated gate.

## 2026-09-01T12:39:36Z — `df2bf9a+worktree` — Post-move final audit passed

- The authoritative input and report package were relocated to
  `plans/DONE/training-validation/` and `reports/checked/training-validation/`.
- Allocation `3279043.opbs` verified all 14 requirements are PASS with resolving
  evidence, the candidate checkout remains clean/detached/exact, all six evaluation
  packages and 30 sample logs resolve after relocation, both CSV readbacks pass,
  current relocation targets exist, and no formal behavior changed after candidate
  freeze. `git diff --check` passed.
- The allocation ended in PBS state `F` with exit status 0 and used walltime
  `00:01:35`. The final control-plane query found no unfinished task job. Only the
  non-recursive finalization commit `F` remains.
