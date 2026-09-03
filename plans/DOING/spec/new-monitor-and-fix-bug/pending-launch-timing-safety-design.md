# Pending launch 时间新鲜度与配置校验设计

**状态：** READY FOR WORKFLOW PREPARATION

**Package Work ID：** `fs-diloco-runtime-reliability`

**成员 ID：** `pending-launch-timing-safety`

**文档包入口：** `README.md`

**实施入口：** `implementation-plan.md`，生命周期遵循 `plans/workflow-v2.md`

**契约所有权：** 本文件是文档包中共享 pending-launch 时间配置、wall-clock 样本生命周期、deadline 三段判定和 scheduler 返回后 mutation 时间边界的权威成员。bootstrap request 的提交者与 registration 授权由 `bootstrap-launch-ownership-design.md` 拥有；时间许可不能扩大 source 权限。跨成员组合规则见 `README.md`。

**上位边界：** `paper_as_docs/scope.md`

## 1. 目标

本设计修正 pending launch 协调中的两类时间安全问题：

1. scheduler 调用可能阻塞，调用返回后不得继续使用调用前或 tick 起点采样的 wall-clock 时间判断 deadline、写入 `observed_at`，或派生新的 deadline 和 cooldown。
2. `scaling.enabled=false` 只关闭 open phase 的动态扩容请求创建，不代表 pending launch 时间字段不再使用。因此，共享的 pending launch 时间字段必须始终通过配置校验。

完成后，系统应满足以下结果：

- 每次与绝对 deadline 或 leader fence 相关的写操作，都使用紧邻该操作、且晚于最近一次阻塞式 scheduler 调用的 wall-clock 样本。
- 无效的 pending launch 时间配置在 resolved config 阶段稳定失败，不得进入任何 PBS 提交。
- `scaling.enabled=false` 的正常 bootstrap 和 preclosing 协调行为保持可用。
- 不增加配置字段、持久状态、兼容别名、外部依赖或 scheduler 探测机制。

## 2. 范围

### 2.1 范围内

- `fs_diloco/core/config.py` 中 `ScalingSection` 共享时间字段的校验归属和说明。
- `fs_diloco/runtime/services/dynamic_capacity.py` 中 wall-clock 样本的生命周期。
- `fs_diloco/runtime/services/terminal.py` 中阻塞式 pending reconciliation 或 scheduler query 之后、现有 terminal mutation 之前的时间重采样。
- `fs_diloco/storage/authority.py` 中 terminal leader-fenced mutation 的事务内时间与提交前 lease 安全检查。
- `fs_diloco/tools/launch_independent_run.py` 对 resolved config 失败先于 PBS 提交的既有顺序保证。
- 现有测试文件中与上述行为直接相关的确定性回归测试。

### 2.2 范围外

- 新的 pending launch 状态、SQLite 表或列。
- 对现有配置字段重命名、迁移、复制、别名或默认值替换。
- launch 失败的自动恢复、安全重放或自动撤销。
- PBS、SQLite、共享文件系统能力的启动探针或周期性资格检查。
- `PBSScheduler.search_launch_request()` 已有 monotonic 共享预算机制的重新设计。
- 动态容量和 bootstrap launch 的提交所有权。本文件消费 `bootstrap-launch-ownership-design.md` 的 source 分派结果，但不重新定义所有权。
- 性能实验、训练实验、多节点正式作业和行为无关的重构。

`paper_as_docs/scope.md` 将最终 global model version `K` 已持久化并提交后的进程、scheduler 或存储故障排除在当前故障模型之外。本成员不新增 post-`K` lease-loss 检测、接管或恢复流程。对 `TerminalService` 的改动仅限于：现有正常关闭路径已经完成一次可能阻塞的调用时，后续现有 mutation 不得携带调用前的时间样本。若未来要扩大 post-`K` 故障支持范围，必须先修改上位范围文档，再建立独立设计。

## 3. 术语与时间模型

### 3.1 两种时钟

- **wall clock：** Unix 时间，用于与 SQLite 中持久化的绝对时间比较，包括 pending launch deadline、registration deadline、drain deadline、cooldown 和 leader lease expiry。
- **monotonic clock：** 仅用于度量单次 scheduler 搜索内部已经消耗的时间。它不得与持久化的绝对时间直接比较。

`DynamicCapacityService` 继续使用已注入的 `wall_clock`。不得为本修复引入通用 Clock service、全局缓存时间或新的时间抽象。

### 3.2 Deadline 三段语义

