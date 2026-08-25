# spec01 失败记录

## Login host 无法执行项目 Ruff

- 环境：Miyabi control plane `miyabi-c2`，无 PBS allocation。
- 现象：`.venv/bin/ruff` 是 ARM aarch64 ELF，不能在 x86_64 login host 执行。
- 处置：没有在 login host 安装或替换环境。`submit.sh` 的提交前 validator 使用 login-compatible shebang，aarch64 `.venv` Python 仅传入 compute allocation。经用户明确允许后，使用一个 1 节点 `interact-g` allocation `2798742.opbs` 在 `mg0021` 完成 Ruff 和 pytest。
- 最终结果：Ruff check 与 format check 均通过，日志为 `logs/experiment05/spec01_2798742_ruff_final.log`。
- 分类：已恢复的 `infra-invalid`，不是产品或 harness 结果。

## 首轮聚焦 pytest 的测试断言错误

- 现象：首轮聚焦测试为 `142 passed, 2 failed`。两个新测试使用 `launch_requests()[-1]`，同一时间戳下该位置是 bootstrap row，而不是 allocation-local row。
- 处置：测试改为按 `authorization_source=allocation_local_sigkill` 精确选择唯一行；没有修改产品实现以迁就错误断言。
- 最终结果：格式化后的最终聚焦命令为 `148 passed`，日志为 `logs/experiment05/spec01_2798742_pytest_final.log`。
- 分类：已修复的 `target-invalid` 测试问题；失败没有证明生产行为异常。

## 预完成静态 artifact 失效

- 现象：review 修正仍在落盘时生成的首个本地 artifact 使用旧 source snapshot；最终 create-only 输出因此检测到路径冲突。
- 处置：未引用旧 artifact。删除预完成文件，在实现、测试和文档源稳定后重新执行 validator 并发布最终文件。
- 最终证据：`reports/DOING/spec01/static_validation.json`，文件 SHA-256 `91b2a7254879df239845b3c13e5ccd062a3d19abe14d7eec8d2fb243c99b239d`，source snapshot `a464a4feedb3c0a3770594c7ebbebe2409753225c1cd1f84701851a95e0847eb`。
- 分类：已恢复的 `harness-failure`，仅影响预完成本地静态证据。

## 首轮九节点运行使用了已解析的 Python 路径

- 候选 commit：`3a87d9fd077da4c9fe0217b0fdb50a16c2892f9a`。
- 受影响作业：`2800647.opbs`（`normal`）、`2800648.opbs`（`stagger_4_4`）、`2800649.opbs`（`stagger_3_3_2`）。三个作业由调度器依次启动，均产生 `INVALID/target-invalid` evidence，不计算产品 PASS/FAIL。
- 现象：所有 Learner 和 Syncer actor 在导入 `fs_diloco.core.config` 时报告 `ModuleNotFoundError: No module named 'yaml'`。父进程 validator 正常通过。
- 根因：allocation runner 和 rank wrapper 对 `.venv/bin/python` 调用 `Path.resolve()`，把 virtualenv symlink 变成底层 `/home/.../python3.13`。底层解释器不加载项目 virtualenv 的 site-packages；这不是依赖未安装。
- 修复：MPI rank 命令、`PYTHON_BIN` 环境和 actor 命令改用 `Path.absolute()`，保留绝对 virtualenv symlink；PBS 在 MPI 前使用同一解释器显式导入 `torch`、`transformers`、`datasets`、`safetensors` 和 `yaml`。validator 增加禁止解析 virtualenv symlink 的回归检查。
- 验证：1 节点 interactive job `2802384.opbs` / `mg0022` 证明 `.venv/bin/python` 可导入全部依赖，而解析后的底层解释器稳定复现缺少 `yaml`；修复后的 actor 环境 preflight 返回 0。
- 分类：`target-invalid`。三个无效运行不计入有效优化实验。

## `normal` 修复重试缺少 descriptor dataset identity

