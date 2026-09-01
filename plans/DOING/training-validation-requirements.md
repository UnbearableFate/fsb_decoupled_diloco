# 训练优化、Muon、W&B、周期验证与最终评测需求

Status: ACTIVE WORKFLOW EXECUTION

Work ID: `training-validation`

## 1. 目标与输入边界

本任务统一 `fs_diloco`、`torch_ddp_baselines` 的 `ddp` 和
`periodic_average` 三条训练路径，增加 Muon、Syncer 端可选 W&B global-step 报告、周期与最终
validation、`lm-evaluation-harness` 评测和跨运行 CSV 汇总。实现和正式实验后续统一按
`plans/workflow-v2.md` 执行，并遵守第 4 节定义的实现顺序与并行关系。

本文件是单文件 authoritative implementation input。执行范围包含本文件规定的
生产代码、测试、配置、PBS 作业、正式实验、实际评测和结果汇总。

需求依据：

- `reports/checked/new-design/failures.md` 和
  `reports/checked/new-design/phase8/experiment05-final.md` 记录现有性能修正。
- `torch_ddp_baselines/README.md` 定义两种 baseline；
  `do_experiments/full_protocol/experiment05/` 定义当前 FS-DiLoCo 正式训练入口。
- PyTorch 官方 `torch.optim.Muon`、W&B Python SDK 和
  `lm-evaluation-harness` 官方 YAML/CLI 是外部接口依据。

## 2. 统一实验口径

- 「8 node」指 8 个训练节点，每个节点运行一个 Learner 或 baseline rank。FS-DiLoCo
  继续为 Syncer 使用独立第 9 个节点；不得为减少节点数而引入未经设计的共址。
- 「100×5」是短门槛共同的名义 local/global 配置口径：每个名义 global step 包含 100 个
  local optimizer steps，共 5 个名义 global steps。FS-DiLoCo 使用
  `training.inner_steps=100`、`sync.stop_after_outer_steps=5`；`periodic_average` 使用
  `distributed.periodic_average_interval=100`、`training.max_steps=500`；`ddp` 使用
  `training.max_steps=500`，resolved experiment record 将其标记为同一 100×5 名义坐标。DDP 的
  名义坐标不是协议 global version，也不要求增加中间 checkpoint 或逐区间遥测。
  FS-DiLoCo 因本地继续训练、replacement 或调度时序产生的实际 optimizer-step 差异不使运行
  失效；证据同时记录各系统的 resolved 配置、实际完成 step 和 token 数，不要求三个系统的
  进程级实际 step 总数相等。
- 三个系统必须固定相同的模型、模型 revision、tokenizer、数据 revision、block size、
  micro-batch size、gradient accumulation 和 seed。各系统保留自身确定性数据分片与顺序，
  不要求跨系统逐样本顺序相同。
- 完整结果矩阵默认使用 Muon，包含完整 `ddp`、完整 `periodic_average` 和 Experiment 05
  `normal`。共同的名义配置口径是 200 local steps × 25 global steps：两种 baseline 使用当前
  `training.max_steps=5000`，`periodic_average` 同时使用
  `distributed.periodic_average_interval=200`，DDP 只在 resolved experiment record 中使用同一
  200×25 名义坐标；Experiment 05 使用 `training.inner_steps=200`、
  `sync.stop_after_outer_steps=25`。不要求 FS-DiLoCo 的实际本地 step 总数与 baseline 严格相等。
- 本任务不默认重跑 Experiment 05 的另外 6 个故障场景。只有影响分析证明相关故障路径
  受到改动时才选择性重跑。

## 3. 功能要求

### OPT-001：同步训练热路径优化

两种 baseline 必须通过共享的 baseline setup 和本地 optimizer-step 路径复现当前
FS-DiLoCo 的一般训练优化。此要求约束行为和执行顺序，不要求
`torch_ddp_baselines` import `fs_diloco`：

1. 每个 micro-batch forward 返回的 `output.loss` 必须在 backward 前确认存在且
   `numel() == 1`。该检查不得执行 host scalar conversion 或 device-to-host transfer。
2. 一个 accumulated optimizer step 的全部标量 loss 必须先 detach 并保留在训练 device。
   所有 micro-batch backward 完成后，实现将 loss stack 为一个 tensor，并至多执行一次
   到 CPU `float64` 的批量 materialization；有限性、非负性和 step mean 在这次
   materialization 后统一计算。任一 loss 非法时，失败 rank 必须在 gradient clipping、
   optimizer、scheduler、成功计数和持久化之前停止。分布式 launcher 必须终止同一运行的
   其余 rank，且不得发布成功 summary 或 checkpoint；不得仅为该异常检查给
   `periodic_average` 增加逐 step collective。
