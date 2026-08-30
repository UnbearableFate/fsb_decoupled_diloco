# 03-1：最终持久化设计

- 状态：当前设计已实现并通过受影响验证
- 日期：2026-08-31
- 适用范围：新建运行目录；不兼容旧运行目录

本文是系统级持久化与恢复语义的权威文档。01 只拥有 Learner 三状态算法，02 只拥有 normal Syncer 的 Grace、merge 和 publication 算法；两者使用本文定义的四表系统，不拥有独立的两表 schema。Replacement 不恢复状态 2、状态 3、local parameters、inner optimizer moments 或 published anchor；它只恢复 stable stream 的 `resume_cursor` 和 `completed_local_optimizer_steps`，再从 current global 的状态 1 开始。

[03-2-authority-migration.md](./03-2-authority-migration.md) 定义从当前代码替换和删除什么，[03-3-authority-ddl.md](./03-3-authority-ddl.md) 是唯一可执行 DDL，[03-4-fault-recovery-scenarios.md](./03-4-fault-recovery-scenarios.md) 是恢复验证 oracle。字段、阶段、事务、SQLite 重试、fencing 和完成后的关闭语义不得从 01、02 或实施计划另行推导。

## 1. 持久化边界

每个运行目录只包含以下权威持久信息：

1. local update safetensors 文件；
2. global merged model safetensors 文件及对应的 outer optimizer safetensors 文件；
3. 初始化后不可变的 `config.yaml`；
4. 初始化后不可变的 `control/run.json`；
5. SQLite 中的 `global_model`、`learner_contributions`、`run_state` 和 `learner_slots` 四张表。

运行期间不得创建承载协议状态的动态 JSON 文件。日志、指标和诊断输出可以继续使用文件，但它们不参与状态判断和灾后恢复。

每个 Learner、Syncer、容量控制进程和操作工具分别建立 SQLite 连接，直接修改自己负责的行。共享文件系统必须正确支持 SQLite 文件锁；不满足此条件的部署不属于本设计支持的运行环境，也不得退回到 JSON inbox。

本文所有 `REAL` 类型的绝对时间均使用 Unix time 秒，并遵守 `config.yaml` 中的最大时钟偏差约束。

## 2. `config.yaml` 与 `control/run.json`

### 2.1 `config.yaml`

初始化器读取用户指定的配置 YAML，应用配置默认值、显式命令行覆盖、环境输入、运行标识推断和路径规范化，然后完成配置校验。初始化器把校验通过的完整结果写入运行目录根部的 `config.yaml`。

`config.yaml` 是本次运行实际使用的唯一配置快照。Learner、Syncer、容量控制进程、操作工具和离线分析工具直接加载该文件，不重新读取运行目录外的原始配置文件，也不通过重放初始化命令重新解析配置。`control/run.json` 不重复保存这些配置字段。

### 2.2 `control/run.json`

`control/run.json` 在运行目录对其他进程可见之前一次性写入，之后不得修改。

| 字段 | 含义 |
| --- | --- |
| `run_id` | 本次运行的唯一标识，必须与 `run_state.run_id` 相同。 |
| `authority_relative_path` | SQLite 文件相对于运行目录的路径。 |
| `command_line_arguments` | 初始化器收到的原始命令行参数。该字段是保持参数顺序的字符串数组，不包含 Python 可执行文件或模块名。 |
| `inferred_parameters` | 初始化期间根据环境、默认生成规则、其他参数或路径规范化得到的运行相关参数。键使用最终配置字段路径；值包含最终值和推断来源。没有此类参数时为空对象。 |

`inferred_parameters` 只记录依赖本次启动环境或其他启动值得到的参数，例如自动生成的 `run.run_id`、自动确定的 `run.shared_root` 和规范化后的 `data.cache_dir`。配置 schema 自带且已经写入 `config.yaml` 的普通默认值不在此重复记录。每个条目使用以下形态：

```json
{
  "run.run_id": {
    "value": "example_run",
    "source": "environment:RUN_ID"
  }
}
```

`command_line_arguments` 和 `inferred_parameters` 只记录初始化来源，不覆盖 `config.yaml`，也不作为运行时配置输入。各角色启动时直接加载运行目录根部的 `config.yaml`，读取 `control/run.json`，并按 `authority_relative_path` 连接 SQLite。

### 2.3 进程内派生信息与外部数据缓存

