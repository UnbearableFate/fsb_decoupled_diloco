# Bootstrap Learner 单一提交所有权设计

**状态：** READY FOR WORKFLOW PREPARATION

**Package Work ID：** `fs-diloco-runtime-reliability`

**成员 ID：** `bootstrap-launch-ownership`

**文档包入口：** `README.md`

**实施入口：** `implementation-plan.md`，生命周期遵循 `plans/workflow-v2.md`

**契约所有权：** 本文件是文档包中 bootstrap request 提交者、source/state 权限、Launcher 顺序和 Learner registration 授权的权威成员。pending launch 的 fresh-time 与 deadline 三段判定由 `pending-launch-timing-safety-design.md` 拥有；两项许可必须同时成立。跨成员组合规则见 `README.md`。

## 1. 目标

本设计解决 bootstrap 阶段的 Learner 重复提交风险：Launcher 与已经启动的 Syncer 不得同时认为自己有权为同一个 bootstrap pending request 执行 `qsub`。

最终行为只有一套：

- Launcher 是 `source='bootstrap'` 请求的唯一提交者；
- Syncer 只有权为 `source='pbs_scheduler'` 的请求执行 `qsub`；
- Launcher 必须先把请求从 `planned` 原子推进到 `submitting`，再调用一次 `qsub`；
- 只有 `qsub` 明确返回规范化 job ID 后，Launcher 才能把 SQL 状态写成 `submitted`；
- 如果 Learner 先于 Launcher 的 SQL 结果提交启动，它必须等待该 job ID 被持久化，不能提前注册并清除 pending request；
- Syncer 可以在 job ID 已知后观察 bootstrap job，但不得接管、补交或重交它。

这里的“单一提交所有权”只约束谁可以产生新的 PBS job。它不阻止 Syncer 在 job ID 已知后查询既有 job、更新观察状态或处理明确的终态。

## 2. 适用范围

### 2.1 范围内

- `scaling.enabled=true` 和 `scaling.enabled=false` 两种配置下的 bootstrap 启动；
- Launcher 创建 bootstrap pending request、启动 Syncer、提交 Learner 和记录提交结果的顺序；
- Syncer 对 `bootstrap`、`pbs_scheduler`、`allocation_local` 三类 pending request 的权限边界；
- Learner 早于 Launcher 记录 `submitted` 时的等待和注册条件；
- pending request 的 source、state、revision、deadline 和 PBS job ID 一致性；
- 正常 Launcher 执行过程中，明确成功、明确拒绝和提交结果不确定三类 `qsub` 结果；
- 与上述行为直接对应的单元测试、集成测试和文档更新。

### 2.2 范围外

- Launcher 崩溃后的自动接管、自动恢复或自动重放；
- 对结果不确定的 `qsub` 自动重试；
- 多个 Launcher 协作提交同一次运行；
- 新的数据库状态、新的 source 值、新的配置项或旧数据库迁移；
- PBS 本身的高可用、计费、配额和调度策略；
- Learner、Syncer 训练期容错机制的重新设计；
- 与本项行为无直接关系的代码清理、重构和实验重跑。

## 3. 环境与故障边界

本设计沿用仓库的运行环境边界：共享文件系统与 SQLite 锁语义可用，Launcher 在正常启动路径中完成自己的控制流程；外部启动故障和 Launcher 中断由操作者诊断处理，不建立自动安全重放协议。

这个边界不允许放松正常路径中的状态顺序。即使不实现 Launcher 崩溃恢复，也必须保证：

- 一次 bootstrap 请求只有 Launcher 能发起 `qsub`；
- 不确定的提交结果不会被 Syncer 当作“尚未提交”而再次提交；
- 已经取得的 job ID 不会被自动清除并退回 `planned`；
- Learner 不会在提交结果落库前越过授权状态。

实现不得为仓库已假定成立的文件系统、SQLite 或 PBS 环境能力增加探测、兼容分支或降级路径。

## 4. 问题模型

一个 bootstrap slot 在 SQL 中先出现 pending request，然后由 Launcher 调用 `qsub` 创建 Learner job。与此同时，Syncer 启动后会扫描 pending request。当 `scaling.enabled=true` 时，Syncer 本来就具备为动态扩缩容请求提交 Learner 的能力。

