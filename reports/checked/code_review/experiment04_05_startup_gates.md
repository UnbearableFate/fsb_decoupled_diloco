# Experiment 04/05 从提交到首个训练批次的启动门槛审查

> 历史快照：本文审查的是 Spec 02 实施前的 `68968eaf` 源码，只用于解释问题来源。文中的旧配置名、组合 loader 和 Learner 本地 tokenization 不属于当前接口。

## 1. 审查范围与计数口径

- 审查提交：`68968eaf543befe9779a97a60541b940ed99daa2`，分支 `codex/spec01`。
- 入口：
  - `bash do_experiments/full_protocol/experiment04/submit.sh SCENARIO`
  - `bash do_experiments/full_protocol/experiment05/submit.sh SCENARIO`
- 终点：Learner 首次执行 `next(batch_iterator)`，并由数据生成器返回第一个 `Batch`。这比「刚进入 `while True`」更接近正式开始训练。
- 只分析 Full Protocol 的七个场景。Experiment 04 的 `baseline` 会进入独立的 DDP/periodic-average `torchrun` 流程；Experiment 05 不支持 `baseline`，因此 baseline 不计入下文总数。
- 分析方法：先使用仓库 `.codegraph` 的 `codegraph explore` 获取调用路径与动态跳转，再按精确路径和行号读取当前文件复核。没有提交 PBS 作业，也没有运行训练或测试。

本文把满足以下任一条件的步骤计为一道「源码级启动门槛」：

1. 条件失败会中止提交或 actor；
2. 需要等待调度器、时间边界、其他进程或共享文件系统状态；
3. 必须先形成下游依赖的持久状态。

同一目的的一组字段检查合并为一道门槛；循环轮询只计一次；同一门槛在 8 个 Learner 或 9 个 rank 上重复执行时，逻辑总数只计一次，另行标注物理重复次数。由于 Syncer 与 Learner 并发执行，下文总数是分布式启动 DAG 中的逻辑节点数，不表示这些步骤串行累加耗时。

## 2. 结论

### 2.1 门槛总数

按上述口径，从执行 `submit.sh` 到首个 `Batch` 返回：

| 场景启动路径 | 拓扑专属门槛 | 共同 Full Protocol 门槛 | 最少合计 |
|---|---:|---:|---:|
| Experiment 04，非 stagger 最短路径 | 11 | 14 | **25** |
| Experiment 04，`stagger_4_4` / `learner_failure_staggered` | 11 + 1 个 30 秒批次边界 | 14 | **26** |
| Experiment 04，`stagger_3_3_2` | 11 + 2 个 30/60 秒批次边界 | 14 | **27** |
| Experiment 05，非 stagger 最短路径 | 16 | 14 | **30** |
| Experiment 05，`stagger_4_4` / `learner_failure_staggered` | 16 + 1 个 30 秒释放边界 | 14 | **31** |
| Experiment 05，`stagger_3_3_2` | 16 + 2 个 30/60 秒释放边界 | 14 | **32** |

「非 stagger」包括 `normal`、`learner_failure_simultaneous`、`syncer_failureous` 和 `dual_syncer` 的最短路径。`learner_failure_simultaneous`、`learner_failure_staggered`、`syncer_failureous` 和 `dual_syncer` 均存在时间竞态：如果 60 秒故障边界或 `dual_syncer` 的 30 秒候选启动早于首批数据返回，故障、接管或 replacement 会插入启动 DAG，总数将高于表中最少值。静态源码不能证明首批数据一定先于这些时间边界返回。

### 2.2 更重要的物理差异

逻辑门槛较多不等于实际启动更慢。两种拓扑最大的差异是 PBS 调度波次：

- **Experiment 04：两波串行 PBS 调度。**先排队并启动 1 个 Supervisor；Supervisor 运行后才提交 1 个 Syncer 和 8 个独立 Learner。正常启动共有 **10 个 PBS 作业、10 次 scheduler admission**。第二波的 9 个 actor 作业可并行排队，但不能与 Supervisor 的第一波重叠。
- **Experiment 05：一波 PBS 调度。**只排队 1 个请求 9 个节点的 PBS allocation；节点到齐后，在 allocation 内启动 9 个常驻 rank，再通过共享文件系统屏障放行 actor。actor 不再调用 `qsub`。