设 pending launch 的绝对 deadline 为 `E`，允许的最大时钟偏差为 `D`，某次局部决策前重新采样的 wall-clock 时间为 `T`：

```text
before: T + D < E
guard:  T + D >= E and T - D < E
elapsed: T - D >= E
```

- `before`：允许开始 deadline 约束的外部动作。
- `guard`：允许读取，但不得开始 qsub，也不得仅凭本地时间执行 deadline 驱动的状态转换。
- `elapsed`：允许执行既有的 deadline 到期处理。

这个判定必须使用当前动作边界的 `T`，不能使用 tick 开始时间或上一次 scheduler 调用之前的样本。

Deadline 和 writer fence 是两条同时成立的约束。Deadline 只决定是否可以开始新的外部提交；已经开始的 qsub 产生的 positive result 不会仅因 deadline 越过而失效。每个 mutation 仍须通过该接口原本适用的 writer fence：pending mutation 使用 source/request/revision/state CAS，terminal mutation 使用 leader owner/epoch/lease fence。新鲜时间显示 leader lease 已失效或其他 CAS 条件已改变时，即使 scheduler 返回 positive evidence，旧调用者也不得写入或重复 qsub；它停止本次 mutation，由合法调用者重读 durable state 后按既有规则继续。

### 3.3 局部时间样本

wall-clock 样本只对紧邻的、不会跨越阻塞式外部调用的一组纯内存判断或一个 authority 调用有效。发生以下任一事件后，旧样本失效：

- `scheduler.submit_learner(...)` 返回；
- `scheduler.search_launch_request(...)` 返回；
- 任意 live 或 historical `scheduler.query(...)` 返回；
- pending reconciliation 返回；
- 在一个循环中开始处理下一个 slot。

普通数据库读取本身不要求调用方为本设计新增重采样。若读取与后续 mutation 之间还发生了上述阻塞式调用，则必须重采样。调用方的新鲜样本只能决定是否进入 Authority；Authority 自身可能等待 SQLite，因此 leader-fenced terminal mutation 还必须在取得写事务后和每次实际提交前使用 Authority 的 wall clock 重新检查 lease，不能把调用方样本当作 commit-time 证明。

## 4. 问题模型

### 4.1 Tick 起点时间会逐步失真

`DynamicCapacityService._tick()` 当前在 tick 开始时读取一次 `now`，随后把它传给整个 pending reconciliation、每个 slot、scheduler 搜索、known-job 查询、replacement 判断、capacity observation 和 scale-out 创建。

一个 tick 可能依次处理多个 pending request。前一个 request 的 live 和 historical scheduler 查询耗尽预算后，后一个 request 仍可能使用 tick 起点时间。这样会产生以下错误：

- 真实时间已经进入 guard 或 elapsed 区间，后一个 `planned` request 仍开始 qsub。
- request 搜索在 deadline 前开始、deadline 后返回，absence 或 incomplete 结果却按搜索前时间处理。
- scheduler 查询结束后仍用旧时间写入 `observed_at`，或从旧时间派生新的 request deadline、cooldown 和下一次 observation 时间。
- terminal 正常关闭路径在 pending reconciliation 或 scheduler query 返回后，仍把调用前时间传给现有 fenced mutation，使 authority 无法按真实动作时间执行已有 fence 条件。
- 即使调用方在 scheduler 返回后已经重采样，`resolve_hard_crash()` 若把这个固定值绑定进可重试的 autocommit SQL，SQLite 等待仍可能让真实提交越过 leader lease，而 SQL 继续用旧值通过 fence。

### 4.2 Disabled scaling 仍消费共享时间字段

`scaling.enabled=false` 只禁止 open phase 创建新的 dynamic replacement 和 scale-out request。下列路径仍使用 `ScalingSection` 中的时间字段：

- bootstrap 创建初始 pending launch 时使用 `launch_request_ttl_seconds`；
- preclosing 继续协调已经持久化的非 `allocation_local` request；
- request 搜索预算使用 `scheduler_reconcile_interval_seconds` 和剩余 request lifetime。

如果这些字段只在 `scaling.enabled=true` 时校验，disabled 配置可以带着零值、负值或互相矛盾的时间关系进入 bootstrap 或关闭协调。错误会从配置边界泄漏到 PBS 或运行时状态机，失败位置和副作用均不稳定。

## 5. 设计决策

### 5.1 配置校验按消费方归属，而不是按功能开关归属

以下校验必须无条件执行：

