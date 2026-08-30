# 04：Agent 实施顺序与阶段门槛

- 状态：可执行计划；实现尚未开始
- 日期：2026-08-30
- Package entry：`plans/DOING/spec/new-design/README.md`
- Workflow：`plans/workflow-v2.md`
- Execution start：`PLAN-P0-W01`
- 输入：README 注册的 01、02、03 系列权威文档
- 目标：把当前 `fs_diloco` 整体迁移到新运行目录、四表 Authority 和新 Learner/Syncer 协议

本文只安排实施，不定义新的运行时契约。算法以 01、02 为准；字段语义、事务、fence、恢复和迁移以 03-1、03-2 为准；DDL 只以 03-3 为准；故障预期以 03-4 为准。Agent 发现契约缺口时先修改拥有该契约的设计文档并记录决定，不得在代码中增加未说明的 fallback、兼容层或第五张表。

## 1. 实施原则

1. 按 [Spec Implementation Workflow v2](../../../workflow-v2.md) 在独立 task branch 上执行，并建立 `reports/DOING/new-design/` 下的 `execution.md`、`requirements.csv`、`progress.md` 和 `failures.md`。
2. 开始前记录 `HEAD`、`git status --short`、当前 staged paths 和所有用户改动。只 stage 本任务拥有的路径，不使用 `git add .` 或 `git add -A`，不推送分支。
3. 这是 current-design-only replacement。最终仓库不保留旧运行目录读取、旧表 adapter、动态 JSON fallback、旧参数别名、摘要校验模式或双写期。
4. 每个阶段先完成最小实现和最小受影响验证。只有共享接口确实扩大影响或检查失败时才扩大测试；不得仅因 commit 变化重跑全部测试或全部实验。
5. 在运行 pytest、Ruff 或项目虚拟环境检查前，按仓库规则使用 `miyabi-development` 流程进入交互式 compute node。模型构造、训练、GPU、MPI 和分布式验证不得在 login node 执行。
6. 修改现有模块时扩展其现有测试所有者。只验证已删除协议对象的测试直接删除；覆盖仍需保留行为的测试迁移到最近的现有所有者，不按实施阶段创建重复测试文件。
7. 每个阶段结束时提交一个或多个职责单一、可独立审阅的 commit，并在 execution records 中记录 commit、验证命令、环境、结果、未决风险和下一阶段输入。

执行 Agent 不得以本文件作为孤立入口。它必须先从 package entry 取得权威成员、契约所有权和阅读顺序，再使用本文件安排阶段。

`requirements.csv` 至少使用以下稳定引用：

- `LRN-001`–`LRN-064`：`01-learner.md` 的 Learner 验收项；
- `SYN-001`–`SYN-051`：`02-syncer.md` 的 Normal Syncer 验收项；
- `AUTH-001`–`AUTH-020`：`03-1-authority-schema.md` 的 Authority 约束；
- `DDL-001`–`DDL-007`：`03-3-authority-ddl.md` 的 DDL 验收项；
- `MIG-001`–`MIG-009`：`03-2-authority-migration.md` 的迁移交付项；
- `I01`–`I16`、`L01`–`L41`、`S01`–`S36`、`D01`–`D20`、`P01`–`P34`、`T01`–`T30`、`F01`–`F21` 和 `C01`–`C16`：`03-4-fault-recovery-scenarios.md` 的场景；
- 本文的 `PLAN-P{0..8}-Wnn`、`PLAN-P{0..8}-Gnn`、`EXP05-CFG01`、`EXP05-S01`–`EXP05-S07` 和 `EXP05-A01`–`EXP05-A03`。

Coordinator 必须从权威文档逐项复制这些 ID，并在 notes 中记录源文件和条目标题；不得使用章节号、列表序号或当次实施拆分重新编号。ID 只用于建立稳定证据索引，不能修改原条款的门槛或含义。

## 2. 当前实现基线

03-2 的“当前代码迁移审计”记录了完整源码迁移表。执行前必须重新核对 live source；以下基线只说明阶段依赖：

- 当前 `fs_diloco/storage/schema.sql` 创建 32 张表，`fs_diloco/storage/authority.py` 同时拥有 command replay、ingestion、selection、publication、membership、capacity 和 terminal。目标不是在其上增添四张表，而是删去旧模式并收敛为 03-3 的四表接口。
- `fs_diloco/tools/init_run.py` 与 `fs_diloco/storage/run_initializer.py` 已提供可复用的 sibling staging、原子 rename 和 `fsync` 骨架，但当前 final root 依赖 descriptor、`.complete`、hash、artifact policy 和 bootstrap marker。
- Learner 目前通过 admission JSON 注册并发布 cycle receipt/proposal；Syncer 目前 ingestion 这些文件并使用 selection/publication 表。两端必须按阶段 3、4 成对迁移。
- `DynamicCapacityService` 已有 progress stale 加 scheduler terminal 的 replacement 双证据，`pbs_scheduler.py` 已有 request-id 查询；这些可观察行为保留，但持久状态迁入 `run_state`/`learner_slots`。
- Experiment 05、analysis、cleanup、summary 和 validation suite 直接读取旧文件或旧表。Experiment 05 必须等阶段 0–7 的 new-design 代码实现和测试全部完成后再适配；Experiment 04 只提供基准配置，不在本计划中修改或执行。旧 evidence 不能作为新协议 PASS。