因此，Experiment 05 比 Experiment 04 多 5 道源码级校验/证据门槛，却把两波外部调度和 10 次 PBS admission 收敛为一波调度。队列等待没有源码上限，不能仅凭逻辑门槛数量判断两者墙钟时间。

### 2.3 九个宏观阶段

两条路径都可以归纳为九个宏观阶段：

1. 提交参数和执行环境检查；
2. PBS 接受并分配资源；
3. 计算侧环境检查；
4. 固化不可变 run；
5. 建立 actor 拓扑；
6. 校验 actor 身份并完成 admission；
7. Syncer 取得 leader lease 并提交全局版本 0；
8. Learner 加载模型、全局权重、优化器和数据游标；
9. 首次懒加载数据并返回第一个训练批次。

## 3. Experiment 04 完整调用链

```text
submit.sh
  ├─ baseline → torch_ddp_baselines/.../submit_5000steps.sh（不计入本文）
  └─ Full Protocol
       → qsub do_experiments/full_protocol/experiment04/run_experiment.pbs
       → exec .venv/bin/python scenario_supervisor.py
       → main() → supervise()
       → launch(..., submit=False)
       → resolve_config() → initialize_run()
       → qsub scripts/miyabi/agent/run_syncer.pbs
       → 按 0/30/60 秒批次 qsub 8 × run_learner.pbs
       → actor PBS shell exec python -m fs_diloco.syncer / fs_diloco.learner
       → 共同 Full Protocol DAG
```

关键证据：

- 场景 allowlist、login host 和 allocation 外限制：`do_experiments/full_protocol/experiment04/submit.sh:10-64`。
- Python、配置、`qsub`、PBS Bash 语法和 literal group 检查：`submit.sh:71-91`。
- 路径冲突和 `qsub -v` 字符检查：`submit.sh:93-111`。
- Supervisor `qsub` 及 job ID 回执：`submit.sh:113-125`。
- Supervisor 资源为单节点：`do_experiments/full_protocol/experiment04/run_experiment.pbs:2-7`。
- PBS 变量门槛和 Python `exec`：`run_experiment.pbs:9-38`。
- `supervise()` 校验配置并调用 `launch()`：`do_experiments/full_protocol/experiment04/scenario_supervisor.py:982-1019`。
- `launch()` 解析配置、初始化不可变 run，并构造 1 条 Syncer 和 8 条 Learner `qsub`：`fs_diloco/tools/launch_independent_run.py:103-180`。
- Supervisor 先提交 Syncer，再按场景提交 Learner：`scenario_supervisor.py:1020-1052`。
- Syncer 最终入口：`scripts/miyabi/agent/run_syncer.pbs:12-27`。
- Learner bootstrap/authorized 二选一及最终入口：`scripts/miyabi/agent/run_learner.pbs:12-43`。

### 3.1 Experiment 04 的 11 道拓扑专属门槛

| ID | 门槛 | 阻塞或失败方式 | 必要性 |
|---|---|---|---|
| 04-01 | 场景、login host、allocation 外上下文 | 参数、主机或 `PBS_JOBID` 不符即退出 | 必要的提交契约；可由统一 launcher 封装，但不能无检查删除。 |
| 04-02 | 本地依赖和 PBS 静态检查 | Python/config/PBS/`qsub`/`rg` 缺失，`bash -n` 或 group literal 不符即退出 | 提交安全需要；属于运维检查，不是协议本身。 |
| 04-03 | run 身份、输出路径和 PBS 变量安全 | 路径已存在或值含不安全字符即退出 | 防止覆盖证据和破坏 `qsub -v` 解析，必要。 |
| 04-04 | Supervisor `qsub` 回执 | `qsub` 非零或返回空 job ID 即退出 | 外部调度入口，必需。 |
| 04-05 | Supervisor 获得单节点 allocation | PBS 队列等待无源码上限 | Experiment 04 supervisor 拓扑所需，但不是 Full Protocol 算法所需。 |
| 04-06 | Supervisor PBS 变量契约 | 必填变量缺失即在 Python 前退出 | 必要的跨调度边界校验。 |
| 04-07 | 场景配置和终态策略 | `load_config` 失败，或 close policy 不是 `global_target` 即退出 | 保证实验语义一致，必要。 |
| 04-08 | 不可变 run 初始化 | 配置解析、staging、identity/manifest 发布任一步失败即退出 | Full Protocol 正确性基础，必要。 |
| 04-09 | 1 个 Syncer 和 8 个 Learner 的 `qsub` 回执 | 每条命令同步等待提交回执；失败会留下已提交 actor，由 Supervisor 清理 | 当前独立 actor 拓扑所需；是第二波 scheduler admission。 |
| 04-10 | actor PBS 作业实际启动 | 9 个作业分别排队，无源码队列上限 | 当前拓扑的主要外部不确定门槛。 |
| 04-11 | actor PBS 环境和 admission 授权分支 | shared root 缺失，或 Learner 既无 bootstrap slot 又无 launch authorization 即退出 | 必要的 actor 启动契约。 |

