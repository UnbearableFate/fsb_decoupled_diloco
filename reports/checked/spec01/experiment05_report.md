# Experiment 05 实验报告

## 结论

Experiment 05 的七个 current-design 场景全部通过。

每个正式场景均满足以下条件：

- `read_immutable_json()` 可复验结构化 artifact 的 canonical digest；
- 所有 validity conditions 为 `true`；
- 最终 authority Syncer child 退出码为 `0`；
- `global_version == 25`；
- finite `final_mean_loss < 3.3`；
- finite canonical `training_time_seconds < 1200`。

七个场景均使用单个九节点 PBS allocation。rank 0–7 分别运行 Learner，rank 8 运行 Syncer。运行期间未由 actor 提交或取消 PBS 作业。

## 实验方法

实验严格按以下顺序执行：

1. `normal`
2. `stagger_4_4`
3. `stagger_3_3_2`
4. `learner_failure_simultaneous`
5. `learner_failure_staggered`
6. `syncer_failureous`
7. `dual_syncer`

只有前一场景取得 reader-valid、场景 valid、产品 PASS 后，才提交下一场景。每个正式候选均来自 clean Git commit。所有正式 artifact 均使用唯一 current gate `finite_final_mean_loss_below_3_3`。

固定复用以下 Baseline，未提交新的 Baseline 作业：

- DDP：`20260824_144808_torch_ddp_gpt2_wikitext2_8n_5000`
- periodic average：`20260824_144808_torch_periodic_average_gpt2_wikitext2_8n_5000`

## 正式结果

| 场景 | run ID | PBS job | PBS walltime | final loss | canonical time | 结果 |
|---|---|---|---:|---:|---:|---|
| `normal` | `experiment05_e1_normal_20260825_110444` | `2846176.opbs` | 00:09:43 | 3.189458129685372 | 561.7729110717773s | PASS |
| `stagger_4_4` | `experiment05_e2_stagger_4_4_20260825_111934` | `2847127.opbs` | 00:10:14 | 3.1914904034510254 | 594.0258584022522s | PASS |
| `stagger_3_3_2` | `experiment05_e3_stagger_3_3_2_20260825_122407` | `2852182.opbs` | 00:10:04 | 3.1610120278783143 | 581.6072342395782s | PASS |
| `learner_failure_simultaneous` | `experiment05_e4_learner_failure_simultaneous_20260825_132943` | `2855912.opbs` | 00:09:43 | 3.20221055559814 | 559.3549916744232s | PASS |
| `learner_failure_staggered` | `experiment05_e5_learner_failure_staggered_20260825_134354` | `2856285.opbs` | 00:09:48 | 3.190118473768234 | 565.1592206954956s | PASS |
| `syncer_failureous` | `experiment05_e6_syncer_failureous_20260825_145035` | `2857337.opbs` | 00:09:55 | 3.202461651824415 | 573.692373752594s | PASS |
| `dual_syncer` | `experiment05_e7_dual_syncer_20260825_152714` | `2858226.opbs` | 00:09:35 | 3.20284746626392 | 552.3906223773956s | PASS |

汇总统计：

- final loss：最小值 `3.1610120278783143`，最大值 `3.20284746626392`，均值 `3.19137124406706`；
- canonical training time：最小值 `552.3906223773956s`，最大值 `594.0258584022522s`，均值 `569.7147446019309s`；
- 七个场景的 final global version 均为 `25`；
- 七个场景的 PBS `Exit_status` 均为 `0`。

## 场景证据

### 启动时序

- `stagger_4_4`：ranks 0–3 在场景原点后约 `0.03–0.20s` 启动，ranks 4–7 在约 `30.002s` 启动；两批均满足 10 秒窗口。
- `stagger_3_3_2`：三批分别在约 `0.02–0.20s`、`30.002s`、`60.002s` 启动；三批均满足 10 秒窗口。
- 所有场景均在九个 rank 完成统一屏障并观察共同场景时间原点后启动 actor。

### Learner replacement

两个 Learner 故障场景均在 rank 0 对已记录 actor process group 执行 SIGKILL。旧进程组确认消失后，leader 根据 immutable termination receipt 创建 durable `allocation_local_sigkill` authorization。

replacement 保持以下身份不变：

