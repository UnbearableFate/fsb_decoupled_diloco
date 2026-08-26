# Spec 03 进度

## 2026-08-26T13:24:53+09:00 · `e493db97`

- 完整阅读根 `AGENTS.md`、`plans/workflow-v2.md`、两项适用技能和当前审查报告。
- 将主机分类为 Miyabi control plane：`miyabi-c2`，当前没有 PBS allocation。
- 从当前 `e493db97` 建立独立分支 `codex/spec03`，保留两个用户已有未跟踪文件。
- 建立 Spec、执行、要求、进度和失败记录。当前尚未运行项目测试或正式实验。

## 2026-08-26T14:32:03+09:00 · `e493db97`

- 完成审查报告全部当前设计改造：正常 checkpoint commit 不再回读 producer 文件，删除 `theta_sha256`；warm data cache 只读 header/size；consumer 继续验证大对象内容和 tensor schema。
- 将 Experiment 05 workload 收敛为 `experiment.yaml` 单一事实源；删除 revision/训练字段硬编码、source whitelist、source-fragment contract、validation SHA 链和 PBS expected-descriptor 环境接口。
- 将 run 发布收敛为 staging directory rename 加单一 `.complete`；删除 `.identity`、sibling reservation、descriptor/manifest self-hash、DDL 文本 SHA 和重复 bootstrap metadata。
- receipt 成为 cycle accounting/cursor/fence 唯一事实源，proposal 只保留 logical receipt ID 与 payload metadata；删除 receipt SHA chain、proposal/receipt 小 JSON digest、冗余 SQL 列和 `admission_token_sha256`。
- 删除 online audit archive、partition/GC、maintenance service、相关 schema、配置、路径、测试和文档；汇总直接读取终态 SQLite。
- 通用输入 revision 改为可选普通字符串并支持本地 model/dataset/tokenizer；本地 data recipe 按 run 隔离。
- repository-wide obsolete 搜索未发现旧接口残留；网站 API reference 已按 59 个当前模块重新生成。
- 在 `2945861.opbs` 的 `mg0033` 节点完成验证：受影响测试 `183 passed`，完整 pytest `516 passed`，后续定向测试 `18 passed`，Ruff 通过。登录节点静态语法、schema、validator、PBS、literal group 和 diff 检查均通过。
- 尚未执行 Experiment 04 cold 真实路径运行和 Experiment 05 七个正式场景，因此 R11–R15 仍为 pending。
