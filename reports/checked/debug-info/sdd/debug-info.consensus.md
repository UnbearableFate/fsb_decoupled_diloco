# Three-role consensus — debug-info

Accepted against the adjusted authoritative Spec on 2026-09-02T15:51:40+09:00.

## Scope and non-goals

- Implement the default-false detail switch, one Monitor-owned Learner/Syncer detail pipeline, per-actor JSONL, selected-Learner aggregate metrics, validation/W&B unification, current-schema removals, focused tests, and Experiment 05 normal evidence.
- Preserve the existing training, quorum, merge-weight, fencing, recovery, cleanup, and operational telemetry behavior unless a named debug/schema change necessarily touches its interface.
- Add no compatibility schema, alias module, legacy summary, alternate output form, lockfile, or migration path. Existing run roots are not supported by the new schema.

## Required invariants and observable behavior

1. Add top-level `Config.detail_debug_info: bool = False`. A non-boolean is invalid. Experiment 05 full `experiment.yaml` states `true`; other configurations may use the default/explicit false.
2. One `fs_diloco.observability.monitor.Monitor` owns detail counters, timestamps, CUDA peaks, JSONL, selected-Learner readback, validation resources, and W&B. Delete `runtime/syncer_observability.py` with no alias.
3. Disabled detail is a real no-op for loss collection, detail clocks/markers, CUDA peak APIs, files, aggregation, and W&B rows. Validation execution remains controlled by `validation.enabled`. W&B detail/history/terminal output occurs only when detail and `wandb.enabled` are both true.
4. Files are exactly `diagnostics/learner/<learner-id>.debug.jsonl` and `diagnostics/syncer/<leader-owner-id>.debug.jsonl`. Each actor identity is one writer. A distinct `.debug.jsonl` suffix and diagnostics root separate these records from operational telemetry.
5. Use a private non-propagating stdlib `logging.Logger` and `FileHandler`, a per-instance `structlog` wrapper, and `orjson` serialization. Do not configure the root logger. Validate finite numbers before serialization; every successful emission is flushed as one UTF-8 JSON object plus newline.
6. Every row contains `timestamp`, `actor_kind`, `actor_id`, and `event_type`. Unix timestamps are seconds; durations are monotonic seconds; GPU memory is process-local `torch.cuda.max_memory_allocated` bytes. Enabled cycle tracking starts at Monitor construction and resets duration/peak after a successful local emission.
7. A `learner_cycle` row also contains `base_global_version`, `update_relative_path`, `steps_since_base_at_snapshot`, `tokens_since_base_at_snapshot`, `resume_cursor`, `completed_local_optimizer_steps`, `cycle_started_at`, `cycle_ended_at`, `cycle_duration_seconds`, `cycle_peak_gpu_memory_allocated_bytes`, `cycle_mean_loss`, and ordered `key_events`. Each key event contains `name`, `timestamp`, and only its applicable version/state fields.
8. Required Learner key-event names are `global_model_loaded`, `inner_cycle_completed`, `update_published`, and `state_transition`; transitions cover the visited `inner_training`, `declared_continuing`, `post_publish_wait`, `published_continuing`, `final_wait`, and completed/error boundaries. A final `learner_lifecycle` row may flush otherwise-unemitted terminal markers but is never an aggregation input.
9. Learner loss preserves the existing successful-step, example-weighted finite nonnegative formula and the one device-to-host transfer. It is collected only when detail is enabled. The Learner synchronously attempts its row after the SQLite contribution publication commit and before the following wait/global read. A failed publication emits nothing and does not reset. After a successful contribution, the publication loss accumulator resets even if the non-authoritative sink fails; a sink failure leaves the duration/peak window open and invalidates required formal detail evidence.
10. One `syncer_cycle` row is attempted for every committed target global step, after any due validation and before W&B. It contains `global/step`; the existing `merge/*`, `learning_rate/*`, and applicable `validation/*` fields; `train/mean_loss`; `learner/mean_cycle_peak_gpu_memory_allocated_bytes`; `learner/mean_cycle_duration_seconds`; `learner/source_count`; `learner/source_ids`; and the Syncer's `syncer/cycle_started_at`, `syncer/cycle_ended_at`, `syncer/cycle_duration_seconds`, and `syncer/cycle_peak_gpu_memory_allocated_bytes`.
11. For each frozen selected candidate, Syncer reads the newest complete `learner_cycle` matching exact learner ID and merge base. It never includes another base, an unselected/historical actor, malformed/truncated rows, or nonfinite values. The three means use `math.fsum(values) / count`. A temporarily absent post-commit row may be retried for at most one existing Syncer scan interval. Missing/invalid sources yield a diagnosed incomplete row, never a partial mean, and do not roll back the committed global.
12. If detail and W&B are enabled, W&B receives the same complete successful `syncer_cycle` row after local JSONL emission; it is not recomputed. No per-cycle W&B call occurs in the other flag combinations.
13. Delete `summary.json` behavior. After authority finalization, emit one `syncer_finalized` row with a new identity/timestamp plus `global/step`, `global_weights_path`, `finalized_at`, `training_time_seconds`, and final validation status. Copy the target-step `train/*`, `learner/*`, `merge/*`, `learning_rate/*`, and `validation/*` values exactly from the retained target `syncer_cycle`; do not aggregate or reread Learner files. A Syncer that itself committed the target uses its in-memory row; a fresh leader starting at the already-committed horizon must recover the unique complete target `syncer_cycle` from `diagnostics/syncer/*.debug.jsonl`. Missing or ambiguous recovery is diagnosed and invalidates required detail evidence rather than recomputing. The same values feed W&B terminal summary when both flags are enabled.
14. Remove `learner_contributions.cycle_mean_loss`, `run_state.final_mean_loss`, and `run_state.final_report_count` from DDL, DTOs, APIs, SQL, finalization, analysis, tests, current documentation, and Experiment 05 authority gates. Finalized authority retains `finalized_at` and `training_time_seconds`; SQLite never reads debug JSONL.
15. Experiment 05's loss threshold reads `train/mean_loss` from the complete `syncer_cycle` at configured target global step. Formal evidence requires detail true, W&B online, validation true, complete local rows/aggregates/order, no W&B failure, no `summary.json`, and absence of all three removed authority fields.