`stagger_4_4` 在第二批 `qsub` 前增加 30 秒时间边界；`stagger_3_3_2` 增加 30 秒和 60 秒两个边界。这里约束的是 **提交时间**，不是 actor 实际启动时间。`stagger_3_3_2` 还会在第二批前确认前三个 Learner 作业仍 outstanding，且三人没有越过四方 quorum：`scenario_supervisor.py:209-221,1028-1043`。

## 4. Experiment 05 完整调用链

```text
submit.sh
  → validate.py（login host）
  → clean Git commit / PBS syntax / group 检查
  → qsub do_experiments/full_protocol/experiment05/run_experiment.pbs
  → 9-node allocation
  → 依赖 import smoke
  → validate.py --output（compute side）
  → exec allocation_runner.py
  → 校验 source commit / 9 unique hosts / create-only outputs
  → 固化场景 config → initialize_run()
  → mpirun -np 9 rank_wrapper.py
  → 9 × MPI/PBS identity gate
  → 9-rank shared-filesystem barrier
  → rank 8 发布 wrapper manifest 和共同 release
  → rank 0..7 Popen Learner；rank 8 Popen Syncer
  → python -m fs_diloco.learner / fs_diloco.syncer
  → 共同 Full Protocol DAG
```

关键证据：

- 场景、host、allocation 外限制：`do_experiments/full_protocol/experiment05/submit.sh:10-39`。
- login 侧 validator、clean tree、commit 和 PBS 检查：`submit.sh:41-66`。
- 唯一一次 allocation `qsub`：`submit.sh:68-98`。
- 九节点 PBS 资源：`do_experiments/full_protocol/experiment05/run_experiment.pbs:2-8`。
- PBS 变量、依赖 import smoke、compute-side validator：`run_experiment.pbs:10-65`。
- `allocation_runner.py` 的 source commit、9 节点、场景配置、run 初始化和 MPI 命令：`do_experiments/full_protocol/experiment05/allocation_runner.py:51-208,211-302`。
- 每 rank 的 MPI/PBS 身份：`do_experiments/full_protocol/experiment05/rank_wrapper.py:105-135`。
- arrival、wrapper manifest、release 和每 rank 观察回执：`rank_wrapper.py:241-356`。
- 私有进程组和 actor start receipt：`rank_wrapper.py:359-435`。
- 直接 Learner/Syncer 命令：`rank_wrapper.py:522-573`。
- rank 0–7/8 分工：`rank_wrapper.py:828-845`。

### 4.1 Experiment 05 的 16 道拓扑专属门槛

