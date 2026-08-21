# 配置重置前实验：cycle-boundary rebase

本次运行使用 `poll_latest_during_inner_steps=false`，不计入修改后配置的 10 次实验机会。

## 静态发现

`fault_experiment.yaml` 关闭 inner-step polling，但选择 `rebase_post_publish_delta`。修改前的配置验证拒绝该组合；即使跳过验证，rebase anchor 也无法在下一个周期被消费。

## 修改

- commit：`f317a5c2cf8f80c448dac89c06bcbc10d0ff4131`
- 配置文件：未修改。
- 允许 rebase 策略关闭 inner-step polling。
- 在 cycle end 检查一次最新全局版本，并在发布 proposal 前 rebase 本地增量。
- `predict_post_publish_global` 仍要求 inner-step polling。

## 验证

- 定向单元测试：`23 passed in 5.79s`。
- PBS 脚本：`bash -n` 通过。
- group directive：所有待提交 PBS 脚本均为 `#PBS -W group_list=xg24i002`。
- walltime：保留 `00:25:00`。历史故障运行耗时约 `1008.25 s`，近期 normal 运行最高出现过约 `1137.25 s`；25 分钟为启动和终止波动保留了必要余量。

## 实验提交

- 次数：配置重置前，不计数
- Supervisor job：`2559167.opbs`
- run ID：`plan04_e4_learner_failure_simultaneous_20260822_012430`
- evidence：`reports/DOING/plan04/artifacts/20260822_012430_e4_learner_failure_simultaneous.json`
- 状态：失败。

## 结果

- Supervisor evidence：`FAIL`。
- 终止原因：`TimeoutError: Full Protocol run did not publish terminal summary`。
- 已提交全局版本：21。
- Syncer job `2559170.opbs` 在运行 `00:17:45` 后以 `Exit_status=1` 退出。
- 直接故障：artifact GC 调用 `complete_artifact_gc` 时发生 `sqlite3.OperationalError: database is locked`。
- 故障注入成功：Learner job `2559171.opbs` 的 `qdel` 返回 0。
- 自动补充成功：replacement job `2559184` 最终进入 `admitted`；从 `qdel` 请求到 replacement admission 约为 `46.43 s`。
- 失败前各存活 Learner 的最后一次 proposal loss 为 `3.0804`～`3.0826`。运行没有终态，因此不能把这些值报告为最终 loss。
- evidence：`reports/DOING/plan04/artifacts/20260822_012430_e4_learner_failure_simultaneous.json`。
