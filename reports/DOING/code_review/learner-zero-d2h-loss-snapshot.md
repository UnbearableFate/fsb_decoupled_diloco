# Learner optimizer step 零 D2H 与 loss snapshot 简化要求

- 记录时间：2026-09-02T23:04:50+09:00
- 分支：`work/debug-info`
- 基线提交：`f12dbcee`
- 影响入口：`fs_diloco/runtime/learner.py::LearnerLoop._train_one_step`
- 状态：已实现并通过目标单元测试和 Experiment 05 `normal` 正式场景验证

## 1. 结论

`LearnerLoop._train_one_step()` 应只执行训练热路径，不再承担逐 micro-batch loss
校验、host scalar conversion 或 cycle loss 累加。一次 optimizer step 内不得发生由训练
device 到 host 的 tensor 传输或依赖 device tensor 结果的 Python 控制流。

详细调试开启时，只采集一个 loss snapshot：当本次 step 推进后的
`self.steps_since_base == self.config.training.inner_steps` 时，计算该 optimizer step 内全部
gradient-accumulation micro-batch 的未缩放 loss 设备端均值，并把仍位于训练 device 上的
detached tensor 交给 Monitor。Monitor 在后续 `learner_cycle` 输出边界才把该值转换为 host
scalar。

删除原有 `cycle_mean_loss` 语义，不保留别名、兼容字段或并行旧指标。Learner 字段改为
`snapshot_last_step_loss`；Syncer 对入选 Learner 的对应值求算术平均，字段改为
`train/mean_snapshot_last_step_loss`。Experiment 05 继续使用目标 global step 的最后一个完整
Syncer row 中该字段作为 loss 通过门槛。

## 2. 当前实现需要删除的复杂性

当前 `_train_one_step()` 存在两条 loss 处理路径：

- `detail_debug_info=false` 时，每个 micro-batch 都通过 `valid.item()` 把 device 结果交给
  Python 判断，因此每个 micro-batch 都可能产生一次同步。
- `detail_debug_info=true` 时，每个 optimizer step 都收集全部 loss，并在
  `Monitor.prepare_step_loss()` 中复制到 CPU、校验和累加 cycle mean。

这两条路径让 debug 开关改变训练热路径结构，也使默认关闭路径仍保留逐 micro-batch
同步。后续实现必须删除以下逻辑：

- `if output.loss.numel() != 1`；
- 每个 micro-batch 的 finite/negative tensor 检查；
- `bool(valid.item())` 及其异常分支；
- 每个 optimizer step 调用的 `Monitor.prepare_step_loss()`；
- 每个 optimizer step 调用的 `Monitor.record_successful_step()`；
- 为 `cycle_mean_loss` 维护的 example-weighted numerator、denominator 和 reset 逻辑。

不得用其他逐 step loss 检查、异步断言、回退路径或成功/失败状态对象替换这些逻辑。
Torch、CUDA、optimizer 或 scheduler 抛出的异常直接向上传播并终止当前进程；训练代码不做
step rollback、重试或部分成功分类。

## 3. `_train_one_step()` 的目标边界

### 3.1 零 D2H

从 `_train_one_step()` 入口到返回，loss、gradient、gradient norm 和待记录的 loss snapshot
均留在训练 device。该方法及其 Monitor 调用不得对这些 tensor 执行：

- `.item()`、`.tolist()` 或 `.numpy()`；
- `.cpu()` 或 `.to(device="cpu")`；
- `bool(device_tensor)`；
- 任何依赖 device tensor 数值的 Python `if`、比较或异常分支。

`Batch.to(self.device)` 是 host-to-device 输入传输，不属于本要求禁止的 D2H。读取 tensor
shape metadata、更新 Python 计数器以及执行 scheduler 的 host 逻辑也不等于 D2H，但不得
间接读取 device tensor 数值。

配置 gradient clipping 时继续调用 `torch.nn.utils.clip_grad_norm_()`，但忽略其返回 tensor，
不得为记录 gradient norm 将其转换到 host，也不得启用会根据 device norm 同步抛错的选项。

### 3.2 线性训练流程

每次调用只保留以下顺序：

1. `optimizer_set.zero_grad(set_to_none=True)`；
2. 依次取得 `gradient_accumulation_steps` 个 micro-batch；
3. forward 时继续显式传入 `use_cache=False`；
4. 对每个未缩放 loss 执行 `loss / gradient_accumulation_steps` 后的 backward；
5. 可选 gradient clipping；
6. `optimizer_set.step()`；
7. `optimizer_set.step_schedulers()`；
8. 推进 `completed_local_steps`、`steps_since_base`、`tokens_since_base` 和 data cursor；
9. 在命中 loss snapshot 采样点时，把设备端均值交给 Monitor；
10. 执行现有低频 liveness 逻辑。