| ID | 门槛 | 阻塞或失败方式 | 必要性 |
|---|---|---|---|
| 05-01 | 场景、login host、allocation 外上下文 | 不符即退出 | 必要的提交契约。 |
| 05-02 | login 侧完整 `validate.py` | 任一静态不变量失败即退出 | 实验有效性需要，但不属于 Full Protocol 算法。 |
| 05-03 | clean Git commit、PBS Bash 和 group 检查 | dirty tree、语法或 group 不符即退出 | commit 绑定对 Experiment 05 证据必要；部分检查与 validator 重复。 |
| 05-04 | run 身份、输出路径和 PBS 变量安全 | 冲突或不安全字符即退出 | 必要。 |
| 05-05 | allocation `qsub` 回执 | 非零或空 job ID 即退出 | 外部调度入口。 |
| 05-06 | 一次取得 9 个唯一节点 | PBS 队列等待无源码上限 | Experiment 05 的核心实验前提。 |
| 05-07 | compute-side PBS 变量、nodefile 和 Python 文件 | 缺失即在 MPI 前退出 | 必要的调度边界校验。 |
| 05-08 | compute-side 依赖 import smoke | `datasets/safetensors/torch/transformers/yaml` 任一不可导入即退出 | 防止 9 个 actor 分散失败，必要且位置合理。 |
| 05-09 | compute-side 完整 `validate.py` | 再次执行全部静态 validator | 环境差异验证有价值，但与 05-02 大量重复。 |
| 05-10 | source commit/tree 二次校验和 create-only 输出 | 排队期间源码变化或输出冲突即退出 | 防止提交后 TOCTOU，Experiment 05 可审计性需要。 |
| 05-11 | `PBS_NODEFILE` 恰有 9 个唯一 host | nodefile 非普通文件或 host 数不符即退出 | 固定拓扑所需。 |
| 05-12 | 场景配置固化 | 要求 `scaling == {enabled: false}`；故障场景固化 quorum 4–4 | 保证单 allocation 语义，必要。 |
| 05-13 | 不可变 run 初始化 | 任一步失败即退出 | Full Protocol 正确性基础。 |
| 05-14 | `mpirun -np 9` 和每 rank 身份 | world size、rank 范围、local size、PBS identity 不符即退出 | 保证一节点一 rank。 |
| 05-15 | 九 rank 共享文件系统屏障 | rank 8 等 9 个 arrival，所有 rank 等 release；各最多 120 秒 | Experiment 05 的拓扑证据、共同时间原点和 replacement capability 前提。 |
| 05-16 | actor 私有进程组与 start receipt | `Popen` 失败或 PGID 不等于 PID 即退出 | 故障注入和精确清理所需；actor 随后直接进入共同 Python 入口。 |

Experiment 05 的 stagger 边界相对共同 `scenario_time_origin` 计算，节点已经分配，因此 30/60 秒对应 actor child 释放，而不是 `qsub` 时间：`rank_wrapper.py:646-657`。

## 5. 两种拓扑共享的 Full Protocol DAG

### 5.1 并发关系

```text
                           ┌─ Syncer ─────────────────────────────────────┐
actor descriptor gate ─────┤  strict authority → leader lease             │
                           │  initialize_membership                        │
                           │  2.5 s bounded initial-admission scan         │
                           │  Torch/model → reconcile → genesis/version 0  │
                           │  publish_latest ──────────────────────────┐   │
                           └───────────────────────────────────────────┼───┘
                                                                       │
                           ┌─ Learner ──────────────────────────────────┼───┐
actor descriptor gate ─────┤  immutable request → wait response         │   │
                           │  fence revalidation → lazy Torch import     │   │
                           │  pretrained model/tokenizer load            │   │
                           │  wait current latest ◀─────────────────────┘   │
                           │  index/hash/theta checks → load weights         │
                           │  optimizer/scheduler → cursor/generator         │
                           │  outer loop terminal/drain check                 │
                           │  inner loop → next(batch_iterator)               │
                           │  dataset load/tokenization → first Batch         │
                           └──────────────────────────────────────────────────┘
```

这不是一条纯串行调用链：已经拿到 admission 的 Learner 可以先加载 pretrained 模型，同时 Syncer 仍在等待短暂 initial-admission window 或创建 genesis。

### 5.2 14 道共同门槛

