# Spec 实施工作流

本文件规定实施 Spec 的固定执行骨架。Spec 说明目标和约束；Agent 根据当前仓库事实决定代码设计、实现方法和验证方式。用户要求与适用的 `AGENTS.md` 优先。

## 1. 核心原则

1. **只实现当前设计**：删除不属于当前设计的旧代码、接口、配置、测试和文档，不保留兼容层。
2. **目标与判据分工**：Spec 应说明目标、约束和期望结果；用户给出的数值阈值或硬条件直接作为验收依据，例如运行时间小于 N、最终 loss 小于 X。信息不足时，Agent 根据系统契约和风险补全指标与证据要求，并在正式实验前记录；无需为此实现专用或硬编码的 Checker。
3. **Agent 自主实施**：Agent 自行决定代码结构、实现顺序、工具、分工、审查方法、测试组合和实验方案，以最简洁、最一致的实现达到目标。

## 2. 启动与报告

每个 Spec 在独立 branch 上实施。Spec ID 取 Spec 文件名去掉 `.md`，在 `plans/DOING/**` 和 `plans/DONE/**` 中全局唯一，并只包含 `[A-Za-z0-9._-]`。
固定报告目录为 `reports/DOING/<spec-id>/`，包含 `execution.md`、`requirements.csv`、`progress.md` 和 `failures.md`。
`execution.md` 记录 Spec ID、branch point、`plans/workflow.md` 所在 commit、当前仓库事实、实现范围、验证策略及证据复用边界。
`requirements.csv` 使用 `requirement_id,outcome,verification,evidence,status`，将用户结果和 Agent 补全的验收判据映射到证据。
`progress.md` 只记录有意义的里程碑和证据；`failures.md` 只记录影响实现判断、实验有效性、正式证据或资源使用的失败。

## 3. 实施与验收

1. 检查当前代码、配置、测试、运行环境和用户已有改动，再形成最简实现；删除与当前设计冲突的 obsolete 内容。
2. 实现后审查受影响模块及调用路径，并按变更影响选择最小充分验证；不强制与变更无关的单元测试或实验。
3. 正式实验只在 Spec 要求或 Agent 认为验收需要时执行。运行前进行记录目标实现、配置、工作负载和有效性条件；运行后先确认实验有效，再由 Agent 综合测试结果、实验数据和其他证据判断目标是否达成。
4. 每次正式或优化实验前，必须确认当前候选已提交为 Git commit，并以该 commit 对应的代码运行。候选内容发生变化时，先提交本 Spec 范围内的变更；不得混入未提交内容或无关用户改动。将 commit hash 与实验身份和结果记录到 `progress.md`。

## 4. 验收后优化

首次满足全部验收条件后，将对应 commit 记录为已通过基线。Agent 随后执行“审查运行证据和关联代码 → 发现问题 → 修改代码 → 再次实验”的循环，至多完成 3 轮有效优化实验。
优化目标按以下优先级依次比较：用户在 Spec 中指定的优化目标（可缺省）、训练时间、最终 loss。较低优先级的改进不得以恶化较高优先级目标为代价。
每轮候选都必须继续满足用户最初设定的全部阈值和硬条件；不满足时不得取代此前已通过的 commit。
每轮记录发现的问题、代码修改、commit hash、实验身份、指标和取舍。`target-invalid`、`infra-invalid` 或 `harness-failure` 不计入 3 轮有效优化实验，但仍受失败复审规则限制。

## 5. 失败与完成

失败分类为 `expected-red`、`product-failure`、`harness-failure`、`target-invalid` 和 `infra-invalid`；`harness-failure` 仅指 fixture、launcher、故障注入、证据采集或分析方法使实验无法可靠评价产品。
同一验证域连续出现 3 次 `product-failure` 或 `harness-failure` 后，停止重复同一方案并完成 failure review；只有实质修改设计、根因假设或验证方法后才能继续，其他类别不计入次数。
优化循环完成或已无合理改进后，从仍满足用户最初阈值的 commit 中按优化优先级选择最终版本。全部验收结果已有有效证据，仓库各层与当前设计一致，且已知风险已记录后，将 Spec 移至 `plans/DONE/<spec-id>/`，报告移至 `reports/checked/<spec-id>/`。