Parameter index 由每个需要加载或发布模型的进程根据 `config.yaml` 创建模型后确定性构造，并在内存中用于 tensor 名称、shape、dtype 和元素数量检查。运行目录不保存 `control/param_index.json`，SQLite 也不增加 parameter-index 字段。

真实数据的预处理缓存是 `config.yaml` 指向的外部训练输入，不是运行协议状态。Resolved config 增加 `data.preprocessed_artifact_path`：synthetic data 时为 `null`；真实数据时必须是绝对规范路径。用户未显式指定时，初始化器将它解析为 `data.cache_dir/preprocessed_blocks/by-run/{run_id}/input_ids.safetensors`，并在 `control/run.json.inferred_parameters` 记录来源。显式路径允许不同 run 复用同一份 artifact；自动路径默认按 run 隔离，避免为 cache identity 引入摘要。

真实数据 safetensors 的 header metadata 保存未摘要的规范 data recipe，包括 dataset、split、revision、tokenizer、block size 和 preprocessing contract。复用已有显式路径时，初始化器必须逐字段比较 metadata，并检查 `input_ids` tensor 的名称、dtype、rank、shape 和 token 范围；recipe 不同则拒绝启动，不覆盖文件。文件不存在时，compute-side 初始化器使用该路径的 sibling lock 串行化 builder，在同目录临时文件完成结构检查和 `fsync` 后 create-no-replace 发布，再对目录执行 `fsync`。Lock 和临时文件只协调外部 cache build，不参与运行恢复。

Learner 直接按 `data.preprocessed_artifact_path` 加载并检查 safetensors 结构。运行目录不保存 `control/data_artifact.json`、cache manifest 副本或内容摘要，恢复也不从这些文件读取状态。结构合法但内容被静默改写的风险属于 03-4 定义的存储信任边界。

当前 `fs_diloco/storage/data_artifact.py` 使用 SHA-256 生成 cache identity，并把 run-local binding 与外部 cache 混在同一模块。迁移必须拆除 binding 和摘要依赖，同时保留确定性预处理、并发 build 串行化、不可变发布及按 cursor 随机读取的可观察行为；不得以恢复旧 `data_artifact.json` 作为替代。

## 3. 表目录

| 表名 | 含义 |
| --- | --- |
| `global_model` | 当前已提交 global model 的唯一指针。 |
| `learner_contributions` | Learner 对各个 base global version 的声明和已发布 local update。 |
| `run_state` | 不可变运行起点、当前运行阶段、Syncer 领导租约、完成后的关闭窗口、finalized 正式指标和全局容量节流状态。 |
| `learner_slots` | 每个稳定 stream 的当前占用者、恢复进度、关闭状态和至多一个未完成启动。 |

## 4. `global_model`

### 4.1 作用

该表只保存当前已提交 global model 的版本和权重路径。全表始终只有 `singleton = 1` 的一行。global model safetensors 以及由 `weight_relative_path || '.outer'` 得到的 outer optimizer safetensors 必须先完成发布，Syncer 才能提交此行。

### 4.2 字段

| 字段 | 含义 |
| --- | --- |
| `singleton` | 单例键，只允许取值 `1`。 |
| `version` | 当前 global model 版本；初始版本为 `0`。 |
| `weight_relative_path` | 当前 global model safetensors 相对于运行目录的路径。对应 outer optimizer 路径为该值加 `.outer`。 |

### 4.3 访问情景

- 初始化器在创建运行目录时插入版本 `0`。
- Learner 在选择训练基线、声明继续训练和发布 local update 时读取当前版本。
- 当前持有有效领导租约的 Syncer 在 merge 前读取该行，并用 `version = base_global_version` 作为提交条件更新该行。
- 后继 Syncer、恢复工具和离线分析工具读取该行，以确定唯一已提交版本；不得通过扫描 global model 文件推断当前版本。

## 5. `learner_contributions`

### 5.1 作用

该表保存 Learner 相对于某个 base global version 已提交的 contribution 阶段，以及 declaration、local update publication 和对应 cycle loss 的分析字段。对仍存活且仍为 current owner、持有相应进程内参数状态的同一 Learner，主键 `(base_global_version, learner_id)` 的行不存在是 `INNER_TRAINING` 的必要条件，空 payload 行是 `DECLARED_CONTINUING` 的必要条件，非空 payload 行是进入 post-publish 路径的必要条件。行形态本身不证明进程当前处于状态 1、2 或 3；已经崩溃、结束或进入其他等待阶段的进程可以留下同样的行。

