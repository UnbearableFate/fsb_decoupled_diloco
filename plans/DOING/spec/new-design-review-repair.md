# Spec：New Design Review Repair

Status: READY

Work ID: `new-design-review-repair`

Starting HEAD: `56212d6a61c03bd16236af94c014380ba8c6287a`

## 1. 目标

修复本 Spec 列出的实现问题，使 `fs_diloco` 和 Experiment 05 满足 `plans/DONE/new-design/` 的既有设计意图，并按 `plans/workflow-v2.md` 建立可审计的实现、验证、候选和选择性正式实验记录。

本 Spec 采用当前设计，不增加兼容层、旧格式 fallback、额外协议状态或新的权威数据源。修复完成后，四表 DDL、三状态 Learner、normal Syncer merge、terminal 状态机、七个 Experiment 05 场景和产品阈值保持不变。

## 2. 输入边界与契约所有权

### 2.1 实现输入

本文件是一个单文件 Spec，也是本任务的 authoritative implementation input。执行时使用：

- Spec：`plans/DOING/spec/new-design-review-repair.md`
- 工作流：`plans/workflow-v2.md`
- Work ID：`new-design-review-repair`

执行人员必须按 `plans/workflow-v2.md` 初始化独立任务分支和 `reports/DOING/new-design-review-repair/`。不得建立第二份实施 Spec。

### 2.2 继承的设计契约

以下文件继续拥有原设计契约。本 Spec 只补充修复后的精确行为和验收要求：

- `plans/DONE/new-design/01-learner.md`
- `plans/DONE/new-design/02-syncer.md`
- `plans/DONE/new-design/03-1-authority-schema.md`
- `plans/DONE/new-design/03-2-authority-migration.md`
- `plans/DONE/new-design/03-3-authority-ddl.md`
- `plans/DONE/new-design/03-4-fault-recovery-scenarios.md`
- `plans/DONE/new-design/04-implementation-plan.md`
- `do_experiments/full_protocol/experiment05/README.md`
- `do_experiments/full_protocol/experiment05/RUNBOOK.md`

若实施证据表明本 Spec 与继承契约无法同时满足，执行人员必须先走 `plans/workflow-v2.md` 第 6 节的设计调整流程。不得先改代码，再补写设计理由。

## 3. 范围

### 3.1 包含范围

- fresh leader 接管准备、current checkpoint 验证和关闭入口。
- normal merge 的稳定错误与可重试资源错误分类。
- preclosing 的既有 pending launch 协调、capacity tick 和 PBS request search 的有界失败行为。
- outer optimizer sidecar 的精确 tensor 契约和发布前有限性检查。
- genesis `.outer` 引用、fenced Learner 临时文件清理和 declaration unknown-result 恢复。
- Experiment 05 的配置单一事实源、启动时序证据、pre-quorum 时间、故障注入诊断限制和离线 validator 自检。
- 直接受影响的现有测试、文档、工作流记录、候选预检和选择性正式场景。

### 3.2 明确排除

- 不修改 `fs_diloco/storage/schema.sql`，不增加表、列、索引或迁移逻辑。
- 不修改 Experiment 05 的七个场景集合、顺序定义、拓扑、quorum 语义、loss 阈值 `3.15` 或 time 阈值 `1200.0` 秒。
- 不增加内容摘要、artifact identity metadata、checkpoint 兼容格式或旧协议读取路径。
- 不执行本任务范围外的机会性重构：相对路径校验合并、stat helper 合并、finalized metrics helper 合并、未触及文件的 dead-code 清理。
- 不为未发生行为变更的 Learner 主循环补齐整套覆盖；本任务只增加直接保护修复契约的测试。
- 不修改 `website/`、baseline、Experiment 04 或与本任务无关的配置。
- `validate.py` 中固定的 Miyabi data cache 路径属于当前部署契约。本任务不把它改为可移植配置。
- 不在 `submit.sh` 增加依赖可变 evidence 目录的场景顺序锁。场景顺序由本 Spec 和 workflow execution records 强制。

## 4. 修复决策

