# Spec 03：Full Protocol 身份与校验收敛及 Experiment 05 全场景验证

本 Spec 以 `reports/DOING/code_review/gpt-5_e493db9_260826-1304.md` 为问题来源，
按 `plans/workflow-v2.md` 实施。当前设计只保留跨进程、跨时间或跨运行边界所需的
身份与完整性检查；producer 内部、同一事实源周围和实验源码周围的重复 SHA-256、
自校验、硬编码版本及静态源码契约全部删除，不保留旧 schema、旧 JSON、旧 CLI、
旧环境变量或兼容读取路径。

## 1. 必须解决的实现问题

1. checkpoint producer 每次发布后立即完整重读 weights 和 optimizer state，并重复计算
   文件 SHA-256、解析 Safetensors 和计算 `theta_sha256`。
2. warm data artifact 启动对同一 payload 重复执行 SHA-256、tensor extrema 和 schema
   扫描，扫描次数随 Learner 数量线性增长。
3. Experiment 05 同时从 YAML、`evidence.py` 硬编码和 baseline metadata 取得 workload
   与 Hub revision，形成相互漂移的事实源。
4. Experiment 04/05 对同一源码同时绑定 clean tree、Git commit、validation JSON SHA、
   手写 source snapshot 和 source-fragment 顺序契约。
5. run identity 同时由 descriptor self-hash、`.identity`、sibling reservation、`.complete`、
   SQLite bootstrap marker、DDL 原文 SHA 和 PBS descriptor SHA 重复表达。
6. `CycleReceipt`、`FullUpdateProposal`、`updates` row 与 receipt hash chain 重复保存并比较
   周期 accounting、cursor、fence 和身份字段。
7. 通用配置强制 40 位 Hub commit 并拒绝本地 model/dataset，即使实际跨 actor 产物已由
   checkpoint/data payload digest 绑定。
8. `admission_token_sha256` 没有 proof-of-possession，只是与现有 instance/stream epoch
   重复的公开随机 nonce。
9. 当前 25-version 实验不需要在线 audit archive、partition compaction 和两阶段 GC；
   终态 SQLite 与显式汇总足以形成当前实验报告。

## 2. 当前唯一设计

### 2.1 大对象与 SHA-256

- producer 在序列化时计算一次文件 SHA-256，create-only 发布完成后直接提交 metadata；
  不在正常 commit 热路径重读刚写出的文件。
- weights 只使用 `weight_sha256`。optimizer metadata 直接绑定该值；删除
  `theta_sha256` 及相关表列、JSON 字段、控制文件、测试和文档。
- consumer 在实际加载跨进程产物时验证文件大小、文件 SHA-256 和 tensor schema。
- update payload、committed checkpoint 文件、跨 run data payload 和外部 baseline 文件
  保留内容 SHA-256；小 JSON 不再维护额外 self-hash。

### 2.2 Data artifact

- 唯一 builder 在发布前完成一次 payload digest、tensor schema 和 token range 验证。
- warm lookup 与 run binding 只验证 manifest 字段、固定相对路径、普通只读文件、大小和
  tensor header；不全量计算 payload SHA 或 extrema。
- `publish_data_artifact_binding()` 直接返回已经验证的 artifact；Reader 只建立只读映射并
  检查 dtype/shape。
- cache manifest 保存 payload digest 供跨 run 身份和显式审计使用，但正常 actor warm
  path 不重复计算。

### 2.3 实验配置与源码身份

- `experiment05/experiment.yaml` materialize 后的 resolved config 是当前 workload 唯一事实源。
  evidence 不硬编码 model/dataset revision 或重复训练字段。
- baseline metadata 只描述历史比较对象，不约束当前运行配置。
- allocation 启动时记录 Git `HEAD` 和 dirty 状态作为 provenance；正式运行要求提交前候选
  已 commit 且工作区干净，但不创建 source whitelist、聚合 source SHA、validation JSON
  SHA 链或 source-fragment 契约。
- definition validator 在 interactive compute 节点解析配置、场景和脚本结构；正式 allocation 只记录候选 commit 并检查运行环境。

### 2.4 Run、authority 与 protocol identity

