# 第 3 次优化实验：在 inner cycle 内响应终态 drain

## 实验计数

- 优化实验计数：`3/10`。
- 配置 SHA-256：`4dceb465310170eff9c0bf8555f2d1cf7f5f43e019b5b02561ec6d7491142674`。
- 唯一实验命令：`bash do_experiments/full_protocol/experiment04/submit.sh syncer_failureous`。

## 发现

第 2 次实验中，version 25 提交后仍需 `34.82138442993164 s` 才完成终态数据库。Learner 在 proposal 被摄取后即可开始下一轮 200-step cycle；当其中一个 quorum 推进到 version 25 时，已经开始新 cycle 的 learner 只在 cycle 边界读取 drain，因而执行了一轮不会再被 merge 的训练。

Learner 已按 `inner_poll_interval_steps=2` 探测 repairable `control/latest.json` 的文件签名。可以让 Syncer 发布 drain 时原子替换相同内容的 latest cache，以唤醒现有探测，不增加训练稳态中的共享文件系统轮询次数。Learner 随后读取并验证 epoch-fenced control，而不是信任 fixed cache。

## 修改

- Syncer 发布 durable epoch-fenced drain 后，原子替换内容不变的 repairable latest cache，作为一次非权威唤醒信号。
- Learner 在 latest cache 变化后同时读取 fenced latest、drain 和 terminal control。
- Learner 在 inner cycle 中观察到 drain 时，将已完成 optimizer step 的 token 记为 local-discarded，发布一个连续的 receipt-only partial cycle，再按现有协议发布 terminal ACK。
- 增加 partial-cycle token balance 和 drain wake-up 的聚焦测试。
- 删除只返回 newer latest、无法携带 terminal control 的单用途 helper。

这是 learner 终态和 token accounting 的核心路径修改。提交完整实验前，在 Miyabi compute allocation 中运行相关单元测试。

聚焦单元测试 job `2677560.opbs` 在 Miyabi compute node 上正常退出，PBS walltime 为 `6 s`；token accounting、learner control、terminal service 和 Syncer composition 共 `64 passed in 4.43s`。测试日志位于 `reports/DOING/faster_resume_syncer_failureous/validation/attempt03-targeted-tests.log`。

## 预期

当前轮询间隔为 2 个 inner optimizer step。已进入下一 cycle 的 learner 应在 drain 发布后约 2 个 step 内停止，而不是完成最多 200 个 step。预计从 version 25 到终态数据库完成的延迟由约 35 秒降至数秒，同时保持最终 version、直接应用 token 和 loss 不变。

## 实验结果

- source commit：`aef0b5c439c5cd8c47044d3772943a6daa939fdb`。
- Supervisor job：`2677958.opbs`，`Exit_status=0`，PBS walltime 为 `819 s`。
- 后继 Syncer job：`2678052.opbs`，`Exit_status=0`，PBS walltime 为 `551 s`。
- run ID：`plan04_e6_syncer_failureous_20260823_134312`。
- evidence：`reports/DOING/plan04/artifacts/20260823_134312_e6_syncer_failureous.json`。
- evidence 状态：`PASS`，`errors=[]`。
- 训练时间：`795.400000333786 s`。
- 最终平均 loss：`3.1482238494046033`。
- 25 次 merge 均包含 4 个 contributor。
- version 1 到 version 25 的提交跨度：`504.98894453048706 s`；平均提交间隔为 `21.041206022103626 s`。

本轮没有 learner 记录 `terminal_drain_observed_during_cycle`。version 25 提交到终态数据库完成仍用时 `34.6276490688324 s`，与第 2 次实验的 `34.82138442993164 s` 基本相同。各 learner 均完成 cycle 14 后才使用对应 proposal 发布 terminal ACK，说明 repairable latest cache 的原子替换没有在本轮共享文件系统上及时触发 inner-step inode signature 变化。

本轮总训练时间比第 2 次实验长 `12.292978763580322 s`，而 version 1 到 version 25 的跨度只长 `1.450186014175415 s`；主要回退仍来自未缩短的终态等待及运行波动。保留 balanced partial receipt 的协议能力，但下一轮不能继续依赖 fixed-cache inode 变化。应在 learner 已到达全局目标前一个版本时直接读取 fenced current control，从而只在最后一轮训练增加 drain 探测，不影响此前稳态路径。

本次记录了 2 次瞬时 `proposal_ingest_rejected` 和 2 次瞬时 `terminal_ack_rejected`，均由后续扫描正常处理。
