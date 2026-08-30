# 新设计 02：Syncer 分阶段收集、Merge 与 Global 发布协议

状态：当前设计已实现；受影响测试和七组正式 Experiment 05 已通过。

日期：2026-08-31

## 1. 设计摘要

本文定义 Syncer 如何从 current global version `G` 收集 base `G` 的 Learner update，计算一次普通 merge，并提交唯一的直接后继 `G+1`。Syncer 在 published update 数达到 `sync.quorum_min` 后启动分阶段 Grace：先等待基础 Grace 的 `0.7T` 和 `0.3T` 两个区间，再只为新出现且尚未完成 update 发布的 declaration 逐次增加 `0.2T`。计划扫描没有发现新的 declaration 时，Syncer 冻结当时已经发布的 update，完成 merge 并发布 `G+1`。

本文与 [01-learner.md](./01-learner.md) 共同定义 Learner-facing 算法。系统级 leader fence、运行阶段、事务和恢复规则由 [03-1-authority-schema.md](./03-1-authority-schema.md) 与 [03-2-authority-migration.md](./03-2-authority-migration.md) 定义；完整 DDL 只见 [03-3-authority-ddl.md](./03-3-authority-ddl.md)，故障验收见 [03-4-fault-recovery-scenarios.md](./03-4-fault-recovery-scenarios.md)。本文不另行定义表结构或 terminal/capacity 状态机。

### 1.1 关键决策

| 主题 | 决策 |
| --- | --- |
| Current global | Syncer 启动或接管时读取 `global_model`，以其中唯一一行的 version 作为 `G` |
| Merge 启动门槛 | Base `G` 的 published update 数满足 `update_count >= sync.quorum_min`；默认门槛为 `4` |
| Grace 查询方式 | Grace 内不按固定短间隔轮询；在 `0.7T`、`T` 和后续每个 `0.2T` 延长窗口结束时查询 |
| Grace 延长条件 | 相对累计观察集合出现新的 contribution ID，且该行的 payload 仍为空 |
| Grace 结束条件 | Published update 达到 `quorum_max`，计划扫描没有发现新 declaration，失去 leader fence，或 current global/phase 已改变 |
| Grace 上界 | 不设置独立的最大延长轮数；新 identity 持续出现时可以继续延长，当前支持范围假定 capacity/replacement 最终恢复 normal quorum |
| Eligible set | Syncer 不维护、不持久化也不重建 eligible Learner set；只依据 base `G` 的 contribution 行 |
| 临时状态 | `observed_contribution_ids` 只存在于当前 Syncer 进程和当前 `G`，Syncer 接管时重新开始 Grace |
| Candidate | 冻结点前 base `G` 下 payload 非空的 contribution；最多选择 `sync.quorum_max=8` 个 |
| Merge 权重 | Learner `i` 的原始权重为 `T_i^2 / S_i`，再在本次候选集合中归一化 |
| Global publication | 先发布不可变 global weights 和 outer-optimizer sidecar，再条件提交 `global_model` 的 `G+1` |
| 正常结束 | `G==K` 时不再收集或 merge；base `K-1` 的普通 merge 可以发布最终 version `K` |

### 1.2 文档范围

本文确定：

- Syncer 的 current global、内存状态和版本不变量；
- pre-quorum 扫描与分阶段 Grace；
- declaration、published update 和 Grace 延长的关系；
- candidate freeze、`quorum_min` 和 `quorum_max` 语义；
- `T_i^2 / S_i` merge、outer optimizer 和确定性 reduction 顺序；
- global weights、outer-optimizer sidecar 和 `global_model` commit 顺序；
- Syncer 崩溃、接管、条件提交冲突和 version `K` 终止；
- 必需遥测和验收条件。

本文不重新设计：

- Learner 的三个稳定训练状态；
- 四张表的 DDL、字段枚举和表级约束；
- leader lease、candidate acquisition 和旧 leader fencing；
- capacity、replacement、launch budget、drain 和 terminal 的完整控制面；
- PBS 作业、operator 请求和 completion acknowledgement；
- 文件完整性校验或 orphan 文件回收服务；
- 现有代码、测试、配置和文档的删除清单。

系统使用 03 定义的 `global_model`、`learner_contributions`、`run_state` 和 `learner_slots`。Normal Grace、candidate freeze 和 merge computation 只存在于 Syncer 内存，不增加 Syncer-only 表；已发布但未被 `global_model` 引用的尝试文件只是 orphan，不构成 publication intent。

## 2. 术语与版本

| 符号 | 含义 |
| --- | --- |
| `K` | 最终 global version，来自 resolved `sync.stop_after_outer_steps` |
| `G` | `global_model` 当前 committed version，也是 Syncer 本轮唯一允许处理的 base |
| `T` | 基础 Grace 时长，来自 `sync.quorum_collection_grace_seconds` |
| `E` | 单个延长窗口，固定为 `0.2T` |
| `S_i` | Learner `i` 发布 snapshot 时的 `steps_since_base_at_snapshot` |
| `T_i` | Learner `i` 发布 snapshot 时的 `token_from_base_at_snapshot` |
| declaration | Base `G` 的 contribution 行存在，payload 为空 |
| published update | Base `G` 的 contribution 行存在，payload 非空、snapshot step/token 为正数，且 03-3 要求的 cycle loss 与 publication 时间字段有效 |
| candidate freeze | Syncer 确定本次 merge 使用哪些 published update 的瞬间 |
| quiet window | `t0+T` 或后续延长窗口末期的扫描相对累计观察集合没有发现新 declaration |

