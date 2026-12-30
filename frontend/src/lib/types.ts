export type Lang = "fr" | "en";
export type Theme = "dark" | "light";
export type ViewName = "chat" | "campaigns" | "settings" | "users";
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

export interface DatasetUploadItem {
  id: string;
  filename: string;
  file_size_bytes: number;
  rows_imported: number;
  profiles_synced: number;
  source_kind: "default_seed" | "manual_csv" | string;
  churn_status: "ready" | "training" | "failed" | string;
  uploaded_by_email?: string | null;
  uploaded_at_utc: string;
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
    upload_history?: DatasetUploadItem[];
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

export type CampaignLaunchStatus = "proposed" | "launched" | "not_launched";

export type CampaignPageSection =
  | "prepare"
  | "goals"
  | "proposed"
  | "launched"
  | "not_launched"
  | "not_launched_justified"
  | "not_launched_unjustified";

export type CampaignFilterValue =
  | "all"
  | "proposed"
  | "launched"
  | "not_launched"
  | "not_launched_justified"
  | "not_launched_unjustified";

export interface CampaignListItem {
  campaign_id: string;
  title: string;
  target_segment: string;
  sms_text: string;
  exported_targets_count: number;
  model_used?: string;
  launch_status: CampaignLaunchStatus;
  not_launched_reason?: string | null;
  feedback_updated_at_utc?: string | null;
  poster_url: string;
  pdf_url: string;
  excel_url: string;
  pack_zip_url: string;
  created_at_utc: string;
}

export interface CampaignListPayload {
  tenant_slug: string;
  brand_name: string;
  counts: { proposed: number; launched: number; not_launched: number };
  campaigns: CampaignListItem[];
}

export interface CampaignPlan {
  id: string;
  general_objective: string;
  specific_objectives: string;
  goal_target: string;
  duration_days: number;
  schedule_frequency: "daily" | "weekly" | "monthly";
  schedule_day: string;
  schedule_time: string;
  started_at_utc: string;
  ends_at_utc: string;
  status: "active" | "due_notified" | "archived";
  final_report_text?: string | null;
  final_report_status?: "ready" | "data_not_updated" | "no_launched_campaigns" | null;
  final_report_generated_at_utc?: string | null;
  admin_notified_at_utc?: string | null;
  campaign_counts: { proposed: number; launched: number; not_launched: number };
}

export interface TenantNotification {
  id: string;
  kind: "plan_report" | "plan_due_admin";
  title: string;
  message: string;
  plan_id?: string | null;
  is_read: boolean;
  created_at_utc: string;
}

export interface PlanSummaryPayload {
  tenant_slug: string;
  active_plan: CampaignPlan | null;
  recent_plans: CampaignPlan[];
  unread_notifications_count: number;
  notifications: TenantNotification[];
  recent_feedback_reasons: {
    campaign_id: string;
    not_launched_reason: string;
    updated_at_utc: string;
  }[];
}

export interface BootstrapPayload {
  settings: SettingsPayload;
  plan: PlanSummaryPayload;
  threads: ChatThread[];
  campaigns: CampaignListPayload;
}

export interface QuickPreparePayload {
  cached: boolean;
  campaign_id: string;
  deliverables: Deliverables;
  campaign_item: CampaignListItem;
  qa_score?: number | null;
}

export interface ChatMessageResponse {
  thread_id: string;
  thread?: ChatThread;
  intent?: string;
  language?: Lang;
  message: ChatMessage;
  deliverables: Deliverables | null;
}

export interface ChatThreadDetailResponse {
  thread?: ChatThread;
  messages: ChatMessage[];
  latest_deliverables: Deliverables | null;
  thread_campaigns?: Deliverables[];
}
