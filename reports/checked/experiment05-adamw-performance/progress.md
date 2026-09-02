# Progress: Experiment 05 AdamW performance optimization

## 2026-09-03T01:14:13+09:00 — Initialization (`5504a77d`)

- Created the independent branch `work/experiment05-adamw-performance` from the
  clean starting commit.
- Recorded one authoritative Spec at
  `plans/DOING/experiment05-adamw-performance/spec.md` and initialized the workflow
  records.
- Classified the prior `20260902_233215` normal run as not reusable for this task's
  baseline: it used candidate `10115837`, the Muon profile, and W&B online, while
  the current contract requires AdamW and W&B disabled. Its formal evidence also
  did not retain final validation loss.
- Established the optimization envelope: baseline excluded, 1–15 valid attempts,
  strict improvement in both final validation loss and training time through the
  composite maximum-ratio score, and no best-result fallback.

## Attempt ledger

| ID | Hypothesis | Candidate | Validity | Final val loss | Training time (s) | Score | Decision |
|---|---|---|---|---:|---:|---:|---|
| baseline | Current AdamW implementation with locked observability config | 6fa11710 | valid product-PASS | 3.0685916471481325 | 623.1617541313171 | 1.0 | locked comparison baseline |
| attempt-01-invalid-01 | Remove producer self-readback and an identical device-anchor clone | 4af7b08 | invalid product failure | — | — | — | not counted; startup path blocked finalization |
| attempt-01 | Remove producer self-readback and an identical device-anchor clone | 94128fe | valid product-PASS | 3.070099153518677 | 668.901082277298 | 1.0733988051139967 | rejected; both metrics above baseline |
| attempt-02 | Overlap adapter work with successor publication | a84fa73 | valid product-PASS | 3.080410051345825 | 655.9083378314972 | 1.0525490909592623 | rejected; both metrics above baseline |
| attempt-03 | Remove duplicate trusted reads while preserving the accepted optimizer schedule | 105dc4b | valid product-PASS | 3.069300036430359 | 625.6419010162354 | 1.003979940791417 | rejected; both metrics above baseline |
| attempt-04 | Publish exact bootstrap requests before timed MPI startup | 1db8cff | valid product-PASS | 3.070951371192932 | 615.5385682582855 | 1.0007689925269114 | rejected; time improved but loss exceeded baseline |
| attempt-05 | Remove duplicate process-local adapter value scans | 0c3e33d | valid product-PASS | 3.0696551251411437 | 621.6372404098511 | 1.0003465687570385 | rejected; time improved but loss exceeded baseline |
| attempt-06 | Copy flat slices directly into destination parameters | 34877d4 | valid product-PASS | 3.0684180855751038 | 596.082142829895 | 0.9999434393386327 | accepted; first strict two-metric success |

## 2026-09-03T01:22:51+09:00 — Measurement contract validated (`5504a77d`, worktree-only)

- Updated the AdamW profile to keep validation and detail debug enabled while
  disabling W&B.
- Extended create-only formal evidence format 4 with
  `metrics.target_validation_loss`, sourced from the unique complete target
  Syncer cycle.
- Added an executable strict composite-score oracle and profile-aware W&B
  validity check. The AdamW profile must have W&B disabled; the existing Muon
  profile still requires W&B online.
- Validation allocation `3283609.opbs` on `mg0021` passed Ruff, Experiment 05's
  11-check static validator, and `git diff --check`. Evidence:
  `validation/interactive-01.log`.

## 2026-09-03T01:25:00+09:00 — Baseline candidate accepted (`29a80984`)

- Created a clean detached checkout at
  `/work/xg24i002/x10041/fsb_decoupled_diloco-experiment05-adamw-performance-candidate`.
- Candidate `29a80984` passed the executable detached-candidate preflight, including
  the actual scenario materializer, production loader, `submit.sh` prepare-only
  paths, dependency imports, immutable publication probes, and strict metric
  boundary probes. Evidence: `preflight/candidate-validation.json` and
  `validation/interactive-01.log`.
- Interactive allocation `3283609.opbs` ended normally with exit status 0 after
  `00:03:39`; it is retained as valid validation evidence.

## 2026-09-03T01:28:24+09:00 — Baseline submitted (`29a80984`)

- Records commit `R` is `b79a0d3a`.
- Submitted the clean detached candidate through `submit.sh normal adamw` as PBS
  job `3283634.opbs`, requesting nine nodes and `00:25:00` in `regular-g`.
- PBS assigned destination `small-g`; the job is queued. This is the baseline and
  does not consume one of the 15 optimization attempts.

## 2026-09-03T01:31:12+09:00 — Queued baseline canceled before workload (`29a80984`)

- PBS predicted a `2026-09-03T14:58:10+09:00` start for job `3283634.opbs`
  because `regular-g` had only 6 free nodes for a 9-node request.
- An attempted queued-job move to `debug-g` was rejected with permission denied;
  the job remained queued and unchanged.
- After re-confirming the task-owned job identity and queued state, canceled it.
  `tracejob` records the delete request; no host, run root, allocation log, or
  formal evidence was created, so the run is `infra-invalid` and does not count as
  the baseline or an optimization attempt.
- Current `debug-g` capacity and the valid prior `00:13:40` normal runtime support
  a nine-node `00:25:00` request. Updated the candidate-owned submitter and PBS
  directive to use `debug-g`; this changes only queue placement and requires a
  replacement candidate and preflight, not a training-config change.
- The affected Experiment 05 static validator passed all 11 checks on `mg0003` in
  interactive allocation `3283636.opbs`. Evidence:
  `validation/interactive-02.log`.

## 2026-09-03T01:37:29+09:00 — Replacement baseline candidate accepted (`6fa11710`)

- Candidate `6fa11710` retains the exact AdamW config from `29a80984`; its only
  formal-procedure changes select `debug-g` and expose/assert the exact queue and
  walltime in prepare-only output.
- The clean detached checkout passed all 13 preflight checks. Evidence:
  `preflight/candidate-6fa11710-validation.json` and
  `validation/interactive-02.log`.
- Interactive validation allocation `3283636.opbs` ended with exit status 0 after
  `00:04:03`.

## 2026-09-03T01:39:24+09:00 — Replacement baseline submitted (`6fa11710`)

- Records commit `R` is `6f1b9c8b`.
- Submitted the exact detached-candidate `submit.sh normal adamw` command once as
  `3283643.opbs`, requesting nine `debug-g` nodes for `00:25:00`.
- Run ID: `experiment05_e1_adamw_normal_20260903_013919`.
- Intended evidence: `formal/20260903_013919_e1_adamw_normal.json`.
- PBS currently reports the job queued with a predicted `01:55:21` start.

## 2026-09-03T01:53:18+09:00 — Baseline valid and locked (`6fa11710`)

- Job `3283643.opbs` ran on nine `debug-g` nodes, finished after `00:10:58`,
  exited 0, and reported no abnormal nodes. The stale pre-start estimate did not
  affect the actual `01:40:15` start.
- Create-only evidence `formal/20260903_013919_e1_adamw_normal.json` is format 4,
  valid, and product-PASS at global version 25. It reports final validation loss
  `3.0685916471481325` and training time `623.1617541313171` seconds.
- On `mg0046` in interactive allocation `3283678.opbs`, the production readers
  `read_finalized_metrics` and `summarize_run` matched the evidence metrics,
  finalized authority phase, and target version. Evidence:
  `formal/readback-baseline.log`.
- Candidate `6fa11710`'s complete AdamW YAML is now the configuration lock.
  Queue-only candidates `29a80984` and `6fa11710` have an empty diff for that
  file.

## 2026-09-03T01:53:18+09:00 — Attempt 01 design adjustment

- Trigger: workflow Section 6 category 3, a performance opportunity found during
  review and confirmed on the baseline hot path.
- Review scope: CodeGraph was used first for
  `LearnerLoop._publish_update`, `publish_local_update`,
  `publish_create_only_bytes`, `_validated_update_tensor`, and their callers and
  test owners. Direct inspection covered `fs_diloco/runtime/learner.py`,
  `fs_diloco/storage/tensor_codec.py`, `fs_diloco/storage/atomic_io.py`,
  `tests/test_tensor_codec.py`, and `tests/runtime/test_learner_control.py`.
  Baseline learner debug rows under
  `runs/full_protocol/experiment05/6fa117100b66/experiment05_e1_adamw_normal_20260903_013919/diagnostics/learner/`
  show the interval from `inner_cycle_completed` to `update_published` commonly
  spanning about `0.13` to `1.30` seconds after startup. Every update is
  `248879712` bytes, so full producer-side passes are material at the 200-step
  cadence.
