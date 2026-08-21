# 第 5 次实验：消除 artifact 与 proposal 热路径的全量副本

本次实验是配置重置后的第 `5/10` 次完整实验。固定配置 SHA-256 为 `8426a78a6818e47cc443d8939b730355b6649b2810b225de7ffc8c37aed9b96f`。

## 上一轮证据

第 4 次实验训练时间为 `1086.603410243988 s`，最终 mean loss 为 `3.090974852219224`。Optimizer-only checkpoint 将可配对的 merge publication 阶段从约 `6.31 s` 降至约 `4.54 s`，但每个 Learner 周期仍需发布约 `237 MiB` proposal，Syncer 和 Learner 还会频繁读取 `237–475 MiB` 的 safetensors artifact。

已验证 artifact reader 使用预分配 `bytearray`接收所有分块，最后再转换为 `bytes`，因此每次读取会额外复制一次完整 artifact。Tensor 内容摘要还通过 NumPy `tobytes()` 生成另一个完整副本。Learner 则先将 bfloat16 模型展平为 float32 CPU tensor，然后再转回 bfloat16 写入 proposal。

## 修改

- Artifact reader 保留每个 `pread` 返回的 immutable bytes chunk，完成单次 SHA-256 和文件身份校验后，使用一次 `bytes.join` 生成 safetensors 输入。删除 `bytearray -> bytes` 的第二次全量复制。
- Tensor 内容摘要直接将 contiguous NumPy buffer 传给 `hashlib`，不再调用 `tobytes()`。摘要字节和结果不变。
- Authority 在 commit 时仍对 global theta 的实际内容计算摘要。后续 consumer 已经校验 authority 绑定的完整 artifact SHA-256、safetensors schema 和内部 theta metadata，因此删除每次 global load 对同一 theta 的重复内容摘要。
- Learner 按 `io.tensor_dtype=bfloat16` 直接将模型参数展平到 CPU proposal tensor，不再中间生成 float32 副本。当前模型本身为 bfloat16，因此 proposal 字节与先转 float32 再转回 bfloat16 完全一致。

这些修改不改变 merge 数学、checkpoint 字节、proposal 字节、版本顺序或故障配置。

## 验证

- 环境：Miyabi-G 计算节点，job `2561422.opbs`。
- Tensor codec、parameter index、merge、adoption、object store、publication、authority、Syncer 与 Learner control 测试：`193 passed in 6.72s`。
- 修改文件 Ruff format 与 lint 检查：通过。

## 完整实验

- 计数：`5/10`。
- source commit：`294e6e23c21f736fe0d517d5d2327d96162976c8`。
- Supervisor job：`2561439.opbs`。
- run ID：`plan04_e4_learner_failure_simultaneous_20260822_044639`。
- evidence：`reports/DOING/plan04/artifacts/20260822_044639_e4_learner_failure_simultaneous.json`。
- 状态：`PASS`。
- 训练时间：`1051.5097365379333 s`。
- 最终 mean loss：`3.0870198799856006`。
- Merge contributor 数：最小 `6`，平均 `7.76`，最大 `8`。
- 194 个完整 proposal acknowledgement 样本：平均 `3.53 s`，中位数 `3.03 s`，最大值 `15.60 s`。
- 故障 `qdel` 到 replacement launch request 为 `23.56 s`，到 replacement admission 为 `36.36 s`。

相比第 4 次实验，训练时间减少 `35.09 s`（`3.23%`）。平均版本提交间隔从 `40.60 s` 降至 `38.88 s`；可配对的 merge collection finish 到 version commit 从 `4.54 s` 降至 `4.30 s`。最终 loss 比第 4 次降低 `0.00395`，且比 `normal` 低 `0.03037`，未出现质量回退。相比 `normal` 参考，训练时间仍慢 `222.12 s`（`26.78%`）。
