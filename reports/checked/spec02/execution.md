# Spec 02 执行计划

## 启动记录

- 记录时间：2026-08-26T00:35:19+09:00
- 记录提交：`f7760b32`
- 主机：`miyabi-c2`
- PBS 上下文：`PBS_JOBID` 和 `PBS_NODEFILE` 均为空。
- 工作流：Miyabi control-plane 工作流。登录节点仅用于文件、Git、静态 shell/PBS 检查、dependency-light validator、作业提交和监控；项目 Python、Ruff、pytest、预处理、训练及重依赖导入必须在 PBS 计算节点运行。
- 实施分支：`codex/spec02`，基于 `f7760b320766be53900789b76d384531aae7ff38`。
- `plans/workflow-v2.md` 所在提交：`f7760b320766be53900789b76d384531aae7ff38`。
- `AGENTS.md` SHA-256：`04322acdab583d91182a9c83cca5c3e3ae0f36ae0b7ed9e4450be07fbfa29d47`。
- `plans/workflow-v2.md` SHA-256：`645175f4cee0e38d219ccd68f6f5cb2c5316d9fe0c15ff67084dfc48cae6867f`。
- 当前 `plans/DOING/spec/spec02.md` SHA-256：`8acbc841c742932d9a879b19269ee8c1f62a084634453a1407945fe15f87c90e`。
- 初始工作区：仅 `plans/DOING/spec/spec02.md` 有未提交修改。该用户修改新增 Experiment 04 `learner_failure_staggered`、Experiment 05 `syncer_failureous` 的兼容性、`training_time_seconds <= 1200`、最终 loss `<= 3.3` 和显式汇总要求；实施时必须保留。

## 必须交付的代码与配置

1. 唯一的全局真实数据配方、内容寻址制品、严格 reader、单构建者、原子 manifest-last 发布、quarantine 和确定性恢复。
2. 绝对共享 `data.cache_dir`、Hugging Face 原始缓存目录和预处理制品目录；正式配置固定使用 `/work/xg24i002/...` durable shared storage。
3. 受保护的 run-local data binding，并接入 genesis、takeover、leader fencing 和 artifact policy。
4. Learner 只读映射制品的批次路径；删除 Learner 的真实数据 tokenizer、`load_dataset` 和全文物化路径。
5. 分离 model loader 与 tokenizer loader；synthetic 路径保持单一且无需 tokenizer。
6. cold/warm 启动 telemetry。
7. 仅保留 `bootstrap_admission_timeout_seconds` 和 `syncer_initial_admission_overlap_seconds`。
8. Experiment 05 的单次 dependency-light 静态 validator、create-only identity artifact、login `.venv` Python 和 compute-only identity/import 检查。
9. Experiment 04 `learner_failure_staggered` 与 Experiment 05 `syncer_failureous` 两种正式模式的当前接口支持。
10. 配置、脚本、网站、生成式 reference、Architecture、Concepts、Getting Started、User Guide、Experiment 04/05 README/ADR/RUNBOOK 全部只描述当前设计。

## 必须交付的验证

1. shell、PBS 与 Python 静态语法；literal `group_list`；配置/schema/static validator。
2. Ruff、`git diff --check`、受影响测试 owner 和 repository-wide obsolete 引用检查。
3. 配方 identity、并发/crash recovery、安全 reader、binding/fence、cache hit、8 Learner 只读复用、预处理语义、cursor、synthetic、admission、validator 和 telemetry 覆盖。
4. confirmed PBS 计算节点上的配置加载、run 初始化、cold miss、warm hit、正式 reader 回读、actor 入口和不超过约 10 optimizer steps 的真实 GPT-2/WikiText-2 单节点 smoke。
5. 正式实验前提交候选提交并保持工作区干净。

## 必须交付的正式实验

1. 使用隔离且初始为空的共享 cache，运行 Experiment 04 `learner_failure_staggered` cold 场景。
2. 使用相同配方、cache root 和 payload，运行不同 run ID 的 Experiment 05 `syncer_failureous` warm 场景。
3. 每个场景记录 commit、PBS job ID、run ID、artifact、recipe/payload SHA、有效性和核心指标，并在发布后立即由正式 reader 回读。
4. 两个有效场景均要求 canonical Syncer `training_time_seconds <= 1200` 且最终 loss `<= 3.3`，并满足各实验既有 PASS 公式。
5. 使用两个明确 run 目录调用 `tools/summarize_runs.py`，核对输入数、输出行数、identity、cold/warm telemetry 和产品指标。

## 必须交付的报告与完成动作

1. 持续维护 `requirements.csv`、`progress.md` 和 `failures.md`。
2. 在 `experiment_report.md` 记录有效运行、无效运行、修复、Baseline 比较和残余风险。
3. 确认没有本 Spec 遗留的 queued/running PBS 作业。
4. 逐项关闭 requirement，并把 Spec 移到 `plans/DONE/spec02/`、报告移到 `reports/checked/spec02/`。
5. 最终分支只报告 `ready to merge`；不 merge `main`、不 push、不改写历史。
