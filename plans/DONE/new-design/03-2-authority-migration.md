# 03-2：从现有实现迁移到四表设计

- 状态：迁移已完成；旧设计和兼容路径已按当前设计删除
- 日期：2026-08-31
- 目标模式：`03-1-authority-schema.md`

本文是当前代码到目标设计的权威迁移清单。表结构不得从当前 `fs_diloco/storage/schema.sql` 或 01/02 的 SQL 片段渐进演化；目标 `CREATE TABLE`、`CREATE INDEX` 和表级约束必须与 [03-3-authority-ddl.md](./03-3-authority-ddl.md) 完全一致。Agent 的执行顺序和阶段门槛见 [04-implementation-plan.md](./04-implementation-plan.md)。

## 1. 迁移边界

本次迁移只支持创建新运行目录。实现删除旧 authority schema、旧动态 JSON 协议及其兼容读取路径，不迁移已有运行目录，不同时支持旧表和新表。

代码迁移完成后，生产协议状态只来自：

- `config.yaml`；
- `control/run.json`；
- `global_model`；
- `learner_contributions`；
- `run_state`；
- `learner_slots`；
- 已发布的 local update、global model 和 outer optimizer safetensors。

## 2. 运行目录初始化

1. 初始化器读取用户指定的配置 YAML，应用配置默认值、命令行覆盖、环境输入、运行标识推断和路径规范化，并完成配置校验。
2. 初始化器在最终运行目录的同级路径建立 UUID staging 目录。最终目录在全部初始化完成前不存在。
3. 初始化器在 staging 根部写入不可变 `config.yaml`，在 `control/run.json` 写入 `run_id`、SQLite 相对路径、原始命令行参数和本次初始化产生的推断参数。
4. 真实数据运行按 `data.preprocessed_artifact_path` 复用或构建外部 safetensors，并完成 header recipe 和 tensor 结构检查；synthetic data 跳过该步骤。
5. 初始化器创建 SQLite 文件，执行 `03-3-authority-ddl.md` 中的 DDL。
6. Compute-side initializer 在同一初始行事务中采样一次有限非负 Unix wall-clock，作为不可变 `run_state.created_at`，再插入 `global_model` 版本 `0`、`run_state` 单例行和全部 `learner_slots` 行。
7. 初始 global model 与 outer optimizer safetensors 在 staging 内完成 create-no-replace 发布和结构检查。
8. 初始化器关闭 SQLite 连接，完成文件和目录持久化，再以同级目录原子重命名发布最终运行目录，并对父目录执行 `fsync`。
9. 删除 `.complete`、旧 run descriptor、resolved-config hash、artifact policy、bootstrap marker、data artifact descriptor 和 parameter index 等协议元数据文件。运行目录只保留一份 `config.yaml`，`control/run.json` 不嵌入配置副本。

当前 `fs_diloco/tools/launch_independent_run.py::launch` 在提交 PBS actor 前同步调用 `initialize_run`，而 genesis 当前由 compute-side Syncer 在 `fs_diloco/runtime/syncer.py::_initialize_genesis` 创建。目标设计要求 genesis 在最终运行目录可见前已经存在，因此 Miyabi 生产 Launcher 按以下顺序工作：提交一个 compute-side initializer PBS job；等待该 job 成功并按本节完整重读 final root；随后为 bootstrap slot 建立/推进 pending launch 并提交 Syncer 与 Learner。Launcher 在初始化失败、未取得明确 initializer job ID、job 状态不确定或 final root 验证失败时停止自动启动流程，不得提交 actor。

本轮不提供 Launcher 故障恢复。生产启动假定同一个 Launcher 进程从 initializer `qsub` 之前持续存活，直到 final root 完整验证、Syncer 与全部 bootstrap Learner 的提交尝试完成，且每次提交的已知或不确定结果已写入对应 pending launch。

Launcher 在该窗口内退出、丢失进程状态、只提交了部分 actor，或未来得及持久化 `qsub` 结果时，均超出自动恢复和故障注入验收范围。实现不建立 Launcher-level initializer journal 或 bootstrap submission cursor/history，不恢复 Launcher 的提交遍历位置，也不保证重新执行启动命令不会造成重复提交。Slot 上的 bootstrap pending launch 字段仍然保留。

操作人员必须先核对可能遗留的 PBS job 和 pending launch，再决定人工处理方式。该边界不改变 initializer 自身的 staging/rename 恢复，也不改变第 7.4 节对正常运行期 Learner pending launch 的 PBS 提交恢复。

模型构造、真实数据预处理和 genesis tensor 发布不得迁到 Miyabi login node。本地开发或测试可以直接调用同一个 `initialize_run`，但调用环境必须允许模型和 safetensors 初始化；这不改变生产 PBS 顺序。

Parameter index 不再发布成文件。初始化器、Syncer 和 Learner 分别从 resolved model 配置构造同一模型，并在进程内调用确定性 parameter-index builder；safetensors 读取方按该内存 index 检查 tensor 集合和 shape。实现必须证明相同配置得到相同 index，且不调用 `load_param_index` 或读取 `control/param_index.json`。

真实数据预处理沿用当前确定性 recipe、并发 build 串行化、不可变 safetensors 和随机读取职责，但不沿用 `control/data_artifact.json`、run binding 或 SHA-256 cache identity。实现 03-1 第 2.3 节的 `data.preprocessed_artifact_path`、header recipe 比较和 sibling-lock publication；不同训练输入解析到同一显式路径时必须因 recipe 不同而拒绝启动。

初始化重试按最终目录是否存在分类：

- 最终目录不存在：使用新的 UUID staging 目录重新初始化；旧 staging 不进入协议读取范围，待初始化结束后清理。
- 最终目录存在：逐项读取 `config.yaml`、`control/run.json`、包含既成 `created_at` 的四表初始行、两份 genesis safetensors，以及真实数据运行的外部 data safetensors。显式输入与已有运行语义一致时按初始化已经成功处理；已有 `run.json` 中标记为自动生成的值和已有 `run_state.created_at` 作为该运行的既成值，不重新生成或重新采样后比较。不完整或不一致时拒绝覆盖。
- 并发初始化：只有一次目录重命名能够成功；失败方按上一条验证最终目录，不删除成功方或覆盖已有目录。

