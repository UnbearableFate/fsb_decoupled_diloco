# 第 11–15 次实验：缩短故障恢复训练时间

## 第 9、10 次耗时差异

第 10 次实验比第 9 次慢 `163.68 s`。故障调度和 replacement 启动没有造成该差异：第 10 次从 `qdel` 到 replacement admission 的时间为 `19.31 s`，比第 9 次的 `34.54 s` 短 `15.23 s`；proposal acknowledgement 平均时间也从 `6.00 s` 降至 `4.60 s`。

主要差异出现在全局版本提交节奏。第 9 次从 version 1 到 version 25 用时 `793.48 s`，第 10 次用时 `962.66 s`，差值为 `169.18 s`。该差值与总训练时间差 `163.68 s` 接近。第 9 次每个版本平均使用 `6.24` 个 contributor，version 12–23 多次以 `4–6` 个 contributor 提交；第 10 次平均使用 `7.92` 个 contributor，除前两个版本外均使用 `8` 个 contributor。第 10 次因此持续等待较慢的 proposal，平均版本提交间隔由 `33.06 s` 增至 `40.11 s`。

以上证据能够确定直接耗时来源，但不能仅凭两次异步运行断言 `inner_poll_interval_steps=3` 是唯一原因。固定的 3-step 探测改变了 Learner 看到新版本的相位，并使 8 个 Learner 长时间保持同一提交节奏；节点和文件系统时序也可能影响 contributor 分组。

## 受控尝试

后续只运行 `learner_failure_simultaneous`。每次只调整 `learner.inner_poll_interval_steps` 或 `sync.quorum_collection_grace_seconds`，并在 `experiment.yaml` 与 `fault_experiment.yaml` 中保持相同值。训练工作量、优化器、quorum 边界、故障注入和 scaling 配置不变。

第 11 次先将 `inner_poll_interval_steps` 从 `3` 调整为 `2`，恢复更频繁但仍以 optimizer step 为单位的探测。后续配置依据每次的训练时间、最终 mean loss、merge contributor 数和版本提交间隔确定。

## 第 11 次：每 2 个 inner steps 探测

- source commit：`694b5f8ebfcd5824e76cfbbec5efecce9e8458d2`。
- Supervisor job：`2616430.opbs`。
- run ID：`plan04_e4_learner_failure_simultaneous_20260823_010353`。
- evidence：`reports/DOING/plan04/artifacts/20260823_010353_e4_learner_failure_simultaneous.json`。
- 配置 SHA-256：`bff4b653d917a4f14e84a4dc162d137a07073293c5b2ae6e76c6f9fc708a6bf9`。
- 状态：`PASS`，evidence `errors=[]`。
- 训练时间：`1062.9042539596558 s`。
- 最终 mean loss：`3.074637980051339`。
- Merge contributor 数：最小 `7`，平均 `7.88`，最大 `8`。
- 平均版本提交间隔：`39.36 s`。
- 197 个完整 proposal acknowledgement 样本：平均 `3.79 s`，中位数 `3.54 s`，最大值 `12.61 s`。
- 故障 `qdel` 到 replacement launch request 为 `25.75 s`，到 replacement admission 为 `37.89 s`。

第 11 次比第 10 次缩短 `11.82 s`（`1.10%`），但仍比第 9 次慢 `151.86 s`。Contributor 仍接近 8，说明将探测间隔从 3 steps 缩短到 2 steps 没有恢复第 9 次在后半程形成的 4–6 contributor 分组。Evidence 同时记录非门禁诊断 `replacement does not prove exact expired-stream succession`；正式状态仍为 `PASS`，三个 acceptance 条件均通过。

第 12 次将 `inner_poll_interval_steps` 调整为 `1`，验证每个 optimizer step 探测是否能改变 Learner 的版本观察相位。`quorum_collection_grace_seconds` 暂时保持 `2.0 s`，避免同时改变两个变量。

## 第 12 次：每个 inner step 探测