3. 训练 forward 必须显式传入 `use_cache=False`。
4. `model.compile=true` 时，setup 先构造唯一原始模型，再调用一次 `torch.compile`，之后才
   执行 device placement、`periodic_average` 初始 broadcast、DDP wrapping、参数枚举、
   flatten/average 和 optimizer 构造。两种 mode 使用相同的编译边界。Muon 参数分组必须
   从 canonical underlying model 解析模块职责和参数身份；不得把编译 wrapper 的
   `_orig_mod` 前缀当作模型语义，且 optimizer 中的参数必须与执行模型引用同一组
   `Parameter` 对象。
5. gradient clipping 保留在训练 device 上，但训练热路径不得为了逐 step 指标把
   `clip_grad_norm_` 返回值 materialize 到 CPU。`grad_clip` 关闭时，不得仅为遥测逐参数复制
   gradient 到 CPU 计算 norm。若需要 grad norm 诊断，只能通过显式启用的稀疏采样获得；
   正式性能运行默认关闭该采样。
6. rank metrics、synchronization metrics、heartbeat 和 JSONL event 不得在每个 optimizer
   step 分别 append、flush 或 `fsync` 共享文件系统。health 所需的完整 step/loss 和同步
   evidence 保留在进程内，并在正常终态批量写出；异常终止时可 best-effort 写出尚未发布的
   诊断。heartbeat 使用独立的低频 cadence。初始化、异常边界和终态 artifact publication
   仍可使用同步持久化。
7. 正式性能运行不得为了逐 step 时间或 DDP backward-window 诊断，无条件调用
   `torch.cuda.synchronize()`。详细 timing 只能通过显式启用的稀疏采样或独立 profiling
   运行获得；正式结果使用端到端训练时间，不得把未同步的逐 step CUDA timing 表述为精确值。

优化不得改变 step 数、loss、gradient clipping、scheduler、DDP synchronization、periodic
average 次数或 checkpoint 数值语义。`ddp` 仍只在每个 accumulated step 的最后一个
micro-batch 打开一次 DDP reducer synchronization window；`periodic_average` 仍只按 interval
平均参数并保留本地 optimizer state。`reports/checked/new-design/failures.md` 已明确排除 fused
AdamW；实现不得把启用 fused AdamW 当作本项优化或引入新的比较变量。

### MUON-001：使用 PyTorch 官方混合 Muon

三个系统支持 `adamw` 和 `muon`。Muon 模式必须：

- 调用所用 PyTorch 版本提供的 `torch.optim.Muon`，不得复制或改写 Muon 算法。
- 只把 Transformer hidden layers 的二维矩阵权重交给 Muon。
- 把 embedding、tied/unembedding output head、normalization、bias 和其余参数交给 fallback
  `torch.optim.AdamW`。
- 依据稳定名称与模块职责分组，不能只检查 `ndim == 2`。每个 trainable parameter 必须
  恰好出现一次；共享或 tied parameter 只能属于一组。
- 在训练开始前拒绝空组、重复、遗漏和不提供 `torch.optim.Muon` 的 PyTorch 环境。

本任务只扩展 local/inner optimizer 的选择；FS-DiLoCo outer optimizer 保持不变。FS-DiLoCo 在
现有 `inner_optimizer` 下配置，baseline 在现有 `optimizer` 下配置；除根节点名称外，新增的
`name`、`muon`、`fallback_adamw` 和 scheduler 字段使用相同名称与语义，resolved evidence
统一记录为 `inner_optimizer` 结构。

### MUON-002：配置与 step 语义

- Muon 的 `lr`、`weight_decay`、`momentum`、`nesterov`、`ns_coefficients`、`eps`、
  `ns_steps`、`adjust_lr_fn` 和 fallback AdamW 的 `lr`、`betas`、`eps`、`weight_decay`
  必须分别可配置并写入 resolved config。