正常运行满足：

```text
0 <= G <= K
```

Syncer 只从 base `G` 产生 `G+1`。本文不选择 historical-base update，也不计算 staleness 权重。

## 3. Syncer 协议不变量

1. `global_model.version` 是 current global 的唯一版本权威；Syncer 的内存 `G` 必须来自该行。
2. 一个普通 merge 只读取 `base_global_version=G` 且 payload 非空的 contribution。
3. Update 数达到门槛的条件是 `update_count >= sync.quorum_min`，不是严格大于。
4. Declaration 行不构成 merge candidate；payload 为空的行不得参与参数读取或权重计算。
5. 已发布 update 的进程即使随后崩溃，该 contribution 仍是 base `G` 的候选事实。
6. Syncer 不通过 heartbeat、membership 或内存 eligible set 决定 contribution 是否可选。
7. `observed_contribution_ids` 只用于判断是否需要延长 Grace，不决定最终 candidate eligibility。
8. 一个 contribution ID 最多触发一次「新 declaration」判断；累计观察集合不会删除 ID。
9. 已经观察到但一直未发布的 declaration 不会单独阻止 merge。
10. 新 declaration 可以逐轮延长 Grace；本文不设置独立的最大延长轮数。
11. Published update 达到 `sync.quorum_max` 后，Syncer 不再等待更多 declaration。
12. Candidate freeze 后到达的 update 不进入本轮 merge。
13. 本轮 candidate 数必须满足 `sync.quorum_min <= N <= sync.quorum_max`。
14. 每个 candidate 的 base 都必须等于冻结时的 `G`。
15. 每个 candidate 的 `S_i` 和 `T_i` 必须为正数，原始权重固定为 `T_i^2 / S_i`。
16. Syncer 按确定顺序加载和归约 candidate，避免同一候选集合因遍历顺序不同而产生不必要差异。
17. 普通 merge 的 target version 必须恰好为 `G+1`。
18. Global weights 和对应 outer-optimizer sidecar 必须在 `global_model` commit 前完成不可变发布。
19. `global_model` 条件写入只有在 committed version 仍为 `G` 时才能发布 `G+1`。
20. `G==K` 时，Syncer 不启动 Grace、不读取 Learner payload，也不执行 outer optimizer step。
21. Syncer 崩溃后不恢复 Grace 计时器、累计观察集合或冻结候选；接管者从 committed `G` 重新开始。
22. Syncer 在计划扫描、文件发布和 `global_model` commit 前重新检查 leader fence。失去权限后不得主动开始下一阶段；检查后发生的 lease race 至多留下 orphan，旧 owner/epoch 不能提交业务行。

## 4. 配置契约

```yaml
sync:
  quorum_min: 4
  quorum_max: 8
  quorum_collection_grace_seconds: 2.0
  scan_interval_seconds: 2.0
  stop_after_outer_steps: 25

outer_optimizer:
  name: nesterov
  weight_decay: 0.0
```

| 配置 | 默认值 | 单位 | 用途 |
| --- | ---: | --- | --- |
| `sync.quorum_min` | `4` | published update | 启动 Grace 和允许 merge 的最低 published update 数 |
| `sync.quorum_max` | `8` | published update | 单次普通 merge 的 candidate 上限；达到后立即冻结 |
| `sync.quorum_collection_grace_seconds` | `2.0` | 秒 | 基础 Grace，记为 `T`，必须大于 `0` |
| `sync.scan_interval_seconds` | `2.0` | 秒 | 尚未达到 `quorum_min` 时的普通扫描间隔，必须大于 `0` |
| `sync.stop_after_outer_steps` | `25` | global version | 最终 version，记为 `K`，必须为正整数 |
| `outer_optimizer.*` | resolved config | — | 计算 `G+1` 的 outer optimizer 参数 |

分阶段比例是本协议的固定语义，不增加配置项：

```text
first_snapshot_delay = 0.7T
second_snapshot_delay = 0.3T
extension_window = E = 0.2T
```

固定比例减少配置面，并保证基础 Grace 仍然恰好为 `T`。选择 `0.2T` 而不是 `0.1T`，是为了减少 SQLite 扫描次数；每个延长窗口结束时仍会捕捉该窗口内完成的 update。

配置必须满足：

```text
1 <= sync.quorum_min <= sync.quorum_max
```

本文沿用当前默认值 `4` 和 `8`。Learner 使用 `quorum_min` 判断何时可以发布 update；Syncer 使用同一个 `quorum_min` 判断何时可以开始 Grace 和 merge。

## 5. 内存状态与状态机

### 5.1 内存状态

Syncer 为当前 `G` 维护：