| 问题 | 决策 | 修复要求 |
| --- | --- | --- |
| `G>=K` 接管绕过 stale-epoch cleanup | 按继承契约处理，不将影响窄化为磁盘泄漏 | `RPR-LDR-001`、`RPR-LDR-002` |
| disabled scaling 时 preclosing 无 pending reconciler | 修复 | `RPR-PND-001`、`RPR-PND-002` |
| genesis `.outer` 不在 offline retain set | 修复 | `RPR-ART-001` |
| runtime outer-state loader 允许缺失或非有限状态 | 复用 initializer 已有 exact header 契约 | `RPR-OUT-001`、`RPR-OUT-002` |
| Experiment 05 schedule check 不能证明分批时序 | 增加有上界且考虑配置 clock-skew 的证据 | `RPR-EXP-002` |
| 一次 transient merge/publication failure 直接终止运行 | 只重试明确的资源或未引用输出 I/O 错误 | `RPR-MRG-001` |
| capacity chore 的 transient Authority contention 退出 leader | 修复，但不捕获 storage corruption、编程错误或 fence loss | `RPR-CAP-001` |
| request search 最坏阻塞多个 subprocess timeout | 修复 | `RPR-SCH-001` |
| declaration recovery 比较本次 timestamp | 修复 | `RPR-LRN-001` |
| fenced Learner cleanup 忽略 create-only 临时文件 | 只匹配当前 writer 的 `.create-only` 命名，不扩展通用 glob | `RPR-ART-002` |
| active leader 时 operator close 输出 traceback | 修复 | `RPR-LDR-003` |
| evidence hardcode target/quorum | 修复 | `RPR-EXP-001` |
| SIGKILL 可能落在 CAS 与 telemetry 之间 | 作为已知 harness limitation；保持 fail-closed，不放宽 formal evidence | `RPR-EXP-004` |
| `29.0` 重复 batch-delay 契约 | 修复 | `RPR-EXP-003` |
| submit entry 不强制七场景顺序 | 不增加脚本状态；workflow 已拥有顺序和选择性 rerun 规则 | `RPR-EXP-005` |
| validator 固定绝对 cache 路径 | 保持当前 Miyabi 部署边界，不改实现 | 非目标 |
| helper 合并、dead weight、完整 LearnerLoop 覆盖 | 延后；缺少本修复所需的直接行为收益 | 非目标 |

## 5. 必须保持的系统不变量

1. SQLite 仍只有 `global_model`、`learner_contributions`、`run_state` 和 `learner_slots` 四张表，以及当前设计规定的唯一索引。
2. `global_model.weight_relative_path` 仍是 current global weights 的唯一 SQL pointer；outer sidecar 只由该路径加 `.outer` 派生。
3. 文件发布先于 SQL pointer commit。文件 I/O、tensor 计算、scheduler 查询和 sleep 不得进入 SQLite transaction。
4. 新 leader 的业务写入仍受 owner、epoch、lease、phase 和 current version fence 保护。
5. `K-1 -> K` 继续使用 normal quorum、Grace、candidate freeze、`T_i^2/S_i`、outer optimizer、双文件发布和 global CAS。Terminal 不获得 merge 或 global publication 能力。
6. 已引用 artifact 的稳定结构错误必须进入 `run_state.error`。不得跳过 candidate、清零 optimizer state、回退旧 checkpoint 或自动删除业务行。
7. `scaling.enabled=false` 只禁止创建新的动态容量。该开关不得取消既有 pending request 的关闭期所有权。
8. Experiment 05 的正式 time 和 loss 仍只从 finalized `run_state` 读取。Harness 不重算正式指标。

## 6. 功能要求

### 6.1 Leader 接管和关闭

#### RPR-LDR-001：统一 fresh-epoch 准备顺序

每次取得新的 leader epoch 后，只要 `run_state.phase` 属于 `open`、`preclosing` 或 `draining`，入口必须在本 epoch 的第一笔 fenced 业务写入前执行一次共同的接管准备：

