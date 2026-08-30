# Phase 8 Experiment 05 适配审计

## 范围

本轮适配覆盖：

- `do_experiments/full_protocol/experiment05/` 下的配置、场景、allocation runner、rank wrapper、evidence、validator、PBS 提交脚本和文档；
- `LaunchAuthority` 的 bootstrap request 创建接口及独立 Launcher 的调用路径；
- finalized production reader 的 `run_id` 返回值；
- 上述生产接口的现有测试所有者。

Experiment 04 未修改，只作为 `EXP05-CFG01` 的只读配置来源。

## 当前接口审计

- Initializer：Experiment 05 直接调用 `initialize_run`。初始化结果不包含旧运行身份对象。Final root 只使用 `config.yaml`、`control/run.json` 和 `control/authority.sqlite3`。
- Bootstrap：`LaunchAuthority.create_bootstrap_launch` 创建未计入 dynamic budget 的 request。Allocation runner 把 8 个 request 推进到 `submitted`，然后才启动 MPI。
- Learner：每个 rank 传入 request ID、stream ID、唯一 placement ID 和 normalized parent PBS job ID。
- Replacement：Learner 故障调用 `AllocationLocalReplacement`。持久化 fence 先于进程终止；确认退出先于 cleanup 和 replacement start。
- Syncer：所有 attempt 只使用 direct leader lease。Restart 和 dual 场景通过新的 owner ID 和更大的 epoch 证明接管。
- Formal reader：`read_finalized_metrics` 只读取 finalized `run_state`，返回 `run_id` 和 5 个持久化字段。Experiment evidence 不查询 contribution 来重算 loss 或 training time。
- Harness：诊断 JSON 只写入 `LOG_ROOT/harness/`，不写入 run root 的 `control/`，也不参与生产恢复。

## 配置迁移

`phase8/config-migration.csv` 逐字段分类 Experiment 04 的全部显式 leaf field。`validate.py` 同时检查以下集合：

- 原值保留字段；
- 映射字段；
- `sync.quorum_max` 场景覆盖；
- 按 new-design 删除的字段；
- 3 个 current-design target-only 字段。

静态 validator 已确认分类集合与 Experiment 04 当前文件完全一致，且 Experiment 05 没有未分类显式字段。

## 删除审计

Experiment 05 已删除以下旧依赖：

- 旧运行身份和 content-digest 字段；
- 动态 run-control JSON 和旧 allocation-local 授权文件；
- 旧 authority table query；
- 旧 admission、proposal、receipt 和 terminal 路径；
- baseline comparison 和 summary CSV；
- `baseline_reference.json`。

仓库保留的旧 Experiment 04/历史报告仅是只读历史证据，不参与 Experiment 05 当前调用路径。

## 性能与正确性检查

- Rank wrapper 在每个 slot wait 或 leader wait 中复用一个 query-only connection，避免 0.2 秒轮询期间反复加载 final root 和打开 SQLite。
- Candidate 的 Hugging Face cache、run、log、harness 和 evidence 均写入 control worktree 或固定外部数据路径；candidate worktree 不接收运行输出。
- Allocation runner 在场景开始和 MPI 结束后都验证 candidate 是相同的 clean detached commit。
- 正式 evidence 读取 25 个 `normal_global_committed` 诊断事件来核对每个已提交版本的 selected quorum，但不使用这些事件计算正式指标。
- 未发现需要修改 Learner、Syncer、merge、terminal 或 data-artifact 生产算法的可重现缺陷。

## 交互节点验证

- Persistent allocation：`3268787.opbs`，`mg0021`，`interact-g`，`select=1`，walltime `01:00:00`。
- 复用方式：static validator、Ruff、pytest 和 Bash syntax 均在同一个交互节点中执行；没有为单项检查提交非交互 PBS 作业。
- Accepted evidence：`reports/checked/new-design/experiment05-gate-final-current.log`。
- 通过范围：Experiment 05 的 8 项 static checks；12 个改动 Python 文件的 Ruff format/lint；`test_launch_authorization.py`、`test_launch_independent_run.py`、`test_analysis.py` 的 43 个测试；Miyabi agent PBS 和 Experiment 05 shell syntax。

首次正式运行在配置物化阶段发现 current create-only API 名称错误。修正后，新的持久交互 allocation `3268836.opbs` 在 `mg0007` 直接执行配置物化边界，并通过 8 项 validator 检查以及两个直接改动文件的 Ruff format/lint。补充 accepted evidence 为 `reports/checked/new-design/experiment05-candidate2-gate.log`；首次 candidate 的 gate 不能替代这项运行时边界证据。