| ID | 门槛 | 角色/重复次数 | 证据 | 必要性 |
|---|---|---|---|---|
| C-01 | immutable descriptor、resolved config 和 actor CLI identity | 每个 actor | `fs_diloco/runtime/syncer_entrypoint.py:204-214`；`learner_entrypoint.py:34-63`；`core/run_descriptor.py:106-157` | 防止错 run、错配置、不完整目录和越界 stream，必须保留。 |
| C-02 | strict SQLite authority、bootstrap marker 和 schema identity | Syncer | `syncer_entrypoint.py:217-241`；`storage/authority.py:341-407,722-789` | 唯一可写 authority 的身份基础，必须保留。 |
| C-03 | leader lease rendezvous、heartbeat 和 renewer | Syncer | `syncer_entrypoint.py:245-267` | 防止 split-brain 写入，必须保留。 |
| C-04 | immutable admission request | 每个 Learner | `learner_entrypoint.py:64-77`；`storage/admission.py:98-134` | 将进程、stream、bootstrap/launch authorization 绑定，必须保留。 |
| C-05 | Syncer fenced admission 和 bounded initial scan | Syncer 与请求目录 | `syncer_entrypoint.py:154-198,283-301`；`runtime/syncer.py:540-747` | authority admission 必须保留；2.5 秒 pre-runtime window 是性能策略，不是正确性 barrier。 |
| C-06 | admission response 等待及 fence 二次校验 | 每个 Learner | `learner_entrypoint.py:80-125` | 等待成员资格并防止 response supersede/TOCTOU，必须保留。 |
| C-07 | admission 后才导入 Torch；telemetry claim 和设备选择 | 每个 actor | `learner_entrypoint.py:37-38,109-128`；`runtime/learner.py:145-155`；`syncer_entrypoint.py:276-302` | 无效 actor 不应进入模型/GPU 路径；合理。 |
| C-08 | pretrained 模型/tokenizer 加载 | Syncer 1 次、每个 Learner 1 次 | `runtime/syncer.py:448-473`；`runtime/learner.py:152-155`；`modeling/hf_model.py:61-91` | 当前模型构建方式所需；有可精简的重复工作。 |
| C-09 | Syncer merge 对账、genesis 或恢复 checkpoint，并发布 latest | Syncer | `runtime/syncer.py:273-305,440-537` | 建立共同全局基线，必须保留。 |
| C-10 | 等待 current latest 或 terminal | 每个 Learner | `runtime/learner.py:157-166`；`storage/control.py:262-286` | Learner 不能在未知全局基线上训练，必须保留。 |
| C-11 | 参数索引、大小、SHA、theta、名称/顺序/形状校验并加载权重 | 每个 Learner | `runtime/learner.py:168-179`；`modeling/param_index.py:17-50,142-150`；`storage/tensor_codec.py:152-182,208-265` | 防止损坏或错误 checkpoint，必须保留。 |
| C-12 | inner optimizer 和 scheduler 构建/恢复 phase | 每个 Learner | `runtime/learner.py:181-189`；`modeling/training.py:12-42` | 正式优化步骤需要；当前不恢复 AdamW state。 |
| C-13 | deterministic cursor、generator 和首轮 terminal/drain 检查 | 每个 Learner | `runtime/learner.py:460-512` | 确保数据不重叠、恢复位置正确，并在终态前不再训练，必须保留。 |
| C-14 | 首次 `next(batch_iterator)`：数据集加载、全文 tokenization、分块、shard 数检查、首批 `yield` | 每个 Learner 首批次 | `runtime/learner.py:513-519`；`modeling/hf_data.py:35-61,71-130` | 首批数据必需；当前的每进程重复物化不是协议必然要求。 |

### 5.3 「训练循环开始」的三个源码边界

1. Learner 首次进入 outer cycle body：`fs_diloco/runtime/learner.py:489-490`。
2. 首次进入 inner optimizer body：`learner.py:513-514`。
3. 首次请求训练批次：`learner.py:518-519`。

`build_indexed_batch_iterator()` 是含 `yield` 的 generator。`learner.py:479-483` 只创建 generator，不加载数据。真正的 `load_dataset`、遍历 WikiText-2、逐行 tokenization 和分块发生在第一次 `next()` 中，直到 `fs_diloco/modeling/hf_data.py:125-130` 才返回首个 `Batch`。因此本文把第三个边界及其懒加载工作作为「正式开始训练」终点。

## 6. 真实先后关系：initial admission 早于 genesis

当前代码顺序是：

```text
leader.initialize_membership()
→ _admit_before_runtime_import()
→ run_fenced_syncer()
→ reconcile_merge_attempts()
→ _initialize_genesis() 或恢复已提交版本
→ publish_latest()
```

证据：`fs_diloco/runtime/syncer_entrypoint.py:283-312` 和 `fs_diloco/runtime/syncer.py:273-305`。

需要注意：

- initial-admission scan **早于 genesis**。
- 它不是等待 8 个 Learner 的硬 barrier。窗口计算为：

  ```python
  min(5.0, max(1.0, min(sync_scan, registration_scan) * 5.0))
  ```

  两个实验的 scan interval 都是 0.5 秒，因此窗口为 **2.5 秒**。
- 2.5 秒内达到 8 个 fence 时提前结束；未达到时也会进入 genesis。迟到请求由 Syncer 主循环继续接纳。
- `membership.initial_membership_deadline_seconds=120` 不是 Syncer 的 120 秒全员屏障。它参与 bootstrap Learner 的 admission timeout；当前 bootstrap timeout 是 `120 + 180 = 300` 秒。