- Opportunity: `publish_local_update` validates a fresh in-memory vector, writes
  deterministic safetensors bytes, fsyncs them, and then reopens and fully
  materializes that same temporary file through `_validated_update_tensor` before
  its create-only link. The Learner then clones the unchanged fresh snapshot for
  `published_anchor`. The readback repeats structure, size, dtype, and full
  finiteness work before any external actor can reference the file, while the
  clone repeats a full device copy.
- Old contract: a producer validates the CPU publication vector, reopens and
  validates its fsynced temporary artifact, links it create-only, commits SQLite
  metadata, and retains a clone of the source snapshot as its rebase anchor.
- New contract: validate source size and finiteness once before serialization;
  retain the fsynced temporary write and immutable create-only link; do not
  self-read the temporary file; retain the freshly allocated immutable snapshot
  itself as the exact rebase anchor. Consumers keep all current path, structure,
  dtype, size, and finiteness validation. Any validation, filesystem, or authority
  failure still raises before publication counters reset, and an interrupted
  file without SQLite metadata remains unreferenced. Configuration, stable
  Learner states, SQL authority, payload bytes, merge math, and recovery lifecycle
  do not change.
- Alternatives: a background publication worker could overlap more work but
  would add cross-thread snapshot lifetime, exception delivery, shutdown, and
  authority-ordering state. Removing consumer validation would widen the first
  attempt and alter the committed-reader failure boundary. Both are deferred
  until this smaller intervention is measured.
- Owners and impact: Spec `OPT-04` and new row `OPT-04A`; production paths
  `fs_diloco/storage/tensor_codec.py` and `fs_diloco/runtime/learner.py`; existing
  test owners `tests/test_tensor_codec.py` and
  `tests/runtime/test_learner_control.py`; formal scenario `normal adamw` only.
  Baseline evidence remains the immutable comparison source but cannot validate
  the new implementation.
- Validation: run Ruff and those two existing test owners on allocation
  `3283678.opbs`, assert an empty AdamW-config diff from `6fa11710`, establish a
  clean detached candidate, pass Experiment 05 preflight, and run one formal
  attempt. Expected effect is less CPU/filesystem work before quorum visibility
  and one fewer device-sized copy per cycle. Remaining risk is that the saved
  latency is small relative to training or run variance; the formal comparison
  will decide adoption.

## 2026-09-03T01:58:00+09:00 — Attempt 01 affected validation passed

- Implemented only the recorded publication-path adjustment in
  `fs_diloco/storage/tensor_codec.py` and `fs_diloco/runtime/learner.py`.
- On `mg0046` in allocation `3283678.opbs`, Ruff format/check passed, the existing
  `tests/test_tensor_codec.py` and `tests/runtime/test_learner_control.py` owners
  passed all 35 tests in `2.99` seconds, and `git diff --check` passed.
- The complete AdamW configuration has an empty diff from baseline candidate
  `6fa11710`. Evidence: `validation/interactive-03.log`.

The first commit command continued after `git diff --cached --check` identified
trailing spaces in two generated module-list lines. Commit `a123103` is therefore
not an accepted candidate. The log-only correction is recorded in `failures.md`;
the successor commit must pass the gate before candidate selection.

## 2026-09-03T02:00:05+09:00 — Attempt 01 candidate accepted (`4af7b08`)

- Corrected successor `4af7b08` passed `git diff --check`; its detached checkout
  is clean and has no symbolic branch.
- The candidate has an empty diff from baseline `6fa11710` for the complete
  `experiment_adamw.yaml` configuration.
- The detached executable preflight passed all 13 checks without creating formal
  artifacts or submitting PBS work. Evidence:
  `preflight/candidate-4af7b08-validation.json`.
- Baseline formal evidence remains applicable only as the fixed comparison. The
  publication implementation, affected tests, and authoritative OPT-04 contract
  changed, so attempt 01 requires a new normal-AdamW formal run.

## 2026-09-03T02:01:25+09:00 — Attempt 01 submitted (`4af7b08`)

- Records commit `R` is `cd367552`.
- Submitted the exact detached-candidate `submit.sh normal adamw` command once as
  PBS job `3283697.opbs`, requesting nine `debug-g` nodes for `00:25:00`.
- Run ID: `experiment05_e1_adamw_normal_20260903_020121`.
- Intended evidence: `formal/20260903_020121_e1_adamw_normal.json`.
- The job initially queued while the task's one-node interactive validation
  allocation still occupied shared GPU capacity. That allocation was closed
  normally at `02:01:37+09:00`; attempt 01 remains queued and unchanged.

## 2026-09-03T02:29:17+09:00 — Attempt 01 startup-delay adjustment

- Trigger: workflow Section 6 category 2, implementation and formal-runtime
  evidence showing the current startup retry cannot satisfy OPT-04's required
  delay behavior.
- Review scope: CodeGraph was used first for `LearnerLoop.__init__`,
  `_load_global_into_model`, `_retry_missing_artifact`,
  `run_registered_learner`, normal global cleanup, Terminal resolution, and their
  callers/test owners. Direct evidence is rank-5 log
  `logs/experiment05/4af7b08af727/experiment05_e1_adamw_normal_20260903_020121/rank_005_learner_bootstrap.log`,
  rank receipts under the adjacent `harness/actors/rank_005/` directory, the run
  authority database, and immutable failure artifact
  `formal/20260903_020121_e1_adamw_normal.json`.
- Failure: rank 5 registered and observed genesis before constructing the compiled
  model. Ordinary two-version cleanup removed that artifact while construction
  was still in progress. `_retry_missing_artifact` then retried the permanently
  obsolete genesis path for 180 seconds instead of reading the current pointer,
  and the Learner exited 1. The remaining ranks reached G=25, but stream 5 could
  not acknowledge Terminal; because every coallocated actor shares PBS job
  `3283697.opbs`, scheduler evidence could not classify only that actor terminal.
  The wrapper timeout ended the job after `00:23:38`, exit 1, with authority still
  `draining`. The formal artifact is INVALID and has no metrics.
- Old contract: the observation taken before compiled-model construction supplies
  the initial global path; missing-file recovery retries that exact path until the
  fixed recovery deadline, even if authority advances and cleanup removes it.
- New contract: the early observation remains only a cheap startup gate. After
  model and parameter-index construction, read the current global and attempt to
  load it. On every startup `FileNotFoundError`, fresh-read the current pointer
  before the next bounded retry. The successfully loaded version becomes
  `base_version`; a version beyond K errors, and the existing first run-loop query
  rechecks phase and owner before training or writes. The SQL schema, two-version
  retention, recovery deadline, stable states, optimizer/data initialization,
  and non-startup adoption paths remain unchanged.
- Alternatives: retaining genesis or a larger fixed number of global versions
  overfits bootstrap and does not cover delayed replacements observing later
  versions; retaining every version until all possible delays end adds storage
  without fixing stale-pointer ownership. Retrying the same path is disproven by
  this run. Fresh authority reread is the single source of truth and needs no new
  persistent state.
- Owners and impact: Spec `OPT-04`, new requirement `OPT-04B`,
  `fs_diloco/runtime/learner.py`, existing owner
  `tests/runtime/test_learner_control.py`, and the normal-AdamW formal scenario.
  Baseline evidence is unaffected. Candidate `4af7b08` evidence remains immutable
  invalid and does not count toward the 15-attempt ceiling; the performance
  intervention still needs its first valid execution.
- Validation: add one deterministic missing-observed-path/current-pointer test,
  rerun the Learner-control owner and Ruff on a compute allocation, retain the
  exact config lock, establish a clean detached successor candidate, pass the
  13-check preflight, and rerun attempt 01. Expected effect is bounded recovery
  from compilation/startup delay without changing a normal fast startup. Risk is
  limited to an additional current-pointer read after model construction and on
  actual startup absence.

## 2026-09-03T02:33:10+09:00 — Attempt 01 startup repair validated

- On `mg0004` in allocation `3283741.opbs`, the immutable failure artifact read
  back as INVALID and the production metric reader rejected its non-finalized
  authority exactly as expected. Evidence: `formal/readback-attempt01-invalid.log`.
