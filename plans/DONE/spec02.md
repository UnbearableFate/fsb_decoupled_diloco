# Spec 02：全局预处理数据缓存与启动路径收敛

本 Spec 以 `reports/DOING/code_review/experiment04_05_startup_gates.md` 的静态审查为事实来源，解决其中全部已确认的可执行问题。核心目标是：由 fresh run 的首个 leader Syncer 创建一次预处理数据制品；后续 Learner 和其他 run 按同一数据配方直接复用全局内容寻址缓存，不再各自执行 `load_dataset` 和全文 tokenization。

用户已裁决：

- 覆盖审查报告中的全部可执行问题；
- 数据制品由首个 leader Syncer 在 genesis 阶段创建；
- 缓存跨 run 共享；相同 dataset、tokenizer、split 和 block size 必须直接复用；
- 删除含义模糊的旧 admission 时间配置，不保留兼容接口。

开始实施前完整阅读根目录 `AGENTS.md` 和 `plans/workflow-v2.md`。仓库存在 `.codegraph/`，理解或定位源码时先使用 CodeGraph。只实现本 Spec 的当前设计；删除被替代的生成器物化路径、旧配置名、重复 validator 路径、旧测试和失效文档，不保留 fallback、alias、迁移代码或 legacy cache format。

## 1. 问题清单

本 Spec 必须一次性解决以下问题：

1. 每个 Learner 第一次调用 `next(batch_iterator)` 时分别执行 `load_dataset`、全文 tokenization、EOS 拼接和固定 block 物化；8 个 Learner 重复相同工作。
2. `build_indexed_batch_iterator()` 是惰性 generator。创建 iterator 不表示数据已准备完成，当前启动阶段缺少准确的 cache、数据和首批次 telemetry。
3. Syncer 在 genesis 中构造 tokenizer 后丢弃；采用共享数据制品后，Learner 也不应再为真实数据集加载 tokenizer。
4. `membership.initial_membership_deadline_seconds` 容易被误解为 Syncer 等待全员的 barrier；实际 Syncer overlap window 与 Learner bootstrap admission timeout 是两个概念。
5. Experiment 05 在 login 和 compute 两侧重复运行完整静态 validator，且 login 侧通过 shebang 选择系统 Python，没有使用已经检查的 `.venv/bin/python`。
6. 网站正常流程把 genesis 写在 initial admission 之前，与当前真实执行顺序相反。
7. 使`fs_diloco`兼容do_experiments/full_protocol/experiment04 和do_experiments/full_protocol/experiment05 定义的两种实验模式.

以下机制职责独立，不得借本 Spec 删除或弱化：immutable run/descriptor/config 校验、actor 自校验、leader lease 和 renewer、authority schema、Learner admission 及二次 fence 校验、Experiment 05 九 rank barrier、checkpoint 完整性校验、首次 terminal/drain 检查。

## 2. 结果边界与非目标

### 2.1 必须达到的结果

1. 一个数据配方只对应一个全局 cache key 和一个已完成制品。
2. 正常 cold miss 只由 fresh genesis 的当前 leader Syncer 构建；损坏恢复也只能由持有当前 leader lease 的 Syncer 执行。Learner 和无 leader token 的进程永远不能修改 cache。
3. cache hit 时，Syncer 必须在加载 tokenizer 或调用 `load_dataset` 前识别并验证制品；有效命中不得重新构建。
4. 同一 run 的所有 Learner 只读打开同一制品；不得调用 `load_dataset`，不得执行全文 tokenization，不得加载真实数据 tokenizer。
5. 不同 run 只要数据配方相同，即使 run ID、Experiment 04/05 拓扑、训练 seed、stream 数、batch size 或优化器配置不同，也必须复用同一制品。
6. 训练数据语义保持唯一：非空 text 行按原顺序 tokenization，`add_special_tokens=False`，每行后追加 tokenizer EOS，尾部不足一个 block 的 token 丢弃，block 不重叠。
7. `IndexedBlockCursor` 的确定性抽样、stream 分片、cursor 恢复和 micro-batch 语义保持不变。
8. 进行do_experiments/full_protocol/experiment04 和do_experiments/full_protocol/experiment05中定义的实验`learner_failure_staggered` and `syncer_failureous`, 修复存在的问题, 确保代码兼容这两种不同的实验模式. 要求syncer记录的全局训练时间不超过1200s, 最终loss不超过3.3,使用tools/summarize_runs.py汇总实验结果.