| 状态 | 语义 | 重置条件 |
| --- | --- | --- |
| `G` | 当前 committed global version | 接管或 `G+1` commit |
| `theta_G` | Version `G` 的 global parameters | 接管或 `G+1` commit |
| `outer_state_G` | 生成下一版所需的 outer optimizer state | 接管或 `G+1` commit |
| `observed_contribution_ids` | 本轮 Grace 已观察到的 base `G` contribution ID | Grace 开始、`G` 改变或进程退出 |
| `frozen_candidates` | 本轮已经冻结的 published update | Candidate freeze、commit 或 merge 失败 |

Syncer 不维护：

- eligible Learner set；
- declaration owner 的进程状态；
- 每个 Learner 的状态 1、2 或 3；
- 持久化 Grace deadline；
- 持久化 selection batch；
- historical-base backlog。

### 5.2 状态图

```text
READ_CURRENT_GLOBAL
    |
    | G < K
    v
WAIT_FOR_QUORUM
    |
    | update_count >= quorum_min
    v
BASE_GRACE_0_7T
    |
    | 扫描并建立 observed_contribution_ids
    v
BASE_GRACE_0_3T
    |-- new declaration exists ----------------> EXTENSION_0_2T
    |                                               |
    |                                               | new declaration exists
    |                                               +--------> EXTENSION_0_2T
    |
    | quiet window 或 update_count >= quorum_max    | quiet window 或 quorum_max
    v                                               v
FREEZE_CANDIDATES --> MERGE --> PUBLISH_FILES --> COMMIT_G_PLUS_1
                                              |
                                              v
                                      READ_CURRENT_GLOBAL
```

旁路：

```text
READ_CURRENT_GLOBAL -- G == K --> normal completion
任一阶段            -- G > K --> authority horizon error
任一阶段            -- leader fence lost --> stop current Syncer
G == K              -- shutdown handoff --> preclosing/draining/finalized
任一 merge 阶段     -- deterministic referenced-file/tensor error --> run_state.error
```

## 6. Contribution 扫描

### 6.1 单次扫描内容

每次扫描只读取 base `G` 的 contribution：

```sql
SELECT
    learner_id,
    payload_relative_path,
    steps_since_base_at_snapshot,
    token_from_base_at_snapshot
FROM learner_contributions
WHERE base_global_version = :base_global_version
ORDER BY learner_id;
```

扫描结果分为：

```text
all_ids       = 本次返回的全部 learner_id
pending_ids   = payload_relative_path 为空的 learner_id
published     = payload_relative_path 非空的完整行
update_count  = published 的数量
```

Contribution 保存 declaration 和 local update publication 时间，但 Normal Syncer 不读取这些时间戳来推断 Grace 起点、排序 candidate 或决定 update 是否迟到。某个 ID 的「新出现」只表示它不在本轮 Grace 的累计 `observed_contribution_ids` 中。`cycle_mean_loss` 同样不参与 candidate freeze、merge 权重或 global commit；只有 03 定义的 Syncer finalization 事务会只读该字段并把正式平均写入 `run_state`。

### 6.2 Pre-quorum 扫描

`update_count < sync.quorum_min` 时：

1. 不启动 Grace。
2. 不读取 payload 文件。
3. 不保留 `observed_contribution_ids`。
4. 等待 `sync.scan_interval_seconds` 后重新扫描。
5. 每次扫描同时重读 `run_state.phase` 和 leader fence；`G<K` 时允许 03 控制面执行 registration 和 replacement，另一个 Syncer 已把 current global 推进到 `K` 或进入 `error` 时停止当前扫描。

Declaration 数达到 `quorum_min` 不足以启动 Syncer Grace。Learner 可以基于 declaration quorum 发布 update；Syncer 必须等到 payload 非空的 published update 自身达到 `quorum_min`。

### 6.3 查询边界

Syncer 在以下边界读取 `global_model`：

- 启动或接管；
- Grace 开始；
- candidate freeze；
- `global_model` 条件提交没有生效后；
- `G+1` commit 成功后。

在 contribution 扫描、sleep、payload 加载和 merge 计算期间不持有 SQLite transaction 或 cursor。扫描结果必须在离开查询边界时完成物化。

Grace 的 `t0` 和各计划扫描时间使用 monotonic clock。等待通过可唤醒等待器或不长于既有 scan/renew 周期的切片实现；切片边界只检查 leader fence、`run_state.phase` 和进程停止信号，不增加 contribution 扫描。Leader lease renewal 使用独立连接和独立 renewer，不受分阶段等待阻塞。Phase 离开 `open` 或 leader fence 丢失时，Syncer 立即丢弃 Grace 内存状态并停止 normal merge。

## 7. 分阶段 Grace

### 7.1 Grace 开始

一次扫描首次观察到：

```text
quorum_min <= update_count < quorum_max
```

Syncer fresh read 确认 current global 仍为 `G`，清空 `observed_contribution_ids`，记录 Grace 起点 `t0`，进入基础 Grace。

如果开始扫描时已经满足 `update_count >= quorum_max`，Syncer 不启动 Grace，直接进入 candidate freeze。

### 7.2 第一次基础等待：`0.7T`

Syncer 等待至 `t0+0.7T`，然后执行一次 contribution 扫描：

1. 如果 `update_count >= quorum_max`，立即进入 candidate freeze。
2. 否则把本次 `all_ids` 保存为 `observed_contribution_ids`。
3. 不因为本次仍有 pending declaration 而提前延长。
4. 继续等待剩余 `0.3T`。

