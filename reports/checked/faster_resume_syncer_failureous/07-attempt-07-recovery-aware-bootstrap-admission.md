# 第 7 次优化实验：bootstrap admission 覆盖 leader 恢复窗口

## 实验计数

- 优化实验计数：`7/10`。
- 配置 SHA-256：`4dceb465310170eff9c0bf8555f2d1cf7f5f43e019b5b02561ec6d7491142674`。
- 唯一实验命令：`bash do_experiments/full_protocol/experiment04/submit.sh syncer_failureous`。

## 发现

第 6 次实验中，successor syncer 从提交到取得 leadership 用时 112 秒。5 个稍晚启动的 bootstrap learner 在配置的 120 秒 initial membership deadline 到期时退出，而配置允许 180 秒 leader recovery。该时间边界不一致使一次合法的 syncer 恢复永久损失多数已启动 learner：steady state 从双 quorum 降为单 quorum，终态还需等待 60 秒裁定 hard crash。

## 修改

- Bootstrap learner 的 admission 等待期限取 initial membership deadline 与 leader recovery wait 的较大值。
- Launch-authorized replacement 仍只使用 registration request TTL；本轮不改变动态扩容的失败边界。
- 扩充 learner entrypoint 测试，固定 bootstrap 请求在 initial deadline 之后、leader recovery deadline 之前仍可得到 admission。

这是小范围时间边界修复，不改变训练、merge、token accounting 或 authority 数据。按任务约束不运行单元测试；提交前执行 Python 编译和静态检查。

## 预期

即使 successor 排队超过 30 秒，全部 8 个 bootstrap learner 仍能在恢复窗口内被接纳。恢复后的 backlog 应重新形成连续两组 4-contributor merge，避免第 6 次实验的 38 秒单 quorum 间隔以及终态 hard-crash deadline。

## 实验结果

- 源码提交：`32faa786039f61eb69968b7985229b53960e694d`。
- Supervisor 作业：`2688313.opbs`；successor syncer 作业：`2688414.opbs`。
- Run ID：`plan04_e6_syncer_failureous_20260823_162607`。
- 证据：`reports/DOING/plan04/artifacts/20260823_162607_e6_syncer_failureous.json`。
- 结果：`FAIL`；version 与 syncer 正常退出门禁通过，但最终 mean loss 为 `3.333668421339244`，未满足 `< 3.2`。
- `training_time_seconds=813.533935546875`。
- 25 次 normal merge 均为 4 contributors；v1 至 v25 跨度为 `507.71868324279785 s`，平均间隔为 `21.154945135116577 s`。
- Successor 从提交到取得 leadership 用时 `145.717 s`。全部 8 个 bootstrap learner 跨过原 120 秒边界并成功完成 admission，证明本轮恢复窗口修复生效。
- v25 后仅 `0.141 s` 发布 drain。全部 8 个 learner 在 cycle 14 的第 14 至 18 step 观察到 drain 并发布 receipt-only cycle，终态没有 hard-crash 等待。

## 结论

恢复窗口修改消除了调度延迟造成的 learner 流失，并恢复约 21 秒的双 quorum 平均节奏。不过，本轮首次让全部 learner 稳定命中 mid-cycle drain，也证明该优化与当前 loss 门禁不相容：receipt-only cycle 丢弃 cycle 14 的训练报告，验收器只能使用 cycle 13 的 mean loss `3.333668421339244`；此前完成 cycle 14 的同构 4-contributor 实验约为 `3.148`。下一轮应删除不再适用的 mid-cycle partial-drain 设计，让当前 cycle 完整结束后再 ACK，同时保留已验证的 admission 恢复修复。
