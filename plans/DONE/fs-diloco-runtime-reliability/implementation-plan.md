# FS-DiLoCo 运行时可靠性设计包实施计划

**状态：** COMPLETED

**Package Work ID：** `fs-diloco-runtime-reliability`

**成员 ID：** `implementation-plan`

**文档包入口：** `README.md`

**执行流程：** `plans/workflow-v2.md`

**权威范围：** 本文件只拥有实施顺序、文件所有权、阶段 gate、验证选择、evidence 和完成审计。产品行为由 README 列出的 DAN、BLO、PLT 和 MON 成员分别拥有；本计划不得新增、弱化或覆盖其契约。

## 1. 固定输入与执行记录

执行期输入位于 `plans/DOING/spec/new-monitor-and-fix-bug/`，由 `README.md` 精确列出五个权威成员；完成后整个包的当前 locator 是 `plans/DONE/fs-diloco-runtime-reliability/`。`README.md` 是排除在权威成员清单之外的 entry/manifest。相邻文件、历史报告或审查记录均不自动纳入。`AGENTS.md` 与 `paper_as_docs/scope.md` 是解释本包所必需的外部上位约束；它们不成为 package 成员或产品 requirement，但 preparation checkpoint `P` 和候选 `C` 必须包含本次执行实际采用的版本。

执行开始时创建并由 Coordinator 单写以下记录：

```text
reports/checked/fs-diloco-runtime-reliability/
├── execution.md
├── requirements.csv
├── progress.md
├── failures.md
├── jobs.csv
└── report.md          # 阶段 6 形成的最终实施与验证报告
```

`execution.md` 必须记录 package root、entry 的排除状态、五个权威成员、成员的 committed/worktree-only 状态、契约所有权、阅读与执行顺序以及本文件是 execution-plan member。它还必须记录实际采用的 `AGENTS.md`、`paper_as_docs/scope.md` 和 `plans/workflow-v2.md` 版本及 Git 状态。`requirements.csv` 复制成员提供的稳定 ID，不从本计划的说明文字或 README 摘要推导产品需求。本包的 Python 验证需要 interactive allocation，因此 PBS 工作从一开始就在 scope 内，`jobs.csv` 必须创建并记录每个 allocation 的完整生命周期。`report.md` 在阶段 6 汇总实现、验证、未执行的正式场景和剩余限制；没有正式实验时也必须明确记录这一事实。

## 2. 全局执行约束

1. 使用独立任务分支，保留无关工作；每次只 stage 当前阶段拥有的路径。
2. 开始改动前使用 CodeGraph 和 live source 核对调用路径、当前接口和最近的测试 owner。若代码已漂移，先记录事实；若影响契约，按 workflow 的受控调整流程修改拥有该契约的成员。
3. Python 测试、Ruff 和项目虚拟环境检查只能在 Miyabi interactive compute node 上执行。同一连续验证窗口复用一个已记录 allocation；login node 只做控制面工作。
4. 验证按行为影响从小到大展开。不得仅因 commit 或 source identity 改变而重跑全部测试或实验。
5. 2026-09-04 的用户追加要求把一个 Experiment 05 `normal` AdamW 正式场景加入完成门槛。除该场景外，本包不默认要求其他 candidate training、正式 PBS 训练、性能基准或多节点实验。执行必须保留 preparation checkpoint `P`、通过低成本验证的实现候选 `C`、首次正式提交前的 records-only `R` 和 finalization commit `F`。若影响分析证明确定性测试还不能覆盖另一个本包必须验证的实际 PBS、进程组合或在线 W&B 边界，应按 workflow 记录验证扩大的证据与原因，仅增加最小受影响场景。验证范围扩大本身不等于设计调整；只有场景改变 acceptance、执行 gate 或产品契约时，才适用 workflow 第 6 节的受控调整流程。
6. 不新增旧 run 兼容、schema 迁移、配置别名、fallback、环境探针、内容摘要或 post-`K` 恢复状态机。
7. 共享模块按本计划的串行 gate 修改。并行轨道不得同时编辑同一生产文件或测试 owner；发生新增重叠时先停在汇合 gate 重新分配所有权。

## 3. 阶段 0：固定 package boundary 与实现映射

### 3.1 工作