在第一次扫描前出现的 declaration 获得基础 Grace 剩余时间，但不会被认定为 Grace 末期的新 declaration。

### 7.3 第二次基础等待：`0.3T`

Syncer 等待至 `t0+T`，再次扫描，并计算：

```text
new_pending_ids = pending_ids - observed_contribution_ids
observed_contribution_ids = observed_contribution_ids union all_ids
```

处理顺序：

1. 如果 `update_count >= quorum_max`，立即进入 candidate freeze。
2. 如果 `new_pending_ids` 为空，本轮形成 quiet window，进入 candidate freeze。
3. 如果 `new_pending_ids` 非空，进入一个 `0.2T` 延长窗口。

本次首次出现但已经完成 update 发布的 ID 直接进入 published 集合，不需要为它延长 Grace。

### 7.4 `0.2T` 延长窗口

每个延长窗口只在结束时扫描一次。扫描后重新计算：

```text
new_pending_ids = pending_ids - observed_contribution_ids
observed_contribution_ids = observed_contribution_ids union all_ids
```

然后按以下顺序处理：

1. `update_count >= quorum_max`：立即冻结。
2. `new_pending_ids` 为空：连续一个延长窗口没有新 declaration，立即冻结。
3. `new_pending_ids` 非空：再增加一个 `0.2T` 延长窗口。

已经触发过延长但仍未发布的 declaration 不会再次触发延长。它可以利用其他新 declaration 触发的额外时间；只要它在最终 candidate freeze 前发布，仍可进入本轮候选。

### 7.5 无独立 Grace 上界

本文不设置 `maximum_collection_time` 或最大延长轮数。如果 replacement 或新 Learner identity 持续产生新的 declaration，Grace 可以逐轮增加 `0.2T`。

这一规则故意接受偶发情况下接近同步等待的行为，以减少已经完成 inner cycle、正在发布文件的 local update 被丢弃。它不改变以下控制面边界：

- `sync.quorum_min` 不降低；
- replacement 仍受有限 launch budget 约束；
- `G<K` 时 operator 关闭请求被拒绝，launch budget 耗尽也不改变 quorum 或 phase；
- 当前支持范围假定 capacity/replacement 最终恢复 normal quorum；不满足该假设时需要人工恢复容量；
- 不可恢复的协议错误仍可进入 `error`；
- 外部作业资源限制仍可终止进程。

本文的 Grace 终止条件不是「证明所有 Learner 都已发布」。没有 eligible set 时，Syncer 无法证明该命题。正式终止条件是「已达到 `quorum_min`，并且 `t0+T` 或后续延长窗口末期的扫描没有观察到新的 declaration」。

### 7.6 时间线示例

基础 Grace 为 `T=10` 秒，延长窗口为 `E=2` 秒：

```text
t=0    published update 达到 quorum_min，Grace 开始
t=7    第一次扫描，建立 observed_contribution_ids
t=10   第二次扫描；发现新 pending declaration A，延长 2 秒
t=12   A 已发布，同时发现新 pending declaration B，再延长 2 秒
t=14   B 仍未发布，但没有新 declaration；冻结当前已发布 update
```

B 不会因为仍处于 declaration-only 形态而继续阻塞 merge。A 在冻结前已经发布，因此进入候选集合。

## 8. Candidate freeze 与选择

### 8.1 Freeze 边界

触发 quiet window 或达到 `quorum_max` 的 contribution 扫描，同时也是 candidate freeze 扫描。Syncer 不在该结论之后追加第二次 contribution 扫描，否则新的扫描结果会重新移动截止点。

进入 freeze 时，Syncer 使用触发本次 freeze 的扫描结果：

1. Fresh read `global_model`，确认 version 仍为 `G`。
2. 只保留该扫描中 payload 非空、`S_i>0` 且 `T_i>0` 的 published update。
3. 按 `learner_id` 升序形成确定顺序。
4. 冻结至多 `sync.quorum_max` 个 candidate。

如果触发 freeze 的扫描得到的 published update 少于 `sync.quorum_min`，Syncer 不执行 merge，清空 Grace 内存状态并回到 `WAIT_FOR_QUORUM`。在当前只允许 payload 从空变为非空、行不删除的契约下，该情况不应由正常并发产生，但保留该检查作为 merge 前置条件。

### 8.2 超过 `quorum_max`

正常配置下 `quorum_max=8` 与当前 logical stream pool 上限一致。并发发布或 replacement identity 仍可能使某次扫描看到超过 `8` 个 published update。

本设计不增加持久化 fairness credit。出现超过 `quorum_max` 的行时，Syncer 按 `learner_id` 升序选择前 `quorum_max` 个。未选 update 在 `G+1` commit 后成为 historical-base contribution，不参与后续普通 merge。

这种规则可能在异常的超额 contribution 场景中产生固定顺序偏好。本文接受该取舍，以保持 selection 无状态、可重建；正常运行应通过当前 stream pool 和 identity 分配把 contribution 数控制在 `quorum_max` 以内。

### 8.3 Freeze 后到达的 update

Candidate freeze 是本轮 merge 的确定截止点。Freeze 后才完成发布的 base `G` update：

