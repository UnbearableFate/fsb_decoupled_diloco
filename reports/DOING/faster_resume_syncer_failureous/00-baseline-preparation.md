# 第 0 次实验：基线准备

## 目标与计数

- 唯一允许的完整实验：`bash do_experiments/full_protocol/experiment04/submit.sh syncer_failureous`。
- 本轮是优化前基线，不占用 10 次优化实验机会。
- 优化实验计数：`0/10`。
- 固定配置：`do_experiments/full_protocol/experiment04/fault_experiment.yaml`。
- 配置 SHA-256：`4dceb465310170eff9c0bf8555f2d1cf7f5f43e019b5b02561ec6d7491142674`。
- 验收条件：最终接管训练的 Syncer 正常退出、全局版本达到 25、最终平均 loss 小于 `3.2`。

## 初始状态

- 初始代码 commit：`8f77574`。
- 执行环境：Miyabi 登录节点 `miyabi-g1`，无 PBS allocation。
- 作业状态：提交前没有未完成作业。
- 项目限制：最多同时运行 16 个 Miyabi-G 作业；提交前使用量为 0。
- `debug-g` 在提交前处于 `ENABLE, START` 状态。

## 初始发现

用户指定的场景名称是 `syncer_failureous`，但当前提交脚本和 Supervisor 只接受旧名称 `syncer_failure`。按当前设计删除旧名称，并统一以下位置：

1. `submit.sh` 的场景参数和帮助文本。
2. `scenario_supervisor.py` 的场景注册表。
3. 根 README 和 Experiment 04 README 的当前使用说明。

当前 Supervisor 的 loss 门禁为 `3.5`，不能证明用户要求的 `loss < 3.2`。本轮将门禁和对应文档统一为严格小于 `3.2`。这些修改只修正实验入口和验收逻辑，不改变训练、故障注入、故障恢复或模型计算路径。

历史 `syncer_failure` 结果来自 2026-08-13，最终平均 loss 为 `3.2434299961850046`。该结果使用旧代码和旧配置，且不满足本任务的 loss 目标，因此不能作为当前基线。

## 提交前检查

提交前必须完成以下检查：

1. 提交实验入口和验收逻辑修改，使 formal source scopes 恢复 clean。
2. 运行 `bash -n scripts/miyabi/agent/*.pbs` 和 `bash -n do_experiments/full_protocol/experiment04/run_experiment.pbs`。
3. 确认全部 PBS 脚本使用字面量 `#PBS -W group_list=xg24i002`。
4. 通过唯一允许的命令提交基线。

## 实验结果

待基线作业完成后补充。