1. fresh read current global、phase、owner、epoch 和 lease。
2. 物化 current weights 和派生 `.outer` 的保护集合。
3. 扫描每个 `e<E`，删除保护集合之外的 global/outer attempt。
4. `G>K` 时进入受控 `error`；`G<=K` 时完成当前 checkpoint 验证或对应 normal load。
5. 按 `G<K` 或 `G==K` 分派。

`G==K` 不得在步骤 2 至 4 之前返回。`G>K` 必须先执行 stale-epoch cleanup，再以稳定原因进入 `error`。lease renewer 可以在准备期间运行。删除失败只记录诊断并留给下一边界重试。

实现必须让生产 Syncer 和 operator takeover 复用同一准备逻辑。不得各自维护一份 phase/version 分支。

#### RPR-LDR-002：关闭前验证 current checkpoint 对

在 `G==K` 且 phase 仍可发生协议 mutation 时，新 leader 必须在 `begin_preclosing`、pending reconciliation、participant resolution 或 finalization 之前验证：

- current weights 路径存在、不可写、是普通文件并符合当前 parameter index；
- 派生 `.outer` 路径满足 `RPR-OUT-001`；
- 两个文件中的浮点 tensor 均为有限值；
- outer `step` 等于 current global version。

读取使用现有 `leader.learner_recovery_wait_seconds` 和 `sync.scan_interval_seconds` 执行有界重开。稳定失败由当前有效 leader 按 AUTH-017 进入 `error`。不得开始或继续 terminal mutation，也不得报告 finalized。

`G<K` 的已有 committed-state load 同时满足本要求，不得重复加载。`phase='finalized'` 或 `phase='error'` 的只读启动不重新取得 leader，也不执行该检查。

#### RPR-LDR-003：operator close 的两种结果

`request_terminal_close` 只允许以下结果：

- 没有有效 leader 且工具取得 fresh epoch：执行 `RPR-LDR-001` 和 `RPR-LDR-002`，再执行既有 horizon-gated close transaction。
- 已有健康 leader 且 candidate wait 到期：不 mutation，不输出 traceback；读取并输出当前 `{run_id, phase, terminal_generation, close_reason}`。

`G<K`、`G>K`、`error` 和不支持 phase 的既有失败语义保持明确。工具不得增加旁路关闭权限。

### 6.2 Pending launch、capacity 和 scheduler

#### RPR-PND-001：reconciler 生命周期不依赖 scaling 开关

`syncer_entrypoint` 必须为每个正常取得 fence 的 Syncer 构造 `CapacityAuthority`、`LaunchAuthority` 和一个既有-request reconciler。`TerminalService.pending_launch_service` 在生产 composition 中不再允许为 `None`。

`scaling.enabled` 只控制 `phase='open'` 时的 replacement 和 scale-out request 创建。`phase='preclosing'` 时，服务必须先处理已存在的非 `allocation_local` request，再判断是否可以进入 `draining`。

#### RPR-PND-002：disabled-scaling 的 preclosing 行为

当 `scaling.enabled=false` 时：

- 不创建 dynamic request，不为 `planned` request 发起新的 qsub。
- `submitting`、`uncertain`、`submitted` 和 `started` 继续使用 request ID、live 和 historical scheduler 证据协调。
- `planned` 表示 qsub 前的 durable state，或 scheduler 已完整证明 absence 后的状态；在 deadline 前保持既有 request，在 deadline 后清空。qsub 必须仍然只发生在 durable `submitting` 之后。
- query 不完整时保持或进入 `uncertain`；deadline 到达且仍不能证明外部状态时进入 `manual_review`。
- `allocation_local` request 仍由 allocation-local process evidence 或人工处理拥有；central reconciler 不伪造其结果，并继续让它阻止 draining。

本修复不得把 launcher CLI 的 learner submission 参数复制到新的持久状态，也不得在 disabled scaling 下使用 `str(None)` 作为 walltime。

#### RPR-CAP-001：一次 retryable capacity contention 不退出 leader

`DynamicCapacityService.tick()` 遇到 `AuthorityBusyError` 时，必须返回可诊断 action 并把工作延后到下一次 tick。相同行为同时适用于 normal outer loop 和 terminal preclosing。

