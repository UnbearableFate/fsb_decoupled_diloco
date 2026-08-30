# 新设计 01：Learner 三状态训练与全局模型采用协议

状态：当前设计已实现；受影响测试和七组正式 Experiment 05 已通过。

日期：2026-08-31

本文只定义 Learner-facing 算法。系统级持久化、fresh identity、stream 进度、跨表事务、SQLite 重试、fencing 和 terminal 规则由 [03-1-authority-schema.md](./03-1-authority-schema.md) 与 [03-2-authority-migration.md](./03-2-authority-migration.md) 定义；完整 DDL 只见 [03-3-authority-ddl.md](./03-3-authority-ddl.md)，故障验收见 [03-4-fault-recovery-scenarios.md](./03-4-fault-recovery-scenarios.md)。本文中的 SQL 只表达 Learner 行为所需的条件和结果，不另行定义 schema。

## 1. 设计摘要

本文定义 Learner 从 global version `0` 训练到最终 version `K` 的完整行为。Learner 先基于当前 global 完成一轮完整 inner cycle，再提交 completion declaration；同一 base 的 declaration 数量达到 `sync.quorum_min` 后才发布参数 update。Update 发布后，如果下一版 global 尚未出现，`replace` strategy 进入短间隔 idle polling，rebase/predict strategy 继续 local training；后继 global 可见时再执行相应的 global adoption。

### 1.1 关键决策

| 主题 | 决策 |
| --- | --- |
| Inner cycle | 每次采用新 base 后，`inner_cycle_progress` 从 `0` 开始；必须完成 `training.inner_steps` 个 optimizer step |
| Completion declaration | 只表示 Learner 已基于 base `X` 完成一轮完整 inner cycle；不表示参数已经发布 |
| Update 发布 | `declaration_count >= sync.quorum_min` 后才冻结模型、写 payload 并提交 update 元数据；Learner 不等待 `quorum_max` |
| 状态 1 查询 | 默认每 `100` 个 optimizer step 查询一次最新 global |
| 状态 2、3 查询 | 状态 2 和状态 3 的 rebase/predict 路径默认每 `3` 个 optimizer step 查询；状态 3 的 `replace` 路径默认每 `3` 秒查询 |
| Post-publish 等待 | Update commit 后固定等待一次，默认 `2.0` 秒；等待期间不查询、不训练，结束后只查询一次 |
| Direct replace | 丢弃旧参数工作和 optimizer moments；保留累计 LR 相位及 data cursor；从新 base 重做完整 inner cycle |
| Rebase/predict | 只处理直接后继 `X+1`；成功 carry 的 local work 不替代新 base 的完整 inner cycle |
| SQLite authority | 系统使用 03 定义的四张表；Learner 算法主要读取 `global_model` 和 `learner_contributions`，并通过 `run_state`、`learner_slots` 完成 phase、owner fence 和 durable progress 检查 |
| Learner 崩溃恢复 | 恢复进程只读取 current global，按正常启动路径进入状态 1；不得从旧 contribution 恢复状态 2 或状态 3 |
| 故障恢复与等待上界 | 不新增 Learner 侧通用无进展超时；`G<K` 时使用 Syncer failover、capacity/replacement 和定向恢复，`G==K` 后才进入关闭等待 |
| 正常结束 | 最新 committed global 达到 `K`；Learner 不在 version `K` 上训练 |

### 1.2 文档范围

本文确定：

- 三个稳定训练状态及其转换；
- local training、token accounting、inner optimizer 和 LR scheduler 语义；
- completion declaration、update 和 published anchor 的关系；
- `sync.quorum_min` 和 `sync.quorum_max` 的 Learner-facing 语义；
- Learner-facing 的两表行为投影、读写条件和规范 SQL 形状；
- authority 查询频率和查询内容；
- direct replace、rebase 和 predict 的处理规则；
- version `K` 的终止行为；
- 写入、并发、恢复、遥测和验收所需的 Learner 约束。

本文不重新定义：

- Syncer 的扫描循环、selection 和 merge transaction；
- Syncer-only 的 selection、publication 和 outer-optimizer 表；
- membership、capacity 和 replacement 的完整状态机；
- manual、deadline 和不可恢复错误的完整 operator 接口；
- schema/run identity、run phase、membership、fencing、heartbeat 和 terminal acknowledgement；
- artifact 发布、结构检查和清理规则；
- 现有代码、配置、测试和文档的删除或改写清单。

以上控制面机制虽然不由本文重新设计，但属于本协议的运行前提。目标实现保留当前 `fs_diloco` 的以下可观察职责，并按 03 更换持久化方式：

- Syncer 崩溃由 leader lease、candidate 接管和 pointer/artifact recovery 处理；旧 leader 失去租约后不得继续写入。
- 可用 Learner 不足由 capacity/replacement 机制处理。`sync.quorum_min` 保持为 `4`，不得为了继续 merge 或结束运行而动态降低。
- 只要 `G<K`，运行保持 `open`，Syncer 持续通过正常的 capacity/replacement 路径恢复 Learner，并只按 02 的 normal merge 推进 global version。当前设计范围假定该路径最终恢复至少 `quorum_min` 个 published update。
- `leader.candidate_wait_seconds`、`leader.learner_recovery_wait_seconds`、launch request deadline 和 launch budget 等定向边界继续有效。本文不增加覆盖状态 2、状态 3 和 `FINAL_WAIT` 的通用 `no_progress_timeout`。

「定向恢复等待」只指 leader acquisition、current authority/artifact recovery、launch reconciliation 和 terminal finalization 等控制屏障。它限制某项恢复操作可以等待多久，不以 `G` 最后一次前进的时间为起点，也不是三个 Learner 状态共用的训练超时。

这些控制职责迁移到 03 定义的 `run_state`、`learner_slots` 和角色直写接口，不保留当前动态控制文件。支持故障恢复的运行必须满足以下前提：调度器或 supervisor 能够提供可接管的 Syncer candidate；capacity/replacement 已启用；logical stream pool 至少容纳 `quorum_min` 个 Learner；调度器最终能够恢复至少 `quorum_min` 个 published update。Leader lease 本身不会启动 successor。运行在 `G<K` 时不得进入关闭阶段，以免提前禁止 capacity/replacement。

当前 `fs_diloco/storage/authority.py`、`fs_diloco/runtime/syncer_entrypoint.py`、`fs_diloco/runtime/services/dynamic_capacity.py`、`fs_diloco/runtime/services/terminal.py` 和 `fs_diloco/storage/control.py` 只用于确认需要保留的可观察职责。目标持久化和控制路径必须按 03-2 改写；当前 schema、动态控制文件和 Authority ingestion 不是兼容接口。

## 2. 术语与本地训练

### 2.1 版本

| 符号 | 含义 |
| --- | --- |
| `K` | 本次运行的最终 global version；Learner 直接使用 resolved `sync.stop_after_outer_steps` |
| `G` | Learner 从 authority 读取到的最新 committed global version |
| `X` | Learner 当前参数谱系的 base global version |
| `X+1` | 基于 base `X` 的普通 merge 产生的直接后继 |

正常运行满足：

```text
0 <= X <= G <= K
```

Learner 只在 `X < K` 时执行 optimizer step。`G>K` 不属于正常运行；Learner 观察到该结果时不得加载模型或继续训练，并按 authority horizon error 退出。

Authority horizon error 表示 fresh authority read 返回 `G>K`，也就是 committed global 已超过本次运行配置的最终版本。

### 2.2 Inner cycle

Inner cycle 是 Learner 的本地训练单位。每轮从 `inner_cycle_progress = 0` 开始，在成功完成 `training.inner_steps` 个 optimizer step 后结束。Micro-batch 和 gradient accumulation 不单独计为 optimizer step。

每个 optimizer step 按以下顺序执行：

1. 清空上一 optimizer step 的梯度。
2. 完成 `training.gradient_accumulation_steps` 个 micro-batch 的 forward/backward，并按 accumulation 数归一化 loss。
3. 累计这些 micro-batch 中实际参与训练的 token、example 和 loss。
4. 配置 `training.grad_clip` 时执行 gradient clipping。
5. 执行一次 `optimizer.step()`。
6. Optimizer step 成功后执行至多一次 `scheduler.step()`。
7. 推进进程内 step、token accounting 和 data cursor，并记录训练遥测。`last_progress_at` 可以按 03 的低频 liveness 周期持久化；`resume_cursor` 与 `completed_local_optimizer_steps` 只在 declaration、publication snapshot 或 terminal ack 的 durable continuation 事务中持久化。

设 gradient accumulation 数为 `A`，同一 optimizer step 的第 `j` 个 micro-batch 返回未按 accumulation 缩放的有限 `output.loss` `l_j`，则：

```text
step_mean_loss = fsum(l_1, ..., l_A) / A
cycle_weighted_loss_sum += step_mean_loss * step_example_count
cycle_example_count += step_example_count
cycle_mean_loss = cycle_weighted_loss_sum / cycle_example_count
```

`step_example_count` 是该 optimizer step 的 `A` 个 micro-batch 实际 example 数之和。只有 `optimizer.step()` 成功后，该 step 才进入 loss 分子和分母；未完成的 accumulation、失败的 optimizer step、非有限 loss 或零 example 不得进入统计。`cycle_mean_loss` 必须为有限非负数。同一步的 `A` 个标量 loss 必须先在训练 device 上收集，再通过至多一次 device-to-host transfer 物化并验证；不得为每个 micro-batch 单独执行 host scalar conversion 或同步。发现任一非有限或负 loss 时，Learner 可以已经完成该 step 的 forward/backward，但必须在 gradient clipping、`optimizer.step()`、scheduler、计数器和持久化操作之前失败，因此该 step 仍不进入任何可观察训练结果。训练 forward 必须显式禁用 generation key/value cache；该 cache 不参与 loss、gradient、optimizer、恢复或正式指标，不能在每个 micro-batch 构造后立即丢弃。

Learner 维护以下本地计数：

