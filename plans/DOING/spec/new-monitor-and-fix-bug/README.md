# FS-DiLoCo 运行时可靠性设计包索引

- 状态：READY FOR WORKFLOW PREPARATION
- 日期：2026-09-04
- 稳定 Work ID：`fs-diloco-runtime-reliability`
- 适用范围：按本包设计新建或运行的当前格式 run；不提供旧格式兼容或迁移

本目录把 artifact 持久化、bootstrap 提交所有权、pending launch 时间安全和运行时观测拆分为四份各自拥有明确契约的设计，并用一份实施计划规定依赖、门槛与 evidence。各成员共同描述同一次实现工作，不是四个可以任意独立实施的 Work ID。

## 1. 文档包边界

| 项目 | 固定值 |
| --- | --- |
| Package root | `plans/DOING/spec/new-monitor-and-fix-bug/` |
| Entry document | `plans/DOING/spec/new-monitor-and-fix-bug/README.md` |
| Entry document authority | 仅负责 manifest、契约路由和跨成员组合；明确排除在权威成员清单之外 |
| Workflow | `plans/workflow-v2.md` |
| Execution plan | `plans/DOING/spec/new-monitor-and-fix-bug/implementation-plan.md` |
| Stable Work ID | `fs-diloco-runtime-reliability` |
| Execution records | `reports/DOING/fs-diloco-runtime-reliability/` |
| Completion destination | `plans/DONE/fs-diloco-runtime-reliability/` 与 `reports/checked/fs-diloco-runtime-reliability/` |

本包的权威成员清单只包含以下五个文件：

1. [`durable-artifact-namespace-design.md`](./durable-artifact-namespace-design.md)
2. [`bootstrap-launch-ownership-design.md`](./bootstrap-launch-ownership-design.md)
3. [`pending-launch-timing-safety-design.md`](./pending-launch-timing-safety-design.md)
4. [`monitor-switch-design.md`](./monitor-switch-design.md)
5. [`implementation-plan.md`](./implementation-plan.md)

`README.md` 是唯一入口和 manifest，但不是权威成员，不拥有产品行为或稳定 requirement ID。目录中的其他文件以及目录外的审查记录、历史报告和相邻计划不会因路径相邻自动成为输入。执行前，Coordinator 必须把上述 package root、entry 排除关系、五个权威成员、成员状态、契约所有权、阅读顺序和 execution-plan member 原样记录到 `execution.md`；不得把文档拼接成另一份重复 Spec。

`AGENTS.md`、`paper_as_docs/scope.md` 和 `plans/workflow-v2.md` 是本包之外的上位约束，分别规定仓库规则、环境与故障边界以及执行生命周期。它们不是本包成员，也不得被复制成 `requirements.csv` 中的新产品需求。Workflow preparation 必须重新检查这三个文件及六个 package 文件的 Git 状态，把实际使用的精确版本和 committed/worktree-only 状态写入 `execution.md`。Preparation checkpoint `P` 和后续候选 `C` 必须包含解释并执行本包所需的 `AGENTS.md` 与 `paper_as_docs/scope.md` 版本；不得只提交本包而把仍处于 worktree-only 状态的上位边界留在候选之外，也不得顺带纳入 `paper_as_docs/` 中与本工作无关的文件。

### 1.1 与现行设计的关系

本包以 [`plans/DONE/new-design/README.md`](../../../DONE/new-design/README.md) 所路由的当前系统设计为基线，并与以下已完成工作存在直接重叠：

- [`plans/DONE/new-design-review-repair/spec.md`](../../../DONE/new-design-review-repair/spec.md) 的 pending reconciliation、scheduler budget 和四表不变量继续成立；BLO/PLT 只在 source 所有权、共享配置校验和 fresh-time 边界内给出新的当前合同。
- [`plans/DONE/model-retention-cleanup/spec.md`](../../../DONE/model-retention-cleanup/spec.md) 的正常与 terminal retention 生命周期继续成立；DAN 把它适配到 flat update namespace，并明确 SQL contribution path 转为历史元数据后的解释。
- [`plans/DONE/debug-info/debug-info.md`](../../../DONE/debug-info/debug-info.md) 在观测配置、Monitor 结构、JSONL/W&B/validation 输出和 Experiment 05 consumer 范围内由 MON 的完整当前合同取代；旧 `detail_debug_info`、旧路径和旧 event schema 不作为兼容行为保留。
- [`plans/DONE/training-validation/training-validation-requirements.md`](../../../DONE/training-validation/training-validation-requirements.md) 的 validation 独立开关、cadence、计算语义和“只由实际 global committer 执行、不补做缺失版本”继续成立；MON 只把可更新 `summary.json` 输出替换为独立的 per-version create-only JSON，并定义其可选 Syncer/W&B 投影。

`paper_as_docs/scope.md` 已把文件系统协议能力定义为受支持环境的前置条件，并排除为这些能力新增运行时探针。旧设计中要求启动时执行 deployment capability probe 的条款因此不再是当前实现要求；DAN 仍完整保留受支持环境内的目录持久化、文件发布和 file-before-SQL 顺序。