```text
scaling.launch_request_ttl_seconds > 0
scaling.scheduler_reconcile_interval_seconds > 0
scaling.launch_request_ttl_seconds
    >= 2 * scaling.scheduler_reconcile_interval_seconds
```

等号边界有效。现有结构解析继续负责拒绝非数值、非有限值或错误类型；本设计不以 clamping、替代默认值或隐式转换修复无效输入。

只有确实只服务于 open-phase dynamic scaling 的约束继续放在 `if scaling.enabled` 下，包括 desired capacity、low threshold、连续低容量窗口、dynamic launch 总额、cooldown、dynamic learner PBS script、walltime 和 queue 的既有约束。

字段继续保留在 `ScalingSection`。相关 docstring 或字段说明应明确：`launch_request_ttl_seconds` 与 `scheduler_reconcile_interval_seconds` 是 bootstrap、pending reconciliation 和 dynamic scaling 共用的 pending-launch 时间策略，不是仅在 scaling enabled 时才有意义的参数。

### 5.2 Config 失败必须先于 PBS 提交

`launch_independent_run.launch()` 必须继续先完成配置解析、归一化和校验，再进入 Initializer、Syncer 或 Learner 的 qsub 路径。上述共享时间字段无效时：

- 对外抛出稳定的 `ValueError`；
- Initializer、Syncer 和 Learner 的 qsub 调用次数均为零；
- 不为满足本设计而承诺“文件系统完全无变化”，因为 launcher 可以在配置校验前创建本地日志目录；验收边界只约束 PBS 外部提交。

不得在 bootstrap 调用点重复配置校验。配置解析层是唯一校验来源。

### 5.3 `_tick()` 的起点时间只用于入口判断

tick 起点样本仅可用于本次读取到的 run phase 和 `next_capacity_observation_at` 的入口判断。它不得再通过 `_reconcile_pending()`、`_safe_reconcile_slot()` 或 `_reconcile_slot()` 参数传递给多个 slot。

推荐接口形态如下；函数名不是验收接口，时间边界才是：

```python
def _reconcile_pending(self) -> tuple[str, ...]:
    actions: list[str] = []
    for slot in tuple(self.launches.list_slots()):
        if (
            slot.pending_launch_request_id is not None
            and slot.pending_launch_source != "allocation_local"
        ):
            actions.extend(self._safe_reconcile_slot(slot))
    return tuple(actions)


def _reconcile_slot(self, slot: LearnerSlot) -> tuple[str, ...]:
    decision_now = float(self.wall_clock())
    ...
```

除删除 tick-wide `now` 参数外，现有的 slot 选择条件和 action 返回聚合保持不变。

每个 slot 独立采样。前一个 slot 的 scheduler 延迟不得影响后一个 slot 对 deadline 的认识。

### 5.4 开始 qsub 前重新确认 deadline

处理有权自动提交的 `pbs_scheduler/planned` request 时，DynamicCapacityService 必须在 `planned -> submitting` 前使用新鲜样本执行 deadline 三段判定：

- `elapsed`：按既有协议清空尚未提交的 request，返回 `deadline_cleared`。
- `guard`：不写状态、不调用 qsub，返回 `deadline_guard`。
- `before`：允许先执行 `planned -> submitting`，然后调用 qsub。

Authority transition 本身可能等待 SQLite。`planned -> submitting` 返回后，调用者必须再次采样，并在真正进入 qsub 调用前再次要求 `before`。若第二次样本已经是 guard，调用者以当前 source/request/revision/state 为条件把“确定尚未调用 qsub”的 request 恢复为 `planned`；若已经 elapsed，`pbs_scheduler` request 可以按既有规则清理。任一补偿 CAS 失败时停止，不调用 qsub。guard 中的这次恢复由“外部提交确定尚未发生”的本地事实授权，不是仅凭本地时间推断 scheduler absence。

Launcher 处理 `bootstrap/planned` 时使用相同的两次新鲜判定，但遵守 BLO 的所有权和保留合同：两次均为 `before` 才允许进入 qsub；第二次已经是 guard 或 elapsed 时，把确定未调用 qsub 的 `submitting` 恢复为 `planned` 后停止，不清理 request。Syncer 对无 job ID 的 `bootstrap` request 在所有三个时间区间都只读观察，不执行 deadline 状态转换、scheduler search 或 qsub。`allocation_local` 保持其既有所有者和证据规则。

qsub 一旦开始，deadline 不再能够撤销已经发生或可能发生的外部效果。因此：