- Implemented a fresh current-global read after model/index construction and on
  every startup missing-path retry. The successfully loaded version now owns
  `base_version`; the existing run-loop query still fences phase and ownership
  before training.
- Added one deterministic regression in the existing Learner-control owner that
  makes the first observed path permanently missing, advances authority to G=2,
  and proves the next retry loads G=2 instead of repeating genesis.
- Ruff passed, all 23 Learner-control tests passed in `4.77` seconds,
  `git diff --check` passed, and the complete AdamW config remains identical to
  baseline `6fa11710`. Evidence: `validation/interactive-04.log`.

## 2026-09-03T02:34:42+09:00 — Attempt 01 replacement accepted (`3bf5614`)

- Candidate `3bf5614` contains the original publication optimization, the
  completed OPT-04B startup adjustment, and its deterministic regression.
- The detached checkout is clean, has no symbolic branch, and has an empty AdamW
  config diff from baseline `6fa11710`.
- All 13 executable preflight checks passed without formal side effects. Evidence:
  `preflight/candidate-3bf5614-validation.json`.
- Interactive allocation `3283741.opbs` ended normally after `00:03:52`, exit 0,
  with no abnormal node. Candidate `4af7b08` must not be resubmitted; the repaired
  candidate needs one replacement formal run before attempt 01 can be counted.

## 2026-09-03T02:36:03+09:00 — Attempt 01 replacement submitted (`3bf5614`)

- Records commit `R` is `e06a499f`.
- Submitted the exact detached-candidate `submit.sh normal adamw` command once as
  PBS job `3283753.opbs`, requesting nine `debug-g` nodes for `00:25:00`.
- Run ID: `experiment05_e1_adamw_normal_20260903_023558`.
- Intended evidence: `formal/20260903_023558_e1_adamw_normal.json`.
- PBS began the allocation at `02:36:00+09:00` on nine nodes, including `mg0010`,
  the host whose delayed model construction exposed the invalid prior run.

## 2026-09-03T03:01:09+09:00 — Attempt 01 non-startup loader correction

- Trigger: workflow Section 6 category 2, implementation and formal-runtime
  evidence showing that the completed startup adjustment accidentally removed an
  unchanged non-startup behavior required by OPT-04B.
- Review scope: CodeGraph was used first for `LearnerLoop`,
  `_load_global_into_model`, `_load_latest_startup_global`, `_direct_replace`,
  their callers, and the existing Learner-control test owner. The current source,
  baseline-to-candidate diff, all eight Learner bootstrap logs under
  `logs/experiment05/3bf561410922/experiment05_e1_adamw_normal_20260903_023558/`,
  Syncer diagnostics, PBS job `3283753.opbs`, and immutable artifact
  `formal/20260903_023558_e1_adamw_normal.json` provide the direct evidence.
- Failure: the startup repair replaced `_load_global_into_model` with
  `_load_latest_startup_global` instead of retaining both helpers. Each Learner
  started successfully, but every rank eventually observed a normal newer global
  and `_direct_replace` called the missing helper. Four ranks initially allowed
  quorum progress; after all eight failed with `AttributeError`, the Syncer could
  not advance beyond G=9. The wrapper timed out after `00:23:37`, exit 1, with no
  abnormal nodes. The artifact is INVALID with null metrics and does not count.
- Old contract: OPT-04B states that the startup-only current-pointer reread does
  not change non-startup adoption, but it does not explicitly name the bounded
  direct-replacement loader. The implementation therefore failed to preserve
  that existing behavior.
- Complete current contract: startup rereads authority after model/index setup
  and after each temporary missing path. Later direct replacements use the fresh
  already-classified observation and retain bounded missing-file retries against
  that committed path. Both paths share the same recovery deadline and artifact
  validator; neither changes retention, ownership fences, phases, or config.
- Alternatives: making direct replacement call the startup helper would perform
  an unrelated authority reread after classification and could load a different
  version than the classified action. Inlining the retry duplicates the existing
  boundary. Restoring the focused helper is the simplest consistent design.
- Owners and impact: Spec and requirement `OPT-04B`,
  `fs_diloco/runtime/learner.py`, existing owner
  `tests/runtime/test_learner_control.py`, and the normal-AdamW formal scenario.
  Baseline and attempt-01 publication behavior are unaffected; prior invalid
  artifacts remain immutable and inapplicable to scoring.
- Validation: add a deterministic non-startup temporary-absence regression,
  rerun only the Learner-control owner and Ruff on a compute allocation, retain
  the exact config lock, establish a clean detached successor, pass the 13-check
  preflight, and repeat attempt 01. Expected performance effect is neutral; the
  correction restores reachability of the already designed direct-replacement
  path. Residual risk is limited to another call path missing from the focused
  owner, addressed by the formal normal scenario.

## 2026-09-03T03:05:35+09:00 — Attempt 01 direct loader restored and validated

- On `mg0009` in interactive allocation `3283772.opbs`, the second immutable
  failure artifact read back as INVALID and the production metric reader rejected
  its non-finalized authority exactly as expected. Evidence:
  `formal/readback-attempt01-retry-invalid.log`.
- Restored the bounded non-startup loader as a separate helper, leaving the
  startup current-pointer reread intact. Added a deterministic regression proving
  one temporary absence retries the same freshly observed committed path.
- Ruff format and checks passed, all 24 Learner-control tests passed in `5.02`
  seconds, `git diff --check` passed, and the complete AdamW config remains
  identical to baseline `6fa11710`. Evidence:
  `validation/interactive-05.log`.

## 2026-09-03T03:08:25+09:00 — Attempt 01 corrected replacement accepted (`808f5c9`)

- Candidate `808f5c9` contains the attempt-01 publication optimization, both
  bounded global-loading paths, the completed OPT-04B correction record, and both
  focused recovery regressions.
- The detached checkout is clean, has no symbolic branch, and has an empty AdamW
  config diff from baseline `6fa11710`.
- All 13 executable preflight checks passed without formal side effects. Evidence:
  `preflight/candidate-808f5c9-validation.json`.
- Interactive allocation `3283772.opbs` ended normally after `00:04:46`, exit 0,
  with no abnormal node. Candidates `4af7b08` and `3bf5614` remain invalid and
  must not be resubmitted; candidate `808f5c9` requires the first valid attempt-01
  formal execution.

## 2026-09-03T03:09:52+09:00 — Attempt 01 corrected replacement submitted (`808f5c9`)

- Records commit `R` is `066940f`.
- Submitted the exact detached-candidate `submit.sh normal adamw` command once as
  PBS job `3283775.opbs`, requesting nine `debug-g` nodes for `00:25:00`.
- Run ID: `experiment05_e1_adamw_normal_20260903_030944`.
- Intended evidence: `formal/20260903_030944_e1_adamw_normal.json`.
- PBS began the allocation at `03:09:46+09:00` on nine nodes.

## 2026-09-03T03:21:33+09:00 — Attempt 01 execution excluded by start schedule

- Candidate `808f5c9`, job `3283775.opbs`, and every actor completed normally;
  authority finalized at G=25 and all product gates passed. PBS ended after
  `00:10:48`, exit 0, with no abnormal nodes.
- Rank 3 on `mg0037` launched its Learner child `25.430` seconds after the barrier
  origin while the other seven launched between `1.823` and `5.202` seconds.
  This exceeded the normal scenario's `5.0`-second late tolerance plus `2.0`
  seconds of configured clock skew and also exceeded the simultaneous-dispersion
  bound. Formal status is therefore FAIL and validity is false.
- Diagnostic-only metrics are validation loss `3.068465378284454` and training
  time `613.5129899978638` seconds. Both are numerically below baseline, but the
  invalid run is excluded from comparison and does not count toward the 15 valid
  attempts.
- The candidate, resolved workload, product behavior, and measurement readers did
  not fail. Preserve this immutable evidence, read it through production readers,
  and repeat the unchanged accepted candidate once for its first valid execution.

## 2026-09-03T03:23:22+09:00 — Schedule-invalid execution read back

- On `mg0009` in allocation `3283776.opbs`, `read_immutable_json` verified the
  create-only evidence, `read_finalized_metrics` reproduced the authority time,
  and `summarize_run` confirmed finalized G=25 with eight terminal Learners.
