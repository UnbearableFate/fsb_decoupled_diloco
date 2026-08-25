# Experiment 05 Runbook

## 1. 前置条件

- 在仓库根目录操作。
- 实施代码位于独立、可审计 branch 和 commit。
- `git status --porcelain=v2` 没有混入不属于该候选的修改。
- Miyabi runtime 命令只在合适的 PBS 环境运行。login host 只执行静态检查、提交和监控。
- 每次命令只选择一个场景。

禁止事项：

- 不要在 allocation 内调用 actor `qsub`。
- 不要调用 `qdel` 注入故障或中途结束场景。
- 不要清理其他 allocation、未记录 PID 或未记录进程组。
- 不要把本地静态结果写成 runtime PASS。

## 2. 本地静态检查

使用已检查的 login-side Python 运行 Experiment 05 validator，并发布新的 create-only artifact：

```bash
"$PYTHON_BIN" do_experiments/full_protocol/experiment05/validate.py \
  --output /new/static-validation.json
sha256sum /new/static-validation.json
```

validator 必须一次性检查 shell/Python 语法、literal group、七个场景、配置、九节点映射、统一屏障、命令构造、进程组 `SIGKILL`、rank 常驻、replacement 授权顺序、全局 cache identity/single-builder/manifest-last/run binding、无 Learner tokenization、启动 telemetry、终态清理、最终 Syncer child-exit 匹配和四项 PASS 公式边界。`submit.sh` 不重复实现这组检查。

另行执行 `git diff --check`。Compute shell 不再运行完整 `validate.py`；只执行重依赖 import smoke、source commit/clean tree 复核和 static artifact 普通文件、非 symlink、SHA、source snapshot、base config identity 检查。

当前为 Miyabi control plane 且没有 compute allocation 时，不运行 `pytest`、训练、MPI、CUDA 或 NCCL。记录未运行项。

## 3. Miyabi 提交前检查

提交前执行以下步骤：

1. 确认候选变更已放入 `codex/spec02` 的独立 commit。记录 commit SHA。
2. 重新运行第 2 节全部静态检查。
3. 检查所有 PBS 文件中的 `#PBS -W group_list=`。值必须是当前有效的 literal group ID，不能是占位符。
4. 检查 `run_experiment.pbs` 使用 `regular-g`、`select=9:mpiprocs=1` 和 `walltime=00:25:00`。
5. 确认 `experiment.yaml` 中 `scaling.enabled=false`、`inner_steps=200` 和 global target `25`。
6. 确认 `baseline_reference.json` 固定的 Spec 01 summary CSV SHA-256 成立，且两个 Baseline 行的 source identity、模型、数据、优化器和工作负载身份匹配。
7. 确认 `/work/xg24i002/x10041/fsb_decoupled_diloco/.cache/fs_diloco/data/spec02` 已由有效的 Experiment 04 cold run 创建；记录 recipe/payload SHA，并检查 byte quota 与 file-count quota。
8. 确认 resolved membership 为 300 秒 bootstrap admission timeout 和 2.5 秒 Syncer overlap。九 rank barrier 是另一项独立条件。
9. 记录场景名、commit、run identity、static artifact SHA、预期 evidence 路径和有效性条件。

任一检查失败时，停止提交。

## 4. 提交单个场景

允许的场景：

```text
normal
stagger_4_4
stagger_3_3_2
learner_failure_simultaneous
learner_failure_staggered
syncer_failureous
dual_syncer
```

提交示例：

```bash
./do_experiments/full_protocol/experiment05/submit.sh syncer_failureous
```

`submit.sh` 使用 `"$PYTHON_BIN"` 运行一次 validator，发布 static artifact 并把其 SHA-256 传给唯一一次 `qsub`。不要在同一个 allocation 内运行第二个场景。需要重试无效运行时，为新运行记录失败分类和重试依据。

## 5. 监控

使用提交命令返回的 PBS job ID：

```bash
qstat <job-id>
qstat -f <job-id> | grep -E 'Job Id|job_state|resources_used.walltime|Resource_List.walltime|Exit_status'
```

重点检查：

1. allocation 包含九个唯一节点。
2. MPI 产生 rank 0–8，且每个 rank 的 hostname 唯一。
3. 九个 arrival receipt 完成后才出现 barrier release。
4. actor PID/PGID 只属于对应 rank wrapper。
5. 适用场景按共同时间原点执行；Learner replacement 在 authority authorization durable 后启动。
6. 每个 Syncer attempt 记录 `data_cache_hit`，不记录 build；8 个 Learner 的 `data_artifact_validated` 和 `first_batch_ready` 使用同一 recipe/payload。
7. rank 8 的最终 Syncer child 正常退出；每个 child-exit receipt 的 `process_group_gone=true`，所有 rank 回收 actor 后结束。

PBS `Exit_status` 只作诊断。它不能替代 actor child-exit receipt。

## 6. 读取证据

先读取场景 evidence 的有效性部分，再读取产品门槛：

1. `validity.conditions`：所有适用条件必须可证实。
2. `validity.valid`：只有值为 `true` 时才计算产品 PASS；失败类别读取顶层 `classification`。
3. `product_gates`：键集合必须严格为四项产品门槛。
4. `product_pass`：只能是四项门槛的逻辑与。
5. `diagnostics.data_cache`：确认 warm hit、零 build、8 个 stream 的共享 recipe/payload 以及 cache root。
6. `baseline_comparison`：独立读取；缺失或 incomparable 不改变 `product_pass`。
7. `raw_evidence_paths`：逐项确认原始文件为当前 run 所有，并包含 data binding 和 actor telemetry。

canonical 时间来源必须是：

```text
control/summary.json.finalized_at - control/run_descriptor.json.created_at
```

`scenario_elapsed_seconds` 只用于时序诊断。

## 7. 失败分类

| 分类 | 使用条件 | 产品 PASS/FAIL |
|---|---|---|
| `harness-failure` | launcher、屏障、故障注入、replacement 闭环、清理或证据采集不能可靠评价产品。 | 不判定。 |
| `target-invalid` | 目标运行身份、拓扑、placement、authority、data binding、warm cache 或场景条件错误。 | 不判定。 |
| `infra-invalid` | PBS、MPI、节点、共享文件系统或外部基础设施使运行无效。 | 不判定。 |
| `product-failure` | 运行有效，但四项产品门槛至少一项失败。 | FAIL。 |
| `PASS` | 运行有效，且四项产品门槛全部通过。 | PASS。 |

不要用 `product-failure` 掩盖无效实验。

## 8. 异常清理

rank wrapper 只能清理自己记录的 actor 进程组。操作顺序：

1. 读取当前 run 的 actor start receipt，确认 `pbs_job_id` 等于当前 allocation `PBS_JOBID`。
2. 确认 receipt 中 rank、hostname、PID 和 PGID 属于当前 rank wrapper。
3. 只向该 PGID 发送终止信号。
4. `wait` actor child，确认该 PGID 不再存在，并发布 child-exit receipt。
5. rank wrapper 继续等待场景终态或发布 harness error；不要结束其他 rank。

不要手工按进程名、用户或模糊 PID 范围清理。不要调用 `qdel`。

## 9. 完成边界

本地实现和静态检查完成后，只能报告：

```text
ready for Miyabi validation
```

只有 Spec 02 要求的 Experiment 04 `learner_failure_staggered` cold run 和 Experiment 05 `syncer_failureous` warm run 都取得 reader-valid、完整 runtime evidence，显式 run 汇总和报告完成后，才可以报告 `ready to merge`。