## 3. 阶段 0：准备与两个前置接口

### 3.1 工作

- **PLAN-P0-W01** — 建立 branch 和四份 execution records，记录 README 注册的七个权威成员，并明确 `README.md` 只是 entry/manifest、排除在权威成员清单之外；按本文注册表枚举全部稳定 ID，不重新编号，也不从 README 摘要创建 requirement 行。
- **PLAN-P0-W02** — 使用 CodeGraph 和 live source 更新 03-2“当前代码迁移审计”的受影响文件、调用路径和现有测试所有者；记录任何自本文编写后发生的漂移。
- **PLAN-P0-W03** — 在 `reports/DOING/new-design/phase0/config-matrix.csv` 中，把 03-1 已固定的 `data.preprocessed_artifact_path`、未摘要 header recipe、默认 by-run 路径、显式路径冲突拒绝和 sibling-lock publication 展开为 `Config` 字段与测试矩阵。每行至少记录 current field、target field、`keep/add/rename/delete`、runtime consumer、error semantics、contract-owner document、test owner 和 evidence location。`data.preprocessed_artifact_path` 及其发布/冲突语义的 contract owner 固定为 `03-1-authority-schema.md`；其他字段按 README 的所有权规则指向 01、02 或 03，不指向本 CSV。
- **PLAN-P0-W04** — 在 `reports/DOING/new-design/phase0/launcher-callgraph.md` 中，把 03-2 已固定的 compute-side initializer、final-root 重读、actor-after-init、bootstrap pending launch 和 Launcher 存活期/故障边界展开为 PBS/本地调用图。每个节点和边记录运行环境、源符号、持久化事实、错误结果、contract-owner document 和 test owner；Launcher 顺序、生命周期、错误和恢复边界的 contract owner 固定为 `03-2-authority-migration.md`。调用图明确标记 Launcher 从 initializer 提交到全部 bootstrap actor 提交结果持久化期间的崩溃/重启恢复为非目标，不得增加 Launcher-level initializer journal、bootstrap submission cursor/history 或提交遍历恢复路径；每个 slot 的 bootstrap pending launch 仍按 03 保留。
- **PLAN-P0-W05** — 配置矩阵和 Launcher 调用图由阶段 0 实施者维护，Coordinator 负责门槛审计与 requirements/evidence 链接。两份产物只是实施映射，不拥有运行时契约。若 live code 暴露 01–03 尚未覆盖的字段、输入、错误语义或恢复边界，先写回 README 登记的 contract-owner document，再更新产物和 `requirements.csv`；不得通过保留 `data_artifact.json`、`param_index.json` 或 login-node model load 规避决定。

### 3.2 门槛

- **PLAN-P0-G01** — `config-matrix.csv` 和 `launcher-callgraph.md` 存在于固定路径，每项均链接唯一契约所有者、配置字段或调用路径、错误处理、支持范围内的恢复测试和明确的非目标；实现 Agent 不需要猜测契约来源、持久字段或启动顺序。
- **PLAN-P0-G02** — 每个受影响生产模块、测试所有者、脚本和实验 evidence 都进入 requirements/evidence 索引。
- **PLAN-P0-G03** — 尚未修改 runtime 行为；文档和执行记录的静态检查通过。

## 4. 阶段 1：配置、DDL 与新运行目录

### 4.1 主要落点

- `fs_diloco/core/config.py`
- `fs_diloco/storage/schema.sql`
- `fs_diloco/storage/paths.py`
- `fs_diloco/storage/run_initializer.py`
- `fs_diloco/tools/init_run.py`
- `fs_diloco/tools/launch_independent_run.py`
- 计算侧初始化脚本或入口点

### 4.2 工作

- **PLAN-P1-W01** — 使 `Config` 精确支持 01/02/03 的当前配置面，落实阶段 0 的 data resolver；删除只被旧 staleness、history、proposal/admission、control publication 和摘要契约使用的字段。
- **PLAN-P1-W02** — 用 03-3 的 SQL 整体替换 `schema.sql`，统一 `journal_mode=DELETE`、`synchronous=FULL` 和有界 `busy_timeout`。
- **PLAN-P1-W03** — 重写 `RunPaths`，只暴露 `config.yaml`、`control/run.json`、SQLite、固定 updates/globals layout、日志和诊断路径。协议路径不再包含 descriptor、`.complete`、latest、proposal、receipt、inbox、terminal ack、artifact policy 或 parameter index。
- **PLAN-P1-W04** — Compute-side initializer 先按 resolved path 复用或构建真实数据 safetensors，再在 staging 初始行事务中只采样一次有限非负 `run_state.created_at`，写入 config/run.json、四表初始行、全部 slot、genesis weights 和 `.outer`，完成结构检查、连接关闭、文件/目录持久化和 final rename。
- **PLAN-P1-W05** — 重写重复/并发初始化验证。最终目录存在时只按 03-2 的语义读取，不重新生成已推断值，不计算内容摘要，也不覆盖不完整目录。
- **PLAN-P1-W06** — 改造 Launcher：生产初始化在 compute 环境先完成，成功后才提交 actor；每个 bootstrap submission 进入相应 slot 的 pending launch 状态机。Launcher 未取得明确 initializer job ID、无法确定 job 结果或 final root 验证失败时，必须停止本次自动启动且保持零 actor submission。本阶段以同一 Launcher 持续存活到全部 bootstrap actor 提交结果持久化为前置假定；不实现 initializer 或 bootstrap actor 提交窗口的 Launcher 崩溃、重启、部分遍历恢复或安全重放。

