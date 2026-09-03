# FS-DiLoCo runtime reliability final report

## Result

The prepared runtime-reliability package and the user-required final Experiment 05 `normal` AdamW scenario are complete. Candidate `ddf9cae5e6078b67cc7d8ee3dfed1aa140aa546a` passed detached executable preflight, the formal run, strict evidence evaluation, scheduler reconciliation and explicit-path production readback.

The accepted create-only artifact is `formal/20260904_043050_e1_adamw_normal.json`. It reports `validity.valid=true`, all 46 validity conditions true, `product_pass=true` and all five absolute product gates true.

| Formal observation | Result | Required boundary |
| --- | ---: | ---: |
| Final global version | `25` | `25` |
| Training time | `608.3972368240356` seconds | finite and `< 1200.0` |
| Target mean snapshot last-step loss | `3.0347583634512767` | finite and `< 3.15` |
| Target validation loss | `3.0677141404151915` | succeeded, finite and nonnegative |
| Final Syncer, ranks and process groups | exit 0; 9/9 complete and reaped | all complete and reaped |

Formal PBS job `3288696.opbs` used nine `debug-g` nodes for `00:10:44` and ended `FINISH` with exit status 0. Readback job `3288725.opbs` used `mg0001` for `00:01:39` and ended `FINISH` with exit status 0. `formal/readback-normal-adamw-ddf9cae5.log` records the immutable formal-object read, production finalized-metric read, terminal summary assertions and retained global-pair check from the explicit run root.

## Implemented scope

- Artifact publication now uses one flat UUID update namespace with durable pre-created parents, file-before-SQL ordering, current-layout analysis and phase-sensitive cleanup. The cleanup tolerates only the expected disappearance between shared listing and metadata lookup while preserving diagnostics and failure behavior for other cases.
- Bootstrap launch ownership is source-fenced and revision-fenced. Launcher reserves every bootstrap request before actor submission, starts the Syncer before serial Learner submissions, and Learner registration consumes only its matching durable authorization.
- Pending timing decisions use shared validated configuration and fresh wall-clock samples at scheduler, action and transaction boundaries, including two pre-qsub checks and commit-time terminal fencing.
- Monitoring is split into active-only actor-specific monitors, independent validation and Syncer-debug-gated W&B reporting. Canonical outputs are actor JSONL plus per-version validation JSON; obsolete runtime metric/log layouts, switches and duplicate events were removed.
- Experiment 05, the root maintenance-only `tools/clean_run.py`, generated API reference, website pages and current documentation were migrated to the same current design. The formal harness durably prepares every create-only publication parent and its preflight retains only bounded records.

## Validation

All project-environment checks ran in recorded Miyabi compute allocations with `nvidia/25.9` and `nv-hpcx/25.9`; login-host work was limited to control-plane and static inspection.

- `python -m compileall -q fs_diloco do_experiments/full_protocol/experiment05 tools tests website/scripts`: PASS.
- `pytest -q tests`: PASS, 413 tests with 14 dependency deprecation warnings.
- `ruff check fs_diloco do_experiments/full_protocol/experiment05 tools tests website/scripts`: PASS.
- `python do_experiments/full_protocol/experiment05/validate.py`: PASS; the accepted candidate preflight passed all 14 current checks, executable allocation initialization and actual `submit.sh normal adamw` prepare-only materialization.
- Cleanup-race correction: `tests/storage/test_publication.py` and `tests/runtime/test_learner_control.py`: PASS, 36 tests, with pycompile and Ruff PASS.
- Website `npm run lint` and `npm test`: PASS; production build and all 23 rendered/reference tests passed with exact source revision `80a39342a3803065913d36ee85700bae3283c855`.
- Repository current-design residual searches, package links and `git diff --check`: PASS before candidacy.
- Final `normal` AdamW formal and production readback: PASS as summarized above.

The complete Python suite was run because the implementation changed shared configuration, Authority, storage, Learner and Syncer runtime behavior. Later corrections used the smallest directly affected owner tests, preflight boundary and single required formal scenario.

## Decisions and compatibility

The implementation follows the current-design-only contract: there is one artifact layout, pending representation, monitoring surface and evidence schema. No adapters or readers for superseded run layouts, telemetry interfaces or metadata were retained. Existing runs in removed formats are therefore not supported by the current production reader.

The user-required formal scope was exactly one `normal` AdamW correctness scenario. Historical evidence, the other Experiment 05 scenarios and baseline-relative optimization were not used as substitutes or additional requirements.

## Failures, limits and retained artifacts

Three formal attempts remain immutable and invalid: job `3288594.opbs` exposed a missing source-fence harness argument; job `3288620.opbs` exposed missing create-only harness parents; job `3288655.opbs` exposed the concurrent flat-cleanup race. Each failure produced a targeted correction and validation before a new candidate. Details and exact artifact paths are preserved in `failures.md` and `jobs.csv`.

Online W&B was disabled by the required AdamW profile and was not contacted by the formal run; its active and disabled behavior is covered by deterministic tests. No additional Experiment 05 scenario was run because no evidence expanded the authorized scope.

The rejected preflight's approximately 475 MiB initialized tree remains outside the report package at `runs/full_protocol/experiment05/preflight/2919cc48aa01/`. It is gitignored and not completion evidence; it was preserved because deletion was not authorized. Formal run roots, logs and invalid evidence are also retained for diagnosis.

No product, validation or formal work is deferred. The complete document and report packages are in their final locations; `relocation.csv` records current locators, and the final-location post-move gate passed without requiring a runtime or formal rerun.
