# New Design Review Repair Failures

No correctness, validity, scheduling, resource, or evidence failure has been
observed as of `2026-08-31T09:48:01+09:00` at `af3fa723`.

## 2026-08-31T09:58:27+09:00 — `f2d2474` (worktree-only)

- Queue discovery first used unsupported `qstat -Q`; the client returned its
  usage text and created no scheduler state. Classification: control-command
  interface error. The documented `qstat --rsc -x`, `--limit`, and `--rscuse`
  commands then succeeded and provided the authoritative resource view.

## 2026-08-31T10:00:36+09:00 — `f2d2474` (worktree-only)

- The first Phase 1 Ruff format check identified three files requiring
  mechanical formatting. Classification: expected-red static check. The same
  interactive allocation formatted only those paths; the final format and
  lint checks passed, and all 86 affected tests had already passed.

## 2026-08-31T10:15:37+09:00 — `f2d2474` (worktree-only)

- The first Phase 2 affected test run had three expected-red fixture failures:
  repeated synthetic launch creation violated the persisted throttle; a raw
  preclosing fixture omitted required terminal fields; and an existing merge
  fake lacked the new recovery clocks. No production failure was implicated.
  The fixtures were corrected at their behavior boundaries, the focused
  three-test rerun passed, and the final affected run passed all 103 tests.

## 2026-08-31T10:23:30+09:00 — `f2d2474` (worktree-only)

- The first Phase 3 Ruff format check identified `evidence.py` and
  `rank_wrapper.py` for mechanical formatting. Classification: expected-red
  static check. The same allocation formatted those two paths; final format,
  lint, and the nine-check Experiment validator all passed.

## 2026-08-31T11:05:49+09:00 — candidate `b6a4b2f7`

- The first formal readback expression incorrectly expected `run_id` inside
  the evidence metric subobject and raised `KeyError`. Classification:
  control-command interface error. The corrected expression read `run_id`
  from the evidence top level, matched every persisted metric, and passed for
  both required runs. Both attempts remain in `formal/readback.log`; neither
  changed product state or immutable evidence.
- Final scheduler inventory first used unsupported `qstat -u`. Classification:
  control-command interface error. Plain `qstat` followed by task-job filtering
  confirmed that no task job remained live. No formal run was invalid, failed,
  canceled, or rerun.
- The first two post-move audit invocations incorrectly escaped the inline
  `awk` expression and stopped before emitting audit results. Classification:
  control-command quoting error. Replacing that expression with a simple
  `cut`/`rg` status check produced the retained passing audit in
  `post-move-audit.log`; repository or experiment state was not changed.
- The first staged whitespace check found eight trailing spaces on empty
  terminal-prompt lines in `formal/readback.log`. Classification: expected-red
  evidence-format check. Only those whitespace suffixes were normalized; the
  captured commands and results are unchanged, and the staged check passes.
