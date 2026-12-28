"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CampaignPlanWizard } from "@/components/CampaignPlanWizard";
import { CampaignsView } from "@/components/CampaignsView";
import { ChatWorkspace } from "@/components/ChatWorkspace";
import { LoginView } from "@/components/LoginView";
import { SettingsView } from "@/components/SettingsView";
import { Sidebar } from "@/components/Sidebar";
import { UsersView } from "@/components/UsersView";
import { apiFetch } from "@/lib/api";
import { tr } from "@/lib/i18n";
import type {
  ChatMessage,
  ChatThread,
  Deliverables,
  Lang,
  PlanSummaryPayload,
  SettingsPayload,
  Theme,
  ToastItem,
  UserOut,
  ViewName,
} from "@/lib/types";

export default function HomePage() {
  const [booting, setBooting] = useState(true);
  const [lang, setLang] = useState<Lang>("fr");
  const [theme, setTheme] = useState<Theme>("dark");
  const [user, setUser] = useState<UserOut | null>(null);
  const [activeSlug, setActiveSlug] = useState("");
  const [activeView, setActiveView] = useState<ViewName>("chat");
  const [settings, setSettings] = useState<SettingsPayload | null>(null);
  const [planSummary, setPlanSummary] = useState<PlanSummaryPayload | null>(null);
  const [wizardOpen, setWizardOpen] = useState(false);
  const [threads, setThreads] = useState<ChatThread[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [deliverables, setDeliverables] = useState<Deliverables | null>(null);
  const [isSending, setIsSending] = useState(false);
  const [leftCollapsed, setLeftCollapsed] = useState(false);
  const [rightCollapsed, setRightCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [hasUnreadDeliverables, setHasUnreadDeliverables] = useState(false);
  const [contextFlash, setContextFlash] = useState(false);
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const showToast = useCallback((message: string, isError = false) => {
    const id = Date.now() + Math.floor(Math.random() * 1000);
    setToasts((prev) => [...prev, { id, message, isError }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 3400);
  }, []);

  const handleUnauthorized = useCallback(() => {
    setUser(null);
    setActiveSlug("");
    setSettings(null);
  }, []);

  useEffect(() => {
    const savedLang = (localStorage.getItem("kora_lang") as Lang | null) || "fr";
    const savedTheme = (localStorage.getItem("kora_theme") as Theme | null) || "dark";
    setLang(savedLang === "en" ? "en" : "fr");
    setTheme(savedTheme === "light" ? "light" : "dark");
    setLeftCollapsed(localStorage.getItem("kora_left_collapsed") === "1");
    if (window.innerWidth <= 860) {
      setRightCollapsed(true);
    } else {
      setRightCollapsed(localStorage.getItem("kora_right_collapsed") === "1");
    }
  }, []);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("kora_theme", theme);
  }, [theme]);

  useEffect(() => {
    document.documentElement.lang = lang;
    localStorage.setItem("kora_lang", lang);
  }, [lang]);

  const loadSettings = useCallback(
    async (slug: string) => {
      if (!slug) return;
      const data = await apiFetch<SettingsPayload>(
        `/api/v1/workspace/${slug}/settings`,
        {},
        handleUnauthorized
      );
      setSettings(data);
    },
    [handleUnauthorized]
  );

  const loadThreads = useCallback(
    async (slug: string) => {
      if (!slug) return;
      const data = await apiFetch<{ threads: ChatThread[] }>(
        `/api/v1/workspace/${slug}/chat/threads`,
        {},
        handleUnauthorized
      );
      setThreads(data.threads || []);
    },
    [handleUnauthorized]
  );

  const loadPlanSummary = useCallback(
    async (slug: string) => {
      if (!slug) return;
      try {
        const data = await apiFetch<PlanSummaryPayload>(
          `/api/v1/workspace/${slug}/plan`,
          {},
          handleUnauthorized
        );
        setPlanSummary(data);
      } catch {
        setPlanSummary(null);
      }
    },
    [handleUnauthorized]
  );

  const bootstrapWorkspace = useCallback(
    async (slug: string) => {
      setActiveSlug(slug);
      setActiveThreadId(null);
      setMessages([]);
      setDeliverables(null);
      await Promise.all([loadSettings(slug), loadThreads(slug), loadPlanSummary(slug)]);
    },
    [loadSettings, loadThreads, loadPlanSummary]
  );

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const me = await apiFetch<UserOut>("/api/v1/auth/me");
        if (!active) return;
        setUser(me);
        await bootstrapWorkspace(me.tenant_slug);
      } catch {
        if (active) setUser(null);
      } finally {
        if (active) setBooting(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [bootstrapWorkspace]);

  const handleOpenThread = async (threadId: string) => {
    if (!activeSlug) return;
    setActiveView("chat");
    setActiveThreadId(threadId);
    try {
      const detail = await apiFetch<{
        messages: ChatMessage[];
        latest_deliverables: Deliverables | null;
      }>(`/api/v1/workspace/${activeSlug}/chat/threads/${threadId}`, {}, handleUnauthorized);
      setMessages(detail.messages || []);
      setDeliverables(detail.latest_deliverables || null);
      if (detail.latest_deliverables) {
        setRightCollapsed(false);
      }
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Erreur", true);
    }
  };

  const handleDeleteThread = async (threadId: string) => {
    if (!activeSlug) return;
    try {
      await apiFetch(
        `/api/v1/workspace/${activeSlug}/chat/threads/${threadId}`,
        { method: "DELETE" },
        handleUnauthorized
      );
      if (activeThreadId === threadId) {
        setActiveThreadId(null);
        setMessages([]);
        setDeliverables(null);
      }
      await loadThreads(activeSlug);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Erreur", true);
    }
  };

  const handleSendMessage = async (text: string) => {
    if (!activeSlug || isSending) return;
    setIsSending(true);
    setMessages((prev) => [...prev, { role: "user", content: text }]);
    try {
      const resp = await apiFetch<{
        thread_id: string;
        message: ChatMessage;
        deliverables: Deliverables | null;
      }>(
        `/api/v1/workspace/${activeSlug}/chat/message`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            message: text,
            thread_id: activeThreadId,
            language: lang,
          }),
        },
        handleUnauthorized
      );
      setActiveThreadId(resp.thread_id);
      setMessages((prev) => [...prev, resp.message]);
      if (resp.deliverables) {
        setDeliverables(resp.deliverables);
        if (window.innerWidth <= 860) {
          setHasUnreadDeliverables(true);
        } else {
          setRightCollapsed(false);
          setHasUnreadDeliverables(false);
          localStorage.setItem("kora_right_collapsed", "0");
        }
      }
      await loadThreads(activeSlug);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Erreur", true);
    } finally {
      setIsSending(false);
    }
  };

  const handleLogout = async () => {
    try {
      await apiFetch("/api/v1/auth/logout", { method: "POST" });
    } catch {
      // Ignore
    }
    setUser(null);
    setActiveSlug("");
    setActiveView("chat");
    setSettings(null);
    setThreads([]);
    setMessages([]);
    setDeliverables(null);
  };

  const setLeft = (val: boolean) => {
    setLeftCollapsed(val);
    localStorage.setItem("kora_left_collapsed", val ? "1" : "0");
  };
  const setRight = (val: boolean) => {
    setRightCollapsed(val);
    if (!val) setHasUnreadDeliverables(false);
    localStorage.setItem("kora_right_collapsed", val ? "1" : "0");
  };

  const handleSelectTenant = async (slug: string) => {
    if (slug === activeSlug) return;
    setMobileMenuOpen(false);
    const targetName =
      settings?.allowed_tenants?.find((tn) => tn.slug === slug)?.name || slug;
    await bootstrapWorkspace(slug);
    setHasUnreadDeliverables(false);
    setContextFlash(true);
    window.setTimeout(() => setContextFlash(false), 900);
    showToast(`${tr(lang, "platform_switched")} ${targetName}`);
  };

  if (booting) {
    return (
      <div className="flex h-screen items-center justify-center bg-[var(--bg)]">
        <div className="doherty-spinner h-6 w-6" />
      </div>
    );
  }

  return (
    <>
      {!user ? (
        <LoginView
          lang={lang}
          theme={theme}
          onToggleLang={() => setLang((l) => (l === "fr" ? "en" : "fr"))}
          onToggleTheme={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
          onAuthenticated={async (authenticatedUser) => {
            setUser(authenticatedUser);
            setActiveView("chat");
            await bootstrapWorkspace(authenticatedUser.tenant_slug);
          }}
        />
      ) : (
        <div id="view-app" className="app-shell">
          {mobileMenuOpen && (
            <div
              className="mobile-backdrop"
              aria-hidden="true"
              onClick={() => setMobileMenuOpen(false)}
            />
          )}
          <Sidebar
            lang={lang}
            theme={theme}
            user={user}
            settings={settings}
            activeSlug={activeSlug}
            activeView={activeView}
            unreadNotifications={planSummary?.unread_notifications_count || 0}
            threads={threads}
            activeThreadId={activeThreadId}
            collapsed={leftCollapsed}
            mobileOpen={mobileMenuOpen}
            onCollapse={() => {
              if (window.innerWidth <= 860) {
                setMobileMenuOpen(false);
              } else {
                setLeft(true);
              }
            }}
            onSelectTenant={(slug) => void handleSelectTenant(slug)}
            onNewChat={() => {
              setActiveView("chat");
              setActiveThreadId(null);
              setMessages([]);
              setDeliverables(null);
              setHasUnreadDeliverables(false);
              setMobileMenuOpen(false);
            }}
            onOpenThread={(id) => {
              setMobileMenuOpen(false);
              void handleOpenThread(id);
            }}
            onDeleteThread={(id) => void handleDeleteThread(id)}
            onSwitchView={(v) => {
              if (v === "users" && user.role !== "group_admin") return;
              setActiveView(v);
              setMobileMenuOpen(false);
              if (v === "settings") {
                void loadSettings(activeSlug);
                void loadPlanSummary(activeSlug);
              }
              if (v === "campaigns") {
                void loadPlanSummary(activeSlug);
              }
            }}
            onToggleLang={() => setLang((l) => (l === "fr" ? "en" : "fr"))}
            onToggleTheme={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
            onLogout={() => void handleLogout()}
          />

          {activeView === "chat" && (
            <ChatWorkspace
              lang={lang}
              activeSlug={activeSlug}
              settings={settings}
              messages={messages}
              deliverables={deliverables}
              isSending={isSending}
              leftCollapsed={leftCollapsed}
              rightCollapsed={rightCollapsed}
              hasUnreadDeliverables={hasUnreadDeliverables}
              contextFlash={contextFlash}
              onExpandLeft={() => setLeft(false)}
              onOpenMobileMenu={() => setMobileMenuOpen(true)}
              onToggleRight={() => setRight(!rightCollapsed)}
              onCloseRight={() => setRight(true)}
              onSendMessage={handleSendMessage}
              onUpdateDeliverables={(del) => setDeliverables(del)}
              onToast={showToast}
              onUnauthorized={handleUnauthorized}
            />
          )}

          {activeView === "campaigns" && (
            <CampaignsView
              lang={lang}
              activeSlug={activeSlug}
              planSummary={planSummary}
              leftCollapsed={leftCollapsed}
              onExpandLeft={() => setLeft(false)}
              onOpenMobileMenu={() => setMobileMenuOpen(true)}
              onOpenWizard={() => setWizardOpen(true)}
              onReloadPlan={() => loadPlanSummary(activeSlug)}
              onToast={showToast}
              onUnauthorized={handleUnauthorized}
            />
          )}

          {activeView === "settings" && (
            <SettingsView
              lang={lang}
              activeSlug={activeSlug}
              settings={settings}
              planSummary={planSummary}
              leftCollapsed={leftCollapsed}
              contextFlash={contextFlash}
              onExpandLeft={() => setLeft(false)}
              onOpenMobileMenu={() => setMobileMenuOpen(true)}
              onOpenWizard={() => setWizardOpen(true)}
              onReloadSettings={async () => {
                await Promise.all([loadSettings(activeSlug), loadPlanSummary(activeSlug)]);
              }}
              onDeliverablesReady={(del) => {
                setDeliverables(del);
                setActiveView("chat");
                setRight(false);
              }}
              onToast={showToast}
              onUnauthorized={handleUnauthorized}
            />
          )}

          {activeView === "users" && user.role === "group_admin" && (
            <UsersView
              lang={lang}
              currentUser={user}
              leftCollapsed={leftCollapsed}
              onExpandLeft={() => setLeft(false)}
              onOpenMobileMenu={() => setMobileMenuOpen(true)}
              onToast={showToast}
              onUnauthorized={handleUnauthorized}
            />
          )}
        </div>
      )}

      <CampaignPlanWizard
        open={wizardOpen}
        lang={lang}
        activeSlug={activeSlug}
        settings={settings}
        initialPlan={planSummary?.active_plan || null}
        onClose={() => setWizardOpen(false)}
        onSaved={async () => {
          await Promise.all([loadSettings(activeSlug), loadPlanSummary(activeSlug)]);
        }}
        onToast={showToast}
        onUnauthorized={handleUnauthorized}
      />

      <div className="toast-container">
        {toasts.map((toast) => (
          <div key={toast.id} className={`toast ${toast.isError ? "err" : ""}`}>
            {toast.message}
          </div>
        ))}
      </div>
    </>
  );
}