本审计不声明 7 个正式场景已经运行。`EXP05-S01`–`EXP05-S07` 和产品门槛仍等待 immutable candidate 的多节点结果。

## 正式运行反馈与生产修正

Candidate `ebfb7e843d7a187ab9a2b6e6f6699262eefef832` 的 `normal` 正式运行通过全部有效性条件并完成 25 个 global version，但 persisted `training_time_seconds=1064.3412990570068`，超过 `800.0` 门槛。完整 FAIL evidence 为 `phase8/formal/20260831_013652_e1_normal.json`。

直接受影响的生产热路径检查定位到两项不属于正式指标或恢复输入的同步 I/O：每个 gradient-accumulation micro-batch 单独将 loss 物化到 host，以及每个 optimizer step 写入并 `fsync` 共享 JSONL。`LearnerLoop._train_one_step` 现在在训练 device 上收集该 step 的全部标量 loss，只进行一次批量 device-to-host materialization，并在 gradient clipping、optimizer、scheduler 和计数推进前统一拒绝非有限或负 loss；逐 optimizer-step telemetry 已删除，状态和业务边界 telemetry 保持不变。

最小受影响门槛复用 persistent interactive allocation `3269128.opbs`（`mg0041`）：两个直接改动 Python 文件的 Ruff format/lint 均通过，`tests/runtime/test_learner_control.py` 为 20/20 通过。Accepted evidence 为 `reports/checked/new-design/experiment05-performance-fix-gate-1.log`。Experiment 04、Experiment 05 resolved workload、七场景顺序和产品门槛均未修改。

Candidate `fe3ad0d04747b69d151595bec5f0f84b4f1ff3d0` 的后续 `normal` 运行仍以 `959.431883096695` 秒失败，但比前一 candidate 改善 `104.9094159603118` 秒。Persistent interactive allocation `3269379.opbs` 的精确 workload 分解显示，forward/backward 占同步分项总时间约 96%；`use_cache=False` 带来约 6.75% 改善，和既有 compiled model loader 组合带来约 47.75% 改善，fused AdamW 无实质收益。下一修正只加入显式禁用 generation cache 和 `model.compile=true` target-only 执行字段，不改变 Experiment 04 文件、模型/revision、数据、batch、gradient accumulation、optimizer、训练步数、场景或门槛。完整诊断为 `experiment05-performance-diagnostic-candidate3.log`。

该修正的 superseding gate 继续复用 allocation `3269379.opbs`：六个直接改动 Python 文件通过 Ruff format/lint，三个既有 test owner 共 30 项通过，Experiment 05 validator 的 8 项检查全部通过。真实 GPT-2 compiled GPU boundary 确认 148-entry `_orig_mod.*` schema 在两次独立 loader 间一致、flat tensor 往返精确、`use_cache=False` forward/backward loss 有限。Accepted evidence 为 `experiment05-compiled-correction-gate-2.log`。实现提交 `bc6804272a47087a7bb4f775180c858d5e93b4d9` 建立后，网站 reference provenance 由该 revision 重新生成，lint、build 和 23 项 rendered HTML test 全部通过；accepted evidence 为 `experiment05-compiled-reference-gate-final.log`。

用户随后把当前产品门槛改为严格的 `training_time_seconds < 1200.0` 和 `final_mean_loss < 3.15`，并要求共享训练路径至少三次有测量证据的时间优化尝试。既有证据覆盖 batched loss/删除逐 step I/O、cache-free forward、pre-index compile，另有 fused AdamW 无收益的负结果；因此尝试下限已满足。`scenarios.py`、`evidence.py`、validator、实施计划和 Experiment 05 文档已切换到唯一的新门槛和 strict boundary vocabulary。Candidate 4 的两个完整结果只保留为性能证据；新的同 candidate 七场景集合必须在门槛代码通过交互节点 gate 并重新冻结 candidate 后从 `normal` 开始。

门槛变更 gate 复用新的 persistent interactive allocation `3269633.opbs`：三个直接改动 Python 文件通过 Ruff format/lint，validator 8 项全部通过，strict boundary 的 nextafter/boundary/NaN proof 通过；Candidate 4 的两组 persisted metrics 也在当前 gate 下通过，但未修改旧 evidence。Accepted evidence 为 `experiment05-threshold-gate.log`。没有生产或 test-owner 行为变化，因此未运行 pytest。