| 计数 | 语义 | 归零条件 |
| --- | --- | --- |
| `inner_cycle_progress` | 当前 inner cycle 已成功完成的 optimizer step 数，范围为 `0..training.inner_steps` | 开始新 inner cycle |
| `completed_local_optimizer_steps` | 当前 Learner 进程已成功完成的累计 optimizer step 数；决定 LR scheduler 相位 | Inner-cycle 边界和 direct replace 均不归零 |
| `steps_since_base` | 已作用于当前参数谱系的 optimizer step 数 | Direct replace |
| `token_from_base` | 与 `steps_since_base` 相同区间内实际参与训练的 token 数 | Direct replace |
| `cycle_weighted_loss_sum` | 当前待发布 cycle 中、按 optimizer-step example 数加权的 loss 分子 | Update commit 后开始下一 publication cycle；Direct replace |
| `cycle_example_count` | `cycle_weighted_loss_sum` 对应的 example 分母 | Update commit 后开始下一 publication cycle；Direct replace |
| `data_cursor` | 下一份待消费训练数据的位置 | Inner-cycle 边界和 direct replace 均不回退 |

只有 `optimizer.step()` 成功后，Learner 才递增 step、token、example 和 loss 计数。未完成的 gradient accumulation、失败的 optimizer step 或仅完成的 forward/backward 不进入这些计数。Declaration 不冻结或重置 loss 累计；状态 2 为等待 quorum 而继续执行的 optimizer step 仍属于同一个待发布 cycle。

Update commit 时写入的 `cycle_mean_loss` 覆盖该 payload 表示、且尚未写入更早 contribution 的全部有效 local work。Commit 成功后，Learner 把 loss 分子和分母重置为 `0`，后续 post-publish speculative work 开始下一 publication cycle。Rebase 成功时，这部分 speculative loss 与 carried step/token 一起保留到新 base；predict preparation 从 predicted anchor 开始重新累计；direct replace 丢弃旧参数谱系对应的 loss 累计。Inner-cycle declaration、inner-cycle 边界和单纯的 base 直接后继 adoption 不得重复计入已经发布的 loss。

Inner optimizer 遵循以下规则。Resolved `model.compile=true` 时，初始化器、Learner 和 Syncer 必须通过同一个 model loader 在 parameter index 构造前建立 compiled wrapper，使全局与本地 artifact 的参数命名保持唯一；Learner 不得在 parameter index 构造后单独包装模型：

- optimizer 类型和超参数来自 resolved `inner_optimizer` 配置；本设计沿用 AdamW；
- 一阶、二阶矩等状态在连续 local training 期间保留；
- inner-cycle 边界不重置 optimizer；
- `inner_optimizer.scheduler = none` 时，learning rate 保持为 `inner_optimizer.lr`；
- cosine scheduler 的 warmup、decay 和 `min_lr_ratio` 由 `completed_local_optimizer_steps` 决定，不按 `inner_cycle_progress` 重新开始；
- scheduler 只在成功的 `optimizer.step()` 之后前进一步；
- inner optimizer state 不进入 Learner update payload，也不参与 Syncer merge。

### 2.3 Completion declaration

Completion declaration 是写入 authority 的轻量、持久化记录。它表示当前 Learner 已基于 base `X` 完整完成一轮预定的 inner cycle，也就是成功完成 `training.inner_steps` 个 optimizer step。

Declaration 不表示：

- 参数 payload 已经保存；
- update 已经发布；
- Learner 的参数已经被 Syncer 选择；
- global version 一定会前进。

同一 `(learner_id, base_global_version)` 最多存在一条 contribution 记录。记录存在且 `payload_relative_path IS NULL` 时，表示 declaration 已提交、update 尚未发布；`inner_cycle_declared_at` 与 declaration 在同一事务中首次写入，后续 publication 不修改它。

### 2.4 Update 与 published anchor

Update 由不可变参数 payload 和 committed authority 元数据共同构成。只有 update 元数据 commit 后，payload 才成为可选择的 update。

Learner 发布 update 时，保留与 payload 完全一致的参数快照作为 `published_anchor`。状态 3 的 local delta 定义为：

```text
post_publish_delta = current_local_parameters - published_anchor
```

同一 `(learner_id, base_global_version)` 最多发布一个 update。Contribution 记录的 `payload_relative_path` 从 `NULL` 更新为 payload 路径时，snapshot step/token、`cycle_mean_loss` 和 `local_update_published_at` 在同一事务中一并写入；该事务 commit 后，表示 update 已发布。

## 3. 协议不变量

1. `global_model.version` 单调递增；Learner 不接受版本回退。
2. 最新 committed global 是版本权威。Declaration 中最大的 base 不能代替 `G`。
3. Learner 查询协议状态时先读取 `G`，再处理 declaration 或 update。
4. `G == K` 时，Learner 正常完成；它不加载 version `K` payload，不执行 rebase/predict，也不再执行 optimizer step。
5. `G > K` 时，Learner 不加载 global payload、不执行 optimizer step，并按 authority horizon error 退出。
6. `G < X` 在 fresh authority read 中是错误；重读后仍成立时退出。
7. Learner 只有在 `G == X` 时才能提交 base `X` 的 declaration 或 update。
8. Learner 每次采用新 base 后都把 `inner_cycle_progress` 重置为 `0`；完成一轮完整 inner cycle 后才能提交新 base 的 declaration。
9. Direct replace 只适用于 `X<G<K`。任何 `G>=K` 路径都不得调用 direct replace 或模型加载。
10. 状态 3 只对 `G == X+1` 执行 rebase/predict；`X+1<G<K` 时执行 direct replace。
11. 只有已 commit update 并持有 `published_anchor` 的状态 3 可以执行 post-publish rebase/predict。
12. Learner 不为同一 base 重复创建 contribution，也不重复填写 payload 字段。
13. Payload 文件存在但 contribution 的 `payload_relative_path` 仍为 `NULL` 时，该文件不是 update，Syncer 不得选择。
14. 正常训练只通过普通 quorum 和普通 merge 产生 version `1..K`；Learner 不创建额外 terminal cohort。
15. Learner 只用 `sync.quorum_min` 判断 declaration quorum；`sync.quorum_max` 不延迟或阻止 Learner 发布 update。
16. `sync.quorum_min` 不因可用 Learner 减少而降低；容量恢复属于 03 控制面的责任，Terminal 不拥有独立 quorum 或 merge。
17. Learner 不为状态 2、状态 3 或 `FINAL_WAIT` 启动通用无进展计时器；03 的定向恢复等待和 launch budget 不受此规则影响。
18. `G<K` 时，控制面必须保持 `phase='open'`，通过 capacity/replacement 恢复 normal quorum，并最终使等待中的 Learner 观察到更新的 `G`。Learner 不通过修改 SQLite 状态推断 Syncer 或其他 Learner 已经失效。
19. Contribution 行只保存 declaration 或 update 已提交的持久化事实；完整运行时状态还取决于当前进程持有的参数、optimizer、anchor、prediction state 和所处等待阶段。
20. Learner 崩溃后不得从 contribution 行恢复状态 2、状态 3、`POST_PUBLISH_WAIT` 或 `FINAL_WAIT`。恢复进程只读取 current global，并按第 10.1 节进入状态 1 或结束。
21. 恢复进程进入 `INNER_TRAINING(G)` 前，必须生成 fresh `learner_id` 并成功注册为 slot current owner，且当前 base `G` 下不得已有该 identity 的 contribution；旧进程失去 fence 后不得继续写入。旧 contribution 保持原有行语义，并由 [02-syncer.md](./02-syncer.md) 的无 eligible-set 收集规则处理。
22. `inner_cycle_declared_at` 只记录 declaration commit，`local_update_published_at` 只记录 update commit；两者不参与 quorum、candidate freeze、merge、fencing、replacement、terminal 或恢复判断。
23. `cycle_mean_loss` 与 local update snapshot 使用同一 publication boundary；没有成功提交 update 的 loss 不进入正式 summary。

## 4. 配置契约

协议相关配置如下：

```yaml
sync:
  quorum_min: 4
  quorum_max: 8
  stop_after_outer_steps: 25

training:
  inner_steps: 100

outer_optimizer:
  name: nesterov
  weight_decay: 0.0

learner:
  inner_cycle_poll_interval_steps: 100
  local_continue_poll_interval: 3
  global_adoption_strategy: rebase_post_publish_delta
  post_publish_latest_wait_seconds: 2.0
  final_wait_poll_seconds: 2.0
```

| 配置 | 默认值 | 单位 | 约束与用途 |
| --- | ---: | --- | --- |
| `sync.quorum_min` | `4` | contribution | Declaration quorum 门槛；同一 base 的 `declaration_count` 达到该值后，Learner 可以发布 update |
| `sync.quorum_max` | `8` | matching update | Syncer 单次普通 merge 可收集的 matching update 配置上限；不构成 Learner 的第二道发布门槛 |
| `sync.stop_after_outer_steps` | `25` | global version | 记为 `K`，必须是正整数 |
| `training.inner_steps` | `100` | optimizer step | 一轮完整 inner cycle 的长度，必须是正整数 |
| `learner.inner_cycle_poll_interval_steps` | `100` | optimizer step | 仅用于状态 1，必须是正整数 |
| `learner.local_continue_poll_interval` | `3` | optimizer step 或秒 | 状态 2 及状态 3 的 rebase/predict 路径按 optimizer step 解释；状态 3 的 `replace` 路径按秒解释；必须是正整数 |
| `learner.global_adoption_strategy` | — | — | `replace`、`rebase_post_publish_delta` 或 `predict_post_publish_global` |
| `learner.post_publish_latest_wait_seconds` | `2.0` | 秒 | Update commit 后的一次固定等待，必须为有限非负数 |
| `learner.final_wait_poll_seconds` | `2.0` | 秒 | `FINAL_WAIT` 每轮查询前的独立等待，必须为有限正数 |
| `outer_optimizer.name` | `nesterov` | — | 选择 `predict_post_publish_global` 时必须为 `nesterov` |
| `outer_optimizer.weight_decay` | `0.0` | — | 选择 `predict_post_publish_global` 时必须为 `0.0` |