- **PLAN-P0-W01** — 创建执行记录，登记稳定 Work ID、package root、entry 排除关系、精确权威成员、契约所有权、阅读/执行顺序和文件状态；同时记录实际采用的 `AGENTS.md`、`paper_as_docs/scope.md` 与 workflow 版本及 Git 状态；把全部 DAN、BLO、PLT、MON 与 PLAN ID 写入 `requirements.csv`。
- **PLAN-P0-W02** — 使用 CodeGraph 和 live source 生成受影响模块、调用边、测试 owner 和文档/website 引用的映射。至少覆盖 `RunPaths`、目录与 artifact publisher、initializer、Authority pending 操作、Launcher、Learner registration、DynamicCapacityService、TerminalService、monitor/validation/W&B、runtime cleanup 和 `clean_run`。
- **PLAN-P0-W03** — 在 `progress.md` 记录初始影响判断：哪些检查可静态完成、哪些 Python 检查需要 interactive allocation，以及为什么默认不需要正式训练或正式 PBS 场景。
- **PLAN-P0-W04** — 在 package boundary、requirements 映射和准备记录完整后创建 preparation checkpoint `P`；`P` 必须包含本 README、五个权威成员，以及本次执行依赖的 `AGENTS.md` 和 `paper_as_docs/scope.md` 版本，但不得顺带提交不相关的 `paper_as_docs/` 内容。记录使用前八位标识，但 checkpoint 不尝试包含自己的 commit identity。

### 3.2 门槛

- **PLAN-P0-G01** — Package boundary、全部稳定 ID、外部上位约束的版本与 Git 状态、每个生产路径的唯一契约所有者和最接近测试 owner 均已记录；checkpoint `P` 可以从独立任务分支完整解释本包，且尚未修改 runtime 行为。

## 4. 阶段 1：两个互斥基础轨道

阶段 1 允许并行，但只允许以下互斥所有权。任一轨道发现必须修改另一轨道拥有的文件时，记录发现并等待汇合，不得越界编辑。

### 4.1 轨道 A：artifact 基础

- **PLAN-P1-W01** — 按 DAN 实现 flat update path、durable directory-chain、update batch helper 和 create-only publisher 父目录前置条件。
- **PLAN-P1-W02** — 把第一批 namespace、global/data/final-root 动态父链及其故障前缀接入 initializer/storage 路径。

轨道 A 初始生产所有权：`fs_diloco/storage/paths.py`、`atomic_io.py`、`run_initializer.py`、`tensor_codec.py`、`data_artifact.py`、`fs_diloco/tools/init_run.py`，以及这些模块的既有 storage/tensor/initializer 测试 owner。

### 4.2 轨道 B：bootstrap authority 基础

- **PLAN-P1-W03** — 按 BLO 把 expected source 纳入 pending CAS，并收紧 bootstrap registration：调用方先规范化 PBS job ID，SQL 只比较规范值。
- **PLAN-P1-W04** — 为 source/state/revision/request/job-ID 围栏补充 Authority 层确定性测试，不改变 Launcher 调用顺序或 DynamicCapacityService。

轨道 B 初始生产所有权：`fs_diloco/storage/authority.py`，以及对应的 membership/launch-authorization 测试 owner。

### 4.3 汇合门槛

- **PLAN-P1-G01** — DAN 的基础 publisher/目录不变量和 BLO 的 source/registration 围栏分别通过最小测试；两轨道没有未合并的接口假设、同文件并行改动或未记录冲突。

## 5. 阶段 2：完成 artifact namespace 生产路径

### 5.1 工作

- **PLAN-P2-W01** — 接入 Syncer 批次准备、global publication 和 Learner flat update publication；Learner 与通用 publisher 均不得创建 update 父目录。
- **PLAN-P2-W02** — 更新 runtime cleanup 和分析路径，只接受当前布局并删除旧布局执行分支。`clean_run` 的路径解析、移动与输出约束作为 DAN/MON 汇合项留到阶段 5 一次完成，避免先改旧入口再搬迁。
- **PLAN-P2-W03** — 更新当前配置示例、文档和受影响 website source，执行旧路径残留审计。

### 5.2 门槛