初始化验证只解析配置、JSON、DDL 行和 safetensors 结构，不计算内容摘要。

## 3. 旧持久状态映射

| 现有状态 | 新位置 |
| --- | --- |
| 校验后的完整运行配置 | `config.yaml` |
| run identity、初始化命令行参数和推断参数 | `control/run.json`、`run_state.run_id` |
| 当前 global model 指针 | `global_model` |
| Learner 声明和已发布 local update | `learner_contributions` |
| Syncer leader epoch、owner 和 lease | `run_state.leader_*` |
| controller phase、关闭原因和终止截止时间 | `run_state.phase` 及 `run_state` 的 terminal 字段 |
| 运行起点、finalization 终点和正式结果指标 | `run_state.created_at`、`finalized_at`、`training_time_seconds`、`final_mean_loss`、`final_report_count` |
| 容量观测 streak、节流时间和动态启动计数 | `run_state` 的 capacity 字段 |
| stream、当前 incarnation、placement、PBS job 和进度 | `learner_slots` 的 owner/progress 字段 |
| terminal fence、关闭时 cursor 和终止确认 | `learner_slots` 的 terminal 字段 |
| bootstrap、scale-out、replacement 和 allocation-local 启动 | `learner_slots` 的 pending launch 字段 |
| Run-local data artifact binding | 删除；resolved `data.preprocessed_artifact_path` 直接指向外部 safetensors，header 保存未摘要 recipe |
| Run-local parameter index | 删除；各 actor 从 resolved model 配置在内存中确定性构造 |

删除以下持久对象及其读写接口：

- command intent、command result 和命令历史；
- proposal、proposal receipt、cycle、cycle receipt 和 update history；
- Grace 候选集合、selection batch 和 publication intent；
- admission request、admission grant 和 admission receipt；
- operator inbox、allocation inbox、request claim 和动态 JSON 轮询器；
- 已完成 launch、已退休 incarnation、历史 placement、历史 progress 和历史 terminal event；
- 仅用于解释上述对象的索引、枚举、配置项和恢复分支。

### 3.1 已确定的配置迁移

| 当前配置 | 目标处理 |
| --- | --- |
| `data.cache_dir` | 保留为自动 data artifact 路径的基目录。 |
| `data.preprocessed_artifact_path` | 新增；resolved config 中 synthetic 为 `null`，真实数据为绝对规范路径。 |
| `sync.staleness_lambda` | 删除；02 不选择 historical-base update，也不计算 staleness。 |
| `sync.stop_after_outer_steps` | 保留名称，目标默认值为 `25`，且必须为正整数。该字段是 `K` 的唯一配置来源。 |
| `sync.stop_after_direct_weight_tokens_applied` | 删除；正常停止目标只有 `sync.stop_after_outer_steps=K`。 |
| `syncer.quarantine_records_per_contributor` | 删除；目标设计没有 quarantine 表或记录。 |
| `training.inner_steps` | 保留名称，目标默认值为 `100`，且必须为正整数。 |
| `learner.poll_latest_during_inner_steps` | 删除；01 固定状态相关查询边界。 |
| `learner.inner_poll_interval_steps` | 替换为 `learner.inner_cycle_poll_interval_steps`，默认 `100`。 |
| `learner.local_continue_poll_interval` | 新增，默认 `3`；单位按 01 的状态和 strategy 解释。 |
| `learner.adopt_global_after_upload` | 删除；01 的状态机始终按 strategy 和 fresh `G` 决定 adoption。 |
| `learner.post_publish_latest_wait_seconds` | 保留名称，默认改为 `2.0`。 |
| `learner.post_publish_latest_poll_seconds` | 删除旧字段，并新增 `learner.final_wait_poll_seconds`，目标默认值为 `2.0` 且必须为有限正数。旧值不迁移：旧字段控制的 post-publish 内部轮询已删除，新字段只控制 `FINAL_WAIT`。 |
| `learner.prediction.reconcile_timeout_seconds` | 删除；01 不在 cycle 结束时进入旧 reconciliation wait。 |
| `scaling.capacity_observation_retention_count` | 删除；目标只保存 current streak 和节流状态。 |
| `scaling.max_pending_launch_requests` | 删除；并发约束是每个 slot 至多一个 pending launch。 |
| `terminal.admission_close_policy` | 删除；关闭只能在 `global_model.version=K` 后开始，不再由独立策略选择提前关闭。 |
| `terminal.deadline_seconds` | 删除；`G<K` 不设置关闭期限。 |
| `terminal.registration_visibility_grace_seconds` | 保留；只用于 `G==K` 后解决已有 pending launch 和注册可见性边界。 |
| `terminal.drain_ack_timeout_seconds` | 保留；只用于关闭 participant 的 ack/hard-crash 等待，deadline 本身不构成 hard-crash 证据。 |
| `terminal.proposal_visibility_grace_seconds` | 删除；关闭流程不等待另一套 terminal contribution 或 visibility grace。 |
| `terminal.allow_preclose_admission_during_drain` | 删除；03 的 phase matrix 固定为 preclosing deadline 前只推进已有 pending launch，draining 不接受注册。 |
| `terminal.max_terminal_merges` | 删除；所有 global version 前进都属于 normal Syncer，关闭流程不执行 merge。 |

其他字段按 01、02、03 的实际消费者逐项检查。只被已删除协议路径使用的字段必须删除；仍用于 scheduler、lease、deadline、训练或 tensor runtime 的字段不得因名称陈旧而擅自移除。配置样例、解析测试、CLI help、实验 YAML 和文档必须与最终 `Config` 同步。

## 4. SQLite 访问层

### 4.1 连接模型

将当前只有 Leader 可写、其他角色主要通过文件请求的访问层改为角色直接写入：

- Learner 连接可修改自己的 `learner_contributions` 和当前 `learner_slots` 行；
- Syncer 连接可修改 `global_model`、`run_state` 和终止相关 slot 字段，并在 finalization 事务中只读终态 `learner_contributions` 后写入 `run_state` 正式指标；
- 容量控制及 PBS 提交进程可修改 `run_state` 的容量字段和 `learner_slots` 的 pending launch 字段；
- allocation wrapper 与操作工具可执行各自的条件更新；
- 分析工具使用 query-only 连接。

