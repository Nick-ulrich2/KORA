"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  Check,
  ChevronRight,
  Download,
  Image as ImageIcon,
  Mail,
  Menu,
  PanelLeft,
  PanelRight,
  Pencil,
} from "lucide-react";
import { koraToast } from "@/lib/alerts";
import { apiFetch } from "@/lib/api";
import { tr } from "@/lib/i18n";
import type { ChatMessage, Deliverables, Lang, SettingsPayload } from "@/lib/types";
import {
  ActionButton,
  CampaignProgressBar,
  HeaderBrandLogo,
  KoraLogoDraw,
  MorphIcon,
  PosterFlipLightbox,
  triggerConfirmPulse,
  useElasticOverscroll,
} from "@/lib/ux";

function renderInline(line: string, keyPrefix: string): React.ReactNode[] {
  const parts: React.ReactNode[] = [];
  const regex = /(`[^`]+`|\*\*[^*]+\*\*)/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let i = 0;
  while ((match = regex.exec(line)) !== null) {
    if (match.index > lastIndex) {
      parts.push(line.slice(lastIndex, match.index));
    }
    const token = match[0];
    if (token.startsWith("`")) {
      parts.push(<code key={`${keyPrefix}-c-${i++}`}>{token.slice(1, -1)}</code>);
    } else {
      parts.push(<strong key={`${keyPrefix}-b-${i++}`}>{token.slice(2, -2)}</strong>);
    }
    lastIndex = regex.lastIndex;
  }
  if (lastIndex < line.length) parts.push(line.slice(lastIndex));
  return parts;
}

function FormattedMarkdown({ text }: { text: string }) {
  const lines = String(text || "").split(/\r?\n/);
  const blocks: React.ReactNode[] = [];
  let listBuf: string[] = [];

  const flushList = (idx: number) => {
    if (listBuf.length === 0) return;
    const parsed = listBuf.map((item) => {
      const m1 = item.match(/^\*\*([^*()]+?)(?:\s*\((\d+)\))?\*\*\s*[:：]\s*(.+)$/);
      if (m1) return { title: m1[1].trim(), count: m1[2] || "", body: m1[3].trim() };
      const m2 = item.match(/^\*\*([^*]+?)\*\*\s*[:：]\s*(.+)$/);
      if (m2) return { title: m2[1].trim(), count: "", body: m2[2].trim() };
      return null;
    });
    const isCardGrid = parsed.length >= 4 && parsed.every((c) => c !== null);
    if (isCardGrid) {
      blocks.push(
        <div key={`cg-${idx}`} className="cat-cards-grid">
          {parsed.map((c, ci) => (
            <div key={ci} className="cat-card">
              <div className="cat-card-head">
                <span className="cat-card-title">{c!.title}</span>
                {c!.count && <span className="cat-card-count">{c!.count}</span>}
              </div>
              <div className="cat-card-body">{renderInline(c!.body, `cb-${idx}-${ci}`)}</div>
            </div>
          ))}
        </div>
      );
    } else {
      blocks.push(
        <ul key={`ul-${idx}`}>
          {listBuf.map((item, li) => (
            <li key={li}>{renderInline(item, `li-${idx}-${li}`)}</li>
          ))}
        </ul>
      );
    }
    listBuf = [];
  };

  lines.forEach((raw, idx) => {
    const trimmed = raw.trim();
    if (!trimmed) {
      flushList(idx);
      return;
    }
    if (/^[-*•]\s+/.test(trimmed)) {
      listBuf.push(trimmed.replace(/^[-*•]\s+/, ""));
    } else {
      flushList(idx);
      blocks.push(<p key={`p-${idx}`}>{renderInline(trimmed, `p-${idx}`)}</p>);
    }
  });
  flushList(lines.length);
  return <div className="ai-text">{blocks}</div>;
}