- 初始实现和本任务正式 Muon 运行使用以下参考配置。以下展示 FS-DiLoCo 的
  `inner_optimizer` 根节点；baseline 将同一内容放在 `optimizer` 根节点。Muon 的 `lr`、
  `momentum` 以及 fallback AdamW 的 `lr`、`weight_decay` 采用 PyTorch 官方混合示例；Muon
  其余值采用官方默认值，fallback AdamW 的 `betas` 保留本项目 LLM 配置。后续超参数搜索可按
  workflow 第 6 节更新本文件和正式配置，不把这些初始值表述为最优值。

  ```yaml
  inner_optimizer:
    name: muon
    scheduler: cosine
    warmup_steps: 100
    scheduler_total_steps: 500
    min_lr_ratio: 0.1
    muon:
      lr: 0.02
      weight_decay: 0.1
      momentum: 0.95
      nesterov: true
      ns_coefficients: [3.4445, -4.775, 2.0315]
      eps: 1.0e-7
      ns_steps: 5
      adjust_lr_fn: original
    fallback_adamw:
      lr: 3.0e-4
      betas: [0.9, 0.95]
      eps: 1.0e-8
      weight_decay: 0.01
  ```

  短门槛使用 `scheduler_total_steps=500`，完整训练使用 `scheduler_total_steps=5000`。Muon 和
  fallback AdamW 分别构造 scheduler，但使用同一 cosine multiplier 和累计本地 step 坐标；
  超过名义 horizon 后沿用现有 `min_lr_ratio` 下限。
- 一个成功 step 必须完成共同 zero-grad、forward/backward、统一 gradient clipping、两个
  optimizer step，并在 scheduler 启用时完成两个 scheduler step，再提交计数。任一动作失败时，
  该 step 不记为成功，并终止当前 Learner 或整次 baseline run；不得在可能只更新了一个参数组或
  一个 scheduler 的进程内继续训练。`scheduler=none` 时不构造或调用 scheduler。
- 三个系统使用同一参数分组函数和同一 Muon/fallback 配置解释。FS-DiLoCo 重启时不恢复
  inner optimizer state 的现有语义不变；两条 scheduler 均从
  `completed_local_optimizer_steps` 重建当前 phase。

### OBS-001：FS-DiLoCo W&B 支持与初始化

本项实现 `fs_diloco` 对 W&B 的可选支持。W&B 由配置显式开启，默认不使用。启用后可以配置为
`offline` 或 `online` mode；默认 mode 是 `offline`。

- W&B 配置至少包含 `enabled`、`mode`、`entity` 和 `tags`。`enabled=false` 是默认值；禁用时不得
  import W&B，也不得创建 W&B 文件。`mode` 只接受 `offline` 或 `online`，默认值为 `offline`。
  `enabled=true` 时，Syncer 使用 resolved `mode` 调用 `wandb.init()`。
- 推荐配置形态如下。`entity` 和 `tags` 用于确定 W&B 归属与筛选：

  ```yaml
  wandb:
    enabled: false
    mode: offline
    entity: null
    tags: []
  ```

- `mode=offline` 时不要求训练节点访问 W&B 服务，本地 run 可以在训练结束后通过 `wandb sync`
  上传。`mode=online` 时直接向 W&B 服务报告；缺少凭据或网络不可用时不得静默降级为 offline。

- 只有持有 current leader fence 的 Syncer 可以初始化 W&B。Syncer 把 SDK 的 effective W&B
  directory 固定为 `<run_root>/wandb/`；按锁定 SDK 的 `dir` 语义，应向 `wandb.init()` 传入
  `dir=<run_root>`，并在测试中断言实际生成路径。该 run 的 W&B history、metadata 和日志必须
  位于该目录下，不能写入仓库根目录、当前工作目录或节点本地临时目录。该目录随 run 保留，供
  后续 Syncer 进程继续同一 W&B run，并可在训练结束后执行 `wandb sync`。
- W&B project 使用
  `fsd-{model_slug}-{dataset_slug}-{YYYYMM}`。`model_slug` 来自 resolved model identity；
  `dataset_slug` 来自 resolved dataset identity，并在存在 dataset subset/config 时包含该字段。
  `YYYYMM` 从 `run_state.created_at` 按 UTC 派生。
- W&B run name 使用
  `{run_name}-{optimizer}-{run_id}-{YYMMDDHHmm}`。`run_name`、`optimizer` 和 `run_id` 来自
  resolved run config，时间同样从 `run_state.created_at` 按 UTC 派生。slug 只做稳定的大小写、
  分隔符和非法字符规范化，不使用内容摘要。
- W&B `id` 直接使用 resolved `run.run_id`；启用 W&B 时，配置校验必须同时验证该值满足当前锁定
  W&B SDK 的 run-ID 约束。project、run name、`id` 和目录只从 immutable config 与
  `run_state.created_at` 派生，不向 `control/run.json` 增加第二份身份字段，也不得根据 Syncer
  恢复时刻重新命名。
- Syncer 的初始化参数必须等价于
  `wandb.init(mode=<resolved_mode>, dir=<run_root>, project=<project>, name=<run_name>,
  id=<run.run_id>, resume="allow", entity=<entity>, tags=<tags>)`。恢复只续接同一目录和 `id` 下的
  既有 W&B history，并从新提交的 global version 继续报告；不得伪造或猜测崩溃窗口中缺失的 merge
  指标。