已发布行属于相应 base version 的 merge 输入。发布该行的 Learner 后续失效、被替换或不再占用 stream，不会使该行失效。

### 5.2 字段

| 字段 | 含义 |
| --- | --- |
| `base_global_version` | 本次声明或 local update 所基于的 global model 版本。 |
| `learner_id` | 发布者 incarnation 的唯一标识。每个 Learner 进程启动时生成一次 fresh UUID；同一进程的注册和写入重试复用该值，进程重启或 replacement 必须生成新值。 |
| `payload_relative_path` | local update safetensors 相对于运行目录的路径；声明阶段为 `NULL`。 |
| `steps_since_base_at_snapshot` | 生成该 local update 时，从 base model 开始完成的本地优化步数；声明阶段为 `NULL`。 |
| `token_from_base_at_snapshot` | 生成该 local update 时，从 base model 开始消耗的 token 数；声明阶段为 `NULL`。 |
| `cycle_mean_loss` | 与已发布 local update 对应的有限非负 cycle mean loss；按 01 的 loss 窗口和加权公式计算，声明阶段为 `NULL`。 |
| `inner_cycle_declared_at` | Learner 提交 inner-cycle declaration 时写入的 Unix time 秒。该值随 declaration 在同一事务中首次提交，之后不可修改。 |
| `local_update_published_at` | Learner 提交 local update 元数据时写入的 Unix time 秒；声明阶段为 `NULL`，已发布时不得早于 `inner_cycle_declared_at`。 |

### 5.3 访问情景

- 当前占用某个 stream 的 Learner 在状态 1 进入状态 2 时直接插入空 payload 行，并在同一 declaration+progress 事务中写入 `inner_cycle_declared_at`。该 Learner 的 `learner_id` 必须由当前进程生成，不得从旧 slot、旧 contribution 或重启参数中复用。
- 同一 Learner 在 local update safetensors 完成发布后，将自己的空 payload 行更新为非空 payload 行，并在同一 publication+progress 事务中填写 snapshot step/token、`cycle_mean_loss` 和 `local_update_published_at`。
- Learner 只能修改 `learner_id = learner_slots.current_learner_id` 且对应 slot 仍允许训练的行。该所有权条件、当前 global version 和运行阶段必须包含在同一个 SQL 语句的条件中。
- Syncer 在 Grace 期间读取 base version 的全部声明行，在 merge 前读取该版本的全部非空 payload 行。Syncer 不使用当前 slot 所有权过滤这些已发布行。
- Learner 在 SQL 结果丢失后重读本行；declaration 行的时间字段已存在，或 published 行的路径、snapshot 计数和 `cycle_mean_loss` 与本次目标一致时按成功处理。时间戳记录首次成功提交的逻辑动作，不参与等值冲突判定。

### 5.4 Syncer finalization 指标

Syncer 在 `draining -> finalized` 的同一个 `BEGIN IMMEDIATE` 事务中计算并持久化正式指标。它读取当前 `run_state.terminal_generation`，并从 `learner_slots` 取得属于该代、已经写入 `terminal_resolution` 的终态 Learner identity。对每个至少发布过一个 local update 的终态 Learner，Syncer 在 `learner_contributions` 中选择 `payload_relative_path IS NOT NULL` 且 `base_global_version` 最大的一行；`local_update_published_at` 只用于诊断，不参与「最后一次」选择。

设这些选中行的 `cycle_mean_loss` 为 `L_1..L_N`，则：

```text
final_mean_loss = fsum(L_1, ..., L_N) / N
```

该平均不按 token、example、snapshot step、merge 权重或 base version 加权。终态 Learner 从未发布 local update 时没有可选择的 cycle loss，不进入分子或分母；Syncer 把 `N` 写入 `run_state.final_report_count`。`N=0`、任一选中值缺失或非有限，均使 finalization 失败；Syncer 回滚该事务，再按受控错误转换进入 `error`，不得回退到日志、遥测时间戳或其他 Learner 的值。已提交 contribution 不因发布者随后 hard crash、被 fence 或被 replacement 而失效。

Syncer 在完成上述选择和 `math.fsum` 后、提交 finalization 更新前，使用与初始化器相同语义的 Unix wall-clock 采样 `finalized_at`，并计算：

```text
training_time_seconds = finalized_at - created_at
```

