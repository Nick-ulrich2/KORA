"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Toaster } from "react-hot-toast";
import { Bell, X } from "lucide-react";
import { CampaignPlanWizard } from "@/components/CampaignPlanWizard";
import { CampaignsView } from "@/components/CampaignsView";
import { ChatWorkspace } from "@/components/ChatWorkspace";
import { LandingView } from "@/components/LandingView";
import { LoginView } from "@/components/LoginView";
import { OnboardingTour } from "@/components/OnboardingTour";
import { SettingsView } from "@/components/SettingsView";
import { Sidebar } from "@/components/Sidebar";
import { UsersView } from "@/components/UsersView";
import { koraConfirm, koraToast } from "@/lib/alerts";
import { apiFetch, subscribeSlowRequest, type SlowRequestPhase } from "@/lib/api";
import { tr } from "@/lib/i18n";
import type {
  BootstrapPayload,
  CampaignListPayload,
  CampaignPageSection,
  ChatMessage,
  ChatMessageResponse,
  ChatThread,
  ChatThreadDetailResponse,
  Deliverables,
  Lang,
  PlanSummaryPayload,
  SettingsPayload,
  Theme,
  UserOut,
  ViewName,
} from "@/lib/types";
import { AppLaunchSplash, GlobalSlowProgressBar } from "@/lib/ux";

interface ThreadCacheEntry {
  messages: ChatMessage[];
  deliverables: Deliverables | null;
  campaigns: Deliverables[];
}

