# Experiment report: spec-new-design-review-01

## Result

The required Experiment 05 `normal` scenario is valid and passes every recorded product gate. It was run once from accepted candidate `9d4397c0799c085539fbc25d97c5e78fdcd83c01`; no other scenario or baseline substitutes for it.

| Field | Result |
| --- | --- |
| PBS job | `3270113.opbs` |
| Run ID | `experiment05_e1_normal_20260831_071255` |
| Validity | `true` |
| Product result | `PASS` |
| Final global version | `25` |
| Training time | `616.1573700904846` seconds (`< 1200.0`) |
| Final mean loss | `3.043891714644089` (`< 3.15`) |
| Final report count | `8` |

The allocation used nine requested nodes, MPI exited successfully, every rank wrapper and actor process group completed, all nine actor attempts were recorded, all committed selections stayed within configured quorum, the run finalized, and the final Syncer exit was zero. The immutable formal object is `formal/20260831_071255_e1_normal.json`.

## Result reading and integrity

Allocation `3270186.opbs` read the formal object through `read_immutable_json` and read the explicit run root through `read_finalized_metrics` and `summarize_run`. The persisted metric tuple exactly matched the formal object, and the summary assertions confirmed eight learners, global version 25, and terminal state. See `preflight/formal-readback.log`.

## Invalid attempts and execution problems

There were no invalid formal runs. Candidate `793c64aa553e4112e4faa730ee3bd142444fd782` was rejected before submission because the first prepare-only host gate excluded allocated compute nodes. The replacement kept formal submission login-only, required a PBS compute allocation for prepare-only mode, and passed the same-entry preflight. Earlier Ruff formatting differences were corrected and the narrowed checks then passed. Both non-formal issues are retained in `failures.md`.

## Validation and evidence reuse

Focused validation on `mg0006` passed Ruff and 36 affected tests. The accepted detached candidate passed the executable Experiment 05 preflight. No historical experiment result or baseline was reused to satisfy the formal requirement.

## Limits and compatibility

The report supports only the requested single-run acceptance decision; it makes no variability claim. Removed helpers and the old two-argument Experiment 05 submission interface are intentionally unsupported under the current-design-only contract. No `website/` content changed.
