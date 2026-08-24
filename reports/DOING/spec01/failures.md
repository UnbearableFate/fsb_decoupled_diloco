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
- 最终证据：`reports/DOING/spec01/static_validation.json`，文件 SHA-256 `b35adf9429f204bfc2b233e08fe482f4610da89de47aad3f71f29e8502e13d4b`，source snapshot `f5a5d8962cdd14b3b6a17bacd7cb5ee09c35743a7c960ffc5b0cb124e23c8d8e`。
- 分类：已恢复的 `harness-failure`，仅影响预完成本地静态证据。

## 尚未产生九节点 runtime 结果

- 本轮没有提交 Experiment 05 的九节点正式场景，也没有运行 MPI、训练或产品门槛评估。
- 因此当前没有 product PASS/FAIL；完成状态最多为 `ready for Miyabi validation`。
- 这是 Spec 规定的阶段边界，不分类为失败。
