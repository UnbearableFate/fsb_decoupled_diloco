# 阶段 0 受影响范围索引

## 记录信息

- 记录时间：`2026-08-30T19:48:39+09:00`
- 起始版本：`b6681c4`
- 对应工作项：`PLAN-P0-W02`、`PLAN-P0-G02`
- 证据来源：CodeGraph live-source 查询、工作区源码和测试文件清单、`03-2-authority-migration.md` 第 10.1 节
- 结论：live source 与 03-2 的迁移范围一致，没有发现需要调整契约或阶段顺序的漂移

本文件只索引受影响路径、目标阶段和测试所有者，不定义运行时契约。阶段实施前仍需按实际修改重新确认直接影响范围。

## 生产模块

| 路径 | 当前职责或旧依赖 | 目标阶段 | 测试所有者或验证 |
| --- | --- | --- | --- |
| `fs_diloco/core/config.py` | 旧 staleness、polling、history、admission、terminal 配置面 | P1、P7 | `tests/test_config.py` |
| `fs_diloco/core/run_descriptor.py` | Descriptor、配置摘要和 actor 加载入口 | P1 删除 | `tests/storage/test_run_initializer.py`、actor entrypoint 测试 |
| `fs_diloco/modeling/param_index.py` | 确定性 index builder 和持久 index reader | P1、P3 | `tests/test_param_index_roundtrip.py`、`tests/test_tensor_codec.py` |
| `fs_diloco/modeling/hf_data.py` | 真实数据预处理和读取 | P1、P3 | `tests/test_hf_inputs.py`、`tests/test_data_shuffle.py`、`tests/storage/test_data_artifact.py` |
| `fs_diloco/modeling/hf_model.py` | Compute-side model 构造 | P1 | Initializer、Learner、Syncer 受影响测试 |
| `fs_diloco/modeling/training.py` | Inner optimizer、scheduler 和训练辅助 | P3 | `tests/test_inner_scheduler.py`、Learner 测试 |
| `fs_diloco/modeling/outer_optim.py` | Genesis/merge outer optimizer | P1、P4 | `tests/test_outer_optim.py`、`tests/test_merge.py` |
| `fs_diloco/protocol/authority.py` | 旧 Authority protocol dataclass | P2、P7 删除或收敛 | Authority 测试所有者 |
| `fs_diloco/protocol/contributor.py` | Membership、fence、incarnation 旧模型 | P2、P3、P5、P7 | Authority、Learner、capacity 测试所有者 |
| `fs_diloco/protocol/cycle_receipt.py` | Cycle receipt 协议 | P3、P7 删除 | 删除 `tests/protocol/test_cycle_receipt.py`；保留行为迁入 Learner/Authority 测试 |
| `fs_diloco/protocol/proposal.py` | Proposal 和 payload identity | P3、P4、P7 删除 | 删除 `tests/protocol/test_proposal.py`；保留行为迁入 publication/Learner 测试 |
| `fs_diloco/protocol/merge.py` | 旧 token/staleness merge 权重 | P4 | `tests/test_merge.py` |
| `fs_diloco/protocol/data_cursor.py` | Stable cursor 基础能力 | P2、P3 | `tests/test_data_shuffle.py`、Learner/Authority 测试 |
| `fs_diloco/protocol/scheduler.py` | Scheduler observation 类型 | P5、P7 | `tests/runtime/test_pbs_scheduler.py`、capacity 测试 |
| `fs_diloco/protocol/token_accounting.py` | 旧 selection/token accounting | P3、P4、P7 | `tests/protocol/test_accounting_selection_cursor.py`、Learner/merge 测试 |
| `fs_diloco/runtime/learner_entrypoint.py` | Descriptor、SHA-256 admission request/response | P3 | `tests/runtime/test_learner_entrypoint.py` |
| `fs_diloco/runtime/learner.py` | Latest/control JSON、receipt、proposal、persistent index/data binding | P3 | `tests/runtime/test_learner_control.py`、adoption、scheduler、publication 测试 |
| `fs_diloco/runtime/learner_control.py` | 旧 control 观察与完成边界 | P3、P6、P7 | `tests/runtime/test_learner_control.py` |
| `fs_diloco/runtime/adoption.py` | 可复用参数变换和旧自带等待/查询行为 | P3 | `tests/test_adoption_strategy.py` |
| `fs_diloco/runtime/syncer_entrypoint.py` | Descriptor/bootstrap gate、heartbeat、旧 Authority | P4 | `tests/runtime/test_syncer_startup_admission.py`、Syncer 测试 |
| `fs_diloco/runtime/syncer.py` | Genesis、admission/proposal/allocation ingestion、旧 Grace 和动态 quorum | P1、P4、P5、P6、P7 | Syncer composition/fault/startup 测试 |
| `fs_diloco/runtime/services/merge.py` | Selection/publication intent、terminal merge、staleness 权重 | P4、P6、P7 | `tests/test_merge.py`、`tests/storage/test_publication.py` |
| `fs_diloco/runtime/services/dynamic_capacity.py` | History tables、operator JSON、replacement 双证据 | P5、P7 | `tests/runtime/test_dynamic_capacity_service.py` |
| `fs_diloco/runtime/services/terminal.py` | Terminal tables、proposal visibility、ack JSON、terminal merge | P6、P7 | `tests/runtime/test_terminal_service.py` |
| `fs_diloco/runtime/pbs_scheduler.py` | qsub/qstat 和 request-id 查询基础能力 | P5 | `tests/runtime/test_pbs_scheduler.py` |
| `fs_diloco/storage/schema.sql` | 32 张旧表 | P1 | `tests/storage/test_schema.py` |
| `fs_diloco/storage/authority.py` | 4666 行 command/ingestion/selection/publication/membership/capacity/terminal 实现 | P2、P7 | 现有 Authority 测试所有者 |
| `fs_diloco/storage/paths.py` | Descriptor、binding、index、inbox、receipt、summary 等旧路径 | P1、P7 | Initializer、runtime、cleanup 测试 |
| `fs_diloco/storage/run_initializer.py` | Sibling staging/rename/fsync 和旧 completion manifest | P1 | `tests/storage/test_run_initializer.py` |
| `fs_diloco/storage/data_artifact.py` | Digest cache identity 与 run-local binding | P1、P3、P7 | `tests/storage/test_data_artifact.py` |
| `fs_diloco/storage/tensor_codec.py` | Safetensors 编解码基础能力 | P1、P3、P4 | `tests/test_tensor_codec.py`、publication 测试 |
| `fs_diloco/storage/object_store.py` | 摘要型 immutable object publication | P1、P3、P4、P7 | `tests/storage/test_object_store.py`、publication 测试 |
| `fs_diloco/storage/atomic_io.py` | 原子写、fsync、摘要 helper | P1、P7 | `tests/test_atomic_io.py`、initializer/publication 测试 |
| `fs_diloco/storage/admission.py` | Admission request/response 文件 | P3、P7 删除 | 删除 `tests/storage/test_admission_request.py`；注册行为迁入 entrypoint/Authority 测试 |
| `fs_diloco/storage/control.py` | Dynamic latest/drain/terminal/heartbeat JSON | P3、P4、P6、P7 删除 | Learner、Syncer、terminal 测试 |
| `fs_diloco/storage/artifact_policy.py` | Artifact policy JSON | P1、P7 删除 | 删除 `tests/storage/test_artifact_policy.py` |
| `fs_diloco/storage/allocation_local.py` | Wrapper manifest/termination receipt | P5、P7 | `tests/storage/test_launch_authorization.py`、Syncer startup/composition 测试 |
| `fs_diloco/storage/terminal_request.py` | Terminal request JSON | P6、P7 删除 | 删除 `tests/storage/test_terminal_request.py`；工具行为迁入工具/Authority 测试 |
| `fs_diloco/storage/leader_lease.py` | 旧 leader adapter | P2、P4 | Authority、Syncer fault 测试 |
| `fs_diloco/tools/init_run.py` | Login-side init、descriptor/hash/marker，未构造 genesis | P1 | `tests/storage/test_run_initializer.py` |
| `fs_diloco/tools/launch_independent_run.py` | 当前同步初始化后直接 qsub actor | P1、P5 | `tests/tools/test_launch_independent_run.py`、PBS 测试 |
| `fs_diloco/tools/analysis.py` | Descriptor、旧 Authority、summary 路径 | P7 | `tests/tools/test_analysis.py` |
| `fs_diloco/tools/clean_run.py` | Artifact policy、descriptor 和摘要 evidence | P7 | `tests/test_clean_run.py` |
| `fs_diloco/tools/request_terminal_close.py` | JSON close request | P6、P7 | `tests/tools/test_request_terminal_close.py` |
| `fs_diloco/tools/resolve_scheduler_uncertainty.py` | JSON operator request 和摘要 state identity | P5、P7 | `tests/tools/test_resolve_scheduler_uncertainty.py`、PBS/launch tests |

