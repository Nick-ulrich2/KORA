"use client";

import React, { useEffect, useRef, useState } from "react";
import { Bell, CalendarClock, FileUp, Menu, PanelLeft, Save, Trash2, Upload } from "lucide-react";
import { koraConfirm, koraToast } from "@/lib/alerts";
import { apiFetch } from "@/lib/api";
import { formatShortDay, tr } from "@/lib/i18n";
import type { DataSourceType, Deliverables, Lang, PlanSummaryPayload, SettingsPayload } from "@/lib/types";
import { ActionButton, CampaignProgressBar, HeaderBrandLogo, triggerConfirmPulse, useElasticOverscroll } from "@/lib/ux";

const TIME_RE = /^([01]\d|2[0-3]):[0-5]\d$/;
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function SettingsView({
  lang,
  activeSlug,
  settings,
  planSummary,
  unreadNotifications = 0,
  notifPulse = false,
  leftCollapsed,
  contextFlash,
  onExpandLeft,
  onOpenMobileMenu,
  onOpenNotifications,
  onOpenWizard,
  onDirtyChange,
  onSettingsUpdated,
  consumeFirstSessionCache,
  onReloadSettings,
  onDeliverablesReady,
  onToast,
  onUnauthorized,
}: {
  lang: Lang;
  activeSlug: string;
  settings: SettingsPayload | null;
  planSummary: PlanSummaryPayload | null;
  unreadNotifications?: number;
  notifPulse?: boolean;
  leftCollapsed: boolean;
  contextFlash?: boolean;
  onExpandLeft: () => void;
  onOpenMobileMenu: () => void;
  onOpenNotifications?: () => void;
  onOpenWizard: () => void;
  onDirtyChange?: (dirty: boolean) => void;
  onSettingsUpdated?: (next: SettingsPayload) => void;
  consumeFirstSessionCache?: (slug: string) => boolean;
  onReloadSettings: () => Promise<void>;
  onDeliverablesReady: (del: Deliverables) => void;
  onToast: (msg: string, isError?: boolean) => void;
  onUnauthorized: () => void;
}) {
  const scrollRef = useElasticOverscroll<HTMLElement>();
  const saveBtnRef = useRef<HTMLButtonElement | null>(null);
  const testPillRef = useRef<HTMLSpanElement | null>(null);

  const [sourceType, setSourceType] = useState<DataSourceType>("csv");
  const [apiUrl, setApiUrl] = useState("");
  const [apiToken, setApiToken] = useState("");
  const [sqlUrl, setSqlUrl] = useState("");
  const [sqlView, setSqlView] = useState("v_kora_players_daily");
  const [autonomousEnabled, setAutonomousEnabled] = useState(true);
  const [frequency, setFrequency] = useState<"daily" | "weekly" | "monthly">("weekly");
  const [day, setDay] = useState("Vendredi");
  const [time, setTime] = useState("14:00");
  const [defaultLang, setDefaultLang] = useState<Lang>("fr");
  const [newEmail, setNewEmail] = useState("");
  const [primaryColor, setPrimaryColor] = useState("#B10036");
  const [secondaryColor, setSecondaryColor] = useState("#18181B");
  const [accentColor, setAccentColor] = useState("#DC2626");
  const [domain, setDomain] = useState("");
  const [payments, setPayments] = useState("");
  const [oddsMode, setOddsMode] = useState<"eco" | "full">("eco");

  const [saving, setSaving] = useState(false);
  const [savedDone, setSavedDone] = useState(false);
  const [testingConn, setTestingConn] = useState(false);
  const [testDone, setTestDone] = useState(false);
  const [connStatus, setConnStatus] = useState<{ text: string; err: boolean } | null>(null);
  const [testingCamp, setTestingCamp] = useState(false);
  const [finishingCamp, setFinishingCamp] = useState(false);
  const [campStatus, setCampStatus] = useState<{ text: string; err: boolean } | null>(null);
  const [uploadingCsv, setUploadingCsv] = useState(false);
  const [uploadingFileName, setUploadingFileName] = useState("");
  const [logoTick, setLogoTick] = useState(0);

  useEffect(() => {
    if (!settings) return;
    setSourceType(settings.data_source.type || "csv");
    setApiUrl(settings.data_source.config.api_url || "");
    setApiToken("");
    setSqlUrl("");
    setSqlView(settings.data_source.config.sql_view || "v_kora_players_daily");
    setAutonomousEnabled(Boolean(settings.schedule.autonomous_enabled));
    setFrequency(settings.schedule.frequency || "weekly");
    setDay(settings.schedule.day || "Vendredi");
    setTime(settings.schedule.time || "14:00");
    setDefaultLang(settings.schedule.default_language || "fr");
    setPrimaryColor(settings.brand_kit.primary_color || "#B10036");
    setSecondaryColor(settings.brand_kit.secondary_color || "#18181B");
    setAccentColor(settings.brand_kit.accent_color || "#DC2626");
    setDomain(settings.brand_kit.domain || "");
    setPayments((settings.brand_kit.payment_methods || []).join(", "));
    setOddsMode(settings.odds_budget.mode || "eco");
  }, [settings]);

  const isTimeValid = TIME_RE.test(time.trim());
  const isNewEmailEmpty = newEmail.trim() === "";
  const isNewEmailValid = isNewEmailEmpty || EMAIL_RE.test(newEmail.trim());
  const isApiUrlValid =
    sourceType !== "api_rest" ||
    apiUrl.trim() === "" ||
    /^https?:\/\//i.test(apiUrl.trim());

  const isDirty = Boolean(
    settings &&
      (sourceType !== (settings.data_source.type || "csv") ||
        apiUrl.trim() !== (settings.data_source.config.api_url || "") ||
        apiToken.trim() !== "" ||
        sqlUrl.trim() !== "" ||
        sqlView.trim() !== (settings.data_source.config.sql_view || "v_kora_players_daily") ||
        autonomousEnabled !== Boolean(settings.schedule.autonomous_enabled) ||
        frequency !== (settings.schedule.frequency || "weekly") ||
        day !== (settings.schedule.day || "Vendredi") ||
        time.trim() !== (settings.schedule.time || "14:00") ||
        defaultLang !== (settings.schedule.default_language || "fr") ||
        primaryColor !== (settings.brand_kit.primary_color || "#B10036") ||
        secondaryColor !== (settings.brand_kit.secondary_color || "#18181B") ||
        accentColor !== (settings.brand_kit.accent_color || "#DC2626") ||
        domain.trim() !== (settings.brand_kit.domain || "") ||
        payments.trim() !== (settings.brand_kit.payment_methods || []).join(", ") ||
        oddsMode !== (settings.odds_budget.mode || "eco"))
  );

  useEffect(() => {
    onDirtyChange?.(isDirty);
  }, [isDirty, onDirtyChange]);

  // Interroge le backend toutes les 5s uniquement tant qu'un import CSV est en cours d'analyse Churn (sans barre 3s).
  useEffect(() => {
    const hasTraining = (settings?.data_source.upload_history || []).some(
      (item) => item.churn_status === "training"
    );
    if (!hasTraining) return;
    const timer = window.setInterval(() => {
      void apiFetch<SettingsPayload>(
        `/api/v1/workspace/${activeSlug}/settings`,
        { skipSlowBar: true },
        onUnauthorized
      )
        .then((next) => {
          if (onSettingsUpdated && next?.tenant_slug) onSettingsUpdated(next);
          else void onReloadSettings();
        })
        .catch(() => undefined);
    }, 5000);
    return () => window.clearInterval(timer);
  }, [settings?.data_source.upload_history, activeSlug, onSettingsUpdated, onReloadSettings, onUnauthorized]);

  const handleDeleteUpload = async (uploadId: string) => {
    if (!settings) return;
    const confirmed = await koraConfirm({
      title: tr(lang, "confirm_delete_csv_title"),
      text: tr(lang, "confirm_delete_csv_desc"),
      confirmText: tr(lang, "confirm_delete_btn"),
      cancelText: tr(lang, "confirm_cancel"),
      danger: true,
    });
    if (!confirmed) return;

    const previousHistory = settings.data_source.upload_history || [];
    const nextHistory = previousHistory.filter((item) => item.id !== uploadId);
    onSettingsUpdated?.({
      ...settings,
      data_source: { ...settings.data_source, upload_history: nextHistory },
    });
    try {
      await koraToast.promise(
        apiFetch(
          `/api/v1/workspace/${activeSlug}/settings/dataset-uploads/${uploadId}`,
          { method: "DELETE" },
          onUnauthorized
        ),
        {
          loading: tr(lang, "toast_deleting"),
          success: tr(lang, "toast_upload_deleted"),
          error: (err) => (err instanceof Error ? err.message : "Erreur"),
        }
      );
    } catch {
      onSettingsUpdated?.({
        ...settings,
        data_source: { ...settings.data_source, upload_history: previousHistory },
      });
    }
  };

  const handleSave = async () => {
    if (!isTimeValid) {
      onToast(tr(lang, "val_time_invalid"), true);
      return;
    }
    if (!isApiUrlValid) {
      onToast(tr(lang, "val_url_invalid"), true);
      return;
    }
    setSaving(true);
    try {
      const updated = await apiFetch<SettingsPayload>(
        `/api/v1/workspace/${activeSlug}/settings`,
        {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            data_source_type: sourceType,
            data_source_config: {
              api_url: apiUrl.trim(),
              api_token: apiToken.trim(),
              sql_url: sqlUrl.trim(),
              sql_view: sqlView.trim(),
            },
            autonomous_enabled: autonomousEnabled,
            schedule_frequency: frequency,
            schedule_day: day.trim() || "Vendredi",
            schedule_time: time.trim() || "14:00",
            default_language: defaultLang,
            primary_color: primaryColor,
            secondary_color: secondaryColor,
            accent_color: accentColor,
            domain: domain.trim(),
            payment_methods: payments.split(",").map((s) => s.trim()).filter(Boolean),
            odds_mode: oddsMode,
          }),
        },
        onUnauthorized
      );
      if (onSettingsUpdated && updated?.tenant_slug) {
        onSettingsUpdated(updated);
      } else {
        await onReloadSettings();
      }
      onDirtyChange?.(false);
      triggerConfirmPulse(saveBtnRef.current, "teal");
      setSavedDone(true);
      window.setTimeout(() => setSavedDone(false), 1100);
      onToast(tr(lang, "toast_settings_saved"));
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Erreur", true);
    } finally {
      setSaving(false);
    }
  };

  const handleTestConnection = async () => {
    setTestingConn(true);
    setConnStatus({ text: "…", err: false });
    try {
      const res = await apiFetch<{ connected: boolean; message: string }>(
        `/api/v1/workspace/${activeSlug}/settings/test-connection`,
        { method: "POST" },
        onUnauthorized
      );
      setConnStatus({ text: `${res.connected ? "● " : "× "}${res.message}`, err: !res.connected });
      if (res.connected) {
        setTestDone(true);
        window.setTimeout(() => setTestDone(false), 1100);
        window.setTimeout(() => triggerConfirmPulse(testPillRef.current, "teal"), 40);
      }
    } catch (err) {
      setConnStatus({ text: `× ${err instanceof Error ? err.message : "Erreur"}`, err: true });
    } finally {
      setTestingConn(false);
    }
  };

  const handleAddEmail = async () => {
    const clean = newEmail.trim();
    if (!clean) return;
    if (!EMAIL_RE.test(clean)) {
      onToast(tr(lang, "val_email_invalid"), true);
      return;
    }
    try {
      await apiFetch(
        `/api/v1/workspace/${activeSlug}/email-schedules`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            recipient_email: clean,
            frequency,
            include_pdf: false,
            include_excel: true,
          }),
        },
        onUnauthorized
      );
      setNewEmail("");
      await onReloadSettings();
      onToast(tr(lang, "toast_email_added"));
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Erreur", true);
    }
  };

  const handleDeleteEmail = async (scheduleId: string) => {
    try {
      await apiFetch(
        `/api/v1/workspace/${activeSlug}/email-schedules/${scheduleId}`,
        { method: "DELETE" },
        onUnauthorized
      );
      await onReloadSettings();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Erreur", true);
    }
  };

  const handleUploadLogo = async (ev: React.ChangeEvent<HTMLInputElement>) => {
    const file = ev.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      await apiFetch(`/api/v1/workspace/${activeSlug}/settings/logo`, { method: "POST", body: fd }, onUnauthorized);
      setLogoTick(Date.now());
      await onReloadSettings();
      onToast(tr(lang, "toast_logo_saved"));
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Erreur", true);
    }
  };

  const handleUploadCsv = async (ev: React.ChangeEvent<HTMLInputElement>) => {
    const file = ev.target.files?.[0];
    if (!file) return;
    setUploadingCsv(true);
    setUploadingFileName(file.name);
    const fd = new FormData();
    fd.append("file", file);
    try {
      await koraToast.promise(
        apiFetch<{ profiles_synced?: number }>(
          `/api/v1/workspace/${activeSlug}/settings/upload-csv`,
          { method: "POST", body: fd },
          onUnauthorized
        ),
        {
          loading: tr(lang, "toast_uploading_csv"),
          success: (res) => {
            const countText =
              res.profiles_synced !== undefined
                ? ` (${res.profiles_synced.toLocaleString(lang === "en" ? "en-US" : "fr-FR")} ${
                    lang === "en" ? "players" : "joueurs"
                  })`
                : "";
            return `${tr(lang, "toast_csv_saved")}${countText}`;
          },
          error: (err) => (err instanceof Error ? err.message : "Erreur"),
        }
      );
      await onReloadSettings();
      window.setTimeout(() => void onReloadSettings(), 8000);
    } catch {
      // Déjà affiché par koraToast.promise
    } finally {
      setUploadingCsv(false);
      setUploadingFileName("");
      ev.target.value = "";
    }
  };

  const handleTestCampaign = async () => {
    const useCached = consumeFirstSessionCache ? consumeFirstSessionCache(activeSlug) : false;
    setTestingCamp(true);
    setFinishingCamp(false);
    setCampStatus({ text: tr(lang, "test_campaign_running"), err: false });
    try {
      const runRes = await apiFetch<{
        cached: boolean;
        campaign_id: string;
        qa_score?: number | null;
        deliverables: Deliverables;
      }>(
        `/api/v1/workspace/${activeSlug}/campaigns/quick-prepare`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ language: lang, use_cached: useCached }),
        },
        onUnauthorized
      );
      setFinishingCamp(true);
      const qaScore = runRes.qa_score !== undefined && runRes.qa_score !== null ? `QA ${runRes.qa_score}/100` : "OK";
      setCampStatus({
        text: `● ${tr(lang, "test_campaign_done")} · ${runRes.cached ? tr(lang, "ready_pack_cached_tag") : qaScore}`,
        err: false,
      });
      onToast(
        runRes.cached
          ? tr(lang, "toast_cached_campaign_ready")
          : `${tr(lang, "test_campaign_done")} (${qaScore})`
      );
      window.setTimeout(() => {
        setFinishingCamp(false);
        onDeliverablesReady(runRes.deliverables);
      }, 340);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Erreur";
      setCampStatus({ text: `× ${msg}`, err: true });
      onToast(msg, true);
    } finally {
      setTestingCamp(false);
    }
  };

  const isEn = lang === "en";
  const playersCount = Number(settings?.data_source.players_loaded || 0).toLocaleString(
    isEn ? "en-US" : "fr-FR"
  );
  const cachedMatches = settings?.odds_budget.cached_matches || 0;
  const oddsKeyOk = Boolean(settings?.odds_budget.api_key_configured);
  const webhookUrl =
    typeof window !== "undefined"
      ? `${window.location.origin}/api/v1/workspace/${activeSlug}/events/webhook`
      : `/api/v1/workspace/${activeSlug}/events/webhook`;

  return (
    <main id="view-settings" className="settings-screen" ref={scrollRef}>
      <div className="mobile-page-topbar">
        <div className="mobile-topbar-left">
          <button
            type="button"
            className="icon-btn"
            onClick={onOpenMobileMenu}
            aria-label={tr(lang, "open_menu")}
          >
            <Menu size={20} />
          </button>
          <HeaderBrandLogo showOnDesktop={false} />
        </div>
        {onOpenNotifications && (
          <button
            type="button"
            className={`icon-btn mobile-bell-btn ${notifPulse ? "bell-ring-anim" : ""}`}
            onClick={onOpenNotifications}
            aria-label={tr(lang, "menu_notifications")}
          >
            <Bell size={19} />
            {unreadNotifications > 0 && <span className="notif-radar-dot" aria-hidden="true" />}
          </button>
        )}
      </div>
      <div className={`settings-header ${contextFlash ? "context-flash" : ""}`}>
        <div className="settings-title-wrap">
          {leftCollapsed && (
            <button type="button" className="icon-btn desktop-only-btn" onClick={onExpandLeft} aria-label={tr(lang, "open_menu")}>
              <PanelLeft size={18} />
            </button>
          )}
          <div className="desktop-only-logo">
            <HeaderBrandLogo showOnDesktop={leftCollapsed} />
          </div>
          <div>
            <h1>
              {tr(lang, "nav_settings")} · {settings?.tenant_name || activeSlug}
            </h1>
            <p>{tr(lang, "settings_saved_hint")}</p>
          </div>
        </div>
        <div className="settings-save-group">
          {isDirty && (
            <span className="unsaved-pill" role="status">
              <span className="unsaved-dot" />
              <span>{tr(lang, "unsaved_changes")}</span>
            </span>
          )}
          <ActionButton
            ref={saveBtnRef}
            type="button"
            id="save-settings-btn"
            variant="primary"
            status={saving ? "loading" : savedDone ? "done" : "idle"}
            doneLabel={tr(lang, "done_short")}
            disabled={!isTimeValid || !isApiUrlValid}
            icon={<Save size={14} />}
            onClick={handleSave}
          >
            {tr(lang, "save")}
          </ActionButton>
        </div>
      </div>

      <div className="settings-grid mask-reveal">
        <div className="s-card">
          <div className="card-head-row">
            <h2>{tr(lang, "card_data_source")}</h2>
            <span className="status-pill sm">{`${playersCount} ${isEn ? "players" : "joueurs"}`}</span>
          </div>

          <div className="seg-tabs" id="source-tabs">
            {(
              [
                ["api_rest", "API REST"],
                ["sql_readonly", tr(lang, "src_sql")],
                ["webhook", "Webhook"],
                ["csv", "CSV"],
              ] as [DataSourceType, string][]
            ).map(([k, lbl]) => (
              <button
                key={k}
                type="button"
                className={`seg-tab ${sourceType === k ? "active" : ""}`}
                onClick={() => setSourceType(k)}
              >
                {lbl}
              </button>
            ))}
          </div>

          {sourceType === "api_rest" && (
            <div className="src-panel">
              <div className="field">
                <label>{tr(lang, "api_url_label")}</label>
                <input
                  type="url"
                  className={!isApiUrlValid ? "input-error" : undefined}
                  aria-invalid={!isApiUrlValid}
                  value={apiUrl}
                  onChange={(e) => setApiUrl(e.target.value)}
                  placeholder="https://api.plateformec.com/v1/players/habits"
                />
                {!isApiUrlValid && (
                  <span className="field-hint-err" role="alert">{tr(lang, "val_url_invalid")}</span>
                )}
              </div>
              <div className="field">
                <label>{tr(lang, "api_token_label")}</label>
                <input
                  type="password"
                  value={apiToken}
                  onChange={(e) => setApiToken(e.target.value)}
                  placeholder={
                    settings?.data_source.config.has_api_token
                      ? tr(lang, "saved_hint_token")
                      : "Token / Bearer key"
                  }
                />
              </div>
            </div>
          )}

          {sourceType === "sql_readonly" && (
            <div className="src-panel">
              <div className="field">
                <label>{tr(lang, "sql_url_label")}</label>
                <input
                  type="text"
                  value={sqlUrl}
                  onChange={(e) => setSqlUrl(e.target.value)}
                  placeholder={
                    settings?.data_source.config.has_sql_url
                      ? tr(lang, "saved_hint_token")
                      : "postgresql://readonly:***@host:5432/db"
                  }
                />
              </div>
              <div className="field">
                <label>{tr(lang, "sql_view_label")}</label>
                <input
                  type="text"
                  value={sqlView}
                  onChange={(e) => setSqlView(e.target.value)}
                  placeholder="v_kora_players_daily"
                />
              </div>
            </div>
          )}

          {sourceType === "webhook" && (
            <div className="src-panel">
              <div className="field">
                <label>{tr(lang, "webhook_url_label")}</label>
                <input type="text" readOnly value={webhookUrl} />
              </div>
              <p className="helper-text">{tr(lang, "webhook_helper")}</p>
            </div>
          )}

          {sourceType === "csv" && (
            <div className="src-panel">
              <label className={`dropzone tall ${uploadingCsv ? "is-uploading" : ""}`}>
                <input
                  type="file"
                  accept=".csv"
                  hidden
                  disabled={uploadingCsv}
                  onChange={handleUploadCsv}
                />
                {uploadingCsv ? (
                  <>
                    <div className="upload-anim-head">
                      <span className="doherty-spinner" />
                      <span>{tr(lang, "csv_uploading")}</span>
                    </div>
                    <div className="upload-anim-sub">
                      {`${uploadingFileName} · ${tr(lang, "csv_uploading_sub")}`}
                    </div>
                    <div className="upload-progress-track" role="progressbar" aria-label={tr(lang, "csv_uploading")}>
                      <div className="upload-progress-indeterminate" />
                    </div>
                  </>
                ) : (
                  <>
                    <FileUp size={16} />
                    <span>{tr(lang, "import_csv_btn")}</span>
                  </>
                )}
              </label>
            </div>
          )}

          <div className="upload-history-box">
            <div className="upload-history-title">{tr(lang, "upload_history_title")}</div>
            {(settings?.data_source.upload_history || []).length === 0 ? (
              <div className="upload-history-empty">{tr(lang, "upload_history_empty")}</div>
            ) : (
              <div className="upload-history-list">
                {(settings?.data_source.upload_history || []).map((item) => {
                  const dt = new Date(item.uploaded_at_utc);
                  const dateLabel = Number.isNaN(dt.getTime())
                    ? item.uploaded_at_utc.slice(0, 16)
                    : dt.toLocaleString(isEn ? "en-US" : "fr-FR", {
                        day: "2-digit",
                        month: "2-digit",
                        year: "numeric",
                        hour: "2-digit",
                        minute: "2-digit",
                      });
                  const statusText =
                    item.churn_status === "ready"
                      ? tr(lang, "upload_churn_ready")
                      : item.churn_status === "failed"
                      ? tr(lang, "upload_churn_failed")
                      : tr(lang, "upload_churn_training");
                  return (
                    <div key={item.id} className="upload-history-row">
                      <div className="upload-history-main">
                        <span className="upload-history-name">{item.filename}</span>
                        <span className="upload-history-meta">
                          {`${dateLabel} · ${Number(item.profiles_synced || 0).toLocaleString(
                            isEn ? "en-US" : "fr-FR"
                          )} ${isEn ? "players" : "joueurs"}`}
                        </span>
                      </div>
                      <div className="upload-history-badges">
                        <span className="upload-badge">
                          {item.source_kind === "default_seed"
                            ? tr(lang, "upload_source_default")
                            : tr(lang, "upload_source_manual")}
                        </span>
                        <span className={`upload-badge ${item.churn_status}`}>
                          {statusText}
                        </span>
                        <button
                          type="button"
                          className="icon-btn upload-del-btn"
                          aria-label={tr(lang, "delete_upload_label")}
                          title={tr(lang, "delete_upload_label")}
                          onClick={() => void handleDeleteUpload(item.id)}
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          <div className="card-foot-row">
            <div className="test-inline">
              <ActionButton
                type="button"
                id="test-source-btn"
                variant="outline"
                size="sm"
                status={testingConn ? "loading" : testDone ? "done" : "idle"}
                doneLabel={tr(lang, "done_short")}
                onClick={handleTestConnection}
              >
                {tr(lang, "test_connection")}
              </ActionButton>
              {connStatus && (
                <span ref={testPillRef} className={`conn-pill ${connStatus.err ? "err" : ""}`}>
                  {connStatus.text}
                </span>
              )}
            </div>
            <span className="foot-hint">{tr(lang, "sql_view_ready")}</span>
          </div>
        </div>

        <div className="s-card">
          <div className="card-head-row">
            <h2>{tr(lang, "card_schedule")}</h2>
            <label className={`status-pill sm toggle-pill ${autonomousEnabled ? "" : "is-off"}`}>
              <input
                type="checkbox"
                checked={autonomousEnabled}
                onChange={(e) => setAutonomousEnabled(e.target.checked)}
              />
              <span className="dot-teal" />
              <span>{autonomousEnabled ? tr(lang, "agent_enabled_pill") : tr(lang, "agent_paused_pill")}</span>
            </label>
          </div>

          <div className="plan-settings-summary">
            {planSummary?.active_plan ? (
              <>
                <div className="plan-settings-title">{planSummary.active_plan.general_objective}</div>
                <div className="plan-settings-meta">
                  {`${tr(lang, "wiz_recap_goal")} : ${planSummary.active_plan.goal_target} · ${formatShortDay(planSummary.active_plan.schedule_day, lang)} ${planSummary.active_plan.schedule_time}`}
                </div>
              </>
            ) : (
              <p className="helper-text" style={{ margin: 0 }}>{tr(lang, "plan_none_desc")}</p>
            )}
            <button
              type="button"
              id="open-plan-wizard-btn"
              className="btn-primary sm"
              style={{ marginTop: 10 }}
              onClick={onOpenWizard}
            >
              <CalendarClock size={14} />
              <span>
                {planSummary?.active_plan ? tr(lang, "plan_new_goal") : tr(lang, "plan_open_wizard")}
              </span>
            </button>
          </div>

          <div className="quick-adjust-box">
            <div className="quick-adjust-title">{tr(lang, "quick_adjust_title")}</div>
            <div className="field">
              <label>{tr(lang, "email_recipients")}</label>
              <div className="inline-add">
                <input
                  type="email"
                  className={!isNewEmailValid ? "input-error" : undefined}
                  aria-invalid={!isNewEmailValid}
                  value={newEmail}
                  onChange={(e) => setNewEmail(e.target.value)}
                  placeholder="marketing@plateforme.com"
                />
                <button
                  type="button"
                  className="btn-outline sm"
                  disabled={isNewEmailEmpty || !isNewEmailValid}
                  onClick={handleAddEmail}
                >
                  {tr(lang, "add")}
                </button>
              </div>
              {!isNewEmailValid && (
                <span className="field-hint-err" role="alert">{tr(lang, "val_email_invalid")}</span>
              )}
              <div className="chips-list">
                {(settings?.schedule.recipients || []).length === 0 ? (
                  <span style={{ fontSize: 12, color: "var(--subtle)" }}>{tr(lang, "no_recipients")}</span>
                ) : (
                  settings?.schedule.recipients.map((rec) => (
                    <span key={rec.schedule_id} className="chip-tag">
                      <span>{rec.recipient_email}</span>
                      <button type="button" aria-label="Supprimer" onClick={() => handleDeleteEmail(rec.schedule_id)}>
                        ×
                      </button>
                    </span>
                  ))
                )}
              </div>
            </div>

            <details className="quick-schedule-details">
              <summary>{`${tr(lang, "quick_adjust_schedule")} (${formatShortDay(day, lang)} ${time})`}</summary>
              <div className="three-cols" style={{ marginTop: 10 }}>
                <div className="field">
                  <label>{tr(lang, "frequency_label")}</label>
                  <select
                    value={frequency}
                    onChange={(e) => setFrequency(e.target.value as "daily" | "weekly" | "monthly")}
                  >
                    <option value="daily">{tr(lang, "freq_daily")}</option>
                    <option value="weekly">{tr(lang, "freq_weekly")}</option>
                    <option value="monthly">{tr(lang, "freq_monthly")}</option>
                  </select>
                </div>
                <div className="field">
                  <label>{tr(lang, "day_label")}</label>
                  <select value={day} onChange={(e) => setDay(e.target.value)}>
                    <option value="Lundi">{tr(lang, "day_mon")}</option>
                    <option value="Mardi">{tr(lang, "day_tue")}</option>
                    <option value="Mercredi">{tr(lang, "day_wed")}</option>
                    <option value="Jeudi">{tr(lang, "day_thu")}</option>
                    <option value="Vendredi">{tr(lang, "day_fri")}</option>
                    <option value="Samedi">{tr(lang, "day_sat")}</option>
                    <option value="Dimanche">{tr(lang, "day_sun")}</option>
                  </select>
                </div>
                <div className="field">
                  <label>{tr(lang, "time_label")}</label>
                  <input
                    type="text"
                    className={!isTimeValid ? "input-error" : undefined}
                    aria-invalid={!isTimeValid}
                    value={time}
                    onChange={(e) => setTime(e.target.value)}
                    placeholder="14:00"
                  />
                  {!isTimeValid && (
                    <span className="field-hint-err" role="alert">{tr(lang, "val_time_invalid")}</span>
                  )}
                </div>
              </div>
              <div className="field">
                <label>{tr(lang, "default_lang_label")}</label>
                <select value={defaultLang} onChange={(e) => setDefaultLang(e.target.value as Lang)}>
                  <option value="fr">Français</option>
                  <option value="en">English</option>
                </select>
              </div>
            </details>
          </div>

          <div className="card-foot-row">
            <button
              type="button"
              id="test-campaign-now-btn"
              className={`btn-outline sm ${testingCamp ? "is-busy" : ""}`}
              disabled={testingCamp}
              onClick={handleTestCampaign}
            >
              {tr(lang, "test_campaign_now")}
            </button>
            {campStatus && (
              <span className={`conn-pill ${campStatus.err ? "err" : ""}`}>{campStatus.text}</span>
            )}
          </div>
          {(testingCamp || finishingCamp) && (
            <div style={{ marginTop: 10 }}>
              <CampaignProgressBar
                active={testingCamp}
                finishing={finishingCamp}
                title={tr(lang, "prog_title")}
                stages={[
                  tr(lang, "prog_stage_1"),
                  tr(lang, "prog_stage_2"),
                  tr(lang, "prog_stage_3"),
                  tr(lang, "prog_stage_4"),
                ]}
                doneLabel={tr(lang, "prog_done")}
              />
            </div>
          )}
        </div>

        <div className="s-card">
          <h2>{tr(lang, "card_brand_kit")}</h2>
          <label className="dropzone">
            <input type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={handleUploadLogo} />
            {settings?.brand_kit.has_logo && settings.brand_kit.logo_url && (
              /* eslint-disable-next-line @next/next/no-img-element */
              <img
                src={`${settings.brand_kit.logo_url}?t=${logoTick}`}
                className="logo-preview"
                alt="Logo marque"
              />
            )}
            <Upload size={15} />
            <span>{settings?.brand_kit.has_logo ? tr(lang, "logo_uploaded") : tr(lang, "upload_logo")}</span>
          </label>

          <div className="field">
            <label>{tr(lang, "brand_colors")}</label>
            <div className="colors-row">
              <label className="color-card">
                <input type="color" value={primaryColor} onChange={(e) => setPrimaryColor(e.target.value)} />
                <div>
                  <span className="c-name">{tr(lang, "color_primary")}</span>
                  <span className="c-hex">{primaryColor.toUpperCase()}</span>
                </div>
              </label>
              <label className="color-card">
                <input type="color" value={secondaryColor} onChange={(e) => setSecondaryColor(e.target.value)} />
                <div>
                  <span className="c-name">{tr(lang, "color_secondary")}</span>
                  <span className="c-hex">{secondaryColor.toUpperCase()}</span>
                </div>
              </label>
              <label className="color-card">
                <input type="color" value={accentColor} onChange={(e) => setAccentColor(e.target.value)} />
                <div>
                  <span className="c-name">{tr(lang, "color_accent")}</span>
                  <span className="c-hex">{accentColor.toUpperCase()}</span>
                </div>
              </label>
            </div>
          </div>

          <div className="two-cols-even">
            <div className="field">
              <label>{tr(lang, "domain_label")}</label>
              <input type="text" value={domain} onChange={(e) => setDomain(e.target.value)} placeholder="play.plateforme.com" />
            </div>
            <div className="field">
              <label>{tr(lang, "payments_label")}</label>
              <input type="text" value={payments} onChange={(e) => setPayments(e.target.value)} placeholder="EcoCash, OneMoney" />
            </div>
          </div>
        </div>

        <div className="s-card">
          <h2>{tr(lang, "card_odds_budget")}</h2>
          <label className={`radio-card ${oddsMode === "eco" ? "selected" : ""}`}>
            <input type="radio" name="odds_mode" value="eco" checked={oddsMode === "eco"} onChange={() => setOddsMode("eco")} />
            <div>
              <div className="r-title">{tr(lang, "odds_eco_title")}</div>
              <div className="r-sub">{tr(lang, "odds_eco_sub")}</div>
            </div>
          </label>
          <label className={`radio-card ${oddsMode === "full" ? "selected" : ""}`}>
            <input type="radio" name="odds_mode" value="full" checked={oddsMode === "full"} onChange={() => setOddsMode("full")} />
            <div>
              <div className="r-title">{tr(lang, "odds_full_title")}</div>
              <div className="r-sub">{tr(lang, "odds_full_sub")}</div>
            </div>
          </label>

          <div className="quota-box">
            <div className="quota-head">
              <span>{`${cachedMatches} ${isEn ? "matches cached" : "matchs en cache"}`}</span>
              <span className="quota-ok">{oddsKeyOk ? (isEn ? "API key OK" : "Clé API OK") : isEn ? "Demo mode" : "Mode démo"}</span>
            </div>
            <div className="progress-track">
              <div
                className="progress-fill"
                style={{
                  width: `${oddsKeyOk ? Math.min(100, Math.max(12, Math.round((cachedMatches / 800) * 100))) : 15}%`,
                }}
              />
            </div>
          </div>
        </div>
      </div>
    </main>
  );
}
