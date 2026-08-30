# new-design failure record

## 2026-08-30T19:39:41+09:00 — Initialization (`b6681c4`)

No correctness, validity, scheduling, infrastructure, or resource failure has been observed. No runtime validation has yet been attempted.

## 2026-08-30T20:23:42+09:00 — Phase 1 validation corrections (`92230b41`, worktree-only)

- Interactive `qsub -I` returned exit status 32 before allocation. Classification: infrastructure/interface-invalid for this client path. No test ran and no product conclusion was drawn. Validation switched to bounded one-node direct PBS jobs with explicit queue, group, walltime, and output paths.
- Job `3267149.opbs` exited with status 1 and its `/tmp` output was not available on the login host. Classification: evidence-path invalid. It was not used as validation evidence; subsequent jobs wrote under the tracked report root.
- Job `3267152.opbs` found one Ruff `F841` in the new data-artifact test. Classification: product-source validation failure. The unused test assignment was removed; later Ruff checks passed.
- Job `3267154.opbs` passed Ruff and 82 tests but failed one config test because the test expected `runs/<id>` while the established repository default is `runs/fs_diloco/<id>`. Classification: test/harness failure. The inference source and expectation were corrected, and job `3267157.opbs` passed the affected test.
- Job `3267160.opbs` reported 11 files needing Ruff formatting. Classification: expected-red static validation. Job `3267165.opbs` applied the mechanical format and passed Ruff plus the then-affected 24 tests.

These failures did not invalidate later passing evidence. No check was weakened, no timeout was increased, and no unchanged failing job was resubmitted as evidence.

## 2026-08-30T20:58:52+09:00 — Phase 2 validation corrections (`52a9cbf`, worktree-only)

- Job `3267251.opbs` used the nonexistent `eval-env` activation path. Classification: validation-harness path error. It ran no project check; later jobs used the repository's `.venv` on confirmed compute nodes.
- Job `3267253.opbs` reported one file requiring Ruff format, and job `3267260.opbs` then reported one unused test import. Classification: expected-red static validation followed by a test-source lint failure. Formatting was applied and the import was used by the added `N=0` finalization regression.
- Job `3267262.opbs` found four atomicity failures: an injected non-SQL exception escaped the transaction helper without rollback, so the same connection could observe uncommitted rows. Classification: product-source failure. The helper now rolls back every unexpected exception; the two directly affected fault families passed in `3267264.opbs`, and all shared transaction paths passed afterward.
- Job `3267272.opbs` found that a read-only connection did not touch a corrupt file during setup. Classification: product-source validation failure. Connection setup now reads and verifies the exact four-table object catalog and converts malformed storage to a controlled non-retryable error; the focused correction passed in `3267274.opbs`.

Jobs `3267275.opbs` and final gate rerun `3267291.opbs` passed Ruff and all 39 phase 2 tests. No assertion was weakened, no retry or timeout was broadened, and failed jobs are retained only as correction evidence.

## 2026-08-30T21:38:19+09:00 — Phase 3 validation corrections (`ed66dbf8`, worktree-only)

- In the single persistent allocation `3267352.opbs`, `p3-validation-1.log` passed all 96 then-selected tests but reported two Ruff formatting changes and one unused `Path` import. Classification: expected-red static/test-source validation. The import was removed, formatting was applied, and the next Ruff check passed.
- `p3-validation-4.log` found one test-fixture setup error because the new direct registration test used invalid pending source `pbs` instead of the DDL value `pbs_scheduler`. Classification: test-harness contract error. The fixture was corrected; the exact test passed in `p3-validation-5.log`.
- Review of long training intervals found that owner liveness must remain low-frequency and independent of stable cursor publication. This was a design-conformance correction before the final gate, not a failing runtime reproduction. The Learner now updates only `last_progress_at` on a bounded cadence and converts a lost liveness fence into a fresh full observation; 41 focused tests passed in `p3-validation-6.log`.

