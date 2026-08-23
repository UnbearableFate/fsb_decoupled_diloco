# 第 1 次优化实验：终态维护不再等待 orphan grace

## 实验计数

- 优化实验计数：`1/10`。
- 配置 SHA-256：`4dceb465310170eff9c0bf8555f2d1cf7f5f43e019b5b02561ec6d7491142674`。
- 唯一实验命令：`bash do_experiments/full_protocol/experiment04/submit.sh syncer_failureous`。

## 发现

基线在终态数据库完成后仍执行以下同步维护：

1. 强制执行一次 maintenance。
2. 等待 `publication_orphan_grace_seconds=20.0`。
3. 检查 leader renewer。
4. 再强制执行一次 maintenance。

第二次 maintenance 的目的只是删除在第一次 maintenance 时尚未超过 reader grace 的 artifact。当前进程在终态后不会继续服务读取请求；保留这些尚未达到删除条件的 artifact 不影响终态、loss、checkpoint 权威性或后续恢复。后台进程也不存在，因此等待不会转化为有用工作。

## 修改

- 删除仅服务于同步等待的 `_finish_terminal_maintenance` helper。
- 终态发布后只强制执行一次 maintenance，然后立即退出 Syncer。
- 删除验证旧同步等待行为的单元测试。该测试只验证已删除的过度设计。
- 本次修改不改变 merge、训练、故障注入、checkpoint 或 token accounting。

根据项目约束，本次不是核心逻辑的大量修改，不运行单元测试。提交前只执行静态检查。

## 实验结果

待作业完成后补充。