如果 Syncer 仅依据 `state='planned'` 判断是否可以提交，它无法区分下面两种请求：

1. Launcher 已经创建、稍后将亲自提交的 bootstrap 请求；
2. Syncer 自己创建、需要由自己提交的动态扩容请求。

因此，`submitting` 状态本身不能表达提交者身份。若 Syncer 在 Launcher 提交前抢先把 bootstrap 请求推进到 `submitting` 并执行 `qsub`，Launcher 仍可能按原计划再执行一次 `qsub`。同一 stream 随后会出现两个 Learner job，但 SQL 只能可靠地保存其中一个结果。

另一个竞态发生在 `qsub` 已经返回 job ID、Launcher 尚未写入 `submitted` 的短窗口。PBS 可以在该窗口内启动 Learner。如果 Learner 允许从 `submitting` 直接注册，它会清除 pending request；Launcher 随后的 `submitting -> submitted` 条件更新便会失败。此时 PBS job 已经存在，但持久化状态没有按既定顺序完成。

本设计同时关闭这两个窗口。

## 5. 核心决策

### 5.1 使用现有 source 作为提交权限标识

不新增 `operator_id` 或 `submission_owner` 列。现有 `pending_launch_source` 已经在请求创建时稳定区分：

- `bootstrap`：由 Launcher 提交；
- `pbs_scheduler`：由 Syncer 提交；
- `allocation_local`：本地 allocation 路径，不执行 PBS `qsub`。

source 在 pending request 的整个生命周期内保持不变。它既说明请求来源，也定义谁可以创建对应的 PBS job。

该选择只适用于当前单 Launcher、无自动 Launcher 恢复的设计。将来若要求 Launcher 崩溃接管或多个 Launcher 协作，必须先扩展故障模型并重新设计 lease、fencing token 或提交幂等协议，不能把本设计中的 source 静默解释为可转移租约。

### 5.2 先保留全部 bootstrap slot，再启动 Syncer

Launcher 必须先为本次运行的全部 bootstrap stream 创建持久化的 `bootstrap/planned` 请求，确认全部创建成功后，才提交 Syncer。

这样，Syncer 第一次观察运行状态时已经能看到这些 slot 被 pending request 占用，不会把同一批 slot 当作空闲动态容量。其他未被 bootstrap 请求占用的 slot 仍可按正常扩缩容规则处理。

### 5.3 保留“先启动 Syncer，后提交 Learner”的外层顺序

完成全部 bootstrap slot 保留后，Launcher 仍然先提交 Syncer，再逐个提交 Learner。只有 Syncer 的 `qsub` 明确返回 job ID 后，Launcher 才开始提交任何 bootstrap Learner。

因此，Syncer 提交被明确拒绝或结果不确定时，本次启动不会产生 bootstrap Learner job。预先创建的 `bootstrap/planned` 请求保留给操作者诊断，不由 Syncer 接管。

### 5.4 SQL 状态必须包围外部提交

每个 bootstrap Learner 的正常顺序固定为：

1. SQL 已存在 `bootstrap/planned` 请求；
2. Launcher 以 source、request ID、revision 和 state 为条件，原子写成 `bootstrap/submitting`；
3. 上一步成功后，Launcher 对该请求调用一次 `qsub`；
4. `qsub` 明确返回可规范化的 job ID 后，Launcher 原子写成 `bootstrap/submitted`，并在同一事务中保存该 job ID；
5. 写入成功后，该请求才进入可注册状态。

`submitted` 的含义必须保持严格：SQL 已经持久化一个明确的 PBS job ID。不得先写 `submitted` 再调用 `qsub`，也不得在 job ID 缺失或格式不明时写 `submitted`。

### 5.5 提交前所有权与提交后观察权分离

对于没有已知 job ID 的 `bootstrap` 请求，Syncer 只能观察，不得改变 state、revision、deadline 或 job ID，也不得调用 scheduler search 来推断“完全不存在”后退回 `planned`。

