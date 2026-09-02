"""Generate deterministic API-reference data from the current fs_diloco source tree."""

from __future__ import annotations

import argparse
import ast
import json
import subprocess
from pathlib import Path
from typing import Any, Iterable

MODULE_SUMMARIES = {
    "fs_diloco": "定义基于共享文件系统的 Decoupled DiLoCo Python 包。",
    "fs_diloco.core": "集中提供当前配置和全局版本采纳契约。",
    "fs_diloco.core.adoption_rules": "为配置加载和运行期全局版本采纳策略提供不依赖 Torch 的校验。",
    "fs_diloco.core.config": "定义 Full Protocol 的严格配置模型、加载、解析和跨字段校验。",
    "fs_diloco.core.constants": "保存文件系统 DiLoCo 原型跨模块共享的常量。",
    "fs_diloco.learner": "提供强制 fenced Learner 运行时的公开、无 Torch 启动入口。",
    "fs_diloco.modeling": "集中提供模型、数据集、参数索引和优化器实现。",
    "fs_diloco.modeling.hf_data": "从确定性 synthetic 流或只读全局制品构造可恢复批次。",
    "fs_diloco.modeling.hf_model": "构造 Hugging Face 因果语言模型和合成冒烟测试模型。",
    "fs_diloco.modeling.outer_optim": "对扁平全局参数执行显式外层优化器更新。",
    "fs_diloco.modeling.param_index": "建立确定性的可训练参数索引，并在模型参数与扁平向量之间转换。",
    "fs_diloco.modeling.training": "构造 Full Protocol Learner 使用的内层优化器和学习率调度器。",
    "fs_diloco.observability": "提供结构化进程日志和不可变 Actor 遥测。",
    "fs_diloco.observability.logging_utils": "将带有唯一 Actor 身份的运行证明写入 JSONL。",
    "fs_diloco.observability.monitor": "统一管理 Learner 与 Syncer 的可选详细诊断、验证和 W&B 输出。",
    "fs_diloco.protocol": "定义不依赖运行时和存储实现的 Full Protocol 值对象。",
    "fs_diloco.protocol._validation": "提供协议边界使用的严格、无外部依赖校验原语。",
    "fs_diloco.protocol.data_cursor": "定义索引化或物化训练数据的确定性游标和恢复状态。",
    "fs_diloco.protocol.merge": "计算 current-base contribution 的 tokens²/steps 权重并执行张量加权平均。",
    "fs_diloco.runtime": "组合 Learner 与 Syncer 进程运行时。",
    "fs_diloco.runtime.adoption": "实现 Full Learner 的全局版本采纳状态机。",
    "fs_diloco.runtime.learner": "执行已注册 Learner 的本地训练与 contribution 发布循环。",
    "fs_diloco.runtime.learner_control": "在不导入 Torch 的阶段决定 Learner 循环控制行为。",
    "fs_diloco.runtime.learner_entrypoint": "执行 Full Protocol Learner 的无 Torch 注册入口。",
    "fs_diloco.runtime.pbs_scheduler": "查询和提交容量控制使用的 PBS 作业。",
    "fs_diloco.runtime.services": "汇集 Full Protocol 运行时组合的窄职责有状态服务。",
    "fs_diloco.runtime.services.dynamic_capacity": "持久化 capacity 观测并与 PBS launch 状态对账。",
    "fs_diloco.runtime.services.merge": "提供普通 G→G+1 路径唯一的合并和发布实现。",
    "fs_diloco.runtime.services.terminal": "执行 Full Protocol 的关闭、drain 和受限最终合并。",
    "fs_diloco.runtime.syncer": "组合 fenced Syncer 的服务、合并循环和终态流程。",
    "fs_diloco.runtime.syncer_entrypoint": "验证候选身份、获取 leader lease 并启动 Syncer。",
    "fs_diloco.storage": "汇集 Full Protocol 的持久化适配器。",
    "fs_diloco.storage.allocation_local": "执行 allocation-local fence-first 进程替换。",
    "fs_diloco.storage.artifact_cleanup": "清理已 fence 且进程终止的 Learner 无引用 update。",
    "fs_diloco.storage.atomic_io": "提供原子写入、不可变发布和安全读取的文件系统原语。",
    "fs_diloco.storage.authority": "初始化 SQLite authority，并提供类型化读取与显式 fenced command。",
    "fs_diloco.storage.data_artifact": "构建或验证显式外部预处理数据制品。",
    "fs_diloco.storage.paths": "集中构造运行根目录中的规范路径。",
    "fs_diloco.storage.run_initializer": "以 crash-recoverable、no-replace 方式发布新的共享文件系统运行根目录。",
    "fs_diloco.storage.tensor_codec": "使用 Safetensors 编码并按规范路径读取权重、更新与外层状态。",
    "fs_diloco.syncer": "提供强制 fenced Syncer candidate 运行时的公开入口。",
    "fs_diloco.tools": "汇集运行初始化、检查、operator request 和清理工具。",
    "fs_diloco.tools.analysis": "通过 durable authority 检查一个当前 Full Protocol 运行。",
    "fs_diloco.tools.clean_run": "保守地筛选并删除已完成运行中的冗余输出。",
    "fs_diloco.tools.evaluation": "准备跨训练系统的评测输入，运行固定版本 lm-eval，并发布规范结果 CSV。",
    "fs_diloco.tools.init_run": "在提交 PBS Actor 前初始化不可变 Full Protocol 运行。",
    "fs_diloco.tools.launch_independent_run": "初始化运行并提交相互独立的 Full Protocol PBS Actor。",
    "fs_diloco.tools.request_terminal_close": "为 Full Protocol 运行发布一份不可变 manual-close request。",
}