### 2.2 非目标

1. 不让 torch DDP baseline 复用本缓存；本 Spec 只修改 Full Protocol。
2. 不修改 Experiment 04 的独立 PBS actor 拓扑，也不删除 Experiment 05 的九 rank barrier。
3. 不引入自动 cache 引用计数或自动全局 GC。global cache 不得被 run terminal、artifact maintenance 或 run 目录清理删除。
4. 不支持旧配置名、旧的 Learner 本地全文物化路径、旧 cache manifest 或多种制品格式。
5. synthetic 数据继续使用确定性按需生成，不创建有限的全局 block 制品。
6. 不引入 W&B 或新的外部服务。

## 3. 唯一数据配方身份

### 3.1 Cache key 输入

对真实数据集，使用 canonical JSON 计算 `recipe_sha256`。配方必须且只能包含会改变 token block 内容的字段：

- `dataset_name`；
- `dataset_config_name`；
- immutable `dataset_revision`；
- `split`；
- `tokenizer_name_or_path`；
- immutable `tokenizer_revision`；
- `trust_remote_code`；
- `block_size`；
- 当前唯一 preprocessing contract：忽略空 text、`add_special_tokens=False`、每个非空 row 后追加 EOS、按顺序拼接、非重叠切块、丢弃末尾不足一个 block 的 token；
- 固定 payload contract：单个名为 `input_ids` 的二维 `int32` tensor，shape 为 `[block_count, block_size]`。

`run_id`、shared root、cache root、时间戳、hostname、PID、训练 seed、stream/shard 数、micro-batch size、gradient accumulation、inner steps、模型 dtype 和优化器不得进入 cache key。这样才允许用户指定的跨 run 复用。`transformers`、`tokenizers` 和 `datasets` 的包版本字符串也不进入 recipe；pinned Hub revision 和显式 preprocessing contract 是唯一逻辑输入身份。如果实现变更可能改变 payload 字节，必须同步改变 preprocessing contract，使其生成新的 recipe SHA。

现有 `descriptor_dataset_identity()` 继续表达数据游标身份。实现必须让 descriptor、cache recipe 和 cursor 使用同一组 dataset/tokenizer/split/block-size 基础身份，不能出现两套含义相近但字段不同的 identity helper。

### 3.2 Cache root

`data.cache_dir` 成为当前唯一的共享数据 cache root：

1. `resolve_config()` 必须将其解析为绝对路径；未显式配置时，唯一默认值为 `<project_root>/.cache/fs_diloco/data`。
2. resolved config 和 descriptor config SHA 必须绑定绝对 cache root，保证所有 actor 使用同一位置。
3. Hugging Face 原始数据 cache 位于该 root 的固定子目录；预处理制品位于独立固定子目录。
4. `data.cache_dir` 不进入 `recipe_sha256`，因此同一配方可以迁移到另一个 cache root 后重新形成相同逻辑身份。
5. 所有正式 launcher 必须显式向 `resolve_config()` 提供 project root，不能依赖排队后进程的当前目录推导 cache root。
6. resolved cache root 必须是所有 actor 节点可见的 canonical 共享文件系统路径，不得是 symlink。Syncer 必须可创建 recipe 目录，Learner 只需读取；权限或容量不足必须在 genesis 前明确失败，不得回退到每 run 或每 Learner cache。
7. Miyabi 正式配置必须把 global cache 放在 `/work/<group>/...` 下的 durable shared storage。不得使用 `/home`、`$TMPDIR`、`$LOCALDIR` 或 compute 节点不可见的路径承载跨 run cache；正式运行前检查 byte quota 和 file-count quota。

## 4. 全局制品格式与路径

每个真实数据配方使用唯一目录：

```text
<data.cache_dir>/preprocessed_blocks/<recipe_sha256[:2]>/<recipe_sha256>/
├── blocks.safetensors
└── manifest.json
```

`manifest.json` 是完成标记，必须最后发布。它至少包含：