W&B 是非权威的观测输出。初始化、写入或 `finish()` 失败不能回滚 global commit、改变
`run_state`、触发 Learner replacement 或阻止协议恢复；失败必须写入本地诊断，并使该运行不能
满足对应 W&B 证据门槛。

### OBS-002：每个 global step 的 W&B 报告

W&B 启用时，Syncer 在每次成功提交新的 global model 后报告该次 merge。报告发生在 weights、
outer sidecar 和 `global_model` 已经提交之后，不得在尚未提交的 merge attempt 上产生正式指标。

- 通过 `Run.define_metric()` 将 `global/step` 定义为全部训练和 validation 指标的横轴。成功的
  正式运行必须对每个 `G=1..K` 各产生一条 `global/step=G` history row；Syncer 恢复前后的行仍
  属于同一 W&B run。
- 每条 history row 至少包含：
  - `train/mean_loss`：本次精确 selected contributions 的 `cycle_mean_loss` 算术平均；
  - `merge/learner_count`：本次 selected learner 数；
  - `merge/token_count`：本次 selected contributions 的 token 总数；
  - `merge/local_optimizer_steps`：本次 selected contributions 的 local optimizer-step 总数；
  - `merge/duration_seconds`：本次 merge 的可验证耗时；
  - 当前 global version、configured outer LR，以及适用的 configured AdamW、Muon 或 fallback
    AdamW LR。
- 如果当前 global version 同时触发 validation，Syncer 先完成 validation 和本地 summary 更新，
  再把 merge 与 validation 指标合并到同一 `global/step` row。configured LR 不得标成 actual
  scheduled LR；actual LR 只能来自可验证的运行时数据源。validation 失败时仍报告本次 merge，
  并写入 `validation/status=failed` 和错误分类，但不得写入伪造的 loss 或 ppl。
- `Run.log()` 失败不能撤销已提交的 global model，也不能重放 merge。该 global step 的 W&B
  evidence 记为缺失，正式 W&B 门槛失败。
- `run_state` finalized 后，Syncer 把 `training_time_seconds`、`final_mean_train_loss`、
  `final_report_count` 和最终 validation 状态写入 W&B run summary，再 best-effort 调用
  `run.finish()`。

### OBS-003：validation 配置与执行时机

本项实现 Syncer 端可选 validation。validation 由配置显式开启，默认不使用，并与 W&B 开关相互
独立：启用 validation 不要求启用 W&B，启用 W&B 也不自动启用 validation。

- validation 配置至少包含 `enabled`、`interval_global_steps`、`dataset_name`、
  `dataset_config_name`、`revision`、`split`、`preprocessed_artifact_path`、`val_batch_size` 和
  `max_val_batches`。`enabled=false` 是默认值；启用时 `interval_global_steps=N` 必须是正整数。
- 推荐配置形态如下；禁用时不构造 validation dataset 或 model-side validation state：

  ```yaml
  validation:
    enabled: false
    interval_global_steps: 5
    dataset_name: Salesforce/wikitext
    dataset_config_name: wikitext-2-raw-v1
    revision: b08601e04326c79dfdd32d625aee71d232d685c3
    split: validation
    preprocessed_artifact_path: null
    val_batch_size: 2
    max_val_batches: 100
  ```

  该值组是当前 Experiment 05 的常用完整训练配置，不表述为最优超参数。正式运行启用 validation
  时，resolver 必须把 `preprocessed_artifact_path` 解析为独立于训练 artifact 的固定绝对路径，
  并把 resolved 值写入 `config.yaml`；不得在 Syncer 恢复时重新推导到另一位置。

- 每次成功提交 global version `G` 后，若 `G % N == 0`，Syncer 执行一次 validation。提交最终
  版本 `K` 后无条件执行一次 validation；若 `K % N == 0`，`K` 只执行一次，不重复运行。
- 只有实际提交该 global version 的 Syncer 执行对应 validation。恢复后的 Syncer 不补做在其启动
  前已经提交但缺少结果的版本，只对自己后续提交且命中 cadence 的版本执行 validation。
- validation 启用时，Syncer model 和 current global weights 必须固定在 GPU。validation 直接使用
  刚提交的 current global weights，不从文件系统或 CPU 加载第二份模型；GPU 不可用时在训练开始
  前失败。
