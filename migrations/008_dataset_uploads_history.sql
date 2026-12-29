-- Migration 008 : Historique des datasets joueurs importés (initial + imports CSV).
-- Compatible SQLite (dev) et PostgreSQL / Supabase (prod).

CREATE TABLE IF NOT EXISTS dataset_uploads (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL DEFAULT 0,
    rows_imported INTEGER NOT NULL DEFAULT 0,
    profiles_synced INTEGER NOT NULL DEFAULT 0,
    source_kind TEXT NOT NULL DEFAULT 'manual_csv',
    churn_status TEXT NOT NULL DEFAULT 'training',
    uploaded_by_email TEXT NULL,
    uploaded_at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_dataset_uploads_tenant_date
    ON dataset_uploads (tenant_id, uploaded_at_utc DESC);
