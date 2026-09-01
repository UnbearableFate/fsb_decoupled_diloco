# Training Validation Failures

## 2026-09-01T09:02:10Z — G0 evidence-command errors

- Classification: `harness-failure`; no product behavior failed.
- Evidence: `g0/validation-1.log`.
- The first environment probe requested a nonexistent `ruff.__version__` attribute.
  A later `ruff --version` command recorded version `0.15.21` successfully.
- The final residual search matched the allowed function name `clip_grad_norm_`
  because its pattern included the broad text `grad_norm`. Its `exit 1` ended the
  interactive shell after all Ruff, pytest, CUDA, configuration, and compilation
  checks had passed. A corrected control-plane search limited the forbidden metric
  field to `"grad_norm"` and passed. No rerun of project code was required.
- Allocation `3278147.opbs` ended cleanly with historical state `F` and exit status
  `0`; no task-owned process or job remained.

## 2026-09-01T09:25:55Z — G1 evidence-command error

- Classification: `harness-failure`; no product behavior failed.
- A control-plane residual search supplied a newline escape without ripgrep's
  multiline option for its first pattern. The corrected search used `-U` only for
  the YAML pattern and completed. It found no obsolete current config or runtime
  references; the remaining old symbols are generated website Reference data,
  whose generator cannot be run in this task because repository policy forbids
  computing SHA-256.
- Allocation `3278289.opbs` independently completed all affected validation with
  historical state `F`, exit status `0`, and used walltime `00:08:33`.

## 2026-09-01T10:06:24Z — G2 correction reruns

- Classification: `harness-failure`; no production behavior failed.
- Evidence: `g2/validation-1.log`.
- The initial Ruff format check correctly found four newly edited files and was
  followed by the formatter and a passing check. During final hardening, the
  replacement-Syncer test first reused a fake directory whose helper lacked
  `exist_ok=True`; that isolated test-harness error produced one failure among
  154 tests. The helper was corrected for the intended resume case, after which
  all 158 affected tests passed.
- W&B 0.28.0 emits six internal `DeprecationWarning` records during the real
  offline-run test. They do not alter the locked SDK behavior or output and are
  retained rather than suppressed.
- Allocation `3278421.opbs` ended with historical state `F`, exit status `0`,
  and used walltime `00:18:53`.

## 2026-09-01T10:44:35Z — G3 DDP compiler harness failure

- Classification: `harness-failure`; the runs produced no formal evidence and do
  not count toward `VAL-002`.
- Job `3278543.opbs` reached the actual eight-rank DDP forward but stopped before
  optimizer step 1. On every rank, PyTorch Inductor's Triton driver setup invoked
  the site `nvc` compiler and received a nonzero exit status while compiling its
  generated `cuda_utils.c` extension. The scheduler ended the job with historical
  state `F`, exit status `1`, and used walltime `00:00:44`.
- The simultaneously submitted, same-candidate AdamW periodic-average job
  `3278544.opbs` compiled and passed all 500 steps. The equivalent Muon
  periodic-average job `3278547.opbs` also compiled and passed. Muon DDP job
  `3278546.opbs`, however, reproduced the same all-rank `nvc` failure before step
  1. This negative evidence isolates the failure to the DDP compile path or an
  interaction between two concurrent compile waves, not to the optimizer step or
  dataset; the common DDP path must be diagnosed before replacement submission.
- Retained evidence is
  `logs/torch_ddp_baselines/73276ac5941f/20260901_193355_torch_ddp_adamw_gpt2_wikitext2_8n_500_allocation.log`.
  Allocation `3278565.opbs` confirmed that the site module exports
  `CC=/work/opt/.../nvc`. Forced clean-cache probes with `CC=/bin/gcc` passed both
  Triton driver initialization and an actual compiled GPT-2 forward/backward on
  GH200. The candidate launchers now set `/bin/gcc` for every baseline and
  Experiment 05 rank, followed by the smallest affected checks. The queued
  candidate-`73276ac` FS job `3278548.opbs` was canceled before start.

## 2026-09-01T10:53:30Z — G3 replacement-candidate launch failures

- Job `3278588.opbs` is a `harness-failure`. The candidate placed `CC=/bin/gcc`
  in the environment passed to the remote login shell, but the actual DDP actors
  still invoked the site `nvc` compiler and failed before optimizer step 1. The
  correction now exports `CC=/bin/gcc` inside that shell immediately before the
  Python entry point; allocation `3278592.opbs` passed the corresponding forced
  clean-cache Triton probe and affected checks.
- Job `3278585.opbs` is independently `infra-invalid`. Its rank-0 rendezvous store
  on `mg0001` closed before the production run initialized; all peers exhausted
  the bounded rendezvous window, no manifest or formal health artifact was
  published, and the scheduler recorded exit status `1` after `00:01:23`.
- Candidate `e65342e` is rejected for the baseline matrix. Its successful paired
  periodic-average artifacts remain immutable historical evidence but do not
  satisfy a later candidate. Active FS job `3278590.opbs` is unaffected by the
  baseline-only correction and is evaluated separately if it completes.

## 2026-09-01T11:42:47Z — G5 validation-command corrections

- Classification: `validation-incomplete`; no product or formal workload ran.
- Evidence: `g5/validation-4.log`.
- Allocation `3278830.opbs` stopped at the first check because the latest
  evaluation failure-recording edit needed Ruff formatting. Replacement
  allocation `3278836.opbs` formatted the source and passed Ruff, then stopped
  because its pytest command used the nonexistent path
  `tests/storage/test_tensor_codec.py` instead of `tests/test_tensor_codec.py`.
  The corrected affected validation continues in one replacement allocation.

## 2026-09-01T11:51:16Z — Evaluation candidate preflight command correction

- Classification: `harness-command-error`; no preparation or formal evaluation ran
  in the failed attempt.
- Evidence: `preflight/evaluation-candidate-02e957d.log` and the superseding
  `preflight/evaluation-candidate-02e957d-2.log`.
- The initial command assumed `lm-eval validate` accepted `--config`; version
  `0.4.12` requires `--tasks`. The corrected command validated the exact five tasks,
  then all three candidate prepare-only paths and readbacks passed. Candidate source
  did not change and no formal artifact was overwritten.