- qsub 成功并返回唯一 job ID 时，必须使用 qsub 返回后重新采样的 wall-clock 时间尝试持久化 `submitted` 和精确 job ID。只要适用的 source/request/revision/state fence 仍有效，不得因为此时已越过 request deadline 而丢弃结果；若 CAS 已失效，旧调用者不得绕过 fence 写入或重试 qsub，合法调用者必须先重读 durable state 再决定既有 reconciliation 动作。
- `pbs_scheduler` qsub 结果不明确时，必须进入既有 request-ID 搜索流程；不得因调用返回时 deadline 已过而假装 qsub 未发生，也不得直接清空 request。Launcher 的 bootstrap qsub 结果不明确时，按 BLO 写入无 ID `uncertain` 并停止，不自动搜索或重试。
- `pbs_scheduler` qsub 明确失败且完整搜索证明 absence 时，才可按第 5.5 节处理。bootstrap 的三类提交结果及其持久化状态只按 BLO 处理。

deadline 约束的是“能否开始新的外部提交”，不是“能否记录已经观察到的外部事实”。

### 5.5 Search 使用开始时间计算预算，使用返回时间解释结果

本节的自动 request-ID 搜索只适用于 `pending_launch_source='pbs_scheduler'`。每次调用 `search_launch_request()` 前重新采样 `search_started_at`，并按下式计算传入预算：

```text
min(scaling.scheduler_reconcile_interval_seconds,
    max(0, pending_launch_deadline - search_started_at))
```

搜索返回后立即重新采样 `resolved_at`。所有结果解释和 authority transition 都使用 `resolved_at`：

- 唯一 positive match：在 writer fence 仍有效时，按 job observation 写入 `submitted`、`started` 或清理 terminal job；即使已经越过 request deadline，也不得仅因此丢弃已证实的 job identity。若适用的 pending CAS 或 writer fence 失败，旧 owner 不写入，durable request 留给合法 owner 继续 reconciliation。
- 多个 match：进入 `manual_review`。
- 完整 absence 且允许 absence：`elapsed` 时清空；未 elapsed 时回到或保持 `planned`。若 `resolved_at` 位于 guard 区间，不开始 qsub。
- incomplete：保持或进入 `uncertain`；若 `resolved_at` 已 elapsed，则进入 `manual_review`。

`PBSScheduler` 内部继续以 monotonic clock 让 live listing、historical listing 和每个 `qstat -f` 共享同一个调用预算。本成员不修改该机制。

### 5.6 Known-job query 返回后重新采样

已知 job ID 的 live query，以及需要时的 historical query，完成后必须重新采样 `resolved_at`。后续 `_apply_observation()`、`_ensure_uncertain()`、`_advance()` 和 deadline 判断使用该样本。

在 writer fence 仍有效的前提下，positive job evidence 的优先级高于 request deadline：

- `finished` 继续按既有协议清理 request；
- `running` 写入或保持 `started`；
- `queued`、`prologue` 或 `suspended` 写入或保持 `submitted`；
- 无法确认 job 状态时，才根据新鲜时间决定 `uncertain` 或 deadline 后的 `manual_review`。

不得因 request deadline 已过而取消已知 job、清除 job ID，或重新发起 qsub。若 leader fence 已失效，当前 owner 不得应用 observation；它原样传播 fence failure，不把 positive evidence 当作绕过 lease 的授权。

### 5.7 Scheduler 调用后的 capacity 时间重新起算

pending reconciliation 或 stale-owner scheduler 查询完成后，replacement、capacity observation 和 scale-out 必须使用后续新采样的时间：

- stale progress cutoff 使用决策时的新鲜时间；
- replacement 或 scale-out request deadline 从创建决策时起算；
- cooldown 从成功创建 request 的同一决策样本起算；
- productive slot 判断使用 capacity observation 前的新鲜时间；
- `observed_at` 与 `next_capacity_observation_at` 使用同一个 observation 样本；
- scale-out 条件在 observation transaction 返回后再次使用新鲜样本判断 cooldown，并用创建时的新鲜样本派生 deadline。

不要求一个 tick 只有一个时间样本。相反，每个持久化时间都应能说明它对应哪一次局部决策。

### 5.8 Terminal 使用两层新鲜度，不增加恢复状态机

`TerminalService` 的改动限定在现有 mutation 的输入时间：