- The reader reproduced status FAIL, product pass, validation loss
  `3.068465378284454`, training time `613.5129899978638`, and both false schedule
  conditions. Evidence: `formal/readback-attempt01-schedule-invalid.log`.
- Allocation `3283776.opbs` ended after `00:00:56`, exit 0, with no abnormal node.
  No candidate input changed, so affected tests and preflight remain applicable;
  the next formal reruns the same accepted candidate solely because the prior
  execution was invalid.

## 2026-09-03T03:24:34+09:00 — Attempt 01 schedule replacement submitted (`808f5c9`)

- Records commit `R` is `50a42b4`.
- Submitted unchanged detached candidate `808f5c9` with the exact
  `submit.sh normal adamw` command once as PBS job `3283777.opbs`, requesting nine
  `debug-g` nodes for `00:25:00`.
- Run ID: `experiment05_e1_adamw_normal_20260903_032430`.
- Intended evidence: `formal/20260903_032430_e1_adamw_normal.json`.
- PBS began the allocation at `03:24:32+09:00` on nine nodes.

## 2026-09-03T03:35:46+09:00 — Normal-start prerequisite adjustment

- Trigger: workflow Section 6 category 2. Two completed formal runs from the same
  accepted candidate provide implementation evidence that the harness cannot
  reliably satisfy its existing normal-start contract when a read-only authority
  prerequisite occurs after the shared scenario origin.
- Review scope: CodeGraph was used first for `rank_wrapper._barrier`,
  `_bootstrap_request`, `_run_learner_rank`, `_start_actor`, `main`, and formal
  `schedule_conditions`, including their call paths and static-validation owner.
  Direct evidence is the barrier, actor-start receipts, and immutable formal files
  for runs `20260903_030944` and `20260903_032430`, plus jobs `3283775.opbs` and
  `3283777.opbs`.
- Observed cost: both allocations included `mg0037`. Its Learner rank reached the
  barrier normally, then spent about 21 seconds in the post-origin
  `_bootstrap_request` authority lookup. Its actor start was respectively
  `25.430` and `25.077` seconds after origin, while the other ranks started within
  the intended window. Both runs finalized, passed every product gate, and failed
  only `learner_start_schedule_observed` and
  `simultaneous_start_dispersion_bounded`. The second diagnostic-only metrics are
  loss `3.0683497381210327` and time `616.970231294632`; they remain excluded.
- Old contract and implementation: the barrier defines the schedule origin, then
  each Learner sleeps to its scenario offset, reads its immutable bootstrap
  request through shared authority, and only then spawns the actor. Thus unrelated
  filesystem/authority latency is incorrectly measured as scenario staggering.
- Complete new contract: each Learner rank reads and validates its submitted
  bootstrap request before entering the nine-rank barrier. The barrier therefore
  absorbs prerequisite dispersion and establishes origin only after all ranks are
  launch-ready. After origin, a Learner performs only its configured scenario
  delay and direct child spawn before its start receipt. Request identity, rank
  ownership, intentional stagger offsets, five-second late tolerance, clock-skew
  allowance, validity gates, timeout, and evidence remain unchanged. Run creation
  still precedes MPI, so prerequisite latency remains part of formal training
  time rather than disappearing from the performance metric.
- Alternatives: increasing the tolerance would weaken measurement validity and
  accept unintended six-Learner early cycles; hard-coding `mg0037` exclusion
  overfits transient infrastructure and contaminates scheduler policy; another
  unchanged rerun is disproven by the exact repeat. Moving the immutable read
  before synchronization is the direct ordering correction.
- Owners and impact: Spec `OPT-05`, new requirement `OPT-05A`,
  `do_experiments/full_protocol/experiment05/rank_wrapper.py`, its existing
  self-checking static validator, normal-AdamW preflight, and the next formal
  scenario. Production protocol/config and baseline metrics are unchanged. Both
  invalid runs remain immutable and do not count.
- Validation: update the harness ordering, run Python syntax/docs and the complete
  Experiment 05 static validator on a compute allocation, retain the exact config
  lock, establish a clean detached candidate, pass all 13 preflight checks, and
  rerun only normal AdamW. Repository policy has no pytest owner for this harness
  path. The formal start receipts are the observable regression gate. Residual
  risk is a prerequisite failure before barrier; it already fails the bounded
  wrapper and formal execution without publishing a false schedule.

## 2026-09-03T03:39:13+09:00 — Pre-barrier prerequisite correction validated

- On `mg0003` in allocation `3283784.opbs`, the repeated invalid artifact passed
  immutable, finalized-metric, and run-summary readback. Evidence:
  `formal/readback-attempt01-schedule-invalid-02.log`.
- The wrapper now reads each Learner rank's immutable bootstrap request before the
  barrier and passes that identity directly into its scheduled launch path. No
  authority or filesystem read remains between the configured delay and spawn.
- Ruff format/check, Python compilation, all 11 complete Experiment 05 static
  checks, `git diff --check`, and the baseline-config lock passed. Evidence:
  `validation/interactive-06.log`. No pytest was run because repository policy
  assigns no pytest owner to the Experiment 05 harness.

## 2026-09-03T03:40:47+09:00 — Schedule-corrected replacement accepted (`94128fe`)

- Candidate `94128fe` contains the original attempt-01 production optimization,
  both global-loader repairs, and the completed pre-barrier harness adjustment.
- The detached checkout is clean, has no symbolic branch, and has an empty AdamW
  config diff from baseline `6fa11710`.
- All 13 executable preflight checks passed without formal side effects. Evidence:
  `preflight/candidate-94128fe-validation.json`.
- Interactive allocation `3283784.opbs` ended normally after `00:03:11`, exit 0,
  with no abnormal node. Candidate `808f5c9` must not be rerun; candidate
  `94128fe` requires a fresh normal formal schedule and metric comparison.

## 2026-09-03T03:41:58+09:00 — Schedule-corrected attempt 01 submitted (`94128fe`)

- Records commit `R` is `9afc66e`.
- Submitted the exact detached-candidate `submit.sh normal adamw` command once as
  PBS job `3283789.opbs`, requesting nine `debug-g` nodes for `00:25:00`.
- Run ID: `experiment05_e1_adamw_normal_20260903_034149`.
- Intended evidence: `formal/20260903_034149_e1_adamw_normal.json`.
- PBS began the allocation at `03:41:52+09:00` on nine nodes, including `mg0037`
  as an intentional regression of the observed delayed prerequisite path.

## 2026-09-03T03:56:30+09:00 — Attempt 01 valid and unsuccessful

- Production readback on `mg0003` verified immutable status PASS, every validity
  condition, product pass, finalized G=25, eight terminal Learners, and the exact
  authority metric tuple. Evidence: `formal/readback-attempt01-valid.log`.
- Baseline: loss `3.0685916471481325`, time `623.1617541313171` seconds. Attempt
  01: loss `3.070099153518677`, time `668.901082277298` seconds.
- Loss ratio is `1.0004912697888444`; time ratio and comparison score are
  `1.0733988051139967`. Loss increased by `0.0015075063705443092` and time by
  `45.739328145980835` seconds. The strict score is not below one, so attempt 01
  is valid, counted as the first optimization attempt, and rejected.
- The schedule correction itself passed its formal gate: all eight actor starts
  were within `0.206` seconds of the shared origin, including `mg0037`. The
  `48.975` seconds from run creation to origin remain in formal training time as
  required.

## 2026-09-03T03:56:30+09:00 — Attempt 02 post-publication overlap adjustment

- Trigger: workflow Section 6 category 3, a performance improvement found from
  the valid attempt-01 timing and current Learner state-machine review.
- Review scope: CodeGraph and direct source review covered
  `LearnerLoop._publish_update`, `_run_published_continuing`,
  `_prepare_prediction`, `_adopt_successor`, `_final_wait`, config validation,
  their callers, and `tests/runtime/test_learner_control.py`. Formal attempt-01
  Syncer and Learner cycle diagnostics provide the measured hot-path evidence.
- Opportunity: after every non-final local publication, `_publish_update`
  unconditionally sleeps `post_publish_latest_wait_seconds=2.0` without training,
  I/O, or authority work. The configured AdamW strategy is
  `rebase_post_publish_delta`, whose next state already performs useful short
  training intervals and carries that post-publication delta into the direct
  successor. The idle occurs on 24 adoptable outer cycles, a 48-second analytical
  upper bound that closely matches attempt 01's `45.739`-second deficit.