- rank 和 stream；
- hostname；
- PBS job ID；
- placement ID；
- 常驻 wrapper。

placement epoch、stream epoch 和 admission generation 从 `1` 推进到 `2`。replacement 未触发 scheduler submission，最终以 `terminal_graceful_ack` 正常退出。

### Syncer failure 和 dual Syncer

- `syncer_failureous`：primary Syncer 在场景约 `60s` 被 SIGKILL；观察终止后等待 `30.001595s`，successor 在同 rank 8、host、PBS job 和 wrapper 启动。authority epoch 1 变为 `expired`，由 epoch 2 supersede；epoch 2 发布终态并正常退出。
- `dual_syncer`：primary 与 candidate 在 rank 8、同 host `mg1003` 和同一 PBS allocation 内重叠 `30.025521993637085s`。重叠期间 authority ownership 保持单一。primary epoch 1 过期后，candidate 获取 epoch 2，发布 version 25 终态并作为最终 authority child 正常退出。

## `tools/summarize_runs.py` 汇总

使用精确七个正式 Full Protocol run 目录和两项固定 Baseline 调用 `tools/summarize_runs.py`。输出如下：

- `reports/DOING/spec01/experiment05_summary.csv`
  - 9 个数据行：7 个 Full Protocol + 2 个 Baseline；
  - SHA-256：`1305fd4b030c5f239a8ff25cbfe36bec65e7e13c593c20e2de5d1cb30e274d29`。
- `reports/DOING/spec01/experiment05_comparison.json`
  - 14 项比较：每个 Full Protocol 场景分别与 DDP、periodic-average 比较；
  - 14 项 `comparable_identity=true`，0 项 `investigation_required=true`；
  - SHA-256：`ca554a6afe39773e7f866e15ae36c7222c4e1c5991b7658f406f7d51aa21288c`。

Baseline 比较仅用于诊断，不进入产品 PASS：

- 相对 DDP，Full Protocol loss 高 `7.68%–9.11%`，canonical time 低 `48.60%–52.20%`；
- 相对 periodic average，Full Protocol loss 高 `5.41%–6.80%`，canonical time 低 `40.81%–44.96%`；
- 所有差异均未触发汇总工具的 `0.3` investigation threshold。

## 执行问题与修复

实际执行期间发现并修复以下问题：

1. actor Python 被 `Path.resolve()` 解引用，丢失 virtualenv site-packages；改为保留 `.venv/bin/python` symlink，并增加 MPI 前依赖 preflight。
2. run descriptor 缺少数据游标要求的 immutable `dataset_identity`；新增 dataset/tokenizer identity，并与 resolved config 精确比对。
3. workload validator 只读取 hot SQLite `updates`，忽略已归档 authority history；改为校验 committed audit batch manifest、文件 digest 和 batch identity，再与 hot rows 合并。
4. immutable evidence 在整数 mapping key JSON 编码前后产生排序差异；publisher 改为先 JSON round-trip 规范化，再计算 content digest。
5. 用户将最终 loss 门槛调整为严格 `<3.3`；Spec、实现、validator、文档和需求矩阵统一使用新 gate，不保留旧 gate alias。
6. 汇总 CSV 默认使用 CRLF，无法通过 repository `git diff --check`；`tools/summarize_runs.py` 固定输出 LF，并重新生成相同九行数据。

所有无效尝试、旧 gate 运行和修复证据记录在 `reports/DOING/spec01/failures.md` 与 `progress.md`。这些运行不进入本报告的正式七场景结果。

## 最终验证与结论

- 静态 artifact 为 PASS，SHA-256 `75424ce08ee72c18de4f0a7847fb417290e7f9968d0e0c834a3b47b1a660be05`，source snapshot `d0d3730472fcf63362a3dab6c221fa38600a328e1390be4f4d674554d61a2c0c`。
- 最终 compute job `2860048.opbs` 在 aarch64 `.venv` 复核 22 个 Python 文件：Ruff check/format check 均通过，聚焦测试 `148 passed in 8.22s`。
- Experiment 04 五个文件的 SHA-256 与执行前快照一致；Miyabi 无未结束作业。

Experiment 05 的七个场景均 reader-valid、有效且满足四项产品门槛。固定 Baseline 汇总和最终报告已生成，需求矩阵 16 项均有静态、测试或 runtime 证据，实验目标完成。