- validation 使用固定 tokenizer 和独立 validation split，不得读取训练 split，也不得改变训练
  cursor、weights、outer state、candidate set 或 authority state。执行时使用 `eval()` 和
  inference/no-grad 语义，结束后恢复原 model mode。
- 每次 validation 先固定子集：

  ```text
  max_examples = val_batch_size * max_val_batches
  selected_examples = min(len(validation_dataset), max_examples)
  validation_dataset = validation_dataset.select(range(selected_examples))
  ```

  `val_batch_size` 未设置时继承 `training.micro_batch_size`；`max_val_batches` 未设置时取
  `max(1, floor(training.inner_steps / 2))`。两个 resolved 数值必须为正整数。数据不 shuffle；
  最后一个不足 `val_batch_size` 的 batch 仍参与计算，不重复或补齐样本。空 validation dataset
  在训练开始前失败。
- `validation/loss` 是所选 validation 子集中全部有效 target token 加权的 mean NLL；
  `validation/ppl = exp(validation/loss)`。同时记录 global version、原 dataset 大小、配置上限、
  实际 example/batch/token 数和耗时，所有数值必须有限。

### OBS-004：validation 输出与 `summary.json`

validation 的本地记录不依赖 W&B。每次 validation 尝试结束后，Syncer 先尝试更新 run root 下的
`summary.json`；W&B 启用时，再把同一组结果写入对应的 `global/step` row。两个输出独立尝试，
任一输出失败不得阻止另一个输出。

- `summary.json` 使用 `schema_version=1`，至少包含 `run_id`、`training_status`、
  `latest_global_version` 和按 global version 建索引的 `validation_by_global_version`。每条
  validation 记录包含 `status`、`loss`、`ppl`、`dataset_size`、`configured_max_examples`、
  `selected_examples`、`batch_count`、`target_token_count` 和 `duration_seconds`。
- validation 成功时写入完整有限指标；失败时写入 `status=failed`、错误分类和可用诊断，不得
  伪造数值、自动改用 CPU 或缩小数据集。周期 validation 失败不回滚已经提交的 global model；
  训练可以继续，但该版本不能满足 validation 门槛。
- `summary.json` 在训练过程中是可更新的派生快照。每次更新使用临时文件和原子替换，保留已有
  validation 记录并增加当前版本；同一 global version 不得产生两个成功记录。Syncer 恢复时可以
  读取并保留已有记录，但不能用 summary 驱动 authority，也不能据此补跑缺失 validation。
- `summary.json` 更新失败不能回滚或重放已经提交的 global model，也不能改变 authority；失败必须
  写入本地诊断。对应 validation 记录或最终字段缺失时，validation/summary 证据门槛失败。
- `K` 的 validation 完成后，Syncer 再按现有 terminal 契约完成 `run_state` finalization。随后从
  生产 reader 读取并写入 `training_status=finalized`、`latest_global_version=K`、
  `global_weights_path`、`created_at`、`finalized_at`、`training_time_seconds`、
  `final_mean_train_loss` 和 `final_report_count`。`global_weights_path` 直接复制 current
  `global_model.weight_relative_path`；`final_mean_train_loss` 直接复制
  `run_state.final_mean_loss`，不得重新计算。
- 由于周期 validation 和 `K` validation 均发生在 terminal finalization 前，persisted
  `training_time_seconds` 包含这些 validation 的墙钟时间；`summary.json` 直接复制该正式值，不做
  扣减或另行推算。
- finalization 后的 `summary.json` 不再修改。该文件始终是非权威派生结果，不是 completion
  marker、authority 或训练恢复输入；Experiment 05 和其他生产 reader 继续直接读取 finalized
  `run_state`。

### EVAL-001：基于 YAML 的 `lm-evaluation-harness` 驱动

新增独立评测入口，采用 `lm-eval run --config <yaml>` 等价的官方 YAML 语义。YAML 至少
配置 `model`、`model_args`、`tasks`、`num_fewshot`、`batch_size`、`device`、`seed`、
`output_path`、`use_cache`/`cache_requests`、`log_samples`、`include_path` 和
`apply_chat_template`。项目自有的人类可读稳定 ID 放在官方支持的 `metadata.eval_suite` 和
`metadata.eval_config_id` 中，不增加 harness 不认识的顶层键。CLI override 必须写入 resolved
evaluation record。

默认 causal-LM suite 使用 0-shot、无 chat template：`wikitext`、`lambada_openai`、
`hellaswag`、`piqa`、`arc_easy`。正式评测不得使用 `limit`。必须固定 harness 依赖版本，
并保存 raw JSON、resolved YAML、命令、task/metric 配置、stderr、样本数和可选 sample log。

