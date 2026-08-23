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

待作业完成后补充。