- Old contract: every strategy performs one fixed idle after publication, then
  one current-global read, before either terminal waiting or state 3. Adapter
  strategies cannot overlap useful training with Syncer selection, update reads,
  tensor movement, merge, outer optimization, and global publication during that
  interval.
- Complete new contract: on non-final bases, rebase enters
  `PUBLISHED_CONTINUING` immediately and trains for the existing configured short
  interval before its next authority poll. Prediction immediately performs its
  required fresh observation and prediction setup, then enters those intervals.
  Replace retains the fixed idle/read behavior. Every strategy retains the fixed
  idle and terminal query after publishing base `K-1`, because no speculative
  work can be adopted beyond K. Poll intervals, exact published/predicted anchors,
  adapter math, current/direct/jump/complete classification, authority fences,
  error propagation, cleanup, configuration values, and final wait are unchanged.
- Alternatives: changing the locked wait value is forbidden by the baseline
  config lock. Training during the same two-second wall window would improve
  quality but not remove the time deficit. Removing consumer finiteness scans is
  compatible with the fault model but offers a smaller measured opportunity and
  remains deferred unless this attempt fails. Immediate existing state-3 work is
  the simplest compute/communication/I/O overlap.
- Owners and impact: Spec `OPT-04`, new requirement `OPT-04C`,
  `fs_diloco/runtime/learner.py`, the `LearnerSection` field contract in
  `fs_diloco/core/config.py`, existing owner
  `tests/runtime/test_learner_control.py`, and normal AdamW only. Baseline and
  attempt-01 evidence remain applicable to their candidates; the next formal
  requires a fresh candidate and readback.
- Expected effect: remove up to 48 seconds of non-final critical-path idle and
  execute additional useful post-publication steps before successor adoption,
  improving both time and loss without weakening workload or recovery. Validate
  replace/final wait retention and rebase immediate transition in the existing
  owner, run Ruff and config lock on compute, pass clean preflight, then rerun
  normal AdamW. Residual risk is that extra carried steps alter the optimization
  trajectory; the strict loss comparison and product gates bound that risk.

## 2026-09-03T04:02:34+09:00 — Attempt 02 affected validation passed

- The implementation removes the fixed wait and redundant immediate authority
  read only for non-final rebase publication. Prediction retains its required
  fresh observation but performs it immediately; replace and final publication
  retain the configured wait and subsequent classified observation.
- The detail event remains post-commit. `post_publish_wait` is recorded only when
  a real fixed wait follows, so diagnostics do not report a zero-duration idle
  state for adapter overlap.
- On `mg0003` in allocation `3283798.opbs`, Ruff format/check and all 27 tests in
  `tests/runtime/test_learner_control.py` passed. The tests cover non-final
  replace, rebase, prediction, and final rebase ordering. `git diff --check` and
  the exact config-lock comparison against `6fa11710` passed. Evidence:
  `validation/interactive-07.log`.
- This closes affected local validation only. A candidate commit, clean detached
  13-check preflight, records-only submission gate, and normal AdamW formal
  comparison remain required.

## 2026-09-03T04:05:05+09:00 — Attempt 02 candidate accepted (`a84fa73`)

- Candidate `a84fa737186c9755501675e391909291cfd47c64` contains the complete
  recorded overlap adjustment, implementation, and affected test changes.
- The dedicated checkout is clean and detached at that exact commit, and its
  AdamW config has an empty diff from baseline `6fa11710`.
- All 13 executable preflight checks passed without formal output or submission.
  Evidence: `preflight/candidate-a84fa73-validation.json`.
- Interactive allocation `3283798.opbs` ended normally after `00:09:11`, exit 0,
  with no abnormal node. The next required action is one exact normal AdamW
  formal submission followed by production readback and strict comparison.

## 2026-09-03T04:06:34+09:00 — Attempt 02 submitted (`a84fa73`)

- Records commit `R` is `c6226d3`.
- Submitted the exact detached-candidate `submit.sh normal adamw` command once as
  PBS job `3283824.opbs`, requesting nine `debug-g` nodes for `00:25:00`.
- Run ID: `experiment05_e1_adamw_normal_20260903_040629`.
- Intended evidence: `formal/20260903_040629_e1_adamw_normal.json`.
- PBS began at `04:06:31+09:00` on nodes `mg0003` through `mg0010` plus `mg0015`.

## 2026-09-03T04:24:42+09:00 — Attempt 02 valid and unsuccessful

- Production readback on `mg0003` verified immutable status PASS, every validity
  condition, product pass, finalized G=25, eight terminal Learners, and the exact
  authority metric tuple. Evidence: `formal/readback-attempt02.log`.
- Attempt 02 loss is `3.080410051345825` and training time is
  `655.9083378314972` seconds. Against the locked baseline, the loss ratio is
  `1.0038514098833178`, time ratio and score are `1.0525490909592623`, loss delta
  is `0.011818404197692534`, and time delta is `32.746583700180054` seconds.
  The second valid attempt is rejected.
- Compared with valid attempt 01, first-actor-to-finalization time fell from
  `639.908` to `626.901` seconds, but the extra carried post-publication steps
  increased the final validation loss materially. The intervention therefore
  does not remain in the current design.
- PBS job `3283824.opbs` ended after `00:11:34`, exit 0, with no abnormal nodes.

## 2026-09-03T04:24:42+09:00 — Attempt 03 trusted-reader and bootstrap adjustment

- Trigger: workflow Section 6 category 3, based on the valid attempt-02 result
  and a new CodeGraph/direct review of `tensor_codec`, outer-state validation,
  Syncer merge loading, Learner global loading, and Experiment 05 rank startup.
- Measured evidence: attempt 02 spent `29.007` seconds from authority creation to
  first actor start versus baseline `1.579`. Eight pre-barrier Learner ranks each
  independently construct a runtime reader and query SQLite; their arrivals span
  `1.975` to `28.851` seconds. The sole tail moved from `mg0037` rank 5 in attempt
  01 to `mg0010` rank 7 in attempt 02, so the cost is not host-specific. Attempt
  02 also read 171 selected 62-million-element local vectors and spent `37.298`
  seconds in the 25 measured merge windows. Every local, global, and outer-state
  producer already performs a full finiteness check before deterministic
  serialization and create-only publication.
- Old contract: all eight Learner wrappers independently reopen runtime authority
  before the barrier. Consumers then repeat full-value finiteness scans on every
  immutable local update, global weight set, and outer moment, even though the
  current trusted producer checked the exact values before authority exposure.
  Attempt 02 also adds post-publication optimizer work that valid evidence shows
  harms the quality metric.
- Complete new contract: rank eight reads and validates all eight submitted
  bootstrap slots once and publishes one immutable manifest. Each Learner rank
  validates its own run, PBS, stream, and request identity from that manifest
  before joining the barrier. Missing, malformed, or inconsistent evidence fails
  within the existing wrapper deadline. Tensor readers retain canonical path,
  immutable-file, tensor-name, dtype, shape, size, and outer-version validation,
  but only trusted producers scan every value for finiteness. Producer failures,
  temporary missing files, retry bounds, SQLite publication ordering, and
  create-only semantics are unchanged. The accepted fixed post-publication wait
  and classified read are restored for every adoption strategy.
- Rationale and alternatives: merely centralizing bootstrap removes about 27
  seconds but attempt 02 remains `5.318` seconds slower after first actor start.
  Merely removing reader scans cannot recover the startup tail. Combining the two
  independent redundant-read removals addresses both observed deficits without
  changing tensors, workload, configuration, optimizer math, or recovery. Async
  publication would add lifecycle and failure ownership not justified while
  these synchronous duplicate scans remain. Post-publication overlap is retired
  rather than retained as a compatibility mode because its valid loss result was
  worse by `0.0118184`.
- Owners and impact: current Spec `OPT-04` and `OPT-05`, superseded `OPT-04C`, new
  `OPT-04D` and `OPT-05B`, `fs_diloco/storage/tensor_codec.py`,
  `fs_diloco/modeling/outer_optim.py`, `fs_diloco/runtime/learner.py`,
  `do_experiments/full_protocol/experiment05/rank_wrapper.py`, existing tests
  `tests/test_tensor_codec.py`, `tests/runtime/test_syncer_fault_boundary.py`, and
  the Experiment 05 static validator. Baseline and prior attempt metrics remain
  comparison evidence; attempt 03 requires a new candidate and normal AdamW run.
