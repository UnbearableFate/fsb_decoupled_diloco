# Artifact 目录持久化与 update 命名空间设计

**状态：** READY FOR WORKFLOW PREPARATION

**Package Work ID：** `fs-diloco-runtime-reliability`

**成员 ID：** `durable-artifact-namespace`

**文档包入口：** `README.md`

**实施入口：** `implementation-plan.md`，生命周期遵循 `plans/workflow-v2.md`

**契约所有权：** 本文件是文档包中 artifact 路径、父目录持久化、update namespace、publisher 前置条件以及 runtime cleanup 路径解释的权威成员。它不拥有 bootstrap 提交权限、pending deadline 算法、monitor schema 或 `clean_run` 的打包位置；跨成员组合规则见 `README.md`。

## 1. 目标

本设计解决以下持久化一致性问题：进程递归创建多级 artifact 目录后，只同步最内层目录；如果父目录项尚未完成规定的持久化屏障，SQLite 中已经提交的相对路径就不具备与该事务声明相同的持久性保证，后续恢复可能无法解析它。

实施后必须满足：

1. 每个 artifact 路径第一次进入 SQLite 时，其文件和全部父目录项都已经完成规定的持久化屏障；后续删除只按既有 retention 生命周期发生，保留的 SQL 路径可以转为历史元数据。
2. Learner 只发布文件，不创建 update 命名空间目录。
3. update 文件采用一层版本目录和单文件名：
   `updates/g{base_global_version}/{learner_id}--{attempt_uuid}.safetensors`。
4. `attempt_uuid` 保留，用于区分同一 Learner 针对同一 base version 的不同物理发布尝试。
5. update 版本目录以 10 个版本为一批，由初始化器和 Syncer 管理，并且在对应 global version 对外可见前持久化。
6. 不新增数据库字段、数据库表、运行配置项或旧目录格式兼容层。

## 2. 范围

### 2.1 范围内

- `fs_diloco/storage/paths.py` 中 artifact 路径构造。
- `fs_diloco/storage/atomic_io.py` 中目录持久化和 create-only 文件发布契约。
- `fs_diloco/tools/init_run.py` 与 `fs_diloco/storage/run_initializer.py` 中的 compute-side genesis 和 run-root publication。
- 初始化阶段对第一批 update 目录和 run 根目录父链的准备。
- Syncer 在发布新的 global version 前对后续 update 目录批次的准备。
- Learner update 发布流程。
- global model、外部 data artifact 和最终 run 根目录涉及的动态父目录链。
- update artifact 的清理、扫描、诊断和分析代码。
- 受路径格式和目录所有权影响的测试与当前有效文档。

### 2.2 范围外

- SQLite schema、事务模型和 contribution 唯一性约束的重新设计。
- global model artifact 的现有路径格式重命名。
- checkpoint 内容格式、tensor 编码或压缩格式变更。
- 日志、W&B、评估输出等非协议 artifact 的一般性目录重构。
- 旧 run 目录的迁移、兼容读取或原地转换。
- 文件系统能力探测、挂载配置检查和集群部署认证。它们可以作为独立工作处理，但不得用来替代本设计要求的持久化顺序。
- 内容哈希或摘要机制。

## 3. 问题模型

### 3.1 现有失败窗口

当前 update 路径包含动态的多级父目录：

```text
updates/g{base_global_version}/{learner_id}/{attempt_uuid}.safetensors
```

通用发布函数可以在写文件时递归创建缺失的父目录，随后只同步叶子目录。文件内容和叶子目录项可能已经持久化，但更高层的 `g{base_global_version}` 或 `{learner_id}` 目录项尚未持久化。若随后提交 SQLite contribution，再发生系统级故障，重启后的 SQL 行可能引用不存在的路径。

同一类风险也存在于动态创建的 global model 父目录链、外部 data artifact 父目录链，以及最终 run 根目录的父目录链。仅修改 update 文件名不能自动消除这些路径上的同类故障窗口。

### 3.2 正确性边界

本设计不扩大 `paper_as_docs/scope.md` 的故障范围。它在该范围内处理项目自身写入过程的中断，并规定受支持文件系统上 file/目录 `fsync` 与 SQLite 可见性的顺序；实现不能把“进程返回成功”当作“目录项已持久化”。本文不新增主机或存储故障探测、接管、降级或故障注入验收。

