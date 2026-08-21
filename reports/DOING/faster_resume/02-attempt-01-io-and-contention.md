# 第 1 次实验：I/O 与 SQLite contention 优化

本次实验是配置重置后的第 `1/10` 次完整实验。固定配置 SHA-256 为 `8426a78a6818e47cc443d8939b730355b6649b2810b225de7ffc8c37aed9b96f`。

## 修改

- 为 Leader 命名命令增加一次瞬时 `SQLITE_BUSY` 或 `SQLITE_LOCKED` 重试。重试前回滚当前事务，避免 artifact GC 等可重放命令因单次 writer contention 导致 Syncer 退出。
- 将 proposal 张量归约改为流式加载和原地累加，不再同时保留整个 batch 的 proposal 张量。
- 当 compute dtype 与 publish dtype 相同时，成功提交后直接保留已验证的内存状态，不再重新读取刚写入的 outer checkpoint。
- inner-step polling 先比较 `control/latest.json` 的文件签名。只有签名变化时才扫描并验证 fenced control state。
- 启用 inner-step polling 时，proposal 发布后不再额外阻塞等待 2 秒；后续 inner step 负责发现并处理新版本。

这些修改不改变 merge 权重、版本提交顺序、checkpoint 内容或故障注入配置。

## 验证

- 环境：Miyabi-G 计算节点 `mg0031`，interactive job `2559629.opbs`。
- 模块：`nvidia/25.9`、`nv-hpcx/25.9`。
- 核心定向测试：`41 passed in 5.49s`。
- authority 与 Syncer 组合测试：`46 passed in 2.56s`。
- 修改文件 Ruff 检查：通过。
- API reference：已重新生成。

## 完整实验

- 计数：`1/10`。
- source commit：`8353c2c92cf2378e446e4766c4ed310458d1abaa`。
- Supervisor job：`2559737.opbs`。
- run ID：`plan04_e4_learner_failure_simultaneous_20260822_022037`。
- evidence：`reports/DOING/plan04/artifacts/20260822_022037_e4_learner_failure_simultaneous.json`。
- 状态：`PASS`。

## 结果

- 训练时间：`1192.2882840633392 s`，比 `normal` 慢约 `362.89 s`（`43.76%`）。
- 最终 mean loss：`3.076959753781557`，比 `normal` 低约 `0.04043`，未出现质量回退。
- 最终全局版本：25。
- merge contributor 数：最小 7，平均 7.92，最大 8。
- 故障 Learner 的 `qdel` 请求到 replacement admission 用时约 `18.92 s`。
- Syncer 未再出现 SQLite contention 或其他运行时错误。

本次修改恢复了运行正确性并降低了 loss，但速度仍不合格。Telemetry 显示，198 次 proposal 发布到 receipt acknowledgement 的平均等待时间为 `8.25 s`，中位数为 `8.58 s`，最大值为 `25.66 s`。Syncer 在 ingest 阶段对每个约 238 MiB 的 proposal payload 执行两次完整哈希；merge 消费时又执行两次完整哈希。故障 Learner 的旧 proposal 还产生了 778 次 `stale_fence` 扫描。下一轮应删除 ingest 阶段的重复 payload 读取，并只从每个当前 contributor 的 latest pointer 获取待 ingest proposal。