MODULE_DESCRIPTIONS = {
    "fs_diloco": (
        "这是共享文件系统 Decoupled DiLoCo 原型的顶层 Python 包。"
        "它把纯协议对象、运行时编排、持久化适配器、模型训练辅助和运维工具分到各自的子包，"
        "使 Actor 只导入当前阶段需要的依赖。顶层入口不隐藏训练或存储逻辑，具体能力应从所属模块读取。"
    ),
    "fs_diloco.core": (
        "该包保存 Full Protocol 在 Actor 启动前就必须确定的核心契约，包括严格配置和全局采纳规则。"
        "这些模块尽量不依赖训练框架，使配置解析、身份校验和启动失败能够在导入 Torch 前完成。"
    ),
    "fs_diloco.core.adoption_rules": (
        "该模块集中校验 Learner 的全局版本采纳策略及其组合约束。"
        "配置加载与运行时策略构造共用这里的 Torch-free 规则，因而无效的 replace、rebase 或 prediction 配置会在启动早期被拒绝，"
        "不会等到训练循环已经运行后才暴露。"
    ),
    "fs_diloco.core.config": (
        "该模块定义 Full Protocol 唯一的 dataclass 配置模型，并把 YAML 映射严格解码为各配置分区。"
        "它拒绝未知字段和错误类型，解析 `run_id`、`shared_root` 和绝对无符号链接的 `data.cache_dir`，再统一检查训练、成员资格、扩缩容和终态的跨字段不变量。"
        "模型与数据 revision 是可选 provenance 字符串，本地路径也属于当前输入接口。"
        "最终 resolved config 以确定性 YAML 字节写入运行目录，并由 `run.json` 指向唯一 SQLite authority。"
    ),
    "fs_diloco.core.constants": (
        "该模块保存多个协议层和存储层共同使用的固定常量，例如运行目录名和制品格式标记。"
        "把这些值集中声明可以避免各 Actor 对同一路径或协议版本采用不同字面量；常量本身不执行运行期逻辑。"
    ),
    "fs_diloco.learner": (
        "这是 Full Protocol Learner 的公开、Torch-free 模块入口。"
        "它把命令行执行转交给强制执行注册与 fence 校验的 Learner entrypoint，避免调用方绕过成员资格协议直接进入训练循环。"
    ),
    "fs_diloco.modeling": (
        "该包汇集 Learner 和 Syncer 使用的模型构造、数据迭代、参数索引以及内外层优化器辅助代码。"
        "建模细节与协议、authority 和文件发布边界分离，便于在不改变分布式状态机的前提下替换模型或训练数据。"
    ),
    "fs_diloco.modeling.hf_data": (
        "该模块从确定性 synthetic 流或已经验证的只读全局 block 制品构造无限训练批次。"
        "索引化迭代器使用 Learner 对应的数据游标恢复位置和顺序，每次只复制当前 micro-batch 的 block；它不加载数据集，也不执行 tokenization。"
    ),
    "fs_diloco.modeling.hf_model": (
        "该模块分别构造真实 Hugging Face 因果语言模型和仅供 cache-miss builder 使用的 tokenizer，也提供不依赖远程制品的微型合成模型。"
        "真实 Learner 和 Syncer genesis 只使用 model loader；synthetic 数据不构造 tokenizer。"
    ),
    "fs_diloco.modeling.outer_optim": (
        "该模块在扁平全局参数向量上实现 Full Protocol 的显式外层优化器。"
        "它负责初始化、推进和序列化优化器状态，并在每次合并后根据聚合更新计算新的全局权重；输入张量与持久化状态通过明确转换函数连接。"
    ),
    "fs_diloco.modeling.param_index": (
        "该模块为可训练参数建立名称、形状、dtype 和偏移量稳定的确定性索引。"
        "Learner 与 Syncer 依靠同一索引在模型参数、扁平向量和具名张量之间转换，并在加载外部权重前验证索引匹配，防止参数顺序漂移造成静默错误。"
    ),
    "fs_diloco.modeling.training": (
        "该模块构造 Full Protocol Learner 的内层优化器和学习率调度器。"
        "它还根据完成的本地步数计算当前学习率倍率，使正常训练与恢复后的调度位置遵循同一配置契约。"
    ),
    "fs_diloco.observability": (
        "该包提供 Actor 级结构化日志与不可变遥测接口。"
        "观测记录带有运行和 Actor 身份，用于诊断进程行为，但不替代 SQLite authority 中的协议事实。"
    ),
    "fs_diloco.observability.logging_utils": (
        "该模块把 Actor 生命周期和业务事件追加写入 JSONL 日志。"
        "`ActorTelemetryWriter` 在每条记录中绑定稳定身份与时间信息，并采用显式刷新策略，使运行检查能够区分不同 Actor incarnation 的输出。"
    ),
    "fs_diloco.observability.monitor": (
        "该模块通过 `Monitor` 统一管理 Learner 与 Syncer 的可选 cycle 统计和逐 Actor JSONL。"
        "它汇总本次 merge 选中的 Learner 记录，按独立配置执行 validation，"
        "并在详细诊断与 W&B 同时启用时镜像完整 Syncer 记录；"
        "这些输出不参与 SQLite authority 决策。"
    ),
    "fs_diloco.protocol": (
        "该包定义不依赖具体运行时和存储实现的 Full Protocol 值对象。"
        "确定性数据游标、合并权重和 token 记账分别由所属模块维护；调用方应从这些模块导入具体类型。"
    ),
    "fs_diloco.protocol._validation": (
        "该内部模块提供协议对象解码时共用的严格整数校验原语。"
        "它拒绝布尔值和越界整数，且不依赖 Torch 或存储层，使当前数据游标边界对无效输入采用一致的失败行为。"
    ),
    "fs_diloco.protocol.data_cursor": (
        "该模块保存索引化或物化训练数据的确定性游标，以及 Learner 可恢复的训练位置。"
        "游标把数据遍历进度与 Learner 身份显式编码，供注册和恢复逻辑验证连续性。"
    ),
    "fs_diloco.protocol.merge": (
        "该模块实现不依赖存储层的 contribution 选择权重计算。"
        "它只根据 current-base 的 `tokens²/steps` 计算正权重、执行归一化，并对形状一致的更新张量做加权平均；持久化提交由运行时 merge service 负责。"
    ),
    "fs_diloco.runtime": (
        "该包组合 Learner 与 Syncer 的进程运行时。"
        "它把注册、训练、全局版本采纳、leader lease、合并、动态容量和终态处理连接起来，而协议类型与持久化细节仍由各自层负责。"
    ),
    "fs_diloco.runtime.adoption": (
        "该模块实现 Learner 的全局版本采纳状态机，包括 replace、rebase 和 prediction 策略。"
        "策略对象拥有各自的参考张量、carried-token 计数和发布钩子，runner 则保持固定的 hook 顺序；所有状态均为进程内临时状态，持久化事实由四张 authority 表表达。"
    ),
    "fs_diloco.runtime.learner": (
        "该模块执行已经注册的 Full Protocol Learner 训练循环。"
        "循环加载基准全局权重和恢复游标，完成内层训练与 token 记账，按配置轮询和采纳新版本，随后把 contribution 直接声明并发布到 authority。"
    ),
    "fs_diloco.runtime.learner_control": (
        "该 Torch-free 模块根据 resolved config 和持久化进度计算 Learner 循环控制决定。"
        "它负责恢复后已完成步数、inner-step 轮询时机和全局工作目标判定，使 entrypoint 能在导入训练框架前完成必要检查。"
    ),
    "fs_diloco.runtime.learner_entrypoint": (
        "该模块是 Full Protocol Learner 的 Torch-free 注册入口。"
        "它加载 current run，解析 placement 和 PBS identity，并使用 launch request 把 fresh Learner UUID 原子注册到目标 slot；只有注册成功后才延迟导入并调用实际训练循环。"
    ),
    "fs_diloco.runtime.pbs_scheduler": (
        "该模块封装动态容量服务使用的 PBS 查询与 Learner 提交操作。"
        "它解析 `qstat` 输出、规范化 job ID、把原始调度状态分类为协议可处理的观察结果，并构造带 launch request 身份的 `qsub` 命令。"
    ),
    "fs_diloco.runtime.services": (
        "该包汇集 Syncer 组合的窄职责有状态服务。"
        "动态容量、merge 和 terminal 服务都通过 fenced leader session 修改 authority，从而在 Syncer failover 后重新创建服务而不丢失持久化决定。"
    ),
    "fs_diloco.runtime.services.dynamic_capacity": (
        "该模块持久化生产性容量观察，并把 authority 中的 launch request 与 PBS 当前及历史状态对账。"
        "服务可规划扩容或替换 Learner、处理 submission uncertainty，并在替换提交前清理已 fence 旧身份的无引用 update；所有状态迁移都使用当前行状态和 revision 条件。"
    ),
    "fs_diloco.runtime.services.merge": (
        "该模块提供普通 G→G+1 路径唯一的 merge 与 publication 实现。"
        "它选择符合 quorum 和 fence 约束的 contribution，读取并校验更新张量，执行外层优化器，发布新权重与状态制品，最后通过 authority 原子提交版本。"
    ),
    "fs_diloco.runtime.services.terminal": (
        "该模块驱动 Full Protocol 在达到全局版本目标后进入最终完成流程。"
        "它先解决既有 pending launch，再冻结注册、收集 Learner 终态结果，并只在全部 slot 已解决后把最终指标写入 `run_state`；关闭期不训练、不收 contribution、也不提交全局版本。"
    ),
    "fs_diloco.runtime.syncer": (
        "该模块组合持有有效 leader lease 的 Full Protocol Syncer 主循环。"
        "它扫描当前 base 的 authority contribution、执行 staged grace、调用 merge、运行动态容量对账，并在全局版本达到目标时把控制权交给 terminal service；所有写操作受 epoch fence 保护。"
    ),
    "fs_diloco.runtime.syncer_entrypoint": (
        "该模块是 Syncer candidate 的进程入口。"
        "它加载 `config.yaml`、`run.json` 与四表 authority，竞争 leader lease，启动续租线程，并仅在持有当前 fence 时调用 `run_fenced_syncer`；失去 lease 后旧 candidate 不再拥有写权限。"
    ),
    "fs_diloco.storage": (
        "该包汇集 Full Protocol 的文件系统与 SQLite 持久化适配器。"
        "包入口刻意保持轻量，使 Learner 能在注册阶段使用路径和 authority 而不提前导入 Torch 或 Safetensors；具体适配器从所属模块导入。"
    ),
    "fs_diloco.storage.allocation_local": (
        "该模块实现 allocation-local Learner 的 fence-first 替换控制器。"
        "它先在四表 authority 中持久化旧 owner fence 和 pending request，再要求本地控制器确认旧进程退出、清理该身份的无引用 update，最后按 request ID 启动或恢复 replacement；不使用 wrapper manifest 或终止文件。"
    ),
    "fs_diloco.storage.artifact_cleanup": (
        "该模块只处理已经 fence 且由调用方证明进程终止的 Learner identity。"
        "它从完整四表快照构造已发布 contribution 的保留集，通过不跟随符号链接的目录描述符遍历精确 identity namespace，并删除其中无引用的 Safetensors attempt。"
    ),
    "fs_diloco.storage.atomic_io": (
        "该模块提供共享文件系统可见性所依赖的原子写入、create-only 发布和安全读取原语。"
        "写操作在目标目录创建临时文件、刷新内容并原子发布，同时按需要刷新目录；create-only 发布拒绝占用已有名称，读取辅助函数则区分缺失、损坏和有效 JSON。"
    ),
    "fs_diloco.storage.authority": (
        "该模块拥有 Full Protocol 唯一的可写 SQLite authority 连接及其 schema 初始化。"
        "应用代码只能通过按角色收窄的 reader 或带 leader fence 的命名 command 读取和推进四张表，不能直接执行任意 SQL；事务同时维护全局、运行、slot 和 contribution 事实。"
    ),
    "fs_diloco.storage.data_artifact": (
        "该模块定义真实数据外部 Safetensors 的固定路径、完整 header contract、同目录构建锁和 create-no-replace 发布。"
        "Compute initializer 可以复用或构建 resolved 输入；Learner 只验证同一路径及 header 后按 block index 读取，不在 run root 写入副本。"
    ),
    "fs_diloco.storage.paths": (
        "该模块集中构造一个运行根目录内所有规范路径。"
        "`RunPaths` 覆盖 config、run record、authority、global、update、diagnostics 与 Actor 日志；调用方用规范相对路径把表中引用解析回同一运行根目录。"
    ),
    "fs_diloco.storage.run_initializer": (
        "该模块通过同父目录 staging 和原子 rename 发布新的共享文件系统运行根目录。"
        "初始化器写入 `config.yaml`、`control/run.json`、四表 SQLite authority、全部 slot 和 genesis 文件，完成持久化后一次 rename 到最终路径；精确相同的完整目标可验证恢复，其他目标不会被覆盖。"
    ),
    "fs_diloco.storage.tensor_codec": (
        "该模块用 Safetensors 编码和读取全局权重、Learner 更新向量及外层优化器状态。"
        "每次读取都限制在规范 run-relative 路径并检查键名、形状、dtype 与内存参数索引；每次发布都使用唯一 attempt 路径和 create-only 文件语义。"
    ),
    "fs_diloco.syncer": (
        "这是 Full Protocol Syncer candidate 的公开入口。"
        "它把命令行执行转交给强制执行当前运行根、leader lease 和 fence 校验的 Syncer entrypoint，避免调用方绕过唯一 authority 写入者约束。"
    ),
    "fs_diloco.tools": (
        "该包提供 Full Protocol 运行生命周期的操作员控制面，而不实现训练或参数合并算法。"
        "其中的命令分别负责初始化当前运行、提交独立 PBS Actor、只读检查 durable authority，以及在终态且 Actor 静止时清理无引用 attempt。"
        "各工具共享 `config.yaml`、`run.json` 和四表 authority 身份，因此操作结果能够与确切运行绑定并接受后续审计。"
    ),
    "fs_diloco.tools.analysis": (
        "该模块从 SQLite durable authority 生成一个 Full Protocol 运行的只读状态摘要，不通过日志推断协议事实。"
        "摘要只读取 current config、run record、四张表和被表引用的文件；正式指标逐字段复制 finalized `run_state`，不查询 contribution 也不重新计算。"
    ),
    "fs_diloco.tools.clean_run": (
        "该模块为已经终态且 Actor 静止的运行生成保守清理计划，并仅在显式 `--execute` 时删除冗余输出。"
        "它要求空 leader lease、所有相关 PBS 作业的终态证据和完整 SQLite 引用集，仅把 globals/updates 下无引用的 attempt 或 staging 文件列为候选。"
        "执行前会固化 manifest 并重新检查候选文件的路径、inode、大小和修改时间；失败或部分删除也会留下可审计结果。"
    ),
    "fs_diloco.tools.evaluation": (
        "该模块把 FS-DiLoCo、DDP 和 periodic-average 的训练制品解析为统一的 `TrainingRun`，"
        "并在需要时把 FS-DiLoCo 全局权重导出为 Hugging Face checkpoint。"
        "它校验显式 lm-eval 配置和 harness 版本，保留原始结果，"
        "再将指标规范化、去重并以 create-only 方式发布 CSV。"
    ),
    "fs_diloco.tools.init_run": (
        "该模块在提交任何 PBS Actor 前创建一个与完整 resolved config 绑定的运行根目录。"
        "它在 staging 目录中写入 config、run record、四表 SQLite authority、slot 和 genesis 文件，然后通过一次原子 rename 发布最终目录；精确相同的完整目标可验证恢复，其他已有目标会被拒绝。"
    ),
    "fs_diloco.tools.launch_independent_run": (
        "该模块组合运行初始化与独立 PBS Actor 提交，是一 Syncer、多 Learner 拓扑的主要启动入口。"
        "它在创建运行前校验队列、日志目录和至少 10 分钟的 walltime，随后构造指向已发布 run root 的 `qsub` 命令，先提交 Syncer 再逐个提交 bootstrap Learner。"
        "每次 qsub 结果都会保留在返回值中；部分失败时保留已接受的 job ID，不会隐式取消已提交作业。"
    ),
    "fs_diloco.tools.request_terminal_close": (
        "该模块提供显式操作员关闭入口，但仍须先取得普通 Syncer leadership，并要求 current global 已达到配置目标。"
        "成功时直接调用与自动关闭相同的 leader-fenced preclosing transaction；不会发布控制文件、降低 quorum 或执行额外 merge。"
    ),
}


