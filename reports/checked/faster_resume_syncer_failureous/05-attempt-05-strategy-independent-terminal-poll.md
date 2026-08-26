# 第 5 次优化实验：终态探测独立于 adoption strategy

## 实验计数

- 优化实验计数：`5/10`。
- 配置 SHA-256：`4dceb465310170eff9c0bf8555f2d1cf7f5f43e019b5b02561ec6d7491142674`。
- 唯一实验命令：`bash do_experiments/full_protocol/experiment04/submit.sh syncer_failureous`。

## 发现

第 4 次实验中，learner 的 base version 已为 24，但没有执行直接终态探测。`rebase_post_publish_delta` 只在持有 rebase anchor 时需要轮询 newer latest；采用 version 24 会清除 anchor，因此 `wants_inner_poll=false`。终态 drain 的响应需求与是否存在可 rebase 的 local delta 无关，不应由 adoption strategy 决定。

## 修改

- 每个配置的 inner-poll 边界先独立判断是否已进入全局目标前一版本。
- 接近终态时始终直接读取 fenced current control，即使 adoption strategy 不需要 newer-latest poll。
- 只有 strategy 明确需要时才处理读取到的 newer latest，避免在没有 rebase anchor 时调用 adoption。
- 远离终态且 strategy 不需要轮询时继续直接训练，不增加稳态文件系统操作。

本次只修正第 4 次实验的条件嵌套，不修改 partial receipt、token accounting 或 terminal authority。按任务约束不重复运行单元测试；提交前执行 Python 编译和静态检查。

## 预期

cycle 14 应独立于 rebase anchor 每 2 个 step 读取 fenced control，在 drain 发布后生成 receipt-only partial cycle。version 25 到终态的约 34 秒延迟应显著下降。

## 实验结果

- source commit：`70ed1adb4b7abbc710dddf36c7d6e6b22be5db35`。
- Supervisor job：`2682324.opbs`，`Exit_status=1`，PBS walltime 为 `739 s`。
- 后继 Syncer job：`2682460.opbs`，`Exit_status=0`，PBS walltime 为 `586 s`。
- run ID：`plan04_e6_syncer_failureous_20260823_143941`。
- evidence：`reports/DOING/plan04/artifacts/20260823_143941_e6_syncer_failureous.json`。
- evidence 状态：`FAIL`，唯一验收错误为 `final_mean_loss_below_3_2`。
- 训练时间：`717.3526000976562 s`。
- 最终平均 loss：`3.2679433540813623`，不满足严格小于 `3.2`。
- Merge 分布：4 个 contributor 为 20 次、5 个为 2 次、7 个为 3 次；平均为 `4.44`。
- version 1 到 version 25 的提交跨度：`546.1735925674438 s`；平均提交间隔为 `22.757233023643494 s`。

本轮依然没有 learner 记录 `terminal_drain_observed_during_cycle` 或 receipt-only partial cycle。version 25 提交后 `13.59588623046875 s` 才提交 durable close intent，终态数据库在 version 25 后 `28.75173592567444 s` 完成。8 个 terminal ACK 均声明了非空 final update，其中部分 learner 完成到 cycle 15，说明直接扫描完整 fenced control 没有形成低延迟 drain 信号。

直接读取 `read_current_control` 会扫描 epoch heartbeat、latest head、drain 目录和 terminal 目录。把该操作放到 version 24 的每个双 step 边界后，learner 之间的进度明显分化，merge 不再保持 25 次固定 4-contributor 分布；最终 loss 也越过门禁。因此不保留这一触发方式。下一轮改为只轮询单个 repairable drain cache；cache 出现后才执行一次 fenced 验证，避免终态前的重复目录扫描。

Checker 还给出非验收诊断：`the final live syncer scope does not contain only the latest weight`。权威终态、最终 Syncer 退出和 version 25 均正常，但本轮 loss 已使实验失败，因此不能作为候选最优结果。
