# Experiment 05 术语

## Actor

一个直接运行的 Learner 或 Syncer 进程。Actor 不是独立 PBS 作业；9 个 resident MPI rank 在同一个 allocation 中启动并管理 actor。

## Allocation-local replacement

在现有 PBS allocation 内替换一个 Learner 的生产流程。`AllocationLocalReplacement` 先持久化 fence 和 request，再要求 process controller 确认旧进程退出。确认后，流程清理无引用 update，并在相同 placement 上启动新 Learner。

## Authority

`control/authority.sqlite3` 中的四张生产表及其 role-scoped Python API。Authority 是 run control state 的唯一事实来源。

## Bootstrap request

初始化后由 `LaunchAuthority.create_bootstrap_launch` 为固定 stream 创建的未计入 dynamic launch budget 的 pending request。Allocation runner 在启动 MPI 前把 8 个 bootstrap request 推进到 `submitted`。

## Candidate `C`

7 个正式场景共同使用的完整 Git commit ID。正式 source worktree 必须 clean、detached，并保持在 `C`。

## Control revision `R`

在独立 control worktree 中、首次正式提交之前创建的 Git revision。`R` 记录 candidate `C`、验证结果和正式运行准备状态。

## Final root

由 initializer 原子发布的 run 目录。当前不可变输入是 `config.yaml` 和 `control/run.json`；当前可变 authority 是 `control/authority.sqlite3`。

## Formal metrics

Finalized `run_state` 中的 `run_id`、`created_at`、`finalized_at` 和 `training_time_seconds`。Experiment 05 通过 `read_finalized_metrics` 读取这些 authority 值。Loss 门槛读取目标 global step 的完整 `syncer_cycle` 中的 `train/mean_snapshot_last_step_loss`。最终 validation loss 只读取 `diagnostics/validation/gK.json`。SQLite finalization 不读取 actor JSONL 或 validation JSON。

## Harness evidence

位于 `LOG_ROOT/harness/` 的 create-only JSON。内容包括 rank barrier、actor command、PID、process group、exit status、故障时间线和 observed leader fence。Harness evidence 是实验诊断材料，不是生产恢复协议。

## Leader fence

`run_state` 中由 `owner_id` 和单调递增 `epoch` 组成的 Syncer 写入权限。Syncer candidate 只有在取得新 fence 后才能提交受保护的写入。

## Placement ID

一个 allocation 内的唯一 Learner placement，格式为 `<normalized-pbs-job-id>:rank:<rank>`。Allocation-local replacement 保留同一个 placement ID，但使用新的 Learner ID 和 request ID。

## Product gate

判断场景是否满足正式目标的条件：最终 Syncer 正常退出、run finalized、global version 等于 25、训练时间严格小于 1200.0 秒，并且目标 global step 的完整 `syncer_cycle` 中 `train/mean_snapshot_last_step_loss` 严格小于 3.15。两个数值上界都不包含边界值。

## Query-only reader

以 SQLite read-only 和 query-only 模式打开 authority 的 `AnalysisAuthority`。Experiment evidence 使用该接口读取 global、run state 和 slot，不直接修改数据库。

## Resident rank

在单个 PBS allocation 中持续存在的 MPI wrapper 进程。rank 0 到 7 分别管理一个 Learner placement；rank 8 管理初始 Syncer 及场景需要的 successor 或 candidate。

## Scenario time origin

9 个 rank 到达共享 barrier 后，由 rank 8 发布的 wall-clock 时间。Stagger 和故障延迟都相对这个时间计算。正式训练时间仍以 `run_state.created_at` 和 `run_state.finalized_at` 为准。
