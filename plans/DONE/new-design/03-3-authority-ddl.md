# 03-3：SQLite DDL

- 状态：权威 DDL 已实现并通过空库、catalog 和约束验证
- 日期：2026-08-31

## 1. DDL 权威边界

本文是目标 SQLite schema 的唯一可执行定义。`01-learner.md`、`02-syncer.md` 和实施计划中的 SQL 只表达操作条件，不得复制、删减或覆盖本文的表、字段、枚举、`CHECK` 和索引。字段语义、角色权限与跨表事务见 [03-1-authority-schema.md](./03-1-authority-schema.md)，迁移和删除边界见 [03-2-authority-migration.md](./03-2-authority-migration.md)。

实现从本文件的唯一 `sql` fence 生成或核对 `fs_diloco/storage/schema.sql`。目标 schema 只包含四张表和本文明列的索引。

## 2. 唯一可执行 DDL

```sql
CREATE TABLE global_model (
    singleton INTEGER NOT NULL PRIMARY KEY CHECK (singleton = 1),
    version INTEGER NOT NULL CHECK (version >= 0),
    weight_relative_path TEXT NOT NULL CHECK (length(weight_relative_path) > 0)
);

CREATE TABLE learner_contributions (
    base_global_version INTEGER NOT NULL CHECK (base_global_version >= 0),
    learner_id TEXT NOT NULL CHECK (length(learner_id) > 0),
    payload_relative_path TEXT,
    steps_since_base_at_snapshot INTEGER,
    token_from_base_at_snapshot INTEGER,
    cycle_mean_loss REAL,
    inner_cycle_declared_at REAL NOT NULL CHECK (
        inner_cycle_declared_at >= 0
    ),
    local_update_published_at REAL CHECK (
        local_update_published_at IS NULL
        OR local_update_published_at >= inner_cycle_declared_at
    ),
    PRIMARY KEY (base_global_version, learner_id),
    CHECK (
        (
            payload_relative_path IS NULL
            AND steps_since_base_at_snapshot IS NULL
            AND token_from_base_at_snapshot IS NULL
            AND cycle_mean_loss IS NULL
            AND local_update_published_at IS NULL
        )
        OR
        (
            payload_relative_path IS NOT NULL
            AND length(payload_relative_path) > 0
            AND steps_since_base_at_snapshot IS NOT NULL
            AND steps_since_base_at_snapshot > 0
            AND token_from_base_at_snapshot IS NOT NULL
            AND token_from_base_at_snapshot > 0
            AND cycle_mean_loss IS NOT NULL
            AND cycle_mean_loss >= 0.0
            AND cycle_mean_loss <= 1.7976931348623157e308
            AND local_update_published_at IS NOT NULL
        )
    )
);

CREATE TABLE run_state (
    singleton INTEGER NOT NULL PRIMARY KEY CHECK (singleton = 1),
    run_id TEXT NOT NULL CHECK (length(run_id) > 0),
    phase TEXT NOT NULL CHECK (
        phase IN ('open', 'preclosing', 'draining', 'finalized', 'error')
    ),
    created_at REAL NOT NULL CHECK (
        created_at >= 0.0
        AND created_at <= 1.7976931348623157e308
    ),
    leader_epoch INTEGER NOT NULL DEFAULT 0 CHECK (leader_epoch >= 0),
    leader_owner_id TEXT,
    leader_lease_expires_at REAL CHECK (
        leader_lease_expires_at IS NULL OR leader_lease_expires_at >= 0
    ),
    close_reason TEXT CHECK (
        close_reason IS NULL OR length(close_reason) > 0
    ),
    terminal_generation INTEGER NOT NULL DEFAULT 0 CHECK (
        terminal_generation >= 0
    ),
    close_requested_at REAL CHECK (
        close_requested_at IS NULL OR close_requested_at >= 0
    ),
    registration_deadline REAL CHECK (
        registration_deadline IS NULL OR registration_deadline >= 0
    ),
    drain_deadline REAL CHECK (
        drain_deadline IS NULL OR drain_deadline >= 0
    ),
    finalized_at REAL CHECK (
        finalized_at IS NULL
        OR (
            finalized_at >= created_at
            AND finalized_at <= 1.7976931348623157e308
        )
    ),
    training_time_seconds REAL CHECK (
        training_time_seconds IS NULL
        OR (
            training_time_seconds >= 0.0
            AND training_time_seconds <= 1.7976931348623157e308
        )
    ),
    final_mean_loss REAL CHECK (
        final_mean_loss IS NULL
        OR (
            final_mean_loss >= 0.0
            AND final_mean_loss <= 1.7976931348623157e308
        )
    ),
    final_report_count INTEGER CHECK (
        final_report_count IS NULL OR final_report_count > 0
    ),
    capacity_low_streak INTEGER NOT NULL DEFAULT 0 CHECK (
        capacity_low_streak >= 0
    ),
    next_capacity_observation_at REAL NOT NULL DEFAULT 0 CHECK (
        next_capacity_observation_at >= 0
    ),
    next_dynamic_launch_at REAL NOT NULL DEFAULT 0 CHECK (
        next_dynamic_launch_at >= 0
    ),
    dynamic_launches_started INTEGER NOT NULL DEFAULT 0 CHECK (
        dynamic_launches_started >= 0
    ),
    CHECK (
        (
            leader_owner_id IS NULL
            AND leader_lease_expires_at IS NULL
        )
        OR
        (
            leader_owner_id IS NOT NULL
            AND length(leader_owner_id) > 0
            AND leader_lease_expires_at IS NOT NULL
            AND leader_epoch >= 1
        )
    ),
    CHECK (
        (
            terminal_generation = 0
            AND close_requested_at IS NULL
            AND registration_deadline IS NULL
            AND drain_deadline IS NULL
        )
        OR
        (
            terminal_generation >= 1
            AND close_reason IS NOT NULL
            AND close_requested_at IS NOT NULL
            AND registration_deadline IS NOT NULL
            AND close_requested_at <= registration_deadline
            AND (
                drain_deadline IS NULL
                OR
                (
                    drain_deadline IS NOT NULL
                    AND registration_deadline <= drain_deadline
                )
            )
        )
    ),
    CHECK (
        (
            phase = 'open'
            AND terminal_generation = 0
            AND close_reason IS NULL
            AND finalized_at IS NULL
            AND training_time_seconds IS NULL
            AND final_mean_loss IS NULL
            AND final_report_count IS NULL
        )
        OR
        (
            phase = 'preclosing'
            AND terminal_generation >= 1
            AND drain_deadline IS NULL
            AND finalized_at IS NULL
            AND training_time_seconds IS NULL
            AND final_mean_loss IS NULL
            AND final_report_count IS NULL
        )
        OR
        (
            phase = 'draining'
            AND terminal_generation >= 1
            AND drain_deadline IS NOT NULL
            AND finalized_at IS NULL
            AND training_time_seconds IS NULL
            AND final_mean_loss IS NULL
            AND final_report_count IS NULL
        )
        OR
        (
            phase = 'finalized'
            AND terminal_generation >= 1
            AND drain_deadline IS NOT NULL
            AND finalized_at IS NOT NULL
            AND training_time_seconds IS NOT NULL
            AND training_time_seconds = finalized_at - created_at
            AND final_mean_loss IS NOT NULL
            AND final_report_count IS NOT NULL
        )
        OR
        (
            phase = 'error'
            AND close_reason IS NOT NULL
            AND finalized_at IS NULL
            AND training_time_seconds IS NULL
            AND final_mean_loss IS NULL
            AND final_report_count IS NULL
        )
    )
);

CREATE TABLE learner_slots (
    stream_id INTEGER NOT NULL PRIMARY KEY CHECK (stream_id >= 0),
    owner_state TEXT NOT NULL CHECK (
        owner_state IN ('vacant', 'active', 'fenced', 'draining')
    ),
    current_learner_id TEXT UNIQUE,
    placement_id TEXT UNIQUE,
    pbs_job_id TEXT CHECK (pbs_job_id IS NULL OR length(pbs_job_id) > 0),
    admitted_at REAL CHECK (admitted_at IS NULL OR admitted_at >= 0),
    last_progress_at REAL CHECK (
        last_progress_at IS NULL OR last_progress_at >= 0
    ),
    resume_cursor INTEGER NOT NULL DEFAULT 0 CHECK (resume_cursor >= 0),
    completed_local_optimizer_steps INTEGER NOT NULL DEFAULT 0 CHECK (
        completed_local_optimizer_steps >= 0
    ),
    pending_launch_request_id TEXT UNIQUE,
    pending_replace_learner_id TEXT,
    pending_launch_source TEXT CHECK (
        pending_launch_source IS NULL
        OR pending_launch_source IN (
            'bootstrap',
            'pbs_scheduler',
            'allocation_local'
        )
    ),
    pending_launch_state TEXT CHECK (
        pending_launch_state IS NULL
        OR pending_launch_state IN (
            'planned',
            'submitting',
            'uncertain',
            'submitted',
            'started',
            'manual_review'
        )
    ),
    pending_launch_revision INTEGER CHECK (
        pending_launch_revision IS NULL OR pending_launch_revision >= 0
    ),
    pending_pbs_job_id TEXT CHECK (
        pending_pbs_job_id IS NULL OR length(pending_pbs_job_id) > 0
    ),
    pending_launch_deadline REAL CHECK (
        pending_launch_deadline IS NULL OR pending_launch_deadline >= 0
    ),
    terminal_generation INTEGER CHECK (
        terminal_generation IS NULL OR terminal_generation >= 1
    ),
    close_resume_cursor INTEGER CHECK (
        close_resume_cursor IS NULL OR close_resume_cursor >= 0
    ),
    terminal_resolution TEXT CHECK (
        terminal_resolution IS NULL
        OR terminal_resolution IN ('acked', 'hard_crash')
    ),
    terminal_ack_cursor INTEGER CHECK (
        terminal_ack_cursor IS NULL OR terminal_ack_cursor >= 0
    ),
    CHECK (
        (
            owner_state = 'vacant'
            AND current_learner_id IS NULL
            AND placement_id IS NULL
            AND pbs_job_id IS NULL
            AND admitted_at IS NULL
            AND last_progress_at IS NULL
        )
        OR
        (
            owner_state IN ('active', 'fenced', 'draining')
            AND current_learner_id IS NOT NULL
            AND length(current_learner_id) > 0
            AND placement_id IS NOT NULL
            AND length(placement_id) > 0
            AND admitted_at IS NOT NULL
            AND last_progress_at IS NOT NULL
            AND last_progress_at >= admitted_at
        )
    ),
    CHECK (
        (
            pending_launch_request_id IS NULL
            AND pending_replace_learner_id IS NULL
            AND pending_launch_source IS NULL
            AND pending_launch_state IS NULL
            AND pending_launch_revision IS NULL
            AND pending_pbs_job_id IS NULL
            AND pending_launch_deadline IS NULL
        )
        OR
        (
            pending_launch_request_id IS NOT NULL
            AND length(pending_launch_request_id) > 0
            AND pending_launch_source IS NOT NULL
            AND pending_launch_state IS NOT NULL
            AND pending_launch_revision IS NOT NULL
            AND pending_launch_deadline IS NOT NULL
        )
    ),
    CHECK (
        pending_launch_request_id IS NULL
        OR (
            pending_replace_learner_id IS NULL
            AND owner_state = 'vacant'
        )
        OR (
            pending_replace_learner_id = current_learner_id
            AND owner_state = 'fenced'
        )
    ),
    CHECK (
        pending_launch_source IS NULL
        OR (
            pending_launch_source = 'bootstrap'
            AND pending_replace_learner_id IS NULL
        )
        OR pending_launch_source = 'pbs_scheduler'
        OR (
            pending_launch_source = 'allocation_local'
            AND pending_replace_learner_id IS NOT NULL
        )
    ),
    CHECK (
        pending_launch_source IS NULL
        OR pending_launch_source <> 'allocation_local'
        OR (
            pending_pbs_job_id IS NOT NULL
            AND pbs_job_id IS NOT NULL
            AND pending_pbs_job_id = pbs_job_id
        )
    ),
    CHECK (
        pending_launch_state NOT IN ('submitted', 'started')
        OR pending_pbs_job_id IS NOT NULL
    ),
    CHECK (
        (
            terminal_generation IS NULL
            AND close_resume_cursor IS NULL
            AND terminal_resolution IS NULL
            AND terminal_ack_cursor IS NULL
        )
        OR
        (
            terminal_generation IS NOT NULL
            AND owner_state = 'draining'
            AND close_resume_cursor IS NOT NULL
            AND (
                (
                    terminal_resolution IS NULL
                    AND terminal_ack_cursor IS NULL
                )
                OR
                (
                    terminal_resolution = 'acked'
                    AND terminal_ack_cursor IS NOT NULL
                    AND terminal_ack_cursor >= close_resume_cursor
                )
                OR
                (
                    terminal_resolution = 'hard_crash'
                    AND terminal_ack_cursor IS NULL
                )
            )
        )
    ),
    CHECK (owner_state <> 'draining' OR terminal_generation IS NOT NULL)
);

CREATE INDEX idx_learner_slots_pending_launch
ON learner_slots(pending_launch_state, pending_launch_deadline)
WHERE pending_launch_request_id IS NOT NULL;
```