- `_advance_preclosing()` 在 pending reconciliation 返回后，必须重新读取 run state 或沿用 authority transaction 的既有条件检查，并重新采样 wall clock，再决定是否调用 `begin_draining()`；`observed_at` 和 `drain_deadline` 均从该新样本派生。
- `_advance_draining()` 对某个 slot 完成 live/historical scheduler 查询并获得 terminal evidence 后，不得把查询前取得的 `observed_at` 传给 `resolve_hard_crash()`。该 Authority 接口不再接收调用方时间；事务取得写锁后自行采样并检查 lease。
- scheduler 查询前后的调用方时间不得跨 slot 复用。后续若还有 service-level deadline 或 observation 决策，必须为该动作重新采样。
- `begin_draining()` 继续使用现有事务内 `commit_is_safe` 检查；调用方的新样本负责派生新的 drain deadline，Authority 的 wall clock 负责保证延迟提交没有越过 lease guard band。
- `resolve_hard_crash()` 不得继续以固定的调用方 `observed_at` 驱动可重试 autocommit。实现必须在取得 `BEGIN IMMEDIATE` 写事务后读取同一 owner/epoch 的 lease，使用 Authority 自己的新鲜 wall clock 检查 `leader_lease_expires_at > authority_now + skew`，执行条件更新，并在每次 `COMMIT` 尝试前用当前 wall clock 再检查一次同一 lease expiry。进入 guard band 时回滚并抛出 `AuthorityFenceError`；`COMMIT` busy 时只重试 commit，不重放 transaction body。
- `finalize()` 继续使用 authority 内部现有的 wall-clock 与 commit safety 检查，不为本修复增加外部时间参数。

服务层重采样用于 preclosing 和其他 service-level 时间决策，Authority 层重采样用于 hard-crash mutation 的 scheduler 延迟与 SQLite 等待；二者覆盖不同调用边界。`resolve_hard_crash()` 不依赖调用方先采样时间。本节不要求 lease renewer 探测、自动接管或新恢复流程。若 Authority 的新鲜时间使 fence 已不安全，既有 `AuthorityFenceError` 语义保持不变，当前调用不得写入。

## 6. 需求契约

| ID | 必须满足的行为 |
|---|---|
| `PLT-CFG-001` | 无论 `scaling.enabled` 取值如何，两个共享 pending-launch 时间字段都必须为正数。 |
| `PLT-CFG-002` | 无论 `scaling.enabled` 取值如何，TTL 必须大于或等于两倍 reconcile interval。 |
| `PLT-CFG-003` | disabled scaling 不要求仅由动态扩容消费的字段变为有效；不得新增字段、别名、clamping 或重复校验。 |
| `PLT-LCH-001` | 无效共享时间配置必须在任何 Initializer、Syncer 或 Learner qsub 前失败。 |
| `PLT-TIM-001` | tick 起点时间不得跨 pending reconciliation、scheduler 调用或 slot 传播到后续 deadline 决策。 |
| `PLT-TIM-002` | search budget 使用 search 开始前的新鲜 wall time，search 结果使用返回后的新鲜 wall time。 |
| `PLT-TIM-003` | known-job scheduler query 返回后的 transition 和 deadline 判断使用新鲜 wall time。 |
| `PLT-TIM-004` | scheduler 调用后的 replacement、capacity observation、cooldown 和新 request deadline 使用各自动作边界的新鲜时间。 |
| `PLT-ACT-001` | 只有 source 授权且 transition 前、transition 返回后两次新鲜时间均处于 before 的 `planned` request 才能开始 qsub；第二次越界时只执行“qsub 尚未发生”所允许的 source-specific 补偿，不进入 qsub。 |
| `PLT-ACT-002` | 在 writer fence 仍有效时，已经开始的 qsub 返回的 job ID 或 scheduler positive evidence 必须被持久化或应用，不得因调用期间越过 deadline 而丢弃；bootstrap 的不明确结果按 BLO 保留为无 ID `uncertain`。 |
| `PLT-ACT-003` | scheduler 调用返回后的 mutation 必须重新通过该接口适用的 pending CAS 或 terminal leader fence：pending 路径使用返回后的新鲜时间，terminal hard-crash 路径由 Authority 在写事务内自行采样。fence 失效时旧调用者不写入、不重试 qsub，合法调用者先重读 durable state。 |
| `PLT-TRM-001` | terminal pending reconciliation 或 scheduler query 返回后，服务层不得把调用前时间传入现有 fenced mutation；leader-fenced Authority mutation 还必须在取得写事务后及每次提交前用自身 wall clock 复核 lease，SQLite 等待不得使旧样本越过 lease 后仍提交。 |
| `PLT-BND-001` | 不新增 post-`K` 故障检测、接管、恢复、环境探针或 scheduler 状态。 |
| `PLT-TST-001` | 时间推进回归测试使用可控 fake clock 和 scheduler hook，不依赖 `sleep`。 |