如果部署文件系统不提供实现所依赖的原子硬链接、文件同步或目录同步语义，运行环境仍可能不受支持。本设计不把部署能力探测伪装成已经完成的验证。

## 4. 核心决策

| 主题 | 决策 |
|---|---|
| update 路径 | `updates/g{base}/{learner_id}--{attempt_uuid}.safetensors` |
| `attempt_uuid` | 保留；每次物理发布尝试使用新的 UUID |
| Learner 权限 | 只能在已经存在的 `updates/g{base}` 中创建文件，不能创建父目录 |
| 目录所有者 | 初始化器负责首批目录；Syncer 负责后续批次 |
| 批次大小 | 固定内部常量 10，不进入配置或 SQLite |
| 发布顺序 | 先持久化目录批次，再提交使相应 global version 可见的 SQL 事务 |
| 通用文件发布 | 要求父目录已经存在且不是符号链接；不得隐式 `mkdir` |
| 其他动态目录 | 通过统一的逐级创建并同步父目录的 helper 持久化 |
| 兼容策略 | 只保留新格式；不读取、不迁移、不回退到旧 update 布局 |

## 5. 必须成立的不变量

### DAN-INV-01：可见 global version 的 update 目录已经持久化

设 `K = config.sync.stop_after_outer_steps`。当 SQLite 中首次发布或在可继续接收 Learner contribution 的 `open` phase 可见：

```text
global_model.version = G，且 0 <= G < K
```

必须已经存在一个真实、非符号链接且完成目录项持久化的：

```text
updates/gG/
```

`G == K` 是终止状态；Learner 不再基于该版本发布 contribution，因此不得仅为终止版本创建 `updates/gK/`。

本不变量只约束 publication 面。Run 已进入 `error` 且 quiescent offline cleanup 完成后，它不再要求为了恢复 publication 保留空的 `updates/gG/`。这是本不变量的范围豁免，不构成任何组件的删除义务，也不需要由本不变量另行提供 cleanup 证据；受保护的 error contribution payload 及其实际父目录不得删除，该合同由 DAN-007 拥有。

### DAN-INV-02：初次引用时文件先于 SQL

任何 contribution payload path 或 global pointer 第一次进入 SQLite 前，必须依次完成：

1. 全部父目录项持久化；
2. 临时文件内容同步；
3. create-only 最终文件名发布；
4. 最终文件所在目录同步；
5. SQLite 事务提交。

步骤 1—4 任一步失败时，不得执行步骤 5。该不变量约束 publication；它不把 contribution payload path 永久定义为必须可解析的 current pointer。既有 retention 条件满足后，update 文件可以删除，而 contribution 行继续作为历史元数据保留。

### DAN-INV-03：目录创建权单一

- 初始化器和 Syncer 是 `updates/g{version}` 的唯一创建者。
- Learner、tensor codec 和通用 create-only publisher 不得创建 update 父目录。
- 清理器不得创建任何目录，也不得把缺失目录恢复为空目录。

### DAN-INV-04：一次逻辑贡献仍可对应多次物理尝试

SQLite 继续以 `(base_global_version, learner_id)` 约束逻辑 contribution。文件名中的 `attempt_uuid` 只标识物理发布尝试，不改变逻辑唯一性。

若文件发布完成而 SQL 尚未提交就崩溃，该文件是 orphan。恢复后的 Learner 使用新的 `attempt_uuid` 发布新文件，不复用、不覆盖、也不通过比较旧文件内容来决定是否继续。

## 6. update 命名空间

### 6.1 路径语法

规范路径为：

```text
updates/g{base_global_version}/{learner_id}--{attempt_uuid}.safetensors
```

约束如下：

- `base_global_version` 是非负十进制整数，目录名必须使用规范形式 `g{n}`。
- `learner_id` 继续使用现有身份校验规则。
- `attempt_uuid` 必须使用项目既有的规范 UUID 表示。
- 分隔符固定为 `--`。
- 解析清理候选时，应从文件名右侧识别规范 UUID 后缀；不得以第一次出现 `--` 的位置盲目拆分 Learner ID。
- 临时文件必须保留与最终目标文件的可追踪关系，但不得被解析为正式 artifact。

示例：

```text
updates/g17/learner-A--550e8400-e29b-41d4-a716-446655440000.safetensors
```

### 6.2 为什么保留 attempt