Finalization 的同一条件更新把 phase 改为 `finalized`，写入 `finalized_at`、`training_time_seconds`、`final_mean_loss` 和 `final_report_count`，并清除领导租约。`created_at` 是唯一正式起点，`finalized_at` 是唯一正式终点；前者从初始 `run_state` 插入后不可修改。若 wall clock 产生 `finalized_at < created_at` 或任一结果非有限，Syncer 不提交 `finalized`，而是回滚并进入受控 `error`。正式 reader 只复制 `run_state` 中已经提交的四个 finalized 结果字段，不重新选择 contribution 或计算指标；new-design 路径不依赖额外 summary Python 脚本。

`inner_cycle_declared_at` 和 `local_update_published_at` 是 contribution 分析时间，不是 `training_time_seconds` 的起止锚点，也不得用于 quorum、candidate freeze、merge、fencing、replacement、terminal 或恢复判断。

## 6. `run_state`

### 6.1 作用

该表保存整个运行只有一份的运行级权威状态，包括不可变起点、可变控制状态和 finalized 结果。全表始终只有 `singleton = 1` 的一行。

### 6.2 字段

| 字段 | 含义 |
| --- | --- |
| `singleton` | 单例键，只允许取值 `1`。 |
| `run_id` | 本次运行的唯一标识。 |
| `phase` | 运行阶段：`open`、`preclosing`、`draining`、`finalized` 或 `error`。 |
| `created_at` | Compute-side initializer 插入初始 `run_state` 行时采样的有限非负 Unix time 秒；该值是正式 training time 起点，首次提交后不可修改。 |
| `leader_epoch` | 最近一次成功取得 Syncer 领导权后生成的单调递增 epoch。 |
| `leader_owner_id` | 当前 Syncer 领导者的进程标识；每个 Syncer 进程启动时生成一次 fresh UUID，没有领导者时为 `NULL`。 |
| `leader_lease_expires_at` | 当前领导租约的绝对截止时间；没有领导者时为 `NULL`。 |
| `close_reason` | `global_model.version=K` 后进入关闭流程的原因，或进入 `error` 时的实际错误原因；错误转换覆盖已有正常关闭原因，正常开放时为 `NULL`。 |
| `terminal_generation` | 关闭流程代次。成功执行 `open -> preclosing` 时递增。 |
| `close_requested_at` | 本代关闭流程生效的时间。 |
| `registration_deadline` | 关闭流程停止接受已有 pending launch 注册的截止时间。 |
| `drain_deadline` | 关闭 participant 提交 ack 或取得 hard-crash 证据的截止时间；进入 `draining` 时写入。该时间到达本身不构成 hard-crash 证据。 |
| `finalized_at` | Syncer 成功提交 `draining -> finalized` 时采样的有限 Unix time 秒；非 `finalized` 阶段为 `NULL`。 |
| `training_time_seconds` | `finalized_at - created_at`；由 Syncer 在 finalization 事务中写入，非 `finalized` 阶段为 `NULL`。 |
| `final_mean_loss` | 第 5.4 节定义的跨终态 Learner 不加权算术平均；由 Syncer 在 finalization 事务中写入，非 `finalized` 阶段为 `NULL`。 |
| `final_report_count` | 第 5.4 节实际进入平均的终态 Learner 数量；`finalized` 时为正整数，其他阶段为 `NULL`。 |
| `capacity_low_streak` | 连续容量不足观测次数。 |
| `next_capacity_observation_at` | 下一次允许执行容量观测的时间。 |
| `next_dynamic_launch_at` | 下一次允许创建动态启动的时间。 |
| `dynamic_launches_started` | 本次运行已经建立的非 bootstrap 启动请求数量；请求最终失败或清除后也不回退。 |

### 6.3 访问情景

