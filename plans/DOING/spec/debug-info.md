# 为learner添加debug信息

按照说明使用skill $sdd-orchestrator, $miyabi-development

## 需求

- 添加一个配置开关`detail_debug_info`,默认为False.
- 为fs_diloco的learner和syncer添加一系列debug information输出, `detail_debug_info=True` 时进行
- 设计单独的Monitor类管理这些debug功能, 让debug输出和统计数据时使用这个类提供的接口,而不是当前代码里插入零散的python代码,这样可以在detail_debug_info=False时统一跳过.
- 本文档中定义的debug输出应该结合使用 `logging`, `orjson` ,`structlog`包, 每个learner和syncer输出到单独到jsonl文件,使用单独的标识命名debug info输出文件,通常每个global step 合并输出一次.
- learner的debug输出应该在learner发布model update之后, 获取global model之前.
- syncer的debug输出应该在其发布global model之后(或者validation之后,如果开启val的话),输出wandb之前.
- 在wandb模式开启时, syncer应该将它负责的debug输出同时输出一份到wandb
- 将当前syncer的summary.json的功能迁移到新的debug文件上. 当前输出到wandb的信息也与这次任务相统一, 将它们交给Monitor类管理
- 从 TABLE learner_contributions 中去除cycle_mean_loss列, 在这次更新中改为输出到debug info输出文件
- learner和syncer的cycle 统计窗口为leaner/syncer启动到第一次debug输出,或上次debug输出到这一次debug输出之前
- 每一条debug输出应该附带 timestamp

- 只在`detail_debug_info=True` 时,learner统计并输出:
 1. cycle_mean_loss (意义同当前)
 2. cycle中的最高GPU memory占用
 3. cycle总用时
 4. 本次cycle中的关键时间点包括: 加载global model; 完成inner cycle; 发布update,以及`plans/DONE/new-design/01-learner.md`中定义的状态转换的时间等. 

- 只在`detail_debug_info=True` 时,syncer统计并输出:
 1. 上述1,2,3(cycle_mean_loss, cycle中的最高GPU memory占用 ,cycle总用时) 的每个learner最新一条数据的平均值
 2. 当前输出到wandb的各项统计,包括merge/learner_count, validation结果(如果开启) 等等

## 测试与实验

1. 按照`AGENTS.md`的要求,新增或更新各项单体测试
2. 执行`do_experiments/full_protocol/experiment05` 中的normal实验,开启detail_debug_info,wandb online, validation,并确保输出正确

## 当前设计约束

- `detail_debug_info`控制本次定义的详细统计和JSONL输出。只有它和`wandb.enabled`同时为True时，才把完整的syncer debug row镜像到W&B；validation是否执行仍只由`validation.enabled`控制。
- 每个global step的syncer Learner均值使用本次merge冻结并选中的Learner集合；对每个Learner读取与该base匹配的最新一条debug row，不混入其他base、未选中或历史Learner。
- GPU memory指标统一为当前进程在cycle内的`torch.cuda.max_memory_allocated`字节数。syncer除了Learner均值外，也输出自身cycle的峰值GPU memory和总用时。
- Learner update在SQLite contribution提交后才视为发布成功。Learner必须在该提交成功后、下一次等待或获取global model之前同步写入debug row；失败的publication不输出或重置cycle。
- `cycle_mean_loss`只属于开启详细debug时的Monitor输出，不再是authority数据。除`learner_contributions.cycle_mean_loss`外，也移除`run_state.final_mean_loss`和`run_state.final_report_count`；finalization继续在`run_state`保存`finalized_at`与`training_time_seconds`。Experiment 05的loss门槛改为读取目标global step的完整`syncer_cycle` row，不让SQLite事务依赖debug文件。
- `summary.json`不再创建。每个global commit产生一个`syncer_cycle` row；terminal finalization另写一个`syncer_finalized` row，承接原summary的终态字段、最终validation状态和目标global step的debug统计，但不重新计算该统计。