当 `bootstrap` 请求已经保存 job ID 后，Syncer 可以使用该明确 ID 查询既有 job，并按现有已知-job规则更新 `submitted`、`started`、`uncertain`、`manual_review` 或清理终态。这个阶段只允许观察和收敛，永远不允许再执行 `qsub`。

### 5.6 qsub 结果采用保守分类

Launcher 只有在 `qsub` 返回成功、stdout 中存在唯一可解析结果，且该结果可以按项目规则规范化为非空 job ID 时，才能把结果分类为 `submitted`。

`rejected` 只表示 Launcher 能证明外部提交没有开始，例如命令在进入 `qsub` 进程前被本地参数校验拒绝，或操作系统明确报告进程未能创建。裸非零 return code、signal、timeout、stdout 缺失、输出格式异常、job ID 规范化失败、连接错误或无法确认进程边界的异常都不足以证明 PBS 没有创建 job，必须分类为 `uncertain`。实现不得根据 stderr 文本猜测 absence，也不得在 Launcher 中追加 scheduler-wide search。

任一 bootstrap Learner 提交未明确得到规范化 job ID，或提交后的最终状态 CAS 失败时，Launcher 必须停止本次剩余 bootstrap 提交流程。尚未处理的 request 保持原有 `bootstrap/planned`，不得为了追求部分容量继续调用后续 Learner `qsub`。这项 fail-closed 规则不撤销已经明确提交的 job；本次启动交给操作者核对和处理。

## 6. 必须成立的不变量

### BLO-INV-01：单一 qsub 权限

`pending_launch_source='bootstrap'` 时，只有 Launcher 可以调用 Learner `qsub`。`pending_launch_source='pbs_scheduler'` 时，只有 Syncer 可以调用 Learner `qsub`。

### BLO-INV-02：完整预留

Syncer 提交前，本次启动要求的所有 bootstrap stream 都必须已经拥有持久化的 `bootstrap/planned` 请求。任一请求创建失败时，不得提交 Syncer 或任何 Learner。

### BLO-INV-03：状态包围提交

Launcher 只能在 `planned -> submitting` 条件更新成功后调用一次 `qsub`；只能在取得明确 job ID 后执行 `submitting -> submitted`，并把状态和 job ID 放在同一事务中持久化。

### BLO-INV-04：未决结果不自动重放

`bootstrap/submitting` 或 `bootstrap/uncertain` 且 job ID 为空时，Syncer 不得提交、搜索后回退、清理或接管该请求。该状态要求人工诊断。

### BLO-INV-05：已知 job ID 单调保留

bootstrap 请求一旦保存 job ID，自动流程不得清空该 ID、返回 `planned` 或创建第二个 job。查询失败可以把状态记为 `uncertain`，但必须保留同一个 job ID。

### BLO-INV-06：Learner 不得抢先清除 pending

bootstrap Learner 只有在 pending request 已保存与自身 `PBS_JOBID` 完全匹配的 job ID，且 state 允许注册时，才能完成 registration 并清除 pending request。

### BLO-INV-07：比较并交换包含 source

所有会改变 pending request 的条件更新都必须校验预期 source、request ID、revision 和旧 state。仅校验 state 或 revision 不足以形成提交权限围栏。

## 7. 规范启动流程

### 7.1 Launcher 阶段 A：创建运行并保留 slot

1. Launcher 完成既有参数和配置校验。
2. Launcher 提交 blocking initializer，并取得明确 job ID。
3. initializer 完成后，Launcher 校验 final root。
4. Launcher 按确定性的 stream 顺序，为全部 bootstrap slot 创建 pending request：
   - source 为 `bootstrap`；
   - state 为 `planned`；
   - job ID 为空；
   - request ID 唯一；
   - deadline 使用当前 pending launch TTL 规则。
5. Launcher 逐项读回或使用事务结果确认创建成功。
6. 任一 slot 无法创建时，Launcher 停止启动，不提交 Syncer，也不提交 Learner。

允许逐项事务创建，不要求把全部 slot 放进一个大事务。外层门禁是：全部创建动作成功前不得进入阶段 B。

### 7.2 Launcher 阶段 B：提交 Syncer