### 4.3 最小验证与门槛

- **PLAN-P1-G01** — `DDL-001`–`DDL-007` 通过：SQL 在空数据库可执行；数据库只含四张表和 03-3 明列的索引，列、默认值和 `CHECK` 与文档一致。
- **PLAN-P1-G02** — `tests/storage/test_run_initializer.py` 覆盖每个 staging crash prefix、`created_at` 与初始行的全有或全无、并发 rename、结果丢失、已存在 final root 保留既成 `created_at` 和不可覆盖错误。
- **PLAN-P1-G03** — `tests/test_config.py`、`tests/tools/test_launch_independent_run.py` 覆盖唯一配置快照、data resolver、compute-init-before-submit，以及 initializer job ID 缺失、job 结果不确定或 final root 无效时零 actor submission。测试不注入或验收 initializer 提交后到全部 bootstrap actor 提交结果持久化前的 Launcher 崩溃/重启恢复。
- **PLAN-P1-G04** — 新 final root 不创建旧协议元数据，不调用 SHA-256，不需要旧运行目录兼容。
- **PLAN-P1-G05** — `tests/test_config.py` 验证 `sync.stop_after_outer_steps` 默认值为 `25`、`training.inner_steps` 默认值为 `100`，且两者只能取正整数；同时验证 `post_publish_latest_wait_seconds` 默认值为 `2.0`、可取有限非负数，`final_wait_poll_seconds` 默认值为 `2.0`、只能取有限正数。两个等待字段独立解析，旧 `post_publish_latest_poll_seconds` 不作为别名保留。

## 5. 阶段 2：四表角色访问层

### 5.1 主要落点

- `fs_diloco/storage/authority.py` 及 Agent 选择的少量角色接口模块
- 通用 SQLite connection/transaction helper
- `tests/storage/test_schema.py` 及现有 Authority 测试所有者

### 5.2 工作

- **PLAN-P2-W01** — 实现每进程独立 connection、有限 `busy_timeout`、query-only analysis connection、read cursor 物化和短事务 helper。
- **PLAN-P2-W02** — 实现 Learner registration、liveness progress、declaration+cursor+`inner_cycle_declared_at`、publication+cursor+`cycle_mean_loss`+`local_update_published_at` 和 terminal ack 条件操作。
- **PLAN-P2-W03** — 实现 leader acquire/renew/takeover、normal global CAS、只在 `global_model.version=K` 时允许的关闭 phase 变换，以及 `AUTH-020` 定义的 Syncer finalization 指标原子写入和从未终结阶段进入 `error` 的独立条件操作。
- **PLAN-P2-W04** — 实现 capacity observation、pending launch create/advance/clear、replacement fence、allocation request 和 operator condition updates。
- **PLAN-P2-W05** — 对 `BEGIN IMMEDIATE` busy、autocommit busy、commit busy、连接丢失和 unknown result 分别实现 03-2 的分类恢复；稳定 constraint/corruption 不得进入普通无限重试。
- **PLAN-P2-W06** — 删除 schema fingerprint、command replay、history read model、ingestion 和只服务旧表的 protocol dataclass。可以复用路径规范化和 connection 配置思路，但不得保留摘要或旧 identity marker。

### 5.3 最小验证与门槛

- **PLAN-P2-G01** — `AUTH-001`–`AUTH-020` 的 phase-operation matrix 和所有 owner/leader/request/generation/metric 条件都有直接测试或明确的后续角色集成证据位置。
- **PLAN-P2-G02** — Declaration+time+progress、publication+loss+time+progress、terminal ack+progress、launch+budget、关闭 participant 集合、finalization 的 phase+空 lease+四个结果字段，以及 `error` 转换在故障时全有或全无。
- **PLAN-P2-G03** — 旧 Learner/leader fence 后所有业务写入失败；已发布 contribution 不因 slot replacement 失效。
- **PLAN-P2-G04** — 事务内没有 safetensors I/O、tensor 计算、scheduler query、进程控制或 sleep。
- **PLAN-P2-G05** — `AUTH-017` 有直接测试：从 `open` 进入 `error` 时 generation 保持 `0` 且关闭时间保持 `NULL`；从 `preclosing`/`draining` 进入时覆盖错误原因并保留 `created_at`、已有 generation、时间和 slot 状态；所有路径使 finalized 结果字段保持 `NULL`、清除领导租约、不修改 global，并覆盖结果不确定重读、并发错误原因和 stale fence 拒绝。

## 6. 阶段 3：Learner

### 6.1 主要落点

- `fs_diloco/runtime/learner_entrypoint.py`
- `fs_diloco/runtime/learner.py`
- `fs_diloco/runtime/adoption.py`
- `fs_diloco/modeling/param_index.py`
- `fs_diloco/storage/tensor_codec.py`
- `fs_diloco/storage/data_artifact.py`