- 固定、严格字段集合；
- 完整 canonical recipe 和 `recipe_sha256`；
- payload 相对路径；
- payload 文件大小和 SHA-256；
- tensor 名称、dtype、shape、`block_count`、`block_size`；
- tokenizer EOS token ID、vocab size，以及实际 token 的最小值和最大值；
- preprocessing contract；
- manifest 自校验 SHA-256。

manifest 不得包含 run ID、创建 run、hostname、PID 或时间戳等会使相同配方产生不同身份的字段。读取端拒绝未知字段、绝对路径、`..`、符号链接、可写 payload、大小或摘要不一致、错误 tensor schema、负 token ID、超出声明 tokenizer vocabulary 的 token ID、recipe 不一致以及 manifest 自哈希错误。

## 5. 单构建者、原子发布与损坏恢复

### 5.1 Cache lookup

Syncer 在 genesis 的模型构建之前执行 cache lookup：

1. 从 validated descriptor/config 计算 recipe；
2. 检查完成 manifest；
3. 安全打开并验证 manifest 与 payload；
4. 命中后直接发布 run-local binding，不加载 tokenizer、不调用 `load_dataset`。

只存在 payload 或临时目录而没有完成 manifest，不构成 cache hit。

### 5.2 并发构建

不同 run 可能同时 miss 同一 recipe。实现必须提供 per-recipe 的单构建者互斥，并满足：

1. 等待者取得互斥后必须再次 lookup；先完成者的有效制品直接复用。
2. 构建者异常退出后，其他 Syncer 可以继续，不得留下永久 stale owner。
3. 临时 payload 只能位于同一共享文件系统中的非最终名称。
4. payload 完整写入、`fsync`、设为只读并发布后，才发布 immutable manifest；目录项必须同步。
5. 同一路径已有完全相同对象时视为幂等命中；同一 recipe 产生不同有效 payload SHA 时必须 fail closed，不能覆盖或选择其一继续。
6. Syncer 在构建期间失去 leader lease 时，可以完成不含 run authority 状态的幂等 global cache 发布，但不得发布 run-local binding 或提交 genesis。执行后两项动作前，必须重新检查 renewer 和当前 leader fence。

具体互斥原语由实施者按当前共享文件系统能力选择，但不得引入外部协调服务或可永久遗留的无界 lease 状态。

### 5.3 损坏与 crash recovery

1. 不完整临时对象可在持有 per-recipe 互斥时清理。
2. 完成 manifest 或 payload 校验失败时，不得把该条目报告为 hit。
3. 只有 leader Syncer 可以把损坏条目移动到 cache 内的 quarantine 区并重建；Learner 永远只读并 fail closed。
4. 已知旧 manifest 的 payload SHA 时，重建结果必须完全相同；同一 recipe 重建出不同 SHA 表示隐藏输入或非确定性，运行必须失败。
5. quarantine 不自动删除。自动 GC 和活动 run 引用追踪不属于本 Spec。
6. 修复期间 Learner 仍然只读且 fail closed，不等待隐式 fallback；有效 cache entry 由当前设计永久保留，容量由运行方在无活动引用时显式管理。cache 损坏或容量问题使运行无效，不能记为产品 FAIL。

## 6. Genesis 与 run-local binding

首个 leader Syncer 的 fresh genesis 顺序改为：

```text
leader + initial admission overlap
→ 计算 recipe
→ cache hit，或单构建者完成 cache miss
→ 发布 run-local data binding
→ 构建 genesis model/outer optimizer
→ commit global version 0
→ publish_latest
```

run root 新增一个固定、immutable、generic-cleanup-forbidden 的 data binding，例如：

```text
control/data_artifact.json
```

该 binding 至少绑定：run ID、descriptor SHA、recipe SHA、cache-relative payload/manifest 路径、payload SHA/size、block count、block size 和 manifest SHA。它不得依赖「最新 cache 条目」或模糊目录扫描。

约束如下：

1. global version 0 不得在 data binding 成功发布前 commit。
2. Syncer crash 在 binding 后、genesis commit 前发生时，后继 Syncer 验证并幂等复用同一 binding。
3. 已有 committed global version 的 takeover 必须验证 data binding 和 cache 制品后才能 `publish_latest`；cache 条目损坏时，只能按第 5.3 节恢复出与 binding 完全相同的 payload，否则失败。
4. run-local binding 加入 `RunPaths` 和 artifact policy 的 authority/protected 范围；终态和 generic cleanup 不得删除。
5. cache root 外的路径、与 resolved config 不一致的 cache root 或与 descriptor recipe 不一致的 binding 必须拒绝。

