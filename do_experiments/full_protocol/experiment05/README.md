# Full Protocol Experiment 05

Experiment 05 使用一个九节点 PBS allocation 运行一个 Full Protocol 场景。实验验证九个常驻 rank 完成统一屏障后，再启动八个 Learner 和 Syncer 流程的行为。

正式验收先运行 Experiment 04 `normal` cold 场景，建立并验证真实数据 cache。下表顺序只用于
场景编号、结果展示和汇总，不要求串行提交。七个 warm 场景没有跨场景结果依赖，可以在前置
检查完成后并行提交。所有运行使用不同 run ID，但复用相同 cache root、recipe SHA 和
payload SHA。

## 场景

每次提交只运行以下一个场景：

| 场景 | 行为 |
|---|---|
| `normal` | 九 rank 屏障后同时放行八个 Learner 和主 Syncer。 |
| `stagger_4_4` | Learner 按 4+4 两批启动，批次间隔继承 Experiment 04。 |
| `stagger_3_3_2` | Learner 按 3+3+2 三批启动，批次间隔继承 Experiment 04。 |
| `learner_failure_simultaneous` | 同时启动后终止一个 admitted Learner，并在原 rank、原 host、原 placement 完成合法 replacement。 |
| `learner_failure_staggered` | 4+4 启动后终止一个 admitted Learner，并完成同节点合法 replacement。 |
| `syncer_failureous` | 场景时间达到 60 秒且主 Syncer 取得 authority 后将其终止；实际终止后等待 30 秒，再启动后继 Syncer。 |
| `dual_syncer` | 场景时间达到 30 秒后在第九个节点启动候选 Syncer；确认候选运行并重叠观察 30 秒，再终止原主 Syncer。 |

## 并行提交

完成 Experiment 04 cold cache、compute-side definition validator 和 PBS 提交前检查后，可以并行
提交互不依赖的 Experiment 05 场景。并行提交仍遵守以下边界：

- 每次 `submit.sh` 调用只提交一个场景，并创建独立的 allocation、run、log 和 evidence 路径。
- 不在同一个 allocation 内串行或并行运行多个场景。
- 不要同时重复提交同一个场景。需要重试时，先记录上一运行的状态和重试依据。
- 如果当前 Spec 为某些场景定义了前序条件，只并行提交已满足前序条件的场景。
- 每个场景独立执行正式 reader 回读。一个场景失败或无效，不影响其他已完成场景的有效性。

Experiment 05 不提交 Baseline。`baseline_reference.json` 通过 SHA-256 固定复用已验证并纳入版本控制的 Spec 01 summary 中一组 DDP 和 periodic-average 结果；不依赖可能已清理的历史 run payload。

## 拓扑

- PBS：`select=9:mpiprocs=1`，一个场景对应一个 allocation。
- MPI：一个 rank 对应一个唯一节点。
- rank 0–7：每个 rank 运行一个 Learner。
- rank 8：运行主 Syncer；`dual_syncer` 的候选 Syncer也在此节点运行。
- actor：rank wrapper 在独立进程组中启动的子进程，不是独立 PBS 作业。

Learner replacement 必须使用原 `stream_id`、原 `placement_id`、旧 `instance_id` 和当前 allocation `PBS_JOBID` 创建的新 `launch_request`。replacement 不复用 bootstrap slot，也不绕过 admission。

## 目录

| 路径 | 用途 |
|---|---|
| `experiment.yaml` | Experiment 05 当前 workload 的唯一配置；自动 scaling 关闭。 |
| `baseline_reference.json` | 固定 DDP 和 periodic-average summary 身份。 |
| `submit.sh` | login host 单场景提交入口；在已完成定义检查后提交唯一 PBS 作业。 |
| `run_experiment.pbs` | 九节点、25 分钟 PBS 作业入口；执行重依赖 import smoke 后启动 allocation runner。 |
| `allocation_runner.py` | 生成场景配置、初始化 run、构造 MPI 命令、等待全部 rank 并生成场景 evidence。 |
| `scenarios.py` | 七个场景的唯一名称、拓扑、延迟和门槛常量。 |
| `harness_io.py` | create-only、fsync-backed、immutable JSON 证据原语。 |
| `rank_wrapper.py` | 常驻 rank、共享文件系统屏障、actor 生命周期和故障时序。 |
| `evidence.py` | 先判定有效性，再计算四项产品 PASS。 |
| `validate.py` | 检查实验脚本语法、PBS group、场景定义、配置结构和产品公式。 |
| `ADR.md` | 架构决策和非目标。 |
| `GLOSSARY.md` | Experiment 05 领域术语。 |
| `RUNBOOK.md` | 静态检查、提交、监控、证据和清理步骤。 |

