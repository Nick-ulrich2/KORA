-- Migration 007 : Plans d'objectifs de campagnes, retours de lancement et notifications.
-- Compatible SQLite (dev) et PostgreSQL / Supabase (prod).

CREATE TABLE IF NOT EXISTS campaign_plans (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    general_objective TEXT NOT NULL,
    specific_objectives TEXT NOT NULL,
    goal_target TEXT NOT NULL,
    duration_days INTEGER NOT NULL DEFAULT 30,
    schedule_frequency TEXT NOT NULL DEFAULT 'weekly',
    schedule_day TEXT NOT NULL DEFAULT 'Vendredi',
    schedule_time TEXT NOT NULL DEFAULT '14:00',
    started_at_utc TEXT NOT NULL,
    ends_at_utc TEXT NOT NULL,
    baseline_snapshot_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'active',
    final_report_text TEXT NULL,
    final_report_status TEXT NULL,
    final_report_generated_at_utc TEXT NULL,
    admin_notified_at_utc TEXT NULL,
    created_by_user_id TEXT NULL,
    created_at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_campaign_plans_tenant_status
    ON campaign_plans (tenant_id, status, created_at_utc DESC);

CREATE TABLE IF NOT EXISTS campaign_feedback (
    campaign_id TEXT PRIMARY KEY REFERENCES campaigns(id) ON DELETE CASCADE,
    tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    plan_id TEXT NULL REFERENCES campaign_plans(id) ON DELETE SET NULL,
    launch_status TEXT NOT NULL DEFAULT 'proposed',
    not_launched_reason TEXT NULL,
    updated_by_user_id TEXT NULL,
    updated_at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_campaign_feedback_tenant_status
    ON campaign_feedback (tenant_id, launch_status, updated_at_utc DESC);

CREATE TABLE IF NOT EXISTS tenant_notifications (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    plan_id TEXT NULL,
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_tenant_notifications_tenant_read
    ON tenant_notifications (tenant_id, is_read, created_at_utc DESC);
