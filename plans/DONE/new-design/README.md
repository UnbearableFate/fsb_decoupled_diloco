# `fs_diloco` 新设计文档索引

- 状态：设计、实现、受影响验证和七组正式 Experiment 05 已完成
- 日期：2026-08-31
- 适用范围：新建运行目录；不兼容旧运行目录

本目录定义 `fs_diloco` 的当前目标设计。设计更新 Learner 和 Syncer 算法，并在保留明确的故障恢复边界的前提下，将协议状态收敛到四张 SQLite 表、两个不可变运行描述文件和 safetensors artifact。目标实现不保留旧 schema、动态 JSON 协议、内容摘要或兼容读取路径。

## 1. 执行入口

本文件是已完成 `new-design` document package 的唯一入口文档。实现时使用的固定入口和最终 evidence 位置如下：

| 项目 | 固定值 |
| --- | --- |
| Package root | `plans/DONE/new-design/` |
| Entry document | `plans/DONE/new-design/README.md` |
| Entry document authority | 仅负责 package manifest 与阅读路由；明确排除在权威成员清单之外 |
| Workflow | `plans/workflow-v2.md` |
| Execution plan | `plans/DONE/new-design/04-implementation-plan.md` |
| Stable work ID | `new-design` |
| Execution records | `reports/checked/new-design/` |
| Final result | `reports/checked/new-design/phase8/experiment05-final.md` |

审阅该已完成 package 时使用以下入口文本：

```text
在仓库根目录，以 plans/DONE/new-design/README.md 作为 completed document package 的非权威 entry document，按七个权威成员的契约所有权审阅当前实现，并以 reports/checked/new-design/requirements.csv 和 phase8/experiment05-final.md 核对完成证据。
```

原实施过程先读取本节和下一节的 package boundary，再按“阅读与执行顺序”读取权威成员；完整顺序和门槛证据保留在 checked execution records 中。

## 2. 文档职责与权威性

本包的权威成员清单只包含下表七个文件：`01-learner.md`、`02-syncer.md`、`03-1-authority-schema.md`、`03-2-authority-migration.md`、`03-3-authority-ddl.md`、`03-4-fault-recovery-scenarios.md` 和 `04-implementation-plan.md`。`README.md` 是 package entry 和 manifest，不属于权威成员，不拥有运行时契约或稳定 requirement ID。执行 Agent 必须在 `execution.md` 中记录这一排除关系，不得因为 README 是入口文件，就为 README 摘要文字创建 `requirements.csv` 行。

README 中的目标形态和完成定义只用于路由到上述权威成员。若这些摘要与权威成员不一致，必须修正 README；不得用 README 覆盖权威成员。`04-implementation-plan.md` 是权威清单中的 execution-plan member，其权威范围限于执行顺序、`PLAN-*`/`EXP05-*` 门槛和证据要求，不得覆盖 01、02 或 03 的运行时契约。

| 文档 | 负责定义 | 不负责定义 |
| --- | --- | --- |
| [01-learner.md](./01-learner.md) | Learner 三状态训练、global adoption、declaration 和 update 行为 | 系统表结构、leader/capacity/terminal 持久化和代码迁移 |
| [02-syncer.md](./02-syncer.md) | Normal Syncer 的 Grace、candidate freeze、`T_i^2 / S_i` merge 和 global publication | 系统表结构、capacity、terminal 和代码迁移 |
| [03-1-authority-schema.md](./03-1-authority-schema.md) | 权威持久化边界、四表字段语义、运行阶段、事务、fence、artifact 和完成后的关闭规则 | 完整 DDL、Learner/Syncer 算法细节 |
| [03-2-authority-migration.md](./03-2-authority-migration.md) | 从当前代码迁移到目标设计的替换、删除、测试所有权和完成边界 | 新增另一套运行时契约 |
| [03-3-authority-ddl.md](./03-3-authority-ddl.md) | 唯一权威的 `CREATE TABLE`、`CREATE INDEX` 和表级约束 | 角色算法和迁移步骤 |
| [03-4-fault-recovery-scenarios.md](./03-4-fault-recovery-scenarios.md) | 故障切点、恢复判定和实施后的故障注入验收 | 覆盖 03-1、03-2 或 03-3 的新契约 |
| [04-implementation-plan.md](./04-implementation-plan.md) | Agent 执行顺序、源码落点、阶段门槛和证据要求 | 修改 01、02、03 已确定的设计 |

文档之间不使用笼统的“冲突时以某文档为准”来维持两套定义。实现和审阅遵守以下所有权规则：

1. 表名、字段、枚举、外键、`CHECK` 和索引只从 03-1 与 03-3 读取；其中可执行 DDL 只以 03-3 为准。
2. 事务边界、角色写入权限、结果不确定恢复、run phase、leader/owner fence、完成后的关闭流程和 pending launch 只从 03-1 与 03-2 读取。
3. 01 和 02 中的 SQL 只表达 Learner 或 Syncer 的行为条件，不复制 schema，也不能省略 03 要求的跨表条件。
4. 03-4 是验证 oracle。若故障场景暴露设计缺口，应先修改拥有该契约的 01、02、03-1、03-2 或 03-3，再修改 03-4 的预期结果。
5. 04 只能安排执行；Agent 不得通过实施计划弱化或替换权威设计。

