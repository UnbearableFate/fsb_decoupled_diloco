# Spec 03 Experiment 05 实验报告

## 结论

Experiment 05 的七个场景均在 clean candidate
`a7a95aa3a401d1445d19e926bffd431730259a65` 上完成，正式 artifact 均可按 canonical JSON
规则回读，validity 和四项产品 gate 全部为 true，global version 均为 25。

七场最终 loss 的算术平均值为 `3.1930113136209544`，低于 `3.3`。单场 canonical global
training time 最大值为 `574.6396250724792 s`，低于 `1200 s`。因此 Spec 03 的两项全局
训练指标均通过。

## 正式结果

| 场景 | PBS job | Final loss | Canonical time | 状态 |
|---|---|---:|---:|---|
| `normal` | `2951850.opbs` | `3.186909` | `560.896 s` | PASS |
| `stagger_4_4` | `2954401.opbs` | `3.186738` | `568.692 s` | PASS |
| `stagger_3_3_2` | `2953468.opbs` | `3.175152` | `574.640 s` | PASS |
| `learner_failure_simultaneous` | `2953472.opbs` | `3.210877` | `538.827 s` | PASS |
| `learner_failure_staggered` | `2953471.opbs` | `3.190890` | `561.991 s` | PASS |
| `syncer_failureous` | `2953469.opbs` | `3.199186` | `565.518 s` | PASS |
| `dual_syncer` | `2953470.opbs` | `3.201327` | `531.530 s` | PASS |

所有运行使用同一 warm data artifact：recipe
`f5885aff463ed6693b53cf7781169cad4e363c41fc8173ba96056e1f1cea3fa7`，payload
`f9352328ac452ccc048dc62c28557bd91d07791e0b91925adceea16e7bd7adc7`。故障场景中的
replacement 和 Syncer 接管均由各自结构化 validity 条件确认；最终 authority Syncer child
均正常退出，所有 resident rank wrapper 均完成清理。

## 汇总

在计算节点作业 `2955078.opbs` 中，以七个明确 run 目录调用
`tools/summarize_runs.py`。工具返回 `added=7 duplicates=0 total=7`；输出 CSV 有一行表头和
七行唯一 run，SHA-256 为
`24af32e21eb3dfa952637ef08de6a06474785d2d0106f6ca050f82d6755e0018`。输入没有使用
`latest`、glob 或递归根目录。

## Baseline 比较

历史 DDP baseline 的 final loss/time 为 `2.935430 / 1155.681 s`；七场 Full Protocol
均值相对它的 loss 增加 `8.77%`，平均时间减少 `51.77%`。历史 periodic-average baseline
为 `2.998907 / 1003.646 s`；对应 loss 增加 `6.47%`，平均时间减少 `44.46%`。

Baseline 与当前运行 workload identity 一致，但源码提交不同，因此比较只用于诊断，不是
PASS/FAIL gate。当前实现也不再把 baseline metadata 当成 Experiment 05 配置事实源；实际
workload 只来自 materialized resolved config。

## 无效或未纳入正式汇总的运行

- `2950623.opbs` / `experiment05_e4_learner_failure_simultaneous_20260826_153447`：训练达到
  v25，四项产品 gate 全部通过，但旧 reader 把 replacement 产生的第九个合法 Learner
  incarnation 误判为 cache reader 数量错误，因此为 `INVALID/target-invalid`。reader 改为按
  场景期望 8 或 9 个 incarnation，并继续严格验证 stream 0–7 和每次 warm read；在
  `2951629.opbs` 对原 run 的定向回读通过。
- `2952843.opbs` / `experiment05_e2_stagger_4_4_20260826_160150`：产品和 validity 均 PASS，
  但 allocation-start provenance 记录到编辑器 swap file 导致的 `git_dirty=true`，因此不作为
  clean formal evidence。只重跑受影响的 `stagger_4_4`，未据此重跑其他场景。
- commit `5576cc67` 上的前三个有效运行和上述无效第四场均保留在失败/进度记录中，不进入
  最终七行汇总。

## 执行问题与修复

1. Experiment 04 cold smoke 暴露 reader 仍要求自动删除旧 checkpoint；当前设计已删除 online
   GC。reader 收敛为验证 authority 指向的 latest checkpoint 存在且全部保留对象不可写。
2. 首次 Experiment 05 submit 在 `qsub` 前发现 login host 无法执行 AArch64 项目 Python。
   definition validator 改为在 compute 节点执行，login submit 只负责静态前置条件和 `qsub`。
3. Learner replacement cache reader 使用固定 attempt 数量，见上节。修复后只执行直接相关的
   reader 回读与故障场景验证；后续不因非功能性代码或文档变化全量重跑实验。

## 已知风险

- 每个场景只有一次正式样本，结果不能估计训练方差或调度方差。
- Baseline 来自历史源码提交；虽 workload identity 相同，时间差仍可能包含实现和集群状态差异。
- 七场是 warm-cache 实验。cold builder 路径由独立 Experiment 04 真实运行覆盖，不应把这里的
  启动时间解释为 cold-start 成本。
- 本报告验证当前 25-version workload，不代表长期运行下 SQLite 体量或共享存储压力的上界。

## 证据索引

- 正式运行集合及 artifact digest：`formal_manifest.json`
- 七行统一指标：`experiment05_summary.csv`
- Baseline 聚合比较：`experiment05_comparison.json`
- 实施要求：`requirements.csv`
- 里程碑与失败：`progress.md`、`failures.md`
- 原始结构化 evidence：`artifacts/`
