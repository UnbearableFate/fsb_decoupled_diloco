# Experiment 05 架构决策记录

## 状态

已决定。本地实现完成后仍需 Miyabi runtime 验证。

## 背景

Experiment 04 使用独立 PBS actor 作业。Experiment 05 需要先取得一个九节点 allocation，再在 allocation 内启动八个 Learner 和 Syncer 流程。实验必须区分 harness 有效性与产品结果，且不能把 allocation 的 PBS 终态当作 actor 子进程终态。

## 决策

### 一个场景对应一个九节点 allocation

七个场景分别提交。每次提交只运行一个场景，不在同一 allocation 中串行复用节点。MPI 固定为一个 rank 对应一个节点：rank 0–7 各运行一个 Learner，rank 8 运行主 Syncer。`dual_syncer` 的候选 Syncer 也在 rank 8 所在节点运行。

该拓扑验证的是「先锁定九个节点，再放行训练流」。它不替代 Experiment 04 的独立作业拓扑，也不修改 Experiment 04。

### 常驻 rank 与统一屏障

九个 rank 在启动 actor 前发布 immutable 到达回执。rank 8 只有在验证 rank 0–8 的唯一 rank、唯一 host 和 allocation identity 后，才发布共同的场景时间原点。所有 rank 读取同一个 release 对象后再按场景时序行动。

屏障使用共享文件系统，不依赖 `mpi4py`。rank 包装器在 actor 被终止后继续存活，因此 MPI rank 的生命周期与 actor 子进程的生命周期分离。

### actor 子进程使用独立进程组

rank 包装器为每个 actor 创建独立进程组，并记录 PID 和 PGID。预期故障只向已记录 actor PGID 发送 `SIGKILL`。包装器必须 `wait` 子进程并记录实际 wait 结果。清理只处理当前 allocation 中由包装器创建并记录的 actor 进程组。

不使用 `qdel`。allocation 父进程回收全部 actor 后正常退出。

### allocation-local replacement 使用显式授权

Experiment 05 设置 `scaling.enabled=false`，不启动 `DynamicCapacityService`，也不从 Syncer 或 Learner 内提交 PBS 作业。

统一屏障在 actor 启动前固定九个 wrapper 的 rank、host、PID 和一次性 capability 摘要。Learner 被 `SIGKILL` 后，原 rank wrapper 在终止回执中公开该 rank 的 capability。当前 authority-owning Syncer 先验证 immutable wrapper manifest 和 capability preimage，再验证回执、当前 admitted instance 和 allocation identity。验证、精确失效旧 instance、创建 replacement `launch_request` 在同一个 leader-fenced authority transaction 中完成。

replacement authorization 绑定原 `stream_id`、原 `placement_id`、旧 `instance_id` 和当前 allocation `PBS_JOBID`。包装器只读确认旧 instance 已非 current 且 authorization durable 后，才在原节点通过当前 admission 接口启动 replacement。包装器不能直接写 SQLite，也不能复用 bootstrap slot。

该入口只服务于明确 opt-in 的 allocation-local 闭环。它不声明远程 scheduler job 已终止，不改变独立 PBS actor 的 scheduler terminal 语义，也不启用自动 scale-out。

### Experiment 05 只接受全局数据 cache warm hit

Experiment 04 cold run 和 Experiment 05 warm run 使用同一个 `/work/xg24i002/.../data.cache_dir`，并从各自的 `experiment.yaml` 读取相同数据 recipe。run ID、训练 seed、stream 数、batch size 和优化器不进入 recipe SHA。

Experiment 05 启动前要求 cold run 已留下 completed manifest。每个 Syncer attempt 必须在 tokenizer 或 `load_dataset` 前验证 cache hit，并幂等发布同一个 run-local data binding；不得出现 build event。8 个 Learner 不加载真实数据 tokenizer，不调用 `load_dataset`，只读映射相同 payload。九 rank barrier、Learner admission、2.5 秒 Syncer initial-admission overlap 和 300 秒 bootstrap admission timeout 保护不同对象，不能合并为一个 membership barrier。

