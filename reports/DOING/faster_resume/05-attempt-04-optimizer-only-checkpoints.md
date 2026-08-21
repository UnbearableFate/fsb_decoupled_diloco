# 第 4 次实验：去除 outer checkpoint 中的重复权重

本次实验是配置重置后的第 `4/10` 次完整实验。固定配置 SHA-256 为 `8426a78a6818e47cc443d8939b730355b6649b2810b225de7ffc8c37aed9b96f`。

## 上一轮证据

第 3 次实验训练时间为 `1094.2113423347473 s`，最终 mean loss 为 `3.075432458575815`。每次 merge 都发布约 `475 MiB` 的 global weights 和约 `950 MiB` 的 outer checkpoint。Outer checkpoint 同时保存 theta 和 Nesterov momentum，其中 theta 与 global weights 是完全重复的字节内容。Commit 验证和 Syncer 恢复还会再次读取该副本。

同时，`DynamicCapacityService.tick` 虽以 `scheduler_reconcile_interval_seconds` 限制 capacity observation，却在间隔判定前每轮调用 PBS reconciliation。存在活跃 replacement launch request 时，这会使 Syncer 在同一调度窗口内重复启动 `qstat`。

## 修改

- Outer checkpoint 只序列化 optimizer state，不再重复序列化 theta。
- Global weight artifact 是 theta 内容的唯一存储位置。Outer checkpoint 通过 safetensors metadata 绑定同一 `theta_sha256`，publication intent 保证两个 artifact 原子成对提交。
- Commit 仍对 global weights 的实际 theta 字节计算内容摘要，并验证 outer checkpoint 的完整字节身份、safetensors 结构和 theta metadata 绑定。Outer checkpoint 必须包含 `step`，且不得包含旧 `theta` 副本。
- Syncer 恢复时分别读取唯一 global theta 和 optimizer-only state。Genesis 及普通 merge 在 compute dtype 与 publish dtype 相同时继续复用已验证的内存状态。
- PBS launch reconciliation 按配置的 scheduler interval 限流。新建的 service 在 leader failover 后仍立即执行首次恢复扫描，operator request 也不受限流影响。
- 删除双重 `weight_theta_sha256`/`optim_theta_sha256` 接口，publication 只保留一个 `theta_sha256`。

对当前 GPT-2/Nesterov 实验，该修改将每个 outer artifact 从约 `950 MiB` 减少到约 `475 MiB`，将每个版本的 checkpoint pair 总量从约 `1.39 GiB` 减少到约 `0.93 GiB`。Merge 数学、optimizer state、proposal 内容、版本顺序和故障配置均不变。

## 验证

- 环境：Miyabi-G 计算节点，job `2561078.opbs`。
- Outer optimizer、tensor codec、merge、adoption、publication、object store、authority、dynamic capacity 与 Syncer 组合测试：`271 passed in 11.22s`。
- 修改文件 Ruff format 与 lint 检查：通过。
- API reference：已重新生成。

## 完整实验

- 计数：`4/10`。
- source commit：`d3052d2d0c91ec8d3ac35b2fa812e58e21cbe80d`。
- Supervisor job：`2561140.opbs`。
- run ID：`plan04_e4_learner_failure_simultaneous_20260822_042025`。
- evidence：`reports/DOING/plan04/artifacts/20260822_042025_e4_learner_failure_simultaneous.json`。
- 状态：`PASS`。
- 训练时间：`1086.603410243988 s`。
- 最终 mean loss：`3.090974852219224`。
- Merge contributor 数：最小 `7`，平均 `7.8`，最大 `8`。
- 195 个完整 proposal acknowledgement 样本：平均 `5.20 s`，中位数 `5.03 s`，最大值 `12.13 s`。
- 故障 `qdel` 到 replacement launch request 为 `31.29 s`，到 replacement admission 为 `41.29 s`。
- 实际 optimizer-only artifact 大小为 `497759496 bytes`；上一轮为 `995518808 bytes`。

相比第 3 次实验，训练时间减少 `7.61 s`（`0.70%`）。可配对的 merge collection finish 到 version commit 时间从约 `6.31 s` 降至约 `4.54 s`，但 replacement admission 受调度波动影响，比第 3 次慢 `8.65 s`。最终 loss 比第 3 次高 `0.01554`，但仍比 `normal` 低 `0.02641`，未出现明显质量回退。相比 `normal` 参考，训练时间仍慢 `257.21 s`（`31.01%`）。
