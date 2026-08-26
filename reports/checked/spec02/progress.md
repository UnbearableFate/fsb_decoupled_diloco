# Spec 02 进度

## 2026-08-26T00:35:19+09:00 · `f7760b32`

- 完整阅读 `AGENTS.md`、`plans/workflow-v2.md` 和当前含用户未提交修改的 Spec 02。
- 将 Miyabi 主机分类为 control plane：`miyabi-c2`，当前无 PBS allocation。
- 从 `codex/spec01` 的 `f7760b32` 建立独立分支 `codex/spec02`，保留用户对 Spec 02 的未提交修改。
- 建立执行、要求、进度和失败记录。尚未修改生产代码，也未执行 runtime 测试或正式实验。

## 2026-08-26T01:27:57+09:00 · `48c3d2a7`

- 实现全局 canonical recipe、per-recipe `flock` 单构建者、manifest-last Safetensors 制品、严格只读 reader、quarantine、确定性重建和 run-local data binding。
- 将 Syncer 顺序改为 initial-admission overlap → cache lookup/build → data binding → genesis → latest；Learner 改为 model-only 加载和只读 indexed block 访问。删除组合 model/tokenizer loader 和 Learner 本地全文物化路径。
- 只保留 `bootstrap_admission_timeout_seconds` 与 `syncer_initial_admission_overlap_seconds`；Experiment 04/05 固定为 300 秒和 2.5 秒。
- 收敛 Experiment 05 validator：login 侧运行一次 dependency-light 完整检查并发布 SHA-bound artifact；compute 侧只做 import、source 和 artifact identity 复核。
- 更新 Experiment 04/05 evidence，使 cold/warm identity、一次 build、零 warm build、8 stream reader 和正式 summary reader 成为有效性条件。
- 在 persistent interactive allocation `2880907.opbs` 的 1 个 Miyabi-G 节点 `mg0032` 验证。模块为 `nvidia/25.9`、`nv-hpcx/25.9`，Python 为 3.13.13。
- 聚焦测试最终 `165 passed in 4.46s`；repository-wide pytest 为 `558 passed in 15.63s`；修改文件 Ruff check/format check 全部通过。
- 真实 GPT-2/WikiText-2 单节点 smoke 使用 2 global step × 2 inner step。Cold run 构建 recipe `9aeb2bd1…de63`、payload `2a772d5e…fec8`（9,662,552 bytes，37,744 blocks），official reader 回读成功，finite loss `4.825481176376343`，canonical time `26.462124586105347s`。不同 run ID 的 warm run 复用完全相同 payload，只记录 hit，无 build，finite loss `4.526561975479126`，canonical time `18.21075677871704s`。
- 实现提交为 `48c3d2a7`。正式 Experiment 04/05 尚未提交。
