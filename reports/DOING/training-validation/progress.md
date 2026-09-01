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
