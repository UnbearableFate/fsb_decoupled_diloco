# 第 2 次优化实验：把双 quorum backlog 拆成连续提交

## 实验计数

- 优化实验计数：`2/10`。
- 配置 SHA-256：`4dceb465310170eff9c0bf8555f2d1cf7f5f43e019b5b02561ec6d7491142674`。
- 唯一实验命令：`bash do_experiments/full_protocol/experiment04/submit.sh syncer_failureous`。

## 发现

基线和第 1 次优化实验都显示，主要耗时不是后继 Syncer 启动，而是每个全局版本等待一轮 200-step learner cycle。第 1 次实验的 25 次 merge 全部同时取得 8 个 proposal。当前选择逻辑把这 8 个 proposal 合并为一个全量 batch，只推进一个全局版本；下一版本必须再等待 learner 完成一轮训练。

当 pending backlog 已经包含至少两个完整 quorum 时，单个全量 batch 没有利用 backlog 中可立即执行第二次提交的条件。权威数据库已经按 selection credit 和 service version 提供公平、确定的候选顺序，因此可以先选择一个最小 quorum，再在下一次循环选择保留的完整 quorum。

## 修改

- 当 pending proposal 数不少于 `2 * quorum_min` 时，本次 normal merge 的 `quorum_max` 收窄为 `quorum_min`。
- 当 backlog 不足两个完整 quorum 时，继续使用配置中的 `quorum_max`，保留现有 grace-window 聚合行为。
- 增加聚焦测试，固定 7 个 pending proposal 保持宽 batch、8 个及以上 pending proposal 保留第二个完整 quorum 的策略。

本次修改只调整 normal merge 的 batch 宽度，不改变候选公平排序、staleness 权重、checkpoint 提交、故障恢复或终态协议。修改范围较小，按任务约束不运行单元测试；提交前执行 Python 编译和静态检查。

## 预期

当前配置的 `quorum_min=4`、`quorum_max=8`。当 8 个 learner 同步提交时，Syncer 应连续完成两个 4-contributor merge，使 25 个全局版本约需 13 轮 learner cycle，而不是 25 轮。总 applied token 数会随 batch 宽度下降，因此本轮必须以完整实验确认最终平均 loss 仍严格小于 `3.2`。

## 实验结果

待作业完成后补充。