每个进程持有独立连接。保持 `journal_mode=DELETE`、`synchronous=FULL` 和有界 `busy_timeout`；不要求 WAL，也不加入应用级 revision 表、全局写队列或 JSON fallback。

单行状态转换使用 autocommit 条件语句。必须同时修改多个业务行时，先执行 `BEGIN IMMEDIATE`，在取得写资格后重读条件并完成短事务。事务内不得执行 safetensors I/O、tensor 计算、scheduler 查询、进程控制或 sleep。SELECT 必须取完结果并结束 read transaction，才能进入等待或耗时计算。

部署检查必须确认共享文件系统上的 SQLite 锁、文件 `fsync`、目录 `fsync`、create-no-replace 和同级目录原子重命名符合要求。检查失败时拒绝启动该运行目录。

### 4.2 条件写入

所有可重试写入以业务状态作为条件，并在提交后检查 `changes()` 或重读目标行：

- Learner 写入同时检查当前 slot owner、允许的 owner state、run phase 和 base global version；
- Syncer 控制写入同时检查 leader owner、leader epoch 和 lease；
- global model 提交同时检查 leader fence 和旧 global version；
- launch 更新同时检查 request id、revision 和当前 pending state；
- terminal 更新同时检查 terminal generation。

`BEGIN IMMEDIATE` 返回 `SQLITE_BUSY` 时事务尚未开始，调用方在业务 deadline 和 leader fence 仍有效时有界退避后重试。`COMMIT` 返回 `SQLITE_BUSY` 时事务仍由当前连接持有，调用方先结束阻塞自身的 read cursor，再重试 `COMMIT`；不得重新执行事务体。若重试期间 deadline 或 leader lease 进入保护区，回滚该事务。单条 autocommit 写入返回 `SQLITE_BUSY` 时重读业务行后重试原条件语句。

连接丢失、I/O 错误或 commit 响应丢失时，调用方关闭旧连接，重新连接并重读同一业务行。目标状态已经存在则继续；前置状态仍存在则重试原条件写入；出现冲突状态则停止当前动作并按该状态恢复。`SQLITE_LOCKED`、constraint bug、`SQLITE_CORRUPT` 和无法稳定读取数据库的错误不作为普通竞争无限重试，应进入受控错误。

## 5. Learner 迁移

### 5.1 注册和 fencing

1. Learner 从环境和启动参数取得 `stream_id`、`placement_id`、`pbs_job_id` 和 launch request id；进程启动时生成一次 UUID-based `learner_id`。当前 `learner_entrypoint.py` 的进程内 fresh identity 行为沿用，同一进程的注册重试复用该值，进程重启和 replacement 不得复用旧值。
2. Learner 加载运行目录根部的 `config.yaml`，读取 `control/run.json`，再按 `authority_relative_path` 连接 SQLite。
3. Learner 用一条条件更新把匹配的 pending launch 转为当前 owner，同时清空全部 pending launch 字段。注册允许从 `submitting`、`uncertain`、`submitted` 或 `started` 恢复；request id、目标 stream、placement 和已知 PBS job 必须一致。`planned` 尚未启动，不接受注册。
4. Learner 每次声明、发布和进度写入都重新检查自己仍是该 slot 的当前 owner。
5. 条件不再满足时，Learner 停止产生新的持久状态并退出；不得依赖本地缓存继续写入。

注册响应丢失时，Learner 重读 slot。若 current owner、placement 和 PBS job 已与自身一致，则注册成功；若 pending request 仍属于自身，则重试；否则退出。

### 5.2 训练进度

把当前持久化在 progress 事件或 progress 表中的数据位置和学习率阶段改为更新：

- `learner_slots.resume_cursor`；
- `learner_slots.completed_local_optimizer_steps`；
- `learner_slots.last_progress_at`。

Learner 在恢复时从这两个进度字段重建数据读取位置和学习率阶段，但仍从 current global 的状态 1 开始，不恢复旧进程的状态 2、状态 3 或模型内存。`last_progress_at` 按现有低频 liveness 周期独立推进；`resume_cursor` 和 `completed_local_optimizer_steps` 只在完整 inner cycle 后的 declaration、publication snapshot 或 terminal ack 这些 durable continuation 边界推进。

完成 inner cycle 后，declaration 插入、`inner_cycle_declared_at` 和对应进度推进必须在同一个 `BEGIN IMMEDIATE` 事务中提交。状态 2 中追加的训练进度、`cycle_mean_loss` 和 `local_update_published_at` 在 update metadata 发布事务中提交。Terminal ack 需要推进最终 cursor 时，进度与 ack 在同一事务中提交。事务失败时，不得只推进 cursor、只写入指标或只声明已经消费该段数据。

### 5.3 contribution

移除 proposal 文件、proposal pointer、cycle receipt 和 Authority ingestion：

1. Learner 在短事务中检查 current owner、允许的 phase、`global_model.version` 和 contribution 不存在，插入 `(base_global_version, learner_id)` 空 payload 行，写入不可变 `inner_cycle_declared_at`，并提交对应 stream 进度，进入 `DECLARED_CONTINUING`。
2. Learner 将 local update 写入同目录的唯一临时路径，完成 safetensors 结构检查后以 create-no-replace 方式发布到 UUID 尝试路径。
3. Learner 在短事务中重新检查 current owner、允许的 phase、current global 和空 payload 行，把 contribution 改为非空 payload，写入 snapshot step/token、按 01 计算的有限非负 `cycle_mean_loss`、不早于 declaration 的 `local_update_published_at` 和对应 stream 进度。
4. SQL 结果不确定时重读该行；同一路径、相同计数和相同 `cycle_mean_loss` 已存在且 publication 时间非空时按成功处理，并采用数据库中的首次提交时间。

移除 contribution 的 content SHA、文件名摘要以及所有 SHA-256 计算和校验。

## 6. Syncer 迁移

### 6.1 领导租约

每个 Syncer 进程启动时生成一次 fresh `leader_owner_id`。把 leader acquisition、renewal 和 takeover 改为对 `run_state` 单例行的条件更新；取得领导权时递增 `leader_epoch`。所有后续控制写入和 global model 提交都携带 owner、epoch 和 lease 条件。

