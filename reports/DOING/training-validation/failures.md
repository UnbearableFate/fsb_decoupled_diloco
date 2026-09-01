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
