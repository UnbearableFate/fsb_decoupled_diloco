# 第 3 次实验：批量 ingest 与单次 publication 验证

本次实验是配置重置后的第 `3/10` 次完整实验。固定配置 SHA-256 为 `8426a78a6818e47cc443d8939b730355b6649b2810b225de7ffc8c37aed9b96f`。

## 上一轮证据

第 2 次实验训练时间为 `1158.8006238937378 s`，最终 mean loss 为 `3.077849073242396`。单次 artifact 读取删除了历史 proposal 扫描，但 198 次 proposal acknowledgement 的平均等待时间仍为 `7.19 s`。Syncer 每次调用只接收一个 current pointer；每次接收之间还会经过 capacity 检查和 scan interval。

Publication 路径仍有两类重复 I/O：新 immutable bytes 写入后会重新读取临时文件计算 SHA-256；commit verification 会读取 checkpoint、映射 safetensors，再次读取并重新计算 SHA-256。

## 修改

- `_ingest_proposals` 在一次调用中按 pending quorum 优先级接收全部 current pointer，不再在接收一个 proposal 后提前返回。
- immutable byte publisher 对内存中的不可变 bytes 计算 SHA-256，并只写入临时文件一次。删除不再使用的通用 writer publication 接口。
- Learner proposal safetensors 先序列化为内存 bytes，再进入单次写入路径，避免写入后的完整文件回读。
- commit verification 在稳定文件描述符上读取并验证一次 checkpoint，然后从该内存快照解析 safetensors、metadata 和 theta identity。
- Learner、Syncer 和恢复路径继续使用同一严格的 size、SHA-256、文件身份和 theta 校验。

这些修改不改变 merge 数学、checkpoint 内容、proposal 内容、版本顺序或故障配置。

## 验证

- 环境：Miyabi-G 计算节点，job `2560751.opbs`。
- Syncer、publication、artifact、authority、tensor codec 与 merge 测试：`234 passed in 8.47s`。
- 修改文件 Ruff format 与 lint 检查：通过。
- API reference：已重新生成。

## 完整实验

- 计数：`3/10`。
- 状态：待提交。