`AuthorityFenceError` 仍表示当前 leader 失效，调用方必须停止该 leader。`AuthorityStorageError`、输入 `ValueError` 和未分类异常不得作为普通 contention 吞掉；它们继续走现有稳定错误或失败诊断路径。

#### RPR-SCH-001：request search 使用一个共享绝对预算

`PBSScheduler.search_launch_request()` 必须让 live listing、historical listing 和每个 `qstat -f` 共享同一个 monotonic 截止时间。调用方传入的预算不得超过：

```text
min(scaling.scheduler_reconcile_interval_seconds,
    max(0, pending_launch_deadline - observed_wall_time))
```

每个 subprocess timeout 必须缩短到剩余预算。预算耗尽、任一 view 未完整列出、超过 `request_scan_limit` 或任一 job 无法读取时，结果必须为 `complete=False`。不完整搜索不得形成“没有 job”的证据。

本修复复用现有 interval 和 pending deadline，不增加新配置字段。

### 6.3 Merge 和 outer optimizer

#### RPR-MRG-001：区分稳定 merge 错误与可重试资源错误

normal merge 必须产生明确的稳定或 retryable 结果：

- candidate 数量、identity、snapshot、权重、payload、outer-state 契约或非有限 tensor 错误属于稳定错误。Referenced payload 已经完成自身有界重读后，当前 leader 进入 `error`，不得换 candidate。
- 未引用 output 的文件发布 `OSError` 和 `torch.OutOfMemoryError` 属于 retryable 资源错误。调用方使用 `leader.learner_recovery_wait_seconds` 建立一个 bounded recovery window。
- 每次 retry 前必须重新检查 renewer、phase、current base version 和 leader fence。仍有效时，对同一个 frozen candidate set 重新计算或重新发布，并使用新的 attempt UUID。不得重跑 Grace、改变 candidate 或持久化 retry state。
- recovery window 到期后，当前 leader 以包含原始错误类别和阶段的稳定资源原因进入 `error`。
- global CAS 的 unknown-result 继续只由 Authority business-row reread 处理。不得因不确定 commit 结果启动新的 merge attempt。

只重试上述明确错误。普通 `ValueError`、未分类 `RuntimeError`、Authority storage error 和 programmer error 不得被无限重试或伪装成资源抖动。

#### RPR-OUT-001：outer sidecar 使用精确 runtime 契约

outer-state loader 必须在转换 device/dtype 前验证原始 tensor：

- `sgd`、`momentum`、`nesterov` 的 key 集精确为 `{"step", "momentum"}`。
- `adamw` 的 key 集精确为 `{"step", "exp_avg", "exp_avg_sq"}`。
- `step` 是 shape `[]` 的 `int64`，值非负，并等于调用方提供的 expected global version。
- 每个 moment 是一维 tensor，元素数等于 parameter index 的 `total_numel`，dtype 属于 `float32` 或 `bfloat16`，并且全部有限。
- 同一 sidecar 的所有 moment 使用同一 floating dtype。

`load_outer_state` 的 canonical interface 必须接收 outer optimizer config、expected vector length 和 expected global version。Syncer committed-state load 和 Learner `predict_post_publish_global` 必须复用该接口。

删除 `outer_optimizer_step` 中对缺失 `momentum`、`exp_avg` 和 `exp_avg_sq` 的自动零初始化。初始化只允许由 `init_outer_state()` 执行。

#### RPR-OUT-002：发布前拒绝无效输出

在创建 global attempt 文件前，必须验证：

- `next_theta` 的长度、supported dtype 和有限性；
- `next_outer` 满足 `RPR-OUT-001` 的 key、step、shape、dtype 和有限性，其中 expected version 为 `G+1`。

验证失败时不得创建 weights 或 `.outer` 最终路径，不得执行 global CAS。

### 6.4 Artifact 和 Authority 恢复

#### RPR-ART-001：genesis sidecar 始终属于 current 引用集合

`clean_run._retained_paths()` 和 `analysis._referenced_artifacts()` 必须无条件把 current weights 及其派生 `.outer` 加入引用集合。不得保留 `globals/genesis/` 特判。

当 current global 为 genesis 时：

