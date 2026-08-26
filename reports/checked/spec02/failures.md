# Spec 02 失败记录

## 2026-08-26T00:39:50+09:00 · `6991be0c` · `target-invalid`

初始 `bash -n` 静态检查通过。随后在 Miyabi-C 登录节点 `miyabi-c2` 直接执行 `.venv/bin/python do_experiments/full_protocol/experiment05/validate.py`，进程以 `126` 退出。`.venv/bin/python` 指向 Linux aarch64 解释器，而 Miyabi-C 登录节点不能执行该解释器；该结果不代表 validator 产品失败。

后续动作：所有依赖 GPU 项目 `.venv` 的 login-side validator 和提交命令应在 Miyabi-G 登录环境执行；Miyabi-C 仅保留架构无关的 shell/PBS 静态检查。接受站点主机密钥后的 SSH 重试通过主机身份阶段，但账户仅允许 public-key 登录且当前会话没有可用密钥，仍无法进入 Miyabi-G 登录节点。正式提交前需要采用不降低 validator 身份约束的站点内可用路径。

## 2026-08-26T01:23:45+09:00 · `6991be0b` · `product-failure`

计算节点 `mg0032` 的首轮聚焦测试为 `2 failed, 163 passed`。两个失败都来自 admission 时间校验顺序：非正 bootstrap timeout 先触发 overlap 关系错误，而不是字段自身的正数约束。实现改为先验证两个时间值均大于 0，再验证 overlap 不超过 timeout。相同聚焦集合随后为 `165 passed`。证据：`logs/spec02/2880907_pytest_focused_1.log`、`logs/spec02/2880907_pytest_focused_2.log`。

## 2026-08-26T01:23:45+09:00 · `6991be0b` · `product-failure`

首次真实 GPT-2/WikiText-2 cold smoke 在数据构建阶段失败。Syncer 已成功下载固定 revision 的数据，但 tokenizer 返回 Hugging Face `BatchEncoding`（实现 `Mapping`，不是内建 `dict`）；builder 因类型检查过窄报 `DataArtifactError: tokenizer returned invalid input_ids`。Learner 尚未取得 latest，该运行不产生产品结论。已改为接受非字符串 `Mapping`/`Sequence` 合同，并把固定预处理测试改为 BatchEncoding-like `UserDict`。证据：`logs/spec02/spec02_smoke_cold_2880907/syncer.log` 和 `logs/spec02/2880907_real_smoke_driver.log`。

## 2026-08-26T01:29:19+09:00 · `48c3d2a7` · `harness-failure`

首次网站 Reference 生成发现 `fs_diloco.storage.allocation_local` 缺少生成器模块说明，生成器按 coverage contract 拒绝继续。补充该当前模块的 summary/description 后，生成成功：63 modules、1,403 symbols。随后首轮 rendered HTML 测试因 `website/app/site.ts` 的 source revision 仍指向旧提交而得到 `22 pass, 1 fail`；更新为实现提交 `48c3d2a7…d42f` 后，重跑为 `23 pass, 0 fail`。TypeScript 和 ESLint 检查同时通过。证据：`logs/spec02/2880907_website_reference.log`、`2880907_website_reference_retry.log`、`2880907_website_test.log` 和 `2880907_website_test_retry.log`。

## 2026-08-26T01:34:33+09:00 · `fa644731` · `harness-failure`

首个 clean-candidate login-side static artifact 为 `FAIL`，唯一失败项是 `fixed_baseline_reference`。此前 Spec 01 报告完成后，忽略目录 `runs/torch_ddp_baselines/...` 的历史大对象已被清理；旧 validator 仍要求这些运行目录存在。当前设计改为 SHA-256 固定已验证且纳入版本控制的 `reports/DOING/spec01/experiment05_summary.csv`，精确选择 DDP 和 periodic-average 两行，不扫描历史 run 目录或模糊匹配。Baseline 仍只作诊断，不进入产品 PASS。失败 artifact：`logs/spec02/spec02_static_validation_fa64473.json`（SHA-256 `3a40fa18bbfd14001a023e89491f3586226078b618d36bab4107ef372308fb05`）。

## 2026-08-26T02:09:42+09:00 · `bbb09b0f` · `harness-failure`

首次正式 Experiment 04 cold run（Supervisor `2881169.opbs`，run `plan04_e5_learner_failure_staggered_20260826_013545`）在训练前失败。Supervisor 从提交时间原点固定等待 60 秒后立即查询 admission；九个 child job 在该边界仍全部排队，scheduler history 均无 `stime`，却被误判为“无 admitted bootstrap learner”并清理。Supervisor `Exit_status=1`、walltime `00:01:12`，所有 owned child job 均已终止，无产品结论且未生成 cache。修复为保留 60 秒故障时序下限，并在最多 300 秒内等待任一已提交 bootstrap Learner 真正 admission 后再选择 victim，避免把 scheduler startup latency 误当产品失败。失败 artifact：`reports/DOING/spec02/artifacts/20260826_013545_e5_learner_failure_staggered.json`；scenario state：`logs/plan04/plan04_e5_learner_failure_staggered_20260826_013545/scenario_state.json`。