Quorum 配置必须满足 `1 <= sync.quorum_min <= sync.quorum_max`。本文沿用当前默认值 `quorum_min=4` 和 `quorum_max=8`。Declaration quorum 当且仅当 `declaration_count >= sync.quorum_min` 时满足；Learner 不等待 declaration 数达到 `sync.quorum_max`。`sync.quorum_max` 的分阶段 Grace 和 selection 细节由 [02-syncer.md](./02-syncer.md) 定义。

`inner_cycle_poll_interval_steps` 不必小于或整除 `training.inner_steps`。Learner 无论如何都在 inner-cycle 结束时强制查询一次 authority。

Post-publish 等待不是轮询窗口。Learner 在等待期间不查询 authority，也不执行 optimizer step；等待结束后只查询一次。本文不定义旧字段 `post_publish_latest_poll_seconds`。

`final_wait_poll_seconds` 只用于 `FINAL_WAIT`，不参与 post-publish 固定等待、状态 2、状态 3 或关闭控制面轮询。`post_publish_latest_wait_seconds=0` 合法：Learner 此时立即执行固定等待后的单次查询；若仍观察到 `G=K-1`，进入 `FINAL_WAIT` 后必须先按有限正数 `final_wait_poll_seconds` 等待，再执行下一次 global 查询。

`local_continue_poll_interval` 是一个 strategy-dependent interval。状态 2 始终将它解释为成功完成的 optimizer step 数；状态 3 的 `rebase_post_publish_delta` 和 `predict_post_publish_global` 路径也按 optimizer step 解释；状态 3 的 `replace` 路径将同一个数值解释为 wall-clock 秒数。参数名不带单位后缀，避免把秒数误写成 step。

`replace` 的秒数语义只适用于状态 3。状态 2 中继续训练产生的参数仍可能进入尚未发布的 update，因此无论采用哪种 global adoption strategy，状态 2 都按 optimizer step 解释该参数。

`predict_post_publish_global` 沿用当前 prediction 算法，因此保留 outer Nesterov 和零 weight decay 约束。状态 3 的 prediction 路径已固定按 `local_continue_poll_interval` 个 optimizer step 查询，不再使用 `poll_latest_during_inner_steps` 开关。本文也不沿用当前 strategy 在 cycle 结束时阻塞等待 reconciliation 的行为，因此不定义 `prediction.reconcile_timeout_seconds`。`model.compile` 是显式布尔执行配置，默认 `false`；启用时不改变模型、数据、micro-batch、gradient accumulation、loss 或 optimizer 语义，只选择当前 model loader 的 compiled execution path。

## 5. 三个稳定训练状态

`POST_PUBLISH_WAIT(X)` 和 `FINAL_WAIT` 是非训练状态，不计入三个稳定训练状态。

### 5.1 状态图

```text
INNER_TRAINING(X)
    |
    | 完成完整 inner cycle，declaration commit
    v
DECLARED_CONTINUING(X)
    |
    | declaration_count >= sync.quorum_min，update commit
    v
POST_PUBLISH_WAIT(X)       [固定等待，不查询、不训练]
    |
    | 等待结束后查询一次，G == X < K-1
    v
PUBLISHED_CONTINUING(X)      [replace: idle polling；rebase/predict: local training]
    |
    | G == X+1：replace/rebase/predict
    | X+1 < G < K：direct replace
    v
INNER_TRAINING(G)
```

旁路：

```text
任一训练状态            -- G == K --> normal completion wait，停止训练并等待关闭确认
任一训练状态            -- G >  K --> authority horizon error
任一恢复屏障            -- existing recovery bound exceeded --> runtime error
任一 Learner 进程       -- crash --> replacement 执行第 10.1 节启动路径；G<K 时进入 INNER_TRAINING(G)
INNER_TRAINING(X)       -- X<G<K  --> direct replace --> INNER_TRAINING(G)
DECLARED_CONTINUING(X)  -- X<G<K  --> direct replace --> INNER_TRAINING(G)
POST_PUBLISH_WAIT(X)    -- X<G<K  --> direct replace --> INNER_TRAINING(G)
```

### 5.2 状态职责

| 状态 | 进入条件 | 训练行为 | Authority 行为 | 禁止行为 |
| --- | --- | --- | --- | --- |
| `INNER_TRAINING(X)` | 已采用 base `X`；无 base `X` contribution；`inner_cycle_progress=0`；`X<K` | 从 `X` 完成完整 inner cycle | 每 `inner_cycle_poll_interval_steps` 查询；cycle 结束后插入 contribution | 发布 payload、填写 update 字段、执行 post-publish rebase/predict |
| `DECLARED_CONTINUING(X)` | Base `X` contribution 已存在，且 `payload_relative_path IS NULL`；`G=X<K` | `declaration_count < sync.quorum_min` 时继续训练 | 每 `local_continue_poll_interval` 个 optimizer step 查询 `G` 和 `declaration_count`；达到 `quorum_min` 时填写 update 字段 | 第二次插入 contribution、在 payload 字段写入前声称已发布、执行 rebase/predict |
| `PUBLISHED_CONTINUING(X)` | Base `X` contribution 的 `payload_relative_path IS NOT NULL`；anchor 与 payload 一致；固定等待后仍为 `G=X<K-1` | `replace` 不训练；rebase/predict 继续 speculative local training | `replace` 每 `local_continue_poll_interval` 秒查询；rebase/predict 每完成 `local_continue_poll_interval` 个 optimizer step 查询 | 再次填写同一 base 的 payload 字段、修改 payload、跨多个 version rebase/predict |

状态 2 和状态 3 在参数谱系不变期间保留 inner optimizer state 和累计 LR scheduler 相位。

表中的 contribution 条件是进入相应状态所需的数据库事实，不是对进程实时状态的独立证明。已经崩溃的进程仍可能留下 declaration 或 published update 行；同一行也可能对应 post-publish 等待、`FINAL_WAIT` 或已经结束的进程。

## 6. Authority 查询

### 6.1 查询计数

Learner 使用独立计数：

```text
optimizer_steps_since_last_poll
```

训练路径中，每个成功的 optimizer step 将该值加 `1`。达到当前状态的查询间隔后，Learner 查询 authority，并把计数重置为 `0`。不得使用绝对 local step 取模；global adoption 和状态转换不会重置绝对 local step。

状态 3 的 `replace` 路径不使用 optimizer-step 计数。Learner sleep `local_continue_poll_interval` 秒后查询一次 authority；sleep 和查询期间不执行 optimizer step，不推进 scheduler，也不移动 `data_cursor`。

每个既有轮询或等待边界同时允许 Learner 读取 `run_state.phase`、本代 terminal 字段和自己的 `learner_slots` 行。该读取与本节的 `global_model`/contribution 查询可以由同一角色访问层完成；不读取或保留当前动态控制文件。

以下边界也强制查询：

- inner cycle 结束；
- 提交 declaration 之前；
- 开始参数快照之前；
- 提交 update 之前。

### 6.2 各状态读取内容

| 状态 | 必须读取 |
| --- | --- |
| 状态 1 | 当前 `global_model.version` 和 weights 路径 |
| 状态 2 | 当前 `global_model.version`、base `X` 的 contribution 数和本 Learner 的 payload 字段 |
| 状态 3 | 当前 `global_model.version` 和 weights 路径 |

第 8.4 节给出规范查询。查询必须是短只读操作。Sleep、optimizer step、模型加载和文件 I/O 期间不得持有 SQLite transaction 或 cursor。

### 6.3 最大观察延迟

| 状态或路径 | 默认查询间隔 | 最多额外完成的过期 optimizer step |
| --- | ---: | ---: |
| `INNER_TRAINING` | `100` optimizer step | `100` |
| `DECLARED_CONTINUING` | `3` optimizer step | `3` |
| `PUBLISHED_CONTINUING`，rebase/predict | `3` optimizer step | `3` |
| `PUBLISHED_CONTINUING`，`replace` | `3` 秒 | `0` |

Global 可能在前一次查询刚结束后 commit。此时 Learner 会完成一个完整查询间隔的 optimizer step，随后才在间隔末尾查询，因此最多额外完成的过期 step 数等于查询间隔，而不是查询间隔减一。状态 1 以较少的 SQLite 读取换取较长的 global 观察延迟；version `K` commit 后，慢 Learner 最多继续执行一个完整状态 1 查询窗口。状态 3 的 `replace` 路径可能晚一个 wall-clock interval 观察到新 global，但不会执行任何过期 optimizer step。

## 7. 状态转换

### 7.1 Direct replace

Direct replace 只适用于 fresh authority read 已确认 `X<G<K` 的情况。状态 1、状态 2、post-publish 等待以及状态 3 的跳版本路径共用同一 direct-replace 契约。任何 `G>=K` 路径都不得进入本流程。

1. 停在 optimizer-step 边界。
2. 丢弃旧 base 上未发布或 speculative 的参数工作，并记录 discarded step/token。
3. 加载该次 fresh read 返回的 committed global `G`，设置 `X=G`；加载前必须仍满足 `X<G<K`。
4. 重置 `steps_since_base`、`token_from_base`、declaration identity 和 update identity。
5. 将 `inner_cycle_progress` 重置为 `0`，不保留旧 base 的断点。
6. 丢弃与旧参数对应的 inner optimizer moments，并为新参数创建 optimizer state。
7. 保留 `completed_local_optimizer_steps`，按累计 step 重建 LR scheduler 相位；不重新执行 warmup。
8. 保留 `data_cursor`，不重新消费旧 base 已使用的数据。
9. 进入 `INNER_TRAINING(G)`，从 `G` 完成 `training.inner_steps` 个 optimizer step。

例如，`inner_steps=500`，Learner 在旧 base 的 step `100` 观察到 `X<G<K`。这 `100` steps 被丢弃。Learner 加载 `G` 后从 `inner_cycle_progress=0` 开始，并在 `G` 上完成完整的 `500` steps，而不是只训练剩余的 `400` steps。

### 7.2 状态 1

#### `G == X`

Learner 继续当前 inner cycle。只有 `inner_cycle_progress == training.inner_steps` 时才能提交 declaration。