- 不加入已经冻结的集合；
- 不重新启动 Grace；
- 在 `G+1` commit 后成为 historical-base contribution；
- 不参与 base `G+1` 的普通 merge。

任何有限收集协议都需要这个截止点。分阶段 Grace 只能降低 update 恰好错过截止点的概率，不能消除该边界。

## 9. Merge 算法

### 9.1 输入

对每个冻结 candidate `i`，Syncer 读取：

```text
P_i = payload 中的完整 trainable parameter snapshot
S_i = steps_since_base_at_snapshot
T_i = token_from_base_at_snapshot
```

所有 `P_i` 必须与 `theta_G` 具有相同的参数结构和元素数量。Inner optimizer state、data cursor、Learner scheduler state 和 post-publish speculative work 不进入 payload，也不参与 merge。

### 9.2 权重

原始权重：

```text
a_i = T_i^2 / S_i
```

归一化权重：

```text
w_i = a_i / sum_j(a_j)
```

加权参数平均：

```text
P_bar = sum_i(w_i * P_i)
```

`S_i` 和 `T_i` 的正数约束由 03-3 的 contribution `CHECK` 和 freeze 前置检查共同保证。Syncer 不混入 historical-base update，因此不计算 staleness penalty。

### 9.3 Outer optimizer

Syncer 以 current global parameters 和加权平均之间的差作为 outer update 输入：

```text
outer_gradient = theta_G - P_bar
(theta_G_plus_1, outer_state_G_plus_1) =
    outer_optimizer_step(theta_G, outer_gradient, outer_state_G)
```

Outer optimizer 类型和超参数来自 resolved `outer_optimizer`。选择 `predict_post_publish_global` 时，继续满足 `01-learner.md` 规定的 Nesterov 和零 weight decay 约束。

### 9.4 确定性归约顺序

Syncer 按 freeze 后的 `learner_id` 升序逐个加载 payload、计算权重并执行加权归约。实现可以流式释放已经归约的 tensor，不要求同时把所有 payload 留在设备内存中。

Payload 无法解码、参数结构不匹配、权重不是有限正数或 outer optimizer 失败时，本次 merge 不发布 global。SQLite 已引用的输入在有界重读后仍稳定失败时，当前有效 leader 按 03 文档把运行转为 `error`；不得跳过该 candidate 后重新选择。设计不增加 invalid、quarantine 或 retry 状态。

## 10. Global 文件与 commit

### 10.1 文件对

每个 committed global version 由两个不可变文件组成：

- global weights；
- outer-optimizer state sidecar。

`global_model.weight_relative_path` 保存 global weights 路径。Sidecar 路径由 weights 路径确定性派生：

```text
outer_state_relative_path = weight_relative_path + ".outer"
```

因此不向 `global_model` 增加 outer-state 字段。`predict_post_publish_global` 可以从 committed weights 路径定位同一 version 的 outer state；普通 Learner model load 只读取 weights 文件。

Genesis version `0` 也必须同时发布 weights 和初始化后的 outer-optimizer sidecar。

### 10.2 文件发布顺序

Syncer 计算 `G+1` 后：

1. 把 weights 写入临时文件。
2. 把 outer state 写入对应临时 sidecar。
3. 分别以 create-no-replace 方式发布两个不可变文件；两份文件都完成目录 `fsync` 后才能提交 SQL pointer。
4. Fresh read 确认 current global 仍为 `G`、`run_state.phase='open'` 且 leader owner/epoch/lease 仍有效。
5. 执行条件 `global_model` 更新，参数固定为 `base_global_version=G`、`new_global_version=G+1`，并在同一 statement 中检查 phase 和 leader fence。

文件 I/O 和 tensor 计算不在 SQLite transaction 中执行。只有 `global_model` 单语句 autocommit 成功后，`G+1` 才成为 committed global。

### 10.3 Commit 结果

`changes() = 1`：

- `G+1` commit 成功；
- Syncer 把内存 `theta_G` 和 `outer_state_G` 替换为新版本；
- 清空 Grace 和 frozen candidate 状态；
- 如果 `G+1<K`，进入下一轮扫描；
- 如果 `G+1==K`，进入正常完成流程。

`changes() = 0`：

- 本次 version 转换没有发生；
- 已发布但未被 `global_model` 引用的文件视为 orphan；
- Syncer fresh read current global；
- fresh `G` 已前进时，丢弃本次内存结果并加载 committed version；
- phase 已离开 `open` 或 leader fence 已失效时，停止 normal merge；
- `G`、phase、owner、epoch 和 lease 均仍满足时，按实现不变量错误退出。

`global_model` 更新返回 `SQLITE_BUSY`、连接中断或不确定结果时，按 03 文档重试或重读业务行；稳定的 constraint、database 或 referenced-artifact 错误才进入受控 `run_state.error`。任何错误路径都不得报告 version commit 成功。

## 11. 启动、接管与终止

### 11.1 首次启动

初始化器按 03-2 创建 genesis weights、outer-state sidecar、四表初始行和唯一的 `global_model.singleton=1` 行。Syncer 首次取得领导权后读取该行并设置 `G=0`；它不执行第二套 bootstrap commit。