1. Launcher 调用一次 Syncer `qsub`。
2. 只有明确取得规范化 job ID 才进入阶段 C。
3. 明确拒绝或结果不确定时，Launcher 报告失败并停止；此时 Learner `qsub` 次数必须为零。
4. 已创建的 bootstrap pending request 原样保留，供操作者诊断。

### 7.3 Launcher 阶段 C：逐个提交 Learner

对每个 bootstrap request，Launcher 执行：

1. 重新读取该 stream，确认仍是同一 `bootstrap/planned` 请求；
2. 使用 PLT 定义的新鲜时间确认当前仍处于 deadline `before` 区间；
3. 以 source、request ID、revision、旧 state 和 deadline 为条件，原子推进到 `submitting`；
4. 条件更新失败时停止，不调用该 Learner 的 `qsub`；
5. 更新成功后按 PLT 重新采样；仍处于 `before` 时调用一次 `qsub`，否则把确定未提交的 request 恢复为 `planned` 后停止；
6. 根据结果执行第 9.2 节中的对应转移；
7. 只有 `submitted + job ID` 的最终状态更新成功后才处理下一个 bootstrap request；结果为 `planned` 或 `uncertain`，或者最终状态更新发生冲突时，立即停止剩余 bootstrap 提交，不盲目重做 `qsub`。

第 2、3、5 步的时间样本、before/guard/elapsed 判定以及 qsub 返回后的时间失效规则由 `pending-launch-timing-safety-design.md` 定义。source 授权通过不能替代 fresh-time 门禁，fresh-time 门禁通过也不能授予错误 source 提交权。

Learner 可以按既有顺序逐个提交。本文不要求并行提交。

### 7.4 Learner 阶段：等待可注册状态

bootstrap Learner 启动后先读取自己的 stream、`FS_DILOCO_LAUNCH_REQUEST_ID` 和规范化 `PBS_JOBID`，再决定是否注册：

- request 已保存相同 job ID，且 state 为 `submitted`、`started` 或“带相同已知 ID 的 `uncertain`”时，可以尝试注册；
- state 为 `planned` 或 `submitting`，或者 `uncertain` 但 job ID 仍为空时，Learner 不得注册，只能按 `sync.scan_interval_seconds` 有界轮询；
- request ID、source 或已保存 job ID 与自身不匹配时，Learner 立即失败，不得修改 SQL；
- 到达 pending launch deadline 时仍不可注册，Learner 失败退出，不得清理或改写 pending request。

轮询只读取 SQLite，不查询 PBS，不调用 `qsub`，也不引入新配置。Authority 的 registration 条件更新必须重复校验同一组条件，防止“检查后状态变化”的竞态。

## 8. source/state 权限矩阵

| source / state | Launcher | Syncer | Learner |
|---|---|---|---|
| `bootstrap/planned` | 仅在 deadline `before` 区间推进为 `submitting` | 只观察；不得改状态或提交 | 等待 |
| `bootstrap/submitting`，无 job ID | 唯一 `qsub` 执行者；负责记录结果 | 只观察；不得搜索、回退、清理或提交 | 等待 |
| `bootstrap/uncertain`，无 job ID | 不自动重试 | 只观察；不得接管 | 等待至 deadline 后失败 |
| `bootstrap/submitted`，有 job ID | 不再提交 | 可按该 ID 查询和更新已知-job状态 | job ID 匹配时可注册 |
| `bootstrap/started`，有 job ID | 不再提交 | 可继续已知-job收敛 | job ID 匹配时可注册 |
| `bootstrap/uncertain`，有 job ID | 不再提交 | 可按同一 ID 重查；不得清空 ID 或重交 | job ID 匹配时可注册 |
| `bootstrap/manual_review` | 不自动处理 | 不自动提交或清理 | 不得注册 |
| `pbs_scheduler/planned` | 不处理 | 可按扩缩容规则推进并提交 | 不适用 |
| `pbs_scheduler/submitting` 或 `uncertain` | 不处理 | 保持现有动态请求查找与收敛规则 | 按现有动态注册规则处理 |
| `allocation_local/*` | 不执行 PBS Learner 提交 | 不执行 PBS Learner 提交 | 保持现有 allocation-local 规则 |