- offline cleanup 保留 weights 和 `.outer`；
- analysis 同时列出并验证两个文件；
- 任一文件缺失或不是普通文件时，工具拒绝继续。

#### RPR-ART-002：fenced Learner cleanup 处理 writer 临时文件

在旧 Learner 已被 durable fence 且 scheduler 已证明进程终止后，`cleanup_fenced_learner_updates()` 除 `.safetensors` attempt 外，还必须删除该 identity namespace 中由 `publish_create_only_bytes()` 生成的普通 `.create-only` 临时文件。

清理仍使用 `dir_fd`、`O_NOFOLLOW`、lstat/stat regular-file 检查和引用集合。不得跟随 symlink，不得扫描 current Learner，不得把任意未知后缀纳入删除范围。

#### RPR-LRN-001：declaration unknown-result 采用数据库首次时间

`declare_inner_cycle()` 的 unknown-result recovery 在以下条件成立时，把已有 declaration 视为本次动作已提交：

- primary key 与 `base_global_version`、`learner_id` 相同；
- `payload_relative_path IS NULL`；
- `inner_cycle_declared_at IS NOT NULL`；
- current slot 仍属于同一 Learner；
- `resume_cursor` 和 `completed_local_optimizer_steps` 已达到或超过本次请求值。

恢复结果必须返回数据库中既有的首次 declaration 时间，不要求它等于本次调用采样的 `declared_at`，也不得覆盖该时间。

### 6.5 Experiment 05 evidence

#### RPR-EXP-001：resolved runtime config 是 acceptance 参数的唯一来源

`build_evidence()` 的 target version、`quorum_min` 和 `quorum_max` 必须来自 final run 的 production-loaded resolved config。`SCENARIOS` 只定义场景拓扑和故障计划，不复制 resolved quorum。

Evidence 输出中的 `configuration`、product gate 的 expected version 和 commit audit 必须使用同一组 runtime facts。`scenario_config_matches_final_root` 继续独立验证 materialized config 与 final root 一致。

#### RPR-EXP-002：启动证据必须证明实际批次窗口

在 `scenarios.py` 定义唯一常量：

```text
SCHEDULE_LATE_TOLERANCE_SECONDS = 5.0
```

Evidence 对每个 bootstrap Learner 检查：

```text
origin + configured_delay - max_clock_skew_seconds
<= started_at
<= origin + configured_delay
   + SCHEDULE_LATE_TOLERANCE_SECONDS
   + max_clock_skew_seconds
```

Evidence 还必须检查：

- `normal` 和 simultaneous 场景的 bootstrap start dispersion 不超过 `2 * (tolerance + skew)`。
- staggered 场景的前一批 `max(started_at)` 小于后一批 `min(started_at)`。
- 相邻批的实际间隔不小于 `BATCH_DELAY_SECONDS - 2 * (tolerance + skew)`。
- `stagger_3_3_2` 的 pre-quorum observation 发生时，rank 0 至 2 已启动，rank 3 至 7 尚未启动，并且 `global_version == 0`。

这些时间只用于场景有效性，不改变 `training_time_seconds` 的正式来源和产品阈值。

#### RPR-EXP-003：pre-quorum 时间只由 batch 常量派生

在 `scenarios.py` 定义：

```text
PRE_QUORUM_MARGIN_SECONDS = 1.0
```

`rank_wrapper` 使用 `origin + BATCH_DELAY_SECONDS - PRE_QUORUM_MARGIN_SECONDS`，不得保留 `29.0` literal。Validator 必须检查 margin 为正且小于 batch delay。

#### RPR-EXP-004：保留 telemetry 完整性 fail-closed 语义

本任务不放宽 `one_commit_event_per_global_version`。`RUNBOOK.md` 必须说明：强制终止 Syncer 可能发生在 global CAS 成功与 `normal_global_committed` telemetry fsync 之间；出现缺失或尾部不完整事件时，该运行必须分类为 `harness-failure`，不得进入正式 summary，必须保留证据并按 workflow 记录后重跑受影响场景。

不得用 `global_model.version==K` 伪造缺失版本的 selected quorum，也不得从 contribution 重新计算诊断事件。

