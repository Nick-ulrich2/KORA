"use client";

import React, { useState } from "react";
import {
  ChevronDown,
  Layers,
  LogOut,
  MessageSquare,
  Moon,
  PanelLeft,
  Plus,
  Settings,
  Sun,
  Users,
} from "lucide-react";
import { tr } from "@/lib/i18n";
import type { ChatThread, Lang, SettingsPayload, Theme, UserOut, ViewName } from "@/lib/types";
import { MorphIcon, useElasticOverscroll } from "@/lib/ux";

export function Sidebar({
  lang,
  theme,
  user,
  settings,
  activeSlug,
  activeView,
  unreadNotifications,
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
  onToggleLang: () => void;
  onToggleTheme: () => void;
  onLogout: () => void;
}) {
  const threadsRef = useElasticOverscroll<HTMLDivElement>();
  const [chatSubOpen, setChatSubOpen] = useState(true);
  const allowedTenants = settings?.allowed_tenants || [
    { slug: activeSlug, name: activeSlug },
  ];

  return (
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
          type="button"
          id="nav-campaigns-btn"
          className={`nav-btn ${activeView === "campaigns" ? "active" : ""}`}
          onClick={() => onSwitchView("campaigns")}
        >
          <Layers size={15} />
          <span>{tr(lang, "nav_campaigns")}</span>
          {Boolean(unreadNotifications && unreadNotifications > 0) && (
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

      <div className="sb-bottom">
        <button
          type="button"
          id="nav-settings-btn"
          className={`nav-btn ${activeView === "settings" ? "active" : ""}`}
          onClick={() => onSwitchView("settings")}
        >
          <Settings size={15} />
          <span>{tr(lang, "nav_settings")}</span>
        </button>
        {user.role === "group_admin" && (
          <button
            type="button"
            id="nav-users-btn"
            className={`nav-btn ${activeView === "users" ? "active" : ""}`}
            onClick={() => onSwitchView("users")}
          >
            <Users size={15} />
            <span>{tr(lang, "nav_users")}</span>
          </button>
        )}

        <div className="sb-utils">
          <button type="button" id="app-lang-btn" className="util-pill" onClick={onToggleLang}>
            <span className={lang === "fr" ? "lang-active" : "lang-inactive"}>FR</span>
            <span className="sep">|</span>
            <span className={lang === "en" ? "lang-active" : "lang-inactive"}>EN</span>
          </button>
          <button type="button" id="app-theme-btn" className="util-pill" onClick={onToggleTheme}>
            <MorphIcon morphKey={theme}>
              {theme === "dark" ? <Sun size={14} /> : <Moon size={14} />}
            </MorphIcon>
            <span>{theme === "dark" ? tr(lang, "theme_short_light") : tr(lang, "theme_short_dark")}</span>
          </button>
        </div>

        <button type="button" id="logout-btn" className="logout-btn" onClick={onLogout}>
          <LogOut size={14} />
          <span>{tr(lang, "logout")}</span>
        </button>
      </div>
    </aside>
  );
}
