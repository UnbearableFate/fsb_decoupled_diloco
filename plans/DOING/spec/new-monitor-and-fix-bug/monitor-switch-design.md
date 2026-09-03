# FS-DiLoCo 运行时监控拆分设计

**状态：** READY FOR WORKFLOW PREPARATION

**Package Work ID：** `fs-diloco-runtime-reliability`

**成员 ID：** `monitor-switch`

**文档包入口：** `README.md`

**实施入口：** `implementation-plan.md`，生命周期遵循 `plans/workflow-v2.md`

**最后更新：** 2026-09-04

**契约所有权：** 本文件是文档包中观测配置、actor monitor 生命周期、canonical event、debug/validation/W&B 副作用边界，以及 `clean_run` 打包位置与输出边界的权威成员。artifact 路径语法和 runtime cleanup 对当前 artifact layout 的解释由 `durable-artifact-namespace-design.md` 拥有；bootstrap source 权限和 fresh-time 语义分别由 BLO 与 PLT 成员拥有。跨成员组合规则见 `README.md`，实施顺序见 `implementation-plan.md`，生命周期遵循 `plans/workflow-v2.md`。

## 结论

保留 `monitor` 作为领域名称，但把当前统一 `Monitor` 改为一层继承结构：`ActorMonitor` 只实现启用调试时 actor 共有的事件输出、标准 logger 和测量原语；`LearnerMonitor` 与 `SyncerMonitor` 分别实现各自语义。两种 monitor 都只在各自 debug 开关启用时构造。Validation 和 W&B 是独立组件：Validation 只由自己的开关控制，W&B 仍以 Syncer debug 为前置条件；二者都不进入基类。

项目直接管理的非权威观测文件只保留一个根 `diagnostics/`；W&B SDK 在 `wandb_active=true` 时仍可按其固定目录合同创建独立的 `<run-root>/wandb/`。现有 `metrics/` 中的 operational events 与 `diagnostics/` 中的 debug rows 收敛为各 debug 开关拥有的 actor JSONL；开关关闭时不创建对应 monitor、文件或 monitor 日志。Validation 使用 `diagnostics/` 下独立的 create-only JSON 结果，不依赖任何 actor debug 文件。相同 publication、global commit 或 terminal finalization 在对应 debug 开启时只发起一次 canonical actor event 写入尝试。

Monitor 不写入 model parameters，也不接收或重新计算 Learner update 的归一化聚合系数。Global model parameters 和 outer-optimizer state 继续由 safetensors artifact 承载；canonical event 只记录其 run-relative path。每次 merge 使用的归一化聚合系数仍由 merge 业务逻辑计算和消费，不属于 Monitor 合同。

## 1. 当前实现的问题

### 1.1 一个类承担四类生命周期

`fs_diloco/observability/monitor.py` 约 1100 行。当前 `Monitor` 同时负责：

- Learner loss、状态事件、周期时长和 CUDA 峰值；
- Learner 与 Syncer JSONL；
- 读取和聚合 Learner JSONL；
- validation reader、模型和 evaluator；
- W&B identity、init、history、summary 和 finish；
- 上述阶段的错误转换。

这些职责具有不同的开关、资源和失败语义，不适合由一个带 `actor_kind` 分支的类管理。

### 1.2 Run root 有重叠的输出层级

当前 FS-DiLoCo run root 同时声明：

- `metrics/learner/*.jsonl` 与 `metrics/syncer/*.jsonl`：`ActorTelemetryWriter` 写入协议、生命周期、cleanup 和故障事件；
- `diagnostics/learner/*.debug.jsonl` 与 `diagnostics/syncer/*.debug.jsonl`：`Monitor` 写入周期调试统计；
- `logs/`：`RunPaths` 创建，但 FS-DiLoCo runtime 没有实际 writer。

同一次动作会重复出现。例如，Learner contribution commit 后先写 `learner_cycle` debug row，再写 `local_update_published` telemetry；Syncer global commit 后先写 `normal_global_committed` telemetry，再写 `syncer_cycle`；terminal finalization 同时存在 `terminal_finalized` 与 `syncer_finalized`。

### 1.3 开关边界不一致

- 顶层 `detail_debug_info` 同时控制 Learner、Syncer 和 W&B 的前置条件，不能独立开关。
- Validation 本来由 `validation.enabled` 独立控制，Config resolution、run initialization 和 Syncer model retention 也遵守这一点，却被实现为统一 `Monitor.after_commit()` 内的旁路；组件所有权与开关所有权不一致。
- W&B 异常当前被吞并为 telemetry；`wandb.init()` 没有显式防止 online 自动转为 offline。
- Syncer 为读取 Learner debug row 会 sleep 后重试，使非权威输出阻塞提交后路径。
- Learner 与 Syncer 首周期的 CUDA 峰值测量边界不一致。

## 2. 目标目录与所有权

### 2.1 Canonical run-root 布局

```text
<run-root>/
├── config.yaml
├── control/
├── globals/
├── updates/
├── diagnostics/
│   ├── learner/                 # 仅任一 Learner debug 输出实际启用时存在
│   │   ├── <learner-id>.jsonl
│   │   └── <learner-id>.jsonl.writer-claim
│   ├── syncer/                  # 仅 Syncer debug 启用时存在
│   │   ├── <syncer-owner-id>.jsonl
│   │   └── <syncer-owner-id>.jsonl.writer-claim
│   └── validation/              # 仅 validation 启用时存在
│       └── g<global-version>.json
└── wandb/                        # 仅 wandb_active=true 时由 W&B 创建
```

删除 `RunPaths.metrics`、`RunPaths.logs` 以及初始化时创建的 `metrics/`、`logs/`。其中 `logs/` 当前没有 FS-DiLoCo runtime writer，不为未使用的预留目录保留兼容行为。删除 always-on `ActorTelemetryWriter`；需要保留的 actor 状态与动作事件只在相应 debug 开启时由所属 monitor 写入 `diagnostics/{learner,syncer}/`。

初始化器只为实际 active 的功能准备目录：Learner debug 准备 `diagnostics/learner/`，Syncer debug 准备 `diagnostics/syncer/`，validation 准备 `diagnostics/validation/`。三者都 inactive 时不得创建 `diagnostics/`。`wandb.enabled=true` 但 Syncer debug 关闭时，不得仅因 W&B 配置创建任何 diagnostics 子目录或 `wandb/`；独立 active 的 validation 仍可创建自己的目录。这些目录是非权威输出目录，不改变 DAN 拥有的协议 artifact 合同。

`clean_run` 不再属于 FS-DiLoCo runtime package 或受测生产接口。实现将从 `fs_diloco/tools/clean_run.py` 移到仓库根目录的 `tools/clean_run.py`，仅作为人工调用的仓库维护脚本保留。删除 `fs_diloco.tools.clean_run` 模块入口及其专用测试 `tests/test_clean_run.py`，不将这些测试迁移到新位置，也不为根目录脚本新增专用 pytest。生产代码不得导入或调用该脚本。website 不再将它生成为 FS-DiLoCo API reference；仍需保留的仓库维护命令必须使用新路径。

`tools/clean_run.py` 不得在 run root 内创建任何输出文件。dry-run JSON 只写入标准输出；manifest、report 或其他文件输出必须使用位于 run root 外部的显式路径。路径判断必须使用规范化后的 run root 与输出路径；输出路径等于 run root 或位于其下时，脚本必须拒绝执行。

Experiment 04 的 `torch_ddp_baselines/` 有独立的 run-path 类型，不在本设计中改动。

### 2.2 当前 runtime cleanup 边界

现有代码已经把正常运行中的文件回收分配给 Learner 和 Syncer：

- Learner 在观察到 global version 前进或进入 terminal 后调用 `cleanup_learner_updates()`；正常运行保留所需的近期 base，terminal 时清理该 Learner namespace 下的 update 文件。
- Syncer 每次 global commit 后调用 `cleanup_global_versions()` 保留两个版本，terminal finalization 后改为只保留当前版本。
- 新 leader 在启动及正常循环中调用 `cleanup_stale_global_epochs()`，回收旧 leader epoch 中未受保护的文件。
- replacement/capacity 路径在确认旧 Learner 已被 fence 且对应进程终止后调用 `cleanup_fenced_learner_updates()`。

正常运行的 retention 契约继续由 `plans/DONE/model-retention-cleanup/spec.md` 和上述 runtime cleanup 路径拥有并验证。`tools/clean_run.py` 不是该主流程正确性的组成部分；其 artifact 识别与保留规则必须服从 DAN 定义的当前布局，但不建立一套平行 retention 契约。本文件只验收该脚本已移出 runtime package、专用 pytest 已删除、生产调用图不依赖它，且脚本不向 run root 写入输出文件。DAN 所要求的 runtime cleanup 行为继续由其既有测试 owner 覆盖；根目录脚本只做静态检查和最小 CLI smoke。