- Expected effect: remove the approximately 27-second pre-barrier tail and the
  duplicate O(parameter-count) scans from both Learner and Syncer critical paths,
  while restoring the lower-loss publication schedule. Exact improvement remains
  to be measured. Residual risk is that an out-of-contract process or storage
  mutation can inject nonfinite values after publication; malicious tampering is
  explicitly outside the supported fault model, while structural and temporary
  storage failures remain detected.

## 2026-09-03T04:33:13+09:00 — Attempt 03 affected validation passed

- Producer-side local, global, and outer-state finiteness checks remain. Trusted
  readers now validate immutable path, names, dtype, shapes, sizes, and outer
  version without an O(parameter-count) value rescan. The existing tests explicitly
  cover both halves of that boundary.
- Rank eight now uses one production query to validate the complete submitted
  bootstrap set and publishes a create-only manifest. Every Learner wrapper
  validates its own manifest entry before the barrier, and formal evidence maps
  the manifest to all eight direct actor commands and pre-barrier receipts.
- The failed attempt-02 overlap was removed rather than retained behind a mode;
  Learner code, its field contract, and its existing behavioral test are byte-for-
  byte identical to accepted candidate `94128fe`.
- On `mg0003` in allocation `3283841.opbs`, Ruff passed; all 53 tests in the
  tensor-codec, outer-optimizer, Syncer fault-boundary, and Learner-control owners
  passed; all 11 Experiment 05 static checks passed; `git diff --check` and the
  baseline-config lock passed. Evidence: `validation/interactive-08.log`.
- Clean detached candidate preflight and a fresh normal AdamW formal comparison
  remain required.

## 2026-09-03T04:34:51+09:00 — Attempt 03 candidate accepted (`105dc4b`)

- Candidate `105dc4bcc07500bf49edc909aa4ea6016160e476` contains the complete
  current adjustment, implementation, test, and evidence-oracle changes.
- The dedicated checkout is clean and detached at that exact commit, and its
  AdamW config has an empty diff from baseline `6fa11710`.
- All 13 executable preflight checks passed without formal output or submission.
  Evidence: `preflight/candidate-105dc4b-validation.json`.
- Interactive allocation `3283841.opbs` ended normally after `00:15:02`, exit 0,
  with no abnormal node. The next required action is one exact normal AdamW
  formal submission followed by production readback and strict comparison.

## 2026-09-03T04:36:14+09:00 — Attempt 03 submitted (`105dc4b`)

- Records commit `R` is `3e503ea`.
- Submitted the exact detached-candidate `submit.sh normal adamw` command once as
  PBS job `3283862.opbs`, requesting nine `debug-g` nodes for `00:25:00`.
- Run ID: `experiment05_e1_adamw_normal_20260903_043610`.
- Intended evidence: `formal/20260903_043610_e1_adamw_normal.json`.
- PBS began at `04:36:11+09:00` on nine distinct nodes with the candidate checkout
  unchanged and detached.

## 2026-09-03T04:50:17+09:00 — Attempt 03 valid and unsuccessful

- Production readback on `mg0003` verified immutable status PASS, every validity
  condition including the bootstrap-manifest gate, product pass, finalized G=25,
  eight terminal Learners, and the exact authority metric tuple. Evidence:
  `formal/readback-attempt03.log`.
- Attempt 03 loss is `3.069300036430359` and training time is
  `625.6419010162354` seconds. Against the locked baseline, the loss ratio is
  `1.0002308515969809`, time ratio and score are `1.003979940791417`, loss delta
  is `0.0007083892822263849`, and time delta is `2.480146884918213` seconds. The
  third valid attempt is rejected.
- The trusted-reader intervention passed its formal fault and product boundaries.
  From first actor start to finalization, attempt 03 took `614.968` seconds versus
  baseline `621.583`, but its rank-eight manifest producer delayed the first actor
  until `10.674` seconds after authority creation versus baseline `1.579`.
- PBS job `3283862.opbs` ended after `00:11:04`, exit 0, with no abnormal nodes.

## 2026-09-03T04:50:17+09:00 — Attempt 04 allocation-owned bootstrap adjustment

- Trigger: workflow Section 6 category 3, based on valid attempt-03 timing and a
  CodeGraph/direct review of the allocation initializer, rank wrapper, manifest
  oracle, and immutable evidence path.
- Measured evidence: attempt 03 created authority at `1788377809.715`, but rank
  eight did not publish its reconstructed bootstrap manifest until
  `1788377820.084`, a `10.368`-second timed delay. The manifest-to-origin interval
  was only `0.290` seconds. First-actor-to-finalization was already `6.615`
  seconds faster than baseline, so this redundant pre-origin setup explains more
  than the remaining `2.480`-second training-time deficit.
- Old contract: the allocation runner creates all eight request UUIDs and advances
  them through `submitted`, discards its exact in-memory mapping, then starts MPI.
  Rank eight reopens the complete runtime configuration and SQLite authority,
  rereads those same slots, and publishes the manifest while training time is
  already running.
- Complete new contract: the allocation runner retains the exact request IDs it
  creates, publishes their one create-only allocation-owned manifest only after
  all eight `submitted` transitions succeed and before MPI, and identifies the
  allocation owner and host. Every wrapper reads and structurally validates that
  immutable manifest; each Learner selects only its own stream entry before the
  origin barrier. Wrappers never reconstruct bootstrap authorization from
  authority. Missing, malformed, wrong-run, wrong-job, duplicate, or noncanonical
  request evidence remains a bounded hard failure. Formal evidence still maps all
  eight requests to direct actor commands and proves manifest publication precedes
  every barrier arrival.
- Rationale and alternatives: retaining rank eight as a validating query preserves
  no extra supported-fault protection because the same allocation-owned operation
  has just committed the transitions or failed before MPI. An extra post-publish
  authority check would recreate the measured critical-path cost. Async actor
  publication remains unjustified while this earlier owner can publish the exact
  data synchronously without new lifecycle or failure ownership.
- Owners and impact: current Spec `OPT-05`, superseded `OPT-05B`, new `OPT-05C`,
  `do_experiments/full_protocol/experiment05/allocation_runner.py`,
  `rank_wrapper.py`, `evidence.py`, and the Experiment 05 static validator. The
  locked configuration, workload, optimizer math, accepted reader optimization,
  and prior comparison evidence remain unchanged. Attempt 04 requires affected
  static validation, a clean candidate preflight, and a fresh normal AdamW run.
- Expected effect: remove approximately `10.368` seconds from formal training time
  without changing model tensors or training order. Final loss remains subject to
  observed nondeterminism; strict improvement in both metrics must still be shown
  by formal readback.

## 2026-09-03T04:55:09+09:00 — Attempt 04 affected validation passed

- The allocation runner now publishes the exact submitted-request mapping before
  MPI from the same process and request values that performed initialization.
  Rank wrappers validate the immutable allocation owner, run, job, stream set,
  UUID canonicality, and uniqueness without runtime or SQLite setup.
- The evidence oracle still proves create-only manifest ownership, publication
  before every barrier arrival, and exact request, stream, and parent-job mapping
  in each direct Learner command. Its in-memory checks now also exercise one real
  rank-wrapper manifest consumption.
- On `mg0003` in allocation `3283878.opbs`, Ruff passed for all four affected
  harness modules; all 11 Experiment 05 static checks, `git diff --check`, and the
  baseline-config lock passed. Evidence: `validation/interactive-09.log`.
- No production module or pytest behavior owner changed. A clean detached
  candidate preflight and fresh normal AdamW formal comparison remain required.

## 2026-09-03T04:57:16+09:00 — Attempt 04 candidate accepted (`1db8cff`)

- Candidate `1db8cff7298f90d97f543cff9d98ba74bd670eea` contains the complete
  allocation-owned manifest adjustment, consumer validation, evidence oracle,
  and persistent design records.
- The dedicated checkout is clean and detached at that exact commit, and its
  AdamW config has an empty diff from baseline `6fa11710`.
- All 13 executable preflight checks passed without formal output or submission.
  Evidence: `preflight/candidate-1db8cff-validation.json`.
- Interactive allocation `3283878.opbs` ended normally after `00:08:53`, exit 0,
  with no abnormal node. The next required action is one exact normal AdamW
  formal submission followed by production readback and strict comparison.