SYMBOL_DESCRIPTION_OVERRIDES = {
    "fs_diloco.tools.analysis.summarize_run": (
        "读取并验证指定 shared root 的 current config、run record 与四表 SQLite authority。"
        "函数投影 global_model、run_state、learner_slots、learner_contributions 和全部被表引用的文件；只有 finalized 状态才逐字段复制正式指标，且不从 contribution 或日志重新计算。"
    ),
    "fs_diloco.tools.analysis.assert_summary": (
        "对 `summarize_run` 结果执行命令行要求的运行后置条件检查。"
        "它按需比较全局版本、当前或终态 Learner 数量及 finalized phase；所有不匹配会被汇总到一个 `RuntimeError`，便于验证脚本一次看到完整失败原因。"
    ),
    "fs_diloco.tools.init_run.initialize_run": (
        "创建一个与完整 resolved config 绑定的 Full Protocol 运行根目录。"
        "新运行在 staging 中建立 config、run record、四表 SQLite authority、slot 与 genesis 文件，再以原子 rename 一次发布；精确相同的完整目标可验证恢复，任何对象都不会被覆盖。"
    ),
    "fs_diloco.tools.init_run._populate_staging": (
        "在尚未公开的 staging root 中建立最小不可变启动契约。"
        "函数创建 control、globals、updates、diagnostics 和 Actor 输出目录，写入 resolved config 与 run record，并初始化 SQLite schema、slot、run_state、global_model 和 genesis 文件。"
    ),
    "fs_diloco.tools.launch_independent_run.launch": (
        "解析配置并初始化运行，然后生成一个 Syncer 和配置数量 bootstrap Learner 的独立 `qsub` 命令。"
        "`submit=False` 时返回命令计划但运行根目录已经创建；`submit=True` 时先阻塞等待 compute initializer，再提交 Syncer、最后顺序提交 Learner，并把每一步结果保留在返回值中。"
        "任一步失败都会返回可审计的 failed 或 partial 状态，已被 PBS 接受的作业不会被自动取消。"
    ),
    "fs_diloco.tools.launch_independent_run._qsub": (
        "执行一个已经构造完成的 `qsub` 命令，并把返回码、标准输出、标准错误和原命令保存在提交结果中。"
        "只有进程成功且输出了 job ID 时状态才是 `submitted`；命令不可执行、PBS 拒绝或成功但缺少 job ID 都以 `failed` 结果返回，而不是丢失诊断信息。"
    ),
    "fs_diloco.tools.request_terminal_close.main": (
        "解析 shared root 与人工原因，取得普通 Syncer candidate fence，并要求 current global 精确等于 K。"
        "校验通过后直接提交与自动路径相同的 preclosing transaction，再打印 committed run_state 身份；该入口不会发布控制文件或执行 merge。"
    ),
    "fs_diloco.tools.clean_run.build_cleanup_plan": (
        "验证 current 运行根、终态四表状态、空 leader lease 和所有相关 PBS job 的明确结束证据，并在不删除文件的前提下冻结清理候选。"
        "计划先构造 global_model 与所有已发布 contribution 的完整引用集，再只选择 globals/updates 下无引用的 attempt 或 staging 常规文件。"
    ),
    "fs_diloco.tools.clean_run.execute_cleanup": (
        "执行已经冻结的 `CleanupPlan`，但先在该 run 的 diagnostics 目录发布状态为 `planned` 的新 manifest。"
        "删除前函数重新构建计划以检测 scheduler、run 或候选变化，再逐项通过目录文件描述符复核 inode、大小、mtime 和文件类型；完成或失败都会原子更新 manifest。"
    ),
    "fs_diloco.tools.clean_run.main": (
        "提供清理工具唯一的 dry-run/execute 命令行入口。"
        "默认打印候选 manifest 而不删除文件；`--execute` 必须同时提供 run diagnostics 内的新 manifest 路径。"
        "任何无法证明安全性的情况都会输出 `REFUSED` 并返回状态码 2，成功则输出确定性 JSON 结果。"
    ),
}


