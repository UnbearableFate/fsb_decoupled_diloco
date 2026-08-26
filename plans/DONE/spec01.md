# Experiment 05：九节点共分配实验

在 `do_experiments/full_protocol/experiment05/` 中，基于当前工作树实现新的 Full Protocol 实验组 Experiment 05。Experiment 05 用一个九节点 PBS allocation 运行一个场景，用于验证锁定九节点后再启动训练流的行为。

开始前完整阅读项目 `AGENTS.md`。仓库根目录存在 `.codegraph/`，因此必须先用 CodeGraph 理解相关代码。实施流程遵循当前工作树中的 `plans/workflow.md`；用户要求和适用的 `AGENTS.md` 优先。

## 1. 工作树与实施阶段

1. 开始前记录当前 branch、HEAD、`git status --porcelain=v2`、Experiment 04 的当前内容，以及 `plans/workflow.md` 的最近提交、当前文件 SHA-256 和 staged/unstaged 状态。当前工作树内容是本 Spec 的实现事实来源；不要用旧记忆替代现场检查。
2. 当前工作树包含用户已有的 staged 修改和删除。创建 `codex/spec01` branch 时必须原样保留 index 与工作树；如果切换会覆盖、取消暂存或重新分类用户修改，则在编码前停止并报告。不要恢复或修改已删除的 `scripts/miyabi/agent` 历史文件。
3. 本轮是本地实现与静态验证阶段。不得运行 `qsub`，不得 push、merge 或修改 main；未经用户另行授权，不创建实现 commit。本轮完成状态只能写为 `ready for Miyabi validation`，不能写为 `ready to merge` 或声称四项运行时门槛已经通过。
4. 正式 Miyabi 验证属于后续阶段。提交任何 PBS 作业前，必须先把本 Spec 拥有的变更放入独立 branch 的可审计 commit，并按 `plans/workflow.md` 记录 commit 与实验身份。只有七个有效场景均取得完整运行证据后，才能报告 `ready to merge`。
5. 按 `plans/workflow.md` 创建 `reports/DOING/spec01/`。`execution.md` 除规定字段外，还必须记录当前 `plans/workflow.md` 的 SHA-256 和未提交状态，避免把 HEAD 中的旧版本误写成当前实施规则。

## 2. 实验范围与拓扑

1. 保持 `do_experiments/full_protocol/experiment04/` 完全不变。可以只读参考 HEAD 中旧的九节点 allocation 实现，但 Experiment 05 的启动器、包装器、配置、验证器和文档必须归 Experiment 05 所有。
2. 只覆盖 Experiment 04 的七个 Full Protocol 场景，不提交 Baseline：`normal`、`stagger_4_4`、`stagger_3_3_2`、`learner_failure_simultaneous`、`learner_failure_staggered`、`syncer_failureous`、`dual_syncer`。保留现有场景名称。
3. 每次场景运行只提交一个 PBS 作业，一次申请九个节点。七个场景分别提交，不能在同一个 allocation 内串行运行。这里的「各提交一次」指每次场景运行只对应一个 allocation，不限制按 workflow 对无效运行进行有依据的重试。
4. 固定一个 MPI rank 对应一个节点。八个 GPU 节点各运行一个 Learner；第九个节点运行主 Syncer。`dual_syncer` 的候选 Syncer 与主 Syncer 共用第九个节点。Learner replacement 必须在被终止 Learner 的原节点和原 placement 上启动。
5. 九个常驻 rank 先完成可审计的统一屏障，再发布共同的场景时间原点。`normal` 在屏障后同时放行；stagger 场景从该时间原点应用 Experiment 04 的当前延迟。屏障实现不得依赖未声明的 `mpi4py`；采用其他机制时，必须证明九个 rank 都已参与，并记录参与 rank、host、到达时间和放行时间。
6. rank 包装器在独立进程组中启动 actor 子进程。预期故障使用 `SIGKILL` 终止 actor 进程组，但包装器和 MPI rank 必须继续存活。不得调用 `qdel`。异常清理只能处理当前 allocation 内由包装器记录的 actor 进程组。

## 3. 场景时序与终态

1. Learner 和主 Syncer 故障均使用强制、不可捕获的子进程终止。Syncer 重启、`dual_syncer` 重叠和 stagger 启动时序复现 Experiment 04 的当前定义。
2. `syncer_failureous` 在场景时间达到 60 秒下限后，先确认主 Syncer 已取得 authority，再终止主 Syncer；从实际终止完成时刻等待 30 秒后，在第九个节点启动后继 Syncer。
3. `dual_syncer` 在场景时间达到 30 秒后，在第九个节点启动候选 Syncer；确认候选进程正在运行后重叠观察 30 秒，再终止原主 Syncer。
4. Syncer 达到 25 个 global steps 后发布终态并正常退出。Learner 根据终态排空退出。allocation 父进程回收全部 actor 子进程后正常结束；不做中途 `qdel`。