设 `leader.max_clock_skew_seconds = D`。当前领导者只在 lease expiry 大于 `local_now + D` 时续约或执行受保护写入；候选只在 expiry 小于等于 `local_now - D` 时接管。Grace 和轮询的相对时间使用 monotonic clock。所有等待可按既有 scan 或 renew 周期切片，以便 phase 改变或 leader fence 丢失后停止 normal merge。

### 6.2 Grace、选择和 merge

移除持久 cycle、selection batch 和 publication intent：

1. Syncer 读取 `global_model.version = G`。
2. Syncer 在 Grace 窗口内读取 `learner_contributions` 中 `base_global_version = G` 的声明和发布状态。
3. Grace 结束时，Syncer 从当时已经发布的全部行中按 02 文档规则选取 merge 输入。选择不读取 `learner_slots`，也不检查发布者是否仍是当前 owner。
4. Syncer 在内存中保存本次选择，读取并检查对应 local update safetensors，然后执行 merge。
5. global model 和 outer optimizer 分别写入唯一 UUID 尝试路径并完成结构检查。
6. Syncer 用条件写入检查 leader fence、`run_state.phase = 'open'` 和 `global_model.version = G`，再把 `global_model` 更新为 `G + 1`。包括 `K-1 -> K` 在内的所有 global commit 都使用同一 normal 路径；第 8 节的关闭流程没有 global write。

merge 进程在第 6 步前失败时，不产生数据库恢复记录。后继 Syncer 重新读取 base version、重新等待或完成 Grace、重新选择并重新 merge。遗留的未引用尝试文件按第 9 节的 writer namespace 规则在线或离线清理。

第 6 步结果不确定时，Syncer 重读 `global_model`。指针已经指向自己的尝试路径时按成功处理；仍为 `G` 且 phase 和 leader fence 仍允许时重新执行提交；已指向其他路径、更高版本或关闭阶段时放弃自己的尝试结果。

候选或 current global 已由 SQLite 引用，但在 `leader.learner_recovery_wait_seconds` 内按 `sync.scan_interval_seconds` 有界重读后仍稳定地缺失、无法解码或违反 tensor 契约时，不得跳过该行后重新选择。持有有效 fence 的 Syncer 按第 6.3 节把 `run_state.phase` 转为 `error`；失去 fence 的进程只退出，由后继领导者重现并记录同一错误。

### 6.3 `error` 转换与结果恢复

把现有分散的错误状态写入收敛为一条 Authority 条件操作。调用方必须是持有有效 owner、epoch 和安全 lease 的 leader；后继进程必须先完成 candidate/takeover，不能以诊断工具或无租约进程直接写入。允许的源 phase 只有 `open`、`preclosing` 和 `draining`，转换不要求 current global 已为 `K`。

该操作在一个短事务中执行一条条件 `UPDATE run_state`：把 `phase` 设为 `error`，把 `close_reason` 写成非空且可稳定复现的实际错误原因，并把 `leader_owner_id`、`leader_lease_expires_at` 清为 `NULL`。如果关闭流程已经写入正常关闭原因，错误转换覆盖该字段；原值写入诊断日志。事务保留 `created_at`、`leader_epoch`、`terminal_generation`、`close_requested_at`、`registration_deadline`、`drain_deadline` 和容量字段，使四个 finalized 结果字段保持 `NULL`，并且不修改 `global_model`、`learner_slots`、pending launch、participant 或 artifact。

`terminal_generation=0` 时，错误转换保持三个关闭时间字段为 `NULL`，不得为错误状态创建关闭代次。已有关闭代次时，转换保留该 generation 及已有时间字段。写入影响一行且 `COMMIT` 成功后才能报告成功。连接中断或提交结果不确定时，调用方重新连接并重读 phase、`close_reason`、领导租约和 generation：

- 已为 `error` 且领导租约为空时，按已提交处理；错误原因不同则记录并发结果，不再覆盖；
- 仍处于允许的源 phase，且原 owner、epoch 和 lease 仍安全有效时，只重试同一条条件 `UPDATE`；
- fence、phase 或 lease 已改变时停止，不重放触发错误前的 merge、关闭或其他业务动作。

进入 `error` 后，actor 不再执行协议 mutation。保留的 pending、participant 和 artifact 状态只用于诊断；离线 cleanup 仍须等待领导租约为空且所有 actor 已停止。

## 7. stream、启动和 replacement 迁移

### 7.1 稳定 stream

以 `learner_slots.stream_id` 代替历史 placement、instance 和 stream 表之间的关系。replacement 复用同一 stream 行并继承 `resume_cursor` 与 `completed_local_optimizer_steps`。

### 7.2 一个未完成启动

bootstrap、PBS scale-out、replacement 和 allocation-local replacement 都写入目标 slot 的 pending launch 字段。同一 stream 只有在 `pending_launch_request_id IS NULL` 时才能创建新启动。

启动状态按以下路径推进：

```text
planned -> submitting -> submitted -> started -> 注册后清空
submitting -> planned | uncertain | submitted | started
uncertain -> planned | submitted | started | manual_review
submitted -> started | uncertain | 清空
started -> uncertain | 注册后清空 | 清空
manual_review -> planned | submitted | started | 清空
```

每次推进必须匹配 request id、revision 和当前状态，并增加 revision。`submitted`、`started` 必须有 `pending_pbs_job_id`。PBS 提交命令必须把 request id 写入 live 和 historical scheduler 查询均可返回的 job name 或环境变量。Learner 成功注册后设置 owner 字段并清空 pending launch 字段。

只有 live 与 historical 查询都明确不存在匹配 job 时，`submitting` 或 `uncertain` 才能回到 `planned` 并复用同一 request；该回退不再次增加动态启动累计数。已存在过的 job 已终止、永久拒绝或 request deadline 已结束时清空本次 pending；后续容量决策若仍需启动，建立新 request 并再次计入预算。

创建非 bootstrap pending launch、增加 `run_state.dynamic_launches_started` 并推进 `next_dynamic_launch_at` 必须在同一个事务中完成。请求以后失败或清除时不减少累计计数。

### 7.3 replacement

容量控制进程只有在同时具备持久进度过期和终止调度器证据时，才把当前 owner 从 `active` 改为 `fenced` 并创建 replacement pending launch。该事务保留旧 `current_learner_id`，直到新 Learner 注册成功。

旧 Learner 已经发布的 contribution 保持不变。fencing 只阻止它之后执行声明、发布和进度写入。