## 7. Learner 数据路径

真实数据 Learner 的当前唯一数据路径为：

1. admission 后加载模型，但不加载 tokenizer；
2. 等待并验证 current latest；
3. 读取并严格验证 run-local data binding；
4. 在 configured cache root 下安全打开并校验 manifest/payload；
5. 以只读、可按 block 随机访问的方式打开 `input_ids`；
6. `IndexedBlockCursor` 计算 sample index；
7. 按 index 取得 block，转换为模型需要的 `torch.long` batch，labels 仍为 input clone；
8. 返回首个 batch 后才记录 `first_batch_ready`。

不得把整个 block tensor 复制为每 Learner 的 Python `list[list[int]]`。允许由操作系统页缓存和只读映射跨进程共享页面。cache reader 必须持有足够的文件/映射生命周期，不能在 iterator 创建后留下悬空映射。

旧的真实数据路径必须删除：Learner 不再调用 `load_text_split()`、`text_rows_to_blocks()` 或在 generator 首次 `next()` 时触发全文 materialization。synthetic 路径只保留一个当前实现，且不要求 tokenizer 对象提供 vocab size。

## 8. 模型与 tokenizer 加载职责

拆分当前组合式 model/tokenizer loader，形成职责单一的当前接口：

- model loader：Syncer genesis 和所有 Learner 使用；
- tokenizer loader：只允许 cache-miss builder 使用；
- cache hit 的 Syncer 不加载 tokenizer；
- 真实数据 Learner 不加载 tokenizer；
- synthetic 数据不通过 tokenizer 参与 batch 生成。

删除 `_initialize_genesis()` 中无条件创建后丢弃 tokenizer 的行为，也删除 Learner 为真实数据无条件加载 tokenizer 的行为。不保留旧组合 loader 作为 wrapper 或 alias。

## 9. 启动 telemetry

继续使用当前本地 JSONL `ActorTelemetryWriter`，不引入 W&B。事件名称和字段形成唯一当前合同。

Syncer 至少记录：

- `data_cache_lookup_started`；
- `data_cache_hit`，或 `data_cache_build_started` 与 `data_cache_build_completed`；
- `data_binding_published`；
- `genesis_committed`；
- 每项包含 recipe SHA、payload SHA/size、block count、cache status 和对应单调时钟 duration；不得记录 token 内容。

Learner 至少记录：

- `descriptor_validated`；
- `admission_granted`；
- `model_loaded`；
- `latest_loaded`；
- `data_artifact_validated`；
- `first_batch_ready`。

如果 telemetry writer 在某里程碑后才可创建，允许保存此前的单调时间并在 writer 可用后补记，但事件语义和 duration 起止点必须准确。不得用 `batch_iterator_created` 代替数据制品已验证或首批次已返回。

## 10. Admission 时间配置重命名

删除：

```text
membership.initial_membership_deadline_seconds
```

新增且只保留：

```text
membership.bootstrap_admission_timeout_seconds
membership.syncer_initial_admission_overlap_seconds
```

语义固定如下：

1. bootstrap Learner admission timeout 直接使用 `bootstrap_admission_timeout_seconds`；不再与 `leader.learner_recovery_wait_seconds` 相加。
2. `_admit_before_runtime_import()` 直接使用 `syncer_initial_admission_overlap_seconds`；不再从 scan interval 推导 1–5 秒窗口。
3. 两个值必须有限且大于 0；overlap 不得大于 bootstrap admission timeout。
4. 当前默认配置直接表达原 Learner admission 和 Syncer overlap 的实际结果：bootstrap timeout 为 `3600.0` 秒，Syncer overlap 为 `5.0` 秒。
5. Experiment 04/05 固定为 bootstrap timeout `300.0` 秒、Syncer overlap `2.5` 秒。
6. `DynamicCapacityService` 的 initial bootstrap protection 也使用 `bootstrap_admission_timeout_seconds`。同一 bootstrap deadline 不再在 admission 与 capacity control 中表达为两个不同时间窗；Experiment 04 的初始容量保护因此统一为 300 秒。
7. `leader.learner_recovery_wait_seconds` 只负责 leader/latest/drain 恢复等待，不再隐式改变 admission timeout。
8. 仓库内旧配置键、旧字段访问、旧文档和旧测试必须全部删除；未知旧键由严格配置解析直接拒绝。