- `.complete` 是 run root 唯一发布点，只绑定 canonical descriptor/config identity 和必需
  immutable 文件；descriptor、manifest 与初始化 reservation 不再各自 self-hash。
- 初始化仲裁状态不成为 actor 运行依赖。actor 一次性验证 `.complete`、descriptor/config
  和 SQLite `run_id`。
- authority 只使用 live schema fingerprint；删除 DDL 原文字节 SHA 和重复 bootstrap
  metadata。
- receipt 是 cycle accounting、cursor 与 contributor fence 的唯一事实源。proposal 只含
  receipt logical ID、update/base version 及 tensor payload metadata；authority 通过 receipt
  row 取得其余信息。
- `(stream_id, cycle_seq)` 和 contributor progress 保证连续性；删除 receipt SHA chain。
- contributor fence 只保留 admission 后仍能区分当前 incarnation 的最小 stream/instance
  epoch 信息；删除 `admission_token_sha256`。

### 2.5 输入 provenance 与 audit

- model/dataset/tokenizer revision 是可选普通字符串；明确允许本地路径。远端实验 YAML
  可以自愿固定 commit，但通用 `Config` 不强制 provider-specific 40 位 SHA。
- 分布式一致性依赖实际发布的 checkpoint/data payload identity，不依赖输入引用形式。
- 删除 online audit archive、partition metadata、compaction/GC 配置和读取合并层。
  `tools/summarize_runs.py` 直接读取终态 authority SQLite。

## 3. 测试与静态验证

1. 扩展现有 test owner，验证 merge commit 不重读 producer 文件且 consumer 仍拒绝损坏对象。
2. 验证 warm data artifact 的大对象扫描次数为零，cold builder 只执行一次完整内容检查。
3. 验证 Experiment 05 修改 YAML revision 后 evidence 与 validator 不依赖旧硬编码。
4. 验证 dirty provenance 可以被记录，正式 submit 仅在既定 clean-candidate gate 拒绝；删除
   source snapshot/source fragment 测试。
5. 覆盖当前最小 run marker、authority schema identity、receipt/proposal schema 和 fence。
6. 覆盖可选 revision、branch/tag 和本地 model/dataset/tokenizer 路径。
7. 删除 audit archive 旧行为测试，汇总工具直接读取终态 SQLite 的测试保持通过。
8. 在 Miyabi interactive 计算节点运行 Ruff、完整 pytest、配置/入口 smoke 和真实数据短训练。
9. 执行 repository-wide obsolete 搜索，确认旧字段、旧环境变量、旧 schema 和旧文档已删除。

## 4. Experiment 05 正式实验

必须按 `scenario_names()` 的稳定顺序完成全部七个场景：

1. `normal`；
2. `stagger_4_4`；
3. `stagger_3_3_2`；
4. `learner_failure_simultaneous`；
5. `learner_failure_staggered`；
6. `syncer_failureous`；
7. `dual_syncer`。

每个场景必须使用同一 clean candidate commit，产生 reader-valid evidence，并满足 Experiment 05
当前有效性条件。每个有效场景的 canonical global training time 必须不超过 `1200.0` 秒。
七个场景 `final_mean_loss` 的算术平均值必须不超过 `3.3`；同时保留 Experiment 05 当前每场景
产品 gate，因此正式场景必须各自 PASS。

每个场景记录 scenario、commit、PBS job ID、run ID、artifact、有效性、global version、
canonical training time 和 final mean loss。无效运行不进入正式均值或正式汇总。

## 5. 汇总、报告与完成边界

1. 使用七个明确 run 目录调用 `tools/summarize_runs.py`，不得使用 `latest` 或模糊 glob。
2. 核对输入数和输出行数均为 7，run/scenario/commit identity 无重复或漂移。
3. 生成 `reports/DOING/spec03/experiment05_summary.csv`、必要的 comparison JSON 和
   `experiment_report.md`，记录所有正式运行、无效运行、修复、Baseline 比较和已知风险。
4. `requirements.csv` 中所有条目必须有直接证据并完成；最终候选工作区干净，没有遗留
   queued/running 作业。
5. 完成后把本 Spec 移至 `plans/DONE/spec03/`，把报告目录移至
   `reports/checked/spec03/`。只有实现、验证、七个正式场景、汇总和报告全部完成，才可声明完成。
