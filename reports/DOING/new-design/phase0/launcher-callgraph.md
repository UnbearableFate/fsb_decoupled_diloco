# Launcher 目标调用图

## 记录信息

- 记录时间：`2026-08-30T19:39:41+09:00`
- 起始版本：`b6681c4`
- 契约所有者：`plans/DOING/spec/new-design/03-2-authority-migration.md` 第 2、7.2、7.4 节
- 辅助字段和事务契约：`plans/DOING/spec/new-design/03-1-authority-schema.md` 第 2、6、7、8 节
- 实施阶段：`PLAN-P0-W04`；本文件不拥有运行时契约

## Live source 冲突

CodeGraph 和源码复核确认当前调用顺序为：

```text
launch_independent_run.launch                         [Launcher/login]
  -> resolve_config
  -> init_run.initialize_run                         [当前仍在 Launcher 进程]
       -> 写 descriptor/.complete/artifact policy
       -> 建立旧 Authority，但不构造 genesis tensor
  -> qsub run_syncer.pbs
       -> syncer_entrypoint.main                     [compute]
            -> syncer.run_fenced_syncer
                 -> syncer._initialize_genesis       [当前 genesis 创建点]
  -> 逐个 qsub run_learner.pbs
```

当前顺序与 03-2 的目标顺序冲突：final root 在 genesis 之前可见，Launcher 直接执行初始化，actor submission 没有使用四表 pending launch 状态机。当前测试所有者是 `tests/storage/test_run_initializer.py` 和 `tests/tools/test_launch_independent_run.py`；PBS actor 脚本是 `scripts/miyabi/agent/run_syncer.pbs` 与 `scripts/miyabi/agent/run_learner.pbs`。

## 目标调用图

```text
Launcher（同一进程，持续存活）                     [Miyabi login/control plane]
  -> resolve_config + validate scheduler inputs
  -> qsub compute initializer
  -> wait for an unambiguous initializer result
       -> compute initializer                         [PBS compute node]
            -> resolve data.preprocessed_artifact_path
            -> reuse/build external data safetensors
            -> create UUID sibling staging root
            -> construct model + in-memory parameter index
            -> publish genesis weights + .outer
            -> create config.yaml + control/run.json
            -> create exact four-table SQLite state
            -> atomically publish final root
  -> reread and fully validate the explicit final root [Launcher/login, static reads]
  -> qsub initial Syncer candidate
  -> for each bootstrap Learner slot, in fixed order
       -> create/advance slot bootstrap pending launch
       -> qsub Learner with request/stream identity
       -> persist known or uncertain result in that slot
  -> return only after every submission attempt has a persisted outcome
```

模型构造、真实数据预处理、safetensors 编解码和 genesis tensor 发布只在 compute initializer 中执行。Launcher 在 login node 只执行配置和 scheduler 输入校验、`qsub`/`qstat` 控制、final root 静态重读和短 SQLite 状态操作。

## 节点契约

| 节点 | 运行环境 | 目标源码符号或落点 | 持久化事实 | 错误结果 | 恢复测试 | 契约所有者 |
| --- | --- | --- | --- | --- | --- | --- |
| L0 | Launcher；Miyabi login/control plane | `fs_diloco/tools/launch_independent_run.py::launch` | 无；在提交前只解析输入 | 配置、queue、walltime、路径或 group 无效时，initializer 和 actor 均不提交 | `tests/tools/test_launch_independent_run.py` | 03-2 §2 |
| L1 | Launcher；Miyabi login/control plane | 新的 initializer submission helper；`fs_diloco/runtime/pbs_scheduler.py` | Launcher 进程内保存明确 initializer job ID；不建立 initializer journal | `qsub` 未返回明确 job ID或结果不确定时停止自动流程，actor submission 为零 | `tests/tools/test_launch_independent_run.py` | 03-2 §2 |
| I0 | PBS compute node | `fs_diloco/tools/init_run.py::initialize_run`；新的 initializer PBS entry | 外部 data safetensors，或已验证的既有显式 artifact | Data recipe/tensor 冲突、构建失败或 publication 失败时，final root 不发布 | `tests/storage/test_data_artifact.py`; `tests/storage/test_run_initializer.py` | 03-1 §2.3；03-2 §2 |
| I1 | PBS compute node | `fs_diloco/storage/run_initializer.py`；model/tensor helpers | UUID sibling staging；`config.yaml`；`control/run.json`；精确四表；单次 `created_at`；genesis weights 与 `.outer` | 任一 crash prefix 只留下 staging；不得暴露不完整 final root | `tests/storage/test_run_initializer.py` 的 I02–I08/I11 映射 | 03-2 §2 |
| I2 | PBS compute node | `publish_staged_run` 的目标实现 | 原子 rename 后的 final root 和父目录持久化 | Rename 结果丢失时只重读 final root；不得重新采样 `created_at` 或覆盖 | `tests/storage/test_run_initializer.py` 的 I09–I12 映射 | 03-2 §2；AUTH-019 |
| L2 | Launcher；Miyabi login/control plane | `launch_independent_run` final-root validator | 不写新事实；验证 `config.yaml`、`run.json`、四表初始行、既成 `created_at`、genesis 和 data artifact | Job 非成功、状态不确定或 final root 不完整/不一致时停止，actor submission 为零 | `tests/tools/test_launch_independent_run.py`; `tests/storage/test_run_initializer.py` | 03-2 §2 |
| L3 | Launcher；Miyabi login/control plane | Syncer submission helper；`scripts/miyabi/agent/run_syncer.pbs` | 不增加 Syncer launch history 或第五张表 | 明确失败或不确定时停止后续自动提交；操作人员核对 scheduler 状态 | `tests/tools/test_launch_independent_run.py`; `tests/runtime/test_pbs_scheduler.py` | 03-2 §2、§6.1 |
| L4 | Launcher；Miyabi login/control plane | Bootstrap pending-launch Authority operation | 对目标 `learner_slots` 写入唯一 `bootstrap/planned` request、revision 和 deadline | 条件冲突或 SQL 结果不确定时按 request ID 重读同一 slot；不得创建第二个 request | `tests/tools/test_launch_independent_run.py`; `tests/storage/test_launch_authorization.py` | 03-1 §7；03-2 §7.2 |
| L5 | Launcher；Miyabi login/control plane | `PBSScheduler.submit_learner`; `scripts/miyabi/agent/run_learner.pbs` | Qsub 前写 `submitting`；结果写 `submitted`、`started` 或 `uncertain` 及 job ID/revision | Unknown result 只通过 request ID 的 live+historical 查询消歧；不得盲目重提 | `tests/runtime/test_pbs_scheduler.py`; `tests/storage/test_launch_authorization.py` 的 P10–P24 映射 | 03-2 §7.2、§7.4 |
| A0 | PBS compute node | `fs_diloco/runtime/syncer_entrypoint.py::main` 的目标接口 | Fresh owner/epoch 直接进入 `run_state`；不再创建 genesis | Final root 或 referenced genesis 无效时，候选不启动 normal merge；稳定错误由有效 leader 转为 `error` | `tests/runtime/test_syncer_startup_admission.py`; `tests/runtime/test_syncer_fault_boundary.py` | 03-1 §§4、6、8；03-2 §6 |
| A1 | PBS compute node | `fs_diloco/runtime/learner_entrypoint.py::main` 的目标接口 | Fresh `learner_id` 注册 slot，并清空匹配 pending launch | Request、stream、placement 或已知 PBS job 不匹配时拒绝注册；结果丢失时重读 slot | `tests/runtime/test_learner_entrypoint.py`; `tests/storage/test_launch_authorization.py` 的 L01–L10 映射 | 03-1 §7；03-2 §5.1 |