## 3. 稳定编号与 evidence 索引

文档包只使用两类编号：

- 章节号和有序列表号只表示当前文档的阅读或执行顺序，不得写入 `requirements.csv.requirement_id`。
- 带文档前缀的 ID 是跨文档 requirements/evidence 索引，一经分配就不因条目插入、删除、移动或章节重排而改变。

| ID 范围 | 权威所有者 | 用途 |
| --- | --- | --- |
| `LRN-001`–`LRN-064` | 01 的“验收映射” | Learner 可观察验收条件 |
| `SYN-001`–`SYN-051` | 02 的“验收映射” | Normal Syncer 可观察验收条件 |
| `AUTH-001`–`AUTH-020` | 03-1 的“关键约束验收 ID” | Authority 跨表、事务、fence、artifact 和终态指标约束 |
| `DDL-001`–`DDL-007` | 03-3 的“DDL 验收 ID” | 四表 DDL、索引和跨表强制边界 |
| `MIG-001`–`MIG-009` | 03-2 的“实施顺序” | 从当前代码到目标设计的迁移交付顺序 |
| `I01`–`I16`、`L01`–`L41`、`S01`–`S36`、`D01`–`D20`、`P01`–`P34`、`T01`–`T30`、`F01`–`F21`、`C01`–`C16` | 03-4 场景表 | 故障、延迟和恢复 oracle |
| `PLAN-P{0..8}-Wnn`、`PLAN-P{0..8}-Gnn` | 04 | 阶段工作项和阶段门槛 |
| `EXP05-CFG01`、`EXP05-S01`–`EXP05-S07`、`EXP05-A01`–`EXP05-A03` | 04 的正式实验节 | Experiment 05 配置、场景和最终验收 |

稳定 ID 遵守以下规则：

1. 原始权威文档分配 ID；Coordinator 只复制 ID，不根据实施拆分临时造号。
2. `requirements.csv` 每个稳定 ID 使用一行，并在 notes 中记录权威文档路径和标题；不使用“第 N 条”、章节号或当次任务序号作为 `requirement_id`。
3. 一份证据可支持多个 ID，但不得合并或删除 requirements 行。场景证据同时记录场景 ID 和它覆盖的 requirement ID。
4. 已发布 ID 不重用。若契约删除某条需求，执行记录保留该 ID 和删除理由；新条目使用该前缀下一个未使用 ID。

## 4. 当前目标形态

协议状态恢复只依赖：

- 运行目录根部不可变的 `config.yaml`；
- 不可变的 `control/run.json`；
- 03-3 定义的 `global_model`、`learner_contributions`、`run_state` 和 `learner_slots`；
- SQLite 已引用的 local update、global model 和 outer optimizer safetensors。

真实数据运行还依赖 `config.yaml` 的 `data.preprocessed_artifact_path` 指向的外部训练输入。该 safetensors 不决定 current global，也不是动态协议状态；其丢失属于 03-4 的外部输入/存储故障边界。

运行期间不创建承载协议状态的动态 JSON。协议不计算 SHA-256，不从文件扫描推断 current global，不保留 selection、publication、command、launch 或 terminal 历史表。日志、指标和诊断文件可以存在，但不能参与状态转换或恢复。

`learner_contributions` 随 declaration 保存 `inner_cycle_declared_at`，随 local update publication 原子保存 `cycle_mean_loss` 和 `local_update_published_at`。这三个字段是已提交 contribution 的分析元数据，不参与 quorum、merge、fencing 或恢复。`run_state.created_at` 由 compute-side initializer 随初始行只写一次。Syncer 在 finalization 事务中按 03-1 第 5.4 节，从每个至少发布过一次 update 的终态 Learner 选择最大 base version 的 published contribution，计算不加权 `final_mean_loss`，并以 `finalized_at-created_at` 计算 `training_time_seconds`；两项正式指标及实际分母直接持久化在 `run_state`，不由额外 summary 脚本重算。

每次 leader takeover 都把低于当前 `leader_epoch` 的 epoch 视为失效 epoch。新 leader 在执行本 epoch 的第一个受 leader fence 保护的业务动作前，按失效 epoch 在线清理未被 `global_model` 引用的 global/outer 尝试文件；lease renewal 可以在清理期间继续。在 `phase='open'` 且 `G<K` 时，这次清理先于 candidate collection。新 leader 随后在 outer-loop 边界重复清理，以回收旧 writer 晚到的 orphan。当前 epoch、current global 及其 outer sidecar 始终受保护；通用 cleanup 工具不与新 leader 争用这项在线清理职责。

