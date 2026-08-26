# Spec 03 执行计划

## 启动记录

- 记录时间：2026-08-26T13:24:53+09:00
- 记录提交：`e493db97`
- 主机：`miyabi-c2`
- PBS 上下文：`PBS_JOBID` 和 `PBS_NODEFILE` 均为空。
- 工作流：Miyabi control plane。登录节点只进行读取、编辑、Git、静态 shell/PBS 检查、
  作业提交和监控；Ruff、pytest、项目 Python、重依赖导入和训练只在确认的 PBS 计算节点执行。
- 实施分支：`codex/spec03`，基于 `e493db976e06c70491a1f75ef6c06f618e3c76c3`。
- 问题来源：`reports/DOING/code_review/gpt-5_e493db9_260826-1304.md`。
- 初始工作区：用户已有未跟踪文件 `plans/DOING/spec/spec02-1.md`；审查报告也是未跟踪文件。
  两者均保留，不覆盖其内容。

## 必须交付

1. 审查报告 8 项 finding 和 audit archive 删除机会的当前设计实现、测试与全仓清理。
2. shell/PBS/Python 语法、Ruff、完整 pytest、真实路径 smoke 和 repository-wide obsolete 检查。
3. Experiment 05 定义的 7 个正式场景，均为 reader-valid，单场 canonical global training
   time 不超过 1200 秒；7 场 final mean loss 算术平均值不超过 3.3。
4. 使用 7 个明确 run 目录调用 `tools/summarize_runs.py`，核对 7 个输入和 7 行输出。
5. 实验汇总、正式报告、Baseline 比较、失败记录、requirements 证据和最终完成审计。

## 验证顺序

1. 先完成单一事实源与热路径简化，并更新现有测试 owner。
2. 在登录节点执行 `bash -n`、PBS literal/group 检查、`git diff --check` 和 dependency-light 静态检查。
3. 使用一个持久 1-node interactive allocation 执行 Ruff、pytest 和短真实路径 smoke。
4. 正式候选 commit 且工作区干净后，按场景稳定顺序提交 Experiment 05；前一场景有效后再进入下一场景。
5. 正式 reader 回读后执行明确目录汇总和逐要求审计。

用户后续明确允许没有前序依赖的 Experiment 05 场景并行推进，并要求代码变化后只重做影响
范围内最相关的实验。因此最终执行以场景依赖和变更影响为准，不把 commit 变化本身当成全量
重跑理由。

## 当前候选验证

- 记录时间：2026-08-26T14:32:03+09:00
- 记录提交：`e493db97`（候选尚未提交）
- Interactive 作业：`2945861.opbs`，节点 `mg0033`，已确认 PBS 上下文并激活项目虚拟环境。
- 登录节点静态检查：Python compileall、SQLite schema 加载、Experiment 05 validator、所有 agent/Experiment 04/05 PBS 与 shell 的 `bash -n`、literal `group_list=xg24i002`、`git diff --check` 全部通过。
- 计算节点检查：受影响测试 `183 passed`；完整测试 `516 passed`；后续 authority cleanup 定向测试 `18 passed`；`ruff check .` 通过。
- 网站 API reference 已由当前源码重新生成，当前为 59 个模块、1,281 个符号。
- 下一步：提交干净候选，先执行 Experiment 04 `normal` cold 真实数据运行建立 Spec 03 cache，再按稳定顺序执行 Experiment 05 七个 warm 场景。

## 正式实验与汇总

- 正式 source：`a7a95aa3a401d1445d19e926bffd431730259a65`，七场 allocation-start
  provenance 均为 clean。
- 正式 PBS jobs：`2951850.opbs`、`2954401.opbs`、`2953468.opbs`、`2953472.opbs`、
  `2953471.opbs`、`2953469.opbs`、`2953470.opbs`。
- 七个 artifact 均通过 immutable regular-file mode 与 canonical content SHA-256 reader，
  validity 和产品 gate 全部通过。
- 汇总作业 `2955078.opbs` 在 compute 节点使用七个明确 run 目录执行
  `tools/summarize_runs.py`，返回 `added=7 duplicates=0 total=7`，Exit status `0`。
- 汇总指标：平均 final loss `3.1930113136209544`；最大 canonical training time
  `574.6396250724792 s`。