Declaration 使用条件写入。Commit 成功后，Learner 进入状态 2，并立即重新读取 `G` 和 `declaration_count`：

- `G == X` 且 `declaration_count < sync.quorum_min`：按状态 2 的短间隔继续训练；
- `G == X` 且 `declaration_count >= sync.quorum_min`：直接开始 snapshot/publish；
- `X<G<K`：执行 direct replace；
- `G==K`：不加载模型，进入正常完成流程；
- `G>K`：不加载模型，按 authority horizon error 退出。

#### `X < G < K`

执行第 7.1 节的 direct replace。

#### `G == K`

不加载 version `K` payload，进入正常完成流程。

#### `G > K`

不加载 `G` 的 payload，不执行 optimizer step，记录 authority horizon error 并退出。

#### `G < X`

关闭当前只读连接并 fresh reread。结果仍为 `G<X` 时记录 authority 错误并退出。

### 7.3 状态 2

#### `G == X` 且 `declaration_count < sync.quorum_min`

Learner 完成恰好 `local_continue_poll_interval` 个 optimizer step，再重新查询。状态 2 不设置独立的无进展超时、最大重查次数或最大额外 local step；03 定义的 control-plane 恢复边界仍然有效。

#### `G == X` 且 `declaration_count >= sync.quorum_min`

Learner 在 optimizer-step 边界执行 snapshot/publish：

1. 停止修改模型。
2. Fresh read 确认 `G==X`。
3. 捕获当前完整 trainable parameters。
4. 在同一边界捕获 `steps_since_base`、`token_from_base`、`cycle_mean_loss` 和 `data_cursor`；loss 分母必须为正，结果必须有限且非负。
5. 将参数写入临时文件，再原子发布为不可变 payload。
6. 条件提交 update 元数据，并在同一事务中写入 `local_update_published_at`。
7. Update commit 成功后，将同一参数快照保存为 `published_anchor`。
8. 清空已经写入该 contribution 的 loss 累计，退出状态 2，进入 `POST_PUBLISH_WAIT(X)`。

参数快照和文件 I/O 不得在 SQLite transaction 内执行。

#### `X < G < K`

状态 2 没有可用于 carry 的 post-publish delta。Learner 执行 direct replace。

如果 global 在 payload 已发布、update commit 前前进，update 条件写入必须失败。Learner 可以清理自己刚写且未被 authority 引用的 payload；清理失败只记录 telemetry。

#### `G == K`

不加载 version `K` payload，进入正常完成流程。

#### `G > K`

不加载 `G` 的 payload，不执行 optimizer step，记录 authority horizon error 并退出。

### 7.4 Post-publish 固定等待

`POST_PUBLISH_WAIT(X)` 是转换阶段，不是第四个训练状态。

1. Learner 阻塞等待 `post_publish_latest_wait_seconds`。
2. 等待期间不查询 authority，也不执行 optimizer step。
3. 等待结束后只查询一次 `G`。

查询结果：

| 条件 | 动作 |
| --- | --- |
| `G == X < K-1` | 进入状态 3 |
| `G == X == K-1` | 进入 `FINAL_WAIT`，不恢复训练 |
| `X < G < K` | 执行 direct replace，不进入状态 3 |
| `G == K` | 进入正常完成流程 |
| `G > K` | 不加载模型，按 authority horizon error 退出 |
| `G < X` | Fresh reread；仍成立时按 authority 错误退出 |

### 7.5 状态 3

#### `G == X`

Learner 不再查询 declaration quorum，也不再发布 base `X` 的第二个 update。后续行为由 `global_adoption_strategy` 决定：

- `replace`：不执行 optimizer step。Learner sleep `local_continue_poll_interval` 秒，再查询一次 `G`；如果仍为 `G==X`，重复 idle polling；
- `rebase_post_publish_delta`、`predict_post_publish_global`：完成恰好 `local_continue_poll_interval` 个 optimizer step，再查询一次 `G`。

`replace` 的 idle polling 不改变模型参数、optimizer moments、`completed_local_optimizer_steps`、LR scheduler 相位、per-base accounting 或 `data_cursor`。

状态 3 不设置独立的无进展超时。Syncer failover 期间 Learner 保持当前状态；如果 fresh authority read 已达到 `G==K` 并进入关闭 phase，或发生定向恢复错误，Learner 按第 10.4 节处理。

#### `G == X+1 < K`

Learner 先确认 `G` 是直接后继且仍低于 `K`，再按 `global_adoption_strategy` 处理：

- `replace`：没有 post-publish speculative work，直接执行 direct replace；
- `rebase_post_publish_delta`：将 `current_local_parameters - published_anchor` 应用到 global `G`；
- `predict_post_publish_global`：将 predicted global 上的 local work 与真实 `G` reconciliation。

Rebase/predict 成功后：

- 设置 `X=G`；
- 清除旧 declaration、update identity 和 anchor；
- 将成功 carry 的 post-publish step/token 计入新参数谱系；
- 保留与连续 local work 对应的 inner optimizer moments；
- 保留 `completed_local_optimizer_steps` 和 LR scheduler 相位；
- 将 `inner_cycle_progress` 重置为 `0`；
- 进入 `INNER_TRAINING(G)`，完成一轮完整 inner cycle。

Carried local work 会改变新 base 的初始参数和 per-base accounting，但不抵扣新 inner cycle 的 `training.inner_steps`。

#### `G > X+1` 且 `G < K`

Learner 不跨多个 global version 执行 rebase/predict。Rebase/predict 路径丢弃 speculative work；`replace` 路径没有 speculative work。三种策略都执行 direct replace。

#### `G == K`

Learner 不执行 rebase/predict，不加载 version `K` payload，直接进入正常完成流程。

#### `G > K`

Learner 不执行 rebase/predict，不加载 `G` 的 payload，记录 authority horizon error 并退出。

## 8. Learner-facing Authority 投影与操作

系统 schema 是 03-3 定义的四张表。本节只描述三状态训练、global adoption 和 update 发布直接使用的两表投影，以及 Learner 写入必须联合检查的 `run_state` 与 `learner_slots`。本节没有独立 schema，也不复制 DDL。

每个 run 使用 fresh SQLite 数据库。初始化器插入固定的 `global_model.singleton=1` 行，03-3 的约束阻止第二行；后续协议只允许 Syncer 更新且不允许删除该行。因此，`global_model` 在正常协议中始终恰好有一行。每个 Learner 进程启动时生成一次 fresh UUID-based `learner_id`；同一进程重试复用该值，进程重启或 replacement 必须生成新值。Current slot owner 条件负责并发隔离，具体映射见第 10.1、10.6、14 节和 03 文档。

### 8.1 两表行为投影与运行时状态依据

Learner 算法直接使用以下两表投影：

| 表 | 行语义 | Learner 操作 | 其他写入者 |
| --- | --- | --- | --- |
| `global_model` | 唯一一行表示当前 committed global `G` 及其 weights 路径 | `SELECT` | bootstrap `INSERT`；Syncer `UPDATE` |
| `learner_contributions` | 每个 `(base_global_version, learner_id)` 一行，表示 declaration 或 published update | `SELECT`、`INSERT`、`UPDATE` | Syncer 只读 |

系统另外使用 `run_state` 检查 phase、terminal generation 和 deadline，使用 `learner_slots` 检查 current owner、owner state 并原子推进 stable cursor 与累计 optimizer step。两表投影不能绕过这些条件，也不能单独完成 declaration、publication 或 terminal ack 的跨表状态转换。

SQLite 只编码 declaration 和 update 是否已经提交。Learner 的实时状态由数据库事实、fresh `G` 和当前进程持有的本地状态共同决定：

| 数据库事实 | 对实时状态的约束 |
| --- | --- |
| 当前 base 没有本 Learner 的行 | 是进入 `INNER_TRAINING(X)` 的必要条件；进程还必须满足 `X=G<K`、已加载 global weights 并从 `inner_cycle_progress=0` 开始 |
| 行存在，`payload_relative_path IS NULL` | 只证明 declaration 已提交；仍存活且持有对应本地训练状态的原进程可以处于 `DECLARED_CONTINUING(X)` |
| 行存在，`payload_relative_path IS NOT NULL` | 只证明 update 已发布；进程还可能处于 `POST_PUBLISH_WAIT(X)`、`PUBLISHED_CONTINUING(X)`、`FINAL_WAIT`、已结束或已崩溃 |

完整状态 3 必须同时满足：update 已发布；post-publish 固定等待已经结束；fresh authority read 返回 `G==X<K-1`；当前进程持有与 payload 一致的 `published_anchor` 以及当前 adoption strategy 所需的进程内参数状态。SQLite 行本身不能区分这些条件。

状态 1 的 base-local `inner_cycle_progress`、状态 2 的持续训练参数、状态 3 的 `published_anchor`、inner optimizer 对象和 rebase/predict speculative delta 都是 Learner 进程内状态，不在崩溃后恢复。03 文档只持久化 stable stream 的 `resume_cursor` 和 `completed_local_optimizer_steps`，用于 replacement 恢复数据位置和累计学习率阶段；它们不恢复旧 base 的状态 2、状态 3 或 optimizer moments。

### 8.2 Schema 与字段来源

四张表的完整字段、枚举和约束只由 [03-1-authority-schema.md](./03-1-authority-schema.md) 与 [03-3-authority-ddl.md](./03-3-authority-ddl.md) 定义。实现不得从本文重建 DDL，也不得因为 Learner 只直接使用两表投影而创建两表数据库。

Learner-facing 的必要业务事实为：

- `global_model.version` 与 `weight_relative_path`：确定 `G` 及其 weights；
- `learner_contributions` 的主键、declaration 时间与五个可空 publication 字段：区分 declaration 和 published update，提供 `T_i^2 / S_i` 所需输入，并保存 Syncer finalization 使用的 `cycle_mean_loss`；
- `run_state` 的 phase、terminal generation 和 deadline：限制各阶段允许的动作；
- `learner_slots` 的 current owner、owner state、`resume_cursor` 与 `completed_local_optimizer_steps`：完成 fencing 和 durable continuation。

