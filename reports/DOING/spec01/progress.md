# spec01 进度

## 2026-08-24：启动与分支隔离

- 完整读取 `AGENTS.md`、`plans/DOING/spec01.md` 和 `plans/workflow.md`。
- 先用 CodeGraph 检查 Experiment 04 和 admission/authority 调用路径。
- 在 `miyabi-c1` 记录分支、`HEAD`、porcelain v2、workflow 提交与 SHA-256、Experiment 04 文件哈希。
- 现场工作树为 clean。基于 `4a537f57b078d2391b51f91e117412604f1f4af7` 创建 `codex/spec01`，切换前后没有修改 index 分类。
- 当前阶段不运行 `qsub`；Miyabi runtime 验证留待独立 commit 后执行。

## 2026-08-25：决策与术语边界

- 创建 `reports/DOING/spec01/` 的四个工作流文件，并记录当前 workflow SHA-256 与未提交状态。
- 创建 Experiment 05 的 `ADR.md` 和 `GLOSSARY.md`，固定九节点映射、常驻 rank、leader-fenced replacement、child-exit 证据和 canonical 计时口径。
- 只读检查历史九节点 launcher。历史实现没有统一屏障和当前 replacement 闭环，只作为 MPI 映射与环境传播参考，不恢复历史脚本。

## 2026-08-25：生产授权闭环

- 增加严格的 `AllocationLocalTerminationReceipt` 和稳定、bounded、no-follow 的 immutable receipt reader。
- 增加 leader-fenced `authorize_allocation_local_replacement()`：在一个 `_command()` transaction 中验证 run、descriptor、allocation、hostname、PID、instance、stream 和 current ownership，精确失效旧 instance，并创建 `allocation_local_sigkill/submitted` launch authorization。
- `launch_requests` 增加唯一 authorization source 和 receipt digest；bootstrap、PBS scheduler、allocation-local 三种来源使用互斥 schema 约束。
- allocation-local admission 要求完整 `PBS_JOBID` 相等、同 host、同 placement、原 placement epoch、旧 instance 的明确 `expired` 原因和未过期 authorization。PBS scheduler 的既有 admission、terminal 和 DynamicCapacity 路径不变。
- Syncer 仅在显式 `--allocation-local-sigkill-receipt-dir`、`scaling.enabled=false`、当前 `PBS_JOBID` 和 canonical receipt 目录同时成立时扫描回执；授权扫描先于 replacement admission。
- 在现有测试 owner 中增加 receipt 正例、leader fencing、原 instance 精确失效、同 allocation、合法 admission，以及 digest、重复、过期、PID、host、job、stream 和 instance 不匹配负例。没有新增 pytest 文件。
- 修复 current descriptor 与 `tools/summarize_runs.py` 的计时契约缺口：新 descriptor 固化 `created_at`，旧缺字段 descriptor 按当前严格设计拒绝。

## 2026-08-25：Experiment 05 harness

- 创建七场景的九节点 PBS 入口、allocation runner、常驻 rank wrapper、共享文件系统屏障、actor 进程组 lifecycle、故障时序和结构化 evidence。
- rank 0–7 固定运行 Learner；rank 8 固定运行主、后继或候选 Syncer。Learner replacement 在原 rank 和 host 使用三个现有 authorization CLI 参数启动。
- `syncer_failureous` 从确认 primary child 终止后等待 30 秒；`dual_syncer` 确认 candidate 运行并重叠观察 30 秒后终止 primary。
- evidence 先验证 allocation、rank/host、屏障、时序、replacement、无 PBS actor 控制、child 回收和最终 Syncer receipt，再以严格四键逻辑与计算产品 PASS。
- 固定复用 `20260824_144808` DDP/periodic-average 完整 pair；validator 验证 summary、resolved config、source identity 和 SHA-256，不执行 runtime latest 匹配。
- 创建 `README.md`、`ADR.md`、`GLOSSARY.md` 和 `RUNBOOK.md`，明确本地、Miyabi 和 runtime-only 证据边界。

## 2026-08-25：本地静态验证

- `./do_experiments/full_protocol/experiment05/validate.py`：10/10 checks `PASS`。
- `bash -n scripts/miyabi/agent/*.pbs do_experiments/full_protocol/experiment05/{submit.sh,run_experiment.pbs}`：通过。
- Python AST/compile：全部修改和新增 Python 文件通过；Experiment 05 新函数、类和模块 docstring self-check 通过。
- `fs_diloco/storage/schema.sql`：SQLite 内存解析通过。
- `git diff --check`：通过。
- Experiment 04 五个当前文件 SHA-256 与启动快照完全一致。
- Login host 上的 `.venv/bin/ruff` 因 aarch64/x86_64 架构不匹配无法执行；后续按用户明确指示在一个 1 节点 interactive allocation 中补齐 Ruff 和 pytest。详情见 `failures.md`。
- 没有创建实现 commit，没有 push、merge 或修改 `main`；没有提交任何 Experiment 05 九节点正式场景。