- source commit：`b615ab5fad13b3c078efe2b44d709e1c3ba7061a`。
- Supervisor job：`2617927.opbs`。
- run ID：`plan04_e4_learner_failure_simultaneous_20260823_012835`。
- evidence：`reports/DOING/plan04/artifacts/20260823_012835_e4_learner_failure_simultaneous.json`。
- 配置 SHA-256：`7c70eb4e642cb88b32cec105ed19364cadeb489be5a5b79e8ecc4a6f8356b178`。
- 状态：`PASS`，evidence `errors=[]`。
- 训练时间：`1095.421309709549 s`。
- 最终 mean loss：`3.070345714148134`。
- Merge contributor 数：最小 `7`，平均 `7.88`，最大 `8`。
- 平均版本提交间隔：`40.76 s`。
- 198 个完整 proposal acknowledgement 样本：平均 `4.86 s`，中位数 `5.05 s`，最大值 `9.09 s`。
- 故障 `qdel` 到 replacement launch request 为 `22.68 s`，到 replacement admission 为 `35.98 s`。

第 12 次比第 11 次慢 `32.52 s`（`3.06%`），Contributor 分布没有变化。1-step 和 2-step 两次结果均未形成第 9 次的较小 contributor 分组，因此继续缩短 inner-step 探测间隔不能消除主要耗时。

第 13 次恢复当前较快的 `inner_poll_interval_steps=2`，并将 `quorum_collection_grace_seconds` 从 `2.0 s` 缩短到 `0.5 s`。该修改不改变 `quorum_min=4` 或 `quorum_max=8`，只缩短达到最小 quorum 后继续收集 proposal 的时间。

## 第 13 次：0.5 秒 quorum 收集窗口

- source commit：`ba6db9133194724a9b4c73deb2fbcc0cdc174fa6`。
- Supervisor job：`2621216.opbs`。
- run ID：`plan04_e4_learner_failure_simultaneous_20260823_021217`。
- evidence：`reports/DOING/plan04/artifacts/20260823_021217_e4_learner_failure_simultaneous.json`。
- 配置 SHA-256：`4dceb465310170eff9c0bf8555f2d1cf7f5f43e019b5b02561ec6d7491142674`。
- 状态：`PASS`，evidence `errors=[]`。
- 训练时间：`809.5115303993225 s`。
- 最终 mean loss：`3.1613879104331137`。
- Merge contributor 数：最小 `4`，平均 `5.52`，最大 `8`。
- 平均版本提交间隔：`29.30 s`。
- 139 个完整 proposal acknowledgement 样本：平均 `5.32 s`，中位数 `4.54 s`，最大值 `18.14 s`。
- 故障 `qdel` 到 replacement launch request 为 `27.59 s`，到 replacement admission 为 `53.98 s`。

第 13 次比第 12 次缩短 `285.91 s`（`26.10%`），比此前最快的第 9 次缩短 `101.53 s`（`11.14%`），也比 `normal` 参考缩短 `19.88 s`（`2.40%`）。最终 mean loss 比 `normal` 高 `0.04400`（`1.41%`），仍低于正式门禁 `3.5`。本次结果确认主要优化旋钮是 quorum 收集窗口，而不是 inner-step 探测频率。

第 14 次保持 `inner_poll_interval_steps=2`，将 `quorum_collection_grace_seconds` 进一步缩短到 `0.1 s`，测试接近最小等待时的训练时间和 loss。

## 第 14 次：0.1 秒 quorum 收集窗口

- source commit：`0da5a8e49d9ad9ec5f5f511de281a5069c54742b`。
- Supervisor job：`2622535.opbs`。
- run ID：`plan04_e4_learner_failure_simultaneous_20260823_022844`。
- evidence：`reports/DOING/plan04/artifacts/20260823_022844_e4_learner_failure_simultaneous.json`。
- 配置 SHA-256：`712a1506f1758b753771bf64a06c7255542d720ad86bbdeaa6eacf9ffa0296cd`。
- 状态：`PASS`，evidence `errors=[]`。
- 训练时间：`934.6947016716003 s`。
- 最终 mean loss：`3.1443031103536487`。
- Merge contributor 数：最小 `4`，平均 `6.68`，最大 `8`。
- 平均版本提交间隔：`34.40 s`。
- 168 个完整 proposal acknowledgement 样本：平均 `4.80 s`，中位数 `4.04 s`，最大值 `13.15 s`。
- 故障 `qdel` 到 replacement launch request 为 `10.36 s`，到 replacement admission 为 `34.11 s`。