03-3 的 table-level `CHECK` 只允许 contribution 处于两种形态：payload、snapshot step/token、`cycle_mean_loss` 和 publication 时间全部为 `NULL` 的 declaration，或者 payload 路径非空、snapshot step/token 为正数、loss 有限非负且 publication 时间不早于 declaration 的 published update。`inner_cycle_declared_at` 在两种形态下均非空。该行不证明发布进程仍存活，也不编码等待、anchor 或 prediction state。

Schema 不保存 content hash、文件大小、历史 global、selection、publication intent 或进程内 Learner 状态。Artifact 的 create-no-replace、结构检查、路径规则和错误边界由 03-1 与 03-2 定义。

### 8.3 初始化与 global pointer

初始化器负责在新运行目录内创建四表数据库并提交 version `0` 的 `global_model`；Syncer 只按 02 与 03 的 leader fence、phase 和 base-version 条件发布后继 global。Learner 不插入或更新 `global_model`，只把已提交的唯一一行作为 current global 权威。

初始化和 global commit 的完整条件不在本文复制。`changes() = 1` 才表示相应 pointer 转换发生；`changes() = 0` 或结果不确定时，角色必须按 03-2 重读业务状态。

### 8.4 Learner `SELECT`

状态 1、状态 3、post-publish wait 结束和 `FINAL_WAIT` 只读取当前 global：

```sql
SELECT
    version AS global_version,
    weight_relative_path
FROM global_model
WHERE singleton = 1;
```

状态 2 同时读取 `G`、base `X` 的 declaration 数和本 Learner 的 contribution：

```sql
SELECT
    g.version AS global_version,
    g.weight_relative_path,
    (
        SELECT COUNT(*)
        FROM learner_contributions
        WHERE base_global_version = :base_global_version
    ) AS declaration_count,
    c.payload_relative_path,
    c.steps_since_base_at_snapshot,
    c.token_from_base_at_snapshot,
    c.cycle_mean_loss,
    c.inner_cycle_declared_at,
    c.local_update_published_at
FROM global_model AS g
LEFT JOIN learner_contributions AS c
    ON c.base_global_version = :base_global_version
   AND c.learner_id = :learner_id
WHERE g.singleton = 1;
```

`declaration_count` 统计 base `X` 的全部 contribution 行。已填写 payload 的行仍然表示该 Learner 完成过 inner cycle，因此继续计入 declaration quorum。Learner 直接将该值与 resolved `sync.quorum_min` 比较；达到 `quorum_min` 后即可发布 update，不等待 `quorum_max`。

Syncer 查询 matching update 数时只统计已经填写 payload 的行：

```sql
SELECT COUNT(*) AS update_count
FROM learner_contributions
WHERE base_global_version = :base_global_version
  AND payload_relative_path IS NOT NULL;
```

本节查询只表达两张 Learner-facing 表的算法输入。系统实现的条件写入还读取 `run_state` 和 `learner_slots`，以检查 phase 和 current owner；03 文档定义完整 SQL 边界。

### 8.5 状态 1 提交 declaration

Learner 完成 base `X` 的完整 inner cycle，并 fresh read 确认 `G==X` 后，调用 03-2 定义的 declaration+progress 短事务。该事务必须同时满足：

- `global_model.version=X`；
- `run_state.phase = 'open'`；
- 目标 slot 的 current owner 是本进程 `learner_id`，且 `owner_state='active'`；
- `(X, learner_id)` contribution 尚不存在；
- 新 `resume_cursor` 和 `completed_local_optimizer_steps` 不回退。

事务插入空 payload contribution、写入本次 `inner_cycle_declared_at`，并把对应 durable continuation progress 写入同一 slot。时间戳使用 Unix time 秒，属于该 declaration 的不可变字段。两项都满足预期 row count 且 `COMMIT` 成功后，declaration 才已提交，Learner 进入状态 2。

任一条件写入没有生效或结果不确定时，不能直接推导 global 已前进。Learner 按 03 文档重读 contribution、`G`、phase 和 current owner：

- 自身空 payload 行和非空 `inner_cycle_declared_at` 已经存在：按 declaration 已提交处理，并采用数据库中的首次提交时间；
- `G==X` 且 owner/phase 不再允许：停止当前训练路径；
- `G==X`、owner/phase 仍允许且行不存在：按实现不变量错误退出；
- `X<G<K`：执行 direct replace；
- `G==K`：不加载模型，进入正常完成流程；
- `G>K`：不加载模型，按 authority horizon error 退出；
- `G<X`：再 fresh reread；仍成立时按 authority 错误退出。

主键冲突和 SQL 结果不确定均重读业务行分类，不增加 replay 日志或幂等键表。普通 `SQLITE_BUSY` 按 03 文档重试；稳定 constraint 或 identity 冲突才按协议错误处理。

### 8.6 状态 2 发布 update

Learner 观察到 `declaration_count >= sync.quorum_min` 后：

1. Fresh read 确认 `G==X`。
2. 捕获当前 trainable parameters、`steps_since_base`、`token_from_base` 和 `cycle_mean_loss`。
3. 原子发布 payload 文件。
4. 调用 03-2 定义的 publication+progress 短事务。

该事务必须同时检查 current global 仍为 `X<K`、`run_state.phase='open'`、本进程仍是 `active` current owner，并且空 payload contribution 仍存在。事务填写 payload 路径、snapshot step/token、有限非负 `cycle_mean_loss` 和 `local_update_published_at`，要求 publication 时间不早于 `inner_cycle_declared_at`，并原子推进对应 durable progress。进入 `preclosing` 或 `draining` 后不再发布 contribution；所有 global version 前进都必须在 `open` 阶段由 02 的 normal merge 完成。

Contribution 和 progress 都满足预期 row count 且 `COMMIT` 成功后，update 才已发布。Learner 将同一参数快照保存为 `published_anchor`，执行一次 post-publish 固定等待，然后按最新 `G` 进入状态 3、direct replace、正常完成或 authority horizon error 流程。

任一条件写入没有生效或结果不确定时，不能直接推导 global 已前进。Learner 按 03 文档重读 contribution、`G`、phase 和 current owner：

- 同一路径、snapshot 计数和 `cycle_mean_loss` 已经存在，且 publication 时间非空：按 publication 已提交处理，并采用数据库中的首次提交时间；
- 已有不同非空 payload：按协议冲突退出；
- `G==X` 且 owner/phase 不再允许：停止当前发布路径；
- `G==X`、owner/phase 仍允许且 payload 仍为空：重试原条件事务；
- `X<G<K`：丢弃旧 base 并执行 direct replace；
- `G==K`：不加载模型，进入正常完成流程；
- `G>K`：不加载模型，按 authority horizon error 退出；
- `G<X`：再 fresh reread；仍成立时按 authority 错误退出。

已写入但没有 contribution 路径引用的 payload 不构成 update。

### 8.7 Commit、connection 与执行规则

本节中的 SQL 片段只描述只读算法输入。Normal global `UPDATE` 可以使用单语句 autocommit；系统初始化由 staging 初始化事务完成；declaration 和 update metadata 必须按 03 文档分别与对应 stream 进度放入一个短 `BEGIN IMMEDIATE` 事务。`SELECT changes()` 只读取前一条 write statement 的结果，不构成第二个状态转换。

每个访问 SQLite 的进程独占一个 SQLite connection，同一 connection 不并发执行 statement。条件写入无错误完成且紧接着在同一 connection 上读到 `changes() = 1` 时，对应 statement 已生效；跨表动作需要每条 write statement 的 row count 都符合预期，并且只有事务 commit 后才成功。`changes() = 0` 表示该 statement 没有改变目标行，Learner 按第 8.5 节或第 8.6 节重读业务状态。`SQLITE_BUSY`、commit 响应丢失和连接中断按 03 文档分类恢复；constraint bug、database corruption 等稳定错误才进入受控错误。

写 statement 中的 `global_model.version=X`、主键和 `payload_relative_path IS NULL` 条件是两表投影的并发检查。系统实现还必须检查 current owner 和 `phase='open'`。SQLite 负责串行化并发写入；设计不增加 contribution revision、锁表或 WAL，跨表事务和应用级重试使用 03 文档的统一规则。

Payload 文件发布不属于 SQLite commit。只有 update metadata 的条件写入 commit 成功后，payload 才成为 published update；未被 contribution 路径引用的文件按 orphan payload 处理。

| 参数 | 来源 | 用途 |
| --- | --- | --- |
| `singleton` | 固定字面量 `1` | 强制 `global_model` 最多一行 |
| `learner_id` | 当前 Learner 进程生成的 fresh identity | 区分同一 base 的不同 Learner |
| `base_global_version` | 当前 `X` | 标识 declaration/update cohort |
| `payload_relative_path` | 原子发布后的 payload | 定位 published update |
| `steps_since_base_at_snapshot` | snapshot 边界的 `steps_since_base` | merge 权重中的 `S_i` |
| `token_from_base_at_snapshot` | snapshot 边界的 `token_from_base` | merge 权重中的 `T_i` |
| `cycle_mean_loss` | snapshot 边界的 cycle loss 分子除以 example 分母 | Syncer finalization 计算正式 `final_mean_loss` 的 Learner 级输入 |
| `inner_cycle_declared_at` | declaration 短事务的 Unix time 秒 | 记录 inner cycle declaration 时间 |
| `local_update_published_at` | publication 短事务的 Unix time 秒 | 记录 local update publication 时间；不得用于选择最后一条 contribution |

`K` 来自 Learner 的 resolved `sync.stop_after_outer_steps`，`quorum_min` 和 `quorum_max` 来自 resolved `sync` 配置；这三个值都不写入数据库。完整 inner optimizer、base-local scheduler 对象、anchor 和 speculative delta 只保存在 Learner 进程中；stable stream cursor 与累计 optimizer step 由 `learner_slots` 保存。

SQLite statement、payload 文件 I/O、sleep、模型加载和 optimizer step 不共享 transaction。两表算法不增加 replay 日志或 completion acknowledgement；schema/run 校验、fencing、跨表事务和结果不确定恢复由 03 文档统一定义。

