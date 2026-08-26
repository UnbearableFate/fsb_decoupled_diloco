# Spec 实施工作流 v2

本文件只规定实施 Spec 的核心流程。用户要求和适用的 `AGENTS.md` 优先。
使用`miyabi-development` skill来进行测试和实验, 使用codegraph来获取代码库知识.

## 1. 核心原则

1. 只实现当前设计。删除 obsolete 代码、接口、配置、测试和文档，不保留兼容层。
2. 开始前列出必须交付的代码、测试、正式实验、汇总和报告。
3. 用户明确要求实际实验时，代码、静态检查和单元测试通过不代表任务完成。
4. 实验先判断运行有效性，再判断产品 PASS/FAIL。无效运行不得计入正式结果。
5. 优先使用成本最低且足够发现问题的检查，不做与当前风险无关的验证。
6. 测试和实验必须按修改影响范围执行。commit、branch、版本号、SHA 或其他源码身份发生变化，
   本身不能作为全量重跑测试或实验的理由。

## 2. 启动与记录

1. 每个 Spec 在独立 branch 上实施。
2. 使用 `reports/DOING/<spec-id>/` 记录：
   - `execution.md`：范围、环境、验证和实验计划；
   - `requirements.csv`：要求、验证方法、证据和状态；
   - `progress.md`：有效里程碑和实验结果；
   - `failures.md`：影响判断、有效性或资源使用的失败。
   每一笔记录应该包含时间戳和git commit号的前八位.
3. 检查工作区、用户已有修改、不可修改范围和可复用结果。
4. 正式实验前提交当前候选，并保持工作区干净。

## 3. 实现与低成本验证

1. 先检查目标代码、调用路径、配置、测试和共享模块影响，再实现最简单的一致方案。
2. 在执行 `pytest`、Ruff 或其他依赖本地虚拟环境的测试或检查前，遵循 `miyabi-development` 技能的指示，进入 interactive 计算节点后再执行。
3. 依次执行适用检查：
   - shell、PBS 和 Python 语法；
   - 配置、schema 和静态 validator；
   - Ruff、`git diff --check` 和受影响范围测试；
   - repository-wide obsolete 引用检查。
4. HPC 任务在正式多节点作业前，使用最小 compute allocation 验证正式解释器、依赖、配置加载、run 初始化和 actor 入口。
5. 不得在登录节点运行训练、GPU、MPI 或分布式 workload。
6. 目标实验目录未变化，只能证明文件未变化；共享生产代码发生修改时，必须说明可能影响。

## 4. 正式实验

1. 提交前检查 PBS 脚本语法、`group_list`、节点数、queue 和实用 walltime。
2. 按 Spec 规定的顺序和并发关系运行；有前序条件时，前一场景有效并通过后才运行下一场景。
3. 提交后使用后台 monitor 或有界等待，不做高频 scheduler 轮询。
4. 每个场景记录 scenario、commit、job ID、run ID、artifact、有效性和核心指标。
5. artifact 发布后立即使用正式 reader 回读。回读失败时，场景无效。
6. 失败运行保留日志和身份，但不得进入正式汇总。

## 5. 执行期间的变更

1. 代码、配置、门槛、evidence 或实验流程发生变更后，先列出直接受影响的模块、行为、test
   owner 和实验场景。
2. 只重跑覆盖修改影响范围的最小测试集合，以及与修改最相关、影响程度最大的正式实验。
   一个路径足以验证时，先只运行该路径。
3. 禁止仅因 commit、branch、版本号、SHA 或其他源码身份变化而重跑完整测试集或全部实验。
   不得为了让 evidence 使用同一源码版本而全量重跑。
4. 只有受影响检查失败、新证据表明影响范围更大、修改实际影响所有场景共用路径，或用户、当前
   Spec 明确要求时，才扩大测试或实验范围。扩大范围时，记录影响依据。
5. 仅修改文档或展示格式时，不运行 runtime 测试或实验；只执行直接相关的静态检查。
6. 当前设计变化后，删除旧名称、旧 gate 和旧结果引用，不增加兼容分支。

## 6. 失败处理

1. 正式实验失败后，先定位最早失败点，并在最低成本环境中复现和修复；不要直接重复提交相同方案。
2. 将能提前发现该问题的检查加入现有 validator、测试或 runbook。
3. 失败分类为 `expected-red`、`product-failure`、`harness-failure`、`target-invalid` 或 `infra-invalid`。
4. 同一验证域连续出现 3 次 `product-failure` 或 `harness-failure` 后，停止重复方案并完成 failure review。

## 7. 汇总与完成

1. 所有必需场景有效后，使用明确的 run 目录执行 `tools/summarize_runs.py`；不得使用 `latest` 或模糊匹配。
2. 检查输入数量、输出行数、关键 identity、digest 和 `git diff --check`。
3. 实验报告记录正式结果、无效运行、执行问题、修复、Baseline 比较和已知风险。
4. 完成前逐项检查 `requirements.csv`，不得保留未完成要求或缺失证据。
5. 确认最终测试通过、工作区干净，并且没有本 Spec 遗留的 queued/running 作业。
6. 只有代码、必需实验、汇总和报告全部完成后，才能声称完成。
7. 完成后将 Spec 移至 `plans/DONE/<spec-id>/`，将报告移至 `reports/checked/<spec-id>/`。