- 候选 commit：`eb21f0553d8824e8e1260143779514be0b0f792f`；作业 `2802520.opbs`；walltime `00:23:19`；PBS `Exit_status=0`。
- Evidence：`reports/DOING/spec01/artifacts/20260825_020237_e1_normal.json`，结果为 `INVALID/target-invalid`，`product_pass=null`。
- 现象：virtualenv 修复有效，actor 完成依赖导入和模型加载；八个 Learner 随后在创建 `IndexedBlockCursor` 时报告 `KeyError: 'dataset_identity'`。没有更新进入 authority，Syncer 最终由 wrapper deadline 清理，终态 summary 不存在。
- 根因：当前 Learner 数据游标要求 immutable `run_descriptor.json.dataset_identity`，但 run initializer 尚未生成该 current-design 字段，descriptor loader 也未验证配置与该身份一致。
- 修复：descriptor 增加由 dataset name/config/revision/split/block size 和 tokenizer name/revision 构成的唯一 `dataset_identity`；initializer 生成该字段，loader 与 resolved config 精确比对，现有 run initializer 测试增加当前格式断言。validator 同步检查该契约，不保留旧 descriptor 兼容。
- 分类：`target-invalid`。该无效运行不计算产品 PASS/FAIL，也不计入有效优化实验。

## `normal` 第三个运行遗漏已归档 authority updates

- 候选 commit：`9931eec310b852e72e352b51fda2773cb1d5e2d0`；作业 `2806685.opbs`；walltime `00:09:18`；PBS `Exit_status=0`。
- Evidence：`reports/DOING/spec01/artifacts/20260825_031839_e1_normal.json`，结果为 `INVALID/target-invalid`，`product_pass=null`。
- 真实运行已经完整结束：global version `25`、final mean loss `3.193641738444567`、canonical training time `539.5424966812134s`，final authority Syncer child exit 0；四项产品 gate 均为 true。
- 唯一失败的 validity condition 是 `expected_workload_and_quorum`。Evidence 只查询 hot SQLite `updates` 表，因此只看到 version 25 的四项 applied update；versions 1–24 已按 current authority retention 进入六个 immutable `audit/batches/authority_history/*.json`，并非缺失。
- 修复：workload validator 以 authority 中 committed `archive_batches` 为清单，校验 canonical path、文件 SHA-256、batch content hash、batch identity 和 row count，然后按 update ID 合并 archive 与 hot SQLite rows，再验证 versions 1–25 的 quorum。归档文件加入 raw evidence paths。
- 分类：evidence 实现造成的 `target-invalid`。旧 artifact 保持不可变，该运行不作为正式有效 PASS；提交修复候选后重跑 `normal`。

## `normal` 第一个有效运行产品 loss gate 失败

- 候选 commit：`8e169e4d955a0170ddf098529cb174da9fd57844`；作业 `2816034.opbs`；walltime `00:09:16`；PBS `Exit_status=0`。
- Evidence：`reports/DOING/spec01/artifacts/20260825_052551_e1_normal.json`，全部 validity conditions 为 true，结果为 `FAIL/product-failure`。
- 产品 gate：final authority Syncer child exit 0、global version 25、canonical time `536.2823133468628s` 三项通过；final mean loss `3.2126585889607666` 未满足严格 `<3.2`，超出 `0.0126585889607666`。
- 运行无异常且 evidence 无错误。相同 runtime 配置的前一项完整 raw run 得到 loss `3.193641738444567`，说明当前门槛附近存在由合法 4–8 quorum 选择时序产生的结果波动；Experiment 05 必须与 Experiment 04 的 workload/config 完全一致，不能通过修改训练配置规避。
- 处理：保留该有效产品 FAIL，使用同一个已提交、clean 候选重复 `normal`；未取得有效 PASS 前不提交下一场景。

## `learner_failure_simultaneous` 首次有效运行产品 loss gate 失败

- 候选 commit：`0681e598826e35c8bc2b294978c777521a47af35`；作业 `2820614.opbs`；walltime `00:09:24`；PBS `Exit_status=0`。
- Evidence：`reports/DOING/spec01/artifacts/20260825_062201_e4_learner_failure_simultaneous.json`。全部 validity conditions 为 true，allocation-local SIGKILL、durable authorization、同 rank/stream/host/PBS/placement replacement、admission generation/placement epoch 推进和最终清理证据均成立。
- 产品 gate：final authority Syncer child exit 0、global version 25、canonical time `545.005649805069s` 三项通过；final mean loss `3.200237239804119` 未满足严格 `<3.2`，仅超出 `0.00023723980411882772`。
- 处理：保留该有效 `FAIL/product-failure`，不修改与 Experiment 04 绑定的 workload/config；使用同一个 committed runtime candidate 重复该场景，未取得有效 PASS 前不提交 `learner_failure_staggered`。