- Compute-side initializer 在 staging 初始行事务中采样一次 `created_at`，插入单例行并设置 `phase = 'open'`。该时间包含从初始行创建到 final root 发布、actor 调度、训练、关闭和 finalization 的全部 wall-clock 区间；重读已经发布的 final root 时不得重新采样或覆盖。
- Syncer 通过条件更新取得、续约或释放领导租约。所有 Syncer 控制面写入都必须同时检查自己的 `leader_owner_id`、`leader_epoch` 和未过期租约。若最大时钟偏差为 `D`，领导者只在 `leader_lease_expires_at > local_now + D` 时写入；接管者只在 `leader_lease_expires_at <= local_now - D` 时取得新 epoch。
- 当前 Syncer 只有在 `global_model.version=K` 时才能从 `open` 进入关闭流程并写入 registration deadline；进入排空阶段时写入 drain deadline。关闭流程不使用 contribution 形成候选或更新 global model；只有 finalization 事务按第 5.4 节只读 contribution 并写入 `run_state` 正式指标。
- 容量控制进程在完成一次观测或批准一次动态启动时更新容量字段。
- Learner 在声明、发布 contribution 和处理关闭时读取 `phase`、current global、当前关闭代次及截止时间。
- 当前 Syncer 用跨表条件事务开始关闭；`global_model.version<K` 时条件失败，重复执行同一目标转换不产生新的代次。操作工具不得绕过 leader fence：没有有效 leader 时，它必须先按相同的 candidate/takeover 契约取得 fresh owner/epoch，再执行同一事务；已有有效 leader 时只读取并等待该 Syncer 自动推进关闭。
- 后继 Syncer 读取该行后从当前阶段、截止时间和 slot resolution 继续执行，不依赖前任进程的内存。

## 7. `learner_slots`

### 7.1 作用

该表为每个稳定 stream 保存一行。它同时描述当前 Learner 占用者、可恢复的数据进度、当前关闭代状态以及该 stream 至多一个未完成启动。已完成的启动不保留为历史记录。

### 7.2 字段

| 字段 | 含义 |
| --- | --- |
| `stream_id` | 稳定 stream 标识，也是主键。 |
| `owner_state` | 当前占用状态：`vacant`、`active`、`fenced` 或 `draining`。 |
| `current_learner_id` | 当前占用者的 incarnation 标识；空 slot 为 `NULL`。 |
| `placement_id` | 当前占用者所在 placement 的标识；空 slot 为 `NULL`。 |
| `pbs_job_id` | 当前占用者对应的 PBS job 标识；非 PBS 运行或空 slot 为 `NULL`。 |
| `admitted_at` | 当前占用者成功注册的时间。 |
| `last_progress_at` | 当前占用者最近一次持久进度更新时间。 |
| `resume_cursor` | 当前 stream 下次读取训练数据的位置。 |
| `completed_local_optimizer_steps` | 当前 stream 已完成的本地优化步总数，用于恢复学习率阶段。 |
| `pending_launch_request_id` | 未完成启动的唯一请求标识；没有启动时为 `NULL`。 |
| `pending_replace_learner_id` | 本次启动要替换的 Learner；新增空 slot 时为 `NULL`。 |
| `pending_launch_source` | 启动来源：`bootstrap`、`pbs_scheduler` 或 `allocation_local`。 |
| `pending_launch_state` | 启动状态：`planned`、`submitting`、`uncertain`、`submitted`、`started` 或 `manual_review`。 |
| `pending_launch_revision` | 该启动状态的单调递增修订号。 |
| `pending_pbs_job_id` | 本次启动已知的 PBS job 标识；尚未取得时为 `NULL`。 |
| `pending_launch_deadline` | 本次启动必须取得新证据或完成处理的截止时间。 |
| `terminal_generation` | 当前 slot 正在处理的关闭代次；不在关闭流程时为 `NULL`。 |
| `close_resume_cursor` | 进入本代关闭流程时冻结的 stream 恢复位置。 |
| `terminal_resolution` | 本代关闭结果：`acked`、`hard_crash`；尚未确定时为 `NULL`。 |
| `terminal_ack_cursor` | Learner 完成排空时确认的数据位置；未确认或硬故障时为 `NULL`。 |

### 7.3 访问情景

