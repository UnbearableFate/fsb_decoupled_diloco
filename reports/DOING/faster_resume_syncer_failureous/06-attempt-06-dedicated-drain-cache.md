# 第 6 次优化实验：专用 drain polling cache

## 实验计数

- 优化实验计数：`6/10`。
- 配置 SHA-256：`4dceb465310170eff9c0bf8555f2d1cf7f5f43e019b5b02561ec6d7491142674`。
- 唯一实验命令：`bash do_experiments/full_protocol/experiment04/submit.sh syncer_failureous`。

## 发现

第 5 次实验把完整 `read_current_control` 放在 version 24 的每个 inner-poll 边界。该读取会扫描当前和历史 epoch 的 heartbeat、latest、drain 与 terminal 文件，远重于单文件探测；在 shared filesystem 上造成 learner 进度分化，破坏稳定的双 quorum 节奏，并使 loss 超过门禁。

终态只需要一个低成本唤醒提示。Durable drain 已先发布到 epoch-fenced immutable path，因此可以随后发布一个 fixed repairable cache。Learner 不信任 cache 的内容；它只在 cache 出现后执行 fenced current-control 验证。这样终态前每次只读取一个固定小文件，不扫描目录。

## 修改

- 新增唯一的 `control/drain.json` repairable cache，并在 durable epoch-fenced drain 发布后原子更新。
- 删除通过替换 `control/latest.json` 进行 drain 唤醒的间接路径。
- 接近全局目标时，learner 每 2 个 step 只读取 drain cache；cache 缺失时继续训练。
- Cache 出现后再读取 fenced current control，确认当前 epoch 的 drain 或 terminal，随后走 balanced partial receipt 路径。
- 更新 learner-control 测试，固定 drain cache 与 latest cache 的职责边界。

本次替换的是第 5 次实验中造成回退的控制读取方式，未修改 token accounting 或 authority 事务。按任务约束不重复运行单元测试；提交前执行 Python 编译和静态检查。

## 预期

Version 24 的 steady-state 训练不再反复扫描 fenced control，merge 应恢复固定 4-contributor 节奏和 `loss < 3.2`。Drain cache 发布后，learner 应在约 2 个 step 内触发一次 fenced 验证并发布 receipt-only partial cycle。

## 实验结果

- 源码提交：`272bdf4ae69844b04a548b16cce33ec3a387835d`。
- Supervisor 作业：`2685330.opbs`；successor syncer 作业：`2685521.opbs`。
- Run ID：`plan04_e6_syncer_failureous_20260823_152802`。
- 证据：`reports/DOING/plan04/artifacts/20260823_152802_e6_syncer_failureous.json`。
- 结果：`PASS`；最终 version 为 `25`，最终 mean loss 为 `3.1025786497816443`。
- `training_time_seconds=1346.2200615406036`。
- 25 次 normal merge 均为 4 contributors；v1 至 v25 跨度为 `924.7227323055267 s`，平均间隔为 `38.530113846063614 s`。
- v25 提交后 `7.057824 s` 发布 drain。3 个 learner 分别在当前 cycle 的 54、56 和 58 step 观察到 drain，发布 receipt-only cycle 和 `final_update_id=null` 的终态 ACK；另一个 learner 已完成 cycle 后 ACK。
- Drain 请求后约 `60.367 s` 才 finalization。原因是 5 个 bootstrap learner 在 successor 排队期间超过 120 秒 admission deadline；随后只有 1 个 replacement 补回，终态需等待完整 60 秒 ACK deadline 后裁定其余 4 个 hard crash。
- Successor 从提交到取得 leadership 用时 `112.292 s`。本轮的长耗时主要来自调度延迟触发的 admission timeout，不能用于否定 drain cache；cache 的终态中途唤醒路径已得到实际验证。

## 结论

专用 cache 恢复了 loss 门禁并可靠触发 partial drain，但实验也暴露了更大的恢复瓶颈：bootstrap admission 的 120 秒初始期限没有覆盖配置中的 180 秒 leader recovery 窗口。Syncer 故障期间排队稍长就会永久损失多数训练进程，令每次 version 只能等待单组 quorum，并在终态再等待 hard-crash deadline。下一轮应统一 admission 与 leader recovery 的时间边界，确保已启动的 bootstrap learner 能跨过合法的 leader 恢复窗口。
