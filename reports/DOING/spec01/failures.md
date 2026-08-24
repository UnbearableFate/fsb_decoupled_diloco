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
- 最终证据：`reports/DOING/spec01/static_validation.json`，文件 SHA-256 `4e031c1e2bb4868f5335fc3545d1a4ea2e2de8de95d440932e891ab994a28ec1`，source snapshot `1d0a327af55f1692d7feb429a0f440c04b6eb1f78bbb29c2d5395a51b72e3af9`。
- 分类：已恢复的 `harness-failure`，仅影响预完成本地静态证据。

## 首轮九节点运行使用了已解析的 Python 路径

- 候选 commit：`3a87d9fd077da4c9fe0217b0fdb50a16c2892f9a`。
- 受影响作业：`2800647.opbs`（`normal`）、`2800648.opbs`（`stagger_4_4`）、`2800649.opbs`（`stagger_3_3_2`）。三个作业由调度器依次启动，均产生 `INVALID/target-invalid` evidence，不计算产品 PASS/FAIL。
- 现象：所有 Learner 和 Syncer actor 在导入 `fs_diloco.core.config` 时报告 `ModuleNotFoundError: No module named 'yaml'`。父进程 validator 正常通过。
- 根因：allocation runner 和 rank wrapper 对 `.venv/bin/python` 调用 `Path.resolve()`，把 virtualenv symlink 变成底层 `/home/.../python3.13`。底层解释器不加载项目 virtualenv 的 site-packages；这不是依赖未安装。
- 修复：MPI rank 命令、`PYTHON_BIN` 环境和 actor 命令改用 `Path.absolute()`，保留绝对 virtualenv symlink；PBS 在 MPI 前使用同一解释器显式导入 `torch`、`transformers`、`datasets`、`safetensors` 和 `yaml`。validator 增加禁止解析 virtualenv symlink 的回归检查。
- 验证：1 节点 interactive job `2802384.opbs` / `mg0022` 证明 `.venv/bin/python` 可导入全部依赖，而解析后的底层解释器稳定复现缺少 `yaml`；修复后的 actor 环境 preflight 返回 0。
- 分类：`target-invalid`。三个无效运行不计入有效优化实验。

## 顺序执行策略修正

- 用户要求严格顺序执行并在前一场景成功后再提交下一场景。
- 初始提交时七个作业均已入队；用户要求到达时，前三个作业已由调度器依次结束，后四个仍在队列中。
- 已从 login host 取消 `2800650.opbs`、`2800651.opbs`、`2800652.opbs`、`2800653.opbs`。这些作业未启动、未产生场景结果，不计为实验尝试。
- 后续从修复候选的 `normal` 开始，只保留一个未完成场景作业；仅在其有效且产品 PASS 后提交下一场景。
