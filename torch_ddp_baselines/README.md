# Standalone torch distributed baselines

This package exposes its own training entrypoint, strict configuration, artifacts,
health checker, and Miyabi launch scripts. Both baseline modes reuse the shared
local optimizer builder from `fs_diloco.modeling.training`, so parameter grouping
and scheduler semantics cannot drift from FS-DiLoCo.

The two supported modes are:

- `ddp`: PyTorch DDP synchronizes gradients once per accumulated optimizer step.
- `periodic_average`: ranks train independently and average one flattened BF16
  parameter vector at the configured interval while retaining local optimizer state.

Both modes support sole AdamW and official PyTorch Muon with fallback AdamW.

Run training through `python -m torch_ddp_baselines`. Validate a completed run
through `python -m torch_ddp_baselines.health`. The Miyabi submitter requires a
clean detached candidate plus a separate control worktree and submits both modes
from one explicit config:

```bash
CANDIDATE=/path/to/detached-candidate
CONTROL=/path/to/control-worktree
REPORT_ROOT="$CONTROL/reports/DOING/training-validation"

"$CANDIDATE/torch_ddp_baselines/scripts/miyabi/submit_5000steps.sh" \
  "$CONTROL" "$REPORT_ROOT" \
  "$CANDIDATE/torch_ddp_baselines/configs/gpt2_wikitext2_8n_5000steps.yaml"
```

The two `500steps` configs define the AdamW and Muon 100×5 gates. The
`5000steps` config defines the full Muon 200×25 workload. `PREPARE_ONLY=1`
exercises the same identity, config, path, and PBS construction without calling
`qsub` or creating run outputs.

Each run refuses to overwrite prior evidence and publishes a manifest, resolved
config, per-rank metrics/logs/heartbeats, synchronization metrics, final
safetensors checkpoint, summary, and terminal health result.
