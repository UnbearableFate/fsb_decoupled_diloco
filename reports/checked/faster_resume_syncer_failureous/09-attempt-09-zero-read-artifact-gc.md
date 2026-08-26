# 第 9 次优化实验：删除 GC 的制品重复哈希读取

## 实验计数

- 优化实验计数：`9/10`。
- 配置 SHA-256：`77ad9bf74ef29a5bb8f923c97b4fa5c31474a20217940d9f1d659a74aab9b2d8`。
- 唯一实验命令：`bash do_experiments/full_protocol/experiment04/submit.sh syncer_failureous`。

## 发现

第 8 次实验的 learner 在收到 ingestion ACK 后完成 200 个 inner step 通常需要约 34 秒，但 proposal 发布到下一轮开始之间仍有数秒额外停顿。Syncer 每次 merge 后同步执行 maintenance；GC 对每个已认领的历史 weight、optimizer 和 proposal 制品重新计算 SHA-256，然后才删除文件。这些制品可达数百 MB，重复读取会与下一轮训练和共享文件系统 I/O 竞争。

GC claim 来自 fenced authority，并记录不可变对象的精确路径与大小。对象发布后只读，删除路径已经逐级拒绝符号链接，并在删除前检查目标是只读常规文件且大小一致。对已经判定为孤儿的对象，重新验证内容摘要不增加删除正确性；即使孤儿内容损坏，也应删除，而不是继续保留。

## 修改

- 制品 GC 保留允许根目录、非符号链接祖先、常规文件、只读属性和精确大小检查。
- 删除制品 GC 的 SHA-256 参数与整文件重复读取，验证通过后直接 unlink 并同步父目录。
- 重写所属测试，只验证当前的文件系统身份契约，不再保留已删除的摘要复核行为。

本次是局部 maintenance 热路径简化，不改变训练、merge、恢复或 fencing 状态机。按任务约束不运行单元测试；提交前执行 Python 编译、格式与静态检查。

## 预期

每次 merge 后的 maintenance 不再顺序读取大型孤儿制品，proposal ingestion ACK 应更快发布，版本提交跨度和总训练时间应缩短。最终仍应完成 25 次 4-contributor merge，mean loss 保持 `< 3.2`。

## 实验结果

- Source commit：`588c33b0909227047e1846ea5d37b581dbb07d61`。
- Supervisor 作业：`2697292.opbs`；后继 Syncer 作业：`2697352.opbs`，`Exit_status=0`。
- Run ID：`plan04_e6_syncer_failureous_20260823_212813`。
- 证据：`reports/DOING/plan04/artifacts/20260823_212813_e6_syncer_failureous.json`。
- 结果：`FAIL`；全局版本达到 25，最终 Syncer 正常退出，但最终 mean loss 为 `3.21732172312215`，未满足 `< 3.2`。
- `training_time_seconds=879.6938514709473`。25 次 merge 的 contributor 数为 4 至 7，平均为 `4.84`；每个 learner 完成 16 至 17 个 cycle。
- 所有 actor 均由 `regular-g` 路由到 `small-g`，作业结束后没有遗留运行中或排队中的作业。

## 结论

删除重复哈希后，更多相邻 proposal 能在 0.5 秒 collection grace 内进入同一次 merge，导致 batch 宽度由第 8 次实验固定的 4 增加到最多 7。完成 25 个版本因此需要更多 learner cycle，训练时间增加，最终 loss 也升至门禁以上。下一轮应将故障实验的 `quorum_max` 固定为 4；这既保留零读取 GC，也把已验证的双 quorum 吞吐和 `< 3.2` loss 变为配置保证。

本轮还暴露了 Supervisor 的调度竞态：主 Syncer 在排队时已到达固定 60 秒故障边界，被删除前没有取得 authority。后继 Syncer 成为唯一 epoch，authority diagnostic 因而报告故障生命周期不符。下一轮应在 60 秒下限之后等待主 Syncer 实际取得 authority，再执行 `qdel`，避免队列等待改变实验语义。