## 边契约

| 边 | 前置条件 | 成功结果 | 失败或不确定结果 | 测试所有者 |
| --- | --- | --- | --- | --- |
| `L0 -> L1` | 配置和 scheduler 资源已静态验证 | 发起一次 initializer submission | 不发起任何 job | `tests/tools/test_launch_independent_run.py` |
| `L1 -> I0` | 取得明确 initializer job ID | Compute job 执行唯一初始化入口 | 未取得明确 ID 时停止，不猜测 job | `tests/tools/test_launch_independent_run.py`; `tests/runtime/test_pbs_scheduler.py` |
| `I0 -> I1` | Data artifact 缺失时取得 sibling lock，或已有 artifact 完整匹配 | 使用 resolved path 进入 staging 初始化 | Recipe/tensor 冲突时拒绝 final root | `tests/storage/test_data_artifact.py`; `tests/storage/test_run_initializer.py` |
| `I1 -> I2` | Config/run/four tables/genesis 全部完整并已持久化 | 原子发布 final root | Crash 只留下非协议 staging | `tests/storage/test_run_initializer.py` |
| `I2 -> L2` | Initializer job 明确成功 | Launcher 对显式 final root 执行完整重读 | Job 状态不确定、失败或重读失败时保持零 actor submission | `tests/tools/test_launch_independent_run.py`; `tests/storage/test_run_initializer.py` |
| `L2 -> L3` | Final root 完整且与输入一致 | 提交 initial Syncer candidate | 不再由 Syncer补建 genesis；结果不确定时停止后续自动提交 | `tests/tools/test_launch_independent_run.py`; `tests/runtime/test_syncer_startup_admission.py` |
| `L2/L3 -> L4` | Final root 有效；Launcher 仍存活 | 为一个 bootstrap slot 建立唯一 pending launch | SQL unknown result 重读同一 slot | `tests/tools/test_launch_independent_run.py`; `tests/storage/test_launch_authorization.py` |
| `L4 -> L5` | Pending 状态为 `planned` 且 request/revision 匹配 | 先提交 `submitting`，再执行一次 qsub | Fence、phase、request 或 revision 改变时停止该动作 | `tests/storage/test_launch_authorization.py`; `tests/runtime/test_pbs_scheduler.py` |
| `L5 -> A1` | Pending 已进入允许注册的状态；request/stream/placement/job 匹配 | Fresh Learner 注册并原子清空 pending | 结果不确定时按 slot 业务状态恢复 | `tests/runtime/test_learner_entrypoint.py`; `tests/storage/test_launch_authorization.py` |

## Launcher 生命周期和明确非目标

本轮自动启动以前置假定限定：同一个 Launcher 进程从 initializer `qsub` 之前持续存活，直到 final root 完整验证、initial Syncer 和全部 bootstrap Learner 的提交尝试完成，并且每个 bootstrap Learner 的已知或不确定 qsub 结果已经写入对应 slot 的 pending launch。

以下情况明确不在自动恢复和故障注入范围内：

- Launcher 在上述窗口退出或丢失进程内状态；
- Launcher 已提交部分 actor 后退出；
- Launcher 尚未来得及把 qsub 结果写入 pending launch；
- 重新执行启动命令的安全重放；
- Launcher-level initializer journal、bootstrap submission cursor/history，或 submission traversal recovery；
- 在 Miyabi login node 构造模型、预处理真实数据或发布 genesis tensor。

发生这些情况时，操作人员必须先核对可能遗留的 initializer/actor PBS job 和各 slot 的 pending launch，再决定人工处理。实现不得为这些非目标增加 fallback、兼容模式或额外持久状态。Initializer 自身的 staging/rename 恢复和正常运行期 Learner pending launch 的 `uncertain`/`manual_review` 恢复仍属于支持范围。
