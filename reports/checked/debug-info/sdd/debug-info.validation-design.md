# Debug information: independent validation design

## Basis

Derived from `plans/DONE/debug-info/debug-info.md` without reading the Coordinator shadow, Code
design, implementation changes, or implementation tests. Repository inspection was limited to:

- config: `fs_diloco/core/config.py`, `tests/test_config.py`;
- current telemetry/W&B/summary: `fs_diloco/observability/logging_utils.py`,
  `fs_diloco/runtime/syncer_observability.py`, and its existing runtime tests;
- database and formal metrics: `fs_diloco/storage/{schema.sql,authority.py}`,
  `fs_diloco/tools/analysis.py`, and their existing test owners;
- Learner state names/boundaries: `plans/DONE/new-design/01-learner.md` sections 5, 7, 12;
- Experiment 05 normal config, launcher, validator, evidence builder, and production metric reader.

The adjusted Spec freezes one Learner row per committed local update
`(learner_id, base_global_version)`, one `syncer_cycle` per committed target global step, and
`diagnostics/{learner,syncer}/<actor-id>.debug.jsonl`. Remaining JSONL field names must be fixed in
consensus without changing these observable coordinates.

## Acceptance matrix

| Area | Setup and action | Expected result and independent oracle | Test owner |
| --- | --- | --- | --- |
| Config | Load default, explicit true/false, and a non-boolean. Resolve Experiment 05 full config. | Default is `False`; only booleans pass; canonical/resolved config retains the field; full `normal` is explicitly true with W&B online and validation. | Extend `tests/test_config.py`. |
| Disabled path | Construct Monitor with sentinel clock/CUDA/stat callbacks, then exercise Learner and Syncer boundaries with the switch false, including independently enabled validation/W&B flags. | No detail file, metric sampling, milestone accumulation, or per-cycle W&B row; sentinels remain untouched. Validation still executes when its own flag is true, and protocol finalization remains valid without loss/count authority fields. | Monitor owner plus existing role integration owners. |
| Monitor sink | Emit deterministic Learner and Syncer records. | stdlib `logging` dispatches, `structlog` binds/processes, and `orjson` serializes exactly one UTF-8 JSON object plus newline. Reserved identity/version/timestamp fields cannot be overridden. `orjson` and `structlog` are runtime dependencies and import in actor jobs. | `tests/runtime/test_monitor.py`, renamed from the superseded Syncer-observability owner. |
| File identity | Start two Learners and two Syncer owner attempts; attempt a duplicate writer claim. | Exact paths are `diagnostics/{learner,syncer}/<actor-id>.debug.jsonl`; no collision with operational telemetry or another actor/attempt; second writer fails explicitly. | Monitor owner. |
| Learner values | Feed known successful-step losses/example counts, CUDA allocated-memory peaks, failure/incomplete steps, and deterministic clocks. | `cycle_mean_loss` is the independently computed example-weighted mean; invalid/incomplete steps do not count; peak equals cycle-local `torch.cuda.max_memory_allocated` bytes and duration covers exactly the cycle; all values are finite/nonnegative. | Monitor owner; extend `tests/runtime/test_learner_control.py` only for loop integration. |
| Learner window/order | Drive startup, two publications, and publication failure using spies for authority commit, wait, and next global read. | First window is startup to first successful emission; later windows are previous emission to current emission, with no gap/overlap. Exactly one row is written synchronously after SQLite contribution commit and before the next wait/global acquisition. Failed publication neither emits nor resets. | Existing Learner behavior owner. |
| Learner milestones | Visit ordinary, direct-replace, post-publish, final-wait, and error paths with deterministic wall times. | A row contains global load, inner completion, update publication, and every visited state transition named by the referenced Learner design. Times lie within the cycle; ordinary order is load <= inner complete <= publish <= row timestamp. | Existing Learner behavior owner. |
| Syncer window/order | Commit non-validation-due and validation-due globals with spies, deterministic CUDA peaks/clocks, and a fake W&B run. | One local row after global publication; if due, after validation; W&B logging follows local emission. Startup/previous-emission windows yield the Syncer's own cycle peak allocated bytes and duration in addition to Learner means. | `tests/runtime/test_monitor.py`. |
| Learner aggregation | Give selected and unselected Learners multiple rows, including stale-base rows, then merge a known frozen selection. | For each exact selected candidate, use the newest complete row matching learner ID plus merge base. Means equal independent `math.fsum(values)/count`; other bases, unselected/historical actors, and invalid/partial rows never enter an average. | Monitor owner. |
| Current W&B fields | Exercise all four detail/W&B flag combinations with and without due validation. | The local row includes global step, `merge/learner_count`, token/step counts, merge duration, configured learning rates, Syncer own peak/duration, Learner means, and due validation results. A per-cycle W&B call occurs only when both flags are true and receives that complete canonical row once without recomputation; validation execution depends only on its own flag. | `tests/runtime/test_monitor.py`. |
| W&B lifecycle | Start online with a fake run, then fail init/log/summary/finish individually. | Stable identity, run-root directory, online mode, and metric-step mapping are preserved. Agreed failures are flagged without changing a committed global; formal evidence rejects any required W&B failure. | `tests/runtime/test_monitor.py`. |
| Summary migration | Exercise global 1, a validation-due target global, and finalization while making every aggregation callback fail if called during finalization. | `summary.json` is absent. Validation lives in `syncer_cycle`; `syncer_finalized` copies former terminal fields, final validation status, and the target-step debug statistics exactly from the retained target row without recomputation. Full validation cadence is 5/10/15/20/25. | `tests/runtime/test_monitor.py`; Experiment 05 evidence reader. |
| DB removal | Initialize a fresh DB, inspect both tables, publish/scan/merge, and finalize. | `learner_contributions.cycle_mean_loss`, `run_state.final_mean_loss`, and `run_state.final_report_count` are absent from schema, DTOs, APIs, SQL, merge, finalization, and current docs; remaining publication/finalized shapes are valid without compatibility paths. | Revise existing schema/authority/merge/terminal owners. |
| Formal metrics | Finalize once with detail false and once with detail true; read target-step and finalized debug rows explicitly. | `run_state` remains authoritative for finalized/training time only. Experiment 05 loss is the finite selected-Learner mean copied from the complete target-global `syncer_cycle`; `syncer_finalized` preserves it bit-for-bit and the production readers do not query removed fields. | State-machine, terminal, analysis, and Experiment 05 owners. |