export function ChatWorkspace({
  lang,
  activeSlug,
  settings,
  messages,
  deliverables,
  threadCampaigns = [],
  loadingThread,
  isSending,
  isGeneratingCampaign,
  finishingCampaign,
  leftCollapsed,
  rightCollapsed,
  hasUnreadDeliverables,
  contextFlash,
  onExpandLeft,
  onOpenMobileMenu,
  onToggleRight,
  onCloseRight,
  onSendMessage,
  onSelectDeliverable,
  onUpdateDeliverables,
  onToast,
  onUnauthorized,
}: {
  lang: Lang;
  activeSlug: string;
  settings: SettingsPayload | null;
  messages: ChatMessage[];
  deliverables: Deliverables | null;
  threadCampaigns?: Deliverables[];
  loadingThread?: boolean;
  isSending: boolean;
  isGeneratingCampaign?: boolean;
  finishingCampaign?: boolean;
  leftCollapsed: boolean;
  rightCollapsed: boolean;
  hasUnreadDeliverables?: boolean;
  contextFlash?: boolean;
  onExpandLeft: () => void;
  onOpenMobileMenu: () => void;
  onToggleRight: () => void;
  onCloseRight: () => void;
  onSendMessage: (text: string, opts?: { isCampaignHint?: boolean }) => Promise<void>;
  onSelectDeliverable?: (del: Deliverables) => void;
  onUpdateDeliverables: (del: Deliverables) => void;
  onToast: (msg: string, isError?: boolean) => void;
  onUnauthorized: () => void;
}) {
  const chatScrollRef = useElasticOverscroll<HTMLDivElement>();
  const rightPaneRef = useElasticOverscroll<HTMLElement>();
  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const posterBoxRef = useRef<HTMLDivElement | null>(null);
  const posterImgRef = useRef<HTMLImageElement | null>(null);
  const smsSaveBtnRef = useRef<HTMLButtonElement | null>(null);
  const smsCopyBtnRef = useRef<HTMLButtonElement | null>(null);
  const mailBtnRef = useRef<HTMLButtonElement | null>(null);

  const [draft, setDraft] = useState("");
  const [rightTab, setRightTab] = useState<"poster" | "sms" | "files" | "history">("poster");
  const [smsText, setSmsText] = useState("");
  const [copiedFlag, setCopiedFlag] = useState(false);
  const [savingSms, setSavingSms] = useState(false);
  const [savedSmsDone, setSavedSmsDone] = useState(false);
  const [sendingMail, setSendingMail] = useState(false);
  const [sentMailDone, setSentMailDone] = useState(false);
  const [dohertyStep, setDohertyStep] = useState(1);
  const [posterTick, setPosterTick] = useState(0);
  const [lightboxOpen, setLightboxOpen] = useState(false);
  const [lightboxOrigin, setLightboxOrigin] = useState<DOMRect | null>(null);

  useEffect(() => {
    setSmsText(deliverables?.sms_text || "");
    if (deliverables?.campaign_id) {
      setPosterTick(Date.now());
      window.setTimeout(() => triggerConfirmPulse(posterBoxRef.current, "teal"), 120);
    }
  }, [deliverables?.campaign_id, deliverables?.sms_text]);

  useEffect(() => {
    const el = chatScrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages.length, isSending, chatScrollRef]);

  useEffect(() => {
    if (!isSending) {
      setDohertyStep(1);
      return;
    }
    const t2 = window.setTimeout(() => setDohertyStep(2), 1100);
    const t3 = window.setTimeout(() => setDohertyStep(3), 3200);
    return () => {
      window.clearTimeout(t2);
      window.clearTimeout(t3);
    };
  }, [isSending]);

  const submitDraft = async () => {
    const clean = draft.trim();
    if (!clean || isSending) return;
    setDraft("");
    if (inputRef.current) inputRef.current.style.height = "auto";
    await onSendMessage(clean);
  };

  const handleCopySms = async () => {
    try {
      await navigator.clipboard.writeText(smsText || "");
      setCopiedFlag(true);
      triggerConfirmPulse(smsCopyBtnRef.current, "teal");
      onToast(tr(lang, "toast_sms_copied"));
      window.setTimeout(() => setCopiedFlag(false), 1600);
    } catch {
      onToast("Copie impossible", true);
    }
  };

  const handleSaveSms = async () => {
    if (!deliverables) return;
    setSavingSms(true);
    try {
      await apiFetch(
        `/api/v1/workspace/${activeSlug}/campaigns/${deliverables.campaign_id}/sms`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ sms_text: smsText }),
        },
        onUnauthorized
      );
      onUpdateDeliverables({ ...deliverables, sms_text: smsText });
      triggerConfirmPulse(smsSaveBtnRef.current, "teal");
      setSavedSmsDone(true);
      window.setTimeout(() => setSavedSmsDone(false), 1100);
      onToast(tr(lang, "toast_sms_saved"));
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Erreur", true);
    } finally {
      setSavingSms(false);
    }
  };

  const handleSendEmail = async () => {
    if (!deliverables) return;
    setSendingMail(true);
    try {
      await koraToast.promise(
        apiFetch<{ message?: string }>(
          `/api/v1/workspace/${activeSlug}/email-schedules/send-now`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ campaign_id: deliverables.campaign_id }),
          },
          onUnauthorized
        ),
        {
          loading: tr(lang, "toast_sending_email"),
          success: (res) => res.message || tr(lang, "toast_email_sent"),
          error: (err) => (err instanceof Error ? err.message : "Erreur"),
        }
      );
      triggerConfirmPulse(mailBtnRef.current, "teal");
      setSentMailDone(true);
      window.setTimeout(() => setSentMailDone(false), 1100);
    } catch {
      // Déjà affiché par koraToast.promise
    } finally {
      setSendingMail(false);
    }
  };

  const openPoster = () => {
    if (!posterImgRef.current) return;
    setLightboxOrigin(posterImgRef.current.getBoundingClientRect());
    setLightboxOpen(true);
  };

  const hasConversation = messages.length > 0;
  const posterSrc = deliverables ? `${deliverables.poster_url}?t=${posterTick || 1}` : "";
  const dohertyLabel =
    dohertyStep === 1
      ? tr(lang, "doherty_step_1")
      : dohertyStep === 2
      ? tr(lang, "doherty_step_2")
      : tr(lang, "doherty_step_3");

  return (
    <div id="view-chat" className="chat-workspace">
      <main className="chat-col">
        <header className={`chat-header ${contextFlash ? "context-flash" : ""}`}>
          <div className="chat-header-title">
            <button
              type="button"
              className="icon-btn mobile-menu-btn"
              onClick={onOpenMobileMenu}
              aria-label={tr(lang, "open_menu")}
            >
              <Menu size={17} />
            </button>
            {leftCollapsed && (
              <button
                type="button"
                className="icon-btn desktop-only-btn"
                onClick={onExpandLeft}
                aria-label={tr(lang, "open_menu")}
              >
                <PanelLeft size={17} />
              </button>
            )}
            <HeaderBrandLogo showOnDesktop={leftCollapsed} />
            <span className="dot-teal" />
            <span className="chat-header-name">{`Kora V3 · ${settings?.tenant_name || activeSlug}`}</span>
          </div>
          <div className="chat-header-right">
            <span className="mode-badge">{tr(lang, "readonly_sql_badge")}</span>
            <button
              type="button"
              id="toggle-right-btn"
              className={`header-toggle-btn ${hasUnreadDeliverables ? "has-unread" : ""}`}
              onClick={onToggleRight}
            >
              <PanelRight size={14} />
              <span>{tr(lang, "deliverables_btn")}</span>
              {hasUnreadDeliverables && (
                <span className="badge-dot" title={tr(lang, "new_pack_badge")} aria-label={tr(lang, "new_pack_badge")} />
              )}
            </button>
          </div>
        </header>

        <div id="chat-messages" className="chat-messages" ref={chatScrollRef}>
          {loadingThread ? (
            <div className="doherty-thinking mask-reveal">
              <div className="doherty-head thread-loading-row">
                <KoraLogoDraw size={20} className="is-loop" />
                <span>{tr(lang, "loading_thread")}</span>
              </div>
              <div className="doherty-bars">
                <div className="doherty-bar mid" />
                <div className="doherty-bar short" />
              </div>
            </div>
          ) : !hasConversation && !isSending ? (
            <div className="welcome-box">
              <h2>{tr(lang, "welcome_title")}</h2>
              <p>{tr(lang, "welcome_desc")}</p>
              <button
                type="button"
                className="btn-primary"
                onClick={() => void onSendMessage(tr(lang, "prompt_chip_campaign"), { isCampaignHint: true })}
              >
                {tr(lang, "welcome_cta")}
              </button>
            </div>
          ) : (
            messages.map((msg, idx) => (
              <div key={msg.id || idx} className={`msg-row ${msg.role}`}>
                {msg.role === "user" ? (
                  <div className="user-bubble">{msg.content}</div>
                ) : (
                  <div className="ai-block mask-reveal">
                    <div className="ai-author">
                      <span className="ai-k-badge">K</span>
                      <span>Kora V3</span>
                    </div>
                    <FormattedMarkdown text={msg.content} />

                    {msg.metrics && msg.metrics.length > 0 && (
                      <div className="metrics-row">
                        {msg.metrics.map((m, mi) => (
                          <div key={mi} className="metric-card">
                            <div className="m-label">{m.label}</div>
                            <div className="m-val">{m.value}</div>
                            {m.sub && <div className="m-sub">{m.sub}</div>}
                          </div>
                        ))}
                      </div>
                    )}

                    {msg.rows && msg.rows.length > 0 && typeof msg.rows[0] === "object" && (() => {
                      const cols = Object.keys(msg.rows[0]);
                      const isNumericCol = (col: string) =>
                        msg.rows!.slice(0, 10).every((row) => {
                          const v = row[col];
                          if (v === null || v === undefined || v === "") return true;
                          return typeof v === "number" || /^-?\d+(?:[.,]\d+)?%?$/.test(String(v).trim());
                        });
                      const numericSet = new Set(cols.filter(isNumericCol));
                      return (
                        <div className="data-table-wrap">
                          <table className="data-table">
                            <thead>
                              <tr>
                                {cols.map((c) => (
                                  <th key={c} className={numericSet.has(c) ? "num-col" : undefined}>
                                    {c.replace(/_/g, " ")}
                                  </th>
                                ))}
                              </tr>
                            </thead>
                            <tbody>
                              {msg.rows.slice(0, 10).map((r, ri) => (
                                <tr key={ri}>
                                  {cols.map((c) => {
                                    const val = r[c];
                                    return (
                                      <td key={c} className={numericSet.has(c) ? "num-col" : undefined}>
                                        {val === null || val === undefined ? "—" : String(val)}
                                      </td>
                                    );
                                  })}
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      );
                    })()}

                    {msg.steps && msg.steps.length > 0 && (
                      <div className="checklist-card">
                        {msg.steps.map((s, si) => (
                          <div key={si} className="check-line">
                            <span className="ck">✓</span>
                            <span>{s.label}</span>
                            {s.meta && <span className="meta">{s.meta}</span>}
                          </div>
                        ))}
                      </div>
                    )}

                    {msg.sql_executed && (
                      <details className="sql-details">
                        <summary>{tr(lang, "view_sql")}</summary>
                        <pre>{msg.sql_executed}</pre>
                      </details>
                    )}
                  </div>
                )}
              </div>
            ))
          )}

          {(isGeneratingCampaign || finishingCampaign) && (
            <CampaignProgressBar
              active={Boolean(isGeneratingCampaign)}
              finishing={Boolean(finishingCampaign)}
              title={tr(lang, "prog_title")}
              stages={[
                tr(lang, "prog_stage_1"),
                tr(lang, "prog_stage_2"),
                tr(lang, "prog_stage_3"),
                tr(lang, "prog_stage_4"),
              ]}
              doneLabel={tr(lang, "prog_done")}
            />
          )}

          {isSending && !isGeneratingCampaign && !finishingCampaign && (
            <div className="doherty-thinking mask-reveal">
              <div className="doherty-head">
                <span className="doherty-spinner" />
                <span>{dohertyLabel}</span>
              </div>
              <div className="doherty-bars">
                <div className="doherty-bar mid" />
                <div className="doherty-bar short" />
              </div>
            </div>
          )}
        </div>

        <div className="composer-zone">
          {/* Suggestions toujours visibles pour guider l'utilisateur même en cours de discussion */}
          <div className="quick-chips">
            <button
              type="button"
              className="q-chip"
              onClick={() => void onSendMessage(tr(lang, "prompt_chip_campaign"), { isCampaignHint: true })}
            >
              {tr(lang, "chip_campaign")}
            </button>
            <button
              type="button"
              className="q-chip"
              onClick={() => void onSendMessage(tr(lang, "prompt_chip_live"))}
            >
              {tr(lang, "chip_live")}
            </button>
            <button
              type="button"
              className="q-chip"
              onClick={() => void onSendMessage(tr(lang, "prompt_chip_active"))}
            >
              {tr(lang, "chip_active")}
            </button>
            <button
              type="button"
              className="q-chip"
              onClick={() => void onSendMessage(tr(lang, "prompt_chip_sports"))}
            >
              {tr(lang, "chip_sports")}
            </button>
          </div>

          <form
            className="composer-bar"
            onSubmit={(ev) => {
              ev.preventDefault();
              void submitDraft();
            }}
          >
            <textarea
              ref={inputRef}
              id="chat-input"
              rows={1}
              value={draft}
              onChange={(e) => {
                setDraft(e.target.value);
                e.target.style.height = "auto";
                e.target.style.height = `${Math.min(e.target.scrollHeight, 160)}px`;
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  void submitDraft();
                }
              }}
              placeholder={tr(lang, "chat_placeholder")}
            />
            <button
              type="submit"
              id="chat-send-btn"
              className={`send-btn ${isSending ? "is-busy" : ""}`}
              disabled={isSending}
              aria-label="Envoyer"
            >
              {!isSending && <ArrowRight size={16} />}
            </button>
          </form>
        </div>
      </main>

      <section id="right-pane" className={`right-pane ${rightCollapsed ? "collapsed" : ""}`} ref={rightPaneRef}>
        <div className="right-pane-top">
          <div className="tabs-bar">
            <button
              type="button"
              className={`tab-btn ${rightTab === "poster" ? "active" : ""}`}
              data-tab="poster"
              onClick={() => setRightTab("poster")}
            >
              {tr(lang, "tab_poster")}
            </button>
            <button
              type="button"
              className={`tab-btn ${rightTab === "sms" ? "active" : ""}`}
              data-tab="sms"
              onClick={() => setRightTab("sms")}
            >
              {tr(lang, "tab_sms")}
            </button>
            <button
              type="button"
              className={`tab-btn ${rightTab === "files" ? "active" : ""}`}
              data-tab="files"
              onClick={() => setRightTab("files")}
            >
              {tr(lang, "tab_files")}
            </button>
            {threadCampaigns.length > 1 && (
              <button
                type="button"
                className={`tab-btn ${rightTab === "history" ? "active" : ""}`}
                data-tab="history"
                onClick={() => setRightTab("history")}
              >
                {`${tr(lang, "tab_history")} (${threadCampaigns.length})`}
              </button>
            )}
          </div>
          <button type="button" className="icon-btn" onClick={onCloseRight} aria-label="Réduire le panneau">
            <ChevronRight size={15} />
          </button>
        </div>

        {!deliverables ? (
          <div id="deliverables-empty" className="deliverables-empty">
            <div className="empty-icon">
              <ImageIcon size={24} />
            </div>
            <h3>{tr(lang, "empty_pack_title")}</h3>
            <p>{tr(lang, "empty_pack_desc")}</p>
            <button
              type="button"
              id="try-campaign-chat-btn"
              className={`${!hasConversation ? "btn-outline" : "btn-primary"} sm ${isSending ? "is-busy" : ""}`}
              disabled={isSending}
              onClick={() => void onSendMessage(tr(lang, "prompt_chip_campaign"), { isCampaignHint: true })}
            >
              <span>{tr(lang, "try_campaign_now")}</span>
            </button>
          </div>
        ) : (
          <div id="deliverables-content" className="deliverables-content">
            {rightTab === "poster" && (
              <div className="tab-panel" id="panel-poster">
                <div
                  ref={posterBoxRef}
                  id="poster-preview-box"
                  className="poster-preview-box mask-reveal"
                  onClick={openPoster}
                >
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img ref={posterImgRef} id="poster-img" src={posterSrc} alt="Affiche campagne" />
                  <span className="poster-zoom-badge">{tr(lang, "zoom_poster_hint")}</span>
                </div>
                <div className="poster-meta" id="poster-meta-title">
                  {deliverables.title || "—"}
                </div>
              </div>
            )}

            {rightTab === "sms" && (
              <div className="tab-panel mask-reveal" id="panel-sms">
                <div className="sms-editor-card">
                  <label htmlFor="sms-textarea">{tr(lang, "sms_editable_label")}</label>
                  <textarea
                    id="sms-textarea"
                    rows={7}
                    value={smsText}
                    onChange={(e) => setSmsText(e.target.value)}
                  />
                  <div className="sms-stats-row">
                    <span>{`${smsText.length} ${tr(lang, "chars_unit")}`}</span>
                    <div className="sms-btns">
                      <button
                        ref={smsCopyBtnRef}
                        type="button"
                        className="btn-outline sm"
                        onClick={handleCopySms}
                      >
                        <MorphIcon morphKey={copiedFlag}>
                          {copiedFlag ? <Check size={13} /> : <span />}
                        </MorphIcon>
                        <span>{copiedFlag ? tr(lang, "copied_short") : tr(lang, "copy")}</span>
                      </button>
                      <ActionButton
                        ref={smsSaveBtnRef}
                        type="button"
                        variant="primary"
                        size="sm"
                        status={savingSms ? "loading" : savedSmsDone ? "done" : "idle"}
                        doneLabel={tr(lang, "done_short")}
                        onClick={handleSaveSms}
                      >
                        {tr(lang, "save_sms")}
                      </ActionButton>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {rightTab === "files" && (
              <div className="tab-panel mask-reveal" id="panel-files">
                <div className="file-card">
                  <div>
                    <div className="file-title">{tr(lang, "excel_title")}</div>
                    <div className="file-sub">
                      {`${deliverables.exported_targets_count || 0} ${
                        lang === "en" ? "players (RG excluded)" : "joueurs (RG exclus)"
                      }`}
                    </div>
                  </div>
                  <a id="download-excel-link" className="btn-outline sm" href={deliverables.excel_url} download>
                    {tr(lang, "download")}
                  </a>
                </div>
                <div className="file-card">
                  <div>
                    <div className="file-title">{tr(lang, "poster_title")}</div>
                    <div className="file-sub">{tr(lang, "poster_sub")}</div>
                  </div>
                  <a id="download-poster-link" className="btn-outline sm" href={deliverables.poster_url} download>
                    {tr(lang, "download")}
                  </a>
                </div>
              </div>
            )}

            {rightTab === "history" && (
              <div className="tab-panel mask-reveal" id="panel-history">
                <p className="history-hint">{tr(lang, "history_select_hint")}</p>
                <div className="history-camp-list">
                  {threadCampaigns.map((camp) => {
                    const isCurrent = camp.campaign_id === deliverables?.campaign_id;
                    return (
                      <button
                        key={camp.campaign_id}
                        type="button"
                        className={`history-camp-item ${isCurrent ? "active" : ""}`}
                        onClick={() => {
                          onSelectDeliverable?.(camp);
                          setRightTab("poster");
                        }}
                      >
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img
                          src={camp.poster_url}
                          alt={camp.title}
                          className="history-camp-thumb"
                          loading="lazy"
                        />
                        <div className="history-camp-meta">
                          <strong>{camp.title}</strong>
                          <span>
                            {`${camp.exported_targets_count || 0} ${tr(lang, "targets_unit")}`}
                          </span>
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            {rightTab !== "sms" && rightTab !== "history" && (
              <div className="sms-mini-card">
                <div className="sms-mini-head">
                  <span>{tr(lang, "sms_editable_label")}</span>
                  <button type="button" className="icon-btn" onClick={() => setRightTab("sms")} title="Modifier">
                    <Pencil size={13} />
                  </button>
                </div>
                <div className="sms-mini-text">{smsText || "—"}</div>
              </div>
            )}

            <div className="deliverables-actions">
              <a id="pack-zip-link" className="btn-outline" href={deliverables.pack_zip_url} download>
                <Download size={14} />
                <span>{tr(lang, "download_pack")}</span>
              </a>
              <ActionButton
                ref={mailBtnRef}
                type="button"
                id="send-pack-email-btn"
                variant="primary"
                status={sendingMail ? "loading" : sentMailDone ? "done" : "idle"}
                doneLabel={tr(lang, "done_short")}
                icon={<Mail size={14} />}
                onClick={handleSendEmail}
              >
                {tr(lang, "receive_by_email")}
              </ActionButton>
            </div>
          </div>
        )}
      </section>

      <PosterFlipLightbox
        open={lightboxOpen}
        src={posterSrc}
        originRect={lightboxOrigin}
        onClose={() => setLightboxOpen(false)}
      />
    </div>
  );
}
