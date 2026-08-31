# Prior Experiment 05 evidence decisions

## Decision method

Candidate identity alone is not a rerun trigger. Each decision below checks
the six required applicability dimensions: relevant source behavior,
configuration, inputs, environment, acceptance, and scenario semantics.

The following facts apply to all five decisions:

- `experiment.yaml` has no diff between either retained source candidate and
  candidate `b6a4b2f7af409a461296a5b99764fd90bfe59b90`.
- Model, dataset/cache, eight-learner topology, target global version `25`,
  scenario delays, fault ranks, and fault modes are unchanged. Candidate `C`
  adds evidence checks but does not alter these five scenario definitions.
- The retained jobs and the two new jobs use the same Miyabi PBS environment,
  nine nodes, one MPI rank per node, and the same repository-owned virtual
  environment and cache inputs.
- Product metrics still come only from finalized `run_state`; the strict
  boundaries remain `training_time_seconds < 1200.0` and
  `final_mean_loss < 3.15`, with final global version `25`, final Syncer exit
  zero, and complete harness evidence.
- Candidate `C` strengthens schedule validation. Allocation `3271092.opbs`
  applied the current `schedule_conditions` implementation to every retained
  raw receipt set with `max_clock_skew_seconds=1.0`; all lower/upper windows,
  simultaneous dispersion, ordering, and batch-gap conditions passed. The
  exact offsets are retained in `formal/prior-evidence-validation.log`.
- The repaired production paths change fail-closed and resource-recovery
  branches. Candidate-C `stagger_3_3_2` independently exercises the shared
  successful merge/finalization path, while candidate-C
  `syncer_failureous` exercises fresh-epoch Syncer recovery. The 154 affected
  tests cover the repaired negative boundaries. Prior evidence is reused only
  for each scenario's additional unchanged behavior, not as proof of candidate
  source identity.

## `normal`: REUSE

- **Source behavior:** the no-fault learner/Syncer contract is unchanged. Its
  shared successful path is also observed on candidate `C` by
  `stagger_3_3_2`; repaired failure branches are not substituted by this old
  run.
- **Configuration:** eight learners, quorum `4..8`, and target `25` match the
  current resolved configuration.
- **Inputs:** the fixed Experiment 05 model, dataset/cache, optimizer, batch,
  and training-step inputs are unchanged.
- **Environment:** job `3270113.opbs` used the same nine-node Miyabi execution
  model as the candidate-C formal jobs.
- **Acceptance:** the checked evidence remains valid and product-PASS at
  `616.1573700904846` seconds and loss `3.043891714644089`; its simultaneous
  receipts pass the current schedule validator with `0.16794347763061523`
  seconds dispersion.
- **Scenario semantics:** eight simultaneous bootstrap learners and one
  uninterrupted primary Syncer remain the canonical `normal` scenario.
- **Evidence:**
  `reports/checked/spec-new-design-review-01/formal/20260831_071255_e1_normal.json`,
  candidate `9d4397c0799c085539fbc25d97c5e78fdcd83c01`.

## `stagger_4_4`: REUSE

- **Source behavior:** the two `4+4` launch batches and successful production
  path are unchanged; only their evidence predicate became stricter.
- **Configuration:** eight learners, quorum `4..8`, and target `25` match.
- **Inputs:** the fixed workload and cache inputs are unchanged.
- **Environment:** job `3269666.opbs` used the same nine-node Miyabi execution
  model.
- **Acceptance:** checked evidence is valid and product-PASS at
  `606.5045745372772` seconds and loss `3.0364869216496677`. Current validation
  observes first-batch offsets `0.101874..0.270806`, second-batch offsets
  `30.081424..30.087819`, correct ordering, and a `29.810617685317993` second
  inter-batch gap, above the required `18.0` seconds.
- **Scenario semantics:** delays remain `(0,0,0,0,30,30,30,30)` with no fault.
- **Evidence:**
  `reports/checked/new-design/phase8/formal/20260831_033841_e2_stagger_4_4.json`,
  candidate `0dbeb734172089a85b7c9ac83b6fcaf11970816c`.

## `learner_failure_simultaneous`: REUSE

- **Source behavior:** allocation-local replacement ownership and its observed
  kill/restart behavior are unchanged. The declaration-response repair changes
  only response-loss timestamp recovery, which this scenario does not trigger.
- **Configuration:** eight learners, fixed quorum `4..4`, and target `25`
  match.
- **Inputs:** the fixed workload and learner-fault inputs are unchanged.
- **Environment:** job `3269726.opbs` used the same nine-node Miyabi execution
  model.
- **Acceptance:** checked evidence is valid and product-PASS at
  `593.7181005477905` seconds and loss `3.042965219333521`; current validation
  bounds the simultaneous receipt dispersion at `0.22341704368591309`
  seconds.
- **Scenario semantics:** all learners start together, rank `0` is killed, and
  its replacement remains allocation-local with one dynamic launch.
- **Evidence:**
  `reports/checked/new-design/phase8/formal/20260831_040447_e4_learner_failure_simultaneous.json`,
  candidate `0dbeb734172089a85b7c9ac83b6fcaf11970816c`.

## `learner_failure_staggered`: REUSE

- **Source behavior:** allocation-local replacement ownership and learner
  fault handling are unchanged; the repaired shared failure branches do not
  alter this scenario's fault owner.
- **Configuration:** eight learners, fixed quorum `4..4`, and target `25`
  match.
- **Inputs:** the fixed workload and learner-fault inputs are unchanged.
- **Environment:** job `3269783.opbs` used the same nine-node Miyabi execution
  model.
- **Acceptance:** checked evidence is valid and product-PASS at
  `613.7722432613373` seconds and loss `3.041640053830835`. Current validation
  observes ordered `4+4` batches and a `29.791056394577026` second gap, above
  the required `18.0` seconds.
- **Scenario semantics:** delays remain `(0,0,0,0,30,30,30,30)`, rank `0` is
  killed, and its replacement remains allocation-local.
- **Evidence:**
  `reports/checked/new-design/phase8/formal/20260831_041609_e5_learner_failure_staggered.json`,
  candidate `0dbeb734172089a85b7c9ac83b6fcaf11970816c`.

## `dual_syncer`: REUSE

- **Source behavior:** the dual-Syncer orchestration and observable takeover
  contract are unchanged. Candidate `C` centralizes and strengthens
  fresh-epoch preparation; that changed shared boundary is independently
  exercised by the new `syncer_failureous` result and affected tests, so the
  retained run is used only for the unchanged concurrent-candidate behavior.
- **Configuration:** eight learners, fixed quorum `4..4`, and target `25`
  match.
- **Inputs:** the fixed workload and dual-Syncer timing inputs are unchanged.
- **Environment:** job `3269828.opbs` used the same nine-node Miyabi execution
  model.
- **Acceptance:** checked evidence is valid and product-PASS at
  `606.5240259170532` seconds and loss `3.046813368666308`; current validation
  bounds simultaneous receipt dispersion at `0.17160439491271973` seconds.
- **Scenario semantics:** the primary and candidate Syncers retain their
  original timing, fencing, and takeover roles.
- **Evidence:**
  `reports/checked/new-design/phase8/formal/20260831_044853_e7_dual_syncer.json`,
  candidate `0dbeb734172089a85b7c9ac83b6fcaf11970816c`.

## Audit boundary

The four phase-8 authority run roots are no longer retained, so they were not
read again through the current production reader. Their immutable formal JSON,
checked final report, and raw harness receipts remain. The later `normal` run
root remains available. This does not replace either required candidate-C
readback and does not extend reuse beyond the five decisions above.