Rename `tests/runtime/test_syncer_observability.py` to the sole
`tests/runtime/test_monitor.py` owner when its production module is replaced. Do not retain,
create, or run both files; keep Learner/Syncer/serialization Monitor behavior in that one owner.

## Boundary and failure oracles

- Config: strict bool, false default.
- Metrics: empty cycle, one-value average, zero duration/peak, finite positives, NaN, and both
  infinities. Nonfinite inputs must not silently become JSON `null`.
- Input selection: two rows for one Learner, wrong-base latest row, missing expected Learner,
  malformed JSON, and a truncated final line.
- Identity: duplicate actor/version emission, duplicate writer, multiple Syncer owner files after
  restart.
- Ordering: update/global commit failure before emission; validation success/exception at a due
  version.
- Sinks: local debug write and every W&B lifecycle failure. If detail is best-effort, require an
  explicit failure diagnostic while formal Experiment 05 treats missing detail as invalid.

GPU usage is process-local `torch.cuda.max_memory_allocated` bytes, reset only after a successful
emission. The Syncer oracle checks both its own value and the mean of selected Learner values.

Repository-wide search is a final consistency check, not the primary oracle: remove SQL/DTO/docs
that claim any of the three removed authority fields exist while retaining legitimate debug-field
references. Update hard-coded fixtures in their current owners, notably schema, authority
membership/operational, state machine, merge, clean-run, and analysis tests.

## Focused validation on Miyabi

The Coordinator creates the pending `jobs.csv` row/lease before one continuous interactive
window. On the login host record `hostname`, PBS variables, `qstat --rsc -x`, `qstat --limit`, and
`qstat --rscuse`; request one suitable one-node `qsub -I`. On entry confirm `mg*`, `PBS_JOBID`,
`PBS_NODEFILE`, working directory, remaining walltime, and modules, then activate `.venv`. No
project runtime, pytest, or Ruff runs on the login node.

