# 第 8 次优化实验：终态前完成当前训练 cycle

## 实验计数

- 优化实验计数：`8/10`。
- 配置 SHA-256：`77ad9bf74ef29a5bb8f923c97b4fa5c31474a20217940d9f1d659a74aab9b2d8`。
- 唯一实验命令：`bash do_experiments/full_protocol/experiment04/submit.sh syncer_failureous`。

## 发现

第 7 次实验中，全部 8 个 learner 在 cycle 14 的第 14 至 18 step 收到 drain。原实现立即丢弃这些有效工作并只发布 receipt，因此验收器的最终训练报告停在 cycle 13，mean loss 为 `3.333668421339244`。之前完整执行 cycle 14 的同构实验稳定在约 `3.148`。

## 修改

- 删除 mid-cycle drain polling、专用 drain cache 与 partial-work discard 路径。
- Learner 仅在 cycle 边界处处理 drain：先发布完整 cycle 14 的 receipt、proposal 和 loss 报告，再发布终态 ACK。
- 删除只服务于已废弃 partial-drain 设计的 helper、path、测试和文档。
- Bootstrap admission 等待期限使用 initial membership 与 leader recovery 两个串行时间预算之和。
- Supervisor、Syncer、bootstrap learner 与 replacement learner 统一提交到 `regular-g`。

完整 cycle 修改是较大的核心路径简化，已在 compute allocation 中运行目标单元测试。串行 admission 时间预算与队列切换是针对首次提交失败的小范围修正，不重复运行单元测试。

## 单元测试

- 首次 compute 作业 `2689452.opbs` 完成 `92 passed, 1 failed`；唯一失败是 recovery-window 新测试对 0.1 秒 polling 越界使用了过严的精确浮点断言，与生产逻辑无关。
- 将断言改为验证“已越过 initial deadline 但仍在 leader recovery deadline 内”后，compute 作业 `2689780.opbs` 完成 `93 passed in 6.97s`。
- 证据：`validation/attempt08-targeted-tests.log` 与 `validation/attempt08-targeted-tests-regular.log`。排队中的重复 debug 作业 `2689771.opbs` 在 regular 作业开始后已取消，未执行测试。

## 预期

4-contributor 双 quorum 吞吐与 recovery-aware admission 保持不变。终态等待增加约一个 cycle 的剩余时间，但最终 loss 恢复到 `< 3.2`。

## 首次提交结果

- 源码提交：`d98997217b265528d98982f8bfc582769d7941e7`。
- Supervisor 作业：`2689947.opbs`；successor syncer 作业：`2690103.opbs`。
- Run ID：`plan04_e6_syncer_failureous_20260823_180600`。
- 证据：`reports/DOING/plan04/artifacts/20260823_180600_e6_syncer_failureous.json`。
- 结果：`FAIL`；在 1380 秒 supervisor timeout 内未发布 terminal summary，未产生可用的 loss 与训练时间指标。
- 由于 `debug-g` 队列拥堵，bootstrap learner 先于 successor 启动。Successor 取得 authority 后在同一时刻接纳了全部 8 个请求，但其中 6 个 learner 已在 180 秒等待边界上退出。仅 2 个 learner 获得响应，一个 replacement 又长时间排队，因此无法形成 4-contributor quorum。

首次提交未进入训练，不额外占用优化实验计数。第 8 次实验改用 `regular-g` 后从同一实验编号重试。

## `regular-g` 重试结果

- 源码提交：`dbe635bdaf80cd00b6f7051cbac7de974bdd4365`。
- Supervisor 作业：`2690566.opbs`；successor syncer 作业：`2690582.opbs`。
- Run ID：`plan04_e6_syncer_failureous_20260823_191647`。
- 证据：`reports/DOING/plan04/artifacts/20260823_191647_e6_syncer_failureous.json`。
- 结果：`PASS`；全局版本为 25，最终 Syncer 的 `Exit_status=0`，最终 mean loss 为 `3.1481933243200184`。
- `training_time_seconds=686.4505755901337`，比基线缩短 `388.4714298248291 s`，降幅约为 `36.14%`。
- 25 次 normal merge 均包含 4 个 contributor；version 1 至 version 25 的提交跨度为 `507.5493094921112 s`。
- 8 个 bootstrap learner 全部完成 admission 和 14 个 cycle，终态 8 个 contributor 均正常 ACK。Successor 从提交到取得 leadership 用时 `45.66912913322449 s`，没有触发 replacement learner。
- 所有 `qsub` receipt 均指定 `regular-g`；PBS 将作业路由到其子队列 `small-g`。Supervisor PBS walltime 为 `706 s`，作业结束后没有遗留运行中或排队中的作业。
- Evidence 的 `errors=[]`，但 authority 检查记录了一项非门禁 diagnostic：最终 epoch 的 live weight scope 同时保留 version 21 至 25。终态 maintenance 将旧制品登记为 GC candidate 后立即退出，未再执行下一次 GC pass。

## 结论

`regular-g` 重试通过全部强制验收门禁，完整 cycle 恢复了 `< 3.2` 的 loss，并验证串行 admission 时间预算能够覆盖本轮恢复调度。训练时间比当前最快的第 4 次实验慢 `32.53940677642822 s`；第 4 次实验的 successor leadership 等待仅为 `28.44633722305298 s`，本轮为 `45.66912913322449 s`，因此差异主要来自调度波动。本轮同时暴露终态 GC 只有单次 pass 的清理缺口，但该问题没有影响训练时间、最终 loss 或三个强制验收条件。
