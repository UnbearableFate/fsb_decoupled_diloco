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

待作业完成后补充。
