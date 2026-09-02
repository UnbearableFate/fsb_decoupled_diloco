# Code first-pass implementation design

## Repository facts and scope

- `Config` has no debug switch; `orjson` and `structlog` are absent from `pyproject.toml`, and
  this repository has no `uv.lock`.
- Learner loss is currently accumulated by `CycleLoss`, committed in
  `learner_contributions.cycle_mean_loss`, consumed by Syncer W&B rows, and consumed again by
  `SyncerAuthority.finalize()` to make `run_state.final_mean_loss/final_report_count`.
- `SyncerObservability` currently owns validation, W&B, and the replace-in-place `summary.json`.
  `run_normal_syncer()` calls it only after the global pointer commit; validation precedes W&B.
- Actor telemetry is a separate, always-on per-attempt JSONL stream. Keep it for protocol and
  failure events; the requested detail stream is a second per-attempt file.

## Proposed current design

1. Add top-level `Config.detail_debug_info: bool = False`. Enable it only in Experiment 05's
   full `normal` configuration; keep ordinary repository configurations on the default.
2. Add the exact direct pins `orjson==3.12.0` and `structlog==26.1.0` to `pyproject.toml`; both
   match the current installed Python 3.13-compatible environment. Do not create a lockfile. Add
   one production module, `fs_diloco/observability/monitor.py`, containing the single `Monitor`
   class plus the existing validation evaluator and W&B identity helpers. Remove
   `fs_diloco/runtime/syncer_observability.py` rather than retain an alias or adapter.
3. `Monitor(runtime_run, actor_kind, actor_id, telemetry, device, ...)` owns:
   - a monotonic window start, successful-step weighted loss accumulator, wall-clock markers,
     and CUDA peak-memory reset/read for an enabled Learner;
   - a monotonic window and CUDA peak-memory reset/read, validation resources, W&B lifecycle,
     and selected-Learner debug readback for a Syncer;
   - one private stdlib `logging.Logger`/`FileHandler` wrapped by `structlog`, with an `orjson`
     renderer that produces one UTF-8 JSON object per line. Do not configure the root logger.
4. Use exact files
   `diagnostics/learner/<learner-id>.debug.jsonl` and
   `diagnostics/syncer/<leader-owner-id>.debug.jsonl`. Every row contains Unix `timestamp`,
   `actor_kind`, `actor_id`, `event_type`, and the applicable base/global version. Unique actor
   identities keep every process single-writer without another claim protocol.
5. Public calls stay narrow: `record_train_step(losses, examples)`, `mark(name, **fields)`,
   `write_learner_cycle(...)`, `start_syncer(prepared)`, `after_global_commit(...)`,
   `finalize(control)`, and `finish()`. When detail output is disabled, loss, marker, duration,
   GPU, local-detail, and per-cycle W&B-history calls are no-ops. Validation execution remains
   controlled only by `validation.enabled`; complete Syncer rows reach W&B only when detail and
   W&B are both enabled.

## Learner flow and record

- Construct the Monitor immediately before model loading and reset CUDA peak statistics after
  selecting the device, so the first window covers model setup through the first update. Later
  windows start immediately after each detail row.
- Replace `LearnerLoop.cycle_loss` calls with `monitor.record_train_step(...)`. Preserve the
  current example-weighted formula and the existing one-transfer validation of micro-batch
  losses; no per-step file write is added.
- Call `mark()` at actual boundaries: global load completed, inner cycle completed, declaration
  committed, every stable-state transition, immutable update payload published, contribution
  publication committed, post-publish wait boundaries, successor adoption/direct replace,
  final wait, and completion/error exit. Store markers as ordered objects with their own Unix
  timestamps inside the next aggregate row.
- After the immutable update payload and SQLite contribution publication both succeed, mark the
  transition to `POST_PUBLISH_WAIT` and synchronously write one `learner_cycle` row before any
  following wait or global-model read. The row contains base version, intended next global step,
  `cycle_mean_loss`, `cycle_peak_gpu_memory_bytes`, `cycle_duration_seconds`, snapshot
  step/token/cursor values, payload path, and markers. A failed publication emits no row and does
  not reset the Monitor window. A successful row closes the window only after the sink returns.
- `finish()` writes a marker-only `learner_lifecycle` row when final buffered transitions would
  otherwise have no following publication. Syncer aggregation reads only `learner_cycle` rows.

## Syncer flow, readback, validation, and W&B

- Pass the selected frozen candidates into the Monitor after `merge_once()` commits. Resolve
  each exact Learner filename and scan backward for the newest complete `learner_cycle` row
  matching that candidate's learner ID and base version; parse with `orjson`. Never glob an
  unrelated incarnation or use an incomplete JSONL tail. Because Learner detail follows SQLite
  publication, retry a temporarily missing/incomplete exact row only within one bounded existing
  Syncer scan interval; expiry is a detail failure and never changes committed protocol state.
