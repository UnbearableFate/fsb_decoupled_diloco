# 第 10 次优化实验：固定四路 merge 并验证故障边界

## 实验计数

- 优化实验计数：`10/10`。
- 配置 SHA-256：`be8ceb8d21d926eb4e0eab00eff9a1f56db1e30750e38732c2dbf44a542206e9`。
- 唯一实验命令：`bash do_experiments/full_protocol/experiment04/submit.sh syncer_failureous`。

## 发现

第 9 次实验删除制品 GC 的重复哈希后，同一 0.5 秒 collection window 内可见的 proposal 增多，25 次 merge 的 contributor 数从固定 4 变为 4 至 7，平均为 `4.84`。较宽且不固定的 batch 让每个 learner 需要完成 16 至 17 个 cycle，最终 mean loss 升至 `3.21732172312215`。此前第 8 次实验的 25 次固定 4-contributor merge 只需 14 个 cycle，mean loss 为 `3.1481933243200184`。

第 9 次实验还在主 Syncer 排队时达到固定故障时刻，Supervisor 删除了尚未取得 authority 的作业。该运行只有一个 Syncer epoch，不能证明当前重启协议。

## 修改

- 故障配置将 `quorum_min` 与 `quorum_max` 统一为 4。达到最小 quorum 时也同时达到上限，因此 Syncer 不进入 collection grace。
- 故障场景验收定义同步固定为 4-contributor merge；无故障配置仍保留 4 至 8 的范围。
- Syncer 重启故障在提交后至少等待 60 秒，并确认主 Syncer 的 PBS 作业正在运行且拥有 live authority epoch 后才执行 `qdel`。
- 后继 Syncer 改为从实际 `qdel` 完成后等待 30 秒再提交，使队列延迟不会压缩恢复边界。

这些修改限定在实验配置与 Supervisor 故障编排，不改变核心训练或恢复状态机。按任务约束不运行单元测试；提交前执行 Python 编译、格式、静态检查和全部 PBS 脚本语法检查。

## 预期

每个 normal merge 应严格选择 4 个 contributor，恢复第 8 次实验已验证的 loss 和 14-cycle 工作量，同时保留第 9 次实验的零读取 GC。Authority 应记录两个 Syncer epoch：被故障终止的 primary 与正常退出的 successor。最终版本应为 25，最终 mean loss 应 `< 3.2`。总训练时间与版本提交跨度分别报告，以区分 PBS 调度等待与协议关键路径。

## 实验结果

首次 Supervisor 作业 `2698230.opbs` 在加载配置时退出，没有提交任何 actor，也没有创建 run 或 evidence。原因是配置校验要求 `quorum_collection_grace_seconds > 0`；将该值恢复为 `0.5`。由于 `quorum_min == quorum_max == 4`，运行时仍会直接绕过 collection window。首次提交未进入实验，不额外占用优化实验计数，第 10 次实验从同一编号重试。

## `regular-g` 重试结果

- Source commit：`8dd5fed068fb374d08e7e5336dd2a091f35de37e`。
- Supervisor 作业：`2698586.opbs`，PBS walltime 为 `798 s`；主 Syncer 作业：`2698707.opbs`；后继 Syncer 作业：`2698877.opbs`，`Exit_status=0`。
- Run ID：`plan04_e6_syncer_failureous_20260823_215459`。
- 证据：`reports/DOING/plan04/artifacts/20260823_215459_e6_syncer_failureous.json`。
- 结果：`PASS`，`errors=[]`；全局版本为 25，最终 mean loss 为 `3.1487158728949725`。
- `training_time_seconds=779.0253427028656`，比基线缩短 `295.89666271209717 s`，降幅约为 `27.53%`。
- 25 次 normal merge 均严格包含 4 个 contributor。8 个 learner 均完成 2,800 个 optimizer step，即 14 个完整 cycle，并正常进入终态。
- Version 1 至 version 25 的提交跨度为 `484.0750820636749 s`，比第 8 次实验缩短 `23.47422742843628 s`，也比此前跨度最短的第 4 次实验缩短 `8.959230184555054 s`。
- 主 Syncer 提交后 `71.64135265350342 s` 到达已验证的故障边界；其 authority epoch 在 `qdel` 前已存在。后继 Syncer 在实际 `qdel` 后 `30.487002849578857 s` 提交，从提交到取得 successor authority 用时 `84.32871341705322 s`。
- 所有提交 receipt 均指定 `regular-g`，PBS 将其路由到 `small-g`；作业结束后没有遗留运行中或排队中的作业。
- 最终 epoch 的 live weight scope 只包含 version 25，说明零读取 GC 完成了训练期旧 checkpoint 清理。

Evidence 记录一项非门禁 authority diagnostic：主 Syncer 在取得 authority 后约 `2.37 s` 即被故障终止，尚未发布 actor attestation，因此 attestation 集合未覆盖两个 authority actor。故障生命周期本身有效：authority 明确记录 epoch 1 的主 Syncer 被 epoch 2 的后继 Syncer 接管；三个强制验收条件全部通过。

## 结论

第 10 次实验完成最终验收。固定四路 merge 消除了第 9 次实验的 batch 宽度漂移，恢复 `< 3.2` loss 和 14-cycle 工作量；零读取 GC 将 version 1 至 25 的协议关键路径压缩到十轮实验中的最短值。总训练时间没有刷新第 4 次实验的 `653.9111688137054 s`，主要差异发生在 version 1 之前：本轮后继 Syncer 的 PBS 排队和 authority 获取用时为 `84.33 s`，而第 4 次实验仅为 `28.45 s`。因此保留当前实现；它在可归因的训练与 merge 区间更快，端到端差异来自调度波动。
