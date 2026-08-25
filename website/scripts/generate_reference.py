"""Generate deterministic API-reference data from the current fs_diloco source tree."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any, Iterable

MODULE_SUMMARIES = {
    "fs_diloco": "定义基于共享文件系统的 Decoupled DiLoCo Python 包。",
    "fs_diloco.core": "集中提供配置、运行描述符和制品版本契约。",
    "fs_diloco.core.adoption_rules": "为配置加载和运行期全局版本采纳策略提供不依赖 Torch 的校验。",
    "fs_diloco.core.config": "定义 Full Protocol 的严格配置模型、加载、解析和跨字段校验。",
    "fs_diloco.core.constants": "保存文件系统 DiLoCo 原型跨模块共享的常量。",
    "fs_diloco.core.run_descriptor": "读取并验证最小不可变运行描述符和配置身份。",
    "fs_diloco.learner": "提供强制 fenced Learner 运行时的公开、无 Torch 启动入口。",
    "fs_diloco.modeling": "集中提供模型、数据集、参数索引和优化器实现。",
    "fs_diloco.modeling.hf_data": "从确定性 synthetic 流或只读全局制品构造可恢复批次。",
    "fs_diloco.modeling.hf_identity": "拒绝不满足不可变身份要求的 Hugging Face 本地引用。",
    "fs_diloco.modeling.hf_model": "构造 Hugging Face 因果语言模型和合成冒烟测试模型。",
    "fs_diloco.modeling.outer_optim": "对扁平全局参数执行显式外层优化器更新。",
    "fs_diloco.modeling.param_index": "建立确定性的可训练参数索引，并在模型参数与扁平向量之间转换。",
    "fs_diloco.modeling.training": "构造 Full Protocol Learner 使用的内层优化器和学习率调度器。",
    "fs_diloco.observability": "提供结构化进程日志和不可变 Actor 遥测。",
    "fs_diloco.observability.logging_utils": "将带有唯一 Actor 身份的运行证明写入 JSONL。",
    "fs_diloco.protocol": "定义不依赖运行时和存储实现的 Full Protocol 值对象。",
    "fs_diloco.protocol._validation": "提供协议边界使用的严格、无外部依赖校验原语。",
    "fs_diloco.protocol.authority": "定义跨越 authority 边界的类型化应用对象。",
    "fs_diloco.protocol.contributor": "定义唯一的 contributor fence 和固定 stream-pool membership scope。",
    "fs_diloco.protocol.cycle_receipt": "定义 CycleReceipt 的严格序列化边界。",
    "fs_diloco.protocol.data_cursor": "定义索引化或物化训练数据的确定性游标和恢复状态。",
    "fs_diloco.protocol.merge": "计算 proposal 的 token/陈旧度权重并执行张量加权平均。",
    "fs_diloco.protocol.proposal": "定义 FullUpdateProposal 的严格序列化边界。",
    "fs_diloco.protocol.scheduler": "定义 scheduler uncertainty 状态和 operator request 边界。",
    "fs_diloco.protocol.token_accounting": "执行 Learner segment 与 authority token 的确定性记账。",
    "fs_diloco.runtime": "组合 Learner 与 Syncer 进程运行时。",
    "fs_diloco.runtime.adoption": "实现 Full Learner 的全局版本采纳状态机。",
    "fs_diloco.runtime.learner": "执行通过 admission 后的 Full Protocol 本地训练循环。",
    "fs_diloco.runtime.learner_control": "在不导入 Torch 的阶段决定 Learner 循环控制行为。",
    "fs_diloco.runtime.learner_entrypoint": "执行 Full Protocol Learner 的无 Torch admission 入口。",
    "fs_diloco.runtime.pbs_scheduler": "查询和提交容量控制使用的 PBS 作业。",
    "fs_diloco.runtime.services": "汇集 Full Protocol 运行时组合的窄职责有状态服务。",
    "fs_diloco.runtime.services.dynamic_capacity": "持久化 capacity 观测并与 PBS launch 状态对账。",
    "fs_diloco.runtime.services.maintenance": "执行带 fence 的在线归档、压缩和身份校验制品清理。",
    "fs_diloco.runtime.services.merge": "为正常路径与终态路径提供唯一的合并和发布实现。",
    "fs_diloco.runtime.services.terminal": "执行 Full Protocol 的关闭、drain 和受限最终合并。",
    "fs_diloco.runtime.syncer": "组合 fenced Syncer 的服务、合并循环和终态流程。",
    "fs_diloco.runtime.syncer_entrypoint": "验证候选身份、获取 leader lease 并启动 Syncer。",
    "fs_diloco.storage": "汇集 Full Protocol 的持久化适配器。",
    "fs_diloco.storage.admission": "在 Learner 导入 Torch 前提供文件系统 admission 请求和响应边界。",
    "fs_diloco.storage.allocation_local": "验证 allocation-local wrapper 和终止回执身份。",
    "fs_diloco.storage.artifact_policy": "分类版本化运行制品并限制通用清理范围。",
    "fs_diloco.storage.atomic_io": "提供原子写入、不可变发布和安全读取的文件系统原语。",
    "fs_diloco.storage.audit_archive": "发布不可变 authority 审计批次并执行离线去重。",
    "fs_diloco.storage.authority": "初始化 SQLite authority，并提供类型化读取与显式 fenced command。",
    "fs_diloco.storage.control": "发布 epoch-scoped 控制对象；固定路径只作为可修复缓存。",
    "fs_diloco.storage.data_artifact": "构建、验证并绑定全局内容寻址预处理数据制品。",
    "fs_diloco.storage.leader_lease": "定义 leader lease 值对象和过期 fencing 错误。",
    "fs_diloco.storage.object_store": "按 authority 内容身份消费不可变制品。",
    "fs_diloco.storage.paths": "集中构造运行根目录中的规范路径。",
    "fs_diloco.storage.run_initializer": "以 crash-recoverable、no-replace 方式发布新的共享文件系统运行根目录。",
    "fs_diloco.storage.tensor_codec": "使用 Safetensors 编码并按内容身份读取全局权重、更新向量与外层优化器状态。",
    "fs_diloco.storage.tensor_identity": "提供不依赖存储和建模层的底层张量身份计算。",
    "fs_diloco.storage.terminal_request": "发布和读取 operator 发起的不可变终态关闭请求。",
    "fs_diloco.syncer": "提供强制 fenced Syncer candidate 运行时的公开入口。",
    "fs_diloco.tools": "汇集运行初始化、检查、operator request 和清理工具。",
    "fs_diloco.tools.analysis": "通过 durable authority 检查一个当前 Full Protocol 运行。",
    "fs_diloco.tools.clean_run": "保守地筛选并删除已完成运行中的冗余输出。",
    "fs_diloco.tools.init_run": "在提交 PBS Actor 前初始化不可变 Full Protocol 运行。",
    "fs_diloco.tools.launch_independent_run": "初始化运行并提交相互独立的 Full Protocol PBS Actor。",
    "fs_diloco.tools.request_terminal_close": "为 Full Protocol 运行发布一份不可变 manual-close request。",
    "fs_diloco.tools.resolve_scheduler_uncertainty": "创建用于解决 scheduler uncertainty 的不可变 operator request。",
}


MODULE_DESCRIPTIONS = {
    "fs_diloco": (
        "这是共享文件系统 Decoupled DiLoCo 原型的顶层 Python 包。"
        "它把纯协议对象、运行时编排、持久化适配器、模型训练辅助和运维工具分到各自的子包，"
        "使 Actor 只导入当前阶段需要的依赖。顶层入口不隐藏训练或存储逻辑，具体能力应从所属模块读取。"
    ),
    "fs_diloco.core": (
        "该包保存 Full Protocol 在 Actor 启动前就必须确定的核心契约，包括严格配置、全局采纳规则和不可变运行描述符。"
        "这些模块尽量不依赖训练框架，使配置解析、身份校验和启动失败能够在导入 Torch 前完成。"
    ),
    "fs_diloco.core.adoption_rules": (
        "该模块集中校验 Learner 的全局版本采纳策略及其组合约束。"
        "配置加载与运行时策略构造共用这里的 Torch-free 规则，因而无效的 replace、rebase 或 prediction 配置会在启动早期被拒绝，"
        "不会等到训练循环已经运行后才暴露。"
    ),
    "fs_diloco.core.config": (
        "该模块定义 Full Protocol 唯一的 dataclass 配置模型，并把 YAML 映射严格解码为各配置分区。"
        "它拒绝未知字段和错误类型，解析 `run_id`、`shared_root` 和绝对无符号链接的 `data.cache_dir`，再统一检查训练、成员资格、扩缩容、终态和输入 revision 的跨字段不变量。"
        "最终 resolved config 以确定性 YAML 字节写入运行目录，并参与运行身份哈希。"
    ),
    "fs_diloco.core.constants": (
        "该模块保存多个协议层和存储层共同使用的固定常量，例如运行目录名、描述符版本及制品格式标记。"
        "把这些值集中声明可以避免各 Actor 对同一路径或协议版本采用不同字面量；常量本身不执行运行期逻辑。"
    ),
    "fs_diloco.core.run_descriptor": (
        "该模块读取 Actor 启动所需的最小不可变运行描述符，并恢复与其绑定的 resolved config 和 authority 身份。"
        "加载过程校验描述符字段、自哈希、共享根目录、配置内容哈希和可选的期望 descriptor SHA-256；任一身份不一致都会在 Actor 打开可写状态前失败。"
    ),
    "fs_diloco.learner": (
        "这是 Full Protocol Learner 的公开、Torch-free 模块入口。"
        "它把命令行执行转交给强制执行 admission 与 fence 校验的 Learner entrypoint，避免调用方绕过成员资格协议直接进入训练循环。"
    ),
    "fs_diloco.modeling": (
        "该包汇集 Learner 和 Syncer 使用的模型构造、数据迭代、参数索引以及内外层优化器辅助代码。"
        "建模细节与协议、authority 和文件发布边界分离，便于在不改变分布式状态机的前提下替换模型或训练数据。"
    ),
    "fs_diloco.modeling.hf_data": (
        "该模块从确定性 synthetic 流或已经验证的只读全局 block 制品构造无限训练批次。"
        "索引化迭代器使用 contributor 对应的数据游标恢复位置和顺序，每次只复制当前 micro-batch 的 block；它不加载数据集，也不执行 tokenization。"
    ),
    "fs_diloco.modeling.hf_identity": (
        "该模块执行 Hugging Face 输入引用的失败关闭身份检查。"
        "当前协议只接受能够由不可变 Hub revision 约束的模型和数据来源；未被 descriptor 内容身份覆盖的本地路径会被明确拒绝。"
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
    "fs_diloco.protocol": (
        "该包定义不依赖具体运行时和存储实现的 Full Protocol 值对象。"
        "序列化边界、成员 fence、proposal、receipt、调度器状态和 token 记账分别由所属模块维护；调用方应从这些模块导入具体类型。"
    ),
    "fs_diloco.protocol._validation": (
        "该内部模块提供协议对象解码时共用的严格校验原语。"
        "它检查 JSON 对象形状、重复字段、数值类型、安全 identity、UUID 和 SHA-256，且不依赖 Torch 或存储层，"
        "使所有 wire boundary 对无效输入采用一致的失败行为。"
    ),
    "fs_diloco.protocol.authority": (
        "该模块定义应用代码与 SQLite authority 交换的类型化状态对象。"
        "其中包括 proposal 处置、选择批次、publication intent、contributor progress、token ledger 和终态对象；这些类型表达协议事实，但不直接执行 SQL。"
    ),
    "fs_diloco.protocol.contributor": (
        "该模块定义 Full Protocol 唯一的 contributor fence 与固定 stream-pool 范围。"
        "`ContributorFence` 将逻辑 stream 与具体 Learner incarnation 绑定，`MembershipScope` 则校验 stream ID 的合法范围，防止重启实例沿用失效身份。"
    ),
    "fs_diloco.protocol.cycle_receipt": (
        "该模块定义 Learner 每个上传周期的严格 `CycleReceipt` wire boundary。"
        "它校验处理、有效、丢弃和继承 token 的守恒关系，并为 receipt ID、contributor namespace 与规范相对路径提供确定性派生函数。"
    ),
    "fs_diloco.protocol.data_cursor": (
        "该模块保存索引化或物化训练数据的确定性游标，以及 contributor 可恢复的训练位置。"
        "游标把数据遍历进度与 contributor 身份显式编码，供 Learner admission 和恢复逻辑验证连续性。"
    ),
    "fs_diloco.protocol.merge": (
        "该模块实现不依赖存储层的 proposal 选择权重计算。"
        "它根据 token 数和全局版本陈旧度计算正权重、执行归一化，并对形状一致的更新张量做加权平均；持久化提交由运行时 merge service 负责。"
    ),
    "fs_diloco.protocol.proposal": (
        "该模块定义 Learner 发布的 `FullUpdateProposal` 严格 wire boundary。"
        "对象校验 contributor fence、base version、token 统计、张量身份与相对路径，并提供规范更新路径，避免 authority 接受字段不完整或越界的 proposal。"
    ),
    "fs_diloco.protocol.scheduler": (
        "该模块描述 PBS launch 的不确定状态和操作员决策边界。"
        "`SchedulerOperatorRequest` 把动作、目标 launch、期望状态哈希和证据绑定为不可变请求；状态哈希用作 compare-and-swap fence，防止人工决定覆盖已经变化的调度事实。"
    ),
    "fs_diloco.protocol.token_accounting": (
        "该模块在 Learner 进程内确定性记录一个上传周期跨越的训练 segment 与 token 去向。"
        "`TrainingSegmentAccumulator` 区分已处理、仍有效、本地丢弃和由 rebase/prediction 保留的工作，并生成 proposal 或 receipt 所需的守恒快照；它不访问文件系统或训练框架。"
    ),
    "fs_diloco.runtime": (
        "该包组合 Learner 与 Syncer 的进程运行时。"
        "它把 admission、训练、全局版本采纳、leader lease、合并、动态容量、维护和终态处理连接起来，而协议类型与持久化细节仍由各自层负责。"
    ),
    "fs_diloco.runtime.adoption": (
        "该模块实现 Learner 的全局版本采纳状态机，包括 replace、rebase 和 prediction 策略。"
        "策略对象拥有各自的参考张量、carried-token 计数和发布钩子，runner 则保持固定的 hook 顺序；所有状态均为进程内临时状态，持久化事实仍由 receipt、proposal 和 authority 表达。"
    ),
    "fs_diloco.runtime.learner": (
        "该模块执行已经通过 admission 的 Full Protocol Learner 训练循环。"
        "循环加载基准全局权重和恢复游标，完成内层训练与 token 记账，按配置轮询和采纳新版本，随后发布不可变 proposal 与 cycle receipt，并响应 drain 或 stop 控制。"
    ),
    "fs_diloco.runtime.learner_control": (
        "该 Torch-free 模块根据 resolved config 和持久化进度计算 Learner 循环控制决定。"
        "它负责恢复后已完成步数、inner-step 轮询时机和全局工作目标判定，使 entrypoint 能在导入训练框架前完成必要检查。"
    ),
    "fs_diloco.runtime.learner_entrypoint": (
        "该模块是 Full Protocol Learner 的 Torch-free admission 入口。"
        "它解析环境与命令行参数，验证运行描述符，发布 admission request 并等待带 fence 的响应；只有准入成功后才延迟导入并调用实际训练循环。"
    ),
    "fs_diloco.runtime.pbs_scheduler": (
        "该模块封装动态容量服务使用的 PBS 查询与 Learner 提交操作。"
        "它解析 `qstat` 输出、规范化 job ID、把原始调度状态分类为协议可处理的观察结果，并构造带 launch request 身份的 `qsub` 命令和可审计回执。"
    ),
    "fs_diloco.runtime.services": (
        "该包汇集 Syncer 组合的窄职责有状态服务。"
        "动态容量、merge、maintenance 和 terminal 服务都通过 fenced leader session 修改 authority，从而在 Syncer failover 后重新创建服务而不丢失持久化决定。"
    ),
    "fs_diloco.runtime.services.dynamic_capacity": (
        "该模块持久化生产性容量观察，并把 authority 中的 launch request 与 PBS 当前及历史状态对账。"
        "服务可规划扩容或替换 Learner、处理 submission uncertainty，并摄取操作员发布的不可变决定；所有状态迁移都通过 leader fence 和期望状态哈希提交。"
    ),
    "fs_diloco.runtime.services.maintenance": (
        "该模块执行 leader-fenced 在线维护，包括 authority 审计批次归档、分区压缩以及按内容身份验证的制品 GC。"
        "维护动作先在 authority 中声明和记录，再处理文件对象；Syncer failover 后可依据持久化状态继续或重新认领工作。"
    ),
    "fs_diloco.runtime.services.merge": (
        "该模块提供正常训练和终态路径共用的唯一 merge 与 publication 实现。"
        "它选择符合 quorum 和 fence 约束的 proposal，读取并校验更新张量，执行外层优化器，发布新权重与状态制品，最后通过 authority 原子提交版本或记录可恢复冲突。"
    ),
    "fs_diloco.runtime.services.terminal": (
        "该模块驱动 Full Protocol 从 admission 关闭到最终完成的终态流程。"
        "它依据全局目标、deadline、launch budget 或人工请求进入 preclose，发布 drain，收集 Learner ack，处置 hard crash 与剩余 proposal，执行受限最终 merge，随后固化 terminal 和 summary 控制对象。"
    ),
    "fs_diloco.runtime.syncer": (
        "该模块组合持有有效 leader lease 的 Full Protocol Syncer 主循环。"
        "它初始化 genesis、处理 admission 与 proposal 摄取、等待 quorum、调用 merge 和维护服务、运行动态容量对账，并在关闭条件成立时把控制权交给 terminal service；所有写操作受 epoch fence 保护。"
    ),
    "fs_diloco.runtime.syncer_entrypoint": (
        "该模块是 Syncer candidate 的进程入口。"
        "它在导入完整运行时前验证描述符与初始 admission 条件，竞争 leader lease，启动续租线程，并仅在持有当前 fence 时调用 `run_fenced_syncer`；失去 lease 后旧 candidate 不再拥有写权限。"
    ),
    "fs_diloco.storage": (
        "该包汇集 Full Protocol 的文件系统与 SQLite 持久化适配器。"
        "包入口刻意保持轻量，使 Learner 能在 admission 阶段使用路径和原子文件操作而不提前导入 Torch 或 Safetensors；具体适配器从所属模块导入。"
    ),
    "fs_diloco.storage.admission": (
        "该模块实现 Learner 导入 Torch 前使用的文件系统 admission 请求、响应和处置边界。"
        "它发布带内容身份的不可变请求，校验和读取 accept/reject 控制，归档已处理请求，并修复可再生缓存；所有解析对 symlink、字段漂移和失效 incarnation 采用失败关闭行为。"
    ),
    "fs_diloco.storage.allocation_local": (
        "该模块读取 Experiment 05 allocation-local wrapper capability manifest 和 Learner 终止回执。"
        "读取端要求 create-only 常规文件、固定字段、内容摘要、rank/host/PBS 身份和 capability preimage 一致，再把类型化证据交给 leader-fenced authority command。"
    ),
    "fs_diloco.storage.artifact_policy": (
        "该模块定义运行制品的分类规则和通用清理权限。"
        "`ArtifactPolicy` 将规范相对路径归类为 authority、audit、checkpoint、临时或其他制品，并明确哪些对象可由 `clean_run` 删除，避免清理工具凭目录名称猜测所有权。"
    ),
    "fs_diloco.storage.atomic_io": (
        "该模块提供共享文件系统可见性所依赖的原子写入、不可变发布和安全读取原语。"
        "写操作在目标目录创建临时文件、刷新内容并原子发布，同时按需要刷新目录；不可变发布拒绝不同内容覆盖已有对象，读取辅助函数则区分缺失、损坏和有效 JSON。"
    ),
    "fs_diloco.storage.audit_archive": (
        "该模块把 authority 命令历史发布为不可变审计批次，并支持离线去重、分区和逻辑读取。"
        "构建与验证函数绑定批次范围、内容哈希和 manifest，删除路径只处理已经由 fenced authority 认领且身份再次验证的审计对象。"
    ),
    "fs_diloco.storage.authority": (
        "该模块拥有 Full Protocol 唯一的可写 SQLite authority 连接及其 schema 初始化。"
        "应用代码只能通过 query-only `AuthorityReadModel` 或带 leader token 的命名 command 读取和推进状态，不能直接执行任意 SQL；事务同时记录命令幂等性、fence、publication、membership、token 和终态事实。"
    ),
    "fs_diloco.storage.control": (
        "该模块发布和读取 epoch-scoped 文件系统控制对象，包括 heartbeat、latest、drain、terminal 与 Learner ack。"
        "epoch 目录中的不可变对象是权威输出，固定 `latest` 路径仅是可校验、可修复缓存；读取端通过 owner、版本和内容哈希拒绝跨 epoch 或半发布状态。"
    ),
    "fs_diloco.storage.data_artifact": (
        "该模块定义真实数据的 canonical recipe、per-recipe 单构建者、manifest-last 发布、严格只读 reader、损坏 quarantine 和 run-local binding。"
        "首个 leader Syncer 可以创建或确定性修复全局制品；Learner 只能验证绑定并按 block index 读取同一 Safetensors payload。"
    ),
    "fs_diloco.storage.leader_lease": (
        "该模块定义 leader lease、已提交 lease 和旧 leader token 的类型化边界。"
        "它使用本地单调时钟判断进程是否仍处于安全续租窗口，并用专用异常区分竞争失败和 fence 失效，供 Syncer entrypoint 停止旧 leader。"
    ),
    "fs_diloco.storage.object_store": (
        "该模块在制品实际使用点执行 authority 身份绑定的不可变对象读取。"
        "读取过程把规范相对路径限制在运行根目录内，验证文件类型、大小和 SHA-256，再解码 Safetensors 或检查张量 schema，防止路径逃逸和内容替换。"
    ),
    "fs_diloco.storage.paths": (
        "该模块集中构造一个运行根目录内所有规范路径。"
        "`RunPaths` 覆盖 control、weights、optim、updates、audit、heartbeat、registration、epoch 与 terminal 对象，准备函数只创建 authority 或 Learner 当前职责所需的目录。"
    ),
    "fs_diloco.storage.run_initializer": (
        "该模块以 crash-recoverable、no-replace 方式发布新的共享文件系统运行根目录。"
        "初始化过程先创建 staging 和不可变身份，使用外部 reservation 解决并发所有权，再逐项硬链接到最终路径并发布 `.complete`；恢复逻辑验证 manifest、inode、文件模式和协议身份后才清理 staging。"
    ),
    "fs_diloco.storage.tensor_codec": (
        "该模块用 Safetensors 编码和读取全局权重、Learner 更新向量及外层优化器状态。"
        "每次读取都通过 object-store 身份校验并检查键名、形状、dtype 与参数索引；每次发布都返回内容哈希和大小，供 authority 把版本记录绑定到确切字节。"
    ),
    "fs_diloco.storage.tensor_identity": (
        "该模块提供不依赖存储和建模层的底层张量内容身份计算。"
        "它根据张量名称、dtype、形状和规范字节流计算稳定 SHA-256，使生产者与消费者能够独立验证同一张量集合。"
    ),
    "fs_diloco.storage.terminal_request": (
        "该模块定义操作员请求终止运行时使用的不可变文件边界。"
        "发布函数把 run ID、descriptor SHA-256、原因和时间绑定为确定性 request ID；读取函数重新校验完整字段和身份，只有有效请求才会被 terminal service 视为关闭条件。"
    ),
    "fs_diloco.syncer": (
        "这是 Full Protocol Syncer candidate 的公开入口。"
        "它把命令行执行转交给强制执行 descriptor、leader lease 和 fence 校验的 Syncer entrypoint，避免调用方绕过唯一 authority 写入者约束。"
    ),
    "fs_diloco.tools": (
        "该包提供 Full Protocol 运行生命周期的操作员控制面，而不实现训练或参数合并算法。"
        "其中的命令分别负责初始化不可变运行、提交独立 PBS Actor、只读检查 durable authority、发布人工终止或调度器处置请求，以及在终态 PASS 证据约束下清理冗余输出。"
        "各工具共享 descriptor、artifact policy 和 authority 身份，因此操作结果能够与确切运行绑定并接受后续审计。"
    ),
    "fs_diloco.tools.analysis": (
        "该模块从 SQLite durable authority 生成一个 Full Protocol 运行的只读状态摘要，不通过日志推断协议事实。"
        "摘要覆盖 authority 完整性、controller、最新全局版本、contributor fence 与进度、token ledger、terminal、Syncer epoch、membership、容量和审计状态；可选断言会在 Learner 数、全局步数或终态不符合预期时使检查失败。"
    ),
    "fs_diloco.tools.clean_run": (
        "该模块为已经完成且通过验证的运行生成保守清理计划，并仅在显式 `--execute` 时删除冗余输出。"
        "它要求运行目录、terminal 控制、SQLite authority 和 PASS evidence 指向同一身份与 final version，再依据 immutable artifact policy 排除 authority、audit、checkpoint 和 fenced GC 对象。"
        "执行前会固化 manifest 并重新检查候选文件的路径、inode、大小和修改时间；失败或部分删除也会留下可审计结果。"
    ),
    "fs_diloco.tools.init_run": (
        "该模块在提交任何 PBS Actor 前创建或精确恢复一个与完整 resolved config 绑定的运行根目录。"
        "它通过 staging 和 identity reservation 写入配置、descriptor、artifact policy、SQLite authority 与 bootstrap marker，再以 no-replace 方式发布最终目录；"
        "已存在运行只有在 run ID、共享根目录和配置哈希完全一致时才可恢复。"
    ),
    "fs_diloco.tools.launch_independent_run": (
        "该模块组合运行初始化与独立 PBS Actor 提交，是一 Syncer、多 Learner 拓扑的主要启动入口。"
        "它在创建运行前校验队列、日志目录和至少 10 分钟的 walltime，随后构造带 descriptor 身份的 `qsub` 命令，先提交 Syncer 再逐个提交 bootstrap Learner。"
        "每一步都会发布不可变 submission receipt；部分失败时保留已接受的 job ID，不会隐式取消已提交作业。"
    ),
    "fs_diloco.tools.request_terminal_close": (
        "该模块为 `terminal.admission_close_policy=manual` 的运行发布不可变关闭请求。"
        "命令先验证 shared root 与可选 descriptor SHA-256，再把运行身份和人工原因写入 control 文件；它不会直接修改 authority、停止 Learner 或调用 PBS，"
        "活动 Syncer 的 terminal service 会在后续轮询中验证并执行正常 close、drain 和 finalize 流程。"
    ),
    "fs_diloco.tools.resolve_scheduler_uncertainty": (
        "该模块为动态容量 launch 的 `submission_unknown`、`terminal_uncertain` 或 `manual_review` 状态创建不可变操作员请求。"
        "默认模式只输出目标和请求内容，`--apply` 才发布文件；工具本身既不打开 authority 数据库，也不调用 PBS。"
        "活动 fenced leader 会按 `expected_state_sha256` 执行 compare-and-swap，应用确认 job ID、标记失败或过期、记录外部取消证据等决定，并拒绝已经过时的请求。"
    ),
}


SYMBOL_DESCRIPTION_OVERRIDES = {
    "fs_diloco.tools.analysis.summarize_run": (
        "读取并验证指定 shared root 的运行描述符，再以 query-only 连接打开与该身份和 stream pool 绑定的 SQLite authority。"
        "函数把完整性检查、controller、最新版本、contributor fence 与进度、token ledger、terminal、membership、容量和审计状态投影为可 JSON 序列化字典，并在成功或异常路径都关闭数据库连接。"
    ),
    "fs_diloco.tools.analysis.assert_summary": (
        "对 `summarize_run` 结果执行命令行要求的运行后置条件检查。"
        "它总是校验 SQLite integrity，并按需比较全局版本、当前或终态 contributor 数量及 terminal record；所有不匹配会被汇总到一个 `RuntimeError`，便于验证脚本一次看到完整失败原因。"
    ),
    "fs_diloco.tools.init_run.initialize_run": (
        "创建或精确恢复一个与完整 resolved config 绑定的 Full Protocol 运行根目录。"
        "新运行通过 staging、identity reservation 和 no-replace 发布建立 descriptor、SQLite authority 与 bootstrap marker；已有完整运行只有在 run ID、共享根目录和配置 SHA-256 全部一致时返回 `recovered=True`，其他部分目录或身份冲突会被拒绝。"
    ),
    "fs_diloco.tools.init_run._populate_staging": (
        "在尚未公开的 staging root 中建立最小不可变启动契约。"
        "函数创建 authority 目录，写入两份 resolved config、descriptor、artifact policy 和运行身份，初始化 SQLite schema 与 bootstrap marker，随后把除数据库外的文件设为只读并生成完整性 manifest。"
    ),
    "fs_diloco.tools.launch_independent_run.launch": (
        "解析配置并初始化运行，然后生成一个 Syncer 和配置数量 bootstrap Learner 的独立 `qsub` 命令。"
        "`submit=False` 时返回命令计划但运行根目录已经创建；`submit=True` 时先提交 Syncer、再顺序提交 Learner，并把每一步结果写成不可变 receipt。"
        "任一步失败都会返回可审计的 failed 或 partial 状态，已被 PBS 接受的作业不会被自动取消。"
    ),
    "fs_diloco.tools.launch_independent_run._qsub": (
        "执行一个已经构造完成的 `qsub` 命令，并把返回码、标准输出、标准错误和原命令保存在审计回执中。"
        "只有进程成功且输出了 job ID 时状态才是 `submitted`；命令不可执行、PBS 拒绝或成功但缺少 job ID 都以 `failed` 结果返回，而不是丢失诊断信息。"
    ),
    "fs_diloco.tools.launch_independent_run._publish_submission_receipt": (
        "以不可变、no-replace 方式发布一次 PBS 提交回执。"
        "函数在目标目录写入并 fsync 临时 JSON，将文件设为只读后通过硬链接占用最终名称，再 fsync 目录；冲突或中途异常会清理临时文件且不会覆盖既有回执。"
    ),
    "fs_diloco.tools.request_terminal_close.main": (
        "解析 shared root、人工原因和可选 descriptor SHA-256，并验证目标运行采用 manual close policy。"
        "校验通过后发布与 run ID 和 descriptor 身份绑定的不可变 terminal-close request；已有不同请求时命令失败，且该入口不会直接停止 Actor 或修改 SQLite authority。"
    ),
    "fs_diloco.tools.resolve_scheduler_uncertainty.build_request": (
        "根据目标 launch、操作员动作、期望状态哈希、原因和外部证据构造严格的 `SchedulerOperatorRequest`。"
        "request ID 由除时间外的决定内容确定性派生，因此相同决定可安全重试；对象构造同时校验动作与 `scheduler_job_id` 等条件字段是否匹配。"
    ),
    "fs_diloco.tools.resolve_scheduler_uncertainty.main": (
        "生成 scheduler uncertainty 操作员请求，并输出 dry-run 或 apply 结果。"
        "默认不会写文件；使用 `--apply` 时才在运行的 `control/scheduler_operator_requests` 下不可变发布请求，重复的同一决定复用既有内容，symlink 或身份碰撞会被拒绝。"
        "该入口不查询 PBS，也不直接写 authority，实际状态变更由活动 fenced leader 摄取后完成。"
    ),
    "fs_diloco.tools.clean_run.build_cleanup_plan": (
        "验证项目、运行目录和 PASS evidence 的所有权与身份，并在不删除文件的前提下冻结清理候选。"
        "计划只选择重复 Learner 日志、终态 heartbeat、proposal pointer、update payload 和临时文件，随后排除 authority 仍引用或 fenced GC 拥有的对象，并用 immutable artifact policy 逐项确认通用清理权限。"
    ),
    "fs_diloco.tools.clean_run.execute_cleanup": (
        "执行已经冻结的 `CleanupPlan`，但先在 reports 目录发布状态为 `planned` 的新 manifest。"
        "删除前函数重新构建计划以检测 evidence、run 或候选变化，再逐项通过目录文件描述符复核 inode、大小、mtime 和文件类型；完成或失败都会原子更新 manifest，记录实际删除数量和字节数。"
    ),
    "fs_diloco.tools.clean_run.main": (
        "提供清理工具唯一的 dry-run/execute 命令行入口。"
        "默认打印候选 manifest 而不删除文件；`--execute` 必须同时提供 reports 内的新 manifest 路径。"
        "任何无法证明安全性的情况都会输出 `REFUSED` 并返回状态码 2，成功则输出确定性 JSON 结果。"
    ),
}


TOKEN_LABELS = {
    "active": "活跃状态",
    "actor": "Actor",
    "admission": "准入",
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
    "control": "控制发布",
    "contributor": "Contributor",
    "cursor": "游标",
    "cycle": "Cycle",
    "data": "数据",
    "dataset": "数据集",
    "descriptor": "运行描述符",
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
    "proposal": "Proposal",
    "publication": "发布",
    "receipt": "Receipt",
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
    "immutable_sha256": "计算规范不可变内容的 SHA-256 身份。",
    "stable_contributor_key": "返回跨 attempt 保持稳定的 contributor key。",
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
        "submit": f"向调度器提交{target}并保留回执。",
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
    if clean.endswith("_sha256") or clean == "sha256":
        return f"保存{target}的 SHA-256 内容身份。"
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
        "sourceSha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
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
        "schemaVersion": 2,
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