#### RPR-EXP-005：选择性 rerun 保持相对顺序

正式修复验证只要求 `stagger_3_3_2` 和 `syncer_failureous`。执行顺序固定为：

1. `stagger_3_3_2`
2. `syncer_failureous`

未重跑场景只能按 workflow 的 impact analysis 和 prior-evidence reuse 规则继续使用。不得仅因 candidate identity 改变而重跑全部七个场景。若较早的必需场景无效或失败，不得先提交较后的必需场景。

## 7. 测试与文档要求

### RPR-TST-001：只扩展现有测试所有者

不得新增测试文件。按实际改动扩展以下现有 owner：

- `tests/runtime/test_syncer_fault_boundary.py`
- `tests/runtime/test_syncer_composition.py`
- `tests/runtime/test_syncer_startup.py`
- `tests/runtime/test_terminal_service.py`
- `tests/runtime/test_dynamic_capacity_service.py`
- `tests/runtime/test_pbs_scheduler.py`
- `tests/test_merge.py`
- `tests/test_tensor_codec.py`
- `tests/test_outer_optim.py`
- `tests/test_clean_run.py`
- `tests/tools/test_analysis.py`
- `tests/tools/test_request_terminal_close.py`
- `tests/storage/test_authority_operational.py`
- `tests/storage/test_publication.py`

只有直接受改动影响的 owner 需要编辑和执行。每个新增或修改测试函数必须有英文 docstring，说明长期行为或回归原因。

### RPR-TST-002：必须覆盖的反例

至少覆盖：

1. fresh leader 在 `G==K`、`preclosing` 和 `G>K` 的 cleanup 顺序。
2. current `K` weights 或 `.outer` 缺失、key 错误、shape 错误、step 不匹配和 NaN/Inf 时，在 terminal mutation 前进入 `error`。
3. scaling disabled 且存在 `planned`、`submitted/finished`、`uncertain`、`manual_review` 和 `allocation_local` pending request。
4. request search 在第一个或中间 subprocess 耗尽预算时返回 `complete=False`，且不形成 absence evidence。
5. publication `OSError` 和 CUDA OOM 的 bounded same-freeze retry；稳定 payload/outer 错误不重选 candidate；fence loss 中止 retry。
6. capacity `AuthorityBusyError` 只延后一次 tick；fence、storage 和 programmer error 不被吞掉。
7. current genesis `.outer` 被 cleanup/analysis 保留；缺失时工具拒绝。
8. fenced namespace 的 `.create-only` 被删除，受引用 `.safetensors`、symlink、未知后缀和 current identity 不被误删。
9. declaration unknown-result 在第二次时间不同的情况下返回数据库首次时间。
10. operator 遇到 active leader 时输出当前状态且不 mutation。

### RPR-TST-003：Experiment validator 的离线反例

仓库规则禁止为 `fs_diloco` 外代码新增 tests 文件。必须在现有 `do_experiments/full_protocol/experiment05/validate.py` 中增加 dependency-light self-check：

- 正确的 simultaneous、`4+4` 和 `3+3+2` receipt 通过。
- 第一批全部延迟到最后一批的 receipt 失败。
- 批次倒序、间隔不足、pre-quorum 前前三个未启动或后五个已启动时失败。
- runtime config 中 target/quorum 改变时，evidence helper 使用传入事实，不使用 literal。
- `NaN`、正负 infinity 和既有 strict product boundaries 继续失败。

Self-check 使用临时目录或纯内存对象，不创建 formal evidence，不调用 PBS，不增加第三方依赖。

### RPR-DOC-001：同步当前文档

更新 Experiment 05 `README.md` 和 `RUNBOOK.md`，写清：

- schedule validity 的上下界和 clock-skew 处理；
- pre-quorum probe 的派生时间；
- telemetry kill-window 的 invalid-run 分类和重跑流程。

不得把历史 checked evidence 改写成新 candidate 的结果。

## 8. 实施阶段与门槛

### Phase 0：初始化 workflow 记录