保留 `attempt_uuid` 的运行成本很低：它只增加短文件名和一次 UUID 生成，不增加目录层级、网络往返或 tensor 序列化。它消除了以下额外状态机：

- 固定文件名已经存在但 SQL 尚无记录时，判断该文件是本次尝试、上次 orphan 还是其他进程的结果；
- 为重用固定文件名而读取和比较大文件；
- 覆盖旧文件或引入锁、替换和冲突恢复语义。

因此，保留 attempt 比删除 attempt 更简单，也不会对训练热路径产生有意义的额外 I/O。

## 7. 10 版本批量建目录

### 7.1 批次定义

固定：

```text
UPDATE_NAMESPACE_BATCH_SIZE = 10
batch_start(v) = (v // 10) * 10
batch_end(v, K) = min(batch_start(v) + 9, K - 1)
```

当 `v >= K` 时不创建批次。

例如 `K = 27`：

```text
g0  ... g9
g10 ... g19
g20 ... g26
```

### 7.2 初始化器职责

`K` 由 resolved config 保证为正整数。初始化器在尚未公开的 staging run tree 内创建第一批：

```text
updates/g0 ... updates/g{min(9, K - 1)}
```

随后使用现有的 staging tree 同步流程，从叶子到根同步该树，再发布最终 run 根目录。第一批始终至少包含 `g0`；本设计不定义 `K == 0`，因为该值在配置边界已经无效。

Genesis global version 0 只有在第一批目录已包含 `g0` 且 staging tree 已完成同步后才可对其他进程可见。

### 7.3 Syncer 职责

Syncer 计划把 global version 从 `G - 1` 推进到目标版本 `G` 时：

1. 若 `G >= K`，无需为终止版本创建 update 目录。
2. 若 `G < K` 且 `G % 10 == 0`，在发布 global artifact 和提交 global CAS 前，创建并持久化 `gG` 到 `g{min(G + 9, K - 1)}`。
3. 若 `G < K` 且 `G % 10 != 0`，确认 `updates/gG` 已存在、是目录且不是符号链接；缺失或类型不符必须停止发布。
4. 只有相应 `updates/gG` 已满足不变量，才可使 `global_model.version = G` 在 SQLite 中可见。

这里刻意采用“发布 global version 前建目录”，而不是“发布后再建目录”。后者存在可观察竞态：Learner 可以先读到新版本，而 Syncer 在创建目录前崩溃。

### 7.4 批次 helper 的幂等性

批次 helper 必须：

- 要求 `updates/` 已经存在、是目录且不是符号链接；
- 逐个检查批次成员；已存在的真实目录视为成功，其他文件类型或符号链接视为错误；
- 只创建缺失的直接子目录，不使用递归创建；
- 在检查并补齐整个批次后，无条件同步 `updates/` 目录一次。

最后一条是恢复所必需的：如果前一个 Syncer 在创建部分目录后、同步 `updates/` 前崩溃，新 Syncer 可能看到所有目录都已经存在。无条件目录同步才能完成上一尝试未确认的持久化屏障。

## 8. 目录持久化接口

### 8.1 通用动态目录链

实现应提供一个职责单一的 helper，其语义等价于：

```python
def ensure_durable_directory_chain(
    target: Path,
    *,
    durable_ancestor: Path,
) -> None:
    """Create each missing directory below a trusted ancestor durably."""
```

契约：

1. `durable_ancestor` 必须是调用方在本次创建链开始前就已确认持久化的受信目录；它必须已经存在、是目录且不是符号链接。调用方不得把本次或前一次结果不确定的目录创建产物直接声明为 durable ancestor。对 final run root 和外部 data artifact，调用方必须从配置或运行入口拥有的既存根目录开始，并在执行记录中说明该根目录的来源。
2. `target` 必须位于该 ancestor 之下；路径逃逸必须拒绝。
3. 从 ancestor 开始逐级处理路径组件。
4. 对每个路径组件，先创建缺失目录或验证已存在组件为真实目录且不是符号链接，再无条件同步包含该组件目录项的父目录。
5. 已存在组件也必须触发上一步的父目录同步。这样，前一次尝试在 `mkdir` 成功后、父目录 `fsync` 前中断时，新尝试可以完成结果不确定的持久化屏障；仅检查“目录当前可见”不足以证明目录项已经持久化。
6. 任一步失败都向调用方返回错误，不吞掉、不降级为普通递归 `mkdir`。