### 7.4 PBS 提交恢复

- `planned`：尚未提交，可以进入 `submitting`。
- `submitting`：先查询 request id、job name 和已知 placement；有唯一结果则写入 `submitted` 或 `started`，live 与 historical 均确认不存在时回到 `planned`，无法判定则写入 `uncertain`。
- `uncertain`：继续查询调度器；不得盲目再次 qsub。唯一 job 转为 `submitted` 或 `started`；确定不存在时回到 `planned`；仍无法消除歧义时进入 `manual_review`。
- `submitted`：查询 job；已启动则进入 `started`，查询暂时不可用则进入 `uncertain`，终止且未注册则清空本次 pending。
- `started`：等待匹配 Learner 注册；查询暂时不可用时进入 `uncertain`，超过 deadline 且有终止证据时清空本次 pending。
- `manual_review`：操作工具只能根据记录的 scheduler 证据确认唯一 job、证明不存在后回到 `planned`，或明确放弃并清空；不得直接创建第二个 request。

后继进程只根据 slot 当前 pending 状态和调度器证据继续处理，不读取 launch 历史。

### 7.5 allocation wrapper

删除 `control/inbox/*.json`、文件 claim 和 termination receipt。Allocation wrapper 先在一个事务中检查 `phase = 'open'`、目标 current learner、没有 pending launch 和剩余动态启动预算，再把 owner 置为 `fenced`、创建 `allocation_local/planned` request、增加动态启动累计数并推进节流时间。该 durable fence 必须先于终止旧进程。

事务提交后，wrapper 终止 pending request 指向的旧 Learner 并确认其已经退出；确认前不得启动 replacement。随后 wrapper 把 request 推进到 `submitting`，以 request id 启动新进程，并按本地进程证据推进到 `started` 或 `uncertain`。新 Learner 可从 `submitting`、`uncertain` 或 `started` 直接完成注册。

wrapper 在 durable fence 前退出时没有状态变化，旧 Learner 继续运行。它在 fence 后、终止前退出时，后继 wrapper 从同一 `allocation_local/planned` request 继续终止旧 Learner；旧 Learner 即使尚未退出，也不能再通过 owner 条件写入。SQL 响应丢失时，wrapper 用 request id 重读 slot，不创建第二个请求。

## 8. 完成后的关闭流程迁移

1. `run_state.phase` 在 `global_model.version<K` 时保持 `open`。Learner 数量不足时由 capacity/replacement 恢复，Syncer 继续按 02 等待 normal quorum；操作工具在 `G<K` 请求关闭必须得到条件失败，不能建立关闭代次、降低 quorum 或提交 global。
2. `K-1 -> K` 使用第 6 节的完整 normal quorum、Grace、candidate freeze、`T_i^2/S_i` merge、artifact publication 和 global CAS。该 commit 成功后，当前 Syncer 才可在一个 `BEGIN IMMEDIATE` 事务中检查 leader fence、`phase='open'` 和 `global_model.version=K`，再把 phase 改为 `preclosing`，递增 `terminal_generation`，写入 `close_reason`、请求时间和 registration deadline。操作工具没有旁路权限；只有在不存在有效 leader 且它按相同 candidate/takeover 契约取得 fresh owner/epoch 后，才能执行这笔事务。
3. `preclosing` 不再建立新启动。已有 pending launch 可在 registration deadline 前推进和注册；新注册的 Learner 读取到 `G==K` 后不开始训练。截止后，pending launch 必须取得取消、终止、注册或人工处理结果；不能确认外部状态的启动保持 `uncertain` 或 `manual_review` 并阻止进入 `draining`。
4. registration window 已结束且所有 pending launch 已解决后，Syncer 在一个短事务中重新检查 leader fence、`phase='preclosing'` 和 `global_model.version=K`，把 phase 置为 `draining` 并写入 drain deadline。该事务把当时 `current_learner_id IS NOT NULL` 且 `owner_state IN ('active','fenced')` 的每个 slot 作为本代 participant，统一写入 `owner_state='draining'`、generation 和 `close_resume_cursor`；`vacant` slot 不参加本代关闭。
5. Participant 不再执行 optimizer step、推进训练进度、声明或发布 contribution。Learner 停止后用 generation 和 current owner 作为条件写入 `terminal_resolution='acked'` 及 `terminal_ack_cursor`；Syncer 只有取得终止调度器证据后才能写入 `hard_crash`。Drain deadline 本身不证明 hard crash；没有 ack 或外部证据的 participant 继续阻止 finalization。
6. 所有 participant 已解析且没有 pending launch 后，Syncer 开始一个短 `BEGIN IMMEDIATE` 事务，重新检查 leader fence、`phase='draining'`、当前 generation 和 `global_model.version=K`。事务内从本代已解析 participant 取得终态 Learner identity；对每个至少发布过一次 local update 的 identity，选择最大 `base_global_version` 的 published contribution，以 `math.fsum` 计算不加权 `final_mean_loss` 和正 `final_report_count`。随后 Syncer 采样 `finalized_at`，计算 `training_time_seconds=finalized_at-created_at`，并在同一条件更新中把 phase 设为 `finalized`、写入四个 finalized 结果字段并清除领导租约。`N=0`、缺失、非有限或负时间使事务回滚，再按第 6.3 节进入 `error`。关闭期间出现其他不可恢复协议错误时同样转为 `error`，覆盖 `close_reason`，保留当前 generation、`created_at` 和关闭时间，不报告 `finalized`。

Finalization 提交结果不确定时，Syncer 重读 phase、generation、current global、participant resolution 和四个 finalized 结果字段。若 phase 已为 `finalized`、领导租约为空且结果字段完整自洽，则按已提交处理；不得再次选择 contribution、重新采样 `finalized_at` 或覆盖结果。关闭服务不读取 `learner_contributions` 来形成 candidate，也不拥有 quorum、Grace、outer optimizer、artifact publication 或 global CAS；第 6 步的只读聚合只服务 finalization 指标。后继 Syncer 从 `run_state`、各 slot 的 terminal 字段及必要的 contribution 行继续关闭，不通过重放 operator 命令、终止事件或额外 summary 脚本恢复。

## 9. 未引用文件清理