### 2.3 Actor 所有权

- 每个 Learner identity 仅在 `learner_debug_active` 时创建一个 `LearnerMonitor`，并独占自己的 JSONL 和 writer claim；关闭时 monitor 为 `None`。
- 每个取得 leader lease 的 Syncer owner 仅在 `syncer_debug_active` 时创建一个 `SyncerMonitor`，并独占自己的 JSONL 和 writer claim；关闭时 monitor 为 `None`。
- Merge、terminal、capacity 等 service 使用调用方传入的 `SyncerMonitor | None`，不创建 writer；`None` 路径不得调用 monitor clock、logger 或输出 helper。
- Monitor 不跨 actor 写文件。Syncer 只以只读方式访问冻结候选对应的 Learner JSONL。
- active monitor 的标准 logger 使用 `logging.StreamHandler(sys.stdout)`，不创建第二个日志文件。debug inactive 时不构造 monitor logger，也不发出 monitor-originated stdout；runtime 自身的致命异常处理不属于 debug 输出合同。

## 3. 配置合同

```yaml
learner:
  debug_enabled: false

syncer:
  debug_enabled: false

wandb:
  enabled: false
  mode: offline
  entity: null
  tags: []

validation:
  enabled: false
  interval_global_steps: 5
  # 其余现有 validation 配置保持不变。
```

删除顶层 `detail_debug_info`，不保留 alias、兼容读取或双轨输出。

```python
learner_debug_active = config.learner.debug_enabled
syncer_debug_active = config.syncer.debug_enabled
wandb_active = config.syncer.debug_enabled and config.wandb.enabled
validation_active = config.validation.enabled
```

`syncer.debug_enabled=false` 与 `wandb.enabled=true` 或 `validation.enabled=true` 的组合合法。前一种组合不激活 W&B；后一种组合仍独立执行 validation 并写 validation JSON，但不创建 Syncer monitor、Syncer JSONL 或 W&B。Validation 与 Learner/Syncer debug、W&B 均不存在隐式依赖。

## 4. 类结构

```text
ActorMonitor
├── LearnerMonitor
└── SyncerMonitor

Syncer runtime
├── owns SyncerMonitor?
├── owns ValidationRunner?
└── owns WandbReporter? ── used by SyncerMonitor

? 表示只在对应 active 判定为 true 时构造。
```

Syncer runtime 是三个组件的生命周期 owner。它在 fresh leader preparation 后按各自 gate 构造可选组件，把 `WandbReporter | None` 注入 active `SyncerMonitor`，并在同一个 `finally` 中依次关闭已构造的 `WandbReporter`、`ValidationRunner` 和 `SyncerMonitor`。`SyncerMonitor` 可以调用 reporter，但不得构造或关闭 reporter。ValidationRunner 不通过 SyncerMonitor 获得生命周期，也不能因 SyncerMonitor 缺失而跳过。

### 4.1 `ActorMonitor`

位置：`fs_diloco/observability/monitor.py`

`ActorMonitor` 是唯一公共基类，只负责 active debug monitor 稳定共享的机制。它没有 disabled 模式；开关关闭时调用方根本不构造 monitor：

- actor kind、actor ID 和 attempt ID 校验；
- 单写者 claim；
- JSONL serialization、write、flush 和 fsync；
- `timestamp`、`actor_kind`、`actor_id`、`attempt_id`、`event_type` 公共字段；
- 嵌套数值的有限性校验；
- 输出到标准输出的 `logging.Logger`；
- 仅在 debug 开启后调用的 monotonic timer 与 CUDA peak start/read 原语。

`ActorMonitor.event()` 生成的每一行都包含以下公共字段：

| 字段 | JSON 类型 | 合同 |
| --- | --- | --- |
| `timestamp` | number | 有限非负 Unix time 秒；在开始写入该行前取得 |
| `actor_kind` | string | 只能是 `learner` 或 `syncer` |
| `actor_id` | string | 非空，且必须与 writer claim 一致 |
| `attempt_id` | string | 非空，且必须与 writer claim 一致 |
| `event_type` | string | 非空；角色 monitor 决定具体取值 |

调用方不得通过 `fields` 覆盖公共字段。列表保持调用方提供的确定顺序；对象键不承载顺序语义。所有 number 在递归序列化前都必须通过有限性校验。

`monitor.py` 的模块级 runtime import 必须保持 Torch-free 和 W&B-free。若类型标注需要 `torch.device`，只能配合 postponed annotations 放在 `TYPE_CHECKING` 分支；不得在模块加载时 import Torch。CUDA peak helper 只能在 active monitor 构造后延迟 import 并调用 Torch。这样，`request_terminal_close` 等在 Syncer debug 关闭时不会为了可选观测加载 tensor runtime。

基类不得：

- 根据 `actor_kind` 选择 Learner 或 Syncer 行为；
- 定义 Learner/Syncer 专属字段；
- 读取其他 actor 文件；
- import 或调用 W&B；
- 初始化或执行 validation；
- 接收、计算或解释 model parameters、Learner update tensor 或归一化聚合系数。

推荐接口：

```python
class ActorMonitor:
    def event(self, event_type: str, **fields: object) -> dict[str, object] | None: ...
    def warning(self, message: str, **context: object) -> None: ...
    def error(self, message: str, **context: object) -> None: ...
    def close(self) -> None: ...
    def _start_debug_window(self, device: "torch.device | None") -> None: ...
    def _finish_debug_window(self) -> tuple[float, int]: ...
```

`event()` 对 JSON serialization、write、flush 和 fsync 各执行一次，不重试。任一阶段失败时，使用绑定到 `sys.stdout` 的标准 logger 调用 `logger.error(...)`，至少输出 `actor_kind`、`actor_id`、`attempt_id`、`event_type` 和 `error_category`，然后返回 `None`。当前调用不得把该 event 当作成功：不写 fallback JSONL，不进入本进程的成功缓存，也不发送到 W&B。已经提交的 authority 操作不得回滚或重放。Writer claim 冲突表示 actor identity 违反单写者约束，初始化必须失败。

serialization 或字段校验失败发生在写入前，只跳过当前行，健康 writer 仍可处理后续 event。write、flush 或 fsync 的失败结果具有不确定性：文件可能没有新字节、留下不完整行，也可能留下后来可读的完整行。第一次 I/O 失败后必须把该 writer 标记为 unavailable；后续 event 直接返回 `None`，不得继续向边界不明的 JSONL 追加，也不得发送 W&B。实现不通过重试、truncate 或第二份 commit marker 猜测结果。后续恢复扫描必须忽略不完整或 schema 无效的行；若完整行仍可读，它可以作为 best-effort recovery candidate，但只证明扫描时存在完整观测，不证明原始 fsync 调用成功。正式验证一旦记录该 event 的写入失败，就不能仅凭残留行把对应 durability gate 判为 `PASS`。

`close()` 必须幂等。健康 writer 执行最终 flush 和关闭；unavailable writer 只 best-effort 释放资源，不把 close 时可能发生的底层 flush 当作失败 event 的成功重试。关闭失败通过 active monitor 的标准 logger 输出 `ERROR`，不得改变 authority 或向调用方抛出异常。Learner runtime 和 Syncer runtime 都必须在各自的 `finally` 中关闭已经构造的 actor monitor；debug inactive 时没有 close 调用或相关日志。

### 4.2 `LearnerMonitor`

位置：`fs_diloco/observability/learner_monitor.py`

```python
class LearnerMonitor(ActorMonitor):
    def base_adopted(self, *, base_global_version: int) -> None: ...
    def state_changed(self, state: str) -> None: ...
    def record_snapshot_last_step_loss(self, loss: torch.Tensor) -> None: ...
    def cycle_discarded(self) -> None: ...
    def local_update_published(
        self,
        *,
        base_global_version: int,
        update_relative_path: str,
        steps_since_base_at_snapshot: int,
        tokens_since_base_at_snapshot: int,
        resume_cursor: int,
        completed_local_optimizer_steps: int,
    ) -> dict[str, object] | None: ...
```

`LearnerMonitor` 只在 `learner_debug_active` 时存在。它的 event 全部属于 Learner debug 输出；关闭时 Learner 不保留 loss、timer、CUDA peak 或 key-event 状态，也不调用 monitor API。

`base_adopted()` 重置 cycle monotonic timer 和 CUDA peak。`cycle_discarded()` 清除未发布的 loss snapshot 和 debug window，不另写一行；active monitor 的 global replace/adoption event 记录丢弃原因。`local_update_published()` 必须在 contribution SQLite publication commit 成功后立即完成 debug window，再调用 `event()`；因此 elapsed time 不包含 JSONL serialization、write、flush 或 fsync。`state_changed()` 只写实际发生的状态变化，不维护嵌套 key-event buffer。

