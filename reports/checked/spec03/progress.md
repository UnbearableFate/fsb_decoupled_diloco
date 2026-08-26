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

## 2026-08-26T14:50:00+09:00 · `3dbb82e`

- 使用 clean candidate `3dbb82ebbbb259ca233a580cb41f640c2eea5c0b` 提交 Experiment 04 `normal` cold 真实路径运行。
- Supervisor：`2946919.opbs`；actor：Syncer `2946947.opbs`、Learner `2946948.opbs`–`2946955.opbs`；run：`plan04_e1_normal_20260826_143633`。
- 运行从 GPT-2 `607a30d...` 和 WikiText-2 `b08601e...` 完成真实模型加载、数据预处理、8 Learner 训练、25 次全局 merge 和正常终态。
- 结果：global version `25`，final mean loss `3.14832551183179`，canonical training time `665.9543607234955 s`；cold cache build `1` 次，8 个 Learner 共用 recipe `f5885aff...` 与 payload `f9352328...`。
- Evidence `20260826_143633_e1_normal.json` 为 `PASS`、`errors=[]`，四项产品条件均成立，owned jobs 全部结束。
- 运行暴露一个 obsolete diagnostic：Experiment 04 reader 仍要求 final epoch 只保留 latest weight，而当前设计已删除 online artifact GC。reader 已改为验证 latest 存在、全部保留对象为不可写常规路径；在 `2947683.opbs` 对该 run 重读得到 `100` 个 applied proposal、`26` 个 retained weights、latest present=`true`。
- 当前生产训练路径未因 reader 修复变化。下一步提交 reader/docs 修复后的最终候选，再执行 Experiment 05 七个 warm 场景。

## 2026-08-26T14:59:11+09:00 · `97c53d00`

- 首次 Experiment 05 submit 在 `qsub` 前发现 login host 无法执行 AArch64 项目 Python；没有创建正式 job/run/evidence。
- 将 definition validator 与 login submission 分离：validator 按 Miyabi 规则在 interactive compute 节点执行，submit 只执行单场景唯一一次 `qsub`。
- 在 `2948101.opbs` 复核 validator 六项检查全部 PASS，定向 Ruff PASS；login host 复核 shell/PBS 语法和所有 literal group。

## 2026-08-26T15:47:31+09:00 · `5576cc67`

- `normal`、`stagger_4_4`、`stagger_3_3_2` 均 reader-valid、validity=true、产品 PASS；loss 分别为 `3.212665941901505`、`3.2046854744292794`、`3.16614337939769`，canonical time 分别为 `533.6759858131409 s`、`560.3845503330231 s`、`570.8409788608551 s`。
- `learner_failure_simultaneous` 完成有效产品行为但被旧 cache reader 判为 target-invalid：9 个合法 Learner incarnation 均读取相同 warm artifact，reader 固定要求 8 个 attempt。
- reader 已按 scenario 计算 8/9 个期望 incarnation，并在 `2951629.opbs` 对无效 run 复核为 true；validator 和 Ruff 通过。
- 前三场与无效第四场均保留为执行记录，但修复会产生新 commit。为满足七场同一 clean candidate，后续从 `normal` 重新开始正式序列。

## 2026-08-26T16:20:46+09:00 · `a7a95aa3`

- 在同一 clean candidate `a7a95aa3a401d1445d19e926bffd431730259a65` 上完成最终正式集合的
  `normal`、`stagger_3_3_2`、两项 Learner failure、`syncer_failureous` 和 `dual_syncer`；
  用户允许无前序依赖的场景并行提交，后五项在五个独立九节点 allocation 中并行执行。
- 六项 artifact 均 canonical reader-valid，validity 全 true，四项产品 gate 全 true，global
  version 均为 25；source commit 一致且 `git_dirty=false`。
- 首个 `stagger_4_4` 在相同 commit 上产品和 validity 均 PASS，但 allocation provenance 记录
  `git_dirty=true`。定位为实验运行期间编辑器 swap file 的非源码未跟踪状态；该 run 不纳入
  clean formal set，只定向重跑此一场景。

## 2026-08-26T16:36:28+09:00 · `a7a95aa3`

- 定向 `stagger_4_4` 作业 `2954401.opbs` reader-valid、validity=true、product PASS、v25，
  loss `3.1867381356656552`，canonical time `568.6920719146729 s`，source dirty=false。
- 正式七场全部完成：loss 算术平均值 `3.1930113136209544`；最大 canonical time
  `574.6396250724792 s`，分别通过 `3.3` 与 `1200 s` 门槛。
- 在 compute 作业 `2955078.opbs` 用七个明确 run 目录执行 `tools/summarize_runs.py`，返回
  `added=7 duplicates=0 total=7`；CSV 恰有七行唯一 Full Protocol run，无重复 identity。
- 已生成 formal manifest、Baseline comparison 和实验报告。后续只执行不改变训练结果的完成
  审计；任何代码或文档变化均按影响范围验证，不再仅因提交变化全量重跑实验。
