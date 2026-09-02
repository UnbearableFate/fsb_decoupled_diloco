# Coordinator shadow — debug-info

This is the Coordinator's independent first pass. Consensus, once accepted, is authoritative for execution.

## Scope and non-goals

- Add the default-false `detail_debug_info` runtime switch and one Monitor-owned detail pipeline for Learner and Syncer.
- Emit identity-specific JSONL rows with timestamps and one actor-cycle window per emission; mirror the complete Syncer row to W&B when enabled.
- Move Syncer summary/W&B row construction into Monitor, remove `summary.json`, and remove `cycle_mean_loss` from `learner_contributions` and its authority interfaces.
- Update the existing unit-test owners and the Experiment 05 normal harness/evidence for detail debug, online W&B, and validation.
- Do not change quorum, merge weights, recovery, fencing, model retention, or unrelated operational telemetry.

## Invariants and system shape

- `detail_debug_info=false` is a true fast path: no detail file/handler, no GPU peak reset/read, no Learner loss accumulation, no detail-file scan, and no detail W&B rows.
- Operational `ActorTelemetryWriter` remains separate; detail files live below `diagnostics/{learner,syncer}/` and use `<actor-id>.debug.jsonl`, so they cannot be confused with `metrics/*` actor telemetry.
- One `Monitor` owns detail collection, cycle boundaries, JSONL serialization, Syncer row construction, validation lifecycle, and W&B lifecycle. Runtime code records named boundary timestamps through its narrow methods instead of constructing payload dictionaries.
- The JSONL path is single-writer per immutable actor identity. Each row carries `timestamp`, actor kind/ID, cycle start/end/duration, global/base version, peak CUDA allocation, and actor-specific fields.
- Learner emission occurs only after both immutable payload publication and authority publication commit, and before the configured post-publication wait/following authority observation. A successful emission resets the Monitor cycle; publication failure does not emit or reset.
- Syncer emission occurs after the global pointer commit and any due validation, and before W&B history logging. The exact local row is passed unchanged to W&B apart from transport mechanics.
- Syncer aggregates the latest committed detail row for each frozen selected Learner for that global step. Selection keeps the debug aggregate aligned with the merge that produced the reported global version and replaces the removed candidate-loss field without adding a second transport.
- Debug and W&B failures remain non-authoritative and cannot roll back protocol commits. They are diagnosed through operational telemetry and make required experiment evidence invalid.

## Implementation direction

- Add top-level `Config.detail_debug_info: bool = False`; set it explicitly true only in Experiment 05 full `experiment.yaml` for the required formal normal run. Canonical non-formal configs may state false explicitly for discoverability if repository config checks require exact leaves.
- Add `fs_diloco/observability/monitor.py`. Use a uniquely named non-propagating stdlib `logging.Logger`/`FileHandler`, a per-instance `structlog` wrapper, and `orjson` serialization. Avoid process-global structlog configuration.
- Move `evaluate_validation` and `wandb_identity` with the Syncer monitoring lifecycle from `syncer_observability.py`; remove the superseded module instead of retaining an alias.
- Make the Monitor disabled state avoid constructing an output handler and make every hot-path method return immediately. Enabled Learner methods own loss accounting and CUDA peak-memory reset/read. Runtime state boundaries provide named timestamps; Monitor owns cycle grouping and emission.
- Remove the loss field from `schema.sql`, `LearnerContribution`, `SyncerContribution`, queries, publication transaction, merge validation, finalization queries, tools, tests, and experiment snapshots. Update all positional SQL fixtures repository-wide.
- Replace `summary.json` reads/writes with Syncer debug rows. Final validation status and terminal fields are written as Monitor detail rows and W&B summary/history from the same in-memory source.
- Extend existing test owners for config, learner runtime, authority/schema/state machine, merge, terminal, analysis, Syncer composition, and Experiment 05 evidence. A genuinely new `monitor.py` may have one corresponding new test file under the existing observability test area.
- Add direct `orjson` and `structlog` project dependencies at versions verified against the project environment and current official APIs; no new logging framework or custom sink layer.

## State, failure, and finalization risk

- Current `SyncerAuthority.finalize` derives required `run_state.final_mean_loss` from the column the Spec explicitly removes. The latest Spec also says Learner loss is collected only when detail debug is enabled, while the switch defaults false. The existing contract therefore cannot remain unchanged.
- Recommended current-design resolution: allow finalized runs with nullable `final_mean_loss`/`final_report_count` when detail debug is disabled; when enabled, obtain the latest selected/terminal Learner detail rows through Monitor and pass the validated aggregate into fenced finalization so Experiment 05 retains a formal `run_state` metric. This requires explicit consensus because it changes the finalized-state interface beyond the named table column.
- A restarted Syncer at/after the horizon must rebuild the enabled final aggregate from Learner detail files selected by terminal participant identities; process memory alone is not sufficient.
- Missing/malformed Learner detail rows do not change protocol correctness, but an enabled run cannot claim complete debug output or a formal loss result. The Monitor records an operational failure and Experiment 05 validation fails rather than inventing values.

## Validation implications

- Unit oracles need injected wall/monotonic clocks, fake CUDA memory hooks, deterministic JSONL reads, fake W&B, and call-order traces around publication/validation/W&B.
- Schema and authority tests must prove the column and every API/query dependency are gone, not merely that new inserts pass.
- The disabled path must prove no file creation, W&B import, GPU statistic call, or loss collection.
- Focused checks and candidate preflight run in one recorded Miyabi interactive allocation. The sole required formal scenario is Experiment 05 `normal`, from a clean detached `C`, with enabled detail debug, W&B online, validation, terminal reconciliation, explicit artifact readback, and output-content checks.

## Open decisions for three-role consensus

1. Whether disabled runs may finalize with null loss/report fields, or whether the user intends some non-debug loss source despite the explicit only-when-enabled wording.
2. Whether “each Learner's latest row” means the frozen selected Learners (recommended for per-global merge alignment) or every Learner identity with a file, including stale/non-selected actors.