### 6.2 工作

- **PLAN-P3-W01** — Entry point 从 final root 加载 config/run.json，生成 fresh `learner_id` 并直接注册 slot；删除 admission request/response、descriptor hash 和 response polling。
- **PLAN-P3-W02** — 启动和 replacement 只从 slot 恢复 `resume_cursor` 与 `completed_local_optimizer_steps`，从 current global 进入 `INNER_TRAINING(G)`；不得从旧 contribution 恢复状态 2/3。
- **PLAN-P3-W03** — 实现 01 的三个稳定状态、查询计数、cycle loss 加权与 reset/carry、post-publish 固定等待、使用独立有限正数间隔的 `FINAL_WAIT`、direct replace、rebase/predict 和 `G==K`/`G>K` 边界。
- **PLAN-P3-W04** — Parameter index 只在内存构造；真实数据直接用 resolved resolver 加载。删除 run-local data binding、parameter-index file、latest/control file reader 和所有摘要参数。
- **PLAN-P3-W05** — 以固定 UUID namespace 和 create-no-replace 发布 local update；用阶段 2 的短事务提交 declaration/publication、declaration/publication 时间、publication `cycle_mean_loss` 与 stable progress。未引用文件遵守 03 的 orphan 规则。
- **PLAN-P3-W06** — 删除 cycle receipt、proposal、pointer、receipt ack 和 terminal ack JSON 生产路径。

### 6.3 最小验证与门槛

- **PLAN-P3-G01** — `LRN-001`–`LRN-065` 均有测试或明确的后续集成证据位置。
- **PLAN-P3-G02** — `tests/runtime/test_learner_entrypoint.py`、`test_learner_control.py`、`tests/test_adoption_strategy.py` 和 `test_inner_scheduler.py` 覆盖新入口、三状态、`FINAL_WAIT` 独立轮询与恢复。
- **PLAN-P3-G03** — 03-4 Learner 场景 `L01`–`L41` 中不依赖 Syncer 集成的切点通过；旧 owner late write、SQL response loss 和 orphan payload 有直接证据。
- **PLAN-P3-G04** — Learner 生产调用图不再到达 admission、proposal、cycle receipt、dynamic control JSON、`load_param_index` 或 SHA-256。

## 7. 阶段 4：Normal Syncer 与 global publication

### 7.1 主要落点

- `fs_diloco/runtime/syncer_entrypoint.py`
- `fs_diloco/runtime/syncer.py`
- `fs_diloco/runtime/services/merge.py`
- `fs_diloco/protocol/merge.py`
- `fs_diloco/modeling/outer_optim.py`

### 7.2 工作

- **PLAN-P4-W01** — Entry point 从 final root 加载目标配置，生成 fresh leader owner，直接 acquire/renew `run_state` lease；删除 descriptor/bootstrap marker、control heartbeat 和 Authority ingestion。
- **PLAN-P4-W02** — 按 02 实现 pre-quorum 扫描、`0.7T`、`0.3T`、逐次 `0.2T`、累计 declaration identity 和触发扫描即 freeze。删除短间隔 Grace 扫描与 `_normal_merge_quorum_max` 动态门槛。
- **PLAN-P4-W03** — 只读取 base `G` 的 published contribution，按 `learner_id` 确定顺序并选择至多 `quorum_max`；不读取 slot eligibility，不持久化 selection。
- **PLAN-P4-W04** — 将权重改为 `T_i^2/S_i`，保留可复用的 tensor loading、deterministic reduction 和 `outer_optimizer_step`。
- **PLAN-P4-W05** — 以 leader epoch/owner UUID namespace 发布 weights 和 `.outer`，再执行 phase+leader fence+base version 的 global CAS。稳定 referenced-artifact 错误按 `AUTH-017` 进入 `run_state.error`，不跳过候选。
- **PLAN-P4-W06** — 在 Syncer takeover 路径实现新 leader 的失效 epoch 在线清理：本 epoch 第一个受 leader fence 保护的业务动作前首次扫描，lease renewal 可以继续，`G<K` 时先于 candidate collection，每个后续 outer-loop 边界重扫；引用集合保护 current global 和派生 `.outer`，当前 epoch 不进入扫描。通用 cleanup 工具不承担该在线职责。

### 7.3 最小验证与门槛

- **PLAN-P4-G01** — `SYN-001`–`SYN-051` 均有测试或明确的后续集成证据位置。
- **PLAN-P4-G02** — `tests/runtime/test_syncer_composition.py`、`test_syncer_fault_boundary.py`、`tests/test_merge.py` 覆盖 Grace 各计划边界、wake-up、一次 freeze、权重、确定顺序、lease race 和 publication crash prefix。
- **PLAN-P4-G03** — 03-4 的 `S01`–`S36`、相关 `D01`–`D20` 和 `F01`–`F21` 场景中不依赖 capacity/terminal 的部分通过。
- **PLAN-P4-G04** — Syncer 生产调用图不再到达 proposal/cycle ingestion、selection batch、publication intent、historical-base staleness 或 control heartbeat 文件。
- **PLAN-P4-G05** — `SYN-051` 和 `AUTH-016` 有直接测试：新 leader 首次/重复扫描只触及失效 epoch，保留 current global/current epoch，回收 stale writer 晚到 orphan，并在删除失败后于下一 outer-loop 边界重试。

