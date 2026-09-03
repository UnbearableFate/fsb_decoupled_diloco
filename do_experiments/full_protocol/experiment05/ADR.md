# Experiment 05 设计决定

## 状态

当前设计。Experiment 05 只验证 new-design 四表协议，不保留旧实验协议或旧数据格式。

## 决定 1：配置只来自 Experiment 04 的精确 workload

`experiment_adamw.yaml` 和 `experiment_muon.yaml` 以 `experiment04/experiment.yaml` 为共同 workload 来源。迁移按以下四类处理。`validate.py` 会分别检查两个完整配置，并逐个检查 Experiment 04 的所有显式 leaf field；任何未分类字段都会失败。

### 保留

以下字段保留原值：

- `model.*` 中 Experiment 04 显式设置的 4 个字段。
- `data.dataset_name`、`data.dataset_config_name`、`data.revision`、`data.train_split`、`data.block_size`。
- `sync.quorum_min`、`sync.quorum_collection_grace_seconds`、`sync.scan_interval_seconds`、`sync.stop_after_outer_steps`。
- `syncer.compute_dtype`、`syncer.publish_dtype`，以及当前 schema 仍支持的 `membership.*`、`scaling.*`、`terminal.*`、`training.*`、`outer_optimizer.*`、`io.*` 和 `leader.*` 字段。
- `learner.global_adoption_strategy` 和 `learner.post_publish_latest_wait_seconds`。

### 映射

| Experiment 04 字段 | Experiment 05 字段 | 处理 |
|---|---|---|
| `run.name` | `run.name` | 改为 Experiment 05 的运行名称。 |
| `data.cache_dir` | `data.cache_dir` | 改为 new-design 的共享数据目录。 |
| `scaling.enabled` | `scaling.enabled` | 固定为 `false`；Learner 故障由 allocation-local harness 注入。 |
| `learner.inner_poll_interval_steps` | `learner.inner_cycle_poll_interval_steps` | 保留数值 `2`，使用当前字段名。 |
| `inner_optimizer.name` | `inner_optimizer.name` | `experiment_adamw.yaml` 保留 `adamw`；Muon 配置使用当前 Muon 选择。 |
| `inner_optimizer.lr` | `inner_optimizer.fallback_adamw.lr` | `experiment_adamw.yaml` 保留数值 `0.00005`。 |
| `inner_optimizer.betas` | `inner_optimizer.fallback_adamw.betas` | `experiment_adamw.yaml` 保留数值 `[0.9, 0.95]`。 |
| `inner_optimizer.eps` | `inner_optimizer.fallback_adamw.eps` | `experiment_adamw.yaml` 保留数值 `1.0e-8`。 |
| `inner_optimizer.weight_decay` | `inner_optimizer.fallback_adamw.weight_decay` | `experiment_adamw.yaml` 保留数值 `0.1`。 |

### 场景覆盖

`sync.quorum_max` 是唯一场景覆盖字段。`normal`、`stagger_4_4` 和 `stagger_3_3_2` 保留 `8`；4 个故障场景覆盖为 `4`。所有场景的 `sync.quorum_min` 均为 `4`。

### 删除

以下字段不属于当前 schema，Experiment 05 不提供 fallback 或 alias：

- `sync.staleness_lambda`。
- `syncer.quarantine_records_per_contributor`。
- `membership.bootstrap_admission_timeout_seconds`、`membership.syncer_initial_admission_overlap_seconds`、`membership.registration_scan_interval_seconds`、`membership.registration_request_ttl_seconds`。
- `scaling.productive_window_count`、`scaling.startup_grace_seconds`、`scaling.productive_upload_grace_factor`、`scaling.productive_upload_grace_min_seconds`、`scaling.productive_upload_grace_max_seconds`。
- `scaling.max_pending_launch_requests`、`scaling.capacity_observation_retention_count`、`scaling.scheduler_uncertainty_timeout_seconds`、`scaling.starvation_observation_seconds`。
- `terminal.admission_close_policy`、`terminal.proposal_visibility_grace_seconds`、`terminal.max_terminal_merges`。
- `learner.poll_latest_during_inner_steps`、`learner.adopt_global_after_upload`、`learner.post_publish_latest_poll_seconds`。

### 当前设计新增

以下字段没有 Experiment 04 的一对一来源：

- `data.preprocessed_artifact_path`：7 个场景共用的显式外部 safetensors 路径。
- `learner.local_continue_poll_interval`：当前三状态 Learner 的本地继续查询间隔。
- `learner.final_wait_poll_seconds`：当前 `FINAL_WAIT` 查询间隔。
- `model.compile`：固定为 `true`；正式性能证据要求所有 model-loading 角色使用同一 pre-index compiled execution path，语义 workload 字段保持不变。
- `inner_optimizer`：`experiment_muon.yaml` 使用官方 Muon 与 fallback AdamW；`experiment_adamw.yaml` 仅使用 AdamW。两个完整配置共享累计本地 step 的 scheduler 坐标。AdamW 参数来自 commit `26ed382f5953817f5ab4bd7d6101ecf509fc7c5c` 中的 Experiment 05 配置，并按上表映射到当前 schema。Muon 与 fallback AdamW 参数属于 Muon profile 的当前设计新增字段。
- `syncer.device`：validation 启用时固定为 `cuda`，不允许 CPU fallback。
- `learner.debug_enabled` 与 `syncer.debug_enabled`：完整 `normal` 运行固定为 `true`，分别启用所属 actor 的本地 debug 输出。
- `wandb.*`：Muon 的完整 `normal` 运行使用 `online` mode、稳定 run ID 和 run-root W&B 目录；AdamW profile 固定关闭 W&B，避免外部服务影响本地证据和计时。
- `validation.*`：使用独立 validation split、独立预处理 artifact、每 5 个 global step 的 cadence，以及固定的 batch 上限。