### 4.3 `SyncerMonitor`

位置：`fs_diloco/observability/syncer_monitor.py`

```python
class SyncerMonitor(ActorMonitor):
    def global_model_committed(
        self,
        *,
        global_model: GlobalModel,
        candidates: tuple[SyncerContribution, ...],
        outer_relative_path: str,
        merge_duration_seconds: float,
        validation_record: ValidationRecord | None,
    ) -> dict[str, object] | None: ...
    def finalized(self, control: SyncerControlObservation) -> dict[str, object] | None: ...
```

`SyncerMonitor` 只在 `syncer_debug_active` 时存在。Syncer runtime 只在 `wandb_active` 时构造 `WandbReporter`，只在独立的 `validation_active` 时构造 `ValidationRunner`。后两个组件都不进入 `ActorMonitor` 基类；ValidationRunner 的构造和执行不得以 SyncerMonitor 是否存在为条件。

`candidates` 只提供 selected Learner identity、base version、snapshot step/token 和 update path。`SyncerMonitor` 不调用 `normalized_update_weights()`，不接收 merge 已使用的归一化聚合系数，也不把聚合系数写入 canonical event。Syncer debug 关闭时，不构造 monitor、不启动或读取 merge timer，也不组装 monitor 参数。因为 `SyncerMonitor` 只在 `syncer_debug_active` 时存在，`merge_duration_seconds` 固定为 `float`，不是可选参数：每次调用都必须传入有限非负值，不得以 `None` 表示缺失 merge timing。

### 4.4 为什么使用继承

Learner 与 Syncer 确实共享 actor identity、单写者 JSONL、公共行字段、标准 logger、有限性校验、周期时钟和 CUDA peak 原语，因此一层继承可以消除真实重复。

继承只复用机制，不复用领域状态机。禁止再引入 `actor_kind == ...` 分支或让 `ActorMonitor` 代理 validation/W&B。若后续共享内容只剩 writer，优先把 writer 改为组合对象，不继续加深继承层级。

### 4.5 参数、update 与聚合系数

本文档固定使用以下术语：

- **model parameters**：global model 的参数张量，记为 `theta`，保存在 global safetensors artifact 中；
- **Learner update**：Learner 相对 base global 发布的参数更新向量；
- **归一化聚合系数**：Syncer 对多个 Learner update 做加权平均时使用的标量系数，总和为 `1`。

归一化聚合系数不是 model parameters。Monitor JSONL 不嵌入 model parameters、outer state 或 Learner update tensor。`weight_relative_path`、`outer_relative_path` 和 `update_relative_path` 分别定位这些 artifact。

## 5. Canonical actor events

三个合并事件的名称固定为 `learner_cycle`、`syncer_cycle` 和 `syncer_finalized`，并且只在对应 actor debug active 时存在。每个事件既定位已经提交的 operational fact，也承载该次 debug 测量；debug inactive 时不得为了保存 operational 子集而写一条缩水 event。缺少某个 active debug 来源不能改变 event type，也不能产生第二条 incomplete event。

### 5.1 Learner publication

`learner_debug_active` 时，同一次 contribution publication 只调用一次 `event("learner_cycle", ...)`。记录成功时产生一条完整 canonical row；第 4.1 节所述 serialization、字段或 I/O 失败可以使有效行数为零，但不得触发第二次写入尝试。它替代当前重复的 `local_update_published` telemetry 和 `learner_cycle` debug row。Learner debug 关闭时两者都不写。

除第 4.1 节的公共字段外，`learner_cycle` 始终包含：

| 字段 | JSON 类型 | 合同 |
| --- | --- | --- |
| `base_global_version` | integer | 非负；该 update 使用的 base global version |
| `update_relative_path` | string | 非空 canonical run-relative path；必须等于已提交 contribution 的 payload path |
| `steps_since_base_at_snapshot` | integer | 正数；必须等于已提交 contribution 的 snapshot step count |
| `tokens_since_base_at_snapshot` | integer | 正数；必须等于已提交 contribution 的 snapshot token count |
| `resume_cursor` | integer | 非负；publication transaction 提交后的 durable cursor |
| `completed_local_optimizer_steps` | integer | 非负；publication transaction 提交后的 durable 累计 optimizer step count |

每条 `learner_cycle` 还必须包含：

| 字段 | JSON 类型 | 合同 |
| --- | --- | --- |
| `train/snapshot_last_step_loss` | number | 有限非负；基础 inner cycle 最后一个 optimizer step 的 micro-batch mean loss |
| `learner/cycle_elapsed_seconds` | number | 有限非负 monotonic elapsed time |
| `learner/cycle_peak_gpu_memory_allocated_bytes` | integer | 非负 CUDA peak allocated bytes |

Learner debug 关闭时不产生 `learner_cycle` 或其他 Learner monitor 行。`learner_cycle` 不包含嵌套的 `key_events` 字段，也不产生用于保存残余 key events 的 `learner_lifecycle`。

Loss 固定为基础 inner cycle 最后一个 optimizer step 的 micro-batch mean loss。

Cycle elapsed 的起点是当前 base 成功装入或采用后，终点是 contribution SQLite publication commit 成功后立即取得的 monotonic timestamp。它包含 local training、quorum 等待、authority 查询、update 文件 publication 和 SQLite commit，但不包含 `learner_cycle` JSONL 写入本身。Global replacement 或 cycle discard 后重新建立起点。

### 5.2 Syncer global commit

`syncer_debug_active` 时，同一次 global commit 只调用一次 `event("syncer_cycle", ...)`。记录成功时产生一条完整 canonical row；第 4.1 节所述失败可以使有效行数为零，但不得触发第二次写入尝试。它替代当前重复的 `normal_global_committed` telemetry 与 Syncer debug row。Syncer debug 关闭时两者都不写。

除第 4.1 节的公共字段外，`syncer_cycle` 始终包含：

| 字段 | JSON 类型 | 合同 |
| --- | --- | --- |
| `base_global_version` | integer | 非负；本次 merge 的冻结 base |
| `global/step` | integer | 正数；已提交的 target global version，必须等于 `base_global_version + 1` |
| `selected_learner_ids` | array of string | 非空、无重复、按 `learner_id` 升序；必须与冻结候选完全一致 |
| `weight_relative_path` | string | 非空 canonical run-relative path；指向已提交 global model parameters |
| `outer_relative_path` | string | 非空 canonical run-relative path；指向同版本 outer-optimizer state |

`syncer_cycle` 不包含归一化聚合系数，也不包含任何 model parameter、outer-state 或 Learner update 的 tensor 值。

每条 `syncer_cycle` 还必须包含：

| 字段 | JSON 类型 | 合同 |
| --- | --- | --- |
| `merge/learner_count` | integer | 正数；必须等于 `selected_learner_ids` 的长度 |
| `merge/token_count` | integer | 正数；冻结候选 snapshot token count 的总和 |
| `merge/local_optimizer_steps` | integer | 正数；冻结候选 snapshot step count 的总和 |
| `merge/duration_seconds` | number | 有限非负；冻结候选开始 merge 到 global commit 成功的 monotonic elapsed time |
| `syncer/cycle_elapsed_seconds` | number | 有限非负；本次 cycle debug window 的 monotonic elapsed time |
| `syncer/cycle_peak_gpu_memory_allocated_bytes` | integer | 非负；与该 Syncer cycle 相同边界内的 CUDA peak allocated bytes |

第 6 节定义 Learner debug 聚合字段。第 7 节的 standalone validation JSON 是 validation 的本地事实来源；本次 global version 到期且结果文件成功发布时，`syncer_cycle` 可以复制该 record 的 `validation/*` 投影和 `validation/result_relative_path`。静态 learning-rate 配置不重复写入 `syncer_cycle`；`config.yaml` 和 W&B config 是这些值的来源。

首个 Syncer cycle 的 debug window 在 fresh leader preparation 以及 `ValidationRunner`、`WandbReporter` 的按需构造全部结束后、进入 normal loop 前开始。已经到达目标版本而只执行 terminal recovery 的新 leader 不启动 cycle window。后续 window 在上一条 `syncer_cycle` 完成本地写入尝试后立即开始；写入成功与否不改变该边界。Window 在本次 global commit 后完成 validation 和 Learner debug 收集时结束，不包含本次 `syncer_cycle` 的 JSONL serialization、write、flush 或 fsync。

每个 window 开始时，`SyncerMonitor` 取得 monotonic 起点，并在 CUDA device 上调用一次 `torch.cuda.reset_peak_memory_stats(device)`。该调用只重置 PyTorch 的 peak-memory 计数器，不释放 tensor、不清空 allocator cache、不重置 device 或 model。Window 结束时先读取 `torch.cuda.max_memory_allocated(device)`，再尝试写入当前 `syncer_cycle`；当前写入完成后才开始下一 window 并再次 reset。JSONL 写入失败后仍开始下一 window，不重试失败行。`syncer.debug_enabled=false` 时不得调用 monotonic clock、CUDA peak read 或 reset；terminal recovery 不启动 window，也不调用这些原语。

