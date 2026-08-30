# 03-4：Learner/Syncer 故障、延迟与恢复场景论证

- 状态：场景 oracle 已映射并完成直接、集成或明确边界验证
- 日期：2026-08-31
- 依据：`01-learner.md`、`02-syncer.md`、`03-1-authority-schema.md`、`03-2-authority-migration.md`、`03-3-authority-ddl.md` 与当前 `fs_diloco` 实现
- 验证性质：直接测试、阶段集成、正式故障实验或明确的部署边界分类

本文是验证 oracle，不是另一份 schema 或迁移定义。表和字段只以 03-1、03-3 为准，迁移与删除边界只以 03-2 为准。若实施或故障注入暴露新的契约缺口，先修改拥有该契约的设计文档，再更新本文的场景结果；不得只改场景预期来接受实现偏差。

## 1. 结论

按 03-1、03-2 和 03-3 已写明的修正，四张 SQLite 表、`config.yaml`、`control/run.json` 和已引用模型 safetensors 足以恢复协议状态；真实数据运行还需要 config 指向的外部 data safetensors。恢复不需要 Grace 历史、冻结候选、selection batch、publication intent、命令日志、launch history、动态 JSON inbox 或内容摘要。

该结论区分三件事：

1. **安全恢复**：崩溃、超时或并发冲突不会使未完成 local update 成为候选，不会使未完成 global model 成为 current global，也不会让旧 Learner 或旧 Syncer 越过 fence 提交状态。
2. **自动恢复**：只要共享文件系统、SQLite、scheduler 查询和 successor 进程最终恢复服务，后继进程可以只读当前业务行继续工作。
3. **受控停止**：SQLite 已引用的 safetensors 永久缺失或损坏、scheduler 永久无法消除提交歧义、数据库损坏等情况不能通过重新选择来掩盖，必须进入 `error` 或 `manual_review`。

场景表使用以下结果标记：

| 标记 | 含义 |
| --- | --- |
| `A` | 后继进程可从现有持久状态自动继续。 |
| `R` | 正确性不受影响，但需要有界重试、等待 deadline 或重新计算。 |
| `M` | 自动判断所需证据不足，进入 `manual_review` 或受控 `error`。 |
| `X` | 超出协议内恢复范围；只能依赖存储备份、调度系统或外部运维恢复。 |

场景 ID 是稳定 evidence ID：`I01`–`I16`、`L01`–`L41`、`S01`–`S36`、`D01`–`D20`、`P01`–`P34`、`T01`–`T30`、`F01`–`F21` 和 `C01`–`C16`。新增场景只在所属前缀下分配新的未使用 ID；不得因表格排序、章节移动或场景删除重编现有 ID。执行记录直接复制场景 ID，不使用表格行号作为 requirement ID。

## 2. 权威状态和故障模型

### 2.1 恢复时允许读取的权威事实

| 权威事实 | 恢复用途 |
| --- | --- |
| 最终运行目录是否存在 | 区分未发布 staging 与已发布 run。 |
| `config.yaml` | 取得本次运行唯一的 resolved 配置。 |
| `control/run.json` | 取得 `run_id`、SQLite 相对路径、原始命令行和推断参数来源。 |
| `global_model` | 取得唯一 current global version、weights 路径和派生 outer 路径。 |
| `learner_contributions` | 判断 declaration、published local update 和 merge 输入。 |
| `run_state` | 判断 phase、leader fence、关闭 deadline、容量节流、不可变运行起点和 finalized 正式指标。 |
| `learner_slots` | 判断 stable stream 的 current owner、恢复 cursor、pending launch 和 terminal resolution。 |
| SQLite 已引用的 safetensors | 恢复模型参数、local update 和 outer optimizer。 |
| `config.yaml` 中 `data.preprocessed_artifact_path` 指向的 safetensors | 提供按 stable cursor 继续读取的外部训练输入；它不是协议状态，也不决定 current global。 |

日志、遥测、scheduler 查询结果缓存、临时文件和未被 SQLite 引用的 UUID 尝试文件都不是恢复事实。

### 2.2 本设计覆盖的故障

- Learner、Syncer、容量控制进程、运行期 Learner pending launch 的 PBS 提交进程、allocation wrapper 或操作工具在任意指令边界退出。
- SQL、文件发布、进程启动、进程终止或运行期 Learner `qsub` 已经生效，但调用方没有收到结果。
- 多个 Learner、Syncer candidate、容量控制进程或初始化器并发执行同一目标动作。
- SQLite 短暂 `SQLITE_BUSY`、读者延迟 writer commit、连接中断和 rollback journal 恢复。
- Scheduler 查询延迟、暂时不可用、live 与 historical 结果到达顺序不同，或运行期 Learner pending launch 的 `qsub` 结果不确定。
- Learner/Synchronizer 暂停、GPU merge 时间增长、Grace 延迟、文件 I/O 延迟和 PBS job 延迟启动。
- 绝对时间误差不超过 `leader.max_clock_skew_seconds`。
- 未引用尝试文件累积，以及清理器和 successor 同时工作。

### 2.3 协议外故障和信任边界

以下情况没有足够的协议内副本：

- SQLite 文件、整个运行目录或 SQLite 已引用的 safetensors 丢失。
- Resolved config 指向的外部数据 safetensors 丢失，且没有从原始数据恢复该输入。
- 文件系统不满足 SQLite 锁、文件 `fsync`、目录 `fsync`、create-no-replace 或同级目录原子重命名语义。
- 共享存储发生协议无法观察的回滚，或机器/存储故障破坏已经确认持久化的多个对象。
- 实际时钟偏差超过 resolved 配置声明的上界。
- 受信 actor 恶意写库、修改不可变配置、伪造 request id，或把结构合法但数值错误的 tensor 作为结果发布。
- 没有任何 supervisor、Syncer candidate、replacement、terminal 或人工操作最终接管停滞运行。
- 生产 Launcher 在 initializer `qsub` 之后，到 final root 验证、Syncer 与全部 bootstrap Learner 的提交尝试完成且结果持久化之前退出，丢失进程状态或提交结果。本轮不恢复 Launcher，不重建它的提交遍历位置，也不保证重新执行启动命令是安全的。操作人员必须先核对可能遗留的 initializer/actor job 和 pending launch。

禁止内容摘要后，结构合法但字节被静默改写的 tensor 不能由本协议检测。部署必须通过存储可靠性、访问权限和协议外校验承担该风险。

当前交付的自动活性论证采用正常条件：capacity/replacement 最终恢复至少 `sync.quorum_min` 个可发布 update 的 Learner。PBS job 仍显示 live 但内部 Learner 已死或永久 hang，以及 launch budget 耗尽、scheduler 永久不可用或 `manual_review` 永久未解决，不纳入本轮自动完成验收。这两个暂缓边界不能反向授权降低 quorum、在 `G<K` 时关闭或增加专用 merge。

### 2.4 SQLite 前提

