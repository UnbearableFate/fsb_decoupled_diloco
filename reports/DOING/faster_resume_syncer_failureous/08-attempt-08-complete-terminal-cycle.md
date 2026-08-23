# 第 8 次优化实验：终态前完成当前训练 cycle

## 实验计数

- 优化实验计数：`8/10`。
- 配置 SHA-256：`4dceb465310170eff9c0bf8555f2d1cf7f5f43e019b5b02561ec6d7491142674`。
- 唯一实验命令：`bash do_experiments/full_protocol/experiment04/submit.sh syncer_failureous`。

## 发现

第 7 次实验中，全部 8 个 learner 在 cycle 14 的第 14 至 18 step 收到 drain。原实现立即丢弃这些有效工作并只发布 receipt，因此验收器的最终训练报告停在 cycle 13，mean loss 为 `3.333668421339244`。之前完整执行 cycle 14 的同构实验稳定在约 `3.148`。

## 修改

- 删除 mid-cycle drain polling、专用 drain cache 与 partial-work discard 路径。
- Learner 仅在 cycle 边界处处理 drain：先发布完整 cycle 14 的 receipt、proposal 和 loss 报告，再发布终态 ACK。
- 删除只服务于已废弃 partial-drain 设计的 helper、path、测试和文档。
- 保留第 7 次实验已验证的 bootstrap recovery 窗口修复。

这是较大的核心路径简化；将在 compute allocation 中运行目标单元测试，再提交正式实验。

## 单元测试

- 首次 compute 作业 `2689452.opbs` 完成 `92 passed, 1 failed`；唯一失败是 recovery-window 新测试对 0.1 秒 polling 越界使用了过严的精确浮点断言，与生产逻辑无关。
- 将断言改为验证“已越过 initial deadline 但仍在 leader recovery deadline 内”后，compute 作业 `2689780.opbs` 完成 `93 passed in 6.97s`。
- 证据：`validation/attempt08-targeted-tests.log` 与 `validation/attempt08-targeted-tests-regular.log`。排队中的重复 debug 作业 `2689771.opbs` 在 regular 作业开始后已取消，未执行测试。

## 预期

4-contributor 双 quorum 吞吐与 recovery-aware admission 保持不变。终态等待增加约一个 cycle 的剩余时间，但最终 loss 恢复到 `< 3.2`。

## 实验结果

待作业完成后补充。