## 配置、脚本和工具

| 路径 | 目标阶段 | 处理 |
| --- | --- | --- |
| `configs/full_protocol.yaml` | P1、P7 | 改为唯一 new-design 配置面。 |
| `configs/full_protocol_functional.yaml` | P1、P7 | 与相同配置 schema 同步。 |
| `scripts/miyabi/agent/run_syncer.pbs` | P1、P4 | 从 final root 的 `config.yaml` 和 `control/run.json` 启动，不再使用 resolved-config descriptor 路径。 |
| `scripts/miyabi/agent/run_learner.pbs` | P1、P3、P5 | 传递 slot pending request 和 new-design actor 参数。 |
| `scripts/miyabi/agent/run_validation_suite.py` | P7 | 只验证 current design，并通过 production reader 复制 finalized 指标。 |
| `scripts/miyabi/agent/run_validation_suite.pbs` | P7 | 与新 validation suite 同步；提交前执行仓库 PBS 静态门槛。 |
| `tools/summarize_runs.py` | P7 | 从 new-design 正式指标路径移除；不得被 reader、validator 或 Experiment 05 调用。 |

## 现有测试所有者

| 路径 | 目标阶段或处理 |
| --- | --- |
| `tests/test_config.py` | P1 配置唯一性、默认值和拒绝旧字段。 |
| `tests/storage/test_run_initializer.py` | P1 staging crash prefix、rename、`created_at` 和 final-root 重读。 |
| `tests/storage/test_schema.py` | P1/P2 精确四表 DDL。 |
| `tests/storage/test_authority_operational.py` | P2 角色条件操作、事务和 unknown result。 |
| `tests/storage/test_authority_membership.py` | P2/P5 slot owner、pending launch 和 replacement。 |
| `tests/storage/test_leader_authority_commands.py` | P2/P4 leader fence；删除 command replay 专用断言。 |
| `tests/storage/test_publication.py` | P2/P3/P4 create-no-replace、file-before-SQL 和 crash prefix。 |
| `tests/storage/test_state_machine.py` | P2 phase/owner/leader 条件。 |
| `tests/storage/test_contributor_progress.py` | P2/P3 stable cursor 和 declaration/publication 原子性。 |
| `tests/storage/test_data_artifact.py` | P1/P3 digest-free external cache、recipe/tensor 冲突。 |
| `tests/storage/test_launch_authorization.py` | P2/P5 pending launch、revision、budget 和 allocation-local。 |
| `tests/runtime/test_learner_entrypoint.py` | P3 fresh identity、direct registration、final-root loading。 |
| `tests/runtime/test_learner_control.py` | P3 三状态、polling、loss、publication 和 terminal observation。 |
| `tests/test_adoption_strategy.py` | P3 rebase/predict 参数变换边界。 |
| `tests/test_inner_scheduler.py` | P3 scheduler phase 与成功 step。 |
| `tests/runtime/test_syncer_composition.py` | P4/P5 Syncer 组合路径、Grace 和 allocation-local。 |
| `tests/runtime/test_syncer_fault_boundary.py` | P4 lease race、publication crash、referenced artifact 和 epoch cleanup。 |
| `tests/runtime/test_syncer_startup_admission.py` | P1/P4/P5 final-root startup、leader 和 launch 注册。 |
| `tests/test_merge.py` | P4 `T_i^2/S_i`、确定顺序和 outer optimizer。 |
| `tests/runtime/test_dynamic_capacity_service.py` | P5 capacity、双证据和 pending launch。 |
| `tests/runtime/test_pbs_scheduler.py` | P1/P5 qsub/qstat、request-id live+historical 查询。 |
| `tests/runtime/test_terminal_service.py` | P6 `G==K` gate、participant、ack/hard-crash、finalization 和 error。 |
| `tests/tools/test_request_terminal_close.py` | P6 operator takeover 和相同 close 事务。 |
| `tests/tools/test_analysis.py` | P7 query-only finalized 指标原样读取。 |
| `tests/test_clean_run.py` | P7 quiescent terminal run 离线 cleanup。 |
| `tests/tools/test_launch_independent_run.py` | P1 compute-init-before-submit 和零 actor 错误边界。 |
| `tests/tools/test_resolve_scheduler_uncertainty.py` | P5 `manual_review` operator 操作。 |
| `tests/test_param_index_roundtrip.py` | P1/P3 确定性内存 index；删除文件 round-trip 契约。 |
| `tests/test_tensor_codec.py` | P1/P3/P4 safetensors 结构契约。 |
| `tests/test_atomic_io.py` | P1/P3/P4 fsync 和 create-no-replace 基础行为。 |
| `tests/storage/test_object_store.py` | P1/P3/P4 只保留仍需的文件 publication 行为。 |
| `tests/protocol/test_accounting_selection_cursor.py` | P3/P4 迁移仍有效 accounting；删除 selection 专用契约。 |
| `tests/protocol/test_cycle_receipt.py` | P3/P7 删除。 |
| `tests/protocol/test_proposal.py` | P3/P7 删除。 |
| `tests/storage/test_admission_request.py` | P3/P7 删除。 |
| `tests/storage/test_artifact_policy.py` | P1/P7 删除。 |
| `tests/storage/test_proposal_adjudication.py` | P3/P4/P7 删除；仍有效冲突行为迁入 publication/Authority 所有者。 |
| `tests/storage/test_terminal_request.py` | P6/P7 删除。 |