Syncer debug 关闭时不产生 `syncer_cycle`，也不打开 Learner JSONL、组装上述字段或发送 W&B。独立启用的 validation 仍按第 7 节运行和写 JSON；其存在不能触发 Syncer event。

### 5.3 Terminal finalization

Syncer debug active 时，同一次 terminal finalization 只调用一次 `event("syncer_finalized", ...)`。记录成功时产生一条完整 canonical row；第 4.1 节所述失败可以使有效行数为零，但不得触发第二次写入尝试。它替代当前 `terminal_finalized` 与 `syncer_finalized` 两行。该行是 Syncer debug 的「最后的报告 JSON」，仍位于 Syncer JSONL，不新增 `report.json`。Syncer debug 关闭时不写 terminal monitor 行；正式训练状态与时间仍由 finalized authority 提供。

除第 4.1 节的公共字段外，`syncer_finalized` 始终包含：

| 字段 | JSON 类型 | 合同 |
| --- | --- | --- |
| `global/step` | integer | 正数；必须等于配置的 terminal target 和 authority current global version |
| `weight_relative_path` | string | 非空；直接复制 authority current global path |
| `finalized_at` | number | 有限非负 Unix time 秒；直接复制 finalized `run_state` |
| `training_time_seconds` | number | 有限非负；直接复制 finalized `run_state` |
| `target_cycle_status` | string | 只能是 `complete`、`missing` 或 `ambiguous` |

`SyncerMonitor` 优先使用本进程成功写入并缓存的目标 `syncer_cycle`；缓存命中时写 `target_cycle_status=complete`，并以该缓存行为唯一复制来源。缓存不存在时，沿用恢复规则扫描所有非符号链接的 `diagnostics/syncer/*.jsonl`，并忽略无法解析、schema 不完整或不匹配的行。候选行必须满足当前 resolved `config.yaml` 对第 4.1、5.2、6、7 节字段的要求，且 `actor_kind=syncer`、`event_type=syncer_cycle`、`global/step` 等于目标版本、`weight_relative_path` 等于 authority current global path。扫描命中的 `complete` 表示当前存在唯一、完整且 schema 有效的目标观测；它不追溯证明产生该行的 fsync 曾返回成功，formal evidence 仍须结合已记录的 writer failure 判断有效性。

恢复扫描得到的有效匹配恰好为一行时，写 `target_cycle_status=complete`，并以该行为唯一复制来源；匹配数为零时写 `missing`，大于一时写 `ambiguous`。后两种情况必须向标准输出写 warning，且不得从 Learner JSONL 或其他状态重新计算终态调试字段。`missing` 和 `ambiguous` 不能阻止或回滚 authority finalization。

`target_cycle_status=complete` 时，`syncer_finalized` 从唯一目标 `syncer_cycle` 复制以下已有字段，不重新计算：

- `train/mean_snapshot_last_step_loss`，仅当目标行存在该字段；
- 全部 `learner_debug/*` 字段；
- `validation/status` 与 `validation/result_relative_path`，以及该目标行实际包含的 validation 结果字段：`status=succeeded` 时是 `validation/loss` 和 `validation/ppl`，`status=failed` 时是 `validation/error_category`；不复制 `validation/*` workload counts 与 `validation/duration_seconds`。

`validation_active` 时，目标版本 `K` 的 validation 必然到期（第 7 节的 cadence 固定包含 `global_version == K`），因此 `target_cycle_status=complete` 的 `syncer_finalized` 必须带 `validation/status`。唯一例外是第 7.2 节的结果 publication 失败使该周期没有可用 `ValidationRecord`：此时目标 `syncer_cycle` 本身就没有 `validation/*` 投影，终态行同样省略，而该缺失本身即表示这一版本的 validation evidence 失败，不得由终态行从 standalone JSON 补造。

`syncer_finalized` 不复制 merge timing、Syncer timing、CUDA peak、静态 learning rate 或 validation workload counts。目标 `syncer_cycle` 保留这些逐周期诊断。

`target_cycle_status` 为 `missing` 或 `ambiguous` 时，`syncer_finalized` 仍写入 authority 提供的 `global/step`、`weight_relative_path`、`finalized_at` 和 `training_time_seconds`，但省略所有来源于目标 `syncer_cycle` 的字段。Authority finalization 仍然有效；依赖目标 `syncer_cycle` 的正式 loss 或 W&B 调试证据无效。Validation 是否有效必须独立检查第 7 节的 target JSON，不能因 Syncer debug 行缺失而自动判为缺失，也不能用该独立 JSON 反向补造缺失的 Syncer debug row。

W&B warning 不进入 `syncer_finalized`。

### 5.4 其他状态与动作 debug events

以下没有对应 cycle row 的状态与动作事件，只在所属 actor debug active 时由其 monitor 写入同一 JSONL：

- Learner declaration、global replace/adoption、prediction、terminal acknowledgement、cleanup 和错误；
- Syncer leadership、grace start、candidate freeze、cleanup、capacity action、recovery、terminal phase change 和错误。

这些 debug events 只记录业务边界、状态变化或实际动作；相应 debug 关闭时完全省略。实现必须执行以下收敛：

- 删除 `local_update_published`、`normal_global_committed` 和 `terminal_finalized`，由三个 canonical event 分别承接；
- 删除 `syncer_cycle_incomplete`；Learner debug 不完整时仍写 `syncer_cycle`，并使用第 6 节的状态字段；
- 删除 `grace_scan_0_7`、`grace_scan_1_0` 和 `grace_extension_scan`；`candidates_frozen` 记录最终 selected/excluded IDs、最终计数和 collection end reason；
- `pre_quorum_scan` 只在进入等待或 declaration/published count 改变时写入，不为未变化的轮询重复 fsync；
- terminal progress 只在 phase 或 action 改变时写入；
- 删除 `normal_horizon_committed`；目标版本的 `syncer_cycle` 已表达最终 normal commit；保留 takeover 路径使用的 `normal_horizon_already_committed`；
- 删除 `wandb_initialized`、`wandb_history_logged`、`wandb_summary_updated` 和 `wandb_finished` 等成功镜像事件。W&B failure 按第 8 节写标准输出 warning。

## 6. Learner 调试聚合

只有 `learner.debug_enabled && syncer.debug_enabled` 时，Syncer 才读取 Learner JSONL。

- 只读取冻结候选。
- 同时精确匹配 `candidate.learner_id == row.actor_id`、`base_global_version`、`update_relative_path`、`steps_since_base_at_snapshot` 和 `tokens_since_base_at_snapshot`。同 actor/base 的另一条完整行也不能替代当前冻结 contribution。
- 不 sleep、不重试。
- 忽略损坏或不匹配的行。
- `learner_debug/expected_count` 是 `selected_learner_ids` 的长度。
- `learner_debug/source_ids` 是成功匹配的 selected Learner IDs；`learner_debug/missing_ids` 是其有序补集。两个数组都保持 `selected_learner_ids` 的升序。
- `learner_debug/source_count` 是 `learner_debug/source_ids` 的长度。
- 全部匹配时写 `learner_debug/status=complete`；部分匹配时写 `partial`；全部缺失时写 `missing`。
- `complete` 和 `partial` 对实际有效来源的 `train/snapshot_last_step_loss` 做不加权算术平均，并写 `train/mean_snapshot_last_step_loss`。该平均值不使用 merge 的归一化聚合系数。
- `missing` 省略 `train/mean_snapshot_last_step_loss`。
- `partial` 和 `missing` 调用 `logger.warning(...)`，但继续写本地 `syncer_cycle` 和按需写 W&B。

`learner_debug/status` 是 string。`learner_debug/expected_count` 和 `learner_debug/source_count` 是非负 integer；前者必须为正数，后者不得大于前者。`learner_debug/source_ids` 和 `learner_debug/missing_ids` 都是无重复的 string array，二者无交集，二者的并集必须等于 `selected_learner_ids`。`train/mean_snapshot_last_step_loss` 是有限非负 number。

Learner 调试关闭而 Syncer 调试开启时，不打开 Learner JSONL。`syncer_cycle` 只写 `learner_debug/status=disabled`，不写其他 `learner_debug/*` 或 `train/mean_snapshot_last_step_loss`。Syncer 调试关闭时，不写任何 Learner debug 状态或聚合字段。

Syncer 不聚合 Learner cycle elapsed 或 CUDA peak。每个 Learner 的原始值留在其 `learner_cycle`，需要分布、最大值或离群值时由离线分析读取，避免用算术平均掩盖 straggler 或 peak-memory 风险。