## 与 Experiment 04 的差异

Experiment 04 的 actor 是独立 PBS 作业。Experiment 05 不修改 Experiment 04，而是拥有独立的 launcher、wrapper、配置、validator 和文档。

Experiment 05 的差异如下：

1. 先取得九个节点，再通过统一屏障放行 actor。
2. actor 是 allocation 内的子进程，不从 allocation 内调用 `qsub`。
3. 预期故障向 actor 进程组发送 `SIGKILL`，不调用 `qdel`；rank wrapper 保持存活。
4. Learner replacement 使用显式、leader-fenced 的 allocation-local 授权。
5. 最终 Syncer 正常退出使用 authority epoch 与 immutable child-exit receipt 精确匹配，不使用 actor PBS `Exit_status`。
6. loss 阈值为 `< 3.3`，并增加 canonical `training_time_seconds < 1200.0`。
7. `normal`、`stagger_4_4` 和 `stagger_3_3_2` 使用 quorum 4–8；四个故障场景在初始化前固化为 quorum 4–4，与 Experiment 04 的当前场景定义一致。
8. 使用 Experiment 04 已构建的全局预处理制品。每个 Syncer attempt 必须记录 warm hit 且没有 build event；8 个 Learner 必须读取同一 recipe/payload。

## 产品 PASS

只有有效运行才计算产品 PASS。产品 PASS 仅为以下四项的逻辑与：

```text
final_authority_syncer_child_exit_zero
and global_version == 25
and isfinite(final_mean_loss) and final_mean_loss < 3.3
and isfinite(training_time_seconds) and training_time_seconds < 1200.0
```

`training_time_seconds` 严格等于：

```text
control/summary.json.finalized_at - control/run_descriptor.json.created_at
```

`scenario_elapsed_seconds`、Baseline 比较、allocation `Exit_status` 和其他诊断字段不进入公式。任何有效性条件缺失时，结果分类为 `harness-failure`、`target-invalid` 或 `infra-invalid`，不计算产品 FAIL。

## 入口

在 interactive compute 节点执行定义检查：

```bash
python do_experiments/full_protocol/experiment05/validate.py
```

该 validator dependency-light，不导入训练 runtime、Torch、Transformers、Datasets 或 Safetensors。它不扫描生产源码片段，也不生成源码快照。正式 allocation 另行执行依赖 import smoke；allocation runner 在 evidence 中记录启动时的 Git commit 和 dirty 状态，但不把源码状态作为运行门槛。

当前 workload 的唯一输入是 `experiment.yaml`。场景配置只按故障类型把 `quorum_max` 收窄到配置中的 `quorum_min`；evidence 从 run 的 resolved config 读取 merge 边界，不另行硬编码模型、数据 revision 或训练字段。`baseline_reference.json` 中的 revision 只描述历史 Baseline，不定义当前 workload。

在 Miyabi login host 提交一个场景：

```bash
./do_experiments/full_protocol/experiment05/submit.sh syncer_failureous
```

`submit.sh` 不重复执行 compute-side validator，每次只执行一次场景 `qsub`。完整提交前条件和证据读取方法见 `RUNBOOK.md`。

## 证据

场景 evidence 是 create-only 结构化 JSON，记录：

- 九节点 allocation、唯一 rank/host 映射和统一屏障；
- allocation 启动时的非门禁源码 provenance；
- pre-actor wrapper capability manifest，以及 actor start、termination 和 child-exit receipt；
- 适用故障时序与同节点 replacement；
- 无 actor `qsub`、无 `qdel` 和终态清理；
- authority、summary、`control/data_artifact.json`、cold/warm telemetry 和 canonical 计时原始路径；
- 有效性分类、四项产品门槛和独立 Baseline 比较。

本地静态检查只能证明定义和配置不变量。当前正式运行、显式 `tools/summarize_runs.py` 汇总和结论记录在 `../../../reports/DOING/spec03/experiment_report.md`；完成后报告按 workflow 移至 `reports/checked/spec03/`。