## 2026-09-03T04:58:36+09:00 — Attempt 04 submitted (`1db8cff`)

- Records commit `R` is `e1ae22c`.
- Submitted the exact detached-candidate `submit.sh normal adamw` command once as
  PBS job `3283887.opbs`, requesting nine `debug-g` nodes for `00:25:00`.
- Run ID: `experiment05_e1_adamw_normal_20260903_045828`.
- Intended evidence: `formal/20260903_045828_e1_adamw_normal.json`.
- PBS began at `04:58:31+09:00` on nine distinct nodes with the candidate checkout
  unchanged and detached.

## 2026-09-03T05:16:07+09:00 — Attempt 04 valid and unsuccessful

- Production readback on `mg0002` verified immutable status PASS, every validity
  condition including allocation-owned manifest authorization, product pass,
  finalized G=25, eight terminal Learners, and the exact authority metric tuple.
  Evidence: `formal/readback-attempt04.log`.
- Attempt 04 loss is `3.070951371192932` and training time is
  `615.5385682582855` seconds. Against the locked baseline, the loss ratio and
  score are `1.0007689925269114`, time ratio is `0.9877669227572249`, loss delta
  is `0.0023597240447994494`, and time delta is `-7.623185873031616` seconds.
  The fourth valid attempt is rejected because loss is not strictly lower.
- The allocation runner published its manifest only `0.396` seconds after
  authority creation. The manifest-to-origin interval was `2.730` seconds and
  first actor start followed origin by `0.015` seconds. The intervention therefore
  removed the attempt-03 bootstrap critical-path defect and remains accepted.
- PBS job `3283887.opbs` ended after `00:10:55`, exit 0, with no abnormal nodes.

## 2026-09-03T05:16:07+09:00 — Attempt 05 global-transfer adjustment

- Trigger: workflow Section 6 category 3, based on valid attempt-04 readback and
  a CodeGraph/direct review of Learner global adoption, tensor decoding, and the
  retained debug and authority histories from baseline, attempts 03 and 04.
- Measured evidence: attempt 04 recorded 195 global-load events. Its GPT-2 global
  file has 148 named tensors, so `_validated_global_theta` issued 28,860
  synchronous `non_blocking=False` CPU-to-device slice copies. Baseline and
  attempt 03 each recorded 200 loads, or 29,600 such transfers. This launch count
  is independent of tensor size and is repeated on all eight Learners throughout
  the critical path. Attempt 04 selected only 131 contributions versus 155 in
  baseline and 160 in attempt 03, showing that remaining per-Learner latency also
  changes how many already-valid updates reach short grace windows.
- Old contract: safetensors materializes all named tensors on CPU, then the loader
  allocates the destination flat vector on the compute device and performs one
  synchronous host-to-device `copy_` for every name while validating it.
- Complete new contract: validate the identical name set, order, shapes, and
  uniform published dtype; pack those CPU tensors into one canonical flat CPU
  vector; then perform one transfer to the requested device and dtype. The
  returned tensor values and layout, missing or malformed artifact failures, and
  producer validation boundary remain unchanged. No transfer is asynchronous and
  no buffer is exposed before completion.
- Rationale and alternatives: pinning and asynchronous transfer would add stream
  and lifetime ownership without useful compute available inside this blocking
  loader. One packed transfer removes 147 launches per load with a direct
  completion boundary. Changing quorum grace or selecting contributors by loss
  would change the locked runtime policy or training algorithm and is rejected.
- Owners and impact: current Spec `OPT-04`, new `OPT-04E`,
  `fs_diloco/storage/tensor_codec.py`, and existing owner
  `tests/test_tensor_codec.py`. Existing value and structural tests cover the
  stable behavior boundary; performance requires the exact normal AdamW formal
  run. The locked configuration and all accepted prior changes remain unchanged.
- Expected effect: reduce recurrent global-adoption latency and CPU-to-GPU launch
  overhead without changing numeric inputs. This should retain attempt 04's time
  improvement and may allow more contemporaneous contributions into existing
  grace windows; strict loss improvement remains a formal-run requirement.

## 2026-09-03T05:16:07+09:00 — Attempt 05 global-transfer intervention rejected

- A seven-iteration benchmark on `mg0002` used the retained 148-tensor,
  124,439,808-element GPT-2 global artifact and the runtime's CUDA float32 target.
  The existing direct slice-transfer path had a `0.0039224`-second median; CPU
  packing followed by one device transfer had a `0.0052789`-second median, or
  `1.3459` times the latency. Evidence: `validation/interactive-10.log`.
- The measured result disproves the intervention before candidate or formal-run
  cost. Its worktree implementation and Spec contract are removed, `OPT-04E` is
  superseded, and no valid attempt is consumed. The existing direct transfer path
  remains canonical.

## 2026-09-03T05:16:07+09:00 — Attempt 05 adapter-scan adjustment

- Trigger: workflow Section 6 category 3 after the packed-transfer rejection,
  using the same CodeGraph review of the direct-successor adoption path and an
  isolated scan benchmark on the exact model vector size.
- Measured evidence: one 124,439,808-element CUDA float32 finiteness reduction and
  host synchronization had a `0.0008079`-second median across 20 iterations.
  Each rebase performs three such scans before adapter arithmetic even though the
  successor was producer-validated before immutable publication, the anchor is
  the exact previously validated local publication snapshot, and the current
  local vector remains process-private. Across roughly 195 direct global loads,
  these scans impose about `0.47` seconds of serialized GPU and host work.
- Old contract: every pure parameter-adapter call checks dimensionality, equal
  shapes, and finiteness of every full vector. A nonfinite process-local value
  fails immediately inside the adapter.
- Complete new contract: adapters retain dimensional and equal-shape validation
  but do not scan values. Derived parameters remain process-private. Before any
  result can enter shared authority, `publish_local_update` performs the existing
  exact size and finiteness validation; a nonfinite Learner therefore still exits
  before authority exposure and is replaced through the same supported recovery
  boundary. Committed globals and anchors remain producer-validated, and adapter
  formulas and diagnostic norm reporting do not change.
- Rationale and alternatives: removing producer validation would weaken the
  shared publication boundary and is rejected. Removing the carried-delta norm
  would reduce required detail observability and is rejected. Deferring duplicate
  process-local scans to the sole shared publication boundary removes work with a
  clear failure invariant and no new concurrency or lifecycle state.
- Owners and impact: current Spec `OPT-04`, new `OPT-04F`,
  `fs_diloco/runtime/adoption.py`, existing owner
  `tests/test_adoption_strategy.py`, and existing local-publication coverage in
  `tests/test_tensor_codec.py`. The locked configuration and all accepted prior
  changes remain unchanged. Attempt 05 requires focused validation, clean
  preflight, and a fresh normal AdamW formal run.
- Expected effect: remove serialized full-vector scans from direct adoption while
  preserving shared numerical safety. The estimated time saving is smaller than
  attempt 04's margin; strict loss improvement remains subject to the formal run.

## 2026-09-03T05:22:13+09:00 — Attempt 05 affected validation passed

- The final worktree retains the measured-faster direct global transfer code and
  changes only adapter value validation ownership. Dimensional and shape errors
  still fail at the pure adapter boundary; the existing publication tests retain
  the sole full-value rejection before shared exposure.
- On `mg0002` in allocation `3283901.opbs`, Ruff passed; all 18 tests in the
  adoption and tensor-codec owners passed; all 11 Experiment 05 static checks,
  `git diff --check`, and the baseline-config lock passed. The benchmark, rejected
  alternative, and final checks are retained in `validation/interactive-10.log`.
- Clean detached candidate preflight and a fresh normal AdamW formal comparison
  remain required.

## 2026-09-03T05:23:53+09:00 — Attempt 05 candidate accepted (`0c3e33d`)

- Candidate `0c3e33d1b6dcfc963a21124049ea602e453c1854` contains the adapter
  validation-boundary change and retains every accepted attempt-04 change while
  excluding the benchmark-rejected packed global loader.
- The dedicated checkout is clean and detached at that exact commit, and its
  AdamW config has an empty diff from baseline `6fa11710`.
- All 13 executable preflight checks passed without formal output or submission.
  Evidence: `preflight/candidate-0c3e33d-validation.json`.