## 7. Validation

位置：`fs_diloco/runtime/validation.py`

Validation 在 Syncer 进程中执行，因为它评估已提交的 global model，但其启用条件、计算、JSON 输出和资源生命周期都不属于 actor monitor。`validation_active=config.validation.enabled`；Learner debug、Syncer debug 和 W&B 的任何组合都不能关闭、开启或替代它。

### 7.1 结果类型与计算合同

Validation 使用一个受约束的只读结果类型，不在组件之间传递无约束的计算结果：

```python
@dataclass(frozen=True)
class ValidationResult:
    status: Literal["succeeded", "failed"]
    dataset_size: int
    configured_max_examples: int
    selected_examples: int
    batch_count: int
    target_token_count: int
    duration_seconds: float
    loss: float | None = None
    ppl: float | None = None
    error_category: str | None = None


@dataclass(frozen=True)
class ValidationRecord:
    global_version: int
    weight_relative_path: str
    result_relative_path: str
    syncer_owner_id: str
    leader_epoch: int
    timestamp: float
    result: ValidationResult
```

`ValidationResult` 的构造必须校验字段组合。`status=succeeded` 时，`loss` 和 `ppl` 必须存在，`error_category` 必须为 `None`，四个 workload count 必须为正数；`ppl` 必须由同一有限非负 `loss` 的 `exp(loss)` 得到。`status=failed` 时，`error_category` 必须是非空 string，`loss` 和 `ppl` 必须为 `None`，已经取得的 count 可以为零。`dataset_size` 与 `configured_max_examples` 始终为正整数，其他 count 是非负整数；`selected_examples <= min(dataset_size, configured_max_examples)`。`duration_seconds` 和成功的 `loss` 是有限非负 number，成功的 `ppl` 是有限正数。结果不包含 model parameters、原始异常文本或 global version；版本和 artifact identity 由持久化 envelope 持有。

```python
class ValidationRunner:
    def __init__(
        self,
        *,
        runtime_run: RuntimeRun,
        model: torch.nn.Module,
        param_index: dict[str, object],
        device: torch.device,
    ) -> None: ...

    def is_due(self, *, global_version: int) -> bool: ...

    def run_and_publish(
        self,
        *,
        global_model: GlobalModel,
        global_parameters: torch.Tensor,
        syncer_owner_id: str,
        leader_epoch: int,
    ) -> ValidationRecord | None: ...

    def close(self) -> None: ...
```

`ValidationRunner` 构造时打开并独占 validation reader，并要求 CUDA device、retained model、parameter index、非空 validation artifact 和预先准备的 `diagnostics/validation/` 都可用。构造失败发生在 normal merge loop 之前，必须使本次 Syncer startup 失败，不能静默禁用 validation。`run_and_publish()` 只在 `is_due()` 为 true 且调用者确实提交了该 `global_model` 后调用；reader、参数装载、CUDA synchronize、forward 或 device-to-host 转换失败时，构造 `status=failed` 的结果并继续尝试持久化，不回滚已经提交的 global model。调用顺序、global identity 或输入合同错误仍然抛出异常，不伪装成 validation workload 失败。

`close()` 必须幂等，只关闭 reader 并释放组件持有的 model、parameter index 和 device 引用；不得调用 `torch.cuda.empty_cache()`。关闭失败向标准输出写 warning，不修改 authority。Syncer runtime 在 `finally` 中调用 `close()`。

`validation_active` 必须同时控制：

- config resolution 中 validation 默认值和 artifact path 的推导；
- `initialize_run()` 中 validation artifact 的准备与验证；
- `prepare_fresh_leader()` 中 validation model 的保留；
- `diagnostics/validation/` 的准备；
- reader、参数装载、CUDA synchronize、forward、设备到主机转换、结果 JSON publication 和关闭。

执行顺序是：global commit 成功；Syncer runtime 使用刚提交的 `global_model.version` 调用 `ValidationRunner.is_due()`；到期时调用 `run_and_publish()`；若 Syncer debug active，把成功发布或按第 7.2 节恢复的 record 传给 `SyncerMonitor.global_model_committed()`；写本地 `syncer_cycle`；最后按需写 W&B。Syncer debug inactive 时仍完整执行前半段，但不构造 monitor 参数、不写 Syncer JSONL、不发送 W&B。

沿用当前 cadence。设 `K=config.sync.stop_after_outer_steps`，到期条件固定为：

```python
validation_active and (
    global_version % config.validation.interval_global_steps == 0
    or global_version == K
)
```

`global_version` 必须是刚提交成功的 global version。即使 `K` 不能被 interval 整除，final target 也必须执行 validation；两个条件同时成立时只执行一次。`validation_active=false` 时不构造 runner、不计算 cadence、不创建 validation 目录或 JSON，也不向 active Syncer event 投影 `validation/*` 字段。

只有实际提交该 global version 的 Syncer 执行对应 validation。接管者不得补做在其启动前已经提交但缺少结果的版本；缺失结果是该次运行的 evidence failure，不能通过后来选择性重算掩盖。目标版本 `K` 的 validation 也遵守同一规则；缺失或失败不回滚 global commit 或 authority finalization，但要求 validation gate 的场景不得判为 `PASS`。

### 7.2 独立 validation JSON

每次 due validation 尝试结束后，先把一个完整 JSON object create-only 发布到：

```text
diagnostics/validation/g{global_version}.json
```

文件使用 UTF-8 JSON、固定 schema、临时文件加原子 create-only publication，并同步文件及 `diagnostics/validation/` 目录。父目录由 initializer 在 validation active 时准备；runner 不递归创建。记录至少包含：

| 字段 | 合同 |
| --- | --- |
| `schema_version` | 固定为 `1` |
| `run_id` | 等于 resolved run ID |
| `global_version` | 等于刚提交的 global version |
| `weight_relative_path` | 等于该次已提交的 global weight path |
| `syncer_owner_id`、`leader_epoch` | 产生该次 validation 的 Syncer provenance |
| `timestamp` | 结果 publication 前采样的有限非负 Unix time |
| `status`、workload counts、`duration_seconds`、成功指标或失败分类 | 与第 7.1 节 `ValidationResult` 完全一致 |

同一 global version 只有这一条规范本地 validation 记录，不写 `summary.json`，也不把 Syncer actor JSONL 作为 validation 存在性的唯一证明。目标文件已存在时不得覆盖：若这是 publication 响应不确定后的恢复，读取并严格验证 run ID、global identity 和完整 schema，匹配则复用；缺失、损坏或 identity 不匹配时报告稳定错误，不重跑 validation、不写第二个成功记录。文件 publication 失败不回滚或重放 global commit；向 validation 自己的 active logger 输出错误，返回 `None`，相应 validation evidence 失败。

Validation 记录的业务字段使用以下存在条件：

| 条件 | 字段 |
| --- | --- |
| 始终 | `status`、`dataset_size`、`configured_max_examples`、`selected_examples`、`batch_count`、`target_token_count`、`duration_seconds` |
| `status=succeeded` | `loss`、`ppl` |
| `status=failed` | `error_category` |

Validation 失败时不写 loss 或 PPL。Validation 未到 cadence 时不运行、不创建对应文件。`validation/configured_max_examples` 不必重复进入逐周期 Syncer event 或 W&B config，因为完整值已在 standalone result 和 resolved `config.yaml` 中。

Syncer debug active 且本次 record 可用时，`SyncerMonitor` 写 `validation/result_relative_path`，并投影 `status`、`dataset_size`、`selected_examples`、`batch_count`、`target_token_count`、`duration_seconds` 及状态对应的 `loss`/`ppl` 或 `error_category`，字段名统一增加 `validation/` 前缀。它不投影 `configured_max_examples`、provenance 或 envelope identity，也不重新计算或改变值。Standalone JSON 是本地 validation 结果的唯一完整来源；actor row 和 W&B 是可选投影。`SyncerMonitor` 只接收已经验证的 immutable `ValidationRecord`，不运行 validation；对该类型的标注必须使用 postponed annotation 与 `TYPE_CHECKING`，不得使 terminal-close 控制路径在运行时加载 validation 或 tensor runtime。

## 8. W&B 与标准输出 warning

位置：`fs_diloco/observability/wandb_reporter.py`

`WandbReporter` 只在 `wandb_active=true` 时构造，并在方法内部延迟 `import wandb`。关闭时不得探测模块、创建 `<run-root>/wandb/` 或调用 SDK。

```python
class WandbReporter:
    @classmethod
    def try_open(
        cls,
        *,
        runtime_run: RuntimeRun,
        created_at: float,
        logger: logging.Logger,
    ) -> WandbReporter | None: ...

    def log_cycle(self, row: Mapping[str, object]) -> None: ...
    def update_terminal(self, row: Mapping[str, object]) -> None: ...
    def close(self) -> None: ...
```

