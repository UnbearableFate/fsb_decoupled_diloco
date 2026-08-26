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

## 2026-08-26T15:47:31+09:00 · `5576cc67` · target-invalid

- 阶段：Experiment 05 `learner_failure_simultaneous` 首次正式尝试。
- 作业与运行：`2950623.opbs`，run `experiment05_e4_learner_failure_simultaneous_20260826_153447`。
- 结果：artifact reader-valid；训练 v25、loss `3.2058427554182707`、canonical time `533.5226535797119 s`，四项产品 gate 均为 true；validity 仅 `global_data_cache_warm_hit_and_shared_readers=false`，因此顶层为 `INVALID/target-invalid`。
- 原因：cache reader 固定要求恰好 8 个 Learner attempt。故障场景合法 replacement 形成第 9 个 incarnation，并同样读取了正确 warm artifact；reader 把额外的正确证据误判为无效。
- 修复：按 scenario 明确期望 incarnation 数：无 Learner replacement 为 8，有 Learner replacement 为 9；仍要求 stream 集合严格为 0–7，且每个 attempt 的 recipe/payload 与 warm-hit 条件全部成立。
- 最低成本复核：`2951629.opbs` 上修复后的 reader 对同一 run 返回 `True 9 9 [0,0,1,2,3,4,5,6,7] True`；validator 与定向 Ruff PASS。
- 后续：该无效运行不进入正式汇总。由于正式七场要求同一 clean candidate commit，修复提交后从 `normal` 起重新执行全部七个场景。

## 2026-08-26T16:21:06+09:00 · `a7a95aa3` · non-formal provenance

- 阶段：最终候选的首次 `stagger_4_4`，作业 `2952843.opbs`，run
  `experiment05_e2_stagger_4_4_20260826_160150`。
- 结果：artifact reader-valid，validity=true，四项产品 gate 全 true，v25，loss
  `3.21154664112255`，canonical time `544.6736640930176 s`。
- 未纳入原因：allocation-start provenance 记录 `git_dirty=true`。训练后复核发现工作区源码和
  tracked 文件无差异；短暂 dirty 来源是 `reports/DOING/spec03/.failures.md.swp`，不是训练或
  协议源码变化。
- 处理：该运行保持原始 PASS，不篡改 provenance；正式集合只定向重跑 `stagger_4_4`，得到
  clean-source 作业 `2954401.opbs`。没有因此重跑其他六个已有效场景。
- 策略：后续严格按最后一次修改的影响范围选择最相关验证；不得仅因 commit 或文档变化重做
  全部实验。
