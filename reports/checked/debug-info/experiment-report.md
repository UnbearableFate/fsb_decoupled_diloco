# Debug info 实施与实验报告

## 结论

`debug-info` Spec 的产品要求已完成。统一 `Monitor` 已接管 Learner 和 Syncer 的详细诊断、
validation 与 W&B 输出；默认关闭时不收集、不写入详细数据。正式 Experiment 05 `normal` 在
精确候选版本 `d89c2d8` 上通过，证据有效且产品门禁全部通过。

## 实施范围

- 新增 `detail_debug_info=false` 配置，使用一个 `fs_diloco.observability.monitor.Monitor`
  管理详细指标、逐 Actor JSONL、validation 和 W&B。
- Learner 只在开关开启时统计当前 cycle loss、峰值显存、用时和关键状态时间；
  contribution 提交后、下次全局权重读取前输出。
- Syncer 仅聚合本次已选 Learner 的最新完整行，使用精确 append 顺序，先发布本地
  `syncer_cycle`，再镜像到 W&B。终态 `syncer_finalized` 只复制目标 cycle 的规定前缀。
- 删除旧 `SyncerObservability` 和 `summary.json` 路径；从 SQLite authority 删除
  `cycle_mean_loss`、`final_mean_loss` 和 `final_report_count`。训练 loss 门禁改读目标
  `syncer_cycle` 的 `train/mean_loss`。
- 更新 Experiment 05 证据器、配置、文档、当前 API 参考生成器与既有测试归属。
  生成参考不再包含源文件摘要，也不计算内容摘要。

## 验证

- 交互计算节点 `mg0046`：Ruff 检查和格式检查通过；Monitor/终态路径 30 个测试通过；
  受影响集 191 个测试通过，仅明确排除 1 个已证明的任务前 lm-eval 配置误收集问题。
- Experiment 05 静态 validator 11 项全部通过；PBS/启动脚本语法通过。
- API 参考连续生成两次，manifest 与 index 逐字节一致；禁止摘要字段不存在；
  Vinext 五阶段构建通过。
- 脱离、干净的 `C=d89c2d8` 候选预检 13 项全部通过。

## 正式实验

- PBS 作业 `3282351.opbs`：`FINISH`，`Exit_status=0`，walltime `00:13:32`；没有重试或重复提交。
- 配置：8 个 Learner，目标 global version 25，详细 debug 开启，validation 开启，W&B
  `online`。
- 产品结果：`global_version=25`，`training_time_seconds=774.6163620948792 < 1200`，
  `target_mean_loss=0.32010723723991563 < 3.15`，5 项产品门禁全部通过。
- 诊断结果：193 个完整 Learner cycle、25 个 `syncer_cycle` 和 1 个
  `syncer_finalized`；43 项有效性条件全部通过，无 JSON 解析、详细诊断或 W&B SDK 错误。
- validation 在 5/10/15/20/25 步成功执行。目标 validation loss 为 `6.910648574829102`；
  合同只要求 validation 成功，质量门禁使用目标训练 loss，因此该值不构成失败。

## 已知限制与后续项

- Experiment 04 的运行 harness 与重跑文档已冻结，且广泛依赖被取代的协议；本任务只读
  复用它的 `experiment.yaml`。若要消除其误导性可运行入口，应在独立任务中保留该配置并删除旧
  README、supervisor、PBS wrapper 和 submitter，不应为局部字段添加兼容补丁。
- 本任务中的 SDD 编排问题、失败尝试与修正全部保留在
  `sdd-orchestrator-issues.md` 和 `failures.md`；它们未损坏正式证据。