Syncer runtime 只在 `wandb_active=true` 时调用 `try_open()`，并把返回值注入 `SyncerMonitor`。初始化失败时，`try_open()` 输出 warning 并返回 `None`；后续运行不重试初始化，也不降级 transport mode。`log_cycle()`、`update_terminal()` 和 `close()` 都是 best-effort、不得向调用方抛出 SDK 异常；`close()` 必须幂等，并且对成功打开的 run 至多调用一次 `run.finish()`。

保留 `offline` 与 `online`，默认 `offline`。Online 调用 `wandb.init(..., mode="online", force=True)`，凭据或网络失败不得改为 offline。

W&B identity、resume 和目录约束沿用当前设计，并固定为以下参数：

- `project` 由 `model.name_or_path`、`data.dataset_name`、可选的 `data.dataset_config_name`，以及 `run_state.created_at` 的 UTC `YYYYMM` 推导；各 identity component 转为小写 slug，连续的不属于 ASCII 小写字母或数字的字符折叠为单个 `-`；
- `name` 由 `run.name`、`inner_optimizer.name`、`run.run_id` 和 `run_state.created_at` 的 UTC `YYMMDDHHMM` 按顺序组成；
- `id=config.run.run_id`，`resume="allow"`；
- `mode=config.wandb.mode`，并传递现有 `entity`、`tags` 和 resolved config mapping；
- `dir=<run-root>`；初始化后必须确认 SDK 返回的 effective run directory 位于解析后的 `<run-root>/wandb/` 内。目录越界视为初始化失败，先 best-effort `finish()` 已创建的 run，再输出 warning 并返回 `None`。

本地 `syncer_cycle` 成功写入后，才把同一个 mapping 交给 W&B history。本地写入失败时不发送该行。

W&B 使用 `global/step` 作为 history step。静态 optimizer learning rate 和其他运行配置只进入 W&B config，不重复放入每个 history row。

W&B init、history、summary 或 finish 失败时：

- 不终止 Syncer；
- 不修改 authority；
- 不为 W&B 阶段额外写 actor event，也不删除或修改已经成功写入的 `syncer_cycle` 或 `syncer_finalized`；
- 使用 Syncer 的标准 logger 调用 `logger.warning(...)` 输出到标准输出；
- warning 包含失败阶段和异常类别，不输出凭据或其他敏感值。

W&B 成功阶段不写 actor JSONL 镜像事件。这里的 mapping 是 Python dictionary，也就是一条 JSON object。`syncer_finalized` 本地写入成功后，`update_terminal()` 必须把该成功行的完整键集合和值原样交给 `run.summary.update(...)`，包括第 4.1 节的公共字段、第 5.3 节始终存在的 terminal 字段，以及该行实际包含的目标 cycle 复制字段。不得过滤或重命名字段、增加 `final/` 前缀、改为嵌套对象、重新计算值或生成 `summary.json`。

`target_cycle_status=missing` 或 `ambiguous` 时，本地 final 行省略的调试字段不得出现在本次 `summary.update(...)` payload 中，reporter 不得补算。`syncer_finalized` 本地写入失败时不调用 `update_terminal()`。因为 `resume="allow"` 且 W&B 可以维护其他 summary key，exact mapping 只要求本次 update payload 与成功落盘的 `syncer_finalized` 行逐键相同，不要求整个远端 `run.summary` 只包含这些键。正式消费者必须先检查 `target_cycle_status`，不能把既有或 SDK 管理的其他 summary 值当作本次终态调试证据。

Python logging 使用 `logger.warning(...)`，不使用已经弃用的 `logger.warn(...)` 别名。

本合同针对仓库固定的 `wandb==0.28.0`，核对日期为 2026-09-03。升级该依赖时必须重新核对 init、resume 和本地目录行为；不得把未经验证的新版本语义当作本合同已经覆盖。

W&B 官方行为依据：

