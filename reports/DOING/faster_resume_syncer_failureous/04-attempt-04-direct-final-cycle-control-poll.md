# 第 4 次优化实验：最后一轮直接探测 fenced control

## 实验计数

- 优化实验计数：`4/10`。
- 配置 SHA-256：`4dceb465310170eff9c0bf8555f2d1cf7f5f43e019b5b02561ec6d7491142674`。
- 唯一实验命令：`bash do_experiments/full_protocol/experiment04/submit.sh syncer_failureous`。

## 发现

第 3 次实验确认，依赖 `control/latest.json` inode signature 的低成本唤醒没有在共享文件系统上及时可见。Learner 已在 base version 24 开始 cycle 14；version 25 和 drain 约 2 秒后发布，但 learner 仍完成全部 200 个 inner step。该路径的 steady-state 缓存优化适合普通 latest adoption，不适合作为终态低延迟保证。

当前配置以 global version 25 为唯一自动关闭目标。当 learner 的 base version 已达到 24 时，下一次提交即可触发关闭。在此之前继续使用 fixed-cache signature；从 version 24 开始，每 2 个 inner step 直接读取并验证 current epoch 的 fenced control。这样只在最后一轮引入较重的控制读取，并消除对 repairable cache 可见时延的依赖。

## 修改

- 抽取 fenced current control 的 latest、drain 和 terminal 判定，使 cache-change 路径和直接读取路径使用同一逻辑。
- 当 `base_version + 1` 已达到配置的全局目标时，inner poll 直接读取 current control。
- 其他版本仍使用现有 latest-cache signature，稳态轮询开销不变。
- 第 3 次实验加入的 balanced partial receipt 和 terminal ACK 路径保持不变。

本次是对已有终态路径的小范围触发条件修正。按任务约束不重复运行单元测试；提交前执行 Python 编译和静态检查。

## 预期

Learner 应在 version 25 的 drain 发布后 2 个 inner step 左右记录 `terminal_drain_observed_during_cycle`，发布 receipt-only cycle 14，并快速完成 ACK。最终 applied token 和 loss 应与第 2、3 次实验相同。

## 实验结果

待作业完成后补充。
