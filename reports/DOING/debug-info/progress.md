# Debug-info progress

## 2026-09-02 — Initialization (`47553553`, worktree-only)

- Created independent task branch `work/debug-info` without altering the protected unrelated worktree changes.
- Fixed the authoritative boundary to `plans/DOING/spec/debug-info.md`.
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
