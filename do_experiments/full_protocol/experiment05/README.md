# Experiment 05：当前四表协议的正式系统实验

Experiment 05 在一个 9 节点 PBS allocation 中运行 8 个 Learner 和 1 个初始 Syncer。实验使用当前生产入口、四表 authority、直接 leader lease，以及 allocation-local replacement。实验 harness 只负责编排进程和记录诊断证据，不参与生产恢复决策。

正式运行包含以下 7 个场景，并且必须按表中顺序执行：

| 顺序 | 场景 | Learner 启动方式 | 故障 | quorum |
|---:|---|---|---|---|
| 1 | `normal` | 8 个同时启动 | 无 | `4..8` |
| 2 | `stagger_4_4` | 4 个启动，30 秒后再启动 4 个 | 无 | `4..8` |
| 3 | `stagger_3_3_2` | 3 个启动，30 秒后再启动 3 个，60 秒后再启动 2 个 | 无 | `4..8` |
| 4 | `learner_failure_simultaneous` | 8 个同时启动 | rank 0 Learner 被终止并在 allocation 内替换 | `4..4` |
| 5 | `learner_failure_staggered` | `4 + 4` | rank 0 Learner 被终止并在 allocation 内替换 | `4..4` |
| 6 | `syncer_failureous` | 8 个同时启动 | 初始 Syncer 被终止，30 秒后启动 successor | `4..4` |
| 7 | `dual_syncer` | 8 个同时启动 | candidate 与初始 Syncer 重叠 30 秒，随后接管 | `4..4` |

## 通过条件

每个场景必须同时满足有效性检查和产品门槛：

- `run_state.phase` 为 `finalized`。
- `global_model.version` 等于 final run 的 resolved config 中
  `sync.stop_after_outer_steps` 的值。当前配置值为 `25`。
- 最终 Syncer 的退出码为 `0`。
- `run_state.training_time_seconds` 是有限值，且严格小于 `1200.0` 秒。
- 目标 global step 的完整 `syncer_cycle` 中，`train/mean_snapshot_last_step_loss` 是有限值，且严格小于 `3.15`。
- `diagnostics/validation/g25.json` 是唯一、schema 完整且身份匹配的成功 validation 记录。
- 9 个 rank wrapper 全部完成，并且所有已记录的 actor 进程组均已回收。
- 每个已提交 global version 的诊断事件都使用 final run 的 resolved config
  允许的 quorum。
- 场景专属的启动、终止、替换或 leader 接管证据完整。

共享训练路径至少需要三次独立测量的时间优化尝试；当前批量 loss/去除逐 step I/O、cache-free forward 和 pre-index compile 已满足该条件，fused AdamW 的无收益结果也保留为负证据。若某个有效场景在最多五次优化后仍无法低于 1200 秒，保留其最短且 loss 合格的结果并记录用户接受的时间限制；不得以 `train/mean_snapshot_last_step_loss >= 3.15` 换取更短时间。

正式训练时间通过 `fs_diloco.tools.analysis.read_finalized_metrics` 从 finalized `run_state` 读取。Loss 门槛读取 `diagnostics/syncer/*.jsonl` 中目标 global step 唯一且完整的 `syncer_cycle`。最终 validation loss 只读取 `diagnostics/validation/g25.json`。两者分别写入正式 evidence 的 `metrics.target_mean_snapshot_last_step_loss` 和 `metrics.target_validation_loss`，不得互相替代。Harness 使用被选 Learner 的完整 `learner_cycle` 独立复算 loss snapshot 的不加权算术平均，但不把结果写回 authority。SQLite 中不得存在已删除的 Learner cycle loss 字段、`run_state.final_mean_loss` 或 `run_state.final_report_count`。

完整 `normal` 运行启用 `learner.debug_enabled`、`syncer.debug_enabled` 和 validation，并在 `G=5,10,15,20,25` 执行 validation。Muon profile 启用 W&B `online` mode；AdamW 性能优化 profile 固定关闭 W&B。每次 global commit 后，Syncer 先执行到期的 validation，再写入本地 `syncer_cycle`；启用 W&B 时，只有本地写入成功后才把同一 mapping 交给 W&B。终态 `syncer_finalized` 只复制目标 loss、`learner_debug/*` provenance，以及目标行中已有的 validation 状态与结果字段。新 Syncer 在已到达目标版本时，必须从全部 Syncer JSONL 恢复唯一的完整目标行；缺失或出现多行时，不得从 Learner JSONL 或 standalone validation JSON 重新计算。W&B 失败不改变本地 canonical event 或四表 authority。当前设计不创建 `summary.json`。

Actor 文件固定为 `diagnostics/learner/<learner-id>.jsonl` 和 `diagnostics/syncer/<leader-owner-id>.jsonl`，并各有一个 `.writer-claim` 文件。每个成功 contribution 的 Learner 行必须晚于 SQLite publication commit。每个 Syncer 行必须晚于对应 global commit，并包含有序的 `selected_learner_ids`、Learner loss 的来源集合与不加权平均、Syncer cycle 时长，以及 `torch.cuda.max_memory_allocated` 峰值字节数。Syncer 不再聚合 Learner cycle 时长或显存峰值。

## 启动时间有效性

Harness 以 barrier release 中的 `scenario_time_origin` 作为统一时间原点。对每个
bootstrap Learner，`started_at` 必须满足：

```text
origin + configured_delay - max_clock_skew_seconds
<= started_at
<= origin + configured_delay
   + SCHEDULE_LATE_TOLERANCE_SECONDS
   + max_clock_skew_seconds
```