## 9. Post-publish reconciliation

### 9.1 现有算法与状态机的适配边界

状态 3 沿用 `fs_diloco/runtime/adoption.py` 中 `RebaseGlobalAdoptionStrategy` 和 `PredictGlobalAdoptionStrategy` 的参数变换算法。复用范围只包括 rebase、prediction preparation 和 prediction reconciliation；当前 strategy 自己执行的查询、等待、版本选择和 cycle-end 阻塞不属于本文契约。

Learner 状态机负责：

- update commit 后的固定等待，以及等待结束后的单次 authority 查询；
- 状态 3 的 `replace` 路径每 `local_continue_poll_interval` 秒发起一次 authority 查询；rebase/predict 路径每完成 `local_continue_poll_interval` 个 optimizer step 发起一次查询；
- 在调用 strategy 前区分 `G==X`、`G==X+1<K`、`X+1<G<K`、`G==K` 和 `G>K`；
- 维护 carried step/token、per-base accounting、optimizer 和 inner-cycle 转换；
- 处理 direct replace、正常完成和 authority horizon error。

Strategy adapter 负责：

- Rebase：根据 `published_anchor`、当前 local 参数和直接后继 global 计算 rebased 参数；
- Predict preparation：根据当前 committed global、outer optimizer state 和当前 local delta 构造 predicted successor；
- Predict reconciliation：根据 predicted anchor、当前 local 参数和真实直接后继 global 计算 reconciled 参数。

Strategy adapter 不查询 authority、不等待 global、不判断版本是否可采用，也不改变终止结论。实现不得直接使用当前 `on_after_publish()` 或 `on_cycle_end()` 驱动状态 3，因为这些方法包含本文已经重新定义的查询和等待行为。`on_newer_latest()` 等参数变换入口只能在状态机确认 `G==X+1<K` 后调用。

Post-publish 固定等待结束时，如果已经观察到 `X<G<K`，Learner 按第 7.4 节执行 direct replace，不调用 rebase/predict。当前实现中「successor 已可见时仍在 `on_after_publish()` 内 rebase」的行为不属于本文设计。

### 9.2 Rebase

状态 3 保存：

```text
published_anchor
current_local_parameters
carried_steps
carried_tokens
```

直接后继 `G=X+1` 可见后：

```text
post_publish_delta = current_local_parameters - published_anchor
rebased_parameters = global_G + post_publish_delta
```

Rebase 只 carry published anchor 之后的 local delta。Anchor 之前的参数可能已经参与 `G`，不得重复叠加。

该计算沿用当前 `rebase_local_delta` 的参数变换语义。成功后，state machine 清除 `published_anchor`，保留连续 local training 的 inner optimizer moments，并将 anchor 之后的 carried step/token 交给新 base 的 per-base accounting。

### 9.3 Predict

Post-publish 固定等待结束且 `G==X` 时，Learner 进入状态 3。Predict adapter 沿用当前 `prepare_prediction` 的算法：读取 committed global `X` 及其 outer optimizer state，根据 outer momentum 和当前 local delta 构造 predicted successor。Learner 将 predicted successor 加载为当前参数，并保存完全一致的 `predicted_anchor`。

Prediction preparation 改变了参数谱系，因此 Learner 沿用当前实现，在 prediction 开始时重置 inner optimizer，并把 prediction 之后的 carried step/token 从 `0` 开始计数。后续 speculative training 保留这组新的 optimizer moments。

真实 `G=X+1<K` 可见后，Predict adapter 沿用当前 `reconcile_prediction` 和 `rebase_local_delta` 的语义：

```text
post_prediction_delta = current_local_parameters - predicted_anchor
reconciled_parameters = global_G + post_prediction_delta
```

Reconciliation 只 carry prediction 之后的 local work。成功后，Learner 清除 prediction state，保留 prediction 之后累计的 optimizer moments，并把 carried step/token 交给新 base 的 per-base accounting，然后进入 `INNER_TRAINING(X+1)`。

Prediction state 只存在于 Learner 进程。Committed global 始终是模型版本权威。

Prediction preparation 期间如果发现 `G` 已经变化，adapter 不自行 adopt。它把控制权交还状态机，由状态机重新读取并按当前 `G` 分类。

### 9.4 跳过直接后继

状态 3 首次观察到 `X+1<G<K` 时执行 direct replace。Anchor 和 prediction 只对直接后继有效，不能跨多个 version 传播。`G>=K` 按第 10.3 节处理，不进入 direct replace。

## 10. 启动、终止与恢复

### 10.1 启动与崩溃后恢复

首次启动和崩溃后的 replacement 使用同一条状态进入路径。Learner 不读取 `learner_contributions` 来选择恢复状态；它从 resolved `sync.stop_after_outer_steps` 取得 `K`，再执行第 8.4 节的 global 查询：

- `G<K`：加载 `weight_relative_path`，设置 `X=G`，重置 `inner_cycle_progress` 和 per-base accounting，进入 `INNER_TRAINING(G)`；
- `G==K`：不加载模型、不执行 optimizer step，进入正常完成等待；关闭流程将本进程纳入 participant 后提交 terminal ack 并退出；
- `G>K`：不加载模型，记录 authority horizon error 并退出。

崩溃恢复不保留旧进程的未发布参数、inner optimizer、base-local scheduler 对象、`published_anchor`、prediction state、speculative delta 或未提交 cursor 增量，也不恢复状态 2、状态 3、`POST_PUBLISH_WAIT` 或 `FINAL_WAIT`。恢复进程从 `learner_slots` 读取 stable `resume_cursor` 和累计 optimizer step，以 current committed global 为参数起点，并从状态 1 的完整 inner cycle 重新开始。

进入状态 1 前，Learner 进程生成 fresh `learner_id` 并注册为 current slot owner，因此 `(G, learner_id)` 尚无 contribution。旧 contribution 作为已经发生的 declaration/update 事实保留，但不得用于恢复进程状态。旧进程失去 fence 后不得继续写入；Syncer 不根据进程 eligibility 过滤已经 commit 的 contribution。

### 10.2 Base `K-1` 的最终贡献

Base `K-1` update 是 Learner 能发布的最后一个 update。发布后：

1. 不启动 speculative optimizer step。
2. 不构造 predicted `K`。
3. 不创建 base `K` contribution。
4. 执行一次 post-publish 固定等待。
5. 等待结束后查询一次 `global_model`。
6. `G==K` 时进入正常完成等待；`G>K` 时按 authority horizon error 退出；`G==K-1` 时释放训练资源并进入 `FINAL_WAIT`。

`FINAL_WAIT` 不属于三个训练状态。它不执行 optimizer step，也不持有 SQLite transaction。每轮先等待独立的 `final_wait_poll_seconds`，再查询一次 `global_model`：`G==K-1` 时继续下一轮，`G==K` 时进入正常完成等待，`G>K` 时按 authority horizon error 退出。`post_publish_latest_wait_seconds` 不在该循环中复用。

### 10.3 观察到 version `K` 或越界版本

任一状态观察到 `G>=K` 时：

1. 停止 optimizer step。
2. 不加载 `G` 的 payload。
3. 丢弃没有 published contribution 引用的本地参数工作。
4. `G==K` 时进入正常完成等待；`G>K` 时记录 authority horizon error 并按错误退出。

`global_model.version=K` 是训练正常完成的唯一事实。Learner 停止训练后等待 Syncer 建立本代 `draining` participant，再把 terminal ack 写入 `learner_slots` 并退出；该 ack 只证明进程完成关闭，不是第二份训练完成事实。`G>K` 不表示正常完成。

### 10.4 控制面恢复与正常关闭

Learner 不负责判定 Syncer 是否已经永久失效，也不负责判定剩余 Learner 是否还能恢复 quorum。Syncer lease 到期、candidate 接管、Learner replacement、launch budget 和 `G==K` 后的关闭采用 03 定义的四表控制面；当前实现只提供待迁移的行为基线。

Learner 在既有查询或等待边界读取 `run_state` 和自己的 `learner_slots` 行：

- 新 leader 恢复服务且发布更新的 global 后，Learner 按当前 `G` 继续状态转换；
- 观察到 `preclosing` 或 `draining` 时，Learner 必须同时观察到 `G==K`，保持停止训练状态，并在成为本代 participant 后提交 terminal ack；观察到 `finalized` 时退出；观察到 `error` 时按错误退出；
- 定向恢复等待到期时，Learner 按运行错误退出。

只有 `G==K` 表示本文定义的正常训练完成。当前设计范围不在 `G<K` 时进入 Terminal 或提交 `finalized`；Learner 不足由 capacity/replacement 恢复，所有版本继续按 normal quorum 和 normal merge 推进。关闭 phase 和相应 acknowledgement 写入 `run_state` 与 `learner_slots`，不增加动态控制文件或第五张表。

本文不新增跨状态的通用无进展超时。PBS walltime 等外部资源限制仍可终止进程，但不参与 Learner 三状态转换，也不改变正常完成条件。

### 10.5 错误退出

SQLite 稳定错误、weights 加载、payload 写入或定向恢复等待失败时，Learner 停止当前动作。普通 lock contention 和结果不确定先按 03 文档恢复；SQLite 已引用 artifact 的稳定错误由当前或后继 Syncer 写入 `run_state.error`。关闭原因不写入两张 Learner-facing 表。

### 10.6 Learner 进程恢复边界

Contribution 行只能判断 declaration 是否存在以及 update 是否已经发布。以下进程内状态不写入 SQLite：

- 未发布参数；
- inner optimizer state；
- base-local LR scheduler 对象；
- `published_anchor`；
- prediction state；
- rebase/predict 路径的 post-publish speculative delta；
- 未到 durable continuation boundary 的 data cursor 增量。

进程崩溃即丢失上述状态。Replacement 不根据 contribution 行续跑旧 base，也不重建状态 2 或状态 3；它从 `learner_slots` 恢复 stable stream 的 `resume_cursor` 和 `completed_local_optimizer_steps`，读取 current global，并在 `G<K` 时以 `inner_cycle_progress=0` 进入 `INNER_TRAINING(G)`。

