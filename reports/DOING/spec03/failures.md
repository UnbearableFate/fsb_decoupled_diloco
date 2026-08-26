# Spec 03 失败记录

## 2026-08-26T14:32:03+09:00 · `e493db97` · expected-red

- 阶段：大规模 current-schema 简化后的首次完整 pytest。
- 结果：`475 passed, 41 failed`。
- 最早症状：旧测试仍把 `FullUpdateProposal` 直接放入 selection candidate，clean-run fixture 未创建当前 `.complete`，publication 缺失父目录时泄漏 `FileNotFoundError`。
- 原因：测试 fixture 和断言仍表达已删除的 receipt/proposal 与 run-marker 旧接口；publication 的轻量可见性门槛只归一化了最终文件缺失，未归一化父目录缺失。
- 修复：测试改为当前 `AcceptedUpdate`、无 receipt chain、单一 `.complete`；production 将两种缺失统一为 `ValueError: not_found`。没有恢复旧接口或兼容分支。
- 验证：相关范围 `183 passed`，随后完整 pytest `516 passed`。这不是正式实验运行，不进入 Experiment 05 汇总。