文件尝试路径按 03-1 的固定 layout 和 writer fence 分区：local update 使用 base version 与 `learner_id` 命名空间；global 和 outer 使用 leader epoch 与 owner 命名空间。文件创建者只有在 SQL 明确返回条件冲突、业务行重读确认未引用该路径，并且当前动作不会再重试时，才可删除自己的尝试文件；结果不确定时保留文件。

Leader epoch 的在线清理由新 leader 单独负责，不由通用 cleanup 工具或独立后台进程负责。新 leader 取得 epoch `E` 后，所有 `e<E` 的 epoch 均为失效 epoch。新 leader 在本 epoch 的第一个受 leader fence 保护的业务动作前执行一次清理；lease renewal 可以在清理期间继续，`phase='open'` 且 `G<K` 时清理先于 candidate collection。新 leader 在每个后续 outer-loop 边界重复执行：

1. 在短 read transaction 中读取 `global_model.weight_relative_path`，并把该路径及其派生 `.outer` 路径物化为保留集合；随后关闭 cursor 和事务。
2. 按 epoch 分别扫描 `globals/e{e}/`，其中 `e<E`。只删除不在保留集合中的 global/outer 尝试文件，不扫描 `globals/e{E}/` 或 genesis 命名空间。
3. 记录每个失效 epoch 的扫描结果和删除失败。旧 writer 在一次扫描后创建的晚到文件不能提交 SQL；新 leader 在下一 outer-loop 边界重新扫描并回收该 orphan。

扫描和删除不在 SQLite transaction 内进行。单个文件删除失败不回滚 leader acquisition，也不改变 current global、candidate 或 merge 结果；新 leader 在下一边界重试。即使 current global 位于失效 epoch，只要其 weights 或派生 `.outer` 在保留集合中，新 leader 也必须保留该文件。

Slot owner 被 fence、替换或完成 terminal resolution 后，replacement/capacity 路径可以按相同的引用集合规则清理旧 `learner_id` 命名空间中未被 `learner_contributions` 引用的尝试。该路径不扫描 leader epoch 命名空间。

离线 cleanup 工具只在 `phase IN ('finalized', 'error')`、领导租约为空且所有 actor 已停止后运行。它从 `global_model.weight_relative_path`、其 `.outer` 派生路径以及所有已发布 contribution 路径建立保留集合，删除该集合外的 UUID 尝试文件和未发布 staging 临时文件。初始化器遗留的隐藏 staging 目录只在确认对应最终目录不存在或已通过完整验证后清理。运行仍有有效 leader 时，离线工具拒绝执行，不降级为在线 leader-epoch cleaner。

完整故障切点、并发组合和恢复结果由 `03-4-fault-recovery-scenarios.md` 定义。

## 10. 代码和测试调整

### 10.1 当前代码迁移审计

以下是 2026-08-30 对当前代码的静态审计。它用于确定迁移落点，不把当前行为提升为目标契约。

