# 第 9 次实验：验证统一 post-publish rebase

本次实验是配置重置后的第 `9/10` 次完整实验。固定配置 SHA-256 为 `8426a78a6818e47cc443d8939b730355b6649b2810b225de7ffc8c37aed9b96f`。

## 修改

- `rebase_post_publish_delta` 在 proposal 发布后已经看到 successor 时，改为基于刚发布的 proposal 执行零 local-delta rebase。
- 立即可见和 inner-step 后可见的 successor 统一保留 AdamW state，不再因文件系统时序切换到 replace 语义。
- Replace 和 Predict strategy 的 direct-adoption 行为保持不变。

## 验证

- 环境：Miyabi-G 计算节点，job `2562159.opbs`。
- Rebase adoption、Learner control 与 tensor codec 测试：`33 passed in 6.73s`。
- 修改文件 Ruff format 与 lint 检查：通过。

## 完整实验

- 计数：`9/10`。
- source commit：`81d66d979d1a9498559ebe92256b6ce31a78de60`。
- supervisor job：`2562590.opbs`。
- run ID：`plan04_e4_learner_failure_simultaneous_20260822_062134`。
- evidence：`reports/DOING/plan04/artifacts/20260822_062134_e4_learner_failure_simultaneous.json`。
- 状态：`PASS`。
- 训练时间：`911.0433661937714 s`。
- 最终 mean loss：`3.1453217500261963`。
- Merge contributor 数：最小 `4`，平均 `6.24`，最大 `8`。
- 156 个完整 proposal acknowledgement 样本：平均 `6.00 s`，中位数 `6.06 s`，最大值 `19.13 s`。
- 平均版本提交间隔：`33.06 s`。
- 故障 `qdel` 到 replacement launch request 为 `25.74 s`，到 replacement admission 为 `34.54 s`。

本次运行确认统一 rebase 生效：8 个存活 Learner 均执行过零 local-delta rebase，并保留 inner optimizer state；没有再次进入 post-publish replace 分支。训练时间比此前最快的第 6 次减少 `116.85 s`（`11.37%`），比 `normal` 参考慢 `81.65 s`（`9.84%`）。最终 loss 比 `normal` 高 `0.02794`（`0.90%`）；运行通过完整协议门禁，但该差异需要在最后一次实验中继续观察。