这两张 SQLite 表不负责 current-owner fence，也不删除旧 contribution。Replacement 进程生成 fresh identity，`learner_slots` 的 current owner 条件阻止旧进程继续写入。旧 declaration-only 行不会永久阻塞 Syncer merge；旧 published update 继续作为 base `G` 的持久化候选。具体收集规则见 [02-syncer.md](./02-syncer.md)。

## 11. 并发与失败语义

### 11.1 Global 抢先

Global 可能在以下位置前进：

- declaration 查询后、插入前；
- declaration quorum 查询后、snapshot 前；
- payload 发布期间；
- contribution 更新前；
- update 发布后、post-publish 固定等待期间。

Declaration `INSERT` 和 update `UPDATE` 都在同一 statement 中重新检查 `global_model.version=X`。写入前的查询只决定下一步，不能代替写入时的版本条件。

条件写入没有生效时，Learner 重读 contribution、`G`、phase 和 current owner。目标业务状态已经存在时按结果丢失恢复；owner 或 phase 已改变时停止当前动作；只有全部前置条件仍成立且目标状态不存在时才报告实现不变量错误。`X<G<K` 执行 direct replace；`G==K` 进入正常完成等待；`G>K` 按 authority horizon error 退出；`G<X` 在再次 fresh reread 后仍成立时按 authority 错误退出。

### 11.2 Orphan payload

Payload 已发布但 contribution 的 `payload_relative_path` 未写入时，该文件不是 update。SQL 明确冲突且结果重读确认未引用时，Learner 可以删除自己的尝试；结果不确定时保留。旧 identity 被 fence 后，清理器可按 03 文档清理其未引用命名空间，不建立 orphan 或 quarantine 表。

### 11.3 重复写入

`PRIMARY KEY (base_global_version, learner_id)` 保证一个 Learner 在一个 base 只有一行。重复 `INSERT` 或 update 响应丢失时重读该行：目标值完全一致按成功处理，不同非空 payload 按冲突处理。本文不建立幂等 replay、command history 或 revision 表。

### 11.4 长时间无 quorum

状态 2 不设置独立的无进展超时或最大额外 local step。Learner 持续训练，直到：

- `declaration_count >= sync.quorum_min` 并成功填写 update 字段；
- global 前进；
- 定向恢复等待失败或发生其他运行错误。

`sync.quorum_min` 固定为 `4`。Syncer 不得因为当前 matching update 或可用 Learner 少于 `4` 而降低 normal 门槛；03 的 capacity/replacement 机制负责补充 Learner。当前支持范围假定 replacement 最终恢复 normal quorum；若该假设不成立，运行保持 `G<K`、`phase='open'`，由人工恢复容量，不转入另一套 merge 或关闭路径。

状态 3 的 `replace` 路径和 `FINAL_WAIT` 采用相同责任边界：Learner 只轮询，不自行启动通用超时。通用超时会把正常的 lease 接管、PBS 排队或 replacement 恢复误判为永久失败，因此不属于三状态协议。

状态 2 在控制面完成恢复之前可能继续产生 local drift 和随后被丢弃的 token。本文不单独限制这部分训练量；其运行上界来自 03 的定向恢复等待和外部作业资源限制。Launch budget 耗尽但 `G<K` 的情况不触发关闭，属于当前自动活性保证之外的人工恢复边界。

## 12. 必需遥测

Learner 至少记录：

- 状态进入和退出：状态名、`X`、`G`、`K`；
- authority query：状态、配置间隔、实际使用的单位、`inner_cycle_progress` 和 `G`；
- global 抢先：旧 base、新 base、丢弃的 step/token、optimizer reset 和 cycle progress 归零；
- declaration：提交结果、declaration count、`quorum_min` 和 `quorum_max`；
- 状态 2 以及状态 3 rebase/predict 路径分别完成的额外 step/token；
- 状态 3 `replace` 路径的 sleep 时间、poll 次数，以及该路径保持为 `0` 的额外 step/token；
- snapshot：`steps_since_base`、`token_from_base`、cursor 和冻结时间；
- payload：编码时间、写入时间、大小和未引用文件清理结果；
- update：提交结果；
- post-publish wait：配置时间、实际时间和等待结束后观察到的 `G`；
- rebase/predict：carried step/token、目标版本和 reconciliation 结果；
- `X+1<G<K`：rebase/predict 丢弃的 speculative work、`replace` 的 idle 状态和 direct replace；
- Learner 崩溃恢复：读取到的 `G`、进程生成并注册的 fresh `learner_id`、丢弃的进程内状态和状态 1 进入结果；
- control-plane 恢复：观察到的 leader epoch 变化、drain/terminal 原因和定向恢复等待失败；
- final contribution、`FINAL_WAIT`、正常退出和 authority horizon error。

除 03-3 明定的 `cycle_mean_loss`、`inner_cycle_declared_at` 和 `local_update_published_at` 外，操作遥测不进入 `global_model` 或 `learner_contributions`。这三个字段随 declaration/publication 业务事实提交，但不参与训练状态转换、候选选择或恢复判断。必需遥测按上列状态或业务边界记录。逐 optimizer-step JSONL 不是必需接口；Learner 不得在训练热路径为每个 optimizer step 写入并 `fsync` 共享文件系统。正式指标、恢复和 fencing 均不得依赖这种高频诊断记录。

## 13. 验收条件

本节的 `LRN-*` 是 Learner 需求和 evidence 的稳定 ID。新增条目只分配新 ID；不因插入、移动或删除条目而重编已有 ID。

### 13.1 Local training

- **LRN-001** — `inner_cycle_progress` 只在成功的 `optimizer.step()` 后递增。
- **LRN-002** — `token_from_base` 只统计与成功 optimizer step 对应的训练 token。
- **LRN-003** — Inner-cycle 边界不重置 optimizer moments 或 LR scheduler 相位。
- **LRN-004** — Scheduler 不为 micro-batch、失败 optimizer step 或 authority query 前进。

### 13.2 状态与查询

- **LRN-005** — Learner 任一时刻最多处于一个稳定训练状态。
- **LRN-006** — 状态 1 默认每 `100` 个 optimizer step 查询一次，并在 inner-cycle 结束时强制查询。
- **LRN-007** — 状态 2 及状态 3 的 rebase/predict 路径默认每 `3` 个 optimizer step 查询一次；状态 3 的 `replace` 路径默认每 `3` 秒查询一次。
- **LRN-008** — 训练路径的查询间隔按「自上次查询后成功完成的 optimizer step」计数，不按绝对 local step 取模。Global 在前一次查询刚结束后 commit 时，下一次查询前最多完成一个完整查询间隔的过期 optimizer step；状态 3 的 `replace` 路径不执行 optimizer step，只按 wall-clock sleep 计时。
- **LRN-009** — Post-publish 固定等待期间没有 authority query；等待结束后只查询一次。

### 13.3 状态 1

- **LRN-010** — Learner 基于 base `X` 完成 `training.inner_steps` 个 optimizer step 后，才能插入 base `X` contribution。
- **LRN-011** — `inner_steps=500` 且状态 1 在旧 base step `100` 发现新 global 时，Learner 丢弃旧 base 的 `100` steps，并在新 base 上重新完成 `500` steps。
- **LRN-012** — Direct replace 将 `inner_cycle_progress`、step/token accounting 和未发布的 loss accounting 归零，重置 optimizer moments，但保留 `completed_local_optimizer_steps`、LR scheduler 相位和 `data_cursor`。
- **LRN-013** — 状态 1 中只有 `X<G<K` 触发 direct replace；`G>=K` 不得进入模型加载流程。
- **LRN-014** — 当前 base 没有 contribution 行时，Learner 不发布 payload。

### 13.4 状态 2

- **LRN-015** — Contribution 行存在且 `payload_relative_path IS NULL` 只证明 declaration 已提交；仍存活的原进程还必须满足 `G=X<K` 并持有对应本地训练状态，才能处于状态 2。
- **LRN-016** — `sync.quorum_min` 和 `sync.quorum_max` 的默认值分别为 `4` 和 `8`，并满足 `1 <= quorum_min <= quorum_max`。
- **LRN-017** — `declaration_count < sync.quorum_min` 时 declaration quorum 未满足；`declaration_count >= sync.quorum_min` 时满足，Learner 不等待 `quorum_max`。
- **LRN-018** — `declaration_count < sync.quorum_min` 时，两次查询之间恰好完成 `local_continue_poll_interval` 个 optimizer step。
- **LRN-019** — Global 抢先且 `X<G<K` 时，状态 2 执行 direct replace，不执行 rebase/predict；`G>=K` 不得进入 direct replace。
- **LRN-020** — Payload 已发布但 contribution `UPDATE` 失败时，Learner 不进入状态 3，该 payload 不可选择，`cycle_mean_loss` 和 `local_update_published_at` 也不得单独提交。

### 13.5 状态 3

- **LRN-021** — Contribution 的 payload 字段写入后，Learner 固定等待 `post_publish_latest_wait_seconds`；等待期间不查询、不训练。
- **LRN-022** — 等待结束后只有 `G==X<K-1` 才进入状态 3；`X<G<K` 时执行 direct replace。
- **LRN-023** — 状态 3 不再次填写同一 base 的 payload 字段。
- **LRN-024** — `G==X` 且 strategy 为 `replace` 时，Learner 不执行 optimizer step；每次 sleep `local_continue_poll_interval` 秒后查询一次 `G`，额外 step/token 始终为 `0`。
- **LRN-025** — `G==X` 且 strategy 为 rebase/predict 时，Learner 每完成 `local_continue_poll_interval` 个 optimizer step 查询一次 `G`。
- **LRN-026** — 状态机确认 `G==X+1<K` 后，`replace` 执行 direct replace，rebase/predict 才能调用 strategy adapter；adapter 不查询、等待或选择 global version。
- **LRN-027** — `X+1<G<K` 时，`replace` 直接执行 direct replace；rebase/predict 丢弃 speculative work 后执行 direct replace。
- **LRN-028** — Rebase 只 carry `published_anchor` 之后的 local delta；predict 只 carry `predicted_anchor` 之后的 local delta。
- **LRN-029** — Predict preparation 重置 inner optimizer；reconciliation 保留 prediction 之后累计的 optimizer moments。
- **LRN-030** — Rebase/predict 后，Learner 从新 base 开始完整 inner cycle，同时保留成功 carry 的 step/token/loss accounting；predict 只保留 predicted anchor 之后的 accounting。