- 初始化器为配置中的每个 stream 插入一行，并按启动方式填入 bootstrap pending launch 或保留 `vacant`。
- Learner 启动时生成 fresh `learner_id`，再用条件更新注册：pending request 和目标 stream 必须匹配；pending 行已有 PBS job 时，注册提供的 PBS job 也必须匹配。placement 必须尚未被其他 slot 占用。成功后设置当前占用者并清空全部 pending launch 字段。
- 当前 Learner 在低频 liveness 边界只更新 `last_progress_at`，在规定的 durable continuation 边界更新 `resume_cursor` 和 `completed_local_optimizer_steps`。写入条件必须包含当前 `learner_id` 和允许写入的 `owner_state`。
- 容量控制进程根据持久进度、调度器证据和当前启动状态，将旧占用者置为 `fenced`，并在同一行创建 replacement pending launch。
- PBS 提交进程在提交前设置 `submitting`，获得 job id 后设置 `submitted`；提交结果不确定时设置 `uncertain`，查明结果后继续推进或进入 `manual_review`。
- allocation wrapper 直接以条件更新申请 replacement，并通过 request id 重读同一行确认结果，不写 JSON 请求文件。
- `global_model.version=K` 且已有 pending launch 已解决后，Syncer 在进入 `draining` 的同一事务中选定 participant：当时 `current_learner_id IS NOT NULL` 且 `owner_state IN ('active', 'fenced')` 的 slot 全部置为 `draining`，并写入 `terminal_generation` 和 `close_resume_cursor`；`vacant` slot 不参加本代关闭。Learner 确认停止时写入 `acked` 和 `terminal_ack_cursor`；Syncer 取得硬故障证据时写入 `hard_crash`。
- 后继控制进程按 `pending_launch_state`、deadline 和调度器证据继续处理未完成启动。启动完成后清空 pending launch 字段；不创建启动历史表。

## 8. 运行阶段与跨表约束

### 8.1 阶段允许的操作

| `run_state.phase` | 启动和注册 | Learner | Syncer 与控制面 |
| --- | --- | --- | --- |
| `open` | 可以创建、推进、清除 pending launch 并注册。 | `active` owner 可以更新进度、声明和发布。 | 可以执行 normal Grace、merge、容量控制和 replacement。 |
| `preclosing` | 不再创建新 pending launch。registration deadline 前，已有 pending launch 可以推进并注册；截止后只能查询、取消、清除或进入人工处理。 | current global 已为 `K`；当前 owner 和新注册 owner 都不再训练、推进进度、声明或发布，只等待被纳入关闭 participant。 | 不允许 global commit；Syncer 解决已有 pending launch，并准备进入 `draining`。 |
| `draining` | 不创建新 pending launch，不接受注册；只解决或清除已有 pending launch。 | 不再训练、推进进度、声明或发布；本代 `draining` owner 只提交 terminal ack。 | 只解决 participant、执行 finalization 指标的只读聚合或进入 `error`；不把 contribution 用作候选，不执行 merge。 |
| `finalized`、`error` | 不允许。 | 不允许协议写入。 | 只读和诊断；进入该阶段的事务同时清除领导租约。 |

#### 8.1.1 进入 `error`

`error` 是受控终止阶段，不是新的关闭代次。只有持有有效 owner、epoch 和安全 lease 的当前 leader，或者先按同一 candidate/takeover 契约取得领导权的后继 leader，才能把 `open`、`preclosing` 或 `draining` 转为 `error`。该转换不要求 `global_model.version=K`，也不得从 `finalized` 或已有 `error` 状态再次发起协议写入。

Leader 在一个短事务中执行一条条件 `UPDATE`。条件必须同时检查允许的源 phase、`leader_owner_id`、`leader_epoch` 和安全 lease。该语句执行以下修改：

- 把 `phase` 设为 `error`；
- 把 `close_reason` 设为非空、可稳定复现的错误原因；如果关闭流程已经写入正常关闭原因，则用实际错误原因覆盖，原关闭原因保留在诊断日志中；
- 把 `leader_owner_id` 和 `leader_lease_expires_at` 设为 `NULL`。

该事务不得修改 `created_at`、`leader_epoch`、`terminal_generation`、三个关闭时间字段、容量字段、`global_model` 或 `learner_slots`。`finalized_at`、`training_time_seconds`、`final_mean_loss` 和 `final_report_count` 必须保持 `NULL`。从 `open` 进入 `error` 时，`terminal_generation` 保持 `0`，`close_requested_at`、`registration_deadline` 和 `drain_deadline` 保持 `NULL`。从 `preclosing` 或 `draining` 进入 `error` 时，已有关闭代次和时间字段保持原值，不回退，也不创建新的关闭代次。Pending launch、participant 和 artifact 状态原样保留，供诊断和 actor 停止后的离线清理使用。

只有条件写入影响一行且 `COMMIT` 成功时，调用方才能报告本次转换成功。提交结果不确定时，调用方重新连接并重读 phase、`close_reason`、领导租约和关闭代次：已为 `error` 且领导租约为空时，按已提交处理；错误原因与本次尝试不同时记录并发结果，但不得覆盖；目标状态尚未出现且原 fence 仍安全有效时，只能重试同一条条件 `UPDATE`；其他情况停止。进入 `error` 后，所有角色停止协议 mutation，只允许读取、诊断和满足静止条件后的离线清理。