## 8. 阶段 5：Capacity、PBS 与 allocation-local replacement

### 8.1 主要落点

- `fs_diloco/runtime/services/dynamic_capacity.py`
- `fs_diloco/runtime/pbs_scheduler.py`
- `fs_diloco/storage/allocation_local.py`

### 8.2 工作

- **PLAN-P5-W01** — 把容量 streak、观测节流和动态启动累计数迁入 `run_state`；历史 observations 不再参与恢复。
- **PLAN-P5-W02** — 每个 stream 只用 slot 上的一组 pending launch 字段，严格实现 03 的状态、revision、deadline、job id 和预算事务。不得沿用当前额外枚举或 launch history。
- **PLAN-P5-W03** — 保留 progress stale 加 scheduler terminal 双证据；fence 先于 replacement submission，旧 contribution 保留。
- **PLAN-P5-W04** — qsub 前进入 `submitting`；unknown result 只通过 request id 的 live+historical scheduler 查询消歧。没有证据时进入 `uncertain`/`manual_review`，不得盲目二次提交。
- **PLAN-P5-W05** — 生产侧 allocation-local 接口直接创建 `allocation_local/planned`，durable fence 后 kill，确认旧进程退出后启动 replacement。旧 wrapper manifest、termination receipt 和 Syncer ingestion 的删除在生产接口及其测试中完成；此阶段不得修改 Experiment 05 wrapper。

### 8.3 最小验证与门槛

- **PLAN-P5-G01** — `tests/runtime/test_dynamic_capacity_service.py`、`test_pbs_scheduler.py`、`test_syncer_startup_admission.py` 和 `tests/storage/test_launch_authorization.py` 覆盖所有 pending 状态、结果丢失、budget/cooldown 原子性、双证据和 fence-first 顺序。
- **PLAN-P5-G02** — 03-4 的 `P01`–`P34` 场景均有确定结果；任何无法自动判定的 scheduler 状态保持 `manual_review`，不伪造成功。
- **PLAN-P5-G03** — 生产 allocation-local 接口及测试不再创建或读取旧协议 JSON；Experiment 05 尚未开始适配。

## 9. 阶段 6：完成后的关闭流程与操作工具

### 9.1 主要落点

- `fs_diloco/runtime/services/terminal.py`
- `fs_diloco/tools/request_terminal_close.py`
- 阶段 2 的 terminal Authority 操作

### 9.2 工作

- **PLAN-P6-W01** — Syncer 按 02 使用 normal quorum、Grace、candidate freeze、`T_i^2/S_i` merge、artifact publication 和 CAS 完成 `K-1 -> K`；`G<K` 时保持 `open`，关闭请求条件失败。
- **PLAN-P6-W02** — Current global 为 `K` 后，当前 Syncer 自动执行 `open -> preclosing` 条件更新；重复同一目标不创建新 generation。操作工具不得绕过 leader fence，只有在无有效 leader 且按相同 takeover 契约取得 fresh owner/epoch 后才能执行同一更新。
- **PLAN-P6-W03** — Syncer 解决 registration window 与已有 pending launch，再以当前非 vacant owner 的精确集合原子进入 `draining` 并冻结 slot cursor。
- **PLAN-P6-W04** — Learner ack 和 scheduler hard-crash 证据直写 slot；deadline 本身不冒充 hard-crash。关闭流程不允许训练、声明、publication、candidate collection 或 global commit。
- **PLAN-P6-W05** — 所有 participant 已解析且没有 pending launch 后，Syncer finalization 事务重新检查 `global_model.version=K` 和 leader/generation fence；按终态 Learner identity 选择最大 published base 的 contribution，以 `math.fsum` 计算 `final_mean_loss` 和正 `final_report_count`，采样 `finalized_at`，计算 `training_time_seconds=finalized_at-created_at`，再与 finalized phase 和空 leader lease 原子提交。`N=0`、缺失、非有限或负时间回滚并进入受控 `error`。删除只服务 terminal contribution、独立 quorum、merge 以及 request/drain/terminal/ack/summary JSON 的实现和配置。

### 9.3 最小验证与门槛

- **PLAN-P6-G01** — `tests/runtime/test_terminal_service.py` 与 `tests/tools/test_request_terminal_close.py` 改为新接口并覆盖 `G==K` gate、`G<K` 拒绝、participant 集合、generation、deadline 保护区、ack/hard-crash、每终态 identity 最大 published base 的选择、不加权 `math.fsum`、无 contribution 的排除、`N=0`、非有限或负时间拒绝、finalization 指标全有或全无、unknown-result 重读、takeover，以及关闭阶段进入 `error` 时保留 `created_at`、generation、关闭时间和 slot 状态；只验证已删除 JSON request 的 `tests/storage/test_terminal_request.py` 删除，通用 Authority 条件转入现有 Authority 测试所有者。
- **PLAN-P6-G02** — 03-4 的 `T01`–`T30` 及相关组合场景通过。
- **PLAN-P6-G03** — 所有 global transition 都走 normal merge；`G==K` 后的关闭路径没有 terminal candidate、quorum、merge 或 global publication 接口。其唯一 contribution 读取是 `AUTH-020` 的 finalization 指标聚合，不加载 payload，也不改变 contribution。

