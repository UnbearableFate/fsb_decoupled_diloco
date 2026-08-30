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
