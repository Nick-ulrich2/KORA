-- Migration 006 : Mini-UI Web Kora V3 (réglages par plateforme, historique chat et profils joueurs).
-- Compatible SQLite (dev) et PostgreSQL / Supabase (prod).

CREATE TABLE IF NOT EXISTS tenant_settings (
    tenant_id TEXT PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
    data_source_type TEXT NOT NULL DEFAULT 'csv',
    data_source_config_json TEXT NOT NULL DEFAULT '{}',
    autonomous_enabled INTEGER NOT NULL DEFAULT 1,
    schedule_frequency TEXT NOT NULL DEFAULT 'weekly',
    schedule_day TEXT NOT NULL DEFAULT 'Vendredi',
    schedule_time TEXT NOT NULL DEFAULT '14:00',
    default_language TEXT NOT NULL DEFAULT 'fr',
    accent_color TEXT NOT NULL DEFAULT '#DC2626',
    odds_mode TEXT NOT NULL DEFAULT 'eco',
    updated_at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS chat_threads (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    title TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'fr',
    last_campaign_id TEXT NULL,
    created_at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_chat_threads_tenant_updated
    ON chat_threads (tenant_id, updated_at_utc DESC);

CREATE TABLE IF NOT EXISTS chat_messages (
    id TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL REFERENCES chat_threads(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    metrics_json TEXT NOT NULL DEFAULT '[]',
    steps_json TEXT NOT NULL DEFAULT '[]',
    campaign_id TEXT NULL,
    sql_executed TEXT NULL,
    created_at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_chat_messages_thread_created
    ON chat_messages (thread_id, created_at_utc ASC);

CREATE TABLE IF NOT EXISTS player_profiles (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    player_ref TEXT NOT NULL,
    age REAL NULL,
    gender TEXT NULL,
    region TEXT NULL,
    primary_device TEXT NULL,
    subscription_tenure_months REAL NULL,
    favourite_sport TEXT NULL,
    preferred_bet_type TEXT NULL,
    betting_profile TEXT NULL,
    game_genre_preference TEXT NULL,
    avg_betting_odds REAL NULL,
    betting_win_rate REAL NULL,
    responsible_gambling_flag INTEGER NOT NULL DEFAULT 0,
    bets_placed_total REAL NULL,
    avg_bet_usd REAL NULL,
    total_stake_usd REAL NULL,
    total_gain_usd REAL NULL,
    total_ggr REAL NULL,
    payment_method TEXT NULL,
    payment_failures INTEGER NOT NULL DEFAULT 0,
    days_since_last_activity REAL NULL,
    gaming_sessions_per_week REAL NULL,
    loyalty_points REAL NULL,
    satisfaction_score REAL NULL,
    churn INTEGER NOT NULL DEFAULT 0,
    casino_share_ratio REAL NULL,
    synced_at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (tenant_id, player_ref)
);

CREATE INDEX IF NOT EXISTS idx_player_profiles_tenant_activity
    ON player_profiles (tenant_id, days_since_last_activity);

CREATE INDEX IF NOT EXISTS idx_player_profiles_tenant_sport
    ON player_profiles (tenant_id, favourite_sport);
