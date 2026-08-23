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

每个 normal merge 应严格选择 4 个 contributor，恢复第 8 次实验已验证的 loss 和 14-cycle 工作量，同时保留第 9 次实验的零读取 GC。Authority 应记录两个 Syncer epoch：被故障终止的 primary 与正常退出的 successor。最终版本应为 25，最终 mean loss 应 `< 3.2`，且总训练时间应低于第 8 次实验的 `686.4505755901337 s`，调度等待仍单独报告。

## 实验结果

首次 Supervisor 作业 `2698230.opbs` 在加载配置时退出，没有提交任何 actor，也没有创建 run 或 evidence。原因是配置校验要求 `quorum_collection_grace_seconds > 0`；将该值恢复为 `0.5`。由于 `quorum_min == quorum_max == 4`，运行时仍会直接绕过 collection window。首次提交未进入实验，不额外占用优化实验计数，第 10 次实验从同一编号重试。

正式结果待重试完成后填写。