实现可使用项目已有的安全目录句柄模式，以减少路径替换竞态。具体 helper 名称可以在实现设计阶段调整，但上述可观察契约不得改变。

### 8.2 create-only 文件发布

`publish_create_only_bytes` 及其等价入口必须改为：

- 前置条件：`target.parent` 已存在、是目录且不是符号链接；
- 不创建 `target.parent` 或任何祖先目录；
- 在同一父目录内写临时文件并同步文件内容；
- 使用 create-only 语义发布最终文件名；
- 同步最终文件所在目录；
- 目标已存在时明确失败，不覆盖。

目录准备与文件发布是两个分离的责任。调用方必须先完成目录持久化，文件 publisher 只负责目标目录内的原子、create-only 发布。

### 8.3 各调用点的应用

- **Update artifact：** 由初始化器或 Syncer 预建 `updates/g{base}`；Learner 只调用文件 publisher。
- **Global artifact：** 保留现有 global 路径格式；Syncer 在写权重前，用 durable-chain helper 持久化动态父链，再发布文件和提交 global CAS。
- **外部 data artifact：** 在复制或发布文件前，持久化其动态父链；目录失败时不得发布引用该路径的 metadata。
- **最终 run 根目录：** 在 staging tree 最终 rename 前，持久化最终根目录所需的父链；rename 后继续同步最终项的直接父目录。

## 9. 故障与恢复语义

| 故障点 | 重启后允许的状态 | 后续行为 |
|---|---|---|
| 初始化器在 staging tree 内建目录时崩溃 | 最终 run 根目录尚未发布 | 按既有初始化恢复规则处理 staging 内容 |
| Syncer 创建批次中途崩溃 | 部分未来目录可能存在；目标 global version 尚未提交 | 新 Syncer 幂等补齐批次，并无条件同步 `updates/` |
| 批次已同步、global commit 前崩溃 | 提前存在一批空目录 | 允许；目录可安全复用 |
| global commit 后崩溃 | 当前 `updates/gG` 已持久化 | Learner 可以直接发布 |
| Learner 发现 `updates/gG` 缺失或不安全 | 不得创建目录，不得写文件或 SQL | 报告 storage/protocol failure 并停止该次发布 |
| update 文件已发布、SQL 前崩溃 | 带旧 attempt 的 orphan 文件 | 新尝试使用新 UUID；清理器稍后删除 orphan |
| SQL 刚提交 update 文件 | 路径和全部父目录均已完成屏障 | 文件属于正式 contribution，在既有 retention 边界允许前不得按 orphan 删除 |
| retention 已使 contribution path 成为历史元数据 | SQL 行继续存在，payload 可以按当前 retention 合同删除 | 清理和分析不得再把该历史 path 当作必须存在的 current pointer |
| durable-chain helper 在 `mkdir` 后、父目录同步前中断 | 目录当前可能可见，但其目录项持久化结果不确定 | 新尝试从已确认的 durable ancestor 逐级重放验证，并无条件同步每一级父目录 |
| durable-chain helper 失败 | 相关 SQL pointer 或最终根目录尚未发布 | 传播错误，不继续提交 |

实现不得通过重新创建空目录来掩盖仍处于保护生命周期内的 artifact 或 namespace 丢失。若新格式 run 在 `open` phase 可见 global version `G<K` 时缺失当前 `updates/gG`，应视为存储完整性故障，而不是普通恢复路径。已经按 DAN-007 转为历史元数据的 finalized contribution path，以及 quiescent `error` run 在不包含任何受保护 contribution 的目录上完成 offline cleanup 后的空 namespace 缺失，不触发该规则。

## 10. 清理、扫描与安全性

update 清理逻辑必须适配扁平文件布局：

```text
updates/gN/*.safetensors
```

保护窗口和 terminal cleanup 时机继续使用 `plans/DONE/model-retention-cleanup/spec.md` 的 RET-001–RET-004；本文件改变布局与目录同步方式，不延长 payload 生命周期。

要求：

