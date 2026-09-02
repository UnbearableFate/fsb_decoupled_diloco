# Experiment 05 AdamW performance report

## Result

The objective is achieved by candidate
`34877d4170cd604970a2e12cf6a4b6f179aa9e74` on the sixth distinct valid
attempt. The exact `submit.sh normal adamw` run is valid and product-PASS with
validation and detail output enabled and W&B disabled. Its final validation loss
and production training time are both strictly below the locked baseline.

| Metric | Baseline `6fa11710` | Accepted `34877d4` | Delta | Ratio |
| --- | ---: | ---: | ---: | ---: |
| Final validation loss | 3.0685916471481325 | 3.0684180855751038 | -0.00017356157302872433 | 0.9999434393386327 |
| Training time (seconds) | 623.1617541313171 | 596.082142829895 | -27.07961130142212 | 0.9565448118054503 |

The acceptance score is the maximum ratio, `0.9999434393386327`, which is
strictly below `1.0`. This corresponds to a `0.005656%` lower loss and a
`4.345519%` shorter training time for this formal run. The run reached G=25 with
eight terminal Learner slots, every formal validity condition true, all product
gates true, and PBS exit 0.

Formal evidence is `formal/20260903_054745_e1_adamw_normal.json`; production
readback and comparison are `formal/readback-attempt06.log`. Baseline evidence is
`formal/20260903_013919_e1_adamw_normal.json` with
`formal/readback-baseline.log`.

## Valid attempts

| Attempt | Intervention | Candidate | Loss | Time (s) | Score | Decision |
| --- | --- | --- | ---: | ---: | ---: | --- |
| 01 | Remove producer self-readback and duplicate device anchor clone | `94128fe` | 3.070099153518677 | 668.901082277298 | 1.0733988051139967 | Unsuccessful |
| 02 | Overlap adapter work with successor publication | `a84fa73` | 3.080410051345825 | 655.9083378314972 | 1.0525490909592623 | Unsuccessful; overlap schedule superseded |
| 03 | Remove duplicate trusted reads while retaining the fixed optimizer schedule | `105dc4b` | 3.069300036430359 | 625.6419010162354 | 1.003979940791417 | Unsuccessful |
| 04 | Publish bootstrap requests before timed MPI startup | `1db8cff` | 3.070951371192932 | 615.5385682582855 | 1.0007689925269114 | Unsuccessful; time improved |
| 05 | Remove duplicate process-local adapter value scans | `0c3e33d` | 3.0696551251411437 | 621.6372404098511 | 1.0003465687570385 | Unsuccessful; time improved |
| 06 | Convert and copy each flat slice directly into its parameter | `34877d4` | 3.0684180855751038 | 596.082142829895 | 0.9999434393386327 | Accepted; first strict success |

The baseline is excluded from the attempt count. Invalid and infrastructure runs
are also excluded. Execution stopped at the first valid success as required; no
best-result fallback was used.

## Retained design

- One-time producer and publication boundaries own full-value validation;
  process-local trusted consumers avoid duplicate whole-vector scans.
- Allocation-owned bootstrap manifest publication completes before timed MPI
  actor startup; rank wrappers validate and consume the immutable manifest.
- Flat-vector installation reshapes each indexed source slice and lets blocking
  `copy_` perform destination device and dtype conversion directly. The
  representative 148-tensor, 124,439,808-element benchmark reduced median
  installation latency from `0.0028369630` to `0.0015161705` seconds.
- Parameter name, total-size and shape validation; create-only publication;
  bounded recovery; terminal ownership; locked workload; and numerical adapter
  formulas remain unchanged.

The measured slower CPU-packing alternative was rejected before candidacy: its
median transfer latency was `1.3459` times the retained direct slice-transfer
path. It consumed no valid attempt and is absent from the current design.

## Validation and execution evidence

Affected validation used persistent interactive Miyabi allocations and the
existing behavior owners. The accepted candidate passed Ruff check and format
check, all 6 parameter-index tests including exact float32-to-bfloat16 conversion,
all 11 Experiment 05 static checks, `git diff --check`, the baseline-config lock,
and all 13 detached-candidate preflight checks. Evidence is
`validation/interactive-11.log` and
`preflight/candidate-34877d4-validation.json`.

The full ledger in `jobs.csv` records the valid baseline, six valid attempts,
four invalid attempt executions, one canceled pre-start baseline allocation,
three rejected interactive submissions, every validation allocation, scheduler
terminal state, evidence locator, and classification. `failures.md` records the
diagnoses and corrective contracts. No invalid metric was used for scoring.

## Limitations and compatibility

The accepted comparison is a single formal run, because the authoritative
stop-first rule prohibited another attempt after success. The loss improvement is
strict but small and no repeat-run variance estimate is claimed. The runtime and
microbenchmark evidence support the removed-copy performance mechanism, while the
end-to-end loss outcome should not be generalized beyond this locked workload.

This task intentionally keeps only the current design. No compatibility shim,
legacy metadata, alternate configuration, or old run-layout reader was added.
Package relocation and post-move validation are complete. There is no remaining
implementation, experiment, compatibility, or user-decision work. Finalization
commit `F` is identified in the external handoff rather than recursively inside
the commit that contains this report.