`SCHEDULE_LATE_TOLERANCE_SECONDS` 固定为 `5.0` 秒。`normal` 和同时启动场景的
启动时间跨度不得超过 `2 * (tolerance + skew)`。对分批启动场景，前一批最晚的
`started_at` 必须早于后一批最早的 `started_at`；相邻批的实际间隔不得小于
`BATCH_DELAY_SECONDS - 2 * (tolerance + skew)`。

`stagger_3_3_2` 的 pre-quorum probe 时间只由常量计算：

```text
origin + BATCH_DELAY_SECONDS - PRE_QUORUM_MARGIN_SECONDS
```

`PRE_QUORUM_MARGIN_SECONDS` 为 `1.0` 秒，并且必须大于 `0`、小于
`BATCH_DELAY_SECONDS`。Probe 发生时，rank 0 至 2 必须已经启动，rank 3 至 7
必须尚未启动，并且 `global_version` 必须为 `0`。这些时间条件只判定场景是否
有效，不替代 `run_state.training_time_seconds`。

## Syncer canonical event 完整性

每个 global version 必须存在且只能存在一个完整的 `syncer_cycle`。
强制终止 Syncer 可能发生在 global CAS 成功之后、对应 canonical event 完成 fsync
之前。如果 event 缺失或 JSONL 尾部不完整，将该 run 分类为 `harness-failure`。
保留 run、log、harness 和 evidence，按 workflow 记录失败，并重新运行受影响的
场景。不得根据 current global version 或 contribution 补写、推导缺失事件。

## 当前接口边界

`allocation_runner.py` 在 MPI 启动前完成以下操作：

1. 验证 source checkout 是 clean、detached 的指定 candidate commit。
2. 从 `CONFIG_PROFILE` 选择的基础配置创建场景配置。只有故障场景可以把 `sync.quorum_max` 从 `8` 改为 `4`。
3. 调用 `fs_diloco.tools.init_run.initialize_run` 创建 final root。
4. 使用 `LaunchAuthority` 为 8 个固定 stream 创建并提交 bootstrap request。
5. 在 9 个不同节点上各启动 1 个 resident MPI rank。

Learner rank 使用当前 CLI：

```text
python -m fs_diloco.learner \
  --shared-root RUN_ROOT \
  --launch-request-id REQUEST_ID \
  --stream-id STREAM_ID \
  --placement-id PLACEMENT_ID \
  --pbs-job-id PBS_JOB_ID
```

Syncer rank 使用当前 CLI：

```text
python -m fs_diloco.syncer --shared-root RUN_ROOT
```

Learner 故障场景调用 `AllocationLocalReplacement`。执行顺序固定为：持久化 fence 和 replacement request、确认旧进程退出、清理无引用 update、启动 replacement。Harness 不在 run root 的 `control/` 下写入额外协议文件。

## 数据输入

所有场景使用同一个显式外部 safetensors 文件：

```text
/work/xg24i002/x10041/fsb_decoupled_diloco/.cache/fs_diloco/data/new-design/experiment05/input_ids.safetensors
```

首次初始化在文件不存在时创建文件。后续场景通过相同路径验证并复用文件。数据准备发生在 `run_state.created_at` 写入之前，不计入正式训练时间。

validation 使用同一 tokenizer 和 block size，但使用独立的 `validation` split 与 resolver 固定的
独立 safetensors 路径。validation 数据同样在 `run_state.created_at` 写入前完成准备。

## Source candidate 和 control worktree

正式实验使用两个不同的 Git worktree：

- candidate worktree：clean、detached，并固定到 candidate commit `C`。7 个正式场景只从这个 worktree 运行代码。
- control worktree：在首次正式提交前记录控制 revision `R`，并保存 run、log 和 evidence。正式运行不得修改 candidate worktree。

`submit.sh` 要求传入场景名、配置 profile、control worktree 根目录和当前任务的活动报告根目录。配置 profile 与文件的映射如下：

| `CONFIG_PROFILE` | 配置文件 | 用途 |
|---|---|---|
| `adamw` | `experiment_adamw.yaml` | 使用 AdamW、validation、详细 debug 且关闭 W&B 的完整 200×25 训练。 |
| `muon` | `experiment_muon.yaml` | 使用 Muon 的完整 200×25 训练。 |
| `muon-short` | `experiment_muon_short.yaml` | 使用 Muon 的 100×5 快速验证门槛。 |

输出写入 control worktree：

```text
runs/full_protocol/experiment05/<candidate>/<run_id>/
logs/experiment05/<candidate>/<run_id>/
<active-report-root>/formal/<scenario-evidence>.json
```

设置 `PREPARE_ONLY=1` 时，`submit.sh` 执行相同的候选身份、路径、配置和 PBS 参数检查，但不调用 `qsub`。预检路径位于 `<active-report-root>/preflight/`，并且不会创建 run、log 或正式 evidence。

`adamw` profile 使用 commit `26ed382f5953817f5ab4bd7d6101ecf509fc7c5c` 中的 AdamW 参数，并按当前嵌套 schema 写入 `inner_optimizer.fallback_adamw`。`muon-short` profile 使用 Muon、offline W&B、每 2 个 global step validation，并在 `G=2`、`G=4` 和 `K=5` 留存结果。

具体步骤见 [RUNBOOK.md](RUNBOOK.md)。配置迁移和设计决定见 [ADR.md](ADR.md)。术语定义见 [GLOSSARY.md](GLOSSARY.md)。