## 11. Experiment 05 validator 收敛

保留 login 侧提交前验证和 compute 侧环境验证，但不重复执行完整静态 validator。

1. login 侧必须显式执行：

   ```bash
   "$PYTHON_BIN" "$SCRIPT_DIR/validate.py" --output "$STATIC_VALIDATION_OUTPUT"
   ```

2. 完整 shell/Python 语法、group literal、场景、配置、拓扑、命令构造和 PASS 公式静态检查只执行一次，由 `validate.py` 负责。`submit.sh` 不再重复实现同一组 `bash -n`/group 检查。
3. static validation artifact 必须绑定 source commit、相关源文件摘要和 resolved/base config 摘要，并以 create-only 方式发布。
4. `qsub` 显式传入 static artifact SHA-256。compute 侧只执行依赖 import smoke、source commit/clean tree 复核，以及 static artifact 的普通文件、非 symlink、SHA 和内容身份校验。
5. compute 侧不再第二次运行完整 `validate.py`。
6. validator 更新为检查本 Spec 的 cache identity、single-builder、manifest-last、run binding、无 Learner tokenization、配置新键、telemetry 和文档契约。
7. login 侧 validator 必须保持 dependency-light，只做静态读取、解析和摘要；不得导入 `fs_diloco` runtime、Torch、Transformers、Datasets、safetensors，不得加载模型、数据或执行预处理。重依赖 import smoke 只在 confirmed PBS compute allocation 中运行。

该收敛仍必须满足根目录 `AGENTS.md` 的 PBS 提交前要求：所有适用 PBS 脚本经过 `bash -n`，每个 `#PBS -W group_list=` 为有效 literal group ID。

## 12. 文档修正

1. `website/app/(docs)/training-flow/normal/page.tsx` 按真实顺序描述：leader acquisition → bounded initial admission overlap → cache lookup/build → data binding → genesis → `publish_latest` → late admission/main loop。
2. 配置、Reference、Architecture、Concepts、Getting Started 和 User Guide 中出现旧 admission 字段或 Learner 本地 tokenization 的内容全部更新。
3. Experiment 04/05 README、ADR、RUNBOOK 和 validator 文案说明全局 cache 的 cold/warm 行为、共享 cache root、证据字段、损坏分类和不自动 GC 的边界。
4. 生成式网站 reference 必须从当前 Python source 重新生成；不得手工保留旧字段或旧 loader。
5. 文档明确区分：九 rank barrier、Learner admission、2.5 秒 Syncer overlap 和 300 秒 bootstrap timeout；不得再把它们合称为一个 membership barrier。

## 13. 测试与静态验证

遵循根目录 `AGENTS.md`：修改现有行为时扩展现有测试 owner，不为 bug fix 或重构另建测试文件；只有确属新生产模块且没有现有 owner 的新功能区才允许新测试文件。所有新增或修改 Python 文件都有英文 module docstring；所有 class、method、function 和 test 都有说明责任、关键不变量或失败行为的英文 docstring；新增 class/instance data member 在声明或初始化处有简洁英文说明。每个新增或修改测试写明长期行为原因。

至少覆盖：