不存在额外的「成功 optimizer step」抽象。步骤 6 或步骤 7 抛出异常时，Python 自然不会执行
后续语句，不需要显式检测或两阶段提交。

现有 `if output.loss is None` 不产生 D2H，本次决定没有要求保留或删除它。实现时不得围绕它
增加新的恢复或兼容分支。

## 4. `snapshot_last_step_loss` 定义

设采样 optimizer step 的 gradient accumulation 数为 `A`，每个 micro-batch 返回的未缩放
loss 为 `l_j`。新指标定义为：

```text
snapshot_last_step_loss = (l_1 + ... + l_A) / A
```

约束如下：

- 使用全部 `A` 个 micro-batch loss，不只使用最后一个 micro-batch。
- 每个 loss 在加入统计前执行 `detach()`，不得保留 autograd graph。
- stack、sum 和 mean 全部在训练 device 上完成。
- 不按 token 或 example 再加权；当前指标表示一个 optimizer step 的 accumulation loss 算术
  平均。
- 只在 `detail_debug_info=true` 且本次计数推进后满足
  `self.steps_since_base == self.config.training.inner_steps` 时采集。
- 未命中采样点的 optimizer step 不保存 loss tensor，也不调用 Monitor loss 接口。
- 命中采样点后，后续 `steps_since_base > inner_steps` 的训练不覆盖已经保存的 snapshot。
- direct replace 丢弃未输出 lineage 时，同时清除属于该 lineage 的 snapshot。
- `learner_cycle` 输出完成后清除 snapshot，下一 publication interval 重新采集。

建议的数据流如下：

```text
micro-batch losses on device
        -> device-only arithmetic mean at steps_since_base == inner_steps
        -> Monitor stores one detached device tensor
        -> contribution publication
        -> learner_cycle emission materializes one host scalar
```

Monitor 的 loss 记录接口只保存传入 tensor，不执行数值校验、host conversion、文件写入或
W&B 调用。所有对外输出仍发生在已有 cycle 输出边界。

## 5. 字段和聚合语义

### 5.1 Learner row

`learner_cycle` 删除 `cycle_mean_loss`，新增 `snapshot_last_step_loss`。新字段表示本节定义的
单个采样 optimizer step loss，不表示整个 cycle 的平均值。

`cycle_duration_seconds`、`cycle_peak_gpu_memory_allocated_bytes` 和 cycle key events 仍按现有
cycle 边界记录；本次只删除 cycle loss 累加语义，不删除 `learner_cycle` 本身。

### 5.2 Syncer row

Syncer 继续只聚合 frozen selection 中每个入选 Learner 的完整、匹配 row。设入选 row 数为
`N`，则：

```text
train/mean_snapshot_last_step_loss =
    sum(row.snapshot_last_step_loss for row in selected_rows) / N
```

删除 `train/mean_loss`，不得把新值继续写入该旧字段。新名称必须明确它是入选 Learner 的
loss snapshot 平均，而不是 cycle mean。

`syncer_finalized` 和 W&B 继续复制或接收同一 canonical Syncer row 中的 `train/*` 字段，
不得重新计算另一份 loss，也不得保留旧字段作为兼容输出。

### 5.3 当前设计中的名称替换

| 旧名称 | 新名称 |
| --- | --- |
| Learner `cycle_mean_loss` | Learner `snapshot_last_step_loss` |
| Syncer `train/mean_loss` | Syncer `train/mean_snapshot_last_step_loss` |
| Evidence `target_mean_loss` | Evidence `target_mean_snapshot_last_step_loss` |
| Gate `finite_target_mean_loss` | Gate `finite_target_mean_snapshot_last_step_loss` |

历史 checked report 可以保留当时真实使用的旧字段名。当前生产代码、测试、Experiment 05
reader、validator、README、ADR、RUNBOOK、GLOSSARY 和生成的当前 API 文档不得继续把
`cycle_mean_loss` 或 `train/mean_loss` 描述为现行指标。Authority 中旧字段不存在的断言可以
继续使用 `cycle_mean_loss` 字面量，因为它验证的是已删除数据库列，而不是活动 debug 指标。

## 6. Experiment 05 通过门槛

Experiment 05 仍从 configured target global step 的唯一完整 `syncer_cycle` row 读取 loss
门槛输入，但字段改为 `train/mean_snapshot_last_step_loss`。

当前严格上界 `3.15` 不因字段改名而删除：

```text
train/mean_snapshot_last_step_loss < 3.15
```

边界值不通过。Evidence reader 应独立读取入选 Learner 的 `snapshot_last_step_loss`，复算
Syncer 算术平均，并确认 target row、finalized row 和 W&B 中复制的值一致。最终产品指标名
同步改为 `target_mean_snapshot_last_step_loss`。

该门槛现在判断单点 loss snapshot，而不是历史 cycle mean；旧实验数值与新指标不可直接
视为同一统计量。实现完成后必须重新取得受影响 Experiment 05 场景的正式证据，不得用旧
`train/mean_loss` 结果证明新门槛。

