-- Migration V3 : Orchestration Agent Autonome Kora (Idempotency Lock, Checkpointing & Traces).
-- Compatible SQLite (dev) et PostgreSQL / Supabase (prod).

CREATE TABLE IF NOT EXISTS agent_runs (
    run_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    trigger_source TEXT NOT NULL DEFAULT 'manual',
    status TEXT NOT NULL DEFAULT 'running',
    current_stage TEXT NOT NULL DEFAULT 'init',
    attempt_count INTEGER NOT NULL DEFAULT 0,
    qa_score INTEGER,
    qa_passed INTEGER NOT NULL DEFAULT 0,
    qa_feedback_json TEXT,
    campaign_id TEXT,
    deliverables_json TEXT,
    email_result_json TEXT,
    checkpoint_json TEXT,
    error_message TEXT,
    started_at_utc TEXT NOT NULL,
    completed_at_utc TEXT,
    FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS agent_step_logs (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    agent_name TEXT NOT NULL,
    status TEXT NOT NULL,
    duration_ms REAL NOT NULL DEFAULT 0,
    summary_json TEXT,
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES agent_runs(run_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_agent_runs_tenant_started
    ON agent_runs (tenant_id, started_at_utc DESC);

CREATE INDEX IF NOT EXISTS idx_agent_step_logs_run_created
    ON agent_step_logs (run_id, created_at_utc ASC);