TOKEN_LABELS = {
    "active": "活跃状态",
    "actor": "Actor",
    "adopt": "采纳",
    "adoption": "采纳",
    "artifact": "制品",
    "audit": "审计",
    "authority": "权威状态",
    "batch": "批次",
    "binding": "绑定",
    "block": "数据块",
    "capacity": "容量",
    "checkpoint": "检查点",
    "close": "关闭",
    "command": "命令",
    "committed": "已提交版本",
    "config": "配置",
    "control": "控制状态",
    "contributor": "Contributor",
    "cursor": "游标",
    "cycle": "Cycle",
    "data": "数据",
    "dataset": "数据集",
    "descriptor": "文件描述符",
    "drain": "drain 状态",
    "dynamic": "Dynamic",
    "epoch": "Epoch",
    "fence": "Fence",
    "file": "文件",
    "global": "全局版本",
    "heartbeat": "Heartbeat",
    "identity": "身份",
    "index": "索引",
    "learner": "Learner",
    "lease": "Lease",
    "latest": "最新版本",
    "launch": "启动请求",
    "leader": "Leader",
    "log": "日志",
    "manifest": "Manifest",
    "membership": "成员资格",
    "merge": "合并",
    "model": "模型",
    "object": "对象",
    "operator": "Operator",
    "optim": "优化器状态",
    "optimizer": "优化器",
    "outer": "外层优化器",
    "param": "参数",
    "parameter": "参数",
    "path": "路径",
    "payload": "Payload",
    "policy": "策略",
    "prediction": "预测状态",
    "publication": "发布",
    "request": "请求",
    "response": "响应",
    "resume": "恢复状态",
    "run": "运行",
    "scheduler": "调度器",
    "selection": "选择批次",
    "source": "源码",
    "state": "状态",
    "syncer": "Syncer",
    "tensor": "张量",
    "terminal": "终态",
    "token": "Token",
    "tokens": "Token",
    "training": "训练",
    "update": "更新",
    "version": "版本",
    "weight": "权重",
    "weights": "权重",
}


SPECIAL_MEMBER_SUMMARIES = {
    "__init__": "初始化实例及其运行期状态。",
    "__post_init__": "在 dataclass 初始化后校验字段不变量。",
    "as_dict": "将实例编码为可序列化字典。",
    "from_dict": "从字典边界解码并校验实例。",
    "from_json": "从 JSON 边界解码并校验实例。",
    "canonical_bytes": "生成确定性的规范字节表示。",
    "stable_key": "返回用于确定性选择或索引的稳定 key。",
    "main": "实现该模块的命令行入口。",
}


def _unparse(node: ast.AST | None, *, fallback: str = "") -> str:
    """Return a compact source representation for one AST node."""

    if node is None:
        return fallback
    try:
        return ast.unparse(node)
    except (AttributeError, ValueError):
        return fallback


def _compact(value: str, *, limit: int = 220) -> str:
    """Collapse whitespace and cap generated inline source fragments."""

    collapsed = " ".join(value.split())
    return collapsed if len(collapsed) <= limit else f"{collapsed[: limit - 1]}…"


def _listed_identifiers(values: Iterable[str], *, limit: int = 6) -> str:
    """Render a bounded list of exact identifiers for a source-derived description."""

    ordered = list(dict.fromkeys(values))
    visible = ordered[:limit]
    rendered = "、".join(f"`{value}`" for value in visible)
    if len(ordered) > limit:
        rendered += f" 等 {len(ordered)} 项"
    return rendered


def _module_description(
    module_name: str,
    *,
    classes: list[dict[str, Any]],
    functions: list[dict[str, Any]],
    variables: list[dict[str, Any]],
) -> str:
    """Combine the curated module role with its current top-level symbol inventory."""

    try:
        description = MODULE_DESCRIPTIONS[module_name]
    except KeyError as exc:
        raise RuntimeError(f"missing detailed module description: {module_name}") from exc
    public_classes = [item["name"] for item in classes if item["visibility"] == "public"]
    public_functions = [item["name"] for item in functions if item["visibility"] == "public"]
    public_variables = [item["name"] for item in variables if item["visibility"] == "public"]
    inventory: list[str] = []
    if public_classes:
        inventory.append(f"公开类包括 {_listed_identifiers(public_classes)}")
    if public_functions:
        inventory.append(f"公开函数包括 {_listed_identifiers(public_functions)}")
    if public_variables:
        inventory.append(f"公开模块成员包括 {_listed_identifiers(public_variables)}")
    if inventory:
        return f"{description} 当前源码中，{'；'.join(inventory)}。"
    return description


