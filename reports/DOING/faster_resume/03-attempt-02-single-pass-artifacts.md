# 第 2 次实验：单次 artifact 读取

本次实验是配置重置后的第 `2/10` 次完整实验。固定配置 SHA-256 为 `8426a78a6818e47cc443d8939b730355b6649b2810b225de7ffc8c37aed9b96f`。

## 上一轮证据

第 1 次实验训练时间为 `1192.2882840633392 s`。198 次 proposal 发布到 receipt acknowledgement 的平均等待时间为 `8.25 s`，中位数为 `8.58 s`。Syncer 对每个约 238 MiB 的 proposal payload 在 ingest 和 merge 阶段重复执行完整文件读取；故障 Learner 的历史 proposal 还触发了 778 次 `stale_fence` 扫描。

## 修改

- proposal ingest 只提交经过严格解析并与 receipt、contributor fence 对齐的元数据。Payload 字节在 proposal 被选入 merge 后才执行 point-of-use 验证。
- Syncer 只读取每个当前 contributor 的 `updates/latest/<key>.json` pointer，不再扫描全部历史 proposal JSON。
- artifact reader 在稳定文件描述符上读取并计算一次 SHA-256，然后从已验证的内存快照反序列化 safetensors。该路径替代“读取并哈希、映射反序列化、再次读取并哈希”的多次文件访问。
- 缺失、损坏或身份不匹配的已选 payload 仍由 merge 失败路径标记为 invalid update，并释放 selection batch。
- 删除只服务于 ingest-time payload 验证的异常类型、验证函数和旧测试。

这些修改不改变 proposal 内容、merge 数学、版本顺序、checkpoint 字节或故障配置。

## 验证

- 环境：Miyabi-G 计算节点。
- 首轮定向测试：job `2560301.opbs`，`43 passed in 5.53s`。
- 扩展 authority、Syncer、artifact、tensor codec 与 merge 测试：job `2560331.opbs`，`238 passed in 8.18s`。
- 修改文件 Ruff format 与 lint 检查：通过。
- API reference：已重新生成。

## 完整实验

- 计数：`2/10`。
- 状态：待提交。