## 4. Learner replacement 的合法授权

Experiment 05 关闭自动 scaling，不使用生产 `DynamicCapacityService` 的容量观察、scheduler reconcile 或 Learner `qsub`。但是，当前接口无法在同一个仍为 RUNNING 的 allocation 中，把被 `SIGKILL` 的 Learner 子进程判为 scheduler-terminal job，也无法为 replacement 生成合法 `launch_request`。因此，本 Spec 明确允许对 `fs_diloco` 做完成该闭环所需的最小生产接口修改。

实现必须满足以下契约：

1. 增加一个显式 opt-in、leader-fenced 的 allocation-local replacement 授权入口。该入口只负责验证实验包装器发布的 actor 终止证据、失效旧 instance，并创建合法 replacement `launch_request`；不得提交 PBS 作业，也不得启用自动 scale-out。
2. 被终止 Learner 的 rank 包装器必须在 `wait` 确认子进程由 `SIGKILL` 结束后，发布 immutable、fsync-backed 的终止回执。回执至少绑定 `run_id`、descriptor identity、allocation `PBS_JOBID`、rank、hostname、actor role、child PID、旧 `instance_id`、`stream_id`、终止信号、请求时间、观察时间和内容摘要。
3. authority-owning Syncer 必须验证回执与当前 admitted instance 的 `pbs_job_id`、hostname、PID、stream 和 instance identity 完全一致。验证、旧 instance 失效和 replacement authorization 必须受当前 leader token 保护；不得由包装器直接写 SQLite，不得伪造每个 actor 的 PBS job ID。
4. replacement `launch_request` 必须绑定当前 allocation `PBS_JOBID`、原 `stream_id`、原 `placement_id` 和旧 `instance_id`，并处于当前 admission 接口认可的状态。不得复用已经消费的 bootstrap slot，不得绕过 `launch_request` admission。
5. 包装器先只读观察 authority，确认旧 instance 已进入明确的非 current 状态且对应 replacement authorization 已 durable，再在原 Learner 节点使用 `--launch-request-id`、`--stream-id` 和 `--replace-instance-id` 启动新 incarnation。未在场景时限内完成该闭环时，不得抢跑 replacement。
6. allocation-local replacement 是实验有效性的前置条件，不是产品 PASS 公式的一部分。该闭环失败时，将运行分类为 `harness-failure` 或 `target-invalid`，不对四项产品门槛作 PASS/FAIL 判定。
7. 生产修改只允许覆盖上述授权闭环。不得把 allocation-local 证据扩展成通用远程 scheduler 终态声明，不得改变独立 PBS actor 的现有 admission、fencing、DynamicCapacityService 或 terminal 语义。

## 5. 配置与工作负载

1. 除九节点共分配、`scaling.enabled=false` 和 allocation-local replacement 外，继承 Experiment 04 当前配置中的模型、数据、优化器、200 local steps、25 global steps、`regular-g` queue、`00:25:00` wall-time 和 loss 阈值。
2. Syncer 不得从 allocation 内额外 `qsub`。Experiment 05 代码中除 login-host 提交入口的单次场景 `qsub` 外，不得存在 actor `qsub` 路径。
3. 复用现有 DDP 和 periodic-average 结果，不新增 Baseline 作业。在 Experiment 05 内创建 `baseline_reference.json`，固定一个 DDP `run_id` 和一个 periodic-average `run_id`、mode、source identity、原始 summary 路径及 summary SHA-256。
4. Baseline 选择在实现时完成一次：从当前可用 summary 中选择 source identity 相同、工作负载与模型身份匹配且时间上最新的一组完整 DDP/periodic-average 结果。运行时不得按「latest」或模糊匹配重新选择。缺失、重复或身份不匹配时，比较需求保持未完成，但不得污染场景产品 PASS 公式。

## 6. 有效性判定、PASS 公式与证据

先判断运行是否有效，再计算产品 PASS。九节点 allocation、唯一 host/rank 映射、统一屏障、适用场景的故障时序与同节点 replacement、无中途 `qdel`、无 actor `qsub` 和终态清理属于实验有效性条件。任一适用条件缺失或不可证实时，将运行分类为 `harness-failure`、`target-invalid` 或 `infra-invalid`，不得用产品 `FAIL` 掩盖无效实验。