## 2026-08-25：静态自审修正

- 两个只读 reviewer 分别审查 production authorization 和 Experiment 05 harness。没有静态 blocking production transaction 错误；三项高风险设计缺口和 reviewer 指出的静态证据缺口均已处理。
- Syncer startup 的每轮 initial admission 前先扫描 allocation-local receipt；已消费 receipt 不再重复报告新授权。
- pre-actor wrapper manifest 固定 rank、host、wrapper PID 和一次性 capability 摘要。终止回执必须公开匹配 preimage，authority 才能失效旧 instance。
- validity 现在关联 arrival/start/exit/done 的 wrapper PID，要求九个 barrier observation、actor PGID 消失、场景启动上限、primary Syncer 启动窗口、完整 resolved workload/quorum 和 authority merge counts。
- 提交前 validator 改用 login-compatible shebang；aarch64 Python 仅传入 compute job。allocation 启动前要求完整 porcelain clean 和提交时的 `SOURCE_COMMIT`。
- validator 增加 subprocess/import allowlist AST 审计、完整 Baseline workload/source/config 校验和逐文件 source snapshot。
- 扩展现有测试，增加 transaction rollback、过期 authorization、host/placement/epoch、wrapper capability、receipt 文件名/重复键/metadata mutation 和 startup ordering 负例。

## 2026-08-25：Miyabi interactive 静态与单元验证

- 按用户明确允许，执行一次 interactive `qsub`：job `2798742.opbs`，`interact-g_n1`，1 节点 `mg0021`，请求 `00:30:00`；结束前正常 `exit`，`qstat` 确认无未完成作业。
- Compute shell 确认 `PBS_JOBID=2798742.opbs`、有效 `PBS_NODEFILE`，默认 modules 为 `nvidia/25.9` 和 `nv-hpcx/25.9`，`.venv/bin/python` 为 aarch64 Python 3.13.13。
- 对最终 21 个修改/新增 Python 文件执行 `.venv/bin/ruff check` 和 `.venv/bin/ruff format --check`：通过。日志：`logs/experiment05/spec01_2798742_ruff_final.log`。
- 最终聚焦 pytest 覆盖 allocation-local reader/authority、leader fencing、schema、run initializer、Syncer composition 和 startup admission：`148 passed in 4.59s`。日志：`logs/experiment05/spec01_2798742_pytest_final.log`。
- 首轮两个测试断言错误及恢复过程见 `failures.md`。未运行 MPI、训练、GPU/NCCL 或七个九节点正式场景。

## 残余风险

- 已通过受影响范围的 148 个聚焦测试，但没有运行 repository-wide pytest；未覆盖部分必须留到正式九节点 runtime 的 MPI、训练和故障时序行为。
- 九节点唯一映射、跨节点时钟偏差、MPI 环境传播、信号送达、进程组清理、Syncer takeover、Learner replacement、loss 和计时门槛只能由 Miyabi runtime 证明。
- wrapper capability 依赖 capability 只保存在 rank wrapper 内存且不传给 actor child。它防止只读取 manifest/authority 的 actor 伪造回执；同 Unix 用户主动读取其他进程内存不属于本实验 capability 的安全边界。
- 固定 Baseline pair 具有共同且完整的历史 source identity，但不声称与尚未提交的 Experiment 05 候选 commit 相同。比较只用于诊断。
- PBS 作业 shell 复用当前仓库和历史可运行脚本的默认 module 环境；正式运行仍需在作业日志确认 `module list`、MPI、CUDA、NCCL 和 Python 环境。

## 建议的 Miyabi 验证顺序

1. `normal`：先验证九节点映射、屏障、terminal、child-exit 和四项门槛。
2. `stagger_4_4`：验证一个 30 秒批次边界。
3. `stagger_3_3_2`：验证两个批次边界和 pre-quorum version 0。
4. `learner_failure_simultaneous`：验证首个 allocation-local receipt、授权和同节点 replacement 闭环。
5. `learner_failure_staggered`：组合 stagger 与 replacement。
6. `syncer_failureous`：验证 authority 条件、SIGKILL 后 30 秒和 successor。
7. `dual_syncer`：最后验证同节点候选、30 秒重叠和 authority takeover。

每个场景先取得独立可审计 commit 身份和有效性证据。无效运行按 workflow 分类后再决定是否重试；不要把无效运行计为产品 FAIL。

## 2026-08-25：本地阶段完成