| 领域 | 当前实现证据 | 目标迁移 | 现有测试所有者 |
| --- | --- | --- | --- |
| Schema 与 Authority | `fs_diloco/storage/schema.sql` 当前创建 32 张表；`fs_diloco/storage/authority.py` 的 `LeaderAuthority`、read model 和约 4600 行历史/ingestion 逻辑覆盖 command、cycle、selection、publication、membership、launch 和 terminal | 用 03-3 的四表 DDL整体替换；按 Learner、Syncer、capacity/PBS、allocation、operator 和 query-only analysis 暴露小型角色接口，不保留旧表 adapter | `tests/storage/test_schema.py`、`test_authority_operational.py`、`test_authority_membership.py`、`test_leader_authority_commands.py`、`test_publication.py`、`test_state_machine.py` |
| 运行目录与初始化 | `fs_diloco/tools/init_run.py::initialize_run`、`fs_diloco/storage/run_initializer.py` 和 `fs_diloco/storage/paths.py` 已有 UUID sibling staging、rename 和 `fsync`，但最终目录依赖 `.complete`、`run_descriptor.json`、resolved-config hash、artifact policy 和 bootstrap marker；`fs_diloco/core/run_descriptor.py` 负责摘要绑定 | 保留 staging/rename 持久化骨架，重写 staging 内容和完成验证；在初始行事务只采样一次 `run_state.created_at`；删除 descriptor/marker/policy/hash 路径；actor 只读根部 `config.yaml`、`control/run.json` 和四表初始行 | `tests/storage/test_run_initializer.py`、`tests/tools/test_launch_independent_run.py` |
| 配置、parameter index 与真实数据 | `fs_diloco/core/config.py` 仍含 staleness、旧 polling、proposal visibility 和 history-retention 配置；`fs_diloco/modeling/param_index.py::build_param_index` 可从模型确定性构造 index，但 runtime 仍读取 `control/param_index.json`；`fs_diloco/storage/data_artifact.py` 把外部 cache、run binding 和 SHA-256 identity 混在一起 | 以 01/02/03 的实际消费者重写配置；parameter index 只在内存构造；按 03-1 的 `data.preprocessed_artifact_path` 与 header recipe 拆除 run-local binding 和摘要身份，再保留预处理与随机读取职责 | `tests/test_config.py`、`test_param_index_roundtrip.py`、`test_tensor_codec.py`、`tests/storage/test_data_artifact.py` |
| Learner | `fs_diloco/runtime/learner_entrypoint.py` 通过 SHA-256 admission request/response 文件注册；`fs_diloco/runtime/learner.py::run_admitted_learner` 读取 latest/terminal/control 文件，发布 cycle receipt、proposal、pointer 和 terminal ack JSON | Fresh identity 直接注册 slot；从四表恢复 cursor/累计 step 和 current global；按 01 训练并维护 cycle loss；以 create-no-replace 写 update，在短事务中原子提交 contribution、declaration/publication 时间、`cycle_mean_loss` 与进度；terminal ack 直写 slot | `tests/runtime/test_learner_entrypoint.py`、`test_learner_control.py`、`tests/test_adoption_strategy.py`、`test_inner_scheduler.py`；旧 `tests/protocol/test_cycle_receipt.py`、`test_proposal.py` 和 ingestion 测试删除或改归现有行为所有者 |
| Normal Syncer 与 merge | `fs_diloco/runtime/syncer_entrypoint.py` 读取 descriptor 并发布 control heartbeat；`fs_diloco/runtime/syncer.py::_wait_for_merge_candidates` 使用单段短轮询 Grace，`_normal_merge_quorum_max` 可动态改变上限，`_ingest_proposals` 扫描文件；`MergeService.merge_once` 使用 selection/publication intent 和旧 token/staleness 权重 | Leader 直接写 `run_state`；按 02 执行 `0.7T + 0.3T + n*0.2T` 和一次 freeze；移除 ingestion、dynamic quorum 和持久 selection；保留 tensor load/reduction、`outer_optimizer_step` 与 file-before-SQL 骨架，改为 `T_i^2/S_i` 和 03 global CAS | `tests/runtime/test_syncer_composition.py`、`test_syncer_fault_boundary.py`、`tests/test_merge.py`、`tests/storage/test_publication.py` |
| Capacity、PBS 与 replacement | `DynamicCapacityService` 读取历史 capacity/instance/launch 表和 operator JSON；其 `_confirmed_lost_instance` 已使用 progress stale 加 scheduler terminal 双证据；`fs_diloco/runtime/pbs_scheduler.py` 已有 qsub/qstat 和 request-id 查询 | 保留双证据与 scheduler adapter，改为 `run_state` capacity 字段和每 slot 一个 pending launch；严格使用 03 的状态名、revision、deadline、budget 原子事务和 uncertain/manual-review 恢复；删除历史 observation 和 operator 文件 | `tests/runtime/test_dynamic_capacity_service.py`、`test_pbs_scheduler.py`、`test_syncer_startup_admission.py`、`tests/storage/test_launch_authorization.py` |
| Allocation-local | `fs_diloco/storage/allocation_local.py`、`fs_diloco/runtime/syncer.py::_authorize_allocation_local_replacements` 与 `do_experiments/full_protocol/experiment05/rank_wrapper.py` 依赖 wrapper manifest、termination receipt、摘要和 Syncer ingestion | Wrapper 先直接提交 slot fence 与 `allocation_local/planned` pending request，再确认旧进程退出并启动 replacement；按 request id 重读未知 SQL 结果；删除 manifest/receipt/ingestion，改写 Experiment 05 evidence | `tests/runtime/test_syncer_composition.py`、`test_syncer_startup_admission.py`、`tests/storage/test_launch_authorization.py`、Experiment 05 validator/evidence |
| Terminal 与 operator | `TerminalService` 读取 controller/terminal/fence/history 表及 drain/ack JSON；`fs_diloco/storage/terminal_request.py` 和 `fs_diloco/tools/request_terminal_close.py` 发布 manual request 文件 | Syncer 在 current global 为 `K` 时自动推进关闭；操作工具不得绕过 leader fence，只有取得同类 owner/epoch 后才能执行同一条件事务；按 generation/deadline 驱动 participant 和 ack/hard-crash，finalization 直接计算并持久化 training time 与 mean loss，不建立 terminal candidate/quorum 或提交 global；删除 terminal request/ack/control 文件 | 改写 `tests/runtime/test_terminal_service.py`、`tests/tools/test_request_terminal_close.py` 和现有 Authority owner；删除只验证 JSON request 的 `tests/storage/test_terminal_request.py` |
| 分析、清理、实验和脚本 | `fs_diloco/tools/analysis.py`、`clean_run.py`、`tools/summarize_runs.py`、Experiment 05 supervisor/evidence 和 `scripts/miyabi/agent/run_validation_suite.py` 读取 descriptor、旧表、摘要、动态 JSON 或旧测试清单 | 分析和 Experiment 05 production reader 只读 config/run.json/四表，直接复制 finalized `run_state` 指标，不重新选择 contribution 或计算 training time/mean loss；new-design 路径停止使用 `tools/summarize_runs.py`。Syncer takeover 路径负责失效 leader epoch 在线清理，replacement/capacity 路径负责失效 learner identity 在线清理，`clean_run.py` 只负责 quiescent terminal run 离线清理；先改写 validation suite 并完成 new-design 代码测试，再按 04 适配 Experiment 05 evidence。Experiment 04 不修改，只把其 `experiment.yaml` 作为 Experiment 05 新配置的只读基准；对旧运行目录明确拒绝 | `tests/tools/test_analysis.py`、`tests/test_clean_run.py`、Experiment 05 validators |

静态审计确认现有模型训练、outer optimizer、PBS 查询、staging rename 和基础 safetensors 读写可以作为局部实现材料；当前 Authority、run identity、admission、ingestion、publication、terminal 和 evidence 路径不能通过兼容层保留。Digest-free data resolver 与 compute-side genesis 初始化已经在 03-1/03-2 固定语义，必须先落地并通过阶段门槛，不能延期为兼容路径。

#### 10.1.1 实施前 live source 复核

`PLAN-P0-W02` 于 `2026-08-30T19:39:41+09:00` 在起始版本 `b6681c4` 上先使用 CodeGraph，再核对工作区源码、测试目录和 Experiment 05。工作区当时没有未提交的用户改动。复核结果如下：

- `fs_diloco/storage/schema.sql` 仍创建 32 张表；`fs_diloco/storage/authority.py` 共 4666 行，`LeaderAuthority` 仍从第 640 行开始。原审计对旧 Authority 规模和职责的判断没有漂移。
- `fs_diloco/tools/launch_independent_run.py::launch` 仍在 Launcher 进程中直接调用 `fs_diloco/tools/init_run.py::initialize_run`，然后先提交 Syncer、再逐个提交 bootstrap Learner。`initialize_run` 仍写 descriptor、`.complete`、artifact policy 和 bootstrap marker；genesis 仍由 `fs_diloco/runtime/syncer.py::_initialize_genesis` 构造。阶段 0 调用图所需的前置冲突仍存在。
- `Config` 仍包含 03-2 第 3.1 节列出的旧 staleness、polling、history、admission 和 terminal 字段；`RunPaths` 仍暴露 descriptor、binding、persistent parameter index、registration、receipt、terminal 和 summary 路径。`load_param_index` 的生产调用仍可从 Learner 到达，Syncer 仍写 `control/param_index.json`。
- Learner 仍从 descriptor 和 admission JSON 启动，读取 latest/control 文件，发布 cycle receipt、proposal 和 terminal ack；Syncer 仍 ingestion proposal/admission/allocation-local 文件，使用 selection/publication 状态和 control heartbeat。Merge 仍支持 `purpose='terminal'` 并使用 staleness 权重。
- Dynamic capacity、PBS、allocation-local、terminal、analysis、cleanup 和 validation suite 仍使用原审计列出的旧表或动态文件。Experiment 05 仍读取 descriptor、summary、旧 Authority 表、data binding、allocation-local manifest/receipt 和摘要，并重新计算正式 training time。
- 03-2 第 10.1 节列出的测试所有者仍存在。明确应删除的六个旧协议测试文件也仍存在；没有发现新的测试所有者需要加入迁移表。