export default function HomePage() {
  const [booting, setBooting] = useState(true);
  const [lang, setLang] = useState<Lang>("fr");
  const [theme, setTheme] = useState<Theme>("dark");
  const [user, setUser] = useState<UserOut | null>(null);
  const [activeSlug, setActiveSlug] = useState("");
  const [activeView, setActiveView] = useState<ViewName>("campaigns");
  const [settings, setSettings] = useState<SettingsPayload | null>(null);
  const [planSummary, setPlanSummary] = useState<PlanSummaryPayload | null>(null);
  const [authScreen, setAuthScreen] = useState<"landing" | "login">("landing");
  const [campaignsPayload, setCampaignsPayload] = useState<CampaignListPayload | null>(null);
  const [campaignSection, setCampaignSection] = useState<CampaignPageSection>("proposed");
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [notifPulse, setNotifPulse] = useState(false);
  const [tourOpen, setTourOpen] = useState(false);
  const [wizardOpen, setWizardOpen] = useState(false);
  const seenNotifIdsRef = useRef<Set<string>>(new Set());
  const notifHydratedRef = useRef(false);
  const [threads, setThreads] = useState<ChatThread[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [deliverables, setDeliverables] = useState<Deliverables | null>(null);
  const [threadCampaigns, setThreadCampaigns] = useState<Deliverables[]>([]);
  const [slowPhase, setSlowPhase] = useState<SlowRequestPhase>("idle");
  const [loadingThread, setLoadingThread] = useState(false);
  const [isSending, setIsSending] = useState(false);
  const [isGeneratingCampaign, setIsGeneratingCampaign] = useState(false);
  const [finishingCampaign, setFinishingCampaign] = useState(false);
  const [switchingTenant, setSwitchingTenant] = useState(false);
  const [leftCollapsed, setLeftCollapsed] = useState(false);
  const [rightCollapsed, setRightCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [hasUnreadDeliverables, setHasUnreadDeliverables] = useState(false);
  const [contextFlash, setContextFlash] = useState(false);
  const [settingsDirty, setSettingsDirty] = useState(false);

  const threadCacheRef = useRef<Map<string, ThreadCacheEntry>>(new Map());
  const activeSlugRef = useRef<string>("");
  const activeThreadIdRef = useRef<string | null>(null);
  const threadSwitchSeqRef = useRef<number>(0);

  useEffect(() => {
    activeSlugRef.current = activeSlug;
  }, [activeSlug]);

  useEffect(() => {
    activeThreadIdRef.current = activeThreadId;
  }, [activeThreadId]);

  const showToast = useCallback((message: string, isError = false) => {
    if (isError) koraToast.error(message);
    else koraToast.success(message);
  }, []);

  const handleUnauthorized = useCallback(() => {
    threadCacheRef.current.clear();
    setUser(null);
    setActiveSlug("");
    setSettings(null);
    setCampaignsPayload(null);
    setThreads([]);
    setMessages([]);
    setDeliverables(null);
    setThreadCampaigns([]);
  }, []);

  useEffect(() => subscribeSlowRequest(setSlowPhase), []);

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

  const consumeFirstSessionCache = useCallback((slug: string): boolean => {
    if (typeof window === "undefined" || !slug) return false;
    const key = `kora_camp_cache_used_${slug}`;
    if (sessionStorage.getItem(key) === "1") return false;
    sessionStorage.setItem(key, "1");
    return true;
  }, []);

  const loadSettings = useCallback(
    async (slug: string) => {
      if (!slug) return;
      const data = await apiFetch<SettingsPayload>(
        `/api/v1/workspace/${slug}/settings`,
        {},
        handleUnauthorized
      );
      if (activeSlugRef.current === slug) setSettings(data);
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
        if (activeSlugRef.current === slug) setPlanSummary(data);
      } catch {
        if (activeSlugRef.current === slug) setPlanSummary(null);
      }
    },
    [handleUnauthorized]
  );

  const bootstrapWorkspace = useCallback(
    async (slug: string) => {
      threadSwitchSeqRef.current += 1;
      threadCacheRef.current.clear();
      setActiveSlug(slug);
      activeSlugRef.current = slug;
      setActiveThreadId(null);
      activeThreadIdRef.current = null;
      setMessages([]);
      setDeliverables(null);
      setThreadCampaigns([]);
      setLoadingThread(false);
      setSettingsDirty(false);

      const boot = await apiFetch<BootstrapPayload>(
        `/api/v1/workspace/${slug}/bootstrap`,
        {},
        handleUnauthorized
      );
      if (activeSlugRef.current !== slug) return;
      setSettings(boot.settings);
      setPlanSummary(boot.plan);
      setThreads(boot.threads || []);
      setCampaignsPayload(boot.campaigns || null);
    },
    [handleUnauthorized]
  );

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const me = await apiFetch<UserOut>("/api/v1/auth/me");
        if (!active) return;
        setUser(me);
        setActiveView("campaigns");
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
    const slug = activeSlugRef.current;
    if (!slug) return;
    setActiveView("chat");
    setActiveThreadId(threadId);
    activeThreadIdRef.current = threadId;
    const seq = ++threadSwitchSeqRef.current;
    const cacheKey = `${slug}:${threadId}`;
    const cached = threadCacheRef.current.get(cacheKey);

    if (cached) {
      setMessages(cached.messages);
      setDeliverables(cached.deliverables);
      setThreadCampaigns(cached.campaigns || []);
      setLoadingThread(false);
      if (cached.deliverables && window.innerWidth > 860) {
        setRightCollapsed(false);
      }
      return;
    }

    setMessages([]);
    setDeliverables(null);
    setThreadCampaigns([]);
    setLoadingThread(true);
    try {
      const detail = await apiFetch<ChatThreadDetailResponse>(
        `/api/v1/workspace/${slug}/chat/threads/${threadId}`,
        {},
        handleUnauthorized
      );
      const camps =
        detail.thread_campaigns && detail.thread_campaigns.length > 0
          ? detail.thread_campaigns
          : detail.latest_deliverables
          ? [detail.latest_deliverables]
          : [];
      threadCacheRef.current.set(cacheKey, {
        messages: detail.messages || [],
        deliverables: detail.latest_deliverables || null,
        campaigns: camps,
      });
      if (threadSwitchSeqRef.current !== seq || activeSlugRef.current !== slug) return;
      setMessages(detail.messages || []);
      setDeliverables(detail.latest_deliverables || null);
      setThreadCampaigns(camps);
      if (detail.latest_deliverables && window.innerWidth > 860) {
        setRightCollapsed(false);
      }
    } catch (err) {
      if (threadSwitchSeqRef.current !== seq) return;
      showToast(err instanceof Error ? err.message : "Erreur", true);
    } finally {
      if (threadSwitchSeqRef.current === seq) {
        setLoadingThread(false);
      }
    }
  };

  const handleDeleteThread = async (threadId: string) => {
    const slug = activeSlugRef.current;
    if (!slug) return;
    const confirmed = await koraConfirm({
      title: tr(lang, "confirm_delete_thread_title"),
      text: tr(lang, "confirm_delete_thread_desc"),
      confirmText: tr(lang, "confirm_delete_btn"),
      cancelText: tr(lang, "confirm_cancel"),
      danger: true,
    });
    if (!confirmed) return;

    const previousThreads = threads;
    const cacheKey = `${slug}:${threadId}`;
    const previousCache = threadCacheRef.current.get(cacheKey);

    // Suppression instantanée côté interface (0 ms).
    threadCacheRef.current.delete(cacheKey);
    setThreads((prev) => prev.filter((th) => th.id !== threadId));
    if (activeThreadIdRef.current === threadId) {
      threadSwitchSeqRef.current += 1;
      setActiveThreadId(null);
      activeThreadIdRef.current = null;
      setMessages([]);
      setDeliverables(null);
      setThreadCampaigns([]);
      setLoadingThread(false);
    }

    try {
      await koraToast.promise(
        apiFetch(
          `/api/v1/workspace/${slug}/chat/threads/${threadId}`,
          { method: "DELETE" },
          handleUnauthorized
        ),
        {
          loading: tr(lang, "toast_deleting"),
          success: tr(lang, "toast_thread_deleted"),
          error: (err) => (err instanceof Error ? err.message : "Erreur"),
        }
      );
    } catch {
      if (activeSlugRef.current === slug) {
        if (previousCache) threadCacheRef.current.set(cacheKey, previousCache);
        setThreads(previousThreads);
      }
    }
  };

  const handleSendMessage = async (text: string, opts?: { isCampaignHint?: boolean }) => {
    const originSlug = activeSlugRef.current;
    const originThreadId = activeThreadIdRef.current;
    if (!originSlug || isSending) return;

    const looksLikeCampaign =
      Boolean(opts?.isCampaignHint) ||
      /\b(campagne|campaign|pack|affiche|poster)\b/i.test(text);
    const useCached = looksLikeCampaign ? consumeFirstSessionCache(originSlug) : false;

    const sendSeq = ++threadSwitchSeqRef.current;
    setIsSending(true);
    if (looksLikeCampaign && !useCached) {
      setIsGeneratingCampaign(true);
      setFinishingCampaign(false);
    }
    const optimisticUserMsg: ChatMessage = { role: "user", content: text };
    setMessages((prev) => [...prev, optimisticUserMsg]);

    try {
      const resp = await apiFetch<ChatMessageResponse>(
        `/api/v1/workspace/${originSlug}/chat/message`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            message: text,
            thread_id: originThreadId,
            language: lang,
            use_cached_campaign: useCached,
          }),
        },
        handleUnauthorized
      );

      if (looksLikeCampaign && !useCached) {
        setFinishingCampaign(true);
        window.setTimeout(() => {
          setIsGeneratingCampaign(false);
          setFinishingCampaign(false);
        }, 380);
      }

      const targetCacheKey = `${originSlug}:${resp.thread_id}`;
      const baseEntry =
        threadCacheRef.current.get(targetCacheKey) ||
        (originThreadId ? threadCacheRef.current.get(`${originSlug}:${originThreadId}`) : undefined) ||
        { messages: [], deliverables: null, campaigns: [] };

      const nextMessages = [...baseEntry.messages, optimisticUserMsg, resp.message];
      const nextDeliverables = resp.deliverables || baseEntry.deliverables;
      const nextCampaigns = resp.deliverables
        ? [
            resp.deliverables,
            ...(baseEntry.campaigns || []).filter((c) => c.campaign_id !== resp.deliverables!.campaign_id),
          ]
        : baseEntry.campaigns || [];
      threadCacheRef.current.set(targetCacheKey, {
        messages: nextMessages,
        deliverables: nextDeliverables,
        campaigns: nextCampaigns,
      });

      if (resp.thread && activeSlugRef.current === originSlug) {
        const updatedThread = resp.thread;
        setThreads((prev) => [
          updatedThread,
          ...prev.filter((th) => th.id !== updatedThread.id),
        ]);
      }

      const stillSameThread =
        activeSlugRef.current === originSlug &&
        (activeThreadIdRef.current === originThreadId || activeThreadIdRef.current === resp.thread_id);

      if (stillSameThread && threadSwitchSeqRef.current === sendSeq) {
        setActiveThreadId(resp.thread_id);
        activeThreadIdRef.current = resp.thread_id;
        setMessages((prev) => [...prev, resp.message]);
        if (resp.deliverables) {
          setDeliverables(resp.deliverables);
          setThreadCampaigns(nextCampaigns);
          if (window.innerWidth <= 860) {
            setHasUnreadDeliverables(true);
          } else {
            setRightCollapsed(false);
            setHasUnreadDeliverables(false);
            localStorage.setItem("kora_right_collapsed", "0");
          }
        }
      }
    } catch (err) {
      setIsGeneratingCampaign(false);
      setFinishingCampaign(false);
      const errText = err instanceof Error ? err.message : "Erreur";
      showToast(errText, true);
      if (activeSlugRef.current === originSlug && threadSwitchSeqRef.current === sendSeq) {
        setMessages((prev) => [
          ...prev,
          { role: "assistant", content: errText },
        ]);
      }
    } finally {
      setIsSending(false);
    }
  };

  const handleLogout = () => {
    // Déconnexion instantanée (0 ms) sans bloquer sur le serveur.
    threadSwitchSeqRef.current += 1;
    threadCacheRef.current.clear();
    setUser(null);
    setActiveSlug("");
    setActiveView("campaigns");
    setSettings(null);
    setCampaignsPayload(null);
    setThreads([]);
    setActiveThreadId(null);
    setMessages([]);
    setDeliverables(null);
    setThreadCampaigns([]);
    setSettingsDirty(false);
    fetch("/api/v1/auth/logout", {
      method: "POST",
      credentials: "same-origin",
      keepalive: true,
    }).catch(() => undefined);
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

  const performSwitchView = (v: ViewName) => {
    if (v === "users" && user?.role !== "group_admin") return;
    setActiveView(v);
    setMobileMenuOpen(false);
    if (v === "settings") {
      void loadSettings(activeSlug);
      void loadPlanSummary(activeSlug);
    }
    if (v === "campaigns") {
      void loadPlanSummary(activeSlug);
    }
  };

  const requestSwitchView = (v: ViewName) => {
    if (activeView === "settings" && v !== "settings" && settingsDirty) {
      void koraConfirm({
        title: tr(lang, "unsaved_modal_title"),
        text: tr(lang, "unsaved_modal_desc"),
        confirmText: tr(lang, "unsaved_leave"),
        cancelText: tr(lang, "unsaved_stay"),
        danger: true,
      }).then((leave) => {
        if (!leave) return;
        setSettingsDirty(false);
        performSwitchView(v);
      });
      return;
    }
    performSwitchView(v);
  };

  const handleSelectTenant = async (slug: string) => {
    if (slug === activeSlug || switchingTenant) return;
    setMobileMenuOpen(false);
    setSwitchingTenant(true);
    const targetName =
      settings?.allowed_tenants?.find((tn) => tn.slug === slug)?.name || slug;
    try {
      await bootstrapWorkspace(slug);
      setHasUnreadDeliverables(false);
      setContextFlash(true);
      window.setTimeout(() => setContextFlash(false), 900);
      showToast(`${tr(lang, "platform_switched")} ${targetName}`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Erreur", true);
    } finally {
      setSwitchingTenant(false);
    }
  };

  const campaignCounts = React.useMemo(() => {
    const list = campaignsPayload?.campaigns || [];
    let proposed = 0;
    let launched = 0;
    let not_launched = 0;
    let justified = 0;
    let unjustified = 0;
    for (const item of list) {
      if (item.launch_status === "launched") {
        launched += 1;
      } else if (item.launch_status === "not_launched") {
        not_launched += 1;
        if (item.not_launched_reason?.trim()) justified += 1;
        else unjustified += 1;
      } else {
        proposed += 1;
      }
    }
    return { proposed, launched, not_launched, justified, unjustified };
  }, [campaignsPayload]);

  useEffect(() => {
    const list = planSummary?.notifications || [];
    const unread = list.filter((n) => !n.is_read);
    if (!notifHydratedRef.current) {
      unread.forEach((n) => seenNotifIdsRef.current.add(n.id));
      if (planSummary) notifHydratedRef.current = true;
      return;
    }
    const fresh = unread.filter((n) => !seenNotifIdsRef.current.has(n.id));
    if (fresh.length > 0) {
      fresh.forEach((n) => seenNotifIdsRef.current.add(n.id));
      setNotifPulse(true);
      window.setTimeout(() => setNotifPulse(false), 2600);
      const latest = fresh[0];
      koraToast.notification({
        title: latest.title || tr(lang, "notif_incoming_badge"),
        message: latest.message,
        actionLabel: tr(lang, "notif_view_btn"),
        onAction: () => {
          setMobileMenuOpen(false);
          setNotificationsOpen(true);
        },
      });
    }
  }, [planSummary, lang]);

  useEffect(() => {
    if (!user || booting) return;
    const key = `kora_tour_done_${user.id}`;
    if (typeof window === "undefined") return;
    if (localStorage.getItem(key) === "1") return;
    const t = window.setTimeout(() => setTourOpen(true), 680);
    return () => window.clearTimeout(t);
  }, [user, booting]);

  const handleCloseTour = useCallback(() => {
    setTourOpen(false);
    setMobileMenuOpen(false);
    if (user && typeof window !== "undefined") {
      localStorage.setItem(`kora_tour_done_${user.id}`, "1");
    }
  }, [user]);

  const handleMarkNotificationRead = async (notificationId: string) => {
    try {
      await apiFetch(
        `/api/v1/workspace/${activeSlug}/notifications/${notificationId}/read`,
        { method: "POST" },
        handleUnauthorized
      );
      await loadPlanSummary(activeSlug);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Erreur", true);
    }
  };

  return (
    <>
      <AppLaunchSplash booting={booting} subtitle="Kora" />
      {!booting && !user ? (
        authScreen === "landing" ? (
          <LandingView
            lang={lang}
            theme={theme}
            onToggleLang={() => setLang((l) => (l === "fr" ? "en" : "fr"))}
            onToggleTheme={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
            onGoLogin={() => setAuthScreen("login")}
          />
        ) : (
          <LoginView
            lang={lang}
            theme={theme}
            onToggleLang={() => setLang((l) => (l === "fr" ? "en" : "fr"))}
            onToggleTheme={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
            onBackHome={() => setAuthScreen("landing")}
            onAuthenticated={async (authenticatedUser) => {
              notifHydratedRef.current = false;
              seenNotifIdsRef.current.clear();
              setUser(authenticatedUser);
              setActiveView("campaigns");
              setCampaignSection("proposed");
              await bootstrapWorkspace(authenticatedUser.tenant_slug);
            }}
          />
        )
      ) : user ? (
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
            notifPulse={notifPulse}
            campaignCounts={campaignCounts}
            activeCampaignSection={campaignSection}
            switchingTenant={switchingTenant}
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
              threadSwitchSeqRef.current += 1;
              setActiveView("chat");
              setActiveThreadId(null);
              activeThreadIdRef.current = null;
              setMessages([]);
              setDeliverables(null);
              setThreadCampaigns([]);
              setLoadingThread(false);
              setHasUnreadDeliverables(false);
              setMobileMenuOpen(false);
            }}
            onOpenThread={(id) => {
              setMobileMenuOpen(false);
              void handleOpenThread(id);
            }}
            onDeleteThread={(id) => void handleDeleteThread(id)}
            onSwitchView={requestSwitchView}
            onOpenCampaignSection={(nextSection) => {
              setCampaignSection(nextSection);
              requestSwitchView("campaigns");
            }}
            onOpenNotifications={() => {
              setMobileMenuOpen(false);
              setNotificationsOpen(true);
              void loadPlanSummary(activeSlug);
            }}
            onReplayTour={() => {
              setMobileMenuOpen(false);
              setActiveView("campaigns");
              setCampaignSection("proposed");
              window.setTimeout(() => setTourOpen(true), 120);
            }}
            onToggleLang={() => setLang((l) => (l === "fr" ? "en" : "fr"))}
            onToggleTheme={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
            onLogout={() => void handleLogout()}
          />

          {activeView === "campaigns" && (
            <CampaignsView
              lang={lang}
              activeSlug={activeSlug}
              planSummary={planSummary}
              campaignsCache={campaignsPayload}
              section={campaignSection}
              unreadNotifications={planSummary?.unread_notifications_count || 0}
              notifPulse={notifPulse}
              onSectionChange={setCampaignSection}
              onCampaignsChange={setCampaignsPayload}
              onPlanSummaryChange={setPlanSummary}
              consumeFirstSessionCache={consumeFirstSessionCache}
              leftCollapsed={leftCollapsed}
              onExpandLeft={() => setLeft(false)}
              onOpenMobileMenu={() => setMobileMenuOpen(true)}
              onOpenNotifications={() => {
                setNotificationsOpen(true);
                void loadPlanSummary(activeSlug);
              }}
              onOpenWizard={() => setWizardOpen(true)}
              onReloadPlan={() => loadPlanSummary(activeSlug)}
              onToast={showToast}
              onUnauthorized={handleUnauthorized}
            />
          )}

          {activeView === "chat" && (
            <ChatWorkspace
              lang={lang}
              activeSlug={activeSlug}
              settings={settings}
              messages={messages}
              deliverables={deliverables}
              threadCampaigns={threadCampaigns}
              loadingThread={loadingThread}
              isSending={isSending}
              isGeneratingCampaign={isGeneratingCampaign}
              finishingCampaign={finishingCampaign}
              leftCollapsed={leftCollapsed}
              rightCollapsed={rightCollapsed}
              hasUnreadDeliverables={hasUnreadDeliverables}
              contextFlash={contextFlash}
              onExpandLeft={() => setLeft(false)}
              onOpenMobileMenu={() => setMobileMenuOpen(true)}
              onToggleRight={() => setRight(!rightCollapsed)}
              onCloseRight={() => setRight(true)}
              onSendMessage={handleSendMessage}
              onSelectDeliverable={(del) => setDeliverables(del)}
              onUpdateDeliverables={(del) => {
                setDeliverables(del);
                setThreadCampaigns((prev) =>
                  prev.map((c) => (c.campaign_id === del.campaign_id ? del : c))
                );
              }}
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
              unreadNotifications={planSummary?.unread_notifications_count || 0}
              notifPulse={notifPulse}
              leftCollapsed={leftCollapsed}
              contextFlash={contextFlash}
              onExpandLeft={() => setLeft(false)}
              onOpenMobileMenu={() => setMobileMenuOpen(true)}
              onOpenNotifications={() => {
                setNotificationsOpen(true);
                void loadPlanSummary(activeSlug);
              }}
              onOpenWizard={() => setWizardOpen(true)}
              onDirtyChange={setSettingsDirty}
              onSettingsUpdated={setSettings}
              consumeFirstSessionCache={consumeFirstSessionCache}
              onReloadSettings={async () => {
                await Promise.all([loadSettings(activeSlug), loadPlanSummary(activeSlug)]);
              }}
              onDeliverablesReady={(del) => {
                setDeliverables(del);
                setActiveView("campaigns");
                void loadPlanSummary(activeSlug);
              }}
              onToast={showToast}
              onUnauthorized={handleUnauthorized}
            />
          )}

          {activeView === "users" && user.role === "group_admin" && (
            <UsersView
              lang={lang}
              currentUser={user}
              unreadNotifications={planSummary?.unread_notifications_count || 0}
              notifPulse={notifPulse}
              leftCollapsed={leftCollapsed}
              onExpandLeft={() => setLeft(false)}
              onOpenMobileMenu={() => setMobileMenuOpen(true)}
              onOpenNotifications={() => {
                setNotificationsOpen(true);
                void loadPlanSummary(activeSlug);
              }}
              onToast={showToast}
              onUnauthorized={handleUnauthorized}
            />
          )}
        </div>
      ) : null}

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

      <OnboardingTour
        open={Boolean(user) && tourOpen}
        lang={lang}
        onSetMobileMenu={setMobileMenuOpen}
        onClose={handleCloseTour}
      />

      {notificationsOpen && (
        <div className="modal-backdrop" onClick={() => setNotificationsOpen(false)}>
          <div className="modal-card notifs-modal" onClick={(e) => e.stopPropagation()}>
            <div className="wizard-top">
              <div className="notif-title-wrap">
                <Bell size={16} />
                <h2 style={{ fontSize: 18 }}>{tr(lang, "notifs_modal_title")}</h2>
              </div>
              <button
                type="button"
                className="icon-btn"
                onClick={() => setNotificationsOpen(false)}
                aria-label={tr(lang, "close")}
              >
                <X size={17} />
              </button>
            </div>
            {(planSummary?.notifications || []).length === 0 ? (
              <p className="wizard-desc" style={{ marginBottom: 0 }}>
                {tr(lang, "notifs_empty")}
              </p>
            ) : (
              <div className="notifs-modal-list">
                {(planSummary?.notifications || []).map((notif) => (
                  <div
                    key={notif.id}
                    className={`notif-card ${notif.is_read ? "is-read" : ""}`}
                  >
                    <div className="notif-head">
                      <strong>{notif.title}</strong>
                      <div className="notif-actions">
                        {notif.kind === "plan_due_admin" && (
                          <button
                            type="button"
                            className="btn-primary xs"
                            onClick={() => {
                              setNotificationsOpen(false);
                              setWizardOpen(true);
                            }}
                          >
                            {tr(lang, "plan_new_goal")}
                          </button>
                        )}
                        {!notif.is_read && (
                          <button
                            type="button"
                            className="btn-outline xs"
                            onClick={() => void handleMarkNotificationRead(notif.id)}
                          >
                            {tr(lang, "notif_mark_read")}
                          </button>
                        )}
                      </div>
                    </div>
                    <p>{notif.message}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      <GlobalSlowProgressBar
        phase={slowPhase}
        title={tr(lang, "global_slow_title")}
        subtitle={tr(lang, "global_slow_sub")}
        doneLabel={tr(lang, "global_slow_done")}
      />

      <Toaster
        position="bottom-right"
        gutter={10}
        toastOptions={{
          duration: 3400,
          className: "kora-toast",
        }}
      />
    </>
  );
}
