# Experiment 05 正式运行手册

本手册用于创建 candidate、记录 control revision，并提交 Experiment 05 正式场景。pytest 和 Ruff 验证必须在一个持续复用的 `qsub -I` 交互节点中执行；不要为每条检查单独提交 PBS 作业。正式多节点实验使用 `run_experiment.pbs`，因为这些实验需要保留 scheduler 身份和 allocation 证据。

## 前置条件

- 在 Miyabi login host 上管理 Git worktree 和 PBS 作业。
- 当前 control worktree 包含已完成的实现和验证记录。
- `.venv/bin/python` 可从计算节点读取。
- candidate worktree 和 control worktree 使用不同目录。
- candidate commit `C` 已完成受影响 pytest、Ruff、Experiment 05 validator、prepare-only 预检和 PBS Bash syntax 验证。
- 首次正式提交前，control worktree 已提交控制 revision `R`。`R` 记录 `C`、验证命令和结果。

如果任何条件不满足，停止正式提交。

## 1. 在交互节点完成候选验证

在 login host 申请一次最长 1 小时的交互节点：

```bash
qsub -I -q regular-g -l select=1 -l walltime=01:00:00 -W group_list=xg24i002
```

进入节点后，进入 control worktree 并激活环境。先运行最小受影响测试，再按影响范围扩展：

```bash
cd /work/xg24i002/x10041/fsb_decoupled_diloco
source .venv/bin/activate
pytest tests/storage/test_launch_authorization.py tests/tools/test_launch_independent_run.py
ruff check fs_diloco/storage/authority.py fs_diloco/tools/launch_independent_run.py \
  tests/storage/test_launch_authorization.py tests/tools/test_launch_independent_run.py \
  do_experiments/full_protocol/experiment05
python do_experiments/full_protocol/experiment05/validate.py
bash -n scripts/miyabi/agent/*.pbs
bash -n do_experiments/full_protocol/experiment05/run_experiment.pbs \
  do_experiments/full_protocol/experiment05/submit.sh
```

保持同一个交互节点，直到验证完成或 walltime 接近结束。需要继续验证时，先退出当前节点，再申请新的交互节点。不要在 login host 运行 pytest 或 Ruff，也不要把每条检查改成独立的非交互式 `qsub`。

## 2. 创建不可变 candidate

在 control worktree 提交实现后，记录完整 commit ID `C`。然后创建独立 detached worktree：

```bash
git worktree add --detach /work/xg24i002/x10041/fsb_decoupled_diloco-exp05-candidate C
```

确认 candidate 状态：

```bash
git -C /work/xg24i002/x10041/fsb_decoupled_diloco-exp05-candidate rev-parse HEAD
git -C /work/xg24i002/x10041/fsb_decoupled_diloco-exp05-candidate status --porcelain
git -C /work/xg24i002/x10041/fsb_decoupled_diloco-exp05-candidate symbolic-ref -q HEAD
```

预期结果：第一条命令输出 `C`；第二条命令没有输出；第三条命令以非零状态退出，表示 HEAD 已 detached。

## 3. 执行 candidate 预检

在保留的交互计算节点中，从 detached candidate 运行 validator。将预检输出写入当前任务的活动报告根目录：

```bash
CANDIDATE=/work/xg24i002/x10041/fsb_decoupled_diloco-exp05-candidate
CONTROL=/work/xg24i002/x10041/fsb_decoupled_diloco
REPORT_ROOT="$CONTROL/reports/DOING/<work-id>"
mkdir -p "$REPORT_ROOT/preflight"

"$CONTROL/.venv/bin/python" \
  "$CANDIDATE/do_experiments/full_protocol/experiment05/validate.py" \
  --preflight-control-root "$CONTROL" \
  --preflight-report-root "$REPORT_ROOT" \
  >"$REPORT_ROOT/preflight/candidate-validation.json"
```

只有 validator 返回 `PASS` 时，才继续记录 control revision。prepare-only 预检不得创建 run、log 或正式 evidence，也不得调用 `qsub`。

## 4. 记录 control revision

在 control worktree 的 Phase 8 执行记录中写入以下信息：

- candidate commit `C`；
- 受影响 pytest 命令和结果；
- Ruff 命令和结果；
- static validator 结果；
- `bash -n scripts/miyabi/agent/*.pbs` 结果；
- candidate worktree 路径；
- prepare-only 预检证据；
- 正式场景顺序。

提交执行记录，并把生成的 commit ID 作为 control revision `R`。在 `R` 存在前，不要提交第一个正式场景。

## 5. 按修复验证顺序提交正式场景

本次 `new-design-review-repair` 只重新运行 `stagger_3_3_2` 和
`syncer_failureous`。必须先确认 `stagger_3_3_2` 有效且产品检查通过，再提交
`syncer_failureous`。不得并行提交，也不得仅因 candidate commit 改变而重新运行
其余五个场景。

在 candidate worktree 中执行 `submit.sh`。第二个参数是 `CONFIG_PROFILE`；取值 `adamw` 或 `muon` 时分别选择对应的完整训练配置。第三个参数是 control worktree 根目录，第四个参数是当前任务的活动报告根目录：

