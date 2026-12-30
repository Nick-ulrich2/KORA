"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Bell,
  CalendarClock,
  Check,
  Copy,
  Download,
  Mail,
  Menu,
  MessageSquareWarning,
  PanelLeft,
  RefreshCw,
  Sparkles,
  X,
} from "lucide-react";
import { koraToast } from "@/lib/alerts";
import { apiFetch } from "@/lib/api";
import { formatShortDay, tr } from "@/lib/i18n";
import type {
  CampaignFilterValue,
  CampaignLaunchStatus,
  CampaignListItem,
  CampaignListPayload,
  Deliverables,
  Lang,
  PlanSummaryPayload,
  QuickPreparePayload,
} from "@/lib/types";
import {
  ActionButton,
  CampaignProgressBar,
  HeaderBrandLogo,
  PosterFlipLightbox,
  TrackingSpinner,
  useRubberBandRefresh,
} from "@/lib/ux";

const QUICK_REASONS_FR = [
  "Le match choisi ne parle pas à nos joueurs locaux.",
  "L'offre promotionnelle n'est pas encore validée.",
  "Le moment d'envoi ne convenait pas cette semaine.",
  "Le texte du SMS mérite d'être retravaillé.",
];
const QUICK_REASONS_EN = [
  "The selected match does not fit our local audience.",
  "The promotional offer is not approved yet.",
  "The timing did not work this week.",
  "The SMS wording needs revision.",
];