### 11.2 接管

新 Syncer 获得有效 leader 权限后：

1. 读取 `global_model`，取得 committed `G` 和 weights 路径。
2. 由 weights 路径派生 outer-state sidecar 路径。
3. 在短 read transaction 中物化 current weights 和派生 sidecar 的引用集合，然后关闭 cursor。
4. 对每个低于当前 `leader_epoch` 的失效 epoch 执行在线清理，只删除该 epoch 命名空间内不在引用集合中的 global/outer 尝试文件。首次清理必须在本 epoch 的第一个受 leader fence 保护的业务动作前完成；lease renewal 可以在清理期间继续，`G<K` 时清理先于 candidate collection。
5. 加载 `theta_G` 和 `outer_state_G`。
6. 清空 `observed_contribution_ids` 和 frozen candidate。
7. `G<K` 时扫描 base `G` contribution。
8. 已达到 `quorum_min` 时重新执行完整分阶段 Grace；不恢复旧 Syncer 的计时进度。

新 leader 在每个后续 outer-loop 边界重新物化引用集合，并重扫已经失效的 epoch。旧 leader 在首次清理后创建的晚到文件不能提交 SQL，将在后续边界被删除。清理 I/O 不在 SQLite transaction 内执行；单次删除失败只记录诊断并在下一边界重试，不改变 leader fence、current global 或 merge 结果。新 leader 不扫描当前 epoch，通用 cleanup 工具也不并发清理 leader epoch 命名空间。

这一路径不需要 persisted eligible set、Grace deadline、selection batch 或 epoch-history 表。每次 Syncer 崩溃和接管都可能增加一轮重新开始的 Grace；不会改变 committed version，也不允许旧 Syncer 继续写入。

### 11.3 崩溃边界

| 崩溃位置 | 接管结果 |
| --- | --- |
| Grace 或 candidate freeze 前 | 新 Syncer 从 current `G` 重新扫描并重新开始 Grace |
| Merge 计算期间 | 未产生 committed 状态；新 Syncer 重新计算 |
| 只发布部分文件 | `global_model` 未改变；文件不构成 committed global |
| 两个文件均已发布但尚未 commit | 文件未被引用；新 Syncer 从旧 `G` 重新执行 |
| `global_model` commit 后 | 新 Syncer 读取 `G+1` 和对应文件，继续下一轮或完成 |

### 11.4 Version `K`

- `G==K`：正常完成，不启动扫描、Grace 或 merge。
- `G<K`：可以继续普通 merge。
- `G==K-1`：本轮 target 固定为 `K`；commit 后停止普通 merge。
- `G>K`：authority horizon error，Syncer 不加载或发布更多 global。

Syncer 不创建额外 terminal cohort，也不要求 Learner 为 version `K` 创建 contribution。包括 `K-1 -> K` 在内的每次 global version 前进都完整使用本文的 normal quorum、Grace、candidate freeze、merge、artifact publication 和 CAS。`global_model.version=K` 是 Learner-facing 的正常完成事实；达到该状态后，Syncer 只负责关闭 participant、ack 和 03 定义的 finalization，不再发布 global。Finalization 会只读 `learner_slots` 和 `learner_contributions`，直接计算并写入 `run_state.final_mean_loss`、`final_report_count`、`finalized_at` 和 `training_time_seconds`；该读取不构成 terminal candidate、quorum 或 merge。

## 12. 并发与失败语义

### 12.1 Learner 在扫描之间写入

Learner 可以在任何 Grace sleep、扫描结束后或 candidate freeze 附近提交 declaration 或 update。Syncer 通过以下规则确定边界：

- 扫描只读取已经 commit 的行；
- 新 declaration 只在某次扫描首次可见时触发延长；
- payload 从空变为非空后，在下一次扫描进入 published 集合；
- 最终 freeze 扫描结束后不再扩大候选集合。

### 12.2 旧 declaration

崩溃 Learner 可能留下 payload 为空的 contribution。旧 declaration：

- 继续表示该 Learner 曾完成 inner cycle；
- 可以计入 Learner-facing declaration quorum；
- 不构成 Syncer merge candidate；
- 在第一次被观察后不重复触发 Grace；
- 不会永久阻塞 merge。

### 12.3 已发布 update 与进程存活无关

Published update 是 committed contribution 事实。发布它的 Learner 后续进入状态 3、结束或崩溃，不改变该 update 对 base `G` 的可选性。Syncer 不从 contribution 行反推 Learner 实时状态。

### 12.4 长时间没有 published quorum

`update_count < quorum_min` 时，Syncer 持续按 `scan_interval_seconds` 扫描，不降低 normal `quorum_min`，也不自行声明运行不可恢复。03 的 capacity/replacement 负责补充 Learner；当前支持范围假定该机制最终恢复至少 `quorum_min` 个可发布 update 的 Learner。`G<K` 期间 phase 保持 `open`，既不进入关闭流程，也不使用另一套 quorum 或 merge 路径。

### 12.5 长时间持续出现新 declaration

每个新 declaration ID 可以触发一个新的 `0.2T` 窗口。持续出现新 ID 时，Grace 可以持续增长。这是允许更多接近完成的 Learner update 进入本轮 merge 的预期退化行为，不是 Syncer 状态泄漏。