1. 建立独立任务分支，不 push。
2. 创建 `reports/DOING/new-design-review-repair/`：
   - `execution.md`
   - `requirements.csv`
   - `progress.md`
   - `failures.md`
   - `jobs.csv`
3. 在 `execution.md` 记录本 Spec、继承契约、起始 HEAD、当前工作树状态和排除项。
4. 把本 Spec 的每个 `RPR-*` requirement 建立为独立 CSV row。初始状态为 `PENDING`，并设置准确的 validation method、evidence class 和 deferred gate。

**Gate P0**：输入边界、deliverables、验证计划、实验计划和 completion gates 已记录；没有实现修改。

### Phase 1：artifact 和 leader 边界

实现并验证：

- `RPR-LDR-001` 至 `RPR-LDR-003`
- `RPR-OUT-001`、`RPR-OUT-002`
- `RPR-ART-001`、`RPR-ART-002`

先使用现有 initializer exact header 规则和 current tensor codec，不建立第二套 outer schema。完成对应 owner 的最小测试后再进入 Phase 2。

**Gate P1**：malformed current checkpoint 不能进入 terminal；fresh epoch cleanup 顺序覆盖所有 mutable phase；genesis 和 fenced temp cleanup 反例通过。

### Phase 2：恢复与 control-plane 有界性

实现并验证：

- `RPR-MRG-001`
- `RPR-PND-001`、`RPR-PND-002`
- `RPR-CAP-001`
- `RPR-SCH-001`
- `RPR-LRN-001`

**Gate P2**：transient 资源错误有界重试且不改变 freeze；disabled scaling 的 preclosing 有明确 owner；scheduler search 和 capacity tick 不无限阻塞或错误退出；稳定错误仍 fail closed。

### Phase 3：Experiment 05 evidence

实现并验证：

- `RPR-EXP-001` 至 `RPR-EXP-005`
- `RPR-TST-003`
- `RPR-DOC-001`

**Gate P3**：Experiment validator 的正确 fixture 通过，所有延迟或倒序反例失败；产品公式和正式指标来源不变。

### Phase 4：交互式低成本验证

按 `miyabi-development` skill 在一个持久 interactive compute allocation 中执行：

1. Python 和 Bash syntax。
2. Experiment 05 dependency-light validator。
3. Ruff check 和 format check，只覆盖修改的 Python 路径。
4. Phase 1 至 Phase 3 直接受影响的 pytest owner。
5. repository-wide residual search：genesis 特判、outer-state `.get` fallback、acceptance literal、`29.0` 和 optional terminal pending service 不再存在于受影响 production path。
6. `git diff --check`。

所有命令和结果写入 task report root。不得用 node-local 临时输出作为最终证据。

**Gate P4**：所有适用低成本检查通过；allocation 的 live/historical 状态和退出结果已写入 `jobs.csv`。

### Phase 5：候选和选择性正式场景

1. 建立包含本 Spec、实现、测试和文档的 candidate commit `C`。
2. 创建 clean detached candidate checkout。
3. 从 candidate checkout 使用现有 prepare-only 路径运行完整 Experiment 05 preflight。
4. 在 control worktree 记录 `C`，提交 records-only commit `R`。
5. 按 `RPR-EXP-005` 依次运行 `stagger_3_3_2` 和 `syncer_failureous`。
6. 每个场景结束后，通过 production reader 读回 explicit run root 和 create-only evidence。
7. 对其余五个既有场景逐一记录 reuse 或 invalidation 决策。只有 source behavior、配置、输入、环境、acceptance 和场景语义均未受影响时，才能复用 prior evidence。

**Gate P5**：两个 required rerun 均 valid 且 product PASS；其余场景均有逐项 reuse/invalidation 记录；所有 task jobs terminal。

若任一修改后的 shared path 使 required 场景失败，按 workflow 先诊断最低成本复现。只有影响分析证明需要时，才扩展到 `normal` 或其他场景。

### Phase 6：完成和迁移