包括 `K-1 -> K` 在内，每次 `global_version G -> G+1` 都使用 02 定义的 normal quorum、Grace、candidate freeze、`T_i^2/S_i` merge、artifact publication 和 global CAS。`G<K` 时运行保持 `open`，Learner 不足由 capacity/replacement 恢复；关闭流程只能在 `global_model.version=K` 后开始，只负责停止 participant、记录 ack 或 hard-crash 证据并 finalization，不拥有另一套 contribution、quorum 或 global merge。

当前自动活性范围假定 capacity/replacement 最终恢复至少 `sync.quorum_min` 个可发布 update 的 Learner。PBS job 仍显示 live 但内部 Learner 已死或永久 hang，以及 launch budget 耗尽、scheduler 永久不可用或 `manual_review` 永久未解决，暂不纳入本轮自动完成验收；这些边界不允许触发 `G<K` 关闭或降级 merge。

生产启动假定同一个 Launcher 进程从 compute-side initializer 提交前持续存活，直到 final root 完整验证、Syncer 与全部 bootstrap Learner 的提交尝试完成，且每次提交的已知或不确定结果已写入对应 pending launch。

该窗口内的 Launcher 退出、进程状态丢失、部分 actor 已提交或 `qsub` 结果未持久化均不纳入本轮自动恢复和故障注入验收。实现不提供 Launcher restart/resume，也不保证重新执行启动命令是安全的。操作人员必须先核对可能遗留的 PBS job 和 pending launch，再决定人工处理方式。这一边界不影响 initializer 自身的 staging/rename 恢复，也不影响正常运行期 Learner pending launch 的 `uncertain`/`manual_review` 恢复。

## 5. 阅读与执行顺序

设计审阅按以下顺序进行：

1. 阅读 01，确定 Learner 可观察行为。
2. 阅读 02，确定 normal Syncer 可观察行为。
3. 阅读 03-1，建立完整持久状态、事务和恢复模型。
4. 以 03-3 核对每个表和表级约束。
5. 阅读 03-2，核对当前实现的迁移与删除边界。
6. 使用 03-4 反推每个故障切点是否有唯一恢复结果。

实施入口是本 README；04 是 package 内的 execution plan。实际执行从 `PLAN-P0-W01` 开始，并只在前一阶段门槛具有 evidence 后进入下一阶段。完整阶段记录位于 `reports/checked/new-design/execution.md`。

## 6. 实施前置接口

当前代码审计确认迁移可以沿现有 staging、模型训练、outer optimizer、PBS 查询和 safetensors 基础能力分阶段完成，但不能直接原样复用两处接口。03 已固定其替换方向：

- 当前真实数据 cache 以 SHA-256 建立 identity，并通过 `control/data_artifact.json` 绑定 run。目标使用 resolved `data.preprocessed_artifact_path`、safetensors header 中的未摘要 recipe 和 sibling-lock publication；不得保留 binding 文件。
- 当前 final run root 在 genesis 创建前已经发布，genesis 由 Syncer 构造。目标由 compute-side initializer 在 staging 中完成 genesis，Launcher 验证 final root 后才提交 actor；不得把模型构造迁到 Miyabi login node。

04 将这两项的阶段 0 产物固定为 `reports/checked/new-design/phase0/config-matrix.csv` 和 `reports/checked/new-design/phase0/launcher-callgraph.md`。它们是实施映射与证据索引，不是新的契约所有者；发现未覆盖的字段、错误语义或恢复边界时，必须先写回 README 登记的 01–03 权威成员。04 把 compute-side 初始化顺序、final-root 验证、测试证据和 Launcher 故障非目标列为阶段 0/1 硬门槛。对应实现未通过前可以验证 DDL，但不能声称 runtime migration 已完成。

## 7. 完成定义（已满足）

当前实现已满足以下完成条件；逐项 requirement evidence 位于 `reports/checked/new-design/requirements.csv`，七组正式结果位于 `reports/checked/new-design/phase8/experiment05-final.md`：

- 生产代码只使用四表 schema 和目标运行目录；
- 01、02 的算法及 03 的事务、fence、`G==K` 关闭和恢复规则全部落地；
- 新 leader 按失效 epoch 执行在线 global orphan 清理，离线 cleanup 只在 quiescent terminal run 上执行完整清理；
- 旧 schema、动态 JSON 协议、SHA-256、兼容路径及其专用测试和配置全部删除；
- 受影响测试通过，并按 03-4 执行所需故障注入；
- 仓库范围残留引用检查通过；
- 生产代码实现和测试完成后，Experiment 05 已按 04 适配，并且 `EXP05-S01`–`EXP05-S07` 七组正式实验分别满足各自 finalized `run_state` 中的 `training_time_seconds < 1200.0` 秒、`final_mean_loss < 3.15`；Experiment evidence 只复制这些正式字段，不通过额外 Python summary 脚本重算；
- 长周期实施记录遵守 [Spec Implementation Workflow v2](../../workflow-v2.md)。
