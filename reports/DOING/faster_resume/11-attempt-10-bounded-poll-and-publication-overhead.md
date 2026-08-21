# 第 10 次实验：限制 polling 频率并减少发布开销

本次实验是配置重置后的第 `10/10` 次完整实验。固定配置 SHA-256 为 `8426a78a6818e47cc443d8939b730355b6649b2810b225de7ffc8c37aed9b96f`。

## 上一轮证据

第 9 次实验训练时间为 `911.0433661937714 s`，最终 mean loss 为 `3.1453217500261963`，平均版本提交间隔为 `33.06 s`。统一 post-publish rebase 消除了由 direct adoption 引起的 AdamW state 重建，并将训练时间降至当前最优值。

剩余开销主要包括每个 inner optimizer step 对共享 `latest.json` inode 的探测、checkpoint payload 在 prepare 后的重复 SHA-256 计算，以及 outer optimizer 对完整 flat tensor 的可避免分配。

## 修改

- 保持 `poll_latest_during_inner_steps=true`，但将 inner-step 探测限制为配置中的 `0.2 s` cadence。Post-publish 和 cycle-end 检查仍不受限，新版本检测额外延迟最多为 `0.2 s`。
- Weight 和 optimizer payload 在 authority prepare 前各计算一次 SHA-256；不可变文件发布复用同一 payload 的已知 digest，不再重复遍历完整字节串。
- Outer optimizer 仅在函数内部创建的私有 clone 上执行原地更新，减少完整 flat tensor 分配；调用方输入和 optimizer state 仍不被修改。

以上修改不改变 proposal、global weight、outer optimizer 数学、故障配置或 `inner-step polling` 的启用状态。

## 验证

- 环境：Miyabi-G 计算节点，job `2562655.opbs`。
- Outer optimizer、不可变发布、tensor codec、rebase adoption、Learner control 与 Syncer composition 测试：`157 passed in 7.97s`。
- 修改文件 Ruff format 与 lint 检查：通过。

## 完整实验

- 计数：`10/10`。
- source commit：`39f96e4caf0a4dc6fe1d29a628e54a227e69ff1a`。
- supervisor job：`2563049.opbs`。
- run ID：`plan04_e4_learner_failure_simultaneous_20260822_070939`。
- evidence：`reports/DOING/plan04/artifacts/20260822_070939_e4_learner_failure_simultaneous.json`。
- 状态：`FAIL`，没有进入有效 workload，未产生训练时间或 final loss。
- 失败原因：supervisor 启动后，Syncer 和 8 个 Learner 均因 `debug-g` 的 16 节点 top-job reservation 无法启动，触发 `RuntimeError: learner fault boundary has no admitted bootstrap learner`。这是调度容量导致的启动失败，不能用于判断本轮代码的性能或质量。
- 清理：supervisor 已成功取消它拥有的全部 9 个子任务；复核时没有遗留未完成任务。

因此，十次机会中的最快有效结果仍为第 9 次实验：`911.0433661937714 s`，最终 mean loss 为 `3.1453217500261963`。第 10 次修改已通过针对性测试，但没有获得完整实验测量值。