## Agreed implementation decisions

- Add direct exact dependencies `orjson==3.12.0` and `structlog==26.1.0`, matching the current Python 3.13 environment and current official releases. The repository has no lockfile; do not create one.
- Reuse existing actor identities and `RunPaths.diagnostics`. Keep `ActorTelemetryWriter` for always-on protocol/failure diagnostics.
- Remove `CycleLoss` from `learner_control.py`; Monitor becomes the one loss owner. Remove candidate-loss validation from merge because loss is no longer a merge input.
- JSONL and W&B failures are non-authoritative and reported best-effort through operational telemetry. Validation setup retains its current fatal boundary; a validation evaluation exception remains an explicit failed validation result.
- Historical `plans/DONE/new-design/` evidence is not rewritten as if it were current. Current Spec/consensus and current docs own the superseding schema and metric contract.

## Agreed validation obligations and oracles

- Rename the sole old Syncer observability test owner to `tests/runtime/test_monitor.py`; do not retain or run both files. Extend existing owners for config, Learner ordering, Syncer composition/startup, schema/authority/state/terminal, merge, clean-run/analysis as affected.
- Use injected clocks/CUDA seams, real `orjson` parsing, fake W&B, exact call-order spies, independent `math.fsum` means, malformed/truncated/wrong-base/unselected fixtures, and disabled-path sentinels.
- Run only affected tests plus Ruff, Experiment 05 validator, and PBS shell syntax from one recorded Miyabi interactive compute window. Expand only for an observed shared impact/failure.
- Create `C`, run candidate preflight from a clean detached checkout, create records-only `R`, submit exactly one formal Experiment 05 `normal` attempt, reconcile scheduler state, and read explicit published artifacts through the production evidence reader.
- Established online SDK success, exact local W&B call/event evidence, run-root SDK artifacts, finish success, and absence of SDK failures are sufficient; no remote W&B API readback is required.

## File ownership and integration order

- Coordinator: authoritative Spec; `reports/checked/debug-info/**`; consensus/integration review; exact staging/commits; PBS/job ledger; relocation.
- Code Agent: `pyproject.toml`; `configs/*.yaml` only as required; `fs_diloco/**`; all affected unit-test files including the Monitor test rename; Experiment 05 workload config; current runtime/schema documentation.
- Verification Agent: `do_experiments/full_protocol/experiment05/evidence.py`, `validate.py`, `README.md`, and `ADR.md` acceptance changes. It reviews Code-owned unit tests without editing them.
- Order: Code production/interface and unit tests; Verification binds the stable interface into Experiment 05 acceptance; Coordinator reviews integration/diff before validation.

## Persistence and external execution

- Append-only checkpoints `P`, `C`, records-only `R`, and `F` apply. No worker stages or commits.
- Candidate/preflight/formal work uses a clean detached checkout at exact `C`; evidence is create-only under this report package.
- One interactive allocation and one formal normal attempt are the planned external mutations. Every attempt is recorded before submission and reconciled to terminal/cleaned state.

## Accepted limitations

- Detail JSONL is deliberately non-authoritative. A missing row cannot invalidate a protocol commit, but it invalidates this task's formal debug evidence.
- Current-design-only schema means pre-change run databases are unsupported; no compatibility or migration layer is retained.

## Integration amendment — generated current API documentation

Accepted by all three roles on 2026-09-02T16:53:29+09:00 after integration review found
that the generated current API reference still exposed the three removed authority fields.

- Regenerate the current API reference after the source implementation is committed so its
  source revision and symbols are accurate.
- The existing generator's source digest computation cannot be executed because the repository
  prohibits SHA-256. Remove that computation, its generic documentation branch, the required
  manifest field, TypeScript type, rendered display, and README contract; do not add another
  digest or compatibility field. Increment the manifest schema version for the removed required
  field.
- Add generator coverage for `fs_diloco.observability.monitor`, then require the regenerated
  manifest to contain the new module and no obsolete module or removed authority field.
- Generate and validate this documentation only on the Miyabi compute allocation. A second
  generation must be byte-identical, and the website typecheck/build must pass.

## Role acceptance

- Coordinator: accepted coherent scope, adjustment, ownership, and lifecycle on 2026-09-02.
- Code Agent: accepted implementability after the post-commit ordering, detail/W&B gating, field-removal, dependency, and path corrections.
- Verification Agent: accepted independent testability after exact population/order/GPU/W&B/finalization and sole-test-owner corrections.