`scaling.enabled=false` 只关闭 Syncer 创建和提交 `pbs_scheduler` 请求的能力，不改变 Launcher 对 `bootstrap` 请求的提交权限。`scaling.enabled=true` 也不扩大 Syncer 对 `bootstrap` 请求的权限。

## 9. 持久化接口合同

### 9.1 pending 转移必须显式携带预期 source

Authority 层用于 pending request 条件更新的接口必须要求调用者提供 `expected_source`，或提供等价的 source 专用接口。SQL `WHERE` 条件至少包含：

```text
stream_id
pending_launch_source = expected_source
pending_launch_request_id = expected_request_id
pending_launch_revision = expected_revision
pending_launch_state = expected_state
```

Launcher 的 `planned -> submitting` 还必须使用 PLT 的新鲜时间原子校验 request 仍处于 deadline `before` 区间。guard 和 elapsed 都不得推进。任何条件不成立都返回冲突，不得在调用方“猜测成功”。

### 9.2 Launcher 结果写入

Launcher 只能从同一 `bootstrap/submitting` request 写入以下结果：

| qsub 结果 | SQL 结果 | 后续自动行为 |
|---|---|---|
| 明确成功并取得 job ID | `submitted`，同事务保存 job ID | Syncer 可观察既有 job；Learner 可在 ID 匹配时注册 |
| 本地证据明确证明 qsub 进程未启动，确定没有创建 job | `planned`，job ID 为空 | 停止剩余 bootstrap 提交；Syncer 不接管；人工处理 |
| 非零 return code、signal、timeout、输出/连接/进程边界异常，或其他无法证明 absence 的结果 | `uncertain`，job ID 为空 | 停止剩余 bootstrap 提交；不重试；Syncer 不接管；人工处理 |
| 成功返回但 job ID 无法规范化 | `uncertain`，job ID 为空 | 停止剩余 bootstrap 提交；按结果不确定处理 |

明确拒绝后保留 `planned` 只是对“确定没有 job”的事实记录，不表示 Syncer 获得提交权限。source 仍是 `bootstrap`。

### 9.3 bootstrap registration 门禁

Authority 的 registration 条件必须在同一 SQL 更新中保证：

```text
pending_launch_source = 'bootstrap'
pending_launch_state IN ('submitted', 'started', 'uncertain')
pending_pbs_job_id IS NOT NULL
pending_pbs_job_id = expected_pbs_job_id
```

Launcher 保存 qsub 结果时必须先使用项目现有 PBS job-ID normalization 规则得到规范值；Authority 只持久化规范值。Learner entrypoint 也必须在调用 Authority 前规范化原始 `PBS_JOBID`，把结果作为 `expected_pbs_job_id` 传入；缺失或无法规范化时立即失败且不修改 SQL。SQL 不调用自定义 `normalize()`，只对两个规范值执行精确相等比较。

其中 `uncertain` 只允许“已经保存相同 job ID”的情况。无 job ID 的 `uncertain` 不可注册。Authority 必须在同一条件更新中同时重复校验 source、允许的旧 state、request identity 和精确 job ID，不能依赖调用前只读检查。

动态扩缩容和 allocation-local 的 registration 合同保持现状，除非实现统一门禁时必须作同义调整。不得为了复用代码放宽 bootstrap 条件。

## 10. Syncer 合同

Syncer 每次扫描 pending request 时，必须先按 source 分派，再判断 state：

```text
bootstrap       -> never qsub
pbs_scheduler   -> qsub only through the existing scaling decision path
allocation_local -> never qsub
```

对于 `bootstrap`：

- job ID 为空时，记录稳定、可诊断的观察结果后结束本次处理；
- 不执行 scheduler-wide search 来证明 job 不存在；
- 不把 `submitting` 或 `uncertain` 自动写回 `planned`；
- 不清理超时请求；到 deadline 后只记录需要人工处理的诊断信息，不得自动改变 state；
- job ID 已知时，只按该 ID 查询，不创建新 job；
- 查询暂时失败时保留 job ID，并进入或保持 `uncertain`；
- 明确终态时，按现有已知-job清理规则处理。