export function CampaignsView({
  lang,
  activeSlug,
  planSummary,
  campaignsCache,
  filter,
  onFilterChange,
  prepareTriggerNonce = 0,
  onCampaignsChange,
  onPlanSummaryChange,
  consumeFirstSessionCache,
  leftCollapsed,
  onExpandLeft,
  onOpenMobileMenu,
  onOpenWizard,
  onReloadPlan,
  onToast,
  onUnauthorized,
}: {
  lang: Lang;
  activeSlug: string;
  planSummary: PlanSummaryPayload | null;
  campaignsCache: CampaignListPayload | null;
  filter: CampaignFilterValue;
  onFilterChange: (next: CampaignFilterValue) => void;
  prepareTriggerNonce?: number;
  onCampaignsChange: (next: CampaignListPayload) => void;
  onPlanSummaryChange: (next: PlanSummaryPayload) => void;
  consumeFirstSessionCache: (slug: string) => boolean;
  leftCollapsed: boolean;
  onExpandLeft: () => void;
  onOpenMobileMenu: () => void;
  onOpenWizard: () => void;
  onReloadPlan: () => Promise<void>;
  onToast: (msg: string, isError?: boolean) => void;
  onUnauthorized: () => void;
}) {
  const [loading, setLoading] = useState(!campaignsCache);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [evaluating, setEvaluating] = useState(false);
  const lastHandledNonceRef = React.useRef(0);

  const [preparing, setPreparing] = useState(false);
  const [prepareDone, setPrepareDone] = useState(false);
  const [showProgress, setShowProgress] = useState(false);
  const [finishingProgress, setFinishingProgress] = useState(false);
  const [readyPack, setReadyPack] = useState<{
    cached: boolean;
    deliverables: Deliverables;
    posterTs: number;
  } | null>(null);
  const [sendingPackMail, setSendingPackMail] = useState(false);
  const [packMailDone, setPackMailDone] = useState(false);

  const [reasonTarget, setReasonTarget] = useState<CampaignListItem | null>(null);
  const [reasonText, setReasonText] = useState("");
  const [reasonErr, setReasonErr] = useState("");

  const [lightboxSrc, setLightboxSrc] = useState("");
  const [lightboxOrigin, setLightboxOrigin] = useState<DOMRect | null>(null);

  const payload = campaignsCache;

  const loadCampaigns = useCallback(
    async (silent = false) => {
      if (!activeSlug) return;
      if (!silent) setLoading(true);
      try {
        const res = await apiFetch<CampaignListPayload>(
          `/api/v1/workspace/${activeSlug}/campaigns?limit=50`,
          {},
          onUnauthorized
        );
        onCampaignsChange(res);
      } catch (err) {
        onToast(err instanceof Error ? err.message : "Erreur", true);
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [activeSlug, onCampaignsChange, onToast, onUnauthorized]
  );

  useEffect(() => {
    void loadCampaigns(Boolean(campaignsCache));
  }, [activeSlug]); // eslint-disable-line react-hooks/exhaustive-deps

  const {
    ref: scrollRef,
    pullProgress,
    pullOffset,
    refreshing: pullRefreshing,
  } = useRubberBandRefresh<HTMLElement>(async () => {
    await Promise.all([loadCampaigns(true), onReloadPlan()]);
  });

  const recalcCounts = (list: CampaignListItem[]) => {
    const c = { proposed: 0, launched: 0, not_launched: 0 };
    for (const it of list) {
      if (it.launch_status === "launched") c.launched += 1;
      else if (it.launch_status === "not_launched") c.not_launched += 1;
      else c.proposed += 1;
    }
    return c;
  };

  const handlePrepareNow = async () => {
    if (preparing || !activeSlug) return;
    const useCached = consumeFirstSessionCache(activeSlug);
    setPreparing(true);
    if (!useCached) {
      setShowProgress(true);
      setFinishingProgress(false);
    }
    try {
      const res = await apiFetch<QuickPreparePayload>(
        `/api/v1/workspace/${activeSlug}/campaigns/quick-prepare`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ language: lang, use_cached: useCached }),
        },
        onUnauthorized
      );
      if (!useCached) {
        setFinishingProgress(true);
        window.setTimeout(() => {
          setShowProgress(false);
          setFinishingProgress(false);
        }, 420);
      }
      setReadyPack({ cached: res.cached, deliverables: res.deliverables, posterTs: Date.now() });
      if (res.campaign_item) {
        const currentItems = payload?.campaigns || [];
        const updatedList = [
          res.campaign_item,
          ...currentItems.filter((it) => it.campaign_id !== res.campaign_id),
        ];
        onCampaignsChange({
          tenant_slug: activeSlug,
          brand_name: payload?.brand_name || activeSlug,
          counts: recalcCounts(updatedList),
          campaigns: updatedList,
        });
      }
      onToast(
        res.cached
          ? tr(lang, "toast_cached_campaign_ready")
          : tr(lang, "toast_fresh_campaign_ready")
      );
      setPrepareDone(true);
      window.setTimeout(() => setPrepareDone(false), 1100);
    } catch (err) {
      setShowProgress(false);
      setFinishingProgress(false);
      onToast(err instanceof Error ? err.message : "Erreur", true);
    } finally {
      setPreparing(false);
    }
  };

  const handleSendReadyPackEmail = async () => {
    if (!readyPack) return;
    setSendingPackMail(true);
    try {
      await koraToast.promise(
        apiFetch<{ message?: string }>(
          `/api/v1/workspace/${activeSlug}/email-schedules/send-now`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ campaign_id: readyPack.deliverables.campaign_id }),
          },
          onUnauthorized
        ),
        {
          loading: tr(lang, "toast_sending_email"),
          success: (res) => res.message || tr(lang, "toast_email_sent"),
          error: (err) => (err instanceof Error ? err.message : "Erreur"),
        }
      );
      setPackMailDone(true);
      window.setTimeout(() => setPackMailDone(false), 1100);
    } catch {
      // Déjà affiché par koraToast.promise
    } finally {
      setSendingPackMail(false);
    }
  };

  const handleCopySmsText = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text || "");
      onToast(tr(lang, "toast_sms_copied"));
    } catch {
      onToast("Copie impossible", true);
    }
  };

  const handleMarkLaunched = async (campaignId: string) => {
    setBusyId(campaignId);
    const prevPayload = payload;
    if (payload) {
      const nextList = payload.campaigns.map((c) =>
        c.campaign_id === campaignId
          ? { ...c, launch_status: "launched" as CampaignLaunchStatus, not_launched_reason: null }
          : c
      );
      onCampaignsChange({ ...payload, campaigns: nextList, counts: recalcCounts(nextList) });
    }
    try {
      await apiFetch(
        `/api/v1/workspace/${activeSlug}/campaigns/${campaignId}/feedback`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ launch_status: "launched" }),
        },
        onUnauthorized
      );
      onToast(tr(lang, "toast_marked_launched"));
      void onReloadPlan();
    } catch (err) {
      if (prevPayload) onCampaignsChange(prevPayload);
      onToast(err instanceof Error ? err.message : "Erreur", true);
    } finally {
      setBusyId(null);
    }
  };

  const handleSubmitNotLaunched = async (ev: React.FormEvent) => {
    ev.preventDefault();
    if (!reasonTarget) return;
    const clean = reasonText.trim();
    if (clean.length < 3) {
      setReasonErr(tr(lang, "reason_min_err"));
      return;
    }
    const targetId = reasonTarget.campaign_id;
    const prevPayload = payload;
    setBusyId(targetId);
    setReasonErr("");
    if (payload) {
      const nextList = payload.campaigns.map((c) =>
        c.campaign_id === targetId
          ? { ...c, launch_status: "not_launched" as CampaignLaunchStatus, not_launched_reason: clean }
          : c
      );
      onCampaignsChange({ ...payload, campaigns: nextList, counts: recalcCounts(nextList) });
    }
    try {
      await apiFetch(
        `/api/v1/workspace/${activeSlug}/campaigns/${targetId}/feedback`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            launch_status: "not_launched",
            not_launched_reason: clean,
          }),
        },
        onUnauthorized
      );
      setReasonTarget(null);
      setReasonText("");
      onToast(tr(lang, "toast_marked_not_launched"));
      void onReloadPlan();
    } catch (err) {
      if (prevPayload) onCampaignsChange(prevPayload);
      setReasonErr(err instanceof Error ? err.message : "Erreur");
    } finally {
      setBusyId(null);
    }
  };

  const handleEvaluatePlan = async () => {
    setEvaluating(true);
    try {
      const res = await apiFetch<{ plan_summary?: PlanSummaryPayload; summary?: PlanSummaryPayload }>(
        `/api/v1/workspace/${activeSlug}/plan/evaluate`,
        { method: "POST" },
        onUnauthorized
      );
      const nextSummary = res.plan_summary || res.summary;
      if (nextSummary) onPlanSummaryChange(nextSummary);
      else await onReloadPlan();
      onToast(tr(lang, "toast_report_updated"));
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Erreur", true);
    } finally {
      setEvaluating(false);
    }
  };

  const handleMarkNotifRead = async (notificationId: string) => {
    try {
      await apiFetch(
        `/api/v1/workspace/${activeSlug}/notifications/${notificationId}/read`,
        { method: "POST" },
        onUnauthorized
      );
      await onReloadPlan();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Erreur", true);
    }
  };

  useEffect(() => {
    if (prepareTriggerNonce > 0 && prepareTriggerNonce !== lastHandledNonceRef.current) {
      lastHandledNonceRef.current = prepareTriggerNonce;
      void handlePrepareNow();
    }
  }, [prepareTriggerNonce]); // eslint-disable-line react-hooks/exhaustive-deps

  const activePlan = planSummary?.active_plan || null;
  const unreadNotifs = (planSummary?.notifications || []).filter((n) => !n.is_read);
  const items = payload?.campaigns || [];
  const justifiedCount = items.filter(
    (c) => c.launch_status === "not_launched" && Boolean(c.not_launched_reason?.trim())
  ).length;
  const unjustifiedCount = items.filter(
    (c) => c.launch_status === "not_launched" && !c.not_launched_reason?.trim()
  ).length;
  const isNotLaunchedTab =
    filter === "not_launched" ||
    filter === "not_launched_justified" ||
    filter === "not_launched_unjustified";
  const filtered =
    filter === "all"
      ? items
      : filter === "not_launched_justified"
      ? items.filter(
          (c) => c.launch_status === "not_launched" && Boolean(c.not_launched_reason?.trim())
        )
      : filter === "not_launched_unjustified"
      ? items.filter(
          (c) => c.launch_status === "not_launched" && !c.not_launched_reason?.trim()
        )
      : items.filter((c) => c.launch_status === filter);
  const counts = payload?.counts || { proposed: 0, launched: 0, not_launched: 0 };
  const quickReasons = lang === "en" ? QUICK_REASONS_EN : QUICK_REASONS_FR;

  const fmtDate = (iso?: string | null) => {
    if (!iso) return "—";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso.slice(0, 10);
    return d.toLocaleDateString(lang === "en" ? "en-US" : "fr-FR");
  };

  const statusLabel = (s: CampaignLaunchStatus) =>
    s === "launched"
      ? tr(lang, "status_launched")
      : s === "not_launched"
      ? tr(lang, "status_not_launched")
      : tr(lang, "status_proposed");

  const progressStages = [
    tr(lang, "prog_stage_1"),
    tr(lang, "prog_stage_2"),
    tr(lang, "prog_stage_3"),
    tr(lang, "prog_stage_4"),
  ];

  return (
    <main id="view-campaigns" className="settings-screen" ref={scrollRef}>
      <div className="mobile-page-topbar">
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
      <div
        className="pull-refresh-slot"
        style={{
          height: pullRefreshing ? 46 : Math.min(54, pullOffset * 0.72),
          opacity: pullRefreshing || pullProgress > 0.08 ? 1 : 0,
        }}
        aria-live="polite"
      >
        <div className="pull-refresh-pill">
          <TrackingSpinner
            progress={pullRefreshing ? undefined : pullProgress}
            size={15}
            strokeWidth={2.5}
          />
          <span>
            {pullRefreshing
              ? tr(lang, "pull_refreshing")
              : pullProgress >= 1
              ? tr(lang, "pull_release_refresh")
              : tr(lang, "pull_to_refresh")}
          </span>
        </div>
      </div>
      <div className="settings-header">
        <div className="settings-title-wrap">
          {leftCollapsed && (
            <button
              type="button"
              className="icon-btn desktop-only-btn"
              onClick={onExpandLeft}
              aria-label={tr(lang, "open_menu")}
            >
              <PanelLeft size={18} />
            </button>
          )}
          <div className="desktop-only-logo">
            <HeaderBrandLogo showOnDesktop={leftCollapsed} />
          </div>
          <div>
            <h1>{tr(lang, "campaigns_title")}</h1>
            <p>{tr(lang, "campaigns_subtitle")}</p>
          </div>
        </div>
        <div className="campaigns-header-actions">
          <ActionButton
            type="button"
            id="prepare-campaign-now-btn"
            variant="primary"
            size="sm"
            status={preparing ? "loading" : prepareDone ? "done" : "idle"}
            doneLabel={tr(lang, "prog_done")}
            icon={<Sparkles size={14} />}
            onClick={() => void handlePrepareNow()}
          >
            {tr(lang, "prepare_campaign_now")}
          </ActionButton>
          <ActionButton
            type="button"
            variant="outline"
            size="sm"
            icon={<CalendarClock size={14} />}
            onClick={onOpenWizard}
          >
            {activePlan ? tr(lang, "plan_new_goal") : tr(lang, "plan_open_wizard")}
          </ActionButton>
        </div>
      </div>

      <CampaignProgressBar
        active={showProgress}
        finishing={finishingProgress}
        title={tr(lang, "prog_title")}
        stages={progressStages}
        doneLabel={tr(lang, "prog_done")}
      />

      {readyPack && (
        <section className="campaign-ready-preview mask-reveal" aria-label={tr(lang, "ready_pack_title")}>
          <div className="ready-preview-head">
            <div className="ready-preview-title-row">
              <strong>{tr(lang, "ready_pack_title")}</strong>
              <span className="campaign-status-badge launched">
                {readyPack.cached ? tr(lang, "ready_pack_cached_tag") : tr(lang, "ready_pack_fresh_tag")}
              </span>
            </div>
            <button
              type="button"
              className="icon-btn"
              aria-label={tr(lang, "close")}
              onClick={() => setReadyPack(null)}
            >
              <X size={16} />
            </button>
          </div>
          <div className="ready-preview-grid">
            <div
              className="ready-preview-poster"
              onClick={(e) => {
                setLightboxOrigin(e.currentTarget.getBoundingClientRect());
                setLightboxSrc(`${readyPack.deliverables.poster_url}?t=${readyPack.posterTs}`);
              }}
            >
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={`${readyPack.deliverables.poster_url}?t=${readyPack.posterTs}`}
                alt={readyPack.deliverables.title}
                decoding="async"
              />
            </div>
            <div className="ready-preview-body">
              <h3>{readyPack.deliverables.title}</h3>
              <p className="campaign-sms-preview">{readyPack.deliverables.sms_text}</p>
              <div className="ready-preview-actions">
                <button
                  type="button"
                  className="btn-outline xs"
                  onClick={() => void handleCopySmsText(readyPack.deliverables.sms_text)}
                >
                  <Copy size={13} />
                  <span>{tr(lang, "copy")}</span>
                </button>
                <a className="btn-outline xs" href={readyPack.deliverables.pack_zip_url} download>
                  <Download size={13} />
                  <span>{tr(lang, "download_pack")}</span>
                </a>
                <ActionButton
                  type="button"
                  variant="primary"
                  size="xs"
                  status={sendingPackMail ? "loading" : packMailDone ? "done" : "idle"}
                  doneLabel={tr(lang, "done_short")}
                  icon={<Mail size={13} />}
                  onClick={() => void handleSendReadyPackEmail()}
                >
                  {tr(lang, "receive_by_email")}
                </ActionButton>
              </div>
            </div>
          </div>
        </section>
      )}

      {unreadNotifs.length > 0 && (
        <div className="notif-stack">
          {unreadNotifs.map((notif) => (
            <div key={notif.id} className="notif-card mask-reveal">
              <div className="notif-head">
                <div className="notif-title-wrap">
                  <Bell size={14} />
                  <strong>{notif.title}</strong>
                </div>
                <div className="notif-actions">
                  {notif.kind === "plan_due_admin" && (
                    <button type="button" className="btn-primary xs" onClick={onOpenWizard}>
                      {tr(lang, "plan_new_goal")}
                    </button>
                  )}
                  <button
                    type="button"
                    className="btn-outline xs"
                    onClick={() => void handleMarkNotifRead(notif.id)}
                  >
                    {tr(lang, "notif_mark_read")}
                  </button>
                </div>
              </div>
              <p>{notif.message}</p>
            </div>
          ))}
        </div>
      )}

      <div className="plan-banner-card">
        {activePlan ? (
          <>
            <div className="plan-banner-top">
              <div>
                <div className="plan-eyebrow">
                  {tr(lang, "plan_active_title")}
                  {activePlan.status === "due_notified" && (
                    <span className="campaign-status-badge due">{tr(lang, "plan_due_badge")}</span>
                  )}
                </div>
                <h2>{activePlan.general_objective}</h2>
                <p className="plan-sub">{activePlan.specific_objectives}</p>
              </div>
              <div className="plan-banner-btns">
                <button
                  type="button"
                  id="evaluate-plan-btn"
                  className={`btn-outline sm ${evaluating ? "is-busy" : ""}`}
                  disabled={evaluating}
                  onClick={() => void handleEvaluatePlan()}
                >
                  <RefreshCw size={13} />
                  <span>{tr(lang, "plan_refresh_report")}</span>
                </button>
                <button type="button" className="btn-outline sm" onClick={onOpenWizard}>
                  {tr(lang, "plan_edit_goal")}
                </button>
              </div>
            </div>

            <div className="plan-meta-row">
              <span>
                <strong>{tr(lang, "wiz_recap_goal")} :</strong> {activePlan.goal_target}
              </span>
              <span>
                <strong>{tr(lang, "wiz_recap_schedule")} :</strong>{" "}
                {`${formatShortDay(activePlan.schedule_day, lang)} ${activePlan.schedule_time}`}
              </span>
              <span>
                <strong>{`${tr(lang, "plan_due_date_label")} :`}</strong> {fmtDate(activePlan.ends_at_utc)}
              </span>
            </div>

            {activePlan.final_report_text && (
              <div className={`plan-report-box ${activePlan.final_report_status || ""}`}>
                <div className="plan-report-title">{tr(lang, "plan_report_title")}</div>
                <p>{activePlan.final_report_text}</p>
              </div>
            )}
          </>
        ) : (
          <div className="plan-empty-row">
            <div>
              <h2>{tr(lang, "plan_none_title")}</h2>
              <p className="plan-sub">{tr(lang, "plan_none_desc")}</p>
            </div>
          </div>
        )}
      </div>

      <div className="campaigns-filter-bar">
        {(
          [
            ["all", `${tr(lang, "campaigns_filter_all")} (${items.length})`],
            ["proposed", `${tr(lang, "campaigns_filter_proposed")} (${counts.proposed})`],
            ["launched", `${tr(lang, "campaigns_filter_launched")} (${counts.launched})`],
            ["not_launched", `${tr(lang, "campaigns_filter_not_launched")} (${counts.not_launched})`],
          ] as ["all" | CampaignLaunchStatus, string][]
        ).map(([k, lbl]) => (
          <button
            key={k}
            type="button"
            className={`seg-tab ${
              k === "not_launched" ? (isNotLaunchedTab ? "active" : "") : filter === k ? "active" : ""
            }`}
            onClick={() => onFilterChange(k)}
          >
            {lbl}
          </button>
        ))}
      </div>

      {isNotLaunchedTab && (
        <div className="campaigns-subfilter-bar">
          {(
            [
              ["not_launched", `${tr(lang, "filter_sub_all")} (${counts.not_launched})`],
              ["not_launched_justified", `${tr(lang, "camp_menu_justified")} (${justifiedCount})`],
              ["not_launched_unjustified", `${tr(lang, "camp_menu_unjustified")} (${unjustifiedCount})`],
            ] as [CampaignFilterValue, string][]
          ).map(([k, lbl]) => (
            <button
              key={k}
              type="button"
              className={`q-chip campaigns-subchip ${filter === k ? "is-active" : ""}`}
              onClick={() => onFilterChange(k)}
            >
              {lbl}
            </button>
          ))}
        </div>
      )}

      <div className="campaigns-list">
        {loading && !payload ? (
          <div className="s-card">
            <div className="skeleton-cell" />
          </div>
        ) : filtered.length === 0 ? (
          <div className="s-card">
            <p style={{ color: "var(--muted)" }}>{tr(lang, "campaigns_empty")}</p>
          </div>
        ) : (
          filtered.map((cmp) => (
            <article key={cmp.campaign_id} className="campaign-item-card">
              <div
                className="campaign-thumb"
                onClick={(e) => {
                  setLightboxOrigin(e.currentTarget.getBoundingClientRect());
                  setLightboxSrc(cmp.poster_url);
                }}
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={cmp.poster_url} alt={cmp.title} loading="lazy" decoding="async" />
              </div>

              <div className="campaign-body">
                <div className="campaign-top-row">
                  <div>
                    <div className="campaign-meta">
                      <span>{fmtDate(cmp.created_at_utc)}</span>
                      <span>·</span>
                      <span>{cmp.target_segment}</span>
                      <span>·</span>
                      <span>{`${cmp.exported_targets_count} ${tr(lang, "targets_unit")}`}</span>
                    </div>
                    <h3>{cmp.title}</h3>
                  </div>
                  <span className={`campaign-status-badge ${cmp.launch_status}`}>
                    {statusLabel(cmp.launch_status)}
                  </span>
                </div>

                <p className="campaign-sms-preview">{cmp.sms_text}</p>

                {cmp.launch_status === "not_launched" && cmp.not_launched_reason && (
                  <div className="campaign-reason-box">
                    <strong>{tr(lang, "reason_saved_label")}</strong> {cmp.not_launched_reason}
                  </div>
                )}

                <div className="campaign-actions-row">
                  <div className="campaign-feedback-btns">
                    <ActionButton
                      type="button"
                      variant="primary"
                      size="xs"
                      status={busyId === cmp.campaign_id ? "loading" : "idle"}
                      disabled={cmp.launch_status === "launched"}
                      icon={<Check size={13} />}
                      onClick={() => void handleMarkLaunched(cmp.campaign_id)}
                    >
                      {tr(lang, "btn_mark_launched")}
                    </ActionButton>
                    <button
                      type="button"
                      className="btn-outline xs"
                      disabled={busyId === cmp.campaign_id}
                      onClick={() => {
                        setReasonTarget(cmp);
                        setReasonText(cmp.not_launched_reason || "");
                        setReasonErr("");
                      }}
                    >
                      <MessageSquareWarning size={13} />
                      <span>{tr(lang, "btn_mark_not_launched")}</span>
                    </button>
                  </div>

                  <div className="campaign-download-links">
                    <button
                      type="button"
                      className="link-btn"
                      onClick={() => void handleCopySmsText(cmp.sms_text)}
                    >
                      <Copy size={12} /> SMS
                    </button>
                    <a className="link-btn" href={cmp.excel_url} download>
                      Excel
                    </a>
                    <a className="link-btn" href={cmp.pack_zip_url} download>
                      <Download size={12} /> Pack
                    </a>
                  </div>
                </div>
              </div>
            </article>
          ))
        )}
      </div>

      {reasonTarget && (
        <div className="modal-backdrop" onClick={() => setReasonTarget(null)}>
          <div className="modal-card wizard-modal" onClick={(e) => e.stopPropagation()}>
            <div className="wizard-top">
              <h2 style={{ fontSize: 18 }}>{tr(lang, "reason_modal_title")}</h2>
              <button
                type="button"
                className="icon-btn"
                onClick={() => setReasonTarget(null)}
                aria-label={tr(lang, "close")}
              >
                <X size={17} />
              </button>
            </div>
            <p className="wizard-desc">{tr(lang, "reason_modal_desc")}</p>
            <form onSubmit={handleSubmitNotLaunched}>
              <div className="wizard-examples" style={{ marginBottom: 12 }}>
                {quickReasons.map((sample) => (
                  <button
                    key={sample}
                    type="button"
                    className="wizard-example-chip"
                    onClick={() => {
                      setReasonText(sample);
                      setReasonErr("");
                    }}
                  >
                    {sample}
                  </button>
                ))}
              </div>
              <div className="field">
                <textarea
                  id="not-launched-reason-input"
                  rows={3}
                  value={reasonText}
                  onChange={(e) => setReasonText(e.target.value)}
                  placeholder={tr(lang, "reason_placeholder")}
                />
                {reasonErr && <span className="field-hint-err" role="alert">{reasonErr}</span>}
              </div>
              <div className="wizard-footer" style={{ paddingTop: 10 }}>
                <button
                  type="button"
                  className="btn-outline sm"
                  onClick={() => setReasonTarget(null)}
                >
                  {tr(lang, "close")}
                </button>
                <button
                  type="submit"
                  id="submit-reason-btn"
                  className={`btn-primary sm ${busyId === reasonTarget.campaign_id ? "is-busy" : ""}`}
                  disabled={busyId === reasonTarget.campaign_id}
                >
                  {tr(lang, "reason_submit")}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      <PosterFlipLightbox
        open={Boolean(lightboxSrc)}
        src={lightboxSrc}
        originRect={lightboxOrigin}
        onClose={() => setLightboxSrc("")}
      />
    </main>
  );
}
