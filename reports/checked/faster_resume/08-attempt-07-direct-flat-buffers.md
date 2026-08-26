# 第 7 次实验：直接填充 flat tensor

本次实验是配置重置后的第 `7/10` 次完整实验。固定配置 SHA-256 为 `8426a78a6818e47cc443d8939b730355b6649b2810b225de7ffc8c37aed9b96f`。

## 上一轮证据

第 6 次实验训练时间为 `1027.8980762958527 s`，最终 mean loss 为 `3.073945663608611`。平均版本提交间隔已降至 `38.22 s`，但 Learner 每个周期仍通过“逐参数转换为临时 tensor，再 `torch.cat`”生成 proposal；每次 inner-step rebase 也先在 CPU 上拼接完整 global theta，再把完整结果复制到 GPU。两条路径都会生成一个可避免的全量中间 tensor。

## 修改

- `flatten_trainable_params` 按 parameter index 一次分配最终 flat tensor，逐参数直接复制到目标 slice。删除临时 chunk 列表和最终 `torch.cat` 全量复制。
- Global weight loader 完成 artifact、metadata、顺序、shape、numel 和 dtype 验证后，一次分配目标 device/dtype 的 flat tensor，逐 tensor 直接复制。Learner rebase 不再先拼接 CPU float32 theta，模型替换也不再建立 CPU flat 中间结果。
- 删除未使用的 `flatten_trainable_params(dtype=None)` 表达；该接口只接受明确的目标 dtype，并保留 float32 默认值。

目标 flat tensor 的 parameter 顺序、offset、目标 dtype 和逐元素转换规则不变，因此 proposal 字节、global model 值、rebase 数学、版本顺序和故障配置均不变。

## 验证

- 环境：Miyabi-G 计算节点，job `2561972.opbs`。
- Parameter index、tensor codec、rebase adoption、merge 与 Learner control 测试：`44 passed in 5.46s`。
- 修改文件 Ruff format 与 lint 检查：通过。

## 完整实验

- 计数：`7/10`。
- source commit：`f45aff4b0e5b4f5ec2a3e9a76891261042105de7`。
- Supervisor job：`2562004.opbs`。
- run ID：`plan04_e4_learner_failure_simultaneous_20260822_053440`。
- evidence：`reports/DOING/plan04/artifacts/20260822_053440_e4_learner_failure_simultaneous.json`。
- 状态：`PASS`。
- 训练时间：`1080.138676404953 s`。
- 最终 mean loss：`3.108208609502763`。
- Merge contributor 数：最小 `7`，平均 `7.72`，最大 `8`。
- 193 个完整 proposal acknowledgement 样本：平均 `4.75 s`，中位数 `4.03 s`，最大值 `14.09 s`。
- 故障 `qdel` 到 replacement launch request 为 `23.78 s`，到 replacement admission 为 `34.09 s`。

直接 buffer 路径本身生效：132 个可配对的“inner-step rebase 完成到下一次 proposal 发布”样本，平均值从第 6 次实验的 `30.79 s` 降至 `29.88 s`，中位数从 `30.95 s` 降至 `30.05 s`。但是，本次运行有 3 个 Learner 在 proposal acknowledgement 后已经看到新版本，共触发 61 次 post-publish direct adoption。该分支会重建 AdamW state，后续周期约为 `35–37 s`；它还形成落后后继续重建 state 的反馈。最终平均版本提交间隔升至 `39.90 s`，总训练时间比第 6 次增加 `52.24 s`。最终 loss 仍比 `normal` 低 `0.00918`，没有超过参考 loss，但本次不是当前最快结果。