## 3. 跨表执行边界

表内 `CHECK` 不能引用 `global_model`，因此 `preclosing`、`draining` 和 `finalized` 的 `global_model.version=K` 条件由 03-1/03-2 定义的同一 `BEGIN IMMEDIATE` 跨表事务强制执行。实现不得把 DDL 能创建某个 phase 行误解为允许在 `G<K` 时进入关闭或 finalization。

## 4. DDL 验收 ID

本节的 `DDL-*` 是 schema evidence 的稳定 ID。新增条目只分配新 ID，不重编或复用已有 ID。

- **DDL-001** — `fs_diloco/storage/schema.sql` 与本文唯一 `sql` fence 一致，且新数据库只包含四张目标表和本文明列的索引。
- **DDL-002** — `global_model` 的字段、主键和 `CHECK` 与本文 DDL 一致，并且只允许 `singleton=1` 的单行。
- **DDL-003** — `learner_contributions` 的联合主键、declaration 时间、空 payload 状态，以及已发布 payload 的路径、snapshot step/token、有限非负 `cycle_mean_loss` 和不早于 declaration 的 publication 时间约束与本文 DDL 一致。
- **DDL-004** — `run_state` 的 phase、leader、terminal、capacity、不可变 `created_at` 和 finalized 指标字段及所有行内 `CHECK` 与本文 DDL 一致；只有 `finalized` 行持有完整且自洽的 `finalized_at`、`training_time_seconds`、`final_mean_loss` 和正 `final_report_count`。
- **DDL-005** — `learner_slots` 的 owner、progress、pending launch 和 terminal 字段及所有行内 `CHECK` 与本文 DDL 一致。
- **DDL-006** — `idx_learner_slots_pending_launch` 的列顺序和 partial-index 条件与本文 DDL 一致，且不创建本文未列出的索引。
- **DDL-007** — `G==K` 的跨表 phase 条件由 `AUTH-*` 事务强制，不增加 trigger 或第五张表。