如果持续增长来自 replacement 失败或调度异常，launch budget 和外部资源限制仍约束资源消耗，但不会降低 quorum 或在 `G<K` 时启动关闭。本文不为 Syncer Grace 增加第二套通用超时；超出“capacity/replacement 最终恢复 normal quorum”假设时需要人工恢复容量。

## 13. 必需遥测

Syncer 至少记录：

- current global：`G`、`K`、leader epoch 和启动/接管来源；
- pre-quorum scan：declaration 数、published update 数、`quorum_min` 和 `quorum_max`；
- Grace start：`G`、`T`、初始 update 数和起点；
- `0.7T` scan：全部 ID 数、pending 数、published 数和是否达到 `quorum_max`；
- `T` scan：新增 pending ID、published 数和是否进入延长；
- 每个 `0.2T` extension：轮次、新增 pending ID、已观察 ID 数、published 数和结束原因；
- candidate freeze：candidate ID、被 `quorum_max` 排除的 ID 和 freeze 时的 `G`；
- merge：每个 candidate 的 `S_i`、`T_i`、归一化权重、加载顺序和计算时长；
- publication：target version、两个文件路径、文件发布时间和 commit 结果；
- commit conflict：旧 `G`、fresh `G` 和 orphan 文件路径；
- failover：丢弃的 Grace 阶段、extension 轮次和 candidate 数；
- completion：normal merge 提交 version `K`、`G>K` horizon error，以及 `G==K` 后的关闭 phase。

除 03-3 明定、由 Learner 随 contribution 提交的 `cycle_mean_loss`、`inner_cycle_declared_at` 和 `local_update_published_at` 外，Syncer 遥测不写入 `global_model` 或 `learner_contributions`。

## 14. 验收条件

本节的 `SYN-*` 是 normal Syncer 需求和 evidence 的稳定 ID。新增条目只分配新 ID；不因插入、移动或删除条目而重编已有 ID。

### 14.1 Current global 与 pre-quorum

- **SYN-001** — Syncer 启动或接管时从 `global_model` 读取 `G`，不从 contribution 最大 base 推导 `G`。
- **SYN-002** — `G==K` 时不扫描 payload、不启动 Grace、不执行 merge。
- **SYN-003** — `G>K` 时不加载或发布新的 global，并按 authority horizon error 退出。
- **SYN-004** — Syncer 只统计 base `G` 且 payload 非空的 published update 作为 update quorum。
- **SYN-005** — `update_count < quorum_min` 时按 `scan_interval_seconds` 扫描，不降低 quorum。
- **SYN-006** — `update_count == quorum_min` 时满足门槛并启动 Grace。
- **SYN-007** — Declaration 数达到 `quorum_min`、但 published update 不足时，不启动 Syncer Grace。

### 14.2 分阶段 Grace

- **SYN-008** — `quorum_min <= update_count < quorum_max` 时，Grace 从 `t0` 开始。
- **SYN-009** — 第一次 Grace 扫描发生在 `t0+0.7T`，并建立累计 `observed_contribution_ids`。
- **SYN-010** — 第二次 Grace 扫描发生在 `t0+T`。
- **SYN-011** — 第二次扫描相对累计集合出现新的 declaration-only ID 时，增加一个 `0.2T` 窗口。
- **SYN-012** — 每个延长窗口只在结束时扫描一次 contribution。
- **SYN-013** — 已经观察过但仍未发布的 ID 不再次触发延长。
- **SYN-014** — 延长窗口内首次出现且已经发布的 update 直接进入 published 集合，不触发延长。
- **SYN-015** — 连续一个窗口没有新 declaration 时进入 candidate freeze，即使仍存在旧 declaration-only 行。
- **SYN-016** — 任一扫描观察到 `update_count >= quorum_max` 时立即进入 candidate freeze。
- **SYN-017** — 新 declaration 可以逐轮延长 Grace；协议没有独立最大 extension 轮数。
- **SYN-018** — Grace sleep 和扫描期间不持有 SQLite transaction，leader renewer 继续工作。

### 14.3 Candidate 与 merge

- **SYN-019** — 触发 freeze 的 contribution 扫描就是 candidate 截止点；结论产生后不得追加第二次 contribution 扫描。
- **SYN-020** — Freeze 时 fresh read 必须确认 current global 仍为 `G`。
- **SYN-021** — Freeze 后发布的 base `G` update 不加入本轮 candidate。
- **SYN-022** — Candidate 数必须位于 `[quorum_min, quorum_max]`。
- **SYN-023** — Published update 超过 `quorum_max` 时按 `learner_id` 升序选择前 `quorum_max` 个。
- **SYN-024** — 所有 candidate 的 base 必须等于 `G`，不得选择 historical-base update。
- **SYN-025** — 每个 candidate 的原始 merge 权重为 `T_i^2/S_i`，归一化权重之和为 `1`。
- **SYN-026** — Syncer 按 `learner_id` 升序加载和归约 payload。
- **SYN-027** — Payload 参数结构不匹配、无法加载或权重无效时，本次 merge 不得发布 global；同一已引用文件在有界重读后仍确定失败时，当前有效领导者按 03 文档把运行转为 `error`，不得跳过该候选后重新选择。
- **SYN-028** — Outer optimizer 输入为 `theta_G-P_bar`，输出为 `theta_G_plus_1` 和 `outer_state_G_plus_1`。

