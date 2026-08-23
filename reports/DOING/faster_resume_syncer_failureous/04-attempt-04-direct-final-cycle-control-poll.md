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

- source commit：`5a39d7826c38b0993b8f482c6661cd5960bb2050`。
- Supervisor job：`2679557.opbs`，`Exit_status=0`，PBS walltime 为 `675 s`。
- 后继 Syncer job：`2679718.opbs`，`Exit_status=0`，PBS walltime 为 `538 s`。
- run ID：`plan04_e6_syncer_failureous_20260823_140810`。
- evidence：`reports/DOING/plan04/artifacts/20260823_140810_e6_syncer_failureous.json`。
- evidence 状态：`PASS`，`errors=[]`。
- 训练时间：`653.9111688137054 s`。
- 最终平均 loss：`3.1481750958971677`。
- 25 次 merge 均包含 4 个 contributor。
- version 1 到 version 25 的提交跨度：`493.03431224823 s`；平均提交间隔为 `20.54309634367625 s`。

本轮仍没有 learner 记录 `terminal_drain_observed_during_cycle`。version 25 提交到终态数据库完成用时 `34.187337160110474 s`，未缩短终态路径。原因不是 fenced control 不可见，而是 `rebase_post_publish_delta` 只在持有 post-publish rebase anchor 时返回 `wants_inner_poll=true`；cycle 13 在采用 version 24 后清除了 anchor，因此 cycle 14 没有进入包围直接终态探测的 strategy polling 分支。

本轮总训练时间是目前最短值，比第 2 次实验短 `129.19585275650024 s`。但该差异不能归因于本次终态修改：后继 Syncer 从提交到取得 leadership 只需 `28.44633722305298 s`，而第 2 次实验为 `79.74083113670349 s`；version 提交跨度也只比第 2 次实验短 `10.504446268081665 s`。因此本轮主要受调度和运行波动影响，终态优化本身尚未生效。

下一轮应把接近全局目标时的 terminal poll 从 adoption strategy 条件中移出，始终按 inner-step 调度执行；普通 latest adoption 仍由 strategy 条件控制。本次记录了 1 次瞬时 `proposal_ingest_rejected` 和 1 次瞬时 `terminal_ack_rejected`，后续均正常处理。
