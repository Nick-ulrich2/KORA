"use client";

import React, { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  AlertCircle,
  Bell,
  CalendarClock,
  CheckCircle2,
  ChevronDown,
  Clock,
  Globe,
  HelpCircle,
  Layers,
  LogOut,
  MessageSquare,
  MessageSquareText,
  Moon,
  PanelLeft,
  Plus,
  Settings,
  SlidersHorizontal,
  Sparkles,
  Sun,
  Users,
  XCircle,
} from "lucide-react";
import { tr } from "@/lib/i18n";
import type {
  CampaignPageSection,
  ChatThread,
  Lang,
  SettingsPayload,
  Theme,
  UserOut,
  ViewName,
} from "@/lib/types";
import { MorphIcon, useElasticOverscroll } from "@/lib/ux";

export interface SidebarCampaignCounts {
  proposed: number;
  launched: number;
  not_launched: number;
  justified: number;
  unjustified: number;
}

export function Sidebar({
  lang,
  theme,
  user,
  settings,
  activeSlug,
  activeView,
  unreadNotifications = 0,
  notifPulse = false,
  campaignCounts,
  activeCampaignSection = "proposed",
  switchingTenant,
  threads,
  activeThreadId,
  collapsed,
  mobileOpen,
  onCollapse,
  onSelectTenant,
  onNewChat,
  onOpenThread,
  onDeleteThread,
  onSwitchView,
  onOpenCampaignSection,
  onOpenNotifications,
  onReplayTour,
  onToggleLang,
  onToggleTheme,
  onLogout,
}: {
  lang: Lang;
  theme: Theme;
  user: UserOut;
  settings: SettingsPayload | null;
  activeSlug: string;
  activeView: ViewName;
  unreadNotifications?: number;
  notifPulse?: boolean;
  campaignCounts?: SidebarCampaignCounts;
  activeCampaignSection?: CampaignPageSection;
  switchingTenant?: boolean;
  threads: ChatThread[];
  activeThreadId: string | null;
  collapsed: boolean;
  mobileOpen?: boolean;
  onCollapse: () => void;
  onSelectTenant: (slug: string) => void;
  onNewChat: () => void;
  onOpenThread: (id: string) => void;
  onDeleteThread: (id: string) => void;
  onSwitchView: (v: ViewName) => void;
  onOpenCampaignSection: (section: CampaignPageSection) => void;
  onOpenNotifications: () => void;
  onReplayTour: () => void;
  onToggleLang: () => void;
  onToggleTheme: () => void;
  onLogout: () => void;
}) {
  const threadsRef = useElasticOverscroll<HTMLDivElement>();
  const campaignsBtnRef = useRef<HTMLButtonElement | null>(null);
  const [chatSubOpen, setChatSubOpen] = useState(true);
  const [menuOpen, setMenuOpen] = useState(false);
  const [campaignsMenuOpen, setCampaignsMenuOpen] = useState(false);
  const [campaignsMenuTop, setCampaignsMenuTop] = useState(140);
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMounted(true);
  }, []);

  useEffect(() => {
    if (!menuOpen && !campaignsMenuOpen) return;
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        setMenuOpen(false);
        setCampaignsMenuOpen(false);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [menuOpen, campaignsMenuOpen]);

  const allowedTenants = settings?.allowed_tenants || [
    { slug: activeSlug, name: activeSlug },
  ];

  const counts = campaignCounts || {
    proposed: 0,
    launched: 0,
    not_launched: 0,
    justified: 0,
    unjustified: 0,
  };

  const displayName = (user.full_name || user.email || "K").trim();
  const initial = displayName.charAt(0).toUpperCase() || "K";
  const shortRole =
    user.role === "group_admin"
      ? tr(lang, "menu_role_admin")
      : user.role === "crm_operator"
      ? tr(lang, "menu_role_operator")
      : tr(lang, "menu_role_manager");

  const handleNavigate = (v: ViewName) => {
    setMenuOpen(false);
    setCampaignsMenuOpen(false);
    onSwitchView(v);
  };

  const toggleCampaignsMenu = () => {
    setMenuOpen(false);
    if (!campaignsMenuOpen && campaignsBtnRef.current) {
      const rect = campaignsBtnRef.current.getBoundingClientRect();
      const maxTop = Math.max(16, window.innerHeight - 410);
      setCampaignsMenuTop(Math.min(Math.max(16, Math.round(rect.top)), maxTop));
    }
    setCampaignsMenuOpen((v) => !v);
  };

  const settingsMenuOverlay =
    menuOpen && mounted
      ? createPortal(
          <div className="sb-menu-overlay" onClick={() => setMenuOpen(false)}>
            <div
              className="sb-settings-menu"
              role="menu"
              aria-label={tr(lang, "nav_settings")}
              onClick={(e) => e.stopPropagation()}
            >
              <div className="sb-sheet-handle" aria-hidden="true" />

              <div className="sb-menu-section-label">{tr(lang, "menu_group_space")}</div>
              <button
                type="button"
                id="nav-settings-btn"
                role="menuitem"
                className={`sb-menu-item ${activeView === "settings" ? "is-active" : ""}`}
                onClick={() => handleNavigate("settings")}
              >
                <SlidersHorizontal size={17} />
                <span>{tr(lang, "menu_platform_settings")}</span>
              </button>
              <button
                type="button"
                id="nav-notifications-btn"
                role="menuitem"
                className="sb-menu-item"
                onClick={() => {
                  setMenuOpen(false);
                  onOpenNotifications();
                }}
              >
                <Bell size={17} className={notifPulse ? "bell-ring-anim" : undefined} />
                <span>{tr(lang, "menu_notifications")}</span>
                {unreadNotifications > 0 && (
                  <span className="sb-menu-badge">{unreadNotifications}</span>
                )}
              </button>
              <button
                type="button"
                id="nav-replay-tour-btn"
                role="menuitem"
                className="sb-menu-item"
                onClick={() => {
                  setMenuOpen(false);
                  onReplayTour();
                }}
              >
                <HelpCircle size={17} />
                <span>{tr(lang, "menu_replay_tour")}</span>
              </button>
              {user.role === "group_admin" && (
                <button
                  type="button"
                  id="nav-users-btn"
                  role="menuitem"
                  className={`sb-menu-item ${activeView === "users" ? "is-active" : ""}`}
                  onClick={() => handleNavigate("users")}
                >
                  <Users size={17} />
                  <span>{tr(lang, "nav_users")}</span>
                </button>
              )}

              <div className="sb-menu-divider" />

              <div className="sb-menu-section-label">{tr(lang, "menu_group_prefs")}</div>
              <button
                type="button"
                id="app-theme-btn"
                role="menuitem"
                className="sb-menu-item"
                onClick={onToggleTheme}
              >
                <MorphIcon morphKey={theme}>
                  {theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
                </MorphIcon>
                <span>{tr(lang, "menu_theme")}</span>
                <span className="sb-menu-value">
                  {theme === "dark" ? tr(lang, "theme_short_dark") : tr(lang, "theme_short_light")}
                </span>
              </button>
              <button
                type="button"
                id="app-lang-btn"
                role="menuitem"
                className="sb-menu-item"
                onClick={onToggleLang}
              >
                <Globe size={17} />
                <span>{tr(lang, "menu_language")}</span>
                <span className="sb-menu-value">{lang.toUpperCase()}</span>
              </button>

              <div className="sb-menu-divider" />

              <div className="sb-menu-section-label">{tr(lang, "menu_group_account")}</div>
              <button
                type="button"
                id="logout-btn"
                role="menuitem"
                className="sb-menu-item is-danger"
                onClick={() => {
                  setMenuOpen(false);
                  onLogout();
                }}
              >
                <LogOut size={17} />
                <span>{tr(lang, "logout")}</span>
              </button>
            </div>
          </div>,
          document.body
        )
      : null;

  const campaignsMenuOverlay =
    campaignsMenuOpen && mounted
      ? createPortal(
          <div className="sb-menu-overlay" onClick={() => setCampaignsMenuOpen(false)}>
            <div
              className="sb-settings-menu sb-campaigns-menu"
              style={{ top: `${campaignsMenuTop}px`, bottom: "auto" }}
              role="menu"
              aria-label={tr(lang, "nav_campaigns")}
              onClick={(e) => e.stopPropagation()}
            >
              <div className="sb-sheet-handle" aria-hidden="true" />

              <div className="sb-menu-section-label">{tr(lang, "camp_menu_actions")}</div>
              <button
                type="button"
                role="menuitem"
                className={`sb-menu-item ${
                  activeView === "campaigns" && activeCampaignSection === "prepare" ? "is-active" : ""
                }`}
                onClick={() => {
                  setCampaignsMenuOpen(false);
                  onOpenCampaignSection("prepare");
                }}
              >
                <Sparkles size={17} />
                <span>{tr(lang, "camp_menu_prepare_now")}</span>
              </button>
              <button
                type="button"
                role="menuitem"
                className={`sb-menu-item ${
                  activeView === "campaigns" && activeCampaignSection === "goals" ? "is-active" : ""
                }`}
                onClick={() => {
                  setCampaignsMenuOpen(false);
                  onOpenCampaignSection("goals");
                }}
              >
                <CalendarClock size={17} />
                <span>{tr(lang, "camp_menu_set_goals")}</span>
              </button>

              <div className="sb-menu-divider" />

              <div className="sb-menu-section-label">{tr(lang, "camp_menu_status")}</div>
              <button
                type="button"
                role="menuitem"
                className={`sb-menu-item ${
                  activeView === "campaigns" && activeCampaignSection === "proposed" ? "is-active" : ""
                }`}
                onClick={() => {
                  setCampaignsMenuOpen(false);
                  onOpenCampaignSection("proposed");
                }}
              >
                <Clock size={17} />
                <span>{tr(lang, "camp_menu_proposed")}</span>
                <span className="sb-menu-value">{counts.proposed}</span>
              </button>
              <button
                type="button"
                role="menuitem"
                className={`sb-menu-item ${
                  activeView === "campaigns" && activeCampaignSection === "launched" ? "is-active" : ""
                }`}
                onClick={() => {
                  setCampaignsMenuOpen(false);
                  onOpenCampaignSection("launched");
                }}
              >
                <CheckCircle2 size={17} />
                <span>{tr(lang, "camp_menu_launched")}</span>
                <span className="sb-menu-value">{counts.launched}</span>
              </button>
              <button
                type="button"
                role="menuitem"
                className={`sb-menu-item ${
                  activeView === "campaigns" && activeCampaignSection === "not_launched" ? "is-active" : ""
                }`}
                onClick={() => {
                  setCampaignsMenuOpen(false);
                  onOpenCampaignSection("not_launched");
                }}
              >
                <XCircle size={17} />
                <span>{tr(lang, "camp_menu_not_launched")}</span>
                <span className="sb-menu-value">{counts.not_launched}</span>
              </button>

              <div className="sb-menu-sublist">
                <button
                  type="button"
                  role="menuitem"
                  className={`sb-menu-item sb-menu-subitem ${
                    activeView === "campaigns" && activeCampaignSection === "not_launched_justified"
                      ? "is-active"
                      : ""
                  }`}
                  onClick={() => {
                    setCampaignsMenuOpen(false);
                    onOpenCampaignSection("not_launched_justified");
                  }}
                >
                  <MessageSquareText size={15} />
                  <span>{tr(lang, "camp_menu_justified")}</span>
                  <span className="sb-menu-value">{counts.justified}</span>
                </button>
                <button
                  type="button"
                  role="menuitem"
                  className={`sb-menu-item sb-menu-subitem ${
                    activeView === "campaigns" && activeCampaignSection === "not_launched_unjustified"
                      ? "is-active"
                      : ""
                  }`}
                  onClick={() => {
                    setCampaignsMenuOpen(false);
                    onOpenCampaignSection("not_launched_unjustified");
                  }}
                >
                  <AlertCircle size={15} />
                  <span>{tr(lang, "camp_menu_unjustified")}</span>
                  <span className="sb-menu-value">{counts.unjustified}</span>
                </button>
              </div>
            </div>
          </div>,
          document.body
        )
      : null;

  return (
    <>
      <aside id="sidebar" className={`sidebar ${collapsed ? "collapsed" : ""} ${mobileOpen ? "mobile-open" : ""}`}>
        <div className="sb-top">
          <div className="sb-brand-row">
            <div className="kora-logo-wrap sm">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img className="kora-logo-img logo-for-light" src="/kora_logo_light_bg.png" alt="Kora" />
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img className="kora-logo-img logo-for-dark" src="/kora_logo_dark_bg.png" alt="Kora" />
            </div>
            <button
              type="button"
              className="icon-btn sb-collapse-btn"
              onClick={onCollapse}
              title="Réduire le menu"
              aria-label="Réduire le menu"
            >
              <PanelLeft size={15} />
            </button>
          </div>

          <div className="tenant-box">
            <label htmlFor="tenant-select" className="tenant-field-label">
              {tr(lang, "active_platform_label")}
            </label>
            <div className="tenant-current">
              {switchingTenant ? (
                <span className="doherty-spinner" style={{ width: 11, height: 11 }} />
              ) : (
                <span
                  className="dot-teal"
                  style={{ background: settings?.brand_kit.secondary_color || "var(--crimson)" }}
                />
              )}
              <select
                id="tenant-select"
                value={activeSlug}
                disabled={allowedTenants.length <= 1 || Boolean(switchingTenant)}
                onChange={(e) => onSelectTenant(e.target.value)}
                aria-label="Plateforme active"
              >
                {allowedTenants.map((tn) => (
                  <option key={tn.slug} value={tn.slug}>
                    {tn.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="tenant-sub">
              {switchingTenant
                ? tr(lang, "switching_platform")
                : allowedTenants.length > 1
                ? `${allowedTenants.length} ${lang === "en" ? "platforms" : "plateformes"}`
                : settings?.brand_kit.domain || "—"}
            </div>
          </div>
        </div>

        <nav className="sb-main-nav" aria-label="Navigation principale" ref={threadsRef}>
          <button
            ref={campaignsBtnRef}
            type="button"
            id="nav-campaigns-btn"
            className={`nav-btn ${activeView === "campaigns" || campaignsMenuOpen ? "active" : ""}`}
            aria-haspopup="menu"
            aria-expanded={campaignsMenuOpen}
            onClick={toggleCampaignsMenu}
          >
            <Layers size={15} />
            <span>{tr(lang, "nav_campaigns")}</span>
            {unreadNotifications > 0 && (
              <span className="nav-notif-pill">{unreadNotifications}</span>
            )}
          </button>

          <div className="sb-chat-group">
            <div className="sb-chat-head">
              <button
                type="button"
                id="nav-chat-btn"
                className={`nav-btn ${activeView === "chat" ? "active" : ""}`}
                onClick={() => {
                  onSwitchView("chat");
                  setChatSubOpen(true);
                }}
              >
                <MessageSquare size={15} />
                <span>{tr(lang, "nav_chat")}</span>
              </button>
              <button
                type="button"
                className={`icon-btn sb-sub-toggle ${chatSubOpen ? "open" : ""}`}
                aria-label={chatSubOpen ? "Masquer les discussions" : "Afficher les discussions"}
                onClick={() => setChatSubOpen((v) => !v)}
              >
                <ChevronDown size={14} />
              </button>
            </div>

            {chatSubOpen && (
              <div className="sb-chat-sub">
                <button
                  type="button"
                  id="new-chat-btn"
                  className="new-chat-sub-btn"
                  onClick={onNewChat}
                >
                  <Plus size={13} />
                  <span>{tr(lang, "new_chat")}</span>
                </button>

                <div className="sb-section-label sb-sub-label">{tr(lang, "recent_threads")}</div>
                <div className="threads-list">
                  {threads.length === 0 ? (
                    <div style={{ padding: "6px 8px", fontSize: 11.5, color: "var(--subtle)" }}>
                      {tr(lang, "no_threads")}
                    </div>
                  ) : (
                    threads.map((th) => (
                      <div
                        key={th.id}
                        className={`thread-item ${activeView === "chat" && th.id === activeThreadId ? "active" : ""}`}
                        onClick={() => onOpenThread(th.id)}
                      >
                        <span className="thread-title">{th.title}</span>
                        <button
                          type="button"
                          className="thread-del"
                          aria-label="Supprimer"
                          onClick={(ev) => {
                            ev.stopPropagation();
                            onDeleteThread(th.id);
                          }}
                        >
                          ×
                        </button>
                      </div>
                    ))
                  )}
                </div>
              </div>
            )}
          </div>
        </nav>

        <div className="sb-bottom sb-bottom-compact">
          <button
            type="button"
            id="nav-settings-menu-btn"
            className={`sb-user-bar ${menuOpen ? "is-open" : ""}`}
            aria-haspopup="menu"
            aria-expanded={menuOpen}
            onClick={() => {
              setCampaignsMenuOpen(false);
              setMenuOpen((v) => !v);
            }}
          >
            <span className="sb-user-avatar" aria-hidden="true">
              {initial}
            </span>
            <span className="sb-user-meta">
              <strong className="sb-user-name">{displayName}</strong>
              <span className="sb-user-role">{shortRole}</span>
            </span>
            <span className="sb-gear-icon" aria-hidden="true">
              <Settings size={17} className={notifPulse ? "bell-ring-anim" : undefined} />
              {unreadNotifications > 0 && <span className="notif-radar-dot" aria-hidden="true" />}
            </span>
          </button>
        </div>
      </aside>
      {campaignsMenuOverlay}
      {settingsMenuOverlay}
    </>
  );
}
