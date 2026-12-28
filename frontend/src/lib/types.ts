export type Lang = "fr" | "en";
export type Theme = "dark" | "light";
export type ViewName = "chat" | "settings" | "users";
export type DataSourceType = "api_rest" | "sql_readonly" | "webhook" | "csv";
export type UserRole = "group_admin" | "brand_manager" | "crm_operator";

export interface UserOut {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  tenant_slug: string;
}

export interface AllowedTenant {
  slug: string;
  name: string;
  primary_color?: string;
}

export interface EmailRecipient {
  schedule_id: string;
  recipient_email: string;
  frequency: string;
  include_pdf: boolean;
  include_excel: boolean;
  is_active: boolean;
  last_sent_at_utc?: string | null;
}

export interface SettingsPayload {
  tenant_slug: string;
  tenant_name: string;
  user_role: UserRole;
  allowed_tenants: AllowedTenant[];
  data_source: {
    type: DataSourceType;
    config: {
      api_url?: string;
      api_token?: string;
      has_api_token?: boolean;
      sql_url?: string;
      has_sql_url?: boolean;
      sql_view?: string;
    };
    players_loaded: number;
  };
  schedule: {
    autonomous_enabled: boolean;
    frequency: "daily" | "weekly" | "monthly";
    day: string;
    time: string;
    default_language: Lang;
    smtp_configured: boolean;
    recipients: EmailRecipient[];
  };
  brand_kit: {
    name: string;
    domain: string;
    primary_color: string;
    secondary_color: string;
    accent_color: string;
    payment_methods: string[];
    has_logo: boolean;
    logo_url: string | null;
  };
  odds_budget: {
    mode: "eco" | "full";
    api_key_configured: boolean;
    cached_matches: number;
    monthly_quota_total: number;
  };
}

export interface ChatThread {
  id: string;
  title: string;
  language: Lang;
  last_campaign_id: string | null;
  created_at_utc: string;
  updated_at_utc: string;
}

export interface MetricItem {
  label: string;
  value: string;
  sub?: string;
}

export interface StepItem {
  label: string;
  meta?: string;
  done?: boolean;
}

export interface ChatMessage {
  id?: string;
  role: "user" | "assistant";
  content: string;
  metrics?: MetricItem[];
  rows?: Record<string, unknown>[];
  steps?: StepItem[];
  campaign_id?: string | null;
  sql_executed?: string | null;
  created_at_utc?: string;
}

export interface Deliverables {
  campaign_id: string;
  title: string;
  target_segment?: string;
  sms_text: string;
  model_used?: string;
  exported_targets_count: number;
  poster_url: string;
  pdf_url: string;
  excel_url: string;
  pack_zip_url: string;
  created_at_utc?: string;
}

export interface AdminUser {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  tenant_id: string | null;
  tenant_slug: string | null;
  tenant_name: string | null;
  created_at_utc: string;
}

export interface AdminUsersPayload {
  users: AdminUser[];
  tenants: { id: string; slug: string; name: string }[];
}

export interface ToastItem {
  id: number;
  message: string;
  isError: boolean;
}
