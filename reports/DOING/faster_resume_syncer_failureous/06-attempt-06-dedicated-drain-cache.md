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

待作业完成后补充。