The final gate passed Ruff format, Ruff lint, and all 115 affected-owner tests. No second PBS job was submitted, no assertion was weakened, and no timeout or retry bound was increased.

## 2026-08-30T22:07:14+09:00 — Phase 4 validation corrections (`83294582`, worktree-only)

- `p4-validation-1.log` passed all 82 selected tests but gave Ruff deleted paths and four unformatted live files because its scope did not filter deletions. Classification: validation-harness scope error plus expected-red formatting. The next check used `--diff-filter=ACMRT`, formatted the four live files, and passed Ruff.
- `p4-validation-3.log` passed Ruff and 42 tests but one control-wait test failed during fixture construction because `_Clock.sleep` was missing. Classification: test-fixture failure. The deterministic sleep method was added; both directly affected owners then passed all 13 tests.
- Review before the gate found uncovered current-design boundaries for `G>K`, stable current-sidecar failure, UUID collision, and deletion-failure retry. These were evidence-coverage corrections, not reproduced production failures. The implementation and direct tests were completed before the final gate.

The final gate passed Ruff format, Ruff lint, and all 89 affected-owner tests in the same persistent allocation. No second PBS job was submitted, no assertion was weakened, and no timeout or retry bound was increased.

## 2026-08-30T23:01:24+09:00 — Phase 5 partial validation and allocation boundary (`c4fa199d`, worktree-only)

- The first Phase 5 pass in allocation `3267352.opbs` passed Ruff on the then-current ten changed Python files and passed 60 tests, but three PBS tests still called deliberately removed interfaces. Classification: stale test-source failures. The PBS owner was rewritten for the current combined request search and exact three-variable submission API; its three then-current tests passed in the same allocation.
- The then-current launch-authorization owner subsequently passed ten tests. Further correctness review added the remaining replacement response-loss, allocation-local recovery, concurrent reconciliation, scheduler ambiguity, clock-skew, Syncer composition, and startup-wiring cases after these focused runs.
- Allocation `3267352.opbs` then reached its requested one-hour walltime, reported `FINISH` with elapsed time `01:00:43`, and closed PTY session `43993`. Classification: expected resource boundary, not a product failure. The explicit no-repeat-`qsub` instruction prevents a fresh compute validation allocation, and project rules prevent login-host Ruff/pytest fallback.

No Phase 5 gate result is claimed from the partial log. The latest source and 19 changed Python files remain unvalidated; no assertion, timeout, or scheduler retry rule was weakened to bypass this boundary.

## 2026-08-30T23:21:42+09:00 — Phase 5 final validation correction (`c4fa199d`, worktree-only)

- The requester clarified that the test subagent may acquire another persistent interactive node and renew it near walltime, while non-interactive per-check submissions remain prohibited. The subagent acquired only allocation `3268016.opbs` for this gate and retained one PTY throughout.
- The first current-source pass reported two files requiring Ruff formatting. Classification: expected-red mechanical formatting. Ruff lint and all 131 focused tests passed in that same pass.
- The main agent directed formatting of only those two files. The second pass in the same allocation passed Ruff format, Ruff lint, and all 131 affected-owner tests. No assertion, retry rule, timeout, or production behavior changed to obtain the passing gate.

## 2026-08-30T23:46:18+09:00 — Phase 6 validation corrections (`8f415fcb`, worktree-only)

- The first Phase 6 pass in persistent allocation `3268016.opbs` reported three files requiring Ruff formatting. Classification: expected-red mechanical formatting. Ruff lint and all 133 then-current affected-owner tests passed in the same attempt.
- The main agent directed formatting of only those three files. The second pass passed Ruff format, lint, and the same 133 tests.
- Final scenario review added direct registration, cross-table rollback, ack response-loss, nonfinite report, finalization rollback, report-exclusion, and terminal idempotence evidence. Classification: evidence-coverage completion, not reproduced product failure. The third pass found no further format changes, passed all 42 directly affected tests, and passed all 140 affected-owner tests.

