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
- `global_model.version` 等于 `25`。
- 最终 Syncer 的退出码为 `0`。
- `run_state.training_time_seconds` 是有限值，且严格小于 `1200.0` 秒。
- `run_state.final_mean_loss` 是有限值，且严格小于 `3.15`。
- 9 个 rank wrapper 全部完成，并且所有已记录的 actor 进程组均已回收。
- 每个已提交 global version 的诊断事件都使用配置允许的 quorum。
- 场景专属的启动、终止、替换或 leader 接管证据完整。

共享训练路径至少需要三次独立测量的时间优化尝试；当前批量 loss/去除逐 step I/O、cache-free forward 和 pre-index compile 已满足该条件，fused AdamW 的无收益结果也保留为负证据。若某个有效场景在最多五次优化后仍无法低于 1200 秒，保留其最短且 loss 合格的结果并记录用户接受的时间限制；不得以 `final_mean_loss >= 3.15` 换取更短时间。

正式指标只通过 `fs_diloco.tools.analysis.read_finalized_metrics` 读取 finalized `run_state`。Harness 不从 Learner contribution 重新计算时间或 loss，也不生成第二份 summary 数据模型。

## 当前接口边界

`allocation_runner.py` 在 MPI 启动前完成以下操作：

1. 验证 source checkout 是 clean、detached 的指定 candidate commit。
2. 从 `experiment.yaml` 创建场景配置。只有故障场景可以把 `sync.quorum_max` 从 `8` 改为 `4`。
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

## Source candidate 和 control worktree

正式实验使用两个不同的 Git worktree：

- candidate worktree：clean、detached，并固定到 candidate commit `C`。7 个正式场景只从这个 worktree 运行代码。
- control worktree：在首次正式提交前记录控制 revision `R`，并保存 run、log 和 evidence。正式运行不得修改 candidate worktree。

`submit.sh` 要求传入场景名、control worktree 根目录和当前任务的活动报告根目录。输出写入 control worktree：

```text
runs/full_protocol/experiment05/<candidate>/<run_id>/
logs/experiment05/<candidate>/<run_id>/
<active-report-root>/formal/<scenario-evidence>.json
```

设置 `PREPARE_ONLY=1` 时，`submit.sh` 执行相同的候选身份、路径、配置和 PBS 参数检查，但不调用 `qsub`。预检路径位于 `<active-report-root>/preflight/`，并且不会创建 run、log 或正式 evidence。

具体步骤见 [RUNBOOK.md](RUNBOOK.md)。配置迁移和设计决定见 [ADR.md](ADR.md)。术语定义见 [GLOSSARY.md](GLOSSARY.md)。