这些文件不是本包的权威成员，不在本次 `requirements.csv` 中复制其稳定 ID。四份产品成员已经重述本次实现所需的保留或替换边界；候选 `C` 建立后，成员拥有范围内与旧设计冲突的条款由本包目标合同取代，范围外的现行行为继续有效。若实施发现无法同时满足，应先按 workflow 的受控调整流程修改本包中拥有该重叠契约的成员。

### 1.2 执行生命周期归属

本包的执行生命周期由用户指令指定为 `plans/workflow-v2.md`。因此 `AGENTS.md` 中 `SDD Orchestrator Repository Profile` 块所声明的生命周期归属——包括「`sdd-orchestrator` 定义完整生命周期」、「不要求单独的仓库 workflow 文档」以及 `reports/DOING/<work-id>/sdd/` 下的 Coordinator shadow、implementation design、validation design 和 consensus 产物——在本包范围内不适用，执行记录只按 `implementation-plan.md` 第 1 节的六份文件建立。

`AGENTS.md` 的其余各节继续作为上位仓库约束完整成立，至少包括 `Skill Usage`、`Test Organization`、`Change-Scoped Validation and Experiment Reruns`、`Python Documentation`、`Current-Design-Only Project Policy`、`Subagent Usage` 以及末尾的 SHA-256 禁令；`paper_as_docs/scope.md` 的环境与故障边界同样不受本节影响。

该归属来自用户指令，优先于 `AGENTS.md` 的生命周期条款。若后续用户改回 `sdd-orchestrator`，必须先更新本节、第 6 节的检查点说明和五个成员头部的实施入口/生命周期表述，再继续执行；不得在执行中同时按两套生命周期记录证据。

## 2. 契约所有权

| 权威成员 | 稳定 ID | 负责定义 | 不负责定义 |
| --- | --- | --- | --- |
| `durable-artifact-namespace-design.md` | `DAN-*`、`DAN-INV-*` | artifact 路径、父目录持久化、update namespace、publisher 前置条件，以及 runtime cleanup 对当前 artifact 布局的解释 | bootstrap 提交权限、deadline 时间采样、monitor schema 或脚本打包位置 |
| `bootstrap-launch-ownership-design.md` | `BLO-*`、`BLO-INV-*` | bootstrap request 的创建与提交者、source/state 权限、Launcher 顺序、Learner registration 授权 | 动态请求的 deadline 算法、artifact 路径和观测事件 schema |
| `pending-launch-timing-safety-design.md` | `PLT-*` | 共享时间配置校验、fresh wall-clock 样本、deadline/guard/elapsed 判定和 scheduler 返回后的时间边界 | bootstrap 请求由谁提交、pending schema、scheduler 内部 monotonic 搜索实现 |
| `monitor-switch-design.md` | `MON-*` | 观测配置、actor monitor 生命周期、canonical event、debug/validation/W&B 副作用边界，以及 `clean_run` 的打包位置和输出边界 | artifact 路径语法、bootstrap 权限或 authority 状态机 |
| `implementation-plan.md` | `PLAN-*` | 执行顺序、并行所有权、阶段门槛、验证选择、evidence 和完成审计 | 新增、弱化或覆盖上述四份设计拥有的产品行为 |

当实现证据显示设计有缺口时，必须先修改拥有该契约的成员，再同步本 manifest、实施计划和 `requirements.csv`。不得使用“实现计划优先”或笼统的“冲突时以后读文档为准”来保留两套定义。

## 3. 跨成员组合规则

以下规则只说明已有契约如何组合，不创建新的独立产品需求：

1. **提交者与提交时机同时成立。** `bootstrap-launch-ownership-design.md` 决定谁有权提交：Launcher 处理 `bootstrap`，Syncer 只处理 `pbs_scheduler`。`pending-launch-timing-safety-design.md` 决定有权提交的一方何时可以开始外部提交。只有 source 授权与 fresh-time deadline 判定都通过，才允许 `planned -> submitting -> qsub`。
2. **bootstrap 无 ID 请求不进入通用自动消歧。** Syncer 对无 job ID 的 `bootstrap` 请求只读观察，不搜索、不清理、不回退、不接管；pending timing 文档中的自动 search、absence 和 deadline 状态转换只适用于 `pbs_scheduler`，Launcher 的 bootstrap deadline 门禁除外。
3. **路径由 DAN 唯一定义。** Monitor event 中的 `update_relative_path`、`weight_relative_path` 和 `outer_relative_path` 是已经由业务事务提交的规范 run-relative path。Monitor 复制并校验其非空和一致性，但不重新定义或解析 update 文件名。
4. **cleanup 责任分开。** DAN 定义 runtime cleanup 和仍需解析 artifact 的维护工具如何理解当前布局；MON 定义 `clean_run` 移出 runtime package、不得被生产调用、不得向 run root 写输出，以及不保留根脚本专用 pytest。两者必须同时满足。
5. **时间修复先于广泛 monitor 接线。** 任何涉及 `DynamicCapacityService`、`TerminalService` 或 Launcher 的 monitor 改造都必须保留 PLT 的局部时间样本和 BLO 的 source 围栏，不得重新引入 tick-wide `now` 或仅按 state 提交。
6. **上位故障边界保持不变。** 本包不增加 post-`K` scheduler/lease/storage 恢复、Launcher 崩溃自动重放、环境能力探针或旧 run 兼容层。
7. **四个观测开关没有隐藏耦合。** Learner 与 Syncer debug 分别拥有各自 monitor 输出；W&B 以 Syncer debug 为前置；validation 只由 `validation.enabled` 控制并写独立 per-version JSON。Syncer debug 关闭不得关闭 validation，也不得因 validation 开启而创建 Syncer JSONL 或 W&B。