这些 ID 必须原样进入 package 执行记录中的 `requirements.csv`，并分别记录本文件的源位置、实现位置、测试证据和最终状态。

## 7. 实现边界

### 7.1 允许调整的接口

实现可以移除以下私有方法之间的 tick-wide `now` 参数，改为在方法内部的动作边界读取 `self.wall_clock()`：

- `_reconcile_pending`
- `_safe_reconcile_slot`
- `_reconcile_slot`
- `_search_pending_request`
- `_reconcile_known_job`

也可以保留仅代表单次局部决策的显式 `now` 参数，例如把 search 返回后的 `resolved_at` 传给 `_resolve_request_search()`。参数名和 helper 拆分不是产品接口；不得以此为理由引入通用 clock facade 或额外状态层。

实现可以把 `SyncerAuthority.resolve_hard_crash()` 从绑定固定时间参数的单语句 autocommit 改为现有 `_transaction(..., commit_is_safe=...)` 模式，并删除不再需要的外部 `observed_at` 参数。该接口调整只服务于既有 leader fence 的真实提交时间，不增加状态或恢复角色。

### 7.2 必须保持的接口和语义

- `ScalingSection` 的字段名和 YAML 结构不变。
- pending launch 的状态集合和 revision/CAS 规则不变。
- `AuthorityBusyError`、`AuthorityConflictError`、`AuthorityFenceError` 的现有分类不变。
- `resolve_hard_crash()` 的 scheduler terminal evidence、stream、Learner identity、generation 和 leader owner/epoch 条件不变；只把 lease 时间检查移到事务内并增加提交前复核。
- disabled scaling 的 preclosing reconciliation 继续运行；Syncer 不为 `pbs_scheduler/planned` request 发起 qsub。Launcher 对 `bootstrap` request 的权限不受该开关影响。
- `allocation_local` request 继续由既有本地证据或人工流程拥有。
- scheduler positive evidence、complete absence 和 incomplete query 的既有证据强度不变。
- qsub 仍必须发生在 durable `submitting` 之后。

## 8. 测试设计

不得新建测试文件。只扩展现有 owner 文件；新增或修改的测试函数和 fake hook 必须包含英文 docstring 或英文原因注释。

### 8.1 `tests/test_config.py`

至少覆盖：

1. `scaling.enabled=false` 且 TTL 为零或负数时拒绝。
2. `scaling.enabled=false` 且 reconcile interval 为零或负数时拒绝。
3. disabled scaling 下，TTL 小于两倍 interval 时拒绝，正好等于两倍时通过。
4. disabled scaling 的有效最小配置继续通过，并且不要求只属于 dynamic scale-out 的可选提交字段。

### 8.2 `tests/tools/test_launch_independent_run.py`

构造 disabled scaling 的无效共享时间配置，记录所有 `_qsub` 调用。配置解析应抛出 `ValueError`，且 Initializer、Syncer 和 Learner 的 qsub 总数为零。

测试不得把“没有创建日志目录”作为契约，因为该副作用不属于本成员。

### 8.3 `tests/runtime/test_dynamic_capacity_service.py`

在现有 fake scheduler 上增加最小的可控回调，使测试能够在 submit、search、live query 或 historical query 期间推进 fake wall clock。至少覆盖：

1. 第一个 `pbs_scheduler` slot 的阻塞搜索把时钟推进到第二个 `pbs_scheduler/planned` request 的 elapsed 区间；第二个 request 必须清理且不调用 qsub。
2. `pbs_scheduler` complete absence 的 search 在 deadline 前开始、elapsed 后返回；结果必须是 `deadline_cleared`，不能回到 `planned`。
3. `pbs_scheduler` incomplete search 在 deadline 前开始、elapsed 后返回；结果必须进入 `manual_review`。
4. 前一次 scheduler 调用推进时间后，下一次 search budget 根据新的 search 开始时间计算。
5. 唯一 match 或已知 job 在 scheduler 调用期间越过 deadline；job identity 和 positive observation 仍被应用。
6. `pbs_scheduler` qsub 在 before 区间开始、返回 job ID 时已经越过 deadline；request 必须进入 `submitted` 并保存该 job ID。Launcher 的 bootstrap 路径在其 owner 测试中覆盖同一“已开始提交的 positive result 必须落库”规则。
7. pending reconciliation 或 stale-owner query 推进时间后，capacity `observed_at`、下一次 observation、cooldown 和新 request deadline 不得从 tick 起点派生。
8. 无 job ID 的 `bootstrap/planned`、`bootstrap/submitting` 和 `bootstrap/uncertain` 在 before、guard 与 elapsed 区间均不进入 Syncer search、deadline transition 或 qsub；其状态保持由 BLO 决定。
9. `pbs_scheduler` qsub 或 query 返回前，测试使 request revision/state CAS 失效；旧调用者不得覆盖新状态或重试 qsub，必须先重读 durable state。Terminal leader lease 过期由下一节单独覆盖。
10. `planned -> submitting` 的 Authority 调用内部推进 fake clock 到 guard 或 elapsed；返回后不得调用 qsub，并按 source 与第二次时间样本执行第 5.4 节规定的 `planned` 恢复或清理。