- [`wandb.init()` mode、force 和异常](https://docs.wandb.ai/models/ref/python/functions/init)
- [使用显式 run ID 与 `resume="allow"` 恢复 run](https://docs.wandb.ai/models/runs/resuming)
- [offline 模式仍会写本地数据](https://docs.wandb.ai/support/models/articles/what-is-the-difference-between-wandbinit)

## 9. 写入与副作用边界

各 debug 开关同时控制对应 monitor 的构造、采集、actor JSONL 和 monitor-originated logger。Validation 独立控制自己的计算和 JSON；W&B 只在 Syncer debug 与 W&B 两个开关都开启时生效。

| 功能关闭 | 仍允许 | 必须禁止 |
| --- | --- | --- |
| Learner debug | Learner 协议与训练本身 | LearnerMonitor 构造、Learner diagnostics 目录/claim/JSONL/logger、loss retain/stack/host conversion、debug clock/CUDA peak、key-event buffer、flush/fsync |
| Syncer debug | Syncer 协议本身，以及独立启用的 validation JSON | SyncerMonitor 构造、Syncer diagnostics 目录/claim/JSONL/logger、merge debug 字段、Learner JSONL 读取、debug clock/CUDA peak、W&B import/目录/SDK/网络、flush/fsync |
| W&B | Syncer debug active 时的本地 Syncer JSONL，以及独立 validation JSON | W&B import、目录、SDK、网络 |
| Validation | 按各自开关启用的 Learner/Syncer debug 与 W&B | validation artifact 推导/准备、validation 目录/JSON/logger、model retention、reader、forward、CUDA sync、host conversion、flush/fsync |

Active actor 的 canonical event 使用 `ActorMonitor.event()` 的单次 write、flush 和 fsync，不为相同语义增加第二次 actor write。Validation JSON 使用第 7.2 节独立的一次 create-only publication；它不是 actor event 的重复替代物。

Active debug event 只在业务边界、状态变化、实际 cleanup/capacity action 或错误发生时写入。未变化的轮询不得重复写行。Monitor 不把 tensor 转成 JSON，也不为记录事件重新计算归一化聚合系数。静态配置值不进入逐周期 event。四类开关全部关闭时，run 初始化和 runtime 均不得创建 `diagnostics/` 或 `wandb/`，也不得执行任何 monitor、validation 或 W&B I/O。

## 10. 失败边界

| 失败 | 行为 |
| --- | --- |
| Writer claim 冲突 | Actor 初始化失败；不允许两个 writer 共用 identity |
| Actor JSONL 行 serialization 或字段校验失败 | 标准输出 `logger.error(...)` 并返回 `None`；跳过当前行，writer 可继续处理后续 event |
| Actor JSONL 行 write、flush 或 fsync 失败 | 标准输出 `logger.error(...)` 并返回 `None`；writer 进入 unavailable，不再追加；不重试、不写 fallback、不缓存或发送到 W&B；不回滚 authority；残留完整行仅按恢复扫描规则解释 |
| Learner 聚合部分缺失 | 写 `learner_debug/status=partial` 和来源集合；对有效 loss 取算术平均；标准输出 warning；继续本地 Syncer 行与 W&B |
| Learner 聚合全部缺失 | 写 `learner_debug/status=missing` 和空来源集合；省略 loss 平均值；标准输出 warning；继续本地 Syncer 行与 W&B |
| 目标 `syncer_cycle` 缺失或不唯一 | `syncer_finalized` 分别写 `target_cycle_status=missing` 或 `ambiguous`，不复制或重算目标 debug 字段；标准输出 warning；不影响 authority finalization，但依赖目标 cycle 的正式调试证据无效，要求相应调试 gate 的场景不得判定为 `PASS` |
| Validation workload 失败 | 独立 JSON 写 `status=failed` 和失败字段；不写 loss 或 PPL；Syncer debug active 时可投影到同周期行；不回滚 global commit |
| Validation JSON publication 失败或既有文件无效 | validation logger 输出 error，返回 `None`；不覆盖、不另写成功记录、不回滚或重放 global commit；该版本 validation evidence 无效 |
| W&B 任一阶段失败 | 标准输出 warning；继续 Syncer；不修改本地 canonical event 或 authority；禁止 online 降级 |

Monitor 输出不是 authority，不能改变 candidate freeze、merge 结果、global version、terminal 状态或权威操作重试决策。

## 11. 验收需求

| ID | 必须满足的行为 |
| --- | --- |
| `MON-001` | 项目直接管理的 FS-DiLoCo 非权威观测文件只位于按需创建的 `diagnostics/{learner,syncer,validation}/`；W&B SDK 本地文件只允许位于按需创建的 `<run-root>/wandb/`。删除 runtime `metrics/` 与无 writer 的 `logs/` 路径，不保留兼容双写。所有相关开关关闭时不创建 `diagnostics/` 或 `wandb/`。 |
| `MON-002` | Active actor identity 只有一个所属 monitor 和 writer claim；debug inactive 时 monitor 为 `None`。Runtime 是组件生命周期 owner，service 只使用注入的可选实例，不创建 writer。 |
| `MON-003` | 配置面只使用 `learner.debug_enabled`、`syncer.debug_enabled`、`wandb.enabled` 和 `validation.enabled`；Validation 只由自身开关控制，W&B 以 Syncer debug 为前置。删除 `detail_debug_info`，不保留 alias。 |
| `MON-004` | 每个功能 inactive 时，必须禁止第 9 节归属于该功能的组件构造、采集、资源保留、依赖加载、目录/文件、logger、I/O 和外部报告副作用；不得因其他功能 active 而触发被禁功能的专属工作。 |
| `MON-005` | `ActorMonitor` 只复用 actor 共有机制；模块级 runtime import 保持 Torch-free、W&B-free，不包含角色分派、validation 或 W&B 生命周期。 |
| `MON-006` | Learner debug active 时，每次已提交 contribution 只发起一次符合第 5.1 节字段与时间边界的 `learner_cycle` 写入；成功时恰有一条有效行，失败语义遵循第 4.1 节且不重试。Inactive 时不产生任何 Learner monitor 行或相关 I/O。 |
| `MON-007` | Syncer debug active 时，每次已提交 global model 只发起一次符合第 5.2 节字段、cycle window 和 CUDA peak 顺序的 `syncer_cycle` 写入；成功时恰有一条有效行，失败语义遵循第 4.1 节且不重试。Inactive 时不产生 Syncer monitor 行，不产生重复/incomplete event。 |
| `MON-008` | Learner debug 聚合只读取冻结候选，并同时精确匹配 identity、base、update path、snapshot steps 和 snapshot tokens；`complete`、`partial`、`missing`、`disabled` 的字段与平均规则必须符合第 6 节。 |
| `MON-009` | Syncer debug active 时，同一次 authority terminal finalization 只发起一次 `syncer_finalized` 写入；成功时恰有一条有效行，失败语义遵循第 4.1 节且不重试。目标 cycle 的缓存/恢复、三种 status、复制字段和缺失证据语义符合第 5.3 节。Inactive 时不产生 terminal monitor 行。 |
| `MON-010` | `ValidationRunner` 只由 `validation.enabled` 控制，与两个 debug 开关及 W&B 独立；cadence、结果类型、create-only per-version JSON、失败字段、final target 和无 backfill 规则符合第 7 节。 |
| `MON-011` | `WandbReporter` 只在 `wandb_active` 时延迟加载；online 不降级、identity/resume/directory 参数固定，本地成功行才发送，terminal summary update 与该行逐键相同。 |
| `MON-012` | Actor JSONL serialization 或字段校验失败只跳过当前行；write、flush 或 fsync 失败使 writer unavailable。两类失败都返回 `None`，不重试、不 fallback、不缓存、不发送 W&B，也不回滚 authority；不完整残留行必须被恢复扫描忽略。 |
| `MON-013` | Monitor 不接收、计算或输出 model parameters、outer state、Learner update tensor 或归一化聚合系数；event 只复制已提交的规范 artifact 相对路径。 |
| `MON-014` | Active debug event 只记录业务边界、状态变化、实际动作或错误；相应 debug inactive、未变化轮询和 W&B 成功阶段不得产生 actor event。 |
| `MON-015` | `clean_run` 只作为根 `tools/clean_run.py` 维护脚本存在，生产代码与 website API 不引用旧入口；删除专用 pytest，拒绝 run-root 内文件输出，并按 DAN 解释当前 artifact layout。 |
| `MON-016` | Config、initializer、Learner/Syncer、merge、terminal、capacity、cleanup、Experiment 05、website 和当前文档均切换到单一当前 monitor/event 合同；旧类型、路径、字段和 event 残留审计通过。 |

这些 ID 必须原样进入 package 执行记录中的 `requirements.csv`，并记录本文件的源位置、实现位置、验证方法、evidence class 和最终状态。第 12.2 节的编号列表是验证细化，不建立第二套 requirement ID。

## 12. 实现范围

### 12.1 生产路径

- 重写 `fs_diloco/observability/monitor.py` 为公共 `ActorMonitor`。
- 新增 `fs_diloco/observability/learner_monitor.py` 与 `syncer_monitor.py`。
- 删除 `fs_diloco/observability/logging_utils.py`；其职责进入 `ActorMonitor`。
- 新增 `fs_diloco/runtime/validation.py` 与 `fs_diloco/observability/wandb_reporter.py`。
- 将 `fs_diloco/tools/clean_run.py` 移到 `tools/clean_run.py`，删除旧模块入口和 `tests/test_clean_run.py`，不迁移或新增该脚本的专用测试。
- 删除 `fs_diloco.tools.clean_run` 的 website API/source reference；相关生成数据必须通过 `website/scripts/generate_reference.py` 重新生成，不得手工编辑 `website/app/reference-data/api-manifest.json` 或 `website/app/reference-data/api-index.ts`。仍需保留的仓库维护命令改用 `tools/clean_run.py`。
- 删除 always-on `ActorTelemetryWriter`；修改 Learner、Syncer entrypoint、merge、terminal、capacity、terminal-close 和 cleanup service，只在相应 debug active 时传递所属 actor monitor，否则传递 `None` 且不调用 monitor 路径。
- `MergeService` 继续计算和使用归一化聚合系数，但不通过 Monitor 接口或 event 暴露该系数；commit 结果向 Syncer runtime 提供 `global_model` 和 `outer_relative_path`。
- 删除 `RunPaths.metrics` 与未使用的 `RunPaths.logs`，run 初始化不再创建 `metrics/` 或空 `logs/`；`diagnostics/{learner,syncer,validation}` 分别只按对应 active gate 创建。
- 修改 `tools/clean_run.py` 的输出路径校验：dry-run JSON 只写入标准输出；manifest、report 或其他文件输出只接受 run root 外部的显式路径。
- 更新 config resolution、run initialization 和 Syncer preparation 的 effective gate；validation 结果改为 `diagnostics/validation/g{global_version}.json` 的独立 create-only publication。
- 更新 `configs/`、Experiment 05 evidence/validator、website reference 与受影响文档；website 数据变更统一由 `website/scripts/generate_reference.py` 产生。

旧 `detail_debug_info`、`ActorTelemetryWriter`、`metrics/` actor 路径、`.debug.jsonl` 文件名、`summary.json`、`learner_cycle` 中的嵌套 `key_events` 字段、`learner_lifecycle`、`syncer_cycle_incomplete`、逐周期 `learning_rate/configured_*`、Learner duration/peak 的 Syncer 平均值，以及第 5.4 节列出的重复或轮询 event type，必须通过仓库范围搜索完全移除。不保留兼容入口。

### 12.2 验证重点

`tests/runtime/test_monitor.py` 是现有 actor debug、validation 与 W&B 行为的最近测试 owner；本次在该文件内重写和扩展相应测试，不因拆分生产模块另建平行测试文件。Config、run initializer、Learner/Syncer composition、terminal、capacity 和 Experiment 05 consumer 只修改各自既有 owner。`tests/test_clean_run.py` 按第 2.1 节删除，不迁移其测试。

1. 四个开关的组合矩阵，至少证明：Syncer debug 关闭时 W&B 即使配置为 true 也完全 inactive；validation 配置为 true 时不受 Syncer debug 关闭影响，仍执行并写独立 JSON。
2. Debug 关闭时，用禁止调用的 test double 证明对应 monitor 构造、logger、目录/claim/JSONL、loss/CUDA/clock、Learner reader、W&B 等边界没有触达。Validation 关闭时，对 artifact、model retention、reader、CUDA/D2H、目录/JSON、flush/fsync 做同类断言。
3. 对 active monitor，每个 publication、global commit 和 terminal finalization 只发起一次 canonical event 写入；成功时恰有一条有效行，失败时可以没有有效行，但不得重试或写第二条替代 event。Inactive 时对应 actor 行数为零。不存在 `syncer_cycle_incomplete` 或旧重复 event type。注入 serialization 或字段错误时验证只跳过当前行；注入 write、flush 或 fsync 失败时验证 writer 进入 unavailable。两类失败都输出对应 `ERROR`、返回 `None`，且不重试、不缓存、不发送到 W&B；不完整残留行被扫描忽略，可读完整残留行只按 recovery-candidate 合同解释。
4. Run root 不产生 `metrics/` 或空的 FS-DiLoCo `logs/`；只为 active 功能创建对应 `diagnostics/` 子目录。四类开关全部关闭时不产生 `diagnostics/` 或 `wandb/`。
5. Learner elapsed time 使用 base adoption 到 contribution commit 的边界，不包含 JSONL write。
6. Learner 聚合同时精确匹配 identity、base、update path、snapshot steps 和 snapshot tokens；同 actor/base 的冲突行不得替代冻结 contribution。`complete`、`partial`、`missing`、`disabled` 的字段存在条件精确；部分缺失只对有效 loss 做不加权算术平均，全部缺失不除零、不伪造值。
7. `ActorMonitor` 和 `SyncerMonitor` 不接收、不计算或输出归一化聚合系数；任何 actor JSONL 都不包含 model parameters、outer state 或 Learner update tensor。
8. Learner JSONL 不包含嵌套 `key_events`，Syncer 不聚合 Learner duration 或 peak memory；静态 learning rate 不进入逐周期行。
9. Active Syncer debug 下，`syncer_finalized` 的三种 `target_cycle_status`、进程内缓存命中、缓存缺失后的唯一目标行恢复、复制字段集合，以及 missing/ambiguous 不重算和正式调试证据失效行为均有覆盖；inactive 时不写 final 行。
10. W&B warning 只到标准输出；成功和失败都不产生 W&B 镜像 actor event；失败不终止、不修改 canonical event 或 authority。W&B init 参数、stable identity、`resume="allow"` 和 effective directory containment 均有覆盖；拦截 `summary.update(...)` 参数，验证它与成功落盘的 `syncer_finalized` 逐键相同。
11. Validation 只由 `validation.enabled` 控制，并只在实际提交者满足 `version % interval == 0 || version == K` 时执行；两个条件同时成立时只执行一次。覆盖 success/failure schema、token-weighted loss、`ppl=exp(loss)`、create-only JSON、publication response recovery、损坏/identity 冲突拒绝、缺失版本不 backfill，以及 Syncer debug 关闭时仍有 validation JSON。
12. 首周期在 fresh leader preparation 和可选组件构造结束后开始；后续周期在上一条 `syncer_cycle` 写入尝试完成后开始。CUDA peak read/reset 顺序、写入失败后的新 window 以及 terminal recovery 不启动 window 均有覆盖。
13. Active debug 下，重复的 quorum 或 terminal 轮询不写 event；计数、phase 或 action 改变后只写一条对应记录。Inactive 时即使发生状态变化也不触达 monitor 输出。
14. Experiment 05 从合并后的 `syncer_cycle` 取得 selected Learner IDs 和目标 train loss；目标 loss 仍是不加权算术平均，并且只有 `learner_debug/status=complete` 时有效。Final validation 从唯一的 `diagnostics/validation/gK.json` 读取，正式训练时间仍只读 finalized `run_state`；三种来源不得互相替代。
15. 公共 monitor 和 terminal-close 控制路径保持 Torch-free、W&B-free import；关闭对应功能时不得因类型或基类 import 加载依赖。
16. 仓库范围静态检查确认：生产调用图不引用 `tools/clean_run.py`；`fs_diloco.tools.clean_run` 和 `tests/test_clean_run.py` 已删除；脚本的任一文件输出路径位于 run root 内时，路径校验会拒绝执行；`website/scripts/generate_reference.py` 已执行，生成数据不再引用旧模块入口。不为根目录脚本运行专用 pytest。

本成员的实现需要 deterministic tests 和静态 consumer 检查，但默认不要求重新提交正式 Experiment 05。既有正式结果只能作为历史行为证据，不能证明新的开关、目录或 validation JSON schema；如果未运行新正式场景，完成记录必须明确不提出新的训练性能、真实 PBS 或在线 W&B 验证结论。若测试或实现证据表明 fake 无法覆盖真实集成行为，可按 `implementation-plan.md` 记录影响分析并增加最小正式场景；仅扩大验证不构成设计调整，只有场景改变 acceptance、执行 gate 或产品契约时才先走 workflow 的受控调整流程。

本文档修改阶段只进行静态检查，不运行 pytest、Ruff、GPU、PBS、training 或 W&B 验证。

## 13. 决策状态

| 决策 | 状态 |
| --- | --- |
| Learner 与 Syncer debug 各自控制完整 monitor 输出；disabled 时不构造对应 monitor 或 writer | 已确认 |
| W&B 以 Syncer debug 为前置；Validation 只由自身开关控制并独立写 JSON | 已确认 |
| Train loss 为每次 publication 的最后一个 optimizer step loss | 已确认 |
| Learner one-cycle 为 base adoption 到 contribution commit 的完整 elapsed time | 已确认 |
| Learner 调试关闭时 Syncer 不聚合；部分缺失时对有效行取平均 | 已确认 |
| Learner loss 聚合是不使用 merge 系数的不加权算术平均 | 已确认 |
| Monitor 不接收或输出归一化聚合系数，也不把 model parameters 写入 JSONL | 已确认 |
| Syncer 首周期从 preparation 和可选组件构造完成后开始，后续周期从上一条 JSONL 写入尝试完成后开始 | 已确认 |
| CUDA reset 只重置 peak-memory 计数器；每个 Syncer cycle window 开始时执行，terminal recovery 不执行 | 已确认 |
| Actor JSONL serialization/字段失败只跳过当前行；I/O 失败使 writer unavailable，且不重试、不缓存、不发送到 W&B | 已确认 |
| `ValidationRunner` 独占 reader，使用受约束的 `ValidationResult` 和 per-version create-only JSON，由 Syncer runtime 构造和关闭 | 已确认 |
| Validation 沿用 `version % interval == 0` 或 `version == K`；只由实际提交者执行，不补做已缺失版本 | 已确认 |
| W&B 沿用 stable identity、`resume="allow"` 和 run-root 目录约束 | 已确认 |
| W&B terminal summary 逐键复用成功落盘的 `syncer_finalized`，不定义第二套 schema | 已确认 |
| 删除嵌套 `key_events`、`learner_lifecycle` 和 Learner duration/peak 的 Syncer 平均值 | 已确认 |
| 静态 learning rate 只保存在 `config.yaml` 和 W&B config，不进入逐周期 event | 已确认 |
| 最终报告为 `syncer_finalized` JSONL 行 | 已确认 |
| `syncer_finalized` 只复制目标 loss、Learner debug provenance 和最终 validation 结果 | 已确认 |
| W&B 失败只向标准输出 warning，不终止或修改 authority | 已确认 |
| W&B 成功或失败不产生 actor JSONL 镜像 event | 已确认 |
| 删除 always-on `metrics/` writer；active debug 使用单一 actor JSONL，inactive 不输出 | 已确认 |
| 删除 FS-DiLoCo run root 中未使用的空 `logs/` | 已确认 |
| 三个合并 event 使用 `learner_cycle`、`syncer_cycle`、`syncer_finalized` | 已确认 |
| 删除 `syncer_cycle_incomplete`；聚合完整性由 `learner_debug/status` 表达 | 已确认 |
| Active debug event 只记录业务边界、状态变化、实际动作和错误，不持久化未变化轮询 | 已确认 |
| `clean_run` 源码移到仓库根目录 `tools/clean_run.py`，不保留 `fs_diloco.tools.clean_run` 模块入口 | 已确认 |
| 删除 `tests/test_clean_run.py`，不迁移或新增根目录脚本的专用测试 | 已确认 |
| runtime retention 由 DAN 的生产 cleanup 路径拥有；根 `tools/clean_run.py` 服从当前 artifact layout，但不是主流程正确性来源 | 已确认 |
| dry-run JSON 只写入标准输出，所有文件输出必须位于 run root 外部 | 已确认 |
| 文件命名采用 `learner_monitor.py`、`syncer_monitor.py` | 已确认 |
| 继承限制为 `ActorMonitor` 到两个角色 monitor 的一层机制复用 | 已确认 |

## 14. 完成条件

只有同时满足以下条件，本成员才能在 package evidence 中标记为 `PASS`：

1. `MON-001`–`MON-016` 均有实现位置和与其风险相称的验证 evidence。
2. 四个开关的 effective gate 与 disabled zero-side-effect 测试通过，包括 Syncer debug 关闭而 validation 开启时仍产生独立 validation JSON。
3. Active debug 下的三个 canonical event、writer claim、失败语义、final recovery、Learner 聚合、独立 validation JSON/cadence 和 W&B mapping 均由确定性测试覆盖；inactive actor 的 monitor 输出为零。
4. DAN、BLO 和 PLT 拥有的路径、source 与 fresh-time 合同没有被 monitor 接线改写或回归。
5. 旧 monitor 类型、event、配置、run-root 路径和 runtime `clean_run` 入口在当前执行面中没有残留或兼容分支。
6. 文档修改阶段与实现验证阶段的 evidence 明确区分；未执行的 pytest、Ruff、GPU、PBS、training 或 W&B 检查没有被写成已验证。

本成员通过不等于 package 完成。只有 `implementation-plan.md` 的最终 gate 和 `plans/workflow-v2.md` 的搬迁、审计与 finalization 要求全部满足，整个 Work ID 才能完成。