Initial checks, narrowed further if the final diff permits:

```text
pytest tests/test_config.py tests/runtime/test_monitor.py \
  tests/runtime/test_learner_control.py \
  tests/storage/test_schema.py tests/storage/test_authority_membership.py \
  tests/storage/test_authority_operational.py tests/storage/test_state_machine.py \
  tests/test_merge.py tests/tools/test_analysis.py
ruff check <changed production Python> <changed tests> \
  do_experiments/full_protocol/experiment05
python do_experiments/full_protocol/experiment05/validate.py
bash -n scripts/miyabi/agent/*.pbs
bash -n do_experiments/full_protocol/experiment05/run_experiment.pbs \
  do_experiments/full_protocol/experiment05/submit.sh
```

Expand to Syncer composition, terminal service, clean-run, or run-initializer tests only when
their owners change or a focused failure proves wider impact. Never run the removed
`tests/runtime/test_syncer_observability.py`, run both owners, or run the full suite for
source-identity alignment.

## Candidate preflight

After checks pass, create `C` and a clean detached candidate worktree. From an interactive compute
allocation:

1. prove exact `HEAD == C`, clean status, and detached HEAD;
2. run the candidate Experiment 05 validator with explicit control/report roots and preserve its
   JSON as `NON_FORMAL` preflight evidence;
3. require it to import the two new dependencies, resolve full `normal` with detail enabled,
   exercise the production detail reader on bounded JSONL, build the actual MPI command, and run
   prepare-only submission without calling `qsub` or creating run/log/formal evidence;
4. reject source, config, dependency, harness, reader, or path defects.

Preflight proves wiring only, not GPU peaks, distributed ordering, W&B delivery, or product gates.

## Formal Experiment 05 `normal`

Before first formal submission, create records-only `R`. Pre-create one `jobs.csv` attempt with
exact `C`, command, 9-node/one-rank-per-node resources, walltime, one-attempt limit, paths,
production readers, correlation token, and create-only evidence namespace. Submit the existing
full `normal` command once from the detached candidate:

```text
do_experiments/full_protocol/experiment05/submit.sh normal \
  <control-worktree> <active-report-root>
```

Record job/run/log/evidence identities. Use bounded `qstat` plus historical reconciliation; an
ambiguous response is not retried. After terminal scheduler state, read the explicit evidence and
run root through production readers.

Formal acceptance requires `status=PASS`, valid/product gates, final horizon, nine terminal
wrappers, final Syncer exit zero, authoritative finite accepted training time, target-step debug
loss strictly below the Experiment 05 threshold, and exact `C`, plus:

- resolved detail true, W&B online, validation true with rows at 5/10/15/20/25;
- eight distinct Learner detail files and one Syncer file with the agreed marker;
- every line parses, has finite timestamp/metrics, and has required identity/version fields;
- every committed Learner publication has one matching Learner row and global steps 1..25 each
  have one Syncer row;
- SQLite publication/Learner detail/next-wait-or-read and
  global-publication/validation/Syncer-detail/W&B ordering satisfy the unit-tested boundaries;
- independently recomputed selected-Learner means equal each Syncer row, every Syncer row has its
  own peak allocated bytes/duration, and local/W&B metric payloads match exactly;
- W&B identity is correct, no SDK failure exists, `finish()` succeeds, and run-root W&B artifacts
  exist;
- `syncer_finalized` matches final authority/global facts and exactly copies target-step debug
  statistics without recomputation; `summary.json` is absent; formal DB introspection confirms all
  three authority fields are absent.

Any readback, count, aggregate, ordering, summary-residue, or W&B-parity failure makes the attempt
invalid even if product metrics pass. Preserve it unchanged. Final completion also requires a
requirement-by-requirement evidence audit, terminal job/allocation reconciliation, post-relocation
gate from final paths, and then `F`.

## Independent testability

Accepted. The adjusted constraints remove the prior authority/debug contradiction and fix every
material oracle: post-commit Learner ordering, exact selected/base-matched aggregation, allocated
bytes, dual-gated W&B rows with independently controlled validation, target-step loss ownership,
and copy-only `syncer_finalized`. No executable check is needed before the consensus interface and
exact JSONL field names are recorded.