## 10. 阶段 7：工具、删除、实现测试与残留收敛

### 10.1 主要落点

- `fs_diloco/tools/analysis.py`
- `fs_diloco/tools/clean_run.py`
- `scripts/miyabi/agent/run_validation_suite.py`
- `configs/`、受影响文档、旧 protocol/storage 模块和 fixtures

### 10.2 工作

- **PLAN-P7-W01** — Analysis 只读 config/run.json、四表和已引用 artifact；旧 run root 返回明确不支持。
- **PLAN-P7-W02** — 通用 cleanup 工具只实现 finalized/error 且 actor quiescent 后、基于完整引用集合的离线清理，并在有效 leader 或存活 actor 存在时拒绝执行。失效 leader epoch 的在线清理由 `PLAN-P4-W06` 所属的新 leader 路径负责；失效 learner identity 的在线清理由 replacement/capacity 路径负责。
- **PLAN-P7-W03** — 改写 query-only analysis reader 与 validation suite，使其只从 `phase='finalized'` 的 `run_state` 读取 `created_at`、`finalized_at`、`final_mean_loss`、`final_report_count` 和 `training_time_seconds`，验证字段完整、自洽且有限后原样返回。Reader 不读取 `learner_contributions`、不重新选择终态 identity、不计算 loss/time，也不调用 `tools/summarize_runs.py`；指标选择与计算只由阶段 6 的 Syncer 及其现有测试所有者覆盖。本阶段不修改 Experiment 04 或 Experiment 05。
- **PLAN-P7-W04** — 删除旧 schema 表、protocol dataclass、dynamic JSON reader/writer、descriptor/binding/policy、ingestion、history recovery、摘要字段/配置及其专用测试和 fixture。
- **PLAN-P7-W05** — 对受影响目录做仓库范围搜索。每个残留引用必须被分类为目标生产接口、非协议诊断、历史报告或应删除内容；不得用 allowlist 隐藏仍可达的旧生产路径。
- **PLAN-P7-W06** — 完成阶段 0–7 直接受影响的 static、unit、integration 和 03-4 故障注入检查；依影响范围逐步扩大，不把尚未适配的 Experiment 05 当作本阶段测试失败。

### 10.3 最小验证与门槛

- **PLAN-P7-G01** — `tests/tools/test_analysis.py`、`tests/test_clean_run.py`、validation suite 的受影响测试，以及阶段 0–7 的最小受影响测试全部通过。Analysis/validator 测试至少覆盖 finalized 指标原样读取、非 finalized 拒绝、字段缺失或不自洽拒绝，以及没有 contribution 查询或二次计算；终态 identity 选择、hard-crash 后已提交 contribution、无 published contribution 的排除、`final_report_count`、不加权 `math.fsum`、`N=0` 和非有限值拒绝由 `PLAN-P6-G01` 覆盖。所有跳过、环境限制和未执行场景已明确记录。
- **PLAN-P7-G02** — `fs_diloco/`、`configs/`、`scripts/`、`tools/` 和 active tests 不再引用旧表、descriptor、admission/proposal/receipt/inbox/control publication、selection/publication history、run-local data binding、persistent parameter index 或 SHA-256。`do_experiments/full_protocol/experiment05/` 的旧引用只作为阶段 8 待替换输入，不得被误报为生产实现残留已清零。
- **PLAN-P7-G03** — 生产 run root 的协议文件集合与 03-1 完全一致；诊断文件不能影响恢复结果。
- **PLAN-P7-G04** — 阶段 0–7 的全部工作项和门槛均已关闭，new-design 生产代码实现及其要求的测试已经完成，没有待通过 Experiment 05 反向定义的运行时契约。Coordinator 在 `execution.md` 记录此门槛后，才能修改 `do_experiments/full_protocol/experiment05/`。

## 11. 阶段 8：Experiment 05 适配、七组正式实验与完成

### 11.1 进入条件与范围

阶段 8 只有在 `PLAN-P7-G04` 已有证据时才能开始。它优先适配和执行 Experiment 05，同时必须把适配、故障注入和性能测量当作检查 `fs_diloco` 设计、实现与性能边界的证据来源。修改范围不限于 `do_experiments/full_protocol/experiment05/`。

若实验证据暴露生产缺陷、未定义行为或可定位的性能瓶颈，执行者按 workflow 第 6 节记录触发证据，先修改拥有该契约的 01–03 文档和本实施计划，再修正直接受影响的 `fs_diloco/`、配置、脚本和现有测试所有者。修正后运行最小受影响验证，重新满足对应阶段门槛和 `PLAN-P7-G04`，再建立新的 formal candidate。不得只改 harness 来遮蔽生产问题，也不得让实验产物单独定义运行时契约。Candidate `ebfb7e843d7a187ab9a2b6e6f6699262eefef832` 的首个 `normal` 正式运行得到 `1064.3412990570068` 秒；按 01 的 `LRN-063` 批量物化 loss 并删除逐 optimizer-step telemetry 后，candidate `fe3ad0d04747b69d151595bec5f0f84b4f1ff3d0` 得到 `959.431883096695` 秒。交互节点分项测量确认约 96% step 时间位于 8 次 forward/backward；`use_cache=False` 单独改善约 6.75%，`use_cache=False` 与既有 `model.compile` 路径组合改善约 47.75%，fused AdamW 没有实质收益。当前实现按 01 的 `LRN-065` 显式禁用训练 cache，并把 `model.compile=true` 作为唯一新增的 Experiment 05 target-only 执行字段。用户随后把当前正式门槛改为严格的 `training_time_seconds < 1200.0` 和 `final_mean_loss < 3.15`；不得改变 Experiment 04 文件、模型/revision、数据、batch、gradient accumulation、optimizer、训练步数或七组场景值。

