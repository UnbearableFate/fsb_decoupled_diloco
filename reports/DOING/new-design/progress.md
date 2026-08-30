# new-design progress record

## 2026-08-30T19:39:41+09:00 — Input boundary initialized (`b6681c4`)

- Created task branch `work/new-design` from clean starting commit `b6681c4`.
- Recorded the non-authoritative/excluded status of the package `README.md`, the exact seven authoritative members, contract ownership, reading order, execution plan, environment, deliverables, validation plan, experiment plan, and completion gates in `execution.md`.
- No runtime source or Experiment 05 file has been modified.
- Next action: finish the mandatory authority-member reading order and complete `PLAN-P0-W01` by indexing every stable ID from its owning document.

## 2026-08-30T19:48:39+09:00 — Phase 0 complete (`b6681c4`, worktree-only evidence)

- Completed the mandatory reading order for all seven authoritative members without treating the package `README.md` as an authority source.
- Indexed 461 stable requirement, scenario, plan, and Experiment 05 IDs with their owning source line and title.
- Used CodeGraph and live source to refresh the 03-2 migration audit. The current code still matches the documented migration baseline; no design adjustment was required.
- Added the 27-row configuration migration/test matrix, the current-to-target Launcher call graph, and the exact affected-scope index.
- Passed `PLAN-P0-W01`–`PLAN-P0-W05` and `PLAN-P0-G01`–`PLAN-P0-G03` using static evidence. Runtime behavior and Experiment 05 remain unchanged.
- Next action: begin `PLAN-P1-W01` with the configuration surface and digest-free data resolver, then proceed through phase 1 in work-item order.
- Phase 0 implementation/evidence commit: `7404d70` (`7404d7057c1672904ea8318921e9beecf15b91c3`).