- **PLAN-P2-G01** — `DAN-001`–`DAN-006`、`DAN-008`–`DAN-010` 与 `DAN-INV-01`–`DAN-INV-04` 均有实现和验证 evidence；`DAN-007` 的 runtime cleanup 部分已通过，只有明确属于根 `clean_run` 的 current-layout/retained-set evidence 标记为 `PARTIAL` 并以 `PLAN-P5-G01` 为唯一 deferred gate。`DAN-INV-01` 与 `DAN-004` 中关于 quiescent `error` run offline cleanup 的句子是范围豁免，不要求本阶段或后续阶段提供 namespace 删除证据。故障前缀没有形成 SQLite 已提交但路径缺失的状态；除尚未移动的旧 `clean_run` 入口外，当前执行面没有旧 update layout 读写或兼容分支。

## 6. 阶段 3：完成 bootstrap 单一提交所有权

### 6.1 工作

- **PLAN-P3-W01** — DynamicCapacityService 先按 source 分派：无 ID bootstrap 只读观察；只有 `pbs_scheduler` 可进入自动 submit/search/absence/deadline 状态机。
- **PLAN-P3-W02** — Learner bootstrap registration 增加有界只读等待，并在 Authority mutation 中重复校验 source、request、state 和规范化 job ID。
- **PLAN-P3-W03** — Launcher 改为完整预留 bootstrap slots、明确提交 Syncer，再逐个执行 bootstrap `planned -> submitting -> qsub -> persist result`。这个不可分割的提交序列同时实现 PLT 第 5.4 节的 transition 前和 transition 返回后两次 fresh `before` 判定，以及 qsub 返回后的结果持久化规则；在 Authority 门禁完成前不得提前改变该顺序。
- **PLAN-P3-W04** — 使用 barrier、event 或可控 fake 验证 Launcher、Syncer 和早启动 Learner 的交错，包括 SQLite transition 延迟跨过 deadline 后不进入 qsub；不使用任意 `sleep`。把 Launcher 已覆盖的 PLT requirement 记为 `PARTIAL` evidence，直到阶段 4 完成同一 requirement 的动态请求与共享边界后再判定最终状态。

### 6.2 门槛

- **PLAN-P3-G01** — `BLO-001`–`BLO-012` 与 `BLO-INV-01`–`BLO-INV-07` 均有实现和验证 evidence；一个 bootstrap request 至多发生一次 Learner `qsub`，无 ID `bootstrap` 不被 Syncer 搜索、清理、回退或接管，首个未明确成功的 bootstrap 提交阻止后续 bootstrap `qsub`，`pbs_scheduler` 动态提交仍按配置工作。

## 7. 阶段 4：pending launch 配置与时间安全

本阶段依赖 BLO 的 source 分派。PLT 的自动 deadline 转移只应用到 `pbs_scheduler`；Launcher 对 `bootstrap` 的提交前 deadline 门禁同时满足 BLO 和 PLT。

### 7.1 工作

- **PLAN-P4-W01** — 把共享 pending-launch 时间字段的正值与比例校验移出 `scaling.enabled` 分支，并验证 resolved config 失败先于所有 qsub。
- **PLAN-P4-W02** — 移除 DynamicCapacityService 跨 slot、跨 scheduler 调用传播的 tick-wide 时间；在 submit、search、known-job、replacement、observation、cooldown 和 request creation 的动作边界采样，并在 `planned -> submitting` 返回后、实际 qsub 前执行第二次 before 判定。重跑阶段 3 已实现的 Launcher 双检查，作为同一 PLT requirement 的另一 source 分支 evidence。
- **PLAN-P4-W03** — TerminalService 在 pending reconciliation 返回后为 service-level deadline 决策重新采样；scheduler query 后不得把调用前时间传入 hard-crash mutation。`resolve_hard_crash()` 改用 Authority 事务内 fresh-time 与 commit safety，使 scheduler 延迟、SQLite 等待或 commit retry 不能越过 lease guard band 后仍提交。保留既有 error 分类，不新增 post-`K` 故障检测、接管或恢复。
- **PLAN-P4-W04** — 以可控 fake clock 和 scheduler hook 覆盖 before/guard/elapsed、positive evidence 优先和多 slot 阻塞，不使用真实 sleep。

### 7.2 门槛

- **PLAN-P4-G01** — PLT 第 6 节全部 requirement ID 有实现和验证 evidence；BLO 的 source 权限矩阵未回归；无效 disabled-scaling 时间配置的 Initializer、Syncer 和 Learner qsub 总数为零。

## 8. 阶段 5：monitor、validation、W&B 与工具打包