1. recipe canonicalization；每个纳入字段变化都产生新 key，每个明确排除字段变化都保持相同 key；
2. cold miss 的唯一构建、manifest-last 和 exact replay；
3. 两个并发 run 请求同一 recipe 时只完成一次有效构建，等待者 recheck 后命中；
4. builder 在关键 crash prefix 退出后的恢复；
5. symlink、可写文件、字段多缺、path traversal、size/SHA/tensor schema、token 范围不匹配全部 fail closed；
6. 损坏条目 quarantine 和 deterministic rebuild；同 recipe 不同 payload SHA 必须失败；
7. run-local binding 与 descriptor/cache recipe 的严格绑定及 takeover replay；Syncer 构建期间失租可以留下有效 global cache entry，但不能发布 binding 或提交 genesis；
8. cache hit 在 tokenizer 和 `load_dataset` 之前返回，并可用 mock 证明两者未调用；
9. 8 个 Learner 只读复用同一 payload，不执行 tokenization；
10. 固定小数据 fixture 的 token+EOS+chunk 结果与本 Spec 第 2.1 节语义完全一致；
11. deterministic cursor、shard disjointness、resume 和 micro-batch 顺序；
12. synthetic 数据不创建 cache artifact；
13. 新 admission 字段的默认值、严格类型、范围、resolved serialization，以及旧字段被拒绝；
14. Experiment 05 validator 只完整运行一次、login 使用 venv、compute 验证静态 artifact 而不重跑；
15. telemetry 区分 cold build、warm hit、artifact validated 和 first batch ready；
16. repository-wide 搜索确认可执行代码、配置、测试、脚本、模板、示例和当前操作文档中的旧配置名、旧组合 loader、Learner `load_dataset`/全文 tokenization 和失效说明引用为零。源代码审查报告只有在明确标记为 pre-Spec 历史快照时，才可保留对旧标识符的引用。

实施和测试需要本地虚拟环境时，严格按 `miyabi-development` skill 执行：先用 hostname、`PBS_JOBID` 和 `PBS_NODEFILE` 分类当前 shell；login 节点只做文件编辑、Git、静态 shell/PBS 检查、专用 dependency-light static validator、提交和监控；pytest、Ruff、任意 project runtime Python、重依赖 import、预处理和 runtime smoke 都在 confirmed PBS compute allocation 中运行。优先复用一个持久的单节点 interactive allocation，进入 compute shell 后重新检查并加载所需 modules、禁用 module pager、记录 `module list`，不得依赖 login shell 的 module 状态。

## 14. Miyabi 验收

正式多节点运行前，先在 confirmed PBS compute allocation 中完成最低成本验证：配置加载、run 初始化、cache miss/hit、official reader 回读、actor 入口和不超过约 10 个 optimizer steps 的真实 GPT-2/WikiText-2 单节点 smoke。只有该路径通过后才提交以下正式多节点运行。

正式运行使用一个隔离、初始为空的 `/work/<group>/...` shared `data.cache_dir`，并按以下顺序验证：

1. **Experiment 04 `normal` cold run**：
   - 全局 cache 初始不存在；
   - 只有首个 leader Syncer 记录一次 build；
   - 8 个 Learner 均读取同一 recipe/payload SHA；
   - 达到 Experiment 04 现有三个 PASS 条件。
2. **Experiment 05 `normal` warm run**：
   - 使用不同 run ID，但 dataset、tokenizer、split、block size 和 cache root 与第 1 步相同；
   - Syncer 记录 cache hit，且没有 tokenizer load、`load_dataset` 或 build event；
   - 8 个 Learner 读取与第 1 步完全相同的 recipe/payload SHA；
   - 满足 Experiment 05 现有四项产品 PASS，包括 canonical `training_time_seconds < 1200.0`。

运行前按 `plans/workflow-v2.md` 提交候选 commit，并保持工作区干净；记录 cache root、cold/warm 前置状态、recipe SHA、payload SHA、run ID、commit 和证据路径。每次 artifact 发布后立即使用正式 reader 回读，回读失败则运行无效。PBS 提交前静态执行 `bash -n scripts/miyabi/agent/*.pbs` 及适用实验 PBS，确认 literal `group_list`、queue、节点/process/GPU shape、项目路径和 cache 参数。每个 batch/interactive compute shell 都在 PBS directives 后、运行项目命令前独立建立并记录 module 状态；不得依赖 login shell 继承。检查 MPI 环境传播和 CPU binding，不混用 Open MPI `-x` 与 `mca_base_env_list`。walltime 使用有证据支持的最短实用值且不少于 10 分钟；脚本默认明显偏长时，在 `qsub -l walltime=...` 显式覆盖。

两次正式运行完成后，必须以明确 run 目录调用 `tools/summarize_runs.py`，不得使用 `latest` 或模糊匹配。核对输入数量、输出行数、recipe/payload identity、cold/warm telemetry 和产品指标，并在 `reports/DOING/spec02/experiment_report.md` 记录有效运行、无效运行、修复、Baseline 比较和残余风险。无效实验按现有分类处理，不得把 cache/harness 失败写成产品 FAIL。