`do_experiments/full_protocol/experiment04/experiment.yaml` 仍是只读配置来源；不得修改或提交 Experiment 04 文件，也不要求执行 Experiment 04 场景。

### 11.2 配置与 harness 适配

- **EXP05-CFG01** — 以 `do_experiments/full_protocol/experiment04/experiment.yaml` 的当前完整内容为唯一基准，重建 `do_experiments/full_protocol/experiment05/experiment.yaml`。保留其模型、tokenizer、数据集 revision、训练步数、batch、优化器、`sync.stop_after_outer_steps=25`、quorum 4–8 和其余场景公共 workload 值；把已删除字段按阶段 0 的配置矩阵删除或映射到 new-design 唯一字段，并加入 new-design 必需的 resolved data artifact、四表、Launcher、actor 配置和由正式性能证据要求的 `model.compile=true` 执行字段。每个源字段必须在 execution records 中标为“原值保留”“映射到新字段”“按 new-design 删除”或“场景覆盖”，不得从旧 Experiment 05 配置反向恢复已删除字段。
- **PLAN-P8-W01** — 适配 Experiment 05 的 `allocation_runner.py`、`rank_wrapper.py`、`evidence.py`、`scenarios.py`、`submit.sh`、validator 和文档，使 initializer、actor release、replacement、Syncer takeover/dual-Syncer、finalization、正式指标读取和 cleanup 全部调用 new-design 的生产接口。
- **PLAN-P8-W02** — 删除 Experiment 05 对 descriptor、动态 control JSON、旧 Authority 表、摘要校验、旧 admission/proposal/receipt、旧 terminal 路径和旧 allocation-local 协议 JSON 的依赖。Experiment harness 可以写只供实验审计的时间戳和进程 evidence，但这些文件不能参与生产状态恢复。
- **PLAN-P8-W03** — 更新 Experiment 05 的静态、语法、配置、场景、evidence 和 boundary tests。这些适配测试全部通过后，按 workflow 第 4 节提交一个完整正式实验 candidate，在专用的 immutable candidate checkout 中执行实验，并在独立 control worktree 的 execution records 中记录该 full commit、`EXP05-CFG01` 的 resolved 配置、环境和预期 artifact。
- **PLAN-P8-W04** — 在 Experiment 05 适配、故障场景和性能分析中主动检查直接受影响的 `fs_diloco` 路径。对可重现的正确性缺陷、资源瓶颈、不必要等待、I/O 放大或通信停顿，记录证据和受影响契约，按第 11.1 节修正设计与实现，再重跑最小受影响场景。

### 11.3 七组正式实验

正式结果固定为下列七组，每组需要一个有效运行结果，并按表中顺序从 `normal` 执行到 `dual_syncer`：

| ID | Experiment 05 场景名 | 必须保持的场景含义 |
| --- | --- | --- |
| `EXP05-S01` | `normal` | 8 个 Learner 同时启动，无注入故障，quorum 4–8。 |
| `EXP05-S02` | `stagger_4_4` | 保持现有 4+4 分批启动计划，无注入故障，quorum 4–8。 |
| `EXP05-S03` | `stagger_3_3_2` | 保持现有 3+3+2 分批启动计划，无注入故障，quorum 4–8。 |
| `EXP05-S04` | `learner_failure_simultaneous` | 保持现有同时启动后的 Learner 故障与 replacement 计划，场景 resolved quorum 为 4–4。 |
| `EXP05-S05` | `learner_failure_staggered` | 保持现有分批启动期间的 Learner 故障与 replacement 计划，场景 resolved quorum 为 4–4。 |
| `EXP05-S06` | `syncer_failureous` | 保持现有 Syncer 故障和 takeover 计划，场景 resolved quorum 为 4–4；沿用该既有场景标识，不另建拼写别名。 |
| `EXP05-S07` | `dual_syncer` | 保持现有 dual-Syncer 竞争计划，场景 resolved quorum 为 4–4。 |

七组实验保留 Experiment 05 现有的九节点单 allocation 拓扑，即 8 个 Learner 和 1 个初始 Syncer；只把内部接口适配到 new-design。七组有效结果必须来自同一正式 candidate 和同一 `EXP05-CFG01` 基准。场景覆盖仅限上表规定的启动/故障计划和 resolved quorum，不得改变模型、数据、优化器、训练步数或 target global version。

一个场景只有在 allocation、目标进程和生产 reader evidence 完整且可归因时才是有效运行。infra-invalid、harness-invalid、缺失 evidence 或使用错误 candidate/config 的 attempt 不计入七组结果；可以按 workflow 重跑该场景，但必须保留失败记录及重跑理由。前一场景产生的 PBS job 和运行目录清理责任解决后，才能提交下一场景。