本阶段最后执行共享 runtime 接线，必须在 DAN、BLO 和 PLT gate 后开始。它可以重写 monitor 相关模块，但不得改变前三个成员拥有的路径、source 或时间语义。

### 8.1 工作

- **PLAN-P5-W01** — 建立 active-only `ActorMonitor`、`LearnerMonitor`、`SyncerMonitor`、独立 `ValidationRunner` 和 `WandbReporter` 的单层职责与生命周期；移除旧统一 Monitor、always-on telemetry、重复输出和过时开关。
- **PLAN-P5-W02** — 把 active debug actor 输出收敛到 `diagnostics/{learner,syncer}/` 的 canonical events，把 validation 收敛到独立 `diagnostics/validation/g{version}.json`；应用 Learner debug、Syncer debug、validation 和 W&B 的明确 gate，证明 validation 不依赖 Syncer debug，并确保关闭功能不触达对应组件构造、logger、目录、I/O、GPU、import 或网络边界。
- **PLAN-P5-W03** — 把 `clean_run` 移到根 `tools/`，删除 runtime 模块入口和专用 pytest；按 DAN 解释当前 artifact layout，按 MON 拒绝 run-root 内文件输出。更新 Experiment 05、website source 和当前文档引用；通过 `website/scripts/generate_reference.py` 重新生成 Reference 数据，不手工编辑 `website/app/reference-data/api-manifest.json` 或 `api-index.ts`。
- **PLAN-P5-W04** — 验证 active-only canonical event schema、单写者、失败语义、final recovery、Learner debug 聚合、validation cadence 与 create-only JSON、W&B init/resume/directory/summary mapping、disabled zero-side-effect，以及未变化轮询不写 event。

### 8.2 门槛

- **PLAN-P5-G01** — `MON-001`–`MON-016` 均有实现和验证 evidence；补齐 `DAN-007` 的根 `clean_run` current-layout/retained-set evidence 后，全部 DAN requirement 与 invariant 均可最终判定；BLO source ownership 和 PLT fresh-time 测试仍通过其最小受影响集合；当前执行面没有旧 telemetry、旧开关或旧工具入口。

## 9. 阶段 6：集成审计、完成和搬迁

### 9.1 工作

- **PLAN-P6-W01** — 在一个已记录的 Miyabi interactive allocation 中，按受影响行为运行各阶段最小 Python 测试和 Ruff。只有共享失败证据证明影响扩大时才增加 owner 测试，并在 `progress.md` 记录原因。
- **PLAN-P6-W02** — 执行仓库范围静态审计：旧 update layout、旧 monitor/event/config 名、`fs_diloco.tools.clean_run`、不受 source 约束的 Syncer qsub、跨阻塞调用复用的 tick-wide time、兼容/fallback/schema/config 残留，以及 package 内部链接。
- **PLAN-P6-W03** — 低成本验证和静态审计通过后，创建包含完整 package、实现、测试、当前文档、上位约束和执行记录的候选 `C`，并建立干净的 detached candidate checkout。按 workflow 第 4 节完成覆盖 `normal`/`adamw` 实际 materializer、生产 loader、提交参数、输出路径和 report-root 的 executable formal preflight；preflight 通过后在 control worktree 建立 records-only `R`，再进入正式提交。
- **PLAN-P6-W06** — 从固定到 `C` 的干净 detached checkout，使用当前 `do_experiments/full_protocol/experiment05/submit.sh normal adamw` 提交且只提交 `PLAN-EXP05-S01`。提交前预建 `jobs.csv` 行；作业结束后同时核对 live/history scheduler 状态、正式 evidence 和生产 reader readback。无效运行不得满足场景，必须按 workflow 保留并分类；只有行为证据证明需要时才扩大到其他 Experiment 05 场景。
- **PLAN-P6-W04** — Coordinator 逐行审计 `requirements.csv`，把当前需求收敛为 `PASS` 或有明确授权与证据的 `LIMITATION_ACCEPTED`；`PENDING`、`FAIL`、未登记调整和无 evidence 的概括性 PASS 均阻止完成。随后写入 `report.md`，汇总实现范围、验证命令与环境、正式场景或其不适用理由、失败、限制和兼容性影响。
- **PLAN-P6-W05** — 按 workflow 整体移动本 package 和报告包，更新 README 当前 locator 与 relocation manifest，从最终位置执行链接、evidence locator、活动引用和 `git diff --check` 的 post-move gate，再创建 finalization commit `F`。若搬迁需要改变代码、测试、validator、harness、行为或 evidence 语义，停止 finalization，先建立新 `C` 并执行受影响验证。

