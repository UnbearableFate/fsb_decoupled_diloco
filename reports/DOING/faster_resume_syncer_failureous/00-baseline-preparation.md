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

- source commit：`0b7e7e9a984a525be7a6e4b39ced15a3d40563c2`。
- Supervisor job：`2672451.opbs`，`Exit_status=0`，PBS walltime 为 `1128 s`。
- 后继 Syncer job：`2672599.opbs`，`Exit_status=0`。
- run ID：`plan04_e6_syncer_failureous_20260823_115805`。
- evidence：`reports/DOING/plan04/artifacts/20260823_115805_e6_syncer_failureous.json`。
- evidence 状态：`PASS`，`errors=[]`。
- 训练时间：`1074.9220054149628 s`。
- 最终平均 loss：`3.078390273787081`。
- Merge contributor 数：最小 4、平均 `7.16`、最大 8。
- Merge 分布：4 个 contributor 为 2 次，5 个为 3 次，6 个为 2 次，8 个为 18 次。
- version 1 到 version 25 的提交跨度：`934.8232684135437 s`；平均提交间隔为 `38.95096951723099 s`。

故障时序符合场景定义。主 Syncer 提交后 `60.754069566726685 s` 被终止；后继 Syncer 在 `29.24605441093445 s` 后提交。后继 Syncer 从提交到取得 leadership 用时 `8.158556938171387 s`，从 leadership 到 runtime ready 用时 `3.711376667022705 s`，读取 version 0 checkpoint 用时 `0.8699796199798584 s`。恢复启动不是主要耗时来源。

主要耗时来自 25 次 merge 中的 18 次 8-contributor merge。Learner 长时间保持同步，使每个全局版本大多等待全部 8 个 proposal。version 25 提交后，终态数据库在 `32.71960401535034 s` 后完成；Syncer 又等待 artifact orphan grace 并执行第二次 maintenance，`terminal_finalized` 事件比数据库终态晚 `27.14040756225586 s`。其中固定的 20 秒等待不会改善本次实验的训练结果，只用于尝试清理刚进入 grace period 的 orphan artifact。

本次还记录了 2 次瞬时 `proposal_ingest_rejected`，错误均为 `proposal receipt reference is missing or mismatched`。后续扫描成功摄取 proposal，未导致实验失败。
