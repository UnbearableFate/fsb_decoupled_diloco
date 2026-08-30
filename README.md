# Filesystem Decoupled DiLoCo

这是一个面向 Miyabi 共享文件系统的 Decoupled DiLoCo 原型。当前设计只有一套运行协议：独立 Learner 训练完整 inner cycle，并把 current-base contribution 直接提交到四表 SQLite authority；持有有效 leader fence 的 Syncer 执行 staged grace、加权合并、G→G+1 提交、容量恢复和终态处理。

运行根目录只有三个权威入口：

- `config.yaml`：唯一 resolved runtime 配置；
- `control/run.json`：不可变 run ID、authority 路径、命令行与推断参数；
- `control/authority.sqlite3`：`global_model`、`run_state`、`learner_slots`、`learner_contributions` 四张表。

Weights、outer optimizer state 和 Learner updates 使用 UUID attempt 路径 create-only 发布。文件先于 SQLite 引用；没有表引用的 crash residue 不会被自动采纳。日志、metrics 与 diagnostics 不是 authority。

配置通过 `fs_diloco.core.config.Config`、`load_config` 和 `resolve_config` 严格解析。真实数据使用 resolved 的外部 `data.preprocessed_artifact_path`；参数结构只在内存构建，run root 不保存数据绑定、参数索引副本或动态控制文件。

## 启动

先预览 compute initializer、Syncer 与 Learner 的 PBS 命令：

```bash
python -m fs_diloco.tools.launch_independent_run \
  --config configs/full_protocol.yaml \
  --run-id example \
  --shared-root /path/to/runs/example \
  --project-root "$PWD"
```

正式提交时显式提供队列、三类 walltime 和新的绝对日志目录：

```bash
python -m fs_diloco.tools.launch_independent_run \
  --config configs/full_protocol.yaml \
  --run-id example \
  --shared-root /path/to/runs/example \
  --project-root "$PWD" \
  --submit \
  --actor-queue regular-g \
  --initializer-walltime 00:10:00 \
  --syncer-walltime 00:10:00 \
  --learner-walltime 00:10:00 \
  --log-root /absolute/path/to/logs/example
```

Launcher 先用 blocking PBS job 在 compute node 完成初始化和 final-root 重读，再提交 Syncer，最后为每个 bootstrap slot 提交 scalar Learner job。任何不确定 qsub 结果都保留为显式状态，不会盲目再次提交或隐式取消已接受作业。

## 分析与清理

只读分析命令从 current config、run record、四张表和被表引用的文件生成摘要：

```bash
python -m fs_diloco.tools.analysis /path/to/runs/example \
  --expected-learners 8 \
  --expected-global-steps 10 \
  --require-terminal
```

正式指标只复制 finalized `run_state` 中的创建时间、完成时间、训练时长、最终 mean loss 和报告数，不从 contribution、日志或 metrics 重算。

运行期 replacement 在旧 Learner 已 fence 且进程明确终止后，用完整 contribution 引用集保护已发布 update，并在提交新进程前清理该旧 identity 的无引用 attempt；leader failover 对失效 epoch 执行对应的 global 在线清理。

`fs_diloco.tools.clean_run` 默认只生成 inventory。只有 run 处于 `finalized` 或 `error`、leader lease 为空、相关 PBS job 已明确结束、所有 SQLite 引用文件完整时，才可用 `--execute --manifest RUN/diagnostics/NAME.json` 删除 `globals/` 或 `updates/` 下无引用的 attempt/staging 文件。

网页文档源文件位于 [website](website/README.md)，包含 Overview、Getting Started、Concepts、User Guide、Architecture、训练流程、Reference 和 Experiments。