测试使用确定性 fake clock，不使用真实 `sleep` 或依赖运行速度的 timeout。

### 8.4 `tests/runtime/test_terminal_service.py`

至少覆盖：

1. preclosing pending reconciliation 推进 wall clock 后，`begin_draining()` 接收返回后的 `observed_at`，`drain_deadline` 从该时间派生。
2. draining 的 scheduler live/historical query 推进 wall clock 后，`resolve_hard_crash()` 的调用不携带 `observed_at`；Authority 在取得写事务后读取自己的 fake wall clock。
3. 两个 slot 连续查询时，后续 service-level 时间决策各自重新采样，且每个 hard-crash mutation 都由 Authority 在所属事务内取时，不能复用 tick 起点或前一个 slot 的样本。
4. Authority 的新鲜时间使现有 leader fence 不再安全时，保持并原样传播 `AuthorityFenceError`，且 mutation 没有写入。该测试只验证错误传播和无副作用；事务内的精确取时与 commit fence 由第 8.5 节验证，不建立 post-`K` lease-loss 检测、接管或恢复保证。

### 8.5 `tests/storage/test_state_machine.py`

为 `resolve_hard_crash()` 增加确定性事务级 fence 测试：

1. 在 `BEGIN IMMEDIATE` 后、条件更新前推进 Authority fake wall clock，使 lease 进入 guard band；事务必须回滚并抛出 `AuthorityFenceError`。
2. 在 body 完成后、第一次或后续 `COMMIT` 尝试前推进时间越过 guard band；事务必须回滚，slot 的 `terminal_resolution` 保持未设置。
3. 制造 retryable `COMMIT` busy 时，验证只重试同一事务的 commit；不得用更新过的时间重放 hard-crash transaction body。

这些测试验证已有 leader fence 在真实 SQLite 动作边界生效，不模拟或要求 lease renewer 故障、接管和 post-`K` 恢复。

## 9. 实施顺序与门禁

文档包的全局顺序由 `implementation-plan.md` 定义。本节规定 PLT 成员内部的顺序和门禁。

### Step 0：建立执行记录

- 记录 package Work ID、本文件的成员路径、worktree-only 或 committed 状态、契约所有权，以及 `paper_as_docs/scope.md` 的上位边界。
- 将第 6 节的全部 requirement ID 写入 `requirements.csv`。
- 使用 CodeGraph 确认受影响符号、调用路径和现有测试 owner。
- 记录本次不需要正式训练或多节点实验的影响判断。

### Step 1：修正配置边界

- 将两个共享时间字段的正值和比例校验移出 `scaling.enabled` 条件。
- 更新字段说明，明确 bootstrap、pending reconciliation 和 dynamic scaling 的共享消费关系。
- 扩展 config 和 independent launcher 测试。

**Gate 1：** `PLT-CFG-001`、`PLT-CFG-002`、`PLT-CFG-003` 和 `PLT-LCH-001` 的定向测试通过后，才进入 Step 2。

### Step 2：修正 DynamicCapacityService 时间生命周期

- 移除跨 slot、跨 scheduler 调用传播的 tick-wide 时间参数。
- 在 submit、search、known-job query、replacement、observation 和 scale-out 的动作边界采样时间。
- 保持既有 pending 状态机和 scheduler evidence 语义。
- 扩展 deterministic fake-clock 测试。

**Gate 2：** `PLT-TIM-001`、`PLT-TIM-002`、`PLT-TIM-003`、`PLT-TIM-004`、`PLT-ACT-001`、`PLT-ACT-002` 和 `PLT-ACT-003` 的定向测试通过后，才进入 Step 3。

### Step 3：修正 TerminalService 与 Authority 的 terminal 时间边界