### 14.4 Global publication

- **SYN-029** — Target version 固定为 `G+1`。
- **SYN-030** — Global weights 和 outer-state sidecar 都在 `global_model` commit 前完成不可变发布。
- **SYN-031** — Sidecar 路径可以只由 committed `weight_relative_path` 派生，不增加 SQLite 字段。
- **SYN-032** — Tensor 计算和文件 I/O 不在 SQLite transaction 内执行。
- **SYN-033** — `global_model` 更新只有在 current version 仍为 `G` 时才能提交 `G+1`。
- **SYN-034** — 同一 connection 的 `changes()=1` 才表示 `G+1` commit 成功。
- **SYN-035** — `changes()=0` 时不得报告 publication 成功，未引用文件按 orphan 处理。
- **SYN-036** — Commit 成功后，下一轮只扫描新的 base `G+1`。
- **SYN-037** — Commit version `K` 后不启动下一轮普通 merge。

### 14.5 崩溃与控制面

- **SYN-038** — Syncer 崩溃时不持久化 Grace deadline、extension 轮次、observed ID 或 frozen candidate。
- **SYN-039** — 接管者从 `global_model` 读取 current `G`，加载 weights 和 sidecar，并重新执行完整 Grace。
- **SYN-040** — Grace 重启只增加等待，不改变 committed global 或 candidate 行内容。
- **SYN-041** — 文件已发布但 `global_model` 未更新时，这些文件不构成 committed global。
- **SYN-042** — `global_model` 已更新后崩溃时，接管者加载新 version，不重复提交同一个 `G+1`。
- **SYN-043** — Syncer 在文件发布前和 global commit 前检查 leader fence。检查后才失去 lease 的进程可能留下未引用尝试文件，但旧 owner/epoch 不能提交 `global_model`。
- **SYN-044** — 长时间缺少 update quorum 或持续出现新 declaration 时，不新增通用 Syncer 超时，也不降低 normal quorum；03 的 capacity/replacement 继续恢复 Learner，launch budget 只限制资源申请，运行在 `G<K` 时保持 `open`。当前支持范围假定 replacement 最终恢复 normal quorum。

### 14.6 与 Learner 契约一致

- **SYN-045** — Syncer 不把 declaration-only 行当作 published update。
- **SYN-046** — 已发布 update 的可选性不依赖 Learner 当前处于状态 3、等待、结束或崩溃。
- **SYN-047** — Learner update commit 后的 post-publish 固定等待不影响 Syncer 选择该 update。
- **SYN-048** — Syncer commit `G+1` 后，Learner 依照 `01-learner.md` 执行 replace、rebase 或 predict。
- **SYN-049** — Syncer 不要求 Learner 为 version `K` 创建 contribution。
- **SYN-050** — `global_model.version=K` 是 Learner-facing 正常完成事实，也是关闭流程从 `open` 进入 `preclosing` 的必要条件；Terminal 不得提交任何 global version。
- **SYN-051** — 新 leader 在本 epoch 的第一个受 leader fence 保护的业务动作前按每个失效 `leader_epoch` 在线清理未引用 global/outer 尝试文件；lease renewal 可以继续，`G<K` 时清理先于 candidate collection。新 leader 在后续 outer-loop 边界重复清理。清理必须保留 current global、派生 sidecar 和当前 epoch；删除失败只延后回收，不改变协议结果。

## 15. 当前实现映射

本节只映射 normal Syncer 算法。完整的运行目录、Authority、capacity、terminal、工具和测试迁移以 03-2 的“当前代码迁移审计”为准。以下现有实现可以作为局部起点，但必须以本文语义为准：

- `fs_diloco/runtime/syncer.py::_wait_for_merge_candidates`：保留「达到 `quorum_min` 后收集额外 update」的职责，改为本文的 `0.7T + 0.3T + n*0.2T` 分阶段扫描。
- `fs_diloco/runtime/services/merge.py::MergeService.merge_once`：复用 payload 加载、加权归约、outer optimizer 和文件先于 authority commit 的主流程。
- `fs_diloco/protocol/merge.py::normalized_update_weights`：当前实现使用 token/staleness 语义，不能原样复用；新实现必须改为本文定义的 `T_i^2/S_i` 归一化权重。
- `fs_diloco/modeling/outer_optim.py::outer_optimizer_step`：复用 outer optimizer 参数变换。
- 文件发布改为 03 文档定义的「同目录临时文件、文件 `fsync`、create-no-replace UUID 路径、目录 `fsync`」流程，不增加内容摘要字段。

以下当前行为不属于本文设计：

- Grace 内按短 `poll_seconds` 连续扫描；
- 持久化 selection batch、fairness credit 或 historical update backlog；
- 为 staleness 计算 historical-base 权重；
- 因 pending backlog 足够产生两次 merge 而动态改变本轮 `quorum_max`；
- 从 membership/fence 构造 Syncer eligible set；
- 在 `global_model` 中加入第二套 version、selection 或 completion 状态。