- Build one canonical `syncer_cycle` row. It contains the means of the selected Learners' latest
  `cycle_mean_loss`, `cycle_peak_gpu_memory_bytes`, and `cycle_duration_seconds`, plus source
  count/IDs; existing merge count/token/step/duration and configured learning-rate fields; the
  Syncer's own `torch.cuda.max_memory_allocated` bytes and cycle duration; and due validation
  fields.
- Preserve the required order: global commit -> optional validation -> local Syncer JSONL row ->
  W&B history. Only when detail and W&B are both enabled does W&B receive the same complete
  metric/timestamp row, with `global/step` as the step axis. `summary.json` and all
  load/update/final-summary code are deleted. After authority finalization, write one
  `syncer_finalized` row carrying former terminal-summary fields, final validation status, and an
  unchanged copy of the target-step `syncer_cycle` aggregate; W&B terminal output, when enabled
  with detail, uses that same record and `finish()` remains Monitor-owned.
- Missing, malformed, mismatched, or non-finite Learner rows are not silently averaged. Record
  exact missing/invalid IDs, omit the three means, set a Monitor failure flag, and continue the
  already-committed protocol. The Experiment 05 acceptance oracle requires a complete source set
  and finite nonnegative means at every global step. JSONL/W&B failures remain non-authoritative
  and are mirrored to existing actor telemetry; validation setup remains pre-merge fatal and a
  validation evaluation failure remains an explicit failed validation result.

## Schema and interface removal

- Remove `cycle_mean_loss` from `fs_diloco/storage/schema.sql`, both contribution dataclasses,
  row decoding/queries, publication validation/recovery/SQL, merge test fixtures, and analysis
  serialization. A complete published contribution then consists of payload path, positive
  step/token snapshots, declaration time, and publication time.
- Remove `CycleLoss` from `learner_control.py`; Monitor becomes its sole owner. Remove candidate
  loss validation from `MergeService`/Syncer reporting because loss is no longer a merge input.
- Remove `run_state.final_mean_loss` and `run_state.final_report_count`, their DTO and finalized
  metric fields, finalization queries/checks, terminal service handling, analysis output, and
  Experiment 05 authority-loss assertions. SQLite finalization retains only `finalized_at` and
  authoritative `training_time_seconds`; it never reads a detail file.
- Repository-wide search must leave `cycle_mean_loss` only in the Monitor/debug contract and
  documentation that explicitly describes the new record.

## Resolved finalization contract

The adjusted Spec supersedes the old authority-loss contract. `SyncerAuthority.finalize()` no
longer selects or persists loss and report count, so default-disabled runs still finalize without
collecting detail statistics. Experiment 05 reads its loss gate from the complete
`syncer_cycle` row at the configured target global step. `syncer_finalized` copies that exact
aggregate without recomputation and adds terminal/validation facts; it is not an SQLite input.

## Validation and documentation impact

- Extend `tests/test_config.py`, `tests/runtime/test_learner_control.py`,
  `tests/runtime/test_syncer_composition.py`, `tests/runtime/test_syncer_startup.py`,
  `tests/storage/test_schema.py`, `tests/storage/test_authority_membership.py`,
  `tests/storage/test_state_machine.py`, `tests/test_merge.py`, and
  `tests/tools/test_analysis.py`.
- Replace `tests/runtime/test_syncer_observability.py` with one owner for the new Monitor module
  (same file may be renamed, not duplicated). Cover disabled no-op behavior, weighted loss,
  timestamps/window reset, CPU/CUDA peak seams, per-actor JSONL with real `orjson` parsing,
  latest exact-base Learner readback, malformed/incomplete tails, validation cadence, sink
  independence, W&B parity/order, finalization, and cleanup. Every changed test gets the required
  English behavioral docstring/comment.
- Update Experiment 05 `experiment.yaml`, config migration checks, evidence reader/oracles, and
  README/ADR: require detail output, online W&B, validation cadence, one complete Syncer row per
  global step, per-Learner files, timestamped markers, no `summary.json`, and local/W&B value
  equality. The loss threshold reads the complete target-step `syncer_cycle`; the terminal row
  must copy it exactly. Run only the requested `normal` scenario after focused compute-node unit
  checks.
- Update current runtime/schema/user documentation and generated API reference inputs. Treat the
  completed `plans/DONE/new-design` package as historical evidence; add an explicit supersession
  pointer rather than rewriting its recorded acceptance history, and remove the test that treats
  its old DDL block as the current executable schema fence.

## Assumptions

- "Each Learner" in Syncer statistics means the exact selected candidate set for that committed
  global step, not every registered or historical Learner.
- Debug rows use Unix seconds for timestamps and bytes for peak GPU memory; durations use
  monotonic seconds.
- No schema migration or compatibility path is added; run roots use only the new schema.
