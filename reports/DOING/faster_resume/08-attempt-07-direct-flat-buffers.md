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
- 状态：待提交。