No production failure, scheduler failure, assertion weakening, timeout increase, or retry broadening occurred. Every pytest/Ruff attempt reused the same interactive allocation; no non-interactive validation job was submitted.

## 2026-08-31T00:45:24+09:00 — Phase 7 validation corrections (`288de8d3`)

- The first Phase 7 pass reported five files requiring Ruff formatting. Classification: expected-red mechanical formatting. Formatting was applied only to those files in the persistent interactive allocation.
- The second pass passed 139 Python tests but website validation found a stale generated `sourceRevision` and one inherited-method anchor that did not exist in the rendered API reference. Classification: generated-documentation consistency failures. Reference provenance and the invalid anchor were corrected; the next website pass succeeded.
- Final scenario review found that F17 had evidence for fencing and preservation but no current implementation that actually reclaimed one terminated Learner identity's unreferenced update attempts before replacement. Classification: product/evidence coverage gap. A single fenced-owner cleanup implementation was added to the PBS and allocation-local replacement paths after explicit termination evidence, with direct ordering, failure, and preservation tests.
- The first formal validation artifact predated that F17 correction. It is retained as correction history and is not gate evidence; the create-only `validation-suite-final.json` supersedes it and passed Ruff, 221/221 affected Python tests, website lint/build/reference validation, and 23/23 Node tests. Post-commit website regeneration and the same checks also passed.

No assertion was weakened, no timeout or retry rule was broadened, and no product failure was hidden. Every Phase 7 pytest/Ruff run reused interactive allocation `3268435.opbs`; no per-check non-interactive PBS job was submitted.

## 2026-08-31T01:22:00+09:00 — Phase 8 adaptation validation corrections

- The first `qsub -I` attempt targeted `regular-g` and PBS rejected the interactive request with exit status 32 before creating a job. Classification: queue/interface-invalid, not a product result. The test subagent then used the supported `interact-g` queue and retained allocation `3268787.opbs` for every check.
- The first Ruff pass reported four formatting changes and three unresolved annotation names in `rank_wrapper.py`. Classification: expected-red formatting and source lint failures. Production types were imported through the candidate project root; the same interactive allocation applied the mechanical format and later passed Ruff.
- The first bootstrap response-loss regression used transaction fault point `after_commit`, while the new operation is a single-statement autocommit. Classification: test fault-injection error. The test now injects `after_autocommit`; all 43 focused tests pass.
- Adding the config execution-record check required one further `validate.py` format pass. The superseding gate passed all checks in the same allocation.

No failed check was converted into a product claim. No assertion, timeout, retry policy, or production precondition was weakened. No non-interactive PBS test job was submitted.

## 2026-08-31T01:31:36+09:00 — First formal Experiment 05 attempt invalid

- Candidate `84ea5617bd42bb5c2f9a5ab71453728bbd58f7b4`, scenario `normal`, job `3268824.opbs`, run `experiment05_e1_normal_20260831_012848` reached nine distinct compute nodes but failed before run initialization.
- The allocation raised `ImportError` because `_materialize_scenario_config` referenced the removed name `publish_immutable_bytes` instead of the current `publish_create_only_bytes` API. Classification: Experiment harness source failure and validation-coverage gap, not a product result.
- The create-only INVALID evidence is retained at `phase8/formal/20260831_012848_e1_normal.json`; its run root was never created and no actor or MPI process started.
- The call now uses the current publication API, and the static validator exercises both normal and fixed-quorum scenario materialization so this boundary is no longer compile-only. `PLAN-P8-W03` returned to `PENDING` until a corrected candidate is validated and frozen.

## 2026-08-31T01:59:00+09:00 — Replacement candidate missed the formal time gate