### 13.6 终止与错误

- **LRN-031** — 任一状态观察到 `G>=K` 时，不加载 `G` 的 payload，也不再执行 optimizer step。
- **LRN-032** — `G==K` 时 Learner 停止训练并进入正常完成等待，在本代关闭 participant 中提交 terminal ack 后退出；`G>K` 时记录 authority horizon error 并按错误退出。
- **LRN-033** — Base `K-1` update 发布后不启动 speculative training；固定等待后仍未观察到 `K` 时进入 `FINAL_WAIT`。
- **LRN-034** — `K` 只来自 resolved `sync.stop_after_outer_steps`，SQLite 不保存第二份目标版本。
- **LRN-035** — `G<X` 在 fresh reread 后仍成立时，Learner 按错误退出。
- **LRN-036** — Declaration 或 update 条件写入没有生效时，Learner 重读 contribution、`G`、phase 和 current owner：目标状态已存在则按结果丢失恢复；fence/phase 已改变则停止当前动作；全部前置条件仍成立但目标状态不存在才按实现错误退出。`X<G<K` 执行 direct replace，`G==K` 进入正常完成等待，`G>K` 按 authority horizon error 退出。
- **LRN-037** — SQLite 写入失败不得报告为 declaration 或 update 成功。

### 13.7 控制面集成

- **LRN-038** — Learner 不为状态 2、状态 3 或 `FINAL_WAIT` 新增通用无进展超时。
- **LRN-039** — Syncer 崩溃由 03 的 leader lease、candidate 接管和 pointer/artifact recovery 处理；调度器或 supervisor 必须能够提供 successor candidate，失去租约的旧 leader 不得继续写入。
- **LRN-040** — 可用 Learner 少于 `sync.quorum_min` 时，Syncer 不降低 normal quorum；支持自动故障恢复的运行必须启用 03 的 capacity/replacement，并保证 logical stream pool 至少容纳 `quorum_min` 个 Learner。
- **LRN-041** — `G<K` 时，run phase 保持 `open`，capacity/replacement 继续恢复 Learner；Terminal 不建立独立 quorum、candidate 或 merge。
- **LRN-042** — Learner 在既有查询或等待边界读取 `run_state` 和自己的 `learner_slots` 行，以观察 `G==K` 后的关闭；这些状态不进入 `global_model` 或 `learner_contributions`。
- **LRN-043** — `G==K` 是唯一正常完成和进入关闭流程的条件；`G<K` 时关闭请求必须失败，不能提交 `finalized`。
- **LRN-044** — 当前支持范围假定 capacity/replacement 最终恢复 normal quorum；不为无法恢复 quorum 的情况增加降级 merge 或提前终止路径。

### 13.8 SQLite 契约

- **LRN-045** — 03-3 的 DDL 在新 SQLite 数据库中可执行，并且只创建 `global_model`、`learner_contributions`、`run_state`、`learner_slots` 及 03-3 明列的索引。
- **LRN-046** — `global_model` 具有 03-3 定义的 `singleton`、`version` 和 `weight_relative_path` 三个字段，且最多允许一行。
- **LRN-047** — Bootstrap 插入 `singleton=1` 行，后续协议只更新且不删除该行，因此 `global_model` 在正常协议中始终恰好一行。
- **LRN-048** — `learner_contributions` 具有 03-3 定义的非负 base、Learner identity、payload 路径、snapshot step、snapshot token、`cycle_mean_loss`、`inner_cycle_declared_at` 和 `local_update_published_at` 八个字段。
- **LRN-049** — Contribution 的 declaration 时间始终非空；五个 publication 字段必须全部为 `NULL`，或者同时表示 payload 路径非空、snapshot step/token 为正数、loss 有限非负且 publication 时间不早于 declaration。
- **LRN-050** — 状态 2 的规范查询返回 `G`、base `X` 的 declaration 数和本 Learner 的 contribution。
- **LRN-051** — Normal global commit 使用一个 autocommit 条件 statement；declaration 和 update metadata 各自与对应 stream 进度使用一个短事务。
- **LRN-052** — Declaration+progress 事务只有在 `global_model.version=X`、phase 允许、本进程是 active current owner 且 contribution 不存在时，才能同时插入含 `inner_cycle_declared_at` 的行并推进 slot progress。
- **LRN-053** — Publication+progress 事务只有在同一 contribution 存在且 payload 为空、`global_model.version=X<K`、`phase='open'`、本进程仍是对应 current owner 时，才能同时填写 payload、snapshot step/token、`cycle_mean_loss`、`local_update_published_at` 并推进 slot progress。
- **LRN-054** — 单语句条件写入需要同一 connection 的 `changes() = 1`；跨表事务需要每条 write statement 的 row count 符合预期并且 `COMMIT` 成功。任一 `changes() = 0` 都表示本次状态转换没有完整发生。
- **LRN-055** — `global_model` 和 `learner_contributions` 中不存在 schema/run identity、controller、membership、fence、heartbeat、completion、hash、size、cursor 或 Syncer selection/application 字段；`learner_contributions` 只保留 03-3 明定的 declaration/publication 两个时间戳，不增加其他历史时间字段，系统级可变字段位于 `run_state` 和 `learner_slots`。
- **LRN-056** — Contribution 契约不增加 revision 字段、锁表或 WAL；跨表 `BEGIN IMMEDIATE` 和应用级数据库重试遵守 03 文档。
- **LRN-057** — Learner 观察到 `G>=K` 后不再写 contribution；`G==K` 时等待并提交本代关闭 ack 后正常退出，`G>K` 时按 authority horizon error 退出。关闭 ack 不构成第二份训练完成事实。

### 13.9 Learner 崩溃恢复

- **LRN-058** — Contribution 行本身不证明某个 Learner 进程当前处于状态 2 或状态 3；已经等待、结束或崩溃的进程可以留下同样的行。
- **LRN-059** — Learner 崩溃后的 replacement 不从 contribution 恢复状态 2、状态 3、`POST_PUBLISH_WAIT` 或 `FINAL_WAIT`；它恢复 stable stream cursor/累计 step，读取 current global，并在 `G<K` 时进入 `INNER_TRAINING(G)`。
- **LRN-060** — 恢复进入状态 1 时，旧进程的参数、inner optimizer、base-local scheduler 对象、anchor、prediction state、speculative delta 和未提交 cursor 增量均不恢复，`inner_cycle_progress` 从 `0` 开始。
- **LRN-061** — Replacement 生成 fresh `learner_id`，current slot owner 条件保证失去 fence 的旧进程不能继续写入；旧 contribution 按 [02-syncer.md](./02-syncer.md) 的行语义继续保留。

### 13.10 `FINAL_WAIT` 轮询

- **LRN-062** — `learner.final_wait_poll_seconds` 默认值为 `2.0`，且必须为有限正数。`FINAL_WAIT` 每轮先按该值等待，再读取一次 `global_model`；它不复用 `post_publish_latest_wait_seconds`，不执行 optimizer step，也不持有 SQLite transaction。

### 13.11 Cycle loss 与 contribution 时间

- **LRN-063** — 每个成功 optimizer step 的 `step_mean_loss` 是全部 gradient-accumulation micro-batch 的未缩放有限 `output.loss` 算术平均；这些标量先在训练 device 收集，再通过至多一次 device-to-host transfer 物化和验证。`cycle_mean_loss` 是这些 step mean 按对应实际 example 数加权后的平均；失败 step、未完成 accumulation、非有限 loss 和零 example 在 gradient clipping、optimizer、scheduler 与计数推进前被拒绝，不进入统计。训练热路径不写入或 `fsync` 逐 optimizer-step JSONL。
- **LRN-064** — Declaration 不重置 cycle loss；状态 2 在 publication snapshot 前的额外训练继续累计。Publication commit 原子保存 `cycle_mean_loss` 并开始下一 publication cycle；rebase/predict 只 carry 与成功保留 local work 对应的 loss，direct replace 丢弃旧谱系 loss。
- **LRN-065** — 每次训练 forward 显式使用 `use_cache=False`。Resolved `model.compile=true` 时，初始化器、Learner 和 Syncer 在 parameter index 构造前使用同一 compiled model loader 路径；不得只包装 Learner 的 post-index model，也不得改变 micro-batch、gradient accumulation、loss、gradient、optimizer 或 artifact schema 的跨角色一致性。

## 14. 与 Syncer 设计的接口

1. Learner-facing `declaration_count` 继续统计 base `X` 的全部 contribution 行，不读取 membership 或 eligible set。
2. Syncer 只统计 base `G` 下 payload 非空的 published update；分阶段 Grace、candidate freeze 和 `quorum_max` 规则由 [02-syncer.md](./02-syncer.md) 定义。
3. Syncer 只从 current base `G` 产生直接后继 `G+1`，不选择 historical-base update。
4. Syncer 发布 version `K` 后停止普通 selection 和 merge；Learner 不为 version `K` 创建 contribution。
5. Global weights 路径保存在 `global_model`；outer-optimizer sidecar 路径由 weights 路径确定性派生，不增加 SQLite 字段。
6. Replacement 进程生成 fresh identity，`learner_slots` 提供 current-owner fence；Syncer 不维护或重建 eligible Learner set。
7. Syncer failover 丢弃内存 Grace 和 candidate 状态，从 committed `global_model` 重新开始；文件先于 `G+1` 条件 commit 发布。
8. Drain、terminal、error 和相应 acknowledgement 不进入这两张 Learner-facing 表，由 `run_state` 和 `learner_slots` 保存。

本文与 [02-syncer.md](./02-syncer.md) 共同确定 Learner-facing 协议；03 文档确定系统级四表持久化和恢复。设计不引入 Learner 侧通用无进展超时。