def _module_identity(repo_root: Path, path: Path) -> tuple[str, str, bool]:
    """Resolve import name, documentation route, and package status for a source file."""

    relative = path.relative_to(repo_root).with_suffix("")
    parts = list(relative.parts)
    is_package = parts[-1] == "__init__"
    if is_package:
        parts.pop()
    module_name = ".".join(parts)
    route = "/reference/" + "/".join(parts)
    return module_name, route, is_package


def _visibility(name: str) -> str:
    """Classify a Python identifier as public, protected, or dunder."""

    if name.startswith("__") and name.endswith("__"):
        return "dunder"
    if name.startswith("_"):
        return "internal"
    return "public"


def _friendly_object(name: str) -> str:
    """Translate common identifier tokens without altering the identifier itself."""

    tokens = [item for item in name.strip("_").split("_") if item]
    translated = [TOKEN_LABELS.get(token, "") for token in tokens]
    known = [item for item in translated if item]
    if known:
        return "、".join(dict.fromkeys(known))
    return f"名为 `{name}` 的数据"


def _callable_summary(name: str, kind: str) -> str:
    """Create a conservative Chinese responsibility statement from a callable name."""

    if name in SPECIAL_MEMBER_SUMMARIES:
        return SPECIAL_MEMBER_SUMMARIES[name]
    clean = name.strip("_")
    target = _friendly_object(clean)
    prefix = clean.split("_", 1)[0]
    if kind == "property":
        return f"读取{target}。"
    if clean.endswith(("_path", "_dir", "_root")):
        return f"构造{target}的规范路径。"
    if prefix in {
        "all",
        "allows",
        "completed",
        "configured",
        "confirmed",
        "has",
        "is",
        "matching",
        "same",
        "should",
        "valid",
        "validated",
        "wants",
    }:
        return f"判定{target}是否满足当前条件。"
    actions = {
        "abandon": f"放弃并记录{target}。",
        "acknowledge": f"确认并记录{target}。",
        "acquire": f"获取{target}的当前所有权。",
        "add": f"累加或加入{target}。",
        "adjudicate": f"裁决并记录{target}的最终去向。",
        "admit": f"准入{target}并建立当前 Fence。",
        "adopt": f"采纳{target}并更新本地状态。",
        "archive": f"归档{target}。",
        "apply": f"应用{target}并推进对应状态。",
        "build": f"构建{target}。",
        "calculate": f"计算{target}。",
        "capture": f"采集并固化{target}。",
        "choose": f"选择{target}。",
        "classify": f"分类{target}。",
        "clear": f"清除{target}。",
        "claim": f"声明{target}的处理权。",
        "clean": f"清理{target}。",
        "commit": f"提交{target}并推进权威状态。",
        "complete": f"完成并记录{target}的处置。",
        "compute": f"计算{target}。",
        "configure": f"配置并校验{target}。",
        "create": f"创建{target}。",
        "decode": f"从边界表示解码并校验{target}。",
        "deduplicate": f"按内容身份去重{target}。",
        "delete": f"验证身份后删除{target}。",
        "derive": f"确定性派生{target}。",
        "dispose": f"处置{target}并记录结果。",
        "drop": f"丢弃并记录{target}。",
        "encode": f"将{target}编码为存储或传输表示。",
        "ensure": f"确保{target}满足当前不变量。",
        "execute": f"执行{target}并记录结果。",
        "fail": f"把{target}推进到失败状态。",
        "find": f"查找并校验{target}。",
        "finalize": f"完成{target}的终态处理。",
        "flatten": f"将{target}转换为确定性扁平表示。",
        "fsync": f"将{target}刷新到持久化存储。",
        "init": f"初始化{target}。",
        "initialize": f"初始化{target}。",
        "ingest": f"摄取并校验{target}。",
        "iter": f"按确定性顺序迭代{target}。",
        "load": f"读取并校验{target}。",
        "make": f"构造{target}。",
        "mark": f"更新{target}的状态标记。",
        "normalize": f"规范化{target}。",
        "on": f"处理策略生命周期中的{target}事件。",
        "open": f"打开并校验{target}。",
        "parse": f"解析并校验{target}。",
        "prepare": f"准备{target}，但不将其视为已提交事实。",
        "publish": f"发布{target}。",
        "query": f"查询并返回{target}。",
        "read": f"读取并校验{target}。",
        "rebase": f"将{target}重建到新的全局基准。",
        "reconcile": f"将{target}与权威状态对账。",
        "record": f"记录{target}。",
        "release": f"释放{target}的当前所有权。",
        "remove": f"验证身份后移除{target}。",
        "renew": f"续期{target}并保持当前 Fence。",
        "repair": f"根据不可变来源修复{target}。",
        "replace": f"替换{target}并更新相关记账。",
        "reject": f"拒绝不满足身份或格式约束的{target}。",
        "require": f"校验并返回满足约束的{target}。",
        "request": f"创建或发布{target}。",
        "resolve": f"解析{target}并生成规范结果。",
        "retire": f"退役{target}并释放其成员资格。",
        "run": f"运行{target}对应的流程。",
        "safe": f"以失败关闭方式读取或处理{target}。",
        "save": f"保存{target}。",
        "select": f"按当前约束选择{target}。",
        "snapshot": f"捕获{target}的当前不可变快照。",
        "start": f"启动{target}。",
        "stop": f"停止{target}并等待有序退出。",
        "strict": f"按严格类型规则校验并返回{target}。",
        "submit": f"向调度器提交{target}并返回结果。",
        "summarize": f"汇总{target}的当前状态。",
        "tick": f"执行一次{target}的有界协调周期。",
        "transition": f"校验并推进{target}的状态转换。",
        "unlink": f"验证所有权后删除{target}。",
        "update": f"更新并记录{target}。",
        "validate": f"校验{target}；不满足约束时抛出异常。",
        "verify": f"验证{target}的身份和结构。",
        "wait": f"等待{target}达到可继续处理的状态。",
        "weighted": f"按权重计算{target}。",
        "write": f"写入{target}。",
    }
    return actions.get(prefix, f"处理{target}；具体协作调用、返回值和失败边界由当前实现约束。")


_UNINFORMATIVE_CALLS = {
    "abs",
    "all",
    "any",
    "bool",
    "bytes",
    "dict",
    "enumerate",
    "float",
    "getattr",
    "hasattr",
    "int",
    "isinstance",
    "iter",
    "len",
    "list",
    "max",
    "min",
    "next",
    "object",
    "print",
    "range",
    "repr",
    "reversed",
    "set",
    "setattr",
    "sorted",
    "str",
    "sum",
    "super",
    "tuple",
    "type",
    "zip",
}


def _call_target(node: ast.expr) -> str | None:
    """Return the dotted name of a statically visible call target."""

    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        owner = _call_target(node.value)
        return f"{owner}.{node.attr}" if owner else node.attr
    return None