- 只扫描规范 `gN` 目录中的直接子项。
- 只把符合 `{learner_id}--{attempt_uuid}.safetensors` 的普通文件识别为正式候选。
- 使用 SQL 中记录的完整相对路径和当前 retention 生命周期判断保护关系，不根据 Learner ID 猜测。SQL 中存在 contribution path 本身不表示该文件必须永久保留。
- 临时文件和无引用的规范文件按现有保留窗口及 fencing 规则处理。
- 符号链接、目录、命名管道和其他非普通文件必须跳过并记录，不跟随。
- 版本目录只在对应 base 已越过既有保护窗口、没有受保护 artifact 且目录为空时删除；run 仍为 `open` 且 `global_model.version=G<K` 时不得删除当前 `updates/gG`。删除版本目录后同步 `updates/`。
- 不保留对旧 `{learner_id}/{attempt_uuid}.safetensors` 布局的扫描分支。

runtime cleanup、分析工具和仍需解析 artifact 的仓库维护脚本必须只接受新格式。把路径当作不透明 SQL 相对路径的代码无需额外拆分文件名。当前 global weights 及其 outer sidecar 始终是必须存在的 current artifact；contribution payload 在 publication 后按现行 retention 生命周期转为历史元数据，工具可以展示其 SQL path，但不得因此要求文件永久存在。

对只允许在 `finalized` 或 `error` 且所有 actor 已证明终止后运行的 `clean_run`，保留集合必须按 phase 分开解释：

- `finalized`：只要求并保留 current global weights 与派生 outer sidecar；terminal retention 已使 contribution path 成为历史元数据，payload 缺失合法，仍存在的 update attempt 可以作为清理候选。
- `error`：在没有独立 error-retention 合同前，保守要求并保留 current global pair 以及每个非空 SQL contribution payload path；任一引用缺失、越界或不是普通文件时拒绝 cleanup。只删除不在该集合中的 orphan、temp 或其他合格候选。

`monitor-switch-design.md` 单独拥有脚本移出 runtime package、删除专用 pytest 和输出不得位于 run root 的合同；本文件拥有该脚本的 current artifact 布局和上述 phase-sensitive retained-set 语义。

## 11. 预期接口变化

以下接口表示必须实现的责任边界，不强制逐字采用函数名：

```python
UPDATE_NAMESPACE_BATCH_SIZE = 10


class RunPaths:
    def update_directory(self, base_global_version: int) -> Path:
        """Return the pre-created directory for one contribution base."""

    def update_path(
        self,
        base_global_version: int,
        learner_id: str,
        attempt_uuid: str,
    ) -> Path:
        """Return the flat create-only update artifact path."""


def ensure_update_namespace_batch(
    paths: RunPaths,
    *,
    first_version: int,
    stop_after_outer_steps: int,
) -> None:
    """Durably prepare one bounded batch owned by the initializer or Syncer."""
```

`first_version` 只能是 10 的非负整数倍。helper 必须在内部计算并限制批次末端，不能创建 `g{stop_after_outer_steps}` 或更大的目录。

## 12. 实施顺序

文档包的 `implementation-plan.md` 按以下依赖展开 DAN 工作。每一步完成后再进入依赖它的步骤。

1. **记录输入边界：** 把本文件登记为 package 的 DAN 契约成员，并生成稳定 requirements 映射。
2. **基础路径与持久化原语：** 修改 `RunPaths`，实现 durable-chain 和 update batch helper，收紧 create-only publisher 的父目录前置条件。
3. **初始化流程：** 在 staging tree 中创建首批 update 目录，并将最终根目录和外部 data artifact 父链纳入持久化契约。
4. **Syncer 流程：** 在 global version 边界提交前准备新批次；在所有 global artifact 发布前准备其动态父链。
5. **Learner 流程：** 使用扁平文件名，并在父目录缺失时失败；保留 file-before-SQL 和新 attempt 语义。
6. **清理与工具：** 更新清理、扫描、诊断和分析路径解析，删除旧布局专用分支。
7. **测试与当前文档：** 更新既有测试所有者和当前有效的路径示例，执行受影响范围的验证和残留引用审计。

不得为了减小改动而保留新旧两套路径解析或目录创建路径。

## 13. 验收需求

### DAN-001：扁平 update 路径

所有新 update artifact 必须使用：

```text
updates/g{base}/{learner_id}--{attempt_uuid}.safetensors
```

仓库当前执行路径中不得再生成或解析 `updates/g{base}/{learner_id}/{attempt_uuid}.safetensors`。

### DAN-002：保留 attempt

每次物理发布尝试必须生成新的 `attempt_uuid`。目标文件已存在、发布失败或 file-before-SQL 窗口恢复时，不得复用或覆盖旧目标。