有效运行的产品 PASS 公式只包含以下四项：

1. 最终 authority-owning Syncer 子进程正常退出；
2. `global_version == 25`；
3. `final_mean_loss` 有限且 `< 3.3`；
4. canonical `training_time_seconds` 有限且 `< 1200.0`。

最终 Syncer 正常退出不得沿用 Experiment 04 的 actor PBS `Exit_status` 口径。必须从 authority 的最终 `syncer_epochs` 行取得 `owner_id`、hostname 和 PID，与第九个 rank 发布的 immutable child-exit receipt 精确匹配，并要求该子进程的 `wait` 结果为退出码 `0`。allocation PBS `Exit_status` 只作为诊断证据。

`training_time_seconds` 必须直接沿用 `tools/summarize_runs.py` 的 Full Protocol 定义：

```text
control/summary.json.finalized_at - control/run_descriptor.json.created_at
```

另行记录从九 rank 屏障到终态的 `scenario_elapsed_seconds`，但该值只用于时序诊断，不能替代或修正 canonical `training_time_seconds`。四项门槛中的任何一项失败都记为 `product-failure`；不得因旧实验结果或实现便利降低阈值。

所有有效性条件、四项产品门槛、Baseline 比较和原始证据路径都必须写入结构化 evidence。诊断字段不得直接加入四项产品 PASS 布尔公式。

## 7. 验证要求

1. 遵循根目录 `AGENTS.md` 的测试组织规则。Experiment 05 位于 `fs_diloco` 之外，不为实验包装器新增 pytest 测试文件；在 Experiment 05 内提供可执行的静态 validator/self-check，并由提交入口在 `qsub` 前调用。
2. 如果修改 `fs_diloco`，在现有最接近的测试文件中扩展测试，不创建新的测试文件。至少覆盖 allocation-local 终止回执验证、leader fencing、原 instance 精确失效、replacement authorization、同 allocation `PBS_JOBID`、合法 admission，以及伪造/重复/过期/身份不匹配回执的 fail-closed 行为。
3. 本地 validator 至少检查 shell 语法、Python 语法、场景和命令构造、九节点映射、统一屏障、无 `qdel`、无 actor `qsub`、`SIGKILL` 只作用于 actor 进程组、rank 常驻、authority 授权后才恢复、`dual_syncer` 共址、终态清理、最终 Syncer child-exit 匹配，以及诊断项不污染四项 PASS 公式。
4. 按影响范围运行现有聚焦测试、静态 validator、`git diff --check` 和 repository-wide 旧接口引用清理检查。不得把本地静态通过写成 Miyabi runtime 已验证。

## 8. 文档产出

不依赖任何未提供的外部文档 Skill。在 `do_experiments/full_protocol/experiment05/` 中创建以下显式文档：

1. `README.md`：说明实验目的、七个场景、目录结构、与 Experiment 04 的差异、四项 PASS 公式和证据入口；
2. `ADR.md`：记录九节点共分配、常驻 rank、allocation-local replacement 授权、最终 Syncer 退出证据和 canonical 计时口径等已决定事项及非目标；
3. `GLOSSARY.md`：定义 allocation、rank wrapper、actor child、incarnation、placement、launch authorization、authority-owning Syncer、有效运行和产品 PASS 等领域术语；
4. `RUNBOOK.md`：提供本地静态检查、Miyabi 提交前检查、单场景提交、监控、证据读取、失败分类、只清理当前 allocation actor 子进程以及禁止 `qdel` 的操作步骤。

文档使用克制、准确、可扫读的中文，保留命令、路径、配置键、字段名、场景名和结构化值等机器可读内容。明确区分本地已验证项、Miyabi 待验证项和只有运行证据才能确认的四项门槛。

## 9. 修改范围与最终报告

1. 保留所有无关未提交改动，只编辑本 Spec 拥有的路径。默认拥有 `do_experiments/full_protocol/experiment05/**` 和 `reports/DOING/spec01/**`；对 `fs_diloco` 及现有测试的修改仅限第 4 节授权闭环所必需的最小范围。使用 `apply_patch` 编辑。
2. 本轮不修改 Experiment 04，不恢复已删除历史脚本，不新增 Baseline 提交，不 push、merge 或运行 `qsub`。
3. 完成本地实现后进行代码与文档自审。最终报告必须列出：修改路径、已运行的本地检查、未运行的 Miyabi runtime 验证、无法由静态检查证明的事项、残余风险，以及建议的七场景 Miyabi 验证顺序。
4. 对可能运行较久的本地阶段，只记录简洁且有证据意义的进展。最终状态写为 `ready for Miyabi validation`。