## Experiment 05 与只读基准

阶段 8 前不得修改以下 Experiment 05 文件。它们全部是待替换输入，不能作为阶段 0–7 旧协议残留清零的例外扩散到生产代码：

- `do_experiments/full_protocol/experiment05/experiment.yaml`
- `do_experiments/full_protocol/experiment05/allocation_runner.py`
- `do_experiments/full_protocol/experiment05/rank_wrapper.py`
- `do_experiments/full_protocol/experiment05/evidence.py`
- `do_experiments/full_protocol/experiment05/scenarios.py`
- `do_experiments/full_protocol/experiment05/harness_io.py`
- `do_experiments/full_protocol/experiment05/submit.sh`
- `do_experiments/full_protocol/experiment05/run_experiment.pbs`
- `do_experiments/full_protocol/experiment05/validate.py`
- `do_experiments/full_protocol/experiment05/README.md`
- `do_experiments/full_protocol/experiment05/RUNBOOK.md`
- `do_experiments/full_protocol/experiment05/ADR.md`
- `do_experiments/full_protocol/experiment05/GLOSSARY.md`
- `do_experiments/full_protocol/experiment05/baseline_reference.json`

`do_experiments/full_protocol/experiment04/experiment.yaml` 是 `EXP05-CFG01` 的唯一只读配置基准。阶段 8 不修改或执行 Experiment 04。