def _direct_calls(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    """Collect informative direct call targets without descending into nested callables."""

    calls: list[tuple[int, int, str]] = []
    for child in _body_nodes_without_nested(node.body):
        if not isinstance(child, ast.Call):
            continue
        target = _call_target(child.func)
        if target is None or target.split(".")[-1] in _UNINFORMATIVE_CALLS:
            continue
        calls.append((child.lineno, child.col_offset, target))
    calls.sort()
    return list(dict.fromkeys(target for _line, _column, target in calls))


def _callable_description(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    *,
    module_name: str,
    kind: str,
    owner: str | None,
    parameters: list[dict[str, Any]],
    return_annotation: str,
    raises: list[str],
) -> str:
    """Describe a callable's responsibility, contract, collaborators, and direct failures."""

    qualified_name = f"{module_name}.{owner}.{node.name}" if owner else f"{module_name}.{node.name}"
    override = SYMBOL_DESCRIPTION_OVERRIDES.get(qualified_name)
    if override is not None:
        return override
    parts = [_callable_summary(node.name, kind)]
    parameter_names = [item["name"] for item in parameters]
    if parameter_names:
        parts.append(
            f"调用契约包含 {_listed_identifiers(parameter_names)}；类型、默认值和传参方式以当前签名及下方 Parameters 表为准。"
        )
    else:
        parts.append(
            "当前签名不要求额外业务参数；实例方法的 `self` 与类方法的 `cls` 不在 Parameters 表中重复列出。"
        )
    parts.append(_return_summary(return_annotation))
    calls = _direct_calls(node)
    if calls:
        parts.append(
            f"实现直接组合 {_listed_identifiers(calls)} 完成该职责，相关下游异常会继续传给调用方。"
        )
    if raises:
        parts.append(
            f"当前函数体还会直接抛出 {_listed_identifiers(raises)}，触发条件应结合源码分支判断。"
        )
    else:
        parts.append(
            "当前函数体没有直接 `raise`；被调用函数仍可能因输入、I/O、状态或依赖错误而失败。"
        )
    return "".join(parts)


def _has_decorator(decorators: Iterable[str], name: str) -> bool:
    """Return whether an unparsed decorator names a bare or called decorator."""

    return any(
        item == name
        or item.endswith(f".{name}")
        or item.startswith(f"{name}(")
        or f".{name}(" in item
        for item in decorators
    )


def _field_summary(name: str, annotation: str, default: str | None) -> str:
    """Describe a stored value without inventing semantics absent from its declaration."""

    clean = name.strip("_")
    target = _friendly_object(clean)
    if clean.endswith("_seconds"):
        return f"保存{target}的时间边界，单位为秒。"
    if clean.endswith("_ms"):
        return f"保存{target}的时间边界，单位为毫秒。"
    if clean.endswith("_path") or clean.endswith("_root"):
        return f"保存{target}的路径。"
    if clean.startswith(("is_", "has_", "allow_", "enable_", "enabled")) or annotation == "bool":
        return f"控制或记录是否启用{target}。"
    if clean.endswith("_id") or clean == "id":
        return f"保存{target}的稳定标识。"
    if clean.endswith("_version") or clean == "version":
        return f"保存{target}的版本号。"
    if clean.endswith("_state") or clean in {"state", "status"}:
        return f"保存{target}的当前状态。"
    suffix = f"默认值为 `{default}`。" if default is not None else ""
    return f"保存{target}。{suffix}".strip()


def _parameter_summary(name: str, annotation: str, default: str | None) -> str:
    """Describe one callable parameter from its stable declaration facts."""

    if name in {"self", "cls"}:
        return "当前实例。"
    target = _friendly_object(name)
    default_text = f"省略时使用 `{default}`。" if default is not None else ""
    return f"输入的{target}。{default_text}".strip()


def _parameter_docs(arguments: ast.arguments) -> list[dict[str, Any]]:
    """Convert Python argument nodes into PyTorch-style parameter records."""

    records: list[dict[str, Any]] = []
    positional = list(arguments.posonlyargs) + list(arguments.args)
    padded_defaults: list[ast.expr | None] = [None] * (
        len(positional) - len(arguments.defaults)
    ) + list(arguments.defaults)
    for index, (argument, default_node) in enumerate(zip(positional, padded_defaults, strict=True)):
        if argument.arg in {"self", "cls"}:
            continue
        default = _unparse(default_node) if default_node is not None else None
        annotation = _unparse(argument.annotation, fallback="Any")
        kind = "positional-only" if index < len(arguments.posonlyargs) else "positional-or-keyword"
        records.append(
            {
                "name": argument.arg,
                "type": annotation,
                "default": default,
                "kind": kind,
                "description": _parameter_summary(argument.arg, annotation, default),
            }
        )
    if arguments.vararg is not None:
        annotation = _unparse(arguments.vararg.annotation, fallback="Any")
        records.append(
            {
                "name": f"*{arguments.vararg.arg}",
                "type": annotation,
                "default": None,
                "kind": "variadic-positional",
                "description": f"额外的位置参数；单项类型为 `{annotation}`。",
            }
        )
    for argument, default_node in zip(arguments.kwonlyargs, arguments.kw_defaults, strict=True):
        default = _unparse(default_node) if default_node is not None else None
        annotation = _unparse(argument.annotation, fallback="Any")
        records.append(
            {
                "name": argument.arg,
                "type": annotation,
                "default": default,
                "kind": "keyword-only",
                "description": _parameter_summary(argument.arg, annotation, default),
            }
        )
    if arguments.kwarg is not None:
        annotation = _unparse(arguments.kwarg.annotation, fallback="Any")
        records.append(
            {
                "name": f"**{arguments.kwarg.arg}",
                "type": annotation,
                "default": None,
                "kind": "variadic-keyword",
                "description": f"额外的关键字参数；值类型为 `{annotation}`。",
            }
        )
    return records


def _callable_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """Render a callable signature without copying its implementation body."""

    prefix = "async " if isinstance(node, ast.AsyncFunctionDef) else ""
    returns = _unparse(node.returns)
    suffix = f" -> {returns}" if returns else ""
    return f"{prefix}{node.name}({_unparse(node.args)}){suffix}"


def _body_nodes_without_nested(nodes: Iterable[ast.stmt]) -> Iterable[ast.AST]:
    """Yield body nodes while excluding nested callable and class implementations."""

    pending: list[ast.AST] = list(nodes)
    while pending:
        current = pending.pop()
        yield current
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        pending.extend(ast.iter_child_nodes(current))


def _direct_raises(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    """Collect exceptions raised directly by one callable body."""

    names: list[str] = []
    for child in _body_nodes_without_nested(node.body):
        if not isinstance(child, ast.Raise):
            continue
        if child.exc is None:
            name = "当前异常"
        elif isinstance(child.exc, ast.Call):
            name = _unparse(child.exc.func, fallback="动态异常")
        else:
            name = _unparse(child.exc, fallback="动态异常")
        if name not in names:
            names.append(name)
    return names


def _return_summary(annotation: str) -> str:
    """Create a conservative return-value explanation from one annotation."""

    if not annotation or annotation == "None":
        return "无返回值；成功时仅完成对应状态变更。"
    if annotation == "bool":
        return "返回布尔判定结果。"
    if "Path" in annotation:
        return f"返回 `{annotation}` 类型的规范路径结果。"
    return f"返回 `{annotation}` 类型的结果。"


def _callable_doc(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    *,
    module_name: str,
    owner: str | None = None,
) -> dict[str, Any]:
    """Build a complete documentation record for a function or method."""

    decorators = [_unparse(item) for item in node.decorator_list]
    kind = "method" if owner else "function"
    if any(item == "property" or item.endswith(".property") for item in decorators):
        kind = "property"
    elif any(item == "classmethod" or item.endswith(".classmethod") for item in decorators):
        kind = "classmethod"
    elif any(item == "staticmethod" or item.endswith(".staticmethod") for item in decorators):
        kind = "staticmethod"
    return_annotation = _unparse(
        node.returns,
        fallback="None" if node.name in {"__init__", "__post_init__"} else "Any",
    )
    parameters = _parameter_docs(node.args)
    raises = _direct_raises(node)
    return {
        "name": node.name,
        "qualifiedName": f"{owner}.{node.name}" if owner else node.name,
        "kind": kind,
        "visibility": _visibility(node.name),
        "signature": _callable_signature(node),
        "summary": _callable_summary(node.name, kind),
        "description": _callable_description(
            node,
            module_name=module_name,
            kind=kind,
            owner=owner,
            parameters=parameters,
            return_annotation=return_annotation,
            raises=raises,
        ),
        "docstring": ast.get_docstring(node, clean=True),
        "parameters": parameters,
        "returns": {"type": return_annotation, "description": _return_summary(return_annotation)},
        "raises": raises,
        "decorators": decorators,
        "line": node.lineno,
        "endLine": node.end_lineno or node.lineno,
    }


def _assignment_records(node: ast.Assign | ast.AnnAssign, *, kind: str) -> list[dict[str, Any]]:
    """Convert simple name assignments into module or class member records."""

    targets: list[ast.expr]
    value: ast.expr | None
    annotation: ast.expr | None = None
    if isinstance(node, ast.AnnAssign):
        targets = [node.target]
        value = node.value
        annotation = node.annotation
    else:
        targets = list(node.targets)
        value = node.value
    records: list[dict[str, Any]] = []
    for target in targets:
        names: list[str] = []
        if isinstance(target, ast.Name):
            names = [target.id]
        elif isinstance(target, (ast.Tuple, ast.List)):
            names = [item.id for item in target.elts if isinstance(item, ast.Name)]
        for name in names:
            value_text = _compact(_unparse(value)) if value is not None else None
            annotation_text = _unparse(annotation, fallback="Any")
            records.append(
                {
                    "name": name,
                    "kind": kind,
                    "visibility": _visibility(name),
                    "type": annotation_text,
                    "default": value_text,
                    "summary": _field_summary(name, annotation_text, value_text),
                    "line": node.lineno,
                }
            )
    return records


def _instance_fields(node: ast.ClassDef) -> list[dict[str, Any]]:
    """Collect instance attributes assigned through self inside __init__."""

    initializer = next(
        (
            item
            for item in node.body
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == "__init__"
        ),
        None,
    )
    if initializer is None:
        return []
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for child in _body_nodes_without_nested(initializer.body):
        target: ast.expr | None = None
        value: ast.expr | None = None
        annotation: ast.expr | None = None
        if isinstance(child, ast.Assign) and len(child.targets) == 1:
            target = child.targets[0]
            value = child.value
        elif isinstance(child, ast.AnnAssign):
            target = child.target
            value = child.value
            annotation = child.annotation
        if not (
            isinstance(target, ast.Attribute)
            and isinstance(target.value, ast.Name)
            and target.value.id == "self"
            and target.attr not in seen
        ):
            continue
        seen.add(target.attr)
        value_text = _compact(_unparse(value)) if value is not None else None
        annotation_text = _unparse(annotation, fallback="Any")
        records.append(
            {
                "name": target.attr,
                "kind": "instance-field",
                "visibility": _visibility(target.attr),
                "type": annotation_text,
                "default": value_text,
                "summary": _field_summary(target.attr, annotation_text, value_text),
                "line": child.lineno,
            }
        )
    return records


def _class_description(
    node: ast.ClassDef,
    *,
    module_name: str,
    summary: str,
    bases: list[str],
    decorators: list[str],
    fields: list[dict[str, Any]],
    methods: list[dict[str, Any]],
) -> str:
    """Describe one class from its kind, inheritance, state, and callable surface."""

    qualified_name = f"{module_name}.{node.name}"
    override = SYMBOL_DESCRIPTION_OVERRIDES.get(qualified_name)
    if override is not None:
        return override
    is_dataclass = _has_decorator(decorators, "dataclass")
    is_enum = any(item.endswith("Enum") for item in bases)
    is_protocol = any(item.endswith("Protocol") for item in bases)
    is_error = node.name.endswith(("Error", "Exception")) or any(
        item.endswith(("Error", "Exception")) for item in bases
    )
    parts = [summary]
    if is_error:
        inheritance = _listed_identifiers(bases) if bases else "Python 异常基类"
        parts.append(f"该异常继承自 {inheritance}，调用方可据此区分该失败条件与其他运行时错误。")
    elif is_enum:
        member_names = [item["name"] for item in fields]
        if member_names:
            parts.append(
                f"枚举成员由类体中的 {_listed_identifiers(member_names)} 给出，wire boundary 使用这些精确值表达状态或动作。"
            )
        else:
            parts.append("枚举的精确成员和值以当前类体声明为准，解码边界不会接受未声明值。")
    elif is_protocol:
        method_names = [item["name"] for item in methods if item["visibility"] == "public"]
        parts.append(
            "该 Protocol 以结构化接口约束实现对象。"
            + (
                f"实现需要提供 {_listed_identifiers(method_names)}。"
                if method_names
                else "所需成员以当前类体签名为准。"
            )
        )
    elif is_dataclass:
        field_names = [item["name"] for item in fields]
        parts.append(
            f"该 dataclass 将 {_listed_identifiers(field_names)} 固化为结构化状态。"
            if field_names
            else "该 dataclass 不额外声明字段，完整结构由继承关系决定。"
        )
    elif bases:
        parts.append(
            f"该实现继承 {_listed_identifiers(bases)}，并在当前类体中集中维护下列状态和操作。"
        )
    else:
        parts.append("该实现把相关运行期状态与操作封装在同一对象边界内。")
    field_names = [item["name"] for item in fields]
    method_names = [item["name"] for item in methods]
    if field_names:
        parts.append(
            f"对象保存 {_listed_identifiers(field_names)}；各字段的类型、默认值和可见性见成员表。"
        )
    if method_names:
        parts.append(
            f"行为入口包括 {_listed_identifiers(method_names)}；每个方法的参数、返回值和直接异常在下方独立说明。"
        )
    elif not is_error and not is_enum:
        parts.append("当前类体不声明额外方法，行为由数据字段或基类契约决定。")
    return "".join(parts)


def _class_doc(node: ast.ClassDef, *, module_name: str) -> dict[str, Any]:
    """Build a complete documentation record for a top-level class."""

    decorators = [_unparse(item) for item in node.decorator_list]
    bases = [_unparse(item) for item in node.bases]
    class_fields: list[dict[str, Any]] = []
    methods: list[dict[str, Any]] = []
    for child in node.body:
        if isinstance(child, (ast.Assign, ast.AnnAssign)):
            class_fields.extend(_assignment_records(child, kind="class-field"))
        elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            methods.append(_callable_doc(child, module_name=module_name, owner=node.name))
    known = {item["name"] for item in class_fields}
    class_fields.extend(item for item in _instance_fields(node) if item["name"] not in known)
    is_dataclass = _has_decorator(decorators, "dataclass")
    is_enum = any(item.endswith("Enum") for item in bases)
    is_error = node.name.endswith(("Error", "Exception")) or any(
        item.endswith(("Error", "Exception")) for item in bases
    )
    if is_error:
        summary = f"表示 `{node.name}` 对应的失败条件。"
    elif is_enum:
        summary = f"定义 `{node.name}` 支持的状态或动作枚举值。"
    elif is_dataclass:
        summary = f"表示 `{node.name}` 结构化值，并集中保存下列字段。"
    else:
        summary = f"封装 `{node.name}` 的状态与操作。"
    signature = f"class {node.name}"
    if bases:
        signature += f"({', '.join(bases)})"
    return {
        "name": node.name,
        "kind": "class",
        "visibility": _visibility(node.name),
        "signature": signature,
        "summary": summary,
        "description": _class_description(
            node,
            module_name=module_name,
            summary=summary,
            bases=bases,
            decorators=decorators,
            fields=class_fields,
            methods=methods,
        ),
        "docstring": ast.get_docstring(node, clean=True),
        "bases": bases,
        "decorators": decorators,
        "fields": class_fields,
        "methods": methods,
        "line": node.lineno,
        "endLine": node.end_lineno or node.lineno,
    }


def _resolve_import(module_name: str, is_package: bool, node: ast.ImportFrom) -> str:
    """Resolve one relative import to its absolute module name."""

    if node.level == 0:
        return node.module or ""
    package = module_name if is_package else module_name.rpartition(".")[0]
    parts = package.split(".") if package else []
    trim = max(node.level - 1, 0)
    if trim:
        parts = parts[:-trim]
    if node.module:
        parts.extend(node.module.split("."))
    return ".".join(parts)


def _raw_dependencies(tree: ast.Module, *, module_name: str, is_package: bool) -> list[str]:
    """Collect fs_diloco import targets from module-level and deferred imports."""

    values: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            values.update(alias.name for alias in node.names if alias.name.startswith("fs_diloco"))
        elif isinstance(node, ast.ImportFrom):
            resolved = _resolve_import(module_name, is_package, node)
            if resolved.startswith("fs_diloco"):
                values.add(resolved)
    values.discard(module_name)
    return sorted(values)


def _module_record(repo_root: Path, path: Path) -> dict[str, Any]:
    """Parse one source file into a module documentation record."""

    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    module_name, route, is_package = _module_identity(repo_root, path)
    classes: list[dict[str, Any]] = []
    functions: list[dict[str, Any]] = []
    variables: list[dict[str, Any]] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            classes.append(_class_doc(node, module_name=module_name))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.append(_callable_doc(node, module_name=module_name))
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            variables.extend(_assignment_records(node, kind="module-variable"))
    exports: list[str] = []
    for item in variables:
        if item["name"] == "__all__" and item["default"]:
            try:
                parsed = ast.literal_eval(item["default"])
            except (SyntaxError, ValueError):
                parsed = []
            if isinstance(parsed, (list, tuple)) and all(
                isinstance(value, str) for value in parsed
            ):
                exports = list(parsed)
    relative_path = path.relative_to(repo_root).as_posix()
    return {
        "module": module_name,
        "route": route,
        "sourcePath": relative_path,
        "isPackage": is_package,
        "visibility": "internal"
        if any(part.startswith("_") for part in module_name.split("."))
        else "public",
        "summary": MODULE_SUMMARIES[module_name],
        "description": _module_description(
            module_name,
            classes=classes,
            functions=functions,
            variables=variables,
        ),
        "docstring": ast.get_docstring(tree, clean=True),
        "exports": exports,
        "variables": variables,
        "classes": classes,
        "functions": functions,
        "rawDependencies": _raw_dependencies(tree, module_name=module_name, is_package=is_package),
        "dependencies": [],
        "usedBy": [],
        "lineCount": len(source.splitlines()),
    }


def _source_revision(repo_root: Path) -> str:
    """Return the latest commit that changed the documented Python source tree."""

    return subprocess.run(
        ["git", "log", "-1", "--format=%H", "--", "fs_diloco"],
        cwd=repo_root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _link_dependencies(modules: list[dict[str, Any]]) -> None:
    """Resolve import targets to documented modules and populate reverse users."""

    by_name = {item["module"]: item for item in modules}
    names = sorted(by_name, key=len, reverse=True)
    for item in modules:
        resolved: set[str] = set()
        for target in item.pop("rawDependencies"):
            match = next(
                (name for name in names if target == name or target.startswith(f"{name}.")),
                None,
            )
            if match is not None and match != item["module"]:
                resolved.add(match)
        item["dependencies"] = sorted(resolved)
    for item in modules:
        for dependency in item["dependencies"]:
            by_name[dependency]["usedBy"].append(item["module"])
    for item in modules:
        item["usedBy"].sort()


def _statistics(modules: list[dict[str, Any]]) -> dict[str, int]:
    """Count documented modules and member kinds for coverage reporting."""

    classes = sum(len(item["classes"]) for item in modules)
    functions = sum(len(item["functions"]) for item in modules)
    methods = sum(len(class_item["methods"]) for item in modules for class_item in item["classes"])
    fields = sum(len(class_item["fields"]) for item in modules for class_item in item["classes"])
    variables = sum(len(item["variables"]) for item in modules)
    return {
        "modules": len(modules),
        "packages": sum(bool(item["isPackage"]) for item in modules),
        "classes": classes,
        "functions": functions,
        "methods": methods,
        "fields": fields,
        "variables": variables,
        "symbols": classes + functions + methods + fields + variables,
    }


def _write_index(path: Path, modules: list[dict[str, Any]], stats: dict[str, int]) -> None:
    """Write the lightweight client-side module index used by search and navigation."""

    records = [
        {
            "module": item["module"],
            "route": item["route"],
            "summary": item["summary"],
            "isPackage": item["isPackage"],
            "visibility": item["visibility"],
            "package": item["module"] if item["isPackage"] else item["module"].rpartition(".")[0],
            "counts": {
                "classes": len(item["classes"]),
                "functions": len(item["functions"]),
                "methods": sum(len(class_item["methods"]) for class_item in item["classes"]),
            },
        }
        for item in modules
    ]
    payload = json.dumps(records, ensure_ascii=False, indent=2)
    stats_payload = json.dumps(stats, ensure_ascii=False, indent=2)
    path.write_text(
        "// Generated by scripts/generate_reference.py; do not edit manually.\n"
        f"export const apiModuleIndex = {payload} as const;\n\n"
        f"export const apiReferenceStats = {stats_payload} as const;\n",
        encoding="utf-8",
    )


def generate(repo_root: Path, site_root: Path) -> dict[str, int]:
    """Generate full and lightweight reference artifacts for one repository checkout."""

    source_root = repo_root / "fs_diloco"
    source_paths = sorted(source_root.rglob("*.py"))
    module_names = {_module_identity(repo_root, path)[0] for path in source_paths}
    if module_names != set(MODULE_SUMMARIES) or module_names != set(MODULE_DESCRIPTIONS):
        missing = sorted(
            (module_names - set(MODULE_SUMMARIES)) | (module_names - set(MODULE_DESCRIPTIONS))
        )
        stale = sorted((set(MODULE_SUMMARIES) | set(MODULE_DESCRIPTIONS)) - module_names)
        raise RuntimeError(
            f"module documentation coverage mismatch: missing={missing}, stale={stale}"
        )
    modules = [_module_record(repo_root, path) for path in source_paths]
    routes = [item["route"] for item in modules]
    if len(routes) != len(set(routes)):
        raise RuntimeError("reference routes must be unique")
    _link_dependencies(modules)
    stats = _statistics(modules)
    manifest = {
        "schemaVersion": 3,
        "sourceRevision": _source_revision(repo_root),
        "stats": stats,
        "modules": modules,
    }
    data_dir = site_root / "app" / "reference-data"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "api-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    _write_index(data_dir / "api-index.ts", modules, stats)
    return stats


def main() -> None:
    """Parse command-line paths and generate the checked-in reference artifacts."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--site-root", type=Path, default=Path(__file__).resolve().parents[1])
    arguments = parser.parse_args()
    stats = generate(arguments.repo_root.resolve(), arguments.site_root.resolve())
    print(json.dumps(stats, sort_keys=True))


if __name__ == "__main__":
    main()