- Candidate `ebfb7e843d7a187ab9a2b6e6f6699262eefef832`, scenario `normal`, job `3268860.opbs`, run `experiment05_e1_normal_20260831_013652` completed all 25 global versions and produced valid attributable evidence.
- Every validity condition passed, all 9 final actors exited zero, final mean loss was `3.0483722063273335`, and the finalized report count was 8. Persisted training time was `1064.3412990570068` seconds, so the inclusive `<=800.0` gate failed. Classification: reproducible production performance failure; the result does not satisfy `EXP05-S01` for a final same-candidate set.
- Learner telemetry contains one fsynced JSONL event per optimizer step, and `_train_one_step` synchronously copies and validates each of 8 micro-batch losses separately. The owner document and implementation plan now require one batched loss materialization and no per-step shared-filesystem telemetry before a new candidate is created.
- No later scenario was submitted from this candidate. The complete FAIL evidence is retained at `phase8/formal/20260831_013652_e1_normal.json`.

## 2026-08-31T02:29:20+09:00 — Optimized candidate still missed the formal time gate

- Candidate `fe3ad0d04747b69d151595bec5f0f84b4f1ff3d0`, scenario `normal`, job `3269289.opbs`, run `experiment05_e1_normal_20260831_021059` completed all 25 global versions and all validity conditions.
- All 9 actors exited zero, final mean loss was `3.0477758527079164`, and report count was 8. Persisted training time improved to `959.431883096695` seconds but still failed the inclusive `<=800.0` gate. Classification: reproducible residual production performance failure; no later scenario was submitted and the FAIL evidence is retained at `phase8/formal/20260831_021059_e1_normal.json`.
- Exact interactive-node profiling found forward/backward at approximately 96% of step time. Disabling unused generation cache saved about 6.75%; combining it with the existing compiled model path saved about 47.75%. Fused AdamW had no material benefit and is not part of the correction.

## 2026-08-31T02:44:35+09:00 — Compiled correction validation and reference provenance

- The first focused correction gate passed, but review found that the synthetic model returned before the common compile decision. Classification: direct test-coverage defect; the compiled-schema test did not yet exercise the wrapper named by the test. The loader now constructs either model kind before one compile boundary, and the superseding gate passed 30 tests plus the exact real GPT-2 compiled GPU boundary.
- Website reference generation and lint passed. The first rendered HTML run passed 22 of 23 tests; the sole failure expected the latest generated source revision `fe3ad0d04747b69d151595bec5f0f84b4f1ff3d0`, while `website/app/site.ts` still named `288de8d3e4f5fb9e4551f230e033972a0d059e39`. Classification: expected pre-commit generated-provenance mismatch. The new implementation revision does not exist until commit, so no inaccurate prospective hash was written. A post-implementation reference regeneration and rendered website rerun are required before the candidate is frozen.
- Both gates and the website attempt reused persistent interactive allocation `3269379.opbs`; no per-check non-interactive PBS job was submitted.
- After implementation commit `bc6804272a47087a7bb4f775180c858d5e93b4d9` existed, reference provenance was regenerated from it and `site.ts` was updated to the same revision. The superseding website gate passed generation, lint, build, and all 23 rendered HTML tests. The earlier 22/23 artifact remains failure history only.

## 2026-08-31T03:19:31+09:00 — Candidate 4 sequence superseded by product-bound change

- Candidate 4 `normal` (`3269503.opbs`) and `stagger_4_4` (`3269544.opbs`) were both valid product passes under the former stricter bounds. Their immutable evidence is retained, but they cannot satisfy the current final set because the requester changed the canonical bounds and gate vocabulary after those runs.
- `stagger_3_3_2` job `3269605.opbs` started immediately before that change and was canceled after 37 seconds to avoid spending a nine-node allocation on an obsolete candidate. PBS history reports `Exit_status=271`; no formal evidence JSON was published. Classification: intentionally canceled obsolete-contract attempt, not product, harness, or infrastructure failure.
- The replacement contract is strict `<1200.0` seconds and `<3.15` loss. The changed evidence/validator paths passed on persistent interactive allocation `3269633.opbs`; formal execution remains stopped only until a new immutable candidate is recorded.
