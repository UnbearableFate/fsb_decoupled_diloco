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

- source commit：`532c20c5665edd288793be8c9d4988dcbce4a464`。
- Supervisor job：`2675099.opbs`，`Exit_status=0`，PBS walltime 为 `1263 s`。
- 后继 Syncer job：`2675193.opbs`，`Exit_status=0`，PBS walltime 为 `1085 s`。
- run ID：`plan04_e6_syncer_failureous_20260823_123119`。
- evidence：`reports/DOING/plan04/artifacts/20260823_123119_e6_syncer_failureous.json`。
- evidence 状态：`PASS`，`errors=[]`。
- 训练时间：`1239.2630398273468 s`。
- 最终平均 loss：`3.0723389090783897`。
- 25 次 merge 均包含 8 个 contributor。
- version 1 到 version 25 的提交跨度：`972.4285886287689 s`；平均提交间隔为 `40.517857859532036 s`。

version 25 提交后，终态数据库在 `35.19623327255249 s` 后完成；`terminal_finalized` 事件只比数据库终态晚 `0.6182076930999756 s`。基线中对应的事件延迟为 `27.14040756225586 s`，说明删除同步 orphan-grace 等待达到了预期目的。

本轮总训练时间比基线长 `164.34103441238403 s`。该回退不来自终态维护：本轮 25 次 merge 全部等待到 8 个 contributor，而基线只有 18 次 8-contributor merge，其余 7 次使用 4 至 6 个 contributor。本轮 version 1 到 version 25 的跨度也比基线长 `37.60532021522522 s`。因此保留本次终态路径简化，但不能仅凭本轮总时间评估其独立收益；后续实验应直接消除 8 个 proposal 同时到达时把它们合并成单个全量 batch 的吞吐瓶颈。

本次记录了 1 次瞬时 `proposal_ingest_rejected` 和 1 次瞬时 `terminal_ack_rejected`。后续扫描成功处理对应文件，未影响终态或验收结果。