目标模式使用 rollback journal、`journal_mode=DELETE` 和 `synchronous=FULL`。在受支持的文件系统上，SQLite 事务通过 rollback journal 提供全有或全无的提交和崩溃恢复；写事务由 SQLite 串行化。`busy_timeout` 只负责等待锁，超时后仍会返回 `SQLITE_BUSY`，因此应用层必须执行本文规定的分类处理。相关语义见 [SQLite Atomic Commit](https://sqlite.org/atomiccommit.html)、[Isolation In SQLite](https://www.sqlite.org/isolation.html) 和 [sqlite3_busy_timeout](https://sqlite.org/c3ref/busy_timeout.html)。

SQLite 官方同时指出，网络文件系统的锁和同步语义因部署而异，不能仅凭路径可访问就认定安全，见 [SQLite Over a Network](https://www.sqlite.org/useovernet.html)。因此部署探测失败属于拒绝启动，不属于运行时 fallback 条件。

## 3. 恢复判定方法

### 3.1 文件与 SQL 的提交边界

每个 safetensors 发布都遵守同一顺序：

1. 同目录临时文件写完并执行文件 `fsync`。
2. 文件通过 create-no-replace 发布到 UUID 最终路径。
3. 目标目录执行 `fsync`。
4. 发布者检查仍持有相应 owner 或 leader fence。
5. SQLite 条件写入提交该路径。

由此得到四种恢复结果：

| 可见事实 | 恢复判定 |
| --- | --- |
| 没有最终文件，没有 SQL 引用 | 动作没有发布；从上一 durable state 重试。 |
| 有最终文件，没有 SQL 引用 | 文件是 orphan，不参与算法。创建者只清理自己已确认失败的尝试；新 leader 按失效 epoch 清理 global/outer；replacement/capacity 按失效 learner identity 清理 local update；离线工具只处理 quiescent terminal run。 |
| SQL 已引用最终文件 | 动作已经提交；后继按业务行继续，不重放前置命令。 |
| SQL 结果不确定 | 重连并读取业务主键、路径、version、owner/epoch 或 request/revision，按前三类归类。 |

SQL 不得先引用尚未完成目录 `fsync` 的文件。否则「SQL 已提交、文件未持久」会成为协议无法修复的错误状态。

### 3.2 多行事务边界

以下事实只能一起出现：

| 事务 | 必须原子提交的字段 |
| --- | --- |
| Learner declaration | 空 payload contribution、`inner_cycle_declared_at`；对应 `resume_cursor` 和 `completed_local_optimizer_steps`。 |
| Learner publication | 非空 payload、snapshot step/token、`cycle_mean_loss`、`local_update_published_at`；对应 snapshot 进度。 |
| Dynamic launch 创建 | slot fence 或 vacancy、pending request；累计 launch 数和下次启动时间。 |
| 开始关闭 | `run_state.phase='preclosing'`、本代 generation 和 registration deadline；事务同时确认 current global 为 `K`。 |
| 进入 draining | `run_state.phase/drain_deadline`；本代 participant slot 的 draining fence 和 close cursor。 |
| Finalization/error | Finalization 原子写最终 phase、`finalized_at`、`training_time_seconds`、`final_mean_loss`、`final_report_count` 并清空 leader owner/lease；error 保持四个 finalized 结果字段为 `NULL`。 |

多语句事务从 `BEGIN IMMEDIATE` 开始。事务取得写锁后才重读条件，事务内不执行文件 I/O、scheduler RPC、进程控制或 sleep。

### 3.3 Fence 判定

- Learner 写入必须匹配 `stream_id`、fresh `learner_id`、允许的 owner state、phase 和 current global。
- Syncer 写入必须匹配 fresh `leader_owner_id`、`leader_epoch`、lease 安全余量、phase 和 current global。
- Launch 更新必须匹配 request id、revision 和 pending state。
- 关闭更新必须匹配 terminal generation 和 current global `K`；deadline 前动作和 deadline 后裁决使用最大时钟偏差两侧的保护区。

身份或 epoch 一旦失去，旧进程可以继续占用 CPU/GPU，也可能留下文件，但不能再提交业务行。

### 3.4 关键时序模拟

#### Learner 发布

```text
declaration+cursor commit
    -> write/fsync/create local update
    -> contribution+snapshot cursor commit
```

第一个 commit 同时留下不可变 declaration 时间。第二个 commit 前退出只留下 declaration 和 orphan；cycle loss 与 publication 时间仍为 `NULL`。第二个 commit 后退出留下完整 published contribution、有限非负 cycle loss 和不早于 declaration 的 publication 时间。不存在 payload 已被选择但 snapshot 进度或指标尚未提交的中间状态。

#### Syncer 发布

```text
freeze in memory
    -> read/merge
    -> publish global
    -> publish outer
    -> conditional global_model commit
```

最后一步前的任意退出只留下 orphan。Commit 后 `global_model` 是唯一 current pointer；后继不需要知道前任的 frozen candidate。

#### Allocation-local replacement

```text
fence old owner + create pending request
    -> terminate and confirm old process
    -> mark submitting
    -> spawn replacement
    -> registration clears pending request
```

Durable fence 先于 kill。Wrapper 在 fence 后退出时，旧进程可能仍运行，但不能写；后继 wrapper 可从同一 request 继续。Replacement 只能在确认旧进程退出后启动。

#### Normal merge 与关闭竞争

```text
G<K: normal commit requires phase=open
close requires phase=open and global_model.version=K
```

关闭事务在 `G<K` 时必定失败，因此不能抢先冻结 `K-1 -> K`。达到 `K` 的 normal commit 成功后，后续关闭事务才能执行 `open -> preclosing`；此后 horizon 已完成，不存在合法的下一次 global commit。SQLite 的 phase、version 和 leader fence 条件共同阻止旧 merge 或旧关闭进程越过该边界。

## 4. 全局不变量

1. `global_model` 始终只有一行，只有该行指向的 model 是 current global。
2. SQLite 只能引用已经完成文件和目录持久化的 safetensors。
3. Contribution 不存在、空 payload、非空 payload 分别表示 Learner-facing 状态 1、2、3 的持久部分；declaration 时间随空行提交，cycle loss 和 publication 时间只随非空 payload 提交。
4. Stream cursor 不会在对应 declaration/publication 事实缺失时越过同一 durable continuation 边界。
5. 每个 stream 只有一个 current owner；每次 Learner 进程重启生成新 identity。
6. 每个 stream 至多一个 pending launch；创建 request 与消耗 launch budget 原子提交。
7. 每次受保护的 Syncer 写入只接受一个 owner/epoch；旧 leader 不能提交。
8. 所有 global commit 都是 `open` 阶段的 normal commit；包括 `K-1 -> K` 在内，每次前进都要求至少 `sync.quorum_min` 个 published update，并使用 02 的 Grace、freeze、权重、outer optimizer、artifact publication 和 CAS。
9. Phase、terminal generation、launch 累计数和 stream 进度不回退。
10. `preclosing`、`draining` 和 `finalized` 只允许在 current global 为 `K` 时出现；关闭流程不使用 contribution 形成候选，也不更新 `global_model`，只有 finalization 事务按 `AUTH-020` 只读终态 contribution 并写入 `run_state` 正式指标。
11. 已发布 contribution 不因发布者被 fence、替换或退出而失效。
12. 新 leader 按每个失效 `leader_epoch` 在线清理 SQLite 未引用的 global/outer 文件；replacement/capacity 路径只清理已失效 `learner_id` 的 local 文件。通用 cleanup 工具只处理最终 quiescent run，不在有效 leader 存在时执行在线扫描。

## 5. 运行目录初始化场景

| ID | 故障或延迟 | 持久观察与恢复 | 结果 |
| --- | --- | --- | --- |
| I01 | 配置解析或校验失败 | 最终目录与 staging 均未发布；报告输入错误。 | `M` |
| I02 | staging 目录创建前退出 | 没有运行状态；重试完整初始化。 | `A` |
| I03 | staging 创建后、写 `config.yaml` 前退出 | 只有隐藏 staging；最终目录不存在，重试使用新 UUID staging。 | `A` |
| I04 | 写 `config.yaml` 或 `run.json` 中途退出 | 部分文件只在隐藏 staging；任何 actor 都不得发现它。 | `A` |
| I05 | DDL 或包含 `created_at` 的初始行事务中退出 | staging 内 SQLite 由 rollback journal 回滚或保持不完整；不得留下一个可发布但缺少/重采样 `created_at` 的初始状态。最终目录不存在，重建 staging。 | `A` |
| I06 | 只发布 genesis global、尚未发布 outer 时退出 | 两者均未进入最终目录；重建 staging。 | `A` |
| I07 | 所有对象已完成、目录 rename 前退出 | 完整 staging 仍不构成 run；重试可以重新初始化，旧 staging 后续清理。 | `A` |
| I08 | 目录 rename 调用期间退出 | 在受支持文件系统上只观察到旧名字或最终名字，不接受半个最终目录。 | `A` |
| I09 | rename 已生效、调用结果丢失 | 重试发现最终目录，验证显式输入、run identity、DDL、包含既成 `created_at` 的初始行和 genesis 结构后按成功处理；不得重新采样运行起点。 | `A` |
| I10 | 自动生成的 `run_id` 与重试重新生成值不同 | 不重新生成后比较；最终 `run.json` 中的既成值属于已发布运行。 | `A` |
| I11 | 两个初始化器并发发布同一路径 | 一个 rename 成功；失败方验证赢家，不覆盖或删除最终目录。 | `A` |
| I12 | 最终目录存在但 config、run identity、schema 或 genesis 不完整 | 拒绝覆盖；该目录需要人工检查或删除后重新建立。 | `M` |
| I13 | 最终目录是 symlink 或路径越过预期根目录 | 启动校验拒绝。 | `M` |
| I14 | SQLite 共享锁、原子 rename 或 fsync 部署探测失败 | 最终目录不发布；不得切换到 JSON inbox。 | `M` |
| I15 | 初始化成功后旧 staging 仍存在 | actor 只打开最终目录；staging 不参与恢复，并按清理规则删除。 | `A` |
| I16 | Launcher 在 initializer `qsub` 后、全部 bootstrap actor 提交结果持久化前退出或丢失状态 | Final root 验证前不会提交 actor；验证后可能已提交部分 actor。两种情况均不自动恢复 Launcher 或重新执行启动命令；操作人员先核对和处理可能遗留的 PBS job 与 pending launch。 | `X` |

## 6. Learner 场景

### 6.1 启动、注册和身份

| ID | 故障或延迟 | 持久观察与恢复 | 结果 |
| --- | --- | --- | --- |
| L01 | Learner 在生成 identity 前退出 | Slot/pending 不变；新进程生成新 identity。 | `A` |
| L02 | 已生成 identity、注册前退出 | Identity 未写入；新进程不得复用它。 | `A` |
| L03 | 注册条件语句 commit 前退出 | Pending request 保留，slot owner 不变；后继从 pending 状态继续。 | `A` |
| L04 | 注册 commit 后响应丢失 | Learner 重读 slot；current owner、placement、job 与自身一致即成功。 | `A` |
| L05 | 两个进程持同一 request 并发注册 | 一条条件更新先清空 pending 并成为 owner；另一条 `changes()=0` 后退出。 | `A` |
| L06 | 实际进程已经启动，但 pending 仍为 `submitting` 或 `uncertain` | 进程提供匹配 request/placement/job，可直接完成注册。 | `A` |
| L07 | Pending 仍为 `planned` 时出现注册 | 违反 launch 顺序，注册被拒绝；先由 launcher 证明实际启动状态。 | `M` |
| L08 | Replacement 误用旧 `learner_id` | Fresh-ID 启动契约禁止该行为；实现必须把它作为 identity bug 拒绝。 | `M` |
| L09 | 已 fence 的旧 Learner 恢复执行 | 每次 SQL 写入的 current owner/state 条件失败；旧进程退出。 | `A` |
| L10 | 同一 placement 被另一 slot 抢先注册 | UNIQUE/条件检查使本次注册失败，不产生双 owner。 | `A` |

### 6.2 训练进度和 declaration

| ID | 故障或延迟 | 持久观察与恢复 | 结果 |
| --- | --- | --- | --- |
| L11 | Inner cycle 的 durable boundary 前退出 | Cursor 未前进；replacement 从上次 cursor 重做该段，允许重复计算但不跳过数据。 | `A` |
| L12 | Declaration 事务取得写锁前遇到 `SQLITE_BUSY` | 没有事务；Learner 停在边界有界退避，不继续越过 declaration。 | `R` |
| L13 | Declaration 事务中途退出 | Rollback 后 contribution、`inner_cycle_declared_at` 和 cursor 都未出现。 | `A` |
| L14 | Declaration commit 成功、响应丢失，原进程仍存活 | 重读发现自身空 payload 行、不可变 declaration 时间和对应 cursor，进入状态 2；不得覆盖为重试时间。 | `A` |
| L15 | Declaration commit 后进程崩溃 | 空 payload 和 cursor 保留；replacement 用新 identity 从 current global 状态 1 开始，旧 declaration 不恢复本地状态。 | `A` |
| L16 | Global 在 declaration 事务前已从 `X` 前进 | Version 条件失败，contribution 和 cursor 均不提交；Learner 采用 fresh global。 | `A` |
| L17 | Owner 在 declaration 事务前被 fence | Owner 条件失败，contribution 和 cursor 均不提交。 | `A` |
| L18 | Phase 在 declaration 前离开 `open` | 这只会在 current global 已为 `K` 后发生；phase/version 条件阻止新 declaration，Learner 进入完成等待。 | `A` |
| L19 | `last_progress_at` 更新响应丢失 | 重读 timestamp；已前进则继续，未前进且 owner 仍有效则重试。 | `A` |
| L20 | 状态 2 继续训练时崩溃 | Declaration 后尚未到 publication snapshot 的增量进度不持久；replacement 从已提交 cursor 重做。 | `A` |

### 6.3 Local update 发布

| ID | 故障或延迟 | 持久观察与恢复 | 结果 |
| --- | --- | --- | --- |
| L21 | 临时 safetensors 写入中退出 | 没有 SQL 引用；临时文件由旧 identity 命名空间清理。 | `A` |
| L22 | 临时文件 fsync 后、create-no-replace 前退出 | 只有临时文件，不是 published update。 | `A` |
| L23 | 最终 UUID 文件发布后、SQL 前退出 | Contribution 仍为空；文件是 orphan，Syncer 不会选择。 | `A` |
| L24 | Publication 事务中途退出 | Contribution 保持空 payload，snapshot cursor 不前进，`cycle_mean_loss` 和 `local_update_published_at` 仍为 `NULL`；文件仍为 orphan。 | `A` |
| L25 | Publication commit 成功、响应丢失 | 重读同一 contribution；路径、计数和 `cycle_mean_loss` 一致且 publication 时间非空即成功，采用首次提交时间，不发布第二个业务行。 | `A` |
| L26 | Global 在文件发布后抢先前进 | SQL version 条件失败；文件不被引用，Learner 采用新 global。 | `A` |
| L27 | Owner 在文件发布后被 fence | SQL owner 条件失败；旧 identity 文件可由 successor 清理。 | `A` |
| L28 | `K-1 -> K` 在 Learner 文件发布后、publication SQL 前提交 | Version 条件失败；文件保持 orphan，Learner 读取 `G==K` 后进入完成等待。 | `A` |
| L29 | Phase 在 publication SQL 前进入 `preclosing` | 该 phase 只可能在 current global 已为 `K` 后出现；phase/version 条件失败，文件保持 orphan，关闭流程不读取它。 | `A` |
| L30 | Safetensors 结构检查失败，或 snapshot loss 缺失、为负数或非有限 | 不填写 payload、`cycle_mean_loss` 或 publication 时间；当前进程报错，文件不成为候选。 | `M` |
| L31 | Publication metadata 已 commit 后进程退出 | Update、`cycle_mean_loss` 和两个时间戳继续属于 base `G` 的持久事实；update 仍是候选，不要求发布者存活或仍占用 slot。 | `A` |
| L32 | 状态 3 或 post-publish wait 中退出 | Replacement 不恢复 anchor/optimizer；旧 update 仍可被 Syncer 选择。 | `A` |
| L33 | 多次 replacement 为同一 base 产生多个 published identity | 所有行都保持候选；超过 `quorum_max` 时按 02 的确定顺序截断。 | `A` |
| L34 | Update 发布很慢，declaration 已被 Grace 看见 | 该 ID 只在首次作为新 pending 出现时延长一次；最终能否入选由 freeze 扫描决定。 | `R` |

### 6.4 Global adoption 和完成观察

| ID | 故障或延迟 | 持久观察与恢复 | 结果 |
| --- | --- | --- | --- |
| L35 | Learner 读取 current global 时文件暂时不可打开 | 在定向恢复窗口内重开；稳定失败时停止，等待 leader 记录 `error`。 | `R/M` |
| L36 | `G` 在训练期间前进一个版本 | 按 01 的 replace/rebase/predict 契约处理；SQL cursor 不决定本地参数恢复。 | `A` |
| L37 | `G` 跳过多个版本 | 丢弃 speculative work 并 direct replace；不跨多个版本 rebase。 | `A` |
| L38 | 观察到 `G == K` | 停止 optimizer，不加载 version `K` payload，等待本代关闭 participant/ack 流程。 | `A` |
| L39 | 观察到 `G > K` | 不继续训练；当前或后继 leader 把 authority horizon violation 记为 `error`。 | `M` |
| L40 | Learner 在 Grace/关闭等待中长时间暂停 | 不持有 SQLite transaction；恢复后重新读取 phase、owner 和 global，再决定继续或 ack/退出。 | `A` |
| L41 | `post_publish_latest_wait_seconds=0`，base `K-1` update 后的单次查询仍得到 `G=K-1` | Learner 立即释放训练资源并进入 `FINAL_WAIT`；此后每轮先按有限正数 `final_wait_poll_seconds` 等待，再读取一次 current global，不形成 busy loop，也不持有 SQLite transaction。 | `R` |

## 7. Syncer、领导租约和 merge 场景

### 7.1 Leader acquisition 和 lease

| ID | 故障或延迟 | 持久观察与恢复 | 结果 |
| --- | --- | --- | --- |
| S01 | 两个 candidate 同时取得空 lease | SQLite 条件更新只允许一个 owner/epoch；失败方保持 candidate。 | `A` |
| S02 | Acquisition commit 后响应丢失 | Candidate 重读 owner/epoch；与自身一致即成为 leader。 | `A` |
| S03 | Leader 在任何内存阶段退出 | Lease 最终进入 takeover 边界；后继递增 epoch，并从业务行重建。 | `A` |
| S04 | Renew 遇到短暂 `SQLITE_BUSY` | 在 lease 安全余量内重试；不在事务中执行 merge。 | `R` |
| S05 | Renew 延迟到 expiry 的时钟保护区 | 旧 leader 停止受保护动作，候选等待另一侧保护区后 takeover。 | `R` |
| S06 | 旧 leader 暂停超过 lease，后继已取得新 epoch | 旧 owner/epoch 的控制写入和 global commit 全部失败。 | `A` |
| S07 | 旧 leader 在失效前已经开始写大文件 | 可能留下旧 epoch orphan；新 epoch commit 不受影响，新 leader 按该失效 epoch 在线清理。 | `A` |
| S08 | 两台机器时钟误差在 `D` 内 | Leader 写入条件和 takeover 条件之间存在保护区，不出现可提交 lease 重叠。 | `A` |
| S09 | 实际时钟误差超过 `D` | Lease 安全论证失效；部署或监控必须终止运行。 | `X` |

### 7.2 Pre-quorum、Grace 和 freeze

| ID | 故障或延迟 | 持久观察与恢复 | 结果 |
| --- | --- | --- | --- |
| S10 | Pre-quorum 扫描时退出 | 没有内存状态需要恢复；后继读取 current `G` 后重新扫描。 | `A` |
| S11 | `0.7T`、`0.3T` 或 extension 等待中退出 | Grace 不持久；后继从新的 monotonic `t0` 重新等待。 | `R` |
| S12 | 多次 leader 依次在 Grace 中退出 | 每次都重新等待，可能显著延迟，但不会改变 contribution 或错误提交 global。 | `R` |
| S13 | Grace wait 期间 phase 离开 `open` | 可唤醒等待器在控制检查边界丢弃 Grace，normal commit 被 phase 条件禁止。 | `A` |
| S14 | Grace wait 期间 lease 丢失 | 独立 renewer/控制检查使旧 Syncer 停止；即使继续计算也不能 commit。 | `A` |
| S15 | 新 declaration 在计划扫描前到达 | 扫描首次看见 pending ID 后按 02 延长一个窗口。 | `A` |
| S16 | 已观察 declaration 一直不发布 | 它不重复触发 extension；quiet window 后 freeze。 | `A` |
| S17 | Published update 达到 `quorum_max` | 触发扫描立即 freeze，不再等待新 declaration。 | `A` |
| S18 | Freeze 扫描后又有 update commit | 迟到 update 不进入本轮；`G+1` 后成为 historical-base row。 | `A` |
| S19 | Freeze 后、merge 前退出 | 后继重新 Grace 和选择；新候选集合可以不同，但只有最终一次 commit 有效。 | `A` |
| S20 | Contribution 数超过 `quorum_max` | 按 `learner_id` 确定排序选择前 N 个；无需 selection table。 | `A` |

### 7.3 Payload、merge 和 publication

| ID | 故障或延迟 | 持久观察与恢复 | 结果 |
| --- | --- | --- | --- |
| S21 | Payload 打开遇到可恢复 OS 错误 | 在定向恢复窗口内重开，同时保持 lease；窗口结束仍失败则按下一项处理。 | `R` |
| S22 | SQLite 已引用的 candidate 稳定缺失、损坏或 tensor 不匹配 | 当前有效 leader 从 `open` 进入 `error`，写入稳定错误原因并清除租约；generation 保持 `0`，三个关闭时间保持 `NULL`。不得跳过该行让 successor 永久重复失败。 | `M` |
| S23 | Payload 加载或 GPU merge 中退出 | 没有 SQL mutation；后继重新选择和计算。 | `A` |
| S24 | Merge 时间超过 lease | 旧 leader 放弃 commit；后继重新 merge。配置应让独立 renewer 可运行，否则会重复浪费计算。 | `R` |
| S25 | Global 临时文件写入中退出 | 没有 SQL 引用；后继取得更高 epoch 后，由新 leader 按该失效 epoch 在线清理。 | `A` |
| S26 | Global 已发布、outer 未发布时退出 | `global_model` 未更新，两者都不是 current global。 | `A` |
| S27 | 两个文件已发布、SQL 前退出 | 两个文件均为 orphan；后继重新 merge。 | `A` |
| S28 | Normal commit 前 phase 已变为 `preclosing` | 该 phase 说明另一个 normal commit 已经把 current global 推进到 `K`；本次 version/phase 条件失败，文件为 orphan，关闭流程不使用它。 | `A` |
| S29 | 两个有效 leader 操作因 bug 竞争同一 `G` | Epoch fence 和 `version = G` 至多允许一条更新；另一方不能报告成功。 | `A` |
| S30 | Commit 成功、响应丢失，pointer 是自己的路径 | 重读后按成功处理，进入 `G+1`。 | `A` |
| S31 | Commit 响应丢失，pointer 仍为 `G` | Phase、lease 和 epoch 仍有效时重试原 CAS，否则放弃。 | `A` |
| S32 | Commit 响应丢失，pointer 是其他路径或更高 version | 自己的文件是 orphan；采用 fresh current global。 | `A` |
| S33 | Commit 后、内存 theta 更新前退出 | 后继从 `global_model` 加载 `G+1` 与 `.outer`，不重复提交。 | `A` |
| S34 | `G == K` | 不启动 Grace、不读 payload、不执行 outer step；开始或接续关闭流程。 | `A` |
| S35 | `G > K` | 不继续发布；进入受控 authority horizon error。 | `M` |
| S36 | Current global weights 存在但 outer sidecar 稳定缺失 | Current checkpoint 不完整，进入 `error`，不回退到历史 global。 | `M` |

## 8. SQLite 和共享文件系统场景

| ID | 故障或延迟 | 持久观察与恢复 | 结果 |
| --- | --- | --- | --- |
| D01 | 多个角色同时写不同表 | SQLite 仍只有一个 writer；短事务依次提交。 | `R` |
| D02 | `BEGIN IMMEDIATE` 返回 `SQLITE_BUSY` | 事务未开始；有界退避后从 fresh state 重试。 | `R` |
| D03 | Autocommit 条件写返回 `SQLITE_BUSY` | 不报告成功；重读业务行后重试同一条件动作。 | `R` |
| D04 | `COMMIT` 返回 `SQLITE_BUSY` | 事务仍在当前连接；关闭阻塞 cursor，只重试 commit，不重放事务体。Deadline 或 lease 进入保护区时回滚。 | `R` |
| D05 | SQL 发送前连接中断 | 没有 mutation；新连接重读并执行。 | `A` |
| D06 | Commit 生效后连接或响应丢失 | 新连接按业务主键和目标值确认成功。 | `A` |
| D07 | 进程在多语句事务中被 kill | Rollback journal 在下次访问时回滚未提交事务。 | `A` |
| D08 | Reader 把 cursor 带入 sleep 或 GPU 计算 | 违反访问契约并可能阻塞 commit；实现必须先物化结果和结束 read transaction。 | `M` |
| D09 | 分析工具误用可写连接 | Query-only 模式拒绝写入；分析查询不得改变协议。 | `M` |
| D10 | Constraint 失败 | 表示输入或实现违反契约，不作为普通锁竞争重试。 | `M` |
| D11 | `SQLITE_LOCKED` 持续出现 | 视为连接/shared-cache 使用错误，停止相关 actor 并诊断。 | `M` |
| D12 | `SQLITE_CORRUPT` 或数据库无法稳定读取 | 没有协议内副本可重建四表；停止运行并从备份恢复。 | `X` |
| D13 | SQLite 文件被删除 | Safetensors 不能重建 phase、cursor、pending launch 和 current pointer；协议内不可恢复。 | `X` |
| D14 | 文件系统锁在多主机间失效 | 可能出现两个 writer 或 journal 损坏；部署不受支持。 | `X` |
| D15 | 目录 rename 或 fsync 语义不可靠 | 文件先于 SQL 的持久性推理失效；部署不受支持。 | `X` |
| D16 | 磁盘在临时 tensor 写入时满 | SQL 不引用该文件；释放空间后重试或进入受控资源错误。 | `R/M` |
| D17 | 文件已发布后 SQLite 因磁盘满无法 commit | 文件保持 orphan；释放空间后按业务状态重试，不能假定已发布。 | `R/M` |
| D18 | SQLite commit 成功后存储整体回滚 | 超出 SQLite 和本协议可观察范围，需要存储级保护。 | `X` |
| D19 | 路径为 absolute、含 `..` 或解析后越过 run root | 写入前拒绝；读取器也不得打开该路径。 | `M` |
| D20 | SQL 行可读但 referenced 文件短暂不可见 | 在既有定向恢复窗口内重开；稳定失败转 `error`，不扫描其他文件猜测替代品。 | `R/M` |

## 9. Capacity、PBS 和 replacement 场景

### 9.1 Capacity 与 scheduler replacement

| ID | 故障或延迟 | 持久观察与恢复 | 结果 |
| --- | --- | --- | --- |
| P01 | `last_progress_at` 过期但 scheduler 仍确认 job live | 证据不足，不 fence；继续观察或由 allocation-local wrapper 处理。 | `R` |
| P02 | Scheduler 显示 terminal，但 progress 尚新 | 证据不足，不 fence；等待下一观测。 | `R` |
| P03 | Progress 过期且 live/historical 均给出终止证据 | 一个事务 fence owner、建立 replacement pending、增加 launch count。 | `A` |
| P04 | Fence/pending 事务中退出 | 全部回滚或全部提交，不出现已消费预算却没有 request。 | `A` |
| P05 | 事务 commit 后响应丢失 | 以 request id 和 slot 状态确认，不建立第二个 pending。 | `A` |
| P06 | 两个容量控制进程同时替换同一 stream | `pending IS NULL`、owner 和 capacity 条件只允许一个事务成功。 | `A` |
| P07 | 旧 Learner 在 fence 后提交 progress/declaration/update | Current owner/state 条件失败；已提交旧 contribution 不受影响。 | `A` |
| P08 | Job live 但内部 Learner 已死且没有 allocation wrapper | 双证据规则不允许 scheduler replacement；保持安全，但需要本地 supervisor、job 终止或人工处理。 | `M` |
| P09 | Learner 永久 hang 而 job 保持 live | 与 P08 相同；不以心跳单证据冒险启动并发 owner。 | `M` |

### 9.2 qsub 状态机

| ID | 故障或延迟 | 持久观察与恢复 | 结果 |
| --- | --- | --- | --- |
| P10 | `planned -> submitting` commit 前退出 | 仍为 planned；后继可以开始。 | `A` |
| P11 | `submitting` commit 后、qsub 前退出 | Live 与 historical 均无 job，后继把同一 request 退回 planned。 | `A` |
| P12 | qsub 成功、job id 写库前退出 | 后继按 request id 查询唯一 job 并写 submitted/started。 | `A` |
| P13 | qsub 明确失败且 scheduler 无对应历史 job | 同一 request 回到 planned；不重复增加 launch count。 | `A` |
| P14 | qsub 是否成功无法判断 | 进入 uncertain；不得盲目再次 qsub。 | `R` |
| P15 | Scheduler 查询暂时不可用 | 保持/进入 uncertain，等待下一证据。 | `R` |
| P16 | Live 查询为空、historical 尚未更新 | 结果不充分，保持 uncertain，不回到 planned。 | `R` |
| P17 | Live 或 historical 找到唯一匹配 job | 写 submitted 或 started，并保存 job id。 | `A` |
| P18 | 同一 request 查询到多个 job | 自动选择不安全，进入 manual_review。 | `M` |
| P19 | Job submitted 很久后才启动 | 保持 submitted，deadline 到达时重新查询；不创建并行 request。 | `R` |
| P20 | Job 已运行、状态推进仍为 submitted | Learner 本身可凭 request/placement/job 注册并清空 pending。 | `A` |
| P21 | Job terminal 且从未注册 | 清空本次 pending；后续仍需容量时创建新 request 并再次计入预算。 | `A` |
| P22 | Pending deadline 到达但 scheduler 仍不可用 | 进入 manual_review；deadline 不构成“没有 job”的证据。 | `M` |
| P23 | 人工确认没有 live/historical job | 同一 request 回到 planned，或明确放弃并清空。 | `M` |
| P24 | 人工确认唯一 job | 写 submitted/started；不创建第二个 request。 | `M` |
| P25 | 新 request 创建与 `G==K` 关闭竞争 | Request 先提交则 preclosing 负责解决；关闭先提交则 phase 条件阻止创建。 | `A` |
| P26 | `G<K` 时 launch budget 已耗尽 | 不创建 pending，也不提前关闭或降低 quorum；这超出当前“capacity/replacement 最终恢复 normal quorum”的支持假设，需要人工恢复容量。 | `M` |

### 9.3 Allocation-local replacement

| ID | 故障或延迟 | 持久观察与恢复 | 结果 |
| --- | --- | --- | --- |
| P27 | Wrapper 在 fence 事务前退出 | 没有状态改变；旧 Learner 继续。 | `A` |
| P28 | Fence/pending commit 后、kill 前退出 | 旧 Learner 已失去 SQL 写权限；后继 wrapper 从 planned request 继续 kill。 | `A` |
| P29 | 旧进程终止很慢或 kill 失败 | 不启动 replacement；保持 fenced/planned 并重试或人工处理。 | `R/M` |
| P30 | 旧进程已退出、wrapper 在 spawn 前退出 | Pending 仍在；后继继续到 submitting 并 spawn。 | `A` |
| P31 | `submitting` 后 spawn 结果不确定 | 按 request id 查询本地进程；存在则 started/直接注册，不存在则 planned。 | `A` |
| P32 | Replacement 已 spawn、wrapper 在 started 更新前退出 | Learner 可从 submitting/uncertain 注册；不会再启动第二个 owner。 | `A` |
| P33 | Wrapper 永久不再运行 | Durable fence 保证安全，但 replacement 不会自动启动；需要 supervisor 或人工接管。 | `M` |
| P34 | 旧 Learner 与 replacement 短暂同时占用计算资源 | Registration 前必须先确认旧进程退出；若实现违反该顺序，属于实现错误，不由 SQL 接受。 | `M` |

## 10. `G==K` 关闭场景

| ID | 故障或延迟 | 持久观察与恢复 | 结果 |
| --- | --- | --- | --- |
| T01 | `G<K` 时请求关闭 | `global_model.version=K` 条件失败；phase 保持 `open`，不建立 generation。 | `A` |
| T02 | `K-1 -> K` normal commit 与关闭请求并发 | 关闭在 `G=K-1` 时失败；normal commit 完整完成后，新的关闭事务读取 `K` 才能进入 preclosing。 | `A` |
| T03 | Preclosing commit 后响应丢失，或同一关闭动作重复执行 | 重读 phase 和 generation；既有 generation 表示关闭已生效，不再递增。 | `A` |
| T04 | Syncer 在 preclosing 中退出 | 后继取得新 epoch，从 registration deadline 和 pending 状态继续。 | `A` |
| T05 | 已有 pending 在 deadline 前成功注册 | 新 owner 读取 `G==K` 后不训练，并在进入 draining 时加入 participant。 | `A` |
| T06 | Deadline 前仍有 qsub uncertainty | 保持 uncertain/manual_review；不得假定没有 job，阻止 finalization。 | `M` |
| T07 | Registration 与 deadline 边界竞争 | Learner 只在 deadline 前保护区注册；Syncer 只在 deadline 后保护区裁决，中间只等待。 | `A` |
| T08 | Draining 跨表事务中退出 | Phase 和 participant slots 全部回滚或全部提交。 | `A` |
| T09 | Learner 在 current global 为 `K` 或 slot 变为 draining 后继续 optimizer/progress/declaration | Global、phase 或 owner-state 条件失败；Learner 必须停止。 | `A` |
| T10 | Learner 先观察到 `G==K`，preclosing 尚未提交 | 停止训练并等待 phase 推进；不为 base `K` 创建 contribution。 | `A` |
| T11 | 旧 base publication 与关闭 phase 并发 | 关闭只在 current global 为 `K` 后出现，因此 publication 的 version/phase 条件失败；文件为 orphan。 | `A` |
| T12 | Ack 事务中退出 | Ack 和可选最终 cursor 全部回滚或全部提交。 | `A` |
| T13 | Ack commit 后响应丢失 | Learner/Syncer 重读 generation、owner 和 resolution。 | `A` |
| T14 | Learner 在 ack 前崩溃且 scheduler 给出终止证据 | Syncer 条件写入 `hard_crash`。 | `A` |
| T15 | Drain deadline 到达但既无 ack 也无终止证据 | 该 participant 保持 unresolved 并阻止 finalization；deadline 本身不伪造 hard crash。 | `M` |
| T16 | 任意 global transition，包括 `K-1 -> K` | 都使用 normal `quorum_min`、Grace、freeze、`T_i^2/S_i`、outer optimizer、artifact publication 和 CAS。 | `A` |
| T17 | `G=K-1` 且 published update 少于 `quorum_min` | Phase 保持 `open`；capacity/replacement 补充 Learner，关闭流程不能启动。 | `R` |
| T18 | Capacity/replacement 恢复至少 `quorum_min` 个 published update | Syncer 走 normal 路径提交 `K`，不降低门槛。 | `A` |
| T19 | Normal `K` commit 成功但响应丢失 | 重读 `global_model` 确认 current version/path；不重复提交该 transition。 | `A` |
| T20 | Normal `K` publication 在文件或 SQL 边界退出 | 按 S25-S33 的 ordinary publication 规则形成 orphan、重算或确认 commit，不进入专用关闭恢复。 | `A` |
| T21 | Preclosing/draining 控制事务执行 | 只更新 run/slot 关闭状态，`global_model` 和 contribution 均不变化。 | `A` |
| T22 | 关闭服务尝试更新 global | 角色接口不提供该操作；即使误用底层 SQL，phase/version 条件也不允许合法的 `K -> K+1`。 | `M` |
| T23 | Finalization 条件与指标输入检查 | 同一 `BEGIN IMMEDIATE` 事务重新确认 current global 为 `K`、generation 匹配、所有 participant 已解析且没有 pending launch；按终态 identity 选择最大 published base 的 `cycle_mean_loss`，要求 `N>0`、输入有限且 `finalized_at>=created_at`，再用 `math.fsum` 计算平均。任一条件失败时不提交 finalized。 | `A` |
| T24 | `G<K` 时尝试 finalization | Current-global 条件失败，phase、lease 和四个 finalized 结果字段均不变化。 | `A` |
| T25 | Stale shutdown leader 恢复 | Owner/epoch/generation 条件阻止 phase、slot resolution、finalized 时间或指标写入。 | `A` |
| T26 | Finalize 事务中退出 | 要么保持 draining、有效 lease 和四个 `NULL` 结果字段，要么同时提交 finalized、空 lease、`finalized_at`、精确差值 `training_time_seconds`、`final_mean_loss` 和正 `final_report_count`；不得观察到部分结果。 | `A` |
| T27 | Finalize commit 后响应丢失 | 后继重读 finalized、空 lease 和完整自洽的四个结果字段后按完成处理，不重新选择 contribution、重采样终点或覆盖指标。 | `A` |
| T28 | 关闭中发现 current `K` artifact 或 finalization 指标稳定错误 | 条件写入 `phase='error'`，用实际错误原因覆盖 `close_reason` 并清除 lease；保留 `created_at`、已有 terminal generation 和关闭时间，四个 finalized 结果字段保持 `NULL`，不修改 participant，不报告 finalized。 | `M` |
| T29 | `G == K` 后启动关闭 | 不再执行 merge；只解决 pending/participant、收集 ack 或 hard-crash 证据，并由 Syncer finalization 直接计算和持久化 time/mean loss；不调用额外 summary 脚本。 | `A` |
| T30 | 运行处于 finalized/error 后 actor 恢复 | 所有协议 mutation 被 phase 条件拒绝；只允许读取、诊断和清理。 | `A` |

## 11. Artifact 和清理场景

| ID | 故障或延迟 | 持久观察与恢复 | 结果 |
| --- | --- | --- | --- |
| F01 | 当前 actor 明确收到 SQL 条件冲突 | 重读确认路径未引用且不再重试后，可删除自己的尝试。 | `A` |
| F02 | SQL 结果不确定 | 不删除文件；先重连并查业务行。 | `A` |
| F03 | New leader 取得更高 epoch | 新 leader 在本 epoch 的第一个受 leader fence 保护的业务动作前必须按每个失效 epoch 扫描；lease renewal 可以继续，`G<K` 时清理先于 candidate collection。旧 epoch 不可能再提交，只删除其命名空间内未被 `global_model` 引用的文件。 | `A` |
| F04 | Old learner 被 fence 或替换 | 旧 identity 不可能再发布 metadata；可删除其未引用 local update。 | `A` |
| F05 | Old learner 已发布的 contribution | 路径在引用集合中，清理器保留，即使 identity 已失效。 | `A` |
| F06 | 清理器读取引用集合时有 writer | 只清理已失去 fence 的命名空间；该命名空间不能新增 SQL 引用，因此快照不会漏掉未来有效 commit。 | `A` |
| F07 | Stale writer 在清理后又创建旧命名空间文件 | 它不能提交 SQL；新 leader 在下一 outer-loop 边界重扫该失效 epoch 并删除 orphan。 | `A` |
| F08 | Current leader/current learner 命名空间 | 新 leader 不扫描当前 epoch；replacement/capacity 路径不扫描 current learner，避免 publication 与 commit 之间的竞态。 | `A` |
| F09 | Finalized/error 且 actor quiescent | 可从全库引用集合执行完整 orphan 清理。 | `A` |
| F10 | `.outer` 未直接存列 | 由 current global weights 路径派生并加入引用集合。 | `A` |
| F11 | SQLite 已引用文件被人工删除 | 无冗余副本可恢复；进入 error 或从协议外备份恢复。 | `X` |
| F12 | Referenced file 结构损坏 | 有界重读后进入 error，不自动删除 row 或改选。 | `M` |
| F13 | Tensor 数值被静默改写但结构仍合法 | 无 SHA 设计无法检测；属于存储/信任边界。 | `X` |
| F14 | UUID 最终路径意外已存在 | create-no-replace 拒绝覆盖；生成新 UUID 重试，旧对象不被信任。 | `A` |
| F15 | SQL 中出现非规范相对路径 | 写入前或读取时拒绝并进入受控错误。 | `M` |
| F16 | 大量 failover 产生 global orphan | 每代新 leader 必须按全部失效 epoch 在线清理，并在 outer-loop 边界重扫；不等待运行结束才释放大文件。 | `A` |
| F17 | 大量 Learner crash 产生 local orphan | Slot fence/replacement 后按旧 learner identity 清理。 | `A` |
| F18 | 隐藏 staging 与正常 artifact 清理混在一起 | Staging 只由 initializer 清理；runtime cleaner 不把它解释为 update/global。 | `A` |
| F19 | 显式 data artifact 路径已存在且 header recipe、tensor 结构与 config 一致 | Compute-side initializer 直接复用；不创建 run-local binding。 | `A` |
| F20 | 显式 data artifact 路径已存在，但 header recipe 或 tensor 结构不同 | 初始化拒绝发布 final run root，不覆盖已有 artifact。 | `M` |
| F21 | Final run 发布后 data artifact 丢失或结构损坏 | Learner 停止；协议没有第二份输入副本，需从原始数据恢复同一路径或按受控错误结束。 | `X` |

## 12. 组合故障场景

| ID | 组合故障 | 恢复论证 | 结果 |
| --- | --- | --- | --- |
| C01 | Learner 发布文件时 Syncer 先 commit `G+1` | Learner SQL version 条件失败，文件 orphan；新 global 不引用它。 | `A` |
| C02 | Learner publication 与 replacement fence 并发 | Publication 先提交则 row 永久有效；fence 先提交则 publication 失败。 | `A` |
| C03 | Normal `K-1 -> K` merge、关闭请求和 leader takeover 同时发生 | 关闭必须等待 committed `K`；version、phase、owner/epoch 只允许一个合法顺序，其余文件为 orphan。 | `A` |
| C04 | 多个 Learner 同时 declaration，SQLite 又有长 reader | Writers 依次等待；每个 declaration/cursor 事务独立原子提交，长 reader 必须被访问层终止。 | `R` |
| C05 | Qsub 成功、提交进程退出、scheduler 暂时不可用、`G==K` 关闭到来 | Pending 保持 uncertain 并阻止进入 draining/finalization；scheduler 恢复后确认 job 或进入人工处理。 | `M` |
| C06 | Allocation wrapper fence 后退出，同时旧 Learner 继续训练 | 旧 Learner SQL 被拒绝；后继 wrapper 完成 kill 和 replacement。 | `A` |
| C07 | Leader 在 Grace 中退出，同时多个 replacement 发布 update | 后继重新 Grace，并从接管后可见的 committed rows 重新选择。 | `A` |
| C08 | Leader 在 global commit 响应丢失后被 kill | 后继只读 `global_model`；已提交则采用，未提交则重做。 | `A` |
| C09 | Normal `K` commit 后所有 Syncer 退出 | 新 leader 读取 current `K` 后开始或接续关闭；不会对 `K` 再执行 merge。 | `A` |
| C10 | SQLite 短暂 busy 导致 leader 失去 lease | 旧 leader 停止 commit；新 epoch 重做内存工作。正确但增加延迟。 | `R` |
| C11 | Disk 满发生在 local/global 文件发布与 SQL 之间 | SQL 不指向不完整文件；释放空间后重试，旧文件按 orphan 规则处理。 | `R/M` |
| C12 | 多个 stream 同时无响应，scheduler 历史查询延迟 | 每个 slot 独立保持 current/pending 状态；没有终止证据的 slot 不被冒险替换。 | `R/M` |
| C13 | 新 leader 在线 cleanup 与旧 leader 继续写文件并发 | 新 epoch 已使旧 leader 不能写 SQL；首次扫描可能漏掉晚到 orphan，但下一 outer-loop 边界重扫同一失效 epoch。保留集合保护 current commit。 | `A` |
| C14 | Close deadline、registration 和 clock skew 同时处于边界 | Deadline 两侧保护区使注册与裁决不重叠；代价是至多约 `2D` 的额外等待。 | `R` |
| C15 | Current global artifact 损坏并连续发生 leader failover | 第一个取得有效 fence 且稳定复现错误的 leader 按 `AUTH-017` 写 `error`。结果不确定时重读 phase、原因、lease 和 generation；后继不覆盖已提交的并发错误原因，也不无限 failover 重试。 | `M` |
| C16 | Finalized run 重启时仍有 staging、orphan 和 historical contributions | Phase 禁止新协议写；读取 current global 和完整引用集合后执行离线清理。 | `A` |

## 13. 延迟和性能审查

| 路径 | 稳态成本 | 故障成本 | 结论 |
| --- | --- | --- | --- |
| Learner declaration | 一个短跨表事务，同时写入 declaration 时间。 | `SQLITE_BUSY` 时停在 durable boundary 重试。 | 不需要 inbox 或 declaration history。 |
| Learner publication | 一份 local update 文件和一个短跨表事务，同时写入 cycle loss 与 publication 时间。 | 冲突产生 orphan；旧 identity fence 后清理。 | 不需要 content hash、proposal 或 receipt。 |
| `FINAL_WAIT` | 每个仍存活的最终 Learner 每隔一个有限正数 `final_wait_poll_seconds` 读取一次 current global。 | `K-1 -> K` 延迟时按同一间隔继续等待。 | 不执行 optimizer step、不持有 SQLite transaction，也不因 post-publish 等待为零形成 busy loop。 |
| Liveness | 沿用低频单行 update。 | 短暂 busy 延迟故障判定。 | 不与 tensor I/O 共用事务。 |
| Grace | 每个计划边界一次 base-key range scan。 | Failover 重新等待和扫描。 | PK `(base_global_version, learner_id)` 已支持该读取，不增加索引表。 |
| Merge | 两份 safetensors 和一次 global CAS。 | Commit 前失败需要重新 merge。 | 故障时浪费计算，但稳态没有 selection/publication 写放大。 |
| Leader lease | 一个单例行的周期 update。 | Lease 丢失导致重算和旧 epoch orphan。 | 独立 renewer 和 epoch cleanup 限制影响。 |
| Dynamic launch | 创建 request 时一个短跨表事务，状态推进为单行 CAS。 | Scheduler 歧义需要查询或人工处理。 | 不盲目 qsub，不需要 launch history。 |
| `G==K` 关闭 | Phase、participant、ack/hard-crash 和 finalization 使用短事务。 | Failover 从同一 generation 和 slot resolution 继续。 | 不读取 tensor，不形成 terminal candidate 或执行 merge；finalization 只读取有界的终态 contribution 元数据并写一行结果，不需要 terminal event log。 |
| Orphan cleanup | 正常无故障时几乎没有目录扫描。 | 新 leader 扫描失效 epoch；replacement/capacity 扫描失效 learner identity；离线工具只处理 quiescent terminal run。 | 大文件不必积累到运行结束，也不需要 publication intent。 |

预期的主要退化是「Syncer 反复在 Grace 或 GPU merge 中崩溃」。无 selection batch 时，每次 successor 都重新等待或计算。这不会产生错误结果，但恢复延迟与失败次数线性增长。为消除这项重算而持久化候选、merge intent 和半成品 outer state，会重新引入多表原子关系和过期恢复分支；对当前故障频率假设不划算，因此不加入。

SQLite writer 竞争由短事务和 `busy_timeout` 处理。任何实现若在事务中读取大 tensor、查询 PBS、kill 进程、sleep，或者让 analysis cursor 长时间保持打开，都会把设计从短串行写退化成全局阻塞；这些行为属于验收失败。

## 14. 故障场景反推并写回的设计修正

| 暴露场景 | 修正 |
| --- | --- |
| 重启复用 `learner_id` 可能重新授权旧进程 | Learner 和 Syncer 每个进程启动生成 fresh UUID identity。 |
| Cursor 与 contribution 分开提交可能跳过数据或制造空状态 | Declaration、publication、terminal ack 使用明确的跨表短事务。 |
| Proposal JSON 删除后正式 loss 没有持久来源 | `learner_contributions` 在 publication 事务内保存 `cycle_mean_loss`；Syncer finalization 按终态 Learner 和最大 published base 选择并把平均写入 `run_state`，不读取日志时间戳或调用额外 summary 脚本。 |
| Training time 被外部脚本用不同起止点重算 | Initializer 只写一次 `run_state.created_at`；Syncer finalization 在同一事务写 `finalized_at` 及其精确差值，正式 reader 只复制已提交结果。 |
| Normal merge 与 close 未定义先后 | 关闭事务强制检查 current global 为 `K`；`K-1 -> K` 仍完整走 normal merge。 |
| 独立 terminal quorum/merge 与 normal 协议形成重复契约 | 删除 terminal contribution、quorum、merge count 和 global commit；关闭只处理 participant 和 finalization。 |
| Grace 的长 sleep 延迟 terminal/lease 观察 | 使用 monotonic 目标时间和可唤醒切片，不增加 contribution scan。 |
| Lease 边界受机器时钟误差影响 | Leader 写入和 takeover 使用最大偏差两侧的保护区。 |
| 普通锁竞争可能被误判为运行错误 | 明确 `BEGIN IMMEDIATE`、autocommit busy、commit busy 和未知结果的不同处理。 |
| Malformed referenced candidate 会导致每代 leader 重复失败 | 稳定复现后按 `AUTH-017` 进入 `run_state.error`，写入原因、清除 lease 并保留关闭代次；不自动跳过。 |
| 运行期 Learner pending `qsub` 前后退出可能盲目重复提交 | 只有 live+historical 均证明不存在时才回到 planned；歧义进入 uncertain/manual_review。 |
| Allocation wrapper 在 kill 后、写 SQL 前退出会留下无法自动替换的 live job | 改为先 durable fence+pending，再 kill；replacement 只在确认旧进程退出后启动。 |
| 无角色归属的在线 cleanup 可能删除 publication 与 SQL commit 之间的文件 | 不提供通用在线 cleaner；新 leader 只按低于当前 epoch 的失效 epoch 清理，replacement/capacity 只按失效 learner identity 清理。 |
| 只允许离线 cleanup 会在反复崩溃时积累大 global orphan | 新 leader 在首个受 leader fence 保护的业务动作前和后续 outer-loop 边界必须重扫失效 epoch；lease renewal 可以继续，离线 cleanup 只处理 quiescent terminal run。 |
| 初始化 rename 成功但响应丢失无法判断 | 重试读取最终目录并做无摘要语义验证；并发初始化只接受一个赢家。 |

这些修正已经写入 02、03-1、03-2 和 03-3。没有新增表、JSON 文件或历史行。

## 15. 实施后的故障注入验收

实现阶段应把本文件场景映射到现有测试所有者，不按文档章节新建重复测试文件：

- Authority/SQLite 测试覆盖 `BEGIN IMMEDIATE`、commit busy、结果丢失、phase/epoch/owner CAS、从 `open` 与关闭阶段进入 `error` 的完整写入集合，以及 DDL 约束。
- Storage publication 测试在临时写、文件 fsync、create-no-replace、目录 fsync、第一份 global、outer、SQL commit 前后逐点 kill。
- Learner 测试覆盖 declaration+cursor+时间、publication+cursor+cycle loss+时间、loss 加权与 reset/carry、fresh identity、旧 owner fence、`post_publish_latest_wait_seconds=0` 与有限正数 `final_wait_poll_seconds` 的独立语义、`G==K` 完成等待和关闭阶段拒绝 publication。
- Syncer 测试覆盖 Grace 每个计划边界、wake-up、freeze、lease expiry、normal-close race、remerge、deterministic artifact error，以及 `error` 提交结果不确定时的重读和同一条件更新重试边界。
- Dynamic capacity 测试覆盖双证据 replacement、所有 pending 状态、qsub 结果丢失、manual review 与 allocation fence-first 顺序。
- Terminal 测试覆盖 `G==K` gate、`G<K` 拒绝、deadline 保护区、participant 集合、draining 跨表事务、ack/hard-crash、finalization、清 lease，以及关闭阶段进入 `error` 时保留 generation、时间和 participant，并证明该角色没有 global merge 路径。
- Syncer cleanup 测试覆盖 takeover 后、第一个受 leader fence 保护的业务动作前的失效 epoch 首次扫描，证明 lease renewal 不受扫描阻塞，并在 `G<K` 时先于 candidate collection；同时覆盖 outer-loop 边界重扫、current epoch/current global 保护、删除失败重试和 stale writer 晚到 orphan。Replacement/capacity cleanup 测试覆盖旧 learner identity；离线 cleanup 测试覆盖有效 leader 拒绝和 quiescent terminal run 的完整引用集合。
- 初始化测试覆盖 staging 的每个 crash prefix、rename 结果丢失、自动推断值重试和并发初始化。Initializer 内部恢复不得扩展为 Launcher 重启恢复；不对 initializer 提交后到全部 bootstrap actor 提交结果持久化前的 Launcher 崩溃执行故障注入，I16 作为明确的协议外边界记录。

每个故障注入至少验证：SQLite 业务行、被引用文件集合、未引用文件集合、旧 writer 后续写入结果、successor 恢复动作和最终 phase。只有静态 DDL 可执行或单次 happy-path 通过，不能视为本设计的容灾验证完成。