- 最终 create-only artifact：`reports/DOING/spec01/static_validation.json`。
- Artifact SHA-256：`75424ce08ee72c18de4f0a7847fb417290e7f9968d0e0c834a3b47b1a660be05`。
- Source snapshot aggregate：`d0d3730472fcf63362a3dab6c221fa38600a328e1390be4f4d674554d61a2c0c`。
- Artifact mode：`0444`；10/10 static checks `PASS`；`scope=static_only`；`runtime_claims=[]`。
- 当前状态：`ready for Miyabi validation`。

## 2026-08-25：正式运行首轮与顺序策略

- 按 workflow 提交本地实现候选 `3a87d9fd077da4c9fe0217b0fdb50a16c2892f9a`，提交前工作树 clean。
- 初始作业身份：`2800647` normal、`2800648` stagger_4_4、`2800649` stagger_3_3_2、`2800650` learner_failure_simultaneous、`2800651` learner_failure_staggered、`2800652` syncer_failureous、`2800653` dual_syncer。
- 用户随后要求严格顺序执行。前三个作业已由调度器按时间顺序结束；后四个仍排队，已执行 operator `qdel` 取消，未启动且不作为实验结果。
- 前三个作业均为 `INVALID/target-invalid`：九节点、屏障和启动时序 evidence 完整，但 actor 使用 `Path.resolve()` 后的底层 Python，无法加载 virtualenv 中的 `yaml`。没有产品 PASS/FAIL。
- 在 1 节点 interactive job `2802384.opbs` 复现并确认根因：`.venv/bin/python` 可完整导入 actor 依赖，解析后的底层 Python 稳定缺少 `yaml`。
- 当前修复保留 `.venv/bin/python` symlink，并在 PBS 的 MPI 前增加 actor 依赖 preflight。修复候选提交后，将从 `normal` 重新开始，只有前一场景有效且产品 PASS 才提交下一场景。

## 2026-08-25：`normal` 第二个无效运行

- 候选 `eb21f0553d8824e8e1260143779514be0b0f792f` 的唯一作业 `2802520.opbs` 运行 `00:23:19`，PBS `Exit_status=0`，evidence 为 `INVALID/target-invalid`，不计算产品结果。
- virtualenv 修复通过真实 actor 路径：模型加载成功。Learner 随后因 descriptor 缺少 current `dataset_identity` 在创建数据游标时退出；没有 global update 和终态 summary。
- 当前修复把 dataset 与 tokenizer 的完整不可变身份写入 descriptor，并在 loader 中与 resolved config 精确比对。
- 1 节点 interactive job `2806594.opbs` 在 aarch64 venv 上验证修复：Ruff check/format check 通过，`tests/storage/test_run_initializer.py` 为 `19 passed in 1.84s`。

## 2026-08-25：`normal` 第三个无效运行

- 候选 `9931eec310b852e72e352b51fda2773cb1d5e2d0` 的唯一作业 `2806685.opbs` 运行 `00:09:18`，PBS `Exit_status=0`。global version `25`、loss `3.193641738444567`、canonical time `539.5424966812134s`、final authority Syncer child exit 0，四项产品 gate 均为 true。
- Artifact 仍正确判为 `INVALID/target-invalid`，因为 workload validator 只查询 hot SQLite rows，忽略 current retention 已写入 immutable authority audit batches 的 versions 1–24；有效运行所需的 1–25 quorum 证据因此被误判缺失。
- 当前修复依据 authority committed archive manifest 校验并读取六个 immutable audit batches，按 update ID 与 hot rows 合并后再验证每个 version 的 applied quorum。旧 artifact 保持不可变。
- 1 节点 interactive job `2815937.opbs` 使用 aarch64 venv 完成 Ruff check/format check 和静态 validator；对旧 run 的只读 post-hoc evidence 验证得到 `PASS`、`valid=true`、`product_pass=true`，versions 1–25 均有 4–5 项 applied updates，且读取六个 committed batches。

## 2026-08-25：正式 artifact 完整性回退

- 用 `read_immutable_json()` 复验后，以上 normal 至 learner_failure_staggered 五个 PASS artifacts 均因整数 version keys 在 JSON 编码前后排序语义不同而 content digest mismatch。
- 这些运行保留为 runtime 诊断证据，但不再计入正式七场景 PASS；场景 6 未提交。publisher 改为先 JSON round-trip 规范化再计算 digest，validator 增加整数 key round-trip 检查。
- 1 节点 interactive job `2827525.opbs` 使用 aarch64 venv 完成 Ruff check/format check 和包含新 round-trip 回归的 validator，均 PASS。
- 后续 `normal` 和 `stagger_4_4` artifacts 已证明 `read_immutable_json()` round-trip 成立，确认 digest 修复有效。