- 在 pending reconciliation 和 scheduler query 返回后重采样。
- `begin_draining()` 保留现有 commit safety；`resolve_hard_crash()` 在写事务内和每次提交前复核当前 lease，不再依赖固定的外部时间跨 SQLite 等待。
- 不新增恢复或接管分支；扩展 terminal service 与 state-machine 的确定性测试。

**Gate 3：** `PLT-TRM-001` 和 `PLT-BND-001` 的定向测试通过后，才进入最终检查。

### Step 4：最终检查

- 在 Miyabi 的同一个已记录 interactive compute allocation 中执行受影响测试和 Ruff；不得在 login node 上运行这些检查。
- 只运行直接 owner 测试：`tests/test_config.py`、`tests/tools/test_launch_independent_run.py`、`tests/runtime/test_dynamic_capacity_service.py`、`tests/runtime/test_terminal_service.py` 和 `tests/storage/test_state_machine.py`。只有失败证据显示共享路径受更广影响时才扩大范围，并记录扩大原因。
- 对修改的 Python 文件执行项目既有静态检查，并执行 `git diff --check`。
- 使用 repository-wide search 验证未新增配置别名、状态、schema 或重复校验路径。

本成员不要求 candidate training、正式 PBS 训练提交、性能基准或多节点实验。若 workflow 为 Ruff 或 pytest 申请 interactive allocation，应按仓库规则记录该 allocation，但不得把它描述为产品实验。

## 10. 验收标准

只有同时满足以下条件，本成员才能在 package evidence 中标记为 `PASS`：

- 第 6 节全部 requirement ID 都有实现证据和测试证据，状态为 PASS。
- disabled scaling 下的无效共享时间配置稳定失败，合法边界配置通过。
- invalid config 的 launcher 测试证明 qsub 调用数为零。
- scheduler 阻塞跨越 deadline 的测试证明后续决策使用返回后的时间。
- 多 slot 测试证明时间样本不会跨 slot 复用。
- qsub 或 scheduler 已给出的 positive job evidence 不会因 deadline 越过而丢失。
- scheduler 返回时适用的 pending CAS 或 terminal leader fence 已失效的测试证明旧调用者不写入、不重提，并先重读 durable state。
- terminal 测试证明 scheduler 调用后不把调用前时间传入 fenced mutation；Authority 测试证明 hard-crash transaction 使用自身新鲜时间，且 SQLite 等待或 commit retry 不能越过 lease guard band 后提交；未新增 post-`K` 恢复流程。
- 配置结构、pending 状态集合、SQLite schema 和 `PBSScheduler` monotonic budget 机制均未改变。
- 受影响的 Ruff 和 pytest 检查在符合仓库要求的 interactive compute 环境中通过；任何未执行或失败的检查均在报告中明确记录。
- 最终 diff 只包含本 package 所需的代码、测试和同步说明，不夹带相邻清理。

本成员通过不等于 package 完成。完成审计与整体搬迁由 `implementation-plan.md` 和 `plans/workflow-v2.md` 统一执行，不得单独移动本文件。

## 11. 不采用的方案

### 11.1 在 bootstrap 和 reconciler 各自补运行时校验

不采用。它会制造多个真相来源，使相同配置在不同入口产生不同错误和副作用。resolved config 应是唯一校验边界。

### 11.2 Disabled 时忽略或修正无效时间值

不采用。bootstrap 和 preclosing 仍消费这些字段；忽略、clamp 或替换默认值会隐藏配置错误，并让持久化 deadline 与操作者输入不一致。

### 11.3 把共享时间字段迁移到新配置 section

不采用。本问题不要求新的产品概念。迁移会增加 YAML 变更、文档同步和兼容处理，但不改善时间安全性。

### 11.4 为一个 tick 缓存“统一当前时间”

不采用。统一样本只能让计算看起来一致，无法代表阻塞式 scheduler 调用返回后的真实动作时间。

### 11.5 修改 `PBSScheduler` 的 monotonic 预算

不采用。现有 monotonic deadline 已适合约束单次搜索的总耗时。本问题发生在调用方用旧 wall-clock 时间解释调用结果，而不是 scheduler 内部预算时钟。

### 11.6 增加 post-`K` lease 接管和自动恢复

不采用。该行为超出当前故障范围。服务层和 Authority 事务内的新鲜 wall-clock 时间只用于让现有 fence 在真实动作与提交边界生效，不扩展故障模型。

## 12. 开放问题

无。本文件已经作为 `README.md` 清单中的 PLT 契约成员纳入文档包；不得再把它单独登记为同一工作的 Spec。
