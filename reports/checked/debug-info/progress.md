# Debug-info progress

## 2026-09-02 — Initialization (`47553553`, worktree-only)

- Created independent task branch `work/debug-info` without altering the protected unrelated worktree changes.
- Fixed the authoritative boundary to the single Spec now at `plans/DONE/debug-info/debug-info.md`.
- Classified the active shell as Miyabi login/control plane; no project runtime checks have been run there.
- Started the three independent SDD first passes. No production implementation has begun.
- Identified one material product-contract dependency for consensus: current terminal finalization reads the column the Spec removes.

## 2026-09-02 — Controlled contract adjustment (`47553553`, worktree-only)

- Trigger: repository evidence proved the requested removal of `learner_contributions.cycle_mean_loss` incompatible with current finalization, while the Spec forbids collecting the replacement metric when detail debug is disabled.
- Old contract: SQLite finalization selected each terminal Learner's latest contribution loss and required non-null `run_state.final_mean_loss` and `final_report_count`; Experiment 05 treated that state as the sole loss oracle.
- Complete new contract: cycle loss is detail-only; both authority loss fields are removed; finalized authority retains finalized/training time; Experiment 05 reads its loss gate from the complete target-step `syncer_cycle`; no SQLite transaction reads debug files.
- Related clarifications: selected-candidate aggregation, allocated-byte GPU peaks, post-contribution Learner emission, detail-gated W&B row mirroring, Syncer's own cycle metrics, and `syncer_finalized` replacement for terminal summary output.
- Evidence: `fs_diloco/storage/authority.py:1258-1405`, `fs_diloco/storage/schema.sql`, `fs_diloco/tools/analysis.py`, and Experiment 05 evidence/README currently require the superseded authority loss source.
- Rejected alternatives: hidden unconditional loss collection violates the detail-only requirement; reading JSONL inside finalization makes diagnostics authoritative; nullable retained authority fields preserve a second, misleading source of truth.
- Expected effect: default-false runs finalize without detail metrics; enabled Experiment 05 retains an explicit finite loss gate from the same Monitor row mirrored to W&B.
- Validation: schema/state/analysis tests plus target-step debug-reader unit tests, candidate preflight, and the requested formal normal scenario.
- The contract-owning Spec was updated before implementation. Existing worktree-only first passes will be revised only in affected sections before consensus closes.

## 2026-09-02 — Three-role consensus (`47553553`, worktree-only)

- All three independent first passes completed before disclosure.
- Code and Verification reviewed all designs; material conflicts were resolved through the adjusted Spec and repository evidence.
- Exact JSONL fields, ordering, selected-candidate population, error behavior, dependency versions, test ownership, external validation, and file ownership are fixed in `sdd/debug-info.consensus.md`.
- Coordinator, Code Agent, and Verification Agent explicitly accepted coherent scope, implementability, and independent testability. Implementation may begin after preparation checkpoint `P`.

## 2026-09-02 — Preparation checkpoint (`d181941`)

- Created append-only `P` with the authoritative Spec, all four preparation artifacts, and initialized durable records.
- Confirmed the commit excludes protected unrelated `AGENTS.md` and `plans/DOING/reviews/ponytail-audit.md` worktree changes.
- Integration review clarified restart-safe terminal output: a fresh leader at the committed horizon recovers the unique complete target-step Syncer row from prior per-owner debug files and never recomputes Learner aggregates.

## 2026-09-02 — Implementation integration review (`d181941`, worktree-only)

- Code and Verification completed their initial owned implementation and acceptance changes; no project-environment check was run on the login host.
- Coordinator review found and returned pre-candidate corrections for disabled-detail loss safety, direct-replacement cycle windows, first-Syncer-cycle CUDA peaks, complete source-row classification, incomplete-cycle validation fields, and target-row recovery validation.
- Verification independently found missing negative-path and ordering coverage and returned it to Code before candidate validation.
- Generated current API documentation still contained removed authority fields. The three roles accepted a narrow integration amendment: remove the generator's repository-forbidden source digest feature, increment its schema, add Monitor coverage, and regenerate on compute. This changes no runtime contract and adds no compatibility path.
- Login/control-plane resource inspection found `interact-g_n1` enabled with two-hour maximum elapsed time and available capacity. No allocation has yet been submitted.

## 2026-09-02 — Interactive validation started (`d181941`, worktree-only)

- Pre-created the job ledger row, then started `3282202.opbs` on `mg0046` in `interact-g_n1` for one continuous two-hour validation window.
- Exact dependency installation and change-scoped `ruff check` passed. The first format gate found 10 task paths needing canonical formatting; the failure and bounded correction are recorded in `failures.md`.
- The Runner omitted its immediate identity handoff and changed the requested first-check order. The observed SDD Runner issue is reported in the user-required new file `sdd-orchestrator-issues.md`; the allocation and evidence remain valid for corrected checks.
- A later post-correction Ruff invocation used one mistyped path and found one newly edited test
  needing formatting. The failed gate and second Runner command-fidelity issue are retained; the
  Coordinator limited the correction to that file and required Git-derived existing paths on the
  rerun.

## 2026-09-02 — Source validation accepted (`d181941`, worktree-only)

- Coordinator and Verification integration review accepted the corrected production, tests, and
  handwritten documentation against the three-role consensus.
- On interactive job `3282202.opbs`, Git-derived Ruff check and format check passed for all 28
  changed Python paths; the directly affected Monitor/terminal owners passed 30 tests.