## 决定 2：正式 authority 只有四张表

实验只通过 `AnalysisAuthority`、`LaunchAuthority`、`CapacityAuthority` 和其他当前生产 authority 访问控制状态。Harness 不维护平行的成员表、leader 表、global version 表或 launch history。

正式训练时间只来自 finalized `run_state`。正式 loss 来自目标 global step 唯一且完整的 `syncer_cycle` 中的 `train/mean_snapshot_last_step_loss`。该值是入选 Learner 最近一个 inner-boundary optimizer step 的 accumulation loss snapshot 的算术平均，不表示整个 cycle 的平均值。`evidence.py` 可以读取 query-only 的 `global_model`、`run_state`、`learner_slots` 和 contribution 元数据进行一致性与发布顺序检查，但不能把 debug 统计写回 authority。四表 schema 不保存 Learner loss snapshot、终态 loss 或终态 report count。

## 决定 3：bootstrap 和 replacement 使用生产接口

初始化完成后，allocation runner 使用 `LaunchAuthority.create_bootstrap_launch` 创建 8 个 request，并把每个 request 推进到 `submitted`。Learner 通过 request ID、stream ID、placement ID 和 parent PBS job ID 注册。

Learner 故障调用 `AllocationLocalReplacement`。Harness 的 process controller 只实现终止、启动和本地查找。持久化 fence、request revision、launch budget 和状态转换仍由生产 authority 决定。

## 决定 4：Syncer 只使用直接 lease

每个 Syncer 使用 `python -m fs_diloco.syncer --shared-root RUN_ROOT`。初始 Syncer、restart successor 和 dual candidate 都通过当前 `run_state` leader lease 竞争。

Harness 记录每个已观察的 owner ID 和 epoch。Harness 不向 Syncer 传入额外故障恢复参数。dual 场景要求两个 Syncer 进程至少重叠 30 秒；终止初始 Syncer 后，candidate 必须取得更大的 epoch 和不同的 owner ID。

## 决定 5：证据与生产恢复分离

Harness JSON 只写入 `LOG_ROOT/harness/`。文件以 create-only、只读和 fsync 的方式发布。生产代码不会读取这些文件来授权注册、接管或恢复。

Run root 的 `control/` 只包含当前生产初始化产物。Experiment 05 不在该目录添加 harness 控制文件。

## 决定 6：正式 source 不可变

正式运行只接受 clean、detached 的 candidate worktree。每个 allocation 在启动时重新验证 HEAD 和 candidate commit。Run、log、数据输入和 evidence 全部写到 candidate worktree 之外。

独立 control worktree 在第一个正式场景前记录 revision `R`。`R` 保存 candidate `C` 和验证事实，但不会改变 `C`。7 个正式场景必须共享同一个 `C`。

## 决定 7：详细诊断是单一非权威数据流

`LearnerMonitor` 和 `SyncerMonitor` 分别为所属 actor 身份写入 `diagnostics/{learner,syncer}/<actor-id>.jsonl`，并使用独占的 writer claim。对应 `debug_enabled=false` 时，不构造 monitor，不采集 loss、时长或 CUDA 峰值，也不写 actor JSONL。W&B 以 Syncer debug 为前置条件；validation 只由 `validation.enabled` 控制。

Learner 在 SQLite contribution publication commit 成功后、下一次等待或读取 global model 之前同步写入 `learner_cycle`。Syncer 只读取当前 merge 的冻结候选，并精确匹配 learner ID、base、update path、snapshot steps 和 snapshot tokens。`complete` 或 `partial` 状态只对有效来源的 loss 使用 `math.fsum(values) / count`；Syncer 不聚合 Learner 时长或显存峰值。每次 global commit 后，Syncer 写入包含到期 validation 投影、Learner debug provenance 和自身周期指标的 `syncer_cycle`。只有 Syncer debug 与 `wandb.enabled` 同时为 `true` 时，才把本地写入成功的同一 mapping 交给 W&B。

Authority finalization 后，`syncer_finalized` 只复制目标 loss、Learner debug provenance 和已有的 validation 结果字段，不重新计算。新 leader 在启动时若 authority 已到达目标版本，必须从全部 Syncer JSONL 恢复唯一完整的目标行；缺失或歧义均使目标 debug 证据无效。最终 validation 仍由独立的 `diagnostics/validation/g25.json` 判定，不能用于补造目标 Syncer 行。当前设计不创建 `summary.json`。