## 7. 错误和数据完整性边界

本次简化有意取消 optimizer step 内的 loss shape、finite 和 negative 检测。数值异常不要求
在产生它的 optimizer step 内同步发现。

保留已有 artifact publication 边界：`publish_local_update()` 在写入 Learner update 前验证
完整参数 snapshot 为有限值。该检查发生在 `_train_one_step()` 之外，因此不破坏 optimizer
step 零 D2H 要求，也继续阻止非有限参数成为已发布 update。

Monitor 和 Experiment evidence 对输出字段的结构检查只影响非权威 debug evidence，不得
回滚已经提交的四表 Authority 状态。缺失 `snapshot_last_step_loss` 的 target detail evidence
不能满足 Experiment 05 loss 门槛，但不应增加训练热路径检测。

## 8. 预期实现范围

后续实现至少需要同步以下现行所有者：

- `fs_diloco/runtime/learner.py`：删除逐 step D2H 和 loss 检测，建立采样点并传递设备端均值；
- `fs_diloco/observability/monitor.py`：删除 cycle loss accumulator 和两阶段 step loss API，
  保存一个设备端 snapshot，并在 cycle 输出时物化；
- `tests/runtime/test_learner_control.py`：验证热路径零 D2H、采样条件和计数顺序；
- `tests/runtime/test_monitor.py`：验证新字段、snapshot 生命周期和 Syncer 聚合；
- `do_experiments/full_protocol/experiment05/evidence.py` 与 `validate.py`：替换 reader、复算、
  validity condition、metric 和 gate 名称；
- Experiment 05 的 `README.md`、`ADR.md`、`RUNBOOK.md` 和 `GLOSSARY.md`：同步当前指标语义；
- 当前 API reference 生成结果：删除旧活动接口和字段说明。

不新增 loss tracker 类、兼容 adapter、旧字段 fallback、配置开关或第二套统计路径。当前
Authority schema 已不保存 debug loss，本次不把新字段加入 SQLite。

## 9. 验证要求

实现后的最小验证应证明以下行为：

1. `_train_one_step()` 对多个 accumulation micro-batch 不调用 `.item()`、`.cpu()`、
   `.to(device="cpu")`、`.tolist()`，也不让 Python 分支读取 device tensor 数值。
2. `output.loss.numel() != 1` 和逐 micro-batch finite/negative 检测已删除，且没有替代检测。
3. 采样点使用全部 accumulation loss 的设备端算术平均；传给 Monitor 的 tensor 保持在训练
   device 且不带 autograd graph。
4. 只在计数推进后满足 `steps_since_base == training.inner_steps` 时记录一次，之前和之后均不
   覆盖该 snapshot。
5. `learner_cycle`、`syncer_cycle`、`syncer_finalized`、W&B 和 evidence reader 只使用新字段；
   当前代码和文档中不存在活动旧字段或 alias。
6. Experiment 05 target row 的 `train/mean_snapshot_last_step_loss` 可由入选 Learner row 独立
   复算，并继续接受严格 `< 3.15` 门槛。
7. 非有限参数仍在已有 update publication 边界被拒绝，不要求在 optimizer step 内提前发现。

先运行直接受影响的 Learner 和 Monitor 测试，再运行 Experiment 05 validator。只有直接影响
这些行为的失败才扩大验证范围。项目环境检查和性能确认必须按仓库规定在 Miyabi 交互式
计算节点执行；零 D2H 的运行时证据应覆盖 `gradient_accumulation_steps > 1` 的 CUDA 路径。

## 10. 实现与验证结果

生产代码、测试、Experiment 05 evidence contract 和当前文档已按本文件要求更新。实现提交为
`f0f2ce3`，生成的 API reference 更新提交为 `1011583`。

在 Miyabi-G 交互式计算节点 `mg0003` 的 PBS 作业 `3283173.opbs` 中完成以下检查：

- Ruff 检查通过；
- `tests/runtime/test_learner_control.py` 和 `tests/runtime/test_monitor.py` 共 46 项测试通过；
- CUDA profiler 覆盖两个 accumulation micro-batch 的 `_train_one_step()` 路径，未观察到
  `Memcpy DtoH`；
- Experiment 05 静态 validator 通过；
- detached candidate submission preflight 通过。

Experiment 05 `normal` 正式场景使用 9 个 Miyabi-G 节点运行，PBS 作业为
`3283204.opbs`，candidate 为 `10115837ce2dd88485ab7f460ac779f6cc7e7430`。正式 evidence
结果为 `PASS`：global version 为 25，训练时间为 `783.1711850166321` 秒，
`target_mean_snapshot_last_step_loss` 为 `0.3531643698612849`，严格低于 `3.15`。完整 evidence
位于 `formal/20260902_233215_e1_normal.json`。
