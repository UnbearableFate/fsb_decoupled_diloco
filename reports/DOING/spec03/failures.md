# Spec 03 失败记录

## 2026-08-26T14:32:03+09:00 · `e493db97` · expected-red

- 阶段：大规模 current-schema 简化后的首次完整 pytest。
- 结果：`475 passed, 41 failed`。
- 最早症状：旧测试仍把 `FullUpdateProposal` 直接放入 selection candidate，clean-run fixture 未创建当前 `.complete`，publication 缺失父目录时泄漏 `FileNotFoundError`。
- 原因：测试 fixture 和断言仍表达已删除的 receipt/proposal 与 run-marker 旧接口；publication 的轻量可见性门槛只归一化了最终文件缺失，未归一化父目录缺失。
- 修复：测试改为当前 `AcceptedUpdate`、无 receipt chain、单一 `.complete`；production 将两种缺失统一为 `ValueError: not_found`。没有恢复旧接口或兼容分支。
- 验证：相关范围 `183 passed`，随后完整 pytest `516 passed`。这不是正式实验运行，不进入 Experiment 05 汇总。

## 2026-08-26T14:50:00+09:00 · `3dbb82e` · harness-failure

- 阶段：Experiment 04 `normal` cold 真实路径 smoke 的 authority diagnostic。
- 作业与运行：Supervisor `2946919.opbs`，run `plan04_e1_normal_20260826_143633`。
- 最小症状：顶层 evidence 为 `PASS` 且 `errors=[]`，但 `diagnostics` 包含 `the final live syncer scope does not contain only the latest weight`，authority 细节退化为 error object。
- 原因：删除 online maintenance/GC 后，当前设计保留同一 epoch 的全部 committed checkpoint；Experiment 04 reader 仍验证旧的 current-only checkpoint 布局。
- 修复：reader 改为要求 final epoch 包含 authority 指向的 latest weight，并验证所有保留 weight 无 symlink、不可写；不再要求历史 checkpoint 被自动删除。
- 最低成本复核：在 `2947683.opbs` 使用修复后的 `_authority_evidence` 读取同一终态 run，得到 applied proposal `100`、retained weight `26`、latest present=`true`；Experiment 05 validator、Ruff 与 clean-run 测试同时通过。
- 有效性：训练、终态、cache 和四项产品门槛均可独立验证；该 run 只作为 R11 cold smoke，不进入七场 Experiment 05 正式汇总。

## 2026-08-26T14:59:11+09:00 · `97c53d00` · harness-failure

- 阶段：首次调用 Experiment 05 `normal` submit，尚未执行 `qsub`。
- 最小症状：login host 执行 `.venv/bin/python validate.py` 时返回 `Exec format error`；`.venv` 按项目要求使用 AArch64 Python，只能在 Miyabi compute 节点执行。
- 原因：submit 同时承担 login-side `qsub` 和 compute-side Python definition check，混合了两种架构与职责。
- 修复：definition validator 明确在 interactive compute 节点执行；`submit.sh` 只检查提交前文件/cache 条件并执行唯一一次正式 `qsub`，actor Python 仍显式传入正式 allocation。
- 验证：`2948101.opbs` 上 validator 全部检查 PASS，定向 Ruff PASS；login host 的 shell/PBS 语法和 literal group 检查 PASS。
- 有效性：失败发生在 `qsub` 前，没有创建 run、evidence 或正式 job，不计入七场实验，也不消耗重跑名额。
