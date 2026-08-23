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

待作业完成后补充。
