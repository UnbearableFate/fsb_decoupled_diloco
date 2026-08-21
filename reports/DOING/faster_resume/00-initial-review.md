# Faster resume 配置重置基线

## 目标与约束

- 参照结果：`normal` 运行时间约为 `829.3938558101654 s`，最终 loss 为 `3.1173862690106033`。
- 唯一允许的完整实验：`bash do_experiments/full_protocol/experiment04/submit.sh learner_failure_simultaneous`。
- 完整实验最多执行 10 次。
- 以用户修改后的 `fault_experiment.yaml` 为固定配置；后续不再修改配置。
- 只有大量修改核心逻辑后才运行单元测试。

## 计数重置

- 重置时间：2026-08-22。
- 固定配置 SHA-256：`8426a78a6818e47cc443d8939b730355b6649b2810b225de7ffc8c37aed9b96f`。
- `learner.poll_latest_during_inner_steps=true`。
- 新实验计数：`0/10`。
- `01-cycle-boundary-rebase.md` 记录的是配置重置前的运行，不计入新的 10 次机会。

## 可用历史证据

- 2026-08-12 的历史 `learner_failure_simultaneous` 完成结果为 `1008.2547128200531 s`，最终 loss 为 `3.2886466048657894`。该结果来自旧 commit `a064ef8837ca033db883fe60879c4578b921b09c`，只能用于定位问题，不能证明当前实现的性能。
- 历史运行在 `qdel` 后约 `18.24 s` 将替代 launch request 推进到 `admitted`。这段时间包含进度失活判断、PBS 终态确认、替代作业排队和 admission。
- 当前 `normal` 参照结果来自 commit `461c149c6a1c83045627c7c2a9d2eb1b603ad7f3`。

## 第一次静态发现

配置重置前的 `fault_experiment.yaml` 组合为：

```yaml
learner:
  poll_latest_during_inner_steps: false
  adopt_global_after_upload: true
  global_adoption_strategy: rebase_post_publish_delta
```

修改前，配置验证要求 `rebase_post_publish_delta` 必须同时启用 inner-step polling。因此当前故障配置会在 Supervisor 加载配置时失败，无法进入训练。

这个限制也阻止了低开销的周期边界 rebase。`RebaseGlobalAdoptionStrategy` 已经在 proposal 后保存本地参考权重，但修改前只会在 inner-step polling 发现新版本时消费该参考权重。关闭 inner-step polling 后，参考权重会在下一次发布前被清除，无法保留本地增量。

## 第一轮代码修改

1. 允许 `rebase_post_publish_delta` 关闭 inner-step polling；仍要求 `adopt_global_after_upload=true`。
2. 保留 `predict_post_publish_global` 对 inner-step polling 的要求。
3. 为 rebase 策略增加 cycle-end 最新版本检查。存在新版本时，Learner 在 proposal 发布前把当前周期的本地增量 rebase 到该版本，并保留 optimizer 状态和有效 token 记账。
4. 保持配置文件不变。

预期效果：每个 Learner 每个训练周期只增加一次 latest 检查，不再在 200 个 inner step 中反复读取共享文件系统，同时保留跨周期本地训练增量。

## 定向验证

- 环境：Miyabi-G 计算节点 `mg0010`，interactive job `2559141.opbs`，`select=1:mpiprocs=1`。
- 模块：`nvidia/25.9`、`nv-hpcx/25.9`。
- 命令：`.venv/bin/python -m pytest -q tests/test_adoption_strategy.py tests/harness/test_plan04_experiment.py::test_registry_and_configs_are_the_exact_current_plan04_matrix`。
- 结果：`23 passed in 5.79s`。

## 配置重置前运行提供的诊断证据

配置重置前的运行推进到全局版本 21 后失败。Syncer 在 artifact GC 完成阶段遇到 `sqlite3.OperationalError: database is locked` 并以状态 1 退出。Supervisor 随后等待终态超时。该故障证明 Syncer 的命名命令需要恢复一次瞬时 SQLite writer contention。

该运行还显示两个稳定热路径：

1. Syncer 一次持有全部 proposal 张量再执行归约，并在成功提交后重新读取刚写入的约 1 GB outer checkpoint。
2. 启用 inner-step polling 时，Learner 可以在后续训练步检测新版本；proposal 后额外阻塞 2 秒通常没有发现新版本。
