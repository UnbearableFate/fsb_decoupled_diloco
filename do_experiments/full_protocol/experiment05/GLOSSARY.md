# Experiment 05 术语表

## allocation

PBS 一次调度并授予的资源集合。Experiment 05 的一个场景只使用一个包含九个唯一节点的 allocation。所有 rank 共享同一个实际 `PBS_JOBID`。

## rank wrapper

由 MPI 启动并在整个场景期间常驻的包装器进程。rank wrapper 参与统一屏障、启动和回收 actor child、发布生命周期回执，并执行只属于自身 actor 的故障注入或清理。

## actor child

rank wrapper 在独立进程组中启动的 Learner 或 Syncer 子进程。actor child 不是 PBS 作业，不能用 allocation 的 `Exit_status` 代替其退出证据。

## incarnation

一个逻辑 stream 在某次 admission 后对应的具体 Learner 进程身份。每次 replacement 创建新的 `instance_id`；旧 incarnation 不得恢复为 current。

## placement

一个 stream 的稳定运行位置身份。Learner replacement 继承旧 incarnation 的 `placement_id`，并在原 rank 和原节点启动。

## launch authorization

authority 中 durable 的 `launch_request`。它授权一个具体 Learner incarnation 通过 admission。allocation-local replacement authorization 还绑定当前 allocation `PBS_JOBID`、原 `stream_id`、原 `placement_id` 和旧 `instance_id`。

## termination receipt

rank wrapper 在 `wait` 确认 actor child 由 `SIGKILL` 结束后发布的 immutable、fsync-backed JSON 回执。回执绑定 run、descriptor、allocation、rank、host、wrapper PID、预注册一次性 capability、actor PID、instance、stream、时间、信号和内容摘要。

## authority-owning Syncer

持有当前 leader token，并拥有当前 `syncer_epochs` epoch 的 Syncer 子进程。只有它可以在 leader fencing 下验证 allocation-local termination receipt 并修改 authority。

## unified barrier

九个常驻 rank 在 actor 启动前共同参与的共享文件系统屏障。屏障证据记录每个 rank 的 host、到达时间和共同 release 时间。

## scenario time origin

统一屏障成功后，由 rank 8 以一个 immutable release 对象发布的共同时间原点。stagger 和故障时序均相对此原点计算。

## global data cache

`data.cache_dir` 下跨 run 共享的内容寻址预处理制品根目录。相同 dataset、tokenizer、split、block size 和预处理合同对应同一 recipe SHA。当前设计不自动 GC。

## run-local data binding

`control/data_artifact.json`。该不可变文件把 run ID 和 descriptor SHA 绑定到一个精确 manifest、payload SHA、大小、block count 和 cache root。Learner 不扫描「最新 cache」。

## warm hit

Syncer 在加载 tokenizer 或调用 `load_dataset` 前严格验证已完成 manifest 和 payload。Experiment 05 要求每个 Syncer attempt 都是 warm hit，且没有 build event。

## bootstrap admission timeout

Bootstrap Learner 等待 admission 的上限。Experiment 05 固定为 300 秒，不叠加 leader recovery wait。

## Syncer initial-admission overlap

Leader Syncer 在导入训练 runtime 前处理初始 admission request 的 bounded overlap window。Experiment 05 固定为 2.5 秒。它不是 unified barrier，也不要求 8 个 Learner 全部到齐。

## current instance

当前状态为 admitted 或 draining，并拥有对应 stream 的 Learner incarnation。成功处理 termination receipt 后，旧 instance 必须进入明确的非 current 状态。

## replacement

旧 Learner incarnation 被确认终止后，在相同 stream、placement、rank、host 和 allocation 中，经新 `launch_request` admission 的新 incarnation。

## 有效运行

harness 和目标条件均可证实的场景运行，包括九节点唯一映射、统一屏障、正确故障时序、适用场景的同节点 replacement、无 actor `qsub`、无 `qdel`、最终 actor 清理和完整证据。无效运行分类为 `harness-failure`、`target-invalid` 或 `infra-invalid`，不能计算产品 FAIL。

## 产品 PASS

对有效运行计算的四项逻辑与：最终 authority-owning Syncer child 退出码为 `0`、`global_version == 25`、finite `final_mean_loss < 3.3`、finite canonical `training_time_seconds < 1200.0`。

## canonical training time

`control/summary.json.finalized_at - control/run_descriptor.json.created_at`。这是 `tools/summarize_runs.py` 的 Full Protocol 计时口径。

## scenario elapsed time

从统一屏障 release 到终态的诊断时间。该值不替代或修正 canonical training time。

## Baseline comparison

场景结果与 `baseline_reference.json` 中固定 DDP 和 periodic-average 结果的诊断比较。比较完整性不进入产品 PASS 公式。

## source provenance

allocation 启动时记录的 Git commit 和 dirty 状态。该字段只用于诊断和复现实验上下文，不绑定提交时源码，也不参与有效性或产品 PASS 判定。