- Interactive allocation `3283901.opbs` ended normally after `00:11:57`, exit 0,
  with no abnormal node. The next required action is one exact normal AdamW
  formal submission followed by production readback and strict comparison.

## 2026-09-03T05:25:04+09:00 — Attempt 05 submitted (`0c3e33d`)

- Records commit `R` is `9847ded`.
- Submitted the exact detached-candidate `submit.sh normal adamw` command once as
  PBS job `3283913.opbs`, requesting nine `debug-g` nodes for `00:25:00`.
- Run ID: `experiment05_e1_adamw_normal_20260903_052459`.
- Intended evidence: `formal/20260903_052459_e1_adamw_normal.json`.
- PBS began at `05:25:01+09:00` on nine distinct nodes with the candidate checkout
  unchanged and detached.

## 2026-09-03T05:39:34+09:00 — Attempt 05 valid and unsuccessful

- Production readback on `mg0002` verified immutable status PASS, every validity
  condition, product pass, finalized G=25, eight terminal Learners, and the exact
  authority metric tuple. Evidence: `formal/readback-attempt05.log`.
- Attempt 05 loss is `3.0696551251411437` and training time is
  `621.6372404098511` seconds. Against the locked baseline, the loss ratio and
  score are `1.0003465687570385`, time ratio is `0.9975535826591424`, loss delta
  is `0.0010634779930112082`, and time delta is `-1.5245137214660645` seconds.
  The fifth valid attempt is rejected because loss is not strictly lower.
- The run selected 164 contributions across 25 merges, more than baseline's 155,
  but its final validation loss remained above baseline. Contributor count alone
  therefore does not justify an algorithm or quorum-policy change.
- PBS job `3283913.opbs` ended after `00:10:57`, exit 0, with no abnormal nodes.

## 2026-09-03T05:39:34+09:00 — Attempt 06 direct-parameter-copy adjustment

- Trigger: workflow Section 6 category 3, based on valid attempt-05 readback and
  CodeGraph/direct inspection of flat-vector installation during direct global
  replacement and parameter-adapter adoption.
- Measured evidence: `load_flat_into_model` receives one CUDA float32 flat vector
  and installs 148 bfloat16 GPT-2 parameters on every adoption. The current path
  allocates and converts each slice with `to`, then copies that temporary into the
  destination parameter. A 20-iteration benchmark with the retained exact 148
  shapes and 124,439,808 values measured `0.0028370` seconds at median for that
  path versus `0.0015162` for direct converting `copy_`, a ratio of `0.5344`.
  Evidence: `validation/interactive-11.log`.
- Old contract: every indexed source slice is converted into a separate full
  temporary tensor on the destination device and dtype, then copied again into
  the model parameter.
- Complete new contract: after existing total-size, parameter-name, and shape
  checks, reshape the source slice and copy it directly into its parameter.
  Blocking `copy_` owns the required device and dtype conversion and completes
  before the next parameter. Index order and numerical cast are identical; no
  asynchronous buffer or new state is introduced.
- Rationale and alternatives: preconverting the entire flat vector would retain a
  full extra model-size buffer and still require per-parameter copies. Direct copy
  removes one allocation, one conversion kernel result buffer, and one same-dtype
  copy per parameter using the existing PyTorch completion boundary.
- Owners and impact: current Spec `OPT-04`, new `OPT-04G`,
  `fs_diloco/modeling/param_index.py`, and existing owner
  `tests/test_param_index_roundtrip.py`. The locked config, workload, adapter
  math, and all accepted prior optimizations remain unchanged. Attempt 06
  requires focused validation, clean preflight, and a fresh normal AdamW formal
  run.
- Expected effect: approximately halve flat-to-model installation latency without
  changing values, improving time margin and adoption availability. Strict loss
  improvement remains a formal-run requirement.

## 2026-09-03T05:44:47+09:00 — Attempt 06 affected validation passed

- The parameter-index loader now reshapes each validated source slice and copies
  it directly into the destination parameter. The focused regression verifies
  exact float32-to-bfloat16 conversion through that public behavior boundary.
- On `mg0002` in allocation `3283924.opbs`, both modified Python files passed
  Ruff check and format check; all 6 parameter-index owner tests passed; all 11
  Experiment 05 static checks, `git diff --check`, and the exact baseline-config
  lock passed. Evidence: `validation/interactive-11.log`.
- Earlier baseline and attempt evidence remains applicable because parameter
  names, shapes, blocking completion, workload, configuration, adapter math,
  authority semantics, and formal acceptance are unchanged. A clean detached
  candidate preflight and one fresh normal AdamW comparison remain required.

## 2026-09-03T05:46:31+09:00 — Attempt 06 candidate accepted (`34877d4`)

- Candidate `34877d4170cd604970a2e12cf6a4b6f179aa9e74` contains the direct
  parameter-installation change, its dtype-conversion regression, the current
  Spec, and all prior accepted optimizations.
- The dedicated checkout is clean and detached at that exact commit, and its
  AdamW config has an empty diff from baseline `6fa11710`.
- All 13 executable preflight checks passed without formal output or submission.
  Evidence: `preflight/candidate-34877d4-validation.json`.
- Interactive allocation `3283924.opbs` ended normally after `00:08:29`, exit 0,
  with no abnormal node. One exact normal AdamW formal submission and production
  readback remain.

## 2026-09-03T05:47:49+09:00 — Attempt 06 submitted (`34877d4`)

- Records commit `R` is `6909c8f`.
- Submitted the exact detached-candidate `submit.sh normal adamw` command once as
  PBS job `3283928.opbs`, requesting nine `debug-g` nodes for `00:25:00`.
- Run ID: `experiment05_e1_adamw_normal_20260903_054745`.
- Intended evidence: `formal/20260903_054745_e1_adamw_normal.json`.
- PBS began at `05:47:48+09:00` on nine distinct nodes with the candidate checkout
  unchanged and detached.

## 2026-09-03T06:03:43+09:00 — Attempt 06 valid and successful

- Production immutable-evidence and authority readers verified status PASS,
  every validity condition, product pass, finalized G=25, eight terminal Learner
  slots, and the exact persisted metric tuple. Evidence:
  `formal/readback-attempt06.log`.
- Attempt 06 loss is `3.0684180855751038` and training time is
  `596.082142829895` seconds. Against the locked baseline, loss ratio and score
  are `0.9999434393386327`, time ratio is `0.9565448118054503`, loss delta is
  `-0.00017356157302872433`, and time delta is `-27.07961130142212` seconds.
  Both metrics are strictly lower, so the sixth valid attempt is accepted and the
  bounded optimization loop stops immediately.
- PBS job `3283928.opbs` ended after `00:10:30`, exit 0, with no abnormal nodes.
  Readback allocation `3283932.opbs` ended after `00:01:38`, exit 0, with no
  abnormal node according to `tracejob`.
- Candidate `34877d4170cd604970a2e12cf6a4b6f179aa9e74` is retained. The result
  is one formal execution under the required stop-first contract; no repeat was
  run to estimate stochastic variance.

## 2026-09-03T06:03:43+09:00 — Pre-move completion audit passed

- All 28 task job-ledger rows are terminal; none is queued, running, or left as
  not submitted. Six distinct valid attempts, 11 formal artifacts, and 11
  production readbacks are present.
- Every current requirement except `OPT-05` is PASS; retired designs are
  SUPERSEDED. `OPT-05` remains deferred only to the required post-move gate.
- Explicit baseline and accepted run roots exist, accepted evidence is valid and
  product-PASS, both strict comparisons pass, package-relative evidence counts
  match, and `git diff --check` passes.

## 2026-09-03T06:07:38+09:00 — Post-move gate passed

- The Spec is complete at `plans/DONE/experiment05-adamw-performance/spec.md`
  and the report package is complete at
  `reports/checked/experiment05-adamw-performance/`.
- All 15 requirement source and evidence locators resolve from their final
  locations; all 28 job rows remain terminal; all 7 relocation targets resolve;
  and the package retains 11 formal artifacts and 11 production readbacks.
- The candidate checkout is clean, detached, and pinned to full candidate `C`;
  the AdamW config diff from the locked baseline is empty; no obsolete active
  external path remains; and `git diff --check` passes. Evidence:
  `validation/post-move-gate.log`.
- Every current requirement is now PASS and every retired requirement is
  SUPERSEDED. The package is ready for finalization commit `F`.
