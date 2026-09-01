# Training validation final report

## Result

The objective is achieved at candidate
`37a2b9649a1e9aef4ee935fd507babccd8b5f3e1`. All current `OPT-*`, `MUON-*`,
`OBS-*`, `EVAL-*`, `SUM-*`, and `VAL-*` requirements have direct PASS evidence.
The required short matrix, three full Muon training runs, six actual evaluations,
and both create-only CSV packages are valid.

## External-agent modification audit

The externally produced observability change at `5a68458` did not remove existing
training, authority, recovery, or terminal behavior. Its optional W&B and validation
paths passed 158 affected tests, a real offline W&B run, GPU validation, the 100×5
distributed gate, and the full online run. Two integration defects were exposed only
at later actual-evaluation boundaries and were repaired at their shared sources:

- harness `0.4.12` requires the official request-cache mapping rather than a boolean;
  the canonical YAML and actual prepare-only parser now enforce that shape;
- WikiText reports unavailable standard errors as `"N/A"`; the CSV publisher now
  writes the contract's empty optional field while retaining strict finite checks for
  actual numeric standard errors.

An uncommitted external edit also removed the repository's Miyabi skill-usage policy
from `AGENTS.md`. That policy was restored. No unrelated external work was reverted.

## Implementation scope

- Both baselines now use the shared optimized hot-path behavior: scalar loss checks,
  one accumulated host materialization, cache-free forwards, canonical compile/model
  identity, device-resident clipping, buffered metrics, and no mandatory per-step CUDA
  synchronization.
- FS-DiLoCo and both baselines use one mixed official `torch.optim.Muon` plus fallback
  AdamW interpretation, grouping invariant, dual optimizer/scheduler step boundary,
  and resolved configuration vocabulary.
- FS-DiLoCo has opt-in W&B and validation with stable Syncer ownership, run-root
  storage, offline/online modes, one post-commit row per global version, independent
  validation cadence, atomic summaries, and non-authoritative failure handling.
- Evaluation uses pinned `lm-eval[hf]==0.4.12`, one official YAML suite, explicit run
  manifests, read-only production readers, current-global FS export, create-only raw
  packages, and a stable long-form CSV publisher.

No legacy FS reader, compatibility shim, parallel configuration form, checkpoint
migration, or alternate result discovery path was added. `DA-002` deliberately
replaced the unreadable obsolete FS input with the valid current-format G3 run.

## Validation by evidence class

- Static and affected tests: compute allocations passed Ruff, Python/Bash syntax,
  production config/validator checks, and the directly affected owners. The largest
  gate passed 158 tests; the final evaluation correction passed all five evaluation
  tests and the actual retained-result summarizer.
- Single-node GPU: the installed official Muon completed a real CUDA step; compiled
  GPT-2 parameter identity passed; W&B offline and validation executed against real
  runtime objects; current-global export reloaded; and an actual one-sample harness
  probe crossed model loading, inference, and raw publication.
- Eight-training-node short runs: both 500-step AdamW baselines and both 500-step
  Muon baselines passed exact health counters. The nine-node FS 100×5 run finalized
  at global version 5 with offline W&B rows 1 through 5 and validation exactly at
  versions 2, 4, and 5.
- Full training: the three jobs below used the same frozen training candidate
  `9300689d27337ba84b90e84e9915098976a75e23` and all exited 0.
- Actual evaluation: six complete checkpoints ran the same five-task, 0-shot,
  no-chat-template YAML with no limit. All six jobs exited 0 and retained raw JSON,
  resolved YAML, stderr/stdout, positive sample counts, and five sample logs.

## Full training results

| System | PBS job | Nodes | Terminal evidence | Result |
| --- | --- | ---: | --- | --- |
| DDP Muon | `3278688.opbs` | 8 | 5,000 steps/rank; 81,920,000 tokens/rank; sync steps 1–5,000; tail-window loss `0.010724274541862542` | valid, PASS |
| Periodic-average Muon | `3278689.opbs` | 8 | 5,000 steps/rank; 81,920,000 tokens/rank; 25 averages at 200–5,000; tail-window loss `0.08625015875906683` | valid, PASS |
| FS-DiLoCo Muon normal | `3278699.opbs` | 9 | global version 25; loss `0.4016781498247354`; training time `769.7066898345947` s; W&B rows 1–25; validation 5,10,15,20,25 | valid, PASS |

The FS result satisfies the strict persisted gates: finite loss `< 3.15`, finite
training time `< 1200`, exact terminal version, finalized authority state, online
W&B identity, and complete validation/W&B parity.

## Actual evaluation results

The table is a compact projection of `g7/final-runs.csv`; exact values and all 66
published rows remain in `g7/metric-summary.json` and the CSV.

| System | Optimizer | WikiText word PPL | LAMBADA acc | HellaSwag acc_norm | PIQA acc | ARC-Easy acc_norm |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| DDP existing | AdamW | 41.3243 | 0.3161 | 0.3174 | 0.6262 | 0.3986 |
| DDP full | Muon | 48977.7579 | 0.0309 | 0.2649 | 0.5462 | 0.3148 |
| FS existing G3 | Muon | 1519.3226 | 0.0491 | 0.2799 | 0.5555 | 0.3266 |
| FS full G4 | Muon | 171404.0044 | 0.0124 | 0.2716 | 0.5348 | 0.2689 |
| Periodic existing | AdamW | 39.9938 | 0.3317 | 0.3144 | 0.6213 | 0.4036 |
| Periodic full | Muon | 11511.3017 | 0.0662 | 0.2776 | 0.5490 | 0.3274 |

The full-Muon scores are materially worse than the older AdamW inputs, despite
valid training completion and low training losses. The authoritative input defines
no evaluation-quality threshold and explicitly states that the reference Muon
configuration is not claimed optimal. These measurements therefore satisfy the
actual-evaluation requirement but are an important quality risk for any follow-up
hyperparameter or generalization work; this report does not reinterpret them as a
passing quality comparison.

## CSV and readback

- `g6/existing-runs.csv` contains 33 unique rows for exactly the three explicit
  existing inputs.
- `g7/final-runs.csv` is a separate create-only artifact with 66 unique rows for all
  six inputs; it did not overwrite the G6 CSV.
- Both CSVs use the fixed 25-column schema, stable identity sort, finite values,
  positive sample counts, and package-relative raw paths.
- Independent readback verified every metric, optional standard error, sample count,
  training/evaluation identity, and unique raw JSON. The final readback also proved
  that all 33 G6 rows were preserved.

## Invalid runs and execution problems

The retained failures are fully classified in `failures.md`. They include two DDP
compiler harness failures, one rendezvous infrastructure failure, one incorrect
remote compiler export, three first-candidate cache-configuration failures, the
initial unavailable-standard-error summary failure, and several corrected validation
or preflight command mistakes. None substitutes for a valid requirement result.
Failed packages remain immutable and excluded; every required final scenario has a
separate valid replacement.

## Risks, retention, and compatibility

All task-owned PBS jobs are terminal; no queued or running task job remains. Large
sample JSONL files and reproducible request caches remain on Miyabi shared storage in
the checked report tree but are intentionally ignored by Git. Raw result JSON,
resolved configs, commands, evaluation records, CSVs, and readback evidence are
tracked. A fresh Git checkout alone therefore does not contain the large sample logs
or request caches.

There is no accepted product limitation, unresolved implementation failure, deferred
required experiment, or remaining workflow action. The only follow-up-worthy result
is the measured Muon generalization regression, which requires a separately scoped
hyperparameter or training-quality objective rather than a compatibility workaround.