## 15. 修改范围与实施顺序

预期影响范围和当前测试 owner 包括：

- `fs_diloco/core/config.py`、`fs_diloco/core/run_descriptor.py`：`tests/test_config.py`、`tests/storage/test_run_initializer.py`。
- `fs_diloco/modeling/hf_data.py`、`fs_diloco/modeling/hf_model.py`、新的 global data artifact storage 模块、`fs_diloco/storage/paths.py`、`fs_diloco/storage/artifact_policy.py`：`tests/test_data_shuffle.py`、`tests/test_hf_revision_pinning.py`、`tests/storage/test_artifact_policy.py`。global data artifact 属于没有现有 owner 的新 storage 功能区时，可以新增唯一的 `tests/storage/test_data_artifact.py`。
- `fs_diloco/runtime/syncer.py`、`syncer_entrypoint.py`、`learner.py`、`learner_entrypoint.py`、`runtime/services/dynamic_capacity.py`：现有 owner 为 `tests/runtime/test_syncer_composition.py`、`test_syncer_startup_admission.py`、`test_learner_entrypoint.py` 和 `test_dynamic_capacity_service.py`。
- `configs/full_protocol.yaml`、`configs/full_protocol_functional.yaml`，以及 Experiment 04/05 的 `experiment.yaml`。
- `scripts/miyabi/agent/run_syncer.pbs`、`run_learner.pbs`，以及 Experiment 05 的 `submit.sh`、`run_experiment.pbs`、`allocation_runner.py`、`validate.py`。
- 网站正常流程、Architecture、Reference、生成 reference data 和 `website/tests/rendered-html.test.mjs`；Experiment 04/05 当前操作文档。

建议顺序：

1. 删除旧 admission 配置，加入两个显式字段，解析 global cache root，并同步 YAML 和 config/descriptor 测试。
2. 固化 recipe、manifest、reader/builder 和 crash/concurrency 测试。
3. 接入 genesis、run-local binding、lease-loss fencing 和 takeover。
4. 将 Learner 切换到只读 block reader，删除旧物化路径并拆分 model/tokenizer loader。
5. 增加启动 telemetry。
6. 收敛 Experiment 05 validator。
7. 完成 repository-wide 旧引用清理，更新文档并重新生成网站 reference。
8. 在 Miyabi 计算节点完成聚焦测试，再执行 cold Experiment 04 和 warm Experiment 05 验收。

## 16. 工作流与完成条件

1. Spec ID 为 `spec02`；实现使用独立 branch，建议命名 `codex/spec02`。
2. 按 `plans/workflow-v2.md` 创建 `reports/DOING/spec02/`，包含 `execution.md`、`requirements.csv`、`progress.md` 和 `failures.md`；每条记录包含时间戳和对应 Git commit 前八位。`execution.md` 在编码前列出必须交付的代码、测试、单节点 smoke、两次正式实验、summary 和 `experiment_report.md`。
3. 开始实施前记录 hostname、`PBS_JOBID`、`PBS_NODEFILE`、选择的 Miyabi workflow、branch、HEAD、`git status --porcelain=v2`、本 Spec SHA-256、`plans/workflow-v2.md` 所在 commit、当前文件 SHA-256/未提交状态和已有用户改动；不得覆盖当前未提交报告或其他无关内容。runtime 记录还包含 allocation shape 和 compute shell 的 module list。
4. 完成实现后运行最小充分的聚焦测试、Experiment 05 validator、适用 shell syntax、文档/reference 生成检查、`git diff --check` 和 repository-wide obsolete 引用检查。
5. 静态与单元测试通过只能写为 `ready for Miyabi validation`。
6. 第 14 节 cold/warm 两次运行均有效并满足产品门槛，显式 run 汇总和报告完成，代码、测试、配置、脚本、网站和文档只描述当前设计，且残余风险已记录后，才能按 workflow 判定完成。
7. 完成前逐项关闭 `requirements.csv`，确认最终候选工作区干净、没有本 Spec 遗留的 queued/running PBS 作业，并把 Spec/报告移到 workflow 规定的 DONE/checked 位置。
8. 未经用户明确授权，不 merge `main`、不 push、不改写历史；全部证据完成后只报告 branch 已 `ready to merge`。