### DAN-003：目录所有权

初始化器负责首批 update 目录，Syncer 负责后续批次。Learner 和通用文件 publisher 不得创建 update 父目录。

### DAN-004：发布前批量持久化

对每个 `0 <= G < K`，`global_model.version = G` 首次对其他连接可见以前，`updates/gG` 必须存在并完成规定的父目录同步；在 `open` phase 中继续保留当前目录。批次固定为 10，并在末端裁剪到 `K - 1`。Quiescent `error` run 的 offline cleanup 在 publication 永久关闭后不再受本 requirement 约束；本 requirement 不要求任何组件删除 namespace，相关保留边界由 DAN-007 拥有。

### DAN-005：完整父目录链

所有协议 artifact 的动态父目录链必须通过显式 durable-chain 契约建立。调用方必须从已确认持久化的既存 ancestor 开始；无论路径组件是本次新建还是已存在，都必须同步包含该组件目录项的父目录。任一目录创建、验证或同步失败，相关文件引用、global CAS 或最终 run 根目录不得发布。

### DAN-006：publisher 前置条件

create-only publisher 必须拒绝缺失、符号链接或非目录的父路径，不得隐式递归创建目录。

### DAN-007：清理与历史引用一致性

清理器必须识别新扁平文件名，在 publication 到既有 retention 边界之间保护仍需使用的 update artifact，并清除满足当前 retention 条件的历史 payload、orphan 和 temp。SQL contribution path 只有在适用的现行 retention 合同已经结束其 payload 生命周期后才是历史元数据：`finalized` run 的 terminal-cleaned contribution 可以缺失；`error` run 在没有独立 error-retention 合同前仍保守保留全部非空 contribution path。Current global weights 与 outer sidecar 始终保留。删除文件或版本目录项后必须同步相应父目录。

### DAN-008：单一当前格式

不提供旧 update 布局迁移、兼容读取、fallback、alias 或双写。旧 run 不属于新实现的受支持输入；验证使用新初始化的 run。

### DAN-009：状态面保持不变

不得为目录批次新增 SQL 表、SQL 字段或配置项。批次大小 10 是实现常量；目录本身是命名空间，不是新的 authority 状态。

### DAN-010：效率边界

正常情况下，每 10 个 global version 最多新增一批目录创建，并对 `updates/` 执行一次目录同步。每次非边界 global 发布只需验证其目标 update 目录。保留 attempt 不得引入 artifact 内容读取、比较或额外数据库事务。

## 14. 验证要求

### 14.1 静态与单元验证

实现阶段必须先更新最接近的既有测试所有者；不得仅为本变更新建测试文件。至少覆盖：

- `tests/storage/test_publication.py`：publisher 不建父目录；缺失、符号链接和非目录父路径失败；create-only 和目录同步顺序保持成立。
- `tests/storage/test_run_initializer.py`：首批目录、`K = 1` 与 `1 < K < 10` 的末端裁剪，以及 staging tree 发布前的持久化顺序。`K == 0` 由配置测试拒绝，不是 initializer 行为。
- `tests/storage/test_data_artifact.py`：训练与 validation 外部 artifact 的动态父链从既存 cache root 逐级持久化；模拟前次尝试在 `mkdir` 后、父目录同步前中断时，重试必须重新同步已存在组件。
- `tests/test_tensor_codec.py`：新 update 路径和已存在父目录前置条件。
- `tests/test_merge.py`：global 动态父目录链在 global 文件和 SQL 发布前完成。
- `tests/runtime/test_syncer_composition.py` 与 `tests/runtime/test_syncer_fault_boundary.py`：`G = 10, 20, ...` 边界顺序、部分批次恢复和 commit 前失败。
- `tests/storage/test_publication.py` 中既有 runtime artifact cleanup 测试所有者：新文件名、orphan/temp、非普通文件和目录删除后的父目录同步。
- `tests/tools/test_analysis.py`：受影响的路径解析和展示。

根目录维护脚本 `tools/clean_run.py` 不建立专用 pytest。其当前布局解析、phase-sensitive quiescence 和输出边界由仓库范围静态检查与最小 CLI smoke 覆盖；smoke 至少证明：`finalized` 允许历史 contribution payload 缺失；quiescent `error` 在没有 error-retention 合同时仍拒绝缺失 contribution payload；两种 phase 都要求 current global pair，且脚本不得在 run root 内创建 manifest、report 或其他输出文件。