- The focused affected set passed 191 tests with only the proven pre-existing lm-eval configuration
  case explicitly deselected. The earlier unfiltered failure remains retained in `failures.md`.
- Experiment 05 static validation passed all 11 checks. Repository PBS syntax and the actual
  Experiment 05 `submit.sh`/`run_experiment.pbs` syntax passed.
- Verification classified Experiment 04's harness and rerun instructions as already frozen and
  broadly dependent on a superseded protocol; only its `experiment.yaml` is an intentional
  read-only Experiment 05 input. Removing that historical runnable surface is a separate follow-up,
  not an isolated compatibility patch or an expansion of this task.
- The generated API manifest remains deliberately stale until the validated source is committed;
  the same compute allocation will then regenerate it twice, compare bytes without hashing, and run
  the site build before candidate `C`.

## 2026-09-02 — Generated-reference correction (`49029d8`)

- The first post-source-commit generator run stopped before publication because its strict coverage
  map omitted the already-current `fs_diloco.tools.evaluation` module.
- This is a generator completeness issue, not a runtime contract change. Code ownership received the
  minimum correction: document that existing module in both required maps, then repeat the original
  compute gates without changing the evaluation implementation.

## 2026-09-02 — Generated-reference gates passed (`5233698`, worktree-only output)

- Two consecutive generator runs each reported 48 modules and 985 symbols; bytewise `cmp` proved
  both the full manifest and lightweight index identical without computing a digest.
- The corrected content gate proved schema version 3, the generator-defined `fs_diloco` source
  revision, current Monitor presence, obsolete Syncer observability absence, forbidden digest
  metadata absence, and all removed loss fields absent from the authority module reference.
- The first site-build attempt used the wrong default Python and is retained as invalid evidence.
  With the project Python explicitly bound, all five Vinext build stages completed successfully.
- The API manifest and index generated from these validated inputs are now ready to enter the clean
  candidate checkpoint.

## 2026-09-02 — Candidate checkpoint and preflight (`d89c2d8`)

- Created append-only candidate checkpoint `C` at `d89c2d8` and a detached clean checkout at the
  recorded candidate path.
- Two invalid preflight invocations used the control tree as candidate; the Runner also overwrote the
  first failed stdout artifact. Both the retained failure and orchestration problem are recorded and
  cannot satisfy requirements.
- Corrected create-only attempt 03 invoked the candidate's absolute validator path. All 13 static and
  prepare-only checks passed, including both production and baseline submission entry points; the
  candidate remained exact, detached, and clean, and no formal allocation or product run was created.
- Pre-created the sole formal Experiment 05 normal attempt in `jobs.csv` before records-only `R`.
- Closed interactive job `3282202.opbs` cleanly at 17:57:30 JST. Plain `qstat` confirmed no unfinished
  job; this scheduler's attempted historical-query variants were unsupported and are retained in the
  failure and SDD issue records.

## 2026-09-02 — Records-only checkpoint (`e746b12`)

- Created records-only `R` after candidate preflight. Its diff contains only the active report
  package, including both invalid preflight history and valid create-only attempt 03.
- Formal implementation, harness, tests, and acceptance remain pinned to candidate `C` `d89c2d8`;
  no candidate source change requires a rerun.

## 2026-09-02 — Formal normal submitted (`d89c2d8`)

- The Verification role's execution-only Runner submitted the pre-created normal attempt exactly
  once at 18:02:45 JST from the detached clean candidate.
- PBS job `3282351.opbs` requested nine GPU nodes for 25 minutes through `regular-g` and was routed to
  `small-g`; the immutable run identity is `experiment05_e1_normal_20260902_180245`.
- Expected create-only product evidence is `formal/20260902_180245_e1_normal.json`; production
  validity and metric decisions remain deferred until terminal reconciliation and reader readback.

## 2026-09-02 — Formal normal passed (`d89c2d8`)

- Job `3282351.opbs` reached scheduler `FINISH` with exit status 0 and walltime 13 minutes 32
  seconds; all nine rank completion artifacts and the allocation log are present.
- The production immutable reader accepted the create-only mode-0444 evidence. All 43 validity
  conditions and all 5 product gates are true: final global version 25, target mean loss
  `0.32010723723991563`, and training time `774.6163620948792` seconds.
- Formal configuration proves detailed debug enabled, validation enabled, and W&B online. Eight
  Learner files contain 193 complete cycles plus 8 lifecycle rows; one Syncer file contains 25 cycle
  rows plus one finalized row. Exact selected aggregates, ordering, terminal copy, W&B rows/finish, schema removal, and
  `summary.json` absence all passed without diagnostic parse or SDK failures.
- No rerun or resubmission occurred. Final requirement/job audits and package relocation remain.

## 2026-09-02 — Final relocation

- Moved the sole authoritative Spec to `plans/DONE/debug-info/debug-info.md` and the complete report
  package to `reports/checked/debug-info/`.
- Preserved package-relative evidence locators, immutable execution-time paths, and the explicit
  current/execution mapping in `relocation.csv`.
- Relocation changes no code, configuration, test, harness, candidate, or formal evidence semantics;
  no runtime or experiment rerun is warranted.
- Post-move audit resolved all 17 requirements and all package-relative evidence links, found both
  jobs terminal and no live task job, reconfirmed the detached clean candidate, and limited old
  active-path strings to explicit immutable execution history and relocation mappings.