bootstrap pending request 必须继续计入容量占用和未决工作。Syncer 不得因为自己不能提交它，就把相同 slot 视为可用于另一个动态请求。

## 11. 可观测性与错误信息

当 MON 定义的对应 actor debug 开关启用时，实现使用所属 monitor 记录以下诊断信息，不新增独立遥测系统；开关关闭时不为保留这些信息构造 monitor、写 actor event 或执行相关 I/O。Launcher 自身的启动结果和致命错误继续通过其现有命令结果返回，不受 actor debug 开关控制：

- actor：Launcher、Syncer 或 Learner；
- source、stream ID、request ID、revision 和 state；
- 已知时记录规范化 PBS job ID；
- 动作：reserve、begin submission、submission accepted、submission rejected、submission uncertain、wait registration、observe known job、manual review；
- 条件更新失败时记录预期值与实际读取值，但不自动重试外部提交。

不得记录密钥、完整环境变量或无关配置。等待日志应有节流，不能按每次数据库轮询无界刷屏。

## 12. 实施影响面

`implementation-plan.md` 应把以下文件视为预期实现范围，最终以代码检索确认实际依赖：

- `fs_diloco/tools/launch_independent_run.py`
  - 调整为“全部 bootstrap request -> Syncer -> 各 Learner”的阶段顺序；
  - 对 bootstrap 转移显式校验 source 和 deadline；
  - 保持一次提交和三类结果的持久化语义。
- `fs_diloco/runtime/services/dynamic_capacity.py`
  - source 优先分派；
  - 禁止对 bootstrap 无 ID 请求执行提交、查找后回退或接管；
  - 保留已知 bootstrap job 的观察和收敛。
- `fs_diloco/runtime/learner_entrypoint.py`
  - bootstrap registration 前增加有界等待；
  - 使用自身 PBS job ID、source 和 request 条件注册。
- `fs_diloco/storage/authority.py`
  - 把 source 纳入 pending CAS；
  - 原子执行 bootstrap 提交前 deadline 门禁；
  - 收紧 bootstrap registration 条件。
- 与上述生产模块对应的现有测试文件：
  - `tests/tools/test_launch_independent_run.py`
  - `tests/runtime/test_dynamic_capacity_service.py`
  - `tests/runtime/test_learner_entrypoint.py`
  - `tests/storage/test_authority_membership.py`
  - `tests/storage/test_launch_authorization.py`
  - 必要时更新 `tests/runtime/test_terminal_service.py`

本设计不要求修改数据库 DDL。若实施发现必须新增列、状态、配置或迁移，属于设计调整，必须先记录不可实现证据和调整理由，再更新本文件，不能在代码中自行扩展合同。

## 13. 成员内实施依赖

文档包的全局顺序由 `implementation-plan.md` 定义。本节只规定 BLO 工作内部不可颠倒的依赖。

### Step 1：建立 source 围栏

先修改 Authority 层和对应 storage 测试，使 pending CAS 能验证 expected source，并使 bootstrap registration 只能消费已经保存且匹配的 job ID。

这一阶段不得先改变 Launcher 的实际 `qsub` 顺序，否则上层可能依赖尚未建立的数据库门禁。

### Step 2：收紧 Syncer 权限

修改 DynamicCapacityService，使 `submit_learner()` 只可能从 `pbs_scheduler` 请求路径到达。为 bootstrap 的无 ID 与有 ID 两类路径建立确定性测试。

### Step 3：实现 Learner 等待

在 Learner entrypoint 中加入有界只读等待，并验证：

- 早启动时不清除 `submitting`；
- Launcher 写入匹配 job ID 后可以注册；
- job ID 或 request 不匹配时不修改 SQL；
- deadline 到达后失败退出。

### Step 4：重排 Launcher 阶段

最后把 Launcher 调整为：

```text
initializer qsub
  -> reserve all bootstrap requests
  -> Syncer qsub with clear job ID
  -> for each Learner: planned -> submitting -> qsub -> persist result
```

并验证任一前置步骤失败时的 Learner `qsub` 调用次数。