### EVAL-002：统一模型输入

- baseline 直接读取最终 Hugging Face `save_pretrained` checkpoint。
- FS-DiLoCo exporter 只读验证 `finalized` run，读取唯一 current `global_model`，加载固定模型
  结构和 tokenizer，并导出独立 eval-ready Hugging Face checkpoint。
- exporter 不得修改源 run、SQLite、artifact 或训练 config，也不得导出未提交或非 current
  global。
- 模型来源解析、checkpoint 导出和 harness 执行相互分离。后续模型通过 YAML 和小型
  resolver/adapter 扩展，不在 runner 中散落硬编码 GPT-2、WikiText-2 或当前目录结构。

### SUM-001：评测既有 runs

- 工具接受显式 `runs_root` 或 input manifest，只评测 manifest 列出的、能由生产 reader
  验证的完整 run；不得按 `latest`、mtime 或模糊 glob 自动选择。
- 当前 input manifest 中的 FS-DiLoCo 输入固定为 Gate G3 产出的 finalized current-format run
  `experiment05_e1_normal_20260901_195011`。初始化时选择的旧 run
  `experiment05_e1_normal_20260831_071255` 无法通过当前生产 reader，已由 `DA-002` 替换；不得为其
  增加旧配置兼容路径。两个 baseline 输入保持不变。
- 源 run 全程只读。失败、未 finalized、checkpoint 不完整、身份不一致或重复输入必须写入
  结构化排除清单，不进入正式 CSV。
- 训练日期来自权威时间：FS-DiLoCo 使用 `run_state.created_at`，baseline 使用
  `training_manifest.json.created_at`。模型和数据身份来自 resolved config，不从目录名解析。

### SUM-002：CSV 汇总

汇总采用 long-form CSV，每行表示一个 run/task/metric，并使用以下固定列与顺序：

```text
model_id,model_revision,tokenizer_revision,dataset_id,dataset_subset,dataset_revision,training_date,training_system,optimizer,run_id,training_seed,training_created_at,checkpoint_path,eval_suite,eval_config_id,task,metric,filter,num_fewshot,value,metric_stderr,sample_count,harness_version,eval_created_at,raw_result_path
```

- CSV 使用 UTF-8（无 BOM）、逗号分隔、首行表头、LF 行尾、`.` 小数点和最小必要的双引号；字段
  中的逗号、双引号或换行按标准 CSV 转义。缺失的可选值写为空字段，不使用 `null`、`NaN`、
  `N/A` 或哨兵数字。`num_fewshot` 是非负整数，`sample_count` 是正整数，`value` 必须为有限
  数值；`metric_stderr` 存在时必须为有限非负数值。
- `training_system` 只取 `fs_diloco`、`ddp` 或 `periodic_average`，`optimizer` 只取 `adamw` 或
  `muon`。模型、tokenizer、dataset subset/revision 和 training seed 均从 resolved training config
  读取；不可用的可选 subset 写空字段，不从目录名猜测。
- `training_created_at` 和 `eval_created_at` 使用 UTC RFC 3339 时间；`training_date` 是从
  `training_created_at` 派生的 UTC `YYYY-MM-DD`。不得使用本地时区截断日期。
- `eval_suite` 和 `eval_config_id` 分别读取 resolved evaluation YAML 的
  `metadata.eval_suite` 与 `metadata.eval_config_id`；后者使用 `gpt2-causal-0shot-v1` 这类人类
  可读稳定 ID，不得通过 SHA-256 或其他内容摘要生成。
- `metric_stderr` 只表示 harness 返回的 metric standard error；评测进程的 stderr 保存在独立
  raw artifact 中。metric 没有 standard error 时该列为空。
- `checkpoint_path` 是 harness 实际读取的 canonical checkpoint 绝对路径；`raw_result_path` 是从
  CSV 所在结果包解析、定位到包含该行原始 metric 的唯一 JSON 的 package-relative POSIX 路径。
- 同一 `(training_system, run_id)` 的所有行必须具有相同的模型、tokenizer、dataset、optimizer、
  training seed、训练时间和 checkpoint 字段；发现不一致时失败，不得拆成多个看似独立的 run。
- CSV 按
  `model_id,model_revision,dataset_id,dataset_subset,dataset_revision,training_date,training_system,run_id,eval_suite,eval_config_id,task,metric,filter,num_fewshot`
  稳定排序，并用同一组字段作为行身份。重复身份且值一致时只保留一行；重复身份但值、
  `metric_stderr`、`sample_count` 或 `raw_result_path` 冲突时必须失败。程序通过临时文件和原子
  create-no-replace 方式发布；目标已存在时失败，修正或重生成结果使用新的 superseding artifact，
  不覆盖既有正式 CSV。不得手工编辑。