## 4. 阅读与执行顺序

设计审阅按以下顺序进行：

1. 阅读本 README，固定 package boundary 和契约路由。
2. 阅读 DAN，建立 artifact 可见性、路径和 cleanup 基础。
3. 阅读 BLO，建立 bootstrap source 所有权和注册门禁。
4. 阅读 PLT，把 fresh-time 判定组合到 BLO 的 source 分派和既有动态请求状态机。
5. 阅读 MON，理解它对共享路径、runtime service 和工具打包的最终改造范围。
6. 阅读实施计划；从 `PLAN-P0-W01` 开始执行，只在前一 gate 有有效 evidence 后推进。

阅读顺序不改变契约所有权。执行顺序由 `implementation-plan.md` 规定；其中允许的并行工作必须满足文件所有权互斥和汇合门槛。

## 5. 稳定编号与 evidence 索引

| ID 范围 | 权威所有者 | 用途 |
| --- | --- | --- |
| `DAN-001`–`DAN-010`、`DAN-INV-01`–`DAN-INV-04` | DAN | artifact 路径、持久化和清理不变量 |
| `BLO-001`–`BLO-012`、`BLO-INV-01`–`BLO-INV-07` | BLO | bootstrap 提交与 registration 不变量 |
| `PLT-CFG-001`–`PLT-CFG-003`、`PLT-LCH-001`、`PLT-TIM-001`–`PLT-TIM-004`、`PLT-ACT-001`–`PLT-ACT-003`、`PLT-TRM-001`、`PLT-BND-001`、`PLT-TST-001` | PLT | 配置和时间安全验收 |
| `MON-001`–`MON-016` | MON | 观测、validation、W&B 和工具边界验收 |
| `PLAN-P0-W01`–`PLAN-P0-W04`、`PLAN-P0-G01`；`PLAN-P1-W01`–`PLAN-P1-W04`、`PLAN-P1-G01`；`PLAN-P2-W01`–`PLAN-P2-W03`、`PLAN-P2-G01`；`PLAN-P3-W01`–`PLAN-P3-W04`、`PLAN-P3-G01`；`PLAN-P4-W01`–`PLAN-P4-W04`、`PLAN-P4-G01`；`PLAN-P5-W01`–`PLAN-P5-W04`、`PLAN-P5-G01`；`PLAN-P6-W01`–`PLAN-P6-W06`、`PLAN-P6-G01`–`PLAN-P6-G03`、`PLAN-EXP05-S01` | 实施计划 | 阶段工作项、正式场景与 gate |

`requirements.csv` 必须逐行复制上表中的全部稳定 ID，包括 `*-INV-*` 不变量和 PLAN 工作/gate ID，并记录源文件与章节。不得再为同一不变量另造同义需求。章节号、列表号和 README 摘要不得作为 requirement ID。已发布 ID 不重用；受控调整时保留 supersession 历史。

## 6. 完成与搬迁

只有 `implementation-plan.md` 的最终 gate 通过、所有当前 requirement 行均为 `PASS` 或明确的 `LIMITATION_ACCEPTED`，且没有未解释的 `PENDING` 或 `FAIL` 时，整个 package 才能完成。不得把单个成员的实现完成描述为 package 完成。

执行生命周期使用 preparation checkpoint `P`、实现候选 `C`、首次正式提交前的 records-only `R`，以及 finalization commit `F`。其中 `C`、`R` 和 `F` 由 `plans/workflow-v2.md` 第 4、8 节定义；`P` 是本包在该 workflow 之外增加的准备检查点，只用于固定 package boundary 与 requirements 映射（`PLAN-P0-W04`），不改变 workflow 对 `C`、`R`、`F` 的任何要求，也不构成实验候选。2026-09-04 的用户追加要求使 `PLAN-EXP05-S01` 成为必需正式场景，因此本次执行必须建立 `R`。完成时按 `plans/workflow-v2.md` 整体移动五个权威成员和本 README 到 `plans/DONE/fs-diloco-runtime-reliability/`，并把完整执行记录移动到 `reports/checked/fs-diloco-runtime-reliability/`。不得单独移动成员。搬迁时必须把本 README 第 1 节中的 package root、entry、execution plan、execution records 和状态更新为最终 locator，并同时修正第 1.1 节指向 `plans/DONE/` 既有工作的相对链接（搬迁后 `../../DONE/` 前缀不再解析）；执行期旧路径只作为 `execution.md` 中的历史事实保留。应从最终位置执行 package link、evidence locator、活动引用和 `git diff --check` 的 post-move gate，再创建 `F`。