```bash
CANDIDATE=/work/xg24i002/x10041/fsb_decoupled_diloco-exp05-candidate
CONTROL=/work/xg24i002/x10041/fsb_decoupled_diloco
REPORT_ROOT="$CONTROL/reports/DOING/<work-id>"

"$CANDIDATE/do_experiments/full_protocol/experiment05/submit.sh" stagger_3_3_2 muon "$CONTROL" "$REPORT_ROOT"
"$CANDIDATE/do_experiments/full_protocol/experiment05/submit.sh" syncer_failureous muon "$CONTROL" "$REPORT_ROOT"
```

将第二个参数改为 `adamw` 可提交相同场景的 AdamW 版本。快速验证门槛使用 `muon-short`；该 profile 不属于完整训练。

每次提交后保存输出中的 `allocation_job_id`、`run_root`、`log_root` 和 `evidence_output`。按顺序等待当前场景结束并检查 evidence，再提交下一个场景。不要并行提交正式场景。

对 `normal`、`stagger_4_4`、`learner_failure_simultaneous`、
`learner_failure_staggered` 和 `dual_syncer`，分别检查既有 evidence 的 source
behavior、配置、输入、环境、acceptance 和场景语义是否仍适用。逐项记录复用或
失效决定。任一维度受影响时，不得复用对应 evidence。

## 6. 检查单个场景

使用 `qstat` 观察作业。作业结束后，读取 `evidence_output`：

```bash
qstat -f ALLOCATION_JOB_ID
sed -n '1,260p' EVIDENCE_OUTPUT
```

场景只有在以下条件全部成立时才通过：

- 顶层 `status` 为 `PASS`。
- `validity.valid` 为 `true`。
- `product_pass` 为 `true`。
- `metrics.global_version` 等于 `configuration.target_global_version`。该值来自
  final run 的 resolved config。
- `metrics.training_time_seconds` 严格小于 `1200.0`。
- `metrics.target_mean_snapshot_last_step_loss` 严格小于 `3.15`。该值来自目标 global step
  的完整 `syncer_cycle` row 中的 `train/mean_snapshot_last_step_loss`。
- `metrics.target_validation_loss` 是目标 global step 唯一且完整的
  `syncer_cycle` 中有限、非负的 `validation/loss`；AdamW 优化循环以该值和
  `metrics.training_time_seconds` 相对锁定 baseline 的严格双下降作为成功条件。
- `candidate_commit` 等于 `C`。

如果状态不是 `PASS`，停止后续提交。保留 run、log、harness 和 evidence，不要修改失败 run 的 authority 或补写证据。先根据 `validity.conditions`、`diagnostics.errors`、allocation log 和 actor log 分类问题。

启动时间证据必须同时满足以下条件：

- 每个 bootstrap Learner 的 `started_at` 位于配置延迟的上下界内。下界减去
  `max_clock_skew_seconds`；上界加上 `5.0` 秒 tolerance 和
  `max_clock_skew_seconds`。
- 同时启动场景的时间跨度不超过 `2 * (tolerance + skew)`。
- 分批场景的批次顺序正确；相邻批实际间隔不小于
  `BATCH_DELAY_SECONDS - 2 * (tolerance + skew)`。
- `stagger_3_3_2` 的 pre-quorum probe 发生在
  `origin + BATCH_DELAY_SECONDS - PRE_QUORUM_MARGIN_SECONDS`。Probe 时 rank 0 至
  2 已启动，rank 3 至 7 尚未启动，并且 `global_version == 0`。

强制终止 Syncer 可能发生在 global CAS 成功与
`normal_global_committed` telemetry fsync 之间。如果 commit 事件缺失或 JSONL
尾部不完整，将该 run 分类为 `harness-failure`。该 run 不得进入正式 summary。
保留全部证据，在 workflow 的 `failures.md` 和 job ledger 中记录分类，然后重新
运行受影响场景。不得根据 current global version 或 contribution 补写事件。

时间优化尝试按实施计划 11.3 的共享训练路径干预计数；不把未改代码的随机重跑算作新尝试。至少三次有测量证据且 loss 合格的尝试已经完成后，低于 1200 秒的场景可以进入下一项。若有效场景仍超时，继续优化到最多五次；五次后保留最短且目标 `syncer_cycle` 的 `train/mean_snapshot_last_step_loss < 3.15` 的有效结果，明确记录用户接受的时间限制，再继续下一项。

## 7. 完成正式审计

两个 required rerun 均通过，并且其余五个场景都有复用或失效决定后：

1. 在 control worktree 记录两个新场景的 job ID、run ID、evidence 路径和产品指标。
2. 记录其余五个场景的 evidence 路径、适用性检查和复用或失效决定。复用的 evidence
   可以来自较早 candidate；不得为了统一 candidate identity 改写历史 evidence。
3. 确认 candidate worktree 仍然 clean、detached，并保持在 `C`。
4. 更新 Phase 8 requirements、execution、progress、failure 和 experiment report。
5. 仅在所有 requirements 行均为 `PASS` 或存在用户明确接受的限制时，将 new-design 计划移入 `plans/DONE/new-design`，并将报告移入 `reports/checked/new-design`。