若绝对 deadline 为 `E`、最大时钟偏差为 `D`，角色只在 `local_now + D < E` 时执行 deadline 前操作；控制者只在 `local_now - D >= E` 时确认窗口已经结束。两者之间的保护区只允许读取和等待。Grace 的进程内相对等待使用 monotonic clock，并在等待期间检查 phase 和 leader fence。

### 8.2 持久化约束

本节的 `AUTH-*` 是 Authority 跨表、事务、fence 和 artifact 需求的稳定 ID。表和字段的可执行结构由 03-3 的 `DDL-*` 覆盖；Coordinator 不得另行发明 `AUTH-*` ID。

- **AUTH-001** — Learner 的声明、发布和进度写入必须同时检查 `run_state.phase`、`global_model.version` 和 `learner_slots` 当前所有权。只修改一个业务行时使用单条条件语句；同时修改 contribution 与 stream 进度时使用一个短事务。
- **AUTH-002** — 完成 inner cycle 后，插入 declaration、写入 `inner_cycle_declared_at` 与推进对应的 `resume_cursor`、`completed_local_optimizer_steps` 必须在同一事务中提交。发布 local update 时，填写 payload 路径、snapshot step/token、`cycle_mean_loss`、`local_update_published_at` 与推进对应 snapshot 进度也必须在同一事务中提交。
- **AUTH-003** — Syncer 只能在有效领导租约内修改控制状态或提交新 global model。所有 `G -> G+1` commit 都必须检查 `phase = 'open'`、normal quorum/Grace/freeze 已按 02 完成，以及 `global_model.version` 仍为 merge 的 base version；关闭流程没有 global commit 接口。
- **AUTH-004** — `open -> preclosing`、`preclosing -> draining` 和 `draining -> finalized` 都必须在同一事务中检查有效 leader fence 与 `global_model.version=K`。进入 `finalized` 时原子写入全部 finalized 指标字段并清除 `leader_owner_id` 和 `leader_lease_expires_at`；进入 `error` 时 finalized 指标保持 `NULL` 并清除领导租约。`global_model.version<K` 时不得进入任何关闭阶段或 `finalized`。
- **AUTH-005** — `learner_contributions` 的已发布行不受后续 slot fencing、replacement 或 vacancy 影响。
- **AUTH-006** — 每个 `stream_id` 同时最多存在一个 pending launch；新的启动只能创建在没有 pending launch 的 slot 上。创建非 bootstrap pending launch、累计 launch budget 和推进全局节流时间必须在同一事务中提交。
- **AUTH-007** — local update、global model 和 outer optimizer safetensors 必须写入目标目录内的临时文件，完成文件 `fsync` 后以 create-no-replace 方式发布到 UUID 尝试路径，再对目标目录执行 `fsync`。固定相对路径分别为 `updates/g{base}/{learner_id}/{attempt_uuid}.safetensors`、`globals/e{leader_epoch}/{leader_owner_id}/g{target}/{attempt_uuid}.safetensors` 和后者加 `.outer`；genesis 使用 `globals/genesis/g0/{attempt_uuid}.safetensors`。所有 SQL 路径必须是运行目录内无 `..` 的规范相对路径。协议不得计算 SHA-256；读取方只执行 safetensors 结构和所需 tensor 集合检查。
- **AUTH-008** — 文件 I/O、tensor 计算、scheduler 查询和 sleep 不得发生在 SQLite 事务内。多语句写入先用 `BEGIN IMMEDIATE` 取得写资格，事务内只执行必要的读取和条件写入。
- **AUTH-009** — `BEGIN IMMEDIATE` 返回 `SQLITE_BUSY` 时事务尚未开始；单条 autocommit 写入返回 `SQLITE_BUSY` 时先重读业务行；`COMMIT` 返回 `SQLITE_BUSY` 时保留当前事务并只重试 commit。若重试期间业务 deadline 或 leader lease 进入保护区，调用方回滚而不是过期提交。连接中断或提交结果不确定时，调用方重新连接并重读目标业务行。`SQLITE_LOCKED`、数据库损坏和约束实现错误进入受控错误，不得无限重试。
- **AUTH-010** — 同一 stable stream 的 `resume_cursor`、`completed_local_optimizer_steps` 和当前 owner 的 `last_progress_at` 只能前进。Replacement 更换 owner 时保留前两个字段，并把 `last_progress_at` 初始化为新的 admission 时间。
- **AUTH-011** — `run_state.phase` 只允许在 current global 已为 `K` 时执行 `open -> preclosing -> draining -> finalized`，或从未终结阶段进入 `error`；terminal generation 和 launch 累计数不得回退。
- **AUTH-012** — 协议运行期间不删除四张表中的行。Contribution 和已完成的运行状态按运行目录整体保留；pending launch 通过清空同一 slot 的字段结束。
- **AUTH-013** — 创建者可在确定 SQL 条件写入失败且自身不会再重试后删除自己的未引用尝试文件。Slot 已被 fence、替换或完成 terminal resolution 后，replacement/capacity 路径可以清理旧 `learner_id` 命名空间中的未引用尝试。所有清理都必须先从 SQLite 建立引用集合；不得删除已引用路径、当前 learner owner 或尚可能提交 SQL 的命名空间。运行进入 `finalized` 或 `error`、领导租约已清除且所有 actor 已停止后，才允许离线工具执行不受 identity 命名空间限制的完整清理。Leader epoch 的在线清理由 `AUTH-016` 单独约束。
- **AUTH-014** — 已由 SQLite 引用的 safetensors 若稳定地缺失、无法解码或不满足 tensor 契约，当前 actor 停止使用该文件；当前或后继领导者把运行转为 `error`。不得通过反复 failover、跳过候选或自动删除业务行规避该错误。
- **AUTH-015** — SQLite 文件、整个共享运行目录或已提交 safetensors 丢失，以及文件系统不满足 SQLite 锁、文件 `fsync`、目录 `fsync`、create-no-replace 和原子目录重命名语义，不属于协议内恢复范围。
- **AUTH-016** — 当前 leader 取得 epoch `E` 后，必须把每个 `e<E` 的 leader epoch 作为失效 epoch，并在本 epoch 的第一个受 leader fence 保护的业务动作前在线清理 `globals/e{e}/` 中未被 `global_model` 引用的 global/outer 尝试文件；lease renewal 可以在清理期间继续，`phase='open'` 且 `G<K` 时清理先于 candidate collection。当前 leader 在后续 outer-loop 边界重复清理这些失效 epoch，以回收 stale writer 晚到的 orphan。清理前在短 read transaction 中物化 current weights 与派生 `.outer` 的引用集合，关闭 cursor 后才执行文件 I/O；不得扫描当前 epoch。删除失败记录诊断并在下一边界重试，不回滚 leader acquisition，不改变 current global，也不授权通用 cleanup 工具并发清理 leader epoch 命名空间。
- **AUTH-017** — 从 `open`、`preclosing` 或 `draining` 进入 `error` 时，持有有效 fence 的 leader 必须在一个短事务中写入非空稳定错误原因并清除领导租约，同时保留 `created_at`、leader epoch、关闭代次、关闭时间、容量字段、global 和 slot 状态，并使四个 finalized 结果字段保持 `NULL`。从 `open` 进入时不得创建关闭代次；从关闭阶段进入时不得回退已有关闭代次。结果不确定时只按第 8.1.1 节重读或重试同一条件更新。
- **AUTH-018** — `inner_cycle_declared_at` 只随 declaration 首次提交；`cycle_mean_loss` 与 `local_update_published_at` 只随 local update publication 首次提交。三个字段不得由 Syncer、summary、恢复工具或后续 Learner 改写；publication 的时间不得早于 declaration，且 loss 必须为有限非负数。结果不确定时按第 5.3 节重读同一 contribution，不得生成第二组指标值。
- **AUTH-019** — Compute-side initializer 在 staging 初始行事务中只采样一次有限非负 `run_state.created_at`。该字段是正式 training time 的唯一起点，初始提交后不可修改；final root 已存在或初始化结果不确定时只重读既成值，不得重新采样。
- **AUTH-020** — Syncer 在 `draining -> finalized` 的同一个短事务中，按第 5.4 节选择终态 Learner 的 last published contribution、用 `math.fsum` 计算 `final_mean_loss`、采样 `finalized_at`、计算 `training_time_seconds=finalized_at-created_at`，并原子写入正 `final_report_count`、phase 和空领导租约。`N=0`、缺失、非有限或负时间使事务回滚并进入受控 `error`；提交结果不确定时只重读完整 finalized 字段，正式 reader 和额外脚本不得重新计算或覆盖。
