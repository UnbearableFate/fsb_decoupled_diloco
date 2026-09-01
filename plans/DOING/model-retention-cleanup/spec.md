# Model Retention Cleanup

This single-file Spec is the authoritative workflow input for work ID
`model-retention-cleanup`. It supersedes only the artifact-retention behavior named
below; the existing current-design protocol, stale-epoch cleanup, authority schema,
and Experiment 05 acceptance contract remain unchanged.

## Requirements

### RET-001 — Normal Syncer global retention

After the Syncer commits global version `G`, it deletes global weight and outer-state
artifacts whose encoded global version is less than or equal to `G - 2`. Versions
`G - 1` and `G` remain available. This version cleanup is additional to the existing
stale-leader-epoch orphan cleanup and does not mutate SQLite.

### RET-002 — Normal Learner update retention

After a Learner reads a newer global version `G`, it deletes update artifacts under
its own Learner identity whose base global version is less than or equal to `G - 2`.
The update base `G - 1` remains available. The cleanup never enters another Learner
identity's namespace and does not mutate SQLite.

### RET-003 — Terminal retention

After `run_state` becomes `finalized`, the Syncer deletes every global version older
than the final current version and retains that version's weight and outer-state
artifacts. When a Learner observes the configured terminal global version, it deletes
all update artifacts under its own Learner identity before terminal acknowledgement
and exit. These cleanups do not mutate SQLite; terminal metric finalization continues
to use the contribution metadata already stored in authority. Because contribution
paths intentionally become historical metadata after their files are removed, the
production run summary validates only the retained current global weight and outer
state while continuing to expose all contribution rows.

### RET-004 — Cleanup safety and failure behavior

Version selection comes from canonical `g<version>` directory components and the
authority-observed global version, never from a second current pointer. Cleanup does
not follow symlinks, deletes only regular artifact files in the actor-owned scope,
and leaves unrelated or structurally unsafe entries untouched or reports a stable
failure. Existing stale-epoch and fenced-Learner cleanup behavior remains in force.

### RET-005 — Validation and Experiment 05

The existing test owners must cover normal and terminal retention boundaries,
identity isolation, and the absence of authority mutation. The formal Experiment 05
`normal` scenario must be rerun from a clean detached candidate. Its evidence must
show a valid passing finalized run, only the final global version retained on disk,
no Learner update artifact retained, and authority metadata still readable through
the production readers.

## Deliverables

- Production cleanup behavior in the existing storage and runtime paths.
- Updated existing test owners and synchronized current documentation.
- A clean detached candidate, affected validation, Experiment 05 preflight, and one
  valid formal `normal` run.
- Workflow execution records, terminal PBS ledger, experiment report, relocation,
  record commit, candidate commit, and finalization commit.