只在实际调用关系受影响时更新其他既有测试文件。

### 14.2 故障前缀验证

测试必须以可控故障点覆盖以下前缀，而不是依赖随机崩溃或 sleep：

1. 批次创建第一个目录之前；
2. 批次只创建一部分之后；
3. 批次完整但 `updates/` 同步之前；
4. `updates/` 同步之后、global SQL commit 之前；
5. update 文件发布之后、contribution SQL commit 之前；
6. 任意动态父目录创建或同步失败；
7. 前次尝试已经创建动态目录，但在同步其父目录前中断；重试看到目录已存在时仍必须完成父目录同步。

每个 publication 故障前缀必须断言：不会提交一个在首次引用时已经缺失文件或父目录的 SQL path；测试随后执行 applicable retention 时，应按 DAN-007 单独断言 finalized 历史 contribution path 可以合法失去 payload，而 error contribution 仍受保护。允许留下的额外目录或 orphan 文件可以被幂等恢复或既有清理策略处理。

### 14.3 残留引用审计

实施完成时进行仓库范围搜索，确认当前生产代码、测试、配置、脚本和当前有效文档中的旧 update 路径已被移除。历史归档记录无需为了改写历史而修改，但不得继续作为当前运行契约被入口引用。

### 14.4 运行环境

Python 测试、Ruff 和项目虚拟环境检查必须遵守仓库的 Miyabi 交互计算节点要求。本文档本身不要求提交正式训练实验；只有实现证据显示训练行为或性能路径受到更广影响时，才能按受影响范围扩大验证。

## 15. 性能与复杂度

本设计把原来的“每个 Learner、每次尝试可能创建目录”改为“每 10 个 global version 由单一 Syncer 创建一次批次”。

- 目录数量从约 `版本数 + 版本数 × Learner 数` 降为至多 `K` 个 update 版本目录。
- attempt 从目录名移入文件名，不增加目录操作。
- `attempt_uuid` 生成相对于 safetensors 序列化和文件写入可忽略，但实现不得把这一判断表述为经过基准测试的结论。
- 持久化屏障位于 global version 边界，不进入每个 Learner 的目录创建热路径。
- 如果实现引入了超出本节所述次数的重复目录同步，应在实现设计中说明实际故障场景和必要性。

## 16. 外部语义依据

- Linux `fsync(2)` 明确指出，对文件执行 `fsync()` 不必然同步包含该文件目录中的目录项；目录项需要对包含目录显式执行 `fsync()`：<https://man7.org/linux/man-pages/man2/fsync.2.html>。
- Linux `link(2)` 定义 create-only 硬链接发布在目标已存在时返回 `EEXIST`，并记录了网络文件系统在服务端故障窗口中的额外不确定性：<https://man7.org/linux/man-pages/man2/link.2.html>。
- Python `os.fsync` 和 `os.link` 分别调用原生同步与硬链接接口：<https://docs.python.org/3.13/library/os.html#os.fsync>、<https://docs.python.org/3.13/library/os.html#os.link>。

这些资料只规定底层接口语义；本文件规定 FS-DiLoCo 的调用顺序、所有权和恢复契约。

## 17. 完成条件

只有同时满足以下条件，本成员才能在 package evidence 中标记为 `PASS`：

1. DAN-001 至 DAN-010 以及 DAN-INV-01 至 DAN-INV-04 均有实现证据和对应验证证据。
2. 新初始化 run 只产生规范的扁平 update 路径。
3. 可控 publication 故障测试没有提交首次引用时已缺失的 artifact path，并且 retention 测试正确区分 finalized 历史 contribution path 与 error run 仍受保护的引用。
4. Learner 和通用 publisher 均不能隐式创建 update 父目录。
5. global、外部 data artifact 和最终 run 根目录的动态父链均遵守 durable-chain 契约。
6. 旧 update 布局的当前执行引用审计通过，未加入兼容层。
7. 执行记录明确区分静态检查、单元测试、集群运行和未执行的验证；不得把未运行的实验写成已验证。
8. 没有未记录的失败、跳过检查或剩余兼容性风险。

本成员通过不等于 package 完成。只有 `implementation-plan.md` 的最终 gate 和 `plans/workflow-v2.md` 的搬迁、审计与 finalization 要求全部满足，整个 Work ID 才能完成。