### 9.2 门槛

- **PLAN-P6-G01** — 四份产品设计的全部当前 requirement 均由要求的 evidence 支持；各成员的完成条件、跨成员组合规则和本计划 gate 同时满足。
- **PLAN-P6-G02** — 最终位置可独立解释 package boundary、实现、验证、未执行项和剩余限制；没有成员被单独搬迁，也没有把文档检查表述为 runtime、PBS、GPU、training 或 W&B 验证。
- **PLAN-P6-G03** — `PLAN-EXP05-S01` 有一个对候选 `C` 有效、产品 PASS 且经生产 reader 成功回读的 create-only 正式 artifact；对应 PBS job 已核对为终态，所有 actor 进程组已回收，且 `jobs.csv` 不留 queued/running 条目。

### 9.3 用户要求的正式场景

- **PLAN-EXP05-S01** — 在所有低成本验证通过且 `C`、detached checkout、formal preflight 与 `R` 均建立后，最后运行一次 Experiment 05 `normal` AdamW 完整场景。该场景使用候选中的 `experiment_adamw.yaml` 和当前 production/harness 入口，必须达到 resolved `K=25`、`run_state.phase=finalized`、最终 Syncer 与全部 rank 正常退出并回收、`training_time_seconds` 为有限值且严格小于 `1200.0`、目标 `syncer_cycle` 的 `train/mean_snapshot_last_step_loss` 为有限值且严格小于 `3.15`，以及 `diagnostics/validation/g25.json` 为 schema 与 identity 均有效的 `succeeded` 记录。正式 evidence 顶层必须同时为 validity true、product PASS，并精确标识 `C`；artifact 发布后必须通过生产 reader 从显式 run root 回读。该场景用于确认本包的当前路径、authority、pending timing、monitor、validation、retention 与 Experiment 05 consumer 能组合运行，不要求相对历史 baseline 的性能改善，也不得以历史 evidence 替代本次运行。

## 10. 验证矩阵与扩大条件

| 行为面 | 初始测试 owner | 默认 evidence |
| --- | --- | --- |
| artifact 路径、publisher、initializer、cleanup | DAN 第 14 节列出的既有测试 | deterministic unit/fault-prefix tests + static residual audit |
| Authority source CAS 与 registration | BLO 第 12、15 节列出的既有测试 | deterministic transaction/interleaving tests |
| Launcher、DynamicCapacityService、Learner bootstrap | BLO 与 PLT 指定的既有测试 | fake qsub/scheduler + barrier/event |
| config 与 fresh-time terminal behavior | PLT 第 8 节列出的既有 config、launcher、terminal 与 state-machine 测试 | fake clock + scheduler/transaction hook |
| monitor、独立 validation JSON、W&B 和 Experiment 05 consumer | MON 第 12 节指定的 owner | switch matrix + injected failure + static call-path/consumer checks |
| package 与 current-reference consistency | `README.md` 和各权威成员 | Markdown/link/reference/static diff checks |

`PLAN-EXP05-S01` 是用户明确要求的唯一默认正式 PBS gate。若测试或实现证据显示 `qsub`、在线 W&B 或另一实际进程组合仍无法由确定性 fake 与该场景覆盖，应记录影响分析与扩大理由，并只增加最小受影响场景。仅增加验证不要求修改产品设计；若新增场景改变 acceptance、执行 gate 或产品契约，则必须先按 workflow 的受控调整流程更新对应契约所有者、稳定场景 ID、`requirements.csv`、`jobs.csv` 和 candidate/record 生命周期。除 `PLAN-EXP05-S01` 外，训练、性能和多节点实验不因本包的控制面与观测改造自动成为要求；旧正式结果只保留为历史证据，不得替代本次候选的场景。

## 11. 完成定义

单个阶段或成员通过不等于 package 完成。只有 `PLAN-P6-G01`、`PLAN-P6-G02` 与 `PLAN-P6-G03` 均通过、workflow 的最终 requirement/job-ledger 审计无阻塞项、post-move gate 在最终路径执行成功，且所有失败、跳过和环境限制均有准确记录时，Work ID `fs-diloco-runtime-reliability` 才能标记完成。