## `learner_failure_simultaneous` 第二次有效运行产品 loss gate 失败

- 候选 commit：`8ab27c7f715bf504e2394397d98742bbaddceb86`；作业 `2822107.opbs`；walltime `00:09:31`；PBS `Exit_status=0`。
- 全部 validity/replacement 条件再次成立，global version 25、canonical time `552.191009759903s` 和 final authority Syncer child exit 0 通过；loss `3.200850253403187` 以 `0.000850253403187` 未通过。
- 与首次相同，这是无 runtime/evidence 错误的有效 `FAIL/product-failure`。继续保持唯一 Experiment 04 workload，不调参；再次重复当前场景，下一场景仍未提交。

## 前五个 runtime PASS 的 evidence digest 不可复验

- 在 `learner_failure_staggered` 作业 `2825837.opbs` 结束后，使用 harness 的 authoritative `read_immutable_json()` 审计正式 PASS artifacts。以下五个文件均报告 `evidence object digest mismatch`：
  - `20260825_054045_e1_normal.json`
  - `20260825_055516_e2_stagger_4_4.json`
  - `20260825_060846_e3_stagger_3_3_2.json`
  - `20260825_065434_e4_learner_failure_simultaneous.json`
  - `20260825_071750_e5_learner_failure_staggered.json`
- 根因：workload diagnostics 的 `applied_updates_by_version` 使用整数 mapping keys。publisher 在 Python 整数排序后计算 digest，JSON 编码将 keys 转成字符串；reader 按解码后的字符串字典序重算，versions 10–19 等排序位置改变，导致 digest 不一致。
- 影响：五个 run 的 runtime、validity 条件和产品数值本身完整，但其顶层结构化 artifact 不满足 create-only evidence 的可复验完整性，因此不得作为正式七场景 PASS，也不得继续提交场景 6。
- 修复：publisher 先完成唯一 JSON 编码/解码规范化，再对规范化对象计算 content digest；validator 增加嵌套整数 key 的 round-trip self-check。旧文件保持 immutable，不做原地修补。修复候选提交后从 `normal` 严格顺序重跑。

## JSON digest 修复后的 `normal` 首次产品 loss gate 失败

- 候选 commit：`d77e96d8eeb228b7158fe87b66577cd5e8e6ec2d`；作业 `2827710.opbs`；walltime `00:09:28`；PBS `Exit_status=0`。
- Artifact `20260825_073527_e1_normal.json` 已由 authoritative `read_immutable_json()` 成功复验 content digest，全部 validity conditions 为 true。
- final authority Syncer child exit 0、global version 25、canonical time `548.2140431404114s` 通过；loss `3.201027151439339` 未满足 `<3.2`，因此为有效 `FAIL/product-failure`。
- 处理：保持唯一 current workload/config，重复 `normal`；未取得 artifact-integrity + valid + product PASS 前不提交下一场景。

## JSON digest 修复后的 `stagger_4_4` 首次产品 loss gate 失败

- 候选 commit `397c952dce79aafd1317c90307951be823ac253e`；作业 `2837423.opbs`；walltime `00:09:37`；PBS exit 0。
- Artifact `20260825_092656_e2_stagger_4_4.json` 通过 `read_immutable_json()`，全部 validity 和两批 `0s/30s` 时序成立。
- final authority Syncer child exit 0、global version 25、canonical time `557.5079343318939s` 通过；loss `3.211173518113792` 未通过。保留有效产品 FAIL，保持相同配置重跑该场景。

## 顺序执行策略修正

- 用户要求严格顺序执行并在前一场景成功后再提交下一场景。
- 初始提交时七个作业均已入队；用户要求到达时，前三个作业已由调度器依次结束，后四个仍在队列中。
- 已从 login host 取消 `2800650.opbs`、`2800651.opbs`、`2800652.opbs`、`2800653.opbs`。这些作业未启动、未产生场景结果，不计为实验尝试。
- 后续从修复候选的 `normal` 开始，只保留一个未完成场景作业；仅在其有效且产品 PASS 后提交下一场景。