全局 cache 不属于 run cleanup。当前设计没有自动引用计数、自动 GC 或 quarantine 自动清理。cache 损坏、权限和 quota 问题使运行无效，不属于产品 failure。

### 故障时序使用场景时间原点

allocation runner 在初始化 immutable run 前固化场景配置。`normal`、`stagger_4_4` 和 `stagger_3_3_2` 使用 quorum 4–8；四个故障场景使用 quorum 4–4。该规则来自 Experiment 04 的当前场景定义，不依赖运行时配置回退。

- `normal`：屏障 release 后同时放行。
- `stagger_4_4` 和 `stagger_3_3_2`：从共同时间原点应用 Experiment 04 的当前批次延迟。
- Learner failure：在规定边界终止目标 Learner，完成 allocation-local replacement 授权后才启动 replacement。
- `syncer_failureous`：场景时间达到 60 秒且主 Syncer 已取得 authority 后终止主 Syncer；从实际终止完成时刻等待 30 秒，再启动后继 Syncer。
- `dual_syncer`：场景时间达到 30 秒后启动候选 Syncer；确认候选仍在运行后观察重叠 30 秒，再终止原主 Syncer。

### 最终 Syncer 正常退出使用 child-exit 证据

最终 authority epoch 给出 `owner_id`、hostname 和 PID。rank 8 发布 immutable child-exit receipt。有效性检查必须精确匹配这三项，并要求包装器 `wait` 得到退出码 `0`。

allocation PBS `Exit_status` 只用于诊断。它不能证明最终 Syncer 子进程正常退出。

### 产品 PASS 只含四项

只有有效运行才计算产品 PASS。公式是以下四项的逻辑与：

1. 最终 authority-owning Syncer 子进程退出码为 `0`；
2. `global_version == 25`；
3. `final_mean_loss` 为有限数且 `< 3.3`；
4. canonical `training_time_seconds` 为有限数且 `< 1200.0`。

canonical 时间严格使用 `control/summary.json.finalized_at - control/run_descriptor.json.created_at`。`scenario_elapsed_seconds` 从九 rank 屏障 release 计至终态，只用于时序诊断。Baseline 比较和其他诊断字段不进入四项公式。

### Baseline 引用在实现时固定

Experiment 05 不提交 Baseline。`baseline_reference.json` 以 SHA-256 固定 Spec 01 已验证 summary CSV 中一组 source identity、工作负载和模型身份一致的 DDP 与 periodic-average 行。运行时不扫描历史 run 目录，也不做模糊匹配。引用缺失或身份不匹配只使比较未完成，不改变场景产品 PASS。

### 配置和运行证据是行为事实源

`experiment.yaml` 是模型、数据 revision 和 workload 的唯一当前输入。allocation runner 只根据场景故障类型把 `quorum_max` 收窄到同一配置中的 `quorum_min`。evidence 从 run 的 resolved config 读取 merge 边界，不重复硬编码各字段，也不在运行结束时重新读取工作树中的配置。

compute-side definition validator 只检查可直接执行的定义：脚本语法、PBS group、场景、配置结构和产品公式边界。它不扫描生产源码片段，也不生成或传递源码 SHA 清单。allocation 启动时只记录 Git commit 和 dirty 状态作为诊断 provenance；dirty tree 不使实验无效。

## 非目标

- 不保留或扩展 Experiment 04 的 actor `qsub` 路径。
- 不把 allocation-local receipt 变成通用 scheduler terminal 声明。
- 不启用 `DynamicCapacityService`；Experiment 05 继续使用 `scaling.enabled=false`。
- 不提交新的 Baseline 作业。
- 本地静态验证不证明九节点 runtime 有效性、训练质量或四项产品门槛。
