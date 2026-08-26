# 第 10 次实验：每 3 个 inner steps 探测一次 latest

本次实验是配置重置后的第 `10/10` 次完整实验。固定配置 SHA-256 为 `8426a78a6818e47cc443d8939b730355b6649b2810b225de7ffc8c37aed9b96f`。

## 上一轮证据

第 9 次实验训练时间为 `911.0433661937714 s`，最终 mean loss 为 `3.1453217500261963`，平均版本提交间隔为 `33.06 s`。统一 post-publish rebase 消除了由 direct adoption 引起的 AdamW state 重建，并将训练时间降至当前最优值。

剩余开销主要包括每个 inner optimizer step 对共享 `latest.json` inode 的探测、checkpoint payload 在 prepare 后的重复 SHA-256 计算，以及 outer optimizer 对完整 flat tensor 的可避免分配。

## 修改

- 保持 `poll_latest_during_inner_steps=true`，新增默认值 `learner.inner_poll_interval_steps=3`。Learner 在一个 cycle 的第 `3、6、9……` 个已完成 optimizer step 后探测 `latest.json`。
- Cycle 的最后一步不重复执行 inner-step 探测，由紧接着执行的 cycle-end 检查负责。Post-publish 和 cycle-end 检查不受 step 间隔限制。
- `learner.post_publish_latest_poll_seconds=0.2` 只控制 post-publish 阻塞等待期间的轮询，不再复用于 inner-step 限频。
- Weight 和 optimizer payload 在 authority prepare 前各计算一次 SHA-256；不可变文件发布复用同一 payload 的已知 digest，不再重复遍历完整字节串。
- Outer optimizer 仅在函数内部创建的私有 clone 上执行原地更新，减少完整 flat tensor 分配；调用方输入和 optimizer state 仍不被修改。
- Formal scenario oracle 的 `expected_quorum_max` 从过期值 `4` 修正为固定配置中的 `8`，避免有效的 5–8 contributor merge 被错误报告为异常。

以上修改不改变 proposal、global weight、outer optimizer 数学、故障配置或 `inner-step polling` 的启用状态。

## 验证

- 环境：Miyabi-G 计算节点。
- Publication 与 outer optimizer 优化，job `2562655.opbs`：`157 passed in 7.97s`。
- Step-based polling、配置验证、Plan 04 oracle 与 adoption strategy，job `2613230.opbs`：`90 passed in 5.13s`。
- 修改文件 Ruff format 与 lint 检查：通过。

## 首次提交未进入 workload

Supervisor job `2563049.opbs` 启动后，Syncer 和 8 个 Learner 均因 `debug-g` 的 16 节点 top-job reservation 无法启动。Supervisor 触发 `RuntimeError: learner fault boundary has no admitted bootstrap learner`，随后成功取消全部 9 个子任务。该次提交没有进入 workload，因此没有产生训练时间和 final loss。

## 完整实验结果

- 计数：`10/10`。
- source commit：`193eae34266f357599f55b28d92e2a08305c1571`。
- Supervisor job：`2613374.opbs`。
- run ID：`plan04_e4_learner_failure_simultaneous_20260823_000932`。
- evidence：`reports/DOING/plan04/artifacts/20260823_000932_e4_learner_failure_simultaneous.json`。
- 状态：`PASS`，evidence `errors=[]`。
- 训练时间：`1074.726006269455 s`。
- 最终 mean loss：`3.0756848837062716`。
- Merge contributor 数：最小 `7`，平均 `7.92`，最大 `8`。
- 198 个完整 proposal acknowledgement 样本：平均 `4.60 s`，中位数 `4.04 s`，最大值 `9.56 s`。
- 平均版本提交间隔：`40.11 s`。
- 故障 `qdel` 到 replacement launch request 为 `11.23 s`，到 replacement admission 为 `19.31 s`。

第 10 次实验比第 9 次慢 `163.68 s`（`17.97%`），但最终 loss 降低 `0.06964`。与 `normal` 参考相比，训练时间增加 `245.33 s`（`29.58%`），最终 loss 降低 `0.04170`（`1.34%`）。本次运行的 merge contributor 数接近 8，版本提交间隔为 `40.11 s`。十次实验中的最快有效结果仍为第 9 次的 `911.0433661937714 s`，而第 10 次提供了更低的最终 loss。
