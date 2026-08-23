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

待实验完成后填写。
