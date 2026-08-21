# 第 6 次实验：复用 proposal 作为 rebase anchor

本次实验是配置重置后的第 `6/10` 次完整实验。固定配置 SHA-256 为 `8426a78a6818e47cc443d8939b730355b6649b2810b225de7ffc8c37aed9b96f`。

## 上一轮证据

第 5 次实验训练时间为 `1051.5097365379333 s`，最终 mean loss 为 `3.0870198799856006`。每个正常训练周期在发布 bfloat16 proposal 后，`rebase_post_publish_delta` 仍会再次将整个 bfloat16 模型展平为 GPU float32 tensor，保存约 `475 MiB` 的 rebase anchor。该操作复制的是刚刚发布的同一组模型参数。

## 修改

- 直接将 cycle boundary 上已经生成的 bfloat16 proposal tensor 交给 rebase strategy，作为该周期的 reference。
- 删除额外的 GPU float32 模型展平和 anchor 副本。
- Strategy 获取 reference 后，Learner 立即清除临时引用；reference 的生命周期仍由 rebase strategy 独占管理。

模型参数本身为 bfloat16。原实现先把 bfloat16 参数精确转换成 float32 保存，rebase 时继续以 float32 使用；新实现保存原始 bfloat16 proposal，rebase 时再精确转换成 float32。两条路径生成的 float32 reference 逐元素相同，因此不改变 local delta、merge 数学、proposal 字节、版本顺序或故障配置。

## 验证

- 环境：Miyabi-G 计算节点，job `2561735.opbs`。
- Rebase adoption、Learner control、Learner entrypoint 与 tensor codec 测试：`39 passed in 5.32s`。
- 修改文件 Ruff format 与 lint 检查：通过。

## 完整实验

- 计数：`6/10`。
- source commit：`a8e1b6c6f3ac8981b603a4973f5fa44e25549ae4`。
- Supervisor job：`2561757.opbs`。
- run ID：`plan04_e4_learner_failure_simultaneous_20260822_051227`。
- evidence：`reports/DOING/plan04/artifacts/20260822_051227_e4_learner_failure_simultaneous.json`。
- 状态：`PASS`。
- 训练时间：`1027.8980762958527 s`。
- 最终 mean loss：`3.073945663608611`。
- Merge contributor 数：最小 `7`，平均 `7.88`，最大 `8`。
- 197 个完整 proposal acknowledgement 样本：平均 `2.72 s`，中位数 `2.53 s`，最大值 `10.61 s`。
- 故障 `qdel` 到 replacement launch request 为 `17.77 s`，到 replacement admission 为 `30.99 s`。
- Rebase anchor 从 GPU float32 的 `497759232` bytes 降为 CPU bfloat16 的 `248879616` bytes。

相比第 5 次实验，训练时间减少 `23.61 s`（`2.25%`），平均版本提交间隔从 `38.88 s` 降至 `38.22 s`。最终 loss 降低 `0.01307`，且比 `normal` 低 `0.04344`，未出现质量回退。相比 `normal` 参考，训练时间仍慢 `198.50 s`（`23.93%`）。