因此，本次复核没有发现需要调整 01–03 契约或第 10.1 节迁移范围的 live-source 漂移。精确配置映射和 Launcher 目标调用图分别记录在 `reports/checked/new-design/phase0/config-matrix.csv` 与 `reports/checked/new-design/phase0/launcher-callgraph.md`。这两份文件只提供实施和证据索引，不拥有运行时契约。

### 10.2 删除或重写的代码路径

- 重写 authority schema 初始化和 SQLite 访问层，只暴露四表操作。
- 重写 `RunPaths`、初始化结果对象和 actor 启动参数；删除 `LoadedRunDescriptor`、descriptor identity、bootstrap marker 和 artifact policy 的生产消费者。
- 更新 `Config` 到 01/02/03 的唯一配置面；删除只服务旧 staleness、history、proposal、admission、control publication 和摘要契约的字段。
- 保留进程内 parameter-index 构造及必要 tensor 变换，删除持久 index reader；拆分真实数据 cache 的通用预处理/读取与已删除的 run binding。
- 删除 filesystem proposal、receipt、command、admission、operator 和 allocation inbox 的生产路径。
- 删除依赖历史 event 表、cycle 表、launch history 和 publication intent 的恢复器。
- 将 Learner、Syncer、容量控制、PBS 提交、allocation wrapper 和操作工具改为直接条件 SQL。
- 将离线分析、cleanup、实验 supervisor/evidence 和 validation suite 改为读取目标状态；new-design 正式指标 reader 只复制 finalized `run_state` 字段，不调用额外 summary Python 脚本；对旧运行目录明确报不支持。

### 10.3 验证所有者

在现有测试所有者中改写测试，不为迁移阶段另建重复测试文件：

- storage publication：状态 1/2/3、declaration/publication 时间、cycle loss、发布崩溃点、SQL 结果丢失和 global CAS；
- dynamic capacity：每 stream 一个 pending launch、qsub 不确定恢复、replacement 双证据和 allocation wrapper 重试；
- terminal service：`G==K` gate、participant 集合、deadline、generation、ack、hard crash、Syncer finalization 指标原子写入和后继 takeover；
- authority schema：DDL 约束、角色条件写入和 leader fence；
- 端到端运行：新运行目录初始化及不可变 `created_at`、Learner 直接发布、Syncer merge、replacement 继承进度、终止恢复，以及 03-1 定义的 Syncer finalization 时间和终态 Learner last-contribution loss 汇总。

删除只验证旧表、动态 JSON、历史事件重放、selection batch 或 publication intent 的测试和 fixture。当前已明确只属于被删除对象的文件包括：

- `tests/protocol/test_cycle_receipt.py`；
- `tests/protocol/test_proposal.py`；
- `tests/storage/test_admission_request.py`；
- `tests/storage/test_artifact_policy.py`；
- `tests/storage/test_proposal_adjudication.py`；
- `tests/storage/test_terminal_request.py`。

如果其中存在仍需保留的可观察行为，把该断言迁入上方最近的现有所有者后再删除文件，不保留旧对象名作为测试容器。`tests/storage/test_data_artifact.py` 应改写为 digest-free external cache 测试，不因删除 run-local binding 而整体删除；`tests/storage/test_publication.py` 应改写为 create-no-replace、file-before-SQL 和 crash-prefix 所有者。

## 11. 实施顺序

本节的 `MIG-*` 是迁移交付顺序的稳定 ID。执行记录直接引用这些 ID；Coordinator 不得按当次任务拆分重新编造 `MIG-*` ID。

- **MIG-001** — 将 digest-free data resolver、compute-side genesis 初始化、唯一配置面和 actor 启动参数落实为配置矩阵、调用图和测试；这些接口没有通过明确验收前不修改 runtime 状态机。
- **MIG-002** — 落地 03-3 四表 DDL、角色连接基础、`config.yaml`、`control/run.json`、不可变 `run_state.created_at` 和新运行目录 staging 初始化。
- **MIG-003** — 落地角色直写的 SQLite 条件操作、跨表短事务、busy/unknown-result 分类和 fence 测试。
- **MIG-004** — 迁移 Learner 注册、progress、三状态 contribution、cycle loss、declaration/publication 时间、global adoption、独立 `FINAL_WAIT` 轮询和 terminal observation。
- **MIG-005** — 迁移 Syncer leader、按失效 epoch 的新 leader 在线清理、分阶段 Grace、freeze、`T_i^2/S_i` merge 和 global commit。
- **MIG-006** — 迁移 stream、capacity、PBS launch、allocation wrapper 和 replacement。
- **MIG-007** — 迁移 `G==K` 后的关闭流程、Syncer finalization 指标计算和操作工具；在同一事务持久化 `finalized_at`、`training_time_seconds`、`final_mean_loss` 和 `final_report_count`，删除独立 terminal contribution、quorum 和 merge 路径。
- **MIG-008** — 迁移 analysis、cleanup 和 validation suite；正式 reader 只读取 03-1 定义的 finalized `run_state` 指标，new-design 路径不再调用 `tools/summarize_runs.py` 或维护另一套 loss/time oracle。删除旧 schema、动态 JSON、摘要及全部兼容路径，并完成 new-design 生产实现的受影响测试与 03-4 故障注入；此项完成前不修改 Experiment 05。
- **MIG-009** — 在 new-design 代码实现和测试完成后，按 04 适配 Experiment 05，执行 `EXP05-S01`–`EXP05-S07` 七组正式实验及最终 evidence 审计；Experiment 04 保持不变，只提供只读配置基准。

每一步的任务拆分、输入、禁止项、最小验证和交接门槛见 [04-implementation-plan.md](./04-implementation-plan.md)。