时间优化按共享训练路径的、有独立测量证据的干预计数，不把相同代码的随机重跑算作新的优化尝试。进入后续场景或完成目标前至少完成三次尝试，并且所选结果同时满足 `training_time_seconds < 1200.0` 与 `final_mean_loss < 3.15`。当前证据已经分别测量并记录：(1) 批量 loss host materialization 与删除逐 step shared-filesystem telemetry；(2) `use_cache=False`；(3) pre-index compiled model path；另有 fused AdamW 的负结果。因为七个场景复用同一训练路径，这些尝试共同适用于七组场景。若后续有效场景仍无法低于时间门槛，只能继续做有证据且不破坏 loss 门槛的优化，最多累计五次；五次后仍超时则保留该场景最短且 loss 合格的有效结果，明确记为用户接受的时间限制，并继续下一场景。不得通过放宽 loss、改变语义 workload 或挑选 `final_mean_loss >= 3.15` 的结果换取更短时间。

### 11.4 正式指标读取

七个有效运行各自完成后，Experiment 05 从 immutable candidate checkout 对该场景的显式 run directory 调用 new-design production query-only reader。不得传入 `latest`、含糊 glob 或可同时匹配其他运行的父目录。Reader 对 `run_state` 执行等价于以下查询的单行读取：

```sql
SELECT
    run_id,
    created_at,
    finalized_at,
    training_time_seconds,
    final_mean_loss,
    final_report_count
FROM run_state
WHERE singleton = 1 AND phase = 'finalized';
```

每个场景的正式指标只取该行的 `final_mean_loss` 和 `training_time_seconds`，并把 `created_at`、`finalized_at` 和 `final_report_count` 一同复制到场景 evidence 以供审计。Reader 必须确认只返回一行、`run_id` 与该场景 evidence 一致、四个 finalized 结果字段完整、数值有限、`final_report_count>0` 且 `training_time_seconds=finalized_at-created_at`。缺行、重复 identity、字段缺失或不自洽均使运行无效。

Loss 和 training time 已由正式 candidate 中的 Syncer finalization 计算并提交。Experiment 05 harness、validator、analysis reader 和额外 Python 脚本不得重新读取 contribution、选择最后一行或重新计算这两个值；new-design 正式指标流程不生成 canonical summary CSV，也不调用 `tools/summarize_runs.py`。场景验收使用每组自己的两个持久值，不使用七组平均值、Baseline 差值或其他场景替代。

### 11.5 正式验收与完成门槛

- **EXP05-A01** — `EXP05-S01`–`EXP05-S07` 各有一个有效运行；每个运行的 production reader 均确认 `global_model.version=K=25`、`run_state.phase='finalized'`、目标进程退出和 evidence 归属一致。
- **EXP05-A02** — 七个有效运行各自满足 `isfinite(training_time_seconds)` 且 `training_time_seconds < 1200.0`；该值必须直接取自第 11.4 节查询到的 finalized `run_state` 行。等于 `1200.0` 秒不通过；任一场景超限或缺值均不通过，不得以均值、中位数或其他场景抵消。只有第 11.3 节定义的五次优化均无法达标时，才可按用户明确接受的时间限制继续，并保留该场景的最短 loss 合格有效结果。
- **EXP05-A03** — 七个有效运行各自满足 `isfinite(final_mean_loss)` 且 `final_mean_loss < 3.15`。等于 `3.15` 不通过；任一场景超限或缺值均不通过，不得以七组平均 loss 或部分通过替代，也不得用 loss 不合格结果满足第 11.3 节的时间限制例外。
- **PLAN-P8-G01** — `requirements.csv` 已审计。全部 `LRN-001`–`LRN-065`、`SYN-001`–`SYN-051`、`AUTH-001`–`AUTH-020`、`DDL-001`–`DDL-007`、`MIG-001`–`MIG-009`、本文列出的 `PLAN-*`、03-4 场景和 `EXP05-*` 行均有可追溯证据，状态为 PASS 或用户明确接受的限制。
- **PLAN-P8-G02** — 目标代码、测试、配置、脚本、Experiment 05 evidence 和文档只使用一套当前契约；实验中发现的生产缺陷和性能调整已按 workflow 第 6 节闭环，Experiment 04 保持未修改。
- **PLAN-P8-G03** — 没有仍在运行或排队的任务内 PBS job；所有正式和无效运行的清理状态、保留 evidence 与未清理资源均已记录。
- **PLAN-P8-G04** — Final handoff 报告 candidate commit、验证、七组实验逐项指标、风险、兼容性破坏和任何剩余动作。

最终完成必须同时满足：

- `PLAN-P0-G01`–`PLAN-P8-G04` 中实际分配的全部门槛已关闭；
- `EXP05-A01`、`EXP05-A02` 和 `EXP05-A03` 全部通过；
- 03-3 DDL 与 live schema 完全一致，旧协议生产调用路径不可达，旧兼容代码和专用测试已删除；
- 所需测试和故障注入有效通过，环境限制与未执行项明确记录；
- 没有仍在运行或排队的任务内 PBS job，final handoff 已完整交付。

未满足其中任一项时，Agent 只能报告部分完成或阻塞，不能把“代码已停止修改”当作迁移完成。