这个顺序的作用是让已 admission 的 Learner 先加载本地 pretrained 模型，并与 Syncer 的 genesis 模型加载重叠。删除 `_admit_before_runtime_import()` 不会删除最终 admission 语义，但会把初始请求推迟到 genesis 后的 Syncer 主循环。它是可合并项，不是明显的无用项；没有 runtime 证据时不建议直接删除。

## 7. 等待上限与无上限门槛

| 门槛 | 当前上限/间隔 | 说明 |
|---|---:|---|
| PBS 队列等待 | 无源码上限 | Experiment 04 有两波；Experiment 05 有一波。walltime 不限制排队时间。 |
| Experiment 05 rank barrier | 120 秒 | rank 8 等 arrival；每个 rank 等 release。还受 wrapper 总 deadline 约束。 |
| stagger 边界 | 30 秒、60 秒 | 04 是 `qsub` 时间；05 是 barrier release 后的 actor 时间。 |
| Syncer leader lease | 180 秒，0.5 秒轮询 | 两个实验配置相同。 |
| initial-admission overlap window | 2.5 秒 | 达到 8 个 fence 或窗口到期均继续。 |
| bootstrap Learner admission | 300 秒 | `initial_membership_deadline_seconds + learner_recovery_wait_seconds`。 |
| replacement Learner admission | 30 秒 | 使用 registration request TTL。 |
| admission disposition 可见性竞态 | 条件性 2 秒，0.05 秒轮询 | 文件已发布但 disposition 暂不可见时使用。 |
| Learner 等 current latest | 180 秒，0.5 秒轮询 | 超时则失败。 |
| SQLite 单次 busy wait | 5000 ms | 不是整个阶段的总上限。 |
| Hugging Face model/data 调用 | 仓库未设置显式总 timeout | cache 可减少下载，但不能消除每 Learner tokenization。 |
| Experiment 05 `subprocess.run(mpirun)` | 无 Python `timeout=` | rank wrapper 有总 deadline，parent 本身无独立 subprocess timeout。 |
| 故障注入 `SIGSTOP` | 无内部上限 | 只在对应环境变量启用时出现。 |

## 8. 这些门槛是否必要

### 8.1 应保留

1. **不可变 run、descriptor 和配置校验。**这些检查跨越登录节点、PBS、MPI 和 actor 进程边界。仅在 launcher 校验一次不能替代 actor 自校验。
2. **leader lease、epoch fencing、heartbeat 和 authority schema。**它们保证只有当前 Syncer 可写；不能与普通文件轮询合并。
3. **Learner admission 和二次 fence 校验。**rank wrapper 到达不等于 Learner actor 已取得 stream 身份。Experiment 05 的 barrier 与 admission 保护不同对象，不是重复 barrier。
4. **genesis/恢复 checkpoint、latest 和参数完整性校验。**这些门槛建立所有 Learner 的共同基线。
5. **Experiment 05 九 rank barrier。**它不是 Full Protocol 算法要求，但它是 Experiment 05 要验证的产品拓扑、共同时间原点和 allocation-local replacement capability 的证据基础。
6. **首次 terminal/drain 检查。**防止在 run 已终止或排空时仍取数据并更新模型。

### 8.2 有必要，但可从热路径重组

1. **Experiment 05 的两次完整 validator。**login 侧用于阻止错误提交；compute 侧用于生成环境内证据。但语法、AST 和固定公式检查在 clean commit 绑定下重复。可以拆成：
   - login/CI：环境无关的完整静态 validator；
   - compute：依赖 import、commit/nodefile、配置摘要和少量 runtime contract smoke。
2. **Experiment 04 的第二波独立 actor `qsub`。**它是 04 的实验拓扑，不是协议要求。Experiment 05 已展示更一致的当前替代：先取得 9 节点，再放行 actor。若未来只保留一种启动拓扑，05 的单 allocation 方式更少依赖 scheduler 中途再次调度。
3. **短暂 initial-admission window。**它可并入主循环，但当前能让 Learner 模型加载与 genesis 重叠。应先测量再决定，不应仅为减少一道门槛而删除。
4. **每 actor 的 descriptor/config 校验。**可以统一实现接口、减少重复代码，但每个进程仍必须独立执行。

### 8.3 可直接作为简化候选