### Step 5：跨组件竞态验证

使用 barrier、event 或可控 fake 构造确定性交错，不使用任意 `sleep`：

1. Launcher 写入 `submitting` 后暂停；
2. Syncer 扫描同一 bootstrap request；
3. 证明 Syncer 没有调用 `qsub` 且没有改变 request；
4. Launcher 取得 job ID、在写 `submitted` 前暂停；
5. Learner 尝试注册并进入等待；
6. Launcher 写入 `submitted + job ID`；
7. Learner 完成注册；
8. 证明整个过程只有一个 Learner job ID 和一次 Learner `qsub`。

## 14. 验收要求

### BLO-001：完整预留早于 Syncer

给定 N 个 bootstrap stream，Launcher 必须先成功创建 N 个 `bootstrap/planned` request，再调用 Syncer `qsub`。第 k 个创建失败时，Syncer 和 Learner 的 `qsub` 次数都为零。

### BLO-002：Syncer 启动失败隔离 Learner 提交

Syncer `qsub` 明确拒绝、结果不确定或未返回规范化 job ID 时，Launcher 不得调用任何 Learner `qsub`；已创建的 bootstrap request 保留。

### BLO-003：Launcher 状态顺序

每个 bootstrap Learner 都必须观察到 `planned -> submitting -> qsub -> submitted(job ID)`。`planned -> submitting` 冲突或新鲜时间不在 deadline `before` 区间时，Learner `qsub` 次数为零。

### BLO-004：只有明确 job ID 才是 submitted

SQL 中任何 `bootstrap/submitted` 和 `bootstrap/started` request 都必须有规范化 job ID。只有 `qsub` 成功、输出唯一且 job ID 可规范化时才能写 `submitted`。裸非零 return code、signal、timeout、输出/连接/进程边界异常或规范化失败均按 `uncertain` 处理；只有能证明 qsub 进程未启动的本地失败才能恢复为 `planned`。

### BLO-005：Syncer 不提交 bootstrap

在 `scaling.enabled=true` 下，Syncer 扫描 `bootstrap/planned`、无 ID 的 `bootstrap/submitting` 和无 ID 的 `bootstrap/uncertain` 时，scheduler `submit_learner()` 调用次数均为零，request 内容保持不变。

### BLO-006：动态扩容能力不回归

在 `scaling.enabled=true` 且满足既有容量、deadline、guard 和 observation 条件时，`pbs_scheduler/planned` 仍可由 Syncer 推进并提交。在 `scaling.enabled=false` 时，该路径仍不得提交。

### BLO-007：早启动 Learner 等待结果落库

Learner 在自身 bootstrap request 为 `submitting` 且 job ID 为空时不得注册或清除 pending。Launcher 提交 `submitted + matching job ID` 后，Learner 才可注册。

### BLO-008：身份不匹配时无副作用

Learner 的 PBS job ID、request ID 或 source 与 SQL 不匹配时，registration 必须失败，active owner 和 pending request 均不改变。

### BLO-009：已知 bootstrap job 不会重交

对于 `submitted`、`started` 或带 job ID 的 `uncertain` bootstrap request，Syncer 可以查询该 ID，但不得清空 ID、退回 `planned` 或调用 `qsub`。

### BLO-010：不确定提交不自动重试

Launcher 将结果记为无 ID 的 `bootstrap/uncertain` 后，后续任意次数 Syncer tick 都不得产生 Learner `qsub`。请求只能由操作者处理或按既有人工审查流程收敛。

### BLO-011：无需新持久化结构

实现必须复用现有 `pending_launch_source`、state、revision、deadline 和 job ID 字段，不新增 owner/operator 列、状态别名、兼容路径或配置开关。

### BLO-012：首个未明确成功的提交停止后续 qsub

Launcher 只有在当前 bootstrap request 已成功写入 `submitted + normalized job ID` 后才处理下一个 request。当前结果为明确未提交、`uncertain` 或最终状态 CAS 冲突时，后续 bootstrap request 保持 `planned`，剩余 Learner `qsub` 调用次数必须为零；已经明确提交的 job 不撤销、不重交。

## 15. 验证要求

### 15.1 静态验证

