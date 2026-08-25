# spec01 执行包

## 身份与启动事实

- Spec ID：`spec01`
- Spec：`plans/DOING/spec01.md`
- 启动分支：`experiments05`
- 实施分支：`codex/spec01`
- Branch point 和启动 `HEAD`：`4a537f57b078d2391b51f91e117412604f1f4af7`
- 启动 `git status --porcelain=v2`：无输出，index 与工作树均为 clean。
- `plans/workflow.md` 最近提交：`4a537f57b078d2391b51f91e117412604f1f4af7`（`2026-08-24T23:10:48+09:00`，`add new spec`）
- `plans/workflow.md` 当前 SHA-256：`e293a653ca2c2b492ded5cac075c9193c01089e9a839857dbc59d1b62c34a760`
- `plans/workflow.md` 当前状态：未 staged、未 unstaged；文件与 `HEAD` 一致。
- 启动环境：Miyabi control plane `miyabi-c1`，无 `PBS_JOBID` 和 `PBS_NODEFILE`。最终静态复核所在 control plane 为 `miyabi-c2`；compute-side 检查使用用户授权的 `2798742.opbs` / `mg0021`。

Spec 描述了启动时已有 staged 修改和删除，但现场检查没有发现未提交内容。创建 `codex/spec01` 前后均保持 clean；没有恢复或修改已删除的 `scripts/miyabi/agent` 历史文件。

## Experiment 04 启动快照

Experiment 04 在创建实施分支前的当前文件 SHA-256 如下。实施期间只读，必须保持不变。

| 路径 | SHA-256 |
|---|---|
| `do_experiments/full_protocol/experiment04/experiment.yaml` | `adf640802367a713a9e6610f7df33554ceeef4ba5a9d0b273f985879c946f2b2` |
| `do_experiments/full_protocol/experiment04/README.md` | `16ef5bcf0db42503681207ee4614bb694b1c41471bf249af5bcabf071ae5307d` |
| `do_experiments/full_protocol/experiment04/run_experiment.pbs` | `708609f68d474c309984d5b85c2145b183ef8e9d4277f11df180d7921fc96177` |
| `do_experiments/full_protocol/experiment04/scenario_supervisor.py` | `8fa7b1e7758d432b9f0a5828386f6404e3183501447601f07410e32cfb7faca5` |
| `do_experiments/full_protocol/experiment04/submit.sh` | `e456dc656c4069837e24746a22ad863fa43afeb42dcc6193472f457fb36d71fd` |

`__pycache__` 不是实施输入，也不属于本 Spec。

## 实现范围

- 实验实现位于 `do_experiments/full_protocol/experiment05/**`，执行记录和汇总位于 `reports/DOING/spec01/**`。
- `fs_diloco/**` 和现有测试补齐 allocation-local replacement 授权闭环、descriptor `created_at`、dataset/tokenizer identity、Syncer startup admission 和 immutable authority receipt 契约。
- Experiment 04 保持启动哈希不变；未新增 Baseline 作业，也未恢复历史脚本。
- 九节点正式场景只在用户授权后提交；未 push、merge 或修改 `main`。

## 验证策略

1. 在 control plane 运行 shell/PBS 语法、Python 语法、结构化配置、Experiment 05 validator、`git diff --check` 和 repository-wide 引用检查。
2. 在 1 节点 `interact-g` compute allocation 使用 aarch64 `.venv` 运行 Ruff、聚焦 pytest 和 validator。
3. 每个正式候选先提交为独立 clean Git commit，再按固定顺序一次只提交一个九节点场景。
4. 每个场景先验证 artifact digest 和运行有效性，再计算四项产品 PASS；只有前一场景 reader-valid、valid 且 PASS 才提交下一场景。
5. 七场景完成后，以精确 run 目录调用 `tools/summarize_runs.py`，生成统一 CSV、Baseline comparison JSON 和最终报告。

## 证据复用边界

Experiment 05 只固定复用身份严格匹配的既有 DDP 和 periodic-average summary。旧 Experiment 04 场景运行不能证明九节点 allocation、统一屏障、allocation-local replacement、最终 Syncer child-exit 或 Experiment 05 的四项产品门槛。Baseline 比较独立于场景产品 PASS。

本地静态结果固定在 `reports/DOING/spec01/static_validation.json`，其 `source_snapshot.aggregate_sha256` 为 `d0d3730472fcf63362a3dab6c221fa38600a328e1390be4f4d674554d61a2c0c`。最终 compute-side Ruff 和 pytest 日志位于 `logs/experiment05/spec01_2859866_{ruff_final,pytest_final}.log`。

## 正式顺序运行结果

| 场景 | PBS job | run ID | source commit | validity | 产品结果 | loss | canonical time |
|---|---|---|---|---|---|---:|---:|
| `normal` | `2846176.opbs` | `experiment05_e1_normal_20260825_110444` | `cd4948b91b629eec5d2bd349d604c4d46e42b5ff` | valid | PASS | 3.189458129685372 | 561.7729110717773s |
| `stagger_4_4` | `2847127.opbs` | `experiment05_e2_stagger_4_4_20260825_111934` | `5d120757b9017d34790a3c5fd69f3fd76333ba6b` | valid | PASS | 3.1914904034510254 | 594.0258584022522s |
| `stagger_3_3_2` | `2852182.opbs` | `experiment05_e3_stagger_3_3_2_20260825_122407` | `a1a0166af54f4c8ea30d79cb632521c23a2ad683` | valid | PASS | 3.1610120278783143 | 581.6072342395782s |
| `learner_failure_simultaneous` | `2855912.opbs` | `experiment05_e4_learner_failure_simultaneous_20260825_132943` | `ec402fa0998197bdfd9215f02da68ac6279aa3f0` | valid | PASS | 3.20221055559814 | 559.3549916744232s |
| `learner_failure_staggered` | `2856285.opbs` | `experiment05_e5_learner_failure_staggered_20260825_134354` | `25aaa7845bd5295fd3302fd27e4dc74d6087d2a2` | valid | PASS | 3.190118473768234 | 565.1592206954956s |
| `syncer_failureous` | `2857337.opbs` | `experiment05_e6_syncer_failureous_20260825_145035` | `44aab3b2d50dc31aa8b7bb47c0b03b13053d493f` | valid | PASS | 3.202461651824415 | 573.692373752594s |
| `dual_syncer` | `2858226.opbs` | `experiment05_e7_dual_syncer_20260825_152714` | `d435ba7b100c52c2d9658303033bb781bf37dd62` | valid | PASS | 3.20284746626392 | 552.3906223773956s |

只有 artifact 可由 `read_immutable_json()` 复验、场景 valid 且 current-design 产品 PASS 后才进入本表并允许提交下一场景。digest 修复前的 artifacts 和 loss gate 调整前的 artifacts 均不进入正式结果；相关诊断记录保留在 `progress.md` 与 `failures.md`。
