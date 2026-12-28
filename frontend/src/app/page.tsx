"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ChatWorkspace } from "@/components/ChatWorkspace";
import { LoginView } from "@/components/LoginView";
import { SettingsView } from "@/components/SettingsView";
import { Sidebar } from "@/components/Sidebar";
import { UsersView } from "@/components/UsersView";
import { apiFetch } from "@/lib/api";
import type {
  ChatMessage,
  ChatThread,
  Deliverables,
  Lang,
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
  const [threads, setThreads] = useState<ChatThread[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [deliverables, setDeliverables] = useState<Deliverables | null>(null);
  const [isSending, setIsSending] = useState(false);
  const [leftCollapsed, setLeftCollapsed] = useState(false);
  const [rightCollapsed, setRightCollapsed] = useState(false);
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
    setRightCollapsed(localStorage.getItem("kora_right_collapsed") === "1");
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

  const bootstrapWorkspace = useCallback(
    async (slug: string) => {
      setActiveSlug(slug);
      setActiveThreadId(null);
      setMessages([]);
      setDeliverables(null);
      await Promise.all([loadSettings(slug), loadThreads(slug)]);
    },
    [loadSettings, loadThreads]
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
        setRightCollapsed(false);
        localStorage.setItem("kora_right_collapsed", "0");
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
    localStorage.setItem("kora_right_collapsed", val ? "1" : "0");
  };

  if (booting) {
    return (
      <div
        style={{
          height: "100vh",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          background: "var(--bg)",
        }}
      >
        <div className="doherty-spinner" style={{ width: 22, height: 22 }} />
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
          <Sidebar
            lang={lang}
            theme={theme}
            user={user}
            settings={settings}
            activeSlug={activeSlug}
            activeView={activeView}
            threads={threads}
            activeThreadId={activeThreadId}
            collapsed={leftCollapsed}
            onCollapse={() => setLeft(true)}
            onSelectTenant={(slug) => void bootstrapWorkspace(slug)}
            onNewChat={() => {
              setActiveView("chat");
              setActiveThreadId(null);
              setMessages([]);
              setDeliverables(null);
            }}
            onOpenThread={(id) => void handleOpenThread(id)}
            onDeleteThread={(id) => void handleDeleteThread(id)}
            onSwitchView={(v) => {
              if (v === "users" && user.role !== "group_admin") return;
              setActiveView(v);
              if (v === "settings") void loadSettings(activeSlug);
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
              onExpandLeft={() => setLeft(false)}
              onToggleRight={() => setRight(!rightCollapsed)}
              onCloseRight={() => setRight(true)}
              onSendMessage={handleSendMessage}
              onUpdateDeliverables={(del) => setDeliverables(del)}
              onToast={showToast}
              onUnauthorized={handleUnauthorized}
            />
          )}

          {activeView === "settings" && (
            <SettingsView
              lang={lang}
              activeSlug={activeSlug}
              settings={settings}
              leftCollapsed={leftCollapsed}
              onExpandLeft={() => setLeft(false)}
              onReloadSettings={() => loadSettings(activeSlug)}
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
              onToast={showToast}
              onUnauthorized={handleUnauthorized}
            />
          )}
        </div>
      )}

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