第 14 次比第 13 次慢 `125.18 s`（`15.46%`）。虽然配置窗口更短，但本次平均 contributor 从 `5.52` 增至 `6.68`，版本提交间隔也从 `29.30 s` 增至 `34.40 s`。这再次说明异步 proposal 到达相位会显著影响单次结果；更短的窗口不保证每次都选择更小的 batch。

第 15 次恢复当前最佳配置：`inner_poll_interval_steps=2`、`quorum_collection_grace_seconds=0.5 s`。该次用于复测第 13 次结果，并决定最终保留配置。

## 第 15 次：复测 0.5 秒 quorum 收集窗口

- source commit：`341831d11c9c2ee1fceb88fee47750d1e6f3ab41`。
- Supervisor job：`2624129.opbs`。
- run ID：`plan04_e4_learner_failure_simultaneous_20260823_024656`。
- evidence：`reports/DOING/plan04/artifacts/20260823_024656_e4_learner_failure_simultaneous.json`。
- 配置 SHA-256：`4dceb465310170eff9c0bf8555f2d1cf7f5f43e019b5b02561ec6d7491142674`。
- 状态：`PASS`，evidence `errors=[]`。
- 训练时间：`864.689531326294 s`。
- 最终 mean loss：`3.176732352040708`。
- Merge contributor 数：最小 `4`，平均 `6.08`，最大 `8`。
- 平均版本提交间隔：`30.98 s`。
- 152 个完整 proposal acknowledgement 样本：平均 `4.56 s`，中位数 `4.53 s`，最大值 `15.14 s`。
- 故障 `qdel` 到 replacement launch request 为 `26.41 s`，到 replacement admission 为 `48.85 s`。

第 15 次比第 9 次缩短 `46.35 s`（`5.09%`），比第 10 次缩短 `210.04 s`（`19.54%`）。最终 mean loss 比 `normal` 高 `0.05935`（`1.90%`），正式门禁仍通过。两次 `0.5 s` 运行的平均训练时间为 `837.10 s`；第 13 次的 `809.51 s` 是全部 15 次实验中的最快结果。

## 结论

| 次数 | inner-step 探测间隔 | quorum 收集窗口 | 训练时间 | 最终 mean loss | 平均 contributor |
| --- | ---: | ---: | ---: | ---: | ---: |
| 11 | 2 steps | 2.0 s | 1062.90 s | 3.07464 | 7.88 |
| 12 | 1 step | 2.0 s | 1095.42 s | 3.07035 | 7.88 |
| 13 | 2 steps | 0.5 s | 809.51 s | 3.16139 | 5.52 |
| 14 | 2 steps | 0.1 s | 934.69 s | 3.14430 | 6.68 |
| 15 | 2 steps | 0.5 s | 864.69 s | 3.17673 | 6.08 |

第 10 次变慢的直接原因是 version 1–25 提交跨度增加。第 9、10 次的该跨度分别为 `793.48 s` 和 `962.66 s`，差值 `169.18 s`，可以解释总训练时间差 `163.68 s`。第 10 次几乎每个版本都收集 8 个 contributor，因此持续等待较慢 proposal。故障 replacement 和 acknowledgement 反而更快，不是主要耗时来源。

第 11、12 次进一步证明 inner-step 探测间隔不是主要旋钮：1-step、2-step 与 3-step 运行都接近 8 个 contributor。将 quorum 收集窗口缩短为 `0.5 s` 后，两次运行均形成较小 batch，并稳定快于第 9 次。`0.1 s` 没有继续改善，说明单次结果仍受异步到达相位影响，窗口并非越短越快。

最终保留 `inner_poll_interval_steps=2` 和 `quorum_collection_grace_seconds=0.5`。代码默认值仍为 3 steps；Plan 04 配置显式覆盖为 2 steps。`experiment.yaml` 与 `fault_experiment.yaml` 的共同训练配置保持一致，差异仅限 run identity 和 scaling。

第 11–15 次 evidence 均为 `PASS` 且 `errors=[]`。这些 evidence 均保留非门禁诊断 `replacement does not prove exact expired-stream succession`；该诊断没有改变三个正式 acceptance 条件，但需要在后续协议审计中单独处理。