## 2026-08-25：产品 loss 门槛调整

- 用户将 current-design loss gate 放宽为严格 `<3.3`。代码、Spec、validator、需求矩阵和文档统一改为唯一 gate `finite_final_mean_loss_below_3_3`，不保留旧名称。
- 调整发生时，旧 source 的 `stagger_4_4` 作业 `2838993.opbs` 已提交并最终以 PBS exit 0 结束；该运行不计入 current design。正式结果表清空。
- 1 节点 interactive job `2846015.opbs` 使用 aarch64 venv 完成 Ruff check/format check，并通过包含严格 `3.3` 边界负例的 validator。
- Current-design `normal` 作业 `2846176.opbs`（source `cd4948b91b629eec5d2bd349d604c4d46e42b5ff`）取得 reader-valid、场景 valid、产品 PASS：四项 gate 包含唯一 `finite_final_mean_loss_below_3_3`；global version `25`、loss `3.189458129685372`、canonical time `561.7729110717773s`，PBS exit 0。
- `stagger_4_4` 作业 `2847127.opbs`（source `5d120757b9017d34790a3c5fd69f3fd76333ba6b`）取得 reader-valid/valid/PASS；两批时序与全部清理条件成立，global version `25`、loss `3.1914904034510254`、canonical time `594.0258584022522s`，PBS exit 0。
- `stagger_3_3_2` 作业 `2852182.opbs`（source `a1a0166af54f4c8ea30d79cb632521c23a2ad683`）取得 reader-valid/valid/PASS；`0s/30s/60s` 三批时序成立，global version `25`、loss `3.1610120278783143`、canonical time `581.6072342395782s`，PBS exit 0。
- `learner_failure_simultaneous` 作业 `2855912.opbs`（source `ec402fa0998197bdfd9215f02da68ac6279aa3f0`）取得 reader-valid/valid/PASS；rank 0 在约 60s 被 SIGKILL，replacement 保持同 host/PBS/stream/placement，epoch/generation 由 1 推进至 2，最终 exit 0。global version `25`、loss `3.20221055559814`、canonical time `559.3549916744232s`。
- `learner_failure_staggered` 作业 `2856285.opbs`（source `25aaa7845bd5295fd3302fd27e4dc74d6087d2a2`）取得 reader-valid/valid/PASS；`0s/30s` 启动、约 60s SIGKILL、同 rank 0/host `mg0954`/PBS/placement replacement 及最终清理均成立。global version `25`、loss `3.190118473768234`、canonical time `565.1592206954956s`。
- `syncer_failureous` 作业 `2857337.opbs`（source `44aab3b2d50dc31aa8b7bb47c0b03b13053d493f`）取得 reader-valid/valid/PASS；rank 8 primary 在约 60s SIGKILL，观察终止后等待 `30.001595s` 在同 rank/host/PBS/wrapper 启动 successor，authority epoch 1 expired 并由 epoch 2 supersede，final authority child exit 0。global version `25`、loss `3.202461651824415`、canonical time `573.692373752594s`。
- `dual_syncer` 作业 `2858226.opbs`（source `d435ba7b100c52c2d9658303033bb781bf37dd62`）取得 reader-valid/valid/PASS；两个 Syncer 在 rank 8/host `mg1003`/同 PBS wrapper 重叠 `30.025521993637085s`，authority 始终单一，primary epoch 1 过期后 candidate 获取 epoch 2 并作为 final authority child exit 0。global version `25`、loss `3.20284746626392`、canonical time `552.3906223773956s`。
- 七个 current-design 场景均已取得 reader-valid、valid、产品 PASS。随后以精确七个 run 目录和两项固定 Baseline 调用 `tools/summarize_runs.py`，生成 `experiment05_summary.csv`（9 rows）与 `experiment05_comparison.json`（14 comparisons）。
- 最终 1 节点 interactive job `2859866.opbs` 在 aarch64 `.venv` 上复核 branch-point 以来的 21 个 Python 文件：Ruff check 与 format check 通过；六个现有 owner test files 共 `148 passed in 8.00s`。日志为 `logs/experiment05/spec01_2859866_{ruff_final,pytest_final}.log`。
- Experiment 04 五个文件的最终 SHA-256 与启动快照逐项一致。最终报告位于 `reports/DOING/spec01/experiment05_report.md`。
- 为使 `tools/summarize_runs.py` 的 CSV 输出通过 repository `git diff --check`，固定 `lineterminator="\n"`，不改变列或数据。1 节点 job `2859993.opbs` 上 Ruff 和包含该工具的 source-snapshot validator 均 PASS；随后重新生成最终 CSV。