- Markdown 结构和内部链接可解析；
- 实施完成后仓库检索确认所有 Syncer Learner `qsub` 调用都受 `source='pbs_scheduler'` 约束；
- 实施完成后仓库检索确认 bootstrap registration 不再接受无 job ID 的 `submitting`；
- schema 仍只使用现有 source/state 集合；
- 未引入旧行为兼容分支、operator ID 或新的配置项。

### 15.2 自动化验证

按照仓库规则，在 Miyabi interactive compute node 上运行最小相关测试集。初始测试所有者为第 12 节列出的文件；仅当失败证据表明共享行为受影响时扩大范围。

测试必须覆盖：

- Launcher 阶段顺序与失败门禁；
- Syncer source 权限矩阵；
- 三类 `qsub` 结果；
- `qsub` 结果的保守分类，包括裸非零 return code 不得直接证明 absence；
- 第一个非成功结果或最终 CAS 冲突后，剩余 bootstrap `qsub` 调用次数为零；
- Learner 早启动等待与 deadline；
- source/request/revision/state/job ID 的 CAS 冲突；
- 第 13 节 Step 5 的确定性交错。

### 15.3 运行实验

本项改变启动控制面，不改变训练算法、模型、数据、优化器或 artifact 格式。完成针对性自动化验证后，不默认重跑正式训练实验。只有测试或实现证据表明实际 PBS 启动行为无法由确定性测试覆盖时，才增加一个最小 bootstrap smoke scenario，并记录扩大验证范围的理由。

## 16. 被拒绝的方案

### 16.1 新增 operator ID 列

不采用。当前只有一个 Launcher，已有 source 能稳定表达提交权限。新增 operator ID 会引入 schema、写入时机、过期、接管和迁移问题，却不能单独解决 `qsub` 结果不确定时的幂等性。

### 16.2 Syncer 看到 bootstrap `planned` 后接管

不采用。`planned` 只表示外部提交尚未开始，不表示 Launcher 放弃所有权。自动接管会重新打开两个 actor 同时提交的窗口。

### 16.3 先写 `submitted`，再执行 `qsub`

不采用。此顺序会让 SQL 声称一个尚不存在且没有 job ID 的提交已经完成，并允许 Learner 或 Syncer 基于虚假状态继续推进。

### 16.4 qsub 返回不确定时自动重试

不采用。第一次调用可能已经创建 job；没有 PBS 端幂等键和可证明的查询结果时，第二次调用可能产生重复 job。

### 16.5 Learner 继续从 `submitting` 直接注册

不采用。它会在 Launcher 写入明确 job ID 前清除 pending request，使提交结果无法按既定状态机落库。

### 16.6 先提交所有 Learner，再启动 Syncer

不采用。该顺序会在 Syncer 启动失败时留下无人协调的 Learner，并破坏“Syncer 没有明确启动成功时不产生 Learner job”的故障边界。

## 17. 完成条件

只有同时满足以下条件，本成员才能在 package evidence 中标记为 `PASS`：

1. BLO-001 至 BLO-012 以及 BLO-INV-01 至 BLO-INV-07 都有实现证据和验证证据；
2. Launcher、Syncer、Learner 和 Authority 的行为与 source/state 权限矩阵一致；
3. 确定性交错证明一个 bootstrap request 只产生一次 Learner `qsub`；
4. 相关最小测试集通过，或失败被明确归因为与本项无关的环境问题并留有证据；
5. 未引入新 schema、迁移、配置、兼容层或自动 Launcher 恢复协议；
6. 文档、测试和实现中的术语统一使用 `bootstrap`、`pbs_scheduler`、`allocation_local`、`planned`、`submitting`、`submitted`、`uncertain` 和 `manual_review`；
7. 没有把文档审查、静态检查或模拟测试表述为真实 PBS 提交验证；
8. 所有未完成项、环境限制和剩余风险都在 workflow 证据记录中明确列出。

本成员通过不等于 package 完成。只有 `implementation-plan.md` 的最终 gate 和 `plans/workflow-v2.md` 的搬迁、审计与 finalization 要求全部满足，整个 Work ID 才能完成。