## 4. 实现顺序与并行关系

Workflow 应当按以下顺序推进。Step 0 至 Step 3 是顺序门槛；Step 3 通过后才能提交完整训练。
Step 4 完成作业提交和身份记录后，不以等待训练结束作为 Step 5 或 Step 6 的前置条件。三个完整
训练作业与评测实现、既有结果评测可以并行进行。

0. **将训练热路径优化同步到两种 baseline。** 先完成 `OPT-001`，把当前 FS-DiLoCo 的一般训练
   优化同步到 `torch_ddp_baselines` 的 `ddp` 和 `periodic_average`。完成相应低成本检查后，再进入
   Step 1。
1. **为三个训练系统增加 Muon。** 按 `MUON-001` 和 `MUON-002`，使用 PyTorch 官方
   `torch.optim.Muon`，为 `fs_diloco`、baseline `ddp` 和 baseline `periodic_average` 增加混合
   Muon/fallback AdamW 支持。
2. **在 Syncer 中增加 W&B 和 validation。** 按 `OBS-001` 至 `OBS-004` 实现可选、可配置的 W&B
   报告和可选 validation。W&B 与 validation 保持独立配置；W&B 支持 `offline` 和 `online`，默认
   mode 为 `offline`。
3. **运行 8-training-node 100×5 门槛。** 按 `VAL-002` 验证 Step 0、Step 1 和 Step 2。门槛无效或
   失败时，先修正对应实现并重新取得有效证据，不得提交完整训练。
4. **并行提交三个完整训练。** 从同一冻结 candidate 同时提交完整 baseline `ddp`、完整 baseline
   `periodic_average` 和 Experiment 05 `normal`。三个作业没有相互依赖，不要求调度器同时开始
   运行。提交后立即记录 candidate、job ID、run ID、配置和预期输出；无需等待作业结束即可进入
   Step 5 和 Step 6。
5. **实现 `lm-evaluation-harness` 评测。** 按 `EVAL-001` 和 `EVAL-002` 实现 YAML 驱动、模型输入
   解析、FS-DiLoCo export、harness 执行和 raw-result 保存。该工作与 Step 4 的训练作业并行进行。
6. **使用既有 runs 完成评测与 CSV。** 使用显式 input manifest 选择 `runs` 路径下已经存在的训练
   结果。保持源 run 只读，针对这些真实输入测试和修正评测、export 与汇总代码，再执行实际评测并
   生成 raw results、排除清单和既有 runs CSV。Step 4 的新训练结果完成后，分别通过生产 reader
   验证，再使用同一正式 eval YAML 评测；随后生成覆盖既有结果和三个新结果的最终 CSV。正式 CSV
   使用新路径发布，不覆盖 Step 6 中已经发布的既有 runs CSV。

Step 4 与 Step 5、Step 6 的并行只改变等待关系，不降低完成门槛。任务最终完成仍要求三个完整训练
均已终止并通过有效性检查，所需新结果均已完成实际评测，最终 CSV 可以回读到对应 raw result。

## 5. 验证与正式实验

### VAL-001：代码与单节点验证

为本任务修改的 `torch_ddp_baselines` 行为添加 pytest 测试；

测试覆盖：backward 前的 scalar loss 检查、accumulated
loss 单次批量物化、grad norm 不进入逐 step host materialization、cache-free forward、compile
顺序与 canonical parameter identity、正式配置下无逐 step durable write 或无条件 CUDA
synchronization、缓冲指标的完整终态回读、Muon 分组和 tied parameter、双
optimizer/scheduler、W&B 默认禁用、默认 offline、显式 online 初始化、run-root 目录、project/run
name、稳定 run ID、Syncer resume、每个 global step 的 merge 指标和写入失败、validation cadence、
`K` 去重、子集上限、
短 dataset、最后一个 partial batch、token weighting/PPL、`summary.json` 周期更新、终态字段来源和
非权威边界、FS exporter、YAML 校验和 CSV 去重。

所有 pytest、Ruff 和 GPU 检查在 Miyabi compute allocation 中运行。静态或单节点结果不得
表述为多节点验证。

### VAL-002：8-training-node 100×5 门槛

正式完整训练前取得以下有效运行：

