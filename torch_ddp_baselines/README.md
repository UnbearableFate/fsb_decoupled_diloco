# Standalone torch distributed baselines

This package exposes its own training entrypoint, strict configuration, artifacts,
health checker, and Miyabi launch scripts. Both baseline modes reuse the shared
local optimizer builder from `fs_diloco.modeling.training`, so parameter grouping
and scheduler semantics cannot drift from FS-DiLoCo.

The two supported modes are:

- `ddp`: PyTorch DDP synchronizes gradients once per accumulated optimizer step.
- `periodic_average`: ranks train independently and average one flattened BF16
  parameter vector every 200 optimizer steps while retaining local optimizer state.

Both modes support sole AdamW and official PyTorch Muon with fallback AdamW.

Run training through `python -m torch_ddp_baselines`. Validate a completed run
through `python -m torch_ddp_baselines.health`. On Miyabi, submit both pinned
GPT-2/WikiText-2 8-node, 5,000-step experiments with:

```bash
bash torch_ddp_baselines/scripts/miyabi/submit_5000steps.sh
```

Each run refuses to overwrite prior evidence and publishes a manifest, resolved
config, per-rank metrics/logs/heartbeats, synchronization metrics, final
safetensors checkpoint, summary, and terminal health result.