1. 审计 `requirements.csv`。所有 current requirement 必须为 `PASS` 或有用户明确接受引用的 `LIMITATION_ACCEPTED`；不得剩余 `PENDING` 或 `FAIL`。
2. 写入 experiment report、known risks、invalid runs、reuse decisions 和 final readback。
3. 确认 `jobs.csv` 中没有 queued/running job。
4. 把本 Spec 移到 `plans/DONE/new-design-review-repair/spec.md`。
5. 把完整 report package 移到 `reports/checked/new-design-review-repair/`。
6. 从最终路径执行 link、locator、active reference 和 `git diff --check` gate。
7. 创建 finalization commit `F`。不得 push。

## 9. 验收合同

### 9.1 代码与状态验收

- 四表 DDL 和索引与起始版本一致。
- 所有 fresh mutable leader epoch 均满足 `RPR-LDR-001`。
- current checkpoint 稳定损坏不能进入或完成 terminal。
- disabled scaling 的既有 pending request 不再因缺少 service 永久停留且无诊断动作。
- transient merge 和 capacity contention 只在本 Spec 允许的边界内重试；stable contract errors 继续进入 `error`。
- outer optimizer state 不再接受缺 key、额外 key、错误 step、错误 shape/dtype 或非有限 moment。
- cleanup 不删除 genesis `.outer`，并能回收 fenced Learner 的 create-only 临时文件。
- declaration response-loss recovery 保留数据库首次时间。

### 9.2 Experiment 05 产品验收

每个新正式场景必须同时满足：

- evidence validity 为真；
- `run_state.phase == 'finalized'`；
- `global_model.version == resolved sync.stop_after_outer_steps`；
- 最终 Syncer exit code 为 `0`；
- `training_time_seconds` 有限且严格小于 `1200.0`；
- `final_mean_loss` 有限且严格小于 `3.15`；
- schedule、actor、quorum、pending、terminal 和 fault-specific conditions 全部通过；
- formal metrics 与 production reader readback 完全一致。

阈值等于边界、边界外相邻浮点数、`NaN`、正 infinity 和负 infinity 均不得通过。

### 9.3 Evidence 验收

- `requirements.csv` 的 status 与 evidence class 分离。
- `MAPPED`、`PARTIAL` 或 `BOUNDARY` 不单独构成 PASS。
- formal evidence create-only；需要更正时创建 superseding artifact，不改写原文件。
- 每项 prior-evidence reuse 都记录 candidate、行为、配置、输入、环境和 validity 的适用性理由。
- 所有记录项包含 timestamp 和相关 commit 的前八位。

## 10. 停止条件和设计调整触发器

出现以下情况时，停止受影响路径的实现，先执行 workflow 第 6 节：

- 修复要求增加第五张 authority 表、额外持久状态、checkpoint 兼容读取或新配置状态。
- operator/Syncer 无法共享 leader preparation，除非复制 control flow。
- `SCHEDULE_LATE_TOLERANCE_SECONDS=5.0` 在有效 Miyabi 场景中无法满足，并且证据证明是平台时钟或调度边界，不是实现错误。
- bounded merge retry 会改变 candidate freeze、global CAS unknown-result 语义或 `K-1 -> K` normal path。
- Experiment evidence 需要放宽产品阈值、重算 formal metric 或使用 telemetry 代替 Authority。
- 两个 required formal scenario 中同一验证域连续三次出现相同 product/harness failure，且没有 materially different correction。

## 11. 完成定义

只有同时满足以下条件，任务才完成：

1. 所有 current `RPR-*` requirement 已验收。
2. 直接受影响的 Ruff、pytest、validator、syntax 和 residual checks 通过。
3. clean detached candidate 和 prepare-only preflight 通过。
4. `stagger_3_3_2` 与 `syncer_failureous` 在 candidate `C` 上 valid 且 product PASS。
5. 其余五个场景已有逐项、可审计的 reuse 或 rerun 结论。
6. 所有 task-owned PBS job 和 interactive allocation 已终止并完成 scheduler reconciliation。
7. Spec 和 report package 已移动到最终路径，post-move gate 通过。
8. candidate `C`、record commit `R` 和 finalization commit `F` 已记录；工作树在 `F` 上 clean。
9. 没有修改、删除或混入无关用户工作；没有 push、merge 或 history rewrite。