| 门槛 | 系统 | optimizer | 工作负载 | 必须证明 |
| --- | --- | --- | --- | --- |
| 优化等价 | `ddp`、`periodic_average` | AdamW | 各 500 steps | 8 ranks、精确同步计数、有限 loss、完整缓冲指标和 checkpoint；正式配置无逐 step durable write、grad norm host materialization 或无条件 CUDA timing synchronization |
| Muon | 3 个系统 | Muon | 各自采用 100×5 名义配置口径 | 参数分组、resolved 配置、实际 step/token、FS global count、periodic average count、DDP synchronization count 和终态退出；不要求进程级实际 step 总数相等 |
| W&B | FS-DiLoCo | Muon | 100×5；W&B offline | project/run name、run-root W&B 目录、同一 run ID，以及 `global/step=1..5` 各一条完整 merge metric row |
| Validation | FS-DiLoCo | Muon | 100×5；`interval_global_steps=2` | `G=2`、`G=4`、`K=5` 各一次 validation，三条 `summary.json` 记录，且 W&B 启用时对应 row 包含同源 validation 指标 |

同一 FS-DiLoCo Muon 运行可同时满足 Muon、W&B 和 validation 三项，但证据必须分别覆盖每项要求。
短运行只证明 wiring 和分布式执行正确，不代替完整训练结果。

### VAL-003：完整结果与实际评测

1. 从同一冻结 candidate 并行提交完整 `ddp`、完整 `periodic_average` 和 Experiment 05 `normal`，
   使用第 2 节的同一 Muon 配置及模型/数据身份。Experiment 05 `normal` 启用 W&B online，并使用
   `validation.interval_global_steps=5`。三个作业提交完成后，不等待训练结束，继续实现和验证评测
   路径。
2. 训练作业运行期间，先对 input manifest 指定的既有 `runs` 结果运行同一正式 eval YAML，生成
   对应 raw results、排除清单和既有 runs CSV。
3. 三个新结果分别完成后，先通过生产 reader 验证，再运行同一正式 eval YAML。三个新结果全部
   处理后，生成覆盖既有结果和新结果的最终 CSV；每个 CSV 行必须回读到唯一 raw result。
4. 训练失败、评测失败和排除输入分别记录，不得用部分结果补齐正式矩阵，也不得覆盖已经发布的
   既有 runs CSV。

## 6. Workflow 交接与完成条件

workflow 初始化时必须记录：

- 本文件路径、Work ID、实现 owner、依赖版本和 exact input-run manifest。
- Step 0 至 Step 6 的当前状态；Step 4 的三个训练作业与 Step 5、Step 6 的并行关系。
- 短实验门槛、3 个完整训练、实际评测、CSV 和每个 PBS 作业的身份与 evidence。
- W&B 开关、resolved mode、project/run name、稳定 run ID、run-root 目录、Syncer resume 和每个
  global step 的 history evidence。
- validation 开关、`interval_global_steps`、实际触发版本、`summary.json` 周期记录和 finalized
  终态字段证据。
- Miyabi 上既有 `runs_root` 的绝对路径及显式入选 run 列表。

完成要求：

1. `OPT-*`、`MUON-*`、`OBS-*`、`EVAL-*`、`SUM-*` 和 `VAL-*` 均有直接证据。
2. 所有短门槛和 3 个完整训练有效；选择性重跑符合影响分析。
3. raw eval 可由 resolved YAML 重现，CSV 可由代码重新生成。
4. W&B 禁用时无副作用；启用时使用配置选择的 `offline` 或 `online` mode，本地 W&B 目录随 run
   保留，恢复前后使用同一 W&B run，且每个已提交 global version 都有一条完整 merge metric row；
   offline run 可以在训练结束后同步。
5. validation 启用时，每个 cadence version 和 `K` 均有一次 validation；`summary.json` 保留全部
   周期结果，并在 finalized 后包含生产 reader 提供的训练终态字段。
6. 训练、通信、authority、恢复和 terminal 契约未被改变。
7. 最终报告区分静态检查、单节点 GPU、8-training-node 短实验、完整训练和实际评测结果。

## 7. 外部接口依据

- PyTorch 2.13 Muon：<https://docs.pytorch.org/docs/2.13/generated/torch.optim.Muon.html>
- W&B `init()`：<https://docs.wandb.ai/models/ref/python/functions/init>
- W&B run resume：<https://docs.wandb.ai/models/runs/resuming>
- W&B `Run.define_metric()`、`Run.log()` 和 summary：
  <https://docs.wandb.ai/models/ref/python/experiments/run>
- `lm-evaluation-harness` YAML：
  <https://github.com/EleutherAI/lm-evaluation-harness/blob/main/docs/config_files.md>
- `lm-evaluation-harness` CLI：
  <https://github.com/EleutherAI/lm-evaluation-harness/blob/main/docs/interface.md>
