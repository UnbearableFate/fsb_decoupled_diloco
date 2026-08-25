# Filesystem Decoupled DiLoCo

这是一个面向 Miyabi 共享文件系统的 Decoupled DiLoCo 原型。仓库只有一种可运行协议：**Full Protocol**。Learner 独立训练并发布不可变的完整参数 proposal；Syncer 通过 SQLite leader lease 获得唯一写权限，在事务内完成摄取、选择、合并、发布、token 记账和终态处理。

成员协议使用固定 stream pool。每个 Learner 进程必须先绑定 bootstrap slot 或已授权的 launch request，再取得包含 instance、placement、stream 和 admission generation 的 `ContributorFence`。`scaling.enabled=false` 保持固定容量；`scaling.enabled=true` 启用同一成员协议上的自动 replacement 和 scale-out。两种容量策略不会改变身份、admission 或 proposal 格式。

配置只有一个严格入口 `fs_diloco.core.config.Config`，并由 `load_config`、`resolve_config` 和 `write_resolved_config` 处理。启动前会严格验证配置结构、类型和跨字段约束。`resolve_config` 还把 `data.cache_dir` 解析为绝对、无符号链接的共享路径；默认值为 `<project_root>/.cache/fs_diloco/data`。

真实数据只由 fresh run 的首个 leader Syncer 在 genesis 前预处理。相同 dataset、tokenizer、split、block size 和预处理合同跨 run 复用同一 `blocks.safetensors`；Learner 只读验证 `control/data_artifact.json` 后按 block index 读取，不加载 tokenizer，也不调用 `load_dataset`。全局 cache 不随 run terminal 或 generic cleanup 删除，当前设计不提供自动 GC。

初始化命令如下：

```bash
python -m fs_diloco.tools.launch_independent_run \
  --config configs/full_protocol.yaml \
  --run-id example \
  --shared-root /path/to/runs/example \
  --project-root "$PWD"
```

只有添加 `--submit --actor-queue QUEUE --syncer-walltime HH:MM:SS --learner-walltime HH:MM:SS --log-root /absolute/log/root` 才会提交独立 PBS actor。队列和两个 walltime 必须显式提供，walltime 不得少于 10 分钟。Launcher 为每个 bootstrap slot 提交一条 scalar PBS job，不使用 job array。`configs/full_protocol.yaml` 定义 8 个 Learner、每轮 50 个 local optimizer step 和 10 个 committed global step。

## plan04 Full Protocol 实验

`do_experiments/full_protocol/experiment04/` 是独立实验启动包。Baseline 和七个实验场景均使用 8 个 Learner、200 个 local step × 25 个 global step；无故障场景使用 4～8 proposal merge，故障场景固定使用 4 proposal merge。启动包提供对应的 PBS supervisor、配置和 durable authority oracle。

在 Miyabi login host 上，通过一条命令提交指定场景：

```bash
bash do_experiments/full_protocol/experiment04/submit.sh normal
```

可用场景为 `baseline`、`normal`、`stagger_4_4`、`stagger_3_3_2`、`learner_failure_simultaneous`、`learner_failure_staggered`、`syncer_failureous` 和 `dual_syncer`。启动脚本在提交前检查 clean source commit、全部 agent PBS 脚本的 shell 语法、literal group、存储 quota 和 cache 前置状态。实验统一使用固定版本的 GPT-2 和 WikiText-2，训练规模为 `local steps 200 × global steps 25`；Baseline DDP 对应 5,000 optimizer steps，periodic average 每 200 steps 同步一次。Full Protocol 的 Supervisor 和 actor job 均使用 `regular-g`，wall-time 为 `00:25:00`，后续可根据运行证据调整。

每个完成的 run 由 `tools/summarize_runs.py` 追加到 `runs/summary.csv`。每项 Full Protocol 实验使用四个产品条件：最终接管训练的 Syncer 正常退出、训练达到 25 个 global step、最终平均 loss < 3.3、canonical training time < 1200 秒。场景有效性还要求完整 cold/warm cache、拓扑和故障证据；无效运行不计算产品 PASS/FAIL。Baseline 比较只用于诊断。

运行根目录中的权威状态位于 `control/syncer_metadata.sqlite3`。Resolved config、最小 descriptor、artifact policy 和 bootstrap marker 在初始化时不可变发布。Weights、outer optimizer state、receipt、proposal、control publication 和 audit history 通过内容哈希或 authority row 绑定。

网页文档源文件位于 [website](website/README.md)，包含 Overview、Getting Started、Concepts、User Guide、Architecture、Reference，并为 Experiments 保留独立章节。
