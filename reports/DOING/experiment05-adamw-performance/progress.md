# Progress: Experiment 05 AdamW performance optimization

## 2026-09-03T01:14:13+09:00 — Initialization (`5504a77d`)

- Created the independent branch `work/experiment05-adamw-performance` from the
  clean starting commit.
- Recorded one authoritative Spec at
  `plans/DOING/experiment05-adamw-performance/spec.md` and initialized the workflow
  records.
- Classified the prior `20260902_233215` normal run as not reusable for this task's
  baseline: it used candidate `10115837`, the Muon profile, and W&B online, while
  the current contract requires AdamW and W&B disabled. Its formal evidence also
  did not retain final validation loss.
- Established the optimization envelope: baseline excluded, 1–15 valid attempts,
  strict improvement in both final validation loss and training time through the
  composite maximum-ratio score, and no best-result fallback.

## Attempt ledger

| ID | Hypothesis | Candidate | Validity | Final val loss | Training time (s) | Score | Decision |
|---|---|---|---|---:|---:|---:|---|
| baseline | Current AdamW implementation with locked observability config | pending | pending | — | — | — | pending |

## 2026-09-03T01:22:51+09:00 — Measurement contract validated (`5504a77d`, worktree-only)

- Updated the AdamW profile to keep validation and detail debug enabled while
  disabling W&B.
- Extended create-only formal evidence format 4 with
  `metrics.target_validation_loss`, sourced from the unique complete target
  Syncer cycle.
- Added an executable strict composite-score oracle and profile-aware W&B
  validity check. The AdamW profile must have W&B disabled; the existing Muon
  profile still requires W&B online.
- Validation allocation `3283609.opbs` on `mg0021` passed Ruff, Experiment 05's
  11-check static validator, and `git diff --check`. Evidence:
  `validation/interactive-01.log`.

## 2026-09-03T01:25:00+09:00 — Baseline candidate accepted (`29a80984`)

- Created a clean detached checkout at
  `/work/xg24i002/x10041/fsb_decoupled_diloco-experiment05-adamw-performance-candidate`.
- Candidate `29a80984` passed the executable detached-candidate preflight, including
  the actual scenario materializer, production loader, `submit.sh` prepare-only
  paths, dependency imports, immutable publication probes, and strict metric
  boundary probes. Evidence: `preflight/candidate-validation.json` and
  `validation/interactive-01.log`.
- Interactive allocation `3283609.opbs` ended normally with exit status 0 after
  `00:03:39`; it is retained as valid validation evidence.
