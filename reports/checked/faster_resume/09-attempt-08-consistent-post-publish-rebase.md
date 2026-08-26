# 第 8 次实验：统一 post-publish rebase 语义

本次实验是配置重置后的第 `8/10` 次完整实验。固定配置 SHA-256 为 `8426a78a6818e47cc443d8939b730355b6649b2810b225de7ffc8c37aed9b96f`。

## 上一轮证据

第 7 次实验训练时间为 `1080.138676404953 s`，最终 mean loss 为 `3.108208609502763`。直接 flat buffer 将正常 rebase 完成到下一次 proposal 发布的平均耗时从 `30.79 s` 降至 `29.88 s`，但有 3 个 Learner 在 acknowledgement 后已经看到新版本，共触发 61 次 post-publish direct adoption。

该分支绕过 `rebase_post_publish_delta`，以 replace 语义加载 global model，并重建 AdamW state。一次延迟因此会使下一周期从约 `30 s` 增至 `35–37 s`，增加 Learner 再次错过当前 merge 的概率。第 7 次实验的平均版本间隔因此升至 `39.90 s`。

## 修改

- `rebase_post_publish_delta` 在 post-publish 时即使已经看到 successor，也先绑定刚发布的 proposal anchor，再执行一次零 local-delta rebase。
- 已发布 proposal 与当前模型逐元素相同，因此该 rebase 得到的模型与 direct adoption 相同；同时统一设置 `preserve_inner_state=true`，不再重建 AdamW state。
- 抽取唯一的 anchor 保存路径，使立即可见和 inner-step 后可见的 successor 使用相同的 reference、token accounting 和 telemetry。
- Replace 和 Predict strategy 的既有 direct-adoption 行为不变。

这项修改消除 `rebase_post_publish_delta` 内部由文件系统时序决定的两套 optimizer 行为。Global model 值、proposal 字节、merge 数学、版本顺序和故障配置不变。

## 验证

- 环境：Miyabi-G 计算节点，job `2562159.opbs`。
- Rebase adoption、Learner control 与 tensor codec 测试：`33 passed in 6.73s`。
- 修改文件 Ruff format 与 lint 检查：通过。

## 完整实验

- 计数：`8/10`。
- source commit：`c6456f802bc675b8d6fd807caf291775e97a6532`。
- supervisor job：`2562200.opbs`。
- run：`plan04_e4_learner_failure_simultaneous_20260822_055813`。
- evidence：`reports/DOING/plan04/artifacts/20260822_055813_e4_learner_failure_simultaneous.json`。
- 状态：`FAIL`，没有进入有效 workload，未产生训练时间或 final loss。
- 失败原因：supervisor 获得节点后提交的 8 个 Learner 和 1 个 Syncer 未能在故障边界前进入 admitted 状态，触发 `RuntimeError: learner fault boundary has no admitted bootstrap learner`。这是 `debug-g` 调度容量不足导致的启动失败，不是本轮 rebase 代码的运行结果。
- 清理：supervisor 已成功取消它拥有的全部 9 个子任务；复核时没有遗留未完成任务。