1. **Experiment 05 login validator 的解释器不一致。**`submit.sh` 先检查 `.venv/bin/python`，却直接执行可执行文件 `validate.py`，由 shebang `/usr/bin/env python3` 选择解释器；compute 侧则使用 `$PYTHON_BIN validate.py`。建议 login 侧也显式使用 `"$PYTHON_BIN" "$SCRIPT_DIR/validate.py"`，避免一道与候选环境无关的系统 Python 门槛。证据：`experiment05/submit.sh:41-48`、`run_experiment.pbs:61-65`。
2. **Syncer 构造但不使用 tokenizer。**`_initialize_genesis()` 调用 `load_causal_lm_and_tokenizer()` 后丢弃 `_tokenizer`。可以提供 model-only loader，删除 Syncer 不需要的 tokenizer 初始化。证据：`fs_diloco/runtime/syncer.py:448-461`。
3. **每个 Learner 在首次 batch 时重复物化整个数据集。**随机访问 cursor 需要固定 block 集，但「每进程重新遍历和 tokenization」不是协议不变量。可建立 descriptor 绑定、不可变的预处理 block 制品，让 8 个 Learner 只验证身份并映射读取。该改动会改变当前唯一数据格式，应直接采用新格式，不保留旧路径。

## 9. 代码审查发现

### 高：网站正常流程的阶段顺序与当前代码不一致

`website/app/(docs)/training-flow/normal/page.tsx:95-132` 把「Leader 与版本 0」放在「Learner admission」之前，并称页面按真实执行顺序展开。当前代码实际先执行 bounded initial admission，再进入 `run_fenced_syncer()` 创建 genesis。应更新文档，否则启动排错会把 2.5 秒 admission window 和 genesis 的先后关系判断反。

### 中：`initial_membership_deadline_seconds` 容易被误读为 Syncer 全员 barrier

配置值是 120 秒，但 Syncer startup window 是单独计算的 2.5 秒；120 秒只参与 bootstrap Learner 的 300 秒 admission timeout。建议在配置文档中明确两个时间窗，或重命名字段，使其直接表达 Learner admission deadline 的责任。

### 中：Experiment 05 的静态 validator 重复且解释器不统一

同一 clean commit 在 login 和 compute 侧运行两次完整 validator；login 侧还绕过已检查的 `.venv/bin/python`。保留两侧检查目的，但拆分检查集合并统一解释器，可减少启动失败面而不降低证据强度。

### 中：首批数据门槛隐藏在 generator 内

日志若只记录 `batch_iterator` 已构建，会错误地显示数据准备完成。实际 `load_dataset` 和全文 tokenization 在第一次 `next()` 才执行。建议在 generator materialization 前后增加明确 telemetry，或者改为共享预处理制品。

## 10. 不属于启动门槛的内容

- Full Protocol 路径没有 `torchrun`、DDP process group 或 `torch.distributed.barrier`。Experiment 05 的 `mpirun` 只启动 rank wrapper；actor 仍通过 SQLite 和共享文件系统协调。
- 当前 Full Protocol 路径没有 W&B import、login、run 初始化、artifact 或 finish，因此 W&B 不是首批训练前门槛。
- proposal quorum、merge、receipt acknowledgement、outer optimizer 后续更新和 terminal finalization 都发生在首批训练之后，不计入本报告总数。
- Experiment 04 的 `baseline` 分支会 `exec` 到 `torch_ddp_baselines/scripts/miyabi/submit_5000steps.sh`，再提交两个 8 节点作业并进入 `mpirun → torch.distributed.run → torch_ddp_baselines`。它与本文 Full Protocol 门槛不是同一调用 DAG。

## 11. 建议优先级

1. **先修正文档顺序和启动 telemetry。**明确记录 `descriptor_validated`、`leader_acquired`、`admission_granted`、`genesis_committed`、`latest_loaded`、`dataset_materialization_started/completed` 和 `first_batch_ready`。没有这些时间点，无法判断哪道门槛实际主导墙钟时间。
2. **统一 Experiment 05 validator 解释器，并拆分 login/compute 检查职责。**这是最小且不改变协议的简化。
3. **优先评估共享、不可变的数据 block 制品。**当前每 Learner 的首批次都重复全文 tokenization，是最明确的非协议重复工作。
4. **评估 Syncer model-only loader。**删除无用 tokenizer 构建，保持 genesis publication 和完整性检查不变。
5. **不要为减少门槛数量而删除 leader、admission、descriptor、checkpoint 或 Experiment 05 barrier。**这些门槛分别保护写权限、成员身份、运行身份、共同参数基线和实验拓扑，职责不重叠。
